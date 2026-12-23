"""Cleaning scraped titles: event-code prefixes ("SOS26: THE THING") come off
the film's title, and the catalog cleanup repairs films saved with one."""
from datetime import datetime, timedelta

import pytest

from helpers import setup_db
from scrapers.base import event_label, nice_title, normalize_title, parse_movie_title


@pytest.mark.parametrize('raw, title', [
    ('SOS26: In the Mouth of Madness', 'In the Mouth of Madness'),
    ('SOS26: The Thing (1982)', 'The Thing'),
    ('SOS 26: Halloween', 'Halloween'),
    ("SOS'26 – HALLOWEEN (35mm)", 'HALLOWEEN'),
    ('AFI50: Casablanca', 'Casablanca'),
    # Real titles and program names stay as they are.
    ('2001: A Space Odyssey', '2001: A Space Odyssey'),
    ('M3GAN 2.0', 'M3GAN 2.0'),
    ('THX 1138: A Story', 'THX 1138: A Story'),
    ('Friday the 13th Part VII: The New Blood', 'Friday the 13th Part VII: The New Blood'),
    ('EPIC SUNDAY: BATMAN BEGINS', 'EPIC SUNDAY: BATMAN BEGINS'),
    ('Star Wars: Episode IV - A New Hope', 'Star Wars: Episode IV - A New Hope'),
])
def test_code_prefixes_come_off(raw, title):
    assert parse_movie_title(raw)[0] == title


def test_same_film_across_venues_and_billing_kept():
    assert normalize_title('SOS26: The Thing') == normalize_title('THE THING')
    assert event_label('SOS26: The Thing', 'The Thing') == 'SOS26: The Thing'
    assert parse_movie_title('SOS26: The Thing (1982)')[1] == '1982'


@pytest.mark.parametrize('listed, film', [
    ('WHEN HARRY MET SALLY', 'When Harry Met Sally...'),
    ('SOULEYMANE’S STORY', "Souleymane's Story"),
    ('AMELIE (35mm)', 'Amélie'),
])
def test_the_same_title_punctuated_another_way_isnt_said_twice(listed, film):
    assert event_label(listed, film) is None


def test_cleanup_repairs_films_already_saved_with_a_code():
    from app import app, db, Movie, MovieAlias, Showtime, Theatre
    from scrapers.sync import consolidate_catalog
    setup_db()
    with app.app_context():
        th = Theatre.query.first()
        good = Movie(title='The Thing', release_year='1982', tmdb_id=1091)
        bad = Movie(title='SOS26: The Thing', release_year='1982')
        lonely = Movie(title='SOS26: In the Mouth of Madness')
        db.session.add_all([good, bad, lonely])
        db.session.flush()
        st = Showtime(movie_id=bad.id, theatre_id=th.id, start_time=datetime.now() + timedelta(days=3))
        db.session.add(st)
        db.session.commit()
        good_id, bad_id, lonely_id, st_id = good.id, bad.id, lonely.id, st.id
    consolidate_catalog()                     # as backfill_enrichment.py runs it
    with app.app_context():
        st = db.session.get(Showtime, st_id)
        assert st.movie_id == good_id and db.session.get(Movie, bad_id) is None        # merged into The Thing
        assert st.event_label == 'SOS26: The Thing'                                    # the venue's billing stays
        assert MovieAlias.query.filter_by(title='SOS26: The Thing').first().movie_id == good_id
        assert db.session.get(Movie, lonely_id).title == 'In the Mouth of Madness'     # so its TMDB lookup can work


@pytest.mark.parametrize('listed, tmdb, title', [
    ('THE BLACK PIRATE', None, 'The Black Pirate'),
    ('NIGHT OF THE LIVING DEAD', None, 'Night of the Living Dead'),
    ('THE GODFATHER PART II', None, 'The Godfather Part II'),
    ('ROCKY IV: THE MOVIE I MEAN', None, 'Rocky IV: The Movie I Mean'),
    ("KEN RUSSELL'S THE DEVILS", None, "Ken Russell's The Devils"),
    ("NOSFERATU w/ THE CAMERAMAN'S REVENGE", None, "Nosferatu w/ The Cameraman's Revenge"),
    ("REX: A DINOSAUR'S STORY + MICKEY'S CHRISTMAS CAROL", None, "Rex: A Dinosaur's Story + Mickey's Christmas Carol"),
    ('A CHRISTMAS CAROL a.k.a. SCROOGE', None, 'A Christmas Carol a.k.a. Scrooge'),
    ('E.T. THE EXTRA-TERRESTRIAL', None, 'E.T. the Extra-Terrestrial'),
    ('COYOTE VS. ACME', None, 'Coyote vs. Acme'),
    ('MCCABE & MRS. MILLER', None, 'McCabe & Mrs. Miller'),
    ("L'AVVENTURA", None, "L'Avventura"),
    ('CALLE MÁLAGA', None, 'Calle Málaga'),
    ('RRR', None, 'RRR'),
    ('M*A*S*H', None, 'M*A*S*H'),
    ('WWII FROM SPACE', None, 'WWII from Space'),
    # TMDB's own spelling when it's the same words, and only then
    ('WHEN HARRY MET SALLY', 'When Harry Met Sally...', 'When Harry Met Sally...'),
    ('EXISTENZ', 'eXistenZ', 'eXistenZ'),
    ('TÁR', 'TÁR', 'TÁR'),
    ('NAUSICAÄ OF THE VALLEY OF THE WIND', 'Warriors of the Wind', 'Nausicaä of the Valley of the Wind'),
    # Not in capitals: left alone
    ('Paris, Texas', 'Paris Texas', 'Paris, Texas'),
    ('TRON: Ares', None, 'TRON: Ares'),
    ('KPop Demon Hunters', None, 'KPop Demon Hunters'),
    ('', None, ''),
])
def test_capitals_read_like_titles(listed, tmdb, title):
    assert nice_title(listed, tmdb) == title


def test_films_saved_in_capitals_are_put_right_once(monkeypatch):
    import backup
    import migrations
    from app import app, db, BotSetting, Movie, MovieAlias, PoolFilm
    setup_db()
    with app.app_context():
        db.session.add_all([Movie(title='WHEN HARRY MET SALLY', tmdb_id=990639), Movie(title='THE APARTMENT'), Movie(title='Paris, Texas'),
                            PoolFilm(tmdb_id=990639, title='When Harry Met Sally...')])
        if done := db.session.get(BotSetting, 'titles_out_of_capitals_done'):
            db.session.delete(done)
        db.session.commit()
        copies = []
        monkeypatch.setattr(backup, 'folder', lambda: '/backups')
        monkeypatch.setattr(backup, 'save', lambda kind: copies.append(kind))                 # no copy could be made: nothing changes
        migrations._titles_out_of_capitals()
        assert copies == ['before-update'] and Movie.query.filter_by(title='THE APARTMENT').count() == 1
        monkeypatch.setattr(backup, 'save', lambda kind: f'/backups/{kind}.db.gz')
        migrations._titles_out_of_capitals()
        assert {m.title for m in Movie.query.order_by(Movie.id.desc()).limit(3)} == {'When Harry Met Sally...', 'The Apartment', 'Paris, Texas'}
        sally = Movie.query.filter_by(tmdb_id=990639).one()
        assert MovieAlias.query.filter_by(title='WHEN HARRY MET SALLY').one().movie_id == sally.id        # the theatre's spelling is kept
        assert sally.title_normalized == normalize_title(sally.title)
        sally.title = 'WHEN HARRY MET SALLY'                                       # (an admin's own choice later)
        db.session.commit()
        migrations._titles_out_of_capitals()
        assert sally.title == 'WHEN HARRY MET SALLY'


def test_a_new_listing_in_capitals_is_one_nicely_titled_film():
    from app import app, db, Movie, MovieAlias
    from scrapers.sync import _movie_for
    setup_db()
    listing = {'title': 'THE BLACK PIRATE (35mm)', 'release_year': '1926'}
    with app.app_context():
        films = Movie.query.count()
        first, new = _movie_for(db, Movie, MovieAlias, listing, lambda *a, **k: None)
        assert (new, first.title) == (True, 'The Black Pirate')
        for title in ('THE BLACK PIRATE (35mm)', 'THE BLACK PIRATE', 'The Black Pirate'):
            again, new = _movie_for(db, Movie, MovieAlias, {**listing, 'title': title}, lambda *a, **k: None)
            assert (again.id, new) == (first.id, False)
        assert Movie.query.count() == films + 1


def test_a_listing_with_the_same_title_as_a_known_film_is_looked_up():
    """"The Fly" at one theatre is Cronenberg's; at the next it may be the 1958 one."""
    from app import app, db, Movie, MovieAlias
    from scrapers.sync import _movie_for
    setup_db()
    with app.app_context():
        fly = Movie(title='The Fly', title_normalized='the fly', tmdb_id=999486, release_year='1986')
        db.session.add(fly)
        db.session.flush()
        db.session.add(MovieAlias(title='THE FLY', movie_id=fly.id))
        db.session.commit()
        old = {'tmdb_id': 999411, 'tmdb_title': 'The Fly', 'release_year': '1958', 'matched_query': 'The Fly'}
        found, new = _movie_for(db, Movie, MovieAlias, {'title': 'The Fly', 'release_year': '1958'}, lambda *a, **k: old)
        assert new and found.id != fly.id and found.tmdb_id == 999411
        assert _movie_for(db, Movie, MovieAlias, {'title': 'THE FLY'}, lambda *a, **k: None)[0].id == fly.id


MERGED = ('Look at that subtle off-white coloring. The tasteful thickness of it. Oh my God, it even has a watermark.'
          'Klaatu barada nikto.')
OFFER = "I'm gonna make him an offer he can't refuse."


def put_right(rows):
    """What the one-time quote fix (E3) makes of a database with these quotes: {(text, film, who)}, run twice."""
    import migrations
    from app import app, db, BotSetting, Quote
    setup_db()
    with app.app_context():
        Quote.query.delete()
        db.session.add_all([Quote(**{'text': t, 'movie': m, 'character': c, **more}) for t, m, c, more in rows])
        db.session.delete(db.session.get(BotSetting, 'two_quotes_put_right_done'))
        db.session.commit()
        migrations._two_quotes_put_right()
        once = [(q.text, q.movie, q.character) for q in Quote.query.filter_by(deleted_at=None).order_by(Quote.id)]
        migrations._two_quotes_put_right()
        db.session.delete(db.session.get(BotSetting, 'two_quotes_put_right_done'))      # and again from the start
        migrations._two_quotes_put_right()
        assert [(q.text, q.movie, q.character) for q in Quote.query.filter_by(deleted_at=None).order_by(Quote.id)] == once
        return once


def test_two_quotes_run_together_are_split_once():
    klaatu = ('Klaatu barada nikto.', 'The Day the Earth Stood Still', 'Klaatu')
    bateman = (MERGED.removesuffix('Klaatu barada nikto.'), 'American Psycho', 'Patrick Bateman')
    vito = (OFFER, 'The Godfather', 'Vito Corleone')
    asked = [(MERGED, *klaatu[1:], {}), (OFFER, 'The Godfather', 'Michael Corleone', {})]
    assert put_right(asked) == [klaatu, vito, bateman]
    assert put_right([*asked, (*bateman, {})]) == [klaatu, vito, bateman]                    # one's there already
    assert put_right([*asked, (*bateman, {}), (*klaatu, {})]) == [vito, bateman, klaatu]     # both are


def test_a_quote_an_organizer_changed_or_removed_is_left_alone():
    from datetime import datetime
    gone = {'deleted_at': datetime(2026, 11, 1)}
    edited = [(MERGED + ' (?)', 'The Day the Earth Stood Still', 'Klaatu', {}), (MERGED, 'American Psycho', 'Bateman', {}),
              (OFFER, 'The Godfather', 'Don Corleone', {}), (OFFER, 'The Godfather Part II', 'Michael Corleone', {})]
    assert put_right(edited) == [row[:3] for row in edited]
    assert put_right([(MERGED, 'The Day the Earth Stood Still', 'Klaatu', gone), (OFFER, 'The Godfather', 'Michael Corleone', gone)]) == []
    removed = ('Klaatu barada nikto.', 'The Day the Earth Stood Still', 'Klaatu', gone)       # taken out on purpose: not added back
    assert [q[1] for q in put_right([(MERGED, 'The Day the Earth Stood Still', 'Klaatu', {}), removed])] == ['American Psycho']


def test_no_copy_no_quote_fix(monkeypatch):
    import backup
    import migrations
    from app import app, db, BotSetting, Quote
    setup_db()
    with app.app_context():
        db.session.add(Quote(text=OFFER, movie='The Godfather', character='Michael Corleone'))
        db.session.delete(db.session.get(BotSetting, 'two_quotes_put_right_done'))
        db.session.commit()
        copies = []
        monkeypatch.setattr(backup, 'folder', lambda: '/backups')
        monkeypatch.setattr(backup, 'save', lambda kind: copies.append(kind))
        migrations._two_quotes_put_right()
        assert copies == ['before-update'] and Quote.query.filter_by(text=OFFER, character='Michael Corleone').count() == 1
        monkeypatch.setattr(backup, 'save', lambda kind: f'/backups/{kind}.db.gz')
        migrations._two_quotes_put_right()
        assert Quote.query.filter_by(text=OFFER).one().character == 'Vito Corleone'
