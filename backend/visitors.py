"""The film games for anybody, with no account: Higher or lower, Who said it, Name the film and anytime trivia, on the
site's Play page. Kernels, records and everything a club does stay with its members (quizzes.py, trivia.py).

Everybody gets the same rounds: a game's first of the day is one round, made the first time somebody asks and kept
(SharedRound), its second another. So a visitor costs a small read: nothing's drawn from the catalog again, and a still is
one picture for all of them, which Cloudflare holds on to. What each has done with it is a row of their own (VisitorRound).

A visitor is a random number in their browser's session, or their account if they've one and no club. It isn't tied to an
address or a name, and all of it goes after KEEP days. What's left is how many rounds were begun and finished (VisitorCount).
OPEN_GAMES=off in the environment closes them."""
import json
import os
import random
import secrets
import time
from datetime import datetime, timedelta

import places
import question_kinds
import questions
import quizzes
import share_lines
import trivia

GAMES = ('higher_lower', 'who_said', 'still', 'trivia')
TRIVIA = {'label': 'Trivia', 'blurb': 'Questions about films, as many as you like: posters, faces, plots and lines.'}
MOST = 30                           # rounds of a game a day, each way of playing it
RUN = 40                            # films in a run of Higher or lower: getting them all right is the end of it
KEEP = timedelta(days=3)
WAYS_FOR = 600                      # seconds the ways to play a game are remembered
LIMIT = 600                         # starts and answers an hour from one place
A_DAY = 5000                        # rounds begun, by everybody: past it something's wrong, or we've become famous
CLOSED = 'The games are only open to club members right now.'
FULL = "That's all the rounds this site can take today. They're back tomorrow."


class Everyone:
    """What the games ask of a club, for no club: the well-known films, the classic quotes, the first city's clock."""
    id, city, theatres, trivia_source, quizzes_json = None, None, '', 'tmdb', '{}'


def open_():
    return os.environ.get('OPEN_GAMES', '').strip().lower() not in ('off', '0', 'no', 'false')


def today():
    return places.today_in()


_modes = {}                         # {game: (when, its ways)}: counting them goes through the whole catalog


def modes(kind):
    """[{value, label}]: the ways to play it, the usual one first."""
    if _modes.get(kind, (0,))[0] < time.monotonic() - WAYS_FOR or kind not in _modes:
        _modes[kind] = time.monotonic(), _ways(kind)
    return _modes[kind][1]


def _ways(kind):
    if kind == 'trivia':
        return [{'value': '', 'label': 'Any level'}, *({'value': lv, 'label': lv.capitalize()} for lv in trivia.LEVELS)]
    return quizzes.modes(Everyone, kind)


# ─── The rounds everybody gets ────────────────────────────────────────────────

def _about(state):
    """What a round's about (its film, its quote), so the next few aren't."""
    made = state.get('made') or {}
    return {x for x in ((state.get('film') or {}).get('key'), state.get('quote'), made.get('ref')) if x}


def _make(kind, mode, day, n, avoid):
    rng = random.Random(f'{day.isoformat()}:{kind}:{mode}:{n}')
    if kind == 'higher_lower':
        chain = quizzes.hl_run(Everyone, rng, mode, avoid, n=RUN)
        return chain and {'chain': chain, 'film': chain[0]}
    if kind == 'trivia':
        made = trivia.make_question(Everyone, day, rng=rng, recent=avoid, lately=[], level=mode or None, where=question_kinds.ANYTIME)
        return made and {'made': made}
    how = {'mode': mode} if mode else {}
    return quizzes.RULES[kind][0](Everyone, rng, avoid=avoid, **how) or quizzes.RULES[kind][0](Everyone, rng, **how)


def _shared(kind, mode, day, n):
    """The day's `n`th round of a game, made now if nobody's got that far. None: there's nothing to make it from."""
    from sqlalchemy.exc import IntegrityError
    from app import db, SharedRound
    find = lambda: SharedRound.query.filter_by(day=day, kind=kind, mode=mode, n=n).first()
    row = find()
    if row:
        return row
    avoid = set().union(*(_about(json.loads(s)) for (s,) in SharedRound.query.with_entities(SharedRound.state_json).filter_by(kind=kind)))
    state = _make(kind, mode, day, n, avoid)
    if not state:
        return None
    db.session.add(SharedRound(day=day, kind=kind, mode=mode, n=n, state_json=json.dumps(state)))
    try:
        db.session.commit()
    except IntegrityError:                                    # somebody else asked at the same moment
        db.session.rollback()
    return find()


CUTS = 40
_cut = {}                           # {(round, step): its picture}, the latest: everybody's asks for the same few


def still_address(shared_id, step):
    import poll_sheets
    name = f'{shared_id}-{step}'
    return f"/api/open/still/{name}-{poll_sheets._sign(f'open-still:{name}')}.jpg"


def still_image(shared_id, step, signed):
    """The day's still at a step, as JPEG bytes. The address is only given out once its step's been reached."""
    import hmac
    import poll_sheets
    from app import db, SharedRound
    if not hmac.compare_digest(poll_sheets._sign(f'open-still:{shared_id}-{step}'), signed):
        return None
    if (shared_id, step) not in _cut:
        row = db.session.get(SharedRound, shared_id)
        state = json.loads(row.state_json) if row and row.kind == 'still' else {}
        cut = quizzes.crop_still(state, step) if state.get('still') and 1 <= step <= quizzes.steps(state) else None
        if cut is None:
            return None
        while len(_cut) >= CUTS:
            _cut.pop(next(iter(_cut)))
        _cut[shared_id, step] = cut
    return _cut[shared_id, step]


# ─── A visitor's own ──────────────────────────────────────────────────────────

def as_dict(r):
    """A round as its player sees it: what quizzes.as_dict gives a member's, with points for kernels."""
    kind, shared, mine = r.kind, json.loads(r.shared.state_json), json.loads(r.state_json)
    done = r.status == 'done'
    out = {'id': r.id, 'visitor': True, 'turn': _turn(mine), 'kind': kind, 'label': _label(kind), 'done': done, 'score': r.score, 'earned': 0,
           'each': 1, 'by_step': kind in quizzes.BY_STEP, 'left_today': None, 'last': mine.get('last'), 'picked': mine.get('picked') if done else None,
           'mode': r.mode, 'mode_label': None if kind == 'trivia' else quizzes.said_mode(kind, {'mode': r.mode})}
    if done:
        out['send'] = share_lines.question(bool((mine.get('last') or {}).get('right')), shared['made'].get('difficulty')) if kind == 'trivia' else \
            share_lines.quiz(kind, out['label'], {**mine, 'mode': r.mode}, r.score, out['mode_label'], quizzes.steps({'mode': r.mode}) if out['by_step'] else 1)
    if kind == 'higher_lower':
        return {**out, **quizzes._hl_view({'mode': r.mode, 'chain': shared['chain'][:mine['at']]}, done)}
    if kind == 'trivia':
        return {**out, **questions.view(shared['made'], done, choice=mine.get('picked')), 'kind': kind}
    state = {**shared, 'step': mine['step']}
    if kind == 'still':
        view = quizzes._still_view(state, done, r.id)
        return {**out, **view, **({'image': still_address(r.shared_id, view['step'])} if 'image' in view else {})}
    return {**out, **quizzes.RULES[kind][2](state, done)}


def _label(kind):
    return TRIVIA['label'] if kind == 'trivia' else quizzes.GAMES[kind][0]


def _turn(mine):
    return f"{mine['at']}-{mine['step']}"


def _open_round(visitor, kind):
    from app import VisitorRound
    return VisitorRound.query.filter_by(visitor=visitor, kind=kind, status='open').order_by(VisitorRound.created_at.desc()).first()


def summary(visitor):
    """The Play page's games, and the round of each they're in the middle of."""
    out = []
    for kind in GAMES if open_() else ():
        r = visitor and _open_round(visitor, kind)
        out.append({'kind': kind, 'label': _label(kind), 'blurb': TRIVIA['blurb'] if kind == 'trivia' else quizzes.GAMES[kind][1],
                    'each': 1, 'by_step': kind in quizzes.BY_STEP, 'modes': modes(kind), 'nothing': None, 'round': as_dict(r) if r else None})
    return out


def start(visitor, kind, mode='', new=False):
    """Their next round of a game, or the one they're in the middle of (unless they want a `new` one). Returns (round, error)."""
    from sqlalchemy.exc import IntegrityError
    from app import db, VisitorRound
    if not open_():
        return None, CLOSED
    if kind not in GAMES:
        return None, "There's no such game."
    was = _open_round(visitor, kind)
    if was and not new:
        return was, None
    if begun_today() >= A_DAY:
        return None, FULL
    day, mode = today(), mode if mode in {m['value'] for m in modes(kind)} else ''
    n = VisitorRound.query.filter_by(visitor=visitor, day=day, kind=kind, mode=mode).count() + 1
    if n > MOST:
        return None, "That's all of today's. There are new ones tomorrow."
    shared = _shared(kind, mode, day, n)
    if not shared:
        return None, "There's nothing to play with yet. Try again later."
    r = VisitorRound(id=secrets.token_urlsafe(12), visitor=visitor, shared_id=shared.id, day=day, kind=kind, mode=mode, n=n,
                     state_json=json.dumps({'at': 2, 'step': 1}))
    db.session.add(r)
    if was:
        was.status = 'done' if kind == 'higher_lower' and was.score else 'left'
    try:
        db.session.flush()
    except IntegrityError:                                    # pressed twice, and the other one was first
        db.session.rollback()
        return _open_round(visitor, kind), None
    _count(day, kind, 'started')
    db.session.commit()
    tidy()
    return r, None


def answer(visitor, round_id, choice, on_turn=None):
    """Answer, or 'more' to see more of a still. Returns (round, error)."""
    from app import db, VisitorRound
    r = db.session.get(VisitorRound, round_id) if isinstance(round_id, str) else None
    if not r or r.visitor != visitor:
        return None, "That round isn't yours."
    if r.status != 'open':
        return None, 'That round is over. Start another.'
    mine = json.loads(r.state_json)
    if on_turn is not None and str(on_turn) != _turn(mine):
        return None, quizzes.STALE
    if choice == 'more':
        if r.kind not in quizzes.BY_STEP or mine['step'] >= quizzes.steps({'mode': r.mode}):
            return None, "That's everything there is to see."
        mine['step'] += 1
        r.state_json = json.dumps(mine)
        db.session.commit()
        return r, None
    shared, over = json.loads(r.shared.state_json), True
    if r.kind == 'trivia':
        choice = questions.read_choice(shared['made'], choice)
        err = questions.refused(shared['made']) if choice is None else None
    else:
        err = quizzes.refuse(r.kind, choice, shared.get('options', ()))
    if err:
        return None, err
    if r.kind == 'higher_lower':
        right = quizzes._hl_right(shared['chain'][:mine['at']], choice)
        over = not right or mine['at'] >= len(shared['chain'])
        mine['at'] += not over
    else:
        right = choice == (shared['made'] if r.kind == 'trivia' else shared)['answer']
    r.score += right and (quizzes.worth(shared, mine['step']) if r.kind in quizzes.BY_STEP else 1)
    mine.update(last={'right': right, 'paid': 0}, picked=choice)
    r.state_json = json.dumps(mine)
    if over:
        r.status = 'done'
        _count(r.day, r.kind, 'finished')
    db.session.commit()
    return r, None


# ─── What's kept ──────────────────────────────────────────────────────────────

def _count(day, kind, what):
    from sqlalchemy.dialects.sqlite import insert
    from app import db, VisitorCount
    t = VisitorCount.__table__
    db.session.execute(insert(t).values(day=day, kind=kind, started=0, finished=0).on_conflict_do_nothing())
    db.session.execute(t.update().where(t.c.day == day, t.c.kind == kind).values({what: t.c[what] + 1}))


def begun_today():
    from app import db, VisitorCount
    return db.session.query(db.func.sum(VisitorCount.started)).filter(VisitorCount.day == today()).scalar() or 0


def played(days=7):
    """{started, finished}: rounds visitors played lately. Nothing about who."""
    from app import db, VisitorCount
    got = db.session.query(db.func.sum(VisitorCount.started), db.func.sum(VisitorCount.finished)).filter(
        VisitorCount.day > today() - timedelta(days=days)).first()
    return {'started': int(got[0] or 0), 'finished': int(got[1] or 0), 'days': days}


_tidied = {'day': None}


def tidy(now=None):
    """Once a day: rounds from before KEEP go, theirs and then the ones they were of."""
    from app import db, SharedRound, VisitorRound
    day = today()
    if _tidied['day'] == day and now is None:
        return
    _tidied['day'] = day
    old = ((now or datetime.combine(day, datetime.min.time())) - KEEP).date()
    VisitorRound.query.filter(VisitorRound.day < old).delete(synchronize_session=False)
    SharedRound.query.filter(SharedRound.day < old).delete(synchronize_session=False)
    db.session.commit()
