"""The day's puzzle: one a day, the same for everybody, with an account or without, on the site and in Discord. A game for
each day of the week (ROTA), so there's one thing to talk about and not seven. It's made ahead, kept, and played once.

Each game's a module with the same few functions, so a new one needs only itself and a line in GAMES:

  LABEL, BLURB
  make(day, rng, avoid)         the puzzle, answers and all, as JSON; None if it can't be made. `avoid`: what about() said lately
  about(state)                  what it's about, so the next ones aren't
  begin(now)                    what somebody's done with it, before they've done anything
  catch_up(state, mine, now)    whether it's over (and what the clock did meanwhile)
  act(state, mine, move, now)   one move: (why it isn't one, or None; whether it's over)
  view(state, mine, over, now)  what they see: never an answer before it's theirs to see
  kernels, score, said          what it pays (0 to 5), how it ranks, and how it went in words that give nothing away
  picture(state, mine), drawn(state, code)   for Discord: a word for what to draw, and what that is (poll_sheets.of_puzzle)

A member's pays kernels once, in the club they played it in. Somebody who finishes one first and signs in after
keeps the result, and isn't paid for it."""
import json
import random
import secrets
import time
from datetime import datetime, timedelta

import connect
import daily_run
import deep_cuts
import four_reels
import grid
import marquee
import places
import timeline

GAMES = {'deep_cuts': deep_cuts, 'four_reels': four_reels, 'run': daily_run, 'grid': grid, 'connect': connect, 'marquee': marquee, 'timeline': timeline}
ROTA = ('deep_cuts', 'four_reels', 'run', 'grid', 'connect', 'marquee', 'timeline')      # Monday first
MOST_KERNELS = 5
AGAIN_AFTER = timedelta(days=60)    # before it may be about the same people or things
KEEP, VISITORS_FOR = timedelta(days=90), timedelta(days=3)
ENOUGH_PLAYED = 5                   # others who've finished, before how you did beside them says anything
GONE = "There's no puzzle today. There'll be one tomorrow."
TRY_AGAIN = 600                     # seconds before one that couldn't be made is tried again: it goes through the whole catalog
_failed = {}                        # {day: when it was last tried, while there's none}


def today(group=None):
    return places.club_now(group).date()


# ─── The puzzle ───────────────────────────────────────────────────────────────

def puzzle(day):
    """The day's puzzle, made now if it hasn't been. None: nothing can be made (a new site, before the films are looked up)."""
    from sqlalchemy.exc import IntegrityError
    from app import db, DailyPuzzle
    row = db.session.get(DailyPuzzle, day)
    if row or time.monotonic() - _failed.get(day, -TRY_AGAIN) < TRY_AGAIN:
        return row
    _failed[day] = time.monotonic()                            # until it's there: whoever else asks meanwhile doesn't make it too
    lately = DailyPuzzle.query.filter(DailyPuzzle.day >= day - AGAIN_AFTER, DailyPuzzle.day < day).all()
    first = ROTA[day.weekday()]
    for kind in [first, *(k for k in GAMES if k != first)]:   # one that can't be made today gives way to one that can
        avoid = {x for p in lately if p.kind == kind for x in GAMES[kind].about(json.loads(p.state_json))}
        db.session.commit()                                    # nothing's held open while films are looked up
        try:
            state = GAMES[kind].make(day, random.Random(f'{day.isoformat()}:{kind}'), avoid)
        except Exception as e:
            print(f'Daily puzzle: no {kind} for {day}: {type(e).__name__}: {e}', flush=True)
            state = None
        if state:
            db.session.add(DailyPuzzle(day=day, kind=kind, state_json=json.dumps(state, ensure_ascii=False)))
            try:
                db.session.commit()
            except IntegrityError:                             # somebody else asked at the same moment
                db.session.rollback()
            _failed.pop(day, None)
            return db.session.get(DailyPuzzle, day)
    return None


def ahead():
    """Today's and tomorrow's, so nobody waits for one (made_ahead.py), and what's old goes. How many it made."""
    from app import db, DailyPlay, DailyPuzzle
    made = 0
    for day in (today(), today() + timedelta(days=1)):
        if not db.session.get(DailyPuzzle, day):
            made += bool(puzzle(day))
    DailyPlay.query.filter(DailyPlay.user_id.is_(None), DailyPlay.day < today() - VISITORS_FOR).delete(synchronize_session=False)
    DailyPuzzle.query.filter(DailyPuzzle.day < today() - KEEP).delete(synchronize_session=False)
    db.session.commit()
    return made


# ─── Playing it ───────────────────────────────────────────────────────────────

def _theirs(day, user, visitor):
    from app import DailyPlay
    if user:
        return DailyPlay.query.filter_by(day=day, user_id=user.id).first()
    return DailyPlay.query.filter_by(day=day, visitor=visitor).first() if visitor else None


def look(user=None, visitor=None, group=None):
    """Today's, as somebody sees it: {day, kind, label, blurb, play: None before they've begun, results: once they're done}."""
    from app import db
    day = today(group)
    p = puzzle(day)
    if not p:
        return None
    play, game, state = _theirs(day, user, visitor), GAMES[p.kind], json.loads(p.state_json)
    out = {'day': day.isoformat(), 'kind': p.kind, 'label': game.LABEL, 'blurb': game.BLURB, 'most': MOST_KERNELS if _pays(user, group) else 0, 'play': None, 'results': None}
    if not play:
        return out
    if play.status == 'open':                                  # the clock may have run on
        mine, now = json.loads(play.state_json), datetime.utcnow()
        over = game.catch_up(state, mine, now)
        if over or json.dumps(mine, ensure_ascii=False) != play.state_json:
            _keep(play, game, state, mine, over, group, user)
    return {**out, **_played(play, game, state, user, group)}


def _played(play, game, state, user, group):
    mine, over = json.loads(play.state_json), play.status == 'done'
    return {'play': {'id': play.id, 'turn': _turn(play, mine), 'done': over, 'earned': play.earned, **game.view(state, mine, over, datetime.utcnow()),
                     **({'said': game.said(state, mine), 'worth': game.kernels(state, mine)} if over else {})},
            'results': _results(play, game, state, user, group) if over else None}


def sheet(user, group):
    """The picture of where a member is, for Discord: {sheet: its address or None}."""
    import poll_sheets
    from app import db, DailyPuzzle
    p = db.session.get(DailyPuzzle, today(group))
    play = p and _theirs(p.day, user, None)
    if not play:
        return {'sheet': None}
    game, state = GAMES[p.kind], json.loads(p.state_json)
    return {'sheet': poll_sheets.of_puzzle(p.day, game, state, game.picture(state, json.loads(play.state_json)))}


def card(user, group, day):
    """How a member's went, for everyone, when they post it: {name, label, day, said, blurb}, with nothing given away. None: they haven't finished."""
    from app import db, DailyPuzzle
    p, play = db.session.get(DailyPuzzle, day), _theirs(day, user, None)
    if not p or not play or play.status != 'done':
        return None
    game = GAMES[p.kind]
    return {'name': user.name, 'label': game.LABEL, 'blurb': game.BLURB, 'day': day.isoformat(), 'today': day == today(group), 'said': game.said(json.loads(p.state_json), json.loads(play.state_json))}


def _pays(user, group):
    """Whether it's worth kernels to them: to a club's members, but for whoever's read-only."""
    from app import only_looks_on
    return bool(user and group and group.puzzle_enabled and not only_looks_on(user, group.id))


def _turn(play, mine):
    """Where they are, and in which day's, so a second press of the same button, or one from last week, is seen for what it is."""
    import hashlib
    return hashlib.sha256(f'{play.day}{json.dumps(mine, sort_keys=True)}'.encode()).hexdigest()[:8]


def move(data, user=None, visitor=None, group=None, source='site'):
    """One move, or the first look at it ({start: true}). Returns (what they see now, why not)."""
    from sqlalchemy.exc import IntegrityError
    from app import db, DailyPlay
    import quizzes
    import visitors
    day = today(group)
    p = puzzle(day)
    if not p:
        return None, GONE
    if data.get('day') not in (None, day.isoformat()):
        return None, 'That was another day’s puzzle. Today’s is here now.'
    game, state, now = GAMES[p.kind], json.loads(p.state_json), datetime.utcnow()
    play = _theirs(day, user, visitor)
    if not play and not user and visitors.begun_today() >= visitors.A_DAY:
        return None, visitors.FULL
    if not play:
        play = DailyPlay(id=secrets.token_urlsafe(12), day=day, kind=p.kind, user_id=user.id if user else None, visitor=None if user else visitor,
                         group_id=group.id if group else None, state_json=json.dumps(game.begin(now)), source=source)
        db.session.add(play)
        try:
            db.session.commit()
        except IntegrityError:                                 # pressed twice, and the other one was first
            db.session.rollback()
            play = _theirs(day, user, visitor)
        _count(day, 'started', user)
    if data.get('start') or play.status == 'done':
        return look(user, visitor, group), None
    mine = json.loads(play.state_json)
    if data.get('turn') not in (None, _turn(play, mine)):
        return None, quizzes.STALE
    over, err = game.catch_up(state, mine, now), None
    if not over:
        err, over = game.act(state, mine, {**data, 'source': source}, now)
    if not _keep(play, game, state, mine, over, group, user):
        return None, quizzes.STALE
    return (None, err) if err else (look(user, visitor, group), None)


def _keep(play, game, state, mine, over, group, user):
    """What they've done, and once it's over what it came to. False: another press got there first, so this one never was
    (two sent at once can't be two guesses for the price of one, or two pays)."""
    from app import db, DailyPlay
    now = {'state_json': json.dumps(mine, ensure_ascii=False)}
    if over:
        now.update(status='done', score=game.score(state, mine), finished_at=datetime.utcnow())
        if _pays(user, group):
            now.update(group_id=group.id, earned=min(MOST_KERNELS, game.kernels(state, mine)))
    kept = DailyPlay.query.filter_by(id=play.id, status='open', state_json=play.state_json).update(now, synchronize_session=False)
    db.session.commit()
    db.session.refresh(play)
    if kept and over:
        _count(play.day, 'finished', user)
    return bool(kept)


def _count(day, what, user):
    """How much visitors play, with their other games (visitors.py)."""
    if not user:
        import visitors
        from app import db
        visitors._count(day, 'daily', what)
        db.session.commit()


# ─── How everybody did ────────────────────────────────────────────────────────

def _results(play, game, state, user, group):
    """{everyone: {others, beat (how many in a hundred of them you did better than)}, or None while it's hardly anybody;
    club: [{user, said, you}], its members who've finished, best first}."""
    from app import DailyPlay, active_members, only_looks_on
    others = [s for s, in DailyPlay.query.with_entities(DailyPlay.score).filter(DailyPlay.day == play.day, DailyPlay.status == 'done', DailyPlay.id != play.id)]
    everyone = {'others': len(others), 'beat': round(100 * sum(s < play.score for s in others) / len(others))} if len(others) >= ENOUGH_PLAYED else None
    club = []
    if group and user and not only_looks_on(user, group.id):
        members = {m.user_id: m.user for m in active_members(group.id) if m.user}
        done = DailyPlay.query.filter(DailyPlay.day == play.day, DailyPlay.status == 'done', DailyPlay.user_id.in_(list(members))).all()
        for r in sorted(done, key=lambda r: (-(r.score or 0), r.finished_at or datetime.max)):
            club.append({'user': members[r.user_id].public_dict(), 'said': game.said(state, json.loads(r.state_json)), 'you': r.user_id == user.id})
    return {'everyone': everyone, 'club': club, 'streak': streak(user, play.day) if user else None}


def streak(user, day):
    """Days in a row they've finished one, up to `day`."""
    from app import DailyPlay
    days = {d for d, in DailyPlay.query.with_entities(DailyPlay.day).filter(DailyPlay.user_id == user.id, DailyPlay.status == 'done', DailyPlay.day <= day)}
    n = 0
    while day - timedelta(days=n) in days:
        n += 1
    return n


def of_day(group, day):
    """{label, blurb} of a day's puzzle, for the question of the day's post. None: the club has it off, or it isn't made."""
    from app import db, DailyPuzzle
    p = db.session.get(DailyPuzzle, day) if group.puzzle_enabled else None
    return p and {'label': GAMES[p.kind].LABEL, 'blurb': GAMES[p.kind].BLURB}


def waiting(user, group):
    """For Play's list of what's waiting: {label, done, begun} of today's, or None where there isn't one (yet: nobody's feed
    waits while it's made)."""
    from app import db, DailyPuzzle
    p = db.session.get(DailyPuzzle, today(group)) if group.puzzle_enabled else None
    play = p and _theirs(p.day, user, None)
    return p and {'label': GAMES[p.kind].LABEL, 'done': bool(play and play.status == 'done'), 'begun': bool(play)}


def left_today(user, group):
    """The kernels today's can still pay them here."""
    now = waiting(user, group)
    return MOST_KERNELS if now and not now['done'] else 0


def kernels_for(user_ids, group_id=None, since=None):
    """{uid: kernels from the day's puzzles}."""
    from app import db, DailyPlay
    q = db.session.query(DailyPlay.user_id, db.func.sum(DailyPlay.earned)).filter(DailyPlay.user_id.in_(list(user_ids or [0])))
    if group_id:
        q = q.filter(DailyPlay.group_id == group_id)
    if since:
        q = q.filter(DailyPlay.day >= since.date())
    return {uid: int(n or 0) for uid, n in q.group_by(DailyPlay.user_id)}


def claim(user, visitor):
    """Somebody who played before signing in: the results are theirs now, unless they've one for the day already. Not paid."""
    from app import DailyPlay
    for play in DailyPlay.query.filter_by(visitor=visitor).all() if visitor else ():
        if not _theirs(play.day, user, None):
            play.user_id, play.visitor = user.id, None
