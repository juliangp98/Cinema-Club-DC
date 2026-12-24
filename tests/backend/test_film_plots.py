"""How OMDb's plots of films begin, kept (film_plots.py): a film is asked about once, for trivia and the emoji puzzles alike;
trivia's a few an hour, the calendar's films first; and never past the day's calls."""
from datetime import timedelta
from types import SimpleNamespace

import pytest

from helpers import setup_db

STORY = 'A plot of it. ' * 10


@pytest.fixture
def asked(monkeypatch):
    """The films OMDb was asked about, in turn: one playing, one of ours that isn't, one TMDB hasn't told us about, and the
    pool's by fame. asked.says: what it answers ({title: its plot, or OMDB_FAILED}), a story if it isn't there."""
    import enrich
    from app import app, db, FilmFacts, FilmPlot, Group, Movie, PoolFilm, Showtime, Theatre, _utcnow_naive
    setup_db()

    class Asked(list):
        says = {}
    out = Asked()
    out.says = {'Pool 0': None}

    def omdb_plot(title, year=None, imdb_id=None):
        out.append(title)
        return out.says.get(title, STORY)
    monkeypatch.setattr(enrich, 'omdb_plot', omdb_plot)
    monkeypatch.setattr(enrich, 'omdb_ready', lambda: True)
    with app.app_context():
        for what in (Showtime, PoolFilm, FilmFacts, FilmPlot):
            what.query.delete()
        Movie.query.update({'tmdb_id': None})
        db.session.add(Group(name='Trivia Club', slug='trivia-plots', trivia_enabled=True))
        films = [Movie(title=t, tmdb_id=n, imdb_id=imdb, release_year='1990')
                 for t, n, imdb in (('Not Playing', 800001, 'tt1'), ('Playing', 800002, 'tt2'), ('Not Asked Of', 800003, None))]
        db.session.add_all(films)
        db.session.add_all([PoolFilm(tmdb_id=800010 + n, title=f'Pool {n}', year=1980, vote_count=votes) for n, votes in enumerate((2000, 30000, 90))])
        db.session.add_all([FilmFacts(tmdb_id=800010 + n, tries=1, cast_names='', asked_at=_utcnow_naive()) for n in range(3)])
        db.session.flush()
        db.session.add(Showtime(movie_id=films[1].id, theatre_id=Theatre.query.first().id, start_time=_utcnow_naive() + timedelta(days=2)))
        db.session.commit()
        yield out


def test_the_calendars_films_first_then_the_best_known(asked, monkeypatch):
    import film_plots
    monkeypatch.setattr(film_plots, 'A_TURN', 2)
    assert film_plots.stock() == 2 and film_plots.stock() == 1
    assert asked == ['Playing', 'Pool 1', 'Pool 0', 'Not Playing']                         # and nobody's 'Pool 2'
    assert set(film_plots.kept()) == {800002, 800011, 800001}
    assert film_plots.stock() == 0 and len(asked) == 4                                   # a film with none isn't asked about again


def test_nothing_is_asked_where_nobody_plays_trivia(asked):
    import film_plots
    from app import db, Group
    Group.query.update({'trivia_enabled': False})
    db.session.commit()
    assert film_plots.stock() == 0 and not asked


def test_it_stops_at_its_share_of_the_day(asked, monkeypatch):
    import film_plots
    monkeypatch.setattr(film_plots, 'FOR_TRIVIA', 3)
    assert film_plots.stock() == 2 and len(asked) == 3
    assert film_plots.stock() == 0 and len(asked) == 3


def test_it_stops_when_omdb_doesnt_answer(asked):
    import enrich
    import film_plots
    asked.says['Playing'] = enrich.OMDB_FAILED
    assert film_plots.stock() == 0 and asked == ['Playing'] and film_plots.kept() == {}


def test_trivia_and_the_puzzles_ask_about_a_film_once_between_them(asked, monkeypatch):
    import ai_shared
    import emoji_plots
    import film_plots
    told = []
    monkeypatch.setattr(ai_shared, '_ai', lambda: SimpleNamespace(chat=lambda messages, **k: told.append(messages[-1]['content']) or '🚢🌊😢💔'))
    film_plots.stock()
    f = next(f for f in emoji_plots.wanted() if f.title == 'Playing')
    assert emoji_plots.make(f) and asked.count('Playing') == 1 and STORY.strip() in told[0]


def test_the_days_calls_are_enough_for_both():
    import emoji_plots
    import film_plots
    assert film_plots.FOR_TRIVIA + emoji_plots.AT_FIRST <= film_plots.A_DAY


def test_a_film_not_looked_up_yet_may_still_get_one(asked):
    """Without its IMDb id, an answer of none may only mean it wasn't found."""
    import film_plots
    from app import FilmPlot
    f = SimpleNamespace(title='Unheard Of', year=1990, tmdb_id=800099, imdb_id=None)
    asked.says['Unheard Of'] = None
    assert film_plots.of(f) is None and not FilmPlot.query.count()
    asked.says['Unheard Of'] = 'Short.'
    assert film_plots.of(SimpleNamespace(title='Unheard Of', year=1990, tmdb_id=800099, imdb_id='tt9')) == '' and FilmPlot.query.count() == 1
