"""The day's puzzle (daily.py): one a day for everybody, played once, paid once in the club it's played in, and how everyone did."""
import json
import re
from datetime import date, timedelta

import pytest

from helpers import H, client, setup_db

GROUPS = [['Directed by Ada', [1, 2, 3, 4]], ['With Bo', [5, 6, 7, 8]], ['A heist', [9, 10, 11, 12]], ['Ghosts', [13, 14, 15, 16]]]
PUZZLE = {'films': {str(i): {'id': i, 'title': f'Film {i}', 'year': 1990 + i, 'poster_url': None} for i in range(1, 17)}, 'tiles': list(range(1, 17)),
          'groups': [{'key': f'about:{n}', 'name': n, 'films': f} for n, f in GROUPS]}


@pytest.fixture
def club(monkeypatch):
    """Home club, puzzle on: Ana and Bo play, Vi's read-only. Cy's in a club of their own with it off. Nia's in none."""
    import daily
    import visitors
    from app import app, db, DailyPuzzle, Group, GroupMembership, User
    setup_db()
    visitors._tidied['day'] = None
    with app.app_context():
        people = {n: User(name=n, email=f'{n}@d.test'.lower(), is_active=True, discord_user_id=f'660{i}') for i, n in enumerate(('Ana', 'Bo', 'Vi', 'Cy', 'Nia', 'Adm'))}
        other = Group(name='Other', slug='other', is_public=False)
        db.session.add_all([*people.values(), other])
        db.session.flush()
        for n, g, role in (('Ana', 1, 'member'), ('Bo', 1, 'member'), ('Vi', 1, 'viewer'), ('Adm', 1, 'admin'), ('Cy', other.id, 'admin')):
            db.session.add(GroupMembership(user_id=people[n].id, group_id=g, status='active', role=role))
        home = db.session.get(Group, 1)
        home.puzzle_enabled = True
        db.session.add(DailyPuzzle(day=daily.today(), kind='four_reels', state_json=json.dumps(PUZZLE)))
        db.session.commit()
        return {**{n: u.id for n, u in people.items()}, 'other': other.id, 'slug': home.slug}


def look(c, group=1):
    return c.get('/api/daily', query_string={'group_id': group} if group else {})


def move(c, group=1, **data):
    return c.post('/api/daily', json={**({'group_id': group} if group else {}), **data})


def play(c, group=1, wrong=0):
    """To the end, with so many mistakes first."""
    for n in range(wrong):
        move(c, group, pick=[1, 2, 5 + n, 9])
    for _, four in GROUPS[:3]:
        r = move(c, group, pick=four)
    return r.json['puzzle']


def test_one_for_everybody_with_nothing_given_away(club):
    seen = [look(c, g).json['puzzle'] for c, g in ((client(club['Ana']), 1), (client(club['Nia']), None), (client(), None))]
    assert [s.pop('most') for s in seen] == [5, 0, 0]                                               # (what it's worth, in a club and out of one)
    assert seen[0] == seen[1] == seen[2] and seen[0]['label'] == 'Four reels' and seen[0]['play'] is None
    p = move(client(), None, start=True).json['puzzle']
    assert len(p['play']['tiles']) == 16 and not p['play']['groups'] and 'A heist' not in json.dumps(p) and p['results'] is None


def test_played_once_paid_once(club):
    from app import app, DailyPlay
    ana = client(club['Ana'])
    p = play(ana, wrong=1)
    assert p['play']['done'] and p['play']['earned'] == 4 and p['play']['said'] == 'found all four groups with one mistake' and p['results']['streak'] == 1
    assert move(ana, pick=[1, 2, 3, 4]).json['puzzle']['play']['earned'] == 4 and look(client(club['Ana'])).json['puzzle']['play']['done']
    k = ana.get('/api/kernels', query_string={'group_id': 1}).json
    assert k['games'] == 4 and k['kernels'] == 4
    with app.app_context():
        assert DailyPlay.query.count() == 1


def test_a_second_press_isnt_a_second_go(club):
    ana = client(club['Ana'])
    t = move(ana, start=True).json['puzzle']['play']['turn']
    assert move(ana, pick=[1, 2, 5, 9], turn=t).status_code == 200
    r = move(ana, pick=[1, 2, 5, 10], turn=t)
    assert r.status_code == 409 and r.json['code'] == 'stale' and look(ana).json['puzzle']['play']['left'] == 3
    assert move(ana, day='2020-01-01', pick=[1, 2, 3, 4]).status_code == 400


def test_who_isnt_paid(club):
    """Somebody read-only, somebody with no club, somebody without an account: they play all the same."""
    assert play(client(club['Vi']))['play']['earned'] == play(client(club['Nia']), None)['play']['earned'] == play(client(), None)['play']['earned'] == 0
    off = client(club['Cy'])
    assert look(off, club['other']).status_code == move(off, club['other'], start=True).status_code == 404
    assert look(off, 1).status_code == 403 and play(off, None)['play']['done']                       # not their club's; but anybody may play


def test_how_everyone_did(club, monkeypatch):
    import daily
    monkeypatch.setattr(daily, 'ENOUGH_PLAYED', 2)
    first = play(client(club['Bo']), wrong=2)
    assert first['results']['everyone'] is None                                                     # hardly anybody yet
    play(client(), None, wrong=3), play(client(), None)
    r = play(client(club['Ana']), wrong=1)['results']
    assert r['everyone'] == {'others': 3, 'beat': 67} and [(x['user']['name'], x['you']) for x in r['club']] == [('Ana', True), ('Bo', False)]
    assert 'email' not in json.dumps(r) and look(client(club['Adm'])).json['puzzle']['results'] is None      # and nobody hears how it went before they've played
    assert play(client(club['Nia']), None)['results']['club'] == []


def test_playing_first_and_signing_in_after(club):
    """The result comes along; it isn't paid for."""
    from app import app, DailyPlay
    c = client()
    play(c, None)
    code = client().post('/api/internal/site-link', json={'discord_user_id': '6600'}, headers=H).json['code']
    assert c.post('/api/auth/from-discord', json={'token': code, 'go': True}).status_code == 200
    p = look(c).json['puzzle']
    assert p['play']['done'] and p['play']['earned'] == 0 and p['results']['streak'] == 1
    with app.app_context():
        assert [(r.user_id, r.visitor) for r in DailyPlay.query.all()] == [(club['Ana'], None)]
    d = client()                                                                                    # somebody who's played already keeps their own
    play(d, None, wrong=3)
    code = client().post('/api/internal/site-link', json={'discord_user_id': '6600'}, headers=H).json['code']
    d.post('/api/auth/from-discord', json={'token': code, 'go': True})
    assert look(d).json['puzzle']['play']['said'] == 'found all four groups with no mistakes'


def test_in_discord_its_the_same_one(club):
    ask = lambda who, **k: client().post('/api/internal/daily', json={'group_id': 1, 'discord_user_id': who, **k}, headers=H)
    ask('6600', start=True)
    assert ask('6600', pick=[1, 2, 3, 4]).json['puzzle']['play']['last'] == 'found'
    assert len(look(client(club['Ana'])).json['puzzle']['play']['tiles']) == 12
    got = client().get('/api/internal/daily', query_string={'group_id': 1, 'discord_user_id': '6600'}, headers=H).json['puzzle']
    assert got['play']['groups'][0]['name'] == 'Directed by Ada'


def test_its_on_plays_list_until_its_done(club):
    ana = client(club['Ana'])
    plays = lambda: ana.get('/api/play', query_string={'group_id': 1}).json
    before = plays()
    assert before['puzzle'] == {'label': 'Four reels', 'done': False, 'begun': False} and any(p['key'] == 'daily' and p['left'] == 5 for p in before['kernels']['today']['parts'])
    play(ana)
    after = plays()
    assert after['puzzle']['done'] and after['todo'] == before['todo'] - 1 and not any(p['key'] == 'daily' for p in after['kernels']['today']['parts'])


def test_an_organizer_turns_it_on(club):
    adm = client(club['Adm'])
    assert adm.put(f"/api/groups/{club['slug']}", json={'puzzle_enabled': False}).json['puzzle_enabled'] is False
    assert look(client(club['Ana'])).status_code == 404 and client(club['Ana']).get('/api/play', query_string={'group_id': 1}).json['puzzle'] is None


def test_a_new_day_a_new_one_and_what_goes(club, monkeypatch):
    """Made ahead, about somebody else each time; one that can't be made gives way; the old ones go."""
    import daily
    from app import app, db, DailyPlay, DailyPuzzle
    play(client(club['Ana'])), play(client(), None)
    made = []

    class Game:
        LABEL, BLURB = 'Made up', 'Nothing.'

        def __init__(self, name, works=True):
            self.name, self.works = name, works

        def make(self, day, rng, avoid):
            made.append((self.name, day, set(avoid)))
            if self.works == 'raises':
                raise OSError('TMDB is down')
            return {'n': len(made)} if self.works else None

        def about(self, state):
            return [state.get('n', 'the real one')]
    monkeypatch.setattr(daily, 'GAMES', {'four_reels': Game('four_reels', 'raises'), 'deep_cuts': Game('deep_cuts', None), 'run': Game('run')})
    with app.app_context():
        assert daily.ahead() == 1 and daily.ahead() == 0                                          # today's is there; tomorrow's is made, once
        assert db.session.get(DailyPuzzle, daily.today() + timedelta(days=1)).kind == 'run' and made[-1][0] == 'run'
        daily.puzzle(daily.today() + timedelta(days=2))
        assert made[-1][0] == 'run' and made[-1][2]                                               # and knows what the last was about
        real = daily.today
        monkeypatch.setattr(daily, 'today', lambda group=None: real() + timedelta(days=95))
        daily.ahead()
        assert DailyPlay.query.count() == 1 and DailyPuzzle.query.filter(DailyPuzzle.day <= real() + timedelta(days=4)).count() == 0      # a member's result stays


def test_every_day_of_the_week_has_a_game():
    import daily
    assert len(daily.ROTA) == 7 and set(daily.ROTA) == set(daily.GAMES)
    assert all(a != b for a, b in zip(daily.ROTA[:-1], daily.ROTA[1:])) and date(2026, 12, 28).weekday() == 0
    for game in daily.GAMES.values():
        assert all(callable(getattr(game, f)) for f in ('make', 'about', 'begin', 'catch_up', 'act', 'view', 'kernels', 'score', 'said')) and game.LABEL and game.BLURB


def test_its_picture_and_its_card(club, monkeypatch):
    """A signed address in Discord; and what the channel sees of somebody's, only once they've finished."""
    import poll_sheets
    ask = lambda **k: client().post('/api/internal/daily', json={'group_id': 1, 'discord_user_id': '6600', **k}, headers=H).json
    card = lambda who='6600', day=None, group=1: client().get('/api/internal/daily/card', headers=H, query_string={
        'group_id': group, 'member': who, 'day': day or got['puzzle']['day'], 'public': '1'})
    got = ask(start=True)
    assert re.fullmatch(r'/api/poll-sheets/y\d{8}\.mffff-\w{16}-\w{20}\.jpg', got['sheet'])
    monkeypatch.setattr(poll_sheets, '_fetched', lambda urls: {})
    r = client().get(got['sheet'])
    assert r.status_code == 200 and r.mimetype == 'image/jpeg'
    assert client().get(got['sheet'].replace('mffff', 'mfff0')).status_code == 404                  # changed by hand
    assert card().status_code == 404
    for _, four in GROUPS[:3]:
        got = ask(pick=four)
    assert got['sheet'] is None and card().json == {'name': 'Ana', 'label': 'Four reels', 'blurb': got['puzzle']['blurb'], 'day': got['puzzle']['day'], 'today': True,
                                                    'said': 'found all four groups with no mistakes'}
    assert [card(who).status_code for who in ('6601', '6603', '999')] == [404] * 3 and card(day='2020-01-01').status_code == card(day='nonsense').status_code == 404


def test_two_presses_at_once_are_one(club):
    """Sent together, both see the same place: only the first counts."""
    import daily
    import quizzes
    from app import app, db, DailyPlay, DailyPuzzle, Group, User
    ana = client(club['Ana'])
    move(ana, start=True)
    with app.app_context():
        play, user, group = DailyPlay.query.one(), db.session.get(User, club['Ana']), db.session.get(Group, 1)
        state, was = json.loads(db.session.get(DailyPuzzle, daily.today()).state_json), play.state_json
        other = json.dumps({**json.loads(was), 'missed': 1})
        DailyPlay.query.update({'state_json': other}, synchronize_session=False)                     # the other one's in, since this one looked
        assert not daily._keep(play, daily.four_reels, state, {**json.loads(was), 'found': [0, 1, 2, 3]}, True, group, user)
        db.session.expire_all()
        assert (play.status, play.earned, play.state_json) == ('open', 0, other) and quizzes.STALE


def test_a_club_that_goes_leaves_people_their_results(club):
    import references
    from app import app, db, DailyPlay, Group
    with app.app_context():
        db.session.get(Group, club['other']).puzzle_enabled = True
        db.session.commit()
    play(client(club['Cy']), club['other'])
    with app.app_context():
        references.delete_club(db.session.get(Group, club['other']))
        db.session.commit()
        assert [(p.user_id, p.group_id, p.status, p.earned) for p in DailyPlay.query.all()] == [(club['Cy'], None, 'done', 0)]      # (the kernels were the club's)


def test_visitors_have_a_ceiling_and_members_dont(club, monkeypatch):
    import visitors
    monkeypatch.setattr(visitors, 'A_DAY', 1)
    first, second = client(), client()
    assert move(first, None, start=True).status_code == 200
    r = move(second, None, start=True)
    assert r.status_code == 400 and r.json['error'] == visitors.FULL
    assert move(first, None, pick=[1, 2, 3, 4]).status_code == move(client(club['Ana']), start=True).status_code == 200      # whoever's begun goes on


def test_a_puzzle_that_cant_come_along_doesnt_stop_a_sign_in(club, monkeypatch):
    import daily
    c = client()
    play(c, None)

    def broken(user, visitor):
        raise OSError('database is locked')
    monkeypatch.setattr(daily, 'claim', broken)
    code = client().post('/api/internal/site-link', json={'discord_user_id': '6600'}, headers=H).json['code']
    assert c.post('/api/auth/from-discord', json={'token': code, 'go': True}).status_code == 200
    assert c.get('/api/auth/me').json['user']['name'] == 'Ana'


def test_nobody_else_makes_one_thats_being_made(club, monkeypatch):
    """Whoever asks meanwhile hears there's none yet, and doesn't start on it too."""
    import daily
    from app import app, db
    asked, day = [], daily.today() + timedelta(days=1)

    class Slow:
        LABEL, BLURB, about = 'Slow', '', staticmethod(lambda state: [])

        @staticmethod
        def make(day, rng, avoid):
            asked.append(daily.puzzle(day))                     # somebody asks while it's being made
            return {'n': 1}
    monkeypatch.setattr(daily, 'GAMES', {k: Slow for k in daily.GAMES})
    monkeypatch.setattr(daily, '_failed', {})
    with app.app_context():
        assert daily.puzzle(day).state_json and asked == [None] and daily._failed == {}
        assert daily.puzzle(day) and len(asked) == 1
