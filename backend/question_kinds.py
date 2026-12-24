"""The kinds of trivia question. questions.py says how one looks and what an answer to it is; trivia.py asks them.

A kind (KINDS) picks something to ask about and returns a question, or None when it can't:
  kind, prompt, options         what's asked (what's on a second line is shown large), and two to four choices
  answer                        the right choice's index; to put in order, the right order as one number (number_of)
  shape                         ORDER, or None: pick one
  ref, movie_id, tmdb_id        what it's about: not asked about again for a while, and shown once it's answered
  difficulty                    easy | medium | hard (film_pool.difficulty)
  show                          what goes with the words, or None. Its pictures are question_pictures.py's references:
      above, beside             pictures over the question; or one for each choice
      still                     a film's still over it, close up (quizzes.crop_still's state)
      instead                   what to say where `above` would be when it can't be shown
      after, notes, more        only once it's answered: pictures, a line for each choice, a line for all of it

One right answer, always. When something we'd need to be sure of isn't known, the film isn't asked about."""
import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import timedelta
from itertools import permutations
from typing import Callable

import award_questions
import emoji_plots
import film_facts
import film_pool
import question_pictures
import quote_facts
import quizzes

ORDER = 'order'
DAILY, ANYTIME, CHALLENGE = 'daily', 'anytime', 'challenge'        # where a kind can be asked
FAVOR_CALENDAR = 0.7
# How well known a film to pick for a level: look-alikes, or a film's being listed, can move a question a step from there.
FAME = {film_pool.EASY: {film_pool.EASY}, film_pool.MEDIUM: {film_pool.EASY, film_pool.MEDIUM},
        film_pool.HARD: {film_pool.MEDIUM, film_pool.HARD}}


# ─── An order as one number ───────────────────────────────────────────────────

def number_of(order):
    """An order (the choices' indexes, first to last) as one number: 0 for [0, 1, 2, 3], 23 for [3, 2, 1, 0]."""
    return list(permutations(range(len(order)))).index(tuple(order))


def order_of(number, n):
    return list(list(permutations(range(n)))[number])


# ─── Making one ───────────────────────────────────────────────────────────────

def _choose(rng, subjects, c, ok=lambda f: True):
    """A film not asked about recently (and passing `ok`): from the club's
    calendar most of the time when the club asks about its own films, a
    third of the time when it asks about both, never for the TMDB pool. As
    well known as the level asked for needs, if there's one."""
    fresh = [f for f in subjects if f.key not in c['recent'] and ok(f)]
    if c.get('level'):
        fresh = [f for f in fresh if film_pool.fame(f) in FAME[c['level']]] or fresh
    playing = [f for f in fresh if f.movie_id in c['on_calendar']]
    favor = {'local': FAVOR_CALENDAR, 'both': 0.35}.get(c['source'], 0)
    pool = playing if playing and rng.random() < favor else fresh
    return rng.choice(pool) if pool else None


def _choose_detailed(rng, c, has):
    """A film with the people a question needs (`has`): pool films' are
    looked up (a few tries at most) when one comes up without them."""
    tried = set()
    for _ in range(film_pool.DETAILS_PER_QUESTION + 1):
        f = _choose(rng, c['subjects'], c, ok=lambda x: x.key not in tried and (has(x) or (x.pool and not x.pool.details_at
                                                                                          and not x.movie_id)))
        if not f:
            return None
        film_pool.ensure_details(f)
        if has(f):
            return f
        tried.add(f.key)
    return None


def _alike_people(rng, f, c, people_of, exclude, k=3, top=15):
    """k different people (directors, actors) from the films most like `f` —
    none of them in `exclude` — each with the film they're from."""
    who = film_pool.same_title                                    # "Bong Joon-ho", "Bong Joon Ho"
    seen = {who(p) for p in exclude}
    ranked = sorted((x for x in c['everyone'] if x.key != f.key and people_of(x)),
                    key=lambda x: -film_pool.similarity(f, x))
    order = rng.sample(ranked[:top], min(top, len(ranked))) + ranked[top:]
    picks = []
    for x in order:
        for p in people_of(x):
            if p and who(p) not in seen:
                seen.add(who(p))
                picks.append((p, x))
                break
        if len(picks) == k:
            return picks
    return None


def _known(f, c):
    """-1 for a film on the club's calendar (members have seen it listed: a step easier)."""
    return -1 if f.movie_id and f.movie_id in c['on_calendar'] else 0


def _asked(kind, prompt, options, answer, film=None, ref=None, difficulty=film_pool.MEDIUM, shape=None, **show):
    """A question, its choices in the order they're shown. `show`: what goes with the words."""
    return {'kind': kind, 'prompt': prompt, 'options': options, 'answer': answer, 'shape': shape,
            'ref': ref or film.key, 'movie_id': film.movie_id if film else None,
            'tmdb_id': film.tmdb_id if film and not film.movie_id else None, 'difficulty': difficulty,
            'show': {k: v for k, v in show.items() if v} or None}


def _question(rng, kind, prompt, right, wrong, film=None, **more):
    options = [right, *wrong]
    rng.shuffle(options)
    return _asked(kind, prompt, options, options.index(right), film, **more)


def _director(rng, c):
    f = _choose_detailed(rng, c, lambda x: bool(x.directors))
    picks = f and _alike_people(rng, f, c, lambda x: x.directors[:1], f.directors)      # no co-director as a wrong answer
    return picks and _question(rng, 'director', f'Who directed {f.label}?', f.director, [p for p, _ in picks], f,
                               difficulty=film_pool.difficulty(f, [x for _, x in picks], _known(f, c)))


def _cast_q(rng, c):
    f = _choose_detailed(rng, c, lambda x: len(x.cast) >= 3)
    if not f:
        return None
    right = rng.choice(f.cast[:3])                                # the top billed: fair to know
    picks = _alike_people(rng, f, c, lambda x: x.cast[:3], film_facts.everyone_in(f))
    return picks and _question(rng, 'cast', f'Who’s in {f.label}?', right, [p for p, _ in picks], f,
                               difficulty=film_pool.difficulty(f, [x for _, x in picks], _known(f, c)))


def _first(rng, c, top=20):
    clear = lambda x: bool(x.year) and _clear(x, c)               # which Superman? The choices don't say
    f = _choose(rng, c['subjects'], c, ok=clear)
    if not f:
        return None
    ranked = sorted((x for x in c['everyone'] if x.key != f.key and clear(x)), key=lambda x: -film_pool.similarity(f, x))
    picks, years, apart = [f], {f.year}, _apart(c)
    for x in rng.sample(ranked[:top], min(top, len(ranked))) + ranked[top:]:
        if x.year not in years and all(apart(x, y) for y in picks):
            picks.append(x)
            years.add(x.year)
            if len(picks) == 4:
                break
    if len(picks) < 4:
        return None
    oldest = min(picks, key=lambda x: x.year)
    close = 1 if max(years) - min(years) <= 8 else 0              # years this close are hard to call
    return _question(rng, 'first', 'Which came out first?', oldest.title, [x.title for x in picks if x is not oldest],
                     oldest, ref=f.key, difficulty=film_pool.difficulty(f, picks[1:], extra=close + _known(f, c)))


def _others(rng, f, c):
    """Wrong answers for a line from `f`: none from its own series, which could have the same one."""
    return film_pool.lookalikes(f, c['everyone'], rng, apart=_apart(c))


def _tagline(rng, c):
    f = _choose_detailed(rng, c, lambda x: bool(x.tagline) and not film_pool.giveaway(x.title, x.year)(x.tagline))
    others = f and _others(rng, f, c)
    return others and _question(rng, 'tagline', f'Which film’s tagline is “{f.tagline}”?', f.label,
                                [x.label for x in others], f, difficulty=film_pool.difficulty(f, others, _known(f, c)))


def _quote(rng, c):
    fresh = [x for x in c['quotes'] if x.movie and quote_facts.for_games(x) and f'quote:{x.id}' not in c['recent']
             and not film_pool.giveaway(x.movie)(x.text)]
    if not fresh:
        return None
    q = rng.choice(fresh)
    f = quote_facts.film_of(q, quote_facts.by_title(c['everyone']))
    prompt = f'Which film is this line from? “{q.text}”'
    if f:
        others = _others(rng, f, c)
        return others and _question(rng, 'quote', prompt, f.label, [x.label for x in others], f, ref=f'quote:{q.id}',
                                    difficulty=film_pool.difficulty(f, others))
    names = sorted({x.movie for x in c['quotes'] if x.movie and not film_pool.same_series(q.movie, x.movie)})
    wrong = rng.sample(names, 3) if len(names) >= 3 else None
    return wrong and _question(rng, 'quote', prompt, q.movie, wrong, ref=f'quote:{q.id}')


# ─── What's known about a film ────────────────────────────────────────────────

class _Facts:
    """A film's people, from film_facts.py. `names`: everyone we know had a part in it, on screen or directing; only when
    it's `full` can someone be said not to be in it."""

    def __init__(self, f, row):
        self.cast = [tuple(x) for x in json.loads(row and row.cast_json or '[]') if x[0]]                    # (id, name, photo, character)
        self.directors = [tuple(x) for x in json.loads(row and row.directors_json or '[]') if x[0]]        # (id, name, photo)
        self.full = bool(row and row.cast_names)
        listed = row.cast_names.split('\n') if self.full else []
        self.names = {film_pool.same_title(n) for n in [*listed, *f.cast, *f.directors, *(x[1] for x in self.directors)]}


def _facts(f, c):
    from app import db, FilmFacts
    kept = c.setdefault('facts', {})
    if f.key not in kept:
        kept[f.key] = _Facts(f, _known_of(f, c)[2] and db.session.get(FilmFacts, f.tmdb_id))
    return kept[f.key]


def _known_of(f, c):
    """(how long it runs, its series, whether we know everyone in it), None for each we don't."""
    from app import db, FilmFacts
    if 'known' not in c:
        c['known'] = {tid: rest for tid, *rest in db.session.query(FilmFacts.tmdb_id, FilmFacts.runtime, FilmFacts.series_id,
                                                                   FilmFacts.cast_names != '')}
    return c['known'].get(f.tmdb_id, (None, None, None))


def _runtime(f, c):
    return _known_of(f, c)[0]


def _peopled(f, c):
    return bool(_known_of(f, c)[2])


def _apart(c):
    """Whether two films are of different series: by TMDB's, and by their titles."""
    series = lambda f: _known_of(f, c)[1]
    return lambda a, b: not film_pool.same_series(a.title, b.title) and (not series(a) or series(a) != series(b))


def _clear(f, c):
    """Whether its title alone says which film it is."""
    if 'twice' not in c:
        c['twice'] = film_pool.shared_titles(c['everyone'])
    return film_pool.same_title(f.title) not in c['twice']


def _with(c):
    """{name: the films they're in} by the top billed, and {name: the films they directed}, for films whose title is clear."""
    if 'with' not in c:
        c['with'] = {}, {}
        for f in c['everyone']:
            if _clear(f, c):
                for names, films in zip((f.cast, f.directors), c['with']):
                    for n in names:
                        films.setdefault(n, []).append(f)
    return c['with']


def _posters(*films):
    return [question_pictures.of_film(f) for f in films] if all(f.poster_url for f in films) else None


def _photos(*people):
    """Of (id, name, photo, …, the film they're in)s, their photos, or None unless there's one of each."""
    return [question_pictures.of_person(p[0], p[-1]) for p in people] if all(p[2] for p in people) else None


def length(minutes):
    return f'{minutes // 60}h {minutes % 60}m' if minutes >= 60 else f'{minutes}m'


same = film_pool.same_title


# ─── Kinds with pictures ──────────────────────────────────────────────────────

def _poster(rng, c):
    own = lambda x: bool(x.poster_url and x.directors) and _clear(x, c) and not film_pool.giveaway('', names=x.directors)(x.title)
    f = _choose(rng, c['subjects'], c, ok=own)
    if not f:
        return None
    theirs = {same(d) for d in f.directors}
    others = film_pool.lookalikes(f, c['everyone'], rng, ok=lambda x: own(x) and not theirs & {same(d) for d in x.directors}, apart=_apart(c))
    if not others:
        return None
    films = rng.sample([f, *others], 4)
    who = ' and '.join(f.directors) if len(f.directors) == 2 else f.director
    return _asked('poster', f'Which of these did {who} direct?', [x.title for x in films], films.index(f), f,
                  difficulty=film_pool.difficulty(f, others, _known(f, c)), beside=_posters(*films))


ORDERS = {        # what it's by: (how it's asked, how far apart two of them are at least, how far is easy, how close is hard)
    'year': ('Put these in order, oldest first.', 3, 8, 4),
    'runtime': ('Put these in order, shortest film first.', 15, 30, 18),
}


def _order(rng, c):
    by = rng.choice(sorted(ORDERS))
    prompt, least, far, close = ORDERS[by]
    value = (lambda x: x.year) if by == 'year' else lambda x: _runtime(x, c)

    def fits(x):
        ws = film_pool.words(x.title)
        numbered = ws and (ws[-1] in film_pool.SEQUEL or (ws[-1].isdigit() and len(ws[-1]) < 3)
                           or set(ws) & {'part', 'chapter', 'episode', 'volume', 'vol'})
        dated = by == 'year' and any(len(w) == 4 and w.isdigit() for w in ws)                 # Wonder Woman 1984
        return bool(value(x)) and not numbered and not dated and _clear(x, c)
    f = _choose(rng, c['subjects'], c, ok=fits)
    apart = _apart(c)
    others = f and film_pool.lookalikes(f, c['everyone'], rng, ok=lambda x: fits(x) and abs(value(x) - value(f)) >= least, top=20,
                                        apart=lambda a, b: abs(value(a) - value(b)) >= least and apart(a, b))
    if not others:
        return None
    films = rng.sample([f, *others], 4)
    right = sorted(range(4), key=lambda i: value(films[i]))
    gap = min(value(films[b]) - value(films[a]) for a, b in zip(right, right[1:]))
    return _asked('order', prompt, [x.title for x in films], number_of(right), ref=f.key, shape=ORDER,
                  difficulty=film_pool.difficulty(f, others, _known(f, c) + (1 if gap <= close else -1 if gap >= far else 0)),
                  beside=_posters(*films), notes=[str(x.year) if by == 'year' else length(value(x)) for x in films])


def _lie(rng, c):
    """Three things about a film, one of them true of another one like it."""
    f = _choose(rng, c['subjects'], c, ok=lambda x: bool(x.year and x.directors and x.cast and _runtime(x, c)) and _peopled(x, c) and _clear(x, c))
    if not f:
        return None
    says = {'cast': lambda x, who: f'{who} is in it', 'director': lambda x, who: f"{' and '.join(who)} directed it",
            'year': lambda x, y: f'It came out in {y}', 'runtime': lambda x, m: f'It runs {length(m)}'}
    true = {'cast': rng.choice(f.cast[:3]), 'director': f.directors[:2], 'year': f.year, 'runtime': _runtime(f, c)}
    names = _facts(f, c).names
    what, *others = rng.sample(sorted(says), 3)

    def false(x):
        """The same thing about another film, if it can't be true of this one."""
        if what == 'cast':
            return next((n for n in x.cast[:3] if same(n) not in names), None)
        if what == 'director':
            return x.directors[:2] if x.directors and not {same(d) for d in x.directors} & names else None
        if what == 'year':
            return x.year if x.year and abs(x.year - f.year) >= 3 else None
        return _runtime(x, c) if abs((_runtime(x, c) or true['runtime']) - true['runtime']) >= 20 else None
    like = film_pool.lookalikes(f, c['everyone'], rng, k=1, ok=lambda x: false(x) is not None, apart=_apart(c))
    if not like:
        return None
    x, = like
    lines = rng.sample([(says[what](x, false(x)), True), *((says[k](f, true[k]), False) for k in others)], 3)
    after = f'{false(x)} is in {x.title}' if what == 'cast' else says[what](f, true[what])
    return _asked('lie', f'{f.title}: two of these are true. Which is the lie?', [t for t, _ in lines], [lie for _, lie in lines].index(True), f,
                  difficulty=film_pool.difficulty(f, like, _known(f, c)), above=_posters(f), notes=[f'The lie. {after}.' if lie else None for _, lie in lines])


def _one_face(person, c):
    """Whether we have one photo for a name, however many films they're in: two people can share it."""
    from app import db, FilmFacts
    name = json.dumps(person[1], ensure_ascii=False)
    seen = db.session.query(FilmFacts.cast_json).filter(FilmFacts.cast_json.contains(name, autoescape=True))
    return {(x[0], x[2]) for text, in seen for x in json.loads(text) if x[1] == person[1]} == {(person[0], person[2])}


def _alike_cast(rng, f, c, at, ok=lambda x: True, k=3):
    """k people billed about as high as `at` in films like `f`, one from each, none of them in it or in another's place:
    [(id, name, photo, character, their film)]."""
    names, out = set(_facts(f, c).names), []
    for x in film_pool.lookalikes(f, c['everyone'], rng, k=9, ok=lambda x: _peopled(x, c), apart=_apart(c)) or ():
        billed = sorted(enumerate(_facts(x, c).cast[:8]), key=lambda n: abs(n[0] - at))
        who = next((p for _, p in billed if same(p[1]) not in names and ok(p)), None)
        if who:
            names.add(same(who[1]))
            out.append((*who, x))
        if len(out) == k:
            return out
    return None


def _face(rng, c):
    f = _choose(rng, c['subjects'], c, ok=lambda x: _peopled(x, c))
    if not f:
        return None
    seen = [(n, p) for n, p in enumerate(_facts(f, c).cast[:5]) if p[2] and _one_face(p, c)]
    if not seen:
        return None
    at, who = rng.choice(seen)
    others = _alike_cast(rng, f, c, at)
    if not others:
        return None
    best = max((x for x in _with(c)[0].get(who[1], [f])), key=lambda x: x.votes)
    return _question(rng, 'face', 'Who’s this?', who[1], [p[1] for p in others], f,
                     difficulty=film_pool.difficulty(best, [], 1 if at > 2 else 0), above=_photos((*who, f)),
                     instead=f'They’re in {f.label}', more=f'{who[1]} is in {f.title}.')


def _part(person):
    """Who someone plays in a film, or None when asking about it would give them away or mean nothing: as themselves, only
    their voice, or a part named after them."""
    _, name, _, plays, *_ = person
    part = plays.split(' / ')[0].strip()
    if not part or re.search(r'\((?:voice|uncredited|archive)|#|\b(?:him|her|them|it)?sel(?:f|ves)\b', plays, re.I) or same(part) == same(name):
        return None
    return None if film_pool.giveaway('', names=[name])(part) else part


def _role(rng, c):
    f = _choose(rng, c['subjects'], c, ok=lambda x: _peopled(x, c))
    cast = f and _facts(f, c).cast[:8]
    parts = {p: part for p in cast or () if (part := _part(p))}
    alone = lambda p: not any(q is not p and quizzes._one_person(parts[p], q[3]) for q in _facts(f, c).cast if q[3])      # not young and old
    asked = [p for p in parts if cast.index(p) < 6 and alone(p)]
    if not asked or len(parts) < 4:
        return None
    who = rng.choice(asked)
    near = sorted((p for p in parts if p is not who and same(p[1]) != same(who[1])), key=lambda p: abs(cast.index(p) - cast.index(who)))[:5]
    if len(near) < 3:
        return None
    return _question(rng, 'role', f'Who plays {parts[who]} in {f.label}?', who[1], [p[1] for p in rng.sample(near, 3)], f,
                     difficulty=film_pool.difficulty(f, [], _known(f, c) + (1 if cast.index(who) > 2 else 0)),
                     above=_posters(f) if cast.index(who) else None, after=_photos((*who, f)))       # a poster may name its star


def _step_up(level):
    """At least medium."""
    return film_pool.MEDIUM if level == film_pool.EASY else level


def _odd(rng, c):
    """Three films that share a director or a star, and one like them that doesn't."""
    ok = lambda x: _clear(x, c) and _peopled(x, c)
    roles = [('cast', _with(c)[0]), ('directors', _with(c)[1])]
    rng.shuffle(roles)
    for role, films_of in roles:
        f = _choose(rng, c['subjects'], c, ok=lambda x: ok(x) and any(len(films_of.get(n, ())) >= 3 for n in getattr(x, role)))
        if not f:
            continue
        who = rng.choice([n for n in getattr(f, role) if len(films_of.get(n, ())) >= 3])
        apart, three = _apart(c), [f]
        for x in rng.sample(films_of[who], len(films_of[who])):
            if x.key != f.key and ok(x) and all(apart(x, y) for y in three):
                three.append(x)
            if len(three) == 3:
                break
        odd = len(three) == 3 and film_pool.lookalikes(
            f, c['everyone'], rng, k=1, ok=lambda x: ok(x) and same(who) not in _facts(x, c).names, apart=lambda a, b: all(apart(a, y) for y in three))
        ids = {next((p[0] for p in getattr(_facts(x, c), role) if p[1] == who), None) for x in three}            # one person, by TMDB's id
        shared = odd and Counter(n for x in (*three, *odd) for n in _facts(x, c).names)
        if not odd or len(ids) > 1 or None in ids or [n for n, times in shared.items() if times > 2] != [same(who)]:
            continue
        films = rng.sample([*three, *odd], 4)
        person = next(p for p in getattr(_facts(f, c), role) if p[1] == who)
        ask, tell = (('have the same director', f'{who} directed the other three.') if role == 'directors'
                     else ('share one of their stars', f'{who} is in the other three.'))
        return _asked('odd', f'Three of these {ask}. Which is the odd one out?', [x.title for x in films], films.index(odd[0]), odd[0], ref=f.key,
                      difficulty=_step_up(film_pool.difficulty(f, odd, _known(f, c))), beside=_posters(*films), after=_photos((*person[:3], f)), more=tell)
    return None


def _link(rng, c):
    """Who's in both of two films, when there's one person who is."""
    ok = lambda x: _clear(x, c) and _peopled(x, c)
    stars = _with(c)[0]
    f = _choose(rng, c['subjects'], c, ok=lambda x: ok(x) and any(len(stars.get(n, ())) > 1 for n in x.cast))
    if not f:
        return None
    mine, apart = _facts(f, c), _apart(c)
    pairs = [(n, x) for n in f.cast for x in stars.get(n, ()) if x.key != f.key and ok(x) and apart(f, x)]
    for n, x in rng.sample(pairs, len(pairs)):
        theirs = _facts(x, c)
        who = next((p for p in mine.cast if p[1] == n), None)
        if not who or mine.names & theirs.names != {same(n)} or who[0] not in {p[0] for p in theirs.cast}:
            continue
        wrong = [rng.sample(others, k) for others, k in zip(([p for p in side.cast[:6] if same(p[1]) != same(n)] for side in (mine, theirs)),
                                                            rng.choice([(1, 2), (2, 1)])) if len(others) >= k]
        if len(wrong) == 2:
            return _question(rng, 'link', f'Who’s in both {f.label} and {x.label}?', n, [p[1] for side in wrong for p in side], f,
                             difficulty=_step_up(film_pool.difficulty(min(f, x, key=lambda y: y.votes), [], _known(f, c))), after=_photos((*who, f)))
    return None


def _names(rng, c):
    """A film from who's in it, by the names they go by there."""
    f = _choose(rng, c['subjects'], c, ok=lambda x: _peopled(x, c))
    parts = [p for x in (_facts(f, c).cast[:6] if f else ()) if (p := _part(x)) and re.match(r'[A-Z]', p) and not re.match(r'(?:The|A|An) ', p)][:3]
    if len(parts) < 3 or film_pool.giveaway(f.title)(' '.join(parts)) or len({same(p) for p in parts}) < 3:
        return None
    others = film_pool.lookalikes(f, c['everyone'], rng, apart=_apart(c), ok=lambda x: _peopled(x, c) and not any(
        quizzes._one_person(p, q[3]) for p in parts for q in _facts(x, c).cast if q[3]))
    return others and _question(rng, 'names', f'Which film are {parts[0]}, {parts[1]} and {parts[2]} in?', f.label, [x.label for x in others], f,
                                difficulty=film_pool.difficulty(f, others, _known(f, c)))


def _twin(rng, c):
    """Which of two films with one title someone directed."""
    known = {}
    for x in c['everyone']:
        if x.votes >= film_pool.KNOWN and x.directors and x.year and not _clear(x, c):
            known.setdefault(same(x.title), []).append(x)
    others = lambda f: [x for x in known.get(same(f.title), ()) if x.key != f.key and x.year != f.year
                        and not {same(d) for d in x.directors} & {same(d) for d in f.directors}]
    f = _choose(rng, c['subjects'], c, ok=lambda x: x in known.get(same(x.title), ()) and bool(others(x)))
    if not f:
        return None
    pair = sorted([f, rng.choice(others(f))], key=lambda x: x.year)
    return _asked('twin', f'Which version of {f.title} did {f.director} direct?', [str(x.year) for x in pair], pair.index(f), f,
                  notes=[f'{x.director} directed it' for x in pair])


def _absent(rng, c):
    f = _choose(rng, c['subjects'], c, ok=lambda x: _peopled(x, c))
    top = _facts(f, c).cast[:6] if f else []
    if len({same(p[1]) for p in top}) < 3:
        return None
    three = rng.sample(top, 3)
    odd = _alike_cast(rng, f, c, top.index(three[0]), k=1)
    if not odd or len({same(p[1]) for p in three}) < 3:
        return None
    four = rng.sample([*((*p, f) for p in three), *odd], 4)
    return _asked('absent', f'Who’s not in {f.label}?', [p[1] for p in four], four.index(odd[0]), f,
                  difficulty=film_pool.difficulty(f, [odd[0][-1]], _known(f, c)), beside=_photos(*four), more=f'{odd[0][1]} is in {odd[0][-1].title}.')


WEEK = timedelta(days=7)


def _town(rng, c):
    """Where a film's playing, when it's at one theatre: none of the others has had it lately either."""
    from app import Movie, Showtime, Theatre, _group_showtime_query
    now = c['now']
    rows = (_group_showtime_query(c['group']).filter(Showtime.start_time >= now - WEEK, Showtime.start_time < now + WEEK)
            .with_entities(Showtime.movie_id, Showtime.theatre_id, Showtime.start_time).all())
    ahead = [(m, t) for m, t, at in rows if at >= now]
    where = {}
    for m, t, _ in rows:
        where.setdefault(m, set()).add(t)
    playing, venues = {m for m, _ in ahead}, sorted({t for _, t in ahead})
    f = _choose(rng, [x for x in c['everyone'] if x.movie_id in playing], c, ok=lambda x: len(where[x.movie_id]) == 1 and _clear(x, c))
    if not f or len(venues) < 4:
        return None
    home, = where[f.movie_id]
    named = {t.id: t.name for t in Theatre.query.filter(Theatre.id.in_(venues))}
    return _question(rng, 'town', f'Where’s {f.title} playing this week?', named[home],
                     [named[t] for t in rng.sample([t for t in venues if t != home], 3)], f, difficulty=film_pool.EASY, above=_posters(f))


# ─── A film from its plot ─────────────────────────────────────────────────────

BLANK, BLANKS = '____', 3
PLOT = range(80, 340)                     # characters: long enough to tell, short enough to read


def _blanked(f, text, names):
    """The start of a plot with whatever names the film left blank, or None when that's more than BLANKS or it still does."""
    told = ''
    for sentence in re.split(r'(?<=[.!?])\s+(?=[A-Z“"])', text.strip()):
        if len(told) + len(sentence) >= PLOT.stop:
            break
        told = f'{told} {sentence}'.strip()
    for title in (f.title, re.split(r':| [-–] ', f.title)[0]):
        told = re.sub(rf'(?<!\w){re.escape(title)}(?!\w)', BLANK, told, flags=re.I) if len(title) > 3 else told
    tells = film_pool.giveaway(f.title, f.year, names=names)
    told = ' '.join(re.sub(r"^(\W*).*?((?:['’]s)?\W*)$", rf'\1{BLANK}\2', w) if BLANK not in w and tells(w) else w for w in told.split())
    told = re.sub(rf'{BLANK}(?: {BLANK})+', BLANK, told)
    return told if len(told) in PLOT and told.count(BLANK) <= BLANKS and not tells(told.replace(BLANK, ' ')) else None


def _plot(rng, c):
    import film_plots
    plots = film_plots.kept()
    f = _choose(rng, c['subjects'], c, ok=lambda x: x.tmdb_id in plots)
    told = f and _blanked(f, plots[f.tmdb_id], [*f.cast, *f.directors])
    others = told and _others(rng, f, c)
    return others and _question(rng, 'plot', f'Which film’s plot is this? “{told}”', f.label, [x.label for x in others], f,
                                difficulty=film_pool.difficulty(f, others, _known(f, c)))


# ─── The quiz games, as a question of the day ─────────────────────────────────
# Their own makers' rounds (quizzes.py), asked once of the whole club. A round about something asked lately isn't.

def _round(maker, rng, c):
    return maker(c['group'], rng, avoid=c['recent'])


def _film_of(state, c):
    """The film a round's about, unless the question of the day has been about it lately."""
    key = state['film']['key']
    return next((x for x in c['everyone'] if x.key == key), None) if key not in c['recent'] else None


def _still(rng, c):
    state = _round(quizzes._still_start, rng, c)
    f = state and _film_of(state, c)
    others = [x for x in c['everyone'] if x.label in state['options'] and x.key != f.key] if f else []
    if not f or not f.director or same(f.director) in {same(d) for x in others for d in x.directors}:
        return None                                           # nothing to go by if the still can't be shown
    return _asked('still', 'Which film is this from?', state['options'], state['answer'], f,
                  difficulty=film_pool.difficulty(f, others, _known(f, c)), instead=f'{f.director} directed it',
                  still={k: v for k, v in state.items() if k not in ('film', 'options', 'answer', 'token', 'step')})


def _emoji(rng, c):
    puzzles = emoji_plots.for_club(c['group'])
    f = _choose(rng, c['subjects'], c, ok=lambda x: bool(emoji_plots.kept_for(x, puzzles)))
    others = f and _others(rng, f, c)
    return others and _question(rng, 'emoji', f'Which film is this?\n{emoji_plots.kept_for(f, puzzles)}', f.label, [x.label for x in others], f,
                                difficulty=film_pool.difficulty(f, others, _known(f, c)))


def _who_said(rng, c):
    state = _round(quizzes._ws_start, rng, c)
    f = state and state['ref'] not in c['recent'] and _film_of(state, c)
    return f and _asked('who_said', f'Who says this in {f.label}?\n“{state["quote"]}”', state['options'], state['answer'], f, ref=state['ref'],
                        difficulty=film_pool.difficulty(f, [], _known(f, c)), above=_posters(f))


def _higher_lower(rng, c):
    state = _round(quizzes._hl_start, rng, c)
    pair = [x for b in (state or {}).get('chain', ()) for x in c['everyone'] if x.key == b['key'] and x.key not in c['recent']]
    if len(pair) < 2:
        return None
    first, then = pair
    return _asked('higher_lower', f'{first.title} came out in {first.year}. Did {then.title} come out before or after it?', ['Before', 'After'],
                  int(then.year > first.year), then, difficulty=film_pool.EASY if abs(then.year - first.year) >= 15 else film_pool.MEDIUM,
                  above=_posters(first, then), more=f'{then.title} came out in {then.year}.')


@dataclass(frozen=True)
class Kind:
    label: str                                # said beside "Question of the day"
    make: Callable
    pictures: bool = False                    # it's asked with some, when we have them
    alt: str | None = None                    # what its picture is said to be, where that mustn't say who or what it's of
    where: tuple = (DAILY, ANYTIME, CHALLENGE)
    first: bool = False                       # asked as soon as it can be, whoever's turn it is


KINDS = {
    'director': Kind('Who directed it', _director),
    'cast': Kind('Who’s in it', _cast_q),
    'first': Kind('Which came first', _first),
    'tagline': Kind('Name that tagline', _tagline),
    'quote': Kind('Name that line', _quote),
    'poster': Kind('Pick the poster', _poster, pictures=True),
    'order': Kind('Put in order', _order, pictures=True),
    'lie': Kind('Two truths and a lie', _lie, pictures=True),
    'face': Kind('Who’s in the photo', _face, pictures=True, alt='Photo of an actor'),
    'role': Kind('Who plays them', _role, pictures=True),
    'plot': Kind('Name that plot', _plot, where=(DAILY, ANYTIME)),          # too much to read in a challenge's 30 seconds
    'odd': Kind('Odd one out', _odd, pictures=True),
    'link': Kind('Connect two films', _link),
    'names': Kind('Film from its characters', _names),
    'twin': Kind('One title, two films', _twin),
    'absent': Kind('Who’s not in it', _absent, pictures=True),
    'town': Kind('This week in town', _town, pictures=True, where=(DAILY,)),         # an anytime question can wait past the week
    'awards': Kind('Awards night', award_questions.make, pictures=True, where=(DAILY,), first=True),
    **{game: Kind(quizzes.GAMES[game][1], make, pictures=game != 'emoji', where=(DAILY,))         # anytime, they're games of their own
       for game, make in (('still', _still), ('emoji', _emoji), ('who_said', _who_said), ('higher_lower', _higher_lower))},
}
