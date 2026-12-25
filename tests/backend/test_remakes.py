"""An original and its remake on one day are two films (stubs.two_films), however and in whatever order we hear of them; and one
viewing we've only heard of roughly is still one."""
import json
import sqlite3
from itertools import permutations

import pytest

from helpers import client
from letterboxd_club import TODAY, ago, attendance, channel, club, export, feed, line, message_id, showing  # noqa: F401 — fixtures
from test_letterboxd_export import bring
from test_stubs import bot, earned, fix, mid, post, who

OLD = {'title': 'Nosferatu', 'year': 1922, 'tmdb': 653, 'rating': '4.5'}
NEW = {'title': 'Nosferatu', 'year': 1979, 'tmdb': 6404, 'rating': '3.0'}
NTH = iter(range(10_000))


def entry(film, days=1, **more):
    return {**film, 'guid': f"{film['year']}-{days}", 'day': ago(days), **more}


def diary(c, *entries, who='Ana'):
    """Their feed says this now."""
    import letterboxd
    from app import app, db, User
    with app.app_context():
        letterboxd.sync(db.session.get(User, c[who]), letterboxd.parse(feed(*entries)))
        db.session.commit()


def seen(c, name='Ana'):
    """[(year, how many days ago, stars, twin)] of the ones called that."""
    from app import app, Stub
    with app.app_context():
        rows = Stub.query.filter_by(user_id=c[name], title_key='nosferatu').filter(Stub.undone_at.is_(None))
        return sorted((s.year, (TODAY - s.seen_on).days, s.rating) for s in rows)


def posted(film, stars, days=1):
    return post(f'remake {next(NTH)}', title='Nosferatu', year=film['year'], day=ago(days), marks='★' * int(stars))


BOTH = [(1922, 1, 4.5), (1979, 1, 3.0)]
SAYS = {'feed': lambda c: diary(c, entry(OLD), entry(NEW)),
        'export': lambda c: bring(c, export(diary=[line('Nosferatu', 1922, ago(1), '4.5'), line('Nosferatu', 1979, ago(1), '3')])),
        'posts': lambda c: (posted(NEW, 3), posted(OLD, 4))}


@pytest.mark.parametrize('order', [o for n in (1, 2, 3) for o in permutations(SAYS, n)], ids='-'.join)
def test_two_films_in_any_order(channel, order):
    for _ in range(2):                                                    # and hearing it all again changes nothing
        for step in order:
            SAYS[step](channel)
        got = seen(channel)
        assert [(y, d) for y, d, _ in got] == [(1922, 1), (1979, 1)]
        if order != ('posts',):
            assert got == BOTH
    assert earned(channel)[1] == 4                                        # two films at home


@pytest.mark.parametrize('order', [('typed', 'feed'), ('feed', 'typed'), ('typed', 'export'), ('typed', 'posts')], ids='-'.join)
def test_what_they_type_is_never_a_third(channel, order):
    """"Saw Nosferatu" is one of them, whichever we take it for."""
    showing('Nosferatu', 1979, days=60)
    steps = {**SAYS, 'typed': lambda c: bot().post('/api/internal/stubs/message', json={**who('Ana'), 'message_id': message_id(next(NTH)), 'text': 'watched Nosferatu at home last night'})}
    for step in order:
        steps[step](channel)
    assert [(y, d) for y, d, _ in seen(channel)] == [(1922, 1), (1979, 1)]


def test_one_we_took_for_the_other_is_put_right_and_still_one(channel):
    showing('Nosferatu', 1979, days=60)
    bot().post('/api/internal/stubs/message', json={**who('Ana'), 'message_id': message_id(next(NTH)), 'text': 'watched Nosferatu at home last night'})
    assert [y for y, *_ in seen(channel)] == [1979]
    diary(channel, entry(OLD))                                            # their diary says which it was
    assert seen(channel) == [(1922, 1, 4.5)]


def test_two_that_were_one_until_now_come_apart(channel):
    """As it was before: one viewing, with whichever came first, and the posts and the file's lines of both."""
    from app import app, db, LetterboxdPast, Stub, StubPost
    for says in SAYS.values():
        says(channel)
    with app.app_context():
        a, b = Stub.query.filter_by(user_id=channel['Ana'], title_key='nosferatu').order_by(Stub.year)
        for model in (StubPost, LetterboxdPast):
            model.query.filter_by(stub_id=b.id).update({'stub_id': a.id})
        db.session.delete(b)
        db.session.commit()
    assert len(seen(channel)) == 1
    diary(channel, entry(OLD), entry(NEW))
    assert seen(channel) == BOTH
    with app.app_context():
        for s in Stub.query.filter_by(user_id=channel['Ana'], title_key='nosferatu'):
            assert [json.loads(p.read_json)['year'] for p in StubPost.query.filter_by(stub_id=s.id)] == [s.year]
            assert [r.year for r in LetterboxdPast.query.filter_by(stub_id=s.id)] == [s.year]


def test_the_same_year_and_title_by_their_feed_alone(channel):
    a, b = {'title': 'Pinocchio', 'year': 2022, 'tmdb': 555604}, {'title': 'Pinocchio', 'year': 2022, 'tmdb': 532639}
    from app import app, Stub
    count = lambda: Stub.query.filter_by(user_id=channel['Ana'], title_key='pinocchio').count()
    bring(channel, export(diary=[line('Pinocchio', 2022, ago(1))]))       # the file and the posts don't say which
    diary(channel, {**a, 'guid': 'a', 'day': ago(1)})
    post('which one', title='Pinocchio', year=2022, day=ago(1))
    with app.app_context():
        assert count() == 1 and Stub.query.filter_by(title_key='pinocchio').one().tmdb_id == 555604
    diary(channel, {**a, 'guid': 'a', 'day': ago(1)}, {**b, 'guid': 'b', 'day': ago(1)})
    with app.app_context():
        assert count() == 2


def test_adding_the_other_by_hand(channel, monkeypatch):
    import enrich
    monkeypatch.setattr(enrich, 'tmdb_details', lambda i: {'tmdb_title': 'Nosferatu', 'release_year': {653: '1922', 6404: '1979'}[i], 'poster_url': None})
    add = lambda i: client(channel['Ana']).post('/api/stubs', json={'tmdb_id': i, 'seen_on': ago(1).isoformat(), 'where': 'home'})
    assert [add(i).status_code for i in (653, 6404, 653)] == [200] * 3 and [y for y, *_ in seen(channel)] == [1922, 1979]
    diary(channel, entry(OLD), entry(NEW))
    assert seen(channel) == BOTH


def test_one_of_them_on_another_day(channel):
    """Each can be moved to where the other is, and neither to a day it's on already."""
    from app import app, Stub
    diary(channel, entry(OLD, 3), entry(NEW, 1))
    with app.app_context():
        ids = {s.year: s.id for s in Stub.query.filter_by(user_id=channel['Ana'], title_key='nosferatu')}
    move = lambda year, days: client(channel['Ana']).put(f'/api/stubs/{ids[year]}', json={'where': 'home', 'seen_on': ago(days).isoformat()})
    r = move(1922, 1)
    assert r.status_code == 200, (r.status_code, r.json)
    assert [(y, d) for y, d, _ in seen(channel)] == [(1922, 1), (1979, 1)]
    diary(channel, entry(OLD, 3), entry(NEW, 1))                          # their word on the day stays, whatever's read again
    assert [(y, d) for y, d, _ in seen(channel)] == [(1922, 1), (1979, 1)]


def test_one_goes_from_their_diary(channel):
    diary(channel, entry(OLD), entry(NEW))
    import letterboxd
    from app import app, db, LetterboxdEntry, User
    with app.app_context():
        letterboxd.unlink(db.session.get(User, channel['Ana'])) if False else None
        import stubs
        from app import Stub
        LetterboxdEntry.query.filter_by(user_id=channel['Ana'], year=1979).delete()
        stubs.drop(Stub.query.filter_by(user_id=channel['Ana'], title_key='nosferatu').all())      # (what isn't in their diary any more goes)
        db.session.commit()
    assert seen(channel) == [(1922, 1, 4.5)]


def test_two_accounts_with_one_each(channel):
    import accounts
    from app import app, db, User
    diary(channel, entry(OLD))
    diary(channel, entry(NEW), entry(OLD, 2), who='Bo')
    with app.app_context():
        accounts.merge(db.session.get(User, channel['Ana']), db.session.get(User, channel['Bo']))
        db.session.commit()
    got = seen(channel)
    assert (1922, 1, 4.5) in got and len({(y, d) for y, d, _ in got}) == len(got)


def test_two_accounts_with_both(channel):
    import accounts
    from app import app, db, User
    diary(channel, entry(OLD), entry(NEW))
    diary(channel, entry(NEW), entry(OLD), who='Bo')
    with app.app_context():
        for name in ('Ana', 'Bo'):                                        # (one diary, so it isn't taken for somebody else's)
            db.session.get(User, channel[name]).letterboxd_username = 'ana'
        db.session.commit()
        accounts.merge(db.session.get(User, channel['Ana']), db.session.get(User, channel['Bo']))
        db.session.commit()
    assert [(y, d) for y, d, _ in seen(channel)] == [(1922, 1), (1979, 1)]


def test_a_ticket_for_the_remake_they_say(channel):
    """"Fix this film" with the year of the other one."""
    showing('Nosferatu', 1922, days=60)
    m = message_id(next(NTH))
    bot().post('/api/internal/stubs/message', json={**who('Ana'), 'message_id': m, 'text': 'watched Nosferatu at home last night'})
    assert [y for y, *_ in seen(channel)] == [1922]
    showing('Nosferatu the Vampyre', 1979, days=60)
    from app import app, db, Movie
    with app.app_context():
        Movie.query.filter_by(title='Nosferatu the Vampyre').one().title = 'Nosferatu'
        db.session.commit()
    r = bot().post('/api/internal/stubs/name', json={**who('Ana'), 'message_id': m, 'title': 'Nosferatu (1979)', 'theatre': '', 'seen_on': ''})
    assert r.status_code == 200 and [y for y, *_ in seen(channel)] == [1979], r.json
    assert fix and mid and attendance


# ─── One film, a few years apart ──────────────────────────────────────────────

SLOW = 'Memoria Lenta'                                                    # TMDB has it as of 2023, and Letterboxd 2021


@pytest.mark.parametrize('order', [('by hand', 'export'), ('export', 'by hand'), ('by hand', 'posted'), ('typed', 'feed', 'export'), ('typed', 'export'), ('typed', 'posted'),
                                   ('feed', 'by hand', 'export'), ('typed', 'feed', 'posted'), ('posted', 'typed', 'feed', 'by hand', 'export')], ids='-'.join)
def test_the_years_dont_agree_and_its_still_one(channel, monkeypatch, order):
    """The file and Filmlinkd's posts have no TMDB number, and one film can be two years older at Letterboxd."""
    import enrich
    from app import app, Stub
    monkeypatch.setattr(enrich, 'tmdb_details', lambda i: {'tmdb_title': SLOW, 'release_year': '2023', 'poster_url': None})
    showing(SLOW, 2023, days=60, tmdb=100)
    steps = {'by hand': lambda: client(channel['Ana']).post('/api/stubs', json={'tmdb_id': 100, 'seen_on': ago(1).isoformat(), 'where': 'home'}),
             'export': lambda: bring(channel, export(diary=[line(SLOW, 2021, ago(1), '4')])), 'posted': lambda: post(f'slow {next(NTH)}', title=SLOW, year=2021, day=ago(1)),
             'typed': lambda: bot().post('/api/internal/stubs/message', json={**who('Ana'), 'message_id': message_id(next(NTH)), 'text': f'watched {SLOW} at home last night'}),
             'feed': lambda: diary(channel, {'guid': 'm1', 'title': SLOW, 'year': 2021, 'tmdb': 100, 'day': ago(1)})}
    for _ in range(2):
        for step in order:
            steps[step]()
    with app.app_context():
        s = Stub.query.filter_by(user_id=channel['Ana'], title=SLOW).one()
        assert s.tmdb_id == 100 or not {'by hand', 'typed', 'feed'} & set(order)
    assert earned(channel)[1] == 2


def test_nor_can_it_be_moved_onto_itself(channel, monkeypatch):
    import enrich
    from app import app, Stub
    monkeypatch.setattr(enrich, 'tmdb_details', lambda i: {'tmdb_title': SLOW, 'release_year': '2023', 'poster_url': None})
    client(channel['Ana']).post('/api/stubs', json={'tmdb_id': 100, 'seen_on': ago(1).isoformat(), 'where': 'home'})
    bring(channel, export(diary=[line(SLOW, 2021, ago(3), '4')]))
    with app.app_context():
        i = Stub.query.filter_by(user_id=channel['Ana'], source='export').one().id
    assert client(channel['Ana']).put(f'/api/stubs/{i}', json={'where': 'home', 'seen_on': ago(1).isoformat()}).status_code == 409


# ─── The table ────────────────────────────────────────────────────────────────

def old_shape(path):
    """The table as it was: one film of a title a day."""
    con = sqlite3.connect(path)
    made = con.execute("SELECT sql FROM sqlite_master WHERE name = 'stub'").fetchone()[0]
    was = made.replace("\ttwin INTEGER DEFAULT '0' NOT NULL, \n", '').replace('(user_id, seen_on, title_key, twin)', '(user_id, seen_on, title_key)').replace('CREATE TABLE stub', 'CREATE TABLE stub_was')
    assert 'twin' not in was
    con.execute(was)
    cols = ', '.join(r[1] for r in con.execute('PRAGMA table_info(stub_was)'))
    con.execute(f'INSERT INTO stub_was ({cols}) SELECT {cols} FROM stub')
    con.execute('DROP TABLE stub')
    con.execute('ALTER TABLE stub_was RENAME TO stub')
    con.commit()
    con.close()


def test_the_table_is_made_again_with_everything_in_it(channel, tmp_path, monkeypatch):
    import backup
    import stubs
    from app import app, db, prepare_db, Stub
    monkeypatch.setattr(stubs._one_a_day, 'over', False)
    monkeypatch.setenv('BACKUP_DIR', str(tmp_path / 'b'))
    diary(channel, entry(OLD), {'guid': 'v', 'title': 'Vertigo', 'year': 1958, 'tmdb': 426, 'day': ago(4), 'review': 'Tall'})
    with app.app_context():
        path = db.engine.url.database
        db.session.remove()
        db.engine.dispose()
    old_shape(path)
    rows = lambda: sqlite3.connect(path).execute('SELECT id, user_id, title, year, seen_on, logged_on, rating, review, source, created_at FROM stub ORDER BY id').fetchall()
    before = rows()
    assert len(before) >= 2
    monkeypatch.setattr(backup, 'save', lambda *_, **__: None)
    prepare_db()                                                          # no copy could be made: nothing's touched, and it's one a day as before
    with app.app_context():
        assert rows() == before and stubs._one_a_day()
    diary(channel, entry(OLD), entry(NEW))
    assert len(seen(channel)) == 1 and client(channel['Ana']).get(f"/api/users/{channel['Ana']}/history").status_code == 200
    diary(channel, entry(OLD))
    monkeypatch.undo()
    stubs._one_a_day.over, before = False, rows()
    prepare_db()
    prepare_db()
    assert rows() == before
    con = sqlite3.connect(path)
    assert {r[1] for r in con.execute('PRAGMA index_list(stub)')} >= {i.name for i in Stub.__table__.indexes}
    assert not con.execute("SELECT name FROM sqlite_master WHERE name LIKE 'stub_%new' OR sql LIKE '%stub_new%'").fetchall()
    con.close()
    diary(channel, entry(OLD), entry(NEW))
    assert seen(channel) == BOTH


def test_stopped_in_the_middle_its_the_old_one(channel, monkeypatch):
    import migrations
    import sqlalchemy.schema
    from app import app, db
    diary(channel, entry(OLD))
    with app.app_context():
        path = db.engine.url.database
        db.session.remove()
        db.engine.dispose()
    old_shape(path)
    before = sqlite3.connect(path).execute('SELECT * FROM stub').fetchall()

    def full(*_):
        raise OSError('No space left on device')
    monkeypatch.setattr(sqlalchemy.schema, 'CreateIndex', full)
    with app.app_context():
        migrations._two_films_of_one_title()                              # said in the log; the site starts all the same
    assert sqlite3.connect(path).execute('SELECT * FROM stub').fetchall() == before
    monkeypatch.undo()
    with app.app_context():
        migrations._two_films_of_one_title()
    assert len(sqlite3.connect(path).execute('SELECT twin FROM stub').fetchall()) == len(before)
