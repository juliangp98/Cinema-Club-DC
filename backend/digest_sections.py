"""What the Monday digest lists under who's going and what to plan, and in what order (digest.py publishes it on the site;
the bot posts the same).

  every week    what's rare, new in theatres and about to go, whichever there's any of
  taking turns  two more, from what the club has watched (films you've loved, ones you only know from home, more by a director
                you've been watching) or from the calendar: Discover's own shelves, a double feature, somebody with a run of films on
                (Spotlight), and what's been announced with no tickets yet. Not last week's again, if there's another, and the
                longer it's been, the sooner it's back. The films of a double feature or a spotlight are said there, not above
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
LONG_AGO = 6                      # digests, after which it's as if a section had never been in one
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
    then: object = None           # a double feature's second film, and its showing
    second: object = None

    @property
    def ids(self):
        return {f.movie.id for f in (self.film, self.then) if f}


class Section(NamedTuple):
    key: str
    title: str
    picks: list
    path: str | None = None       # its place on the site: Discover's shelf, or the nearest thing to it there is
    rows: tuple = ()              # said as they are, instead of picks: films with no showing to say yet
    least: int = 1                # fewer than this left to list, and it isn't said
    whole: bool = True            # what's there is this and nothing else, so "3 more" can be said of it
    see: str = 'On the site'      # what a link there says, when there's no "3 more" to say
    here: bool = True             # all that's listed is there. If only some is, the heading doesn't lead there: `see` says what does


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
    """One of Discover's shelves. `note`: (the showing to say, why) for a film on it, or nothing to leave it out."""
    def made(films, seen, ctx):
        on = [Pick(f, *found, .5 + seen.liking(f)) for f, _ in discover.shelf(key, {f.movie.id: f for f in films}, ctx) if (found := note(f))]
        return Section(key, title, on, _browse(key), least=2) if len(on) >= A_FEW else None
    return made


def _print_of(f):
    show = next((s for s in f.shows if any(p in (s.format_label or '') for p in discover.FILM_PRINTS)), None)
    return show and (show, None)                                 # (its format is said beside it)


def _find(f, show=None):
    """One they might not have come across: an older film, or somewhere small. (Every multiplex has a 9:45, and a comedy.)"""
    import places
    return bool(f.year and f.year <= places.today_in().year - discover.REPERTORY_AGE
                or {s.theatre.slug for s in ([show] if show else f.shows)} & places.arthouse_slugs())


def _big_show(f):
    show = next((s for s in f.shows if any(b in (s.format_label or '') for b in discover.BIG_FORMATS)), None)
    return show and (show, None)


def _if_found(why=lambda f: None):
    return lambda f: _find(f) and (f.rare_show, why(f))


def _old(f):
    return str(f.year) if f.year and f.year <= _this_year() - discover.REPERTORY_AGE else None


def _this_year():
    import places
    return places.today_in().year


def _length(f):
    hours, minutes = divmod(f.movie.runtime_minutes or 0, 60)
    return f'{hours}h {minutes:02d}m' if hours else f'{minutes} minutes'


TAKING_TURNS = [_loved, _from_home, _director, _unseen, _genre, _themed('on-film', 'On film', _print_of),
                _themed('events', 'More than a screening', lambda f: (f.rare_show, ', '.join(f.events[:2]))),
                _themed('late-night', 'Late shows', lambda f: _find(f, discover._late(f)) and (discover._late(f), None)),
                _themed('one-night', 'One night only', _if_found(_old)),
                _themed('big-screen', 'On the biggest screens', _big_show),
                _themed('classics', 'Classics', _if_found(_old)),
                _themed('awards', 'Award winners', _if_found(discover._award)),
                _themed('critics', 'What critics loved', _if_found(discover._critics)),
                _themed('arthouse', 'Small releases', lambda f: (f.rare_show, None)),
                _themed('documentaries', 'Documentaries', lambda f: (f.rare_show, None)),
                _themed('horror', 'Something to watch through your fingers', lambda f: (f.rare_show, _old(f))),
                _themed('short', 'Under 95 minutes', _if_found(_length)),
                _themed('epics', 'Clear your evening', _if_found(_length))]


# ─── A double feature, somebody with a run of films on, and what's coming ─────

PLAIN = {'drama', 'comedy', 'action', 'adventure', 'thriller', 'family'}        # sharing one of these is no reason to see both


def _together(a, b, first, second):
    """Why two films go together: (how good a reason, what it is), or None. Being on one after the other isn't one."""
    import tidbits
    shared = lambda role: next((n for r, n in discover.people(a) if r == role and (r, n) in discover.people(b)), None)
    if name := shared('director'):
        return 4, f'both by {name}'
    if name := shared('actor'):
        return 3.5, f'both with {name}'
    prints = [next((p for p in discover.FILM_PRINTS if p in (s.format_label or '')), None) for s in (first, second)]
    if all(prints):
        return 3, f'both on {prints[0]}' if prints[0] == prints[1] else 'both on film'
    if kind := next((g for g in sorted(a.genres & b.genres) if g in tidbits.KINDS and g not in PLAIN), None):
        return 2.5, f'two {tidbits.KINDS[kind]}'
    if max(a.year, b.year) <= _this_year() - 20 and a.year // 10 == b.year // 10:
        return 2, f'both from {a.year}' if a.year == b.year else f'both from the {discover._decade(a.year)}'
    return None


def _doubles(films):
    """Two at one theatre one night that go together, with time between them: the best few."""
    found, used = [], set()
    by_id = {f.movie.id: f for f in films if f.year}
    for score, first, second, _ in discover.pairs(by_id):
        a, b = by_id[first.movie_id], by_id[second.movie_id]
        if _find(a, first) and _find(b, second) and (why := _together(a, b, first, second)):
            found.append(Pick(a, first, why[1], why[0] + min(score, 6) / 6, b, second))
    out = []
    for p in sorted(found, key=lambda p: (-p.interest, p.show.start_time)):
        if not p.ids & used:
            used |= p.ids
            out.append(p)
    return Section('doubles', 'Make it a double feature', out[:2], '/discover/doubles', whole=False, see='More double features')


def _spotlight(films, last):
    """Somebody with a run of films on this week: two they directed, or three they're in, like Discover's. Not the one last week's had."""
    found = {}
    for f in films:
        if _find(f):
            for who in discover.people(f):
                found.setdefault(who, []).append(f)
    said = {s.get('title') for s in last.get('sections') or ()}
    best = max(((len(fs), sum(max(0, f.rare_score) + f.wanted for f in fs), role == 'director', name) for (role, name), fs in found.items()
                if len(fs) >= (2 if role == 'director' else 3) and f'Spotlight: {name}' not in said), default=None)
    if not best:
        return None
    name, fs = best[3], found['director' if best[2] else 'actor', best[3]]
    return Section('spotlight', f'Spotlight: {name}', [Pick(f, f.rare_show, _old(f), 1 + len(fs) / 2) for f in fs[:5]],
                   discover.browse_path({'when': 'month', 'person': name}), least=2, whole=False, see=f'{name} this month')


def _announced(group, now, films):
    """What theatres have announced for the next few weeks, with no tickets yet."""
    soon = [x for x in discover.announced(group, now=now) if x['movie']['id'] not in films and x['date'] <= (now + timedelta(days=21)).date().isoformat()]
    return Section('announced', 'Announced, no tickets yet', [], '/browse?when=month&tickets=soon', whole=False, see='Everything coming soon', rows=tuple(
        {'showtime_id': None, 'movie_id': x['movie']['id'], 'title': x['movie']['title'], 'start_time': x['date'],
         'theatre': x['theatre']['short_name'] or x['theatre']['name'], 'format_label': None, 'note': None} for x in soon[:ROOM[2]])) if len(soon) > 1 else None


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
    return Section('opening', 'New in theatres' if just else 'Opening this week', out + just, _browse('opening') if out else None,
                   **{'whole': False, 'here': False, 'see': 'What opens this week'} if just else {})


def _going(now, picks, films, run):
    """Last showings. If there's hardly any we're sure of, the ones with one or two left on the calendar: a run can still be
    added to, so it says only that."""
    out = [Pick(f, s) for f, s, _ in picks['last_chance']]
    sure = {p.film.movie.id for p in out}
    few = [] if len(out) >= A_FEW else [
        Pick(f, f.next, f"{'the only one' if len(f.shows) == 1 else 'two'} left on the calendar", -.5) for mid, f in films.items()
        if mid not in sure and len(f.shows) <= 2 and run[mid][1] == f.shows[-1].start_time and run[mid][0] < now and run[mid][2] >= A_FEW + len(f.shows)]
    return Section('last_chance', 'Last chance', out + few, _browse('last-chance') if out else None,
                   **{'whole': False, 'here': False, 'see': 'Last showings this week'} if few else {})


def _browse(shelf):
    return discover.browse_path({'when': 'week', 'shelf': shelf})


# ─── All of it ────────────────────────────────────────────────────────────────

def arrange(group, now, picks, films, ctx, last=None):
    """{layout: 'kinds' | 'days', kinds: [which sections], sections: [{key, title, rows, more, path, see, here}]} for the week, each film in
    one of them at most. `picks`: discover.weekly's; `films`: the week's; `last`: what the last digest was ({layout, kinds, sections, ago})."""
    seen, last = History(group, now), last or {}
    liked = lambda f: 1.5 * min(f.wanted, 4) + 2 * bool(f.going) + min(2, max(0, f.rare_score) / 3) + seen.liking(f) + any(
        len(seen.directors.get(d, ())) > 1 for d in _directors(f.movie))
    weigh = lambda section, more=0: section._replace(picks=sorted(
        (p._replace(interest=p.interest + (liked(p.film) + liked(p.then)) / 2 + more if p.then else p.interest + liked(p.film) + more) for p in section.picks),
        key=lambda p: (-p.interest, p.show.start_time)))
    run = _run(group, films)
    going = _going(now, picks, films, run)
    leaving = {p.film.movie.id for p in going.picks}                 # (a film on its way out can look like a one-off)
    rare = Section('rare', 'Rare this week', [Pick(f, s, ' · '.join(why)) for f, s, why in picks['rare'] if f.movie.id not in leaving], _browse('rare'))
    every = [weigh(s) for s in (rare, going, _new(now, picks, films, run, ctx)) if s.picks]
    top = lambda s: sum(p.interest for p in s.picks[:3])
    every.sort(key=top, reverse=True)
    planned = {f.movie.id for f, _, _ in picks['plans']}
    was, ago = set(last.get('kinds') or ()), last.get('ago') or {}
    everywhere = {f.movie.id for f, _ in discover.shelf('blockbusters', films, ctx)}             # (nobody needs telling)
    small = [f for f in films.values() if f.movie.id not in planned | everywhere]
    coming = _announced(group, now, films)

    def good(s):
        """How good its best are, not how many it has: two films that belong together are worth as much as three that are only old."""
        best = [p.interest for p in s.picks[:3]] or [1.5 for _ in s.rows[:3]]
        return sum(best) / len(best) + len(best) / 4 + min(ago.get(s.key, LONG_AGO), LONG_AGO) / 2

    of = lambda kept: {i for p in kept if isinstance(p, Pick) for i in p.ids}
    apart = {'spotlight': lambda fs: _spotlight(fs, last), 'doubles': lambda fs: _doubles([f for f in fs if f.movie.id not in leaving])}

    def lay_out(turns=()):
        """([(section, what it lists)], the films that are in one). `turns`: the ones that have had theirs, once a spotlight or a double feature is one
        of them. Its films go there, and not among what's rare: so it's all laid out again around them."""
        shown, chosen, turns = planned.union(*(of(kept) for _, kept in turns)), [], list(turns)

        def take(section, into):
            room = ROOM[min(len(chosen) + (into is turns) * len(turns), len(ROOM) - 1)]
            kept = section.rows[:room] or [p for p in section.picks if not p.ids & shown][:room]
            if len(kept) >= section.least:
                into.append((section, kept))
                shown.update(of(kept))
        for s in every:
            take(s, chosen)
        most = TURNS + (len(chosen) < 2)
        left = [f for f in small if f.movie.id not in shown]
        together = lambda key: apart[key]([f for f in small if f.movie.id not in of([p for _, kept in turns for p in kept])])      # (what's rare can still go there)
        found = [*(find(left, seen, ctx) for find in TAKING_TURNS), *map(together, apart)]
        found = [weigh(s) for s in found if s and s.picks] + ([coming] if coming else [])
        for s in sorted(found, key=lambda s: (s.key in was, -good(s))):
            if len(turns) >= most or s.key in {t.key for t, _ in turns}:
                continue                                       # (and one whose films another of these has just listed isn't anybody's turn)
            if s.key in apart:
                s = together(s.key)                            # (of what's left, if another has had its turn since)
                if s and len(s.picks) >= s.least:
                    return lay_out((*turns, (s, s.picks)))
            else:
                take(s, turns)
        return chosen + turns, shown
    chosen, shown = lay_out()
    out = {'layout': 'kinds', 'kinds': [s.key for s, _ in chosen]}
    said = lambda s, kept: {'key': s.key, 'title': s.title, 'rows': list(s.rows and kept) or [_row(p) for p in sorted(kept, key=lambda p: p.show.start_time)],
                            'more': sum(1 for p in s.picks if p.film.movie.id not in shown) if s.path and s.whole else 0, 'path': s.path, 'see': s.see, 'here': s.here}
    if by_day := last.get('layout') != 'days' and _by_day([(s, kept) for s, kept in chosen if s.key not in NOT_BY_DAY]):
        return {**out, 'layout': 'days', 'sections': by_day + [said(s, kept) for s, kept in chosen if s.key in NOT_BY_DAY]}
    return {**out, 'sections': [said(*x) for x in chosen]}


NOT_BY_DAY = ('doubles', 'spotlight', 'announced')        # under their own heading, in a week that's set out by day


def _more_theatres(n):
    import tidbits
    return f"{tidbits.number(n)} more theatre{'' if n == 1 else 's'}"


def _row(p, *before):
    import digest
    return {**digest.showtime_brief(p.show), 'note': ', '.join(x for x in (*before, p.note) if x) or None,
            **({'then': digest.showtime_brief(p.second)} if p.then else {})}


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
    return [{'key': day.isoformat(), 'title': day.strftime('%A %-m/%-d'), 'rows': rows, 'more': 0, 'path': f'/calendar?view=agenda&date={day.isoformat()}&only=1',
             'see': day.strftime('Everything on %A'), 'here': True} for day, rows in out.items()]
