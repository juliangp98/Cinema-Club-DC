"""The grid, a puzzle (puzzles.py): three people down the side, three things about a film along the top. Fill each square
with a film of theirs that fits, each film once.

A right answer must never be refused, so what's along the top is only what TMDB's list of somebody's films says of every one
of them (when, what kind, its title), and the lists are whole (deep_cuts._films)."""
import answers
import deep_cuts
import should_count

LABEL = 'The grid'
BLURB = 'Name a film for each square: with the person beside it, and what’s above it. The fourth mistake ends it.'
MISTAKES = 4
EACH = 3                            # films that fit a square at least, that a good few have rated
SEEN = 300
PEOPLE = 24                         # people looked up for one grid, at most
GENRES = {28: 'Action', 12: 'Adventure', 16: 'Animation', 35: 'Comedy', 80: 'Crime', 18: 'Drama', 10751: 'Family', 14: 'Fantasy', 27: 'Horror', 9648: 'Mystery', 10749: 'Romance',
          878: 'Science fiction', 53: 'Thriller'}


def _things():
    """{what's along the top: whether a film's it}. Decades, kinds, and the title itself."""
    out = {f'{d}s': (lambda f, d=d: f['year'] // 10 * 10 == d) for d in range(1980, 2030, 10)}
    out['Before 1990'] = lambda f: f['year'] < 1990
    out.update({name: (lambda f, g=g: g in f['genres']) for g, name in GENRES.items()})
    out['One-word title'] = lambda f: len(f['names'][0].split()) == 1
    out['Title starts with “The”'] = lambda f: f['names'][0].startswith('The ')
    return out


THINGS = _things()


def _when(thing):
    return thing[0].isdigit() or thing.startswith('Before')


def make(day, rng, avoid):
    actors, directors = deep_cuts._people()
    known = sorted(actors, key=lambda w: -actors[w][2])
    pool = [w for w in known[:max(60, len(known) // 3)] if str(w) not in avoid] or known
    looked = []
    for who in rng.sample(pool, min(PEOPLE, len(pool))):
        films = deep_cuts._films(who, False)
        has = {t for t, fits in THINGS.items() if sum(fits(f) and f['votes'] >= SEEN for f in films) >= EACH}
        if len(has) >= 6:
            looked.append((who, films, has))
        if len(looked) < 3:
            continue
        # Three who share three things, one of them a time and no more
        for a in range(len(looked) - 2):
            for b in range(a + 1, len(looked) - 1):
                share = looked[a][2] & looked[b][2] & looked[-1][2]
                times, rest = sorted(t for t in share if _when(t)), sorted(t for t in share if not _when(t))
                if times and len(rest) >= 2:
                    rows = [looked[a], looked[b], looked[-1]]
                    rng.shuffle(rows)
                    cols = [rng.choice(times), *rng.sample(rest, 2)]
                    rng.shuffle(cols)
                    return {'cols': cols, 'rows': [{'who': str(w), 'name': actors[w][0], 'photo': actors[w][1], 'films': f} for w, f, _ in rows]}
    return None


def about(state):
    return [r['who'] for r in state['rows']]


# ─── Playing ──────────────────────────────────────────────────────────────────

def begin(now):
    return {'cells': [None] * 9, 'missed': 0, 'last': None}


def catch_up(state, mine, now):
    return all(c is not None for c in mine['cells']) or mine['missed'] >= MISTAKES


def _fit(state, cell):
    """The films that fit a square, by which they are in that person's list."""
    films, also = state['rows'][cell // 3]['films'], state.get('also_fits', {}).get(str(cell), ())
    return [i for i, f in enumerate(films) if i in also or THINGS[state['cols'][cell % 3]](f)]


def _used(state, mine):
    return {state['rows'][n // 3]['films'][i]['id'] for n, i in enumerate(mine['cells']) if i is not None}


def act(state, mine, move, now):
    """{cell: 0 to 8, say: a film}."""
    cell, said = move.get('cell'), str(move.get('say') or '').strip()
    if type(cell) is not int or not 0 <= cell < 9:
        return 'Pick a square.', False
    if mine['cells'][cell] is not None:
        return 'That square’s filled.', False
    if not said:
        return 'Type a film.', False
    row, films = state['rows'][cell // 3], state['rows'][cell // 3]['films']
    used, fit = _used(state, mine), _fit(state, cell)
    could = [films[i] for i in fit if films[i]['id'] not in used]
    f = answers.meant(move, [*could, *(x for x in films if x not in could)])                    # (all of theirs: "Aliens" is never a slip for "Alien")
    if f in could:
        mine['cells'][cell] = films.index(f)
        mine['last'] = {'cell': cell, 'right': True, 'title': f['names'][0]}
        return None, catch_up(state, mine, now)
    if f and f['id'] in used:
        return 'You’ve used that film already.', False
    why = f"{f['names'][0]} isn’t it: {_not(state['cols'][cell % 3], f)}." if f else f"{row['name']} isn’t in a film called “{said[:80]}” that I know of."
    mine['missed'] += 1
    should_count.noted(mine, cell, move)
    mine['last'] = {'cell': cell, 'right': False, 'why': why}
    return None, catch_up(state, mine, now)


# For should_count.py, as in deep_cuts.py: `at` is a square.

def asked(state, at):
    return f"{state['rows'][at // 3]['name']}, {state['cols'][at % 3]}"


def fits(state, at):
    return [(i, state['rows'][at // 3]['films'][i]) for i in _fit(state, at)]


def also_fits(state, at, f):
    films = state['rows'][at // 3]['films']
    i = next((i for i, x in enumerate(films) if x['id'] == f['id']), None)
    if i is None:
        films.append(f)
        i = len(films) - 1
    state.setdefault('also_fits', {}).setdefault(str(at), []).append(i)
    return i


def allow(state, mine, at, film):
    mine['missed'] = max(0, mine['missed'] - 1)
    mine['last'] = None
    if mine['cells'][at] is None and state['rows'][at // 3]['films'][film]['id'] not in _used(state, mine):
        mine['cells'][at] = film


def _not(thing, f):
    if _when(thing):
        return f"it’s from {f['year']}"
    return {'One-word title': 'its title has more than one word', 'Title starts with “The”': 'its title doesn’t start with “The”'}.get(thing, f'TMDB doesn’t have it under {thing.lower()}')


def _shown(f):
    return {'title': f['names'][0], 'year': f['year'], 'poster_url': f['poster']}


def view(state, mine, over, now):
    import enrich
    cells = []
    for n, i in enumerate(mine['cells']):
        films, fit = state['rows'][n // 3]['films'], _fit(state, n) if over else ()
        cells.append({'n': n, 'film': _shown(films[i]) if i is not None else None, **({'fit': len(fit), 'could': [_shown(films[k]) for k in fit[:3]] if i is None else []} if over else {})})
    return {'cols': state['cols'], 'rows': [{'name': r['name'], 'photo': f"{enrich.TMDB_IMG_PROFILE}{r['photo']}" if r['photo'] else None} for r in state['rows']], 'cells': cells,
            'left': MISTAKES - mine['missed'], 'filled': sum(c is not None for c in mine['cells']), 'last': mine['last']}


def picture(state, mine):
    return 'g' + '.'.join('x' if i is None else str(i) for i in mine['cells'])


def drawn(state, code):
    """(the posters in its squares, how it's drawn, who and what's beside and above them) for poll_sheets.py."""
    import enrich
    cells = [None if n == 'x' else state['rows'][k // 3]['films'][int(n)] for k, n in enumerate(code[1:].split('.'))]
    faces = [f"{enrich.TMDB_IMG_PROFILE}{r['photo']}" if r['photo'] else None for r in state['rows']]
    return [*(c and c['poster'] for c in cells), *faces], ('grid',), [*state['cols'], *(r['name'] for r in state['rows']), *(c['names'][0] if c else '' for c in cells)]


def kernels(state, mine):
    return (sum(c is not None for c in mine['cells']) + 1) // 2


def score(state, mine):
    return sum(c is not None for c in mine['cells']) * 10 - mine['missed']


def said(state, mine):
    n = sum(c is not None for c in mine['cells'])
    return 'filled the whole grid' + (' without a mistake' if not mine['missed'] else '') if n == 9 else f'filled {n or "none"} of the nine squares'
