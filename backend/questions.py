"""How a trivia question looks on the site and in Discord, and what counts as an answer to it. The kinds there are, and what
one of them makes: question_kinds.py. When they're asked, one answer each, and what it pays: trivia.py."""
import json
from itertools import permutations

import film_pool
import question_pictures
from question_kinds import KINDS, ORDER, length, number_of, order_of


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
    return bool(show.get('above') or show.get('beside') or show.get('still'))


def _missed(q):
    """What to say to someone who got it wrong, where the choices themselves don't."""
    if q.get('shape') == ORDER or q['options'] == ['Before', 'After']:
        return 'Not quite.'
    return 'That one’s true.' if q['kind'] == 'lie' else f"It was {in_words(q, q['answer'])}."


def _fact(q, notes):
    """A thing or two about its film that the question hasn't said. None for one that isn't about a film we know."""
    from app import db, FilmFacts, Movie, PoolFilm
    film = (db.session.get(Movie, q['movie_id']) if q.get('movie_id') else
            PoolFilm.query.filter_by(tmdb_id=q['tmdb_id']).first() if q.get('tmdb_id') else None)
    if not film:
        return None
    facts = db.session.get(FilmFacts, film.tmdb_id) if film.tmdb_id else None
    year = str((film.release_year if q.get('movie_id') else film.year) or '')[:4]
    directors = [d[1] for d in json.loads(facts and facts.directors_json or '[]')][:2]
    runs = facts and facts.runtime and length(facts.runtime)
    told = ' '.join([q['prompt'], *q['options'], *(n for n in notes or () if n)])
    new = [(directors, lambda it: f"{' and '.join(directors)} directed {it}."), (year and [year], lambda it: f'{it} came out in {year}.'),
           (runs and [runs], lambda it: f'{it} runs {runs}.')]
    said = [say for words, say in new if words and not any(w in told for w in words)][:2]
    return ' '.join(say(film.title if n == 0 else 'it' if say is new[0][1] else 'It') for n, say in enumerate(said)) or None


def view(q, done=False, choice=None, still=lambda: None):
    """A question for showing, on the site and in Discord. The right answer, and all that tells it, only when it's
    `done`; `choice`: what they answered; `still`: where its still is, as much of it as they may see."""
    kind, show = KINDS.get(q['kind']), q.get('show') or {}
    out = {'kind': q['kind'], 'what': kind and kind.label, 'prompt': q['prompt'], 'options': q['options'],
           'shape': q.get('shape') or 'pick', 'difficulty': q.get('difficulty') or film_pool.MEDIUM}
    above, beside = question_pictures.show(show.get('above'), big=True), question_pictures.show(show.get('beside'))
    if above:
        out['above'] = [{'url': p['url'], 'alt': (kind and kind.alt) or f"The poster of {p['of']}", 'asked': bool(kind and kind.alt)} for p in above]
    if show.get('still') and (url := still()):
        out['above'] = [{'url': url, 'alt': 'A still from a film', 'asked': True}]          # asked: it's what the question's about
    if show.get('instead') and 'above' not in out:             # a hint: nobody gets it beside the picture
        out['instead'] = show['instead']
    if beside:
        out['beside'] = [p['url'] for p in beside]
    if not done:
        return out
    out.update(answer=q['answer'], right=in_words(q, q['answer']), missed=_missed(q), notes=show.get('notes'),
               more=show.get('more') or _fact(q, show.get('notes')),
               after=[{'url': p['url'], 'alt': p['of']} for p in question_pictures.show(show.get('after'), big=True) or ()])
    if q.get('shape') == ORDER:
        out['order'] = order_of(q['answer'], len(q['options']))
        out['yours'] = order_of(choice, len(q['options'])) if choice is not None else None
    return out
