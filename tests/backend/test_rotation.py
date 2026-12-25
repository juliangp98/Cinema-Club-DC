"""What comes up each day (rotation.py): the day's puzzle's games and their order, and the kinds the question of the day is asked from."""
import json
from collections import Counter
from datetime import date, timedelta

import pytest

from helpers import H, client, setup_db

MONDAY = date(2026, 12, 28)
STATE = {'films': {}, 'tiles': [], 'groups': []}


@pytest.fixture
def club(monkeypatch):
    """The home club (Adm its admin, Org an organizer, Ana a member) and another with its own admin, puzzles on in both. Every game can be made."""
    import puzzles
    from app import app, db, BotSetting, Group, GroupMembership, Puzzle, PuzzlePlay, User
    setup_db()
    monkeypatch.setattr(puzzles, '_failed', {})
    monkeypatch.setattr(puzzles, 'today', lambda group=None: MONDAY)
    for game in puzzles.GAMES.values():
        monkeypatch.setattr(game, 'make', lambda day, rng, avoid, game=game: {'made': game.LABEL})
        monkeypatch.setattr(game, 'about', lambda state: [])
    with app.app_context():
        PuzzlePlay.query.delete()
        Puzzle.query.delete()
        BotSetting.query.filter(BotSetting.key.like('no_puzzle:%')).delete(synchronize_session=False)
        people = {n: User(name=n, email=f'{n}@rota.test'.lower(), is_active=True, discord_user_id=f'770{i}') for i, n in enumerate(('Adm', 'Org', 'Ana', 'Zed'))}
        other = Group(name='Other', slug='other-rota', is_public=False, puzzle_enabled=True, trivia_enabled=True)
        db.session.add_all([*people.values(), other])
        db.session.flush()
        for n, g, role in (('Adm', 1, 'admin'), ('Org', 1, 'organizer'), ('Ana', 1, 'member'), ('Zed', other.id, 'admin')):
            db.session.add(GroupMembership(user_id=people[n].id, group_id=g, status='active', role=role))
        home = db.session.get(Group, 1)
        home.puzzle_enabled, home.rotation_json = True, None
        db.session.commit()
        yield {**{n: u.id for n, u in people.items()}, 'slug': home.slug, 'other': other.id}


def home():
    from app import db, Group
    return db.session.get(Group, 1)


def put(c, who='Adm', **rotation):
    return client(c[who]).put(f"/api/groups/{c['slug']}", json={'rotation': rotation})


def week(start=MONDAY, days=7, group=None):
    import rotation
    return [rotation.turns(group or home(), start + timedelta(days=n))[0] for n in range(days)]


# ─── The day's puzzle ─────────────────────────────────────────────────────────

def test_to_start_with_each_game_has_its_weekday(club):
    import rotation
    assert week() == list(rotation.ROTA) and week(MONDAY + timedelta(days=70)) == list(rotation.ROTA)
    got = client(club['Org']).get(f"/api/groups/{club['slug']}/rotation").json
    assert [p['on'] for p in got['puzzles']] == [True] * 7 and not got['shuffled'] and all(k['on'] for k in got['kinds'])
    assert [d['label'] for d in got['coming']] == ['Four reels', 'Ten in a row', 'The grid', 'Connect two films', 'Marquee', 'Timeline', 'Deep cuts']


def test_a_game_left_out_gives_its_day_to_the_others(club):
    assert put(club, puzzles=['deep_cuts', 'grid', 'connect', 'timeline']).status_code == 200
    seen = Counter()
    for n in range(1, 9):
        now = week(MONDAY + timedelta(days=7 * n))
        assert (now[0], now[3], now[4], now[6]) == ('deep_cuts', 'grid', 'connect', 'timeline')                # whoever's in keeps its own
        assert not any(a == b for a, b in zip(now, now[1:])), now
        seen.update((now[1], now[2], now[5]))
    assert set(seen) == {'deep_cuts', 'grid', 'connect', 'timeline'}                                            # and nobody gets all the days that are going


@pytest.mark.parametrize('games', [7, 5, 3, 2, 1])
def test_shuffled_is_every_game_once_and_never_twice_running(club, games):
    import rotation
    assert put(club, puzzles=list(rotation.ROTA[:games]), shuffled=True).status_code == 200
    days = week(MONDAY + timedelta(days=1), 210)
    assert set(days) == set(rotation.ROTA[:games]) and max(Counter(days).values()) - min(Counter(days).values()) <= 2
    assert games == 1 or not any(a == b for a, b in zip(days, days[1:]))
    if games > 3:
        assert len({tuple(days[n:n + 7]) for n in range(0, 210, 7)}) > 10


def test_todays_stays_and_tomorrows_changes(club):
    import puzzles
    ana = client(club['Ana'])
    look = lambda: ana.get('/api/puzzle?group_id=1').json['puzzle']['kind']
    assert look() == 'deep_cuts'
    put(club, puzzles=['marquee'])
    put(club, puzzles=['marquee', 'timeline'])                                                                  # changed their mind the same day
    assert look() == 'deep_cuts' and puzzles.waiting(__import__('app').db.session.get(__import__('app').User, club['Ana']), home())['label'] == 'Deep cuts'
    assert set(week(MONDAY + timedelta(days=1), 14)) == {'marquee', 'timeline'}
    put(club, shuffled=True)
    assert week(days=1) == ['deep_cuts'] and set(week(MONDAY + timedelta(days=1), 14)) == {'marquee', 'timeline'}


def test_two_clubs_with_the_same_game_that_day_have_the_same_one(club):
    """And whoever's in no club has the home club's."""
    from app import Puzzle
    import puzzles
    kinds = lambda: sorted(p.kind for p in Puzzle.query.filter_by(day=MONDAY + timedelta(days=1)))
    puzzles.stock()
    assert kinds() == ['four_reels']
    put(club, puzzles=['marquee'])
    puzzles.stock()
    assert kinds() == ['four_reels', 'marquee']
    from app import db, Group
    tomorrow = MONDAY + timedelta(days=1)
    assert [puzzles.puzzle(tomorrow, g).kind for g in (home(), db.session.get(Group, club['other']), None)] == ['marquee', 'four_reels', 'marquee']


def test_one_that_cant_be_made_gives_way_for_the_whole_day(club, monkeypatch):
    """First to the others that are in, and only then to one that's been left out."""
    import puzzles
    real = {k: g.make for k, g in puzzles.GAMES.items()}
    no = lambda *a, **k: None
    monkeypatch.setattr(puzzles.deep_cuts, 'make', no)
    assert puzzles.puzzle(MONDAY, home()).kind == 'four_reels'
    monkeypatch.setattr(puzzles.deep_cuts, 'make', real['deep_cuts'])
    monkeypatch.setattr(puzzles, '_failed', {})
    assert puzzles.puzzle(MONDAY, home()).kind == 'four_reels' and puzzles._days(home()).kind == 'four_reels'      # it can now, and today's is still today's
    put(club, puzzles=['grid', 'timeline'])
    for g in (puzzles.grid, puzzles.timeline):
        monkeypatch.setattr(g, 'make', no)
    assert puzzles.puzzle(MONDAY + timedelta(days=3), home()).kind == 'deep_cuts'


def test_while_ones_being_made_nobody_gets_another(club):
    import puzzles
    puzzles._making.add((MONDAY, 'deep_cuts'))
    try:
        assert puzzles.puzzle(MONDAY, home()) is None and puzzles._gone(MONDAY) == []
    finally:
        puzzles._making.clear()
    assert puzzles.puzzle(MONDAY, home()).kind == 'deep_cuts'


# ─── The question of the day ──────────────────────────────────────────────────

def test_the_question_is_asked_from_the_kinds_that_are_in(club, monkeypatch):
    import trivia
    asked = []
    monkeypatch.setattr(trivia, '_pick', lambda rng, c, kinds, lately, level, pictures: asked.append(set(kinds)) or ({'kind': 'x'} if 'lie' not in kinds else None))
    assert put(club, kinds=['lie', 'order']).status_code == 200
    trivia.make_question(home(), MONDAY)
    assert asked[0] == {'lie', 'order'} and asked[1] and not asked[0] & asked[1]                                # neither can be asked: another stands in
    asked.clear()
    trivia.make_question(home(), MONDAY, where=trivia.ANYTIME)
    assert {'lie', 'order', 'director'} <= asked[0]                                                             # anytime ones are any kind


def test_a_quiz_game_thats_off_isnt_listed_and_keeps_what_was_said(club):
    c = client(club['Adm'])
    kinds = lambda: {k['key']: k['on'] for k in c.get(f"/api/groups/{club['slug']}/rotation").json['kinds']}
    c.put(f"/api/groups/{club['slug']}", json={'quizzes': {'emoji': True}})
    assert kinds()['emoji'] is True
    put(club, kinds=[k for k in kinds() if k != 'emoji'])
    c.put(f"/api/groups/{club['slug']}", json={'quizzes': {'emoji': False}})
    assert 'emoji' not in kinds()
    put(club, kinds=[k for k in kinds() if k != 'lie'])
    c.put(f"/api/groups/{club['slug']}", json={'quizzes': {'emoji': True}})
    assert (kinds()['emoji'], kinds()['lie'], kinds()['order']) == (False, False, True)


# ─── Who, and what won't do ───────────────────────────────────────────────────

def test_who_may_and_what_wont_do(club):
    url = f"/api/groups/{club['slug']}/rotation"
    assert client(club['Ana']).get(url).status_code == 403 and put(club, 'Ana', shuffled=True).status_code == 403 and client(club['Zed']).get(url).status_code == 404
    assert put(club, 'Org', shuffled=True).status_code == 200
    for bad in ({'puzzles': []}, {'kinds': []}, {'puzzles': ['chess']}, {'puzzles': 'grid'}, {'kinds': [['lie']]}):
        assert put(club, **bad).json['error'] == 'Leave at least one in.', bad
    assert put(club, puzzles=['grid', 'chess'], shuffled='yes').status_code == 200 and json.loads(home().rotation_json)['shuffled'] is True
    assert set(json.loads(home().rotation_json)['puzzle']) == {'deep_cuts', 'four_reels', 'run', 'connect', 'marquee', 'timeline'}


def test_the_bots_menu_has_the_same(club):
    who = {'discord_user_id': '7700', 'group_id': 1}
    c = client()
    got = c.get('/api/internal/club-settings', headers=H, query_string=who).json
    assert got['may'] and len(got['rotation']['puzzles']) == 7 and got['rotation']['coming'][0]['key'] == 'four_reels'
    got = c.post('/api/internal/club-settings', headers=H, json={**who, 'rotation': {'puzzles': ['grid', 'connect'], 'shuffled': True}}).json
    assert [p['key'] for p in got['rotation']['puzzles'] if p['on']] == ['grid', 'connect'] and got['rotation']['shuffled'] is True
    r = c.post('/api/internal/club-settings', headers=H, json={**who, 'rotation': {'kinds': []}})
    assert r.status_code == 400 and r.json['error'] == 'Leave at least one in.'
