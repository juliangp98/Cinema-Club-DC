"""Nothing of TMDB's is kept for more than six months (tmdb_terms.py): it's asked again at five, a few films at a time, and
what it doesn't answer about in time goes. A theatre's words, OMDb's, and people's own stay. TMDB is faked throughout."""
import json
from collections import Counter
from datetime import date, datetime, timedelta

import pytest

from helpers import setup_db

IMG = 'https://image.tmdb.org/t/p/'
MINE = ('title', 'awards', 'ratings_json', 'content_rating')


class Tmdb:
    """Answers with this round's version of everything ('v1', then what `round` says), and remembers what it was asked."""
    def __init__(self):
        self.asked, self.gone, self.bad, self.down, self.round = [], set(), set(), False, 'v1'
        self.lost, self.no_plot = set(), set()                                      # a 404 that isn't TMDB's own; films without an overview
        self.found, self.searched = [], []                                          # films a search finds: (number, title, year); what was searched for

    def get(self, url, headers=None, params=None, timeout=None):
        import requests
        path = url.split('/3', 1)[1]
        self.asked.append(path)
        if self.down or path in self.bad:
            raise requests.ConnectionError('no answer')
        r, v = requests.Response(), self.round
        r.status_code = 404 if path in self.gone | self.lost else 200
        if r.status_code == 404:
            r._content = json.dumps({'success': False, 'status_code': 34, 'status_message': 'Not found.'} if path in self.gone else {'error': 'no route'}).encode()
            return r
        if path == '/search/movie':
            self.searched.append((params['query'], params['year']))
            r._content = json.dumps({'results': [{'id': n, 'title': title, 'release_date': f'{year}-02-03'} for n, title, year in self.found]}).encode()
            return r
        kind, tid = path.strip('/').split('/')[:2]
        person = lambda name, **k: {'id': 5, 'name': name, 'profile_path': f'/{name[:3]}-{v}.jpg', **k}
        r._content = json.dumps({
            'movie': {'id': tid, 'title': f'Film {tid}', 'imdb_id': f'tt{tid}', 'overview': '' if path in self.no_plot else f'Plot {v}', 'runtime': 90 + int(v[1:]), 'release_date': '1990-02-03',
                      'poster_path': f'/{tid}-{v}.jpg', 'backdrop_path': f'/b-{v}.jpg', 'tagline': f'Tagline {v}', 'vote_average': 7.5, 'vote_count': 10,
                      'popularity': 3, 'original_language': 'fr', 'genres': [{'id': 18, 'name': 'Drama' if v == 'v1' else 'Comedy'}],
                      'credits': {'cast': [person('Ann Actor', character='Ann')], 'crew': [person('Dee Director', job='Director')]},
                      'videos': {'results': [{'site': 'YouTube', 'type': 'Trailer', 'name': 'Official', 'key': f'key-{v}'}]},
                      'images': {'backdrops': [{'file_path': f'/s-{v}.jpg'}]}, 'cast': [person('Ann Actor')]},
            'tv': {'id': tid, 'poster_path': f'/tv-{v}.jpg'}, 'person': person('Pat Person'),
            'search': {'results': [person('Someone Else'), person('Sam Solo')]}}[kind]).encode()
        return r


@pytest.fixture
def world(monkeypatch):
    """Four of our films, two of the pool's, and a clock to move."""
    import app as core
    import enrich
    import film_facts
    import tmdb_terms
    setup_db()
    fake, start = Tmdb(), datetime(2027, 1, 1, 12)
    fake.now = start
    fake.later = lambda **k: setattr(fake, 'now', fake.now + timedelta(**k))
    fake.days = lambda n: [(fake.later(days=1), look()) for _ in range(n)]          # that many, with a sweep each
    monkeypatch.setattr(core, '_utcnow_naive', lambda: fake.now)
    monkeypatch.setattr(enrich._http, 'get', fake.get)
    monkeypatch.setattr(enrich, 'enrich_from_omdb', lambda *a, **k: pytest.fail('OMDb was asked'))
    monkeypatch.setattr(film_facts.time, 'sleep', lambda s: None)
    monkeypatch.setattr(film_facts, '_last', set())
    monkeypatch.setattr(film_facts, '_odd', set())
    monkeypatch.delenv('BACKUP_DIR', raising=False)
    monkeypatch.setattr(tmdb_terms, '_off', {})
    monkeypatch.setenv('TMDB_API_TOKEN', 'x')
    with core.app.app_context():
        db = core.db
        for model in (core.PoolFilm, core.FilmFacts, core.LetterboxdEntry, core.Stub, core.PollOption, core.PosterColor, core.ActivityEvent):
            model.query.delete()
        core.BotSetting.query.filter(core.BotSetting.key.like('tmdb_%')).delete(synchronize_session=False)
        core.Movie.query.update({'tmdb_id': None})
        old = {'tmdb_id': 1, 'director': 'Dee Director', 'starring': 'Ann Actor', 'description': 'Plot v0', 'release_year': '1990', 'runtime_minutes': 88,
               'poster_url': f'{IMG}w500/1-v0.jpg', 'crew_json': json.dumps([{'name': 'Dee Director', 'job': 'Director'}]),
               'cast_json': json.dumps([{'name': 'Ann Actor', 'character': 'Ann'}]), 'genres': 'drama,musical', 'awards': 'Won 2 Oscars',
               'ratings_json': '[]', 'content_rating': 'PG', 'details_refreshed_at': start}
        db.session.add_all([
            core.Movie(title='All theirs', **old),
            core.Movie(title='Venue poster', **{**old, 'tmdb_id': 2, 'poster_url': 'https://afisilver.test/p.jpg', 'description': 'The theatre wrote this.'}),
            core.PoolFilm(tmdb_id=3, title='Known', year=1990, vote_count=9000, refreshed_at=start),
            core.PoolFilm(tmdb_id=4, title='Deep cut', year=1990, vote_count=90, refreshed_at=start)])
        db.session.commit()
    yield fake


def look(sweep=True):
    """One of the server's looks (every ten minutes), with the daily sweep unless told otherwise."""
    import film_facts
    from app import app
    with app.app_context():
        film_facts._swept = None if sweep else film_facts.time.monotonic()
        try:
            film_facts._look()
        except film_facts.Unreachable:
            return False
        return True


def notes():
    return [json.loads(e['payload_json'])['message'] for e in rows('ActivityEvent', kind='owner_note')]


def weekly():
    """The weekly list is in, with both the pool's films on it."""
    from app import app, db, PoolFilm, _utcnow_naive
    with app.app_context():
        PoolFilm.query.update({'refreshed_at': _utcnow_naive()})
        db.session.commit()


def film(title):
    from app import app, Movie
    with app.app_context():
        m = Movie.query.filter_by(title=title).one()
        return {c.name: getattr(m, c.name) for c in Movie.__table__.columns}


def rows(model, **by):
    import app as core
    with core.app.app_context():
        m = getattr(core, model)
        return [{c.name: getattr(x, c.name) for c in m.__table__.columns} for x in m.query.filter_by(**by)]


def add(*things):
    from app import app, db
    with app.app_context():
        db.session.add_all(things)
        db.session.commit()
        return [t.id for t in things]


# ─── When ─────────────────────────────────────────────────────────────────────

def play(monkeypatch, asked, start, days, down=lambda day: False):
    """Look every ten minutes for that many days. {day: films asked}, and how old each was then."""
    import app as core
    import tmdb_terms
    now = [start]
    monkeypatch.setattr(core, '_utcnow_naive', lambda: now[0])
    monkeypatch.setattr(tmdb_terms, '_off', {})
    by_day, ages = Counter(), []
    for n in range(days * 144):
        now[0] = start + timedelta(minutes=10 * n)
        day = (now[0] - start).days
        if n % 6 == 0 or any(at < now[0] - tmdb_terms.OLD for at in asked.values()):
            for tid in tmdb_terms.turn(asked):
                if not down(day):
                    ages.append(now[0] - asked[tid])
                    asked[tid] = now[0]
                    by_day[day] += 1
    return by_day, ages


def test_a_first_hours_films_come_round_spread_over_days(monkeypatch):
    start = datetime(2027, 1, 1)
    asked = {n: start - timedelta(days=149) + timedelta(seconds=n) for n in range(1200)}      # all within twenty minutes
    by_day, ages = play(monkeypatch, asked, start, 6)
    assert sum(by_day.values()) == 1200 and max(by_day.values()) == 576 and len(by_day) == 3
    assert max(ages) < timedelta(days=153)
    spread = sorted(asked.values())
    assert spread[-1] - spread[0] > timedelta(days=2)                              # so the round after that one is spread too


def test_after_a_long_outage_they_still_make_it_a_day_at_a_time(monkeypatch):
    start = datetime(2027, 1, 1)
    asked = {n: start - timedelta(days=172) + timedelta(seconds=n) for n in range(4550)}
    by_day, ages = play(monkeypatch, asked, start, 7, down=lambda day: day < 1)
    assert len(ages) == 4550 and max(ages) < timedelta(days=178) and max(by_day.values()) < 1300


def test_one_it_fails_on_waits_a_day_and_holds_nothing_up(world):
    import tmdb_terms
    from app import app
    look()
    world.later(days=151)
    world.bad = {'/movie/1'}
    world.asked.clear()
    assert look() and '/movie/3' in world.asked and world.asked.count('/movie/1') == 1
    look()
    assert world.asked.count('/movie/1') == 1
    world.later(days=1, minutes=1)
    world.bad = set()
    with app.app_context():
        assert not tmdb_terms.waiting(1)
    look()
    assert world.asked.count('/movie/1') == 2 and film('All theirs')['description'] == 'Plot v1'


# ─── Our own films ────────────────────────────────────────────────────────────

def test_every_copy_is_renewed_and_nobody_elses_words_are(world):
    was = film('Venue poster')
    look()
    m, v = film('All theirs'), film('Venue poster')
    assert (m['description'], m['runtime_minutes'], m['poster_url'], m['trailer_key']) == ('Plot v1', 91, f'{IMG}w500/1-v1.jpg', 'key-v1')
    assert set(m['genres'].split(',')) == {'drama', 'musical'} and m['trailer_link'].endswith('key-v1')
    assert (v['poster_url'], v['description']) == ('https://afisilver.test/p.jpg', 'The theatre wrote this.')
    assert v['tagline'] == 'Tagline v1' and [v[k] for k in MINE] == [was[k] for k in MINE]
    world.asked.clear()
    look()
    assert not world.asked                                                          # once in five months
    world.round = 'v2'
    world.later(days=151)
    weekly()
    look()
    m, v = film('All theirs'), film('Venue poster')
    assert sorted(world.asked) == ['/movie/1', '/movie/2', '/movie/3']
    assert (m['description'], m['poster_url'], m['genres']) == ('Plot v2', f'{IMG}w500/1-v2.jpg', 'comedy,musical')     # OMDb's genre stays
    assert (v['poster_url'], v['description'], v['awards']) == ('https://afisilver.test/p.jpg', 'The theatre wrote this.', 'Won 2 Oscars')
    p, = rows('PoolFilm', tmdb_id=3)
    assert (p['tagline'], p['title']) == ('Tagline v2', 'Known')
    f, = rows('FilmFacts', tmdb_id=3)
    assert json.loads(f['stills_json']) == ['/s-v2.jpg'] and f['asked_at'] == world.now and f['genres'] == 'comedy'


def test_the_scraper_says_what_is_tmdbs(world):
    from app import app, db, Movie
    from scrapers.sync import _apply_movie_fields
    venue = {'title': 'New', 'description': 'From the venue.', 'poster_url': 'https://v.test/p.jpg', 'runtime_minutes': 100, 'director': 'V. Enue'}
    crew = json.dumps([{'name': 'Dee Director', 'job': 'Director'}])
    with app.app_context():
        m = Movie(title='New')
        db.session.add(m)
        _apply_movie_fields(m, venue, None)
        assert not m.tmdb_fields
        _apply_movie_fields(m, venue, {'tmdb_id': 9, 'poster_url': f'{IMG}w500/9.jpg', 'release_year': '1990', 'director': 'From OMDb', 'crew_json': '[]'})
        assert set(m.tmdb_fields.split(',')) == {'poster_url', 'release_year'} and m.description == 'From the venue.'
        _apply_movie_fields(m, venue, {'tmdb_id': 9, 'director': 'Dee Director', 'crew_json': crew})      # TMDB has no poster now: the venue's
        assert m.poster_url == venue['poster_url'] and set(m.tmdb_fields.split(',')) == {'release_year', 'director'}
        db.session.rollback()


def test_two_films_made_one_remember_whose_is_whose(world):
    from app import app, Movie
    from references import fill_gaps
    with app.app_context():
        keep, dup = Movie(title='A', description='Ours.', tmdb_fields=''), Movie(title='A', tmdb_id=9, description='T', tagline='T', runtime_minutes=90,
                                                                                tmdb_fields='description,runtime_minutes')
        fill_gaps(keep, dup)
        assert keep.description == 'Ours.' and keep.runtime_minutes == 90 and keep.tmdb_fields == 'runtime_minutes'


# ─── What goes ────────────────────────────────────────────────────────────────

def theirs(user=1):
    """Someone's diary entry and two stubs, with TMDB's details beside their own words."""
    from app import LetterboxdEntry, Stub
    day = date(2026, 12, 1)
    return add(LetterboxdEntry(user_id=user, guid='g1', title='Film 7', year=1990, tmdb_id=7, watched_on=day, rating=4.5, review='Loved it.',
                               genres='drama', runtime=80, details_at=datetime(2027, 1, 1)),
               Stub(user_id=user, title='Film 7', title_key='film 7', year=1990, tmdb_id=7, seen_on=day, source='letterboxd', rating=4.5, review='Loved it.',
                    poster_url=f'{IMG}w342/7-v0.jpg', created_at=datetime(2027, 1, 1)),
               Stub(user_id=user, title='Film 8', title_key='film 8', year=1990, poster_of=8, seen_on=day, source='post', rating=3,
                    poster_url=f'{IMG}w342/8-v0.jpg', created_at=datetime(2027, 1, 1)))


OWN_WORDS = ('title', 'year', 'rating', 'review', 'source', 'seen_on', 'watched_on')
own_words = lambda: [{k: r.get(k) for k in OWN_WORDS} for m in ('LetterboxdEntry', 'Stub') for r in rows(m)]


def test_six_months_without_an_answer_and_it_all_goes_then_comes_back(world):
    theirs()
    words = own_words()
    assert look()
    assert (rows('LetterboxdEntry')[0]['runtime'], rows('LetterboxdEntry')[0]['language']) == (91, 'fr') and [s['poster_url'][-6:] for s in rows('Stub')] == ['v1.jpg', 'v1.jpg']
    mine = {k: film('All theirs')[k] for k in MINE}
    world.down = True
    world.later(days=177)
    assert not look() and film('All theirs')['description'] == 'Plot v1' and rows('PoolFilm', tmdb_id=3)[0]['tagline']
    world.days(3)                                                                   # over on the 179th, all at once: one day more
    m, v = film('All theirs'), film('Venue poster')
    assert not any(m[k] for k in ('description', 'poster_url', 'tagline', 'cast_json', 'director', 'release_year', 'runtime_minutes', 'trailer_link', 'imdb_id'))
    assert m['genres'] == 'musical' and m['tmdb_id'] == 1 and {k: m[k] for k in MINE} == mine
    assert (v['poster_url'], v['description'], v['tagline']) == ('https://afisilver.test/p.jpg', 'The theatre wrote this.', None)
    assert own_words() == words and not rows('LetterboxdEntry')[0]['runtime'] and not rows('LetterboxdEntry')[0]['language'] and not any(s['poster_url'] for s in rows('Stub'))
    assert not any(f['cast_names'] or f['stills_json'] for f in rows('FilmFacts'))
    world.down, world.round = False, 'v3'
    assert look()
    m = film('All theirs')
    assert (m['description'], m['runtime_minutes'], m['poster_url']) == ('Plot v3', 93, f'{IMG}w500/1-v3.jpg') and m['genres'] == 'comedy,musical'


def test_without_a_token_the_time_still_runs_out(world, monkeypatch):
    look()
    monkeypatch.delenv('TMDB_API_TOKEN')
    monkeypatch.setattr('enrich._tmdb_token', lambda: '')
    world.asked.clear()
    world.later(days=179)
    look(), world.days(1)
    assert not world.asked and not film('All theirs')['description']
    assert len(notes()) == 2 and 'is missing' in notes()[0] and "hasn't answered in time" in notes()[1]


def test_a_missing_key_is_said_before_anything_goes(world, monkeypatch):
    """The first start after the update, without one: a month until the first of it goes, and the owner hears after a day."""
    monkeypatch.setenv('TMDB_API_TOKEN', '')
    from_before(details_refreshed_at=None)
    assert look() and not notes()
    world.days(1)
    said, = notes()
    assert "key for TMDB" in said and 'is missing' in said and 'TMDB_API_TOKEN on the server is empty' in said and 'January 31' in said
    assert "hasn't answered" not in said and film('All theirs')['poster_url']
    world.days(20)
    assert notes() == [said]
    monkeypatch.setenv('TMDB_API_TOKEN', 'x')
    look()
    monkeypatch.setenv('TMDB_API_TOKEN', '')
    look(), world.days(1)
    assert len(notes()) == 2                                                        # another time, another note


def test_a_site_that_never_had_a_key_isnt_told_about_it(world, monkeypatch):
    from app import app, db, Movie, PoolFilm
    monkeypatch.setenv('TMDB_API_TOKEN', '')
    with app.app_context():
        Movie.query.update({'tmdb_id': None})
        PoolFilm.query.delete()
        db.session.commit()
    look(), world.days(3)
    assert not notes()


# ─── TMDB says it hasn't got a film ───────────────────────────────────────────

def test_a_film_tmdb_dropped_goes_the_second_time_it_says_so(world, capsys):
    theirs()
    look()
    words, was = own_words(), film('All theirs')
    world.later(days=151)
    weekly()
    world.gone = {'/movie/1', '/movie/7'}
    look()
    assert film('All theirs') == was and rows('LetterboxdEntry')[0]['genres'] == 'drama'      # once isn't enough
    f, = rows('FilmFacts', tmdb_id=1)
    assert f['missing_at'] == world.now and f['asked_at'] == datetime(2027, 1, 1, 12) and f['cast_names']
    world.asked.clear()
    world.later(hours=23)
    look()
    assert '/movie/1' not in world.asked
    world.later(hours=2)
    look()
    m = film('All theirs')
    assert (m['tmdb_id'], m['tmdb_was'], m['description'], m['poster_url']) == (None, 1, None, None) and m['awards'] == 'Won 2 Oscars'
    assert own_words() == words and rows('LetterboxdEntry')[0]['genres'] is None and film('Venue poster')['tagline'] == 'Tagline v1'
    said = capsys.readouterr().out
    assert 'TMDB no longer has "All theirs" (1)' in said and 'TMDB no longer has "Film 7" (7)' in said
    note, = notes()
    assert "TMDB doesn't have All theirs anymore" in note and 'Film 7' not in note   # (that one has no page here)


def test_one_wrong_404_changes_nothing(world):
    look()
    world.later(days=151)
    weekly()
    world.gone, world.round = {'/movie/1'}, 'v2'
    look()
    world.gone = set()
    world.days(2)
    f, = rows('FilmFacts', tmdb_id=1)
    assert film('All theirs')['description'] == 'Plot v2' and film('All theirs')['tmdb_id'] == 1 and f['missing_at'] is None
    world.gone = {'/movie/1'}                                                       # months later: the first time again
    world.later(days=151)
    weekly()
    look()
    assert film('All theirs')['tmdb_id'] == 1


def test_a_404_that_isnt_tmdbs_own_is_no_answer(world):
    look()
    world.later(days=151)
    weekly()
    world.lost = {'/movie/1', '/movie/2', '/movie/3'}
    assert not look()
    world.days(3)
    assert film('All theirs')['tmdb_id'] == 1 and not any(f['missing_at'] for f in rows('FilmFacts'))


def test_when_every_film_is_gone_its_tmdb_not_the_films(world):
    """Even with its own code, and on the second day."""
    from app import Stub
    add(Stub(user_id=1, title='Film 77', title_key='film 77', tmdb_id=77, seen_on=date(2026, 1, 1), source='site', poster_url=f'{IMG}w500/x.jpg'))
    look()
    was = film('All theirs'), film('Venue poster'), rows('Stub'), [p['tagline'] for p in rows('PoolFilm')]
    world.later(days=151)
    weekly()
    world.gone = {f'/movie/{n}' for n in (1, 2, 3, 4, 77)}
    assert not look()
    for _ in range(4):
        world.later(days=1)
        weekly()
        look()
    assert (film('All theirs'), film('Venue poster'), rows('Stub'), [p['tagline'] for p in rows('PoolFilm')]) == was
    world.gone, world.round = set(), 'v2'
    world.days(2)
    assert film('All theirs')['description'] == 'Plot v2' and not any(f['missing_at'] for f in rows('FilmFacts'))


def test_several_really_gone_get_their_turn_a_couple_at_a_time(world):
    from app import PoolFilm
    add(*[PoolFilm(tmdb_id=n, title=f'Pool {n}', year=1990, vote_count=9000, refreshed_at=world.now) for n in range(20, 26)])
    world.gone = {f'/movie/{n}' for n in range(20, 26)}
    assert not look()                                                               # six of nine at once
    assert film('All theirs')['description'] == 'Plot v1'                           # what it did answer is kept
    for _ in range(4):
        assert look()
    seen = lambda: [f['tmdb_id'] for f in rows('FilmFacts') if f['missing_at']]
    assert seen() == [20, 21, 22, 23, 24, 25]
    world.later(days=1, minutes=1)
    for _ in range(3):
        assert look()
    assert not seen() and [f['tries'] for f in rows('FilmFacts') if f['tmdb_id'] > 19] == [1] * 6


# ─── A film it dropped, looked for again ──────────────────────────────────────

def drop(world, *numbers):
    """TMDB says twice, a day apart, that it hasn't got these."""
    look()
    world.later(days=151)
    weekly()
    world.gone = {f'/movie/{n}' for n in numbers}
    look()
    world.later(days=1, minutes=1)
    look()
    assert all(m['tmdb_id'] is None for m in rows('Movie') if m['tmdb_was'] in numbers) and world.gone


def fans():
    """A stub and a diary entry of All theirs, that say TMDB's number for it."""
    from app import LetterboxdEntry, Stub
    day, made = date(2026, 12, 1), datetime(2027, 1, 1)
    add(LetterboxdEntry(user_id=1, guid='g9', title='All theirs', year=1990, tmdb_id=1, watched_on=day, rating=4, genres='drama', runtime=88, details_at=made),
        Stub(user_id=1, title='All theirs', title_key='all theirs', year=1990, tmdb_id=1, seen_on=day, source='letterboxd', rating=4,
             poster_url=f'{IMG}w342/1-v0.jpg', created_at=made))


def test_a_dropped_film_no_theatre_lists_is_found_under_its_new_number(world, capsys):
    import stubs
    from app import app, Stub
    fans()
    drop(world, 1)
    was = film('All theirs')
    assert world.searched == [('All theirs', '1990')] and not was['poster_url']     # at once
    look(), world.days(6)
    assert len(world.searched) == 1
    world.found, world.round = [(76, 'All Theirs Too', 1990), (77, 'All theirs', 2028), (78, 'ALL THEIRS', 1990)], 'v3'
    world.days(2)                                                                   # and a week later
    m = film('All theirs')
    assert len(world.searched) == 2 and (m['id'], m['tmdb_id'], m['year_until'], m['tmdb_was']) == (was['id'], 78, None, None)
    assert (m['description'], m['poster_url'], m['release_year'], m['awards']) == ('Plot v3', f'{IMG}w500/78-v3.jpg', '1990', 'Won 2 Oscars')
    assert [e['genres'] for e in rows('LetterboxdEntry')] == ['comedy,musical'] and rows('FilmFacts', tmdb_id=78)[0]['cast_names'] == 'Ann Actor'
    with app.app_context():                                                         # what people did with it is still its own
        s = Stub.query.one()
        assert s.tmdb_id == 78 and stubs.ours([s])[s.id].id == m['id']
    assert 'TMDB has "All theirs" as 78 now' in capsys.readouterr().out
    world.asked.clear()
    world.days(9)
    assert not world.asked and len(world.searched) == 2


def test_one_thats_back_under_its_own_number_is_itself_again(world):
    drop(world, 1)
    world.found = [(1, 'All theirs', 1990)]                                         # the search still knows it, and TMDB doesn't
    world.days(8)
    assert film('All theirs')['tmdb_id'] is None and len(notes()) == 1
    world.gone = set()
    world.days(7)
    m = film('All theirs')
    assert m['tmdb_id'] == 1 and m['description'] == 'Plot v1' and m['year_until'] is None and len(notes()) == 1


def test_its_old_number_goes_first(world):
    """TMDB said twice it had no such film, and has it again: a namesake the search puts first isn't it."""
    fans()
    drop(world, 1)
    world.gone, world.found = set(), [(50, 'All theirs', 1990), (1, 'All theirs', 1990)]
    world.days(8)
    m = film('All theirs')
    assert (m['tmdb_id'], m['year_until']) == (1, None) and {s['tmdb_id'] for s in rows('Stub')} == {1} and len(notes()) == 1


def test_two_films_with_the_title_and_year_are_the_owners_to_tell_apart(world, monkeypatch, capsys):
    import backfill_enrichment
    fans()
    drop(world, 1)
    world.found = [(50, 'All theirs', 1990), (78, 'All theirs', 1990), (79, 'All theirs', 1991)]
    world.days(16)
    m = film('All theirs')
    assert (m['tmdb_id'], m['tmdb_was']) == (None, 1) and {s['tmdb_id'] for s in rows('Stub')} == {1}
    told, = [n for n in notes() if '2 films with that title and year' in n]
    assert 'themoviedb.org/movie/50, https://www.themoviedb.org/movie/78.' in told and f"--film {m['id']} --tmdb NUMBER" in told and '/79' not in told

    def run(page, number):
        monkeypatch.setattr('sys.argv', ['backfill_enrichment.py', '--film', str(page), '--tmdb', str(number)])
        monkeypatch.setattr(backfill_enrichment, 'consolidate_catalog', lambda: pytest.fail('the rest of the catalog was gone over'))
        backfill_enrichment.main()
        return capsys.readouterr().out
    world.gone.add('/movie/404')
    assert 'TMDB has no film 404' in run(m['id'], 404) and "isn't of a film TMDB dropped" in run(9999, 78)
    assert "isn't of a film TMDB dropped" in run(film('Venue poster')['id'], 78) and film('All theirs')['tmdb_id'] is None
    assert 'All theirs is film 78 at TMDB now, with its details back.' in run(m['id'], 78)
    now = film('All theirs')
    assert (now['id'], now['tmdb_id'], now['year_until'], now['tmdb_was']) == (m['id'], 78, None, None) and now['description'] == 'Plot v1'
    assert {s['tmdb_id'] for s in rows('Stub')} == {78}


def test_the_owner_cant_link_a_film_from_another_year(world):
    import film_facts
    from app import app, db, Movie
    drop(world, 1)
    with app.app_context():
        m = Movie.query.filter_by(title='All theirs').one()
        m.release_year = '1960'
        db.session.commit()
        assert film_facts.link(m.id, 78) == 'Nothing changed: film 78 is from 1990, and All theirs is from 1960.' and m.tmdb_id is None


def test_its_looked_for_until_its_year_has_gone(world):
    """Its year was TMDB's, so it goes six months after TMDB last answered; from then on nothing says it's the same film."""
    drop(world, 1)
    until = film('All theirs')['year_until']
    assert until == datetime(2027, 1, 1, 12) + timedelta(days=178)
    world.found = [(77, 'All theirs', 2028)]                                        # a later one, all along
    while world.now + timedelta(days=1) < until:
        world.days(1)
    n = len(world.searched)
    assert n == 4 and film('All theirs')['release_year'] == '1990'
    world.days(1)
    world.found = [(78, 'All theirs', 1990)]
    world.days(20)
    assert film('All theirs')['release_year'] is None and film('All theirs')['tmdb_id'] is None and len(world.searched) == n


def test_a_few_at_a_time_and_no_answer_isnt_a_look(world):
    from app import Movie
    look()
    add(*[Movie(title=f'Gone {n}', release_year='1950', tmdb_fields='release_year', year_until=world.now + timedelta(days=20), tmdb_was=n) for n in range(50, 55)])
    world.down = True
    assert not look()
    world.down = False
    look()
    assert [q for q, _ in world.searched] == ['Gone 50', 'Gone 51', 'Gone 52']
    look(), look()
    assert [q for q, _ in world.searched] == [f'Gone {n}' for n in range(50, 55)]


def test_trouble_with_one_of_them_doesnt_hold_up_the_rest(world, monkeypatch, capsys):
    import film_facts
    from app import Movie
    look()
    add(*[Movie(title=f'Gone {n}', release_year='1950', tmdb_fields='release_year', year_until=world.now + timedelta(days=20), tmdb_was=n) for n in (50, 51)])
    ask = film_facts._numbers
    monkeypatch.setattr(film_facts, '_numbers', lambda names, year: int('x') if names == ['Gone 50'] else ask(names, year))
    assert look() and look() and world.searched == [('Gone 51', '1950')]
    assert 'looking for "Gone 50" again: ValueError' in capsys.readouterr().out


def test_two_pages_for_one_film_are_the_owners_to_make_one(world, monkeypatch):
    import backfill_enrichment
    import stubs
    from app import app, Movie, Stub
    fans()
    drop(world, 1)
    new, = add(Movie(title='All theirs', title_normalized='all theirs', tmdb_id=78, release_year='1990', tmdb_fields='release_year', poster_url=f'{IMG}w500/78.jpg'))
    world.found = [(78, 'All theirs', 1990)]
    world.days(16)
    pages = lambda: {m['id']: m['tmdb_id'] for m in rows('Movie', title='All theirs')}
    old, = [i for i in pages() if i != new]
    assert pages() == {old: None, new: 78} and len(world.searched) == 3
    told, = [n for n in notes() if 'two pages' in n]
    assert f'/films/{old} ' in told and f'/films/{new} ' in told and f'backfill_enrichment.py --film {old} --tmdb 78' in told and "can't be undone" in told
    monkeypatch.setattr('sys.argv', ['backfill_enrichment.py', '--film', str(old), '--tmdb', '78'])
    backfill_enrichment.main()                                                      # what the note says to run
    assert list(pages().values()) == [78]
    with app.app_context():
        s = Stub.query.one()
        assert s.tmdb_id == 78 and stubs.ours([s])[s.id].tmdb_id == 78


def test_the_owner_hears_of_dropped_films_once_a_day_at_most(world):
    from app import Movie
    look()
    gone = lambda *titles: add(*[Movie(title=t, release_year='1950', tmdb_fields='release_year', year_until=world.now + timedelta(days=20)) for t in titles])
    gone('Gone 1', 'Gone 2')
    look()
    assert len(notes()) == 1 and "TMDB doesn't have Gone 1, Gone 2 anymore" in notes()[0] and 'by title and year every week' in notes()[0]
    gone('Gone 3')
    world.later(hours=3)
    look()                                                                          # a restart, say: every start has a sweep
    assert len(notes()) == 1
    world.days(1)
    assert len(notes()) == 2 and "doesn't have Gone 3 anymore" in notes()[1] and 'Gone 1' not in notes()[1]
    world.days(4)
    assert len(notes()) == 2


# ─── A film from before we kept whose is whose ────────────────────────────────

THEATRE = 'The theatre wrote this one, TMDB had no overview.'


def from_before(**more):
    from app import app, db, Movie
    with app.app_context():
        m = Movie.query.filter_by(title='All theirs').one()
        assert m.tmdb_fields is None
        for k, v in {'description': THEATRE, **more}.items():
            setattr(m, k, v)
        db.session.commit()


unsure = lambda: [film('All theirs')[k] for k in ('description', 'release_year', 'runtime_minutes')]


def test_an_outage_leaves_what_a_theatre_may_have_written(world):
    from_before(details_refreshed_at=None)
    world.down = True
    look()
    world.days(29)
    assert film('All theirs')['poster_url'] and film('All theirs')['cast_json']     # a month to answer, not five days
    world.days(2)
    m = film('All theirs')
    assert unsure() == [THEATRE, '1990', 88] and not any(m[k] for k in ('poster_url', 'director', 'cast_json', 'tagline', 'starring'))
    assert m['tmdb_fields'] is None and film('Venue poster')['cast_json']           # that one says when it was fetched
    world.down, world.no_plot = False, {'/movie/1'}
    look()
    m = film('All theirs')
    assert unsure() == [THEATRE, '1990', 91] and m['poster_url'] and 'description' not in m['tmdb_fields'].split(',')


def test_what_says_when_it_was_fetched_goes_six_months_after_that(world):
    from_before(details_refreshed_at=world.now - timedelta(days=170))
    world.down = True
    look()
    world.days(7)
    assert film('All theirs')['poster_url']
    world.days(3)
    assert not film('All theirs')['poster_url'] and unsure() == [THEATRE, '1990', 88]


def test_two_404s_leave_what_a_theatre_may_have_written(world):
    from_before()
    world.gone = {'/movie/1'}
    look()
    assert film('All theirs')['tmdb_id'] == 1
    world.days(1)
    m = film('All theirs')
    assert m['tmdb_id'] is None and unsure() == [THEATRE, '1990', 88] and not m['poster_url'] and not m['cast_json']


def test_the_scraper_or_a_merge_first_doesnt_settle_whose_it_is(world):
    from app import app, db, Movie
    from references import fill_gaps
    from scrapers import sync
    from_before()
    world.no_plot = {'/movie/1'}
    with app.app_context():
        m = Movie.query.filter_by(title='All theirs').one()
        fill_gaps(m, Movie(title='ALL THEIRS in 35mm'))
        assert m.tmdb_fields is None                                                # still for TMDB to say
        sync._apply_movie_fields(m, {'title': 'All theirs', 'description': THEATRE}, {
            'tmdb_id': 1, 'director': 'Dee Director', 'starring': 'Ann Actor', 'description': '', 'release_year': '1990', 'runtime_minutes': 91,
            'poster_url': f'{IMG}w500/1-v1.jpg', 'crew_json': m.crew_json, 'cast_json': m.cast_json, 'genres': 'drama'})
        assert 'description' not in m.tmdb_fields.split(',') and 'release_year' in m.tmdb_fields.split(',')
        db.session.commit()
    look()
    assert film('All theirs')['description'] == THEATRE


def test_a_length_nobody_gave_isnt_kept_as_if_tmdb_had(world):
    """The scrapers' 120 goes when TMDB doesn't know the length either; a theatre's own 95 stays."""
    import tmdb_terms
    from app import Movie
    for was, tmdb, now in ((120, None, None), (120, 88, 88), (95, None, 95), (95, 88, 88)):
        m = Movie(title='A', tmdb_id=9, runtime_minutes=was)
        tmdb_terms._renew_movie(m, {'title': 'A', 'runtime_minutes': tmdb}, None)
        assert m.minutes == now


def test_one_from_before_that_fills_a_gap_leaves_it_open_too(world):
    from app import app, Movie
    from references import fill_gaps
    with app.app_context():
        keep = Movie(title='A', tmdb_id=9, tmdb_fields='release_year', release_year='1990')
        fill_gaps(keep, Movie(title='A', tmdb_id=9, description='Whose?'))
        assert keep.description == 'Whose?' and keep.tmdb_fields is None


# ─── What goes, and who hears of it ───────────────────────────────────────────

def test_the_first_time_theres_a_copy_from_before_or_nothing_goes(world, monkeypatch, tmp_path):
    import backup
    made, works = [], [False]
    monkeypatch.setenv('BACKUP_DIR', str(tmp_path))
    monkeypatch.setattr(backup, 'save', lambda kind: made.append((kind, bool(film('All theirs')['poster_url']))) or (works[0] and 'copy.db.gz'))
    look()
    assert not made                                                                 # nothing to remove yet
    world.down = True
    world.later(days=179)
    look(), world.days(1)
    assert made == [('before-update', True)] and film('All theirs')['poster_url'] and not any('in time' in n for n in notes())
    works[0] = True
    world.days(1)
    assert made == [('before-update', True)] * 2 and not film('All theirs')['poster_url']
    world.down = False
    look()
    world.down = True
    world.later(days=179)
    look(), world.days(1)
    assert len(made) == 2 and not film('All theirs')['poster_url']


def late(world, n=120):
    """That many of the pool's films, and ours, all out of time and past the day it holds."""
    from app import PoolFilm
    add(*[PoolFilm(tmdb_id=1000 + i, title=f'Pool {i}', year=1990, vote_count=9000, refreshed_at=world.now) for i in range(n)])
    look()
    world.down = True
    world.later(days=179)
    look()
    world.later(days=1)


def test_the_sites_own_writes_get_their_turn_during_a_sweep(world, monkeypatch):
    """Every film goes at once, and somebody checks in meanwhile: a write that waits for nothing gets through between each few."""
    import sqlite3
    import tmdb_terms
    from app import app, db
    late(world)
    with app.app_context():
        path = db.engine.url.database
    left, wrote = [], []

    def breath(seconds):
        con = sqlite3.connect(path, timeout=0)
        con.execute("INSERT OR REPLACE INTO bot_setting (key, value) VALUES ('checked_in', 'yes')")
        con.commit()
        left.append(con.execute("SELECT COUNT(*) FROM pool_film WHERE tagline IS NOT NULL").fetchone()[0])
        con.close()
        wrote.append(seconds)
    monkeypatch.setattr(tmdb_terms.time, 'sleep', breath)
    look()
    assert len(wrote) == 4 and min(wrote) > .1 and left == sorted(left, reverse=True) and len(set(left)) == 4 and left[-1] <= 25
    assert not any(p['tagline'] for p in rows('PoolFilm'))


def test_a_sweep_that_stops_halfway_goes_on_the_next_time(world, monkeypatch, tmp_path):
    import backup
    import tmdb_terms
    made, forget, asked = [], tmdb_terms.forget, []
    monkeypatch.setenv('BACKUP_DIR', str(tmp_path))
    monkeypatch.setattr(backup, 'save', lambda kind: made.append(sum(bool(p['tagline']) for p in rows('PoolFilm'))) or 'copy.db.gz')
    late(world)

    class Killed(BaseException):
        pass

    def killed(tid, *a, **k):
        asked.append(tid)
        if len(asked) == 25 + 60:                                                   # (the first few twice: before the copy, and after)
            raise Killed
        return forget(tid, *a, **k)
    monkeypatch.setattr(tmdb_terms, 'forget', killed)
    with pytest.raises(Killed):
        look()
    left = lambda: sum(bool(p['tagline']) for p in rows('PoolFilm')) + sum(bool(m['tagline']) for m in rows('Movie') if m['tmdb_id'])
    assert left() == 123 - 50 and made == [121] and not any('in time' in n for n in notes())      # two saves, and the copy from before them
    monkeypatch.setattr(tmdb_terms, 'forget', forget)
    look()
    assert left() == 0 and made == [121]
    told, = [n for n in notes() if 'in time' in n]
    assert 'and 114 more' in told                                                   # all 124 of them, once
    world.days(3)
    assert len([n for n in notes() if 'in time' in n]) == 1


def test_a_clock_that_was_wrong_takes_nothing(world):
    look()
    was, right = film('All theirs'), world.now
    world.down = True
    world.later(days=3650)
    look()
    assert film('All theirs') == was and rows('PoolFilm', tmdb_id=3)[0]['tagline'] and not any('in time' in n for n in notes())
    world.now = right + timedelta(hours=2)
    look(), world.days(3)
    assert film('All theirs') == was


def test_the_owner_hears_once_that_tmdb_is_silent_and_once_what_went(world):
    look()
    world.later(days=151)
    weekly()
    world.down = True
    look()
    world.later(hours=20)
    look()
    assert not notes()
    world.days(3)
    assert len(notes()) == 1 and "hasn't answered for a day" in notes()[0] and 'June 28' in notes()[0]
    world.days(26)
    said = notes()
    assert len(said) == 2 and 'All theirs' in said[1] and 'Venue poster' in said[1] and 'Known' in said[1]
    world.days(5)
    assert notes() == said
    world.down = False
    look()
    world.later(days=151)
    weekly()
    world.down = True
    look(), world.days(2)
    assert len(notes()) == 3                                                        # another time, another note


def test_trouble_with_one_film_holds_nothing_up(world, monkeypatch, capsys):
    import film_facts
    import tmdb_terms
    read, renew, swept = film_facts.enrich.read_details, tmdb_terms.renew, []
    monkeypatch.setattr(film_facts.enrich, 'read_details', lambda tid, d: int('x') if tid == 1 else read(tid, d))
    monkeypatch.setattr(tmdb_terms, 'renew', lambda tid, *a: int('y') if tid == 2 else renew(tid, *a))
    monkeypatch.setattr(tmdb_terms, 'let_go', lambda: swept.append(1))
    assert look() and swept and [f['tmdb_id'] for f in rows('FilmFacts')] == [3]
    said = capsys.readouterr().out
    assert 'film 1 skipped for now: ValueError' in said and 'film 2 skipped for now: ValueError' in said
    world.asked.clear()
    assert look() and not world.asked                                               # tomorrow
    monkeypatch.setattr(film_facts.enrich, 'read_details', read)
    monkeypatch.setattr(tmdb_terms, 'renew', renew)
    world.days(2)
    assert film('All theirs')['description'] == film('Venue poster')['tagline'].replace('Tagline', 'Plot') == 'Plot v1'


def test_a_film_that_drops_off_the_weekly_list_is_kept_up_then_goes(world):
    from app import app, db, PoolFilm
    look()
    assert '/movie/4' not in world.asked                                            # a deep cut: the weekly list renews it
    world.later(days=31)
    with app.app_context():
        PoolFilm.query.filter_by(tmdb_id=3).update({'refreshed_at': world.now})
        db.session.commit()
    look()
    p, = rows('PoolFilm', tmdb_id=4)
    assert '/movie/4' in world.asked and (p['title'], p['poster_url'], p['genres']) == ('Film 4', f'{IMG}w500/4-v1.jpg', 'drama')
    world.gone = {'/movie/4'}
    world.later(days=151)
    look(), world.days(1)
    assert not rows('PoolFilm', tmdb_id=4)


def test_one_with_no_clock_starts_from_when_it_was_last_asked(world):
    world.down = True
    world.later(days=100)
    look()
    started = {f['tmdb_id']: f['asked_at'] for f in rows('FilmFacts')}
    assert started[1] == datetime(2027, 1, 1, 12)                                   # not from today
    world.later(days=300)
    look(), world.days(1)
    assert {f['asked_at'] for f in rows('FilmFacts')} == {world.now} and not film('All theirs')['poster_url']      # nothing left: nothing to go again


# ─── Polls ────────────────────────────────────────────────────────────────────

def poll(*answers, made=datetime(2027, 1, 1)):
    from app import Poll, PollCategory, PollOption
    p, = add(Poll(title='Best', group_id=1, created_by=1, created_at=made))
    c, = add(PollCategory(poll_id=p, title='Best'))
    return add(*[PollOption(category_id=c, text=t, extra_data=json.dumps(x)) for t, x in answers])


def test_a_polls_pictures_are_renewed_too(world):
    omdb = 'https://m.media-amazon.com/p.jpg'
    poll(('Film 1', {'kind': 'film', 'tmdb_id': 1, 'poster_url': f'{IMG}w342/1-v0.jpg', 'year': 1990}),
         ('Ann Actor (Film 1)', {'kind': 'person', 'tmdb_id': 1, 'poster_url': f'{IMG}w342/1-v0.jpg', 'photo_url': f'{IMG}w185/Ann-v0.jpg', 'detail': 'Film 1'}),
         ('Sam Solo', {'kind': 'person', 'photo_url': f'{IMG}w185/Sam-v0.jpg'}), ('Pat', {'kind': 'person', 'tmdb_id': 5, 'photo_url': f'{IMG}w185/Pat-v0.jpg'}),
         ('A show', {'kind': 'tv', 'tmdb_id': 1, 'poster_url': f'{IMG}w342/tv-v0.jpg'}), ('OMDb had it', {'kind': 'film', 'poster_url': omdb}))
    extras = lambda: {o['text']: json.loads(o['extra_data']) for o in rows('PollOption')}
    look()
    x = extras()
    assert x['Film 1'] == {'kind': 'film', 'tmdb_id': 1, 'poster_url': f'{IMG}w342/1-v1.jpg', 'year': 1990}      # with its film, at the size it had
    assert x['A show']['poster_url'].endswith('tv-v0.jpg') and not {p for p in world.asked if '/movie' not in p}
    world.later(days=95)                                                            # the pictures may have waited in a draft
    look(), look()
    x = extras()
    assert x['Ann Actor (Film 1)']['photo_url'].endswith('Ann-v1.jpg') and x['Sam Solo']['photo_url'].endswith('Sam-v1.jpg')
    assert x['Pat']['photo_url'].endswith('Pat-v1.jpg') and x['A show']['poster_url'].endswith('tv-v1.jpg') and x['OMDb had it']['poster_url'] == omdb
    world.asked.clear()
    look()
    assert not world.asked
    world.down = True
    world.later(days=181)
    look(), world.days(1)
    assert not any('image.tmdb.org' in json.dumps(x) for x in extras().values())
    assert extras()['Ann Actor (Film 1)']['detail'] == 'Film 1' and extras()['OMDb had it']['poster_url'] == omdb


def test_an_old_polls_people_and_shows_get_a_month_too(world, monkeypatch):
    """Nobody wrote down when TMDB was asked for these, so the poll's age isn't held against them."""
    poll(('Pat', {'kind': 'person', 'tmdb_id': 5, 'photo_url': f'{IMG}w185/pat.jpg'}), ('A show', {'kind': 'tv', 'tmdb_id': 1, 'poster_url': f'{IMG}w342/tv.jpg'}),
         ('Film 9', {'kind': 'film', 'tmdb_id': 9, 'poster_url': f'{IMG}w342/9.jpg'}), made=world.now - timedelta(days=300))
    shown = lambda: [o['text'] for o in rows('PollOption') if 'image.tmdb.org' in o['extra_data']]
    monkeypatch.setattr('enrich._tmdb_token', lambda: '')
    look(), world.days(28)
    assert shown() == ['Pat', 'A show', 'Film 9']
    world.days(3)
    assert not shown() and [o['text'] for o in rows('PollOption')] == ['Pat', 'A show', 'Film 9']
    assert 'Film 9' in ' '.join(notes()) and '2 pictures of people and shows in polls' in ' '.join(notes())


def test_one_404_doesnt_take_someones_photo_out_of_a_poll(world, capsys):
    poll(('Pat', {'kind': 'person', 'tmdb_id': 5, 'photo_url': f'{IMG}w185/pat.jpg'}), ('A show', {'kind': 'tv', 'tmdb_id': 1, 'poster_url': f'{IMG}w342/tv.jpg'}))
    pictures = lambda: [json.loads(o['extra_data']).get('photo_url') or json.loads(o['extra_data']).get('poster_url') for o in rows('PollOption')]
    world.later(days=95)
    world.gone = {'/person/5', '/tv/1'}
    assert look() and pictures() == [f'{IMG}w185/pat.jpg', f'{IMG}w342/tv.jpg'] and 'person "Pat" (5)' in capsys.readouterr().out
    world.asked.clear()
    look()
    assert '/person/5' not in world.asked                                           # tomorrow
    world.gone = set()
    world.days(2)
    assert [p[-6:] for p in pictures()] == ['v1.jpg', 'v1.jpg']


# ─── What can't be renewed ────────────────────────────────────────────────────

def test_old_games_drafts_and_alerts_lose_the_pictures_and_keep_the_rest(world):
    from app import Challenge, Notification, PollDraft, QuizRound, ScrapeEvent, TriviaQuestion
    then, pic = world.now - timedelta(days=31), f'{IMG}w342/1.jpg'
    brief = {'key': 'film:1', 'title': 'Film 1', 'year': 1990, 'poster_url': pic}
    clues = [{'text': 'A critic wrote this.', 'from': 'tmdb'}, {'text': 'A member did.', 'from': 'club'}]
    tagline = {'kind': 'tagline', 'prompt': 'Which film’s tagline is “See it.”?', 'options': ['Film 1', 'Film 2'], 'answer': 0}
    q = {'group_id': 1, 'user_id': 1, 'day': then.date()}
    add(QuizRound(kind='still', status='done', score=1, earned=3, created_at=then, state_json=json.dumps({'path': '/a.jpg', 'spare': ['/b.jpg'], 'focus': [.5, .5], 'film': brief}), **q),
        QuizRound(kind='reviews', status='open', created_at=then, state_json=json.dumps({'clues': clues, 'film': brief}), **q),
        QuizRound(kind='higher_lower', status='open', created_at=then, state_json=json.dumps({'chain': [brief]}), **q),
        QuizRound(kind='higher_lower', status='open', created_at=world.now, state_json=json.dumps({'chain': [brief]}), **q),
        Challenge(group_id=1, created_by=1, kind='trivia', status='done', closes_at=then, created_at=then, state_json=json.dumps({'sets': {'0': [tagline]}, 'winners': [1]})),
        Challenge(group_id=1, created_by=1, kind='trivia', status='open', closes_at=world.now, created_at=then, state_json=json.dumps({'sets': {'0': [tagline]}})),
        PollDraft(group_id=1, user_id=1, prompt='p', created_at=then, data_json=json.dumps({'categories': [{'options': [{'text': 'Film 1', 'extra': {'poster_url': pic}}]}]})),
        ScrapeEvent(theatre_id=1, event_type='new_drop', created_at=then, payload_json=json.dumps({'new_showtime_count': 4, 'movie_summaries': [brief]})),
        Notification(user_id=1, kind='showings', created_at=then, payload_json=json.dumps({'title': 'Film 1', 'poster_url': pic})),
        TriviaQuestion(group_id=1, day=then.date(), slot='daily', kind='tagline', prompt=tagline['prompt'], options_json='["Film 1"]', answer=0, created_at=then))
    look()
    still, reviews, left, fresh = [(r['status'], r['score'], r['earned'], json.loads(r['state_json'])) for r in rows('QuizRound')[-4:]]
    assert still == ('done', 1, 3, {'path': None, 'spare': [], 'focus': [.5, .5], 'film': {**brief, 'poster_url': None}})
    assert reviews[0] == 'done' and [c['text'] for c in reviews[3]['clues']] == ['', 'A member did.']
    assert left[0] == 'open' and left[3]['chain'][0]['title'] == 'Film 1' and not left[3]['chain'][0]['poster_url']
    assert fresh[3]['chain'][0]['poster_url'] == pic
    done, still_on = [json.loads(c['state_json']) for c in rows('Challenge')[-2:]]
    assert 'See it.' not in json.dumps(done) and done['winners'] == [1] and done['sets']['0'][0]['options'] == ['Film 1', 'Film 2']
    assert still_on['sets']['0'][0]['prompt'] == tagline['prompt']
    assert 'image.tmdb.org' not in ''.join([rows('PollDraft')[-1]['data_json'], rows('ScrapeEvent')[-1]['payload_json'], rows('Notification')[-1]['payload_json']])
    assert json.loads(rows('ScrapeEvent')[-1]['payload_json'])['new_showtime_count'] == 4
    assert rows('TriviaQuestion')[-1]['prompt'] == 'Which film’s tagline was it?' and rows('TriviaQuestion')[-1]['options_json'] == '["Film 1"]'


def test_a_years_nominees_stay_and_their_pictures_are_found_again(world):
    from app import AwardsList
    data = {'announced': True, 'film': {'categories': [{'title': 'Best Picture', 'nominees': [{'film': 'Film 1'}]}], 'ready': [{'poster_url': f'{IMG}w342/1.jpg'}]}}
    add(AwardsList(show='oscars', year=2027, data_json=json.dumps(data), updated_at=world.now - timedelta(days=31)))
    look()
    kept = json.loads(rows('AwardsList')[-1]['data_json'])
    assert kept == {'announced': True, 'film': {'categories': data['film']['categories']}}


def test_a_poster_nothing_shows_loses_its_color(world):
    from app import app, db, PosterColor
    shown, not_shown, omdb = f'{IMG}w92/1-v1.jpg', f'{IMG}w92/old.jpg', 'https://m.media-amazon.com/x.jpg'
    with app.app_context():
        db.session.add_all(PosterColor(url=u, color='#123456', read_at=world.now - timedelta(days=31)) for u in (shown, not_shown, omdb))
        db.session.commit()
    look()
    assert {p['url'] for p in rows('PosterColor')} == {shown, omdb}
