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
         film('Shaft', year=2000), film('Shaft', year=2019), film('Amélie', 'Le Fabuleux Destin d’Amélie Poulain', year=2001), film('Se7en', year=1995), film('Rocky II', year=1979), film('Rocky III', year=1982),
         film('Knives Out', year=2019), film('Heat', year=1995), film('Fast & Furious', year=2009), film('8½', year=1963)]


@pytest.mark.parametrize('typed, title, year', [
    ('muriels wedding', "Muriel's Wedding", 1994), ('MURIEL’S WEDDNIG', "Muriel's Wedding", 1994), ('amelie', 'Amélie', 2001), ('le fabuleux destin d amelie poulain', 'Amélie', 2001),
    ('Le fabuleux destin d’Amélie Poulain', 'Amélie', 2001), ('hunger games', 'The Hunger Games: Mockingjay - Part 1', 2014), ('shaft', 'Shaft', 2000), ('Shaft (2019)', 'Shaft', 2019), ('shaft 2019', 'Shaft', 2019),
    ('rocky 2', 'Rocky II', 1979), ('rocky iii', 'Rocky III', 1982), ('Heat', 'Heat', 1995), ('heta', None, None), ('fast and furious', 'Fast & Furious', 2009), ('little mis sunshne', 'Little Miss Sunshine', 2006),
    ('knives', None, None), ('', None, None), ('   ', None, None), ('the', None, None), ('x' * 5000, None, None)])
def test_which_film_they_mean(typed, title, year):
    import answers
    f = answers.find(typed, SHELF)
    assert (f and (f['names'][0], f['year'])) == (title and (title, year))


def test_slips():
    import answers
    assert [answers.slips(a, b, 2) for a, b in (('heat', 'heat'), ('heat', 'haet'), ('heat', 'heats'), ('heat', 'cheats'), ('heat', 'x'))] == [0, 1, 1, 2, 3]


# ─── Deep cuts ────────────────────────────────────────────────────────────────

def credits(who, n=30):
    """A made-up person's whole list: from everybody's seen it to nobody has."""
    votes = [20000, 6000, 3000, 1000, 500, 200, 90, 60, 30, 12, 4, 0]
    films = [{'id': who * 1000 + i, 'title': f'Film {who} {i}', 'original_title': f'Original {who} {i}', 'release_date': f'{1980 + i}-05-01', 'vote_count': votes[i % 12], 'genre_ids': [18],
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
