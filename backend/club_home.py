"""The Club page's front: tonight, the map, the month so far, and the latest films anyone's seen. One
answer from one count of who saw what, so it's quick and the numbers agree."""
from datetime import timedelta

import club_stats
import film_ranks
import places
import recaps
import theatre_map
import tidbits

LATEST, LOOK_BACK = 10, timedelta(days=45)
TOP = 8                          # of the club's ranking


def of(group, viewer):
    """{tonight, map, month, wanted, latest, top}: `tonight` the plan to join (plan), `map` theatre_map.of_club,
    `month` recaps.of (its own map left out) with `tidbits` (tidbits.of_club), `wanted` club_stats.most_wanted, `latest` latest(),
    `top` the first of film_ranks.board."""
    from app import member_ids
    now, members = places.club_now(group), member_ids(group.id)
    new_year = club_stats.since_of('year', now)
    seen = club_stats.watched(group, members, min(new_year, now - LOOK_BACK), now)
    this_year = {uid: [s for s in ss if s.start_time >= new_year] for uid, ss in seen.items()}
    month = recaps.of(group, now.strftime('%Y-%m'), card=False)
    month.pop('map')
    month['tidbits'] = tidbits.of_club(group, month['period'])
    return {'tonight': plan(group, viewer, now), 'map': theatre_map.of_club(group, seen=this_year), 'month': month,
            'wanted': club_stats.most_wanted(group, members, now), 'latest': latest(group, seen, now),
            'top': film_ranks.board(group, most=TOP)}


def plan(group, viewer, now):
    """What members are going to tonight (the one most are), else the next thing this week, or None:
    {showtime_id, start_time, tonight, movie, theatre, format_label, going: [user], you: your answer}."""
    from app import RSVP, Showtime, _brief_user, db
    import discover
    rows = (db.session.query(RSVP, Showtime).join(Showtime, RSVP.showtime_id == Showtime.id)
            .filter(RSVP.group_id == group.id, RSVP.status == 'going', Showtime.is_cancelled.isnot(True),
                    Showtime.start_time >= now, Showtime.start_time <= now + timedelta(days=7)).all())
    if not rows:
        return None
    going, ends = {}, discover.window('tonight', now)[1]
    for r, s in rows:
        going.setdefault(s.id, (s, []))[1].append(r.user)
    s, users = min(going.values(), key=lambda g: (g[0].start_time > ends, -len(g[1]) if g[0].start_time <= ends else 0, g[0].start_time, -len(g[1])))
    yours = RSVP.query.filter_by(user_id=viewer.id, showtime_id=s.id, group_id=group.id).first()
    return {'showtime_id': s.id, 'start_time': s.start_time.isoformat(), 'tonight': s.start_time <= ends,
            'movie': {'id': s.movie.id, 'title': s.movie.title, 'poster_url': s.movie.poster_url, 'release_year': s.movie.release_year},
            'theatre': {'slug': s.theatre.slug, 'name': places.map_name(s.theatre), 'color': s.theatre.color}, 'format_label': s.format_label,
            'going': [_brief_user(u) for u in users], 'you': yours.status if yours else None}


def latest(group, seen, now):
    """The last films members saw, newest first, one each with everyone who was there:
    [{key, title, year, poster_url, at, theatre, theatre_slug, theatre_color, place, format_label, people}].
    Films somebody logged are here once the club's channel has them (stubs.posted_in)."""
    import club_news
    import stubs
    from app import Showtime, User, _brief_user
    logged = [s for ss in seen.values() for s in ss if not isinstance(s, Showtime)]
    known, ours = {s.id for s in stubs.posted_in(logged, [group.id])}, stubs.ours(logged)
    cards = {}
    for uid, ss in seen.items():
        for s in ss:
            if isinstance(s, Showtime):
                if s.start_time < now - club_news.IT_IS_OVER:
                    cards.setdefault(f's{s.id}', (s.start_time, s, set()))[2].add(uid)
            elif s.id in known:
                m = ours.get(s.id)
                film = f'm{m.id}' if m else f'{s.title_key}:{s.year or ""}'
                cards.setdefault(f'{film}:{s.seen_on}:{s.place}:{s.theatre_id or s.theatre_name or ""}', (s.start_time, s, set()))[2].add(uid)
    newest = sorted(cards.items(), key=lambda c: (c[1][0], c[0]), reverse=True)[:LATEST]
    users = {u.id: _brief_user(u) for u in User.query.filter(User.id.in_(set().union(*(who for _, (_, _, who) in newest))))} if newest else {}
    return [{'key': key, **_card(s, ours), 'people': [users[uid] for uid in sorted(who) if uid in users]} for key, (_, s, who) in newest]


def _card(s, ours):
    from app import Showtime
    import stubs
    if not isinstance(s, Showtime):
        it = stubs.item(s, ours)
        return {**{k: it[k] for k in ('title', 'year', 'poster_url', 'theatre_slug', 'theatre_color', 'place', 'format_label')},
                'at': it['seen_on'], 'theatre': places.map_name(s.theatre) if s.theatre else it['theatre']}
    made = (s.movie.release_year or '')[:4]
    return {'title': s.movie.title, 'year': int(made) if made.isdigit() else None, 'poster_url': s.movie.poster_url,
            'at': s.start_time.isoformat(), 'theatre': places.map_name(s.theatre), 'theatre_slug': s.theatre.slug, 'theatre_color': s.theatre.color,
            'place': 'theatre', 'format_label': s.format_label}
