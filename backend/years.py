"""A club's year: the lines only a year has (its biggest month, what it opened and closed with, the pair of the year), and
one for everyone in it, the best true thing about each person's.

They're stats like tidbits.py's, in the same list (METRICS), and every rule of a Look holds. recaps.py puts them on the card and
in the post on January 1; the Club page has the same ones, "so far" until the year is over.

  lines      the club's, for the year's card: the best of them, one of a kind, and always the pair if there is one
  everyone   a line each. Whoever is ahead on something gets it, and the next one their next best (_give_out)
"""
from collections import Counter
from datetime import timedelta
from itertools import combinations
from zlib import crc32

import film_pool
import places
from tidbits import (FEW, KINDS, METRICS, THEIRS_TO_BRING_UP, Found, Look, Metric, Words, _as_lines, a_star, about, average, both, facts, find, hours, in_stars, number, pick, rare, ranked, stars,
                     start, times)


# ─── The club's ───────────────────────────────────────────────────────────────

CROWD = 4                        # people out together: from there it's everybody's night, and says nothing about two of them
SMALL_NIGHTS = 2


def _pair(look):
    """The two who go together the most: first by the nights when it was hardly anyone else, then by all of them. In a club's channel,
    only by what it's heard of them both; and still ahead of everybody else's, all told."""
    there, may = {}, {}
    for v in look.facts.between(look.start, look.end):
        if v.show:
            there.setdefault(v.show, {})[v.who] = v

    def tell(uid, v):
        if uid not in may:
            may[uid] = look.may_name(uid)
        return may[uid] and v.known and (look.named is None or (look.heard(uid, v.row).get(v.show) or {}).get('at'))
    ever, told, last = {}, {}, {}
    for who in there.values():
        for two in combinations(sorted(who), 2):
            for tally in (ever, told) if all(who[uid].sure and tell(uid, who[uid]) for uid in two) else (ever,):
                small, films = tally.get(two, (0, frozenset()))
                tally[two] = small + (len(who) < CROWD), films | {who[two[0]].film.key}
                last[two] = who[two[0]]
    ever, told = ({two: (small, len(films)) for two, (small, films) in tally.items()} for tally in (ever, told))
    first = max(told, key=told.get, default=None)
    if not first or told[first][0] < SMALL_NIGHTS or any(n >= told[first] for two, n in ever.items() if two != first):
        return None
    return Found(told[first][1], last[first], sorted(look.facts.names[uid] for uid in first), subject='pair')


def _say_pair(look, f):
    return Words(f'{both(f.more)} {"saw" if look.over else "have seen"} {f.value} films together {look.when}.', 'Pair of the year', f'{both(f.more)}, {f.value} films together',
                 str(f.value), 'together')


MONTHS = 6                       # with films, before one of them can be the biggest


def _big_month(look):
    """By different films, as each month's card counts them."""
    films, last = {}, {}
    for v in look.facts.between(look.start, look.end):
        films.setdefault(v.at.month, set()).add(v.film.key)
        last[v.at.month] = v
    most = sorted(films, key=lambda m: len(films[m]), reverse=True)
    if len(most) < MONTHS:
        return None
    return Found(len(films[most[0]]) - len(films[most[1]]), last[most[0]], (look.start.replace(month=most[0]).strftime('%B'), len(films[most[0]])), subject='month')


def _say_big_month(look, f):
    month, n = f.more
    return Words(f"{month} {'was the big one' if look.over else 'is the big one so far'}: {n} films.", 'Big month', f'{month}, {n} films', str(n), f'in {month}')


def _opening(views, last=False):
    """What was seen first (or last): one film, or the two on that day if nobody can say which came first. None: there were more."""
    day = views[-1 if last else 0].at.date()
    that_day = [v for v in views if v.at.date() == day]
    if all(v.show for v in that_day):                    # (only a screening has a time)
        at = that_day[-1 if last else 0].at
        that_day = [v for v in that_day if v.at == at]
    films = {v.film.same: v for v in that_day}
    return list(films.values()) if len(films) < 3 else None


def _bookends(look):
    views = [v for v in look.views if v.sure]
    if not views or views[0].at.month > 1 or (look.over and views[-1].at.month < 12):      # (a club that began in March didn't open its year with anything)
        return None
    first, last = _opening(views), _opening(views, last=True) if look.over else []
    if first is None or last is None:
        return None
    return Found(len({v.film.key for v in views}), (last or first)[-1], [[v.film.title for v in some] for some in (first, last)])


def _say_bookends(look, f):
    first, last = (both(some) if some else None for some in f.more)
    if not last:
        return Words(f'The year opened with {first}.', 'Opened with', first, str(f.value), 'films')
    return Words(f'{look.title} opened with {first} and closed with {last}.', 'First and last', f'{first}, then {last}', str(f.value), 'films')


KNOWN_LENGTH = .8                # of what they saw, before the hours can be added up


def _hours(look):
    out = [v for v in look.facts.between(look.start, look.end) if v.out]
    long = [v.film.minutes for v in out if v.film.minutes]
    return Found(sum(long) // 60, out[-1], len(long) == len(out), subject='hours') if out and len(long) >= KNOWN_LENGTH * len(out) else None


def _say_hours(look, f):
    some = f'About {5 * round(f.value / 5)}' if f.more else f'At least {5 * (f.value // 5)}'          # (nobody knows how long some of them are)
    return Words(f'{some} hours in the dark between you {look.when}.', 'In the dark', f'{some} hours between you', some.split()[-1], 'hours')


def _decades(look):
    """Every one from the oldest to the newest, or all but one."""
    seen = {}
    for v in look.views:
        if v.film.year:
            seen[v.film.year // 10 * 10] = v
    run = range(min(seen, default=0), max(seen, default=-10) + 1, 10)
    missing = [d for d in run if d not in seen]
    return Found(len(run), max(seen.values(), key=lambda v: v.at), (run[0], run[-1], missing), subject='decades') if run and len(missing) < 2 else None


def _say_decades(look, f):
    first, last, missing = f.more
    which = f"from the {first}s to the {last}s{f', except the {missing[0]}s' if missing else ''}"
    return Words(f'A film from every decade {which}.', 'Decades', f'Every one {which}', str(f.value - len(missing)), 'decades')


# ─── One person's ─────────────────────────────────────────────────────────────
# Next to the ones their page has (tidbits.THEIRS): there may be twenty people to say something different about.

def _most(look, count):
    """How many somebody has, and whether that's more than anyone."""
    mine = count(look.views)
    return mine, mine > max(map(count, look.others.values()), default=0)


def _late(look):
    late = lambda views: sum(bool(v.show) and places.is_late(v.at) for v in views)
    n, ahead = _most(look, late)
    return Found(n, [v for v in look.views if v.show and places.is_late(v.at)][-1], subject='late', ahead=True) if n and ahead else None


def _theatres(look):
    where = lambda v: v.out and (v.row.theatre_id or getattr(v.row, 'theatre_name', None))
    n, ahead = _most(look, lambda views: len({where(v) for v in views} - {None, False}))
    return Found(n, look.views[-1], subject='theatres', ahead=True) if n and ahead else None


def _regular(look):
    """The theatre they go to more than anyone else does."""
    went = lambda views: Counter(v.row.theatre_id for v in views if v.out and v.row.theatre_id)
    others = [went(views) for views in look.others.values()]
    found = [(n, tid) for tid, n in went(look.views).items() if n > max((theirs[tid] for theirs in others), default=0)]
    if not found:
        return None
    n, tid = max(found)
    v = [v for v in look.views if v.out and v.row.theatre_id == tid][-1]
    return Found(n, v, places.map_name(v.row.theatre), subject=('theatre', tid), ahead=True)


def _caught(look):
    theirs = {v.show for v in look.views}
    found = [(FEW + 1 - n, v.at, v) for v, n in rare(look) if v.who == look.who and v.show in theirs]
    if not found:
        return None
    value, _, v = max(found, key=lambda f: f[:2])
    return Found(value, v, ahead=True)


def _double(look):
    """Different films on one day, out. One after midnight is still that night's."""
    days = {}
    for v in look.views:
        if v.out and v.sure:
            days.setdefault((v.at - timedelta(hours=places.NIGHT_ENDS)).date(), {})[v.film.same] = v
    most = max(days.values(), key=lambda films: (len(films), max(v.at for v in films.values())), default={})
    return Found(len(most), list(most.values())[-1], [v.film.title for v in most.values()]) if most else None


def _person(who):
    """The one they've seen the most films by, or with. Two who are in the same ones are one answer; more than that is a cast."""
    def find(look):
        films, seen = {v.film.key: v for v in look.views if v.film.movie}, {}
        for key, v in films.items():
            for name in who(v.film.movie):
                seen.setdefault(name, set()).add(key)
        alike = {}
        for name, keys in seen.items():
            alike.setdefault(frozenset(keys), []).append(name)
        most = max(map(len, alike), default=0)
        first = [keys for keys in alike if len(keys) == most]
        if len(first) != 1 or len(alike[first[0]]) > 2:
            return None
        names = sorted(alike[first[0]])
        return Found(most, max((films[k] for k in first[0]), key=lambda v: v.at), names, subject=names[0])
    return find


def _directors(movie):
    return film_pool._directors(movie.director, movie.crew_json)


def _actors(movie):
    """(Somebody who directed it too is a director: that's said already.)"""
    return set(film_pool._cast(film_pool._rows(movie.cast_json))) - set(_directors(movie))


def _leading(look, of):
    """(how many, which) of the one more of their films are than any other, by `of`(view); None if two are level."""
    films = {}
    for v in look.views:
        films.setdefault(of(v), {})[v.film.key] = v
    films.pop(None, None)
    first = sorted(films, key=lambda which: len(films[which]), reverse=True)[:2]
    if not first or len(first) == 2 and len(films[first[0]]) == len(films[first[1]]):
        return None
    return len(films[first[0]]), first[0], max(films[first[0]].values(), key=lambda v: v.at)


def _month(look):
    n, month, v = _leading(look, lambda v: v.at.month) or (0, None, None)
    return v and Found(n, v, look.start.replace(month=month).strftime('%B'), subject='month')


def _decade(look):
    """Never the one it's now: that's just what's playing."""
    n, decade, v = _leading(look, lambda v: v.film.year and v.film.year // 10 * 10) or (0, None, None)
    return v and Found(n, v, decade, subject='decade') if decade != look.start.year // 10 * 10 else None


METRICS.update({m.key: m for m in (
    Metric('pair', 'pair', 'users', 8, 30, _pair, _say_pair),
    Metric('big_month', 'time', 'calendar', 3, 15, _big_month, _say_big_month),
    Metric('bookends', 'first and last', 'stub', 10, 100, _bookends, _say_bookends),
    Metric('hours', 'hours', 'clock', 100, 1000, _hours, _say_hours),
    Metric('decades', 'decades', 'calendar', 8, 11, _decades, _say_decades),
    Metric('late', 'time', 'clock', 3, 12, _late, None),                    # (what these say is in LINES)
    Metric('theatres', 'theatres', 'theatre', 4, 10, _theatres, None),
    Metric('regular', 'theatres', 'theatre', 4, 25, _regular, None),
    Metric('caught', 'oddities', 'stub', 1, FEW, _caught, None),
    Metric('double', 'oddities', 'stub', 2, 4, _double, None),
    Metric('director', 'people', 'user', 3, 6, _person(_directors), None),
    Metric('actor', 'people', 'user', 3, 6, _person(_actors), None),
    Metric('month', 'time', 'calendar', 4, 16, _month, None),
    Metric('decade', 'taste', 'calendar', 4, 12, _decade, None),
)})
CLUBS = ('top_film', 'bookends', 'big_month', 'nights', 'hours', 'running_into', 'most_seen', 'biggest_night', 'only_one', 'grew', 'changed', 'decades', 'oldest', 'longest', 'low_point')


class _Card(Look):
    """It has the year over it: a day needn't say which."""
    def day(self, at, again=None):
        return super().day(at, again).removesuffix(f', {self.period}')


def lines(group, year, room, named=None, heard=None):
    """The card's, `room` of them at most: [[label, which]]. `named`, `heard`: a Look's."""
    look = _Card(facts(group), year, named=named, heard=heard)
    pair = find(look, 'pair')
    return _as_lines(look, {'pair': pair, **dict(pick(look, CLUBS, room - 1))} if pair else dict(pick(look, CLUBS, room)), ('pair', *CLUBS))


# ─── A line for everyone ──────────────────────────────────────────────────────

ENOUGH = 5                       # viewings, before there's anything to say about somebody's year but how many


def films(n):
    return f"{number(n)} film{'' if n == 1 else 's'}"


def _on_film(f):
    return f"{films(f.value)} on {both(f.more, 'or')}{', the most of anyone' if f.ahead else ''}"


def _time_of_day(f):
    when, k, n = f.more
    return f"{number(k) if n is None else f'all {number(n)}' if k == n else f'{number(k)} of {number(n)}'} screenings {when}"


def _again(f):
    title = f.view.film.title
    return f'went back to see {title} again' if f.value == 2 else f'kept going back to {title}, {times(f.value)} in all'


def _double_said(f):
    return f'two in one day: {both(f.more)}' if f.value == 2 else f'{films(f.value)} in one day'


# What each says after somebody's name: "Cam: at the movies seven weeks in a row". It reads the same whether the year's over or not.
LINES = {
    'genre': lambda f: f'more {KINDS[f.more[0]]} than anyone, {number(f.more[1])}' + (f' of {number(f.more[2])}' if f.more[2] else ''),
    'age': lambda f: f'films {f.value} years old on average',
    'weeks': lambda f: f'at the movies {number(f.value)} weeks in a row',
    'time_of_day': _time_of_day,
    'late': lambda f: f'more late shows than anyone, {number(f.value)}',
    'longest_sit': lambda f: f'{hours(f.value)} of {f.view.film.title} in one sitting',
    'again': _again,
    'double': _double_said,
    'on_film': _on_film,
    'theatres': lambda f: f'{number(f.value)} theatres, more than anyone',
    'regular': lambda f: f'{number(f.value)} trips to {f.more}, more than anyone',
    'caught': lambda f: f'the only one who caught {f.view.film.title}',
    'director': lambda f: f'{number(f.value)} {both(f.more)} films',
    'actor': lambda f: f'{films(f.value)} with {both(f.more)}',
    'month': lambda f: f'{films(f.value)} in {f.more} alone',
    'decade': lambda f: f'{films(f.value)} from the {f.more}s',
    'changed': lambda f: f'took {f.view.film.title} from {in_stars(f.more.first)} to {stars(f.more.last)}',
    'second_time': lambda f: f"likes a film {'more' if f.more > 0 else 'less'} on a rewatch, by {a_star(f.value)} on average",
    'next_to_club': lambda f: f'rates films {f.more.way} than the rest of the club, by {a_star(f.value)} on average',
    'next_to_all': lambda f: f'rates films {f.more.way} than audiences, by {a_star(f.value)} on average',
    'apart': lambda f: f'gave {f.view.film.title} {in_stars(f.more.stars)}, and the rest of the club {average(f.more.club)}',
    'holds_up': lambda f: f'{in_stars(f.more.last)} for {f.view.film.title}, all {number(f.more.times)} times',
}
NAMES_IT = {'longest_sit', 'again', 'caught', 'changed', 'holds_up', 'apart'}    # the ones a film's poster goes beside


def everyone(group, year, may, said=None):
    """[{user, line, film: {id, title, poster} if the line's about one}], by name: everybody of `may` (ids) who saw anything that year, and [] until
    there's something to say about one of them besides how many. `said`: (person) → the screenings of theirs the channel has heard
    about (a Look's), None for the site's: there it's what their club can see. Nobody's own private films are ever in it, only in how many."""
    from app import _brief_user
    f, theirs = facts(group), {}
    look = Look(f, year)
    count = Counter(v.who for v in f.between(look.start, look.end))
    people = sorted((uid for uid in set(may) & f.members if count[uid]), key=lambda uid: (f.names[uid].lower(), uid))
    for uid in people:
        if count[uid] >= ENOUGH and not f.quiet(uid):
            theirs[uid] = [(key, g) for _, key, g in ranked(Look(f, year, uid, said=said and said(uid)), [k for k in LINES if k not in THEIRS_TO_BRING_UP])]
    given = _give_out(theirs)
    out = []
    for uid in people:
        key, g = given.get(uid, (None, None))
        film = g and key in NAMES_IT and g.view.film
        out.append({'user': _brief_user(f.people[uid]), 'line': start(LINES[key](g) if g else films(count[uid])),
                    'film': {'id': film.movie.id if film.movie else None, 'title': film.title, 'poster': film.poster} if film else None})
    return out if given else []


def _give_out(theirs):
    """{person: (which, Found)} from {person: [(which, Found)], the best first}. Everybody asks for their best; whoever is ahead on it
    has it, and the other asks for their next. Level: it's for whoever has less else to say. Somebody with nothing left has the same
    kind as another, about something else if they can. Nobody's place in a list, or the time of day, comes into it."""
    has, asked = {}, dict.fromkeys(theirs, 0)
    first = lambda key, uid: (dict(theirs[uid])[key].value, -len(theirs[uid]), crc32(f'{key}:{uid}'.encode()))
    waiting = sorted(theirs)
    while waiting:
        uid = waiting.pop()
        if asked[uid] == len(theirs[uid]):
            continue
        key = theirs[uid][asked[uid]][0]
        asked[uid] += 1
        both_want = [uid, has[key]] if key in has else [uid]
        has[key] = max(both_want, key=lambda who: first(key, who))
        waiting += [who for who in both_want if who != has[key]]
    given = {uid: (key, dict(theirs[uid])[key]) for key, uid in has.items()}
    for uid in sorted(set(theirs) - set(given)):
        taken = {(key, about(g)) for key, g in given.values()}
        if theirs[uid]:
            given[uid] = next(((key, g) for key, g in theirs[uid] if (key, about(g)) not in taken), theirs[uid][0])
    return given
