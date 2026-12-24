"""The small true things (tidbits.py): which are worth saying, what they say, and what they never give away."""
from datetime import datetime, timedelta

from news_club import NOON, c, clock, saw, show  # noqa: F401 — fixtures
from test_recaps import film, went


def facts():
    import tidbits
    from app import db, Group
    return tidbits.Facts(db.session.get(Group, 1))


def test_a_film_is_the_same_one_whichever_list_it_came_from(c, clock):
    """Ours, or somebody's diary: by our id, else TMDB's, else its title and year (a remake is another film)."""
    from app import app, db, LetterboxdEntry, Stub
    sid = show('The Red Shoes', day=-3)
    film(sid, tmdb_id=19542), went(c, sid, 'Ana')
    day = (NOON - timedelta(days=5)).date()
    with app.app_context():
        logged = lambda who, title, year, tmdb=None, **how: db.session.add(Stub(
            user_id=c[who], title=title, title_key=title.lower(), year=year, tmdb_id=tmdb, seen_on=day, source='letterboxd', place='home', **how))
        logged('Bo', 'The Red Shoes', 1948, 19542), logged('Ana', 'Heat', 1995, 949), logged('Bo', 'Heat', 1995), logged('Cy', 'Heat', 1986)
        db.session.add(LetterboxdEntry(user_id=c['Bo'], guid='h', watched_on=day, title='Heat', year=1995, tmdb_id=949, runtime=170))
        db.session.commit()
        by = {(v.who, v.film.title, v.film.year): v.film for v in facts().views}
        assert by[c['Bo'], 'The Red Shoes', 1948] is by[c['Ana'], 'The Red Shoes', 1948]
        assert by[c['Bo'], 'Heat', 1995] is by[c['Ana'], 'Heat', 1995] is not by[c['Cy'], 'Heat', 1986]
        assert by[c['Bo'], 'Heat', 1995].minutes == 170 and by[c['Cy'], 'Heat', 1986].minutes is None


def test_a_private_film_is_counted_and_never_told(c, clock):
    from app import app
    saw(c, 'Bo', 2, day=-1), saw(c, 'Bo', 1, theatre='afi', day=-2)
    with app.app_context():
        f, june = facts(), (datetime(2031, 6, 1), datetime(2031, 7, 1))
        assert len(f.between(*june)) == 3 and [v.film.title for v in f.told(*june)] == ['Bo 0 -2']
        assert f.between(datetime(2031, 5, 1), june[0]) == []


def test_films_are_matched_to_ours_as_they_were_one_by_one(c, clock):
    """stubs.ours looks only at the films it could be, and picks the one it always did."""
    import letterboxd
    import stubs
    from app import app, db, Movie, Stub
    with app.app_context():
        for title, year, tmdb in (('Solaris', '1972', None), ('SOLARIS in 35mm', '1972', 593), ('Solaris', '2002', 2103), ('Ran', '', 11645), ("Schindler's List", '1993', None)):
            db.session.add(Movie(title=title, release_year=year, tmdb_id=tmdb))
        for i, (title, year, tmdb) in enumerate((('Solaris', 1972, None), ('Solaris', 1972, 593), ('Solaris', 2002, None), ('Solaris', 1973, None), ('Ran', 1985, 11645),
                                  ('Schindler’s List', 1994, 424), ('Schindlers List', 1993, None), ('Nothing of Ours', 1993, None))):
            db.session.add(Stub(user_id=c['Bo'], title=title, title_key=title.lower(), year=year, tmdb_id=tmdb, seen_on=(NOON - timedelta(days=i)).date(), source='letterboxd'))
        db.session.commit()
        logged, movies = Stub.query.all(), Movie.query.all()
        slowly = {s.id: next((m.id for m in movies if letterboxd.same_film(m, s.film)), None) for s in logged}
        got = stubs.ours(logged)
        assert {sid: m.id for sid, m in got.items()} == {sid: m for sid, m in slowly.items() if m} and len(got) == 7
