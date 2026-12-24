"""The map of theatres: where each one goes on it, what plays there, what's still on tonight and,
for a club, who goes there and who holds its key. The site's Theatres page and Club page draw it,
and so does the bot (map_pictures.py), all from this, so a theatre is in the same spot everywhere.

Sizes and places are in the units of the city's outlines (map_shapes.py), about two to a pixel.
Bubbles are pushed apart where theatres are neighbours, and each name goes on whichever side of its
bubble is free, so nothing is covered.
"""
import math
from datetime import datetime, timedelta

import club_stats
import map_shapes
import places

# What plays: (key, what it's called). A film is the first of these it fits.
KINDS = (('documentary', 'Documentary'), ('repertory', 'Repertory'), ('big', 'Big releases'), ('independent', 'New independent'))
OLD = 5                          # years: repertory, as in Browse
EVERYWHERE = 3                   # a new film that's played at this many of a city's theatres is a big release
LOOK_BACK, LOOK_AHEAD = timedelta(days=90), timedelta(days=60)      # "what plays" is about these

BARE = 16                        # a bubble with nothing in it
GAP = 10
MOST = 92                        # …and the biggest one gets
EDGE = 26
LETTER, LINE = 15.5, 34          # a name's size: per letter, and high
MARGIN = 0.12                    # around the theatres, for a city nobody has drawn
JUST_TAKEN = timedelta(days=14)


def kind_of(movie, theatres, year):
    """What sort of film it is. `theatres`: how many of the city's have ever had it."""
    made = (movie.release_year or '')[:4]
    if 'documentary' in (movie.genres or '').lower():
        return 'documentary'
    if not made.isdigit():
        return None
    return 'repertory' if int(made) <= year - OLD else 'big' if theatres >= EVERYWHERE else 'independent'


def on_at(city):
    """[{slug, name, label, color, films, mix: [{kind, share}], tonight}] for a city's theatres: what
    plays there (by film, not by showing) and how many showings are left tonight."""
    from app import Movie, Showtime, db
    import discover
    now, theatres = places.now_in(city), places.theatres_in(city)
    ids = [t.id for t in theatres]
    ever, about = {}, {}
    listed = db.session.query(Showtime.movie_id, Showtime.theatre_id).filter(Showtime.theatre_id.in_(ids), Showtime.is_cancelled.isnot(True))
    for mid, tid in listed.distinct():
        ever.setdefault(mid, set()).add(tid)
    for mid, tid in listed.filter(Showtime.start_time.between(now - LOOK_BACK, now + LOOK_AHEAD)).distinct():
        about.setdefault(tid, set()).add(mid)
    films = {m.id: m for m in Movie.query.filter(Movie.id.in_(set().union(*about.values())))} if about else {}
    left = dict(db.session.query(Showtime.theatre_id, db.func.count(Showtime.id))
                .filter(Showtime.theatre_id.in_(ids), Showtime.is_cancelled.isnot(True),
                        Showtime.start_time > now, Showtime.start_time <= discover.window('tonight', now)[1])
                .group_by(Showtime.theatre_id).all())
    out = []
    for t in theatres:
        kinds = [k for k in (kind_of(films[mid], len(ever[mid]), now.year) for mid in about.get(t.id, ()) if mid in films) if k]
        out.append({'slug': t.slug, 'name': t.name, 'label': places.map_name(t), 'color': t.color,
                    'lat': t.latitude, 'lon': t.longitude, 'films': len(about.get(t.id, ())),
                    'mix': _shares(kinds), 'tonight': left.get(t.id, 0)})
    return out


def _shares(kinds):
    """[{kind, share}], most first, in whole percents that add up to 100."""
    count = {key: kinds.count(key) for key, _ in KINDS if key in kinds}
    share = {k: 100 * n // len(kinds) for k, n in count.items()}
    for k in sorted(count, key=lambda k: -(100 * count[k] % len(kinds)))[:100 - sum(share.values())] if count else ():
        share[k] += 1
    return [{'kind': k, 'share': share[k]} for k in sorted(count, key=lambda k: -count[k]) if share[k]]


# ─── Where everything goes ────────────────────────────────────────────────────

def _size(n, least, by):
    return round(min(MOST, least + by * math.sqrt(n))) if n else BARE


def frame(city, theatres):
    """The city's outlines, or an empty map around its theatres (None: none of them has a place)."""
    drawn = map_shapes.of(city)
    if drawn:
        return drawn
    at = [(t['lon'], t['lat']) for t in theatres if t['lat'] is not None and t['lon'] is not None]
    if not at:
        return None
    (west, east), (south, north) = ((min(v), max(v)) for v in zip(*at))
    wide, high = max(east - west, .05) * MARGIN + .02, max(north - south, .05) * MARGIN + .02
    box = [west - wide, south - high, east + wide, north + high]
    return {'box': box, 'size': map_shapes.size_of(box)}


def lay_out(shape, theatres):
    """Give each theatre its place: x, y, r (its size in each view) and `side`, where its name goes. One
    that's off the map gets `off` instead (which way), and sits at that edge. Those without a place are left out."""
    w, h = shape['size']
    placed = []
    for t in theatres:
        if t['lat'] is None or t['lon'] is None:
            continue
        x, y = map_shapes.place(shape, t['lon'], t['lat'])
        t['r'] = {'who': _size(t.get('visits', 0), 24, 11), 'plays': _size(t['films'], 24, 4.6), 'tonight': _size(t['tonight'], 24, 9)}
        t['off'] = 'left' if x < 0 else 'right' if x > w else 'up' if y < 0 else 'down' if y > h else None
        t['x'], t['y'] = min(max(x, EDGE), w - EDGE), min(max(y, EDGE), h - EDGE)
        placed.append(t)
    on = [t for t in placed if not t['off']]
    _push_apart(on, w, h)
    name_sides(on, w, h)
    for t in placed:
        t['x'], t['y'] = round(t['x']), round(t['y'])
    return placed


def _push_apart(on, w, h):
    big = {t['slug']: max(t['r'].values()) for t in on}
    for _ in range(80):
        moved = False
        for i, a in enumerate(on):
            for b in on[i + 1:]:
                dx, dy = b['x'] - a['x'], b['y'] - a['y']
                far, need = math.hypot(dx, dy) or .01, big[a['slug']] + big[b['slug']] + GAP
                if far < need - .5:
                    push = (need - far) / 2
                    ux, uy = (dx / far, dy / far) if far > .01 else (1, 0)
                    a['x'], a['y'], b['x'], b['y'] = a['x'] - ux * push, a['y'] - uy * push, b['x'] + ux * push, b['y'] + uy * push
                    moved = True
        for t in on:
            r = big[t['slug']] + GAP
            t['x'], t['y'] = min(max(t['x'], r), w - r), min(max(t['y'], r), h - r)
        if not moved:
            return


def name_sides(on, w, h, line=LINE, named=None, wide=lambda label: len(label) * LETTER):
    """Each name to the right of its bubble or the left (or under or over it), wherever it covers least. How much is
    covered, all told. `line`, `wide`: how big the names are (map_pictures.py has bigger ones). `named`: only these have one."""
    bubbles = [(t, max(t['r'].values())) for t in on]
    names, covered = [], 0
    for t, r in sorted((b for b in bubbles if named is None or b[0] in named), key=lambda b: -b[1]):
        long = wide(t['label'])
        spots = {'right': (t['x'] + r + 8, t['y'] - line / 2), 'left': (t['x'] - r - 8 - long, t['y'] - line / 2),
                 'under': (t['x'] - long / 2, t['y'] + r + 4), 'over': (t['x'] - long / 2, t['y'] - r - 4 - line)}

        def covers(side):
            x, y = spots[side]
            box = (x, y, x + long, y + line)
            outside = max(0, -x) + max(0, x + long - w) + max(0, -y) + max(0, y + line - h)
            return (outside * line + sum(_overlap(box, (o['x'] - q, o['y'] - q, o['x'] + q, o['y'] + q)) for o, q in bubbles if o is not t)
                    + sum(_overlap(box, n) for n in names))
        t['side'] = min(spots, key=covers)                  # (a tie: the first)
        covered += covers(t['side'])
        x, y = spots[t['side']]
        names.append((x, y, x + long, y + line))
    return covered


def _overlap(a, b):
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


# ─── The map ──────────────────────────────────────────────────────────────────

def theatres_on(city):
    """on_at(city), kept a few minutes: it's the same for everyone."""
    from app import public_cached
    from flask import has_request_context
    return public_cached(('map', city), lambda: on_at(city)) if has_request_context() else on_at(city)


def of_city(city):
    """A visitor's map: what plays, and tonight."""
    theatres = [dict(t) for t in theatres_on(city)]
    shape = frame(city, theatres)
    return {'city': city, 'size': shape['size'] if shape else None, 'theatres': lay_out(shape, theatres) if shape else []}


def of_club(group, city=None, year=None, seen=None, people=None):
    """A club's map: of_city's, for the theatres it follows or has been to (`city`: which, if they're in more
    than its own), with who's gone to each in `year` (this one; early in January, last one, until
    someone has been out): {…, year, years, people: {id: user}, taken,
    theatres: [{…, visits, going: [[id, visits]], key: id | None}], takes: the visits a key takes}. `seen`: what everyone watched this year
    (club_stats.watched), if it's at hand. `people`: only these are named (the rest are counted)."""
    import club_news
    from app import User, _brief_user, member_ids
    now, members, follows = places.club_now(group), member_ids(group.id), places.club_slugs(group)
    if not city or not places.theatre_slugs(city) & follows:
        city = places.club_city(group)
    this, first = now.year, _first_year(members)
    out = {}
    if year in (None, this):
        out = club_stats.out_of(seen if seen is not None else club_stats.watched(group, members, club_stats.since_of('year', now), now))
        if year is None and first < this and not any(out.values()):
            year = this - 1
    year = min(max(year or this, first), this)
    if year == this:
        at = now - club_news.IT_IS_OVER
        by, held = club_stats.visits(out, until=at), club_news.held(group, year)
    else:
        at = datetime(year + 1, 1, 1)
        held = club_news.held_at(group, at)
        by = club_stats.visits(club_stats.out_of(club_stats.watched(group, members, datetime(year, 1, 1), at)))
    keys = club_stats.keys(by, held)

    may = members if people is None else members & set(people)
    shape, rows = with_visits(city, by, keys, follows, may)
    named = {uid for t in rows for uid, _ in t['going']}
    taken = _just_taken(out, by, keys, at) if year == this else None
    if taken:
        named |= {uid for uid in (taken['by'], taken['from']) if uid}
    return {'city': city, 'size': shape['size'] if shape else None, 'year': year, 'years': list(range(this, first - 1, -1)),
            'theatres': rows, 'takes': club_stats.KEY_MIN,
            'people': {u.id: _brief_user(u) for u in User.query.filter(User.id.in_(named & may))} if named else {},
            'taken': taken if taken and taken['by'] in may else None}


def with_visits(city, by, keys, follows, may, on=True):
    """(the city's outlines, its theatres in their places), with who went to each (`by`, club_stats.visits)
    and who holds its key; the ones in `follows`, or that somebody went to. Names only people in `may`.
    `on`: with what's on there too."""
    ids, rows = _ids(), []
    there = {ids[tid]: who for tid, who in by.items() if tid in ids}
    holds = {ids[tid]: uid for tid, uid in keys.items() if tid in ids}
    for t in theatres_on(city):
        who, key = there.get(t['slug'], {}), holds.get(t['slug'])
        if t['slug'] in follows or who:
            order = sorted(who, key=lambda uid: (uid != key, -who[uid][0], who[uid][1], uid))
            rows.append({**t, **({} if on else {'films': 0, 'mix': [], 'tonight': 0}), 'visits': sum(n for n, _ in who.values()), 'going': [[uid, who[uid][0]] for uid in order if uid in may],
                         'key': key if key in may else None})
    shape = frame(city, rows)
    return shape, lay_out(shape, rows) if shape else []


def _ids():
    from app import Theatre, db
    return dict(db.session.query(Theatre.id, Theatre.slug).all())


def _first_year(members):
    """The first year any of them went to a theatre in."""
    from app import Attendance, RSVP, Showtime, Stub, db
    firsts = [db.session.query(db.func.min(Showtime.start_time)).join(row, row.showtime_id == Showtime.id).filter(row.user_id.in_(members)).scalar()
              for row in (Attendance, RSVP)] + [db.session.query(db.func.min(Stub.seen_on)).filter(
                  Stub.user_id.in_(members), Stub.undone_at.is_(None), Stub.theatre_id.isnot(None)).scalar()]
    return min([at.year for at in firsts if at] + [places.now_in().year])


def _just_taken(out, by, keys, at):
    """The last key to change hands these two weeks: {theatre (its slug), by, from (None: nobody had it)}, or None."""
    ids = _ids()
    before = club_stats.keys(club_stats.visits(out, until=at - JUST_TAKEN))
    new = [(by[tid][uid][1][0], tid) for tid, uid in keys.items() if tid in ids and before.get(tid) != uid and by[tid][uid][1][0] >= at - JUST_TAKEN]
    if not new:
        return None
    _, tid = max(new)
    return {'theatre': ids[tid], 'by': keys[tid], 'from': before.get(tid)}
