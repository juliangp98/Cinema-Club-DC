"""A club's month, or year, on one card: how many films, how many of them together, who saw the most,
whose keys are new, the oldest, the longest and the low point, over a map of where everyone went. A year's has
lines of its own, and a second picture with one for everybody (years.py).

The site's Club page shows any month's (/api/groups/<id>/recap). On the 1st the bot posts the
month that's just ended, and on January 1st the year with it, where the club has that on (Group.recap_post,
Club settings → What the bot posts; on from the start only in the site's own club). It goes out with the
club's other posts (club_news.py), 9 AM to 2 AM, and not at all for a month with next to nothing in it.
"""
from collections import Counter
from datetime import datetime, timedelta

import club_stats
import places
import tidbits
import years
from once import once
from refused import Refused
from tidbits import bounds

LEAST = 3                                # films it takes for a card to be worth posting
KEEPS, JANUARY_KEEPS = 3, 7              # days into the month it can still go up (January's has the year with it)
SHOWN = 3                                # names in a tie; more and nobody's named
ON_THE_YEARS = 8                         # lines on a year's card, who saw the most and who has the most keys among them


def of(group, period, people=None, card=True):
    """{period, title, year, club, films, together, since, people: [{user, films}] (most first), lines: [[what, who or
    which]], map: {city, size, theatres, people}}: `films` are different films, `together` the ones two or
    more saw at the same screening, a person's `films` every viewing. `since`: the month a year's films start
    in, if that isn't January (most clubs start counting later). Its map is as big as the visits in that time, with whoever held each
    key at the end of it (map.people). `people`: only these are named. A film from someone's diary counts,
    but it's only named if the club knows about it (tidbits.Look). `card`: its lines are the best of them (tidbits.card, years.lines);
    without it they're the same few every time, for a page."""
    import club_news
    import theatre_map
    from app import User, _brief_user
    facts, (start, end) = tidbits.facts(group), bounds(period)
    views, until, members = facts.between(start, end), min(end, facts.until), facts.members
    count, (films, together) = Counter(v.who for v in views), how_many(views)
    may = members if people is None else members & set(people)
    all_year = club_stats.out_of(club_stats.watched(group, members, datetime(start.year, 1, 1), until))      # (the keys start with the year)
    so_far = club_news.held(group, start.year) if until < end else club_news.held_at(group, end)        # (a tie as the map had it then)
    before = club_stats.keys(club_stats.visits(all_year, until=start), club_news.held_at(group, start))
    held = club_stats.keys(club_stats.visits(all_year, until=end), so_far)
    users = {u.id: u for u in User.query.filter(User.id.in_((set(count) | set(held.values())) & may))}
    shape, theatres = theatre_map.with_visits(places.club_city(group), club_stats.visits(all_year, start, end), held, (), may, on=False)
    lines = [line for line in (_most(count, users), _keys(before, held, len(period) == 4, users)) if line]
    named, heard = (may, knows(group)) if people is not None else (None, None)
    if not card:
        lines += tidbits.lines(group, period, ('oldest', 'longest', 'low_point'))
    elif len(period) == 4:
        lines += years.lines(group, period, ON_THE_YEARS - len(lines), named, heard)
    else:
        lines += tidbits.card(group, period, named, heard)
    return {'period': period, 'title': period if len(period) == 4 else start.strftime('%B'), 'year': start.year, 'club': group.name,
            'films': films, 'together': together,
            'since': views[0].at.strftime('%B') if len(period) == 4 and views and views[0].at.month > 1 else None,
            'people': [{'user': _brief_user(users[uid]), 'films': n} for uid, n in sorted(count.items(), key=lambda c: (-c[1], c[0])) if uid in users],
            'lines': lines,
            'map': {'city': places.club_city(group), 'size': shape['size'] if shape else None, 'theatres': theatres,
                    'people': {t['key']: _brief_user(users[t['key']]) for t in theatres if t['key']}}}


def asked(group, text):
    """The month (2026-12) or year (2026) somebody asked for, written the one way; none given: this month. Raises Refused."""
    now = places.club_now(group)
    try:
        first, _ = bounds(text or now.strftime('%Y-%m'))
    except ValueError:
        raise Refused('period must be a month (2026-12) or a year (2026)')
    if first > now:
        raise Refused("That hasn't happened yet")
    return f'{first.year:04}' + ('' if len(text or '') == 4 else f'-{first.month:02}')


def how_many(views):
    """(different films, how many of them two or more saw at the same screening)"""
    there = Counter(v.show for v in views if v.show)
    return len({v.film.key for v in views}), len({v.film.key for v in views if there[v.show] > 1})


def told_of(group, uid):
    """{screening id: {film, at}}: all the club's channel has heard of where somebody's been (club_news.heard, once a request)."""
    import club_news
    facts = tidbits.facts(group)
    return once(('told of', group.id, uid), lambda: club_news.heard(group, facts.people[uid], [v.row for v in facts.views if v.show and v.who == uid]))


def was_at(group, uid):
    """Which of those it knows they were at, theatre and all: a Look's `said`, for somebody else to tell."""
    return {sid for sid, it in told_of(group, uid).items() if it['at']}


def knows(group):
    """club_news.knows, with everything about somebody read at once: a year has hundreds of screenings."""
    kept = {}

    def heard(uid, show):
        if uid not in kept:
            kept[uid] = told_of(group, uid)
        return {show.id: kept[uid][show.id]} if show.id in kept[uid] else {}
    return heard


def everyone(group, year, people=None):
    """A line for each of them (years.everyone). `people`: it's for the club's channel, so only these, and only what it has heard. Without,
    it's for the club's own page. Neither has anyone who turned off "Milestones, stats and the month's card" on it.
    (Keeping their name out of the channel is only about the channel.)"""
    from app import share_prefs
    if people is not None:
        return years.everyone(group, year, people, said=lambda uid: was_at(group, uid))
    return years.everyone(group, year, [uid for uid, u in tidbits.facts(group).people.items() if share_prefs(u, under=True)['milestones'] != 'never'])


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
    import club_news
    may = club_news.nameable(group)
    out = [_sure(group, p, may) for p in ([ref, ref[:4]] if ref.endswith('-12') else [ref])]
    return [c for c in out if c and c['films'] >= LEAST]


def _sure(group, period, may):
    """The card, whatever goes wrong with its lines (then it has the few that every page has), and None if there can't be one: a year's
    mustn't take December's with it, on the one day they go up."""
    for best in (True, False):
        try:
            return of(group, period, may, card=best)
        except Exception as e:
            print(f"recaps: {period}'s card{'' if best else ', even a plain one,'} (club {group.id}) failed: {e!r}")


def in_words(group, ref):
    """What the bot is handed for that post: {cards: [{period, title, films, together, lines}], everyone: {title, pages: [[[name, line], …], …]} with
    the year's}. The words are for people who can't see the pictures, and for where those can't go. None: there's nothing to post."""
    import club_news
    import map_pictures
    out = cards(group, ref)
    if not out:
        return None
    said = {'cards': [{k: c[k] for k in ('period', 'title', 'films', 'together', 'lines')} for c in out]}
    year = next((c for c in out if len(c['period']) == 4), None)
    if year:
        try:
            pages = map_pictures.pages(everyone(group, year['period'], club_news.nameable(group)))
            if pages:
                said['everyone'] = {'title': year['title'], 'period': year['period'], 'pages': [[[r['user']['name'], r['line']] for r in rows] for rows in pages]}
        except Exception as e:                       # the cards go up without it: this is one post a year, and there's no other day for it
            print(f"recaps: no line for everyone in {year['period']} (club {group.id}): {e!r}")
    return said
