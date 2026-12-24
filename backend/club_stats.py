"""The club's numbers (R15): each member's stats for a period (the
leaderboard's details, the member tiles), the leaderboard's superlatives, and
the month's, for the Members tab and the bot's /club.

Periods: this month, this year, all time. Kernels count by when they were
earned (kernels.breakdowns `since`); everything else by when it happened — a
screening by its date, a comment when it was posted, trivia by the
question's day, bingo by the card's month.

Screenings are the leaderboard's "attended" (app.attended_showtime_ids):
confirmed check-ins, plus past "going" RSVPs in this club nobody took back, and
films seen at theatres we don't list. Films watched at home are their own number (stubs.py).
"""
import re
from datetime import timedelta

import places

PERIODS = ('week', 'month', 'year', 'all')     # week: Play's "this week's movers"
FILM_PRINT = re.compile(r'\b(16|35|70)\s*mm\b|nitrate', re.I)
SHARPSHOOTER_MIN = 10            # trivia answers before accuracy can win anything
CREW_MIN = 3                     # members at one screening for a crew night (as kernels.CREW_MIN)
KEY_MIN = 3                      # visits in a year it takes to hold a theatre's key
BUSIEST_MIN = 3                  # visits in a month before a theatre is its busiest

# (key, emoji, title, what it counts, stat, the least that can win)
SUPERLATIVES = (
    ('night_owl', '🦉', 'Night owl', 'screenings at 9:30 PM or later', 'late', 2),
    ('purist', '🎞️', 'Purist', 'film-print screenings', 'film_prints', 2),
    ('explorer', '🧭', 'Explorer', 'different theatres', 'theatres', 3),
    ('early_bird', '🐦', 'Early bird', "times first to say they're going", 'first_going', 2),
    ('critic', '✍️', 'Critic', 'comments on screenings', 'comments', 3),
    ('sharpshooter', '🎯', 'Sharpshooter', 'trivia accuracy', 'trivia_accuracy', 1),
    ('regular', '🔥', 'Regular', 'weeks in a row with a screening', 'week_streak', 2),
)


def since_of(period, now=None):
    """When a period starts, on the club's clock (None: all time). Compare it
    with showtimes and days; for activity, which is kept in UTC, go through
    places.since_utc."""
    now = now or places.now_in()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if period == 'week':
        return start - timedelta(days=start.weekday())
    if period == 'month':
        return start.replace(day=1)
    if period == 'year':
        return start.replace(month=1, day=1)
    return None


def _longest_run(weeks):
    """The longest run of consecutive Mondays in a set of them."""
    best = run = 0
    prev = None
    for w in sorted(weeks):
        run = run + 1 if prev and w - prev == timedelta(days=7) else 1
        best, prev = max(best, run), w
    return best


def watched(group, user_ids, since, now):
    """{uid: [Showtime or Stub]}: every film each member saw in the period, wherever that was, in order."""
    import stubs
    from app import Showtime, attended_by
    saw = attended_by(user_ids, {group.id})
    q = Showtime.query.filter(Showtime.id.in_(set().union(*saw.values())), Showtime.start_time < now)
    if since:
        q = q.filter(Showtime.start_time >= since)
    shows = q.order_by(Showtime.start_time, Showtime.id).all()
    out = {uid: [s for s in shows if s.id in ids] for uid, ids in saw.items()}
    for s in stubs.seen(user_ids, group.id, since, now, at={(uid, sid) for uid, ids in saw.items() for sid in ids}):
        out[s.user_id].append(s)
    return {uid: sorted(ss, key=lambda s: s.start_time) for uid, ss in out.items()}


def out_of(seen):
    """Only the ones at a theatre, of what they `watched`."""
    return {uid: [s for s in ss if getattr(s, 'place', 'theatre') == 'theatre'] for uid, ss in seen.items()}


def _club_screenings(group, user_ids, since, now):
    """({uid: [Showtime, or a Stub for a theatre we don't list]}, {uid: films at home}):
    what each member saw in the period, in order."""
    seen = watched(group, user_ids, since, now)
    out = out_of(seen)
    return out, {uid: len(ss) - len(out[uid]) for uid, ss in seen.items()}


def visits(out, since=None, until=None):
    """{theatre id: {uid: (visits, when they were, the latest first)}}, from who was out where (out_of)."""
    by_theatre = {}
    for uid, shows in out.items():
        for s in shows:
            if s.theatre_id and (not since or s.start_time >= since) and (not until or s.start_time < until):
                by = by_theatre.setdefault(s.theatre_id, {})
                n, when = by.get(uid, (0, ()))
                by[uid] = (n + 1, (s.start_time, *when))
    return by_theatre


def keys(by_theatre, held=None):
    """{theatre id: who holds its key}: the most visits this year, KEY_MIN or more. A tie leaves it
    with whoever has it (`held`, {'theatre id': uid}), else the first of them to get there (level after
    the same screening: whoever was ahead before it)."""
    out = {}
    for tid, by in by_theatre.items():
        most = max(n for n, _ in by.values())
        if most >= KEY_MIN:
            top = [uid for uid, (n, _) in by.items() if n == most]
            has = (held or {}).get(str(tid))
            out[tid] = has if has in top else min(top, key=lambda uid: (by[uid][1], uid))
    return out


def _together(shows):
    """{showtime id: who was there}"""
    from app import Showtime
    out = {}
    for uid, ss in shows.items():
        for s in ss:
            if isinstance(s, Showtime):
                out.setdefault(s.id, set()).add(uid)
    return out


def _first_going(group, members, since, now):
    """{uid: screenings where they said "going" first and another member joined}."""
    import kernels
    in_period, out = kernels._in_period(since, now), {}
    for sid, uids in kernels.going_order(group.id, members).items():
        if len(uids) > 1 and in_period(sid):
            out[uids[0]] = out.get(uids[0], 0) + 1
    return out


def _trivia(group, user_ids, since):
    """{uid: {answered, correct, accuracy, streak}} — questions of the day
    (and anytime ones) in the club; the streak is the most daily questions in
    a row answered right."""
    from app import TriviaAnswer, TriviaQuestion
    q = TriviaQuestion.query.filter(TriviaQuestion.group_id == group.id)
    if since:
        q = q.filter(TriviaQuestion.day >= since.date())
    questions = q.all()
    by_id = {x.id: x for x in questions}
    daily = sorted((x for x in questions if x.slot == 'daily'), key=lambda x: x.day)
    answers = {}
    if by_id:
        for a in TriviaAnswer.query.filter(TriviaAnswer.question_id.in_(list(by_id)),
                                           TriviaAnswer.user_id.in_(list(user_ids))):
            answers.setdefault(a.user_id, {})[a.question_id] = a.correct
    out = {}
    for uid in user_ids:
        mine = answers.get(uid, {})
        best = run = 0
        for x in daily:
            run = run + 1 if mine.get(x.id) else 0
            best = max(best, run)
        n, right = len(mine), sum(1 for c in mine.values() if c)
        out[uid] = {'answered': n, 'correct': right, 'accuracy': round(100 * right / n) if n else None, 'streak': best}
    return out


def _bingo(group, user_ids, since):
    """{uid: {lines, cards}} — first lines and full cards on the club's cards."""
    import bingo
    from app import BingoCard
    first = bingo.month_of(since) if since else None
    out = {uid: {'lines': 0, 'cards': 0} for uid in user_ids}
    reads = bingo.Reads(group.id, user_ids)
    for card in BingoCard.query.filter_by(group_id=group.id):
        if first and card.month < first:
            continue
        for uid in user_ids:
            p = bingo.progress(card, uid, reads=reads)
            out[uid]['lines'] += bool(p['line_at'])
            out[uid]['cards'] += bool(p['full_at'])
    return out


def _quizzes(group, user_ids, since):
    """{uid: {rounds, best_streak, right}} — quiz games played (R15), the
    longest higher-or-lower run, and the other games' rounds got right (7g,
    Records)."""
    from app import QuizRound
    q = QuizRound.query.filter(QuizRound.group_id == group.id, QuizRound.user_id.in_(list(user_ids)))
    if since:
        q = q.filter(QuizRound.day >= since.date())
    out = {uid: {'rounds': 0, 'best_streak': 0, 'right': 0} for uid in user_ids}
    for r in q:
        out[r.user_id]['rounds'] += 1
        if r.kind == 'higher_lower':
            out[r.user_id]['best_streak'] = max(out[r.user_id]['best_streak'], r.score)
        elif r.score:
            out[r.user_id]['right'] += 1
    return out


def _comments(group, user_ids, since):
    from app import db, Message
    q = (db.session.query(Message.user_id, db.func.count(Message.id))
         .filter(Message.group_id == group.id, Message.user_id.in_(list(user_ids))))
    if since:
        q = q.filter(Message.created_at >= places.since_utc(since, group.id))
    return dict(q.group_by(Message.user_id).all())


def member_stats(group, user_ids, since=None, now=None):
    """{uid: {screenings, home, film_prints, theatres, late, crew_nights,
    week_streak, first_going, comments, trivia {...}, bingo {...}, last_out}}."""
    from app import member_ids
    now = now or places.club_now(group)
    user_ids = list(dict.fromkeys(user_ids))
    shows, home = _club_screenings(group, member_ids(group.id), since, now)
    crews = [uids for uids in _together(shows).values() if len(uids) >= CREW_MIN]
    first, quiz = _first_going(group, member_ids(group.id), since, now), _trivia(group, user_ids, since)
    cards, talk = _bingo(group, user_ids, since), _comments(group, user_ids, since)
    played = _quizzes(group, user_ids, since)
    versus = __import__('challenges').records(user_ids, group.id, since)
    out = {}
    for uid in user_ids:
        ss = shows.get(uid, [])
        out[uid] = {
            'screenings': len(ss),
            'home': home.get(uid, 0),
            'film_prints': sum(1 for s in ss if FILM_PRINT.search(f'{s.format_label or ""} {s.event_label or ""}')),
            'theatres': len({s.theatre_id or getattr(s, 'theatre_name', None) for s in ss} - {None}),
            'late': sum(1 for s in ss if places.is_late(s.start_time)),
            'crew_nights': sum(1 for uids in crews if uid in uids),
            'week_streak': _longest_run({(s.start_time - timedelta(days=s.start_time.weekday())).date() for s in ss}),
            'first_going': first.get(uid, 0),
            'comments': talk.get(uid, 0),
            'trivia': quiz[uid],
            'bingo': cards[uid],
            'quizzes': played[uid],
            'challenges': versus[uid],
            'last_out': ss[-1].start_time.isoformat() if ss else None,
        }
    return out


def superlatives(rows):
    """The period's titles, if anyone reached the least it takes: {key, emoji, title, what, value, users: everyone
    who's level on it, in leaderboard order}."""
    out = []
    for key, emoji, title, what, stat, least in SUPERLATIVES:
        def value(r):
            if stat == 'trivia_accuracy':
                t = r['stats']['trivia']
                return t['accuracy'] if t['answered'] >= SHARPSHOOTER_MIN else None
            return r['stats'][stat]
        most = max((v for v in map(value, rows) if v is not None), default=0)
        if most >= least:
            out.append({'key': key, 'emoji': emoji, 'title': title, 'what': what, 'value': most,
                        'users': [r['user'] for r in rows if value(r) == most]})
    return out


def leaderboard(group, period='all', now=None):
    """{period, since, rows, superlatives}: the standings for a period — kernels
    (and where they came from), correct poll picks, screenings, and stats.
    Each row's `place` is shared by everyone on the same kernels."""
    import kernels
    from app import active_members
    since = since_of(period, now or places.club_now(group))
    members = active_members(group.id)
    uids = [m.user_id for m in members]
    counts = kernels.breakdowns(uids, group.id, since, now)
    stats = member_stats(group, uids, since, now)
    rows = [{'user': m.user.public_dict(), 'kernels': counts[m.user_id]['kernels'],
             'correct': counts[m.user_id]['correct'], 'attendance': stats[m.user_id]['screenings'],
             'breakdown': {part: counts[m.user_id][part] for part in kernels.PARTS},
             'stats': stats[m.user_id]} for m in members]
    rows.sort(key=lambda r: (-r['kernels'], -r['correct'], -r['attendance']))
    for r in rows:                     # ties share a place: 1, 1, 3
        r['place'] = 1 + sum(1 for x in rows if x['kernels'] > r['kernels'])
    return {'period': period, 'since': since.isoformat() if since else None, 'rows': rows,
            'superlatives': superlatives(rows)}


def most_wanted(group, members, now):
    """The film on the most watchlists that's coming to one of the club's theatres, with its next showing, or None."""
    from app import Showtime, Watchlist, _group_showtime_query
    wanted = {}
    for w in Watchlist.query.filter(Watchlist.user_id.in_(list(members))) if members else []:
        wanted[w.movie_id] = wanted.get(w.movie_id, 0) + 1
    coming = (_group_showtime_query(group).filter(Showtime.movie_id.in_(list(wanted)), Showtime.start_time >= now)
              .order_by(Showtime.start_time).all()) if wanted else []
    if not coming:
        return None
    nxt = max(coming, key=lambda s: wanted[s.movie_id])
    m = nxt.movie
    return {'movie': {'id': m.id, 'title': m.title, 'poster_url': m.poster_url, 'release_year': m.release_year},
            'wanters': wanted[m.id], 'next': nxt.start_time.isoformat(), 'showtime_id': nxt.id}


def overview(group, now=None):
    """This month in numbers, for the Members tab and the bot's /club: {month_label, screenings_together, member_screenings,
    most_wanted, busiest_theatre (None: hardly anyone's been out, or two are level), top, members: {uid: {screenings, last_out}}}."""
    from app import db, Theatre, member_ids
    now = now or places.club_now(group)
    since = since_of('month', now)
    members = member_ids(group.id)
    month, _ = _club_screenings(group, members, since, now)
    ever, _ = _club_screenings(group, members, None, now)
    together, by_theatre = _together(month), {}
    for s in (s for ss in month.values() for s in ss if s.theatre_id):
        by_theatre[s.theatre_id] = by_theatre.get(s.theatre_id, 0) + 1

    busiest, n = None, max(by_theatre.values(), default=0)
    first = [tid for tid, visits in by_theatre.items() if visits == n]
    if n >= BUSIEST_MIN and len(first) == 1:
        t = db.session.get(Theatre, first[0])
        busiest = {'theatre': {'slug': t.slug, 'name': t.name, 'short_name': t.short_name, 'color': t.color},
                   'screenings': n}
    board = leaderboard(group, 'month', now)
    return {
        'month_label': since.strftime('%B'),
        'screenings_together': sum(1 for uids in together.values() if len(uids) >= 2),
        'member_screenings': sum(len(ss) for ss in month.values()),
        'most_wanted': most_wanted(group, members, now),
        'busiest_theatre': busiest,
        'top': [{'user': r['user'], 'kernels': r['kernels'], 'place': r['place']} for r in board['rows'][:3] if r['kernels'] > 0],
        'members': {uid: {'screenings': len(month.get(uid, [])),
                          'last_out': ever[uid][-1].start_time.isoformat() if ever.get(uid) else None}
                    for uid in members},
    }
