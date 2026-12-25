"""Films' people, stills and the rest, looked up ahead of time (film_facts.py): once each, best first, a few at a time.
It stops when TMDB does and picks up where it was, and no game waits on it. TMDB is faked throughout."""
import json
import random
from datetime import timedelta

import pytest

from helpers import setup_db

OURS, POOL = {950: 'Ours alone', 11: 'Both'}, {11: ('Both', 9000), 12: ('Famous', 30000), 13: ('Known', 1500), 14: ('Deep cut', 1499)}


def details(tid, **more):
    person = lambda i, **k: {'id': tid * 1000 + i, 'name': f'Actor {tid}-{i}', 'profile_path': f'/p{tid}-{i}.jpg', **k}
    return {'id': tid, 'runtime': 101, 'original_language': 'fr', 'belongs_to_collection': {'id': 77, 'name': 'A series'},
            'genres': [{'id': 18, 'name': 'Drama'}], 'tagline': 'See it.', 'overview': 'A plot.', 'vote_count': 5,
            'credits': {'cast': [person(i, character=f'Part {i}') for i in range(30)] + [person(3, character='Another part')],
                        'crew': [person(90, job='Director'), person(91, job='Writer'), {**person(92, job='Director'), 'profile_path': None}]},
            'images': {'backdrops': [{'file_path': f'/b{n}.jpg', 'vote_count': n} for n in range(8)] + [{'file_path': None}]}, **more}


class Tmdb:
    """Answers like TMDB, and remembers what it was asked."""
    def __init__(self):
        self.asked, self.params, self.bad, self.missing, self.found, self.answers = [], [], set(), set(), {}, 10 ** 6

    def get(self, url, headers=None, params=None, timeout=None):
        import requests
        what = params.get('query') or int(url.rsplit('/', 1)[1])
        self.asked.append(what)
        self.params.append(params)
        if what in self.bad or len(self.asked) > self.answers:
            raise requests.ConnectionError('no answer')
        r = requests.Response()
        r.status_code = 404 if what in self.missing else 200
        r._content = json.dumps({'success': False, 'status_code': 34, 'status_message': 'Not found.'} if what in self.missing else
                                {'results': self.found.get(what, [])} if params.get('query') else details(what)).encode()
        return r


@pytest.fixture
def tmdb(monkeypatch):
    """A site with two films of its own and four in the pool, one in both, and a TMDB that answers."""
    import enrich
    import film_facts
    import tmdb_terms
    from app import app, db, Movie, PoolFilm, _utcnow_naive
    setup_db()
    with app.app_context():
        Movie.query.update({'tmdb_id': None})
        PoolFilm.query.delete()
        db.session.add_all(Movie(title=t, tmdb_id=i) for i, t in OURS.items())
        db.session.add_all(PoolFilm(tmdb_id=i, title=t, year=1990, vote_count=v, refreshed_at=_utcnow_naive()) for i, (t, v) in POOL.items())
        db.session.commit()
    fake = Tmdb()
    fake.slept = []
    monkeypatch.setattr(enrich._http, 'get', fake.get)
    monkeypatch.setattr(film_facts.time, 'sleep', fake.slept.append)
    monkeypatch.setattr(film_facts, '_last', set())
    monkeypatch.setattr(film_facts, '_odd', set())
    monkeypatch.setattr(film_facts, '_swept', None)
    monkeypatch.setattr(tmdb_terms, '_off', {})
    monkeypatch.setenv('TMDB_API_TOKEN', 'x')
    return fake


def fill():
    import film_facts
    from app import app
    with app.app_context():
        return film_facts.fill()


def more_films(n, start=100):
    from app import app, db, PoolFilm, _utcnow_naive
    with app.app_context():
        db.session.add_all(PoolFilm(tmdb_id=i, title=f'Film {i}', vote_count=9000 - i, refreshed_at=_utcnow_naive()) for i in range(start, start + n))
        db.session.commit()


def test_each_film_is_looked_up_once_ours_first(tmdb):
    from app import app, db, FilmFacts, PoolFilm
    assert fill() == 4 and tmdb.asked == [11, 950, 12, 13]                       # one in both: one call; a deep cut: none
    assert tmdb.params[0] == {'append_to_response': 'credits,images,videos,keywords,alternative_titles', 'include_image_language': 'null'}
    with app.app_context():
        f = db.session.get(FilmFacts, 12)
        assert json.loads(f.directors_json) == [[12090, 'Actor 12-90', '/p12-90.jpg'], [12092, 'Actor 12-92', None]]
        cast = json.loads(f.cast_json)
        assert len(cast) == 12 and cast[0] == [12000, 'Actor 12-0', '/p12-0.jpg', 'Part 0']
        assert f.cast_names.split('\n') == [f'Actor 12-{i}' for i in range(30)]
        assert json.loads(f.stills_json) == ['/b7.jpg', '/b6.jpg', '/b5.jpg', '/b4.jpg', '/b3.jpg']
        assert (f.runtime, f.language, f.series_id) == (101, 'fr', 77)
        p = PoolFilm.query.filter_by(tmdb_id=12).one()
        assert (p.director, p.tagline, p.genres) == ('Actor 12-90, Actor 12-92', 'See it.', 'drama')
        assert p.details_at and len(json.loads(p.cast_json)) == 12
    assert fill() == 0 and len(tmdb.asked) == 4


def test_a_question_finds_everything_there(tmdb, monkeypatch):
    import enrich
    import film_pool
    from app import app, PoolFilm
    fill()
    monkeypatch.setattr(enrich, 'tmdb_details', lambda tid: 1 / 0)
    with app.app_context():
        f = film_pool.ensure_details(film_pool.from_pool(PoolFilm.query.filter_by(tmdb_id=13).one()))
        assert f.directors == ['Actor 13-90', 'Actor 13-92'] and len(f.cast) == 6 and len(f.characters) == 10


def test_films_that_arrive_later_are_found(tmdb):
    from app import app, db, Movie, PoolFilm
    fill()
    with app.app_context():
        db.session.add(Movie(title='New', tmdb_id=960))
        PoolFilm.query.filter_by(tmdb_id=14).update({'vote_count': 1500})           # known by now
        db.session.commit()
    tmdb.asked.clear()
    assert fill() == 2 and tmdb.asked == [960, 14]


def test_it_rests_between_batches_with_nothing_open(tmdb, monkeypatch):
    import enrich
    import film_facts
    from app import db
    more_films(26)
    open_, get = [], tmdb.get
    monkeypatch.setattr(enrich._http, 'get', lambda *a, **k: open_.append(db.session().in_transaction()) or get(*a, **k))
    assert fill() == 30 and tmdb.slept == [film_facts.PAUSE] * 2
    assert len(open_) == 30 and not any(open_)


def test_when_tmdb_stops_so_does_it_and_the_rest_comes_later(tmdb):
    import film_facts
    import tmdb_terms
    from app import app, FilmFacts
    more_films(26)
    tmdb.answers = 14
    with pytest.raises(film_facts.Unreachable):
        fill()
    assert len(tmdb.asked) == 17                                                # three tries more, not sixteen
    with app.app_context():
        assert FilmFacts.query.count() == 14
    kept, tmdb.asked, tmdb.answers = tmdb.asked[:14], [], 10 ** 6
    assert fill() == 16 and not set(tmdb.asked) & set(kept) and not tmdb_terms._off


def test_a_film_tmdb_fails_on_holds_nothing_up(tmdb):
    from app import app, FilmFacts
    tmdb.bad = {950}
    assert fill() == 3
    tmdb.asked.clear()
    assert fill() == 0 and tmdb.asked == []                                     # not every ten minutes
    with app.app_context():
        assert not FilmFacts.query.filter_by(tmdb_id=950).count()               # nor marked: tomorrow it's asked about again


def test_the_last_film_left_failing_is_tmdb_down(tmdb):
    import film_facts
    tmdb.bad = {950, 11, 12, 13}
    with pytest.raises(film_facts.Unreachable):
        fill()
    assert len(tmdb.asked) == film_facts.DOWN_AFTER


def test_three_bad_films_in_a_row_dont_stop_the_rest(tmdb):
    """It looks like TMDB is down, so it waits. The next time those three come last."""
    import film_facts
    from app import app, FilmFacts
    more_films(8)
    tmdb.bad = {100, 101, 102}
    for already in (3, 9, 9):
        with pytest.raises(film_facts.Unreachable):
            fill()
        with app.app_context():
            assert FilmFacts.query.count() == already


def test_a_film_with_nothing_on_it_is_asked_in_three_months_at_most(tmdb):
    """Each time twice, a day apart, the second time with a film TMDB does have."""
    from app import app, db, FilmFacts, PoolFilm

    def age(**of):
        with app.app_context():
            f = db.session.get(FilmFacts, 13)
            for col, days in of.items():
                setattr(f, col, getattr(f, col) - timedelta(days=days))
            db.session.commit()
            return f.tries
    tmdb.missing = {13}
    fill()
    assert fill() == 0
    assert age(missing_at=1) == 0 and fill() == 2 and sorted(tmdb.asked[-2:]) == [11, 13]
    with app.app_context():
        assert db.session.get(FilmFacts, 13).cast_names == '' and PoolFilm.query.filter_by(tmdb_id=13).one().details_at
    assert fill() == 0
    for month in (2, 3):
        tmdb.asked.clear()
        age(asked_at=31)
        assert fill() == 1 and tmdb.asked == [13]
        age(missing_at=1)
        assert fill() == 2 and age() == month and fill() == 0
    age(asked_at=31)
    assert fill() == 0


def test_a_database_that_cant_be_written_to_stops_it(tmdb, monkeypatch):
    """Three films in a row that can't be saved: that's not the films, and it doesn't cost them a day."""
    import film_facts
    monkeypatch.setattr(film_facts, '_save', lambda *a: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        fill()


def test_a_turn_never_breaks_and_waits_longer_each_time(tmdb, capsys):
    import film_facts
    tmdb.answers = 0
    lock, rest, wait = film_facts._run()
    assert lock and (rest, wait) == (300, 600)
    assert film_facts._run(lock, 6 * 3600)[1:] == (6 * 3600, 6 * 3600)
    assert 'trying again in 5 minutes' in capsys.readouterr().out
    assert film_facts._run()[0] is None and len(tmdb.asked) == 6                # another process: this one has the turn
    tmdb.answers = 10 ** 6
    assert film_facts._run(lock, 1200)[1:] == (film_facts.CHECK_EVERY, 300)
    lock.close()
    again = film_facts._run()[0]
    assert again                                                                # it ended: the next one takes over
    again.close()


def test_the_server_starts_without_asking(tmdb, monkeypatch):
    import threading
    import film_facts
    started = []
    monkeypatch.setattr(threading, 'Thread', lambda **k: type('T', (), {'start': lambda self: started.append(k)})())
    film_facts.start()
    assert [(k['name'], k['daemon']) for k in started] == [('film-facts', True)] and not tmdb.asked


def test_the_quotes_films_join_the_pool_once(tmdb):
    from app import app, db, BotSetting, PoolFilm, Quote
    with app.app_context():
        Quote.query.delete()
        db.session.add_all([Quote(text='Top of the world!', movie='White Heat', year=1949), Quote(text='Both.', movie='Both', year=1990),
                            Quote(text='Clear eyes.', movie='Friday Night Lights', year=2004), Quote(text='Ours.', movie='No Year', group_id=1, added_by=1)])
        db.session.commit()
    tmdb.found = {'White Heat': [{'id': 21, 'title': 'White Heat', 'release_date': '1949-09-03', 'vote_count': 400, 'poster_path': '/w.jpg'}],
                  'Friday Night Lights': [{'id': 22, 'title': 'Friday Night Lights', 'release_date': '2011-01-01'}]}
    fill()
    assert 'White Heat' not in tmdb.asked                                       # no pool yet: every quote would be missing
    with app.app_context():
        db.session.add(BotSetting(key='film_pool_at', value='2026-12-20T00:00:00'))
        db.session.commit()
    tmdb.asked.clear()
    assert fill() == 0 and tmdb.asked == ['Friday Night Lights', 'White Heat']
    with app.app_context():
        assert PoolFilm.query.filter_by(title='White Heat').one().year == 1949 and not PoolFilm.query.filter_by(tmdb_id=22).count()
    tmdb.asked.clear()
    assert fill() == 1 and tmdb.asked == [21] and fill() == 0


def test_nobody_in_the_film_is_a_wrong_answer(tmdb):
    """The nineteenth name in the cast is in it too."""
    import questions
    from app import app, db, FilmFacts, _utcnow_naive
    from film_pool import Film
    film = lambda i, cast: Film(key=f'tmdb:{i}', title=f'Film {i}', year=1990, genres=frozenset({'drama'}), votes=5000, tmdb_id=i, cast=cast)
    asked = film(1, ['Ann', 'Ben', 'Cat'])
    others = [film(2, ['Dee', 'Eli', 'Fay']), film(3, ['Gus']), film(4, ['Hal']), film(5, ['Ivy'])]
    c = {'subjects': [asked], 'everyone': [asked, *others], 'recent': set(), 'on_calendar': set(), 'source': 'tmdb'}
    offered = lambda: {o for seed in range(30) for o in questions.KINDS['cast'].make(random.Random(seed), c)['options']} - set(asked.cast)
    with app.app_context():
        assert 'Dee' in offered()
        db.session.add(FilmFacts(tmdb_id=1, cast_names='Ann\nBen\nCat\nZed\nDee', asked_at=_utcnow_naive()))
        db.session.commit()
        assert offered() == {'Eli', 'Gus', 'Hal', 'Ivy'}


def test_what_else_a_films_called():
    """In English, once each; and what they called it while making it only if anybody would (answers.py)."""
    import film_facts
    said = lambda title, *names: film_facts._also({'title': title, 'alternative_titles': {'titles': [{'iso_3166_1': c, 'title': t, 'type': k} for c, t, k in names]}})
    assert said('The Fate of the Furious', ('US', 'Fast 8', 'working title'), ('US', 'Fast and Furious 8', ''), ('GB', 'Fast & Furious 8', ''), ('FR', 'Fast 8 en français', '')) == ['Fast 8', 'Fast and Furious 8']
    assert said('Tenet', ('US', 'Merry-Go-Round', 'Working title'), ('GB', 'TENET', ''), ('US', '', '')) == []
    assert said('A.I. Artificial Intelligence', ('US', 'A.I.', 'working / promo title')) == ['A.I.']
    assert film_facts._also({'title': 'Heat'}) == []
