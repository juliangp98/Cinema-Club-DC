"""Phase 8 sync rules: a show gone from a venue's site is off sale (likely
sold out), never cancelled; a partial run takes nothing off sale; a show
listed twice is one show; end times follow the film; announced films stop
saying "Coming soon" once their tickets came up. No network."""
import datetime

import pytest

from helpers import setup_db
from scrapers.base import nice_title

NOW = datetime.datetime.now().replace(second=0, microsecond=0)


@pytest.fixture
def suns(monkeypatch):
    """Suns, seeded, with nothing enriched (no TMDB)."""
    import enrich
    from app import app, seed_theatres, Theatre
    setup_db()
    monkeypatch.setattr(enrich, 'enrich_movie', lambda *a, **k: None)
    with app.app_context():
        seed_theatres()
        return Theatre.query.filter_by(slug='suns').first().id


def cfg():
    from scrapers import get_config
    return get_config('suns')


def film(title, *starts, sold=(), **extra):
    return {'title': title, 'runtime_minutes': extra.pop('runtime', 100), **extra,
            'showtimes': [{'start_time': t, 'end_time': None if extra.get('no_end') else t + datetime.timedelta(minutes=120),
                           'purchase_link': 'https://example.test/t', 'is_sold_out': t in sold} for t in starts]}


def sync(movies):
    from scrapers.sync import sync_to_db
    return sync_to_db(cfg(), movies)


def rows(title):
    from app import app, Showtime, Movie
    with app.app_context():
        m = Movie.query.filter_by(title=nice_title(title)).first()
        return [dict(start=s.start_time, sold=s.is_sold_out, off=bool(s.off_sale_at), cancelled=bool(s.is_cancelled),
                     end=s.end_time, id=s.id)
                for s in Showtime.query.filter_by(movie_id=m.id).order_by(Showtime.start_time)] if m else []


def day(n, hour=19):
    return datetime.datetime.combine(NOW.date() + datetime.timedelta(days=n), datetime.time(hour))


def test_a_vanished_show_goes_off_sale_and_keeps_its_rsvps(suns):
    from app import app, db, RSVP, User, Showtime
    sync([film('KEEPER', day(1), day(2)), film('OTHER', day(3))])
    with app.app_context():
        u = User(name='Olly', email='olly@scratch.test')
        db.session.add(u)
        db.session.flush()
        sid = rows('KEEPER')[0]['id']
        db.session.add(RSVP(user_id=u.id, showtime_id=sid, status='going'))
        db.session.commit()
    sync([film('KEEPER', day(2)), film('OTHER', day(3))])            # the first KEEPER show is gone
    gone, kept = rows('KEEPER')
    assert gone['off'] and gone['sold'] and not gone['cancelled']
    assert not kept['off'] and not kept['sold']
    with app.app_context():
        assert RSVP.query.filter_by(showtime_id=sid).count() == 1
        assert db.session.get(Showtime, sid).to_dict()['off_sale'] is True
    sync([film('KEEPER', day(1), day(2)), film('OTHER', day(3))])    # back on the site
    back = rows('KEEPER')[0]
    assert not back['off'] and not back['sold']


def test_the_new_showtimes_post_counts_whats_on_film(suns):
    import json
    from app import app, ScrapeEvent
    sync([film('RAN in 35mm', day(1), day(2)), film('HEAT in 70mm', day(3)), film('ALIEN', *(day(n, 21) for n in range(1, 8)))])
    with app.app_context():
        [p] = [json.loads(e.payload_json) for e in ScrapeEvent.query.filter(ScrapeEvent.payload_json.like('%on_film%'))]
    assert p['new_showtime_count'] == 10 and p['on_film'] == 3


def test_a_partial_run_takes_nothing_off_sale(suns):
    from app import app, ScrapeRun
    from scrapers.base import ScrapeResult
    sync([film('KEEPER', day(1), day(2)), film('OTHER', day(3))])
    run_id = sync(ScrapeResult([film('OTHER', day(3))], partial=True))
    assert not any(r['off'] for r in rows('KEEPER'))
    with app.app_context():
        run = ScrapeRun.query.get(run_id)
        assert run.status == 'partial' and run.off_sale_showtimes == 0


def test_the_same_show_listed_twice_is_one_show(suns):
    sync([film('TWICE', day(1), day(1), sold=(day(1),)) | {'showtimes': [
        {'start_time': day(1), 'end_time': None, 'purchase_link': '', 'is_sold_out': True},
        {'start_time': day(1), 'end_time': None, 'purchase_link': '', 'is_sold_out': False}]}])
    (r,) = rows('TWICE')
    assert not r['sold']                                            # another screen still has seats


def test_end_time_follows_the_film_when_the_venue_doesnt_say(suns):
    from app import app, db, Movie
    sync([{'title': 'SHORT ONE', 'runtime_minutes': None,
           'showtimes': [{'start_time': day(1), 'end_time': None, 'purchase_link': '', 'is_sold_out': False}]}])
    with app.app_context():
        Movie.query.filter_by(title='Short One').first().runtime_minutes = 80
        db.session.commit()
    sync([{'title': 'SHORT ONE', 'runtime_minutes': None,
           'showtimes': [{'start_time': day(1), 'end_time': None, 'purchase_link': '', 'is_sold_out': False}]}])
    assert rows('SHORT ONE')[0]['end'] == day(1) + datetime.timedelta(minutes=100)    # 80 + 20


def test_a_venue_cancellation_is_kept_as_one(suns):
    show = film('CALLED OFF', day(1))
    show['showtimes'][0]['is_cancelled'] = True
    sync([show, film('OTHER', day(3))])
    (r,) = rows('CALLED OFF')
    assert r['cancelled'] and not r['off']


def test_old_cancellations_come_back_as_off_sale(suns):
    from app import app, db, migrate, BotSetting, Showtime
    sync([film('WAS CANCELLED', day(1))])
    with app.app_context():
        Showtime.query.update({'is_cancelled': True})
        db.session.query(BotSetting).filter_by(key='off_sale_backfill_done').delete()
        db.session.commit()
        migrate()
    (r,) = rows('WAS CANCELLED')
    assert r['off'] and r['sold'] and not r['cancelled']


# ─── Announced films (THE INVASION, Oct 18) ───────────────────────────────────

def announce(title, on):
    from scrapers.sync import sync_announced
    return sync_announced(cfg(), [{'title': title, 'announced_for': on, 'url': 'https://sunscinema.com/movies/x/'}])


def announcement(title):
    from app import app, Announcement, Movie
    with app.app_context():
        m = Movie.query.filter_by(title=nice_title(title)).first()
        a = Announcement.query.filter_by(movie_id=m.id).first() if m else None
        return a and {'on_sale': bool(a.on_sale_at), 'expected_on': a.expected_on}


def test_a_film_whose_show_already_started_isnt_coming_soon(suns):
    from app import app, db, Showtime, Movie
    sync([film('THE INVASION', day(1))])
    with app.app_context():                                         # tonight's show has started
        m = Movie.query.filter_by(title='The Invasion').first()
        Showtime.query.filter_by(movie_id=m.id).update({'start_time': NOW - datetime.timedelta(hours=1)})
        db.session.commit()
    assert announce('THE INVASION', NOW.date()) == 0
    assert announcement('THE INVASION') is None


def test_a_sold_out_or_off_sale_film_isnt_coming_soon(suns):
    sync([film('SOLD OUT FILM', day(2), sold=(day(2),)), film('OTHER', day(3))])
    sync([film('OTHER', day(3))])                                   # …and now gone from the site
    assert announce('SOLD OUT FILM', day(2).date()) == 0


def test_a_stuck_coming_soon_clears_itself(suns):
    assert announce('LATE TICKETS', day(2).date()) == 1             # posted before its showtimes
    from app import app, db, Announcement
    sync([film('LATE TICKETS', day(2)), film('OTHER', day(3))])
    with app.app_context():                                         # as if alert_on_sale had missed it
        Announcement.query.update({'on_sale_at': None})
        db.session.commit()
    announce('LATE TICKETS', day(2).date())
    assert announcement('LATE TICKETS')['on_sale']


def test_a_return_engagement_is_announced_again(suns):
    from app import app, db, Showtime, Movie
    sync([film('BACK AGAIN', day(1))])
    with app.app_context():                                         # its run ended last week
        m = Movie.query.filter_by(title='Back Again').first()
        Showtime.query.filter_by(movie_id=m.id).update({'start_time': day(-6)})
        db.session.commit()
    assert announce('BACK AGAIN', day(25).date()) == 1               # posted again for three weeks on
    assert announcement('BACK AGAIN') == {'on_sale': False, 'expected_on': day(25).date()}


# ─── A scraper that fails outright tells the owner ─────────────────────────────

def test_a_failed_scrape_is_recorded_as_an_error(suns, monkeypatch):
    import scraper
    from app import app, ScrapeEvent, ScrapeRun
    from scrapers.base import finish_scrape

    def broken():
        return finish_scrape('Suns Cinema', [], ValueError('no films on the upcoming page — has its layout changed?'))
    c = cfg()
    monkeypatch.setattr(c, 'scrape', broken)
    monkeypatch.setattr(c, 'announced', None)
    scraper.run([c])
    with app.app_context():
        run = ScrapeRun.query.order_by(ScrapeRun.id.desc()).first()
        assert run.status == 'error' and 'layout' in run.error_text
        assert ScrapeEvent.query.filter_by(event_type='scrape_error').count() == 1     # the owner's DM


def test_films_are_looked_up_before_anything_is_written(suns, monkeypatch):
    """A write holds SQLite's lock until the commit; while the scraper asks
    TMDB about each new film, the site and the bot must still be able to
    write (an admin's Skip on a game post failed during a scrape). So every
    lookup happens first, outside any write — and each is asked only once."""
    import sqlite3
    import enrich
    from app import app
    path = app.config['SQLALCHEMY_DATABASE_URI'].removeprefix('sqlite:///')
    asked = []

    def lookup(title, year=None, alternates=()):
        asked.append(title)
        other = sqlite3.connect(path, timeout=0)          # someone else writing right now
        other.execute('BEGIN IMMEDIATE')
        other.execute('ROLLBACK')
        other.close()
        return None
    monkeypatch.setattr(enrich, 'enrich_movie', lookup)
    sync([film('FIRST LOOK', day(1)), film('SECOND LOOK', day(2)), film('THIRD LOOK', day(3))])
    assert asked == ['FIRST LOOK', 'SECOND LOOK', 'THIRD LOOK']
    assert [len(rows(t)) for t in ('FIRST LOOK', 'SECOND LOOK', 'THIRD LOOK')] == [1, 1, 1]


def test_a_picture_s_number_isn_t_a_poster(suns):
    """Angelika and Alamo send a picture's id for some shows: no poster, and an old one saved that way goes."""
    from app import app, db, Movie
    poster = lambda: Movie.query.filter_by(title='Secret Cinema').first().poster_url
    sync([film('SECRET CINEMA', day(1), poster_url='26844')])
    with app.app_context():
        assert not poster()
        Movie.query.filter_by(title='Secret Cinema').first().poster_url = '26844'
        db.session.commit()
    sync([film('SECRET CINEMA', day(1))])
    with app.app_context():
        assert not poster()
    sync([film('SECRET CINEMA', day(1), poster_url='https://example.test/p.jpg')])
    with app.app_context():
        assert poster() == 'https://example.test/p.jpg'


def test_a_length_nobody_gave_stays_unknown(suns, monkeypatch):
    """A venue that doesn't say how long a film is comes in as 120. TMDB's own 120 counts; its silence doesn't make a guess one."""
    import enrich
    from app import app, Movie
    tmdb = {'KNOWN': {'tmdb_id': 1, 'runtime_minutes': 120}, 'UNKNOWN': {'tmdb_id': 2, 'runtime_minutes': None}, 'SAID': {'tmdb_id': 3}}
    monkeypatch.setattr(enrich, 'enrich_movie', lambda title, *a, **k: tmdb.get(title.upper()))
    films = [film('KNOWN', day(1), runtime=120), film('UNKNOWN', day(2), runtime=120, no_end=True), film('SAID', day(3), runtime=95), film('MARATHON', day(4), runtime=120)]
    lengths = lambda: {m.title.upper(): m.minutes for m in Movie.query if m.title.upper() in ('KNOWN', 'UNKNOWN', 'SAID', 'MARATHON')}
    for _ in range(2):                                               # …and the next night's scrape doesn't put it back
        sync(films)
        with app.app_context():
            assert lengths() == {'KNOWN': 120, 'UNKNOWN': None, 'SAID': 95, 'MARATHON': None}
        monkeypatch.setattr(enrich, 'enrich_movie', lambda *a, **k: None)
    [unknown] = rows('UNKNOWN')
    assert unknown['end'] == unknown['start'] + datetime.timedelta(minutes=140)          # its end is still a guess


# ─── A film TMDB dropped, and a later one with its title (tmdb_terms.forget) ──

def dropped(**more):
    """Solaris (1972), which TMDB said twice it hasn't got: its label is known, its year is still there."""
    from app import app, db, Movie, MovieAlias
    from scrapers.base import normalize_title
    with app.app_context():
        m = Movie(**{'title': 'Solaris', 'title_normalized': normalize_title('Solaris'), 'release_year': '1972', 'tmdb_fields': 'release_year',
                     'year_until': NOW + datetime.timedelta(days=20), **more})
        db.session.add(m)
        db.session.flush()
        db.session.add(MovieAlias(title='SOLARIS', movie_id=m.id))
        db.session.commit()
        return m.id


def solaris(year, tmdb_id):
    return {'tmdb_id': tmdb_id, 'tmdb_title': 'Solaris', 'matched_query': 'Solaris', 'release_year': year, 'description': f'The one from {year}.'}


def films_called(title):
    from app import app, Movie
    with app.app_context():
        return {m.id: (m.release_year, m.tmdb_id, len(m.showtimes)) for m in Movie.query.filter(Movie.title.ilike(title))}


@pytest.mark.parametrize('was', [{}, {'tmdb_fields': None}, {'release_year': None, 'tmdb_fields': ''}], ids=['its year', 'from before', 'its year gone'])
def test_a_later_film_with_the_title_gets_its_own_page(suns, monkeypatch, was):
    import enrich
    old = dropped(**was)
    monkeypatch.setattr(enrich, 'enrich_movie', lambda *a, **k: solaris('2028', 77))
    sync([film('Solaris', day(1), release_year='2028')])                            # a label we haven't seen
    now = films_called('solaris')
    assert now.pop(old) == (was.get('release_year', '1972'), None, 0) and list(now.values()) == [('2028', 77, 1)]


def test_its_own_label_never_makes_it_the_later_film(suns, monkeypatch):
    import enrich
    asked, old = [], dropped()
    monkeypatch.setattr(enrich, 'enrich_movie', lambda t, year=None, **k: asked.append(year) or solaris('2028', 77))
    sync([film('SOLARIS', day(1), release_year='2026')])                            # the venue's year is the re-release's
    assert not asked and films_called('solaris') == {old: ('1972', None, 1)}


@pytest.mark.parametrize('label', ['SOLARIS', 'Solaris in 35mm'], ids=['its label', 'a new one'])
def test_the_scraper_doesnt_say_which_film_a_dropped_one_is_now(suns, monkeypatch, label):
    """A search's first answer may be another film with the title from that year. film_facts._find_again tells them apart."""
    import enrich
    from app import app, db, Movie, Stub
    old = dropped(tmdb_was=593)
    with app.app_context():
        db.session.add(Stub(user_id=1, title='Solaris', title_key='solaris', year=1972, tmdb_id=593, seen_on=day(1), source='site'))
        db.session.commit()
    monkeypatch.setattr(enrich, 'enrich_movie', lambda *a, **k: solaris('1972', 78))
    sync([film(label, day(1), description='The theatre wrote this.')])
    assert films_called('solaris') == {old: ('1972', None, 1)}                      # its screening is on its page
    with app.app_context():
        m = db.session.get(Movie, old)
        assert m.year_until and m.tmdb_was == 593 and m.description == 'The theatre wrote this.'
        assert [s.tmdb_id for s in Stub.query.filter_by(title='Solaris')] == [593]


def test_its_own_label_doesnt_make_it_one_with_another_page(suns, monkeypatch):
    """We have a page for it under TMDB's new number: making them one is the owner's (film_facts.link)."""
    import enrich
    from app import app, db, Movie
    from references import merge_same_films
    old = dropped()
    with app.app_context():
        db.session.add(Movie(title='Solaris', release_year='1972', tmdb_id=78))
        db.session.commit()
    monkeypatch.setattr(enrich, 'enrich_movie', lambda *a, **k: solaris('1972', 78))
    sync([film('SOLARIS', day(1))])
    with app.app_context():
        assert merge_same_films() == 0
    now = films_called('solaris')
    assert now.pop(old) == ('1972', None, 1) and list(now.values()) == [('1972', 78, 0)]


def test_one_whose_time_ran_out_isnt_taken_for_a_later_one(suns, monkeypatch):
    """TMDB was silent for six months: the film keeps its TMDB id, and lost its year."""
    import enrich
    old = dropped(release_year=None, tmdb_fields='', year_until=None, tmdb_id=593)
    monkeypatch.setattr(enrich, 'enrich_movie', lambda *a, **k: solaris('2028', 77))
    sync([film('Solaris in 35mm', day(1))])
    now = films_called('solaris')
    assert now.pop(old) == (None, 593, 0) and list(now.values()) == [('2028', 77, 1)]


@pytest.mark.parametrize('was, year', [({'release_year': None, 'tmdb_fields': ''}, '2028'), ({}, '1972')], ids=['its year gone', 'the same year'])
def test_the_cleanup_doesnt_make_them_one_either(suns, was, year):
    from app import app, db, Movie
    from scrapers.sync import consolidate_catalog
    old = dropped(**was)
    with app.app_context():
        db.session.add(Movie(title='Solaris', release_year=year, tmdb_id=77))
        db.session.commit()
    consolidate_catalog()
    assert old in films_called('solaris') and len(films_called('solaris')) == 2


@pytest.mark.parametrize('fields, year', [('release_year', None), ('', '1972'), (None, '1972')], ids=["TMDB's", "a theatre's", 'from before'])
def test_a_dropped_films_year_goes_when_its_six_months_are_up(suns, fields, year):
    import tmdb_terms
    from app import app, db, Movie, _utcnow_naive
    old = dropped(year_until=_utcnow_naive() - datetime.timedelta(days=1), description='The theatre wrote this.', tmdb_fields=fields)
    with app.app_context():
        tmdb_terms._unclaimed(_utcnow_naive() - tmdb_terms.GONE)
        db.session.commit()
        m = db.session.get(Movie, old)
        assert (m.release_year, m.tmdb_fields or '', m.description) == (year, '', 'The theatre wrote this.') and m.year_until


@pytest.mark.parametrize('nobody', ['TBD', 'tba', 'N/A', 'Various', 'Various Directors', 'To Be Announced'])
def test_nobody_yet_isnt_a_director(suns, nobody):
    """Angelika's secret screenings are all "TBD"'s: two of them would be a director's second film."""
    from app import app, db, Movie
    secret = lambda: Movie.query.filter_by(title='Secret Cinema').first()
    sync([film('SECRET CINEMA', day(1), director=nobody, starring=nobody)])
    with app.app_context():
        assert not secret().director and not secret().starring
        secret().director = nobody                                                  # as it was saved before
        db.session.commit()
    sync([film('SECRET CINEMA', day(1), director=nobody)])
    with app.app_context():
        assert not secret().director
    sync([film('SECRET CINEMA', day(1), director='Nadia Tba, Various Smith')])       # somebody's name
    with app.app_context():
        assert secret().director == 'Nadia Tba, Various Smith'
