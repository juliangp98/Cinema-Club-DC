"""/link, the watchlist button on films' cards, and the buttons on lists of films posted
before `/films` (features/films.py) took over: they open its screens now.
"""

import time

import discord
from discord import app_commands
from api import ApiError
from .shared import (SITE_NAME, api, api_error_text, client, club, club_city, discord_identity, register, reply_failure)
from . import alerts, films, menu      # used at call time, so the order they load in doesn't matter


# ─── /link ────────────────────────────────────────────────────────────────────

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


def watchlist_words(r, action):
    state = ('is already on' if r['was_on'] else 'is on') if action == 'add' else ('is off' if r['was_on'] else "wasn't on")
    return f"**{r['movie_title']}** {state} your watchlist."


async def change_watchlist(interaction, movie_id, action):
    """After a private defer."""
    try:
        r = await api.post('/api/internal/watch', {**discord_identity(interaction), 'title': f'movie:{movie_id}', 'action': action})
    except Exception as e:
        await reply_failure(interaction, e, 'watchlist', missing="That film isn't listed anymore.")
        return
    await interaction.followup.send(watchlist_words(r, action), ephemeral=True,
                                    view=film_view(movie_id, 'remove' if action == 'add' else 'add'))
    if r['watching']:
        await alerts.ask_after_watch(interaction, r)


def film_view(movie_id, do='add'):
    view = discord.ui.View(timeout=None)
    view.add_item(WatchlistButton(movie_id, do))
    return view


# ─── What Find offers ─────────────────────────────────────────────────────────

_find_options_cache = {}           # club → (when, options)


async def fetch_find_options():
    """The kinds of film there are to pick from (kept ten minutes: the genres are what's playing)."""
    hit = _find_options_cache.get(club())
    if hit is None or time.monotonic() - hit[0] > 600:
        hit = _find_options_cache[club()] = (time.monotonic(),
                                             await api.get('/api/internal/discover/options', group_id=club(), city=club_city()))
    return hit[1]


# ─── On older messages ────────────────────────────────────────────────────────
# Lists of films, and random picks, that went up before `/films`.

class FindPickSelect(discord.ui.DynamicItem[discord.ui.Select], template=r'find:pick(?::(?P<city>[a-z0-9-]+))?'):
    """"Pick a film" under a list: that film, for whoever picked it (in the city the list was for)."""
    def __init__(self, options=None, city=None):
        super().__init__(discord.ui.Select(custom_id=f'find:pick:{city}' if city else 'find:pick',
                                           placeholder='Pick a film for showtimes…',
                                           options=options or [discord.SelectOption(label='—', value='0')]))
        self.city = city

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(city=match['city'])

    async def callback(self, interaction: discord.Interaction):
        values = (interaction.data or {}).get('values') or ['']
        await menu.press(interaction, menu.to('film', f=values[0], p=f'c.{self.city}' if self.city else None), new=True)


class FindAlertButton(discord.ui.DynamicItem[discord.ui.Button], template=r'find:alert'):
    """Alert me under a list: saves the search, read off the card's own link."""
    def __init__(self):
        super().__init__(discord.ui.Button(label='Alert me', style=discord.ButtonStyle.secondary, custom_id='find:alert'))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls()

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        from urllib.parse import parse_qsl, urlparse
        embed = (interaction.message.embeds or [None])[0] if interaction.message else None
        params = dict(parse_qsl(urlparse(embed.url).query)) if embed and embed.url else {}
        try:
            said, after = await films.save_search(interaction, params)
        except Exception as e:
            await reply_failure(interaction, e, 'find alert')
            return
        await interaction.followup.send(said, ephemeral=True)
        await after()


class SpinButton(discord.ui.DynamicItem[discord.ui.Button],
                 template=r'sur:(?P<when>[a-z0-9]+):(?P<where>[^:]*):(?P<ex>[0-9,]*)(?::(?P<city>[a-z0-9-]+))?'):
    """Spin again under a random pick: another, for whoever pressed (never one that card has shown)."""
    def __init__(self, when, where, seen, city=None):
        tail = f':{city}' if city else ''
        super().__init__(discord.ui.Button(label='Spin again', style=discord.ButtonStyle.primary,
                                           custom_id=f"sur:{when}:{where}:{','.join(map(str, seen))}{tail}"))
        self.when, self.where, self.seen, self.city = when, where, list(seen), city

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['when'], match['where'], [int(x) for x in match['ex'].split(',') if x], match['city'])

    async def callback(self, interaction: discord.Interaction):
        where = self.where if self.where[:2] in ('t.', 'r.') else f'c.{self.city}' if self.city else ''
        await menu.press(interaction, films.spin_at(self.when if self.when in films.WHEN else 'tonight', where, '.'.join(map(str, self.seen))), new=True)


register(items=(FindPickSelect, FindAlertButton, SpinButton, WatchlistButton, WatchlistOffSelect))
