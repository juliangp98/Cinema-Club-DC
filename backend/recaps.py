"""A club's month, or year, on one card: how many films, how many of them together, who saw the most,
whose keys are new, the oldest, the longest and the low point, over a map of where everyone went.

The site's Club page shows any month's (/api/groups/<id>/recap). On the 1st the bot posts the
month that's just ended, and on January 1st the year with it, where the club has that on (Group.recap_post,
Club settings → Discord; on from the start only in the site's own club). It goes out with the
club's other posts (club_news.py), 9 AM to 2 AM, and not at all for a month with next to nothing in it.
"""
from collections import Counter
from datetime import datetime, timedelta

import club_stats
import places
import tidbits
from tidbits import bounds

LEAST = 3                                # films it takes for a card to be worth posting
KEEPS, JANUARY_KEEPS = 3, 7              # days into the month it can still go up (January's has the year with it)
SHOWN = 3                                # names in a tie; more and nobody's named


def of(group, period, people=None, card=True):
    """{period, title, year, club, films, together, since, people: [{user, films}] (most first), lines: [[what, who or
    which]], map: {city, size, theatres, people}}: `films` are different films, `together` the ones two or
    more saw at the same screening, a person's `films` every viewing. `since`: the month a year's films start
    in, if that isn't January (most clubs start counting later). Its map is as big as the visits in that time, with whoever held each
    key at the end of it (map.people). `people`: only these are named. A film from someone's diary counts,
    but it's only named if the club knows about it (tidbits.Look). `card`: a month's lines are the best of them (tidbits.card, year_card);
    without it they're the same few every time, for a page."""
    import club_news
    import theatre_map
    from app import db, User, _brief_user
    facts, (start, end) = tidbits.facts(group), bounds(period)
    views, until, members = facts.between(start, end), min(end, facts.until), facts.members
    count, there = Counter(v.who for v in views), Counter(v.show for v in views if v.show)
    may = members if people is None else members & set(people)
    all_year = club_stats.out_of(club_stats.watched(group, members, datetime(start.year, 1, 1), until))      # (the keys start with the year)
    so_far = club_news.held(group, start.year) if until < end else club_news.held_at(group, end)        # (a tie as the map had it then)
    before = club_stats.keys(club_stats.visits(all_year, until=start), club_news.held_at(group, start))
    held = club_stats.keys(club_stats.visits(all_year, until=end), so_far)
    users = {u.id: u for u in User.query.filter(User.id.in_((set(count) | set(held.values())) & may))}
    heard = lambda uid, show: club_news._heard(group, db.session.get(User, uid), show)
    shape, theatres = theatre_map.with_visits(places.club_city(group), club_stats.visits(all_year, start, end), held, (), may, on=False)
    return {'period': period, 'title': period if len(period) == 4 else start.strftime('%B'), 'year': start.year, 'club': group.name,
            'films': len({v.film.key for v in views}), 'together': len({v.film.key for v in views if there[v.show] > 1}),
            'since': views[0].at.strftime('%B') if len(period) == 4 and views and views[0].at.month > 1 else None,
            'people': [{'user': _brief_user(users[uid]), 'films': n} for uid, n in sorted(count.items(), key=lambda c: (-c[1], c[0])) if uid in users],
            'lines': [line for line in (_most(count, users), _keys(before, held, len(period) == 4, users)) if line]
            + ((tidbits.card if len(period) == 7 else tidbits.year_card)(group, period, may if people is not None else None, heard) if card else tidbits.lines(group, period, ('oldest', 'longest', 'low_point'))),
            'map': {'city': places.club_city(group), 'size': shape['size'] if shape else None, 'theatres': theatres,
                    'people': {t['key']: _brief_user(users[t['key']]) for t in theatres if t['key']}}}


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
