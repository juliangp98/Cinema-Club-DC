"""Timeline, a daily puzzle (daily.py): ten films, one already on the strip. Each of the others goes before, between or after
the ones that are there, and stays where it belongs whether they had it right or not."""
from collections import defaultdict

LABEL = 'Timeline'
BLURB = 'One film is on the strip. Put the next one where it belongs, and the next, nine times.'
FILMS = 10
FAMOUS = 4000                       # ratings at TMDB
APART = 2                           # years between any two at least: a film can come out a year later here than there
MAKES = 200


def make(day, rng, avoid):
    import film_pool
    from app import PoolFilm
    twice = film_pool.shared_titles(film_pool.films('both')[1])
    decades = defaultdict(list)
    for p in PoolFilm.query.filter(PoolFilm.vote_count >= FAMOUS).order_by(PoolFilm.tmdb_id):
        if p.poster_url and p.year and str(p.tmdb_id) not in avoid and film_pool.same_title(p.title) not in twice:
            decades[p.year // 10].append({'id': p.tmdb_id, 'title': p.title, 'year': p.year, 'poster_url': p.poster_url})
    films = []
    for _ in range(MAKES):                                     # any decade as likely as another, or they'd all be recent
        if len(films) == FILMS or not decades:
            break
        f = rng.choice(decades[rng.choice(sorted(decades))])
        if all(abs(f['year'] - x['year']) >= APART for x in films):
            films.append(f)
    return {'films': films} if len(films) == FILMS else None


def about(state):
    return [str(f['id']) for f in state['films']]


def begin(now):
    return {'at': 1, 'right': 0, 'missed': [], 'last': None}


def catch_up(state, mine, now):
    return mine['at'] >= len(state['films'])


def _strip(state, mine):
    """The films that are on it, by which they are, first to last."""
    return sorted(range(mine['at']), key=lambda i: state['films'][i]['year'])


def act(state, mine, move, now):
    """{gap: how many of the films on the strip come before it}."""
    gap, i = move.get('gap'), mine['at']
    if type(gap) is not int or not 0 <= gap <= i:
        return 'Pick a place on the strip.', False
    right = gap == sum(f['year'] < state['films'][i]['year'] for f in state['films'][:i])
    mine['right'] += right
    if not right:
        mine['missed'].append(i)
    mine['last'] = right
    mine['at'] += 1
    return None, catch_up(state, mine, now)


def view(state, mine, over, now):
    films, at = state['films'], mine['at']
    last = films[at - 1] if mine['last'] is not None else None
    return {'strip': [{**films[i], 'missed': i in mine['missed'], 'new': at > 1 and i == at - 1} for i in _strip(state, mine)],
            'next': None if over else {k: films[at][k] for k in ('id', 'title', 'poster_url')}, 'right': mine['right'], 'of': len(films) - 1, 'n': at - 1,
            'last': last and {'right': mine['last'], 'title': last['title'], 'year': last['year']}}


def picture(state, mine):
    return 's' + '.'.join(f"{i}{'x' if i in mine['missed'] else ''}" for i in _strip(state, mine))


def drawn(state, code):
    """(the posters, how it's drawn, each one's (year, whether it was missed)) for poll_sheets.py."""
    films = [(state['films'][int(n.rstrip('x'))], n.endswith('x')) for n in code[1:].split('.')]
    return [f['poster_url'] for f, _ in films], ('strip',), [(f['year'], x) for f, x in films]


def kernels(state, mine):
    return (mine['right'] + 1) // 2


def score(state, mine):
    return mine['right']


def said(state, mine):
    of = len(state['films']) - 1
    return f"put {'all nine' if mine['right'] == of else mine['right'] or 'none'}{'' if mine['right'] == of else f' of {of}'} in the right place"
