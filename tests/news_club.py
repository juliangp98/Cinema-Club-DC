"""A club whose Discord server has everyone but Vi in it, on a day nothing else is on, for the
tests about what the bot posts by itself (site and bot): `c` and `clock`, the fixtures."""
from datetime import datetime, timedelta

import pytest

from helpers import all_linked_present, setup_db

NOON = datetime(2031, 6, 18, 12, 5)          # a day the base data has nothing on


@pytest.fixture
def clock(monkeypatch):
    import places
    at = [NOON]
    monkeypatch.setattr(places, 'now_in', lambda city=None: at[0])

    def to(*, day=0, hour=12, minute=5):
        at[0] = NOON.replace(hour=hour, minute=minute) + timedelta(days=day)
    return to


@pytest.fixture
def c(clock):
    """Club 1: Ana (its admin), Bo and Cy, all in its Discord server; Vi, who isn't. Everything the bot says by itself is on."""
    from app import app, db, Group, GroupMembership, Theatre, User
    setup_db()
    with app.app_context():
        from scrapers import THEATRE_REGISTRY
        for cfg in THEATRE_REGISTRY:                       # where each one is (the server fills that in as it starts)
            Theatre.query.filter_by(slug=cfg.slug).update({'latitude': cfg.lat, 'longitude': cfg.lon})
        us = {n: User(name=n, email=f'{n.lower()}@news.test', is_active=True, discord_user_id=d) for n, d in (('Ana', '71'), ('Bo', '72'), ('Cy', '73'), ('Vi', None))}
        db.session.add_all(us.values())
        db.session.flush()
        for n, u in us.items():
            db.session.add(GroupMembership(user_id=u.id, group_id=1, status='active', role='admin' if n == 'Ana' else 'member'))
        g = db.session.get(Group, 1)
        assert g.tonight_post and g.milestones_post and g.stats_post and g.recap_post          # on from the start in the site's own club
        db.session.commit()
        ids = {**{n: u.id for n, u in us.items()}, 'slug': g.slug}
    all_linked_present()
    return ids


def show(title, day=0, hour=19, minute=15, theatre='afi', year='1948', **fields):
    from app import app, db, Movie, Showtime, Theatre
    with app.app_context():
        m = Movie.query.filter_by(title=title).first() or Movie(title=title, release_year=year)
        db.session.add(m)
        db.session.flush()
        s = Showtime(movie_id=m.id, theatre_id=Theatre.query.filter_by(slug=theatre).first().id,
                     start_time=NOON.replace(hour=hour, minute=minute) + timedelta(days=day), **fields)
        db.session.add(s)
        db.session.commit()
        return s.id


def says(c, who, sid, status='going'):
    from app import app, db, RSVP
    with app.app_context():
        RSVP.query.filter_by(user_id=c[who], showtime_id=sid).delete()
        db.session.add(RSVP(user_id=c[who], showtime_id=sid, group_id=1, status=status))
        db.session.commit()


def wants(c, who, title, share=True, **fields):
    from app import app, db, Movie, Watchlist
    with app.app_context():
        db.session.add(Watchlist(user_id=c[who], movie_id=Movie.query.filter_by(title=title).first().id, share_discord=share, **fields))
        db.session.commit()


def shares(c, who, kind, value):
    from app import app, db, User, set_share_pref
    with app.app_context():
        set_share_pref(db.session.get(User, c[who]), kind, value)
        db.session.commit()


def change(what, sid, value):
    from app import app, db, Showtime
    with app.app_context():
        setattr(db.session.get(Showtime, sid), what, value)
        db.session.commit()


def saw(c, who, n=1, day=-1, theatre=None, title=None):
    """`n` more films this person has seen: at home, or at a theatre."""
    from app import app, db, Attendance, Stub
    if theatre:
        sids = [show(f'{title or who} {i} {day}', day=day, hour=12 + i, theatre=theatre, year='2031') for i in range(n)]
    with app.app_context():
        have = Stub.query.count()
        for i in range(n):
            if theatre:
                db.session.add(Attendance(user_id=c[who], showtime_id=sids[i], status='went', source='site'))
            else:
                t = f'home {have + i}'
                db.session.add(Stub(user_id=c[who], title=t, title_key=t, seen_on=(NOON + timedelta(days=day)).date(), place='home', source='letterboxd'))
        db.session.commit()


def heard(c, who, *sids):
    """The channel had them going to these."""
    from app import app, db, DiscordPost, SharedRsvp
    from places import server_now
    with app.app_context():
        db.session.add_all(DiscordPost(group_id=1, kind='rsvp', user_id=c[who], status='posted', post_at=server_now(),
                                       rsvps=[SharedRsvp(user_id=c[who], showtime_id=sid)]) for sid in sids)
        db.session.commit()


def seen(c, title, *who, day=-1, hour=19, theatre='afi', label=None, year='2031', **movie):
    """They saw it, and the channel's heard that they did. The film's `genres`, `runtime_minutes`, `poster_url`…"""
    from app import app, db, Attendance, Showtime
    sid = show(title, day=day, hour=hour, theatre=theatre, year=year, format_label=label)
    with app.app_context():
        for k, v in movie.items():
            setattr(db.session.get(Showtime, sid).movie, k, v)
        db.session.add_all(Attendance(user_id=c[n], showtime_id=sid, status='went', source='site') for n in who)
        db.session.commit()
    for n in who:
        heard(c, n, sid)
    return sid
