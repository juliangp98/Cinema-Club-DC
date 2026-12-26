"""/films: what's on, finding a film, theatres, your plans, a film, and a showing (are you
going, who is, its thread). Screens on the menus' frame (menu.py).

What a screen is about goes in its address, so the names are one letter: `w` when (a window
below, a date, or `from.to`), `p` where (`t.` a theatre, `r.` a part of a city, `c.` another
city; nothing: the club's theatres), `k` which kind, `g` only what someone's going to, `q` words,
`f` a film, `s` a showing, `x` films already picked at random, `t` whether to tell the channel.
"""
import re
from datetime import datetime, time, timedelta

import discord
from discord import app_commands

import embeds
import film_embeds
from wording import plain
from .shared import (PUBLIC, SITE_URL, _cities, api, club, club_city, club_now, discord_identity, fetch_theatres, fetch_titles,
                     no_account, parse_day, tell, theatre_label, unread_date, where_args)
from . import alerts, menu, posting, schedule, threads      # used at call time, so the order they load in doesn't matter

WHEN = {'tonight': ('Tonight', 'tonight'), 'tomorrow': ('Tomorrow', 'tomorrow'), 'weekend': ('This weekend', 'this weekend'),
        'week': ('Next 7 days', 'in the next 7 days'), '2weeks': ('Next 2 weeks', 'in the next 2 weeks'),
        'month': ('Next 30 days', 'in the next 30 days')}             # as Find knows them: what a list says, and a sentence
DAYS = {'week': 7, '2weeks': 14, 'month': 30}
# What the button says, the title, and when there's nothing.
TICKETS = {'': ('all', '', embeds.NOTHING_ON), 'available': ('available', 'tickets available', 'Nothing with tickets available for that window.'),
           'soldout': ('sold out', 'sold out', 'Nothing is sold out for that window.')}
MOST = 25                          # what a Discord list holds
LONGEST_SLUG = 24                  # a theatre's, with room for a longer one than we have
UNKNOWN_THEATRE = "I don't know that theatre. Pick one from the list."


# ─── When ─────────────────────────────────────────────────────────────────────

def window(w):
    """(from, to, in a sentence) of a `w`."""
    now, days = club_now(), DAYS.get(w)
    today = now.date()
    if days:
        end = now + timedelta(days=days)
    elif w == 'tonight':                                             # midnight shows too
        end = datetime.combine((now - timedelta(hours=5)).date() + timedelta(days=1), time(5))
    elif w == 'tomorrow':
        now = datetime.combine(today + timedelta(days=1), time.min)
        end = datetime.combine(now.date(), time.max)
    elif w == 'weekend':                                             # from Friday at 5, or what's left of it
        if not (now.weekday() > 4 or now.weekday() == 4 and now.hour >= 17):
            now = datetime.combine(today + timedelta(days=4 - now.weekday()), time(17))
        end = datetime.combine(now.date() + timedelta(days=6 - now.weekday()), time.max)
    else:
        first, _, last = w.partition('.')
        first = parse_day(first)
        last = max(first, parse_day(last) or first) if first else None
        if not first:
            raise menu.Sorry(unread_date(w))
        said = [d.strftime('%a %-m/%-d') for d in (first, last)]
        return (datetime.combine(first, time.min).isoformat(), datetime.combine(last, time.max).isoformat(timespec='seconds'),
                said[0] if first == last else ' to '.join(said))
    return now.isoformat(timespec='seconds'), end.isoformat(timespec='seconds'), WHEN[w][1]


def day_label(iso):
    """A day by its date: the list it goes in has Tonight and Tomorrow already."""
    return datetime.fromisoformat(iso).strftime('%a, %b %-d')


def pick_when(same, w, dates=()):
    """The list of windows, then days: the ones given, and whatever was typed."""
    days = [(day_label(d), d) for d in dates]
    if w not in WHEN and w not in dates:
        days.insert(0, (window(w)[2], w))
    return menu.pick('When', [(label, key) for key, (label, _) in WHEN.items()] + days[:MOST - len(WHEN)], same(w=menu.PICK), chosen=w)


TWO_DAYS = re.compile(r'\s+(?:to|through|until|-|–)\s+|(?<=\d)[-–](?=\d+/)|(?<=-\d\d)\.(?=\d{4}-)')      # what goes between them


def read_when(words):
    """The `w` for what someone typed or picked: a window, a day, or two days ("12/25 to 12/28"). None: can't tell."""
    said = ' '.join((words or '').lower().split())
    for key, (label, sentence) in WHEN.items():
        if said in (key, label.lower(), sentence):
            return key
    days = TWO_DAYS.split(said, maxsplit=1)
    first = parse_day(days[0])
    last = parse_day(days[-1], after=first) if first else None
    if not last:
        return None
    return f'{first}.{last}' if last > first else str(first)


# ─── Where ────────────────────────────────────────────────────────────────────

class Place:
    """A `p`: `args`, whose listings to ask for (the club's, or a city's public ones), and the rest in the forms the backend takes."""
    def __init__(self, args, city, name='', theatre=None, where=None):
        self.args, self.city, self.name, self.theatre, self.where = args, city, name, theatre, where
        self.there = f' at {name}' if theatre else f' in {name}' if name else ''                # in a sentence


async def place(p):
    kind, _, key = (p or '').partition('.')
    if kind == 't':
        t = next((t for t in (await fetch_theatres())['theatres'] if t['slug'] == key), None)
        if not t:
            raise menu.Sorry(UNKNOWN_THEATRE)
        args = where_args() if t.get('yours') else {'city': t['city']}
        return Place(args, t['city'], t.get('short_name') or t['name'], theatre=key, where=f'theatre:{key}')
    if kind == 'r':
        a = next((a for a in (await fetch_theatres())['areas'] if a['key'] == key), None)
        if a:
            return Place(where_args(a['city']), a['city'], a['label'], where=f'region:{key}')
    if kind == 'c' and key in _cities['names']:
        return Place(where_args(key), key, _cities['names'][key])
    return Place(where_args(), club_city())


async def pick_where(same, p, at, areas=False, only=None):
    """The list of places: all the club's, the parts of the city (`areas`), its theatres (`only`: these slugs), the other cities."""
    got, now = await fetch_theatres(), at.city
    here = [t for t in got['theatres'] if (t['slug'] in only if only is not None else t.get('yours') if now == club_city() else t['city'] == now)]
    first = [('All our theatres' if club() else f"Anywhere in {_cities['names'].get(club_city(), 'the city')}", '')]
    if areas:
        first += [(f"Anywhere in {a['label']}", f"r.{a['key']}") for a in got['areas'] if a['city'] == now]
    cities = [(f'Another city: {name}', f'c.{slug}') for slug, name in _cities['names'].items() if slug != club_city()] if got.get('multi') else []
    theatres = [(t['name'], f"t.{t['slug']}") for t in here]
    if at.theatre and p not in [v for _, v in theatres]:
        theatres.insert(0, (at.name, p))
    room = MOST - len(first) - len(cities)
    return menu.pick('Where', first + theatres[:room] + cities, same(p=menu.PICK), chosen=p)


async def read_theatre(words):
    """The slug for a theatre picked or typed (part of its name does), or None."""
    said, all_ = words.strip().lower(), (await fetch_theatres())['theatres']
    return next((t['slug'] for t in all_ if said == t['slug']), None) or \
        next((t['slug'] for t in all_ if said and any(said in (n or '').lower() for n in (t['name'], t.get('short_name'), t['slug']))), None)


# ─── Films in a list ──────────────────────────────────────────────────────────

def pick_film(films, p=None):
    """Pick one of these ({id, title, about}): its screen. Nothing to pick from: no list."""
    seen, options = set(), []
    for f in films:
        if f['id'] not in seen and len(options) < MOST:
            seen.add(f['id'])
            options.append((f['title'], f['id'], f.get('about')))
    return menu.pick('Pick a film', options, menu.to('film', f=menu.PICK, p=p)) if options else None


def found_films(cards):
    """Find's films, for pick_film."""
    return [{'id': c['movie']['id'], 'title': embeds.film_title(c['movie']),
             'about': f"{film_embeds.day_and_time(c['next']['start_time'])}, {c['next']['theatre']}"} for c in cards]


def rows_of(*rows):
    """A screen's rows, without the lists that came out empty."""
    return [[b for b in r if b] if isinstance(r, list) else r for r in rows if r]


# ─── The start ────────────────────────────────────────────────────────────────

@menu.screen('films', anywhere=True)
async def films_start(m):
    connected = club() is not None
    return menu.Card(film_embeds.films_embed(connected), rows_of([
        menu.button("What's on", menu.to('on'), 'main'), menu.button('Find', menu.to('find')), menu.button('Theatres', menu.to('theatres')),
        connected and menu.button('My plans', menu.to('plans'))]), site=('Calendar', f'{SITE_URL}/calendar'))


# ─── What's on ────────────────────────────────────────────────────────────────

async def _on(w, p, k, g, asker):
    """(the card, the films on it, its page on the site). `asker`, here and below: who's asking, or PUBLIC."""
    start, end, when = window(w)
    at = await place(p)
    where, asked = f' · {at.name}' if at.name else '', {**asker, **at.args, 'theatre': at.theatre, 'start': start, 'end': end}
    if k == 'soon':
        soon = await api.get('/api/internal/announced', **{**asked, 'start': start[:10], 'end': (start if w == 'tonight' else end)[:10]})
        films = [{'id': a['movie']['id'], 'title': embeds.film_title(a['movie']), 'about': f"{embeds.short_day(a['date'])}, {a['theatre'].get('short_name') or a['theatre']['name']}"}
                 for a in soon]
        return embeds.announced_embed(soon, f'Coming soon: {when}{where}'), films, f'{SITE_URL}/calendar?tickets=soon'
    tickets = TICKETS[k if k in TICKETS else '']
    where += f' · {tickets[1]}' if tickets[1] else ''
    asked.update(tickets=k if tickets[1] else None)
    if g:
        shows = await api.get('/api/internal/showtimes', **asked, planned='1', limit=300)
        films = [{'id': s['movie']['id'], 'title': s['movie']['title'], 'about': film_embeds.day_and_time(s['start_time'])} for s in shows]
        embed = embeds.showtimes_embed(shows, f"Who's going {when}{where}", empty_text='Nobody yet.')
    else:
        week = await api.get('/api/internal/showtimes/by-day', **asked)
        films = [{'id': r['movie_id'], 'title': r['title'], 'about': f"{film_embeds.day_and_time(min(x['at'] for y in r['places'] for x in y['times']))}, {r['places'][0]['name']}"}
                 for d in week['days'] for r in d['rows']]
        embed = embeds.schedule_embed(week, f"What's on {when}{where}", theatre=at.theatre, empty_text=tickets[2])
    return embed, films, f"{SITE_URL}/calendar{f'?theatres={at.theatre}' if at.theatre else ''}"


@menu.screen('on', parent='films', kind='lists', anywhere=True)
async def on(m, w='week', p='', k='', g=''):
    """What's playing, day by day; or only what someone's going to; or what's announced and not on sale."""
    at, soon, steps = await place(p), k == 'soon', list(TICKETS)
    ours, more = at.args.get('group_id') is not None, steps[(steps.index(k) + 1) % len(steps)] if k in steps else ''
    embed, films, page = await _on(w, p, k, g if ours else '', m.who)
    return menu.Card(embed, rows_of(
        pick_when(m.same, w), await pick_where(m.same, p, at), pick_film(films, p),
        [not soon and ours and menu.button(f"Someone's going: {'on' if g else 'off'}", m.same(g='' if g else '1')),
         not soon and menu.button(f"Tickets: {TICKETS[k if k in TICKETS else ''][0]}", m.same(k=more)),
         menu.button("What's playing" if soon else 'Coming soon', m.same(k='' if soon else 'soon', g='')),
         menu.button('Pick dates', menu.to('on-dates', p=p, k=k, g=g))]), site=('Calendar', page))


@on.public
async def on_card(_, w='week', p='', k='', g=''):
    embed, films, page = await _on(w, p, k, g, PUBLIC)
    return menu.Card(embed, rows_of(pick_film(films, p)), site=('Calendar', page))


async def _date_fields(m):
    return [menu.Field('first', 'Day', 'Like Friday, 12/25 or Dec 25', max=30),
            menu.Field('last', 'Last day', 'Only for more than one day', required=False, max=30)]


def _dates(first, last):
    w = read_when(f'{first} to {last}' if last else first)
    if not w:
        raise menu.Sorry(unread_date(first, last or None))
    return w


@menu.form('on-dates', 'Pick dates', _date_fields, anywhere=True)
async def on_dates(m, first, last, p='', k='', g=''):
    return menu.to('on', w=_dates(first, last), p=p, k=k, g=g)


# ─── Find ─────────────────────────────────────────────────────────────────────

KINDS = {'s': 'shelf', 'm': 'mood', 'g': 'genre'}
FOR_YOU, MINE = 'shelf:for-you', 'club:mine'                         # Find's kinds with a button of their own


@menu.screen('find', parent='films', anywhere=True)
async def find(m):
    """Your picks, one at random, or a kind of film."""
    kinds, mine = (await schedule.fetch_find_options())['types'], club() is not None
    lists = {code: [t for t in kinds if t['value'].startswith(f'{kind}:') and t['value'] != FOR_YOU] for code, kind in KINDS.items()}
    says = {'s': 'A kind of film', 'm': 'A mood', 'g': 'A genre'}
    return menu.Card(film_embeds.find_embed(), rows_of(
        [mine and menu.button('For you', menu.to('foryou'), 'main'), mine and menu.button('My watchlist', menu.to('found', k='mine', w='month')),
         menu.button('Surprise me', menu.to('spin')), menu.button('Search', menu.to('look')), menu.button('By name', menu.to('name'))],
        *[menu.pick(says[code], [(t['label'], f"{code}.{t['value'].partition(':')[2]}", t['hint']) for t in found[:MOST]], menu.to('found', k=menu.PICK))
          for code, found in lists.items() if found]), site=('Browse', f'{SITE_URL}/browse'))


async def _found(w, p, k, q, asker):
    """What Find finds, with "you're going" for whoever's asking."""
    at, (code, _, key) = await place(p), k.partition('.')
    kind = MINE if k == 'mine' else f'{KINDS[code]}:{key}' if code in KINDS else None
    return await api.get('/api/internal/discover/find', **{**asker, **at.args}, type=kind, when=w, where=at.where, q=q or None, limit=8), at


@menu.screen('found', parent='find', kind='lists', anywhere=True)
async def found(m, w='week', p='', k='', q=''):
    """A short list of one kind of film."""
    result, at = await _found(w, p, k, q, m.who)
    return menu.Card(embeds.find_embed(result), rows_of(
        pick_film(found_films(result['films']), p), pick_when(m.same, w), await pick_where(m.same, p, at, areas=True),
        [bool(result.get('params')) and club() is not None and menu.button('Alert me', menu.to('alert', w=w, p=p, k=k, q=q)),
         menu.button('Search in these' if k else 'Search', menu.to('look', w=w, p=p, k=k, q=q))]),
        site=(f"See all {result['total']}" if result['total'] > len(result['films']) else 'On the site', f"{SITE_URL}{result['browse_path']}"),
        post=k != 'mine')


@found.public
async def found_card(_, w='week', p='', k='', q=''):
    if k == 'mine':
        raise menu.Sorry('Your watchlist is only for you.')
    result, _at = await _found(w, p, k, q, PUBLIC)
    return menu.Card(embeds.find_embed(result), rows_of(pick_film(found_films(result['films']), p)), site=('On the site', f"{SITE_URL}{result['browse_path']}"))


@menu.form('look', 'Search', [menu.Field('q', 'Words', 'From the title, the director or the cast', max=60)], anywhere=True)
async def look(m, q, w='', p='', k=''):
    room = menu.fit('found', 'q', q=q, w='weekend', p=f"t.{'x' * LONGEST_SLUG}", k=k)        # with the longest place they can pick next
    return menu.to('found', q=menu.read(room)[1]['q'], w=w, p=p, k=k)


@menu.form('name', 'Find a film by name', [menu.Field('q', 'Title', 'Any film, playing or not', max=60)], anywhere=True)
async def by_name(m, q):
    return menu.fit('named', 'q', q=q)


@menu.screen('named', parent='find', anywhere=True)
async def named(m, q=''):
    """Films with that name, playing or not."""
    films = await api.get('/api/internal/films/find', q=q)
    if len(films) == 1:
        return menu.to('film', f=films[0]['value'])
    return menu.Card(film_embeds.named_embed(q, films), rows_of(
        films and menu.pick('Pick a film', [(f['name'], f['value']) for f in films[:MOST]], menu.to('film', f=menu.PICK)),
        [menu.button('Another name', menu.to('name', q=q))]))


async def save_search(interaction, params):
    """Save a search, to hear when a theatre books a film that fits. (what to say, what to ask after)"""
    r = await api.post('/api/internal/searches', {**discord_identity(interaction), 'params': params})
    fits = r['fitting_now']
    now = f" ({embeds.plural(fits, 'film fits', 'films fit')} already; those won't alert)" if fits else ''
    how = "I'll DM you" if r.get('dm') else "it'll show in the bell on the site (`/profile`, Alerts, turns on DMs)"

    async def after():
        if r.get('alert_prompt'):
            await alerts.ask(interaction, alerts.ASK_SEARCH, 'dm')
    return (f"Saved **{r['search']['label']}**{now}. When a theatre books a film that fits, {how}. "
            'Stop it any time in `/profile`, under Alerts.'), after


@menu.action('alert')
async def alert(m, w='', p='', k='', q=''):
    result, _ = await _found(w, p, k, q, m.who)
    said, after = await save_search(m.interaction, result['params'])
    m.say(said)
    m.later(after)


# ─── For you, and one at random ───────────────────────────────────────────────

@menu.screen('foryou', parent='find')
async def foryou(m, w='2weeks', p=''):
    """Your own picks, and why. Only for you."""
    at = await place(p)
    result = await api.get('/api/internal/foryou', **{**m.who, 'when': w, 'where': at.where, 'limit': 6})
    return menu.Card(embeds.foryou_embed(result), rows_of(
        pick_film(found_films(result['films']), p), pick_when(m.same, w), await pick_where(m.same, p, at, areas=True),
        [not result['films'] and not result.get('taste_set') and menu.button('Taste', menu.to('taste'), 'main')]),
        site=('See them all', f"{SITE_URL}{result['browse_path']}"))


async def _spun(w, p, asker, **asked):
    at = await place(p)
    return await api.get('/api/internal/discover/surprise', **{**asker, **at.args, **asked}, when=w, where=at.where), at


@menu.screen('spin', parent='find', kind='lists', anywhere=True)
async def spin(m, w='tonight', p='', f='', x=''):
    """One film at random: rare, the club's favorites and your taste weigh in. `x`: the ones you've had."""
    def over(**changes):                                             # another time or place starts over
        return menu.to('spin', **{'w': w, 'p': p, **changes})
    if not f:
        try:
            pick, _ = await _spun(w, p, m.who, exclude=x.replace('.', ','))
        except Exception as e:
            if getattr(e, 'status', None) != 404:
                raise
            if not x:
                return menu.Card(discord.Embed(description=f"Nothing's playing {WHEN[w][1]} that fits. Try another time or place.", colour=embeds.AMBER),
                                 rows_of(pick_when(over, w), await pick_where(over, p, await place(p), areas=True)), post=False)
            m.say("That's everything playing. No more spins left.")
            return menu.to('spin', w=w, p=p, f=x.rpartition('.')[2], x=x)
        return spin_at(w, p, x, pick['movie']['id'])
    pick, at = await _spun(w, p, m.who, movie_id=f)
    return menu.Card(embeds.surprise_embed(pick, w), rows_of(
        [menu.button('Spin again', menu.to('spin', w=w, p=p, x=x), 'main'), club() is not None and menu.button('This showing', menu.to('show', s=pick['next']['showtime_id'])),
         menu.button('Showtimes', menu.to('film', f=f)), club() is not None and menu.button('+ Watchlist', menu.to('want', f=f))],
        pick_when(over, w), await pick_where(over, p, at, areas=True)), site=('Film page', f'{SITE_URL}/films/{f}'))


def spin_at(w, p, x, film=None):
    """The address of a pick (or, without one, of the next), forgetting the oldest ones had when they no longer fit."""
    seen = [*filter(None, x.split('.')), *([str(film)] if film else [])]
    while True:
        try:
            return menu.to('spin', w=w, p=p, f=film, x='.'.join(seen))
        except ValueError:
            seen.pop(0)


@spin.public
async def spin_card(_, w='tonight', p='', f='', x=''):
    pick, _at = await _spun(w, p, PUBLIC, movie_id=f)
    return menu.Card(embeds.surprise_embed(pick, w), rows_of([
        menu.button('Spin again', menu.to('spin', w=w, p=p), 'main'), club() is not None and menu.button("I'm in", menu.to('go', s=pick['next']['showtime_id'], a='g')),
        menu.button('Showtimes', menu.to('film', f=f))]), site=('Film page', f'{SITE_URL}/films/{f}'))


# ─── Theatres ─────────────────────────────────────────────────────────────────

@menu.screen('theatres', parent='films', anywhere=True)
async def theatres(m, p=''):
    """The club's theatres, or another city's."""
    got, at = await fetch_theatres(), await place(p)
    here = [t for t in got['theatres'] if (t.get('yours') if at.city == club_city() else t['city'] == at.city)]
    cities = [(name, '' if slug == club_city() else f'c.{slug}') for slug, name in _cities['names'].items()] if got.get('multi') else []
    return menu.Card(film_embeds.theatres_embed(here, at.name or (None if club() else _cities['names'].get(at.city))), rows_of(
        here and menu.pick('Pick a theatre', [(t['name'], t['slug']) for t in here[:MOST]], menu.to('theatre', p=menu.PICK)),
        cities and menu.pick('City', cities, m.same(p=menu.PICK), chosen=p)), site=('Theatres', f'{SITE_URL}/theatres'))


async def _theatre(p, asker):
    try:
        t = await api.get('/api/internal/theatre', **{**asker, **where_args()}, slug=p)
    except Exception as e:
        raise menu.Sorry(UNKNOWN_THEATRE) if getattr(e, 'status', None) == 404 else e
    links = [menu.link('Map', embeds.map_url(t))]
    return t, links, pick_film(found_films(t['week']), f't.{p}'), ('Theatre page', f"{SITE_URL}/theatres/{t['slug']}")


@menu.screen('theatre', parent='theatres', kind='lists', anywhere=True)
async def theatre(m, p=''):
    """Where it is, what's on there this week, your picks there, and what members say about it."""
    t, links, films, page = await _theatre(p, m.who)
    return menu.Card(embeds.theatre_embed(t), rows_of(films, [menu.button("What's on here", menu.to('on', p=f't.{p}')), *links]), site=page)


@theatre.public
async def theatre_card(_, p=''):
    t, links, films, page = await _theatre(p, PUBLIC)
    return menu.Card(embeds.theatre_embed(t), rows_of(films, links), site=page)


# ─── A film ───────────────────────────────────────────────────────────────────

async def _named_film(f, asker):
    """The film for a `f`: a number, a suggestion's code (`movie:1`, `tmdb:2`), or words: the one playing
    with that title, or that has them in it, else any film there is."""
    code = f if ':' in f and f.partition(':')[2].isdigit() else f'movie:{f}' if f.isdigit() else None
    if not code:
        start, end, _ = window('month')
        shows = await api.get('/api/internal/showtimes', **{**asker, **where_args()}, start=start, end=end, q=f, limit=300)
        film = next((s['movie'] for s in shows if s['movie']['title'].lower() == f.strip().lower()), shows[0]['movie'] if shows else None)
        if film:
            return film
    try:
        return await api.post('/api/internal/films/card', {'title': code or f, 'discord_user_id': asker.get('discord_user_id')})
    except Exception as e:
        if getattr(e, 'status', None) != 404:
            raise
        raise menu.Sorry("I don't know that film. Pick one from the list." if code else
                         f"I don't know a film called **{plain(f[:100])}**.")


async def _ranked(film, asker):
    """Its place among the films the club has rated. None: no club, or whoever's asking isn't in it (or it can't be had: the card does without)."""
    try:
        return await api.get('/api/internal/film-ranks', **{'group_id': club(), **asker}, film=film['id']) if club() is not None and film.get('id') else None
    except Exception as e:
        if getattr(e, 'status', None) not in (403, 404):
            print(f"film-ranks: {e!r}")
        return None


async def _film(f, w, p, asker):
    film, at, (start, end, when) = await _named_film(f, asker), await place(p), window(w)
    shows = await api.get('/api/internal/showtimes', **{**asker, **at.args}, movie_id=film['id'], theatre=at.theatre, start=start, end=end, limit=300)
    embed = embeds.movie_embed(shows, film, await _ranked(film, asker))
    if not shows:
        embed.set_footer(text=f'Not playing{at.there} {when}')
    return film, at, shows, embed, ('Film page', f"{SITE_URL}/films/{film['id']}")


@menu.screen('film', parent='films', kind='films', anywhere=True)
async def film(m, f='', w='month', p=''):
    """About a film, and when it's playing."""
    if not f:
        return menu.to('films')
    if not f.isdigit():
        return m.same(f=(await _named_film(f, m.who))['id'])
    film_, at, shows, embed, page = await _film(f, w, p, m.who)
    has = await api.get('/api/internal/showtime-facets', **at.args, q=f'movie:{f}')
    said = [(f"{film_embeds.day_and_time(s['start_time'])}, {s['theatre'].get('short_name') or s['theatre']['name']}", s['id'],
             ', '.join(x for x in (s.get('format_label'), 'sold out' if s.get('is_sold_out') else None, _counted(s)) if x)) for s in shows[:MOST]]
    connected = club() is not None
    return menu.Card(embed, rows_of(
        connected and bool(said) and menu.pick('Pick a showing', said, menu.to('show', s=menu.PICK)),
        pick_when(m.same, w, has['dates']), await pick_where(m.same, p, at, only=[t['slug'] for t in has['theatres']]),
        [connected and menu.button('Take it off my watchlist' if film_.get('watching') else '+ Watchlist', menu.to('want', f=f, off='1' if film_.get('watching') else '')),
         menu.button('Pick dates', menu.to('film-dates', f=f, p=p))]), site=page)


def _counted(s):
    n = len(s.get('attendees') or []) + (s.get('attendees_more') or 0)
    return f'{n} going' if n else None


@film.public
async def film_card(_, f='', w='month', p=''):
    film_, _at, _shows, embed, page = await _film(f, w, p, PUBLIC)
    return menu.Card(embed, [[menu.button('Showtimes', menu.to('film', f=film_['id'], w=w if w != 'month' else None, p=p), 'main'),
                              *([menu.button('+ Watchlist', menu.to('want', f=film_['id']))] if club() is not None else [])]], site=page)


@menu.form('film-dates', 'Pick dates', _date_fields, anywhere=True)
async def film_dates(m, first, last, f='', p=''):
    return menu.to('film', f=f, w=_dates(first, last), p=p)


@menu.action('want', anywhere=True)
async def want(m, f='', off=''):
    """+ Watchlist, or take it off."""
    r = await api.post('/api/internal/watch', {**m.who, 'title': f'movie:{f}', 'action': 'remove' if off else 'add'})
    m.say(schedule.watchlist_words(r, 'remove' if off else 'add'))
    if r['watching']:
        m.later(lambda: alerts.ask_after_watch(m.interaction, r))
    return None if m.here else menu.to('film', f=f)


# ─── A showing ────────────────────────────────────────────────────────────────

ANSWERS = {'g': 'going', 'm': 'maybe', 'n': 'not_going'}
GONE = "That showing isn't on the calendar anymore."


async def _of(call):
    """What the backend says about a showing, or that it's gone."""
    try:
        return await call
    except Exception as e:
        raise menu.Sorry(GONE) if getattr(e, 'status', None) == 404 and not no_account(e) else e


async def _showing(m, s):
    return await _of(api.get('/api/internal/plans/showing', **m.who, showtime_id=s))


def _telling(m, me, t=''):
    """Whether Going will say so in the channel: what they picked (`t`), their own Always or Never, or the
    club's choice. None where there's no channel to tell (a DM, or a server the bot can't tell who's in)."""
    if m.dm or not me['can_share']:
        return None
    return t == '1' if t else m.starts('rsvp', me['share']) == 'channel'


@menu.screen('show', parent='plans')
async def show(m, s='', t=''):
    """A showing: whether you're going, who is, its thread. Going is only yours to see, with a button to post it;
    where they or the club chose the channel, it says so before you press."""
    d = await _showing(m, s)
    me, tell_, there = d['me'], _telling(m, d['me'], t), 'this thread' if posting.in_thread(m.interaction) else 'the channel'
    usually = _telling(m, d['me'])
    open_ = not d['started'] and not d['cancelled']
    going = [menu.button(label, menu.to('go', s=s, a=a, t=None if tell_ is None else '1' if tell_ else '0'),
                         'yes' if me['status'] == ANSWERS[a] else None) for a, label in (('g', 'Going'), ('m', 'Maybe'), ('n', "Can't go"))]
    if me['said']:
        said = [me['said'].get('jump_url') and menu.link('See it', me['said']['jump_url']), menu.button('Take it down', menu.to('unsay', s=s))]
    elif tell_ is None:
        said = []
    elif me['status'] in ('going', 'maybe'):
        said = [menu.button(posting.label(m.interaction), menu.to('go', s=s, a=me['status'][0], t='1'))]
    else:                                                            # only where going would post it: a way not to, this time
        said = [usually and menu.button(f"Tell {there}: {'yes' if tell_ else 'no'}", menu.to('show', s=s, t='0' if tell_ else '1'), members=True)]
    asked = (d['invite'] or {}).get('jump_url')
    return menu.Card(film_embeds.showing_embed(d, me), rows_of(
        going if open_ else [], said if open_ else [],
        [menu.button('Discuss', menu.to('talk', s=s)),
         open_ and (menu.link("Who's in?", asked) if asked else tell_ is not None and menu.button("Ask who's in", menu.to('ask', s=s))),
         d['thread_url'] and menu.link('Its thread', d['thread_url']), menu.button('About the film', menu.to('film', f=d['movie_id'])),
         open_ and menu.link('Add to calendar', f'{SITE_URL}/api/showtimes/{s}/ical')]), site=('On the site', f"{SITE_URL}{d['site_path']}"))


@menu.action('go', members=True)
async def go(m, s='', a='g', t=''):
    """Say you're going (or might, or can't), here and on the site. Telling the channel is a line there, one per
    person per showing: it changes when they do, and goes when they can't."""
    say = not m.dm and (t == '1' if t or a == 'n' else _telling(m, (await _showing(m, s))['me']))
    r = await _of(api.post('/api/internal/rsvp', {**m.who, 'showtime_id': int(s), 'status': ANSWERS[a], 'say': bool(say),
                                                    'channel_id': str(m.interaction.channel_id)}))
    if wrong := await threads.do_now(m.interaction, r['posts']):
        m.say(wrong)
    m.later(lambda: alerts.ask_after_going(m.interaction, r))
    return menu.to('show', s=s)


@menu.action('unsay')
async def unsay(m, s=''):
    """Take the line down. They're still going."""
    r = await api.post('/api/internal/rsvp/unsay', {**m.who, 'showtime_id': int(s)})
    m.say(await threads.do_now(m.interaction, r['posts']) or 'Taken down.')
    return menu.to('show', s=s)


@menu.form('ask', "Ask who's in", [menu.Field('note', 'Anything to add?', 'Like “dinner before?”', required=False, max=200)], members=True)
async def ask(m, note, s=''):
    r = await _of(api.post('/api/internal/whos-in', {**m.who, 'showtime_id': int(s), 'note': note, 'channel_id': str(m.interaction.channel_id)}))
    if r['new']:
        m.say(await threads.do_now(m.interaction, r['posts']) or 'Asked.')
    else:
        m.say('Somebody already asked' + (f": {r['post']['jump_url']}" if r['post'].get('jump_url') else ". It's on its way."))
    return menu.to('show', s=s)


@menu.form('talk', 'Discuss this showing', [menu.Field('comment', 'Your comment', 'Leave it empty to just open the thread', required=False, long=True, max=2000)], members=True)
async def talk(m, comment, s=''):
    m.say(await threads.discussed(m.interaction, int(s), comment))
    return menu.to('show', s=s)


@menu.screen('plans', parent='films')
async def plans(m):
    """What you're going to, or might. Only for you."""
    mine = await api.get('/api/internal/plans', **m.who)
    return menu.Card(film_embeds.plans_embed(mine), rows_of(
        mine and menu.pick('Pick one', [(p['title'], p['showtime_id'], f"{film_embeds.day_and_time(p['start_time'])}, {p['theatre']}") for p in mine[:MOST]],
                           menu.to('show', s=menu.PICK)),
        [] if mine else [menu.button("What's on", menu.to('on'), 'main')]), site=('My page', f'{SITE_URL}/me'))


# ─── /films ───────────────────────────────────────────────────────────────────

@menu.command('films', "What's on, any film, theatres, and what you're going to")
@app_commands.describe(film='Any film, playing or not', theatre='What\'s on at one theatre',
                       when='Tonight, this weekend, a day like Friday or 12/25, or 12/25 to 12/28')
async def films(interaction: discord.Interaction, film: str = None, theatre: str = None, when: str = None, show: menu.SHOW = None):
    w = read_when(when) if when else None
    if when and not w:
        await tell(interaction, unread_date(when))
        return
    slug = None
    if theatre:
        try:
            slug = await read_theatre(theatre)
        except Exception as e:
            print(f'/films: theatres: {e!r}')
            slug = theatre                                           # the screen says what's wrong
        if not slug:
            await tell(interaction, UNKNOWN_THEATRE)
            return
    p = f't.{slug}' if slug else None
    if film:
        name, args = 'film', menu.read(menu.fit('film', 'f', f=film.strip(), w=w, p=p))[1]
    elif w:
        name, args = 'on', {'w': w, 'p': p}
    else:
        name, args = ('theatre', {'p': slug}) if slug else ('films', {})
    await menu.open(interaction, name, show, **args)


@films.autocomplete('film')
async def films_film(interaction: discord.Interaction, current: str):
    try:
        if len((current or '').strip()) >= 2:                        # any film: ours first (playing, then the rest), then TMDB's
            return [app_commands.Choice(name=f['name'][:100], value=f['value'][:100])
                    for f in (await api.get('/api/internal/films/find', q=current))[:MOST]]
        titles = await fetch_titles(30)
    except Exception:
        return []
    return [app_commands.Choice(name=t[:100], value=t[:100]) for t in titles if (current or '').lower() in t.lower()][:MOST]


async def _has(interaction, **asked):
    """What a film has (dates and theatres), once one's been given."""
    film_ = getattr(interaction.namespace, 'film', None)
    return await api.get('/api/internal/showtime-facets', **where_args(), q=film_, **asked) if film_ else None


@films.autocomplete('theatre')
async def films_theatre(interaction: discord.Interaction, current: str):
    try:
        got, has = await fetch_theatres(), await _has(interaction)
    except Exception:
        return []
    said, there = (current or '').lower(), [t['slug'] for t in has['theatres']] if has else None
    return [app_commands.Choice(name=theatre_label(t, got.get('multi'))[:100], value=t['slug']) for t in got['theatres']
            if (there is None or t['slug'] in there or not there) and any(said in (n or '').lower() for n in (t['name'], t.get('short_name'), t['slug']))][:MOST]


@films.autocomplete('when')
async def films_when(interaction: discord.Interaction, current: str):
    slug, days = getattr(interaction.namespace, 'theatre', None), [str(club_now().date() + timedelta(days=n)) for n in range(30)]
    try:
        has = await _has(interaction, theatre=slug or None)
        days = has['dates'] if has and has['dates'] else days
    except Exception:
        pass
    said = (current or '').strip().lower()
    choices = [(label, key, key) for key, (label, _) in WHEN.items()] + [(day_label(d), d, datetime.fromisoformat(d).strftime('%-m/%-d')) for d in days]
    hits = [(label, value) for label, value, short in choices if any(said in x.lower() for x in (label, value, short))]
    if not hits and read_when(said):
        hits = [(window(read_when(said))[2], read_when(said))]       # typed out: a range, or "dec 25"
    return [app_commands.Choice(name=label[:100], value=value) for label, value in hits[:MOST]]
