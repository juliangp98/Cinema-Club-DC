"""What's playing: /link, /showtimes, /movie, /rsvp, /find (a kind of film, your picks,
or one at random) and /theatre; and the watchlist button on every film's card.
"""

import re
import time
from datetime import datetime, timedelta
import discord
from discord import app_commands
from api import ApiError
import embeds
from .shared import (GONE_MSG, SITE_NAME, SITE_URL, api, api_error_text, city_choices, client, club, club_city, club_now, club_of, discord_identity,
                     dynamic_date_ac, dynamic_end_ac, dynamic_theatre_ac, fetch_range, fetch_theatres, fetch_titles, where_args,
                     register, reply_failure, resolve_window, rsvp_date_autocomplete,
                     rsvp_end_autocomplete, rsvp_showtime_autocomplete, rsvp_theatre_autocomplete, take_back, tell,
                     theatre_choices, theatre_name, unread_date)
from . import alerts, threads      # used at call time, so the order they load in doesn't matter


# ─── Slash commands ───────────────────────────────────────────────────────────

@client.tree.command(name='link', description='Optional: connect your Discord to an existing site account')
@app_commands.describe(code='The 6-character code from your profile menu on the site')
async def link(interaction: discord.Interaction, code: str):
    await interaction.response.defer(ephemeral=True)
    try:
        result = await api.post('/api/internal/link/verify', {
            'code': code, 'discord_user_id': str(interaction.user.id),
            'discord_username': interaction.user.name,
        })
        await interaction.followup.send(
            f"🔗 Linked! You're **{result['user']['name']}** on {SITE_NAME}. Anything you did "
            "here (RSVPs, watchlist, profile) is now part of that account.", ephemeral=True)
    except ApiError as e:
        msg = 'That code is invalid.' if e.status == 404 else \
              'That code expired. Grab a fresh one from your profile menu on the site.' if e.status == 410 else \
              api_error_text(e)
        await interaction.followup.send(msg, ephemeral=True)
    except Exception as e:
        await reply_failure(interaction, e, '/link')


TICKET_CHOICES = [app_commands.Choice(name=n, value=v) for v, n in (
    ('available', 'Tickets available'), ('soldout', 'Sold out'), ('soon', 'Coming soon (announced, not on sale yet)'))]


@client.tree.command(name='showtimes', description="What's playing across the club's theatres, or who's going")
@app_commands.describe(
    days='How many days ahead (default 7; ignored if you pick a date)',
    date='Optional: a date (or the start of a range); pick one, or type Friday or 12/25',
    end='Optional: end of a date range (use with date)',
    theatre='Optional: filter to a theatre',
    going="Only screenings members RSVP'd to (who's going)",
    tickets='Optional: tickets available, sold out, or coming soon (default: all)',
    city="Optional: another city's showtimes (when the site has more than one)",
)
@app_commands.choices(tickets=TICKET_CHOICES)
async def showtimes(interaction: discord.Interaction, days: app_commands.Range[int, 1, 30] = 7,
                    date: str = None, end: str = None, theatre: str = None, going: bool = False,
                    tickets: app_commands.Choice[str] = None, city: str = None):
    if unread := unread_date(date, end):
        await tell(interaction, unread)
        return
    await interaction.response.defer()
    start_iso, end_iso, label = resolve_window(days, date, end)
    t = tickets.value if tickets else None
    try:
        if t == 'soon':
            soon = await api.get('/api/internal/announced', **where_args(city), theatre=theatre,
                                 start=start_iso[:10], end=end_iso[:10])
            await interaction.followup.send(embed=embeds.announced_embed(soon, f"🔜 Coming soon — {label}"))
            return
        week = await api.get('/api/internal/showtimes/by-day', **where_args(city), start=start_iso, end=end_iso,
                             tickets=t, theatre=theatre)
        sts = await fetch_range(start_iso, end_iso, tickets=t, city=city, theatre=theatre, planned=True) if going else None
    except Exception as e:
        await reply_failure(interaction, e, '/showtimes', ephemeral=False)
        return
    title = ("🎟️ Who's going" if going else '🎬 Showtimes') + f' — {label}'
    if week.get('theatre'):
        title += f" · {week['theatre']}"
    if t:
        title += f" · {dict((c.value, c.name) for c in TICKET_CHOICES)[t]}"
    if going:
        await interaction.followup.send(embed=embeds.showtimes_embed(
            sts, title, empty_text=f"No RSVPs yet for {label}. Be the first: `/rsvp` or {SITE_URL}/calendar"))
        return
    await interaction.followup.send(embed=embeds.schedule_embed(week, title, theatre=theatre))


@showtimes.autocomplete('city')
async def showtimes_city_autocomplete(interaction: discord.Interaction, current: str):
    return await city_choices(current)


@showtimes.autocomplete('theatre')
async def showtimes_theatre_autocomplete(interaction: discord.Interaction, current: str):
    return await dynamic_theatre_ac(interaction, current)


@showtimes.autocomplete('date')
async def showtimes_date_autocomplete(interaction: discord.Interaction, current: str):
    return await dynamic_date_ac(interaction, current)


@showtimes.autocomplete('end')
async def showtimes_end_autocomplete(interaction: discord.Interaction, current: str):
    return await dynamic_end_ac(interaction, current)


FILM_CODE = re.compile(r'(movie|tmdb):\d+')          # what the title list sends for a film: never shown


@client.tree.command(name='movie', description="Any film: about it, when it's playing, and your watchlist")
@app_commands.describe(
    title='Any film, playing or not',
    theatre='Optional: only show this theatre',
    date='Optional: a specific date (or the start of a range)',
    end='Optional: end of a date range (use with date)',
)
async def movie(interaction: discord.Interaction, title: str,
                theatre: str = None, date: str = None, end: str = None):
    if unread := unread_date(date, end):
        await tell(interaction, unread)
        return
    await interaction.response.defer()
    start_iso, end_iso, label = resolve_window(30, date, end)
    named = FILM_CODE.fullmatch(title.strip())
    try:
        film, sts = None, []
        if not named:                # words: the film playing with that title, or else the first that has them in it
            sts = await fetch_range(start_iso, end_iso, search=title, theatre=theatre)
            film = next((s['movie'] for s in sts if s['movie']['title'].lower() == title.strip().lower()), sts[0]['movie'] if sts else None)
        film = film or await api.post('/api/internal/films/card', {'title': title, 'discord_user_id': str(interaction.user.id)})       # picked, or not playing: any film
        if not sts or any(s['movie']['id'] != film['id'] for s in sts):
            sts = await fetch_range(start_iso, end_iso, movie_id=film['id'], theatre=theatre)
    except Exception as e:
        await take_back(interaction)
        await reply_failure(interaction, e, '/movie', missing='I don\'t know that film. Pick one from the list.' if named
                            else f'I don\'t know a film called **{title[:100]}**.')
        return
    embed = embeds.movie_embed(sts, film)
    if not sts:
        where = f' at {await theatre_name(theatre)}' if theatre else ''
        embed.set_footer(text=f"Not playing{where}{' in the next 30 days' if date is None else f' ({label})'}")
    await interaction.followup.send(embed=embed, view=film_view(film['id']))


@movie.autocomplete('title')
async def movie_autocomplete(interaction: discord.Interaction, current: str):
    try:
        if len((current or '').strip()) >= 2:                  # any film: ours first (playing, then the rest), then TMDB's
            return [app_commands.Choice(name=f['name'][:100], value=f['value'][:100])
                    for f in (await api.get('/api/internal/films/find', q=current))[:25]]
        titles = await fetch_titles(30)
    except Exception:
        return []
    return [app_commands.Choice(name=t[:100], value=t[:100]) for t in titles if (current or '').lower() in t.lower()][:25]


@movie.autocomplete('theatre')
async def movie_theatre_autocomplete(interaction: discord.Interaction, current: str):
    return await dynamic_theatre_ac(interaction, current, 'title')


@movie.autocomplete('date')
async def movie_date_autocomplete(interaction: discord.Interaction, current: str):
    return await dynamic_date_ac(interaction, current, 'title')


@movie.autocomplete('end')
async def movie_end_autocomplete(interaction: discord.Interaction, current: str):
    return await dynamic_end_ac(interaction, current, 'title')


@client.tree.command(name='rsvp', description='RSVP to a screening right from Discord')
@app_commands.describe(
    date='Optional: narrow the screening list to a date (or start of a range)',
    end='Optional: end of a date range (use with date)',
    theatre='Optional: narrow the screening list to a theatre',
    showtime='The screening (narrows as you set date/theatre, or type a movie)',
    status='Going, maybe, or can\'t go (defaults to Going)',
)
@app_commands.choices(status=[
    app_commands.Choice(name='Going', value='going'),
    app_commands.Choice(name='Maybe', value='maybe'),
    app_commands.Choice(name="Can't go", value='not_going'),
])
async def rsvp(interaction: discord.Interaction, date: str = None, end: str = None,
               theatre: str = None, showtime: str = None,
               status: app_commands.Choice[str] = None):
    if not (showtime or '').isdigit():               # typed rather than picked, or left out
        await tell(interaction, 'Pick a screening from the **showtime** list (set **date**/**theatre** first to narrow it).')
        return
    await interaction.response.defer()

    status_value = status.value if status else 'going'
    try:
        result = await api.post('/api/internal/rsvp', {
            **discord_identity(interaction), 'showtime_id': int(showtime), 'status': status_value,
        })
    except Exception as e:
        await take_back(interaction)
        await reply_failure(interaction, e, '/rsvp', 'RSVP failed ({status}).', GONE_MSG)
        return

    dt = datetime.fromisoformat(result['start_time'])
    venue = result["theatre"].get("short_name") or result["theatre"]["name"]
    quiet = bool(result.get('quiet'))                # "My RSVPs: Never": nobody else sees this
    who = 'You' if quiet else interaction.user.mention
    verb = {'going': "'re going to" if quiet else ' is going to', 'maybe': ' might go to', 'not_going': " can't make"}[status_value]
    lines = [f"🎟️ {who}{verb} **{result['movie']['title']}** — "
             f"{dt.strftime('%A %-m/%-d %-I:%M %p')} at {venue}"]
    # List everyone else already going to this screening (members who aren't
    # in this server are only counted).
    going, on_site = [a['name'] for a in result.get('attendees', [])], result.get('attendees_more') or 0
    if going or on_site:
        who = embeds.more_on_site(going[:12], on_site, max(0, len(going) - 12))
        lines.append(f"🍿 Going ({len(going) + on_site}): {who}")
    if quiet:
        await take_back(interaction)
    await interaction.followup.send('\n'.join(lines), view=threads.discuss_view(int(showtime)), ephemeral=quiet)
    await alerts.ask_after_going(interaction, result)


rsvp.autocomplete('date')(rsvp_date_autocomplete)
rsvp.autocomplete('end')(rsvp_end_autocomplete)
rsvp.autocomplete('theatre')(rsvp_theatre_autocomplete)
rsvp.autocomplete('showtime')(rsvp_showtime_autocomplete)


# ─── Watchlist: a button on every film's card ────────────────────────────────

WATCHLIST_BUTTONS = {'add': '+ Watchlist', 'remove': 'Take it off'}


class WatchlistButton(discord.ui.DynamicItem[discord.ui.Button], template=r'film:(?P<do>add|remove):(?P<id>[0-9]+)'):
    """+ Watchlist on a film's card, and Take it off under the answer. Only you see the answer."""
    def __init__(self, movie_id, do='add'):
        super().__init__(discord.ui.Button(label=WATCHLIST_BUTTONS[do], style=discord.ButtonStyle.secondary,
                                           custom_id=f'film:{do}:{movie_id}'))
        self.movie_id, self.do = movie_id, do

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match['id']), match['do'])

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        await change_watchlist(interaction, self.movie_id, self.do)


class WatchlistOffSelect(discord.ui.DynamicItem[discord.ui.Select], template=r'film:off'):
    """"Take one off" under your own watchlist (/profile)."""
    def __init__(self, options=None):
        super().__init__(discord.ui.Select(custom_id='film:off', placeholder='Take one off…',
                                           options=options or [discord.SelectOption(label='—', value='0')]))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls()

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        await change_watchlist(interaction, (interaction.data or {}).get('values', ['0'])[0], 'remove')


async def change_watchlist(interaction, movie_id, action):
    """After a private defer."""
    try:
        r = await api.post('/api/internal/watch', {**discord_identity(interaction), 'title': f'movie:{movie_id}', 'action': action})
    except Exception as e:
        await reply_failure(interaction, e, 'watchlist', missing="That film isn't listed anymore.")
        return
    state = ('is already on' if r['was_on'] else 'is on') if action == 'add' else ('is off' if r['was_on'] else "wasn't on")
    await interaction.followup.send(f"**{r['movie_title']}** {state} your watchlist.", ephemeral=True,
                                    view=film_view(movie_id, 'remove' if action == 'add' else 'add'))
    if r['watching']:
        await alerts.ask_after_watch(interaction, r)


def film_view(movie_id, do='add'):
    view = discord.ui.View(timeout=None)
    view.add_item(WatchlistButton(movie_id, do))
    return view


# ─── /find ────────────────────────────────────────────────────────────────────
# The site's Discover engine, in Discord: a short list of a kind of film, or one
# random pick (type: Surprise me). Both post in the channel (private:True keeps it
# to you) and need no account. For you and My watchlist are always just for you.

SURPRISE, FOR_YOU, MINE = 'surprise', 'shelf:for-you', 'club:mine'
SURPRISE_NAME = 'Surprise me — one pick: rare, the club’s favorites and your taste weigh in'

WHEN_CHOICES = [app_commands.Choice(name=n, value=v) for v, n in (
    ('tonight', 'Tonight'), ('tomorrow', 'Tomorrow'), ('weekend', 'This weekend'),
    ('week', 'Next 7 days'), ('2weeks', 'Next 2 weeks'), ('month', 'Next 30 days'))]
_find_options_cache = {}           # club → (when, options)
CITY_SLUG = re.compile(r'[a-z0-9-]{1,30}')


async def fetch_find_options():
    hit = _find_options_cache.get(club())
    if hit is None or time.monotonic() - hit[0] > 600:
        hit = _find_options_cache[club()] = (time.monotonic(),
                                             await api.get('/api/internal/discover/options', group_id=club(), city=club_city()))
    return hit[1]


def other_city(city):
    """A `city` option worth carrying in a button's id: one that isn't the club's own."""
    return city if city and city != club_city() and CITY_SLUG.fullmatch(city) else None


def viewer_args(interaction, city=None):
    """Who's asking, for personal touches only (never creates an account) —
    and what about: the club, or another city it asked for (its public view)."""
    args = {'discord_user_id': str(interaction.user.id), 'group_id': club_of(interaction), 'city': club_city()}
    if city and city != club_city():
        args.update(group_id=None, city=city)
    return args


async def type_ac(interaction, current):
    try:
        types_ = (await fetch_find_options())['types']
    except Exception:
        return []
    cur = (current or '').strip().lower()
    hits = [t for t in types_ if not cur or cur in t['label'].lower() or cur in t['hint'].lower()]
    hits.sort(key=lambda t: {FOR_YOU: 0, MINE: 1}.get(t['value'], 2))        # yours first, then the list's own order
    surprise = [app_commands.Choice(name=SURPRISE_NAME, value=SURPRISE)] if cur in 'surprise me random' else []
    # Typing something that isn't on the list still works (it's read as words).
    out = (surprise + [app_commands.Choice(name=f"{t['label']} — {t['hint']}"[:100], value=t['value']) for t in hits])[:25]
    if cur and not out:
        out = [app_commands.Choice(name=f'Find “{current.strip()}”'[:100], value=current.strip()[:100])]
    return out


async def where_ac(interaction, current):
    """The club's city's areas, then theatres — from one lookup (the theatre
    list carries the areas), so it answers inside Discord's 3 seconds."""
    cur = (current or '').strip().lower()
    try:
        regions = (await fetch_theatres()).get('areas') or []
    except Exception:
        regions = []
    out = [app_commands.Choice(name=f"Anywhere in {r['label']}", value=r['value'])
           for r in regions if not cur or cur in r['label'].lower()]
    for c in await theatre_choices(current):
        out.append(app_commands.Choice(name=c.name, value=f'theatre:{c.value}'))
    return out[:25]


class FindPickSelect(discord.ui.DynamicItem[discord.ui.Select], template=r'find:pick(?::(?P<city>[a-z0-9-]+))?'):
    """"Pick a film" under a /find list: that film's showtimes (in the city the
    list was for), privately, with Going buttons for the next few and a Discuss button."""
    def __init__(self, options=None, city=None):
        super().__init__(discord.ui.Select(custom_id=f'find:pick:{city}' if city else 'find:pick',
                                           placeholder='Pick a film for showtimes…',
                                           options=options or [discord.SelectOption(label='—', value='0')]))
        self.city = city

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(city=match['city'])

    async def callback(self, interaction: discord.Interaction):
        values = (interaction.data or {}).get('values') or []
        if not values or not values[0].isdigit():
            await interaction.response.defer()
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        await send_film_details(interaction, int(values[0]), self.city)


async def send_film_details(interaction, movie_id, city=None):
    now = club_now()
    try:
        sts = await api.get('/api/internal/showtimes', **where_args(city), movie_id=movie_id,
                            start=now.isoformat(timespec='seconds'),
                            end=(now + timedelta(days=30)).isoformat(timespec='seconds'), limit=60)
    except Exception as e:
        await reply_failure(interaction, e, 'film details')
        return
    if not sts:
        await interaction.followup.send('No upcoming showings for that one anymore.', ephemeral=True)
        return
    view = discord.ui.View(timeout=None)
    for s in sts[:3]:
        theatre = s['theatre'].get('short_name') or s['theatre']['name']
        when = datetime.fromisoformat(s['start_time']).strftime('%a %-m/%-d %-I:%M %p')
        view.add_item(threads.ThreadRsvpButton('going', s['id'], label=f'Going · {when} · {theatre}'))
    view.add_item(threads.DiscussButton(sts[0]['id']))
    view.add_item(WatchlistButton(sts[0]['movie']['id']))
    await interaction.followup.send(embed=embeds.movie_embed(sts, sts[0]['movie']), view=view, ephemeral=True)


class FindAlertButton(discord.ui.DynamicItem[discord.ui.Button], template=r'find:alert'):
    """🔔 Alert me under /find: saves the search (the site's saved searches) —
    read back from the card's own link, so it works after a restart. What
    reaches you, and how, is still your choice (asked the first time)."""
    def __init__(self):
        super().__init__(discord.ui.Button(label='🔔 Alert me', style=discord.ButtonStyle.secondary, custom_id='find:alert'))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls()

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        from urllib.parse import parse_qsl, urlparse
        embed = (interaction.message.embeds or [None])[0] if interaction.message else None
        params = dict(parse_qsl(urlparse(embed.url).query)) if embed and embed.url else {}
        try:
            r = await api.post('/api/internal/searches', {**discord_identity(interaction), 'params': params})
        except Exception as e:
            await reply_failure(interaction, e, 'find alert')
            return
        fits = r['fitting_now']
        now = f" ({embeds.plural(fits, 'film fits', 'films fit')} already; those won't alert)" if fits else ''
        how = "I'll DM you" if r.get('dm') else "it'll show in the bell on the site (`/notifications` turns on DMs)"
        await interaction.followup.send(f"🔔 Saved **{r['search']['label']}**{now}. When a theatre books a film that fits, "
                                        f"{how}. Stop it any time in `/notifications`.", ephemeral=True)
        if r.get('alert_prompt'):
            await interaction.followup.send(alerts.ASK_SEARCH, ephemeral=True, view=alerts.AskView(
                discord_identity(interaction), [('DM me', {'channels': {'discord': True}})]))


def find_view(result, alert=False, city=None):
    """Pick a film (its showtimes), the Browse link, and (on /find) Alert me."""
    view = discord.ui.View(timeout=None)
    films = result['films']
    if films:
        view.add_item(FindPickSelect([
            discord.SelectOption(
                label=(f"{c['movie']['title']} ({c['movie']['year']})" if c['movie'].get('year')
                       else c['movie']['title'])[:100],
                description=(f"{datetime.fromisoformat(c['next']['start_time']).strftime('%a %-m/%-d %-I:%M %p')}"
                             f" · {c['next']['theatre']}")[:100],
                value=str(c['movie']['id']))
            for c in films[:25]], city=other_city(city)))
    total = result['total']
    label = f'See all {total} on the site' if total > len(films) else 'Open on the site'
    view.add_item(discord.ui.Button(label=label, url=f"{SITE_URL}{result['browse_path']}"))
    if alert and result.get('params'):
        view.add_item(FindAlertButton())
    return view


@client.tree.command(name='find', description='Find a film: your picks, one at random, or a kind (rare, a mood, a genre…)')
@app_commands.describe(
    type='For you, Surprise me, or a kind: rare, arthouse, a mood, a genre… (or type your own words)',
    when='When (default: next 7 days; Surprise me: tonight)',
    where='An area or theatre',
    search='Words in the title, director or cast',
    private='Show the answer only to you instead of posting it',
    city="Optional: another city (when the site has more than one)",
)
@app_commands.choices(when=WHEN_CHOICES)
async def find(interaction: discord.Interaction, type: str = None, when: app_commands.Choice[str] = None,
               where: str = None, search: str = None, private: bool = False, city: str = None):
    kind, when_ = (type or '').strip().lower(), when.value if when else None
    if kind in (FOR_YOU, 'for you'):
        await for_you(interaction, when_, where)
        return
    if kind in (SURPRISE, 'surprise me', 'random'):
        await surprise(interaction, when_ or 'tonight', where, private, city)
        return
    mine = kind in (MINE, 'my watchlist', 'watchlist')
    private, when_ = private or mine, when_ or ('month' if mine else None)
    await interaction.response.defer(ephemeral=private)
    try:
        result = await api.get('/api/internal/discover/find', **viewer_args(interaction, city), type=type,
                               when=when_, where=where, q=search, limit=8)
    except Exception as e:
        await take_back(interaction)
        await reply_failure(interaction, e, '/find')
        return
    await interaction.followup.send(embed=embeds.find_embed(result), view=find_view(result, alert=True, city=city))


@find.autocomplete('type')
async def find_type_autocomplete(interaction: discord.Interaction, current: str):
    return await type_ac(interaction, current)


@find.autocomplete('city')
async def find_city_autocomplete(interaction: discord.Interaction, current: str):
    return await city_choices(current)


@find.autocomplete('where')
async def find_where_autocomplete(interaction: discord.Interaction, current: str):
    return await where_ac(interaction, current)


SURPRISE_ID = r'sur:(?P<when>[a-z0-9]+):(?P<where>[^:]*):(?P<ex>[0-9,]*)(?::(?P<city>[a-z0-9-]+))?'


def _where_code(where):
    """'region:dc' -> 'r.dc', 'theatre:afi' -> 't.afi' (custom ids can't spare the colons)."""
    w = (where or '').strip()
    if w.startswith('region:'):
        return 'r.' + w[7:]
    if w.startswith('theatre:'):
        return 't.' + w[8:]
    return w.replace(':', ' ')[:30]


def _where_value(code):
    if code.startswith('r.'):
        return 'region:' + code[2:]
    if code.startswith('t.'):
        return 'theatre:' + code[2:]
    return code or None


def _surprise_id(when, where_code, seen, city=None):
    seen, tail = [str(x) for x in seen], f':{city}' if city else ''
    while seen and len(f'sur:{when}:{where_code}:{",".join(seen)}{tail}') > 100:
        seen.pop(0)                   # forget the oldest picks first
    return f'sur:{when}:{where_code}:{",".join(seen)}{tail}'


class SpinButton(discord.ui.DynamicItem[discord.ui.Button], template=SURPRISE_ID):
    """🎲 Spin again — swaps the card for another pick (never one already shown)."""
    def __init__(self, when, where_code, seen, city=None):
        super().__init__(discord.ui.Button(label='🎲 Spin again', style=discord.ButtonStyle.primary,
                                           custom_id=_surprise_id(when, where_code, seen, city)))
        self.when, self.where_code, self.seen, self.city = when, where_code, list(seen), city

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['when'], match['where'], [int(x) for x in match['ex'].split(',') if x], match['city'])

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        try:
            pick = await api.get('/api/internal/discover/surprise', **viewer_args(interaction, self.city), when=self.when,
                                 where=_where_value(self.where_code), exclude=','.join(map(str, self.seen)))
        except ApiError as e:
            msg = ("That's everything playing. No more spins left." if e.status == 404
                   else f'Spin failed ({e.status}).')
            await tell(interaction, msg)
            return
        except Exception as e:
            await reply_failure(interaction, e, 'spin')
            return
        await interaction.edit_original_response(
            embed=embeds.surprise_embed(pick, self.when, spun_by=interaction.user.display_name),
            view=surprise_view(pick, self.when, self.where_code, self.seen, self.city))


def surprise_view(pick, when, where_code, seen=(), city=None):
    view = discord.ui.View(timeout=None)
    view.add_item(SpinButton(when, where_code, [*seen, pick['movie']['id']], city))
    view.add_item(threads.ThreadRsvpButton('going', pick['next']['showtime_id'], label="🎟️ I'm in"))
    view.add_item(WatchlistButton(pick['movie']['id']))
    view.add_item(discord.ui.Button(label='Film page', url=f"{SITE_URL}/films/{pick['movie']['id']}"))
    return view


async def surprise(interaction, when='tonight', where=None, private=False, city=None):
    """/find type:Surprise me. One pick (it widens to the week if tonight is empty)."""
    await interaction.response.defer(ephemeral=private)
    try:
        pick = await api.get('/api/internal/discover/surprise', **viewer_args(interaction, city), when=when, where=where)
    except ApiError as e:
        msg = "Nothing's playing that matches. Try a wider `when` or another `where`." if e.status == 404 \
            else f'Surprise failed ({e.status}).'
        await take_back(interaction)
        await interaction.followup.send(msg, ephemeral=True)
        return
    except Exception as e:
        await take_back(interaction)
        await reply_failure(interaction, e, '/find surprise')
        return
    await interaction.followup.send(
        embed=embeds.surprise_embed(pick, when, spun_by=interaction.user.display_name),
        view=surprise_view(pick, when, _where_code(where), city=other_city(city)))


async def for_you(interaction, when=None, where=None):
    """/find type:For you. Your own picks, with why; only you see them."""
    await interaction.response.defer(ephemeral=True)
    await send_for_you(interaction, when, where)


async def send_for_you(interaction, when=None, where=None):
    """(After a defer.)"""
    try:
        result = await api.get('/api/internal/foryou', **discord_identity(interaction), when=when, where=where, limit=6)
    except Exception as e:
        await reply_failure(interaction, e, '/find for you')
        return
    await interaction.followup.send(embed=embeds.foryou_embed(result), view=find_view(result), ephemeral=True)


@client.tree.command(name='theatre', description="A theatre: where it is, what's on this week, your picks there, members' notes")
@app_commands.describe(theatre='Which theatre', private='Show it only to you instead of posting it')
async def theatre_cmd(interaction: discord.Interaction, theatre: str, private: bool = False):
    await interaction.response.defer(ephemeral=private)
    try:
        t = await api.get('/api/internal/theatre', **viewer_args(interaction), slug=theatre)
    except Exception as e:
        await take_back(interaction)
        await reply_failure(interaction, e, '/theatre', missing="I don't know that theatre. Pick one from the list.")
        return
    view = find_view({'films': t['week'], 'total': t['week_total'], 'browse_path': t['week_path']}, city=t.get('city'))
    view.add_item(discord.ui.Button(label='Map', url=embeds.map_url(t)))
    view.add_item(discord.ui.Button(label='Theatre page', url=f"{SITE_URL}/theatres/{t['slug']}"))
    await interaction.followup.send(embed=embeds.theatre_embed(t), view=view)


@theatre_cmd.autocomplete('theatre')
async def theatre_cmd_autocomplete(interaction: discord.Interaction, current: str):
    return await theatre_choices(current)


register(items=(FindPickSelect, FindAlertButton, SpinButton, WatchlistButton, WatchlistOffSelect))
