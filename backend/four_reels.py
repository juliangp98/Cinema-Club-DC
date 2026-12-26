"""Four reels, a puzzle (puzzles.py): sixteen films, four groups of four nobody's told. Made so there's exactly one
answer: everybody credited in each film is known (film_facts.py), so a film that would fit two groups can be there to mislead,
and never makes a second way right."""
import json
from collections import defaultdict
from itertools import combinations

LABEL = 'Four reels'
BLURB = 'Sixteen films, four hidden groups of four. Find them all: the fourth mistake ends it.'
MISTAKES = 4
FAMOUS = 6000                       # ratings at TMDB: everybody's heard of these
BILLED, STAR_OF = 8, 5              # how high on the list somebody is to be a group by, and in how many of these films
MOST_IN = 40                        # films that fit a group, at most: more is no group at all
MAKES = 400                         # goes at one
# What films are about, by TMDB's keywords, in our words. Hand-picked: most of theirs are moods, or true of half of all films.
ABOUT = {
    'time travel': 'Time travel', 'heist': 'A heist', 'dinosaur': 'Dinosaurs', 'boxing': 'Boxing', 'vampire': 'Vampires', 'zombie': 'Zombies', 'prison': 'Set in a prison',
    'wedding': 'A wedding', 'high school': 'High school', 'road trip': 'A road trip', 'christmas': 'Christmas', 'submarine': 'On a submarine', 'pirate': 'Pirates', 'dragon': 'Dragons',
    'samurai': 'Samurai', 'casino': 'In a casino', 'amnesia': 'Somebody has amnesia', 'twins': 'Twins', 'clown': 'A clown', 'witch': 'Witches', 'ghost': 'Ghosts', 'plane crash': 'A plane crash',
    'hacker': 'Hackers', 'space travel': 'Off into space', 'shipwreck': 'A shipwreck', 'robot': 'Robots', 'journalist': 'Journalists', 'basketball': 'Basketball', 'baseball': 'Baseball',
    'cooking': 'Cooking', 'dog': 'A dog', 'shark': 'Sharks', 'werewolf': 'Werewolves', 'desert': 'In the desert', 'train': 'On a train', 'chess': 'Chess', 'car race': 'Car races',
    'serial killer': 'A serial killer', 'kidnapping': 'A kidnapping', 'assassin': 'An assassin', 'lawyer': 'Lawyers', 'dream': 'Dreams', 'artificial intelligence (a.i.)': 'Artificial intelligence',
}


# ─── Making one ───────────────────────────────────────────────────────────────

def _groups():
    """({a film: what's shown of it}, {(what kind of group, which): (its name, the films to pick from, all that fit)}, {a film:
    who directed it}). A film's in a person's group
    if they're anywhere in it; whether there's enough for one goes by where they're high on the list."""
    import film_pool
    from app import db, FilmFacts, PoolFilm
    twice = film_pool.shared_titles(film_pool.films('both')[1])
    films, high, all_ = {}, defaultdict(set), defaultdict(set)
    names, everyone, made_by = {}, {}, {}
    for p, facts in db.session.query(PoolFilm, FilmFacts).join(FilmFacts, FilmFacts.tmdb_id == PoolFilm.tmdb_id).filter(
            PoolFilm.vote_count >= FAMOUS, FilmFacts.cast_names != '').order_by(PoolFilm.tmdb_id):
        if film_pool.same_title(p.title) in twice or not p.poster_url:
            continue
        i = p.tmdb_id
        films[i] = {'id': i, 'title': p.title, 'year': p.year, 'poster_url': p.poster_url}
        made_by[i] = [name for _, name, *_ in json.loads(facts.directors_json or '[]')]
        everyone[i] = set(facts.cast_names.split('\n'))
        for _, name, *_ in json.loads(facts.cast_json or '[]')[:BILLED]:
            high['with', name].add(i)
            names['with', name] = f'With {name}'
        for _, name, *_ in json.loads(facts.directors_json or '[]'):
            high['by', name].add(i)
            names['by', name] = f'Directed by {name}'
        for k in json.loads(facts.keywords_json or '[]'):
            if k in ABOUT:
                high['about', k].add(i)
                names['about', k] = ABOUT[k]
    by_name = defaultdict(set)
    for i, who in everyone.items():
        for name in who:
            by_name[name].add(i)
    for key, some in high.items():
        all_[key] = some | (by_name[key[1]] if key[0] == 'with' else set())
    enough = lambda k: len(high[k]) >= (STAR_OF if k[0] == 'with' else 4) and len(all_[k]) <= MOST_IN
    return films, {k: (names[k], high[k], all_[k]) for k in high if enough(k)}, made_by


def ways(chosen, fits):
    """How many ways sixteen films go into four groups (two is as many as anybody needs to know). `fits`: which of them fit each."""
    chosen = set(chosen)

    def go(left, rest):
        if not rest:
            return 1
        n, first = 0, min(rest, key=lambda k: len(fits[k] & left))
        for four in combinations(sorted(fits[first] & left), 4):
            n += go(left - set(four), [k for k in rest if k != first])
            if n > 1:
                break
        return n
    return go(chosen, list(fits))


def make(day, rng, avoid):
    films, groups, made_by = _groups()
    kinds = defaultdict(list)
    for key in sorted(groups):
        if f'{key[0]}:{key[1]}' not in avoid:
            kinds[key[0]].append(key)
    best = None
    for _ in range(MAKES):
        want = rng.choice([('with', 'by', 'about', 'with'), ('with', 'by', 'about', 'about'), ('with', 'about', 'with', 'by')])
        if any(len(kinds[k]) < want.count(k) for k in want):
            return None
        keys = [k for kind in sorted(set(want)) for k in rng.sample(kinds[kind], want.count(kind))]
        rng.shuffle(keys)
        picked, used = [], set()
        for key in keys:
            left = sorted(groups[key][1] - used)
            if len(left) < 4:
                break
            four = rng.sample(left, 4)
            picked.append(four)
            used |= set(four)
        else:
            fits = {k: groups[k][2] & used for k in keys}
            if ways(used, fits) != 1:
                continue
            tempting = sum(len(fits[k]) - 4 for k in keys)
            if best is None or tempting > best[0]:
                best = tempting, keys, picked
            if tempting >= 3:
                break
    if not best:
        return None
    _, keys, picked = best
    tiles = [i for four in picked for i in four]
    rng.shuffle(tiles)
    return {'films': {str(i): films[i] for i in tiles}, 'tiles': tiles,
            'groups': [{'key': f'{k[0]}:{k[1]}', 'name': _name(k, groups[k][0], four, made_by), 'films': four} for k, four in zip(keys, picked)]}


def _name(key, name, four, made_by):
    """What a group's called: two who always direct together are both named."""
    if key[0] != 'by':
        return name
    both = [d for d in made_by[four[0]] if all(d in made_by[i] for i in four)]
    return f"Directed by {both[0]} and {both[1]}" if len(both) == 2 else name


def about(state):
    return [g['key'] for g in state['groups']]


# ─── Playing ──────────────────────────────────────────────────────────────────

def begin(now):
    return {'found': [], 'missed': 0, 'tried': [], 'last': None, 'went': ''}                  # (went: right and wrong, in order)


def catch_up(state, mine, now):
    return len(mine['found']) == 4 or mine['missed'] >= MISTAKES


def act(state, mine, move, now):
    """{pick: four films' ids}. Returns (error, over)."""
    pick = move.get('pick')
    left = {i for g in range(4) if g not in mine['found'] for i in state['groups'][g]['films']}
    if not isinstance(pick, list) or len(pick) != 4 or any(type(i) is not int for i in pick) or len(set(pick)) != 4 or not set(pick) <= left:
        return 'Pick four of the films.', False
    if sorted(pick) in mine['tried']:
        return 'You’ve tried those four.', False
    inside = [len(set(pick) & set(g['films'])) for g in state['groups']]
    if 4 in inside:
        mine['found'].append(inside.index(4))
        mine['last'] = 'found'
        mine['went'] = mine.get('went', '') + 'y'
    else:
        mine['missed'] += 1
        mine['tried'].append(sorted(pick))
        mine['last'] = 'three' if 3 in inside else 'no'
        mine['went'] = mine.get('went', '') + 'n'
    if len(mine['found']) == 3:                                # the last four are what's left
        mine['found'].append(next(g for g in range(4) if g not in mine['found']))
        mine['went'] += 'y'
    return None, catch_up(state, mine, now)


def view(state, mine, over, now):
    film = lambda i: state['films'][str(i)]
    shown = [*mine['found'], *([g for g in range(4) if g not in mine['found']] if over else [])]
    gone = {i for g in shown for i in state['groups'][g]['films']}
    return {'tiles': [{**film(i), 'n': n} for n, i in enumerate(state['tiles'], 1) if i not in gone], 'left': MISTAKES - mine['missed'], 'last': mine['last'],
            'groups': [{'n': g, 'name': state['groups'][g]['name'], 'found': g in mine['found'], 'films': [film(i) for i in state['groups'][g]['films']]} for g in shown]}


def picture(state, mine):
    """The posters still to be placed, by number: 'm' and which, in hex. None once there are none."""
    gone = {i for g in mine['found'] for i in state['groups'][g]['films']}
    left = sum(1 << n for n, i in enumerate(state['tiles']) if i not in gone)
    return f'm{left:x}' if left else None


def drawn(state, code):
    """(the posters, their numbers, their titles) for poll_sheets.py."""
    left = int(code[1:], 16)
    some = [(n, state['films'][str(i)]) for n, i in enumerate(state['tiles'], 1) if left >> (n - 1) & 1]
    return [f['poster_url'] for _, f in some], [n for n, _ in some], [f['title'] for _, f in some]


def kernels(state, mine):
    return 5 - mine['missed'] if len(mine['found']) == 4 else min(1, len(mine['found']))


def score(state, mine):
    """For who did best: groups found first, then fewer mistakes."""
    return len(mine['found']) * 10 - mine['missed']


def said(state, mine):
    n = mine['missed']
    if len(mine['found']) == 4:
        return f"found all four groups with {'no mistakes' if not n else 'one mistake' if n == 1 else f'{n} mistakes'}"
    found = len(mine['found'])
    return f"found {'none' if not found else ('one', 'two')[found - 1] if found < 3 else found} of the four groups"
