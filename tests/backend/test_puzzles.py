"""The day's puzzle (puzzles.py): one a day for everybody, played once, paid once in the club it's played in, and how everyone did."""
import json
import re
from datetime import date, timedelta

import pytest

from helpers import H, client, setup_db, todays_puzzle

GROUPS = [['Directed by Ada', [1, 2, 3, 4]], ['With Bo', [5, 6, 7, 8]], ['A heist', [9, 10, 11, 12]], ['Ghosts', [13, 14, 15, 16]]]
PUZZLE = {'films': {str(i): {'id': i, 'title': f'Film {i}', 'year': 1990 + i, 'poster_url': None} for i in range(1, 17)}, 'tiles': list(range(1, 17)),
          'groups': [{'key': f'about:{n}', 'name': n, 'films': f} for n, f in GROUPS]}


@pytest.fixture
def club(monkeypatch):
    """Home club, puzzle on: Ana and Bo play, Vi's read-only. Cy's in a club of their own with it off. Nia's in none."""
    import puzzles
    import visitors
    from app import app, db, Puzzle, Group, GroupMembership, User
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
        db.session.add(Puzzle(day=puzzles.today(), kind='four_reels', state_json=json.dumps(PUZZLE)))
        todays_puzzle('four_reels')
        db.session.commit()
        return {**{n: u.id for n, u in people.items()}, 'other': other.id, 'slug': home.slug}


def look(c, group=1):
    return c.get('/api/puzzle', query_string={'group_id': group} if group else {})


def move(c, group=1, **data):
    return c.post('/api/puzzle', json={**({'group_id': group} if group else {}), **data})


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
    from app import app, PuzzlePlay
    ana = client(club['Ana'])
    p = play(ana, wrong=1)
    assert p['play']['done'] and p['play']['earned'] == 4 and p['play']['said'] == 'found all four groups with one mistake' and p['results']['streak'] == 1
    assert move(ana, pick=[1, 2, 3, 4]).json['puzzle']['play']['earned'] == 4 and look(client(club['Ana'])).json['puzzle']['play']['done']
    k = ana.get('/api/kernels', query_string={'group_id': 1}).json
    assert k['games'] == 4 and k['kernels'] == 14
    with app.app_context():
        assert PuzzlePlay.query.count() == 1


def test_something_to_send_once_its_over(club):
    ana = client(club['Ana'])
    assert 'send' not in move(ana, start=True).json['puzzle']['play']
    send = play(ana, wrong=2)['play']['send']
    assert send['marks'] == '🍅🍅🎞️🎞️🎞️🎞️' and send['said'] == 'Found all four groups with 2 mistakes' and send['title'].startswith('Four reels, ') and send['path'] == '/play/puzzles'
    assert not any(w in json.dumps(send) for w in ('Ada', 'heist', 'Film 1', 'Ana'))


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
    import puzzles
    monkeypatch.setattr(puzzles, 'ENOUGH_PLAYED', 2)
    first = play(client(club['Bo']), wrong=2)
    assert first['results']['everyone'] is None                                                     # hardly anybody yet
    play(client(), None, wrong=3), play(client(), None)
    r = play(client(club['Ana']), wrong=1)['results']
    assert r['everyone'] == {'others': 3, 'beat': 67} and [(x['user']['name'], x['you']) for x in r['club']] == [('Ana', True), ('Bo', False)]
    assert 'email' not in json.dumps(r) and look(client(club['Adm'])).json['puzzle']['results'] is None      # and nobody hears how it went before they've played
    assert play(client(club['Nia']), None)['results']['club'] == []


def test_playing_first_and_signing_in_after(club):
    """The result comes along; it isn't paid for."""
    from app import app, PuzzlePlay
    c = client()
    play(c, None)
    code = client().post('/api/internal/site-link', json={'discord_user_id': '6600'}, headers=H).json['code']
    assert c.post('/api/auth/from-discord', json={'token': code, 'go': True}).status_code == 200
    p = look(c).json['puzzle']
    assert p['play']['done'] and p['play']['earned'] == 0 and p['results']['streak'] == 1
    with app.app_context():
        assert [(r.user_id, r.visitor) for r in PuzzlePlay.query.all()] == [(club['Ana'], None)]
    d = client()                                                                                    # somebody who's played already keeps their own
    play(d, None, wrong=3)
    code = client().post('/api/internal/site-link', json={'discord_user_id': '6600'}, headers=H).json['code']
    d.post('/api/auth/from-discord', json={'token': code, 'go': True})
    assert look(d).json['puzzle']['play']['said'] == 'found all four groups with no mistakes'


def test_in_discord_its_the_same_one(club):
    ask = lambda who, **k: client().post('/api/internal/puzzle', json={'group_id': 1, 'discord_user_id': who, **k}, headers=H)
    ask('6600', start=True)
    assert ask('6600', pick=[1, 2, 3, 4]).json['puzzle']['play']['last'] == 'found'
    assert len(look(client(club['Ana'])).json['puzzle']['play']['tiles']) == 12
    got = client().get('/api/internal/puzzle', query_string={'group_id': 1, 'discord_user_id': '6600'}, headers=H).json['puzzle']
    assert got['play']['groups'][0]['name'] == 'Directed by Ada'


def test_its_on_plays_list_until_its_done(club):
    ana = client(club['Ana'])
    plays = lambda: ana.get('/api/play', query_string={'group_id': 1}).json
    before = plays()
    assert before['puzzle'] == {'label': 'Four reels', 'done': False, 'begun': False} and any(p['key'] == 'puzzle' and p['left'] == 5 for p in before['kernels']['today']['parts'])
    play(ana)
    after = plays()
    assert after['puzzle']['done'] and after['todo'] == before['todo'] - 1 and not any(p['key'] == 'puzzle' for p in after['kernels']['today']['parts'])


def test_an_organizer_turns_it_on(club):
    adm = client(club['Adm'])
    assert adm.put(f"/api/groups/{club['slug']}", json={'puzzle_enabled': False}).json['puzzle_enabled'] is False
    assert look(client(club['Ana'])).status_code == 404 and client(club['Ana']).get('/api/play', query_string={'group_id': 1}).json['puzzle'] is None


def test_a_new_day_a_new_one_and_what_goes(club, monkeypatch):
    """Made ahead, about somebody else each time; one that can't be made gives way; the old ones go."""
    import puzzles
    from app import app, db, PuzzlePlay, Puzzle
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
    monkeypatch.setattr(puzzles, 'GAMES', {'four_reels': Game('four_reels', 'raises'), 'deep_cuts': Game('deep_cuts', None), 'run': Game('run')})
    monkeypatch.setattr(puzzles.rotation, 'turns', lambda group, day: ['four_reels', 'deep_cuts', 'run'])
    monkeypatch.setattr(puzzles, '_failed', {})
    monkeypatch.setattr(puzzles, 'UNSEEN', 0)
    monkeypatch.setattr(puzzles, 'STOCK', 0)                                                         # (the day's only)
    days = puzzles.stock
    with app.app_context():
        assert days() == 1 and days() == 0                                          # today's is there; tomorrow's is made, once
        assert puzzles._days(None, puzzles.today() + timedelta(days=1)).kind == 'run' and made[-1][0] == 'run'
        puzzles.puzzle(puzzles.today() + timedelta(days=2))
        assert made[-1][0] == 'run' and made[-1][2]                                               # and knows what the last was about
        real = puzzles.today
        monkeypatch.setattr(puzzles, 'today', lambda group=None: real() + timedelta(days=95))
        days(), puzzles.tidy()
        assert PuzzlePlay.query.count() == 1 and Puzzle.query.filter(Puzzle.day <= real() + timedelta(days=4)).count() == 0      # a member's result stays


def test_every_day_of_the_week_has_a_game():
    import puzzles
    from rotation import ROTA
    assert len(ROTA) == 7 and set(ROTA) == set(puzzles.GAMES)
    assert all(a != b for a, b in zip(ROTA[:-1], ROTA[1:])) and date(2026, 12, 28).weekday() == 0
    for game in puzzles.GAMES.values():
        assert all(callable(getattr(game, f)) for f in ('make', 'about', 'begin', 'catch_up', 'act', 'view', 'kernels', 'score', 'said')) and game.LABEL and game.BLURB


def test_its_picture_and_its_card(club, monkeypatch):
    """A signed address in Discord; and what the channel sees of somebody's, only once they've finished."""
    import poll_sheets
    ask = lambda **k: client().post('/api/internal/puzzle', json={'group_id': 1, 'discord_user_id': '6600', **k}, headers=H).json
    card = lambda play=None, group=1: client().get('/api/internal/puzzle/card', headers=H, query_string={
        'group_id': group, 'play': play or got['puzzle']['play']['id'], 'public': '1'})
    got = ask(start=True)
    assert re.fullmatch(r'/api/poll-sheets/y\d+\.mffff-\w{16}-\w{20}\.jpg', got['sheet'])
    monkeypatch.setattr(poll_sheets, '_fetched', lambda urls: {})
    r = client().get(got['sheet'])
    assert r.status_code == 200 and r.mimetype == 'image/jpeg'
    assert client().get(got['sheet'].replace('mffff', 'mfff0')).status_code == 404                  # changed by hand
    assert card().status_code == 404
    for _, four in GROUPS[:3]:
        got = ask(pick=four)
    assert got['sheet'] is None and card().json == {'name': 'Ana', 'kind': 'four_reels', 'label': 'Four reels', 'day': got['puzzle']['day'], 'said': 'found all four groups with no mistakes', 'marks': '🎞️🎞️🎞️🎞️'}
    assert card('nonsense').status_code == card(group=club['other']).status_code == 404              # (another club's isn't told)


def test_two_presses_at_once_are_one(club):
    """Sent together, both see the same place: only the first counts."""
    import puzzles
    import quizzes
    from app import app, db, PuzzlePlay, Puzzle, Group, User
    ana = client(club['Ana'])
    move(ana, start=True)
    with app.app_context():
        play, user, group = PuzzlePlay.query.one(), db.session.get(User, club['Ana']), db.session.get(Group, 1)
        state, was = json.loads(puzzles._of(puzzles.today(), 'four_reels').state_json), play.state_json
        other = json.dumps({**json.loads(was), 'missed': 1})
        PuzzlePlay.query.update({'state_json': other}, synchronize_session=False)                     # the other one's in, since this one looked
        assert not puzzles._keep(play, puzzles.four_reels, state, {**json.loads(was), 'found': [0, 1, 2, 3]}, True, group, user)
        db.session.expire_all()
        assert (play.status, play.earned, play.state_json) == ('open', 0, other) and quizzes.STALE


def test_a_club_that_goes_leaves_people_their_results(club):
    import references
    from app import app, db, PuzzlePlay, Group
    with app.app_context():
        db.session.get(Group, club['other']).puzzle_enabled = True
        db.session.commit()
    play(client(club['Cy']), club['other'])
    with app.app_context():
        references.delete_club(db.session.get(Group, club['other']))
        db.session.commit()
        assert [(p.user_id, p.group_id, p.status, p.earned) for p in PuzzlePlay.query.all()] == [(club['Cy'], None, 'done', 0)]      # (the kernels were the club's)


def test_visitors_have_a_ceiling_and_members_dont(club, monkeypatch):
    import visitors
    monkeypatch.setattr(visitors, 'A_DAY', 1)
    first, second = client(), client()
    assert move(first, None, start=True).status_code == 200
    r = move(second, None, start=True)
    assert r.status_code == 400 and r.json['error'] == visitors.FULL
    assert move(first, None, pick=[1, 2, 3, 4]).status_code == move(client(club['Ana']), start=True).status_code == 200      # whoever's begun goes on


def test_a_puzzle_that_cant_come_along_doesnt_stop_a_sign_in(club, monkeypatch):
    import puzzles
    c = client()
    play(c, None)

    def broken(user, visitor):
        raise OSError('database is locked')
    monkeypatch.setattr(puzzles, 'claim', broken)
    code = client().post('/api/internal/site-link', json={'discord_user_id': '6600'}, headers=H).json['code']
    assert c.post('/api/auth/from-discord', json={'token': code, 'go': True}).status_code == 200
    assert c.get('/api/auth/me').json['user']['name'] == 'Ana'


def test_nobody_else_makes_one_thats_being_made(club, monkeypatch):
    """Whoever asks meanwhile hears there's none yet, and doesn't start on it too."""
    import puzzles
    from app import app, db
    asked, day = [], puzzles.today() + timedelta(days=1)

    class Slow:
        LABEL, BLURB, about = 'Slow', '', staticmethod(lambda state: [])

        @staticmethod
        def make(day, rng, avoid):
            asked.append(puzzles.puzzle(day))                     # somebody asks while it's being made
            return {'n': 1}
    monkeypatch.setattr(puzzles, 'GAMES', {k: Slow for k in puzzles.GAMES})
    monkeypatch.setattr(puzzles, '_failed', {})
    with app.app_context():
        assert puzzles.puzzle(day).state_json and asked == [None] and puzzles._failed == {}
        assert puzzles.puzzle(day) and len(asked) == 1


# ─── Any time ─────────────────────────────────────────────────────────────────

@pytest.fixture
def ready(club):
    """Three of Four reels in stock, the answers in the same places, and yesterday's of the day's that everybody's done with."""
    import puzzles
    from app import app, db, Puzzle
    with app.app_context():
        for n in range(3):
            db.session.add(Puzzle(kind='four_reels', state_json=json.dumps(PUZZLE)))
        db.session.add(Puzzle(kind='run', state_json='{}'))
        db.session.commit()
    return club


def any_time(c, group=1, **data):
    return c.post('/api/puzzle', json={'group_id': group, 'game': 'four_reels', **data} if group else {'game': 'four_reels', **data})


def solve(c, group=1, wrong=0):
    for n in range(wrong):
        any_time(c, group, pick=[1, 2, 5 + n, 9])
    for _, four in GROUPS[:3]:
        r = any_time(c, group, pick=four)
    return r.json['puzzle']


def which(c, user):
    """The puzzle they're in the middle of."""
    from app import app, PuzzlePlay
    with app.app_context():
        return PuzzlePlay.query.filter_by(user_id=user, daily=False, status='open').one().puzzle_id


def test_every_game_any_time(ready):
    ana = client(ready['Ana'])
    got = ana.get('/api/puzzles', query_string={'group_id': 1}).json
    assert [g['kind'] for g in got['games']] == ['deep_cuts', 'four_reels', 'run', 'grid', 'connect', 'marquee', 'timeline'] and got['left'] == 5 and not any(g['open'] for g in got['games'])
    assert ana.get('/api/puzzle', query_string={'group_id': 1, 'game': 'four_reels'}).json['puzzle']['play'] is None
    p = any_time(ana, start=True).json['puzzle']
    assert p['day'] is None and p['play'] and len(p['play']['tiles']) == 16 and p['most'] == 5
    assert any_time(ana, start=True).json['puzzle']['play']['id'] == p['play']['id']                # where they were
    assert next(g for g in ana.get('/api/puzzles', query_string={'group_id': 1}).json['games'] if g['open'])['kind'] == 'four_reels'
    p = solve(ana, wrong=1)
    assert p['play']['done'] and p['play']['earned'] == 4 and p['results'] == {'everyone': None, 'club': [], 'streak': None}
    assert any_time(ana, pick=[1, 2, 3, 4]).status_code == 400                                      # over: another's a start away
    assert look(ana).json['puzzle']['play'] is None                                                 # and the day's is still to play


def test_a_new_one_instead_and_never_the_same_twice(ready, monkeypatch):
    import puzzles
    ana, had = client(ready['Ana']), []
    any_time(ana, start=True)
    had.append(which(ana, ready['Ana']))
    old = any_time(ana, start=True).json['puzzle']['play']
    for _ in range(2):
        assert any_time(ana, new=True).status_code == 200
        had.append(which(ana, ready['Ana']))
    assert len(set(had)) == 3
    r = any_time(ana, pick=[1, 2, 3, 4], turn=old['turn'])
    assert r.status_code == 409                                                                     # an old screen's button isn't a move in the new one
    from app import app, PuzzlePlay
    with app.app_context():
        assert sorted(p.status for p in PuzzlePlay.query.all()) == ['left', 'left', 'open'] and not sum(p.earned for p in PuzzlePlay.query.all())
    made = []
    monkeypatch.setattr(puzzles, '_failed', {})
    monkeypatch.setattr(puzzles.four_reels, 'make', lambda day, rng, avoid: made.append(avoid) or PUZZLE)
    any_time(ana, new=True)                                                                         # she's had them all: one's made
    assert made == [{'about:Directed by Ada', 'about:With Bo', 'about:A heist', 'about:Ghosts'}] and which(ana, ready['Ana']) not in had
    monkeypatch.setattr(puzzles.four_reels, 'make', lambda *a: None)
    at = which(ana, ready['Ana'])
    r = any_time(ana, new=True)
    assert r.status_code == 400 and r.json['error'] == puzzles.OUT
    with app.app_context():
        assert which(ana, ready['Ana']) == at and PuzzlePlay.query.filter_by(status='open').count() == 1      # and she keeps the one she's in


def test_five_a_day_from_all_of_them(ready):
    ana = client(ready['Ana'])
    earned = []
    for wrong in (2, 1, 0):
        any_time(ana, start=True)
        earned.append(solve(ana, wrong=wrong)['play']['earned'])
    assert earned == [3, 2, 0]
    assert ana.get('/api/puzzles', query_string={'group_id': 1}).json['left'] == 0
    parts = {p['key']: p['left'] for p in ana.get('/api/kernels', query_string={'group_id': 1}).json['today']['parts']}
    assert parts['puzzle'] == 5 and 'puzzles' not in parts                                          # the day's has its own five
    assert play(ana)['play']['earned'] == 5 and ana.get('/api/kernels', query_string={'group_id': 1}).json['games'] == 10


def test_visitors_play_what_there_is(ready):
    """Nothing's made for them, and nothing's paid."""
    import puzzles
    c = client()
    for _ in range(3):
        any_time(c, None, new=True)
        assert solve(c, None)['play']['earned'] == 0
    r = any_time(c, None, start=True)
    assert r.status_code == 400 and r.json['error'] == puzzles.OUT
    assert c.get('/api/puzzles').json['left'] == 0 and any_time(client(), None, game='chess', start=True).status_code == 400


def test_the_stock_and_yesterdays(club, monkeypatch):
    """So many of each game, more of one somebody's quick with, today's never among them, and what's too old goes but the results stay."""
    import puzzles
    from app import app, db, Puzzle, PuzzlePlay
    made = []

    class Game:
        LABEL, BLURB, about = 'Made up', '', staticmethod(lambda state: [str(state.get('n'))])

        @staticmethod
        def make(day, rng, avoid):
            made.append(set(avoid))
            return {'n': len(made)}
    monkeypatch.setattr(puzzles, 'GAMES', {'four_reels': Game})
    monkeypatch.setattr(puzzles.rotation, 'turns', lambda group, day: ['four_reels'])
    monkeypatch.setattr(puzzles, '_failed', {})
    monkeypatch.setattr(puzzles, 'STOCK', 3)
    with app.app_context():
        assert puzzles.stock() == 1 + 3 and puzzles.stock() == 0 and all(made[2:])                  # tomorrow's, and three; about something else each time
        assert puzzles._ready('four_reels').count() == 3                                            # (today's and tomorrow's aren't anybody's any time)
        real, had = puzzles.today, [p.id for p in puzzles._ready('four_reels')]
        for i in had:
            db.session.add(PuzzlePlay(id=f'x{i}', puzzle_id=i, kind='four_reels', day=real(), user_id=club['Ana'], state_json='{}', status='done', earned=2))
        db.session.commit()
        assert puzzles.stock() == puzzles.UNSEEN and puzzles._not_had('four_reels', type('U', (), {'id': club['Ana']}), None).count() == puzzles.UNSEEN
        monkeypatch.setattr(puzzles, 'today', lambda group=None: real() + timedelta(days=3))
        assert Puzzle.query.filter_by(day=real()).one() in puzzles._ready('four_reels').all()        # once its day's well over, it joins them
        monkeypatch.setattr(puzzles, 'today', lambda group=None: real() + timedelta(days=95))
        puzzles.tidy()
        assert Puzzle.query.count() == 0 and [(p.puzzle_id, p.earned) for p in PuzzlePlay.query.filter_by(user_id=club['Ana'])] == [(None, 2)] * 3


def test_two_new_ones_pressed_at_once_are_one(ready):
    """The second press finds the first one's."""
    import puzzles
    from app import app, db, Group, PuzzlePlay, User
    with app.app_context():
        user, group = db.session.get(User, ready['Ana']), db.session.get(Group, 1)
        first, _ = puzzles.move({'game': 'four_reels', 'start': True}, user, group=group)
        again, _ = puzzles.move({'game': 'four_reels', 'start': True}, user, group=group)
        assert first['play']['id'] == again['play']['id'] and PuzzlePlay.query.count() == 1


def test_titles_as_theyre_typed(club, monkeypatch):
    """TMDB's, for whoever's typing, with nothing to do with the puzzle; and one picked from them is that film."""
    import enrich
    asked = []
    monkeypatch.setattr(enrich, 'tmdb_search_list', lambda q, limit=8: asked.append(q) or [{'tmdb_id': 949, 'title': 'Heat', 'year': 1995, 'poster_url': '/h.jpg'}, {'tmdb_id': 1, 'title': '', 'year': None, 'poster_url': None}])
    __import__('app')._tmdb_cache.clear()
    want = [{'id': 949, 'title': 'Heat', 'year': 1995, 'poster_url': '/h.jpg'}]
    for c in (client(), client(club['Ana'])):
        assert c.get('/api/puzzle/titles', query_string={'q': ' hea  t'}).json['titles'] == want
    assert asked == ['hea t'] and client().get('/api/puzzle/titles', query_string={'q': 'h'}).json['titles'] == []          # (kept, so it's asked once; and not for a letter)
    assert client().get('/api/internal/puzzle/titles', query_string={'q': 'hea t', 'who': '5'}, headers=H).json['titles'] == want
    monkeypatch.setenv('OPEN_GAMES', 'off')
    assert client().get('/api/puzzle/titles', query_string={'q': 'heat'}).json['titles'] == []


def test_the_films_people_know_come_first(club, monkeypatch):
    """By how many know them: those that start that way, those with it further in, and then the rest TMDB has."""
    import enrich
    import puzzles
    from app import app, db, PoolFilm
    __import__('app')._tmdb_cache.clear()
    monkeypatch.setattr(enrich, 'tmdb_search_list', lambda q, limit=8: [{'tmdb_id': 3, 'title': 'City of God', 'year': 2002, 'poster_url': None}, {'tmdb_id': 77, 'title': 'God Who', 'year': 2025, 'poster_url': None}])
    with app.app_context():
        PoolFilm.query.delete()
        db.session.add_all([PoolFilm(tmdb_id=i, title=t, year=y, vote_count=v) for i, t, y, v in ((1, 'Godzilla', 2014, 900), (2, 'The Godfather', 1972, 20000), (3, 'City of God', 2002, 9000), (4, 'Ungodly', 1990, 99999))])
        db.session.commit()
        assert [f['title'] for f in puzzles.titles('god', 'x')] == ['The Godfather', 'Godzilla', 'City of God', 'God Who']
        assert puzzles.titles('!!', 'x') == []


def test_one_begun_before_midnight_counts_on_the_day_its_finished(ready, monkeypatch):
    """However many are left open overnight, a day pays its five and no more."""
    import puzzles
    from app import app, PuzzlePlay
    ana, now = client(ready['Ana']), puzzles.today()

    def finish():
        for _, four in GROUPS[:3]:
            r = any_time(ana, pick=four)
        return r.json['puzzle']['play']['earned']
    any_time(ana, start=True)
    assert finish() == 5
    any_time(ana, start=True)                                                                       # begun, and left open
    monkeypatch.setattr(puzzles, 'today', lambda group=None: now + timedelta(days=1))
    assert finish() == 5                                                                            # tomorrow's five
    any_time(ana, start=True)
    assert finish() == 0
    with app.app_context():
        assert sorted((p.day - now).days for p in PuzzlePlay.query.filter_by(status='done')) == [0, 1, 1]
    assert ana.get('/api/kernels?group_id=1').json['games'] == 10


def test_puzzles_are_only_made_to_order_for_a_clubs_members(ready, monkeypatch):
    """A stranger's guest profile gets what's in stock, and only so many goes from one place, like a visitor; a member so many an hour."""
    import puzzles
    import visitors
    made = []
    monkeypatch.setattr(puzzles, '_failed', {})
    monkeypatch.setattr(puzzles.four_reels, 'make', lambda *a: made.append(1) or PUZZLE)
    guest = client()
    assert guest.post('/api/auth/guest').status_code == 201
    said = [any_time(guest, None, new=True) for _ in range(6)]
    assert [r.status_code for r in said[:3]] == [200] * 3 and said[-1].json['error'] == puzzles.OUT and not made
    monkeypatch.setattr(puzzles, 'MADE_AN_HOUR', 2)
    ana = client(ready['Ana'])
    codes = [any_time(ana, new=True).status_code for _ in range(8)]
    assert len(made) == 2 and codes[-1] == 400
    monkeypatch.setattr(visitors, 'LIMIT', 0)
    assert any_time(guest, None, new=True).status_code == 429 and any_time(ana, start=True).status_code == 200


def test_titles_have_a_limit_too(ready, monkeypatch):
    import enrich
    import puzzles
    monkeypatch.setattr(enrich, 'tmdb_search_list', lambda q, limit=8: [{'tmdb_id': 3, 'title': 'City of God', 'year': 2002, 'poster_url': None}])
    monkeypatch.setattr(puzzles, 'ASKED', 2)
    c = client()
    assert [len(c.get(f'/api/puzzle/titles?q=limit{i}').json['titles']) for i in range(4)] == [1, 1, 0, 0]


def test_two_accounts_that_both_played_one_keep_the_better(ready):
    import accounts
    from app import app, db, PuzzlePlay, User
    for who, wrong in (('Ana', 4), ('Bo', 0)):
        c = client(ready[who])
        move(c, 1, start=True)
        for n in range(wrong):
            move(c, 1, pick=[1, 2, 5 + n, 9])
        for _, four in GROUPS[:3] if not wrong else ():
            move(c, 1, pick=four)
    with app.app_context():
        accounts.merge(db.session.get(User, ready['Ana']), db.session.get(User, ready['Bo']))
        db.session.commit()
        only = PuzzlePlay.query.filter_by(daily=True).one()
        assert (only.user_id, only.earned, only.status) == (ready['Ana'], 5, 'done')
