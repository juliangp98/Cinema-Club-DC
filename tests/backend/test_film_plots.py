"""Trivia's plots, kept ahead of time from OMDb (film_plots.py): a few after each scrape, the calendar's films first, and never
past their share of the day's calls."""
from datetime import timedelta

import pytest

from helpers import setup_db


@pytest.fixture
def asked(monkeypatch):
    """The films OMDb was asked about, in turn: one playing, one of ours that isn't, and the pool's by fame."""
    import emoji_plots
    from app import app, db, Movie, PoolFilm, Showtime, Theatre, _utcnow_naive
    setup_db()
    out = []
    with app.app_context():
        Showtime.query.delete()
        Movie.query.update({'tmdb_id': None})
        films = [Movie(title=t, tmdb_id=n, release_year='1990') for t, n in (('Not Playing', 800001), ('Playing', 800002))]
        db.session.add_all(films)
        db.session.add_all([PoolFilm(tmdb_id=800010 + n, title=f'Pool {n}', year=1980, vote_count=votes) for n, votes in enumerate((2000, 30000, 90))])
        db.session.flush()
        db.session.add(Showtime(movie_id=films[1].id, theatre_id=Theatre.query.first().id, start_time=_utcnow_naive() + timedelta(days=2)))
        db.session.commit()

        def plot(f):
            out.append(f.title)
            return None if f.title == 'Pool 0' else 'A plot of it. ' * 10
        monkeypatch.setattr(emoji_plots, 'plot', plot)
        yield out


def test_the_calendars_films_first_then_the_best_known(asked):
    import film_plots
    assert film_plots.fill(most=2) == 2 and film_plots.fill() == 1
    assert asked == ['Playing', 'Pool 1', 'Pool 0', 'Not Playing']                         # and nobody's 'Pool 2'
    assert set(film_plots.kept()) == {800002, 800011, 800001}
    assert film_plots.fill() == 0 and len(asked) == 4                                    # a film with none isn't asked about again


def test_it_stops_at_its_share_of_the_day(asked, monkeypatch):
    import film_plots
    monkeypatch.setattr(film_plots, 'A_DAY', 3)
    assert film_plots.fill() == 2 and len(asked) == 3
    assert film_plots.fill() == 0 and len(asked) == 3


def test_it_stops_when_omdb_doesnt_answer(asked, monkeypatch):
    import emoji_plots
    import film_plots

    def plot(f):
        asked.append(f.title)
        raise emoji_plots.Unanswered()
    monkeypatch.setattr(emoji_plots, 'plot', plot)
    assert film_plots.fill() == 0 and asked == ['Playing'] and film_plots.kept() == {}


def test_less_than_the_puzzles_get():
    import emoji_plots
    import film_plots
    assert film_plots.A_DAY <= emoji_plots.A_DAY / 2                                      # they come out of the same calls
