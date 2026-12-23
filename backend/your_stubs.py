"""Your stubs, the page: what someone's films add up to, who was there with them, and the two
things they do there themselves: say where the ones we can't place were, and add one by hand.
The films themselves are stubs.py's."""
from collections import Counter

import club_stats
import letterboxd
import places
import stubs
from refused import Refused

ASKED = 12                       # films "Where did you see these?" shows at a time
ADDED_AN_HOUR = 40


def counts(user, own, groups):
    """This year so far, as the leaderboard counts it (without a club: all of theirs): {year,
    films, theatre, home, month (this month's), top: the theatre they've been to most}. One nobody has
    placed is a film, and neither at a theatre nor at home."""
    from app import Showtime, attended_showtime_ids, db
    now = places.person_now(user)
    year, month = club_stats.since_of('year', now), club_stats.since_of('month', now)
    shows, films = {}, {}
    for gid in [None] if own or not groups else groups:
        ids = attended_showtime_ids(user.id, {gid} if gid else None)
        q = Showtime.query.options(db.joinedload(Showtime.theatre)).filter(Showtime.id.in_(ids), Showtime.start_time >= year, Showtime.start_time < now)
        shows.update({s.id: s for s in q})
        films.update({s.id: s for s in stubs.seen([user.id], gid, year, now, at={(user.id, sid) for sid in ids})})
    out = [*shows.values(), *(s for s in films.values() if s.place == 'theatre')]
    there = Counter(s.theatre for s in sorted(out, key=lambda s: s.start_time, reverse=True) if s.theatre)      # (a tie: the latest)
    top, visits = there.most_common(1)[0] if there else (None, 0)
    return {'year': year.year, 'films': len(shows) + len(films), 'theatre': len(out), 'home': sum(s.place == 'home' for s in films.values()),
            'month': sum(1 for s in (*shows.values(), *films.values()) if s.start_time >= month),
            'top': {'name': top.short_name or top.name, 'slug': top.slug, 'visits': visits} if visits > 1 else None}


def company(user, showtime_ids, groups):
    """{screening id: [{id, name}]}: who else from these clubs was there, as each club has it."""
    from app import User, attended_by, member_ids
    there = {}
    for gid in groups or () if showtime_ids else ():
        for uid, ids in attended_by(member_ids(gid) - {user.id}, {gid}).items():
            for sid in ids & set(showtime_ids):
                there.setdefault(sid, set()).add(uid)
    people = {u.id: {'id': u.id, 'name': u.name} for u in User.query.filter(User.id.in_(set().union(*there.values())))} if there else {}
    return {sid: sorted((people[uid] for uid in uids), key=lambda p: p['name'].casefold()) for sid, uids in there.items()}


def _unplaced(user):
    from app import attended_showtime_ids
    at = {(user.id, sid) for sid in attended_showtime_ids(user.id)}
    return [s for s in stubs.seen([user.id], at=at) if s.place is None and not s.told][::-1]


def unplaced(user):
    """"Where did you see these?": their films that were on at one of their theatres that day,
    newest first, each with the theatres that had it (its likeliest time there). They count
    either way; `ids` is all of them, for "the rest were at home"."""
    import check_ins
    from app import _screening_item
    rows = _unplaced(user)
    some = rows[:ASKED]
    films, on = stubs.ours(some), letterboxd.playing(user, [s.film for s in some])
    missed = {a.showtime_id for a in check_ins.answers([user.id]) if a.status == 'missed'} if some else ()
    return {'ids': [s.id for s in rows],
            'films': [{**stubs.item(s, films), 'options': [_screening_item(x) for x in letterboxd.usual([x for x in shows if x.id not in missed]).values()]}
                      for s, shows in zip(some, on)]}


def at_home(user, ids):
    """These, of the ones we couldn't place, were at home. Returns how many. Commits."""
    done = 0
    for s in _unplaced(user):
        if s.id in ids:
            try:
                stubs.fix(user, s, {'where': 'home'})
                done += 1
            except Refused:                              # an admin took it off
                pass
    return done


def _film(tmdb_id):
    """The film they picked from TMDB's: ours if we list it. Raises Refused."""
    import enrich
    from app import Movie
    ours = Movie.query.filter_by(tmdb_id=tmdb_id).first()
    d = None if ours else enrich.tmdb_details(tmdb_id)
    if not ours and not (d and d.get('tmdb_title')):
        raise Refused("We couldn't look that film up. Try again in a moment.", 503)
    year = str((ours.release_year if ours else d['release_year']) or '')[:4]
    return {'title': ours.title if ours else d['tmdb_title'], 'year': int(year) if year.isdigit() else None, 'tmdb_id': tmdb_id}, d and d.get('poster_url')


def playing(user, film, day):
    """The form for adding one: our screenings of it that day."""
    return {'options': stubs.options(user, None, letterboxd.playing(user, [{**film, 'watched_on': day}])[0]), 'formats': list(stubs.FORMATS)}


def add(user, data, group=None):
    """A film they add themselves: {tmdb_id, seen_on, and where, as stubs.fix takes it}. It's
    listed for `group` too, the club they're looking from. {stub_id, had: it was there
    already}. Commits."""
    from app import _as_int, save_twice_ok, too_many
    tmdb_id = _as_int(data.get('tmdb_id'))
    if not tmdb_id:
        raise Refused('Pick the film first.')
    day = stubs.read_day(data.get('seen_on'), places.person_now(user).date())
    if data.get('where') not in stubs.WHERE and not _as_int(data.get('where')):
        raise Refused('At home, or at a theatre?')
    if too_many('add a stub', user.id, ADDED_AN_HOUR):
        raise Refused("That's a lot of films at once. Try again in a while.", 429)
    film, poster = _film(tmdb_id)
    done = {}

    def write():
        s = stubs.put(user, film, day, 'site')
        done.update(stub_id=s.id, had=bool(s.place and not s.undone_at))
        s.poster_url = s.poster_url or poster
        s.tap_club_id = s.tap_club_id or (group.id if group else None)
        stubs.fix(user, s, {**data, 'seen_on': day.isoformat()})
    save_twice_ok(write)
    return done
