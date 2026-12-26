"""How somebody's stars sit next to everyone else's, film by film and all told: the rest of their club's, and audiences'.

  the club    the average of everybody else's last stars for a film, from two people or more. Only stars their club can already
              see (second_looks.Viewing.open), and never whose: with somebody's private ones in it, a number and a
              subtraction would give them away. Whoever turned "Your stats" off isn't counted, as in the club's own
  audiences   TMDB's score, of ten, halved. Letterboxd's own average would be the one to have, but its terms keep programs off
              its pages, its members' feeds don't say, and its API isn't given to projects like this one

  Rated       one film, with its stars and both of those
  of          the films in a tidbits.Look (a year, for one reader): what the stats and the cards say something about
  ever        all of them, for the panel on somebody's page and the bot's
  lean        what a lot of them come to: lower on so many, higher on so many, by how much on average
  next_to     one film's, for its page
"""
from datetime import datetime
from typing import NamedTuple

from once import once

SIDES = {'club': 'the rest of the club', 'audience': 'audiences'}
LABELS = {'club': 'The rest of the club', 'audience': 'Audiences'}
OTHERS = 2                       # people with stars for a film, before they're the rest of the club
VOTES = 50                       # at TMDB, before its score means anything
ENOUGH = 5                       # films on both sides, before they come to anything
SAME = .25                       # stars: up to here is about the same (they come in halves, so nothing's closer to 3.75 than 3½ and 4)
EVEN = .13                       # …and on average: closer than this rounds to nothing


class Rated(NamedTuple):
    film: object                 # tidbits.Film
    view: object                 # the tidbits.View those stars are from (None: they never said when)
    stars: float
    club: float | None           # the average of everybody else's…
    of: int                      # …and how many that is
    audience: float | None

    def gap(self, side):
        """How far over them it is; below zero, under."""
        theirs = getattr(self, side)
        return None if theirs is None else self.stars - theirs


class Lean(NamedTuple):
    films: int
    lower: int
    same: int
    higher: int
    average: float

    @property
    def way(self):
        return 'same' if abs(self.average) < EVEN else 'higher' if self.average > 0 else 'lower'

    @property
    def steady(self):
        """The average and most of the films say the same."""
        return self.way != 'same' and 2 * getattr(self, self.way) > self.films


# ─── Whose stars, and next to what ────────────────────────────────────────────

def last(facts, who, sees, start=None, end=None):
    """{Film.same: their last Viewing of it with stars this reader may see}"""
    out = {}
    for (uid, same), seen in facts.viewings.items():
        for it in seen if uid == who else ():
            if it.stars is not None and sees(it) and (not start or it.view.at >= start) and (not end or it.view.at < end):
                out[same] = it
    return out


def everyones(facts, posted=False, start=None, end=None):
    """{Film.same: {person: their last Viewing of it with stars}}: what the club can see, or (`posted`) what its channel has."""
    kept, this = facts.kept, ('stars', posted, start, end)
    if this not in kept:
        kept[this] = {}
        for (uid, same), seen in facts.viewings.items():
            it = next((it for it in reversed(seen) if it.stars is not None and (it.posted if posted else it.open)
                       and (not start or it.view.at >= start) and (not end or it.view.at < end)), None)
            if it and not facts.quiet(uid):
                kept[this].setdefault(same, {})[uid] = it
    return kept[this]


def _audiences():
    """{TMDB's id: its score, of five stars}"""
    from app import db, FilmFacts
    return once('audiences_stars', lambda: {tid: score / 2 for tid, score in db.session.query(FilmFacts.tmdb_id, FilmFacts.audience).filter(
        FilmFacts.audience.isnot(None), FilmFacts.votes >= VOTES)})


def at_tmdb(film, view):
    if film.movie:
        return film.movie.tmdb_id
    return film.key[1] if film.key[0] == 'tmdb' else getattr(view and view.row, 'poster_of', None)


def _beside(facts, who, given, posted=False, end=None):
    """[Rated] of {Film.same: (Film, View, stars)}"""
    theirs, scores, out = everyones(facts, posted, end=end), _audiences(), []
    for same, (film, view, stars) in given.items():
        rest = [it.stars for uid, it in theirs.get(same, {}).items() if uid != who]
        club = sum(rest) / len(rest) if len(rest) >= OTHERS else None
        out.append(Rated(film, view, stars, club, len(rest) if club is not None else 0, scores.get(at_tmdb(film, view))))
    return out


def of(look, whole=False):
    """The films `look.who` rated in that time. In the channel everyone else's stars are the ones it has seen, and so are theirs unless they're
    the one telling it. (`whole`: from what the club can see.)"""
    posted, theirs = look.aloud and not whole, look.said is not None and not whole
    given = last(look.about, look.who, lambda it: look.mine or (it.posted if theirs else it.open), look.start, look.end)
    return _beside(look.facts, look.who, {same: (it.view.film, it.view, it.stars) for same, it in given.items()}, posted, look.end)


def ever(group, uid, sees, mine=False, posted=False):
    """Every film they've rated. `sees`: (Viewing) → whether this reader may. `mine`: it's them, so what they brought in and never gave a day is
    there too. `posted`: the channel reads it, so everyone else's are the ones it has seen."""
    import tidbits
    facts = tidbits.facts(group)
    given = {same: (it.view.film, it.view, it.stars) for same, it in last(facts.theirs(uid) if mine else facts, uid, sees).items()}
    for same, film, stars in _some_time(group, uid) if mine else ():
        given.setdefault(same, (film, None, stars))
    return _beside(facts, uid, given, posted)


def _some_time(group, uid):
    """[(Film.same, Film, stars)] for the films we list that they rated and never said when they saw (their Letterboxd export)."""
    import stubs
    import tidbits
    from app import Movie
    rated = {movie_id: stars for _, _, movie_id, stars in stubs.older(group.id, [uid]) if stars is not None}
    films = [tidbits.Film(m.id, m.title, int(y) if (y := (m.release_year or '')[:4]).isdigit() else None, m.minutes, (), m.poster_url, m)
             for m in Movie.query.filter(Movie.id.in_(rated))] if rated else []
    return [(f.same, f, rated[f.key]) for f in films]


def lean(rated, side):
    """What their films come to next to one side, or None: not enough of them."""
    gaps = [gap for r in rated if (gap := r.gap(side)) is not None]
    if len(gaps) < ENOUGH:
        return None
    lower, higher = sum(gap < -SAME for gap in gaps), sum(gap > SAME for gap in gaps)
    return Lean(len(gaps), lower, len(gaps) - lower - higher, higher, sum(gaps) / len(gaps))


# ─── In words ─────────────────────────────────────────────────────────────────

def by(average):
    """'about half a star lower', 'about the same'"""
    from tidbits import a_star
    return 'about the same' if abs(average) < EVEN else f"{a_star(abs(average))} {'higher' if average > 0 else 'lower'}"


def says(it, side, name=None):
    """"You rate films about half a star lower than the rest of the club." `name`: whose, if it isn't yours."""
    than = 'as' if it.way == 'same' else 'than'
    return f"{f'{name} rates' if name else 'You rate'} films {by(it.average)} {than} {SIDES[side]}."


def counted(it):
    """"Lower on 14 of 20 films, higher on 4, about the same on 2.\""""
    most = sorted((w for w in ('lower', 'higher') if getattr(it, w)), key=lambda w: -getattr(it, w)) + ['same'] * bool(it.same)
    said = {'lower': 'lower on', 'higher': 'higher on', 'same': 'about the same on'}
    first, *rest = [f'{said[w]} {getattr(it, w)}' for w in most]
    return f"{first[:1].upper()}{first[1:]} of {it.films} films{''.join(f', {x}' for x in rest)}."


def _side(it, side, name):
    from tidbits import moved
    return {'key': side, 'label': LABELS[side], 'text': says(it, side, name), 'counted': counted(it), 'films': it.films, 'lower': it.lower, 'same': it.same,
            'higher': it.higher, 'way': it.way, 'by': '0' if it.way == 'same' else moved(it.average)}


def panel(group, user, viewer, films=False):
    """Somebody's stars next to everyone's, for them or for another member: {own, sides: [what they come to, next to each], films: with `films`, every
    one that's next to something}. Nothing (no sides) when there aren't enough, or it's somebody else's and they've turned their stats off."""
    mine = user.id == viewer.id
    if not mine and user.stats_shown is False:
        return {'own': False, 'sides': [], 'films': []}
    rated = ever(group, user.id, lambda it: mine or it.open, mine)
    sides = [_side(it, side, None if mine else user.name) for side in SIDES if (it := lean(rated, side))]
    return {'own': mine, 'sides': sides, 'films': [_film(r) for r in _in_order(rated)] if films and sides else []}


def _in_order(rated):
    """The ones that are next to something, the latest first."""
    return sorted((r for r in rated if r.club is not None or r.audience is not None),
                  key=lambda r: (r.view.at if r.view else datetime.min, r.film.title), reverse=True)


def _film(r):
    tenth = lambda n: None if n is None else round(n, 1)
    gap = lambda side: None if r.gap(side) is None else round(r.stars - tenth(getattr(r, side)), 1)         # (as anybody would work it out from the two)
    return {'id': r.film.movie.id if r.film.movie else None, 'title': r.film.title, 'year': r.film.year, 'poster_url': r.film.poster, 'stars': r.stars,
            'club': tenth(r.club), 'of': r.of, 'audience': tenth(r.audience), 'gaps': {side: gap(side) for side in SIDES}}


def next_to(group, uid, movie, stars):
    """For our `movie`'s page, where `uid` gave it `stars`: [{side, text, theirs, of}], one for each there is."""
    import tidbits
    if not stars:
        return []
    film = tidbits.Film(movie.id, movie.title, None, None, (), None, movie)
    r = _beside(tidbits.facts(group), uid, {film.same: (film, None, stars[-1])})[0]
    said = lambda gap: 'About the same as' if abs(gap) <= SAME else f'{tidbits.start(by(gap))} than'
    return [{'key': side, 'text': f'{said(gap)} {SIDES[side]}', 'theirs': round(getattr(r, side), 1), 'of': r.of if side == 'club' else None}
            for side in SIDES if (gap := r.gap(side)) is not None]
