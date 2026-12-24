"""The kinds of trivia question, and how one looks. trivia.py asks them: whose day it is, how kinds take turns, one
answer each, and what it pays.

A kind (KINDS) picks something to ask about and returns a question, or None when it can't:
  kind, prompt, options         what's asked, and two to four choices
  answer                        the right choice's index; to put in order, the right order as one number (number_of)
  shape                         ORDER, or None: pick one
  ref, movie_id, tmdb_id        what it's about: not asked about again for a while, and shown once it's answered
  difficulty                    easy | medium | hard (film_pool.difficulty)
  show                          what goes with the words, or None. Its pictures are question_pictures.py's references:
      above, beside             pictures over the question; or one for each choice
      instead                   what to say where `above` would be when it can't be shown
      after, notes, more        only once it's answered: pictures, a line for each choice, a line for all of it

One right answer, always. When something we'd need to be sure of isn't known, the film isn't asked about."""
from dataclasses import dataclass
from itertools import permutations
from typing import Callable

import film_facts
import film_pool
import question_pictures
import quote_facts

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


def read_choice(q, choice):
    """What someone answered, as the number that's kept: a choice's index, or to put in order, all of them in theirs
    ([2, 0, 1, 3], or its number). None if it isn't an answer to this question."""
    n = len(q['options'])
    if q.get('shape') == ORDER:
        if isinstance(choice, list):
            return number_of(choice) if all(type(i) is int for i in choice) and sorted(choice) == list(range(n)) else None
        n = len(list(permutations(range(n))))
    return choice if type(choice) is int and 0 <= choice < n else None


def refused(q):
    """What to say to someone whose answer wasn't one."""
    return 'Put all of them in order.' if q.get('shape') == ORDER else 'Pick one of the answers.'


# ─── How a question looks ─────────────────────────────────────────────────────

def in_words(q, choice):
    """An answer to it, in words. None for one there's no such choice for."""
    if read_choice(q, choice) is None:
        return None
    return ', '.join(q['options'][i] for i in order_of(choice, len(q['options']))) if q.get('shape') == ORDER else q['options'][choice]


def pictured(q):
    """Whether a question is asked with pictures."""
    show = q.get('show') or {}
    return bool(show.get('above') or show.get('beside'))


def view(q, done=False, choice=None):
    """A question for showing, on the site and in Discord. The right answer, and all that tells it, only when it's
    `done`; `choice`: what they answered."""
    kind, show = KINDS.get(q['kind']), q.get('show') or {}
    out = {'kind': q['kind'], 'what': kind and kind.label, 'prompt': q['prompt'], 'options': q['options'],
           'shape': q.get('shape') or 'pick', 'difficulty': q.get('difficulty') or film_pool.MEDIUM}
    above, beside = question_pictures.show(show.get('above'), big=True), question_pictures.show(show.get('beside'))
    if above:
        out['above'] = [{'url': p['url'], 'alt': kind.alt or f"The poster of {p['of']}"} for p in above]
    if show.get('instead'):
        out['instead'] = show['instead']
    if beside:
        out['beside'] = [p['url'] for p in beside]
    if not done:
        return out
    out.update(answer=q['answer'], right=in_words(q, q['answer']), notes=show.get('notes'), more=show.get('more'),
               after=[{'url': p['url'], 'alt': p['of']} for p in question_pictures.show(show.get('after'), big=True) or ()])
    if q.get('shape') == ORDER:
        out['order'] = order_of(q['answer'], len(q['options']))
        out['yours'] = order_of(choice, len(q['options'])) if choice is not None else None
    return out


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
    twice = film_pool.shared_titles(c['everyone'])                # which Superman? The choices don't say
    clear = lambda x: bool(x.year) and film_pool.same_title(x.title) not in twice
    f = _choose(rng, c['subjects'], c, ok=clear)
    if not f:
        return None
    ranked = sorted((x for x in c['everyone'] if x.key != f.key and clear(x)), key=lambda x: -film_pool.similarity(f, x))
    picks, years = [f], {f.year}
    for x in rng.sample(ranked[:top], min(top, len(ranked))) + ranked[top:]:
        if x.year not in years:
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
    return film_pool.lookalikes(f, c['everyone'], rng, ok=lambda x: not film_pool.same_series(f.title, x.title))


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




@dataclass(frozen=True)
class Kind:
    label: str                                # said beside "Question of the day"
    make: Callable
    pictures: bool = False                    # it's asked with some, when we have them
    alt: str | None = None                    # what its picture is said to be, where that mustn't say who or what it's of
    where: tuple = (DAILY, ANYTIME, CHALLENGE)


KINDS = {
    'director': Kind('Who directed it', _director),
    'cast': Kind('Who’s in it', _cast_q),
    'first': Kind('Which came first', _first),
    'tagline': Kind('Name that tagline', _tagline),
    'quote': Kind('Name that line', _quote),
}
