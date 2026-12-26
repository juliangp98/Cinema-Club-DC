"""Small true things about what someone, or a club, watches: seven weeks in a row, the oldest film of the
month, the night most of you were there. The site, the cards and the bot all get them here, so they can't differ.

  Facts     what they're worked out from, read once: who saw what, when and where, and which of it the
            club knows about
  Look      a stretch of that, one person's or the club's, as one reader may see it
  METRICS   one for each: how it's worked out (`find`: numbers, or None when it isn't worth a line) and
            its words (`say`)
  pick      the ones to show in a place: the most remarkable, no two of a kind

Each is one shape wherever it goes (`tidbit`), with a name that asks for the same one again (`one`): that's
what a share button sends, and what the bot posts.

Films nobody posted are somebody's diary: they're in the club's totals and on their own page, and never named,
described or hinted at to anyone else. Whoever is ahead of "everyone" is ahead of those too: it's never
said why someone isn't.
"""
from bisect import bisect_left
from collections import Counter
from copy import copy
from datetime import datetime, timedelta
from functools import cached_property
from typing import Callable, NamedTuple
from zlib import crc32

import club_stats
import places
from once import once

NOON = datetime.min.time().replace(hour=12)


def bounds(period):
    """(start, end) of '2026-12' or '2026'; ValueError if it's neither."""
    if len(period) == 4:
        return datetime(int(period), 1, 1), datetime(int(period) + 1, 1, 1)
    start = datetime.strptime(period, '%Y-%m')
    return start, (start + timedelta(days=32)).replace(day=1)


# ─── What they're worked out from ─────────────────────────────────────────────

class Film(NamedTuple):
    """One film, whichever list it came from."""
    key: object                  # ours by its id; any other by TMDB's, else by title and year
    title: str
    year: int | None
    minutes: int | None          # None: nobody said
    genres: tuple
    poster: str | None
    movie: object                # ours, if it is

    @property
    def same(self):
        """The same for a film we've listed twice."""
        return ('tmdb', self.movie.tmdb_id) if self.movie and self.movie.tmdb_id else self.key


class View(NamedTuple):
    """One person seeing one film once."""
    who: int
    at: datetime                 # noon, for a film with only a day
    film: Film
    row: object                  # the Showtime or the Stub
    show: int | None             # the screening, if it was one of ours: only those have a time
    out: bool                    # at a theatre
    known: bool                  # the club can see they saw it
    sure: bool                   # they said so (a plan nobody took back only counts in totals)
    print: str | None            # '35mm'


def facts(group):
    """The club's Facts, read once a request."""
    return once(('facts', group.id), lambda: Facts(group))


class Facts:
    """Everything `group`'s members have watched, up to what's still running now. (`only`: one of them, for a page that's about them,
    with what they brought in from before the club counts, stubs.counts_from: they alone see that. `movie`: only that film. `until`: up
    to then, for a film somebody has only just said they saw.)"""

    def __init__(self, group, only=None, movie=None, until=None):
        import check_ins
        import club_news
        import stubs
        from app import Showtime, member_ids
        self.group, self.now, self.members, self.own = group, places.club_now(group), {only} if only else member_ids(group.id), bool(only)
        self.movie = movie
        self.until = until or self.now - club_news.IT_IS_OVER
        rows = [(uid, s) for uid, ss in club_stats.watched(group, self.members, None, self.until, old=self.own, movie=movie).items() for s in ss]
        logged = [s for _, s in rows if not isinstance(s, Showtime)]
        went = check_ins.went(self.members, group.id)
        said, posted = {(r.user_id, r.showtime_id) for r in went}, {s.id for s in stubs.posted_in(logged, [group.id])}
        # A check-in for a plan made in another club stays that club's (check_ins.shown_in).
        elsewhere = said - {(r.user_id, r.showtime_id) for r in check_ins.shown_in(group.id, went)}
        film = _films(rows, logged)
        self.views = sorted((
            View(uid, s.start_time, film(s), s, s.id, True, (uid, s.id) not in elsewhere, (uid, s.id) in said, _print(s)) if isinstance(s, Showtime) else
            View(uid, datetime.combine(stubs.day_of(s), NOON), film(s), s, None, s.place == 'theatre', s.id in posted, True, _print(s))
            for uid, s in rows), key=lambda v: v.at)
        self._at = [v.at for v in self.views]

    def between(self, start, end):
        """Every view in that time, by when: for totals, and to be ahead of. What's said of one comes from a Look."""
        return self.views[bisect_left(self._at, start) if start else 0:bisect_left(self._at, end)]

    def without(self, views):
        """The same, had nobody seen these: what was so before them."""
        out, gone = copy(self), {id(v) for v in views}
        out.__dict__.pop('kept', None)                       # (what was worked out had them in it)
        out.views = [v for v in self.views if id(v) not in gone]
        out._at = [v.at for v in out.views]
        out.viewings = {k: [x for x in seen if id(x.view) not in gone] for k, seen in self.viewings.items()}
        return out

    def theirs(self, uid):
        """The same for one of them, looking at their own: with the older films only they know about."""
        import stubs
        return once(('facts', self.group.id, uid), lambda: Facts(self.group, only=uid) if stubs.has_older(uid, self.group.id) else self)

    @cached_property
    def kept(self):
        """What takes a while to work out and more than one of them asks for (rare)."""
        return {}

    @cached_property
    def older(self):
        """{Film.same: who's seen it}, for our films that people brought in from before the club counts: to know that somebody isn't the
        only one, and to count (digest_sections)."""
        import stubs
        out = {}
        for uid, tmdb_id, movie_id, _ in stubs.older(self.group.id, self.members):
            out.setdefault(('tmdb', tmdb_id) if tmdb_id else movie_id, set()).add(uid)
        return out

    @cached_property
    def people(self):
        from app import User
        return {u.id: u for u in User.query.filter(User.id.in_(self.members))}

    @cached_property
    def names(self):
        return {uid: u.name for uid, u in self.people.items()}

    def quiet(self, uid):
        """They've turned these off (User.stats_shown): the club's don't name them either."""
        return self.people[uid].stats_shown is False

    @cached_property
    def viewings(self):
        """Each person's viewings of each film, with the stars they gave it (second_looks)."""
        import second_looks
        return second_looks.viewings(self)

    @cached_property
    def low_points(self):
        """{screening id: {tag: how many said it}}: what went wrong, by the club's notes (notes.py)."""
        import notes
        if not self.group.notes_enabled:
            return {}
        said = notes.counts(self.group.id, {v.show for v in self.views if v.show}, self.members)
        return {sid: heads_up for sid, tally in said.items() if (heads_up := {tag: n for tag, n in tally.items() if tag in notes.HEADS_UP})}

    def showings(self, until=None):
        """{TMDB id, or our own: (how many times it's shown in the club's city, when the last one is)}, for the
        films someone's seen here; `until`: not the ones from then on. A film listed twice is one film."""
        from app import db, Movie, Showtime, Theatre
        seen = {m.id: m for v in self.views if (m := v.film.movie)}.values()
        out = {}
        for mid, tmdb, n, last in (db.session.query(Movie.id, Movie.tmdb_id, db.func.count(Showtime.id), db.func.max(Showtime.start_time))
                                   .join(Showtime, Showtime.movie_id == Movie.id).join(Theatre, Theatre.id == Showtime.theatre_id)
                                   .filter(db.or_(Movie.id.in_([m.id for m in seen]), Movie.tmdb_id.in_({m.tmdb_id for m in seen} - {None})),
                                           Showtime.is_cancelled.isnot(True), Theatre.city == places.club_city(self.group), *([Showtime.start_time < until] if until else []))
                                   .group_by(Movie.id)):
            had = out.get(tmdb or -mid, (0, last))
            out[tmdb or -mid] = had[0] + n, max(had[1], last)
        return out


def _print(s):
    said = club_stats.FILM_PRINT.search(f'{s.format_label or ""} {s.event_label or ""}')
    return said and (f'{said[1]}mm' if said[1] else '35mm')       # (nitrate is 35mm)


def _films(rows, logged):
    """How to get from a Showtime or a Stub to its Film."""
    import stubs
    from app import LetterboxdEntry, Movie, Showtime
    ours = stubs.ours(logged)
    movies = {m.id: m for m in Movie.query.filter(Movie.id.in_({s.movie_id for _, s in rows if isinstance(s, Showtime)}))}
    others, diary, made = [s for s in logged if s.id not in ours], {}, {}
    ids = {}                                             # {(title, year): the TMDB ids it's been logged with}
    for s in others:
        ids.setdefault((s.title_key, s.year), set()).update({s.tmdb_id} - {None})
    # What the ones we don't list are, from the diaries they were in. The length is TMDB's, so a 120 needs its id (a venue's is a guess).
    for e in LetterboxdEntry.query.filter(LetterboxdEntry.user_id.in_({s.user_id for s in others})) if others else ():
        known = diary.setdefault((stubs.title_key(e.title), e.year), {})
        known['genres'] = e.genres or known.get('genres')
        if e.runtime and (e.runtime != 120 or e.tmdb_id):
            known['minutes'] = e.runtime
    kinds = lambda text: tuple(g for g in (text or '').split(',') if g)
    posters = {(s.title_key, s.year): s.poster_url for s in logged if s.poster_url}      # (anybody's: the first of a film's stubs may have none yet)

    def film(s):
        m = movies[s.movie_id] if isinstance(s, Showtime) else ours.get(s.id)
        if m:
            key, year = m.id, (m.release_year or '')[:4]
        else:
            named = s.title_key, s.year
            tmdb = s.tmdb_id or (min(ids[named]) if len(ids[named]) == 1 else None)
            key = ('tmdb', tmdb) if tmdb else named
        if key not in made:
            it = {} if m else diary.get(named, {})
            made[key] = (Film(key, m.title, int(year) if year.isdigit() else None, m.minutes, kinds(m.genres),
                              m.poster_url or posters.get((getattr(s, 'title_key', None), getattr(s, 'year', None))), m) if m else
                         Film(key, s.title, s.year, it.get('minutes'), kinds(it.get('genres')), posters.get((s.title_key, s.year)), None))
        return made[key]
    return film


class Look:
    """A month or a year of one person's films (`who`), or of the whole club's. `mine`: they're looking at
    their own, so what nobody else knows about is there too. `named`: for the bot, the only people it can name (None:
    anyone), and `heard` (person, screening): whether the channel knows they were there. `said`: somebody else is telling
    the channel about `who`, so only these screenings of theirs, and stars, that it has heard about already. `aloud`: it's for the
    channel, whoever tells it (themselves, too): everybody else's stars are only the ones it has seen."""

    def __init__(self, facts, period, who=None, mine=False, named=None, heard=None, said=None, aloud=False):
        self.facts, self.period, self.who, self.mine, self.named, self.heard, self.said = facts, period, who, mine, named, heard, said
        self.aloud = aloud or said is not None
        self.about = facts.theirs(who) if mine else facts         # what it's of
        self.start, self.end = bounds(period)
        self.over = self.end <= facts.now
        self.now = min(self.end, facts.now)

    def may_say(self, views):
        return [v for v in views if (v.known or self.mine) and (self.who is None or v.who == self.who)
                and (self.said is None or not v.show or v.show in self.said)]

    def may_name(self, uid, show=None):
        """In a line about the club: they haven't turned these off, and the bot can name them (and say they saw `show`)."""
        return not self.facts.quiet(uid) and (self.named is None or uid in self.named and (show is None or self.heard(uid, show)))

    @cached_property
    def views(self):
        return self.may_say(self.about.between(self.start, self.end))

    @cached_property
    def whole(self):
        """What the club can see of theirs on the site. Its channel may have heard of less (`said`), and what isn't true of all of this isn't
        said there. Nor is out of how many: that would be of the ones it's heard about. (A film only they know of changes nothing here:
        silence about that would be a hint.)"""
        return [v for v in self.ever_whole if v.at >= self.start]

    @cached_property
    def ever_whole(self):
        return [v for v in self.about.between(None, self.end) if v.who == self.who and v.known]

    @cached_property
    def seconds(self):
        """The films rated again in that time (second_looks.Second). A line about the club has only stars its channel has seen."""
        import second_looks
        found = second_looks.looks(self.about, self.start, self.end, self.who, self.mine, posted=self.who is None or self.said is not None)
        return [s for s in found if self.who or self.may_name(s.who)]

    @cached_property
    def beside(self):
        """The films they rated in that time, next to the rest of the club's stars and audiences' (star_gaps.Rated)."""
        import star_gaps
        return star_gaps.of(self)

    @cached_property
    def ever(self):
        """Up to the end of it: what began before."""
        return self.may_say(self.about.between(None, self.end))

    @cached_property
    def seconds_ever(self):
        """…and every one there was before."""
        import second_looks
        return second_looks.looks(self.about, datetime.min, self.end, self.who, self.mine, posted=self.said is not None)

    @cached_property
    def others(self):
        """{person: their views} in that time, all of them, for everyone else: only to be ahead of. Nobody, in a year from
        before the club counts: what the others have from then is theirs to know."""
        import stubs
        out = {}
        if self.start.date() < stubs.counts_from(self.facts.group.id):
            return out
        for v in self.facts.between(self.start, self.end):
            if v.who != self.who:
                out.setdefault(v.who, []).append(v)
        return out

    # How it's said: "this month", or "in November" once it's over.

    @property
    def when(self):
        return f'in {self.title}' if self.over else 'this year' if len(self.period) == 4 else 'this month'

    @property
    def title(self):
        long_ago = self.facts.now - self.end > timedelta(days=300)
        return self.period if len(self.period) == 4 else self.start.strftime('%B %Y' if long_ago else '%B')

    def they(self, you, them=None):
        """'You go', or 'Ana goes'."""
        return f'You {you}' if self.mine else f'{self.facts.names[self.who]} {them or you}'

    @property
    def their(self):
        """'Your', or "Ana's"."""
        return 'Your' if self.mine else f"{self.facts.names[self.who]}'s"

    def have(self, seen, saw):
        """'You've seen' and 'Ana has seen'; 'You saw' once it's over."""
        return self.they(saw) if self.over else f"You've {seen}" if self.mine else f'{self.facts.names[self.who]} has {seen}'

    def day(self, at, again=None):
        """'December 15', with its year if that isn't plain. `again`: just said, so 'the 17th' does for the same month."""
        if again and (at.year, at.month) == (again.year, again.month):
            return f"the {at.day}{'th' if 10 < at.day < 14 else {1: 'st', 2: 'nd', 3: 'rd'}.get(at.day % 10, 'th')}"
        return at.strftime('%B %-d') + (f', {at.year}' if at.year != self.facts.now.year and self.facts.now - at > timedelta(days=60) else '')


# ─── Words ────────────────────────────────────────────────────────────────────

NUMBERS = ('no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten')      # (as the bot's wording.number)


def number(n):
    """'three', and '12' from eleven up."""
    return NUMBERS[n] if n < len(NUMBERS) else str(n)


def times(n):
    return {1: 'once', 2: 'twice'}.get(n) or f'{number(n)} times'


def start(text):
    return text[:1].upper() + text[1:]


def both(names, word='and'):
    """'Ana', 'Ana and Bo', 'Ana, Bo and Cy'."""
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} {word} {names[-1]}"


def hours(minutes):
    return f'{minutes // 60}h {minutes % 60:02d}m'


def stars(n):
    """'four and a half', to go before "stars": {.5: 'half a star', 1: 'one'}."""
    whole = int(n)
    return 'half a star' if n == .5 else f'{number(whole)} and a half' if n % 1 else number(whole)


def in_stars(n):
    """'four and a half stars', 'one star', 'half a star'."""
    return stars(n) + ('' if n == .5 else ' star' if n == 1 else ' stars')


def _near(n):
    """To the quarter star, or from one up to the half."""
    return round(n * 4) / 4 if n < 1 else round(n * 2) / 2


def a_star(n):
    """How far a rating moved: 'half a star', 'about a star and a half', 'two stars'."""
    near = _near(n)
    said = {.25: 'a quarter of a star', .5: 'half a star', .75: 'three quarters of a star', 1: 'a star', 1.5: 'a star and a half'}.get(near) or f'{stars(near)} stars'
    return said if abs(near - n) < .01 else f'about {said}'


QUARTERS = {0: '', .25: '¼', .5: '½', .75: '¾'}


def figure(n):
    """4.5 → '4½', for where there's only room for that."""
    return f"{int(n) or ''}{QUARTERS[n % 1]}"


def moved(change):
    """'+1½', '−¼'"""
    return ('+' if change > 0 else '−') + figure(_near(abs(change)))


# ─── The stats ────────────────────────────────────────────────────────────────

class Found(NamedTuple):
    """A stat with something to say."""
    value: float
    view: View                   # the latest film in it: when it last changed, and its poster
    more: object = None          # whatever else its words need
    subject: object = None       # what it's about, if that isn't the film: nothing's said twice about one thing
    ahead: bool = False          # of everyone in the club


class Words(NamedTuple):
    text: str                    # a sentence that stands by itself
    label: str                   # on a card: what it is…
    short: str                   # …and which, or who (the title last: a long one is cut short)
    number: str                  # on a stub: the number…
    unit: str                    # …and of what


class Metric(NamedTuple):
    key: str
    family: str                  # no two of one family are shown together
    icon: str                    # what it shows when it isn't about a film (NOT_A_FILM)
    least: float                 # what it takes to be worth a line…
    wow: float                   # …and to be as good as it gets
    find: Callable               # (look) → Found or None
    say: Callable                # (look, found) → Words


# One person's

GENRE_FILMS, GENRE_LEAST, GENRE_SHARE = 8, 4, .15
KINDS = {'action': 'action films', 'adventure': 'adventure films', 'animation': 'animated films', 'biography': 'biographies', 'comedy': 'comedies',
         'crime': 'crime films', 'documentary': 'documentaries', 'family': 'family films', 'fantasy': 'fantasy films', 'film-noir': 'noirs',
         'history': 'historical films', 'horror': 'horror films', 'music': 'music films', 'musical': 'musicals', 'mystery': 'mysteries',
         'romance': 'romances', 'science fiction': 'science fiction films', 'sport': 'sports films', 'thriller': 'thrillers', 'war': 'war films',
         'western': 'westerns'}                          # (not drama: that's most films)


def _genre(look):
    """At theatres: not everyone writes down what they see at home, so that can't be compared."""
    def kinds(views):
        films = {v.film.key: v.film for v in views if v.out and v.film.genres}
        return len(films), Counter(g for f in films.values() for g in f.genres)
    n, mine = kinds(look.views)
    rest = [kinds(vs) for vs in look.others.values()]
    all_rest = sum(m for m, _ in rest)
    if n < GENRE_FILMS or all_rest < GENRE_FILMS:
        return None
    found = []
    for g, k in mine.items():
        if g in KINDS and k >= max(GENRE_LEAST, GENRE_SHARE * n) and k > max(theirs[g] for _, theirs in rest):
            usual = sum(theirs[g] for _, theirs in rest) / all_rest
            found.append((min(k / n / usual, METRICS['genre'].wow) if usual else METRICS['genre'].wow, k, g))
    if not found:
        return None
    ratio, k, g = max(found)
    return Found(ratio, [v for v in look.views if v.out and g in v.film.genres][-1], (g, k, None if look.said is not None else n), subject=g, ahead=True)


def _say_genre(look, f):
    g, k, n = f.more
    text = f"{look.they('went to') if look.over else look.they('go to', 'goes to')} more {KINDS[g]} than anyone{f' {look.when}' if look.over else ''}: {k if n is None else f'{k} of {n} films'}"
    return Words(text + ('.' if look.over else f' {look.when}.'), start(KINDS[g]), str(k) if n is None else f'{k} of {n}', str(k), KINDS[g] if n is None else f'of {n}')


AGE_FILMS = 10


def _age(look):
    films = {v.film.key: v for v in look.views if v.film.year}
    if len(films) < AGE_FILMS:
        return None
    return Found(round(sum(look.start.year - v.film.year for v in films.values()) / len(films)), min(films.values(), key=lambda v: v.film.year), subject='age')


def _say_age(look, f):
    text = f"{look.their} films {look.when} {'were' if look.over else 'are'} {f.value} years old on average."
    return Words(text, 'Average age', f'{f.value} years', str(f.value), 'years old')


def _runs(days, step):
    """[[day, …]]: the unbroken runs of them, `step` days apart."""
    out = []
    for d in sorted(days):
        if out and (d - out[-1][-1]).days == step:
            out[-1].append(d)
        else:
            out.append([d])
    return out


def _monday(day):
    return day - timedelta(days=day.weekday())


def _weeks(look):
    """Counted whole, whenever it began."""
    last = {_monday(v.at.date()): v for v in look.ever if v.out}
    runs = [r for r in _runs(last, 7) if last[r[-1]].at >= look.start]
    if not runs:
        return None
    run = max(runs, key=lambda r: (len(r), r[-1]))
    return Found(len(run), last[run[-1]], not look.over and run[-1] >= _monday(look.now.date()) - timedelta(days=7), subject='weeks')


def _say_weeks(look, f):
    n, still = number(f.value), f.more
    text = (f"{look.have('been', 'went')} to the movies {n} weeks in a row." if still else
            f"{look.they('went')} to the movies {n} weeks in a row, up to {look.day(f.view.at)}.")
    return Words(text, 'Weeks in a row', f'{f.value} weeks', str(f.value), 'weeks')


def _longest_sit(look):
    longest = lambda views: max((v for v in views if v.out and v.film.minutes), key=lambda v: (v.film.minutes, v.at), default=None)
    v = longest(look.views)
    if v and look.said is not None and longest(look.whole).film.minutes > v.film.minutes:
        return None
    return v and Found(v.film.minutes, v)


def _say_longest_sit(look, f):
    return Words(f"{look.their} longest sit {f'of {look.title}' if look.over else look.when}: {f.view.film.title}, {hours(f.value)}.",
                 'Longest sit', f'{f.view.film.title}, {hours(f.value)}', str(f.value), 'minutes')


SCREENINGS = 8


def _time_of_day(look):
    """Late, or by day: only a screening of ours has a time."""
    shows = [v for v in look.views if v.show]
    late, early = [v for v in shows if places.is_late(v.at)], [v for v in shows if places.is_matinee(v.at)]
    most = max(late, early, key=len)
    if len(shows) < SCREENINGS or 2 * len(most) <= len(shows):
        return None
    if look.said is not None:
        them_all = [v for v in look.whole if v.show]
        if 2 * sum((places.is_late if most is late else places.is_matinee)(v.at) for v in them_all) <= len(them_all):
            return None
    return Found(len(most) / len(shows), most[-1], ('at 9:30 PM or later' if most is late else 'before 5 PM', len(most), None if look.said is not None else len(shows)),
                 subject='time of day')


def _say_time_of_day(look, f):
    when, k, n = f.more
    late = 'later' in when
    some = (number(k) if n is None else f"all {number(n)}{' of your' if look.mine else ''}" if k == n else
            f"{number(k)} of {'your ' if look.mine else ''}{number(n)}")
    text = f"{look.they('liked') if look.over else look.they('like', 'likes')} {'the late show' if late else 'a matinee'}: {some} screenings {look.when} started {when}."
    kind = 'late shows' if late else 'matinees'
    return Words(text, start(kind), str(k) if n is None else f'{k} of {n}', str(k), kind if n is None else f'of {n}')


def _on_film(look):
    films = {v.film.key: v for v in look.views if v.print}
    if not films:
        return None
    theirs = max((len({v.film.key for v in vs if v.print}) for vs in look.others.values()), default=0)
    sizes = sorted({v.print for v in look.views if v.print}, key=['35mm', '70mm', '16mm'].index)
    return Found(len(films), max(films.values(), key=lambda v: v.at), sizes, subject='on film', ahead=bool(look.others) and len(films) > theirs)


def _say_on_film(look, f):
    return Words(f"{look.have('seen', 'saw')} {number(f.value)} films on {both(f.more, 'or')} {look.when}{', the most of anyone' if f.ahead else ''}.",
                 'On film', f'{f.value} films', str(f.value), 'on film')


def _again(look):
    """The same film on different days. A film they logged the day after is the same viewing."""
    def by_film(views):
        by = {}
        for v in views:
            if v.sure:
                days = by.setdefault(v.film.same, [])
                if not days or (v.at.date() - days[-1].at.date()).days >= (1 if v.show and days[-1].show else 2):
                    days.append(v)
        return by
    seen = [vs for vs in by_film(look.ever).values() if len(vs) > 1 and vs[-1].at >= look.start]
    if seen and look.said is not None:                       # (one more time that the channel hasn't heard of: then it isn't three times)
        times_in_all = by_film(look.ever_whole)
        seen = [vs for vs in seen if len(times_in_all[vs[-1].film.same]) == len(vs)]
    if not seen:
        return None
    vs = max(seen, key=lambda vs: (len(vs), vs[-1].at))
    return Found(len(vs), vs[-1], vs[-2].at)


def _say_again(look, f):
    title, first, last = f.view.film.title, f.more, f.view.at
    text = (f"{look.they('saw')} {title} on {look.day(first)}, then again on {look.day(last, first)}." if f.value == 2 else
            f"{look.have('seen', 'saw')} {title} {times(f.value)}, most recently on {look.day(last)}.")
    return Words(text, 'Went back', f'{title}, {times(f.value)}', str(f.value), 'times')


# …and what they made of a film the next time

def _most_moved(seconds):
    """The biggest move, up or down; level, the latest."""
    return max(seconds, key=lambda s: (abs(s.change), s.view.at), default=None)


def _changed(look):
    s = _most_moved(look.seconds)
    return s and Found(abs(s.change), s.view, s)


def _say_changed(look, f):
    s, title = f.more, f.view.film.title
    who = 'you' if look.mine else look.facts.names[s.who]
    text = f'{title} went from {in_stars(s.first)} to {stars(s.last)} for {who} '
    text += ('the second time.' if s.times == 2 else 'on a rewatch.' if not look.mine or not s.whole else
             f"over {number(s.times)} viewings: {', '.join(figure(v.stars) for v in s.ratings)}.")
    return Words(text, 'Second look', f'{start(who)} went from {figure(s.first)} to {figure(s.last)} on {title}', moved(s.change), 'star' if f.value <= 1 else 'stars')


REWATCHED = 3                    # films with two ratings, before it's a habit


def _second_time(look):
    if len(look.seconds_ever) < REWATCHED or not look.seconds:
        return None
    average = sum(s.change for s in look.seconds_ever) / len(look.seconds_ever)
    return Found(abs(average), max(look.seconds, key=lambda s: s.view.at).view, average, subject='second time')


def _say_second_time(look, f):
    up, move = f.more > 0, a_star(f.value)
    return Words(f"{look.they('like', 'likes')} a film {'more' if up else 'less'} on a rewatch, by {move} on average.", 'Rewatches', f"{'Up' if up else 'Down'} {move}",
                 moved(f.more), 'on average')


def _holds_up(look):
    same = [s for s in look.seconds if s.whole and len({v.stars for v in s.ratings}) == 1]
    s = max(same, key=lambda s: (s.times, s.last, s.view.at), default=None)
    return s and Found(s.times, s.view, s)


def _say_holds_up(look, f):
    s, title = f.more, f.view.film.title
    gave = f'{in_stars(s.last)} every time'
    text = (f"{look.they('saw')} {title} for the {_nth(s.times)} time {look.when} and gave it {gave}." if look.over else
            f"{look.have('seen', 'saw')} {title} {times(s.times)} and given it {gave}.")
    return Words(text, 'Holds up', f"{figure(s.last)} star{'' if s.last <= 1 else 's'} every time, {title}", str(s.times), 'times')


# …and next to everyone else's stars (star_gaps.py)

def _next_to(side, films):
    """Higher or lower than theirs, on average and on most of the films: `films` of them at least."""
    def find(look):
        import star_gaps
        it = star_gaps.lean(look.beside, side)
        if not it or it.films < films or not it.steady:
            return None
        if look.said is not None:                            # (the other way round, by what the club can see: then it isn't so)
            whole = star_gaps.lean(star_gaps.of(look, whole=True), side)
            if whole and whole.way != it.way:
                return None
        return Found(abs(it.average), max((r.view for r in look.beside if r.gap(side) is not None), key=lambda v: v.at), it, subject=('stars next to', side))
    return find


def _say_next_to(side):
    def say(look, f):
        from star_gaps import SIDES
        it, move = f.more, a_star(f.value)
        text = f"{look.they('rated') if look.over else look.they('rate', 'rates')} films {it.way} than {SIDES[side]} {look.when}"
        some = '' if look.said is not None else f': {getattr(it, it.way)} of {it.films}'
        return Words(f'{text}{some}, by {move} on average.', f"Next to {'the club' if side == 'club' else SIDES[side]}", f'{start(move)} {it.way}', moved(it.average), 'on average')
    return say


def _apart(look):
    """The film they're furthest from the rest of the club on, up or down; level, the latest."""
    r = max((r for r in look.beside if r.club is not None), key=lambda r: (abs(r.gap('club')), r.view.at), default=None)
    return r and Found(abs(r.gap('club')), r.view, r)


def _say_apart(look, f):
    r, title = f.more, f.view.film.title
    return Words(f"{look.they('gave')} {title} {in_stars(r.stars)}. The rest of the club gave it {average(r.club)} on average.", 'Disagreed',
                 f"{figure(r.stars)} to the club's {average(r.club)}, {title}", moved(r.gap('club')), 'star' if f.value <= 1 else 'stars')


def average(n):
    """Of some stars: '3.7', '4'"""
    return f'{n:.1f}'.removesuffix('.0')


def _nth(n):
    return {3: 'third', 4: 'fourth', 5: 'fifth', 6: 'sixth', 7: 'seventh', 8: 'eighth', 9: 'ninth', 10: 'tenth'}.get(n) or f"{n}{'th' if 10 < n % 100 < 14 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


# The club's

GREW = 2                         # people, before it's the club's


def _grew(look):
    """Or wore off: the film whose rewatchers moved the furthest, on average."""
    by = {}
    for s in look.seconds:
        by.setdefault(s.view.film.same, []).append(s)
    moved = [(abs(sum(s.change for s in ss) / len(ss)), max(s.view.at for s in ss), ss) for ss in by.values() if len(ss) >= GREW]
    if not moved:
        return None
    value, _, ss = max(moved, key=lambda m: m[:2])
    return Found(value, max(ss, key=lambda s: s.view.at).view, sorted(ss, key=lambda s: look.facts.names[s.who]))


def _say_grew(look, f):
    ss, title = f.more, f.view.film.title
    up, move, n = sum(s.change for s in ss) > 0, a_star(f.value), len(ss)
    names = [look.facts.names[s.who] for s in ss] if n < TOGETHER else [f'{number(n)} of you']
    alike = len({s.change for s in ss}) == 1
    who = f'both {both(names)}' if n == 2 and alike else both(names)
    return Words(f"{title} {'grows on you' if up else 'wears off'}: {'up' if up else 'down'} {move}{'' if alike else ' on average'} for {who} on a rewatch.",
                 'Grew on you' if up else 'Wore off', f"{'Up' if up else 'Down'} {move} for {n} of you, {title}", moved(sum(s.change for s in ss) / n), 'star' if f.value <= 1 else 'stars')


FAVORITE_OF = 3                  # people with stars for it


def _top_film(look):
    """Of what the club rated in that time, by its own ranking (film_ranks.py)."""
    import film_ranks
    p = next((p for p in film_ranks.ranking(look.facts, True, look.start, look.end) if p.of >= FAVORITE_OF), None)
    return p and Found(p.average, p.view, p)


def _say_top_film(look, f):
    from film_ranks import stars_from
    title = f.view.film.title
    return Words(f"The club's favorite {look.when}: {title}, {stars_from(f.value, f.more.of)}.", 'Favorite', f'{average(f.value)} stars, {title}', average(f.value), 'stars')


TOGETHER = 4                     # people, before it's a crowd


def _running_into(look):
    """An actor (of the first six) or a director in more of the club's films than anyone else. Two who are only in
    the same ones are one answer; more than that is a cast."""
    from film_pool import _cast, _directors, _rows
    films, who = {}, {}
    for v in look.views:
        if v.film.movie:
            films[v.film.key] = v
            who.setdefault(v.film.key, set()).add(v.who)
    seen, made = {}, {}
    for key, v in films.items():
        directors = _directors(v.film.movie.director, v.film.movie.crew_json)
        for name in {*directors, *_cast(_rows(v.film.movie.cast_json))}:
            seen.setdefault(name, set()).add(key)
        for name in directors:
            made.setdefault(name, set()).add(key)
    alike = {}                                           # {films: who's in all of them}
    for name, keys in seen.items():
        if len(keys) >= METRICS['running_into'].least and len(set().union(*(who[k] for k in keys))) > 1:
            alike.setdefault(frozenset(keys), []).append(name)
    most = max(map(len, alike), default=0)
    first = [keys for keys in alike if len(keys) == most]
    if len(first) != 1:
        return None
    names = sorted(n for n in alike[first[0]] if made.get(n) == first[0]) or sorted(alike[first[0]])
    if len(names) > 2:
        return None
    views = sorted((films[k] for k in first[0]), key=lambda v: v.at)
    return Found(most, views[-1], (names, made.get(names[0]) == first[0], [v.film.title for v in views]), subject=names[0])


def _say_running_into(look, f):
    names, made_them, titles = f.more
    n, which = number(f.value), f': {both(titles)}.' if f.value < 4 else f', most recently {titles[-1]}.'
    text = (f'{start(n)} {both(names)} films {look.when}' if made_them else
            f"{both(names)} {'' if look.over else 'has ' if len(names) == 1 else 'have '}turned up {'together ' if len(names) > 1 else ''}{times(f.value)} {look.when}")
    return Words(text + which, 'Kept seeing', f'{both(names)}, {f.value} films', str(f.value), 'films')


def _most_seen(look):
    by, active = {}, {v.who for v in look.views}
    for v in look.views:
        by.setdefault(v.film.key, {})[v.who] = v
    seen = max(by.values(), key=lambda who: (len(who), max(v.at for v in who.values())), default={})
    return Found(len(seen), max(seen.values(), key=lambda v: v.at), 2 * len(seen) > len(look.facts.members)) if len(seen) >= TOGETHER and 2 * len(seen) >= len(active) else None


def _say_most_seen(look, f):
    title = f.view.film.title
    return Words(f"{start(number(f.value))} of you {'saw' if look.over else 'have seen'} {title} {look.when}{', more than half the club' if f.more else ''}.",
                 'Most seen', f'{f.value} of you saw {title}', str(f.value), 'of you')


def _biggest_night(look):
    there = {}
    for v in look.views:
        if v.show:
            there.setdefault(v.show, []).append(v)
    most = max(there.values(), key=lambda vs: (len(vs), vs[0].at), default=())
    return Found(len(most), most[0]) if most else None


def _say_biggest_night(look, f):
    title = f.view.film.title
    return Words(f'{start(number(f.value))} of you were at {title} on {look.day(f.view.at)}.', 'Big night', f'{f.value} of you at {title}', str(f.value), 'of you')


FEW = 3                          # showings: more, and anybody could have gone
ON_SALE = timedelta(days=14)     # about how far ahead theatres list a film


def rare(look):
    """[(View, how often it was shown)]: the ones nobody else has seen, however they'd have seen it, and it's gone. (A film can be
    listed twice, with the event in one's name, so one that begins the same is the same here.) A time that's over keeps the ones it
    had: that it shows again next spring doesn't matter."""
    facts, kept, this = look.facts, look.facts.kept, ('rare', look.period, len(look.facts.views))
    if this not in kept:
        import letterboxd
        kept[this], known = [], [v for v in facts.between(look.start, look.end) if v.known]
        if len({v.who for v in known}) < TOGETHER:
            return []
        names, whole, begins = {}, {}, {}                    # {film: its name}, {name: who's seen it}, {how names begin: who's seen one that does}
        for v in facts.between(None, look.end):
            if v.film.key not in names:
                names[v.film.key] = letterboxd.clean_title(v.film.title)
            words = names[v.film.key].split()
            whole.setdefault(' '.join(words), set()).add(v.who)
            for i in range(len(words) + 1):
                begins.setdefault(' '.join(words[:i]), set()).add(v.who)

        def alone(v):
            words = names[v.film.key].split()
            return len(begins[' '.join(words)].union(*(whole.get(' '.join(words[:i]), ()) for i in range(1, len(words))))) == 1
        found = [v for v in known if v.show and v.sure and alone(v) and not facts.older.get(v.film.same, set()) - {v.who}]
        shown = facts.showings(look.end + ON_SALE if look.over else None) if found else {}
        for v in found:
            n, last = shown.get(v.film.movie.tmdb_id or -v.film.movie.id, (0, None))
            if 0 < n <= FEW and last < look.now:
                kept[this].append((v, n))
    return kept[this]


def _only_one(look):
    found = [(FEW + 1 - n, v.at, v, n) for v, n in rare(look) if look.may_name(v.who, v.row)]
    if not found:
        return None
    value, _, v, n = max(found, key=lambda f: f[:2])
    return Found(value, v, n)


def _say_only_one(look, f):
    who, title = look.facts.names[f.view.who], f.view.film.title
    return Words(f'{who} is the only one who caught {title}. It showed {times(f.more)}.', 'Only one', f'{who}, at {title}', '1', 'of you')


def _nights(look):
    """Days in a row with somebody out. One after midnight is still that night's."""
    day = lambda v: (v.at - timedelta(hours=places.NIGHT_ENDS)).date()
    out = {}
    for v in look.ever:
        if v.out:
            out.setdefault(day(v), []).append(v)
    runs = [r for r in _runs(out, 1) if out[r[-1]][-1].at >= look.start and len({v.who for d in r for v in out[d]}) > 1]
    if not runs:
        return None
    run = max(runs, key=lambda r: (len(r), r[-1]))
    nights = all(any(v.show and not places.is_matinee(v.at) for v in out[d]) for d in run)
    still = not look.over and run[-1] >= look.now.date() - timedelta(days=1)
    return Found(len(run), out[run[-1]][-1], (run[0], run[-1], 'nights' if nights else 'days', still), subject=run[0])


def _say_nights(look, f):
    first, last, what, still = f.more
    first, last = datetime.combine(first, NOON), datetime.combine(last, NOON)
    dates = f'{look.day(first)} to {last.day if first.month == last.month else look.day(last)}'
    text = f"Somebody {'has been' if still else 'was'} out {number(f.value)} {what} in a row, {f'since {look.day(first)}' if still else dates}."
    return Words(text, 'In a row', f'{f.value} {what}, {dates}', str(f.value), what)


def _oldest(look):
    v = min((v for v in look.views if v.film.year), key=lambda v: v.film.year, default=None)
    return v and Found(look.start.year - v.film.year, v)


def _say_oldest(look, f):
    film = f.view.film
    return Words(f"The oldest film {look.when}: {film.title}, from {film.year}.", 'Oldest', f'{film.title}, {film.year}', str(film.year), 'the oldest')


def _longest(look):
    v = max((v for v in look.views if v.film.minutes), key=lambda v: v.film.minutes, default=None)
    return v and Found(v.film.minutes, v)


def _say_longest(look, f):
    which = f'{f.view.film.title}, {hours(f.value)}'
    return Words(f'The longest film {look.when}: {which}.', 'Longest', which, str(f.value), 'minutes')


def _low_point(look):
    """What went wrong at a screening, the one most people said."""
    shows = {v.show: v for v in look.facts.between(look.start, look.end) if v.show}
    said = [(n, shows[sid].at, tag, shows[sid]) for sid, tally in look.facts.low_points.items() if sid in shows for tag, n in tally.items()]
    if not said:
        return None
    n, _, tag, v = max(said, key=lambda s: s[:3])
    return Found(n, v, tag, subject=('low point', v.show))


def _say_low_point(look, f):
    import notes
    what, title = notes.TAGS[f.more][1], f.view.film.title
    return Words(f'The low point {look.when}: {what[:1].lower()}{what[1:]} at {title}.', 'Low point', f'{what}, {title}', str(f.value), 'said so')


METRICS = {m.key: m for m in (
    Metric('genre', 'taste', 'compass', 1.5, 2.5, _genre, _say_genre),
    Metric('age', 'taste', 'calendar', 20, 80, _age, _say_age),
    Metric('weeks', 'time', 'calendar', 4, 12, _weeks, _say_weeks),
    Metric('time_of_day', 'time', 'clock', .5, 1, _time_of_day, _say_time_of_day),
    Metric('longest_sit', 'oddities', 'clock', 150, 330, _longest_sit, _say_longest_sit),
    Metric('again', 'oddities', 'stub', 2, 4, _again, _say_again),
    Metric('on_film', 'format', 'theatre', 3, 8, _on_film, _say_on_film),
    Metric('changed', 'ratings', 'edit', .5, 2, _changed, _say_changed),
    Metric('second_time', 'ratings', 'edit', .25, 1, _second_time, _say_second_time),
    Metric('holds_up', 'ratings', 'check', 3, 6, _holds_up, _say_holds_up),
    Metric('next_to_club', 'next to', 'users', .25, 1, _next_to('club', 5), _say_next_to('club')),
    Metric('next_to_all', 'next to', 'users', .25, 1, _next_to('audience', 10), _say_next_to('audience')),
    Metric('apart', 'ratings', 'edit', 1.5, 3, _apart, _say_apart),
    Metric('top_film', 'ratings', 'records', 4, 5, _top_film, _say_top_film),
    Metric('grew', 'ratings', 'edit', .5, 2, _grew, _say_grew),
    Metric('running_into', 'people', 'user', 3, 6, _running_into, _say_running_into),
    Metric('most_seen', 'together', 'users', TOGETHER, 8, _most_seen, _say_most_seen),
    Metric('biggest_night', 'together', 'users', TOGETHER, 8, _biggest_night, _say_biggest_night),
    Metric('only_one', 'oddities', 'stub', 1, FEW, _only_one, _say_only_one),
    Metric('nights', 'time', 'calendar', 4, 10, _nights, _say_nights),
    Metric('oldest', 'taste', 'calendar', 10, 100, _oldest, _say_oldest),
    Metric('longest', 'oddities', 'clock', 120, 240, _longest, _say_longest),
    Metric('low_point', 'theatres', 'warning', 1, 4, _low_point, _say_low_point),
)}
THEIRS = ('genre', 'age', 'weeks', 'time_of_day', 'longest_sit', 'again', 'on_film', 'changed', 'second_time', 'holds_up', 'next_to_club', 'next_to_all', 'apart')
CLUBS = ('top_film', 'running_into', 'most_seen', 'biggest_night', 'only_one', 'nights', 'grew')
CARD = (*CLUBS, 'changed', 'oldest', 'longest', 'low_point')        # in the order a card has them (the year's: years.py)


THEIRS_TO_BRING_UP = {'apart'}   # that somebody's alone on a film: nobody else puts it in the channel, the bot by itself least of all
NOT_A_FILM = {'age', 'weeks', 'time_of_day', 'nights', 'second_time', 'next_to_club', 'next_to_all'}   # one film's poster beside these would say it's about that film

# When one of somebody's is news again, once it's been said (stat_news.py: the bot says it in the channel by itself). One that counts
# has steps, (the first ones, and then every so many); a record is news when it's beaten; one that drifts with every film is said once a year.
# (Not `changed`: a post about that film gets a short reply there and then. Nor THEIRS_TO_BRING_UP.)
RECORD, ONCE = 'record', 'once a year'
STEPS = {'weeks': ((4,), 4), 'on_film': ((3, 5, 10), 10), 'again': ((2, 3, 4, 5), 5), 'holds_up': ((3, 4, 5), 5), 'longest_sit': RECORD,
         'genre': ONCE, 'age': ONCE, 'time_of_day': ONCE, 'second_time': ONCE, 'next_to_club': ONCE, 'next_to_all': ONCE}


def step(key, value):
    """How far one of these has got, by its number (Found.value, or a tidbit's `number`): the last step it's reached, 0 before the first."""
    if STEPS[key] == ONCE:
        return 1
    if STEPS[key] == RECORD:
        return int(value)
    first, then = STEPS[key]
    beyond = int(value - first[-1]) // then * then
    return first[-1] + beyond if beyond > 0 else max((n for n in first if n <= value), default=0)


def find(look, key):
    """What this one has to say here, or None: it takes the least that's worth a line."""
    f = METRICS[key].find(look)
    return f if f and f.value >= METRICS[key].least else None


# ─── Which ones to show ───────────────────────────────────────────────────────

NEWS = timedelta(days=7)         # it changed this week: that's a point


def ranked(look, keys, new=None):
    """[(score, which, Found)], the best first: how far past the least it takes, whether it's news, and whether
    nobody else comes near. `new`: (Found) → whether it's worth saying here."""
    out = []
    for key in keys:
        m, f = METRICS[key], find(look, key)
        if f and (not new or new(f)):
            score = 2 * min((f.value - m.least) / (m.wow - m.least), 1) + (look.now - f.view.at <= NEWS) + f.ahead / 2
            out.append((score, crc32(f'{key}:{look.who}'.encode()), key, f))          # (level: always the same one)
    out.sort(key=lambda r: r[:2], reverse=True)
    return [(score, key, f) for score, _, key, f in out]


def pick(look, keys, n, new=None, turns=False):
    """[(which, Found)], the best `n` of these (ranked): never two of a family, nor two about one film unless there's
    room left. `turns`: the first is another of the best each week."""
    found = ranked(look, keys, new)
    best, families, films = [], set(), set()
    for again in (False, True):
        for score, key, f in found:
            if METRICS[key].family not in families and (again or about(f) not in films) and len(best) < (n if again else len(found)):
                families.add(METRICS[key].family), films.add(about(f))
                best.append((score, key, f))
    if turns and best:
        near = [b for b in best if best[0][0] - b[0] <= 1]
        first = near[_monday(look.now.date()).toordinal() // 7 % len(near)]
        best = [first, *(b for b in best if b is not first)]
    return [(key, f) for _, key, f in best[:n]]


def about(found):
    return found.subject or found.view.film.key


def tidbit(look, key, f):
    """One, as it goes anywhere: {name: asks for it again (`one`), text: the sentence, label and short: the same on
    a card, number, unit, picture: {poster, icon}, film: {id, title} or None}. (What the club's channel would be told
    is person_cards.stat's.)"""
    m, film = METRICS[key], None if key in NOT_A_FILM else f.view.film
    return {'name': f"{key}:{look.who or 'club'}:{look.period}", **m.say(look, f)._asdict(), 'picture': {'poster': film and film.poster, 'icon': m.icon},
            'film': film and {'id': film.movie.id if film.movie else None, 'title': film.title}}


YOURS, ON_THEIR_PAGE, ON_THE_CLUBS = 3, 2, 2
IN_ITS_OWN_PLACE = {'next_to_club', 'next_to_all'}      # a panel on the same page says these about all of their films (star_gaps.panel)


def of_person(group, user, viewer, every=False):
    """What's worth saying about someone's films, for them or for a member of their club: this year's, or until
    there's something to say about it, last year's. Nothing for others if they've turned it off. `every`: the rest, too,
    each with `more` True: a page starts without them."""
    mine = user.id == viewer.id
    if not mine and user.stats_shown is False:
        return []
    f = facts(group)
    for year in (f.now.year, f.now.year - 1):
        look = Look(f, str(year), user.id, mine)
        n = YOURS if mine else ON_THEIR_PAGE
        found = pick(look, [key for key in THEIRS if key not in IN_ITS_OWN_PLACE], n, turns=True) or pick(look, THEIRS, n)
        if found:
            shown = {key for key, _ in found}
            rest = [(key, g) for _, key, g in ranked(look, THEIRS) if key not in shown] if every else []
            return [tidbit(look, key, g) for key, g in found] + [{**tidbit(look, key, g), 'more': True} for key, g in rest]
    return []


def of_club(group, period, every=False):
    """The same for the club's month. `every`: with its top films of all time."""
    import film_ranks
    look = Look(facts(group), period)
    found = [(key, f) for _, key, f in ranked(look, CARD)] if every else pick(look, CLUBS, ON_THE_CLUBS, turns=not look.over)
    top = film_ranks.stat(look.facts, 'top_films', 'all') if every else None
    return [tidbit(look, key, f) for key, f in found] + ([top] if top else [])


def one(group, name, viewer=None, named=None, heard=None, said=None, own=False):
    """The one with this name (tidbit's), as it is now, to `viewer` or to the whole club; None if it no longer stands,
    or isn't theirs to see. `named`, `heard`, `said`: a Look's, for one that goes in the club's channel. `own`: it's them
    telling the club, so it doesn't matter that they've turned theirs off for others."""
    from app import db, User
    import film_ranks
    key, whose, period = (name.split(':') + ['', ''])[:3]
    f = facts(group)
    if key in film_ranks.KEYS:                               # (of no month or year: a film's place in the club's ranking)
        return film_ranks.stat(f, key, period, posted=named is not None) if whose == 'club' else None
    user = db.session.get(User, int(whose)) if whose.isdigit() else None
    if key not in (THEIRS if user else CARD) or (whose != 'club' and (not user or not user.is_active or user.id not in f.members)):
        return None
    mine = bool(user and viewer) and user.id == viewer.id
    if user and not mine and not own and user.stats_shown is False:
        return None
    try:
        look = Look(f, period, user and user.id, mine, named, heard, said, aloud=own)
    except ValueError:
        return None
    found = find(look, key)
    return tidbit(look, key, found) if found else None


def lines(group, period, keys):
    """[[label, which]] for a list: these ones, if they've something to say."""
    look = Look(facts(group), period)
    return _as_lines(look, {key: f for key in keys if (f := find(look, key))})


def _as_lines(look, found, order=CARD):
    return [[w.label, w.short] for key in order if key in found for w in (METRICS[key].say(look, found[key]),)]


ON_A_CARD, MONTHS_BACK = 4, 3    # lines beside who saw the most, and the keys


def card(group, period, named=None, heard=None):
    """The lines for a month's card: the best of them, and none about the same thing as the card before. `named`: who can
    be (None: anyone); who saw a film goes on it only if `heard` (person, screening) says the channel has heard."""
    f, months, chosen = facts(group), [period], {}
    for _ in range(MONTHS_BACK):                         # (what the last one said depends on the one before it)
        months.insert(0, (bounds(months[0])[0] - timedelta(days=1)).strftime('%Y-%m'))
    for month in months:
        look, said = Look(f, month, named=named, heard=heard), {about(g) for g in chosen.values()}
        chosen = dict(pick(look, CARD, ON_A_CARD, lambda g: about(g) not in said))
    return _as_lines(look, chosen)


# ─── The leaderboard's titles ─────────────────────────────────────────────────

SHARPSHOOTER_MIN = 10            # trivia answers before accuracy can win anything

# (key, title, what it counts, which of club_stats.member_stats, the least that can win)
TITLES = (
    ('night_owl', 'Night owl', 'screenings at 9:30 PM or later', 'late', 2),
    ('purist', 'Purist', 'film-print screenings', 'film_prints', 2),
    ('explorer', 'Explorer', 'different theatres', 'theatres', 3),
    ('early_bird', 'Early bird', "times first to say they're going", 'first_going', 2),
    ('critic', 'Critic', 'comments on screenings', 'comments', 3),
    ('sharpshooter', 'Sharpshooter', 'trivia accuracy', 'trivia_accuracy', 1),
    ('regular', 'Regular', 'weeks in a row with a screening', 'week_streak', 2),
)


def titles(rows):
    """The period's titles, if anyone reached the least it takes: [{key, title, what, value, users: everyone
    who's level on it, in the rows' order}]. `rows`: club_stats.leaderboard's."""
    out = []
    for key, title, what, stat, least in TITLES:
        def value(r):
            if stat == 'trivia_accuracy':
                t = r['stats']['trivia']
                return t['accuracy'] if t['answered'] >= SHARPSHOOTER_MIN else None
            return r['stats'][stat]
        most = max((v for v in map(value, rows) if v is not None), default=0)
        if most >= least:
            out.append({'key': key, 'title': title, 'what': what, 'value': most, 'users': [r['user'] for r in rows if value(r) == most]})
    return out
