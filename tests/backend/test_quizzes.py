"""Quiz games (R15, quizzes.py): each its own switch, off to start; a round
per member, private; higher or lower runs until a miss, who said it is one
question; +1 a right call, at most 5 kernels a day from each game — and it
all shows in the kernels and the leaderboard."""
import json

import pytest

from helpers import H, client, setup_db

FILMS = [('ALPHA', 1950), ('BRAVO', 1962), ('CHARLIE', 1971), ('DELTA', 1984), ('ECHO', 1990), ('FOXTROT', 1999),
         ('GOLF', 2004), ('HOTEL', 2011), ('INDIA', 2018), ('JULIET', 1977)]


@pytest.fixture
def club():
    """Quiz Club (our films only): Ana (organizer), Bo (member, Discord 9901);
    CASABLANCA with its characters, and a quote of Rick's."""
    from app import app, db, Group, GroupMembership, Movie, Quote, User
    setup_db()
    with app.app_context():
        g = Group(name='Quiz Club', slug='quiz-club', is_public=False, trivia_source='local')
        ana = User(name='Ana', email='ana@quiz.test', is_active=True)
        bo = User(name='Bo', email='bo@quiz.test', is_active=True, discord_user_id='9901')
        db.session.add_all([g, ana, bo])
        db.session.flush()
        db.session.add(GroupMembership(user_id=ana.id, group_id=g.id, status='active', role='organizer'))
        db.session.add(GroupMembership(user_id=bo.id, group_id=g.id, status='active', role='member'))
        for i, (t, y) in enumerate(FILMS):
            db.session.add(Movie(title=t, release_year=str(y), tmdb_id=970000 + i, genres='drama'))
        cast = [{'name': n, 'character': c} for n, c in (('Humphrey Bogart', 'Rick Blaine'), ('Ingrid Bergman', 'Ilsa Lund'),
                                                        ('Paul Henreid', 'Victor Laszlo'), ('Claude Rains', 'Captain Renault'),
                                                        ('Conrad Veidt', 'Major Strasser'))]
        db.session.add(Movie(title='Casablanca', release_year='1942', tmdb_id=979999, genres='drama,romance',
                             cast_json=json.dumps(cast)))
        db.session.add(Quote(text='Here’s looking at you, kid.', movie='Casablanca', character='Rick'))
        db.session.commit()
        return {'G': g.id, 'slug': g.slug, 'ana': ana.id, 'bo': bo.id}


def turn_on(c, **games):
    r = client(c['ana']).put(f"/api/groups/{c['slug']}", json={'quizzes': games})
    assert r.status_code == 200, r.json
    return r.json['quizzes']


def start(c, kind, who='bo', **how):
    return client(c[who]).post('/api/quizzes/start', json={'group_id': c['G'], 'kind': kind, **how})


def answer(c, rid, choice, who='bo'):
    return client(c[who]).post('/api/quizzes/answer', json={'group_id': c['G'], 'round_id': rid, 'choice': choice})


def truth(rid):
    """The right call for a higher-or-lower round as it stands."""
    from app import app, db, QuizRound
    with app.app_context():
        chain = json.loads(db.session.get(QuizRound, rid).state_json)['chain']
    return 'before' if chain[-1]['year'] < chain[-2]['year'] else 'after'


def test_off_until_an_organizer_turns_one_on(club):
    assert client(club['bo']).get('/api/quizzes', query_string={'group_id': club['G']}).json == {'games': []}
    assert 'off' in start(club, 'higher_lower').json['error']
    assert client(club['bo']).put(f"/api/groups/{club['slug']}", json={'quizzes': {'who_said': True}}).status_code == 403
    assert turn_on(club, higher_lower=True, bogus=True) == {'higher_lower': True, 'who_said': False, 'still': False, 'reviews': False, 'emoji': False}
    games = client(club['bo']).get('/api/quizzes', query_string={'group_id': club['G']}).json['games']
    assert [g['kind'] for g in games] == ['higher_lower'] and games[0]['round'] is None


def test_higher_or_lower_runs_until_a_miss(club):
    turn_on(club, higher_lower=True)
    r = start(club, 'higher_lower').json
    assert r['current']['year'] and r['next']['year'] is None and not r['done']        # the next year is the question
    assert start(club, 'higher_lower').json['id'] == r['id']                          # one run at a time
    r = answer(club, r['id'], truth(r['id'])).json
    assert r['last'] == {'right': True, 'paid': 1} and r['score'] == 1 and not r['done']
    wrong = 'after' if truth(r['id']) == 'before' else 'before'
    r = answer(club, r['id'], wrong).json
    assert r['done'] and r['last']['right'] is False and r['score'] == 1 and r['next']['year']   # the year, now
    assert 'over' in answer(club, r['id'], 'before').json['error']
    assert "isn't yours" in answer(club, r['id'], 'before', who='ana').json['error']


def test_five_kernels_a_day_from_each_game(club):
    import kernels
    from app import app
    turn_on(club, higher_lower=True)
    paid = []
    rid = start(club, 'higher_lower').json['id']
    for _ in range(8):
        r = answer(club, rid, truth(rid)).json
        paid.append(r['last']['paid'])
        if r['done']:
            rid = start(club, 'higher_lower').json['id']
    assert paid == [1, 1, 1, 1, 1, 0, 0, 0]
    with app.app_context():
        k = kernels.breakdown(club['bo'], club['G'])
        assert k['games'] == 5 and k['kernels'] >= 5


def test_who_said_it(club):
    turn_on(club, who_said=True)
    r = start(club, 'who_said').json
    assert r['quote'] == 'Here’s looking at you, kid.' and r['film']['title'] == 'Casablanca'
    assert len(r['options']) == 4 and 'Rick Blaine' in r['options'] and 'Rick' not in r['options']   # the film's name for him
    assert 'answer' not in r
    r = answer(club, r['id'], r['options'].index('Rick Blaine')).json
    assert r['done'] and r['last'] == {'right': True, 'paid': 1} and r['options'][r['answer']] == 'Rick Blaine'


def cast_facts(*people, tmdb_id=979999):
    """What film_facts.py keeps of Casablanca's cast: (name, photo, character) each."""
    from app import _utcnow_naive, app, db, FilmFacts
    with app.app_context():
        db.session.merge(FilmFacts(tmdb_id=tmdb_id, cast_names='x', asked_at=_utcnow_naive(), tries=1,
                                   cast_json=json.dumps([[i, *p] for i, p in enumerate(people)])))
        db.session.commit()


def test_who_said_it_shows_the_actors_once_its_over(club, monkeypatch):
    """Each of the four characters' actors, with photos when there's one for all of them; none of it before. In Discord,
    where a message shows one picture, they're on a sheet."""
    import io
    import poll_sheets
    from PIL import Image
    turn_on(club, who_said=True)
    cast = [('Ann Rick', '/r.jpg', 'Rick Blaine / Himself'), ('Bea Ilsa', '/i.jpg', 'Ilsa Lund'), ('Cy Laszlo', '/l.jpg', 'Victor Laszlo'),
            ('Di Renault', '/c.jpg', 'Captain Renault'), ('Ed Strasser', '/s.jpg', 'Major Strasser')]
    who = {character.split(' / ')[0]: (name, f'https://image.tmdb.org/t/p/w185{photo}') for name, photo, character in cast}

    def play():
        r = start(club, 'who_said').json
        assert 'players' not in r and not r['sheet']
        return answer(club, r['id'], 0).json
    cast_facts(*cast)
    r = play()
    assert [(p['name'], p['photo']) for p in r['players']] == [who[o] for o in r['options']]
    assert r['sheet'].startswith(f"/api/poll-sheets/r{r['id']}-")
    colors = {photo: (40 + 40 * i, 90, 60) for i, (_, photo, _) in enumerate(cast)}
    monkeypatch.setattr(poll_sheets, '_fetch', lambda url: Image.new('RGB', poll_sheets.CELL, colors['/' + url.rsplit('/', 1)[1]]))
    w, h = poll_sheets.CELL
    drawn = Image.open(io.BytesIO(client().get(r['sheet']).data)).convert('RGB')     # signed: Discord fetches it without signing in
    assert drawn.size == (4 * (w + 8) - 8, h)                                        # one row, in the order of the answers
    got = [drawn.getpixel((i * (w + 8) + w // 2, h // 2))[0] for i in range(4)]
    assert all(abs(g - colors['/' + who[o][1].rsplit('/', 1)[1]][0]) < 8 for g, o in zip(got, r['options']))
    cast_facts(*[(n, None, c) for n, _, c in cast])                                  # not one photo: names
    r = play()
    assert [(p['name'], p['photo']) for p in r['players']] == [(who[o][0], None) for o in r['options']] and not r['sheet']
    cast_facts(*cast[1:])                                                            # one we don't know: nobody (Rick's always asked)
    r = play()
    assert r['players'] is None and not r['sheet']


def test_a_photo_that_wont_load_is_a_name(monkeypatch):
    """On the sheet, where it would have been: never an empty frame."""
    import poll_sheets
    monkeypatch.setattr(poll_sheets, '_fetch', lambda url: None)
    whole, sheet = poll_sheets._draw(['a'], 'A', ['Ann Rick'])
    w, h = poll_sheets.CELL
    middle = sheet.crop((20, h // 3, w - 20, 2 * h // 3))
    assert not whole and poll_sheets.GOLD in {c for _, c in middle.getcolors(maxcolors=9999)}


def test_a_posts_posters_are_one_row(club, monkeypatch):
    """Five films: side by side, not three over two and a gap. (A poll's answers are a grid, numbered.)"""
    import poll_sheets
    from app import app, db, Movie
    from PIL import Image
    monkeypatch.setattr(poll_sheets, '_fetch', lambda url: Image.new('RGB', poll_sheets.CELL, 'white'))
    (w, h), gap = poll_sheets.CELL, poll_sheets.GAP
    with app.app_context():
        films = [Movie(title=f'Film {n}', poster_url=f'https://p.test/{n}.jpg') for n in range(6)]
        db.session.add_all(films)
        db.session.commit()
        address = poll_sheets.of_films([m.id for m in films])['sheet']
        path = poll_sheets.render(*address.rsplit('/', 1)[1].removesuffix('.jpg').split('-'))
        assert Image.open(path).size == (5 * (w + gap) - gap, h)
    assert poll_sheets._draw(['a'] * 5, True)[1].size == (3 * (w + gap) - gap, 2 * (h + gap) - gap)


def test_who_said_it_never_looks_a_film_up(club, monkeypatch):
    """A film whose cast isn't known yet waits for film_facts.py; nobody waits on TMDB while they play."""
    import enrich
    from app import app, db, Group, PoolFilm, Quote
    monkeypatch.setattr(enrich, 'tmdb_details', lambda *a: pytest.fail('asked TMDB'))
    turn_on(club, who_said=True)
    with app.app_context():
        db.session.add_all([PoolFilm(tmdb_id=5, title='Unknown Cast', year=1990, vote_count=9000),
                            Quote(text='Nobody knows who said this.', movie='Unknown Cast', character='Someone')])
        db.session.get(Group, club['G']).trivia_source = 'both'
        db.session.commit()
    for _ in range(4):
        r = start(club, 'who_said').json
        assert r['film']['title'] == 'Casablanca'
        answer(club, r['id'], 0)


def test_finish_the_line(club):
    """Its other mode: the line without its end, and four endings; the whole line and whose it is once it's over.
    Offered only to a club with such a line."""
    from app import app, db, Quote, QuizRound
    turn_on(club, who_said=True)
    modes = lambda: client(club['bo']).get('/api/quizzes', query_string={'group_id': club['G']}).json['games'][0]['modes']
    assert modes() == [] and start(club, 'who_said', mode='line').json['mode'] == ''        # Rick's line has no end to guess
    with app.app_context():
        db.session.add(Quote(text="We'll always have Paris.", movie='Casablanca', character='Rick Blaine'))
        QuizRound.query.delete()
        db.session.commit()
    assert modes() == [{'value': '', 'label': 'Who said it'}, {'value': 'line', 'label': 'Finish the line'}]
    r = start(club, 'who_said', mode='line').json
    assert (r['line'], r['film']['title'], r['mode_label']) == ("We'll always have", 'Casablanca', 'finish the line')
    assert 'Paris' in r['options'] and len(set(r['options'])) == 4 and not {'quote', 'by', 'answer'} & set(r)
    r = answer(club, r['id'], r['options'].index('Paris')).json
    assert r['done'] and r['earned'] == 1 and (r['quote'], r['by']) == ("We'll always have Paris.", 'Rick Blaine')


def test_every_ending_is_fair():
    """Each is how one of the original list's lines ends. Nothing gives it away: its length, a word that was just said, or
    one that's in the film's title."""
    import film_pool
    import quote_endings
    import quote_facts
    import quotes                                                                            # (the bot's)
    from types import SimpleNamespace
    said = [SimpleNamespace(**{'character': None, 'year': None, **q}) for q in quotes.seed_entries()]
    asked = {(q.movie, end): (q, before) for q in said if (found := quote_endings.of(q)) for before, end, _ in [found]}
    assert set(asked) == set(quote_endings.ENDINGS) and len(asked) > 150
    longest = 0
    for (film, end), wrong in quote_endings.ENDINGS.items():
        q, before = asked[(film, end)]
        assert quote_facts.for_games(q) and q.character and len(film_pool.words(before)) >= 1, film
        assert len({e.lower().rstrip('.!?') for e in (end, *wrong)}) == 4, (film, end)
        sizes = sorted(len(e) for e in wrong)
        assert len(end) <= sizes[-1] + 13 and len(end) >= sizes[0] - 9, (film, end)
        longest += len(end) > sizes[-1]
        had = set(film_pool.words(before)) - {'the', 'a', 'you', 'i', 'to', 'and', 'it', 'of', 'is'}
        echo = set(film_pool.words(end)) & had
        assert not echo or any(echo & set(film_pool.words(w)) for w in wrong), (film, end, echo)
        title = ''.join(c for c in film.lower() if c.isalnum())
        named = [w for w in film_pool.words(end) if len(w) > 2 and w not in ('the', 'you', 'for') and w in title]
        assert all(any(w in x.lower() for x in wrong) for w in named), (film, end, named)
    assert 0.15 < longest / len(asked) < 0.35                                                # picking the longest is no help


def test_in_the_leaderboard_and_the_kernel_rules(club):
    turn_on(club, higher_lower=True)
    rid = start(club, 'higher_lower').json['id']
    answer(club, rid, truth(rid))
    answer(club, rid, 'after' if truth(rid) == 'before' else 'before')
    rows = {r['user']['name']: r for r in client(club['ana']).get(f"/api/groups/{club['G']}/leaderboard",
                                                                   query_string={'period': 'month'}).json['rows']}
    assert rows['Bo']['breakdown']['games'] == 1 and rows['Bo']['stats']['quizzes'] == {'rounds': 1, 'best_streak': 1, 'right': 0}
    rules = client(club['bo']).get('/api/kernels', query_string={'group_id': club['G']}).json['rules']
    assert rules['games'] == [{'label': 'Higher or lower', 'each': 1, 'per_day': 5, 'by_step': False}]


def test_from_discord(club):
    turn_on(club, who_said=True)
    ident = {'discord_user_id': '9901', 'group_id': club['G']}
    games = client().get('/api/internal/quizzes', query_string=ident, headers=H).json['games']
    assert [g['kind'] for g in games] == ['who_said']
    r = client().post('/api/internal/quizzes', json={**ident, 'action': 'start', 'kind': 'who_said'}, headers=H).json
    r = client().post('/api/internal/quizzes', json={**ident, 'action': 'answer', 'round_id': r['id'],
                                                     'choice': r['options'].index('Rick Blaine')}, headers=H).json
    assert r['done'] and r['earned'] == 1


def test_still_on_the_table_today(club):
    """Play's count of what's left to earn today: each game that's on, less
    what you've earned from it — on /api/kernels and the games summary."""
    def today():
        k = client(club['bo']).get(f"/api/kernels?group_id={club['G']}").json['today']
        assert client(club['bo']).get(f"/api/play?group_id={club['G']}").json['kernels']['today'] == k
        return k
    assert today() == {'total': 0, 'parts': []}                                        # nothing on
    turn_on(club, higher_lower=True, who_said=True)
    assert today()['total'] == 10 and [p['key'] for p in today()['parts']] == ['higher_lower', 'who_said']
    rid = start(club, 'higher_lower').json['id']
    answer(club, rid, truth(rid))                                                       # +1
    left = today()
    assert left['total'] == 9 and left['parts'][0] == {'key': 'higher_lower', 'label': 'Higher or lower', 'left': 4,
                                                        'to': '/play/games'}


# ── Higher or lower's page and decades (Phase 3, game_pages.py) ──

def chain_years(rid):
    from app import app, db, QuizRound
    with app.app_context():
        return [f['year'] for f in json.loads(db.session.get(QuizRound, rid).state_json)['chain']]


def test_higher_or_lower_in_a_decade_and_its_page(club, monkeypatch):
    """Any year, or a decade with enough films (every film in the run from it); the page: your runs,
    best and average, best by mode, your latest runs and the club's best streaks."""
    import quizzes
    monkeypatch.setattr(quizzes, 'MODE_FILMS', 2)
    turn_on(club, higher_lower=True)
    page = lambda: client(club['bo']).get('/api/play/higher-lower', query_string={'group_id': club['G']}).json
    modes = page()['modes']
    assert modes[0] == {'value': '', 'label': 'Years'} and {'value': '1970', 'label': 'The 1970s'} in modes
    r = start(club, 'higher_lower', mode='1970').json
    assert (r['mode'], r['mode_label']) == ('1970', 'the 1970s')
    r = answer(club, r['id'], truth(r['id'])).json
    if not r['done']:
        r = answer(club, r['id'], 'after' if truth(r['id']) == 'before' else 'before').json
    assert r['done'] and r['score'] == 1 and all(1970 <= y < 1980 for y in chain_years(r['id']))
    before_modes(r['id'])
    r = start(club, 'higher_lower').json                                            # any year
    assert (r['mode'], r['mode_label']) == ('', None)
    r = answer(club, r['id'], 'after' if truth(r['id']) == 'before' else 'before').json
    p = page()
    assert (p['you']['runs'], p['you']['best'], p['you']['average']) == (2, 1, 0.5)
    assert p['you']['by_mode'] == [{'label': 'Years', 'best': 0}, {'label': 'The 1970s', 'best': 1}]
    assert [h['mode'] for h in p['history']] == ['Years', 'The 1970s'] and p['left_today'] == 4
    assert [(b['user']['name'], b['best'], b['runs']) for b in p['board']] == [('Bo', 1, 2)]
    assert start(club, 'higher_lower', mode='1890').json['mode'] == ''               # not one of its modes: any year


def before_modes(rid):
    """A run as it was kept until Dec 2026, with its decade a number."""
    from app import app, db, QuizRound
    with app.app_context():
        r = db.session.get(QuizRound, rid)
        state = json.loads(r.state_json)
        r.state_json = json.dumps({**state, 'decade': int(state.pop('mode'))})
        db.session.commit()


def timed_and_scored(club, runtimes, scores):
    """Three films' running times and Rotten Tomatoes scores; what the other films had is taken away."""
    from app import app, db, Movie
    with app.app_context():
        films = Movie.query.filter(Movie.tmdb_id.between(970000, 979998)).order_by(Movie.id).all()
        for m in Movie.query:
            m.runtime_minutes = m.ratings_json = None
        for m, minutes, score in zip(films, runtimes, scores):
            m.runtime_minutes = minutes
            m.ratings_json = score and json.dumps([{'source': 'Internet Movie Database', 'value': '9.9/10'}, {'source': 'Rotten Tomatoes', 'value': score}])
        db.session.commit()
        return [m.title for m in films[:len(runtimes)]]


def test_higher_or_lower_by_running_time_and_critics_scores(club, monkeypatch):
    """Only films whose own we know, never two too close to call; the next one's stays hidden until the run is over."""
    import compare
    import quizzes
    monkeypatch.setattr(quizzes, 'MODE_FILMS', 3)
    turn_on(club, higher_lower=True)
    ways = lambda: [m['value'] for m in client(club['bo']).get('/api/play/higher-lower', query_string={'group_id': club['G']}).json['modes']]
    names = timed_and_scored(club, [90, 100, 118, None], ['40%', '45%', '90%', None])
    assert ways()[0] == '' and {'critics', 'runtime'} <= set(ways()) and not {'gross', 'seen', 'mixed'} & set(ways())      # (nobody knows what these made)
    for mode, label, own in (('runtime', 'running times', [90, 100, 118]), ('critics', 'critics’ scores', [40, 45, 90])):
        own = dict(zip(names, own))
        for _ in range(8):
            r = start(club, 'higher_lower', mode=mode).json
            cur, nxt = r['current'], r['next']
            assert (r['mode'], r['mode_label'], r['by']) == (mode, label, mode)
            assert cur['value'] == own[cur['title']] and nxt['value'] is None and nxt['year']         # its year says which film it is
            assert abs(own[nxt['title']] - cur['value']) >= compare.WAYS[mode].apart[0]                    # never the two that are close
            wrong = 'before' if own[nxt['title']] > cur['value'] else 'after'
            r = answer(club, r['id'], wrong).json
            assert r['done'] and not r['last']['right'] and r['next']['value'] == own[nxt['title']]
        r = start(club, 'higher_lower', mode=mode).json
        r = answer(club, r['id'], 'after' if own[r['next']['title']] > r['current']['value'] else 'before').json
        assert r['last'] == {'right': True, 'paid': 1}
        if not r['done']:
            answer(club, r['id'], 'after')
    timed_and_scored(club, [90, 100], ['40%', '45%'])                                                 # too few to play that way
    assert not {'runtime', 'critics'} & set(ways())


def test_a_run_keeps_what_it_was_asked_by(club, monkeypatch):
    """A score that moves in the middle of a call doesn't turn a right one wrong."""
    import quizzes
    monkeypatch.setattr(quizzes, 'MODE_FILMS', 2)
    turn_on(club, higher_lower=True)
    names = timed_and_scored(club, [None, None], ['40%', '90%'])
    r = start(club, 'higher_lower', mode='critics').json
    timed_and_scored(club, [None, None], ['95%', '20%'])
    assert answer(club, r['id'], 'after' if r['current']['title'] == names[0] else 'before').json['last']['right']


def test_what_we_looked_up_for_the_games_says_how_long_a_film_is(club):
    """The pool's films have no running time of their own."""
    import quizzes
    from app import app, db, FilmFacts, Group, PoolFilm
    from datetime import datetime
    with app.app_context():
        db.session.add(PoolFilm(tmdb_id=880001, title='The Long One', year=1990, vote_count=9000))
        db.session.add(PoolFilm(tmdb_id=880002, title='The Unknown One', year=1990, vote_count=9000))
        db.session.add(FilmFacts(tmdb_id=880001, runtime=200, asked_at=datetime(2026, 12, 1)))
        db.session.add(FilmFacts(tmdb_id=880002, runtime=0, asked_at=datetime(2026, 12, 1)))
        g = db.session.get(Group, club['G'])
        g.trivia_source = 'both'
        db.session.commit()
        films = {f.title: quizzes._values('runtime', g)(f) for f in quizzes._hl_films(g, 'runtime')}
        assert films['The Long One'] == 200 and 'The Unknown One' not in films


def test_both_posters_are_one_picture_that_stays_as_the_run_goes_on(club, monkeypatch):
    """For Discord, where a message has one picture. None at all when either film has no poster."""
    import io
    import poll_sheets
    from app import app, db, Movie
    from PIL import Image
    turn_on(club, higher_lower=True)

    def posters(url):
        with app.app_context():
            for m in Movie.query:
                m.poster_url = url(m)
            db.session.commit()
    posters(lambda m: None)
    assert start(club, 'higher_lower').json['sheet'] is None
    posters(lambda m: f'https://image.tmdb.org/t/p/w500/{m.id}.jpg')
    shade = lambda url: int(url.rsplit('/', 1)[1].split('.')[0]) * 37 % 200 + 20
    monkeypatch.setattr(poll_sheets, '_fetch', lambda url: Image.new('RGB', poll_sheets.CELL, (shade(url), 90, 60)))
    rid = start(club, 'higher_lower').json['id']
    r = answer(club, rid, 'after' if truth(rid) == 'before' else 'before').json
    r = start(club, 'higher_lower').json
    first = (r['sheet'], r['current']['poster_url'], r['next']['poster_url'])
    r = answer(club, r['id'], truth(r['id'])).json
    if not r['done']:
        assert r['sheet'] != first[0] and r['current']['poster_url'] == first[2]
    w, h = poll_sheets.CELL
    drawn = Image.open(io.BytesIO(client().get(first[0]).data)).convert('RGB')                        # asked for once the run has moved on
    assert drawn.size == (2 * w + 8, h)
    assert [abs(drawn.getpixel((x, h // 2))[0] - shade(url)) < 8 for x, url in ((w // 2, first[1]), (w + 8 + w // 2, first[2]))] == [True, True]


def test_a_double_tap_never_answers_the_next_film(club):
    turn_on(club, higher_lower=True)
    r = start(club, 'higher_lower').json
    choice = 'before' if truth(r['id']) == 'before' else 'after'
    tap = {'group_id': club['G'], 'round_id': r['id'], 'turn': r['turn'], 'choice': choice}
    bo = client(club['bo'])
    first = bo.post('/api/quizzes/answer', json=tap).json
    assert first['score'] == 1 and first['turn'] != r['turn']
    again = bo.post('/api/quizzes/answer', json=tap)
    assert again.status_code == 409 and again.json['code'] == 'stale'
    assert start(club, 'higher_lower').json['score'] == 1                   # still the same run, one answer in


def test_a_round_carried_past_midnight_keeps_its_cap(club, monkeypatch):
    """Five kernels a day from a game: a run started before midnight isn't a way round it."""
    import quizzes
    from datetime import date
    turn_on(club, higher_lower=True)
    monkeypatch.setattr(quizzes, 'today', lambda group=None: date(2026, 12, 21))
    r = start(club, 'higher_lower').json
    monkeypatch.setattr(quizzes, 'today', lambda group=None: date(2026, 12, 22))
    for _ in range(7):
        r = answer(club, r['id'], truth(r['id'])).json
        if r['done']:
            break
    assert r['score'] > quizzes.DAILY_CAP and r['earned'] == quizzes.DAILY_CAP and r['left_today'] == 0


def test_a_day_thats_paid_its_five_pays_no_more_the_day_after(club, monkeypatch):
    """The run counts for the day it began, so what that day had paid already counts against it."""
    import quizzes
    from datetime import date
    from app import app, db, QuizRound
    turn_on(club, higher_lower=True)
    monkeypatch.setattr(quizzes, 'today', lambda group=None: date(2026, 12, 21))
    r = start(club, 'higher_lower').json
    with app.app_context():
        mine = db.session.get(QuizRound, r['id'])
        db.session.add(QuizRound(group_id=mine.group_id, user_id=mine.user_id, kind='higher_lower', day=date(2026, 12, 21), state_json='{}', status='done', earned=4))
        db.session.commit()
    monkeypatch.setattr(quizzes, 'today', lambda group=None: date(2026, 12, 22))
    assert r['left_today'] == 5
    for _ in range(3):
        r = answer(club, r['id'], truth(r['id'])).json
    assert r['score'] == 3 and r['earned'] == 1


def test_another_clubs_quotes_stay_out_of_the_games(club):
    from app import app, db, Group, Quote
    import quizzes
    import random
    import trivia
    turn_on(club, who_said=True)
    with app.app_context():
        other = Group(name='Other Club', slug='other-club', is_public=False)
        db.session.add(other)
        db.session.flush()
        for q in Quote.query:                                               # only the other club's is left
            q.group_id = other.id
        db.session.commit()
        assert quizzes._ws_start(db.session.get(Group, club['G']), random.Random(1)) is None
        assert quizzes._ws_start(db.session.get(Group, other.id), random.Random(1))['quote'].startswith('Here')
        for n in range(40):
            q = trivia.make_question(db.session.get(Group, club['G']), trivia.today(), rng=random.Random(n), recent=set())
            assert not q or q['kind'] != 'quote'


def test_who_said_it_is_the_best_match_or_nobody():
    """E2: sharing a surname, a title or a small word doesn't make two characters one."""
    from quizzes import _speaker
    corleones = ['Don Vito Corleone', 'Michael Corleone', 'Sonny Corleone', 'Tom Hagen']
    assert _speaker(corleones, 'Michael Corleone') == 'Michael Corleone'
    assert _speaker(corleones, 'Vito Corleone') == 'Don Vito Corleone'
    assert _speaker(corleones, 'Corleone') is None                              # which one?
    assert _speaker(['The Wicked Witch', 'Dorothy', 'The Scarecrow'], 'The Wizard') is None
    assert _speaker(['Mr. Pink', 'Mr. White', 'Mr. Orange'], 'Mr. White') == 'Mr. White'
    assert _speaker(['Mr. Pink', 'Mr. White'], 'Mr. Blonde') is None
    assert _speaker(['Thomas Howard', 'Thomas Wake'], 'Thomas Wake') == 'Thomas Wake'
    assert _speaker(['Rick Blaine', 'Ilsa Lund'], 'Rick') == 'Rick Blaine'
    assert _speaker(['Dr. David Bowman', 'HAL 9000 (voice)'], 'Dave Bowman') == 'Dr. David Bowman'
    assert _speaker(['Daniel Plainview', 'Eli Sunday'], 'Daniel Plainview, last line') == 'Daniel Plainview'
    assert _speaker(['Buzz Lightyear', 'Woody'], 'Woody & Buzz') is None


def test_a_quote_that_names_its_speaker_isnt_asked(club):
    from app import app, db, Quote
    turn_on(club, who_said=True)
    with app.app_context():
        Quote.query.delete()
        db.session.add(Quote(text='They call me Rick around here.', movie='Casablanca', character='Rick'))
        db.session.commit()
    assert start(club, 'who_said').status_code == 400


def test_an_answer_that_isnt_one_of_the_choices_costs_nothing(club):
    turn_on(club, who_said=True, higher_lower=True)
    r = start(club, 'who_said').json
    for choice in (4, -1, None, 'x', True):
        assert (answer(club, r['id'], choice).status_code, answer(club, r['id'], choice).json) == (400, {'error': 'Pick one of the answers.'})
    r = answer(club, r['id'], (r['options'].index('Rick Blaine') + 1) % 4).json         # still there to answer
    assert r['done'] and r['picked'] == (r['answer'] + 1) % 4 and r['last']['right'] is False
    run = start(club, 'higher_lower').json
    assert answer(club, run['id'], 2).json == {'error': 'Before or after?'} and 'picked' in run and run['picked'] is None


def test_higher_or_lower_leaves_out_a_title_two_films_share(club):
    """E6: the next film is shown without its year, so nobody could tell which one it is."""
    import quizzes
    from app import app, db, Group, Movie
    with app.app_context():
        db.session.add_all([Movie(title='Alpha', release_year='2018', tmdb_id=971000, genres='drama'),
                            Movie(title='Kilo', release_year='1988', tmdb_id=971001, genres='drama')])
        db.session.commit()
        titles = [f.title.lower() for f in quizzes._hl_films(db.session.get(Group, club['G']))]
    assert 'alpha' not in titles and {'kilo', 'bravo'} <= set(titles)


def test_two_presses_at_once_are_one_round(club, monkeypatch):
    """The other press gets there while this one's question is being picked."""
    turn_on(club, higher_lower=True)
    import quizzes
    from app import app, db, Group, QuizRound, User
    real, inside = quizzes.RULES['higher_lower'], []
    with app.app_context():
        g, ana = db.session.get(Group, club['G']), db.session.get(User, club['ana'])

        def pick(*a, **how):
            state = real[0](*a, **how)
            if not inside:
                inside.append(1)
                inside.append(quizzes.start(g, ana, 'higher_lower')[0].id)
            return state
        monkeypatch.setitem(quizzes.RULES, 'higher_lower', (pick, *real[1:]))
        r, err = quizzes.start(g, ana, 'higher_lower')
        assert err is None and r.id == inside[1] and QuizRound.query.filter_by(status='open').count() == 1


def test_something_to_send_and_the_same_on_its_card(club):
    turn_on(club, higher_lower=True)
    r = start(club, 'higher_lower').json
    while not r['done']:
        r = answer(club, r['id'], 'before').json
    assert r['send']['marks'].count('🎟️') == min(r['score'], 12) and r['send']['title'].startswith('Higher or lower')
    card = client().get(f"/api/internal/quizzes/{r['id']}/card", headers=H, query_string={'group_id': club['G'], 'public': '1'}).json
    assert card['marks'] == r['send']['marks']
