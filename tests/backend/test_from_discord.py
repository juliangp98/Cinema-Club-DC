"""The link in the bot's private menu that signs you in on the site (bot/site_links.py, routes/auth.from_discord): it says
whose account it is first, works once and for a few minutes, and can't be made up."""
import sys
import time
from pathlib import Path
from urllib.parse import unquote

import pytest

from helpers import client, setup_db

sys.path.insert(0, str(Path(__file__).parents[2] / 'bot'))
SITE = 'https://cinemaclubdc.com'


@pytest.fixture
def ana():
    from app import app, db, User
    setup_db()
    with app.app_context():
        a, b, gone = (User(name=n, discord_user_id=d, is_active=on) for n, d, on in (('Ana', '88001', True), ('Bo', '88002', True), ('Gone', '88003', False)))
        db.session.add_all([a, b, gone])
        db.session.commit()
        return {'ana': a.id, 'bo': b.id}


def token(who='88001', now=None):
    import site_links
    return site_links.token(who, now)


def post(c, t, **more):
    return c.post('/api/auth/from-discord', json={'token': t, **more})


def me(c):
    return (c.get('/api/auth/me').json['user'] or {}).get('id')


def test_it_says_who_first_then_signs_them_in_once(ana):
    c, t = client(), token()
    assert post(c, t).json == {'name': 'Ana', 'you': False} and me(c) is None                  # looking isn't signing in
    r = post(c, t, go=True)
    assert r.json['you'] and me(c) == ana['ana']
    late = client()
    assert post(late, t).status_code == post(late, t, go=True).status_code == 400 and me(late) is None
    assert post(c, t).json['you']                                                              # they're in already: it just goes on


def test_only_for_a_few_minutes(ana):
    import site_links
    ago = time.time() - site_links.MINUTES * 60
    assert post(client(), token(now=ago + 30)).status_code == 200 and post(client(), token(now=ago - 5), go=True).status_code == 400


def test_it_cant_be_made_up(ana):
    who, until, once, proof = token().split('.')
    for bad in ('', 'x', f'88002.{until}.{once}.{proof}', f'{who}.{int(until) + 600}.{once}.{proof}', f'{who}.{until}.{once[::-1]}.{proof}',
                f'{who}.{until}.{once}.{"A" * 43}', f'{who}.{until}.{once}.', '\u0661' * 8 + f'.{until}.{once}.{proof}', None, 7, ['a']):
        c = client()
        assert post(c, bad, go=True).status_code == 400 and me(c) is None, bad
    assert post(client(), token('99999'), go=True).status_code == post(client(), token('88003'), go=True).status_code == 400      # nobody's, or closed


def test_without_the_secret_there_are_no_links(ana, monkeypatch):
    import app as A
    import site_links
    t = token()
    monkeypatch.setattr(A, 'INTERNAL_API_TOKEN', '')
    assert post(client(), t, go=True).status_code == 400
    monkeypatch.setattr(site_links, 'INTERNAL_API_TOKEN', '')
    assert site_links.signed_in(f'{SITE}/play', SITE, 88001) == f'{SITE}/play'


def test_somebody_else_signed_in_here_isnt_swapped_quietly(ana):
    c = client(ana['bo'])
    assert post(c, token()).json == {'name': 'Ana', 'you': False} and me(c) == ana['bo']
    assert post(c, token(), go=True).json['you'] and me(c) == ana['ana']


def test_a_guests_plans_come_along(ana):
    c = client()
    guest = c.post('/api/auth/guest', json={}).json
    assert (guest.get('user') or guest)['id'] == me(c)
    assert post(c, token(), go=True).status_code == 200 and me(c) == ana['ana']


def test_which_links_it_is(ana):
    """The games, on this site. The secret's after the #, which a browser keeps to itself."""
    import site_links
    url = site_links.signed_in(f'{SITE}/play/games/higher-lower', SITE, 88001)
    front, secret = url.split('#')
    assert front == f'{SITE}/auth/discord?next=/play/games/higher-lower' and secret.startswith('88001.') and len(url) < 512
    assert unquote(site_links.signed_in(f'{SITE}/polls/new?draft=3', SITE, 88001).split('#')[0]).endswith('next=/polls/new?draft=3')
    for other in (f'{SITE}/films/3', f'{SITE}/me?tab=settings', 'https://elsewhere.test/play', f'{SITE}/playground'):
        assert site_links.signed_in(other, SITE, 88001) == other
