"""What the Monday digest lists under who's going and what to plan, and in what order (digest.py publishes it on the site;
the bot posts the same).

  every week    what's rare, new in theatres and about to go, whichever there's any of
  taking turns  two more, from what the club has watched (films you've loved, ones you only know from home, more by a director
                you've been watching) or from the calendar (prints, late shows, a genre you like). Not last week's again,
                if there's another
  the order     whatever the club would care about most comes first, and gets the most room
  by day        a week of one-night showings is set out by day instead, unless last week's was

What the club has watched is only ever counted here, never whose it was: some of it is in a diary only its owner sees.
Whoever turned their stats off (User.stats_shown) isn't even counted.
"""
from collections import Counter
from datetime import timedelta
from typing import NamedTuple

import discover

ROOM = (5, 5, 4, 3, 3)            # how many films the first section gets, the second…
TURNS = 2                         # of the ones that take turns, this many (one more in a thin week)
LATELY = timedelta(days=120)      # what a club "has been watching"
LOVED = 4                         # stars
ENOUGH_SEEN = 40                  # films between them, before "nobody here has seen it" says anything
A_FEW = 3                         # fewer openings or last showings than this, and the ones just before them are listed too
JUST_OPENED = timedelta(days=10)
BY_DAY = 8, 4                     # films, over this many days, before a week can be set out by day
MOST_BY_DAY = 14                  # …and the most it lists


class Pick(NamedTuple):
    film: object                  # discover.Film
    show: object                  # the showing to say
    note: str | None = None       # why it's here
    interest: float = 0


class Section(NamedTuple):
    key: str
    title: str
    picks: list
    path: str | None = None       # all of them, on the site


# ─── What the club has watched ────────────────────────────────────────────────

class History:
    """What a club's members have seen, counted: {film: people} and the like. With everything they've brought in from
    Letterboxd, from before the club too: it's only ever a number here."""

    def __init__(self, group, now):
        import stubs
        import tidbits
        facts = tidbits.facts(group)
        counts = lambda uid: not facts.quiet(uid)
        self.seen, self.out, self.home, self.stars, lately, rated = {}, {}, {}, {}, {}, {}
        for uid, tmdb_id, movie_id, stars in stubs.older(group.id, facts.members):
            if counts(uid):
                film = ('tmdb', tmdb_id) if tmdb_id else movie_id
                self.seen.setdefault(film, set()).add(uid)     # (nobody knows where: it isn't in `home`)
                if stars is not None:
                    rated[film, uid] = stars
        for v in facts.views:
            if counts(v.who):
                self.seen.setdefault(v.film.same, set()).add(v.who)
                (self.out if v.out else self.home).setdefault(v.film.same, set()).add(v.who)
                if v.at >= now - LATELY:
                    lately[v.film.same] = v.film
        for (uid, film), viewings in facts.viewings.items():
            stars = [x.stars for x in viewings if x.stars is not None]
            if stars and counts(uid):
                rated[film, uid] = stars[-1]
        for (film, _), stars in rated.items():
            self.stars.setdefault(film, []).append(stars)
        self.genres = Counter(g for f in lately.values() for g in f.genres)
        self.lately = len(lately)
        self.directors = {}                                    # {name: the films of theirs somebody's seen lately}
        for f in lately.values():
            for name in _directors(f.movie):
                self.directors.setdefault(name, set()).add(f.same)

    def liking(self, f):
        """How much of what they watch is like this one, 0 to 3."""
        return 3 * max((self.genres[g] / self.lately for g in f.genres), default=0) if self.lately else 0


def _same(movie):
    return ('tmdb', movie.tmdb_id) if movie.tmdb_id else movie.id


def _directors(movie):
    return [d.strip() for d in ((movie.director if movie else None) or '').split(',') if d.strip()]


# ─── The ones that take turns ─────────────────────────────────────────────────
# Each: f(the week's films, History, ctx) -> Section, or None when there isn't enough of it to say.

def _of_you(n):
    import tidbits
    return f'{tidbits.number(n)} of you'


def _loved(films, seen, ctx):
    likes = {f: sum(1 for s in seen.stars.get(_same(f.movie), ()) if s >= LOVED) for f in films}
    of = lambda f: len(seen.stars.get(_same(f.movie), ()))
    return Section('loved', "Films you've loved", [Pick(f, f.rare_show, f'{_of_you(n)} gave it four stars or more', 2 + n)
                                                   for f, n in likes.items() if n > 1 and n > of(f) / 2])


def _from_home(films, seen, ctx):
    only = {f: len(seen.home.get(_same(f.movie), set()) - seen.out.get(_same(f.movie), set())) for f in films}
    return Section('from_home', 'Seen at home, now at a theatre',
                   [Pick(f, f.rare_show, f'{_of_you(n)} saw it at home', 1 + n) for f, n in only.items() if n > 1])


def _director(films, seen, ctx):
    import tidbits
    out = []
    for f in films:
        name, theirs = max(((d, seen.directors.get(d, set()) - {_same(f.movie)}) for d in _directors(f.movie)), key=lambda x: len(x[1]), default=(None, ()))
        if len(theirs) > 1:
            out.append(Pick(f, f.next, f"you've seen {tidbits.number(len(theirs))} others by {name} lately", 1 + len(theirs)))
    return Section('director', "More from directors you've been watching", out)


def _unseen(films, seen, ctx):
    if len(seen.seen) < ENOUGH_SEEN:
        return None
    return Section('unseen', 'Nobody here has seen it yet', [
        Pick(f, f.rare_show, why, 1 + seen.liking(f)) for f in films if _same(f.movie) not in seen.seen and f.year and f.year <= ctx['year'] - discover.REPERTORY_AGE
        and (why := discover._award(f) or discover._critics(f))])


def _genre(films, seen, ctx):
    """The one they watch most of (not drama: that's most films), when there's plenty of it on."""
    from taste import GENRE_LABELS
    top = [g for g, n in seen.genres.most_common() if g in GENRE_LABELS and g != 'drama' and n >= 5 and n >= seen.lately / 6][:2]
    on = {g: [f for f in films if g in f.genres and _find(f)] for g in top}
    g = next((g for g in top if len(on[g]) >= A_FEW), None)
    return g and Section('genre', f'{GENRE_LABELS[g]}, since you watch a lot of it', [Pick(f, f.rare_show, None, seen.liking(f)) for f in on[g]],
                         discover.browse_path({'when': 'week', 'genres': g}))


def _themed(key, title, note):
    def made(films, seen, ctx):
        on = [Pick(f, *found, .5 + seen.liking(f)) for f, _ in discover.shelf(key, {f.movie.id: f for f in films}, ctx) if (found := note(f))]
        return Section(key, title, on, _browse(key)) if len(on) >= A_FEW else None
    return made


def _print_of(f):
    show = next((s for s in f.shows if any(p in (s.format_label or '') for p in discover.FILM_PRINTS)), None)
    return show and (show, None)                                 # (its format is said beside it)


def _find(f, show=None):
    """One they might not have come across: an older film, or somewhere small. (Every multiplex has a 9:45, and a comedy.)"""
    import places
    return bool(f.year and f.year <= places.today_in().year - discover.REPERTORY_AGE
                or {s.theatre.slug for s in ([show] if show else f.shows)} & places.arthouse_slugs())


TAKING_TURNS = [_loved, _from_home, _director, _unseen, _genre, _themed('on-film', 'On film', _print_of),
                _themed('events', 'More than a screening', lambda f: (f.rare_show, ', '.join(f.events[:2]))),
                _themed('late-night', 'Late shows', lambda f: _find(f, discover._late(f)) and (discover._late(f), None))]


# ─── New in theatres, and about to go ─────────────────────────────────────────

def _run(group, films):
    """{film's id: (its first showing, its last, how many there are)} at the club's theatres, past ones too."""
    from app import db, Showtime, _group_showtime_query
    return {mid: (first, last, n) for mid, first, last, n in _group_showtime_query(group).with_entities(
        Showtime.movie_id, db.func.min(Showtime.start_time), db.func.max(Showtime.start_time), db.func.count(Showtime.id))
        .filter(Showtime.movie_id.in_(films)).group_by(Showtime.movie_id)} if films else {}


def _new(now, picks, films, run, ctx):
    """What opens this week, and if that's hardly anything, what has just opened."""
    more = lambda f: f'and at {_more_theatres(len(f.venues) - 1)}' if len(f.venues) > 1 else None
    out = [Pick(f, s, more(f)) for f, s, _ in picks['opening']]
    just = [] if len(out) >= A_FEW else [
        Pick(f, f.next, f"opened {run[mid][0].strftime('%A' if now - run[mid][0] < timedelta(days=6) else '%-m/%-d')}", -.5) for mid, f in films.items()
        if f.year and f.year >= ctx['year'] - 1 and now - JUST_OPENED <= run[mid][0] < now and run[mid][2] >= A_FEW]
    return Section('opening', 'New in theatres' if just else 'Opening this week', out + just, None if just else _browse('opening'))


def _going(now, picks, films, run):
    """Last showings. If there's hardly any we're sure of, the ones with one or two left on the calendar: a run can still be
    added to, so it says only that."""
    out = [Pick(f, s) for f, s, _ in picks['last_chance']]
    sure = {p.film.movie.id for p in out}
    few = [] if len(out) >= A_FEW else [
        Pick(f, f.next, f"{'the only one' if len(f.shows) == 1 else 'two'} left on the calendar", -.5) for mid, f in films.items()
        if mid not in sure and len(f.shows) <= 2 and run[mid][1] == f.shows[-1].start_time and run[mid][0] < now and run[mid][2] >= A_FEW + len(f.shows)]
    return Section('last_chance', 'Last chance', out + few, None if few else _browse('last-chance'))


def _browse(shelf):
    return discover.browse_path({'when': 'week', 'shelf': shelf})


# ─── All of it ────────────────────────────────────────────────────────────────

def arrange(group, now, picks, films, ctx, last=None):
    """{layout: 'kinds' | 'days', kinds: [which sections], sections: [{key, title, rows, more, path}]} for the week, each film in
    one of them at most. `picks`: discover.weekly's; `films`: the week's; `last`: what the last digest was ({layout, kinds})."""
    seen, last = History(group, now), last or {}
    liked = lambda f: 1.5 * min(f.wanted, 4) + 2 * bool(f.going) + min(2, max(0, f.rare_score) / 3) + seen.liking(f) + any(
        len(seen.directors.get(d, ())) > 1 for d in _directors(f.movie))
    weigh = lambda section, more=0: section._replace(picks=sorted(
        (p._replace(interest=p.interest + liked(p.film) + more) for p in section.picks), key=lambda p: (-p.interest, p.show.start_time)))
    run = _run(group, films)
    going = _going(now, picks, films, run)
    leaving = {p.film.movie.id for p in going.picks}                 # (a film on its way out can look like a one-off)
    rare = Section('rare', 'Rare this week', [Pick(f, s, ' · '.join(why)) for f, s, why in picks['rare'] if f.movie.id not in leaving], _browse('rare'))
    every = [weigh(s) for s in (rare, going, _new(now, picks, films, run, ctx)) if s.picks]
    top = lambda s: sum(p.interest for p in s.picks[:3])
    every.sort(key=top, reverse=True)
    shown, chosen = {f.movie.id for f, _, _ in picks['plans']}, []

    def take(section):
        kept = [p for p in section.picks if p.film.movie.id not in shown][:ROOM[min(len(chosen), len(ROOM) - 1)]]
        if kept:
            chosen.append((section, kept))
            shown.update(p.film.movie.id for p in kept)
    for s in every:
        take(s)
    turns, was = [], set(last.get('kinds') or ())
    everywhere = {f.movie.id for f, _ in discover.shelf('blockbusters', films, ctx)}             # (nobody needs telling)
    for find in TAKING_TURNS:
        s = find([f for f in films.values() if f.movie.id not in shown | everywhere], seen, ctx)
        if s and s.picks:
            s = weigh(s)
            turns.append((s.key in was, -top(s), s))
    most = len(chosen) + TURNS + (len(chosen) < 2)
    for _, _, s in sorted(turns, key=lambda t: t[:2]):
        if len(chosen) < most:                                 # (one whose films another of these has just listed isn't anybody's turn)
            take(s)
    out = {'layout': 'kinds', 'kinds': [s.key for s, _ in chosen]}
    if by_day := last.get('layout') != 'days' and _by_day(chosen):
        return {**out, 'layout': 'days', 'sections': by_day}
    return {**out, 'sections': [{'key': s.key, 'title': s.title, 'rows': [_row(p) for p in sorted(kept, key=lambda p: p.show.start_time)],
                                 'more': sum(1 for p in s.picks if p.film.movie.id not in shown) if s.path else 0, 'path': s.path} for s, kept in chosen]}


def _more_theatres(n):
    import tidbits
    return f"{tidbits.number(n)} more theatre{'' if n == 1 else 's'}"


def _row(p, *before):
    import digest
    return {**digest.showtime_brief(p.show), 'note': ', '.join(x for x in (*before, p.note) if x) or None}


SAID_BY_DAY = {'rare': None, 'last_chance': 'last chance', 'opening': 'new'}      # why it's there, where there's no heading to say it


def _by_day(chosen):
    """The same films, a section a day, or None: only for a week that's mostly one-night showings, spread over it."""
    all_, (films, days) = [(s.key, p) for s, kept in chosen for p in kept], BY_DAY
    once = sum(1 for _, p in all_ if len(p.film.shows) == 1)
    if len(all_) < films or once < .6 * len(all_) or len({p.show.start_time.date() for _, p in all_}) < days:
        return None
    best = sorted(all_, key=lambda x: -x[1].interest)[:MOST_BY_DAY]
    out = {}
    for key, p in sorted(best, key=lambda x: x[1].show.start_time):
        out.setdefault(p.show.start_time.date(), []).append(_row(p, SAID_BY_DAY.get(key)))
    return [{'key': day.isoformat(), 'title': day.strftime('%A %-m/%-d'), 'rows': rows, 'more': 0, 'path': None} for day, rows in out.items()]
