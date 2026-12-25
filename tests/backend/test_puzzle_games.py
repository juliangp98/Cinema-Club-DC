"""The day's puzzles by themselves (deep_cuts.py, four_reels.py, daily_run.py) and which film somebody typed (answers.py)."""
import json
import random
from datetime import datetime, timedelta

import pytest

from helpers import setup_db

NOW = datetime(2026, 12, 28, 12)
film = lambda *names, year=2000, **k: {'names': list(names), 'year': year, **k}


# ─── What somebody typed ──────────────────────────────────────────────────────

SHELF = [film('The Hunger Games: Mockingjay - Part 1', year=2014), film("Muriel's Wedding", year=1994), film('Hereditary', year=2018), film('Little Miss Sunshine', year=2006),
         film('Shaft', year=2000), film('Shaft', year=2019), film('Amélie', 'Le Fabuleux Destin d’Amélie Poulain', year=2001), film('Se7en', year=1995, also=['Seven']), film('Rocky II', year=1979),
         film('Rocky III', year=1982), film('Knives Out', year=2019), film('Heat', year=1995), film('Fast & Furious', year=2009), film('8½', year=1963), film('Rocky V', year=1990),
         film('Avengers: Infinity War', year=2018, votes=30000, also=['Avengers 3']), film('Alien: Covenant', year=2017), film("Ocean's Eleven", year=2001), film('The Godfather Part II', year=1974),
         film('Harry Potter and the Goblet of Fire', year=2005), film('Harry Potter and the Deathly Hallows: Part 1', year=2010, votes=18000), film('Harry Potter and the Deathly Hallows: Part 2', year=2011, votes=20000),
         film('Romeo + Juliet', year=1996), film('Batman v Superman: Dawn of Justice', year=2016), film('Dune: Part Two', year=2024), film('Fear and Loathing in Las Vegas', year=1998),
         film('Dr. Strangelove or: How I Learned to Stop Worrying and Love the Bomb', year=1964), film("Pirates of the Caribbean: Dead Man's Chest", year=2006), film('21 Jump Street', year=2012),
         film('Mission: Impossible - Ghost Protocol', year=2011), film('Argo', year=2012), film('Top Gun: Maverick', year=2022), film('F9', year=2021, also=['Fast 9', 'F9: The Fast Saga']), film('X-Men', year=2000),
         film('Blade Runner 2049', year=2017), film('The Rock', year=1996), film('Birdman or (The Unexpected Virtue of Ignorance)', year=2014)]
OTHERS = [('Alien', 1979), ('Fargo', 1996), ('The Mission', 1986), ('Rocky', 1976), ('Dune', 1984), ('Maverick', 1994), ('Little Women', 2019), ('Little Shop of Horrors', 1986), ('The Exorcist', 1973), ('Batman', 1989)]


@pytest.fixture(autouse=True)
def ready():
    """What somebody typed is looked for among the well-known films too."""
    from app import app
    setup_db()
    with app.app_context():
        yield


@pytest.fixture
def others():
    """Well-known films that aren't on the shelf."""
    from app import app, db, PoolFilm
    with app.app_context():
        PoolFilm.query.delete()
        db.session.add_all([PoolFilm(tmdb_id=890000 + n, title=t, year=y, vote_count=9000) for n, (t, y) in enumerate(OTHERS)])
        db.session.add(PoolFilm(tmdb_id=890099, title='Endgame', year=1983, vote_count=40))         # (hardly anybody's heard of this one)
        db.session.commit()


MEANT = [
    ('muriels wedding', "Muriel's Wedding"), ('MURIEL’S WEDDNIG', "Muriel's Wedding"), ('amelie', 'Amélie'), ('le fabuleux destin d amelie poulain', 'Amélie'), ('hunger games', 'The Hunger Games: Mockingjay - Part 1'),
    ('shaft', 2000), ('Shaft (2019)', 2019), ('shaft 2019', 2019), ('rocky 2', 'Rocky II'), ('rocky iii', 'Rocky III'), ('rocky 5', 'Rocky V'), ('Heat', 'Heat'), ('fast and furious', 'Fast & Furious'),
    ('little mis sunshne', 'Little Miss Sunshine'), ('seven', 'Se7en'), ('se7en', 'Se7en'), ('Seven (1995)', 'Se7en'), ('infinity war', 'Avengers: Infinity War'), ('avengers 3', 'Avengers: Infinity War'),
    ('oceans 11', "Ocean's Eleven"), ('godfather 2', 'The Godfather Part II'), ('the godfather part ii', 'The Godfather Part II'), ('goblet of fire', 'Harry Potter and the Goblet of Fire'), ('harry potter', 'Harry Potter and the Goblet of Fire'),
    ('deathly hallows', 2010), ('deathly hallows part 2', 2011), ('romeo and juliet', 'Romeo + Juliet'), ('batman vs superman', 'Batman v Superman: Dawn of Justice'), ('dune 2', 'Dune: Part Two'),
    ('dune two', 'Dune: Part Two'), ('dune 2024', 'Dune: Part Two'), ('fear and loathing', 'Fear and Loathing in Las Vegas'), ('doctor strangelove', 1964), ('pirates of the carribean', "Pirates of the Caribbean: Dead Man's Chest"),
    ('twenty one jump street', '21 Jump Street'), ('ghost protocol', 2011), ('mission impossible', 2011), ('maverick', 'Top Gun: Maverick'), ('fast 9', 'F9'), ('xmen', 'X-Men'), ('blade runer 2049', 'Blade Runner 2049'),
    ('blade runner 2049', 'Blade Runner 2049'), ('birdman', 2014), ('alien covenant', 'Alien: Covenant'), ('covenant', 'Alien: Covenant'), ('argoo', None), ('shaft 1971', None), ('heta', None), ('rocky 4', None), ('rocky iiii', None),
    ('knives', 'Knives Out'), ('little', None), ('', None), ('   ', None), ('the', None), ('part 1', None), ('x' * 5000, None), ('impossible', None),
    # Another film's title is that film, and not half of one of these or a slip
    ('alien', None), ('Alien (1979)', None), ('alien 1979', None), ('fargo', None), ('the mission', None), ('rocky', None), ('dune', None), ('the exorcist', None), ('batman', None)]


def test_which_film_they_mean(others):
    import answers
    wrong = []
    for typed, title in MEANT:
        f = answers.find(typed, SHELF)
        if (got := f and (f['year'] if isinstance(title, int) else f['names'][0])) != title:
            wrong.append((typed[:40], title, got))
    assert not wrong


def test_half_a_title_doesnt_solve_a_marquee(others):
    import answers
    board = lambda title, year, *also: [film(title, year=year, also=list(also))]
    assert not answers.find('Dune', board('Dune: Part Two', 2024), fronts=False) and not answers.find('Pirates of the Caribbean', board("Pirates of the Caribbean: Dead Man's Chest", 2006), fronts=False)
    assert all(answers.find(said, board(*b), fronts=False) for said, b in (('dune 2', ('Dune: Part Two', 2024)), ('endgame', ('Avengers: Endgame', 2019)), ('sorcerers stone', ("Harry Potter and the Philosopher's Stone", 2001, "Harry Potter and the Sorcerer's Stone"))))


def test_slips():
    import answers
    assert [answers.slips(a, b, 2) for a, b in (('heat', 'heat'), ('heat', 'haet'), ('heat', 'heats'), ('heat', 'cheats'), ('heat', 'x'))] == [0, 1, 1, 2, 3]


# ─── Deep cuts ────────────────────────────────────────────────────────────────

def credits(who, n=30):
    """A made-up person's whole list: from everybody's seen it to nobody has."""
    votes = [20000, 6000, 3000, 1000, 500, 200, 90, 60, 30, 12, 4, 0]
    films = [{'id': who * 1000 + i, 'title': f'Film {who} {i}', 'original_title': f'Original {who} {i}', 'release_date': f'{1980 + i}-05-01', 'vote_count': votes[i % 12], 'genre_ids': [18, 35 if i % 2 else 28],
              'character': 'Somebody', 'job': 'Director', 'poster_path': f'/{who}{i}.jpg'} for i in range(n)]
    odd = [{**films[0], 'id': who * 1000 + 900 + i, 'title': t, **more} for i, (t, more) in enumerate((('As Themselves', {'character': 'Self'}), ('Not Out', {'release_date': '2090-01-01'}),
           ('Undated', {'release_date': ''}), ('A Documentary', {'genre_ids': [99]}), ('Grown-ups Only', {'adult': True}), ('Old Clips', {'character': 'Rick (archive footage)'})))]
    return {'cast': films + odd, 'crew': films + [{**films[0], 'id': 5, 'title': 'Only Produced', 'job': 'Producer'}]}


@pytest.fixture
def pool(monkeypatch):
    """Forty well-known films with eight actors and four directors between them, and TMDB to ask about each."""
    import film_facts
    from app import app, db, FilmFacts, PoolFilm
    setup_db()
    with app.app_context():
        PoolFilm.query.delete()
        for i in range(48):
            cast = [[100 + (i + k * 3) % 12, f'Actor {(i + k * 3) % 12}', f'/a{(i + k * 3) % 12}.jpg', 'Role'] for k in range(4)]
            who = 200 + i % 6
            db.session.add(PoolFilm(tmdb_id=860000 + i, title=f'Known {i}', year=1980 + i % 40, vote_count=9000 + i, poster_url=f'https://image.tmdb.org/t/p/w500/{i}.jpg'))
            db.session.add(FilmFacts(tmdb_id=860000 + i, cast_json=json.dumps(cast), directors_json=json.dumps([[who, f'Director {who}', None]]), cast_names='\n'.join(c[1] for c in cast), asked_at=NOW,
                                     keywords_json=json.dumps([['heist', 'time travel', 'pirate', 'ghost'][i % 4], 'bold']), revenue=10**7 * (i + 2), budget=10**7, audience=5 + i % 5, runtime=80 + i * 3))
        db.session.commit()
    asked = []
    monkeypatch.setattr(film_facts, '_ask', lambda path, **k: asked.append(path) or credits(int(path.split('/')[2])))
    return asked


@pytest.fixture
def cuts(pool):
    import deep_cuts
    from app import app
    with app.app_context():
        return deep_cuts.make(NOW.date(), random.Random(1), set())


def test_five_people_and_everything_theyre_in(cuts, pool):
    import deep_cuts
    assert len(cuts['prompts']) == 5 == len(set(deep_cuts.about(cuts))) == len(pool)
    assert sum('directed by' in p['ask'] for p in cuts['prompts']) == 1 and sum('from the' in p['ask'] for p in cuts['prompts']) <= 1
    for p in cuts['prompts']:
        titles = [f['names'][0] for f in p['films']]
        assert not {'As Themselves', 'Not Out', 'Undated', 'Grown-ups Only', 'Old Clips', 'Only Produced'} & set(titles)
        assert [f['votes'] for f in p['films']] == sorted((f['votes'] for f in p['films']), reverse=True) and len(p['films']) >= deep_cuts.ENOUGH


def test_somebody_asked_about_lately_isnt_again(cuts, pool):
    import deep_cuts
    from app import app
    with app.app_context():
        again = deep_cuts.make(NOW.date(), random.Random(1), set(deep_cuts.about(cuts)))
    assert not set(deep_cuts.about(again)) & set(deep_cuts.about(cuts))


def test_the_deeper_the_more_it_pays(cuts):
    import deep_cuts as d
    mine, now = d.begin(NOW), NOW
    assert d.view(cuts, mine, False, now)['question'] is None                                   # the clock doesn't start by itself
    for n in range(5):
        assert d.act(cuts, mine, {'go': True}, now) == (None, False)
        q = d.view(cuts, mine, False, now)['question']
        assert q['ask'] == cuts['prompts'][n]['ask'] and q['left'] == d.SECONDS and 'films' not in json.dumps(q)
        f = next(f for f in cuts['prompts'][n]['films'] if d.floor(f['votes']) == n)
        assert d.act(cuts, mine, {'say': f['names'][0].lower()}, now + timedelta(seconds=5)) == (None, n == 4)
    v = d.view(cuts, mine, True, now)
    assert [x['film']['points'] for x in v['log']] == [10, 25, 45, 70, 100] and v['points'] == 250 and d.kernels(cuts, mine) == 4
    assert d.said(cuts, mine) == 'got down to the vault, 250 points of 500' and all(x['deepest'] for x in v['log'])


def test_a_wrong_one_costs_nothing_but_time(cuts):
    import deep_cuts as d
    mine = d.begin(NOW)
    assert d.act(cuts, mine, {'say': 'Film'}, NOW)[0] == 'That question is over.'                 # (before it's shown)
    d.act(cuts, mine, {'go': True}, NOW)
    assert d.act(cuts, mine, {'say': 'Nothing of the Kind'}, NOW) == (None, False) and d.view(cuts, mine, False, NOW)['question']['not_one'] == 'Nothing of the Kind'
    assert d.act(cuts, mine, {'say': '  '}, NOW) == ('Type a film.', False)
    late = NOW + timedelta(seconds=d.SECONDS + d.GRACE + 1)
    assert d.catch_up(cuts, mine, late) is False and mine['log'] == [{'film': None, 'how': 'time'}] and mine['asked_at'] is None
    d.act(cuts, mine, {'go': True}, late)
    assert d.act(cuts, mine, {'skip': True}, late) == (None, False) and mine['log'][1]['how'] == 'skip'
    assert d.points(cuts, mine) == 0 and d.said(cuts, mine) == 'didn’t get past the front door'


# ─── Four reels ───────────────────────────────────────────────────────────────

@pytest.fixture
def reels(pool, monkeypatch):
    import four_reels
    from app import app
    monkeypatch.setattr(four_reels, 'MOST_IN', 60)
    with app.app_context():
        return four_reels.make(NOW.date(), random.Random(3), set())


def test_sixteen_films_and_one_answer(reels):
    import four_reels as f
    assert len(set(reels['tiles'])) == 16 and [len(g['films']) for g in reels['groups']] == [4] * 4 and sorted(i for g in reels['groups'] for i in g['films']) == sorted(reels['tiles'])
    from app import app
    with app.app_context():
        _, groups, _ = f._groups()
    fits = {g['key']: groups[tuple(g['key'].split(':', 1))][2] & set(reels['tiles']) for g in reels['groups']}
    assert f.ways(reels['tiles'], fits) == 1


def test_counting_the_ways():
    import four_reels as f
    apart = {'a': {1, 2, 3, 4}, 'b': {5, 6, 7, 8}, 'c': {9, 10, 11, 12}, 'd': {13, 14, 15, 16}}
    assert f.ways(range(1, 17), apart) == 1
    assert f.ways(range(1, 17), {**apart, 'a': {1, 2, 3, 4, 5}}) == 1                               # 5 misleads, but b needs it
    assert f.ways(range(1, 17), {**apart, 'a': {1, 2, 3, 4, 5}, 'b': {4, 5, 6, 7, 8}}) == 2         # 4 and 5 could change places


def test_finding_them(reels):
    import four_reels as f
    mine, g = f.begin(NOW), [x['films'] for x in reels['groups']]
    hidden = f.view(reels, mine, False, NOW)
    assert len(hidden['tiles']) == 16 and not hidden['groups'] and not any(x['name'] in json.dumps(hidden) for x in reels['groups'])
    mix = [*g[0][:3], g[1][0]]
    assert f.act(reels, mine, {'pick': mix}, NOW) == (None, False) and mine['last'] == 'three' and mine['missed'] == 1
    assert f.act(reels, mine, {'pick': mix[::-1]}, NOW) == ('You’ve tried those four.', False) and mine['missed'] == 1
    for bad in (None, g[0][:3], [*g[0][:3], g[0][0]], [1, 2, 3, 4], ['a'] * 4, [True, *g[0][:3]]):
        assert f.act(reels, mine, {'pick': bad}, NOW)[0] == 'Pick four of the films.'
    assert f.act(reels, mine, {'pick': g[2]}, NOW) == (None, False) and mine['last'] == 'found'
    v = f.view(reels, mine, False, NOW)
    assert len(v['tiles']) == 12 and [x['name'] for x in v['groups']] == [reels['groups'][2]['name']] and v['left'] == 3
    f.act(reels, mine, {'pick': g[0]}, NOW)
    assert f.act(reels, mine, {'pick': g[3]}, NOW) == (None, True) and len(mine['found']) == 4          # the last four are what's left
    assert f.kernels(reels, mine) == 4 and f.said(reels, mine) == 'found all four groups with one mistake'


def test_four_mistakes_and_its_over(reels):
    import four_reels as f
    mine, g = f.begin(NOW), [x['films'] for x in reels['groups']]
    f.act(reels, mine, {'pick': g[1]}, NOW)
    for n in range(4):
        assert f.act(reels, mine, {'pick': [g[0][n], g[2][0], g[2][1], g[3][0]]}, NOW) == (None, n == 3)
    v = f.view(reels, mine, True, NOW)
    assert not v['tiles'] and [x['found'] for x in v['groups']] == [True, False, False, False] and f.kernels(reels, mine) == 1 and f.said(reels, mine) == 'found one of the four groups'


def test_two_who_always_direct_together_are_both_named():
    import four_reels as f
    pair = {i: ['Lana', 'Lilly'] for i in range(4)}
    assert f._name(('by', 'Lana'), 'Directed by Lana', range(4), pair) == 'Directed by Lana and Lilly'
    assert f._name(('by', 'Lana'), 'Directed by Lana', range(4), {**pair, 3: ['Lana']}) == 'Directed by Lana' and f._name(('about', 'heist'), 'A heist', range(4), pair) == 'A heist'


# ─── The daily run ────────────────────────────────────────────────────────────

def test_ten_in_a_row(pool, monkeypatch):
    import daily_run as r
    import quizzes
    from app import app
    with app.app_context():
        run = r.make(NOW.date(), random.Random(2), set())
        assert run['mode'] == 'mixed' and len(run['chain']) == r.LENGTH
        mine, over = r.begin(NOW), False
        while not over:
            v = r.view(run, mine, False, NOW)
            assert v['next'].get('value') is None and 'chain' not in v
            right = 'before' if quizzes._hl_right(run['chain'][:mine['at']], 'before') else 'after'
            err, over = r.act(run, mine, {'choice': right}, NOW)
            assert err is None
        assert mine['right'] == 10 and r.kernels(run, mine) == 5 and r.said(run, mine) == 'got all ten in a row'
        mine = r.begin(NOW)
        wrong = 'after' if quizzes._hl_right(run['chain'][:2], 'before') else 'before'
        assert r.act(run, mine, {'choice': 'banana'}, NOW)[0] and r.act(run, mine, {'choice': wrong}, NOW) == (None, True) and r.said(run, mine) == 'missed the first one' and r.kernels(run, mine) == 0


# ─── Their pictures in Discord ────────────────────────────────────────────────

def test_each_draws_where_you_are(cuts, reels, monkeypatch):
    """The address holds what to draw, and nothing that isn't on screen already; and it's a picture."""
    import deep_cuts as d
    import four_reels as f
    import poll_sheets
    mine = {'log': [{'film': 0, 'how': 'said'}, {'film': None, 'how': 'skip'}, {'film': len(cuts['prompts'][2]['films']) - 1, 'how': 'said'}]}
    code = d.picture(cuts, mine)
    posters, (_, at), spots = d.drawn(cuts, code)
    assert len(posters) == 2 and [x for x, _ in spots] == [0, 4] and at == 4
    assert d.drawn(cuts, d.picture(cuts, {'log': []})) == ([], ('lift', None), [])
    full = d.drawn(cuts, 'd4.0.0.0.0')
    assert full[1][1] == max(x for x, _ in full[2])                                                 # over: the lift's as deep as they got
    monkeypatch.setattr(poll_sheets, '_fetched', lambda urls: {})
    whole, img = poll_sheets._lift(posters, at, spots)
    assert not whole and img.size == (760, 6 * poll_sheets.FLOOR)
    mine = {**f.begin(NOW), 'found': [1]}
    posters, numbers, titles = f.drawn(reels, f.picture(reels, mine))
    left = [i for i in reels['tiles'] if i not in reels['groups'][1]['films']]
    assert [reels['tiles'][n - 1] for n in numbers] == left and len(posters) == len(titles) == 12
    assert poll_sheets._draw(posters, numbers, titles, across=4)[1].size == (4 * 188 - 8, 3 * 278 - 8)
    assert f.picture(reels, {**mine, 'found': [0, 1, 2, 3]}) is None


# ─── The grid ─────────────────────────────────────────────────────────────────

@pytest.fixture
def squares(pool):
    import grid
    from app import app
    with app.app_context():
        return grid.make(NOW.date(), random.Random(4), set())


def test_every_square_has_films_that_fit(squares):
    import grid as g
    assert len(squares['cols']) == 3 == len(set(squares['cols'])) and len(set(g.about(squares))) == 3
    assert sum(g._when(c) for c in squares['cols']) == 1                                            # one of them's a time, or they'd clash
    assert all(sum(squares['rows'][n // 3]['films'][i]['votes'] >= g.SEEN for i in g._fit(squares, n)) >= g.EACH for n in range(9))


PEOPLE = [{'who': str(p), 'name': f'Somebody {p}', 'photo': None, 'films': [
    {'id': 1, 'names': ['Shared'], 'year': 1994, 'votes': 900, 'genres': [35], 'poster': None},
    *({'id': p * 10 + k, 'names': [f'{"The " if k == 2 else ""}Film{p}{k}'], 'year': 1990 + k * 4, 'votes': 500, 'genres': [35 if k < 2 else 18], 'poster': None} for k in range(4))]} for p in (1, 2, 3)]
GRID = {'cols': ['1990s', 'Comedy', 'Title starts with “The”'], 'rows': PEOPLE}


def test_a_film_for_each_square_once():
    import grid as g
    mine = g.begin(NOW)
    assert g.act(GRID, mine, {'cell': 0, 'say': 'shared'}, NOW) == (None, False) and mine['last']['right']
    assert g.act(GRID, mine, {'cell': 3, 'say': 'Shared'}, NOW) == ('You’ve used that film already.', False) and mine['missed'] == 0
    assert g.act(GRID, mine, {'cell': 0, 'say': 'film10'}, NOW) == ('That square’s filled.', False)
    for bad in ({'say': 'x'}, {'cell': 9, 'say': 'x'}, {'cell': True, 'say': 'x'}, {'cell': '1', 'say': 'x'}):
        assert g.act(GRID, mine, bad, NOW)[0] == 'Pick a square.'
    assert g.act(GRID, mine, {'cell': 1, 'say': ' '}, NOW)[0] == 'Type a film.'
    why = lambda cell, say: g.act(GRID, mine, {'cell': cell, 'say': say}, NOW) and mine['last']['why']
    assert why(3, 'Film23') == 'Film23 isn’t it: it’s from 2002.' and why(1, 'Film13') == 'Film13 isn’t it: TMDB doesn’t have it under comedy.'
    assert why(2, 'Film11') == 'Film11 isn’t it: its title doesn’t start with “The”.' and mine['missed'] == 3 and not g.catch_up(GRID, mine, NOW)
    assert g.act(GRID, mine, {'cell': 2, 'say': 'Jaws'}, NOW) == (None, True) and 'Somebody 1 isn’t in a film called “Jaws”' in mine['last']['why']
    v = g.view(GRID, mine, True, NOW)
    assert v['filled'] == 1 and v['cells'][2]['could'] == [{'title': 'The Film12', 'year': 1998, 'poster_url': None}] and v['cells'][0]['could'] == []
    assert g.said(GRID, mine) == 'filled 1 of the nine squares' and g.kernels(GRID, mine) == 1


def test_the_whole_grid():
    import grid as g
    mine, over = g.begin(NOW), False
    for cell, k in enumerate((0, 1, 2) * 3):
        err, over = g.act(GRID, mine, {'cell': cell, 'say': f'film{cell // 3 + 1}{k}'}, NOW)
        assert err is None and mine['last']['right'], mine['last']
        assert 'could' not in json.dumps(g.view(GRID, mine, False, NOW))
    assert over and g.kernels(GRID, mine) == 5 and g.said(GRID, mine) == 'filled the whole grid without a mistake'


# ─── Connect two films ────────────────────────────────────────────────────────

@pytest.fixture
def ring(pool):
    """Sixteen films in a ring: each shares somebody with the next one and the one after, so the way from one to another is known."""
    from app import app, db, FilmFacts, PoolFilm
    with app.app_context():
        PoolFilm.query.filter(PoolFilm.tmdb_id >= 860016).delete()
        for i in range(16):
            cast = [[300 + (i + k) % 16, f'Ring {(i + k) % 16}', None, 'Role'] for k in range(3)]
            row = db.session.get(FilmFacts, 860000 + i)
            row.cast_json, row.cast_names = json.dumps(cast), f'Only in {i}'
        db.session.commit()


def a_way_through(state, mine):
    """Plays the shortest way it knows."""
    import connect as c
    for step in state['way'][1 + len(mine['chain']):-1]:
        assert step['id'] in {x['id'] for x in c.view(state, mine, False, NOW)['choices']}
        err, over = c.act(state, mine, {'pick': step['id']}, NOW)
        assert err is None
    return over


def test_theres_a_way_and_whats_offered_is_on_it(ring):
    import connect as c
    from app import app
    with app.app_context():
        for seed in range(6):
            st = c.make(NOW.date(), random.Random(seed), set())
            assert st['from']['id'] != st['to']['id'] and len(st['way']) >= 5                       # never one person away
            mine = c.begin(NOW)
            first = c.view(st, mine, False, NOW)
            assert first['of'] == 'people' and 'way' not in first and 'par' not in first
            assert a_way_through(st, mine) and c.kernels(st, mine) == 5 and c.said(st, mine).endswith(', the shortest way we know')
            assert c.view(st, mine, True, NOW)['connected']


def test_not_two_films_somebodys_in_both_of(ring):
    """However far down the list they are: there'd be a shorter way than the one it knows."""
    import connect as c
    from app import app, db, FilmFacts
    with app.app_context():
        FilmFacts.query.filter(FilmFacts.tmdb_id < 860016).update({'cast_names': 'A Face in the Crowd'}, synchronize_session=False)
        db.session.commit()
        assert c.make(NOW.date(), random.Random(1), set()) is None


def test_going_back_and_giving_up(ring):
    import connect as c
    from app import app
    with app.app_context():
        st = c.make(NOW.date(), random.Random(1), set())
        mine = c.begin(NOW)
        assert c.act(st, mine, {'back': True}, NOW)[0] == 'You’re at the start.' and c.act(st, mine, {'pick': 5}, NOW)[0] == c.act(st, mine, {'pick': True}, NOW)[0] == 'Pick one of those.'
        other = next(x['id'] for x in c.view(st, mine, False, NOW)['choices'] if x['id'] != st['way'][1]['id'] and x['id'] not in st['cast'])
        c.act(st, mine, {'pick': other}, NOW)
        films = c.view(st, mine, False, NOW)
        assert films['of'] == 'films' and st['from']['id'] not in {x['id'] for x in films['choices']}   # not back to where they were
        c.act(st, mine, {'back': True}, NOW)
        assert mine['chain'] == [] and mine['tried'] == 1                                           # whoever you tried counts
        a_way_through(st, mine)
        assert c.kernels(st, mine) == 4 and 'after trying' in c.said(st, mine)
        mine = c.begin(NOW)
        assert c.act(st, mine, {'give_up': True}, NOW) == (None, True) and c.kernels(st, mine) == 0 and c.said(st, mine) == 'didn’t get there'
        assert c.view(st, mine, True, NOW)['way'] == st['way']


# ─── Marquee ──────────────────────────────────────────────────────────────────

SIGN = {'film': {'id': 5, 'title': 'Spider-Man: No Way Home', 'year': 2021, 'poster_url': None}, 'genre': 'Action'}


def test_only_titles_a_board_can_hold(pool):
    import marquee as m
    from app import app, db, PoolFilm
    with app.app_context():
        assert m.make(NOW.date(), random.Random(1), set()) is None                                  # "Known 12" has a number in it
        for n, title in enumerate(('Amélie Two', 'Se7en Days', 'Heat', 'The Very Long Title of a Film About Nothing', "Schindler's List")):
            db.session.add(PoolFilm(tmdb_id=861000 + n, title=title, year=1993, vote_count=9000, poster_url='/x.jpg', genres='Drama,War'))
        db.session.commit()
        assert {m.make(NOW.date(), random.Random(s), set())['film']['title'] for s in range(12)} == {"Schindler's List"}


def test_letters_bulbs_and_solving():
    import marquee as m
    mine = m.begin(NOW)
    board = m.view(SIGN, mine, False, NOW)
    assert ['' if c else None for c in board['board'][0]] == [None] * 6 + [''] + [None] * 3 + [''] and [len(w) for w in board['board']] == [11, 2, 3, 4]      # the signs are lit from the start
    assert 'Spider' not in json.dumps(board) and board['film'] is None
    assert m.act(SIGN, mine, {'letter': 'a'}, NOW) == (None, False) and mine['last'] == {'letter': 'A', 'right': True, 'times': 2}
    assert m.act(SIGN, mine, {'letter': 'A'}, NOW)[0] == 'You’ve had that letter.' and m.act(SIGN, mine, {'letter': '7'}, NOW)[0] == m.act(SIGN, mine, {}, NOW)[0] == 'Pick a letter.'
    m.act(SIGN, mine, {'letter': 'Z'}, NOW)
    assert m.view(SIGN, mine, False, NOW)['hints'] == []
    m.act(SIGN, mine, {'solve': 'Batman'}, NOW)
    assert mine['out'] == 2 and m.view(SIGN, mine, False, NOW)['hints'] == ['It came out in 2021.']
    assert m.act(SIGN, mine, {'solve': 'spiderman no way home'}, NOW) == (None, True) and m.kernels(SIGN, mine) == 3
    assert m.said(SIGN, mine) == 'solved it with 2 letters and 4 of 6 bulbs lit' and m.view(SIGN, mine, True, NOW)['film']['title'] == 'Spider-Man: No Way Home'


def test_every_letter_named_is_solved_too_and_no_bulbs_left_isnt():
    import marquee as m
    mine = m.begin(NOW)
    for c in 'SPIDERMANOWYH':
        err, over = m.act(SIGN, mine, {'letter': c}, NOW)
    assert over and mine['solved'] and m.kernels(SIGN, mine) == 5 and m.said(SIGN, mine).endswith('every bulb still lit')
    mine = m.begin(NOW)
    for c in 'ZXQJKV':
        err, over = m.act(SIGN, mine, {'letter': c}, NOW)
    assert over and not mine['solved'] and m.kernels(SIGN, mine) == m.score(SIGN, mine) == 0 and m.said(SIGN, mine) == 'ran out of bulbs'


# ─── Timeline ─────────────────────────────────────────────────────────────────

def test_ten_films_years_apart(pool):
    import timeline as t
    from app import app
    with app.app_context():
        films = t.make(NOW.date(), random.Random(3), set())['films']
    years = sorted(f['year'] for f in films)
    assert len(films) == 10 and all(b - a >= t.APART for a, b in zip(years, years[1:]))


def test_each_in_its_place():
    import timeline as t
    st = {'films': [{'id': y, 'title': f'Film {y}', 'year': y, 'poster_url': None} for y in (1980, 1990, 1970, 1985, 2000, 1960, 1975, 2010, 1995, 1965)]}
    mine = t.begin(NOW)
    v = t.view(st, mine, False, NOW)
    assert v['next'] == {'id': 1990, 'title': 'Film 1990', 'poster_url': None} and 'year' not in v['next']                 # (its year's the question)
    for bad in (None, -1, 2, True, '0'):
        assert t.act(st, mine, {'gap': bad}, NOW)[0] == 'Pick a place on the strip.'
    assert t.act(st, mine, {'gap': 0}, NOW) == (None, False) and mine['last'] is False
    v = t.view(st, mine, False, NOW)
    assert [(f['year'], f['missed'], f['new']) for f in v['strip']] == [(1980, False, False), (1990, True, True)] and v['last'] == {'right': False, 'title': 'Film 1990', 'year': 1990}
    over = False
    while not over:
        nxt = st['films'][mine['at']]['year']
        err, over = t.act(st, mine, {'gap': sum(f['year'] < nxt for f in st['films'][:mine['at']])}, NOW)
        assert err is None and mine['last'] is True
    assert mine['right'] == 8 and t.kernels(st, mine) == 4 and t.said(st, mine) == 'put 8 of 9 in the right place'
    assert t.said(st, {**mine, 'right': 9}) == 'put all nine in the right place' and t.said(st, {**mine, 'right': 0}) == 'put none of 9 in the right place'


def test_the_rest_draw_themselves_too(squares, ring, monkeypatch):
    import connect as c
    import grid as g
    import marquee as m
    import poll_sheets as p
    import timeline as t
    from app import app
    monkeypatch.setattr(p, '_fetched', lambda urls: {})
    size = lambda game, state, mine: (lambda urls, how, said: p.DRAWN[how[0]](urls, *how[1:], said)[1].size)(*game.drawn(state, game.picture(state, mine)))
    code = r'[a-z][0-9a-fx.]{0,40}'
    with app.app_context():
        way = c.make(NOW.date(), random.Random(1), set())
        mine = c.begin(NOW)
        wide = [size(c, way, mine)[0]]
        a_way_through(way, mine)
        wide.append(size(c, way, mine)[0])
        assert wide == [2 * 188 - 8, len(way['way']) * 188 - 8]
        assert __import__('re').fullmatch(code, c.picture(way, mine))
    full = {'cells': [g._fit(squares, 0)[0], *[None] * 8]}
    assert size(g, squares, full)[0] == 170 + 3 * 188 and g.drawn(squares, g.picture(squares, full))[2][6] == squares['rows'][0]['films'][full['cells'][0]]['names'][0]
    assert size(m, SIGN, {'letters': 'AZ', 'out': 1})[0] == 820 and m.drawn(SIGN, m.picture(SIGN, {'letters': 'AZ', 'out': 1}))[2] == ['______-_A_:', '__', '_A_', '____']
    st = t.make
    films = {'films': [{'id': y, 'title': str(y), 'year': y, 'poster_url': None} for y in range(1950, 1980, 3)]}
    assert size(t, films, {'at': 7, 'missed': [2]}) == (760, 2 * (302 + 10)) and t.picture(films, {'at': 3, 'missed': [2]}) == 's0.1.2x'


def test_one_picked_from_the_list_is_that_film():
    """By its number at TMDB, whatever's in the box; and one that isn't theirs is read as it's written."""
    import answers
    two = [film('Shaft', year=2000, id=1), film('Shaft', year=2019, id=2)]
    assert answers.meant({'say': 'Shaft (2000)', 'film': 2}, two)['id'] == 2
    assert answers.meant({'say': 'Shaft (2019)', 'film': 99}, two)['id'] == 2 and not answers.meant({'say': 'Heat (1995)', 'film': 949}, two)
    assert answers.meant({'say': 'shaft', 'film': True}, two)['id'] == 1 and not answers.meant({}, two)
