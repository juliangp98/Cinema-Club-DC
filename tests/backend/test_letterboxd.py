"""Letterboxd diary sync (R10f): connect your diary in your profile (the
feed must exist; one site account per username, which a club admin can
clear); diary entries that match screenings you said you were going to
follow your choice — ask (the "Did you make it?" prompt says so), always
(checked in), never; ratings show with check-ins only if you say so."""
from datetime import datetime, timedelta

from helpers import client
from letterboxd_club import DIARY, attendance, club, connect, feed  # noqa: F401 — the fixture


def pending(c, who='Ana'):
    return {p['title']: p['letterboxd'] for p in client(c[who]).get('/api/attendance/pending').json}


def test_reading_a_diary_feed():
    import letterboxd
    entries = letterboxd.parse(feed(*DIARY))
    assert [e['title'] for e in entries] == ['Vertigo', 'North by Northwest', 'Home Alone']   # lists skipped
    assert entries[0]['rating'] == 4.5 and entries[0]['tmdb_id'] == 426 and entries[1]['rating'] is None
    assert letterboxd.parse(b'not xml') == []
    assert letterboxd.clean_title('NORTH BY NORTHWEST in 70mm') == letterboxd.clean_title('North by Northwest')
    assert letterboxd.clean_title("BRAZIL - DIRECTOR'S CUT") == 'brazil'
    assert letterboxd.clean_title('Count Gore De Vol presents THE FLY (1986)') == 'the fly'
    assert letterboxd.clean_username('https://letterboxd.com/Ana_B/films/') == 'Ana_B'
    assert letterboxd.clean_username('ana b') is None


def test_connecting_checks_the_feed(club):
    assert 'no Letterboxd member' in connect(club, username='nobody').json['error']
    assert connect(club, username='bad name!').status_code == 400
    r = connect(club)
    assert r.status_code == 200 and r.json['connected'] and r.json['username'] == 'ana'
    assert r.json['checkin'] == 'ask' and r.json['ratings'] is False and r.json['synced_at']


def test_ask_marks_the_did_you_make_it_prompts(club):
    connect(club)
    p = pending(club)
    assert p['VERTIGO'] == {'rating': 4.5, 'link': 'https://letterboxd.com/ana/film/1/'}
    assert p['NORTH BY NORTHWEST in 70mm'] is not None                        # matched by title + year
    assert attendance(club['Ana'], club['VERTIGO']) is None                    # nothing logged without a yes


def test_always_checks_you_in(club):
    client(club['Ana']).put('/api/me/letterboxd', json={'checkin': 'always'})
    connect(club)
    assert attendance(club['Ana'], club['VERTIGO']) == ('went', 'letterboxd')
    assert attendance(club['Ana'], club['NXNW']) == ('went', 'letterboxd')
    assert pending(club) == {}
    import kernels
    from app import app
    with app.app_context():
        assert kernels.breakdown(club['Ana'], 1)['detail']['went'] == 10


def test_never_leaves_the_diary_out(club):
    client(club['Ana']).put('/api/me/letterboxd', json={'checkin': 'never'})
    connect(club)
    assert attendance(club['Ana'], club['VERTIGO']) is None
    assert set(pending(club).values()) == {None}


def test_already_answered_screenings_are_left_alone(club):
    client(club['Ana']).post('/api/attendance', json={'showtime_id': club['VERTIGO'], 'status': 'missed'})
    client(club['Ana']).put('/api/me/letterboxd', json={'checkin': 'always'})
    connect(club)
    assert attendance(club['Ana'], club['VERTIGO']) == ('missed', 'site')


def test_one_member_per_letterboxd_account(club):
    connect(club)
    r = connect(club, who='Bo')
    assert r.status_code == 409 and 'ask a club admin' in r.json['error']
    page = f"/api/groups/{club['slug']}/members/{club['Ana']}/edit"
    assert client(club['Bo']).post(page, json={'do': 'letterboxd_off'}).status_code == 403
    assert client(club['Adm']).post(page, json={'do': 'letterboxd_off'}).status_code == 200
    assert client(club['Ana']).get('/api/me/letterboxd').json['connected'] is False
    assert connect(club, who='Bo').status_code == 200


def test_ratings_show_in_the_feed_only_if_you_say_so(club):
    client(club['Ana']).put('/api/me/letterboxd', json={'checkin': 'always'})
    connect(club)
    card = lambda: next(c for c in client(club['Bo']).get('/api/feed', query_string={'group_id': 1}).json['cards']
                        if c.get('showtime', {}).get('id') == club['VERTIGO'])
    assert card()['letterboxd'] == []
    client(club['Ana']).put('/api/me/letterboxd', json={'ratings': True})
    [r] = card()['letterboxd']
    assert r['user']['name'] == 'Ana' and r['rating'] == 4.5 and r['link'].endswith('/film/1/')


def test_disconnecting_and_changing_the_username(club):
    connect(club)
    client(club['Ana']).put('/api/auth/profile', json={'letterboxd_username': 'someone_else'})       # never without checking it
    assert client(club['Ana']).get('/api/me/letterboxd').json == {
        'username': 'ana', 'connected': True, 'synced_at': client(club['Ana']).get('/api/me/letterboxd').json['synced_at'],
        'checkin': 'ask', 'ratings': False, 'clues': True, 'set_by': None, 'at_theatre': 0,
        'watchlist': {'on': False, 'imported_at': None, 'films': 0, 'matched': 0, 'alerts': None},
        'history': {'on': False, 'imported_at': None, 'diary': 0, 'since': None, 'films': 0}}
    assert connect(club, username='someone_else').json['username'] == 'someone_else'                 # a different diary
    gone = client(club['Ana']).delete('/api/me/letterboxd').json
    assert gone['connected'] is False and gone['username'] == ''
    assert pending(club)['VERTIGO'] is None


def test_diaries_are_read_every_few_hours(club):
    import letterboxd
    from app import app, db, User
    connect(club)
    club['calls'].clear()
    assert letterboxd.sync_due() == 0                                          # just read
    with app.app_context():
        db.session.get(User, club['Ana']).letterboxd_synced_at = datetime.utcnow() - timedelta(hours=4)
        db.session.commit()
    assert letterboxd.sync_due() == 1 and club['calls'] == ['ana']


def test_the_discord_dm_mentions_the_diary_too(club):
    """The bot's "Did you make it?" DM carries the same hint as the site."""
    from app import app, db, User
    from helpers import H, patch_bot_api
    with app.app_context():
        ana = db.session.get(User, club['Ana'])
        ana.discord_user_id, ana.notify_prefs = '7701', '{"types": {"attendance": true}}'
        db.session.commit()
    connect(club)
    [ask] = client().get('/api/internal/attendance/prompts', headers=H).json
    hints = {s['title']: s['letterboxd'] for s in ask['screenings']}
    assert hints['VERTIGO'] == {'rating': 4.5, 'link': 'https://letterboxd.com/ana/film/1/'}
    text = patch_bot_api().attendance_embed(ask['screenings']).description
    assert text.count("It's in your Letterboxd diary.") == 2 and 'VERTIGO' in text


def test_nobody_waits_while_a_diary_is_looked_up(club, monkeypatch):
    """New entries were saved in the same breath as up to 25 TMDB lookups, and
    everyone else's saves waited (then failed) behind them."""
    import sqlite3
    import enrich
    from app import app, db
    with app.app_context():
        path = db.engine.url.database
    asked = []

    def details(tmdb_id):
        con = sqlite3.connect(path, timeout=0.2)
        con.execute('UPDATE user SET name = name'), con.commit(), con.close()
        asked.append(tmdb_id)
        return {'genres': 'drama', 'runtime_minutes': 100}
    monkeypatch.setattr(enrich, 'tmdb_details', details)
    from app import LetterboxdEntry, Movie
    with app.app_context():
        Movie.query.filter_by(tmdb_id=426).update({'tmdb_id': None, 'release_year': None})
        db.session.commit()
    connect(club)
    assert asked
    with app.app_context():
        assert {e.genres for e in LetterboxdEntry.query.filter(LetterboxdEntry.tmdb_id.in_(asked))} == {'drama'}


def test_one_diary_that_fails_doesnt_stop_the_rest(club, monkeypatch):
    import letterboxd
    from app import app, db, LetterboxdEntry, User
    connect(club), connect(club, 'Bo', 'bo')
    with app.app_context():
        User.query.update({'letterboxd_synced_at': None})
        db.session.commit()
    real = letterboxd.sync

    def sync(user, *a, **k):
        if user.name == 'Ana':
            db.session.add(LetterboxdEntry(user_id=user.id, guid=None))           # the database says no
            db.session.commit()
        return real(user, *a, **k)
    monkeypatch.setattr(letterboxd, 'sync', sync)
    assert letterboxd.sync_due() == 1
    with app.app_context():
        assert db.session.get(User, club['Bo']).letterboxd_synced_at


def test_reading_a_diary_has_a_limit(club, monkeypatch):
    import letterboxd
    monkeypatch.setattr(letterboxd, 'READS_PER_HOUR', 3)
    connect(club)
    codes = [client(club['Ana']).post('/api/me/letterboxd/sync').status_code for _ in range(3)]
    assert codes == [200, 200, 429]
