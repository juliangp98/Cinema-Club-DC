"""The puzzles: one a day, the same for everybody, and more of any of them whenever somebody likes; with an account or
without, on the site and in Discord. One game a day, so there's one thing to talk about and not seven; which one is the club's
choice (rotation.py): each on its own weekday, or shuffled.

Each game's a module with the same few functions, so a new one needs only itself and a line in GAMES:

  LABEL, BLURB
  make(day, rng, avoid)         a puzzle, answers and all, as JSON; None if it can't be made. `avoid`: what about() said lately
  about(state)                  what it's about, so the next ones aren't
  begin(now)                    what somebody's done with it, before they've done anything
  catch_up(state, mine, now)    whether it's over (and what the clock did meanwhile)
  act(state, mine, move, now)   one move: (why it isn't one, or None; whether it's over)
  view(state, mine, over, now)  what they see: never an answer before it's theirs to see
  kernels, score, said          what it pays (0 to 5), how it ranks, and how it went in words that give nothing away
  picture(state, mine), drawn(state, code)   for Discord: a word for what to draw, and what that is (poll_sheets.of_puzzle)

The day's (Puzzle.day) is made the day before and played once. The rest are a stock everybody draws from (stock): making one
can take a few seconds and TMDB, so there are always some ready that somebody hasn't had, and yesterday's join them. Nobody
gets one twice. In the middle of one they can have a new one instead: the old one's over, for nothing.

A member's puzzle pays kernels once, in the club they played it in: the day's up to 5, and all the others together 5 a day,
like any game. Somebody who finishes one first and signs in after keeps the result, and isn't paid for it."""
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
import should_count
import places
import rotation
import share_lines
import timeline

GAMES = {'deep_cuts': deep_cuts, 'four_reels': four_reels, 'run': daily_run, 'grid': grid, 'connect': connect, 'marquee': marquee, 'timeline': timeline}
MOST_KERNELS = 5                    # from the day's; and in a day from all the others
AGAIN_AFTER = timedelta(days=60)    # before the day's may be about the same people or things
APART = 12                          # and the others, from the latest this many of the game
KEEP, VISITORS_FOR = timedelta(days=90), timedelta(days=3)
STOCK, UNSEEN, A_TURN = 12, 4, 6    # of each game ready for any time; that somebody who's been playing hasn't had; and made in one go, at most
ENOUGH_PLAYED = 5                   # others who've finished, before how you did beside them says anything
GONE = "There's no puzzle today. There'll be one tomorrow."
OUT = "That's every one of these there is right now. There are new ones every day."
MADE_AN_HOUR = 20                   # for one member who's had all there are, while they wait
TRY_AGAIN = 600                     # seconds before one that couldn't be made is tried again: it goes through the whole catalog
_failed = {}                        # {(a day, a game), or a game for the stock: when it was last tried, while there's none}
_making = set()                     # {(a day, a game)}: being made right now
NO_PUZZLE = 'no_puzzle:'            # BotSetting: a day's games that couldn't be made


def today(group=None):
    return places.club_now(group).date()


# ─── The day's ────────────────────────────────────────────────────────────────

def _of(day, kind):
    from app import Puzzle
    return Puzzle.query.filter_by(day=day, kind=kind).first()


def _make(kind, day, rng, avoid):
    """A game's puzzle, or None; what went wrong is in the log."""
    from app import db
    db.session.commit()                                        # nothing's held open while films are looked up
    try:
        return GAMES[kind].make(day, rng, avoid)
    except Exception as e:
        db.session.rollback()
        print(f'Puzzles: no {kind} for {day}: {type(e).__name__}: {e}', flush=True)
        return None


def _gone(day):
    """The games that couldn't be made for a day, and gave way to another: they don't come back in the middle of it."""
    from app import BotSetting, db
    row = db.session.get(BotSetting, f'{NO_PUZZLE}{day.isoformat()}', populate_existing=True)
    return row.value.split(',') if row and row.value else []


def _give_way(day, kinds):
    from app import BotSetting, db
    db.session.merge(BotSetting(key=f'{NO_PUZZLE}{day.isoformat()}', value=','.join([*_gone(day), *kinds])))
    db.session.commit()


def _days(group, day=None):
    """A club's puzzle for today (or `day`), if it's been made: nobody's page waits for it."""
    day = day or today(group)
    gone = _gone(day)
    return _of(day, next((k for k in rotation.turns(group, day) if k not in gone), ''))


def puzzle(day, group=None):
    """A club's puzzle for a day, or (None) anybody's without one, made now if it hasn't been: the game whose turn it is
    (rotation.py), the same one in every club that has that game that day. None: nothing can be made (a new site, before the
    films are looked up), or it's being made this minute."""
    gone, not_these = _gone(day), []
    for kind in rotation.turns(group, day):
        if kind in gone:
            continue
        if (day, kind) in _making:
            return None
        row = _of(day, kind) or _make_for(day, kind)
        if row:
            if not_these:                                      # one that can't be made today gives way to one that can
                _give_way(day, not_these)
            return row
        not_these.append(kind)
    return None


def _make_for(day, kind):
    from sqlalchemy.exc import IntegrityError
    from app import db, Puzzle
    if time.monotonic() - _failed.get((day, kind), -TRY_AGAIN) < TRY_AGAIN:
        return None
    _making.add((day, kind))                                   # until it's there, whoever else asks doesn't make it too
    try:
        lately = Puzzle.query.filter(Puzzle.day >= day - AGAIN_AFTER, Puzzle.day < day, Puzzle.kind == kind).all()
        state = _make(kind, day, random.Random(f'{day.isoformat()}:{kind}'), {x for p in lately for x in GAMES[kind].about(json.loads(p.state_json))})
        if not state:
            _failed[day, kind] = time.monotonic()
            return None
        db.session.add(Puzzle(day=day, kind=kind, state_json=json.dumps(state, ensure_ascii=False)))
        try:
            db.session.commit()
        except IntegrityError:                                 # the other process was asked at the same moment
            db.session.rollback()
        return _of(day, kind)
    finally:
        _making.discard((day, kind))


# ─── The others ───────────────────────────────────────────────────────────────

def _ready(kind):
    """The puzzles of a game that anybody may have any time: the stock, and the days' once nobody's still playing them."""
    from app import db, Puzzle
    return Puzzle.query.filter(Puzzle.kind == kind, db.or_(Puzzle.day.is_(None), Puzzle.day < today() - timedelta(days=1)))


def _one_more(kind):
    """Another for the stock, or None."""
    from app import db, Puzzle
    if time.monotonic() - _failed.get(kind, -TRY_AGAIN) < TRY_AGAIN:
        return None
    lately = Puzzle.query.filter_by(kind=kind).order_by(Puzzle.id.desc()).limit(APART).all()
    state = _make(kind, today(), random.Random(), {x for p in lately for x in GAMES[kind].about(json.loads(p.state_json))})
    if not state:
        _failed[kind] = time.monotonic()
        return None
    p = Puzzle(kind=kind, state_json=json.dumps(state, ensure_ascii=False))
    db.session.add(p)
    db.session.commit()
    return p


def _not_had(kind, user, visitor):
    from app import PuzzlePlay, Puzzle
    who = PuzzlePlay.user_id == user.id if user else PuzzlePlay.visitor == visitor
    return _ready(kind).filter(~Puzzle.id.in_(PuzzlePlay.query.with_entities(PuzzlePlay.puzzle_id).filter(who, PuzzlePlay.puzzle_id.isnot(None))))


def _another(kind, user, visitor, group):
    """One they haven't had. If they've had them all, one's made while they wait for a member of a club, so many an hour; anybody
    else's isn't: that's TMDB's time and ours."""
    from app import Puzzle, too_many
    some = _not_had(kind, user, visitor)
    n = some.count()
    return some.order_by(Puzzle.id).offset(random.randrange(n)).first() if n else _one_more(kind) if user and group and not too_many('puzzles made', user.id, MADE_AN_HOUR) else None


def stock():
    """What's ready ahead of time (made_ahead.py): the day's and tomorrow's, so many of each game for any time, and more of one
    that somebody's going through quickly. And what's old goes. How many it made."""
    from app import db, Group, Puzzle, PuzzlePlay
    made = 0
    clubs = [None, *Group.query.filter(Group.puzzle_enabled.is_(True)).order_by(Group.id)]
    for day in (today(), today() + timedelta(days=1)):
        before = Puzzle.query.filter_by(day=day).count()
        for club in clubs:
            puzzle(day, club)
        made += Puzzle.query.filter_by(day=day).count() - before
    for kind in GAMES:
        had = db.session.query(db.func.count(PuzzlePlay.id)).filter(PuzzlePlay.kind == kind, PuzzlePlay.user_id.isnot(None), PuzzlePlay.puzzle_id.isnot(None),
                                                                 db.or_(~PuzzlePlay.daily, PuzzlePlay.day < today() - timedelta(days=1))).group_by(PuzzlePlay.user_id)
        most = max((n for n, in had), default=0)               # whoever's had the most of them
        for _ in range(min(A_TURN, max(STOCK, most and most + UNSEEN) - _ready(kind).count())):
            if not _one_more(kind):
                break
            made += 1
    tidy()
    return made


def tidy():
    from app import AnswerAsk, BotSetting, db, Puzzle, PuzzlePlay
    PuzzlePlay.query.filter(PuzzlePlay.user_id.is_(None), PuzzlePlay.day < today() - VISITORS_FOR).delete(synchronize_session=False)
    old = [i for i, in db.session.query(Puzzle.id).filter(db.func.coalesce(Puzzle.day, db.func.date(Puzzle.created_at)) < today() - KEEP)]
    if old:                                                    # a result outlives its puzzle
        PuzzlePlay.query.filter(PuzzlePlay.puzzle_id.in_(old), PuzzlePlay.status == 'open').update({'status': 'left'}, synchronize_session=False)
        PuzzlePlay.query.filter(PuzzlePlay.puzzle_id.in_(old)).update({'puzzle_id': None}, synchronize_session=False)
        AnswerAsk.query.filter(AnswerAsk.puzzle_id.in_(old), AnswerAsk.ok.is_(None)).delete(synchronize_session=False)
        AnswerAsk.query.filter(AnswerAsk.puzzle_id.in_(old)).update({'puzzle_id': None}, synchronize_session=False)
        Puzzle.query.filter(Puzzle.id.in_(old)).delete(synchronize_session=False)
    BotSetting.query.filter(BotSetting.key.like(f'{NO_PUZZLE}%'), BotSetting.key < f'{NO_PUZZLE}{(today() - timedelta(days=2)).isoformat()}').delete(synchronize_session=False)
    db.session.commit()


# ─── What somebody sees ───────────────────────────────────────────────────────

def _whose(user, visitor):
    return {'user_id': user.id} if user else {'visitor': visitor}


def _theirs(p, user, visitor):
    """What they've done with a puzzle, if they've begun it."""
    from app import PuzzlePlay
    return PuzzlePlay.query.filter_by(puzzle_id=p.id, **_whose(user, visitor)).first() if p and (user or visitor) else None


def _open(kind, user, visitor):
    """The one of a game they're in the middle of, any time."""
    from app import PuzzlePlay
    return PuzzlePlay.query.filter_by(kind=kind, daily=False, status='open', **_whose(user, visitor)).order_by(PuzzlePlay.created_at.desc()).first() if user or visitor else None


def _puzzle(play):
    from app import db, Puzzle
    return db.session.get(Puzzle, play.puzzle_id)


def look(user=None, visitor=None, group=None, game=''):
    """The day's puzzle, or their one of `game`, as somebody sees it: {day (None any time), kind, label, blurb, most: the kernels
    it can pay them, play: None before they've begun, results: once they're done}. None: there isn't one."""
    if not game:
        p = puzzle(today(group), group)
        return p and _seen(p, _theirs(p, user, visitor), user, group)
    if game not in GAMES:
        return None
    play = _open(game, user, visitor)
    return _seen(_puzzle(play) if play else None, play, user, group, game)


def over(user, group, play_id):
    """One of theirs that's done, by its id; or None."""
    from app import db, PuzzlePlay
    play = db.session.get(PuzzlePlay, play_id or '')
    return _seen(_puzzle(play), play, user, group) if play and play.user_id == user.id and play.status == 'done' and play.puzzle_id else None


def _seen(p, play, user, group, kind=None):
    kind = kind or p.kind
    game, daily = GAMES[kind], bool(play.daily if play else p)
    out = {'day': (p.day if p and daily else None) and p.day.isoformat(), 'kind': kind, 'label': game.LABEL, 'blurb': game.BLURB, 'most': _most(user, group, daily), 'play': None, 'results': None}
    if not play:
        return out
    state = json.loads(p.state_json)
    if play.status == 'open':                                  # the clock may have run on
        mine, now = json.loads(play.state_json), datetime.utcnow()
        done = game.catch_up(state, mine, now)
        if done or json.dumps(mine, ensure_ascii=False) != play.state_json:
            _keep(play, game, state, mine, done, group, user)
    mine, done = json.loads(play.state_json), play.status == 'done'
    return {**out, 'play': {'id': play.id, 'turn': _turn(play, mine), 'done': done, 'earned': play.earned, **game.view(state, mine, done, datetime.utcnow()),
                            **({'said': game.said(state, mine), 'worth': game.kernels(state, mine), 'send': _to_send(play, game, state, mine)} if done else {})},
            **({'refused': should_count.shown(game, state, mine, play, done)} if user and group else {}),
            'results': (_results(play, game, state, user, group) if play.daily else {'everyone': None, 'club': [], 'streak': None}) if done else None}


def _to_send(play, game, state, mine):
    return share_lines.puzzle(play.kind, game.LABEL, state, mine, game.said(state, mine), play.day if play.daily else None)


def _turn(play, mine):
    """Where they are in which one, so a second press of the same button, or one from last week, is seen for what it is."""
    import hashlib
    return hashlib.sha256(f'{play.id}{json.dumps(mine, sort_keys=True)}'.encode()).hexdigest()[:8]


def anytime(user=None, visitor=None, group=None):
    """[{kind, label, blurb, open (they're in the middle of one)}]: the games there are any time."""
    from app import PuzzlePlay
    begun = {k for k, in PuzzlePlay.query.with_entities(PuzzlePlay.kind).filter_by(daily=False, status='open', **_whose(user, visitor))} if user or visitor else set()
    return [{'kind': k, 'label': g.LABEL, 'blurb': g.BLURB, 'open': k in begun} for k, g in GAMES.items()]


TYPED = ('deep_cuts', 'grid', 'marquee')      # the games a title's typed in


def typing(user, group):
    """[{game ('': the day's), kind, label, turn, clock (there's a time on it), x (what the title's for: 's' solves the marquee),
    squares: [{n, label}] of the grid that are empty}]: what a title typed by itself could be for, right now (/play answer:)."""
    p, out = _days(group), []
    for play in [_theirs(p, user, None) if p and p.kind in TYPED else None, *(_open(k, user, None) for k in TYPED)]:
        now = play and play.status == 'open' and _seen(_puzzle(play), play, user, group)['play']
        if not now or now['done'] or play.kind == 'deep_cuts' and not now['question']:
            continue
        squares = [{'n': c['n'], 'label': f"{c['n'] + 1}. {now['rows'][c['n'] // 3]['name']}, {now['cols'][c['n'] % 3]}"} for c in now['cells'] if not c['film']] if play.kind == 'grid' else []
        out.append({'game': '' if play.daily else play.kind, 'kind': play.kind, 'label': GAMES[play.kind].LABEL, 'turn': now['turn'], 'clock': play.kind == 'deep_cuts',
                    'x': 's' if play.kind == 'marquee' else '', 'squares': squares})
    return out


def ask(user, group, play_id, n):
    """One it wouldn't take should count, they say (should_count.send). What they see now."""
    from app import db, PuzzlePlay
    should_count.send(user, play_id, n)
    play = db.session.get(PuzzlePlay, play_id)
    return _seen(_puzzle(play), play, user, group)


def sheet(play_id):
    """The address of the picture of where somebody is, for Discord, or None."""
    import poll_sheets
    from app import db, PuzzlePlay
    play = db.session.get(PuzzlePlay, play_id or '')
    p = play and play.puzzle_id and _puzzle(play)
    if not p:
        return None
    game, state = GAMES[p.kind], json.loads(p.state_json)
    return poll_sheets.of_puzzle(p.id, game, state, game.picture(state, json.loads(play.state_json)))


def card(group, play_id):
    """How a member's went, for everyone, when they post it: {name, kind, label, day, said, marks}, with nothing given away. None: there's no such one."""
    from app import _active_membership, db, PuzzlePlay, User
    play = db.session.get(PuzzlePlay, play_id or '')
    user = play and play.user_id and db.session.get(User, play.user_id)
    if not user or play.status != 'done' or not play.puzzle_id or not _active_membership(user, group.id):
        return None
    game, state, mine = GAMES[play.kind], json.loads(_puzzle(play).state_json), json.loads(play.state_json)
    return {'name': user.name, 'kind': play.kind, 'label': game.LABEL, 'day': play.day.isoformat() if play.daily else None,
            'said': game.said(state, mine), 'marks': _to_send(play, game, state, mine)['marks']}


# ─── Playing ──────────────────────────────────────────────────────────────────

def _begin(p, daily, user, visitor, group, source):
    """Their go at a puzzle; the one they've begun, if they pressed twice."""
    from sqlalchemy.exc import IntegrityError
    from app import db, PuzzlePlay
    play = PuzzlePlay(id=secrets.token_urlsafe(12), puzzle_id=p.id, day=p.day if daily else today(group), daily=daily, kind=p.kind, group_id=group.id if group else None,
                      state_json=json.dumps(GAMES[p.kind].begin(datetime.utcnow())), source=source, **_whose(user, visitor))
    db.session.add(play)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return _theirs(p, user, visitor)
    _count('started', user)
    return play


def move(data, user=None, visitor=None, group=None, source='site'):
    """One move in the day's puzzle or, {game}, in theirs of that game: {start: true} begins it or goes on with it, {new: true}
    leaves it for another (any time only), and the rest are the game's own. Returns (what they see now, why not)."""
    import quizzes
    import sent_once
    import visitors
    from app import db
    kind = str(data.get('game') or '')
    if kind and kind not in GAMES:
        return None, "There's no such game."
    begins = bool(data.get('start') or data.get('new'))
    if kind:
        play, p = _open(kind, user, visitor), None
        if play and data.get('new'):
            p = _another(kind, user, visitor, group) if user or visitors.begun_today() < visitors.A_DAY else None
            if not p:                                          # they keep the one they have
                return None, OUT
            play.status = 'left'
            db.session.commit()
            play = None
        if not play and not begins:
            return None, 'That one is over. Start another.'
    else:
        p = puzzle(today(group), group)
        if not p:
            return None, GONE
        if data.get('day') not in (None, p.day.isoformat()):
            return None, 'That was another day’s puzzle. Today’s is here now.'
        play = _theirs(p, user, visitor)
    if not play:
        if not user and visitors.begun_today() >= visitors.A_DAY:
            return None, visitors.FULL
        p = p or _another(kind, user, visitor, group)
        if not p:
            return None, OUT
        if kind:
            sent_once.one_at_a_time()                          # two presses at once are one new puzzle, and not two
            play = _open(kind, user, visitor)
        play = play or _begin(p, not kind, user, visitor, group, source)
    p = _puzzle(play)
    if begins or play.status == 'done':
        db.session.commit()
        return _seen(p, play, user, group), None
    game, state, mine, now = GAMES[p.kind], json.loads(p.state_json), json.loads(play.state_json), datetime.utcnow()
    if data.get('turn') not in (None, _turn(play, mine)):
        return None, quizzes.STALE
    done, err = game.catch_up(state, mine, now), None
    if not done:
        err, done = game.act(state, mine, {**data, 'source': source}, now)
    if not _keep(play, game, state, mine, done, group, user):
        return None, quizzes.STALE
    return (None, err) if err else (_seen(p, play, user, group), None)


def _keep(play, game, state, mine, done, group, user):
    """What they've done, and once it's over what it came to. False: another press got there first, so this one never was
    (two sent at once can't be two guesses for the price of one, or two pays)."""
    import sent_once
    from app import db, PuzzlePlay
    now = {'state_json': json.dumps(mine, ensure_ascii=False)}
    if done:
        sent_once.one_at_a_time()                              # what's left to earn today is counted once at a time
        now.update(status='done', score=game.score(state, mine), finished_at=datetime.utcnow())
        if not play.daily:
            now.update(day=today(group))                       # it counts on the day it's finished, whichever it was begun
        if _pays(user, group):
            now.update(group_id=group.id, earned=min(_most(user, group, play.daily), game.kernels(state, mine)))
    kept = PuzzlePlay.query.filter_by(id=play.id, status='open', state_json=play.state_json).update(now, synchronize_session=False)
    db.session.commit()
    db.session.refresh(play)
    if kept and done:
        _count('finished', user)
    return bool(kept)


def _pays(user, group):
    """Whether they're worth kernels to them: to a club's members, but for whoever's read-only."""
    from app import only_looks_on
    return bool(user and group and group.puzzle_enabled and not only_looks_on(user, group.id))


def _most(user, group, daily):
    """The kernels one can pay them now: the day's its own, and the others what's left of theirs today."""
    from app import db, PuzzlePlay
    if not _pays(user, group):
        return 0
    had = 0 if daily else db.session.query(db.func.sum(PuzzlePlay.earned)).filter_by(user_id=user.id, group_id=group.id, daily=False, day=today(group)).scalar() or 0
    return max(0, MOST_KERNELS - had)


def _count(what, user):
    """How much visitors play, with their other games (visitors.py)."""
    if not user:
        import visitors
        from app import db
        visitors._count(visitors.today(), 'puzzles', what)
        db.session.commit()


# ─── How everybody did ────────────────────────────────────────────────────────

def _results(play, game, state, user, group):
    """{everyone: {others, beat (how many in a hundred of them you did better than)}, or None while it's hardly anybody;
    club: [{user, said, you}], its members who've finished, best first; streak}: the day's puzzle is for comparing."""
    from app import PuzzlePlay, active_members, only_looks_on
    done = PuzzlePlay.query.filter_by(puzzle_id=play.puzzle_id, daily=True, status='done')
    others = [r.score for r in done.filter(PuzzlePlay.id != play.id)]
    everyone = {'others': len(others), 'beat': round(100 * sum(s < play.score for s in others) / len(others))} if len(others) >= ENOUGH_PLAYED else None
    club = []
    if group and user and not only_looks_on(user, group.id):
        members = {m.user_id: m.user for m in active_members(group.id) if m.user}
        for r in sorted(done.filter(PuzzlePlay.user_id.in_(list(members))), key=lambda r: (-(r.score or 0), r.finished_at or datetime.max)):
            club.append({'user': members[r.user_id].public_dict(), 'said': game.said(state, json.loads(r.state_json)), 'you': r.user_id == user.id})
    return {'everyone': everyone, 'club': club, 'streak': streak(user, play.day) if user else None}


def streak(user, day):
    """Days in a row they've finished the day's, up to `day`."""
    from app import PuzzlePlay
    days = {d for d, in PuzzlePlay.query.with_entities(PuzzlePlay.day).filter(PuzzlePlay.user_id == user.id, PuzzlePlay.daily, PuzzlePlay.status == 'done', PuzzlePlay.day <= day)}
    n = 0
    while day - timedelta(days=n) in days:
        n += 1
    return n


def of_day(group, day):
    """{label, blurb} of a day's puzzle, for the question of the day's post. None: the club has them off, or it isn't made."""
    p = _days(group, day) if group.puzzle_enabled else None
    return p and {'label': GAMES[p.kind].LABEL, 'blurb': GAMES[p.kind].BLURB}


def waiting(user, group):
    """For Play's list of what's waiting: {label, done, begun} of today's, or None where there isn't one (yet: nobody's feed
    waits while it's made)."""
    p = _days(group) if group.puzzle_enabled else None
    play = p and _theirs(p, user, None)
    return p and {'label': GAMES[p.kind].LABEL, 'done': bool(play and play.status == 'done'), 'begun': bool(play)}


def left_today(user, group):
    """(the kernels today's can still pay them here, and the others)."""
    now = waiting(user, group)
    return MOST_KERNELS if now and not now['done'] and _pays(user, group) else 0, _most(user, group, False)


def kernels_for(user_ids, group_id=None, since=None):
    """{uid: kernels from the puzzles}."""
    from app import db, PuzzlePlay
    q = db.session.query(PuzzlePlay.user_id, db.func.sum(PuzzlePlay.earned)).filter(PuzzlePlay.user_id.in_(list(user_ids or [0])))
    if group_id:
        q = q.filter(PuzzlePlay.group_id == group_id)
    if since:
        q = q.filter(PuzzlePlay.day >= since.date())
    return {uid: int(n or 0) for uid, n in q.group_by(PuzzlePlay.user_id)}


def claim(user, visitor):
    """Somebody who played before signing in: what they did is theirs now, unless they've played the same one already. Not paid."""
    from app import PuzzlePlay
    if not visitor:
        return
    had = {i for i, in PuzzlePlay.query.with_entities(PuzzlePlay.puzzle_id).filter_by(user_id=user.id)}
    for play in PuzzlePlay.query.filter_by(visitor=visitor):
        if play.puzzle_id not in had:
            play.user_id, play.visitor = user.id, None


# ─── A title, as they type ────────────────────────────────────────────────────

LETTERS, OFFERED, AN_HOUR = 2, 8, 900      # typed before anything's offered; offered; and looks at TMDB, from one member or one place
ASKED = 3000                               # and lists asked for in that hour, whatever they come from
_shelf = {'of': None, 'films': ()}         # the well-known films by their titles as they're compared, best known first: read again as they change


def _known():
    from answers import norm
    from app import db, PoolFilm
    of = tuple(db.session.query(db.func.count(PoolFilm.tmdb_id), db.func.sum(PoolFilm.tmdb_id), db.func.sum(PoolFilm.vote_count)).one())
    if _shelf['of'] != of:
        rows = db.session.query(PoolFilm.tmdb_id, PoolFilm.title, PoolFilm.year, PoolFilm.poster_url).order_by(PoolFilm.vote_count.desc())
        _shelf.update(of=of, films=[(f' {norm(title)}', i, title, year, poster) for i, title, year, poster in rows])
    return _shelf['films']


def titles(typed, who):
    """[{id, title, year, poster_url}]: the films somebody may be typing, for a list under the box: the well-known ones that start
    that way, or have it in them, and then whatever else TMDB finds. It knows nothing of the puzzle, so it can't give anything
    away. `who`: them, or where they are."""
    import app
    from answers import norm
    typed = ' '.join((typed or '').split())[:80]
    said = norm(typed)
    if len(typed) < LETTERS or not said or app.too_many('titles asked for', who, ASKED):
        return []
    ours = []
    for words, i, title, year, poster in _known():
        at = words.find(f' {said}')
        if at >= 0:
            ours.append((at > 0, {'id': i, 'title': title, 'year': year, 'poster_url': poster}))
    found = [f for _, f in sorted(ours, key=lambda x: x[0])][:OFFERED - 2]         # (some room for the ones hardly anybody knows)
    for r in app.tmdb_matches(typed, who, 'titles typed', AN_HOUR) or []:
        if r.get('title') and r['tmdb_id'] not in {f['id'] for f in found}:
            found.append({'id': r['tmdb_id'], **{k: r.get(k) for k in ('title', 'year', 'poster_url')}})
    return found[:OFFERED]
