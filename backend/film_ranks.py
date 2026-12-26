"""The club's own ranking of the films it has rated: every one of them, by its members' stars.

  whose stars  the last ones each member gave it that their club can see, and nobody's who turned "Your stats" off (star_gaps.everyones).
               In the channel, only what's been posted there. It's said how many that is, and never whose
  order        by the average, as if FEW more of you had given it what the club usually gives: one person's five stars don't go
               over what six of you gave four and a half. What's shown is the plain average
  place        films that are level share it: 1, 1, 3

  ranking      all of them, best first
  board        the same for the site and the bot, with the reader's own stars
  stat         one film's place, or the top five, as something to share: in the shape of the rest of the stats (tidbits.tidbit)
"""
from typing import NamedTuple

import star_gaps
import tidbits

FEW = 2
TOP = 5
KEYS = ('film_rank', 'top_films')        # the stats that are this file's: `film_rank:club:t949` and `top_films:club:all`


class Placed(NamedTuple):
    film: object                 # tidbits.Film
    view: object                 # the latest viewing with stars
    place: int
    average: float
    of: int                      # how many of them gave it stars


def ranking(facts, posted=False, start=None, end=None):
    """[Placed], best first. `posted`: by what the club's channel has seen. `start`, `end`: only stars from that time."""
    kept, this = facts.kept, ('ranking', posted, start, end)
    if this not in kept:
        rated = list(star_gaps.everyones(facts, posted, start, end).values())
        every = [it.stars for who in rated for it in who.values()]
        usual = sum(every) / len(every) if every else 0
        found = []
        for who in rated:
            stars, last = [it.stars for it in who.values()], max(who.values(), key=lambda it: it.view.at)
            found.append((round((sum(stars) + FEW * usual) / (len(stars) + FEW), 6), len(stars), sum(stars) / len(stars), last.view))
        found.sort(key=lambda f: (-f[0], -f[1], f[3].film.title.casefold(), f[3].film.year or 0))
        kept[this], place = [], 0
        for i, (score, of, average, view) in enumerate(found):
            place = place if i and score == found[i - 1][0] else i + 1
            kept[this].append(Placed(view.film, view, place, average, of))
    return kept[this]


def ref(film, view=None):
    """What a film is called in a stat's name: by TMDB's number, or ours. None: it has neither, so there's nothing to ask for it by."""
    number = star_gaps.at_tmdb(film, view)
    return f't{number}' if number else f'm{film.movie.id}' if film.movie else None


def stars_from(average, of):
    """'4.3 stars from five of you'"""
    return f"{tidbits.average(average)} star{'' if average <= 1 else 's'} from {tidbits.number(of)} of you"


def in_words(p, total):
    """"Heat is number 3 of the 41 films the club has rated, with 4.3 stars from five of you.\""""
    if total == 1:
        return f'{p.film.title} is the first film the club has rated: {stars_from(p.average, p.of)}.'
    return f"{p.film.title} is {'the top one' if p.place == 1 else f'number {p.place}'} of the {total} films the club has rated, with {stars_from(p.average, p.of)}."


# ─── To share ─────────────────────────────────────────────────────────────────

def stat(facts, key, which, posted=False):
    """One of KEYS in the shape of a tidbit, or None: it isn't there. `which`: a film's `ref`, or 'all'."""
    ranked = ranking(facts, posted)
    if key == 'top_films':
        return _top(ranked) if which == 'all' else None
    p = next((p for p in ranked if ref(p.film, p.view) == which), None)
    return p and _shape(f'film_rank:club:{which}', in_words(p, len(ranked)), "The club's ranking", f'{p.place} of {len(ranked)}, {p.film.title}', f'#{p.place}', f'of {len(ranked)}', p.film)


def _top(ranked):
    top = ranked[:TOP]
    if len(ranked) < TOP:
        return None
    return _shape('top_films:club:all', f"The club's top {tidbits.number(TOP)} of the {len(ranked)} films it has rated: {tidbits.both([p.film.title for p in top])}.", "The club's top films", top[0].film.title,
                  str(len(ranked)), 'films rated', top[0].film)


def _shape(name, text, label, short, number, unit, film):
    return {'name': name, 'text': text, 'label': label, 'short': short, 'number': number, 'unit': unit, 'picture': {'poster': film.poster, 'icon': 'records'},
            'film': {'id': film.movie.id if film.movie else None, 'title': film.title}}


# ─── To look at ───────────────────────────────────────────────────────────────

def _row(p, yours=None):
    return {'place': p.place, 'id': p.film.movie.id if p.film.movie else None, 'title': p.film.title, 'year': p.film.year, 'poster_url': p.film.poster,
            'average': round(p.average, 1), 'of': p.of, 'yours': yours}


def board(group, viewer=None, posted=False, most=None):
    """{total, films: [{place, id, title, year, poster_url, average, of, yours}]}, best first. `viewer`: whose stars `yours` are."""
    facts = tidbits.facts(group)
    ranked = ranking(facts, posted)
    mine = star_gaps.last(facts.theirs(viewer.id), viewer.id, lambda it: True) if viewer else {}
    return {'total': len(ranked), 'films': [_row(p, mine[p.film.same].stars if p.film.same in mine else None) for p in ranked[:most]]}


def of_film(group, movie, posted=False):
    """(Placed, how many there are) for one of our films, or (None, how many)."""
    ranked, same = ranking(tidbits.facts(group), posted), ('tmdb', movie.tmdb_id) if movie.tmdb_id else movie.id
    return next((p for p in ranked if p.film.same == same), None), len(ranked)
