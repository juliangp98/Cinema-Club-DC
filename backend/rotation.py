"""What comes up each day in a club: the games the day's puzzle goes through and in what order, and the kinds of question the
question of the day is asked from. An organizer's choice, on the site (Club settings → Games) and in the bot (/club, Club
settings, Games, What comes up each day), from here for both.

Kept as what's left out (Group.rotation_json: {puzzle: [games], trivia: [kinds], shuffled}), so a new game or kind is in
until somebody says otherwise. One always stays in. What the puzzle does changes from the next day on ({from, was}): today's
is being played. A question's kept once it's made, so there the next one is the first to go by it.

Whoever isn't in a club gets the home club's puzzle. Clubs with the same game on a day have the very same puzzle."""
import json
import random
from datetime import timedelta

ROTA = ('deep_cuts', 'four_reels', 'run', 'grid', 'connect', 'marquee', 'timeline')      # each game's own weekday, Monday first
ONE_STAYS = 'Leave at least one in.'
OURS = {'puzzle': (), 'trivia': (), 'shuffled': False}


def _kinds():
    """{kind: its name} of every question the question of the day can be."""
    import question_kinds
    return {k: kind.label for k, kind in question_kinds.KINDS.items() if question_kinds.DAILY in kind.where}


def _said(group):
    return json.loads((group.rotation_json if group is not None else None) or '{}')


def _now(group, day):
    """What the club's puzzles go by on `day`."""
    said = _said(group)
    return {**OURS, **(said.get('was') or {} if said.get('from') and day.isoformat() < said['from'] else said)}


# ─── The day's puzzle ─────────────────────────────────────────────────────────

def _games(out):
    return [g for g in ROTA if g not in out] or list(ROTA)


def _week(n, games):
    """A week's games, Monday first: each on its own day. The days of the ones left out go to the others, not next to
    themselves, and to another one each week (`n`)."""
    out = [g if g in games else None for g in ROTA]
    for i, g in enumerate(out):
        if g is None:
            some = [x for x in games if x not in (out[i - 1], out[(i + 1) % 7])] or games
            out[i] = some[(n + i) % len(some)]
    return out


def _shuffled(n, games):
    """Day `n`'s: all of them in some order, then all of them in another, and never one twice running."""
    if len(games) < 3:
        return games[n % len(games)]
    turn, at = divmod(n, len(games))
    order = lambda t: random.Random(f"{t}:{','.join(games)}").sample(games, len(games))
    this = order(turn)
    if this[0] == order(turn - 1)[-1]:
        this[0], this[1] = this[1], this[0]
    return this[at]


def turns(group, day):
    """The games for a club's puzzle on a day: whose turn it is, then who'd stand in if that one can't be made, the ones
    they've left out last. `group` None: somebody who isn't in a club, who has the home club's."""
    from app import db, Group, HOME_GROUP_ID
    now = _now(group or db.session.get(Group, HOME_GROUP_ID), day)
    games = _games(now['puzzle'])
    first = _shuffled(day.toordinal(), games) if now['shuffled'] else _week(day.toordinal() // 7, games)[day.weekday()]
    return [first, *(g for g in games if g != first), *(g for g in ROTA if g not in games)]


# ─── The question of the day ──────────────────────────────────────────────────

def left_out(group):
    """The kinds of question a club would rather not have as the question of the day."""
    return set(_said(group).get('trivia') or ())


# ─── Choosing ─────────────────────────────────────────────────────────────────

def choices(group):
    """What an organizer picks from, as it is from the next day on: {puzzles, kinds: [{key, label, on}], shuffled,
    coming: the next seven days' games [{day, key, label}]}. A kind that's a quiz game of its own is there while that game's on."""
    import game_switches
    import puzzles
    said, today = {**OURS, **_said(group)}, puzzles.today(group)
    coming = [today + timedelta(days=n) for n in range(1, 8)]
    return {'puzzles': [{'key': g, 'label': puzzles.GAMES[g].LABEL, 'on': g not in said['puzzle']} for g in ROTA], 'shuffled': bool(said['shuffled']),
            'kinds': [{'key': k, 'label': label, 'on': k not in said['trivia']} for k, label in _kinds().items() if game_switches.asked_about(group, k)],
            'coming': [{'day': d.isoformat(), 'key': (g := turns(group, d)[0]), 'label': puzzles.GAMES[g].LABEL} for d in coming]}


def choose(group, values):
    """Change some of it: {puzzles: [the games that are in], kinds: [the kinds that are in], shuffled}. What isn't there is left
    alone. An error, or None. The caller commits."""
    import game_switches
    import puzzles
    said, new, today = _said(group), {}, puzzles.today(group)
    for key, field, every in (('puzzles', 'puzzle', ROTA), ('kinds', 'trivia', [k for k in _kinds() if game_switches.asked_about(group, k)])):
        if key in values:
            picked = values[key] if isinstance(values[key], list) else []
            if not set(every) & {x for x in picked if isinstance(x, str)}:
                return ONE_STAYS
            unseen = [k for k in said.get(field) or () if k not in every]              # (left out before its game was switched off: it stays so)
            new[field] = [*(k for k in every if k not in picked), *unseen]
    if isinstance(values.get('shuffled'), bool):
        new['shuffled'] = values['shuffled']
    if not new:
        return None
    if new.keys() & {'puzzle', 'shuffled'}:
        was = _now(group, today)
        new.update({'was': {k: was[k] for k in ('puzzle', 'shuffled')}, 'from': (today + timedelta(days=1)).isoformat()})
    group.rotation_json = json.dumps({**said, **new})
    return None
