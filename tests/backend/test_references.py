"""Deleting a club and folding a duplicate film into another leave nothing
behind (backend/references.py). Both are checked against the database's own
foreign keys, so a table added later is covered without touching this file."""
import json
from datetime import date, datetime, timedelta

import pytest

from helpers import client, setup_db

NOW = datetime(2026, 12, 1, 12)


def value_for(col, ids, tag=''):
    """Something that fits `col`: the row it points at, or a value of its type."""
    from sqlalchemy import Boolean, Date, DateTime, Float, Integer
    for fk in col.foreign_keys:
        return ids[fk.column.table.name]
    kind = col.type
    return (True if isinstance(kind, Boolean) else NOW if isinstance(kind, DateTime) else NOW.date() + timedelta(days=len(tag)) if isinstance(kind, Date)      # (a day of its own: some things are once a day)
            else 1 if isinstance(kind, (Integer, Float)) else f'{col.name[:6]}-{tag}'[:kind.length or 40])


def fill(ids, only=None, tag=''):
    """One row in every table (or `only`), pointing at `ids`; adds each new row's key to a copy of `ids`."""
    from app import db
    ids = dict(ids)
    for table in db.metadata.sorted_tables:
        if table.name in ids or (only and table.name not in only):
            continue
        key = list(table.primary_key)[0]
        row = {c.name: value_for(c, ids, tag) for c in table.columns
               if not c.primary_key and (c.foreign_keys or not c.nullable) and all(fk.column.table.name in ids for fk in c.foreign_keys)}
        if key.type.python_type is str:
            row[key.name] = f'{table.name}{tag}'
        ids[table.name] = db.session.execute(table.insert().values(**row)).inserted_primary_key[0]
    return ids


def broken_links():
    from app import db
    return [tuple(r) for r in db.session.execute(db.text('PRAGMA foreign_key_check'))]


def counts():
    from app import db
    return {t.name: db.session.execute(db.select(db.func.count()).select_from(t)).scalar() for t in db.metadata.sorted_tables}


@pytest.fixture
def two_clubs():
    """Doomed and Staying: a row for each in every table a club can own."""
    from app import app, db, Group, GroupMembership, Movie, Showtime, Theatre, User
    from references import pointing_at
    setup_db()
    with app.app_context():
        ana = User(name='Ana', email='ana@ref.test', is_active=True)
        doomed, staying = Group(name='Doomed', slug='doomed'), Group(name='Staying', slug='staying')
        movie = Movie(title='KEPT FILM')
        db.session.add_all([ana, doomed, staying, movie])
        db.session.flush()
        show = Showtime(movie_id=movie.id, theatre_id=Theatre.query.first().id, start_time=NOW)
        db.session.add(show)
        db.session.flush()
        base = {'user': ana.id, 'movie': movie.id, 'showtime': show.id, 'theatre': show.theatre_id}
        owned = {t.name for t, _ in pointing_at('group')} - {'group_membership', 'user'}             # (someone's Letterboxd can be one club's: never the person)
        while True:                                                       # and what belongs to those
            more = {t.name for name in owned for t, _ in pointing_at(name)} - owned
            if not more:
                break
            owned |= more
        rows = {g.slug: fill({**base, 'group': g.id}, owned, g.slug) for g in (doomed, staying)}
        db.session.add_all([GroupMembership(user_id=ana.id, group_id=g.id, role='admin', status='active') for g in (doomed, staying)])
        db.session.add_all([User(name=g.name, is_active=True, letterboxd_username=g.slug, letterboxd_club_id=g.id) for g in (doomed, staying)])
        db.session.commit()
        return {'ana': ana.id, 'doomed': doomed.id, 'staying': staying.id, 'owned': owned, 'rows': rows}


def test_a_deleted_club_leaves_nothing(two_clubs):
    from app import app, db, Notification
    from references import OUTLIVE, pointing_at
    with app.app_context():
        for g in ('doomed', 'staying'):
            ids = two_clubs['rows'][g]
            for p in ({'group_id': two_clubs[g]}, {'group': g}, {'challenge_id': ids['challenge']}, {'tournament_id': ids['tournament']},
                      {'poll_id': ids['poll']}, {'post_id': ids['game_post']}):
                db.session.add(Notification(user_id=two_clubs['ana'], kind='x', payload_json=json.dumps(p)))
        db.session.commit()
        before, broken = counts(), broken_links()
    assert client(two_clubs['ana']).delete('/api/groups/doomed').status_code == 200
    with app.app_context():
        after = counts()
        assert broken_links() == broken
        for table, col in pointing_at('group'):
            assert not db.session.execute(db.select(db.func.count()).where(col == two_clubs['doomed'])).scalar(), table.name
            left = db.session.execute(db.select(db.func.count()).where(col == two_clubs['staying'])).scalar()
            assert left, f'{table.name}: the other club lost its own'
        for name in two_clubs['owned']:
            assert before[name] - after[name] == (0 if name in OUTLIVE or name in ('saved_search_hit', 'answer_ask') else 1), name
        assert {n for n in before if before[n] != after[n]} - two_clubs['owned'] == {'group', 'group_membership', 'notification'}
        assert Notification.query.count() == 6                       # the other club's


def test_the_next_club_starts_from_nothing(two_clubs):
    """SQLite gives a deleted club's id to the next one."""
    from app import app, db, DiscordServer, Group
    ana = client(two_clubs['ana'])
    ana.delete('/api/groups/doomed'), ana.delete('/api/groups/staying')
    made = ana.post('/api/groups', json={'name': 'Fresh'}).json
    assert made['id'] == two_clubs['doomed']
    assert ana.get(f"/api/groups/{made['id']}/leaderboard").json['rows'][0]['kernels'] == 0
    with app.app_context():
        assert not DiscordServer.query.filter_by(group_id=made['id']).count()


def test_the_home_club_stays_and_a_backup_comes_first(two_clubs, monkeypatch, tmp_path):
    import app as A
    import routes.clubs as clubs
    ana = client(two_clubs['ana'])
    monkeypatch.setattr(A, 'HOME_GROUP_ID', two_clubs['staying'])
    assert ana.delete('/api/groups/staying').status_code == 400
    assert {g['slug']: g['is_home'] for g in ana.get('/api/groups').json} == {'staying': True, 'doomed': False}
    monkeypatch.setenv('BACKUP_DIR', str(tmp_path / 'none' / 'file'))
    (tmp_path / 'none').write_text('not a folder')
    assert ana.delete('/api/groups/doomed').status_code == 503                 # no copy, no delete
    monkeypatch.setenv('BACKUP_DIR', str(tmp_path / 'ok'))
    assert ana.delete('/api/groups/doomed').status_code == 200
    ids = [ana.post('/api/groups', json={'name': f'Spare {n}'}).json['slug'] for n in range(clubs.CLUB_DELETES_PER_DAY)]
    monkeypatch.setenv('BACKUP_DIR', '')
    assert [ana.delete(f'/api/groups/{s}').status_code for s in ids][-1] == 429             # each keeps a copy of the site: not endlessly
    assert len(list((tmp_path / 'ok').glob('*before-delete*.db.gz'))) == 1
    with A.app.app_context():
        assert {g.slug for g in A.Group.query.filter(A.Group.slug.in_(('doomed', 'staying')))} == {'staying'}


# ─── Films ───────────────────────────────────────────────────────────────────

@pytest.fixture
def twins():
    """BATMAN BEGINS twice (one from TMDB 272, one as a venue bills it), with a row for each in every table a film is in."""
    from app import app, db, Movie, User
    from references import pointing_at
    setup_db()
    with app.app_context():
        ana, bo = (User(name=n, email=f'{n}@twin.test', is_active=True) for n in ('ana', 'bo'))
        plain, billed = Movie(title='BATMAN BEGINS', tmdb_id=272), Movie(title='EPIC SUNDAY: BATMAN BEGINS', tmdb_id=272, director='Nolan')
        db.session.add_all([ana, bo, plain, billed])
        db.session.commit()
        return {'ana': ana.id, 'bo': bo.id, 'plain': plain.id, 'billed': billed.id, 'tables': {t.name for t, _ in pointing_at('movie')}}


def test_a_duplicate_film_brings_everything_along(twins):
    from app import app, db, Group, Movie, Showtime, Theatre
    from references import merge_same_films, pointing_at
    with app.app_context():
        base = {'user': twins['bo'], 'theatre': Theatre.query.first().id, 'group': Group.query.first().id, 'movie': twins['billed']}
        fill(base, twins['tables'] | {'saved_search'}, 'twin')
        show = db.session.execute(db.select(db.metadata.tables['showtime'])).mappings().all()[-1]
        db.session.commit()
        before, broken = counts(), broken_links()
        had = {t.name: db.session.execute(db.select(db.func.count()).where(c == twins['billed'])).scalar() for t, c in pointing_at('movie')}
        assert all(had.values())
        assert merge_same_films() == 1 and merge_same_films() == 0
        assert broken_links() == broken
        after = counts()
        assert {n for n in before if before[n] != after[n]} == {'movie'}
        for t, c in pointing_at('movie'):
            assert db.session.execute(db.select(db.func.count()).where(c == twins['plain'])).scalar() == had[t.name], t.name
        kept = db.session.get(Movie, twins['plain'])
        assert kept.title == 'BATMAN BEGINS' and kept.director == 'Nolan'          # with what only the other knew
        moved = db.session.get(Showtime, show['id'])
        assert moved.movie_id == kept.id and 'EPIC SUNDAY' in moved.event_label.upper()   # still billed as the venue had it


def test_where_both_films_had_one_the_kept_films_stays(twins):
    from app import app, db, Watchlist
    from references import merge_same_films
    with app.app_context():
        db.session.add_all([Watchlist(user_id=twins['ana'], movie_id=twins[k]) for k in ('plain', 'billed')]
                           + [Watchlist(user_id=twins['bo'], movie_id=twins['billed'])])
        db.session.commit()
        merge_same_films()
        assert sorted((w.user_id, w.movie_id) for w in Watchlist.query.all()) == sorted((twins[u], twins['plain']) for u in ('ana', 'bo'))


def test_the_catalog_cleanup_moves_everything_too(twins):
    from app import app, db, Announcement, Movie, Theatre
    from scrapers.sync import consolidate_catalog
    with app.app_context():
        db.session.add(Announcement(theatre_id=Theatre.query.first().id, movie_id=twins['billed'], expected_on=date(2026, 12, 20)))
        db.session.commit()
    assert consolidate_catalog()['merged'] >= 1
    with app.app_context():
        assert Announcement.query.one().movie_id == twins['plain'] and not db.session.get(Movie, twins['billed'])


def test_opening_a_film_twice_at_once_adds_it_once(monkeypatch):
    """The other request saves the film while this one is still asking TMDB."""
    import app as A
    import enrich
    setup_db()

    def details(tmdb_id):
        with A.app.app_context():
            A.db.session.add(A.Movie(title='SOLARIS', tmdb_id=tmdb_id))
            A.db.session.commit()
        return {'tmdb_title': 'Solaris', 'tmdb_id': tmdb_id}
    monkeypatch.setattr(enrich, 'enrich_by_tmdb_id', details)
    with A.app.app_context():
        got = A.movie_for_tmdb(593).id
        assert [m.id for m in A.Movie.query.filter_by(tmdb_id=593)] == [got]
