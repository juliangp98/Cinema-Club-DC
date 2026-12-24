"""Showtimes as people see them: what a club plays, how rare a screening is, the card the bot and
digest share, and what a visitor without an account may see (counts, never names)."""
import re
from datetime import datetime, timedelta

import check_ins
import places
import taste
from app import _as_int, db, Message, Reaction, RSVP, Showtime, ShowtimeThread, Theatre, User, Watchlist
from sharing import discord_states, quiet_ids, split_present


def club_showings(user, showtimes, group_id=None, film=True):
    """These screenings as a member sees them in a club: who's going, reactions, how much
    was said, their own answer and what's in Discord. However many there are, it asks the
    database the same few times. `film=False`: without each one's film and theatre."""
    if not showtimes:
        return []
    genres, ids = taste.genres(user), [s.id for s in showtimes]
    Showtime.query.filter(Showtime.id.in_(ids)).options(             # (fills in these same showtimes)
        db.selectinload(Showtime.rsvps).joinedload(RSVP.user), db.selectinload(Showtime.reactions).joinedload(Reaction.user)).all()
    said = dict(db.session.query(Message.showtime_id, db.func.count(Message.id)).filter(
        Message.showtime_id.in_(ids), *([Message.group_id == group_id] if group_id else [])).group_by(Message.showtime_id).all())
    dicts = [s.to_dict(user_id=user.id, group_id=group_id, user_genres=genres, comments=said.get(s.id, 0), film=film) for s in showtimes]
    answers = {a.showtime_id: a.status for a in check_ins.answers([user.id], group_id)}
    threads = {t.showtime_id: t.url for t in ShowtimeThread.query.filter(
        ShowtimeThread.group_id == group_id, ShowtimeThread.showtime_id.in_(ids))} if group_id else {}
    shares = discord_states(user, ids, group_id)
    for d in dicts:
        d['user_attendance'] = answers.get(d['id'])
        d['discord_thread_url'] = threads.get(d['id'])
        d['discord'] = shares.get(d['id'])       # None outside the Discord server's group
    return dicts


PUBLIC_MIN_COUNT = 3


def _public_count(n):
    return n if n and n >= PUBLIC_MIN_COUNT else None


def interest_counts(movie_ids=(), showtime_ids=()):
    """Anonymous interest: ({movie_id: want}, {showtime_id: going}), counted
    across every account (all clubs and personal plans — not guests, so
    throwaway profiles can't inflate them), small numbers withheld."""
    want, going = {}, {}
    accounts = db.session.query(User.id).filter(User.is_guest.isnot(True))
    if movie_ids:
        want = {mid: _public_count(n) for mid, n in db.session.query(Watchlist.movie_id, db.func.count(db.distinct(Watchlist.user_id)))
                .filter(Watchlist.movie_id.in_(set(movie_ids)), Watchlist.user_id.in_(accounts)).group_by(Watchlist.movie_id)}
    if showtime_ids:
        going = {sid: _public_count(n) for sid, n in db.session.query(RSVP.showtime_id, db.func.count(db.distinct(RSVP.user_id)))
                 .filter(RSVP.showtime_id.in_(set(showtime_ids)), RSVP.status == 'going', RSVP.user_id.in_(accounts))
                 .group_by(RSVP.showtime_id)}
    return want, going


def public_reactions(showtime_ids, viewer=None):
    """{showtime_id: {emoji: {count, users: [], user_reacted}}}: anonymous
    totals across every account (from PUBLIC_MIN_COUNT up), plus the viewer's
    own personal reactions."""
    out = {sid: {} for sid in showtime_ids}
    if not showtime_ids:
        return out
    accounts = db.session.query(User.id).filter(User.is_guest.isnot(True))
    for sid, emoji, n in (db.session.query(Reaction.showtime_id, Reaction.emoji, db.func.count(db.distinct(Reaction.user_id)))
                          .filter(Reaction.showtime_id.in_(showtime_ids), Reaction.user_id.in_(accounts))
                          .group_by(Reaction.showtime_id, Reaction.emoji)):
        if _public_count(n):
            out[sid][emoji] = {'count': n, 'users': [], 'user_reacted': False}
    if viewer:
        for r in Reaction.query.filter(Reaction.user_id == viewer.id, Reaction.group_id.is_(None),
                                       Reaction.showtime_id.in_(showtime_ids)):
            out[r.showtime_id].setdefault(r.emoji, {'count': None, 'users': [], 'user_reacted': False})['user_reacted'] = True
    return out


def public_showtimes(showtimes, viewer=None, film=True):
    """Screenings for public mode. Same shape as club_showings (so the
    site renders either), with every member field empty."""
    ids = [s.id for s in showtimes]
    want, going = interest_counts({s.movie_id for s in showtimes}, ids)
    genres = set(taste.genres(viewer)) if viewer else set()
    # The viewer's own personal plans (R5b) — never anyone else's.
    mine = {r.showtime_id: r.status for r in RSVP.query.filter(
        RSVP.user_id == viewer.id, RSVP.group_id.is_(None), RSVP.showtime_id.in_(ids))} if viewer and ids else {}
    went = {a.showtime_id: a.status for a in check_ins.answers([viewer.id])} if viewer and ids else {}
    reactions = public_reactions(ids, viewer)
    out = []
    for s in showtimes:
        movie_genres = {g.strip().lower() for g in (s.movie.genres or '').split(',') if g.strip()}
        out.append({
            'id': s.id, **({'movie': s.movie.to_dict(), 'theatre': s.theatre.to_dict()} if film else {}),
            'start_time': s.start_time.isoformat(), 'starts_at': places.starts_at(s),
            'end_time': s.end_time.isoformat() if s.end_time else None,
            'purchase_link': s.purchase_link, 'is_sold_out': s.is_sold_out, 'off_sale': bool(s.off_sale_at),
            'format_label': s.format_label, 'event_label': s.event_label,
            'attendees': [], 'maybes': [], 'user_rsvp': mine.get(s.id), 'reactions': reactions.get(s.id, {}),
            'message_count': 0, 'user_attendance': went.get(s.id), 'discord_thread_url': None, 'discord': None,
            'recommended': bool(genres & movie_genres),          # the viewer's own genres only
            'interest': {'going': going.get(s.id), 'want': want.get(s.movie_id)},
            'public': True,
        })
    return out


def next_showings(movie_ids, cities=None):
    """{movie_id: its soonest upcoming screening} in one query — in these
    cities only, if given (a person's: places.user_cities)."""
    first = {}
    if movie_ids:
        q = places.upcoming(Showtime.query.filter(Showtime.movie_id.in_(list(movie_ids)),
                                                  Showtime.is_cancelled.isnot(True)))
        if cities:
            q = q.join(Theatre, Showtime.theatre_id == Theatre.id).filter(Theatre.city.in_(list(cities)))
        for s in q.order_by(Showtime.start_time):
            first.setdefault(s.movie_id, s)
    return first


def _group_showtime_query(group, city=None):
    """Showtimes at a club's theatres (none chosen: its city's), or a city's
    without a club (places.showtime_query)."""
    import places
    return places.showtime_query(group, city)


LAST_CHANCE_MARGIN = timedelta(days=3)   # the theatre's schedule must run this far past the last showing
SCHEDULE_GAP_DAYS = 2                    # a published schedule can skip this many days (closed days) in a row
EVENT_WORDS = [                          # special-event billing -> (pattern, how the digest says it)
    (r'q\s*&\s*a', 'Q&A'), (r'in[- ]person', 'in person'), (r'\bintro', 'intro'), (r'premiere', 'premiere'),
    (r'anniversary', 'anniversary'), (r'double[- ]feature', 'double feature'), (r'marathon', 'marathon'),
    (r'\bguest', 'guest'), (r'conversation with', 'conversation'),
]


def rarity(s, showings, venues, this_year):
    """(score, reasons) for one screening of a film shown `showings` times at
    `venues` theatres in the digest window. Rewards what makes a screening hard
    to catch again: few showings, film prints, age, one venue, special events —
    and marks down wide releases, so an anniversary re-release in 30
    multiplex slots doesn't count."""
    score, why = 0, []
    if showings == 1:
        score += 3; why.append('one night only')
    elif showings <= 3:
        score += 2; why.append(f'{showings} showings')
    elif showings <= 6:
        score += 1
    else:
        score -= 2
    fmt = (s.format_label or '').lower()
    if '70mm' in fmt:
        score += 4; why.append('70mm')
    elif '35mm' in fmt or '16mm' in fmt:
        score += 3; why.append('35mm' if '35mm' in fmt else '16mm')
    year = _as_int((s.movie.release_year or '')[:4])
    if year:
        age = this_year - year
        score += 3 if age >= 40 else 2 if age >= 20 else 1 if age >= 5 else 0
        if age >= 5:
            why.append(str(year))
    if venues == 1:
        score += 1
    billing = s.event_label or ''
    for pattern, label in EVENT_WORDS:
        if re.search(pattern, billing, re.I):
            score += 2; why.append(label)
            break
    return score, why


def is_last_chance(final_start, theatre_ids, horizon):
    """A film's last listed showing is really its last only if every theatre
    showing it has published its full schedule well past that date — otherwise
    the run may just extend beyond a theatre's one-week listing horizon."""
    return all(horizon.get(tid, final_start) >= final_start + LAST_CHANCE_MARGIN for tid in theatre_ids)


def schedule_horizons(group, now):
    """{theatre_id: the date through which it has published its full schedule}.
    Theatres list regular films only a week or so out but special events months
    ahead, so a theatre's latest showtime says nothing about whether a film's
    run continues. Instead: a full day has at least half the theatre's typical
    daily showtimes (the median of the coming week's days that have any), and
    the schedule runs from today through the last full day before more than
    SCHEDULE_GAP_DAYS days in a row that aren't — so a lone event later on, or
    an empty day lowering the typical count, never stretches it."""
    rows = (_group_showtime_query(group)
            .with_entities(Showtime.theatre_id, db.func.date(Showtime.start_time), db.func.count(Showtime.id))
            .filter(Showtime.start_time >= now, Showtime.start_time < now + timedelta(days=90))
            .group_by(Showtime.theatre_id, db.func.date(Showtime.start_time)).all())
    per_day = {}
    for tid, day, n in rows:
        per_day.setdefault(tid, {})[(datetime.fromisoformat(str(day)).date() - now.date()).days] = n
    horizons = {}
    for tid, days in per_day.items():
        week = sorted(n for d, n in days.items() if d < 7)
        threshold = max(1, week[len(week) // 2] / 2) if week else 1
        last, gap = 0, 0
        for d in range(max(days) + 1):
            if days.get(d, 0) >= threshold:
                last, gap = d, 0
            else:
                gap += 1
                if gap > SCHEDULE_GAP_DAYS:
                    break
        horizons[tid] = datetime.combine(now.date() + timedelta(days=last), datetime.max.time())
    return horizons


def screening_card(showtime, group_id, private=False):
    """A screening as that club's Discord shows it: going / maybe name only
    members in its server who haven't said Never to "Your plans"; going_more / maybe_more count everyone else.
    `private`: one member is looking, who can see the same on the site, so those are named too."""
    rsvps = (RSVP.query.filter(RSVP.showtime_id == showtime.id, RSVP.group_id == group_id,
                               RSVP.status.in_(('going', 'maybe'))).order_by(RSVP.created_at).all())
    card = {'showtime_id': showtime.id, 'title': showtime.movie.title,
            'start_time': showtime.start_time.isoformat(),
            'theatre': showtime.theatre.name, 'theatre_short': showtime.theatre.short_name or showtime.theatre.name,
            'theatre_color': showtime.theatre.color,
            'format_label': showtime.format_label, 'poster_url': showtime.movie.poster_url,
            'site_path': f'/calendar?showtime={showtime.id}'}
    for status in ('going', 'maybe'):
        shown, more = split_present([r.user for r in rsvps if r.status == status], group_id)
        quiet = set() if private else quiet_ids([u.id for u in shown])
        shown, more = [u for u in shown if u.id not in quiet], more + len(quiet)
        card[status] = [{'name': u.name, 'discord_user_id': u.discord_user_id} for u in shown]
        card[f'{status}_more'] = more
    return card
