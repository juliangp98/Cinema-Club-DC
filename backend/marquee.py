"""Marquee, a puzzle (puzzles.py): a famous film's title in unlit letters. Name letters to light them up, and say what it
is whenever you know. A letter that isn't there, or a wrong title, puts out a bulb."""
import re
import string

import answers
import should_count

LABEL = 'Marquee'
BLURB = 'A film’s title, with every letter dark. Name letters to light them, and solve it as soon as you can.'
BULBS = 6
FAMOUS = 6000                       # ratings at TMDB
WORDS, LETTERS = (2, 5), (8, 28)    # of a title that's worth it
HINTS = {2: 'year', 4: 'genre'}     # what's said once so many bulbs are out
FINE = re.compile(r"[A-Za-z][A-Za-z '’:,&.!?-]*")


def make(day, rng, avoid):
    import json
    from app import db, FilmFacts, PoolFilm
    films = [p for p in PoolFilm.query.filter(PoolFilm.vote_count >= FAMOUS).order_by(PoolFilm.tmdb_id) if p.poster_url and p.year and str(p.tmdb_id) not in avoid
             and FINE.fullmatch(p.title) and WORDS[0] <= len(p.title.split()) <= WORDS[1] and LETTERS[0] <= sum(c.isalpha() for c in p.title) <= LETTERS[1]]
    if not films:
        return None
    p = rng.choice(films)
    facts = db.session.get(FilmFacts, p.tmdb_id)
    return {'also': json.loads(facts.also_json or '[]') if facts else [], 'film': {'id': p.tmdb_id, 'title': p.title, 'year': p.year, 'poster_url': p.poster_url}, 'genre': (p.genres or '').split(',')[0].strip()}


def about(state):
    return [str(state['film']['id'])]


def begin(now):
    return {'letters': '', 'out': 0, 'solved': False, 'last': None}


def _title(state):
    return state['film']['title'].upper()


def _lit(state, mine):
    return all(c in mine['letters'] for c in _title(state) if c.isalpha())


def catch_up(state, mine, now):
    return mine['solved'] or mine['out'] >= BULBS


def act(state, mine, move, now):
    """{letter: one} or {solve: the title}."""
    if 'solve' in move:
        said = str(move.get('solve') or '').strip()
        if not said:
            return 'Type a title.', False
        right = bool(answers.meant(move, [{'id': state['film']['id'], 'names': [state['film']['title']], 'also': state.get('also'), 'year': state['film']['year']}], fronts=False, said='solve'))
        mine['solved'] = right
        mine['last'] = {'said': said[:80], 'right': right}
        if not right:
            should_count.noted(mine, 0, move, 'solve')
    else:
        c = str(move.get('letter') or '').upper()
        if len(c) != 1 or c not in string.ascii_uppercase:
            return 'Pick a letter.', False
        if c in mine['letters']:
            return 'You’ve had that letter.', False
        mine['letters'] += c
        right = c in _title(state)
        mine['solved'] = _lit(state, mine)
        mine['last'] = {'letter': c, 'right': right, 'times': _title(state).count(c)}
    mine['out'] += not right
    return None, catch_up(state, mine, now)


# For should_count.py, as in deep_cuts.py. There's only the one film it can be.

def asked(state, at):
    return 'The title on the marquee'


def fits(state, at):
    f = state['film']
    return [(0, {'id': f['id'], 'names': [f['title']], 'also': state.get('also'), 'year': f['year'], 'poster': f['poster_url']})]


def also_fits(state, at, f):
    return None


def allow(state, mine, at, film):
    mine['out'], mine['solved'], mine['last'] = max(0, mine['out'] - 1), True, None


def _board(state, letters, over):
    """The title as it stands: its words, each letter lit, dark (None), or a sign that's there from the start."""
    return [[c if over or not c.isalpha() or c in letters else None for c in word] for word in _title(state).split()]


def view(state, mine, over, now):
    title, hints = _title(state), {'year': f"It came out in {state['film']['year']}.", 'genre': f"TMDB has it under {state['genre'].lower()}." if state['genre'] else None}
    return {'board': _board(state, mine['letters'], over), 'used': [{'letter': c, 'right': c in title} for c in mine['letters']], 'bulbs': BULBS, 'out': mine['out'],
            'hints': [hints[what] for n, what in HINTS.items() if (over or mine['out'] >= n) and hints[what]], 'last': mine['last'], 'solved': mine['solved'], 'film': state['film'] if over else None}


def picture(state, mine):
    """The board: 'b', the letters that are lit, by where they are in the alphabet, in hex, and how many bulbs are out."""
    return f"b{sum(1 << string.ascii_uppercase.index(c) for c in mine['letters'] if c in _title(state)):x}.{mine['out']}"


def drawn(state, code):
    lit, out = code[1:].split('.')
    letters = {c for n, c in enumerate(string.ascii_uppercase) if int(lit, 16) >> n & 1}
    return [], ('board', int(out), BULBS), [''.join(c or '_' for c in word) for word in _board(state, letters, False)]


def kernels(state, mine):
    return max(1, 5 - mine['out']) if mine['solved'] else 0


def score(state, mine):
    """For who did best: solved, then fewest bulbs, then with the fewest letters."""
    return 1000 - 50 * mine['out'] - len(mine['letters']) if mine['solved'] else 0


def said(state, mine):
    if not mine['solved']:
        return 'ran out of bulbs'
    n = len(mine['letters'])
    return f"solved it with {n} {'letter' if n == 1 else 'letters'} and {'every bulb still lit' if not mine['out'] else f'{BULBS - mine['out']} of {BULBS} bulbs lit'}"
