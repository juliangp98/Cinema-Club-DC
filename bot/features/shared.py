"""What every part of the bot uses: settings, the client and its command tree, the
backend API, the owner DM, the failure messages, date/theatre helpers and the
shared autocompletes — and the registry each feature adds its buttons and loops to.
"""

import asyncio
import contextvars
import hashlib
import json
import os
import re
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from dotenv import load_dotenv


# Load env BEFORE importing api/embeds (they read env at import time).
# Docker supplies env via env_file; locally we borrow the backend's env files.
_here = Path(__file__).resolve().parent.parent      # bot/
for candidate in (_here / '.env',
                  _here.parent / 'backend' / '.env.development',
                  _here.parent / 'backend' / '.env'):
    if candidate.exists():
        load_dotenv(candidate)
        break

import discord                                   # noqa: E402 — after the env is loaded
from discord import app_commands                 # noqa: E402
from api import InternalApi, ApiError, quick as api_quick   # noqa: E402
import icon_set                                  # noqa: E402
import llm                                       # noqa: E402

DISCORD_BOT_TOKEN = os.environ.get('DISCORD_BOT_TOKEN', '')
DISCORD_CHANNEL_ID = int(os.environ.get('DISCORD_CHANNEL_ID', '0') or 0)
DEFAULT_GROUP_ID = int(os.environ.get('DEFAULT_GROUP_ID', '1') or 1)
SITE_URL = os.environ.get('SITE_URL', 'https://cinemaclubdc.com')
SITE_NAME = os.environ.get('SITE_NAME') or 'Cinema Club DC'      # the backend's setting (one .env.production)

# Clocks: every club is on its city's (cities.py on the backend). Until the
# backend has said, the first city's.
DEFAULT_ZONE = ZoneInfo('America/New_York')
# Commands are synced globally (see setup_hook) — no guild ID needed.

api = InternalApi()

intents = discord.Intents.default()
# Privileged intent — REQUIRED for the typed-name "what is thy wisdom" trigger and
# the ambient quote triggers to read messages that don't @-mention the bot. Also
# enable "Message Content Intent" in the Discord Developer Portal (Bot settings)
# or the gateway connection will fail / message content will arrive empty.
intents.message_content = True
# Privileged intent — who's in the club's server. Only members who've linked
# Discord and are in it ever appear there (names, pings, their shares); the
# bot keeps the site's list current (member_sync). Enable "Server Members
# Intent" in the Developer Portal too.
intents.members = True


# Each feature module registers its persistent buttons (DynamicItems), its
# background loops and anything to run at start; setup_hook starts them all.
_registry = {'items': [], 'loops': [], 'startup': []}


def _in_its_club(item):
    """A button or menu works for the club whose server it's pressed in, or in a DM
    one of the presser's own (`enter`). Only slash commands go through the tree's
    check, so without this a button wouldn't know its club."""
    made = item.from_custom_id.__func__

    async def from_custom_id(cls, interaction, base, match):
        try:
            await enter(interaction, match.groupdict().get('club'))
        except Unreached:
            await tell(interaction, UNREACHABLE_MSG)
            item = await made(cls, interaction, base, match)
            item.interaction_check = _stop               # they've had their answer
            return item
        return await made(cls, interaction, base, match)
    item.from_custom_id = classmethod(from_custom_id)
    return item


async def _stop(_):
    return False


class InItsClub:
    """The same for the bot's own views and forms, which don't come through
    from_custom_id: `class EditView(InItsClub, discord.ui.View)`. discord.py runs
    this check right before the button's (or form's) own code. `club_id`: the
    club it was opened for."""
    club_id = None

    async def interaction_check(self, interaction):
        try:
            await enter(interaction, self.club_id)
        except Unreached:
            await tell(interaction, UNREACHABLE_MSG)
            return False
        return True


def register(items=(), loops=(), startup=()):
    _registry['items'].extend(_in_its_club(item) for item in items)
    _registry['loops'].extend(loops)
    _registry['startup'].extend(startup)


class CinemaClubBot(discord.Client):
    def __init__(self):
        # Nobody is pinged unless a post says so itself (the digest's tags, for
        # people who chose them): names and what members type can hold a mention.
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions.none())
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):
        try:
            # Sweep every server the bot is CURRENTLY in and clear any
            # guild-scoped commands left over from earlier per-guild syncs
            # (this bot was pointed at different guilds via DISCORD_GUILD_ID
            # at different times while testing; a guild that isn't the
            # *current* value never got cleaned up and keeps showing its old
            # guild command definitions side-by-side with the new global
            # ones). Uses fetch_guilds() (a direct API call) rather than
            # self.guilds, since the gateway-populated cache isn't ready yet
            # this early in startup. Cheap and a no-op once a guild is clean,
            # so it's safe to run on every restart.
            async for guild in self.fetch_guilds(limit=None):
                try:
                    self.tree.clear_commands(guild=guild)
                    await self.tree.sync(guild=guild)
                except Exception as e:
                    print(f'Could not clear guild-scoped commands in '
                          f'{guild.id} ({guild.name}): {e!r}')

            # Global sync — slash commands work in every server the bot is
            # added to (takes up to ~1h to first appear in a server; instant
            # to update after that).
            synced = await self.tree.sync()
            print(f'Synced {len(synced)} global commands '
                  f'(every server the bot is in; up to ~1h to first appear)')
        except Exception as e:
            print(f'Command sync FAILED: {e!r}')
        await icon_set.start(self)
        # In the background so a slow Groq never delays the bot coming online.
        _startup['backend'] = asyncio.create_task(wait_for_backend())
        asyncio.create_task(_after_backend(setup_llm))
        for job in _registry['startup']:
            asyncio.create_task(_after_backend(job))
        for item in _registry['items']:
            self.add_dynamic_items(item)          # their buttons work across restarts
        for loop in _registry['loops']:
            loop.start()

    async def close(self):
        await api.close()
        await super().close()


client = CinemaClubBot()


async def on_tree_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    """Safety net: any exception a command doesn't catch itself still gets a
    reply instead of leaving the interaction to die silently as 'did not respond'."""
    from . import commands
    name = commands.typed_name(interaction)
    gone = isinstance(error, (app_commands.CommandNotFound, app_commands.CommandSignatureMismatch)) and not commands.exists(name)
    if getattr(interaction, 'type', None) is discord.InteractionType.autocomplete:
        return                        # choices can't carry a message; running it will
    print(f'/{name} error: {error}')
    msg = commands.moved(name) if gone else "Something went wrong running that command. Try again in a bit."
    try:
        if interaction.response.is_done():
            await interaction.followup.send(msg, ephemeral=True)
        else:
            await interaction.response.send_message(msg, ephemeral=True)
    except Exception:
        pass  # interaction token already expired — nothing more we can do


client.tree.on_error = on_tree_error


_owner = {}


async def dm_owner(embed):
    """DM the bot's owner (the Discord application's owner) — for things the
    channel doesn't need to see, like scraper errors and chatbot model switches.
    They can stop these like any other DM."""
    from . import menu
    try:
        if 'user' not in _owner:
            info = await client.application_info()
            _owner['user'] = info.team.owner if info.team else info.owner
        try:
            takes = (await api.get('/api/internal/notifications/takes', discord_user_id=str(_owner['user'].id), about='owner'))['takes']
        except Exception:                                      # the site can't be asked: it may be what this is about
            takes = True
        if takes:
            await menu.dm(_owner['user'], None, embed, about='owner')
    except Exception as e:
        print(f'owner DM failed: {e}')


# The containers start together, so the backend can still be getting ready
# (bringing the database up to date) when the bot logs in.
BACKEND_WAIT_SEC = 120
_startup = {}


async def wait_for_backend():
    """Returns once the backend answers (any answer), or after BACKEND_WAIT_SEC."""
    deadline = time.monotonic() + BACKEND_WAIT_SEC
    while True:
        try:
            await api.get('/api/internal/servers')
            return True
        except ApiError:
            return True                       # it answered
        except Exception:
            if time.monotonic() > deadline:
                print(f'backend: still unreachable after {BACKEND_WAIT_SEC}s; carrying on')
                return False
            await asyncio.sleep(3)


async def backend_ready():
    """Wait for the start-up check, if one is running (tests never start one)."""
    task = _startup.get('backend')
    if task is not None:
        await asyncio.shield(task)


async def _after_backend(job):
    await backend_ready()
    await job()


async def setup_llm():
    """The AI lives in the backend now (shared with the site, R6a): point the
    chatbot at it and warm its model choice."""
    llm.configure(api)
    try:
        await llm.status()
    except Exception as e:
        print(f'llm: AI status check failed: {e}')


def movies_channel():
    """The home server's channel (DISCORD_CHANNEL_ID): the bot's first server."""
    return client.get_channel(DISCORD_CHANNEL_ID)


# ─── Servers: which club each is ──────────────────────────────────────────────
# One server, one club. The map comes from the backend (connected with /setup;
# the home server registered by the bot at start) and is refreshed every two
# minutes. Before the home server is registered, its channel's server is the
# home club's (DEFAULT_GROUP_ID) — as before servers were per club.

_servers = {}                    # guild id → {'group_id', 'channel_id', 'home', 'city', 'tz', 'counts', 'show'}
_cities = {'multi': False, 'default': 'dc', 'zone': DEFAULT_ZONE, 'short': {}, 'names': {}}   # from /api/cities
_UNSET = object()
# The club the current interaction (or loop pass) is for: set by the tree's
# check, by discord_identity, and by the loops for each server — so helpers
# deep in a command (fetch_range, autocompletes…) ask about the right club.
_club = contextvars.ContextVar('club', default=_UNSET)
_dm_last = {}                    # Discord user id → (club, when): the last club picked in DMs
DM_PICK_KEEP = 30 * 60           # buttons in a DM follow the pick for this long
_dm_clubs = {}                   # Discord user id → (when, [{id, name, server}]): the clubs they're in, if any
_dm_asking = {}                  # Discord user id → the lookup on its way
DM_CLUBS_KEEP = 5 * 60           # seconds that list is used as it is
DM_CLUBS_WAIT = 2                # and how long a first lookup may take: Discord gives 3 for an answer


def _home_guild_id():
    return getattr(getattr(movies_channel(), 'guild', None), 'id', None)


async def refresh_servers():
    """Load the server → club map from the backend."""
    try:
        rows = await api.get('/api/internal/servers')
    except Exception as e:
        print(f'servers: refresh failed: {e}')
        return
    _servers.clear()
    for r in rows:
        if str(r.get('guild_id') or '').isdigit():
            _servers[int(r['guild_id'])] = {'group_id': r.get('group_id'), 'home': bool(r.get('home')),
                                            'channel_id': int(r['channel_id']) if str(r.get('channel_id') or '').isdigit() else None,
                                            'city': r.get('city'), 'tz': r.get('tz'), 'counts': bool(r.get('counts')),
                                            'show': r.get('show') or {}}
    try:
        got = await api.get('/api/cities')
        first = next((c for c in got['cities'] if c['slug'] == got.get('default')), got['cities'][0])
        _cities.update(multi=bool(got.get('multi')), default=first['slug'], zone=ZoneInfo(first['tz']),
                       short={c['slug']: c['short'] for c in got['cities']},
                       names={c['slug']: c['name'] for c in got['cities']})
    except Exception as e:
        print(f'servers: cities refresh failed: {e}')


def club_zone(group_id=None):
    """A club's clock (its city's); the current club's if none is named."""
    gid = group_id if group_id is not None else club()
    tz = next((s['tz'] for s in _servers.values() if s['group_id'] == gid and s.get('tz')), None)
    return ZoneInfo(tz) if tz else _cities['zone']


def club_now(group_id=None):
    """The wall-clock time at a club (naive, like showtimes)."""
    return datetime.now(club_zone(group_id)).replace(tzinfo=None)


def recap_periods():
    """What there's a card for, the club's or somebody's own: this month, the one before, and the year (in January, last year's: it's just
    finished). [(what it's called, its address)]"""
    now = club_now()
    before = now.replace(day=1) - timedelta(days=1)
    return [(f'{now:%B} so far', f'{now:%Y-%m}'), (f'{before:%B}', f'{before:%Y-%m}'),
            (f'{now:%Y} so far', f'{now:%Y}') if now.month > 1 else (f'{before:%Y}', f'{before:%Y}')]


def zone_now(tz):
    """The time somewhere (a person's zone, from the backend), as a naive local time."""
    try:
        zone = ZoneInfo(tz) if tz else _cities['zone']
    except Exception:
        zone = _cities['zone']
    return datetime.now(zone).replace(tzinfo=None)


def counts_posts(group_id=None):
    """Do films people type about or photograph count in this club?"""
    gid = group_id if group_id is not None else club()
    return any(s['group_id'] == gid and s.get('counts') for s in _servers.values())


def club_city(group_id=None):
    """The club's city slug (the current club's if none is named)."""
    gid = group_id if group_id is not None else club()
    return next((s['city'] for s in _servers.values() if s['group_id'] == gid and s.get('city')), None) \
        or _cities['default']


def where_args(city=None):
    """What to send for a command's `city` option: the club (its theatres,
    who's going), or — another city asked for — that city's public view.
    Goes over what says who's asking (their club isn't what's asked about then)."""
    if city and city != club_city():
        return {'group_id': None, 'city': city}
    return {'group_id': club(), 'city': club_city()}


def club_for_guild(guild_id):
    """The club connected to this server, or None (not connected yet)."""
    if not guild_id:
        return None
    s = _servers.get(int(guild_id))
    if s:
        return s['group_id']
    return DEFAULT_GROUP_ID if guild_id == _home_guild_id() else None


def is_home_guild(guild_id):
    s = _servers.get(int(guild_id or 0))
    return bool(s and s['home']) or (guild_id is not None and guild_id == _home_guild_id())


def connected_clubs():
    """Every club with a server the bot can post in: [(group_id, guild_id)]."""
    out = [(s['group_id'], gid) for gid, s in _servers.items() if s['group_id']]
    home = _home_guild_id()
    if not any(g == DEFAULT_GROUP_ID for g, _ in out) and movies_channel() is not None:
        out.append((DEFAULT_GROUP_ID, home))
    return out


def channel_for(group_id):
    """The channel this club's server posts in (None: no server, or the bot can't see it)."""
    for s in _servers.values():
        if s['group_id'] == group_id and s['channel_id']:
            ch = client.get_channel(s['channel_id'])
            if ch is not None:
                return ch
    return movies_channel() if group_id == DEFAULT_GROUP_ID else None


def use_club(group_id):
    """This task works for `group_id` from here on (a loop pass, a command)."""
    _club.set(group_id)


def club_of(interaction=None):
    """The club this interaction is for: its server's (None: not connected), or in
    a DM the one `enter` found (None: they're in none)."""
    c = _club.get()
    return c if c is not _UNSET else club_for_guild(getattr(interaction, 'guild_id', None))


def club():
    """The current task's club. None: nothing set it, or there isn't one. Never a guess: anybody on
    Discord can DM the bot."""
    c = _club.get()
    return None if c is _UNSET else c


class Unreached(Exception):
    """The backend didn't say which clubs somebody's in: that's neither a yes nor a no."""


async def dm_clubs(user_id):
    """The clubs somebody's in, for a DM: [{id, name, server: it has a Discord server}]. Asked before the bot
    has answered Discord, so an older list will do for one press while it's asked again. That they're in none
    isn't remembered (they may have just joined). Raises Unreached."""
    hit = _dm_clubs.get(user_id)
    if hit and time.monotonic() - hit[0] < DM_CLUBS_KEEP:
        return hit[1]
    if user_id not in _dm_asking:
        asking = _dm_asking[user_id] = asyncio.ensure_future(_ask_clubs(user_id))
        asking.add_done_callback(lambda t: (_dm_asking.pop(user_id, None), t.cancelled() or t.exception()))
    if hit:
        return hit[1]
    try:
        return await asyncio.wait_for(asyncio.shield(_dm_asking[user_id]), DM_CLUBS_WAIT)
    except Exception as e:
        print(f'servers: club lookup for a DM failed: {e!r}')
        raise Unreached from e


async def _ask_clubs(user_id):
    api_quick.set(False)                             # (only this lookup's: a task has its own)
    clubs = await api.get('/api/internal/clubs', discord_user_id=str(user_id))
    if clubs:
        _dm_clubs[user_id] = (time.monotonic(), clubs)
    else:
        _dm_clubs.pop(user_id, None)
    return clubs


async def dm_club(user_id, carried=None):
    """The club a DM is about: the one its button carries, or the last one picked, or the home club, or the
    first of theirs. Always one they're in; None if they're in none. Raises Unreached."""
    clubs = await dm_clubs(user_id)
    if carried and int(carried) in [c['id'] for c in clubs]:
        return int(carried)
    theirs, last = [c['id'] for c in clubs if c['server']], _dm_last.get(user_id)
    picked = last[0] if last and time.monotonic() - last[1] < DM_PICK_KEEP else None
    return next((c for c in (picked, DEFAULT_GROUP_ID) if c in theirs), theirs[0] if theirs else None)


async def enter(interaction, carried=None):
    """From here on, this task is for the club of the server they're in, or in a DM for one of their own
    (`carried`: the one the button says). Raises Unreached."""
    guild_id = getattr(interaction, 'guild_id', None)
    use_club(club_for_guild(guild_id) if guild_id else await dm_club(interaction.user.id, carried))


AI_WAIT = 110      # seconds for a request the site's AI answers: awards nominees and their pictures take up to 90

NO_ACCOUNT_MSG = ("Use this in your club's Discord server first. That sets up your account "
                  "(no site sign-up needed).")
NOT_CONNECTED_MSG = ("This server isn't connected to a club yet. A server admin can connect it: make a code in "
                     "Club settings → Discord server on the site, then run /setup here. (/films works meanwhile.)")
NO_CLUB_MSG = ("I don't know of a club you're in that has its own Discord server. If you're in one, open /profile there "
               "once, or link Discord to your account in Settings on the site. (/films works here meanwhile, and the film "
               f"games, the puzzles and polls with friends are for anybody: {SITE_URL}/play)")
HOW_ON = "An organizer can turn {} on: `/club`, Club settings, Games."             # said where a game's off
NOT_MEMBER_MSG = "That's for the club's members, and you're not in this club. One of its admins can add you."
PUBLIC = {'public': '1'}         # sent where nobody's asking: for a post in a club's own channel (the backend names only who that may name)


def no_club_words(interaction):
    """Why something needs a club, where there isn't one."""
    return NOT_CONNECTED_MSG if getattr(interaction, 'guild_id', None) else NO_CLUB_MSG


def manages_server(interaction):
    """Whether they can manage the Discord server they're in (its admins)."""
    perms = getattr(interaction.user, 'guild_permissions', None)
    return bool(getattr(interaction, 'guild_id', None) and perms and perms.manage_guild)


def discord_identity(interaction):
    """Identity fields every personal internal call sends, with the club it's
    for. Discord members need no site account: used inside a connected club's
    server, the backend creates a Discord-only account on first use and adds
    them to that club. Elsewhere (DMs, unconnected servers) only existing
    accounts are used."""
    user = interaction.user
    group_id = club_of(interaction)
    if _club.get() is _UNSET:
        _club.set(group_id)
    avatar = getattr(user, 'display_avatar', None)
    guild_id = getattr(interaction, 'guild_id', None)
    return {
        'discord_user_id': str(user.id),
        'discord_name': getattr(user, 'display_name', None) or user.name,
        'discord_username': user.name,
        'discord_avatar': str(avatar.url) if avatar else None,
        'create': '1' if guild_id and group_id else '0',
        'group_id': group_id,
        'guild_id': str(guild_id) if guild_id else None,
    }


def no_account(err):
    return isinstance(err, ApiError) and err.status == 404 and 'no_account' in (err.body or '')


READ_ONLY_MSG = "You're read-only in this club, so you can follow along but not RSVP, vote, comment or play. Ask an admin to change that."


TAKES_PART_KEEP = 60             # seconds a role is remembered: it's asked about on most screens, and rarely changes
_takes_part = {}                 # (Discord user id, club) → (when, what they are there: _role)


async def takes_part(interaction):
    """Whether they may join in here (RSVP, vote, play, comment): False for somebody who's read-only in the club. Yes, when it can't
    be asked: the backend refuses whoever may not."""
    return await _role(interaction) != 'reads'


async def is_out(interaction):
    """Whether they're not one of this club's people: in its server, and an admin took them out of it."""
    return await _role(interaction) == 'out'


async def _role(interaction):
    """'member', 'reads' or 'out' (of the club this is about), or None when it can't be asked."""
    key = str(interaction.user.id), club_of(interaction)
    if key[1] is None:
        return None
    hit = _takes_part.get(key)
    if not hit or time.monotonic() - hit[0] > TAKES_PART_KEEP:
        try:
            mine = await api.get('/api/internal/clubs/mine', **discord_identity(interaction))
            hit = time.monotonic(), 'member' if mine['writes'] else 'reads'
        except Exception as e:
            if not not_member(e):
                return None
            hit = time.monotonic(), 'out'
        _takes_part[key] = hit
    return hit[1]


def read_only(err):
    """The site refused because the member is read-only in the club (R5c)."""
    return isinstance(err, ApiError) and err.status == 403 and 'read_only' in (err.body or '')


def not_member(err):
    """They aren't in the club this is about (or an admin took them out of it)."""
    return isinstance(err, ApiError) and err.status == 403 and 'not_member' in (err.body or '')


UNREACHABLE_MSG = "Couldn't reach the server. Try again in a bit."
GONE_MSG = "That screening isn't on the calendar anymore."
DIGEST_OFF_MSG = "The Monday digest is off in this club. To post it, turn it on first, in What the bot posts."


def server_words(e):
    """The server's own words for a refused request, or None. A code for the
    bot ('no_account') isn't words: nobody should see one."""
    try:
        said = json.loads(e.body).get('error')
    except (ValueError, TypeError, AttributeError):
        return None
    return said if ' ' in str(said or '').strip() else None


def api_error_text(e):
    return server_words(e) or ("I can't find that one anymore." if e.status == 404 else f"That didn't work ({e.status}).")


def api_failure(e, fallback=None, missing=None):
    """The one wording for a failed internal API call: the server couldn't be
    reached; use the club's server first (no account yet); you're not in the club; you're read-only;
    `missing` for a 404 when given; else `fallback` ({status} filled in) or
    the server's own words."""
    if not isinstance(e, ApiError):
        return UNREACHABLE_MSG
    if no_account(e):
        return NO_ACCOUNT_MSG
    if not_member(e):
        return NOT_MEMBER_MSG
    if read_only(e):
        return READ_ONLY_MSG
    if missing and e.status == 404:
        return missing
    return fallback.replace('{status}', str(e.status)) if fallback else api_error_text(e)


async def tell(interaction, msg, ephemeral=True, **kwargs):
    """A message as the reply, or as a follow-up once the interaction was
    answered (deferred)."""
    if interaction.response.is_done():
        await interaction.followup.send(msg, ephemeral=ephemeral, **kwargs)
    else:
        await interaction.response.send_message(msg, ephemeral=ephemeral, **kwargs)


async def reply_failure(interaction, e, what, fallback=None, missing=None, ephemeral=True):
    """Say an internal call failed (api_failure's wording) — as the reply, or
    a follow-up after a defer — logging anything the server didn't refuse."""
    if not isinstance(e, ApiError):
        print(f'{what} failed: {e}')
    await tell(interaction, api_failure(e, fallback, missing), ephemeral=ephemeral)


# ─── Sent, but not marked yet ─────────────────────────────────────────────────
# The loops send something, then tell the site it's sent. When that second call
# fails the site hands it out again on the next pass, seconds later: this
# remembers what this process already sent, so it's only marked again. Two can
# want the same one out at the same moment, too (a press and a loop, or a press
# made twice): the second waits for the first's.

_unmarked = {}                   # what it was → what sending it returned; gone once it's marked
_sending = {}                    # what it is → its send, on its way
_forget_at = {}                  # marked, but kept a while: what it was → when it can go


async def send_once(key, send):
    """`await send()`, unless `key` already went out or is on its way: then what that returned."""
    for old in [k for k, at in _forget_at.items() if at < time.monotonic()]:
        _forget_at.pop(old), _unmarked.pop(old, None)
    if key in _unmarked:
        return _unmarked[key]
    if key not in _sending:
        async def going():
            try:
                _unmarked[key] = await send()
                return _unmarked[key]
            finally:
                _sending.pop(key, None)
        _sending[key] = asyncio.ensure_future(going())
    return await asyncio.shield(_sending[key])


def known_as(*key):
    """What Discord itself knows a post by. Sent again under the same one within a few minutes (the bot restarted before it was marked, or
    Discord's answer never came), nothing new goes up: it gives back the one that's there."""
    return hashlib.blake2s(repr(key).encode(), digest_size=12).hexdigest()       # (25 characters, at most)


def marked(*keys, keep=0):
    """The site knows it's out. `keep`: seconds to remember it still, for whoever was handed it before that."""
    for key in keys:
        if keep and key in _unmarked:
            _forget_at[key] = time.monotonic() + keep
        else:
            _unmarked.pop(key, None)


# ─── Helpers ──────────────────────────────────────────────────────────────────

async def fetch_titles(days, search=None):
    """Films playing in the next `days`, for a title picker."""
    now = club_now()
    now = now.replace(minute=now.minute - now.minute % 15, second=0, microsecond=0)      # so the answer can be cached
    return await api.get('/api/internal/showtimes/titles', group_id=club(), q=search,
                         start=now.isoformat(timespec='seconds'), end=(now + timedelta(days=days)).isoformat(timespec='seconds'))


# Theatre list changes rarely; cache it so autocomplete (which fires per
# keystroke) doesn't hit the backend on every character.
_theatre_cache = {}              # club → (when, theatres)


async def fetch_theatres():
    """{theatres (the club's first, each saying its city), multi, city}."""
    hit = _theatre_cache.get(club())
    if hit is None or time.monotonic() - hit[0] > 300 or api_quick.get():     # quick: api.py's cache decides
        hit = _theatre_cache[club()] = (time.monotonic(), await api.get(
            '/api/internal/theatres', group_id=club(), city=club_city()))
    return hit[1]


def theatre_label(t, multi):
    """A theatre's name — with its city when it isn't the club's and there's more than one."""
    if multi and not t.get('yours'):
        return f"{t['name']} ({_cities['short'].get(t.get('city'), t.get('city'))})"
    return t['name']


async def theatre_name(slug):
    """What people call it, for the value a theatre parameter holds (what they typed, if we don't know it)."""
    try:
        known = {t['slug']: t.get('short_name') or t['name'] for t in (await fetch_theatres())['theatres']}
    except Exception:
        known = {}
    return known.get(slug, slug)


WEEKDAYS = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')


def parse_day(value, after=None):
    """The date someone picked (YYYY-MM-DD) or typed: today, tomorrow, friday,
    12/25, Dec 25, "Fri, Dec 25" — the next one from today (`after`: from that
    day, for a range's end). None if it's anything else."""
    text = ' '.join((value or '').lower().replace(',', ' ').replace('.', '').split())
    text = re.sub(r'(\d)(st|nd|rd|th)\b', r'\1', text)
    try:
        return datetime.strptime(text, '%Y-%m-%d').date()
    except ValueError:
        pass
    today = club_now().date()
    first = max(after or today, today)
    if text in ('today', 'tonight', 'tomorrow'):
        return today + timedelta(days=text == 'tomorrow')
    word, _, rest = text.partition(' ')
    weekday = next((i for i, name in enumerate(WEEKDAYS) if len(word) >= 3 and name.startswith(word)), None)
    if weekday is not None:
        if not rest:
            return first + timedelta(days=(weekday - first.weekday()) % 7)
        text = rest                                  # the list's own "Fri, Dec 25"
    for form in ('%m/%d/%Y', '%m/%d/%y', '%b %d %Y', '%B %d %Y'):
        try:
            return datetime.strptime(text, form).date()
        except ValueError:
            pass
    for year in (first.year, first.year + 1):
        for form in ('%m/%d %Y', '%b %d %Y', '%B %d %Y'):
            try:
                day = datetime.strptime(f'{text} {year}', form).date()
            except ValueError:
                continue
            if day >= first:
                return day
    return None


def unread_date(date=None, end=None):
    """What to say when a typed date can't be read (None when they're fine), so
    a command never quietly answers about other days."""
    bad = next((d for d in (date, end) if d and not parse_day(d)), None)
    return (f"I couldn't read “{bad[:50]}” as a date. Pick one from the list, or type it like Friday, 12/25 or Dec 25."
            if bad else None)
