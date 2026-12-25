"""The Monday digest on the site: a club with it on (Club settings → What the bot posts)
gets the week's picks published Monday at 10 AM — a card in the Feed and an
item in members' bells — the same morning the bot posts it in the club's
Discord server. Each club's digest is published once a week and kept
(ClubDigest), so the Feed card says the same thing all week; the only part
made per person is "your watchlist", from the viewer's own list.

The picks come from discover.weekly (the Discover page's rules), and what's said of them, in what
order, from digest_sections; the bot's
version (/api/internal/digest) adds who's going and names watchers, which
depend on who's in the club's server.
"""
import json
from datetime import datetime, timedelta

PUBLISH_HOUR = 10          # Monday, the club's clock — when the bot posts it too
YOURS_MAX = 5              # "your watchlist" lines on a card


def _local_now(group=None):
    """The club's clock — its city's (tests set it)."""
    import places
    return places.club_now(group)


def showtime_brief(s):
    return {'showtime_id': s.id, 'movie_id': s.movie_id, 'title': s.movie.title,
            'start_time': s.start_time.isoformat(),
            'theatre': s.theatre.short_name or s.theatre.name, 'format_label': s.format_label}


def new_on_calendar(days, group=None):
    """[{theatre, showtimes}] — new showtimes per theatre in the last `days`, most first
    (a club's: at its own theatres)."""
    import places
    from app import ScrapeEvent, _utcnow_naive
    counts, theirs = {}, places.club_slugs(group) if group is not None else None
    for e in (ScrapeEvent.query
              .filter(ScrapeEvent.event_type.in_(('new_drop', 'new_showtimes')),
                      ScrapeEvent.created_at > _utcnow_naive() - timedelta(days=days))):
        if theirs is not None and (e.theatre.slug if e.theatre else None) not in theirs:
            continue
        p = json.loads(e.payload_json or '{}')
        name = (e.theatre.short_name or e.theatre.name) if e.theatre else p.get('theatre_name', '')
        counts[name] = counts.get(name, 0) + (p.get('new_showtime_count') or 0)
    return [{'theatre': t, 'showtimes': n} for t, n in sorted(counts.items(), key=lambda kv: -kv[1]) if n]


def week_of(now):
    """The Monday a moment belongs to."""
    return (now - timedelta(days=now.weekday())).date()


def week(group, now, days=7):
    """(the films on, discover.weekly's picks, digest_sections.arrange's sections): the same ones all week, on the site and in Discord."""
    import digest_sections
    import discover
    from app import PLAN_MIN_WATCHERS
    films, picks, ctx = discover.weekly(group, now, days, PLAN_MIN_WATCHERS)
    return films, picks, digest_sections.arrange(group, now, picks, films, ctx, _before(group, now))


def _before(group, now):
    """What the digest before this week's was like, so this one isn't, with `ago`: {section: how many digests ago it was last in one}."""
    from app import ClubDigest
    import digest_sections
    before = [json.loads(d.payload_json or '{}') for d in ClubDigest.query.filter(ClubDigest.group_id == group.id, ClubDigest.week_of < week_of(now))
              .order_by(ClubDigest.week_of.desc()).limit(digest_sections.LONG_AGO)]
    ago = {}
    for n, d in enumerate(before, 1):
        for key in d.get('kinds') or ():
            ago.setdefault(key, n)
    return {**before[0], 'ago': ago} if before else None


def snapshot(group, now):
    """What a club's digest says this week (no names: those are the Feed's own cards)."""
    from app import Poll
    _, picks, said = week(group, now)
    return {
        'plans': [{**showtime_brief(s), 'wanted': f.wanted} for f, s, _ in picks['plans']],
        **said,
        'new_on_calendar': new_on_calendar(7, group),
        'polls': [{'id': p.id, 'title': p.title} for p in Poll.query.filter_by(group_id=group.id, status='open')],
    }


def picks_count(payload):
    return len(payload['plans']) + sum(len(s['rows']) for s in payload['sections'])


def publish(group, now):
    """Publish `group`'s digest for this week and tell its members (the bell;
    elsewhere only for those who asked). False if it was already out."""
    import notify
    from sqlalchemy.exc import IntegrityError
    from app import db, ClubDigest, GroupMembership, Notification, _utcnow_naive
    monday = week_of(now)
    payload = snapshot(group, now)
    db.session.add(ClubDigest(group_id=group.id, week_of=monday, published_at=_utcnow_naive(),
                              payload_json=json.dumps(payload)))
    try:
        db.session.flush()
    except IntegrityError:            # the bot's check and a scrape run got here together
        db.session.rollback()
        return False
    note = {'group_id': group.id, 'group': group.name, 'week_of': monday.isoformat(), 'picks': picks_count(payload)}
    for m in GroupMembership.query.filter_by(group_id=group.id, status='active'):
        u = m.user
        if u and u.is_active and notify.wants(u, 'digest'):
            notify._make(db, Notification, u, 'digest', None, None, note, ready=True,
                         channels=None if notify.wants(u, 'digest_out') else ())
    db.session.commit()
    return True


def publish_due(now=None):
    """Publish every club's digest that's due (Monday from 10 AM, once a
    week). Returns how many. Safe to call often: the bot's checks and every
    scrape run call it."""
    from flask import has_app_context
    from app import app, db, ClubDigest, Group
    if not has_app_context():
        with app.app_context():
            return publish_due(now)
    published = 0
    for g in Group.query.filter(Group.digest_enabled.is_(True)):
        at = now or _local_now(g)                 # each club on its own city's clock
        if at.weekday() != 0 or at.hour < PUBLISH_HOUR:
            continue
        if not db.session.query(ClubDigest.id).filter_by(group_id=g.id, week_of=week_of(at)).first():
            published += publish(g, at)
    return published


def last_line(group):
    """Which line the bot's last Monday digest here opened with, if any (its wording.py): the next has another."""
    from app import ClubDigest
    for d in ClubDigest.query.filter_by(group_id=group.id).order_by(ClubDigest.week_of.desc()).limit(8):
        payload = json.loads(d.payload_json or '{}')
        if 'said' in payload:
            return payload['said']
    return None


def went_up(group, now):
    """Whether the bot has put this week's in the channel (keep_line, once it has)."""
    from app import ClubDigest
    d = group and ClubDigest.query.filter_by(group_id=group.id, week_of=week_of(now)).first()
    return bool(d) and 'said' in json.loads(d.payload_json or '{}')


def keep_line(group_id, line):
    from app import ClubDigest, db
    d = ClubDigest.query.filter_by(group_id=group_id).order_by(ClubDigest.week_of.desc()).first()
    if d:
        d.payload_json = json.dumps({**json.loads(d.payload_json or '{}'), 'said': line})
        db.session.commit()


def _as_now(payload):
    """A digest as it was published, in the shape they have now: before 2027 there were always the same three sections."""
    if 'sections' not in payload:
        payload['sections'] = [{'key': k, 'title': title, 'rows': [{**x, 'note': note(x)} for x in payload.get(k) or []], 'more': 0, 'path': None} for k, title, note in (
            ('rare', 'Rare this week', lambda x: ' · '.join(x.get('reasons') or []) or None), ('last_chance', 'Last chance', lambda x: None),
            ('opening', 'Opening this week', lambda x: f"at {x['theatres']} theatres" if x.get('theatres', 1) > 1 else None)) if payload.get(k)]
    return {k: payload.get(k) or [] for k in ('plans', 'sections', 'polls', 'new_on_calendar')}


def card(group, viewer, digest):
    """A published digest as a Feed card, with the viewer's watchlist films
    still to play that week."""
    from app import Showtime, Watchlist, _group_showtime_query
    payload = _as_now(json.loads(digest.payload_json or '{}'))
    start = datetime.combine(digest.week_of, datetime.min.time())
    wanted = [w.movie_id for w in Watchlist.query.filter_by(user_id=viewer.id)]
    yours = {}
    if wanted:
        for s in (_group_showtime_query(group)
                  .filter(Showtime.movie_id.in_(wanted),
                          Showtime.start_time >= max(start, _local_now(group)),
                          Showtime.start_time < start + timedelta(days=7))
                  .order_by(Showtime.start_time)):
            if s.movie_id in yours:
                yours[s.movie_id]['count'] += 1
            else:
                yours[s.movie_id] = {**showtime_brief(s), 'count': 1}
    return {'type': 'digest', 'digest': {'week_of': digest.week_of.isoformat(), **payload,
                                         'yours': list(yours.values())[:YOURS_MAX],
                                         'yours_more': max(0, len(yours) - YOURS_MAX)}}
