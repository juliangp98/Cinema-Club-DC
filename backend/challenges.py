"""Challenges: club members play the same set of a game against each other,
with kernels on the line — and members who aren't playing can back one.

  * A challenge is a set of games the club has on (quiz games, trivia): one
    game for a versus, several for a gauntlet — each picked or random, each
    1–10 questions (higher or lower: one run; a miss ends that game). Plus a
    stake each player puts in the pot (0: for bragging rights), named
    opponents and/or open seats anyone in the club can take, and a deadline.
  * Everyone gets the identical set: each question is made the first time a
    player reaches it (quizzes.RULES / trivia.make_question) and kept, so the
    others get the same one. When there's nothing more to ask in a game, that's
    kept too: it ends there for everyone. 30 seconds a question (QUESTION_SECONDS), two minutes for
    a pair of films to connect (connect.py: up to three pairs, the fewer people the better, then the faster); running
    out counts as a miss. Scored in kernels like the solo game: 1 a right
    call, 3/2/1 by how much of a still or the reviews you needed, trivia by
    difficulty. They decide the winner; the pot (and backing) is what changes
    hands — scoring alone doesn't add to anyone's total.
  * Scores show as each player finishes (`reveal` live) or only once everyone
    has (sealed) — the creator's choice, like a poll's answers.
  * Decided when every player has played (and nobody's left to answer an
    invite or take a seat), when the creator ends it after everyone in has
    played, or at the deadline: anyone who accepted and didn't play scores 0.
    One game: the top score takes the pot (a tie splits it; an odd kernel
    goes to the first to finish; two who connected films equally well: the faster). A gauntlet: each game's top scorer wins
    that game; most games won takes it, then kernels scored, then the least
    time. Fewer than two players in, or nobody played: cancelled, nothing changes.
  * Backing (club-visible challenges, if the club allows it): back one player
    with 1–MAX_BET kernels until the first player finishes. Whoever backed
    the winner splits the backing pot by what they put in; if nobody did,
    everyone gets theirs back.
  * Kernels: the "challenges" part of everyone's total (kernels.py), from
    `net` once decided. Stakes and bets on open challenges are "on the line"
    — you can only put in what you have.

Rivalries: each member's challenge record (won, lost, streak, tournaments
won) and head-to-head against another member, from decided challenges.

Tournaments (tournaments.py) play each match as a challenge with
tournament_id: both players in from the start, no stake or backing of its
own, one winner (ties go to the faster player, then the higher seed).
"""
import json
import random
import secrets
from datetime import datetime, timedelta

import connect
import places
import share_lines
import stakes
from once import once
from stakes import clear_invite, player, posts_changed, seats_left
from stakes import now as _now

QUESTION_SECONDS = 30
GRACE_SECONDS = 3            # the network's share of them
CONNECT = 'connect'          # Connect two films, one of the puzzles: moves until it's done, not one answer
PAIR_SECONDS, PAIRS = 120, 3 # for a pair of films, and how many a game of it can have
MAX_PLAYERS = 8
MAX_SEATS = 6
QUESTIONS = (1, 10)          # how many questions a game can have (higher or lower: one run)
MAX_ROUNDS = 6               # games in a gauntlet
HL_CHAIN = 30                # higher or lower: films lined up for a run
DEADLINES = {'hour': 'In an hour', 'tonight': 'Tonight', 'days': 'In 3 days'}
TRIVIA, GAUNTLET = 'Trivia', 'Gauntlet'


# ─── Games ────────────────────────────────────────────────────────────────────

def games(group):
    """[{kind, label}] — the games this club can challenge in: its quiz
    games that are on, trivia if either kind is on, and Connect two films if its puzzles are."""
    import quizzes
    out = [{'kind': k, 'label': g[0]} for k, g in quizzes.GAMES.items() if quizzes.on(group, k)]
    if group.trivia_enabled or group.trivia_anytime or group.lobby:
        out.append({'kind': 'trivia', 'label': TRIVIA})
    if group.puzzle_enabled or group.lobby:
        out.append({'kind': CONNECT, 'label': connect.LABEL})
    return out


def seconds(kind):
    """How long there is for a question of it."""
    return PAIR_SECONDS if kind == CONNECT else QUESTION_SECONDS


def versus(group):
    """[{value, label}] — what you can pick for a challenge or a tournament: those, a random one, or a gauntlet."""
    on = [{'value': g['kind'], 'label': g['label']} for g in games(group)]
    return on + [{'value': 'random', 'label': 'A random game'}, {'value': 'gauntlet', 'label': GAUNTLET}] if on else []


def label(kind):
    """A game's name: 'Who said it', 'Trivia', 'Gauntlet', or 'Random' (a tournament draws it for each match)."""
    import quizzes
    return {'gauntlet': GAUNTLET, 'trivia': TRIVIA, CONNECT: connect.LABEL, 'random': 'Random'}.get(kind) or quizzes.GAMES[kind][0]


def _state(ch):
    return json.loads(ch.state_json or '{}')


def _progress(p):
    return json.loads(p.progress_json or '{}')


def _deadline(group, key, now=None):
    now = now or _now()
    if key == 'hour':
        return now + timedelta(hours=1)
    if key == 'days':
        return now + timedelta(days=3)
    city = places.club_city(group)                        # tonight: the club's midnight (at least an hour away)
    local = places.from_utc(now, city)
    midnight = places.to_utc(datetime.combine(local.date() + timedelta(days=1), datetime.min.time()), city)
    return max(midnight, now + timedelta(hours=1))


# ─── Rounds and their questions: the same for everyone ────────────────────────

def rounds(ch):
    """[{kind, questions}] — the games in order (one: a versus; more: a gauntlet)."""
    return _state(ch).get('rounds') or [{'kind': ch.kind, 'questions': ch.questions}]


def _hl_chain(group, rng):
    import quizzes
    films = quizzes._hl_films(group)
    if len(films) < 2:
        return None
    chain, seen = [rng.choice(films)], set()
    seen.add(chain[0].key)
    while len(chain) < HL_CHAIN:
        nxt = quizzes._next_film(rng, films, {'year': chain[-1].year}, seen)
        if not nxt:
            break
        chain.append(nxt)
        seen.add(nxt.key)
    return [quizzes._brief(f) for f in chain] if len(chain) >= 2 else None


def _keys(q):
    """What a question was about: its film, its quote (trivia and Who said it ask from the same ones), or its two films."""
    if 'way' in q:
        return set(connect.about(q))
    return {q.get('ref'), q.get('quote'), (q.get('film') or {}).get('key')} - {None}


LINES = {'trivia', 'who_said'}


def _made(state, r):
    return state.get('sets', {}).get(str(r), [])


def made(ch, r, i):
    """Question `i` of game `r`, if somebody's got to it."""
    return next(iter(_made(_state(ch), r)[i:]), None)


def _make(ch, group, r, i):
    """Question `i` of round `r`, made fresh (not yet saved) — nothing the
    challenge has already asked in that game, and no quote it has asked in any."""
    import question_kinds
    import quizzes
    import trivia
    kind = rounds(ch)[r]['kind']
    state = _state(ch)
    used = {key for rr, rd in enumerate(rounds(ch)) if rd['kind'] == kind or {rd['kind'], kind} <= LINES
            for q in _made(state, rr) for key in _keys(q)}
    rng = random.Random(f'{ch.id}:{r}:{i}:{secrets.token_hex(4)}')
    if kind == 'trivia':
        lately = [(q['kind'], False) for rr, rd in enumerate(rounds(ch)) if rd['kind'] == kind for q in _made(state, rr)]
        return trivia.make_question(group, places.today_in(places.club_city(group)), rng=rng, recent=used,
                                    lately=lately[::-1][:trivia.APART], where=question_kinds.CHALLENGE)
    if kind == CONNECT:
        return connect.make(None, rng, used)
    # Whoever takes an open seat later may have written a puzzle: none of the members' own until everyone's known.
    known = kind == 'reviews' or not seats_left(ch)
    how = {'players': {p.user_id for p in ch.players}} if kind in quizzes.BY_MEMBERS and known else {}
    return quizzes.RULES[kind][0](group, rng, avoid=used, **how) or quizzes.RULES[kind][0](group, rng, **how)


def question(ch, r, i):
    """Question `i` of round `r`: the one already made, or made now and kept —
    if two players get there at once, the first one saved is everyone's. None
    when there's nothing left to ask, which is kept as well (`ended`): TMDB coming
    back a minute later mustn't give the next player questions this one never had."""
    from app import db, Group
    if rounds(ch)[r]['kind'] == 'higher_lower':
        return {'i': i}
    old = ch.state_json                                       # before _make, which can let another player's question in
    state = json.loads(old or '{}')
    have = _made(state, r)
    if i < len(have):
        return have[i]
    if str(r) in state.get('ended', {}):
        return None
    made = _make(ch, db.session.get(Group, ch.group_id), r, i)
    new = json.dumps({**state, 'sets': {**state.get('sets', {}), str(r): [*have, made]}} if made else
                     {**state, 'ended': {**state.get('ended', {}), str(r): i}})
    done = db.session.execute(db.text('UPDATE challenge SET state_json = :new WHERE id = :id AND state_json = :old'),
                              {'new': new, 'old': old, 'id': ch.id}).rowcount
    db.session.commit()
    db.session.refresh(ch)
    return question(ch, r, i) if not done else made or None


# ─── What a player sees ───────────────────────────────────────────────────────

def _points(kind, q, step, play=None):
    import quizzes
    import trivia
    if kind == CONNECT:
        return connect.kernels(q, play)
    if kind == 'trivia':
        return trivia.worth('daily', q.get('difficulty'))
    return quizzes.STEP_PAY[step] if kind in quizzes.BY_STEP else 1


def _round_len(ch, r):
    rd = rounds(ch)[r]
    if rd['kind'] == 'higher_lower':
        return len(_state(ch).get('chains', {}).get(str(r), [])) - 1
    return _state(ch).get('ended', {}).get(str(r), rd['questions'])


def round_points(p):
    """{round: kernels scored} from a player's answers."""
    out = {}
    for a in _progress(p).get('answers', []):
        out[a.get('r', 0)] = out.get(a.get('r', 0), 0) + a['points']
    return out


def _view(ch, p, r, i, q, step, answered, last, play=None):
    """Question `i` of round `r`, shaped like a solo round (quizzes.as_dict), so
    the site's and the bot's round displays show it as they are."""
    import poll_sheets
    import questions
    import quizzes
    kind = rounds(ch)[r]['kind']
    out = {'id': ch.id, 'challenge': True, 'kind': kind, 'label': label(kind), 'done': answered,
           'turn': f'{r}-{i}-{step}', 'round': r, 'rounds': len(rounds(ch)), 'q': i, 'of': _round_len(ch, r), 'score': p.score,
           'round_score': round_points(p).get(r, 0), 'last': last, 'each': 1,
           'by_step': kind in quizzes.BY_STEP, 'left_today': None, 'seconds': seconds(kind),
           'picked': last.get('choice') if answered and last else None}
    if kind == 'higher_lower':
        chain = _state(ch)['chains'][str(r)]
        nxt = chain[i + 1]
        return {**out, 'current': chain[i], 'next': {**nxt, 'year': nxt['year'] if answered else None},
                'history': chain[:i]}
    if kind == CONNECT:
        return {**out, 'play': connect.view(q, play, answered, _now()), 'sheet': poll_sheets.of_duel(ch.id, r, i, q, connect.picture(q, play))}
    if kind == 'trivia':
        asked = questions.view(q, answered, out['picked'])
        return {**out, **asked, 'kind': kind, 'worth': _points(kind, q, 1), 'sheet': poll_sheets.of_trivia(f'c{ch.id}.{r}.{i}', asked)}
    view = quizzes.RULES[kind][2]
    shown = {**q, 'step': step}
    out.update(view(shown, answered, None) if kind in quizzes.BY_STEP else view(shown, answered))
    if kind == 'still':
        token = _progress(p).get('tokens', {}).get(f'{r}:{i}', '')
        out['image'] = f"/api/challenges/still/{p.id}/{r}/{i}/{token}-{out['step']}.jpg"
    return out


def _next_round(p, prog):
    from app import db
    prog.update(r=prog.get('r', 0) + 1, i=0, step=1, shown_at=None, play=None)
    p.progress_json = json.dumps(prog)
    db.session.commit()


def current(ch, p, now=None):
    """The player's question now (starting its 30 seconds the first time it's
    shown), or None once they've finished. Questions whose time ran out while
    they were away count as misses; a game with nothing left to ask moves on."""
    from app import db
    now = now or _now()
    while p.status == 'accepted':
        prog = _progress(p)
        r, i = prog.get('r', 0), prog.get('i', 0)
        if r >= len(rounds(ch)):
            _finish(ch, p, now)
            break
        if i >= _round_len(ch, r):
            _next_round(p, prog)
            continue
        q = question(ch, r, i)
        if q is None:                                          # nothing left to ask in this game: on to the next
            _next_round(p, prog)
            continue
        if not prog.get('shown_at'):
            prog['shown_at'] = now.isoformat()
            prog.setdefault('step', 1)
            if rounds(ch)[r]['kind'] == CONNECT:
                prog['play'] = connect.begin(now)
            if rounds(ch)[r]['kind'] == 'still':
                prog.setdefault('tokens', {})[f'{r}:{i}'] = secrets.token_hex(8)
            p.progress_json = json.dumps(prog)
            db.session.commit()
        if _expired(prog, now, rounds(ch)[r]['kind']):
            _record(ch, p, prog, q, None, now, timeout=True)
            continue
        last = (prog.get('answers') or [None])[-1]
        view = _view(ch, p, r, i, q, prog.get('step', 1), False, last, prog.get('play'))
        ends = datetime.fromisoformat(prog['shown_at']) + timedelta(seconds=view['seconds'])
        view['ends_at'] = ends.isoformat() + 'Z'
        view['left_ms'] = max(0, int((ends - now).total_seconds() * 1000))      # for a phone whose clock is off
        return view
    return None


def _expired(prog, now, kind):
    shown = prog.get('shown_at')
    return bool(shown) and (now - datetime.fromisoformat(shown)).total_seconds() > seconds(kind) + GRACE_SECONDS


def _record(ch, p, prog, q, choice, now, timeout=False):
    """An answer (or the clock running out) to the player's current question.
    A higher-or-lower miss, or a game's last question, moves on to the next game. Two films to connect: once they're
    done with them, one way or the other."""
    from app import db
    r, i, step = prog.get('r', 0), prog.get('i', 0), prog.get('step', 1)
    kind, play = rounds(ch)[r]['kind'], prog.get('play')
    if kind == CONNECT:
        right = not timeout and connect.kernels(q, play) > 0
    elif kind == 'higher_lower':
        chain = _state(ch)['chains'][str(r)]
        right = not timeout and (choice == 'before') == (chain[i + 1]['year'] < chain[i]['year'])
    else:
        right = not timeout and choice == q['answer']
    points = _points(kind, q, step, play) if right else 0
    shown = datetime.fromisoformat(prog['shown_at']) if prog.get('shown_at') else now
    ms = min(int((now - shown).total_seconds() * 1000), (seconds(kind) + GRACE_SECONDS) * 1000)
    answer = {'r': r, 'q': i, 'choice': choice, 'right': right, 'points': points, 'ms': ms, 'step': step,
              'timeout': timeout, 'paid': points, **({'how': connect.how(play)} if kind == CONNECT and right else {})}
    prog.setdefault('answers', []).append(answer)
    p.score += points
    p.took_ms += ms
    prog.update(i=i + 1, step=1, shown_at=None, play=None)
    if (kind == 'higher_lower' and not right) or prog['i'] >= _round_len(ch, r):
        prog.update(r=r + 1, i=0)
    p.progress_json = json.dumps(prog)
    if prog.get('r', 0) >= len(rounds(ch)):
        _finish(ch, p, now)
    db.session.commit()
    return answer


def answer(ch, p, choice, now=None, on_turn=None):
    """Answer the current question ('more': see more of a still or the
    reviews; in Connect two films, a move: connect.read). `on_turn` is the turn the player was looking at: an answer to one
    they've moved on from is refused. Returns (view of the answered question, error)."""
    import questions
    import quizzes
    from app import db
    now = now or _now()
    if ch.status != 'open' or p.status != 'accepted':
        return None, "You're not playing this challenge right now."
    if current(ch, p, now) is None:                          # also catches a question that ran out
        return None, "You've played all your questions."
    prog = _progress(p)
    r, i = prog.get('r', 0), prog.get('i', 0)
    if on_turn is not None and str(on_turn) != f"{r}-{i}-{prog.get('step', 1)}":
        return None, quizzes.STALE
    kind = rounds(ch)[r]['kind']
    q = question(ch, r, i)
    if kind == CONNECT:
        play = prog['play']
        err, over = connect.act(q, play, connect.read(choice), now)
        if err:
            return None, err
        prog['step'] = prog.get('step', 1) + 1
        if not over:
            p.progress_json = json.dumps(prog)
            db.session.commit()
            return current(ch, p, now), None
        got = _record(ch, p, prog, q, None, now)
        return {**_view(ch, p, r, i, q, 1, True, got, play), 'over': p.status != 'accepted'}, None
    if choice == 'more':
        if kind not in quizzes.BY_STEP or prog.get('step', 1) >= 3:
            return None, "That's everything there is to see."
        prog['step'] = prog.get('step', 1) + 1
        p.progress_json = json.dumps(prog)
        db.session.commit()
        return current(ch, p, now), None
    if kind == 'trivia':
        choice = questions.read_choice(q, choice)
        err = questions.refused(q) if choice is None else None
    else:
        err = quizzes.refuse(kind, choice, q.get('options', ()))
    if err:
        return None, err
    step = prog.get('step', 1)
    late = _expired(prog, now, kind)
    got = _record(ch, p, prog, q, None if late else choice, now, timeout=late)
    shown = _view(ch, p, r, i, q, step, True, got)
    shown['over'] = p.status != 'accepted'
    return shown, None


def _finish(ch, p, now, status='finished'):
    """A player is done: by their last answer, (current()) the clock running out while they were away, or leaving
    ('forfeit'). Two of those can land together: the first counts. If nobody's left to play, that decides it."""
    from app import db, ChallengePlayer
    first = ChallengePlayer.query.filter_by(id=p.id, status='accepted').update(
        {'status': status, 'finished_at': now if status == 'finished' else None}, synchronize_session=False)
    db.session.commit()
    if first:
        posts_changed(ch)
        maybe_settle(ch, now)


# ─── Who can do what ──────────────────────────────────────────────────────────

def started(ch):
    """Someone has seen a question."""
    return any(_progress(p).get('shown_at') or _progress(p).get('answers') for p in ch.players)


def left_club(user, group_id):
    """They're out of the club, by their choice or an admin's: what they were playing there is forfeited now,
    not at the deadline (its page is closed to them, and the others would be waiting for nobody), and
    invites they hadn't answered are declined. Everyone's kernels end up as if they'd never played."""
    from app import Challenge, ChallengePlayer, Tournament, TournamentPlayer, each_due
    import tournaments
    each_due(Challenge.query.join(ChallengePlayer).filter(
        Challenge.group_id == group_id, Challenge.status == 'open', ChallengePlayer.user_id == user.id,
        ChallengePlayer.status.in_(('accepted', 'invited'))), lambda ch: forfeit(ch, user))
    each_due(Tournament.query.join(TournamentPlayer).filter(
        Tournament.group_id == group_id, Tournament.status == 'open', TournamentPlayer.user_id == user.id,
        TournamentPlayer.status == 'invited'), lambda t: tournaments.respond(t, user, False))


def forfeit(ch, user, now=None):
    p = player(ch, user.id)
    if p.status == 'invited':
        respond(ch, user, False, now)
    elif p.status == 'accepted' and ch.status == 'open':
        _finish(ch, p, now or _now(), 'forfeit')


def in_game(ch):
    """Players who accepted (playing, finished or forfeited)."""
    return [p for p in ch.players if p.status in ('accepted', 'finished', 'forfeit')]


def betting_open(ch):
    return stakes.backing_on(ch) and not ch.tournament_id and not any(p.status == 'finished' for p in ch.players)


# ─── Making and joining ───────────────────────────────────────────────────────

def _clamp(v, lo, hi, default):
    return max(lo, min(hi, stakes.whole(v, default)))


def plan_rounds(group, data, rng=None, but=()):
    """The games for a challenge, from {rounds: [{kind, questions}]} (each
    kind a game or 'random'), or {kind: game | 'random' | 'gauntlet', games,
    questions}. Random games come from the club's that have something to play with, none
    twice until each has had a turn; not `but` these. Returns (rounds, error)."""
    import quizzes
    rng = rng or random.Random()
    choices = [g['kind'] for g in games(group)]
    if not choices:
        return None, "The club doesn't have any games on yet."
    spec = data.get('rounds')
    if not isinstance(spec, list) or not spec:
        kind = data.get('kind')
        n = _clamp(data.get('games'), 2, MAX_ROUNDS, 3) if kind == 'gauntlet' else 1
        spec = [{'kind': 'random' if kind == 'gauntlet' else kind, 'questions': data.get('questions')}] * n
    if len(spec) > MAX_ROUNDS:
        return None, f'At most {MAX_ROUNDS} games.'
    out, pool = [], []
    for item in spec:
        kind = item.get('kind') if isinstance(item, dict) else None
        if kind == 'random':
            if not pool:
                ready = [k for k in choices if not (connect.nothing_yet() if k == CONNECT else quizzes.nothing_yet(group, k)) and k not in but] or choices
                pool = rng.sample(ready, len(ready))
            kind = pool.pop()
        elif kind not in choices:
            return None, "Pick from the club's games."
        q = _clamp(item.get('questions', data.get('questions')), QUESTIONS[0], QUESTIONS[1], 5)
        out.append({'kind': kind, 'questions': None if kind == 'higher_lower' else min(q, PAIRS) if kind == CONNECT else q})
    return out, None


def _fresh_state(group, plan):
    """A challenge's starting state for its games (each higher-or-lower run lined up)."""
    chains = {}
    for r, rd in enumerate(plan):
        if rd['kind'] == 'higher_lower':
            chain = _hl_chain(group, random.Random())
            if not chain:
                return None, "There aren't enough films for Higher or lower yet."
            chains[str(r)] = chain
    return {'rounds': plan, 'chains': chains}, None


def _something_to_ask(ch, group, data):
    """Whether its first game has a question. One that was drawn and hasn't is drawn again, from the others."""
    from app import db
    but = set()
    while question(ch, 0, 0) is None:
        first = rounds(ch)[0]['kind']
        asked = data.get('rounds')
        asked = asked[0].get('kind') if isinstance(asked, list) and asked and isinstance(asked[0], dict) else data.get('kind')
        if asked not in ('random', 'gauntlet') or first in but:
            return False
        but.add(first)
        plan, err = plan_rounds(group, data, but=but)
        state, err = (None, err) if err else _fresh_state(group, plan)
        if err:
            return False
        ch.state_json, ch.kind, ch.questions = json.dumps(state), plan[0]['kind'] if len(plan) == 1 else 'gauntlet', plan[0]['questions'] or 0
        db.session.commit()
    return True


def create(group, user, data, now=None, rematch_of=None):
    """A new challenge: its games (plan_rounds), opponents (user ids), seats,
    stake, deadline, visibility and reveal. The creator is in from the start.
    Returns (challenge, error)."""
    from app import db, Challenge
    now = now or _now()
    err = stakes.may_start(group, user, again=bool(rematch_of))
    if err:
        return None, err
    plan, err = plan_rounds(group, data)
    if err:
        return None, err
    opponents, err = stakes.invited(group, user, data.get('opponents'), 'Challenge members of this club.')
    if err:
        return None, err
    seats = _clamp(data.get('seats'), 0, MAX_SEATS, 0)
    if not opponents and not seats:
        return None, 'Name someone to challenge, or leave a seat open.'
    if 1 + len(opponents) + seats > MAX_PLAYERS:
        return None, f'At most {MAX_PLAYERS} players.'
    stake, err = stakes.stake(group, user, data, 'Stakes run')
    if err:
        return None, err
    state, err = _fresh_state(group, plan)
    if err:
        return None, err
    ch = Challenge(group_id=group.id, created_by=user.id, kind=plan[0]['kind'] if len(plan) == 1 else 'gauntlet',
                   questions=plan[0]['questions'] or 0, stake=stake, seats=seats, state_json=json.dumps(state),
                   visibility='club' if data.get('visibility') == 'club' else 'players',
                   reveal='live' if data.get('reveal') == 'live' else 'sealed',
                   closes_at=_deadline(group, data.get('deadline') if data.get('deadline') in DEADLINES else 'tonight', now),
                   rematch_of=rematch_of)
    err = stakes.save(ch, user, opponents)
    if err:
        return None, err
    if not _something_to_ask(ch, group, data):                  # nothing to ask about: don't leave it hanging
        db.session.delete(ch)
        db.session.commit()
        return None, "There's nothing to play that with yet. Try another game."
    stakes.tell_invited(ch, opponents, _about(ch))
    if ch.visibility == 'club':
        stakes.tell_club(ch, _about(ch))
    return ch, None


def open_match(group, t, user_ids, spec, closes_at, now=None):
    """A tournament's match: both players in already, no stake of its own (the
    entry is the tournament's), its games drawn now — random ones fresh for
    each match. Returns (challenge, error)."""
    from app import db, Challenge, ChallengePlayer
    tries = 4 if any(s.get('kind') == 'random' for s in spec) else 1      # a random game with nothing to ask: draw again
    for _ in range(tries):
        plan, err = plan_rounds(group, {'rounds': spec})
        if err:
            return None, err
        state, err = _fresh_state(group, plan)
        if err:
            continue
        ch = Challenge(group_id=group.id, created_by=t.created_by, kind=plan[0]['kind'] if len(plan) == 1 else 'gauntlet',
                       questions=plan[0]['questions'] or 0, stake=0, seats=0, state_json=json.dumps(state),
                       visibility=t.visibility, reveal=t.reveal, closes_at=closes_at, tournament_id=t.id)
        db.session.add(ch)
        db.session.flush()
        for uid in user_ids:
            db.session.add(ChallengePlayer(challenge_id=ch.id, user_id=uid, status='accepted'))
        db.session.commit()
        if question(ch, 0, 0) is not None:
            return ch, None
        db.session.delete(ch)
        db.session.commit()
    return None, "There's nothing to play that with yet."


def set_games(ch, user, data):
    """The creator picks the games again (Discord's gauntlet picker) — only
    before anyone has seen a question."""
    from app import db, Group
    if ch.created_by != user.id or ch.status != 'open' or ch.tournament_id:
        return 'Only whoever started it can change the games.'
    if started(ch):
        return 'Someone has started playing, so the games stay as they are.'
    group = db.session.get(Group, ch.group_id)
    plan, err = plan_rounds(group, data)
    if err:
        return err
    state, err = _fresh_state(group, plan)
    if err:
        return err
    before = ch.state_json, ch.kind, ch.questions
    ch.state_json = json.dumps(state)
    ch.kind = plan[0]['kind'] if len(plan) == 1 else 'gauntlet'
    ch.questions = plan[0]['questions'] or 0
    db.session.commit()
    if question(ch, 0, 0) is None:                              # the games it had stay
        ch.state_json, ch.kind, ch.questions = before
        db.session.commit()
        return "There's nothing to play that with yet. Try another game."
    posts_changed(ch)
    return None


def respond(ch, user, accept, now=None):
    """An invitee says yes or no. Everyone else may have played already: then it's decided."""
    err = stakes.respond(ch, user, accept)
    if not err:
        maybe_settle(ch, now)
    return err


def back(ch, user, backing_id, amount):
    return stakes.back(ch, user, backing_id, amount, betting_open(ch), ('accepted', 'invited'), _about(ch))


def cancel(ch, user):
    """The creator calls it off before anyone has answered a question."""
    from app import db
    if ch.created_by != user.id or ch.status != 'open' or ch.tournament_id:
        return 'Only whoever started it can call it off.'
    if started(ch):
        return 'Someone has started playing, so it runs to the end.'
    ch.status, ch.decided_at = 'cancelled', _now()
    db.session.commit()
    clear_invite(ch)
    posts_changed(ch)
    return None


def end_now(ch, user, now=None):
    """The creator settles it once everyone in has played (no waiting for
    unanswered invites or open seats)."""
    if ch.created_by != user.id or ch.status != 'open' or ch.tournament_id:
        return 'Only whoever started it can end it.'
    if any(p.status == 'accepted' for p in ch.players):
        return 'Not everyone in has played yet.'
    settle(ch, now)
    return None


def rematch(ch, user, double=False, now=None):
    """The same challenge again — same game, same players (invited again, those still in the club),
    the same stake or double it (up to the club's limit)."""
    from app import db, Group
    if ch.status != 'done' or not player(ch, user.id) or ch.tournament_id:
        return None, 'Only players can ask for a rematch once it’s decided.'
    group = db.session.get(Group, ch.group_id)
    stake = min(ch.stake * 2 if double else ch.stake, group.challenge_max_stake or 10)
    others = _still_here(ch, user.id)
    if not others:
        return None, 'Nobody else who played is in the club any more.'
    return create(group, user, {'rounds': rounds(ch), 'opponents': others, 'seats': 0, 'stake': stake,
                                'deadline': 'tonight', 'visibility': ch.visibility, 'reveal': ch.reveal},
                  now, rematch_of=ch.id)


def _still_here(ch, uid):
    """Who else played it, and is still in the club."""
    from app import member_ids
    return [p.user_id for p in in_game(ch) if p.user_id != uid and p.user_id in member_ids(ch.group_id)]


def rematches(ch):
    """(the rematch of this one that's still open, or None; how many there have been)."""
    from app import Challenge
    all_ = Challenge.query.filter_by(rematch_of=ch.id).order_by(Challenge.id).all()
    return next((x for x in all_ if x.status == 'open'), None), len(all_)


# ─── Deciding ─────────────────────────────────────────────────────────────────

def maybe_settle(ch, now=None):
    """Decide it as soon as nobody's left to play — or call it off as soon as
    there's no one left to play against."""
    if ch.status != 'open' or seats_left(ch):
        return
    if all(p.status not in ('invited', 'accepted') for p in ch.players) or \
            (not any(p.status == 'invited' for p in ch.players) and len(in_game(ch)) < 2):
        settle(ch, now)


def settle(ch, now=None):
    """Pay out: the pot to the top score, the backing pot to its backers."""
    from app import db
    now = now or _now()
    if ch.status != 'open' or not stakes.take(ch, 'open'):
        return
    for p in ch.players:
        db.session.refresh(p)                                 # a last answer may have landed since we looked
        if p.status == 'invited':
            p.status = 'expired'
        elif p.status == 'accepted':
            p.status = 'forfeit'
    players = in_game(ch)
    played = [p for p in players if p.status == 'finished']   # whoever quit wins nothing, whatever they had scored
    stakes.return_bets(ch, {p.user_id for p in players})
    state = _state(ch)
    if len(players) < 2 or not (ch.tournament_id or played):
        ch.status, ch.decided_at = 'cancelled', now           # too few in, or none of them played: nothing changes hands
        db.session.commit()
        clear_invite(ch)
        posts_changed(ch)
        notify_results(ch)
        return
    # Each game's top scorer wins it (a tie shares it). One game: the top
    # score wins (a tie splits the pot, but the faster of two who connected films as well as each other wins); a gauntlet: most games won, then
    # kernels scored, then the least time.
    pts = {p.user_id: round_points(p) for p in played}
    round_winners = []
    for r in range(len(rounds(ch))):
        top = max((mine.get(r, 0) for mine in pts.values()), default=0)
        round_winners.append(sorted(uid for uid, mine in pts.items() if top > 0 and mine.get(r, 0) == top))
    won_rounds = {p.user_id: sum(p.user_id in w for w in round_winners) for p in players}
    state['round_winners'] = round_winners
    state['standing'] = {str(p.user_id): {'rounds_won': won_rounds[p.user_id], 'score': p.score, 'ms': p.took_ms}
                         for p in players}
    rank = lambda p: _rank(ch, state, p.user_id)
    if ch.tournament_id:                                      # a tournament match has one winner
        import tournaments
        winners = [tournaments.match_winner(ch, players, rank)]
    else:                                                     # someone who played beats someone who didn't
        best = max(rank(p) for p in played)
        winners = sorted((p for p in played if rank(p) == best), key=lambda p: p.finished_at or now)
    pot = ch.stake * len(players)
    share, extra = divmod(pot, len(winners))
    for p in players:
        p.net = -ch.stake
    for n, p in enumerate(winners):
        p.net += share + (1 if n < extra else 0)
    won = {p.user_id for p in winners}
    stakes.pay_backers(ch, won)
    state['winners'] = sorted(won)
    ch.state_json = json.dumps(state)
    ch.status, ch.decided_at = 'done', now
    db.session.commit()
    clear_invite(ch)
    posts_changed(ch)
    if ch.tournament_id:                                      # the bracket moves on (and tells the players)
        import tournaments
        tournaments.match_decided(ch, now)
    else:
        notify_results(ch)


def _rank(ch, state, uid):
    """What decides between players: kernels scored (one game; and time, connecting films) or games won, kernels scored, time (a gauntlet)."""
    s = state.get('standing', {}).get(str(uid), {'rounds_won': 0, 'score': 0, 'ms': 0})
    if ch.kind == CONNECT:
        return s['score'], -s['ms'] if s['score'] else 0      # (nobody got there: nobody was faster, and it's a tie)
    return (s['score'],) if len(rounds(ch)) == 1 else (s['rounds_won'], s['score'], -s['ms'])


def standing_of(ch, state, p):
    """Where a player came, to compare with another's (higher is better): whoever quit is last whatever they had
    scored, then whoever won it, then _rank. Two who quit are even."""
    if p.status != 'finished':
        return (False,)
    return (True, p.user_id in state.get('winners', []), _rank(ch, state, p.user_id))


def games_won(ch, state):
    """[[user id]]: who won each game. (Ones decided before Dec 2026 can name someone who then quit: nobody won those.)"""
    played = {p.user_id for p in ch.players if p.status == 'finished'}
    return [[uid for uid in w if uid in played] for w in state.get('round_winners', [])]


def settle_due(now=None):
    """Challenges past their deadline are decided (the API's sweep runs this)."""
    from app import Challenge, each_due
    now = now or _now()
    each_due(Challenge.query.filter(Challenge.status == 'open', Challenge.closes_at <= now), lambda ch: settle(ch, now))


# ─── Kernels and records ──────────────────────────────────────────────────────

def _decided(group_id, user_ids=None, since=None):
    """The ones that count in records and stats: decided, and someone played (a match nobody
    turned up for still has to send one of the two on, but that's no win)."""
    from app import Challenge, ChallengePlayer
    q = Challenge.query.filter(Challenge.group_id == group_id, Challenge.status == 'done',
                               Challenge.players.any(ChallengePlayer.status == 'finished'))
    if user_ids is not None:
        q = q.join(ChallengePlayer).filter(ChallengePlayer.user_id.in_(list(user_ids))).distinct()
    if since:
        q = q.filter(Challenge.decided_at >= places.since_utc(since, group_id))
    return q.order_by(Challenge.decided_at.desc()).all()


def records(user_ids, group_id, since=None):
    """{uid: {played, won, lost, streak, titles}} — a shared win counts as a
    win (tournament matches count too); `streak`: wins in a row, most recent
    first; `titles`: tournaments won."""
    import tournaments
    won_it = tournaments.titles(user_ids, group_id, since)
    out = {uid: {'played': 0, 'won': 0, 'lost': 0, 'streak': 0, 'titles': won_it.get(uid, 0), '_open': True}
           for uid in user_ids}
    for ch in _decided(group_id, user_ids, since):
        winners = set(_state(ch).get('winners', []))
        for p in in_game(ch):
            r = out.get(p.user_id)
            if r is None:
                continue
            r['played'] += 1
            won = p.user_id in winners
            r['won' if won else 'lost'] += 1
            if r['_open']:
                if won:
                    r['streak'] += 1
                else:
                    r['_open'] = False
    for r in out.values():
        r.pop('_open')
    return out


def head_to_head(group_id, a, b):
    """{won, lost, tied, played} for `a` against `b`: the challenges they both
    played, by who came out ahead (as the challenge was decided)."""
    out = {'won': 0, 'lost': 0, 'tied': 0, 'played': 0}
    for ch in _decided(group_id, [a]):
        pa, pb = player(ch, a), player(ch, b)
        if not pa or not pb or pa.status not in ('finished', 'forfeit') or pb.status not in ('finished', 'forfeit'):
            continue
        state = _state(ch)
        ra, rb = standing_of(ch, state, pa), standing_of(ch, state, pb)
        out['played'] += 1
        out['won' if ra > rb else 'lost' if ra < rb else 'tied'] += 1
    return out


def rivals(group_id, user_id, limit=5):
    """The members you've played most, with your record against each."""
    from app import db, User
    seen = {}
    for ch in _decided(group_id, [user_id]):
        for p in in_game(ch):
            if p.user_id != user_id:
                seen[p.user_id] = seen.get(p.user_id, 0) + 1
    out = []
    for uid, _ in sorted(seen.items(), key=lambda kv: -kv[1])[:limit]:
        u = db.session.get(User, uid)
        if u:
            out.append({'user': u.public_dict(), **head_to_head(group_id, user_id, uid)})
    return out


# ─── Showing it ───────────────────────────────────────────────────────────────

def _show_scores(ch, p, viewer_id):
    return ch.status == 'done' or (p.status == 'finished' and (ch.reveal == 'live' or p.user_id == viewer_id))


def games_line(ch):
    """'Who said it', or 'Gauntlet: Who said it, Trivia, Emoji plot'."""
    rs = rounds(ch)
    if len(rs) == 1:
        return label(rs[0]['kind'])
    return f'{GAUNTLET}: ' + ', '.join(label(rd['kind']) for rd in rs)


def as_dict(ch, viewer_id, asked=True):
    """A challenge as `viewer_id` sees it. `asked`: with what was asked, once it's decided (its own page; lists don't show it)."""
    from app import db, Challenge, Group
    group = db.session.get(Group, ch.group_id)
    me = player(ch, viewer_id)
    state = _state(ch)
    winners = set(state.get('winners', []))
    yours = ch.created_by == viewer_id and ch.status == 'open' and not ch.tournament_id
    rs = rounds(ch)
    players = [{'user': p.user.public_dict(), 'status': p.status, 'seat': bool(p.seat),
                'score': p.score if _show_scores(ch, p, viewer_id) else None,
                'round_scores': [round_points(p).get(r, 0) for r in range(len(rs))] if _show_scores(ch, p, viewer_id) else None,
                'rounds_won': sum(p.user_id in w for w in games_won(ch, state)) if ch.status == 'done' else None,
                'took_ms': p.took_ms if _show_scores(ch, p, viewer_id) else None,
                'net': p.net if ch.status == 'done' else None, 'winner': p.user_id in winners,
                'backers': sum(1 for b in ch.bets if b.backing_id == p.user_id)} for p in ch.players]
    out = {'id': ch.id, 'group_id': ch.group_id, 'kind': ch.kind, 'label': label(ch.kind),
           'games_line': games_line(ch), 'gauntlet': len(rs) > 1,
           'rounds': [{'kind': rd['kind'], 'label': label(rd['kind']), 'questions': rd['questions']} for rd in rs],
           'questions': rs[0]['questions'] if len(rs) == 1 else None, 'stake': ch.stake,
           'double': min(ch.stake * 2, group.challenge_max_stake or 10),           # what double or nothing would be
           'pot': ch.stake * len(in_game(ch)), 'seats': ch.seats, 'seats_left': seats_left(ch),
           'visibility': ch.visibility, 'reveal': ch.reveal, 'status': ch.status, 'declined': declined(ch),
           'closes_at': ch.closes_at.isoformat() + 'Z', 'created_at': ch.created_at.isoformat() + 'Z',
           'decided_at': ch.decided_at.isoformat() + 'Z' if ch.decided_at else None,
           'created_by': {'id': ch.created_by, 'name': ch.creator.name if ch.creator else None},
           'players': players, 'rematch_of': ch.rematch_of,
           'backing': stakes.backing(ch, viewer_id, betting_open(ch)),
           'you': {**stakes.you(ch, viewer_id, betting_open(ch)),
                   'can_play': bool(me and me.status == 'accepted' and ch.status == 'open'),
                   'can_cancel': yours and not started(ch), 'can_set_games': yours and not started(ch),
                   'can_end': yours and not any(p.status == 'accepted' for p in ch.players),
                   'can_rematch': bool(me and ch.status == 'done' and not stakes.by_link(ch, viewer_id) and me.status in ('finished', 'forfeit')
                                       and not ch.tournament_id and _still_here(ch, me.user_id))}}
    out['tournament'] = _tournament_of(ch)
    out['rematch'] = once(('rematches', ch.group_id), lambda: dict(
        Challenge.query.filter(Challenge.group_id == ch.group_id, Challenge.rematch_of.isnot(None))
        .order_by(Challenge.id).with_entities(Challenge.rematch_of, Challenge.id).all())).get(ch.id)        # the latest one
    out['game_choices'] = games(group) if out['you']['can_set_games'] else None
    if asked and ch.status == 'done':
        import challenge_results
        out['results'] = challenge_results.of(ch)
        if me and me.status == 'finished':
            scored = lambda p: p['rounds_won'] if out['gauntlet'] else p['score']
            mine, others = next(p for p in players if p['user']['id'] == viewer_id), [scored(p) or 0 for p in players if p['user']['id'] != viewer_id and p['status'] in ('finished', 'forfeit')]
            out['send'] = share_lines.challenge(out['games_line'], out['results'], viewer_id, None if mine['winner'] and len(winners) > 1 else mine['winner'], scored(mine), others)
    return out


def _tournament_of(ch):
    """For a tournament's match: {id, title, match} ("Winners' round 1")."""
    if not ch.tournament_id:
        return None
    import tournaments
    from app import db, Tournament
    t = db.session.get(Tournament, ch.tournament_id)
    m = next((x for x in t.matches if x.challenge_id == ch.id), None) if t else None
    return {'id': t.id, 'title': tournaments.title(t), 'match': tournaments.match_label(t, m) if m else None} if t else None


def visible(group_id, viewer_id, now=None):
    """The challenges a member sees on Play: open ones they're in or that the
    club can see, and ones decided in the last RECENT_DAYS days. A
    tournament's matches show on its bracket — here, only to their players
    while they're open."""
    return [c for c in stakes.recent('challenge', group_id, viewer_id, now)
            if not c.tournament_id or (c.status == 'open' and player(c, viewer_id))][:40]


# ─── Telling people ───────────────────────────────────────────────────────────

def declined(ch):
    """It's over because everybody who was asked said no."""
    asked = [p for p in ch.players if p.user_id != ch.created_by]
    return ch.status == 'cancelled' and bool(asked) and all(p.status == 'declined' for p in asked)


def _about(ch):
    n = len(rounds(ch))
    game = label(ch.kind) + (f' ({n} games)' if n > 1 else '')
    return {'challenge_id': ch.id, 'group_id': ch.group_id, 'game': game, 'stake': ch.stake,
            'by': ch.creator}


def notify_results(ch):
    """Decided (or called off): each player and backer, with how they did."""
    from app import db, User
    state = _state(ch)
    winners = [db.session.get(User, uid) for uid in state.get('winners', [])]
    players = in_game(ch)
    rank = {p.user_id: (p.status == 'finished', *_rank(ch, state, p.user_id)) for p in players}      # as it was decided
    for p in ch.players:
        if p.status not in ('finished', 'forfeit'):
            continue
        place = 1 + sum(1 for r in rank.values() if r > rank[p.user_id])
        stakes.tell(p.user, 'challenge_result', 'challenge_result',
                {**_about(ch), 'status': ch.status, 'declined': declined(ch), 'net': p.net or 0, 'score': p.score, 'place': place, 'of': len(players),
                 'winners': [w for w in winners if w]}, channels=())
    for b in ch.bets:
        stakes.tell(b.user, 'challenge_result', 'challenge_result',
                {**_about(ch), 'status': ch.status, 'declined': declined(ch), 'net': b.net or 0, 'backed': b.backing,
                 'amount': b.amount, 'winners': [w for w in winners if w]}, channels=())
    db.session.commit()


# ─── Discord ──────────────────────────────────────────────────────────────────

def post_payload(ch, theirs=True, asked=False):
    """What the challenge's post in the club's Discord shows right now (names only, never pings).
    `theirs`: whoever started it is the one posting (stakes.post_basics). `asked`: with what was asked, once it's decided."""
    import challenge_results
    state = _state(ch)
    winners = set(state.get('winners', []))
    basics = stakes.post_basics(ch, betting_open(ch), theirs)
    rs = rounds(ch)
    names = {p.user_id: basics['by'] if p.user_id == ch.created_by else stakes.named(p.user, ch.group_id) for p in ch.players}
    return {**basics, 'declined': declined(ch), 'game': games_line(ch), 'kind': ch.kind, 'pot': ch.stake * len(in_game(ch)), 'reveal': ch.reveal,
            'questions': rs[0]['questions'] if len(rs) == 1 else None, 'games': len(rs),
            **({'results': challenge_results.for_channel(ch, names)} if asked and ch.status == 'done' else {}),
            'tournament': _tournament_of(ch),
            'players': [{'name': names[p.user_id], 'status': p.status,
                         'invited': p.user_id != ch.created_by and not p.seat,
                         'score': p.score if (ch.status == 'done' or (ch.reveal == 'live' and p.status == 'finished')) else None,
                         'winner': p.user_id in winners, 'net': p.net if ch.status == 'done' else None,
                         'rounds_won': (sum(p.user_id in w for w in games_won(ch, state))
                                        if len(rs) > 1 and ch.status == 'done' else None)}
                        for p in ch.players if p.status not in ('declined', 'expired')]}
