"""Somebody's own month, or year, on one card: how many films, where they went, a few of the posters, and the best of what
stood out. The club's is recaps.py's: this has its shape, its ranking (tidbits.pick) and its pen (map_pictures.person).

There are two of everybody's:

  theirs       (`mine`) everything they've seen, with what's only in their diary or came with a file from before. For nobody else, ever.
  the club's   as if what the club can't see had never happened: not named, not counted, nowhere on the map, and no line that stands
               only because of it. It's what another member opens on their page, and what goes in the channel.

Only they can put theirs in the channel, and that's their say-so for that one card, as with a stat (person_cards.recap). Whoever else is
on it (who they go with) never said so: they're there by what the channel has heard about them. A film they said not to share is
counted, and has no name on it. Nobody is sent one, and none goes up by itself.

  of           either of them, as the picture and the page have it
  as_they_see  theirs, with what nobody else sees said, and what would go in the channel
  picture      where the picture of one is kept
"""
import hashlib
import json
from collections import Counter
from datetime import datetime

import club_stats
import places
import tidbits
import years
from tidbits import METRICS, Found, Look, Metric, both, figure, number, pick

LISTED = 3                       # films: up to here the card says which they were
ON_THE_MONTHS, ON_THE_YEARS = 5, 8                   # lines
UNDER_A_MAP, INSTEAD_OF_ONE = 7, 10                  # posters


# ─── What only a card about somebody has ──────────────────────────────────────

def _usual(look):
    """The theatre they were at the most: once in four at least, and more than at any other."""
    out = [v for v in look.views if v.out and v.row.theatre_id]
    first = Counter(v.row.theatre_id for v in out).most_common(2)
    if not first or 4 * first[0][1] < len(out) or len(first) == 2 and first[0][1] == first[1][1]:
        return None
    v = [v for v in out if v.row.theatre_id == first[0][0]][-1]
    return Found(first[0][1], v, places.map_name(v.row.theatre), subject=('theatre', first[0][0]))


def _company(look):
    """Who was there with them the most: first by the nights when it was hardly anyone else, then by all of them. In the channel, by what
    it has heard about that person, and still ahead of everybody, all told (as for the pair of the year)."""
    mine, crowd, there = {v.show: v for v in look.views if v.show and v.sure}, Counter(), {}
    for v in look.facts.between(look.start, look.end):
        if v.show in mine:
            crowd[v.show] += 1
            if v.who != look.who and v.sure and v.known:
                there.setdefault(v.who, []).append(v)
    tally = lambda views: (sum(crowd[v.show] < years.CROWD for v in views), len(views))
    first = max(there, key=lambda uid: tally(there[uid]), default=None)
    if first is None or not look.may_name(first):
        return None
    told = [v for v in there.pop(first) if look.named is None or (look.heard(first, v.row).get(v.show) or {}).get('at')]
    if not told or any(tally(views) >= tally(told) for views in there.values()):
        return None
    return Found(len(told), mine[told[-1].show], look.facts.names[first], subject=('company', first))


def _keys(look):
    """The theatres whose key they had at the end of the year, or that were new to them this month. For anybody else, only if the visits the
    club can see are enough for it by themselves."""
    import club_news
    f, whole_year, new_year = look.facts, len(look.period) == 4, datetime(look.start.year, 1, 1)
    now = club_news.held(f.group, look.start.year) if f.until < look.end else club_news.held_at(f.group, look.end)
    then = {} if whole_year else club_news.held_at(f.group, look.start)

    def held(known):
        out = {}
        for v in f.between(new_year, look.end):
            if v.out and (v.known or v.who != look.who or not known):
                out.setdefault(v.who, []).append(v.row)
        before = {} if whole_year else club_stats.keys(club_stats.visits(out, until=look.start), then)
        return {tid for tid, uid in club_stats.keys(club_stats.visits(out), now).items() if uid == look.who and before.get(tid) != uid}
    theirs = held(False) if look.mine else held(False) & held(True)
    went = {v.row.theatre_id: v for v in look.views if v.out and v.row.theatre_id in theirs}
    return Found(len(went), max(went.values(), key=lambda v: v.at), sorted(places.map_name(v.row.theatre) for v in went.values()), subject='keys', ahead=True) if went else None


def _busiest(look):
    """The month with the most, ahead of the next, by viewings: what its own card says."""
    months = Counter(v.at.month for v in look.views)
    first = months.most_common(2)
    if len(months) < MONTHS or first[0][1] == first[1][1]:
        return None
    v = [v for v in look.views if v.at.month == first[0][0]][-1]
    return Found(first[0][1], v, look.start.replace(month=first[0][0]).strftime('%B'), subject='month')


def _hours(look):
    """All of it, at home too."""
    long = [v.film.minutes for v in look.views if v.film.minutes]
    return Found(sum(long) // 60, look.views[-1], len(long) == len(look.views), subject='hours') if long and len(long) >= years.KNOWN_LENGTH * len(look.views) else None


MONTHS = 3                       # with films in them, before one's the big one
RATED = 3                        # films with stars, before one's the highest


def _stars(look):
    """{Film.same: the last stars they gave it in that time}, of the ones this reader may see."""
    out = {}
    for (uid, same), seen in look.about.viewings.items():
        for it in seen if uid == look.who else ():
            if it.stars is not None and (look.mine or it.open) and look.start <= it.view.at < look.end:
                out[same] = it
    return out


def _highest(look):
    """One film, or two that are level: more than that, and it isn't one that stood out."""
    rated = _stars(look)
    most = max((it.stars for it in rated.values()), default=0)
    first = sorted((it.view for it in rated.values() if it.stars == most), key=lambda v: v.at)
    return Found(most, first[-1], [v.film.title for v in first]) if len(rated) >= RATED and len(first) < 3 else None


METRICS.update({m.key: m for m in (                          # (what they say is in SAYS)
    Metric('usual', 'theatres', 'theatre', 3, 20, _usual, None),
    Metric('company', 'company', 'users', 3, 15, _company, None),
    Metric('keys', 'keys', 'key', 1, 4, _keys, None),
    Metric('busiest', 'time', 'calendar', 5, 20, _busiest, None),
    Metric('all_told', 'hours', 'clock', 15, 45, _hours, None),
    Metric('all_year', 'hours', 'clock', 60, 300, _hours, None),
    Metric('highest', 'ratings', 'check', 4, 5, _highest, None),
)})


# ─── The lines ────────────────────────────────────────────────────────────────

def _more(what, n):
    return f'{what}, {n} films'


def _said(key, look, f):
    return METRICS[key].say(look, f)[1:3]                    # (its label, and which)


def _about_hours(look, f):
    return 'All told', f'{"About" if f.more else "At least"} {5 * (round(f.value / 5) if f.more else f.value // 5)} hours'      # (nobody knows how long some of them are)


# What a line says, in the order a card has them: (what, which). There's a name over them, so none says whose. The rest are said as
# anywhere else (tidbits.METRICS).
SAYS = {
    'company': lambda look, f: ('Out with', f'{f.more}, {f.value} times'),
    'keys': lambda look, f: ('Key' if f.value == 1 else 'Keys', both(f.more) if f.value < 4 else f'{f.value} theatres') if len(look.period) == 4 else (
        'New key' if f.value == 1 else 'New keys', both(f.more)),
    'regular': lambda look, f: ('Regular at', f'{f.more}, {f.value} visits, more than anyone'),
    'usual': lambda look, f: ('Usual theatre', f'{f.more}, {f.value} visits'),
    'theatres': lambda look, f: ('Theatres', f'{f.value}, more than anyone'),
    'bookends': None,
    'busiest': lambda look, f: ('Big month', _more(f.more, f.value)),
    'weeks': lambda look, f: ('In a row', f'{f.value} weeks at the movies'),
    'late': lambda look, f: ('Late shows', f'{f.value}, more than anyone'),
    'time_of_day': None,
    'highest': lambda look, f: ('Top rated', f'{both(f.more)}, {figure(f.value)} stars'),
    'changed': lambda look, f: ('Second look', f"{f.view.film.title}, from {figure(f.more.first)} to {figure(f.more.last)} star{'' if f.more.last <= 1 else 's'}"),
    'holds_up': None,
    'second_time': None,
    'apart': lambda look, f: ('Disagreed', f"{f.view.film.title}, {figure(f.more.stars)} to the club's {tidbits.average(f.more.club)}"),
    'next_to_club': lambda look, f: ('Stars', f'{tidbits.start(tidbits.a_star(f.value))} {f.more.way} than the club'),
    'next_to_all': lambda look, f: ('Stars', f'{tidbits.start(tidbits.a_star(f.value))} {f.more.way} than audiences'),
    'director': lambda look, f: ('Director', _more(both(f.more), f.value)),
    'actor': lambda look, f: ('Kept seeing', _more(both(f.more), f.value)),
    'genre': lambda look, f: ('Taste', f'More {tidbits.KINDS[f.more[0]]} than anyone, {f.more[1]}'),
    'decade': lambda look, f: ('Decade', _more(f'The {f.more}s', f.value)),
    'age': None,
    'oldest': None,
    'on_film': lambda look, f: ('On film', f'{f.value} films, {both(f.more)}'),
    'again': None,
    'double': lambda look, f: ('In one day', both(f.more)),
    'caught': lambda look, f: ('Only one at', f.view.film.title),
    'longest': None,
    'all_told': _about_hours,
    'all_year': _about_hours,
}
A_YEARS = {'busiest', 'bookends', 'second_time', 'next_to_club', 'next_to_all', 'all_year'}
A_MONTHS = {'all_told'}
THAN_ANYONE = {'regular', 'theatres', 'late'}            # nothing to say where nobody else was counted
OF_A_FEW = {'company', 'keys', 'weeks', 'again', 'changed', 'holds_up', 'caught'}      # what's worth saying next to the films themselves


def _lines(look, unnamed):
    """(the films themselves, when there are only a few: [{day, title, where, poster}], the best of what else there is to say: [[what, which]],
    whoever else that names: their user id, or None)"""
    whole_year, few = len(look.period) == 4, len(look.views) <= LISTED
    which = [k for k in SAYS if k not in (A_MONTHS if whole_year else A_YEARS) and (k in OF_A_FEW if few else k not in THAN_ANYONE or look.others)]
    films = [{'day': f'{v.at:%b %-d}', 'title': v.film.title, 'where': _where(v), 'poster': v.film.poster} for v in look.views
             if v.sure and v.film.same not in unnamed] if few else []
    names = {v.film.title for v in look.views if v.film.same in unnamed}
    room = (ON_THE_YEARS if whole_year and not few else ON_THE_MONTHS) - len(films)
    found = dict(pick(look, which, room, new=lambda f: not names & _titles(f)))
    return (films, [list((SAYS[key] or (lambda look, f: _said(key, look, f)))(look, found[key])) for key in SAYS if key in found],
            found['company'].subject[1] if 'company' in found else None)


def _titles(f):
    """The films a line names: none, if it's about something else (Found.subject)."""
    if f.subject is not None:
        return set()
    more = f.more if isinstance(f.more, list) else []        # (two in a day, the first and the last: each can be a list of its own)
    return {f.view.film.title, *(t for x in more for t in (x if isinstance(x, list) else [x]))}


def _where(v):
    """'AFI Silver', 'at home', or '' when nobody said."""
    theatre = v.row.theatre if v.out else None
    return places.map_name(theatre) if theatre else (getattr(v.row, 'theatre_name', None) or '') if v.out else 'at home' if v.row.place == 'home' else ''


def _not_to_name(look):
    """{Film.same} of the films they said not to share, however many times we've listed them."""
    from app import Movie, Watchlist
    if look.mine:
        return set()
    films = Movie.query.join(Watchlist, Watchlist.movie_id == Movie.id).filter(Watchlist.user_id == look.who, Watchlist.share_discord.is_(False)).all()
    called = {m.title.casefold() for m in films}             # (two listings, and nothing from TMDB to say they're one: a name too few is better)
    return {('tmdb', m.tmdb_id) if m.tmdb_id else m.id for m in films} | {v.film.same for v in look.views if v.film.title.casefold() in called}


def _posters(look, unnamed, most):
    """[url] in the order they saw them: the ones they thought the most of, then the ones they went out for, then the latest. (Not one they
    only planned to see.)"""
    rated, films = _stars(look), {}
    for v in look.views:
        if v.sure and v.film.poster and v.film.same not in unnamed:
            films[v.film.same] = v
    liked = lambda same: rated[same].stars if same in rated and rated[same].stars >= 4 else 0
    best = sorted(films, key=lambda same: (liked(same), films[same].out, films[same].at), reverse=True)[:most]
    return [v.film.poster for same, v in films.items() if same in best]


# ─── The card ─────────────────────────────────────────────────────────────────

def of(group, user, period, mine=False):
    """{period, title, year, so_far, name, user, films, where, since, lines: [[what, which]], listed: the films, if there are only a few (the first of
    the lines), says, posters, map: {city, size, theatres} (None: they were at none that's on it), years: the ones they have films in}. `films` is
    every viewing, as on their stubs. names: whoever else is on it (a user id). `mine`: it's them looking."""
    import theatre_map
    from app import _brief_user
    look = Look(tidbits.facts(group), period, user.id, mine, **({} if mine else _who_else(group)), aloud=not mine)
    views, whole_year, unnamed, city = look.views, len(period) == 4, _not_to_name(look), places.club_city(group)
    out = [v for v in views if v.out]
    shape, theatres = theatre_map.with_visits(city, club_stats.visits({user.id: [v.row for v in out]}), {}, (), {user.id}, on=False) if out else (None, [])
    on_it = [t for t in theatres if not t['off']]
    home, (listed, lines, company) = sum(not v.out and v.row.place == 'home' for v in views), _lines(look, unnamed)
    card = {'period': period, 'title': period if whole_year else look.start.strftime('%B'), 'year': look.start.year, 'so_far': not look.over,
            'name': user.name, 'user': _brief_user(user), 'films': len(views), 'where': _all_at(len(views), len(out), home),
            'since': views[0].at.strftime('%B') if whole_year and views and views[0].at.month > 1 else None,
            'lines': [[f['day'], ', '.join(x for x in (f['title'], f['where']) if x)] for f in listed] + lines, 'listed': listed, 'names': company,
            'posters': _posters(look, unnamed, UNDER_A_MAP if on_it else INSTEAD_OF_ONE),
            'map': {'city': city, 'size': shape['size'], 'theatres': on_it} if on_it else None,
            'years': sorted({v.at.year for v in look.may_say(look.about.views)} | {look.facts.now.year}, reverse=True)}
    return {**card, 'says': _says(card, look)}


def _who_else(group):
    """Who may be named on the club's, and by what: whoever the bot may name, once the channel has heard they were there. In a club with no Discord, whoever
    hasn't turned that off (Milestones, stats and the month's card), by what its members can see. (A Look's `named` and `heard`.)"""
    import club_news
    import recaps
    from app import discord_group, share_prefs
    if discord_group(group.id):
        return {'named': set(club_news.nameable(group)), 'heard': recaps.knows(group)}
    return {'named': {uid for uid, u in tidbits.facts(group).people.items() if share_prefs(u, under=True)['milestones'] != 'never'}, 'heard': lambda uid, show: {show.id: {'at': True}}}


def _all_at(films, out, home):
    """Where they were, in as many words: '7 at theatres', 'all at home', 'at a theatre', or '' if nobody said."""
    one = films == 1
    if out:
        return ('at a theatre' if one else 'all at theatres') if out == films else f"{out} at {'theatres' if out > 1 else 'a theatre'}"
    return ('at home' if one else 'all at home') if home == films else ''


def _says(card, look):
    """The card in a sentence: "Ana's December so far: 9 films, 7 of them at theatres." It has a name only for anybody else."""
    if not card['films']:
        return f"Nothing {look.when}{'' if look.over else ' yet'}."
    n, where = card['films'], card['where'].replace(' at ', ' of them at ', 1) if card['where'][:1].isdigit() else card['where']
    return (f"{'' if look.mine else look.their + ' '}{look.title}{' so far' if card['so_far'] else ''}: {n} film{'' if n == 1 else 's'}"
            + (f" since {card['since']}" if card['since'] else '') + (f', {where}' if where else '') + '.')


SAID = ('period', 'title', 'year', 'so_far', 'name', 'films', 'where', 'since', 'lines', 'says')


def words(card):
    """What of it can be read, for the site and the bot."""
    return {k: card[k] for k in SAID}


def _drawn(card):
    """Just what's drawn, so the picture's a new one only when that changes."""
    m = card['map']
    return {**{k: card[k] for k in ('title', 'films', 'where', 'since', 'lines', 'listed', 'posters')},
            'user': {k: card['user'][k] for k in ('name', 'avatar_color', 'avatar_url')},
            'map': m and {**m, 'theatres': [{**{k: t[k] for k in ('slug', 'label', 'x', 'y', 'off', 'visits', 'key')}, 'r': {'who': t['r']['who']}} for t in m['theatres']]}}


def picture(card):
    """The path of its picture (map_pictures.kept), or None: there's nothing on it."""
    import map_pictures
    return map_pictures.kept(map_pictures.person, _drawn(card)) if card['films'] else None


def as_it_stands(card):
    """What a posted one is known by: the month, what it said, and whoever else is named on it (sharing.take_down_stats looks for them)."""
    said = hashlib.sha256(json.dumps([card['films'], card['lines']]).encode()).hexdigest()[:12]
    return f"{card['period']}:{said}" + (f":{card['names']}:" if card['names'] else '')


def as_they_see(group, user, period):
    """(theirs, the club's, only_you: what nobody else sees of theirs, in a sentence, or None when the two are the same)"""
    theirs, clubs = of(group, user, period, mine=True), of(group, user, period)
    if _drawn(theirs) == _drawn(clubs):
        return theirs, clubs, None
    more, one = theirs['films'] - clubs['films'], theirs['films'] == 1
    if not clubs['films']:
        said = f"Your club doesn't know about {'it' if one else 'any of these'}."
    elif more:
        said = f"It counts {'a film' if more == 1 else f'{number(more)} films'} your club doesn't know you saw."
    else:
        said = 'What your club can see says a little less.'
    return theirs, clubs, f'Only for you. {said}'


def may_look(group, user, me):
    """Whether there's one of theirs for `me` to open: they're both in the club, and it's their own, or they show what their films add up to."""
    from app import member_ids
    return user.is_active and {user.id, me.id} <= member_ids(group.id) and (user.id == me.id or user.stats_shown is not False)
