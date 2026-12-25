"""Deep cuts, a puzzle (puzzles.py): five times, name a film that fits, and the fewer people know it, the deeper into the
old cinema you go. How well known a film is is how many have rated it at TMDB, so it takes nobody else playing to score.

A right answer must never be refused, so what's asked is always about one person, whose whole list TMDB gives us; it's fetched
when the puzzle's made, not while somebody plays."""
import json
from collections import defaultdict
from datetime import datetime, timedelta

import answers
import places
import should_count

LABEL = 'Deep cuts'
BLURB = 'Five times, name a film that fits. The fewer people know it, the deeper you go.'
FLOORS = (('Lobby', 5000, 10), ('Balcony', 1500, 25), ('Projection booth', 400, 45), ('Basement', 80, 70), ('The vault', 0, 100))      # (name, ratings at TMDB and up, points)
PROMPTS, SECONDS, GRACE = 5, 40, 3
IN_DISCORD = 60                     # seconds there: every try is a pop-up to open and send
MOST = PROMPTS * FLOORS[-1][2]
ENOUGH, DEEP = 10, 2                # films that fit, and of those from below the projection booth, for something to be asked
KNOWN_FOR = 5                       # well-known films somebody's in, high on the list, before we ask about them
BILLED = 6
HEARD_OF = 25                       # ratings, for a film to be shown as one of the deepest there were
NOT_A_PART = ('self', 'himself', 'herself', 'themselves', 'archive')
TRIES = 30                          # people looked up at TMDB for one puzzle, at most


def floor(votes):
    return next(i for i, (_, least, _) in enumerate(FLOORS) if votes >= least)


# ─── Making one ───────────────────────────────────────────────────────────────

def _people():
    """({an actor's id: (name, photo, how many know their films)}, the same for directors), of those with a few well-known films."""
    import film_pool
    from app import db, FilmFacts, PoolFilm
    acts, directs = defaultdict(list), defaultdict(list)
    names = {}
    for votes, cast, directors in db.session.query(PoolFilm.vote_count, FilmFacts.cast_json, FilmFacts.directors_json).join(
            FilmFacts, FilmFacts.tmdb_id == PoolFilm.tmdb_id).filter(PoolFilm.vote_count >= film_pool.KNOWN):
        for who, name, photo, *_ in json.loads(cast or '[]')[:BILLED]:
            acts[who].append(votes)
            names[who] = name, names.get(who, (0, 0))[1] or photo
        for who, name, photo, *_ in json.loads(directors or '[]'):
            directs[who].append(votes)
            names[who] = name, names.get(who, (0, 0))[1] or photo
    of = lambda found, least: {who: (*names[who], sum(v)) for who, v in found.items() if len(v) >= least}
    return of(acts, KNOWN_FOR), of(directs, KNOWN_FOR - 1)


def _films(who, directing):
    """Everything somebody's in (or directed), as TMDB has it: [{names, year, votes, poster, id}], best known first."""
    import enrich
    import film_facts
    from app import db, FilmFacts
    d = film_facts._ask(f'/person/{who}/movie_credits') or {}
    out, today = {}, places.today_in().isoformat()
    for c in d.get('crew' if directing else 'cast') or []:
        part = (c.get('character') or '').lower()
        if (directing and c.get('job') != 'Director') or any(w in part for w in NOT_A_PART) or c.get('adult') or not c.get('title'):
            continue
        if not c.get('release_date') or c['release_date'] > today or (99 in (c.get('genre_ids') or []) and not directing):
            continue
        out[c['id']] = {'id': c['id'], 'names': list(dict.fromkeys([c['title'], c.get('original_title') or c['title']])), 'year': int(c['release_date'][:4]),
                        'votes': c.get('vote_count') or 0, 'genres': c.get('genre_ids') or [], 'poster': f"{enrich.TMDB_IMG_POSTER}{c['poster_path']}" if c.get('poster_path') else None}
    for tid, also in db.session.query(FilmFacts.tmdb_id, FilmFacts.also_json).filter(FilmFacts.tmdb_id.in_(list(out)), FilmFacts.also_json.isnot(None)):
        out[tid]['also'] = json.loads(also)                    # what else people call it
    return sorted(out.values(), key=lambda f: (-f['votes'], f['id']))


def _worth_asking(films):
    return len(films) >= ENOUGH and sum(floor(f['votes']) > 2 for f in films) >= DEEP


def _narrowed(rng, films):
    """(a decade's worth of them, how that's said), if one has enough; else None."""
    decades = defaultdict(list)
    for f in films:
        decades[f['year'] // 10 * 10].append(f)
    good = [d for d, some in sorted(decades.items()) if _worth_asking(some)]
    d = rng.choice(good) if good else None
    return d and (decades[d], f' from the {d}s')


def make(day, rng, avoid):
    """Five questions about five people, none asked about lately (`avoid`: ids). None if TMDB can't say."""
    actors, directors = _people()
    prompts, asked = [], 0
    fresh = lambda some: [w for w in some if str(w) not in avoid] or list(some)
    want = [('acts', False), ('acts', False), ('directs', False), ('acts', True), ('acts', False)]
    pools = {'acts': fresh(sorted(actors, key=lambda w: -actors[w][2])), 'directs': fresh(sorted(directors, key=lambda w: -directors[w][2]))}
    used = set()
    for n, (how, narrow) in enumerate(want):
        pool = [w for w in pools[how] if w not in used]
        if not pool:
            how, pool = 'acts', [w for w in pools['acts'] if w not in used]
        if n < 2:                                             # the first two are people everybody knows
            pool = pool[:max(40, len(pool) // 4)]
        rng.shuffle(pool)
        for who in pool:
            if asked >= TRIES:
                return None
            asked += 1
            films, more = _films(who, how == 'directs'), ''
            if narrow and (some := _narrowed(rng, films)):
                films, more = some
            if not _worth_asking(films):
                continue
            name, photo, _ = (directors if how == 'directs' else actors)[who]
            prompts.append({'who': str(who), 'name': name, 'photo': photo, 'ask': f"Name a film {'directed by' if how == 'directs' else 'with'} {name}{more}", 'films': films})
            used.add(who)
            break
    return {'prompts': prompts} if len(prompts) == PROMPTS else None


def about(state):
    return [p['who'] for p in state['prompts']]


# ─── Playing ──────────────────────────────────────────────────────────────────

def begin(now):
    return {'log': [], 'asked_at': None, 'said': None, 'for': SECONDS}


def _left(mine, now):
    """Seconds left on the question, below nothing once it's over. None: it hasn't been shown."""
    return None if not mine['asked_at'] else (datetime.fromisoformat(mine['asked_at']) + timedelta(seconds=mine['for']) - now).total_seconds()


def catch_up(state, mine, now):
    """A question whose time ran out while nobody was looking is over."""
    left = _left(mine, now)
    if left is not None and left < -GRACE:
        _close(mine, None, 'time')
    return len(mine['log']) >= PROMPTS


def _close(mine, film, how):
    mine['log'].append({'film': film, 'how': how})
    mine.update(asked_at=None, said=None)


def act(state, mine, move, now):
    """{go: true}: show the next question. {say: a film}: answer it. {skip: true}. Returns (error, over)."""
    if move.get('go'):
        if not mine['asked_at']:
            mine.update(asked_at=now.isoformat(), said=None, **{'for': IN_DISCORD if move.get('source') == 'discord' else SECONDS})
        return None, False
    if not mine['asked_at']:
        return 'That question is over.', False
    films = state['prompts'][len(mine['log'])]['films']
    if move.get('skip'):
        _close(mine, None, 'skip' if _left(mine, now) > 0 else 'time')
    else:
        typed = str(move.get('say') or '').strip()
        if not typed:
            return 'Type a film.', False
        f = answers.meant(move, films)
        if not f:
            mine['said'] = typed[:80]
            should_count.noted(mine, len(mine['log']), move)
            return None, False
        _close(mine, films.index(f), 'said')
    return None, len(mine['log']) >= PROMPTS


# What should_count.py asks of a game where a title's typed: what an answer was for (a question here), the films that fit it by where they
# are in the list, one more that does, and somebody's game with a film in it that was refused.

def asked(state, at):
    return state['prompts'][at]['ask']


def fits(state, at):
    return list(enumerate(state['prompts'][at]['films']))


def also_fits(state, at, f):
    state['prompts'][at]['films'].append(f)
    return len(state['prompts'][at]['films']) - 1


def allow(state, mine, at, film):
    worth = lambda i: -1 if i is None else _shown(state['prompts'][at]['films'][i])['points']
    if at == len(mine['log']) and mine['asked_at']:
        _close(mine, film, 'said')
    elif at < len(mine['log']) and worth(film) > worth(mine['log'][at]['film']):
        mine['log'][at] = {'film': film, 'how': 'said'}


def _shown(f):
    at = floor(f['votes'])
    return {'title': f['names'][0], 'year': f['year'], 'poster_url': f['poster'], 'floor': at, 'points': FLOORS[at][2]}


def points(state, mine):
    return sum(_shown(state['prompts'][i]['films'][x['film']])['points'] for i, x in enumerate(mine['log']) if x['film'] is not None)


def view(state, mine, over, now):
    import enrich
    n, log = len(mine['log']), []
    for i, x in enumerate(mine['log']):
        p = state['prompts'][i]
        deepest = [_shown(f) for f in p['films'][::-1] if f['poster'] and f['votes'] >= HEARD_OF][:3]
        log.append({'ask': p['ask'], 'how': x['how'], 'film': _shown(p['films'][x['film']]) if x['film'] is not None else None, 'deepest': deepest, 'fit': len(p['films'])})
    out = {'floors': [{'name': name, 'points': pts} for name, _, pts in FLOORS], 'of': PROMPTS, 'n': n, 'log': log, 'points': points(state, mine), 'most': MOST, 'seconds': mine['for'], 'question': None}
    if not over and mine['asked_at']:
        p, left = state['prompts'][n], _left(mine, now)
        out['question'] = {'ask': p['ask'], 'photo': f"{enrich.TMDB_IMG_PROFILE}{p['photo']}" if p['photo'] else None, 'name': p['name'],
                           'left': max(0, round(left, 1)), 'not_one': mine['said']}
    return out


def picture(state, mine):
    """The lift, with what's been found: 'd' and the film of each question ('x': none)."""
    return 'd' + '.'.join('x' if x['film'] is None else str(x['film']) for x in mine['log'])


def drawn(state, code):
    """(the posters, the floor the lift's on (the last film's, or the deepest once it's over), each one's (floor, title)) for poll_sheets.py."""
    log = code[1:].split('.')
    found = [state['prompts'][i]['films'][int(n)] for i, n in enumerate(log) if n.isdigit()]
    floors = [floor(f['votes']) for f in found]
    at = None if not floors else max(floors) if len(log) == PROMPTS else floors[-1]
    return [f['poster'] for f in found], ('lift', at), list(zip(floors, (f['names'][0] for f in found)))


def kernels(state, mine):
    return min(5, points(state, mine) // 60)


def score(state, mine):
    return points(state, mine)


def said(state, mine):
    """How it went, with nothing given away."""
    reached = [floor(state['prompts'][i]['films'][x['film']]['votes']) for i, x in enumerate(mine['log']) if x['film'] is not None]
    if not reached:
        return 'didn’t get past the front door'
    where = FLOORS[max(reached)][0]
    return f"got down to {where[0].lower() + where[1:] if where.startswith('The ') else 'the ' + where.lower()}, {points(state, mine)} points of {MOST}"
