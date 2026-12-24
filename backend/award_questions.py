"""After an awards night, one question of the day from the club's own ballot, once its answers are in: which of these won?
The wrong answers are the ones the club picked most, and it's as hard as the club found it."""
from datetime import timedelta

import film_pool
import poll_ai

RECENTLY = timedelta(days=4)         # after the answers are in: a question already up that morning goes first
CHOICES = 4
ENOUGH = 3                           # ballots, before it says how many had it


def make(rng, c):
    """The question, or None: no awards ballot was finished lately, or its question's been asked."""
    from app import Poll, _utcnow_naive
    done = Poll.query.filter(Poll.group_id == c['group'].id, Poll.status == 'scored', Poll.scoring_mode != 'none',
                             Poll.scored_at >= _utcnow_naive() - RECENTLY).order_by(Poll.scored_at.desc(), Poll.id.desc())
    for poll in done:
        if poll_ai.AWARDS.search(poll.title) and f'poll:{poll.id}' not in c['recent']:
            asks = [(cat, four) for cat in poll.categories if (four := _choices(cat, rng))]
            if asks:
                return _ask(poll, *rng.choice(asks), rng)
    return None


def _choices(cat, rng):
    """The winner, then the three the club picked most, or None without four that can be told apart."""
    won = next((o for o in cat.options if o.id == cat.correct_option_id), None)
    if not won:
        return None
    picked = lambda o: sum(v.option_id == o.id for v in cat.votes)
    four, names = [won], {film_pool.same_title(won.text)}
    if any(o is not won and film_pool.same_title(o.text) in names for o in cat.options):
        return None                                           # nominated twice: which one won isn't in the name
    for o in sorted(rng.sample(cat.options, len(cat.options)), key=picked, reverse=True):
        if film_pool.same_title(o.text) not in names:
            names.add(film_pool.same_title(o.text))
            four.append(o)
    return four[:CHOICES] if len(four) >= CHOICES else None


def _ask(poll, cat, four, rng):
    import question_pictures
    won, voted = four[0], {v.user_id for v in cat.votes}
    had = {v.user_id for v in cat.votes if v.option_id == won.id}
    share = len(had) / len(voted) if voted else .5
    shown = rng.sample(four, len(four))
    more = None if len(voted) < ENOUGH else f"{len(had) or 'None'} of the {len(voted)} of you who picked had it."
    return {'kind': 'awards', 'prompt': f"{poll.title.rstrip('.:?! ')}, {cat.title.rstrip('.:?! ')}: which of these won?",
            'options': [o.text for o in shown], 'answer': shown.index(won), 'shape': None, 'ref': f'poll:{poll.id}',
            'movie_id': won.to_dict()['extra'].get('movie_id'), 'tmdb_id': None,
            'difficulty': film_pool.EASY if share > 2 / 3 else film_pool.HARD if share < 1 / 3 else film_pool.MEDIUM,
            'show': {k: v for k, v in (('beside', question_pictures.of_answers(shown)), ('more', more)) if v} or None}
