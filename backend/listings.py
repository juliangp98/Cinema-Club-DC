"""The schedule for Discord: one set of filters for every lookup, and a
day-by-day summary for What's on. A week here can hold 2,000 showings and a
Discord post about 6,000 characters, so the summary counts everything and picks
what each day shows: what members are going to or want, then the films with
the fewest showings."""
from datetime import datetime

import places

ROWS_PER_DAY = 14


def matching(group, *, start=None, end=None, search=None, movie_id=None, theatre=None, tickets=None, planned=False):
    """The showtime query for a request's filters. `theatre`: a slug, or part of a
    theatre's name; `planned`: only screenings the club's members said Going or Maybe to."""
    from app import Movie, RSVP, Showtime, Theatre, _group_showtime_query, db
    q = _group_showtime_query(group)
    if start:
        q = q.filter(Showtime.start_time >= datetime.fromisoformat(start))
    if end:
        q = q.filter(Showtime.start_time <= datetime.fromisoformat(end))
    if search:
        q = q.filter(Movie.title.ilike(f'%{search}%'))
    if movie_id:
        q = q.filter(Showtime.movie_id == movie_id)
    if theatre:
        by_name = f'%{theatre}%'
        exact = Theatre.query.filter(Theatre.slug == theatre.lower()).first()
        q = q.filter(Theatre.id == exact.id if exact else
                     db.or_(Theatre.slug.ilike(by_name), Theatre.name.ilike(by_name), Theatre.short_name.ilike(by_name)))
    if tickets == 'available':
        q = q.filter(Showtime.is_sold_out.isnot(True))
    elif tickets == 'soldout':
        q = q.filter(Showtime.is_sold_out.is_(True))
    if planned and not getattr(group, 'id', None):
        q = q.filter(db.false())                 # no club, nobody's plans (a plan with no club is private)
    elif planned:
        q = q.filter(Showtime.id.in_(db.session.query(RSVP.showtime_id).filter(
            RSVP.group_id == group.id, RSVP.status.in_(('going', 'maybe')))))
    return q


def titles(q, limit=25):
    """The films in a showtime query, soonest first: [title]."""
    from app import Movie, Showtime, db
    first = db.func.min(Showtime.start_time)
    return [t for t, _ in q.with_entities(Movie.title, first).group_by(Movie.title).order_by(first, Movie.title).limit(limit)]


def by_day(q, group, rows=ROWS_PER_DAY, public=False):
    """{total, films, days: [{date, showings, films, rows}]}. A row is one film
    that day: {title, movie_id, showings, places: [{name, times: [{at, format,
    sold_out, off_sale}]}], going, going_more}, the ones worth showing first.
    `public`: for a card in a channel, which names whoever said so there themselves (sharing.may_name_plan)."""
    from app import Movie, RSVP, Showtime, Theatre, Watchlist, db, member_ids, split_present
    from sharing import may_name_plan
    gid = getattr(group, 'id', None)
    found = q.order_by(Showtime.start_time, Showtime.id).with_entities(
        Showtime.id, Showtime.start_time, Showtime.format_label, Showtime.is_sold_out, Showtime.off_sale_at,
        Movie.id, Movie.title, Theatre.name, Theatre.short_name).all()
    going, wanted = {}, {}
    if gid and found:
        for r in RSVP.query.filter(RSVP.group_id == gid, RSVP.status == 'going').order_by(RSVP.created_at, RSVP.id):
            going.setdefault(r.showtime_id, []).append(r.user)
        for mid, n in (db.session.query(Watchlist.movie_id, db.func.count(Watchlist.id))
                       .filter(Watchlist.user_id.in_(member_ids(gid))).group_by(Watchlist.movie_id)):
            wanted[mid] = n
    may = may_name_plan(gid, set(going)) if public and going else None
    days, films, times_shown = {}, set(), {}
    for sid, at, fmt, sold, off, mid, title, name, short in found:
        films.add(mid)
        times_shown[mid] = times_shown.get(mid, 0) + 1
        row = days.setdefault(at.date().isoformat(), {}).setdefault(
            mid, {'title': title, 'movie_id': mid, 'showings': 0, 'places': {}, 'people': [], 'named': set()})
        row['showings'] += 1
        row['places'].setdefault(short or name, []).append(
            {'at': at.isoformat(), 'format': fmt or '', 'sold_out': bool(sold), 'off_sale': bool(off)})
        row['people'] += [u for u in going.get(sid, []) if u not in row['people']]
        row['named'] |= {u.id for u in going.get(sid, []) if may(u, sid)} if public else set()
    out = []
    for date, by_film in sorted(days.items()):
        ranked = sorted(by_film.values(), key=lambda r: (-len(r['people']), -wanted.get(r['movie_id'], 0),
                                                         times_shown[r['movie_id']], r['title']))
        shown = []
        for r in ranked[:rows]:
            here, more = split_present(r['people'], gid) if r['people'] else ([], 0)
            if public and here:
                here, more = [u for u in here if u.id in r['named']], more + sum(u.id not in r['named'] for u in here)
            shown.append({'title': r['title'], 'movie_id': r['movie_id'], 'showings': r['showings'],
                          'places': [{'name': n, 'times': t} for n, t in r['places'].items()],
                          'going': [u.name for u in here], 'going_more': more})
        out.append({'date': date, 'showings': sum(r['showings'] for r in by_film.values()), 'films': len(by_film), 'rows': shown})
    return {'total': len(found), 'films': len(films), 'days': out}
