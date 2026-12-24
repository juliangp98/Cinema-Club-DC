"""A club's month, or year, on one card: how many films, how many of them together, who saw the most,
whose keys are new, the oldest, the longest and the low point, over a map of where everyone went.

The site's Club page shows any month's (/api/groups/<id>/recap). On the 1st the bot posts the
month that's just ended, and on January 1st the year with it, where the club has that on (Group.recap_post,
Club settings → Discord; on from the start only in the site's own club). It goes out with the
club's other posts (club_news.py), 9 AM to 2 AM, and not at all for a month with next to nothing in it.
"""
from datetime import datetime, timedelta

import club_stats
import places

LEAST = 3                                # films it takes for a card to be worth posting
KEEPS, JANUARY_KEEPS = 3, 7              # days into the month it can still go up (January's has the year with it)
OLD_ENOUGH = 10                          # years: a newer one is no "oldest"
LONG_ENOUGH = 120                        # minutes
SHOWN = 3                                # names in a tie; more and nobody's named


def bounds(period):
    """(start, end) of '2026-12' or '2026'; ValueError if it's neither."""
    if len(period) == 4:
        return datetime(int(period), 1, 1), datetime(int(period) + 1, 1, 1)
    start = datetime.strptime(period, '%Y-%m')
    return start, (start + timedelta(days=32)).replace(day=1)


def of(group, period, people=None, seen=None):
    """{period, title, year, club, films, together, since, people: [{user, films}] (most first), lines: [[what, who or
    which]], map: {city, size, theatres, people}}: `films` are different films, `together` the ones two or
    more saw at the same screening, a person's `films` every viewing. `since`: the month a year's films start
    in, if that isn't January (most clubs start counting later). Its map is as big as the visits in that time, with whoever held each
    key at the end of it (map.people). `people`: only these are named. A film from someone's diary counts,
    but it's only named if the club knows about it (stubs.posted_in). `seen`: what everyone's watched since
    January 1 (club_stats.watched), if it's at hand."""
    import club_news
    import stubs
    import theatre_map
    from app import Showtime, User, _brief_user, member_ids
    start, end = bounds(period)
    until, members = min(end, places.club_now(group) - club_news.IT_IS_OVER), member_ids(group.id)
    if seen is None:                                                                         # (the keys start with the year)
        seen = club_stats.watched(group, members, datetime(start.year, 1, 1), until)
    ours_then = lambda s: start <= s.start_time < until if isinstance(s, Showtime) else start.date() <= stubs.day_of(s) < end.date()
    mine = {uid: [s for s in ss if ours_then(s)] for uid, ss in seen.items()}
    logged = [s for ss in mine.values() for s in ss if not isinstance(s, Showtime)]
    ours, known = stubs.ours(logged), {s.id for s in stubs.posted_in(logged, [group.id])}
    timed = _diary_minutes([s for s in logged if s.id not in ours])
    films, pairs, count = {}, set(), {uid: len(ss) for uid, ss in mine.items() if ss}
    at_once = club_stats._together(mine)
    for s in sorted((s for ss in mine.values() for s in ss), key=lambda s: s.start_time):
        key, film = _film(s, ours, timed)
        film['known'] = isinstance(s, Showtime) or s.id in known or films.get(key, {}).get('known', False)
        films[key] = film
        if isinstance(s, Showtime) and len(at_once.get(s.id, ())) > 1:
            pairs.add(key)

    named = [f for f in films.values() if f['known']]
    may = members if people is None else members & set(people)
    out, all_year = club_stats.out_of(mine), club_stats.out_of(seen)
    so_far = club_news.held(group, start.year) if until < end else club_news.held_at(group, end)        # (a tie as the map had it then)
    before = club_stats.keys(club_stats.visits(all_year, until=start), club_news.held_at(group, start))
    held = club_stats.keys(club_stats.visits(all_year, until=end), so_far)
    users = {u.id: u for u in User.query.filter(User.id.in_((set(count) | set(held.values())) & may))}
    shape, theatres = theatre_map.with_visits(places.club_city(group), club_stats.visits(out), held, (), may, on=False)
    return {'period': period, 'title': period if len(period) == 4 else start.strftime('%B'), 'year': start.year, 'club': group.name,
            'films': len(films), 'together': len(pairs), 'since': _since(mine) if len(period) == 4 else None,
            'people': [{'user': _brief_user(users[uid]), 'films': n} for uid, n in sorted(count.items(), key=lambda c: (-c[1], c[0])) if uid in users],
            'lines': [line for line in (_most(count, users), _keys(before, held, len(period) == 4, users), _oldest(named, start.year),
                                        _longest(named), _low_point(group, members, out)) if line],
            'map': {'city': places.club_city(group), 'size': shape['size'] if shape else None, 'theatres': theatres,
                    'people': {t['key']: _brief_user(users[t['key']]) for t in theatres if t['key']}}}


def _since(seen):
    first = min((ss[0].start_time for ss in seen.values() if ss), default=None)
    return first.strftime('%B') if first and first.month > 1 else None


def _diary_minutes(logged):
    """{(title key, year): how long it is} for films we don't list, from the diaries they were in (TMDB's; a 120
    without its id is what a venue put when it didn't know)."""
    import stubs
    from app import LetterboxdEntry
    films = {(s.title_key, s.year) for s in logged}
    entries = LetterboxdEntry.query.filter(LetterboxdEntry.user_id.in_({s.user_id for s in logged}), LetterboxdEntry.runtime > 0) if logged else ()
    return {key: e.runtime for e in entries if (key := (stubs.title_key(e.title), e.year)) in films and (e.runtime != 120 or e.tmdb_id)}


def _film(s, ours, timed):
    """(which film it is, {title, year, minutes}) for a screening or a stub. `timed`: _diary_minutes."""
    m = s.movie if not hasattr(s, 'title_key') else ours.get(s.id)
    if m:
        made = (m.release_year or '')[:4]
        return m.id, {'title': m.title, 'year': int(made) if made.isdigit() else None, 'minutes': m.minutes}
    key = s.title_key, s.year
    return key, {'title': s.title, 'year': s.year, 'minutes': timed.get(key)}


def _most(count, users):
    most = max(count.values(), default=0)
    first = [uid for uid, n in count.items() if n == most]
    if most < 2 or len(first) > SHOWN or any(uid not in users for uid in first):
        return None
    return ['Most films', f"{_and(sorted(users[uid].name for uid in first))}, {most}"]


def _keys(before, after, whole_year, users):
    """Whose keys are new this month (`before`, `after`: {theatre: who} as it starts and ends); over a
    year, who ended it with the most of them."""
    from app import Theatre
    if whole_year:
        held = {uid: list(after.values()).count(uid) for uid in after.values()}
        most = max(held.values(), default=0)
        first = [uid for uid, n in held.items() if n == most]
        return ['Most keys', f"{_and(sorted(users[uid].name for uid in first))}, {most}"] if first and len(first) <= SHOWN and all(uid in users for uid in first) else None
    names = {t.id: places.map_name(t) for t in Theatre.query.filter(Theatre.id.in_(after))} if after else {}
    new = sorted((names[tid], users[uid].name) for tid, uid in after.items() if before.get(tid) != uid and uid in users and tid in names)
    said = [f'{theatre} by {who}' for theatre, who in new]
    return ['Keys taken', ', '.join(said[:2]) + (f' and {len(said) - 2} more' if len(said) > 2 else '')] if said else None


def _oldest(films, year):
    old = min((f for f in films if f['year']), key=lambda f: f['year'], default=None)
    return ['Oldest', f"{old['title']}, {old['year']}"] if old and old['year'] <= year - OLD_ENOUGH else None


def _longest(films):
    long = max((f for f in films if f['minutes']), key=lambda f: f['minutes'], default=None)
    return ['Longest', f"{long['title']}, {long['minutes'] // 60}h {long['minutes'] % 60:02d}m"] if long and long['minutes'] >= LONG_ENOUGH else None


def _low_point(group, members, out):
    """What went wrong at a screening, by its notes (notes.py), the one most people said."""
    import notes
    from app import Showtime
    if not group.notes_enabled:
        return None
    shows = {s.id: s for ss in out.values() for s in ss if isinstance(s, Showtime)}
    said = [(n, sid, tag) for sid, tally in notes.counts(group.id, shows, members).items() for tag, n in tally.items() if tag in notes.HEADS_UP]
    if not said:
        return None
    _, sid, tag = max(said, key=lambda s: (s[0], shows[s[1]].start_time, s[2]))
    return ['Low point', f"{notes.TAGS[tag][1]}, {shows[sid].movie.title}"]


def _and(names):
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


# ─── In Discord ───────────────────────────────────────────────────────────────

def _last_day(ref):
    first = bounds(ref)[1].date()
    return first + timedelta(days=(JANUARY_KEEPS if first.month == 1 else KEEPS) - 1)


def late(ref, now):
    """Too late for a month's card to go up?"""
    return places.post_day(now) > _last_day(ref)


def _last_month(day):
    return (day.replace(day=1) - timedelta(days=1)).strftime('%Y-%m')


def start(group):
    """The club has just switched it on. After the 1st, last month's card has had its day: next month's is the first."""
    import game_posts
    day = places.post_day(places.club_now(group))
    if day.day > 1:
        game_posts.put(group, 'recap', _last_month(day), None, 'expired')


def due(group, now):
    """The 1st's post, once. In January it waits for messages from before the bot counted them, if
    it's still reading those: the year's card is only right with them. The caller commits."""
    import game_posts
    import stubs
    from app import GamePost
    day = places.post_day(now)
    ref = _last_month(day)
    if not places.posting(now) or late(ref, now) or GamePost.query.filter_by(group_id=group.id, kind='recap', ref=ref).first():
        return
    if ref.endswith('-12') and day < _last_day(ref) and stubs.reading_older(group):
        return
    if cards(group, ref):
        game_posts.put(group, 'recap', ref, None, 'approved')


def cards(group, ref):
    """The cards in one post: the month's, and the year's with December's. [] if there's next to nothing on them."""
    from app import User, member_ids
    from club_news import may_name
    may = [u.id for u in User.query.filter(User.id.in_(member_ids(group.id))) if may_name(u, group)]
    out = [of(group, p, may) for p in ([ref, ref[:4]] if ref.endswith('-12') else [ref])]
    return [c for c in out if c['films'] >= LEAST]
