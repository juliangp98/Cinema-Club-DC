"""Connect two films, a puzzle (puzzles.py) and a game to challenge somebody at (challenges.py): from one film, pick somebody in it, then another film they're in, and so on to
the other film. The fewer people it takes, the better, and everybody you try counts.

It all happens among the well-known films and the names at the top of their casts (film_facts.py): what's offered is what's
searched for the shortest way, so there always is one."""
import json
from collections import defaultdict

LABEL = 'Connect two films'
BLURB = 'Get from one film to the other through people who are in both. The fewer people it takes, the better.'
KNOWN = 1500                        # ratings at TMDB, for a film to be on the way
FAMOUS = 8000                       # and to be one of the two
CAST, FILMS = 12, 24                # how many of a film's people, and of a person's films, there are to pick from
MOST = 10                           # people tried before it's over
PAR = (2, 2, 3)                     # the shortest way, as often as this
MAKES = 60
REMEMBERED = 400                    # places on the way whose choices are kept in memory
SHOWN = 4                           # steps of the chain in its picture


def _rows(who=None, film=None):
    """(id, title, year, poster, cast) of the well-known films, best known first: all of them, those any of `who` is in, or one."""
    from app import db, FilmFacts, PoolFilm
    q = db.session.query(PoolFilm.tmdb_id, PoolFilm.title, PoolFilm.year, PoolFilm.poster_url, FilmFacts.cast_json).join(FilmFacts, FilmFacts.tmdb_id == PoolFilm.tmdb_id).filter(
        PoolFilm.vote_count >= KNOWN, PoolFilm.poster_url.isnot(None), FilmFacts.cast_json.isnot(None))
    if who is not None:
        q = q.filter(db.or_(*(FilmFacts.cast_json.contains(f'[{int(w)},') for w in who)))
    if film is not None:
        q = q.filter(PoolFilm.tmdb_id == film)
    rows = [(i, title, year, poster, json.loads(cast)[:CAST]) for i, title, year, poster, cast in q.order_by(PoolFilm.vote_count.desc(), PoolFilm.tmdb_id)]
    return rows if who is None else [r for r in rows if any(c[0] in who for c in r[4])]


_film = lambda r: {'id': r[0], 'title': r[1], 'year': r[2], 'poster_url': r[3]}


def _face(c):
    import enrich
    return {'id': c[0], 'name': c[1], 'photo': f'{enrich.TMDB_IMG_PROFILE}{c[2]}' if c[2] else None}


# ─── Making one ───────────────────────────────────────────────────────────────

def _way(films, of, start, end):
    """The shortest way from a film to another: [film, person, film, …, film], or None."""
    came, look = {start: None}, [start]
    while look and end not in came:
        further = []
        for f in look:
            for who in films[f]:
                for x in of[who]:
                    if x not in came:
                        came[x] = f, who
                        further.append(x)
        look = further
    if end not in came:
        return None
    way = [end]
    while came[way[0]]:
        way[:0] = came[way[0]]
    return way


def make(day, rng, avoid):
    rows = _rows()
    by_id, films, of = {r[0]: r for r in rows}, {r[0]: [c[0] for c in r[4]] for r in rows}, defaultdict(list)
    for r in rows:
        for c in r[4]:
            if len(of[c[0]]) < FILMS:
                of[c[0]].append(r[0])
    from app import db, FilmFacts, PoolFilm
    famous = [i for i, in db.session.query(PoolFilm.tmdb_id).filter(PoolFilm.vote_count >= FAMOUS).order_by(PoolFilm.tmdb_id) if i in films and str(i) not in avoid]
    if len(famous) < 2:
        return None
    par = rng.choice(PAR)
    everyone = lambda i: set(db.session.get(FilmFacts, i).cast_names.split('\n'))
    for n in range(MAKES):
        a, z = rng.sample(famous, 2)
        if everyone(a) & everyone(z):                          # somebody's in both, if only for a line: there'd be a shorter way than the one we know
            continue
        way = _way(films, of, a, z)
        if way and (len(way) // 2 == par or n > MAKES // 2 and 2 <= len(way) // 2 <= 4):
            faces = {c[0]: _face(c) for i in way[::2] for c in by_id[i][4]}
            return {'from': _film(by_id[a]), 'to': _film(by_id[z]), 'cast': films[z], 'way': [_film(by_id[x]) if k % 2 == 0 else faces[x] for k, x in enumerate(way)]}
    return None


def nothing_yet():
    """Whether there aren't any films to connect: a new site, before their casts are looked up."""
    from app import db, FilmFacts, PoolFilm
    return db.session.query(PoolFilm.tmdb_id).join(FilmFacts, FilmFacts.tmdb_id == PoolFilm.tmdb_id).filter(
        PoolFilm.vote_count >= FAMOUS, PoolFilm.poster_url.isnot(None), FilmFacts.cast_json.isnot(None)).limit(2).count() < 2


def about(state):
    return [str(state['from']['id']), str(state['to']['id'])]


# ─── Playing ──────────────────────────────────────────────────────────────────

def begin(now):
    return {'chain': [], 'tried': 0, 'gave_up': False}


def _done(state, mine):
    return bool(mine['chain']) and len(mine['chain']) % 2 == 1 and mine['chain'][-1]['id'] in state['cast']


def catch_up(state, mine, now):
    return mine['gave_up'] or _done(state, mine) or mine['tried'] >= MOST and len(mine['chain']) % 2 == 0


_offered = {}                       # {how they got here: what there was to pick from}, the latest: it takes a look through every film, and people take the same ways


def _choices(state, mine):
    """What there is to pick from: people of the film they're at, or films of the person they've picked."""
    here = state['from']['id'], state['to']['id'], *(x['id'] for x in mine['chain'])
    if here not in _offered:
        while len(_offered) >= REMEMBERED:
            _offered.pop(next(iter(_offered)), None)
        _offered[here] = _look(state, mine)
    return _offered[here]


def _look(state, mine):
    chain, been = mine['chain'], {state['from']['id'], *(x['id'] for x in mine['chain'][1::2])}
    if len(chain) % 2:
        rows = [r for r in _rows(who=[chain[-1]['id']])[:FILMS] if r[0] not in been]
        return [_film(r) for r in rows]
    at, used = chain[-1]['id'] if chain else state['from']['id'], {x['id'] for x in chain[::2]}
    row = next(iter(_rows(film=at)), None)
    cast = [c for c in row[4] if c[0] not in used] if row else []
    further = {c[0] for r in _rows(who=[c[0] for c in cast]) if r[0] not in been for c in r[4]} if cast else ()
    return [_face(c) for c in cast if c[0] in further or c[0] in state['cast']]            # nobody who leads nowhere


def act(state, mine, move, now):
    """{pick: an id of what's offered}, {back: true} to undo the last, or {give_up: true}."""
    if move.get('give_up'):
        mine['gave_up'] = True
    elif move.get('back'):
        if not mine['chain']:
            return 'You’re at the start.', False
        mine['chain'].pop()
    else:
        it = next((x for x in _choices(state, mine) if x['id'] == move.get('pick') and type(move.get('pick')) is int), None)
        if not it:
            return 'Pick one of those.', False
        mine['tried'] += len(mine['chain']) % 2 == 0
        mine['chain'].append(it)
    return None, catch_up(state, mine, now)


def read(said):
    """A move as a challenge's buttons say it: 'p500' for somebody or a film, 'undo' or 'end'."""
    if said in ('undo', 'end'):
        return {'back': True} if said == 'undo' else {'give_up': True}
    return {'pick': int(said[1:])} if isinstance(said, str) and said[:1] == 'p' and said[1:].isdecimal() and len(said) < 14 else {}


def _par(state):
    return len(state['way']) // 2


def view(state, mine, over, now):
    return {'from': state['from'], 'to': state['to'], 'chain': mine['chain'], 'of': 'films' if len(mine['chain']) % 2 else 'people', 'choices': [] if over else _choices(state, mine),
            'tried': mine['tried'], 'most': MOST, 'connected': _done(state, mine), **({'way': state['way'], 'par': _par(state)} if over else {})}


def picture(state, mine):
    """The end of the chain so far: 'c', whether a film (1) or somebody (0) comes first, and their numbers in hex. Only what's on the screen."""
    last = mine['chain'][-SHOWN:]
    return 'c' + '.'.join([str((len(mine['chain']) - len(last)) % 2), *(f"{x['id']:x}" for x in last)])


def drawn(state, code):
    """(the pictures, how they're drawn, the names) of the first film, the last few steps, and the film to get to."""
    first, *ids = code[1:].split('.')
    some = []
    for n, i in enumerate(int(x, 16) for x in ids):
        rows = _rows(film=i) if (n + int(first)) % 2 else _rows(who=[i])[:1]
        some += [_film(r) if (n + int(first)) % 2 else next(_face(c) for c in r[4] if c[0] == i) for r in rows]
    all_ = [state['from'], *some, state['to']]
    return [x.get('poster_url') or x.get('photo') for x in all_], ('row',), [x.get('title') or x.get('name') for x in all_]


def kernels(state, mine):
    return max(1, 5 - (mine['tried'] - _par(state))) if _done(state, mine) else 0


def score(state, mine):
    return 100 - mine['tried'] if _done(state, mine) else 0


def how(mine):
    links = (len(mine['chain']) + 1) // 2
    return f"through {links} {'person' if links == 1 else 'people'}"


def said(state, mine):
    if not _done(state, mine):
        return 'didn’t get there'
    links, n = (len(mine['chain']) + 1) // 2, mine['tried']
    return f'connected them {how(mine)}' + (', the shortest way we know' if n <= _par(state) else f' after trying {n}' if n > links else '')
