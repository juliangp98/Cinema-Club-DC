"""What a watch filled on a bingo card stays filled when its film's details change (bingo.keep): TMDB's are asked again every
five months and go when it drops the film, and nobody's kernels move with them. A watch taken back still takes its square."""
import json
import re
from datetime import date, datetime
from pathlib import Path

import pytest

from test_tmdb_terms import add, film, look, rows, weekly, world  # noqa: F401 — `world` is a fixture

KEYS = ['film', 'comedy', 'horror', 'long', 'late', 'watchlist', 'documentary', 'big']     # one line: comedy · free · documentary


@pytest.fixture
def people(world, monkeypatch):
    """Ana saw 'All theirs' (TMDB's film 1, a comedy and a documentary) in December 2026, a line on that month's card. Ben is
    in the club too and saw nothing. It's January, and the clock is `world`'s."""
    import app as core
    import enrich
    import places
    real = world.get
    world.genres, world.year = ['Comedy', 'Documentary'], '1990'

    def get(url, **k):
        r = real(url, **k)
        if url.endswith('/movie/1') and r.status_code == 200:
            r._content = json.dumps({**json.loads(r._content), 'genres': [{'name': g} for g in world.genres], 'release_date': f'{world.year}-02-03'}).encode()
        return r
    monkeypatch.setattr(enrich._http, 'get', get)
    monkeypatch.setattr(places, 'now_in', lambda city=None: world.now)
    with core.app.app_context():
        db = core.db
        g = db.session.get(core.Group, 1)
        g.bingo_enabled, g.bingo_home = True, True
        core.BingoCard.query.delete()
        core.BingoKept.query.delete()
        ana, ben = (core.User(name=n, email=f'{n.lower()}@kept.test', is_active=True, letterboxd_username=n.lower()) for n in ('Ana', 'Ben'))
        db.session.add_all([ana, ben])
        db.session.flush()
        db.session.add_all([core.GroupMembership(user_id=u.id, group_id=1, status='active', role='member') for u in (ana, ben)])
        m = core.Movie.query.filter_by(title='All theirs').one()
        m.genres = 'comedy,documentary,musical'
        db.session.add(core.BingoCard(group_id=1, month='2026-12', squares_json=json.dumps(KEYS)))
        db.session.commit()
        out = {'Ana': ana.id, 'Ben': ben.id, 'film': m.id}
    out['show'] = showing(out['film'], datetime(2026, 12, 10, 19))
    went(out['Ana'], out['show'])
    return out


def showing(movie_id, when):
    from app import Showtime, Theatre, app
    with app.app_context():
        place = Theatre.query.first().id
    return add(Showtime(movie_id=movie_id, theatre_id=place, start_time=when))[0]


def went(uid, showtime_id):
    from app import Attendance
    add(Attendance(user_id=uid, showtime_id=showtime_id, status='went', answered_at=datetime(2026, 12, 11)))


def diary(uid, **more):
    from app import LetterboxdEntry
    return add(LetterboxdEntry(**{**dict(user_id=uid, guid='g1', watched_on=date(2026, 12, 11), title='All theirs', year=1990, tmdb_id=1, genres='comedy,documentary',
                                         runtime=91, details_at=datetime(2027, 1, 1), created_at=datetime(2026, 12, 11)), **more}))[0]


def bingo_kernels(uid):
    import kernels
    from app import app
    with app.app_context():
        return kernels.breakdowns([uid], 1)[uid]['bingo']


def filled(uid, month='2026-12'):
    import bingo
    from app import BingoCard, app
    with app.app_context():
        p = bingo.progress(BingoCard.query.filter_by(group_id=1, month=month).one(), uid)
        return {c[0] for c in p['squares'] if c and c[2]}


def change(model, _id, **to):
    """Someone else's code changes a film or a diary entry."""
    import app as core
    with core.app.app_context():
        x = core.db.session.get(getattr(core, model), _id)
        for k, v in to.items():
            setattr(x, k, v)
        core.db.session.commit()


def dropped(world):
    """TMDB doesn't have the film anymore, and what it said goes."""
    look()
    world.later(days=151)
    weekly()
    world.gone = {'/movie/1'}
    look()
    world.later(days=1, minutes=1)
    look()
    assert (film('All theirs')['tmdb_id'], film('All theirs')['genres']) == (None, 'musical')


# ─── TMDB's details change; the kernels don't ─────────────────────────────────

def test_a_film_tmdb_drops_takes_nothing_back(people, world):
    assert bingo_kernels(people['Ana']) == 5
    dropped(world)
    assert bingo_kernels(people['Ana']) == 5 and filled(people['Ana']) == {'comedy', 'documentary'}


def test_nor_do_six_months_of_silence(people, world):
    look()
    world.down = True
    world.days(180)
    assert 'comedy' not in (film('All theirs')['genres'] or '') and bingo_kernels(people['Ana']) == 5


def test_a_correction_neither_takes_nor_gives_on_a_past_card(people, world):
    look()
    world.later(days=151)
    world.genres = ['Comedy', 'Horror']
    look()
    assert film('All theirs')['genres'] == 'comedy,horror,musical'
    assert bingo_kernels(people['Ana']) == 5 and filled(people['Ana']) == {'comedy', 'documentary'}


def test_nothing_appears_on_a_past_card(people):
    """Not even where the film filled nothing before: that's remembered too."""
    change('Movie', people['film'], genres='drama')
    assert bingo_kernels(people['Ana']) == 5
    plain = add(__import__('app').Movie(title='Plain', genres='drama', release_year='1990', runtime_minutes=90))[0]
    went(people['Ben'], showing(plain, datetime(2026, 12, 12, 19)))
    change('Movie', plain, genres='comedy,documentary', runtime_minutes=200)
    change('Movie', plain, genres='comedy,horror')
    assert filled(people['Ben']) == set() and bingo_kernels(people['Ben']) == 0


def test_the_year_of_a_dropped_film(people, world):
    """It stays six months longer than the rest, and goes in the daily sweep."""
    import app as core
    with core.app.app_context():
        core.BingoCard.query.one().squares_json = json.dumps(['seventies', *KEYS[1:]])
        core.db.session.commit()
    world.year = '1975'
    change('Movie', people['film'], release_year='1975')
    with core.app.app_context():
        core.BingoKept.query.delete()                                           # (as if it always said so)
        core.db.session.commit()
    dropped(world)
    assert film('All theirs')['release_year'] == '1975'
    world.days(190)
    assert film('All theirs')['release_year'] is None and filled(people['Ana']) == {'seventies', 'comedy', 'documentary'}


def test_a_diary_entrys_squares(people, world):
    """And its watchlist square, which goes by TMDB's id: the two say the title differently."""
    from app import Watchlist
    diary(people['Ben'], title='Todo suyo')
    add(Watchlist(user_id=people['Ben'], movie_id=people['film']))
    assert bingo_kernels(people['Ben']) == 3 and filled(people['Ben']) == {'comedy', 'documentary', 'watchlist'}
    dropped(world)
    assert (rows('LetterboxdEntry')[0]['genres'], rows('LetterboxdEntry')[0]['runtime']) == (None, None)
    assert bingo_kernels(people['Ben']) == 3 and filled(people['Ben']) == {'comedy', 'documentary', 'watchlist'}


def test_the_first_look_at_a_diary_film_still_counts(people):
    """The details come after the entry does, sometimes past the month's end: that's a watch added late, not a change."""
    e = diary(people['Ben'], genres=None, runtime=None, details_at=None)
    assert bingo_kernels(people['Ben']) == 0
    change('LetterboxdEntry', e, genres='comedy,documentary', runtime=91, details_at=datetime(2027, 1, 2))
    assert bingo_kernels(people['Ben']) == 3


def test_two_films_that_turn_out_to_be_one(people):
    import app as core
    import references
    with core.app.app_context():
        db = core.db
        other = core.Movie(title='The one that stays', genres='drama', release_year='1990')
        db.session.add(other)
        db.session.flush()
        references.merge_film(other, db.session.get(core.Movie, people['film']))
        db.session.commit()
        assert db.session.get(core.Showtime, people['show']).movie_id == other.id
    assert bingo_kernels(people['Ana']) == 5


def test_the_scraper_changes_a_film(people):
    import app as core
    from scrapers.sync import _apply_movie_fields
    with core.app.app_context():
        _apply_movie_fields(core.db.session.get(core.Movie, people['film']), {'title': 'All theirs'}, {'genres': 'drama', 'release_year': '1990', 'tmdb_id': 1})
        core.db.session.commit()
    assert film('All theirs')['genres'] == 'drama' and bingo_kernels(people['Ana']) == 5


def test_nothing_changes_a_films_details_in_bulk():
    """bingo hears of a change to an object, not of query.update() or SQL."""
    here = Path(__file__).resolve().parents[2] / 'backend'
    bulk = re.compile(r"""(?:Movie|LetterboxdEntry)\.query[^\n]*\.update\(\s*\{[^}]*['"](title|genres|release_year|runtime_minutes|runtime|original_language|language|director|crew_json)['"]|UPDATE (movie|letterboxd_entry) SET (title|genres|release_year|runtime|original_language|language|director|crew_json)\b""")
    assert [p.name for p in here.rglob('*.py') if not {'venv', '.venv'} & set(p.parts) and bulk.search(p.read_text())] == []


# ─── A director's second film, and a subtitled one ────────────────────────────

NEW = ['director', 'film', 'big', 'long', 'late', 'watchlist', 'event', 'subtitled']      # one line: director · free · subtitled


@pytest.fixture
def two(people):
    """December's card has the two newer squares. Ana saw the film, and then another by its director, in French."""
    import app as core
    with core.app.app_context():
        core.BingoCard.query.one().squares_json = json.dumps(NEW)
        first = core.db.session.get(core.Movie, people['film'])
        first.director, first.crew_json, first.original_language = 'Vera Example', None, 'en'
        first.tmdb_fields = 'director,release_year,runtime_minutes'               # (TMDB said so)
        core.db.session.commit()
        core.BingoKept.query.delete()                                           # (as if it always said so)
        core.db.session.commit()
    people['second'] = add(core.Movie(title='Her second', genres='drama', release_year='1990', director='Vera Example', original_language='fr'))[0]
    people['later'] = showing(people['second'], datetime(2026, 12, 12, 19))
    went(people['Ana'], people['later'])
    assert filled(people['Ana']) == {'director', 'subtitled'} and bingo_kernels(people['Ana']) == 5
    return people


def merge(stays, goes):
    import app as core
    import references
    with core.app.app_context():
        references.merge_film(*(core.db.session.get(core.Movie, i) for i in (stays, goes)))
        core.db.session.commit()


@pytest.mark.parametrize('which', ['film', 'second'])
def test_whoever_tmdb_says_directed_it_now(two, which):
    """Either of the two films, or both: she saw a second one by the same person."""
    change('Movie', two[which], director='Cole Sample', original_language='en')
    assert bingo_kernels(two['Ana']) == 5
    change('Movie', two['second' if which == 'film' else 'film'], director=None, original_language=None)
    assert filled(two['Ana']) == {'director', 'subtitled'} and bingo_kernels(two['Ana']) == 5


def test_a_film_dropped_with_its_director(two, world):
    dropped(world)
    assert film('All theirs')['director'] is None and bingo_kernels(two['Ana']) == 5


def test_no_name_is_kept(two):
    change('Movie', two['film'], director='Cole Sample')
    kept, = rows('BingoKept')
    assert re.fullmatch(rf"#{two['film']},@[0-9a-f]{{8}}", kept['squares'])


def test_a_director_found_later_gives_nothing_on_a_past_card(two):
    third = add(__import__('app').Movie(title='Somebody else made it', genres='drama', director='Lena Test'))[0]
    went(two['Ben'], two['show'])
    went(two['Ben'], showing(third, datetime(2026, 12, 13, 19)))
    change('Movie', third, director='Vera Example', original_language='ja')
    assert filled(two['Ben']) == set()


def test_but_it_can_on_this_months(two):
    from app import BingoCard
    add(BingoCard(group_id=1, month='2027-01', squares_json=json.dumps(NEW)))
    went(two['Ben'], showing(two['film'], datetime(2027, 1, 1, 9)))
    third = add(__import__('app').Movie(title='Nobody said', genres='drama'))[0]
    went(two['Ben'], showing(third, datetime(2027, 1, 1, 12)))
    assert filled(two['Ben'], '2027-01') == set()
    change('Movie', third, director='Vera Example', original_language='ja')
    assert filled(two['Ben'], '2027-01') == {'director', 'subtitled'}
    change('Movie', third, director='Cole Sample', original_language='en')
    assert filled(two['Ben'], '2027-01') == {'director', 'subtitled'}


def test_taking_back_either_film_takes_the_square(two):
    """Even after both were written down: it's worked out from what's left."""
    change('Movie', two['film'], director='Cole Sample')
    change('Movie', two['second'], director='Cole Sample', original_language='en')
    first, second = (r['id'] for r in rows('Attendance', user_id=two['Ana']))
    change('Attendance', first, status='missed')
    assert filled(two['Ana']) == {'subtitled'} and bingo_kernels(two['Ana']) == 0
    change('Attendance', first, status='went')
    assert bingo_kernels(two['Ana']) == 5
    change('Attendance', second, status='missed')
    assert filled(two['Ana']) == set()


@pytest.mark.parametrize('stays, goes', [('film', 'second'), ('second', 'film')])
def test_her_two_films_turn_out_to_be_one(two, stays, goes):
    merge(two[stays], two[goes])
    assert filled(two['Ana']) == {'director', 'subtitled'} and bingo_kernels(two['Ana']) == 5
    change('Movie', two[stays], director='Cole Sample', original_language='en')
    again = add(__import__('app').Movie(title='Listed a third way', genres='drama'))[0]
    merge(again, two[stays])
    assert filled(two['Ana']) == {'director', 'subtitled'} and bingo_kernels(two['Ana']) == 5


def test_a_late_check_in_gains_nothing_when_its_film_turns_out_to_be_another(people):
    """Ben says he went to both showings in December, the second only after the film was corrected."""
    other = add(__import__('app').Movie(title='The other one', genres='horror'))[0]
    went(people['Ben'], people['show'])
    went(people['Ben'], showing(other, datetime(2026, 12, 12, 23)))
    change('Movie', people['film'], genres='drama')
    change('Movie', other, genres='drama')
    late = showing(people['film'], datetime(2026, 12, 14, 19))
    went(people['Ben'], late)
    merge(people['film'], other)
    kept = {r['watch']: r['squares'] for r in rows('BingoKept', user_id=people['Ben'])}
    assert kept[f"showtime:{people['show']}"] == kept[f'showtime:{late}'] == 'comedy,documentary'


@pytest.mark.parametrize('first', ['film', 'second'])
def test_one_of_them_was_corrected_before_they_became_one(two, first):
    """What was written down then says which film it was too."""
    change('Movie', two[first], director='Cole Sample')
    merge(two['film'], two['second'])
    assert filled(two['Ana']) == {'director', 'subtitled'} and bingo_kernels(two['Ana']) == 5


def test_two_films_that_are_one_keep_what_each_filled(people):
    """She saw both: neither goes by what the other filled."""
    other = add(__import__('app').Movie(title='The other one', genres='horror', release_year='1990'))[0]
    went(people['Ana'], showing(other, datetime(2026, 12, 12, 19)))
    assert filled(people['Ana']) == {'comedy', 'documentary', 'horror'}
    merge(other, people['film'])
    assert filled(people['Ana']) == {'comedy', 'documentary', 'horror'}


def test_a_subtitled_film_at_home(two, world):
    diary(two['Ben'], language='sv', genres='drama')
    assert filled(two['Ben']) == {'subtitled'}
    change('LetterboxdEntry', rows('LetterboxdEntry')[0]['id'], language='en')
    dropped(world)
    assert rows('LetterboxdEntry')[0]['language'] is None and filled(two['Ben']) == {'subtitled'}


# ─── This month's card ────────────────────────────────────────────────────────

def test_this_months_card_keeps_what_it_has_and_can_gain(people, world):
    from app import BingoCard
    add(BingoCard(group_id=1, month='2027-01', squares_json=json.dumps(KEYS)))
    went(people['Ben'], showing(people['film'], datetime(2027, 1, 1, 9)))
    change('Movie', people['film'], genres='comedy,horror')                     # TMDB corrects it, during the month
    assert filled(people['Ben'], '2027-01') == {'comedy', 'documentary', 'horror'}
    world.later(days=40)                                                        # over: as it stood
    assert filled(people['Ben'], '2027-01') == {'comedy', 'documentary', 'horror'}
    change('Movie', people['film'], genres='', runtime_minutes=200)
    change('Movie', people['film'], genres='drama')
    assert filled(people['Ben'], '2027-01') == {'comedy', 'documentary', 'horror'} and bingo_kernels(people['Ben']) == 5


def test_new_squares_are_worked_out_afresh(people):
    import bingo
    import app as core
    change('Movie', people['film'], genres='horror')
    assert filled(people['Ana']) == {'comedy', 'documentary'}
    with core.app.app_context():
        card = core.BingoCard.query.one()
        bingo.reshuffle(card)
        assert core.BingoKept.query.count() == 0
        card.squares_json = json.dumps(KEYS)
        core.db.session.commit()
    assert filled(people['Ana']) == {'horror'}


# ─── Taken back, or added late ────────────────────────────────────────────────

def test_a_watch_taken_back_takes_its_square(people, world):
    from app import MemberEdit
    dropped(world)
    edit = add(MemberEdit(group_id=1, user_id=people['Ana'], kind='watch_off', showtime_id=people['show'], created_at=world.now))[0]
    assert bingo_kernels(people['Ana']) == 0
    change('MemberEdit', edit, undone_at=world.now)                             # and undoing that gives it back
    assert bingo_kernels(people['Ana']) == 5
    change('Attendance', rows('Attendance', user_id=people['Ana'])[0]['id'], status='missed')
    assert bingo_kernels(people['Ana']) == 0


def test_a_diary_thats_disconnected_takes_its_squares(people, world):
    import app as core
    import letterboxd
    diary(people['Ben'])
    went(people['Ben'], people['show'])
    dropped(world)
    assert bingo_kernels(people['Ben']) == 5 and len(rows('BingoKept', user_id=people['Ben'])) == 2
    with core.app.app_context():
        letterboxd.unlink(core.db.session.get(core.User, people['Ben']))
        core.db.session.commit()
    assert [k['watch'] for k in rows('BingoKept', user_id=people['Ben'])] == [f"showtime:{people['show']}"] and bingo_kernels(people['Ben']) == 5
    change('Attendance', rows('Attendance', user_id=people['Ben'])[0]['id'], status='missed')
    assert bingo_kernels(people['Ben']) == 0


def test_a_watch_added_late_goes_by_the_film_as_it_is_then(people):
    from app import MemberEdit
    change('Movie', people['film'], genres='comedy,horror')
    add(MemberEdit(group_id=1, user_id=people['Ben'], kind='watch', showtime_id=people['show'], created_at=datetime(2027, 3, 1)))
    assert filled(people['Ana']) == {'comedy', 'documentary'} and filled(people['Ben']) == {'comedy', 'horror'}
    change('Movie', people['film'], genres='')
    assert filled(people['Ana']) == {'comedy', 'documentary'} and filled(people['Ben']) == {'comedy', 'horror'}


def test_a_watch_moved_to_another_showing_keeps_its_squares(people, world):
    """"It was the Friday one": the film's the same, whatever TMDB says of it since."""
    dropped(world)
    friday = showing(people['film'], datetime(2026, 12, 11, 19))
    change('Attendance', rows('Attendance', user_id=people['Ana'])[0]['id'], showtime_id=friday)
    assert bingo_kernels(people['Ana']) == 5
    change('Movie', people['film'], genres='horror')                             # and it changes once more
    assert bingo_kernels(people['Ana']) == 5 and filled(people['Ana']) == {'comedy', 'documentary'}
    went(people['Ben'], friday)
    assert filled(people['Ben']) == {'horror'}                                   # nobody else's


# ─── The first start, what's kept, and what it costs ──────────────────────────

def test_the_first_start_changes_and_posts_nothing(people):
    from migrations import prepare_db
    posts = len(rows('GamePost')) + len(rows('SentOnce')) + len(rows('Notification'))
    prepare_db()
    assert bingo_kernels(people['Ana']) == 5 and rows('BingoKept') == []
    assert len(rows('GamePost')) + len(rows('SentOnce')) + len(rows('Notification')) == posts


def test_only_the_cards_own_squares_are_kept(people):
    change('Movie', people['film'], genres='comedy,documentary,family', runtime_minutes=91, release_year='1975')
    kept, = rows('BingoKept')
    assert {k: kept[k] for k in ('user_id', 'watch', 'squares', 'over')} == {
        'user_id': people['Ana'], 'watch': f"showtime:{people['show']}", 'squares': 'comedy,documentary', 'over': True}      # (not that it's a musical)


def test_a_leaderboard_asks_once(people):
    from sqlalchemy import event
    import bingo
    from app import BingoCard, app, db
    add(*[BingoCard(group_id=1, month=f'2026-{m:02}', squares_json=json.dumps(KEYS)) for m in range(1, 12)])
    change('Movie', people['film'], genres='')
    asked = []
    note = lambda conn, cur, sql, *a: asked.append(sql)
    with app.app_context():
        event.listen(db.engine, 'before_cursor_execute', note)
        try:
            assert bingo.kernels_for([people['Ana'], people['Ben']], 1) == {people['Ana']: 5}
        finally:
            event.remove(db.engine, 'before_cursor_execute', note)
    assert len([q for q in asked if 'bingo_kept' in q]) == 1
