"""Small true things about what a club watches: the oldest film of the month, seven weeks in a row, the
night most of you were there. The site, the cards and the bot all get them here, so they can't differ.

  Facts     what they're worked out from, read once: who saw what, when and where, and which of it the
            club knows about
  METRICS   one for each: how it's worked out (`find`: numbers, or None when it isn't worth a line) and
            its words (`say`)

Films nobody posted are somebody's diary: they're in the club's totals, and never named, described or
hinted at to anyone else (Facts.told).
"""
from bisect import bisect_left
from datetime import datetime, timedelta
from functools import cached_property
from typing import Callable, NamedTuple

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


class View(NamedTuple):
    """One person seeing one film once."""
    who: int
    at: datetime                 # noon, for a film with only a day
    film: Film
    row: object                  # the Showtime or the Stub
    show: int | None             # the screening, if it was one of ours: only those have a time
    out: bool                    # at a theatre
    known: bool                  # the club can see they saw it


def facts(group):
    """The club's Facts, read once a request."""
    return once(('facts', group.id), lambda: Facts(group))


class Facts:
    """Everything `group`'s members have watched, up to what's still running now."""

    def __init__(self, group):
        import check_ins
        import club_news
        import stubs
        from app import Showtime, member_ids
        self.group, self.now, self.members = group, places.club_now(group), member_ids(group.id)
        self.until = self.now - club_news.IT_IS_OVER
        rows = [(uid, s) for uid, ss in club_stats.watched(group, self.members, None, self.until).items() for s in ss]
        logged = [s for _, s in rows if not isinstance(s, Showtime)]
        posted, went = {s.id for s in stubs.posted_in(logged, [group.id])}, check_ins.went(self.members, group.id)
        # A check-in for a plan made in another club stays that club's (check_ins.shown_in).
        elsewhere = {(r.user_id, r.showtime_id) for r in went} - {(r.user_id, r.showtime_id) for r in check_ins.shown_in(group.id, went)}
        film = _films(rows, logged)
        self.views = sorted((
            View(uid, s.start_time, film(s), s, s.id, True, (uid, s.id) not in elsewhere) if isinstance(s, Showtime) else
            View(uid, datetime.combine(stubs.day_of(s), NOON), film(s), s, None, s.place == 'theatre', s.id in posted)
            for uid, s in rows), key=lambda v: v.at)
        self._at = [v.at for v in self.views]

    def between(self, start, end):
        """Every view in that time, by when: for totals. What's said of one comes from `told`."""
        return self.views[bisect_left(self._at, start):bisect_left(self._at, end)]

    def told(self, start, end):
        """The ones that can be named: what the club knows about."""
        return [v for v in self.between(start, end) if v.known]

    @cached_property
    def low_points(self):
        """{screening id: {tag: how many said it}}: what went wrong, by the club's notes (notes.py)."""
        import notes
        if not self.group.notes_enabled:
            return {}
        said = notes.counts(self.group.id, {v.show for v in self.views if v.show}, self.members)
        return {sid: heads_up for sid, tally in said.items() if (heads_up := {tag: n for tag, n in tally.items() if tag in notes.HEADS_UP})}


def _films(rows, logged):
    """How to get from a Showtime or a Stub to its Film."""
    import stubs
    from app import LetterboxdEntry, Movie, Showtime
    ours = stubs.ours(logged)
    movies = {m.id: m for m in Movie.query.filter(Movie.id.in_({s.movie_id for _, s in rows if isinstance(s, Showtime)}))}
    others, lengths, made = [s for s in logged if s.id not in ours], {}, {}
    ids = {}                                             # {(title, year): the TMDB ids it's been logged with}
    for s in others:
        ids.setdefault((s.title_key, s.year), set()).update({s.tmdb_id} - {None})
    # How long the ones we don't list are, from the diaries they were in: TMDB's, so a 120 needs its id (a venue's is a guess).
    for e in LetterboxdEntry.query.filter(LetterboxdEntry.user_id.in_({s.user_id for s in others}), LetterboxdEntry.runtime > 0) if others else ():
        if e.runtime != 120 or e.tmdb_id:
            lengths[stubs.title_key(e.title), e.year] = e.runtime

    def film(s):
        m = movies[s.movie_id] if isinstance(s, Showtime) else ours.get(s.id)
        if m:
            key, year = m.id, (m.release_year or '')[:4]
            facts = m.title, int(year) if year.isdigit() else None, m.minutes
        else:
            named = s.title_key, s.year
            tmdb = s.tmdb_id or (min(ids[named]) if len(ids[named]) == 1 else None)
            key, facts = ('tmdb', tmdb) if tmdb else named, (s.title, s.year, lengths.get(named))
        return made.setdefault(key, Film(key, *facts))
    return film


# ─── The stats ────────────────────────────────────────────────────────────────

class Found(NamedTuple):
    """A stat with something to say."""
    value: float
    at: datetime                 # when it last changed
    film: Film | None = None
    more: object = None          # whatever else its words need


class Words(NamedTuple):
    text: str                    # a sentence that stands by itself
    label: str                   # …and on a card: what it is
    short: str                   # and which, or who


class Metric(NamedTuple):
    key: str
    find: Callable               # (facts, start, end) → Found or None
    say: Callable                # (found) → Words


OLD_ENOUGH = 10                  # years: a newer one is no "oldest"
LONG_ENOUGH = 120                # minutes


def _oldest(facts, start, end):
    v = min((v for v in facts.told(start, end) if v.film.year), key=lambda v: v.film.year, default=None)
    return Found(start.year - v.film.year, v.at, v.film) if v and start.year - v.film.year >= OLD_ENOUGH else None


def _longest(facts, start, end):
    v = max((v for v in facts.told(start, end) if v.film.minutes), key=lambda v: v.film.minutes, default=None)
    return Found(v.film.minutes, v.at, v.film) if v and v.film.minutes >= LONG_ENOUGH else None


def _low_point(facts, start, end):
    """What went wrong at a screening, the one most people said."""
    shows = {v.show: v for v in facts.between(start, end) if v.show}
    said = [(n, shows[sid].at, tag, shows[sid]) for sid, tally in facts.low_points.items() if sid in shows for tag, n in tally.items()]
    if not said:
        return None
    n, at, tag, v = max(said, key=lambda s: s[:3])
    return Found(n, at, v.film, tag)


def hours(minutes):
    return f'{minutes // 60}h {minutes % 60:02d}m'


def _say_low_point(f):
    import notes
    what = notes.TAGS[f.more][1]
    return Words(f'The low point: {what[:1].lower()}{what[1:]} at {f.film.title}.', 'Low point', f'{what}, {f.film.title}')


METRICS = {m.key: m for m in (
    Metric('oldest', _oldest, lambda f: Words(f'The oldest was {f.film.title}, from {f.film.year}.', 'Oldest', f'{f.film.title}, {f.film.year}')),
    Metric('longest', _longest, lambda f: Words(f'The longest was {f.film.title}, {hours(f.value)}.', 'Longest', f'{f.film.title}, {hours(f.value)}')),
    Metric('low_point', _low_point, _say_low_point),
)}


def lines(facts, period, keys):
    """[[label, which]] for a card or a list: these ones, in this order, if they've something to say."""
    start, end = bounds(period)
    found = [(METRICS[key], METRICS[key].find(facts, start, end)) for key in keys]
    return [[w.label, w.short] for w in (m.say(f) for m, f in found if f)]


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
