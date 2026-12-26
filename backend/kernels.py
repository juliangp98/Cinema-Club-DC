"""Kernels 🍿 (R10b): one total per member, from three places —

  polls      picks in scored polls (poll_rules.earned)
  going_out  checking in to a screening (+5), +2 more if you'd said you were
             going; a film at a theatre we don't list (+5) or at home (+2), up to
             3 of those a day, from stubs.py (one somebody brought in with their Letterboxd
             export only since the club's first year: stubs.counts_from); trailblazer: +1 for each member
             who joined a screening you were going to first (up to +5); crew night: +3 each when 3+
             members checked in to the same screening
  trivia     right trivia answers (trivia.py; off unless the club turned it
             on): +2 for the question of the day, +1 anytime (up to 5 a day)
  bingo      repertory bingo (bingo.py; off unless the club turned it on):
             +5 for a first line on the month's card, +15 for the full card
  games      the quiz games (quizzes.py; each off unless the club turned it
             on): +1 a right call, at most 5 a day from each game; and the
             puzzles (puzzles.py; the club's choice too): the day's, up to 5, and
             all the others together, up to 5 a day
  challenges members against each other (challenges.py; off unless the
             club turned it on): pots won or lost, and backing players
  members    what other members gave you (or took) for your activity
  admin      what a club admin gave you or took back, with a reason (member_edits.py)
  starter    STARTER to begin with, in every club you're in: enough for one stake at the usual limit, or a few small
             ones. Everybody has them, whenever they came, so they put nobody ahead; and they're in totals and in what
             there is to put in, never in a month's or a year's

What's won and lost in a lobby (lobbies.py) counts in there, and in no total of anybody's clubs.

Everything but the gifts is worked out from the source tables, like poll
kernels, so un-RSVPing or changing a check-in changes the count with it.
Gifts live in KernelGift, one row per giver, recipient, screening and week;
an admin's in MemberEdit, one row each, with no weekly limit.

Check-ins are personal (not per club), so "went" counts in every club, as
the leaderboard's attendance always has (but for what one club's admins said:
check_ins.py); RSVP-based kernels count in the club
the RSVP was made in.
"""
from datetime import timedelta

import places

STARTER = 10
WENT, PLANNED = 5, 2
HOME, HOME_PER_DAY = 2, 3                  # a film watched at home, or nobody knows where; this many a day count, theatres we don't list included
TRAIL_EACH, TRAIL_MAX = 1, 5
CREW_MIN, CREW = 3, 3
GIVE_PER_WEEK, TAKE_PER_WEEK = 10, 3       # each member's weekly allowance
GIVE_PER_CARD, TAKE_PER_CARD = 3, 1        # per person, per screening, per week
MAX_TAKEN_PER_WEEK = 5                     # the most anyone loses to takes in a week
ACTIVITY = ('went', 'going', 'maybe', 'commented', 'reacted')


def week_start(now=None):
    """The Monday a give or take counts against (allowances reset then)."""
    d = (now or places.now_in()).date()
    return d - timedelta(days=d.weekday())


def _groups_of(user_ids):
    from app import GroupMembership
    return sorted({m.group_id for m in GroupMembership.query.filter(GroupMembership.user_id.in_(list(user_ids)),
                                                                  GroupMembership.status == 'active')})


def _in_period(since, now):
    """showtime id -> whether it screened between `since` and `now` (everything
    when `since` is None). A period counts a screening once it's happened, so
    one next month isn't on this month's board."""
    from app import db, Showtime
    if since is None:
        return lambda sid: True
    ids = {i for (i,) in db.session.query(Showtime.id).filter(Showtime.start_time >= since, Showtime.start_time < now)}
    return ids.__contains__


def going_order(group_id, members):
    """{showtime id: [uids]} — a club's members going to each screening, in the
    order they said so in this club (the first is its trailblazer). Changing
    from maybe, or sharing a personal plan with the club, counts from then."""
    from app import db, RSVP
    out = {}
    said = db.func.coalesce(RSVP.updated_at, RSVP.created_at)
    for uid, sid in (db.session.query(RSVP.user_id, RSVP.showtime_id)
                     .filter(RSVP.group_id == group_id, RSVP.status == 'going').order_by(said, RSVP.id)):
        if uid in members:
            out.setdefault(sid, []).append(uid)
    return out


def going_out(user_ids, group_id=None, since=None, now=None):
    """{uid: {'went', 'home', 'planned', 'trailblazer', 'crew'}}: kernels from watching
    films and going to screenings, in one club (or overall: each screening counted once);
    with `since`, only screenings from then to `now`."""
    import check_ins
    import stubs
    from app import RSVP, member_ids
    out = {u: {'went': 0, 'home': 0, 'planned': 0, 'trailblazer': 0, 'crew': 0} for u in user_ids}
    if not out:
        return out
    in_period = _in_period(since, now or places.now_in())
    went = {(a.user_id, a.showtime_id) for a in check_ins.went(out, group_id) if in_period(a.showtime_id)}
    for uid, _ in went:
        out[uid]['went'] += WENT
    elsewhere = {}                                         # (person, day) -> was each film at a theatre? (the day their diary has: moving one makes no room)
    for s in stubs.seen(out, group_id, since, now or places.now_in()):
        elsewhere.setdefault((s.user_id, s.logged_on or s.seen_on), []).append(s.place == 'theatre')
    for (uid, _), films in elsewhere.items():
        for theatre in sorted(films, reverse=True)[:HOME_PER_DAY]:
            out[uid]['went' if theatre else 'home'] += WENT if theatre else HOME
    q = RSVP.query.filter(RSVP.user_id.in_(list(out)), RSVP.status == 'going')
    if group_id:
        q = q.filter(RSVP.group_id == group_id)
    for uid, _ in {(r.user_id, r.showtime_id) for r in q} & went:
        out[uid]['planned'] += PLANNED

    trail, crew = {}, {}                     # (uid, showtime) -> kernels; a screening counts once overall
    for gid in ([group_id] if group_id else _groups_of(out)):
        members = member_ids(gid)
        if not members:
            continue
        missed, checked_in = set(), {}
        for a in check_ins.answers(members, gid):
            if a.status == 'missed':
                missed.add((a.user_id, a.showtime_id))
            else:
                checked_in.setdefault(a.showtime_id, set()).add(a.user_id)
        for sid, uids in going_order(gid, members).items():
            if not in_period(sid):
                continue
            lead = uids[0]
            if lead in out and len(uids) > 1 and (lead, sid) not in missed:
                trail[(lead, sid)] = max(trail.get((lead, sid), 0), min(TRAIL_MAX, (len(uids) - 1) * TRAIL_EACH))
        for sid, uids in checked_in.items():
            if len(uids) >= CREW_MIN and in_period(sid):
                for uid in uids & set(out):
                    crew[(uid, sid)] = CREW
    for (uid, _), k in trail.items():
        out[uid]['trailblazer'] += k
    for (uid, _), k in crew.items():
        out[uid]['crew'] += k
    return out


def from_members(user_ids, group_id=None, since=None):
    """{uid: net kernels other members gave (minus took)} (given since `since`)."""
    from app import db, KernelGift
    if not user_ids:
        return {}
    q = (db.session.query(KernelGift.recipient_id, db.func.sum(KernelGift.amount))
         .filter(KernelGift.recipient_id.in_(list(user_ids))))
    if group_id:
        q = q.filter(KernelGift.group_id == group_id)
    if since:
        q = q.filter(KernelGift.created_at >= places.since_utc(since, group_id))
    return {uid: int(n or 0) for uid, n in q.group_by(KernelGift.recipient_id)}


def from_admins(user_ids, group_id=None, since=None):
    """{uid: net kernels a club's admins gave (minus took back)}, undone ones left out."""
    from app import db, MemberEdit
    if not user_ids:
        return {}
    q = (db.session.query(MemberEdit.user_id, db.func.sum(MemberEdit.amount))
         .filter(MemberEdit.user_id.in_(list(user_ids)), MemberEdit.kind == 'kernels', MemberEdit.undone_at.is_(None)))
    if group_id:
        q = q.filter(MemberEdit.group_id == group_id)
    if since:
        q = q.filter(MemberEdit.created_at >= places.since_utc(since, group_id))
    return {uid: int(n or 0) for uid, n in q.group_by(MemberEdit.user_id)}


def breakdowns(user_ids, group_id=None, since=None, now=None):
    """{uid: {kernels, correct, polls, going_out, trivia, members, detail}} —
    `kernels` is the one total; the rest say where it came from. `since` (a
    local datetime): only what was earned since then — screenings by their
    date, polls by when they were scored, trivia by the question's day, bingo
    by the card's month, gifts by when they were given."""
    import bingo
    import trivia
    from app import poll_kernels
    user_ids = list(dict.fromkeys(user_ids))
    picks = poll_kernels(user_ids, group_id, since)
    out_k, gifts = going_out(user_ids, group_id, since, now), from_members(user_ids, group_id, since)
    admins = from_admins(user_ids, group_id, since)
    quizzes = trivia.kernels_for(user_ids, group_id, since)
    games = __import__('quizzes').kernels_for(user_ids, group_id, since)
    versus = __import__('stakes').kernels_for(user_ids, group_id, since)
    cards = bingo.kernels_for(user_ids, group_id, since)
    first = starter(user_ids, group_id) if since is None else {}
    if group_id and __import__('lobbies').is_one(group_id):              # (films they've seen count in every club they're in, and this isn't one)
        out_k = {uid: dict.fromkeys(parts, 0) for uid, parts in out_k.items()}
    result = {}
    for uid in user_ids:
        polls, correct = picks[uid]
        go, quiz = sum(out_k[uid].values()), quizzes.get(uid, 0)
        card, game, vs = cards.get(uid, 0), games.get(uid, 0), versus.get(uid, 0)
        result[uid] = {'kernels': polls + go + quiz + card + game + vs + gifts.get(uid, 0) + admins.get(uid, 0) + first.get(uid, 0), 'correct': correct,
                       'polls': polls, 'going_out': go, 'trivia': quiz, 'bingo': card, 'games': game,
                       'challenges': vs, 'members': gifts.get(uid, 0), 'admin': admins.get(uid, 0), 'starter': first.get(uid, 0),
                       'detail': out_k[uid]}
    if not group_id:
        _but_lobbies(result, since)
    return result


def starter(user_ids, group_id=None):
    """{uid: what they began with}, in a club (or a lobby) they're in, or in all their clubs."""
    from app import GroupMembership, db, member_ids
    if group_id:
        return {uid: STARTER for uid in member_ids(group_id) & set(user_ids)}
    return {uid: STARTER * n for uid, n in db.session.query(GroupMembership.user_id, db.func.count(GroupMembership.id)).filter(
        GroupMembership.user_id.in_(list(user_ids)), GroupMembership.status == 'active').group_by(GroupMembership.user_id)}


IN_A_LOBBY = ('polls', 'games', 'challenges')               # what there is to win in one


def _but_lobbies(result, since):
    """Takes what was won and lost in lobbies out of people's totals: that isn't any club's."""
    from app import Group, GroupMembership
    here = [g for g, in GroupMembership.query.join(Group, Group.id == GroupMembership.group_id).filter(
        GroupMembership.user_id.in_(list(result)), Group.lobby.is_(True)).with_entities(GroupMembership.group_id).distinct()] if result else []
    for gid in here:
        for uid, there in breakdowns(result, gid, since).items():
            for part in IN_A_LOBBY:
                result[uid][part] -= there[part]
                result[uid]['kernels'] -= there[part]
            result[uid]['correct'] -= there['correct']


PARTS = ('polls', 'going_out', 'trivia', 'bingo', 'games', 'challenges', 'members', 'admin', 'starter')   # a breakdown's parts, in the order they're shown


def rules(group_id=None):
    """How kernels are earned, for /play's My kernels and the site (trivia: only when
    the club has it on)."""
    import bingo
    import puzzles
    import quizzes
    import trivia
    from app import db, Group
    group = db.session.get(Group, group_id) if group_id else None
    return {'starter': STARTER, 'went': WENT, 'home': HOME, 'home_per_day': HOME_PER_DAY, 'planned': PLANNED, 'trailblazer_max': TRAIL_MAX, 'crew_min': CREW_MIN, 'crew': CREW,
            'give': GIVE_PER_WEEK, 'take': TAKE_PER_WEEK,
            'puzzle': puzzles.MOST_KERNELS if group and group.puzzle_enabled else None,
            'trivia': trivia.DAILY_KERNELS if group and group.trivia_enabled else None,      # by difficulty (R15)
            'trivia_anytime': {'each': trivia.ANYTIME_KERNEL_TABLE, 'per_day': trivia.ANYTIME_DAILY_CAP}
            if group and group.trivia_anytime else None,
            'bingo': {'line': bingo.LINE_KERNELS, 'full': bingo.FULL_KERNELS} if group and group.bingo_enabled else None,
            'challenges': {'max_stake': group.challenge_max_stake or 10} if group and group.challenges_enabled else None,
            'games': [{'label': quizzes.GAMES[k][0], 'each': quizzes.GAMES[k][2], 'per_day': quizzes.DAILY_CAP,
                       'by_step': k in quizzes.BY_STEP}
                      for k, v in quizzes.switches(group).items() if v] if group else []}


def left_today(user, group):
    """What's still to earn today in the club's daily games — the question of
    the day, anytime trivia and each quiz game that's on: {total, parts:
    [{key, label, left, to}]} (only the ones with something left). Check-ins,
    polls and bingo aren't daily, so they're not counted."""
    import quizzes
    import trivia
    from app import TriviaAnswer
    parts = []
    if group.trivia_enabled:
        q = trivia.question_for(group)
        if q and not TriviaAnswer.query.filter_by(question_id=q.id, user_id=user.id).first():
            parts.append({'key': 'trivia', 'label': 'Question of the day', 'left': trivia.worth('daily', q.difficulty),
                          'to': '/play/trivia'})
    if group.trivia_anytime:
        parts.append({'key': 'anytime', 'label': 'Anytime trivia', 'to': '/play/trivia',
                      'left': max(0, trivia.ANYTIME_DAILY_CAP - trivia._anytime_today(user.id, group.id))})
    for kind, on in quizzes.switches(group).items():
        if on:
            parts.append({'key': kind, 'label': quizzes.GAMES[kind][0], 'to': '/play/games',
                          'left': max(0, quizzes.DAILY_CAP - quizzes.earned_today(user.id, group.id, kind))})
    import puzzles
    todays, others = puzzles.left_today(user, group)
    parts += [{'key': 'puzzle', 'label': "Today's puzzle", 'to': '/play/puzzles', 'left': todays}, {'key': 'puzzles', 'label': 'More puzzles', 'to': '/play/puzzles', 'left': others}]
    parts = [p for p in parts if p['left'] > 0]
    return {'total': sum(p['left'] for p in parts), 'parts': parts}


def breakdown(user_id, group_id=None):
    return breakdowns([user_id], group_id)[user_id]


# ─── Giving and taking ────────────────────────────────────────────────────────

def card_people(group_id, showtime_id):
    """{uid: what they did} — the club's members with activity on a screening
    (the people you can give kernels to, or take from, on its card)."""
    return cards_people(group_id, [showtime_id])[showtime_id]


def cards_people(group_id, showtime_ids):
    """{showtime id: card_people}, for several screenings at once."""
    import check_ins
    from app import db, Message, RSVP, Reaction, member_ids
    members, ids = member_ids(group_id), list(showtime_ids)
    did = {sid: {a.user_id: 'went' for a in check_ins.at(group_id, sid)} for sid in ids}
    here = lambda t, what: db.session.query(t.showtime_id, t.user_id, what).filter(t.group_id == group_id, t.showtime_id.in_(ids)).order_by(t.id)
    for rows in (here(RSVP, RSVP.status).filter(RSVP.status.in_(('going', 'maybe'))),
                 here(Message, db.literal('commented')), here(Reaction, db.literal('reacted'))):
        for sid, uid, what in rows:
            did[sid].setdefault(uid, what)
    return {sid: {uid: d for uid, d in by.items() if uid in members} for sid, by in did.items()}


def allowance(giver_id, now=None):
    """What's left of this week's allowance: {give_left, take_left, resets}."""
    from app import KernelGift
    now = now or places.person_now(giver_id)
    rows = KernelGift.query.filter_by(giver_id=giver_id, week=week_start(now)).all()
    given = sum(max(r.amount, 0) for r in rows)
    taken = sum(max(-r.amount, 0) for r in rows)
    return {'give_left': max(0, GIVE_PER_WEEK - given), 'take_left': max(0, TAKE_PER_WEEK - taken),
            'resets': (week_start(now) + timedelta(days=7)).isoformat()}


def card_kernels(group_id, showtime_id, viewer_id, now=None):
    """{'net': {uid: kernels from members on this screening}, 'mine': {uid:
    what you've given (or taken) this week}}."""
    return cards_kernels(group_id, [showtime_id], viewer_id, now)[showtime_id]


def cards_kernels(group_id, showtime_ids, viewer_id, now=None):
    """{showtime id: card_kernels}, for several screenings at once."""
    from app import KernelGift
    week, ids = week_start(now or places.person_now(viewer_id)), list(showtime_ids)
    out = {sid: {'net': {}, 'mine': {}} for sid in ids}
    for g in KernelGift.query.filter(KernelGift.group_id == group_id, KernelGift.showtime_id.in_(ids)):
        net, mine = out[g.showtime_id]['net'], out[g.showtime_id]['mine']
        net[g.recipient_id] = net.get(g.recipient_id, 0) + g.amount
        if g.giver_id == viewer_id and g.week == week:
            mine[g.recipient_id] = g.amount
    return out


CARD_DAYS = 30                             # Give kernels in Discord: screenings this close either side


def member_cards(group_id, user_id, viewer_id, now=None, limit=10):
    """The screenings `user_id` did something on lately (the ones you could
    give them kernels for on the feed), newest first: [{screening, did,
    mine, net}] — `mine` is what you've given (or taken) this week."""
    import check_ins
    from app import Message, RSVP, Reaction, Showtime, _screening_item
    now = now or places.person_now(viewer_id)
    ids = {a.showtime_id for a in check_ins.went([user_id], group_id)}
    ids |= {r.showtime_id for r in RSVP.query.filter(RSVP.group_id == group_id, RSVP.user_id == user_id,
                                                     RSVP.status.in_(('going', 'maybe')))}
    ids |= {m.showtime_id for m in Message.query.filter_by(group_id=group_id, user_id=user_id) if m.showtime_id}
    ids |= {r.showtime_id for r in Reaction.query.filter_by(group_id=group_id, user_id=user_id) if r.showtime_id}
    shows = (Showtime.query.filter(Showtime.id.in_(list(ids)), Showtime.start_time >= now - timedelta(days=CARD_DAYS),
                                   Showtime.start_time <= now + timedelta(days=CARD_DAYS))
             .order_by(Showtime.start_time.desc()).all() if ids else [])
    out = []
    for s in shows:
        did = card_people(group_id, s.id).get(user_id)
        if not did:
            continue                        # e.g. a check-in the club can't see
        k = card_kernels(group_id, s.id, viewer_id, now)
        out.append({'screening': _screening_item(s), 'did': did, 'mine': k['mine'].get(user_id, 0),
                    'net': k['net'].get(user_id, 0)})
        if len(out) == limit:
            break
    return out


def toss(giver, recipient_id, group_id, showtime_id, delta, now=None):
    """Give (+1) or take (−1) a kernel for someone's activity on a screening,
    or undo one. Returns (KernelGift, error)."""
    from app import db, KernelGift, _active_membership, _utcnow_naive
    if delta not in (1, -1):
        return None, 'Give or take one kernel at a time.'
    if giver.is_guest:
        return None, 'Make an account to give kernels.'
    if recipient_id == giver.id:
        return None, "You can't give yourself kernels."
    if not _active_membership(giver, group_id):
        return None, 'Not a club member.'
    if recipient_id not in card_people(group_id, showtime_id):
        return None, "They haven't done anything on this screening yet."
    week = week_start(now or places.person_now(giver))
    row = KernelGift.query.filter_by(giver_id=giver.id, recipient_id=recipient_id, group_id=group_id,
                                     showtime_id=showtime_id, week=week).first()
    before = row.amount if row else 0
    after = before + delta
    if after > GIVE_PER_CARD:
        return None, f'Up to {GIVE_PER_CARD} kernels per person per screening.'
    if after < -TAKE_PER_CARD:
        return None, f'You can only take {TAKE_PER_CARD} per person per screening.'
    left = allowance(giver.id, now)
    if after > 0 and after > before and left['give_left'] < 1:
        return None, f"You've given all {GIVE_PER_WEEK} this week. More on Monday."
    if after < 0 and after < before:
        if left['take_left'] < 1:
            return None, f"You've taken all {TAKE_PER_WEEK} this week. More on Monday."
        lost = sum(max(-r.amount, 0) for r in KernelGift.query.filter_by(recipient_id=recipient_id, week=week))
        if lost >= MAX_TAKEN_PER_WEEK:
            return None, "They've lost enough kernels this week."
        has = breakdown(recipient_id, group_id)
        if has['kernels'] - has['starter'] < 1:              # (nobody's starter ones)
            return None, "They don't have any kernels to take."
    if not row:
        row = KernelGift(giver_id=giver.id, recipient_id=recipient_id, group_id=group_id,
                         showtime_id=showtime_id, week=week, amount=0)
        db.session.add(row)
    row.amount, row.updated_at = after, _utcnow_naive()
    return row, None
