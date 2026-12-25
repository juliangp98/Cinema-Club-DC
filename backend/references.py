"""Everything that points at a club or a film, so deleting one (or folding a
duplicate film into another) leaves nothing behind.

What points where is read from the database's own foreign keys, like accounts.py
does for a member's things: a table added later is covered the day it's added.
Anything left behind is worse than untidy: SQLite gives a deleted club's id to
the next one made, which would start with the old one's kernels.
"""
import json


def pointing_at(table):
    """[(table, column)] for every column with a foreign key to `table`."""
    from app import db
    return [(t, col) for t in db.metadata.sorted_tables for col in t.columns
            if any(fk.column.table.name == table for fk in col.foreign_keys)]


# ─── Films ────────────────────────────────────────────────────────────────────

def merge_film(keep, dup):
    """Fold film `dup` into `keep`: its screenings, watchlists, announcements,
    alerts and everything else move over. Where both have the same thing (one
    person's watchlist), the kept film's stays."""
    import bingo
    import tmdb_terms
    from app import db
    db.session.flush()
    bingo.keep([keep.id, dup.id])                            # its screenings are about to have `keep`'s genres, year, length and director
    tmdb_terms.renumber(dup.tmdb_was, keep.tmdb_id)
    for table, col in pointing_at('movie'):
        db.session.execute(table.update().prefix_with('OR IGNORE').where(col == dup.id).values({col.name: keep.id}))
        db.session.execute(table.delete().where(col == dup.id))              # what couldn't move: `keep` has its own
        for row in list(db.session.identity_map.values()):
            if row.__table__ is table and row.__dict__.get(col.name) == dup.id:
                db.session.expire(row)
    db.session.expire(dup, [r.key for r in db.inspect(type(dup)).relationships])       # nothing of its own anymore
    db.session.delete(dup)
    db.session.flush()


def merge_same_films():
    """Films that turned out to be the same TMDB film become one (a venue's own
    title is only recognized later, so two can exist for a while). Runs after
    each scrape and when the server starts. Returns how many went."""
    from app import db, Movie
    twice = [t for (t,) in db.session.query(Movie.tmdb_id).filter(Movie.tmdb_id.isnot(None))
             .group_by(Movie.tmdb_id).having(db.func.count(Movie.id) > 1)]
    gone = 0
    for tmdb_id in twice:
        same = Movie.query.filter_by(tmdb_id=tmdb_id).all()
        keep = plainest(same)
        for dup in same:
            if dup is not keep:
                keep_billing(keep, dup)
                fill_gaps(keep, dup)
                merge_film(keep, dup)
                gone += 1
        db.session.commit()
    return gone


def keep_billing(keep, dup):
    """What a venue called `dup` stays on its screenings ("EPIC SUNDAY", "35mm")."""
    from app import Showtime
    from scrapers.base import event_label, extract_format_label
    for s in Showtime.query.filter_by(movie_id=dup.id):
        s.event_label = s.event_label or event_label(dup.title, keep.title)
        s.format_label = s.format_label or extract_format_label(dup.title)


def plainest(films):
    """The one to keep: the shortest title, the plain film name rather than a
    program billing like "EPIC SUNDAY: BATMAN BEGINS"."""
    return min(films, key=lambda mv: (len(mv.title), mv.id))


FILLS = ('director', 'release_year', 'runtime_minutes', 'starring', 'description', 'trailer_link', 'poster_url', 'genres',
         'imdb_id', 'backdrop_url', 'tagline', 'vote_average', 'content_rating', 'cast_json', 'crew_json', 'awards',
         'ratings_json', 'trailer_key')


def fill_gaps(keep, dup):
    """`keep` takes any details it's missing from `dup`, TMDB's as TMDB's. If it isn't known whose they are (one was saved
    before we kept that), it stays so until TMDB answers about the film."""
    import tmdb_terms
    missing = {col for col in FILLS if getattr(keep, col) in (None, '') and getattr(dup, col) not in (None, '')}
    theirs = tmdb_terms.known(keep) | (tmdb_terms.known(dup) & missing)
    unsure = lambda m: bool(m.tmdb_id) and m.tmdb_fields is None
    if unsure(keep) or (unsure(dup) and 'description' in missing):
        keep.tmdb_fields = None
    else:
        tmdb_terms.note(keep, theirs)
    for col in missing:
        setattr(keep, col, getattr(dup, col))


# ─── Clubs ────────────────────────────────────────────────────────────────────

# Not the club's to delete: they lose the club and stay. A server goes back to
# having no club, a member's saved search covers their city again, and used-up
# invites still count toward the day's limit.
# (user: someone's Letterboxd can belong to one club — see delete_club. Never the person. The puzzles they've played are theirs in any club.)
OUTLIVE = {'discord_server', 'saved_search', 'login_token', 'user', 'puzzle_play'}


def delete_club(group):
    """A club and everything in it. Members keep their accounts, check-ins,
    watchlists and other clubs. The caller commits."""
    from datetime import datetime
    from app import app, db, BotSetting, PuzzlePlay, LoginToken, Stub, User
    import letterboxd
    import media
    gid = group.id
    for user in User.query.filter_by(letterboxd_club_id=gid).all():         # its admin connected it, for this club
        letterboxd.unlink(user)
    Stub.query.filter_by(tap_club_id=gid).update({'tap_club_id': None})     # a film they watched is still theirs
    db.session.flush()
    games = {key: _ids(table, gid) for key, table in (('challenge_id', 'challenge'), ('tournament_id', 'tournament'), ('poll_id', 'poll'),
                                                     ('post_id', 'game_post'))}
    LoginToken.query.filter_by(group_id=gid).update({'used_at': datetime.utcnow()})
    PuzzlePlay.query.filter_by(group_id=gid).update({'earned': 0})            # the results stay theirs; the kernels were the club's
    for table, col in pointing_at('group'):
        if table.name in OUTLIVE:
            db.session.execute(table.update().where(col == gid).values({col.name: None}))
        else:
            _delete(table, col.in_([gid]))
    _forget_alerts(gid, group.slug, games)
    for kept in ('join_email', 'stubs_read', 'stubs_older_typed', 'stubs_older_photos', 'stubs_tries_typed', 'stubs_tries_photos',
                 'stubs_heard', 'stubs_tries_missed'):
        BotSetting.query.filter(BotSetting.key.like(f'{kept}:{gid}:%')).delete(synchronize_session=False)
    BotSetting.query.filter_by(key=f'news:{gid}').delete(synchronize_session=False)
    media.delete(app.instance_path, group.photo_url)
    db.session.expire_all()
    db.session.delete(group)


def _ids(name, gid):
    from app import db
    t = db.metadata.tables[name]
    return {i for (i,) in db.session.execute(db.select(t.c.id).where(t.c.group_id == gid))}


def _delete(table, where):
    """Delete rows, and first the rows that belong to them."""
    from app import db
    key = list(table.primary_key)[0]
    ids = [i for (i,) in db.session.execute(db.select(key).where(where))]
    if not ids:
        return
    for child, col in pointing_at(table.name):
        if child is not table:
            _delete(child, col.in_(ids))
    db.session.execute(table.delete().where(key.in_(ids)))


def _forget_alerts(gid, slug, games):
    """Bell notes about the club's games and cards: there's nothing left to open."""
    from app import db, Notification
    for n in Notification.query.filter(Notification.payload_json.isnot(None)):
        p = json.loads(n.payload_json)
        if not isinstance(p, dict):
            continue
        if p.get('group_id') == gid or (p.get('group') == slug and n.movie_id is None) or \
                any(p.get(key) in ids for key, ids in games.items()):
            db.session.delete(n)
