"""The link in the bot's private menu that signs you in on the site (bot/site_links.py, routes/auth.py): a code of its own
each time, which says whose account it is first and works once, for a few minutes."""
import asyncio
import sys
from datetime import timedelta
from pathlib import Path
from urllib.parse import unquote

import pytest

from helpers import H, client, setup_db

sys.path.insert(0, str(Path(__file__).parents[2] / 'bot'))
SITE = 'https://cinemaclubdc.com'


@pytest.fixture
def ana():
    from app import app, db, GroupMembership, User
    setup_db()
    with app.app_context():
        a, b, gone = (User(name=n, discord_user_id=d, discord_username=n.lower(), is_active=on) for n, d, on in (('Ana', '88001', True), ('Bo', '88002', True), ('Gone', '88003', False)))
        left = User(name='Left', discord_user_id='88004', is_active=True)
        db.session.add_all([a, b, gone, left])
        db.session.flush()
        db.session.add_all(GroupMembership(user_id=u.id, group_id=1, status='removed' if u is left else 'active', role='member') for u in (a, b, gone, left))
        db.session.commit()
        return {'ana': a.id, 'bo': b.id}


def ask(who='88001'):
    return client().post('/api/internal/site-link', json={'discord_user_id': who}, headers=H)


def code(who='88001'):
    return ask(who).json['code']


def post(c, t, **more):
    return c.post('/api/auth/from-discord', json={'token': t, **more})


def me(c):
    return (c.get('/api/auth/me').json['user'] or {}).get('id')


def test_it_says_who_first_then_signs_them_in_once(ana):
    c, t = client(), code()
    assert post(c, t).json == {'name': 'Ana', 'handle': 'ana', 'you': False, 'plans': False} and me(c) is None      # looking isn't signing in
    assert post(c, t, go='yes').json['you'] is False and me(c) is None
    assert post(c, t, go=True).json['you'] and me(c) == ana['ana']
    late = client()
    assert post(late, t).status_code == post(late, t, go=True).status_code == 400 and me(late) is None


def test_somebody_whos_in_already_goes_straight_on_and_the_link_is_used_up(ana):
    c, t = client(ana['ana']), code()
    assert post(c, t).json['you'] and post(client(), t, go=True).status_code == 400


def test_only_for_a_few_minutes(ana):
    from app import app, db, LoginToken
    t = code()
    with app.app_context():
        LoginToken.query.update({'expires_at': LoginToken.query.one().expires_at - timedelta(minutes=5, seconds=1)})
        db.session.commit()
    assert post(client(), t).status_code == post(client(), t, go=True).status_code == 400


def test_only_a_code_the_site_made(ana):
    """Not something made up, nor another kind of sign-in's; nor one for an account that's closed, or nobody's."""
    from app import app, db, LoginToken, _utcnow_naive
    from routes.auth import _hash_token
    with app.app_context():
        db.session.add(LoginToken(token_hash=_hash_token('an-email-link'), email='ana@x.test', purpose='login', expires_at=_utcnow_naive() + timedelta(minutes=5)))
        db.session.commit()
    for bad in ('', 'x', 'an-email-link', code() + 'x', None, 7, ['a'], {'a': 1}):
        c = client()
        assert post(c, bad, go=True).status_code == 400 and me(c) is None, bad
    assert client().post('/api/auth/from-discord', json=['a']).status_code == client().post('/api/auth/from-discord', data='{').status_code == 400
    assert client().post('/api/auth/verify', json={'token': code()}).status_code == 400                      # and it opens nothing else
    assert ask('88003').status_code == ask('99999').status_code == ask('88004').status_code == 404              # (nor for somebody no club has)
    assert client().post('/api/internal/site-link', json={'discord_user_id': '88001'}).status_code in (401, 403)


def test_the_first_to_use_it_has_it(ana):
    """Two at once: one gets in."""
    from threading import Thread
    for _ in range(4):
        t, got = code(), []
        them = [Thread(target=lambda: got.append(post(client(), t, go=True).status_code)) for _ in range(5)]
        [x.start() for x in them], [x.join() for x in them]
        assert sorted(got) == [200, 400, 400, 400, 400]


def test_they_dont_pile_up(ana):
    from app import app, db, LoginToken
    code(), code()
    with app.app_context():
        LoginToken.query.update({'expires_at': LoginToken.query.first().expires_at - timedelta(hours=2)})
        db.session.commit()
    code()
    with app.app_context():
        assert LoginToken.query.count() == 1


def test_somebody_else_signed_in_here_isnt_swapped_quietly(ana):
    c, t = client(ana['bo']), code()
    assert post(c, t).json['name'] == 'Ana' and me(c) == ana['bo']
    assert post(c, t, go=True).json['you'] and me(c) == ana['ana']


def test_a_guests_plans_come_along_and_it_says_so(ana):
    c, t = client(), code()
    c.post('/api/auth/guest', json={})
    assert me(c) and post(c, t).json['plans'] is True
    assert post(c, t, go=True).status_code == 200 and me(c) == ana['ana']


def test_which_links_it_is(ana, capsys):
    """The games, on this site. The code's after the #, which a browser keeps to itself. If the site can't make one, the plain page."""
    import site_links

    class Api:
        down = False

        async def post(self, path, who):
            if self.down:
                raise OSError('no answer')
            return client().post(path, json=who, headers=H).json

    async def nobody(path, who):
        from api import ApiError
        raise ApiError(404, 'no_club')
    api, link = Api(), lambda url: asyncio.run(site_links.signed_in(api, url, SITE, {'discord_user_id': '88001'}))
    front, secret = link(f'{SITE}/play/games/higher-lower').split('#')
    assert front == f'{SITE}/auth/discord?next=/play/games/higher-lower' and post(client(), secret).json['name'] == 'Ana'
    assert unquote(link(f'{SITE}/polls/new?draft=3').split('#')[0]).endswith('next=/polls/new?draft=3')
    for other in (f'{SITE}/films/3', f'{SITE}/me?tab=settings', 'https://elsewhere.test/play', f'{SITE}/playground', f'{SITE}.evil.test/play'):
        assert link(other) == other
    capsys.readouterr()
    api.down = True
    assert link(f'{SITE}/play') == f'{SITE}/play' and 'no answer' in capsys.readouterr().out
    api.post = nobody
    assert link(f'{SITE}/play') == f'{SITE}/play' and capsys.readouterr().out == ''                # somebody with no club: nothing's wrong
