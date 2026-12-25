"""Servers: connecting a server to its club (/setup), the bot joining and
leaving servers, keeping the server map current, and which club a command is
for — its server's, or in DMs the one picked from a menu when you're in more
than one connected club.
"""

import time

import discord
from discord import app_commands
from discord.ext import tasks

import api as api_module
import club_embeds
import embeds
from .shared import (DEFAULT_GROUP_ID, UNREACHABLE_MSG, Unreached, _dm_last, api, backend_ready, client, club_for_guild,
                     connected_clubs, dm_clubs, enter, fetch_theatres, fetch_titles, is_home_guild, movies_channel,
                     no_club_words, refresh_servers, register, tell, use_club)

from . import commands, menu, posting, shared, stubs     # used at call time, so the order they load in doesn't matter

NO_CLUB_COMMANDS = {'help', 'setup'}            # never about a club: no menu in DMs
# What the bot needs in its channel (Discord's names for them, as Server Settings shows them).
NEEDED = (('view_channel', 'View Channel'), ('send_messages', 'Send Messages'), ('embed_links', 'Embed Links'),
          ('attach_files', 'Attach Files'), ('add_reactions', 'Add Reactions'),
          ('read_message_history', 'Read Message History'), ('manage_webhooks', 'Manage Webhooks'),
          ('create_public_threads', 'Create Public Threads'), ('send_messages_in_threads', 'Send Messages in Threads'))

SLOW_ARRIVAL = 1.5                               # seconds: an interaction this late to reach the bot is logged


class ClubPicker(discord.ui.View):
    """"Which club is this for?" — in DMs, for members in more than one
    connected club. Picking runs the command for that club."""
    def __init__(self, clubs, command, namespace, owner_id):
        super().__init__(timeout=120)
        self.command, self.namespace, self.owner_id = command, namespace, owner_id
        self.select = discord.ui.Select(placeholder='Which club is this for?',
                                        options=[discord.SelectOption(label=c['name'][:100], value=str(c['id']))
                                                 for c in clubs[:25]])
        self.select.callback = self.picked
        self.add_item(self.select)

    async def picked(self, interaction: discord.Interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("That menu isn't yours.", ephemeral=True)
            return
        group_id = int(self.select.values[0])
        _dm_last[interaction.user.id] = (group_id, time.monotonic())
        use_club(group_id)
        self.stop()
        try:
            await self.command._invoke_with_namespace(interaction, self.namespace)
        except Exception as e:
            print(f'club picker: /{self.command.qualified_name} failed: {e}')
            await tell(interaction, "Something went wrong running that command. Try again in a bit.")


async def interaction_check(interaction: discord.Interaction) -> bool:
    """Before every command (and its autocomplete): which club it's for. In a
    server, its club — or, not connected, only the commands that open a menu
    (each screen says for itself where it works). In DMs, your one connected
    club, or a menu when you're in several; in none, it's as in a server that
    isn't connected."""
    name = (interaction.data or {}).get('name')
    is_command = interaction.type is discord.InteractionType.application_command
    if interaction.type is discord.InteractionType.autocomplete:
        api_module.quick.set(True)                   # 3 seconds and no extensions: cached answers (api.py)
    sent = getattr(interaction, 'created_at', None)
    late = (discord.utils.utcnow() - sent).total_seconds() if sent else 0
    if late > SLOW_ARRIVAL:
        print(f'slow interaction: /{name} ({interaction.type.name}) reached the bot {late:.1f}s after it was sent')
    if is_command:
        typed = commands.typed_name(interaction)
        commands.count(typed)
        if not commands.exists(typed):               # gone: no club needed to say where it went (on_tree_error)
            return True
    if not interaction.guild_id and name in NO_CLUB_COMMANDS:
        return True
    try:
        clubs = [] if interaction.guild_id else [c for c in await dm_clubs(interaction.user.id) if c['server']]
        await enter(interaction)
    except Unreached:
        if is_command:
            await interaction.response.send_message(UNREACHABLE_MSG, ephemeral=True)
        return False
    if len(clubs) > 1 and is_command:                # autocomplete can't ask: the last pick (dm_club) decides
        await interaction.response.send_message(
            'Which club is this for?', view=ClubPicker(clubs, interaction.command, interaction.namespace, interaction.user.id))
        return False
    if shared.club() is None and name not in menu.COMMANDS:
        if is_command:
            await interaction.response.send_message(no_club_words(interaction), ephemeral=True)
        return False
    return True


client.tree.interaction_check = interaction_check


def missing_permissions(channel):
    """What the bot can't do in this channel (Discord's names)."""
    me = getattr(getattr(channel, 'guild', None), 'me', None)
    if channel is None or me is None:
        return []
    perms = channel.permissions_for(me)
    return [label for attr, label in NEEDED if not getattr(perms, attr, False)]


# ─── /setup ───────────────────────────────────────────────────────────────────
# Connecting this server to its club, where the bot posts in it, and Club settings and the AI
# models (admin.py) from the same place. Changing any of it takes Manage Server: the backend checks.

@menu.command('setup', 'Connect this server to your club, or see where I post and move me (server admins)')
@app_commands.describe(code='The code from Club settings → Discord server on the site (only to connect it)')
@app_commands.default_permissions(manage_guild=True)
@app_commands.guild_only()
async def setup_cmd(interaction: discord.Interaction, code: str = None):
    if code:
        await menu.press(interaction, menu.fit('connect', 'code', code=code.strip()), new=True)
    else:
        await menu.open(interaction, 'setup')


def _here(m):
    """The channel they're in; in a thread, the one it's in."""
    channel = m.interaction.channel
    return getattr(channel, 'parent', None) or channel


@menu.screen('setup', anywhere=True)
async def connection(m, new=''):
    """Which club this server's connected to, and where the bot posts in it."""
    if m.dm:
        raise menu.Sorry('This is about a Discord server. Open it in yours.')
    s = await api.get(f'/api/internal/servers/{m.interaction.guild_id}')
    if not s['club']:
        return menu.Card(club_embeds.connection_embed(None, None, []), [[menu.button('Enter a code', menu.to('setup-code'), 'main')]] if m.manages else [],
                         site=('Club settings on the site', club_embeds.SERVER_URL))
    there, here = client.get_channel(int(s['channel_id'] or 0)), _here(m)
    if there is None and str(here.id) == s['channel_id']:
        there = here
    missing = missing_permissions(there)
    m.later(lambda: _report(m.interaction.guild_id, m.interaction.guild, there, missing, looking=m.uid))      # so Club settings on the site says the same
    return menu.Card(club_embeds.connection_embed(s['club'], there.mention if there else None, missing, new), [[
        *([menu.button(f'Move me to #{here.name}'[:80], menu.to('move-here'))] if m.manages and (there is None or here.id != there.id) else []),
        menu.button('Club settings', menu.to('club-settings')),
        *([menu.button('AI models', menu.to('ai'))] if m.manages and is_home_guild(m.interaction.guild_id) else [])]],
        site=('Disconnect it, on the site', club_embeds.SERVER_URL))


@menu.form('setup-code', 'Connect this server', [menu.Field('code', 'The code from Club settings, Discord server', 'It works once, for 30 minutes.', max=20)], anywhere=True)
async def setup_code(m, code):
    return await _connect(m, code)


@menu.action('connect', anywhere=True)
async def connect(m, code=''):
    return await _connect(m, code)


async def _connect(m, code):
    """Connect this server to the code's club, posting in this channel; back to /setup, however it went."""
    try:
        await _set_up(m, code)
    except Exception as e:
        m.say(shared.api_failure(e))
        return 'setup'
    m.say('Connected.')
    return menu.to('setup', new=True)


@menu.screen('move-here', parent='setup')
async def move_here(m):
    """One press away from moving everything it posts: ask."""
    now = (shared._servers.get(m.interaction.guild_id) or {}).get('channel_id')
    there, here = client.get_channel(now) if now else None, _here(m)
    if now == here.id:
        return menu.to('setup')
    return menu.Card(text=f"I post in {there.mention if there else 'another channel'} now. Post in {here.mention} instead?",
                     rows=[[menu.button('Move here', menu.to('moved'), 'main')]])


@menu.action('moved')
async def moved(m):
    await _set_up(m)
    m.say('Moved.')
    return menu.to('setup')


async def _set_up(m, code=None):
    """Connect this server with a code, or move the bot to this channel."""
    channel, guild = _here(m), m.interaction.guild
    await api.post('/api/internal/servers/setup', {
        'guild_id': str(m.interaction.guild_id), 'guild_name': getattr(guild, 'name', None), 'channel_id': str(channel.id),
        'channel_name': getattr(channel, 'name', None), 'can_manage': m.manages, 'code': code})
    await refresh_servers()
    use_club(club_for_guild(m.interaction.guild_id))


async def _report(guild_id, guild, channel, missing, looking=None):
    """Tell the backend what the bot sees; DM whoever connected the server
    when something new is missing (unless it's them `looking` at it now)."""
    try:
        r = await api.post(f'/api/internal/servers/{guild_id}/report', {
            'name': getattr(guild, 'name', None), 'channel_name': getattr(channel, 'name', None),
            'missing': missing, 'member_count': getattr(guild, 'member_count', None)})
    except Exception as e:
        print(f'servers: report for {guild_id} failed: {e}')
        return
    admin = r.get('notify_discord_user_id')
    if admin and missing and admin != looking:
        try:
            user = client.get_user(int(admin)) or await client.fetch_user(int(admin))
            await menu.dm(user, None, embeds.missing_permissions_embed(getattr(guild, 'name', 'your server'), channel, missing), about='server')
        except Exception as e:
            print(f'servers: permissions DM failed: {e}')


async def report_club(group_id):
    """Report a club's server now (e.g. threads just hit a missing permission)."""
    for guild_id, s in list(shared._servers.items()):
        if s['group_id'] == group_id:
            channel = client.get_channel(s['channel_id']) if s['channel_id'] else None
            await _report(guild_id, client.get_guild(guild_id), channel, missing_permissions(channel))


@tasks.loop(minutes=2)
async def map_loop():
    """Keep the map current: a club's choices on the site (where answers start, films
    people post) are the bot's within a couple of minutes."""
    await refresh_servers()
    await posting.load_kinds()


@tasks.loop(minutes=30)
async def servers_loop():
    """Tell the backend what the bot sees in each server."""
    for guild_id, s in list(shared._servers.items()):
        guild = client.get_guild(guild_id)
        channel = client.get_channel(s['channel_id']) if s['channel_id'] else None
        if guild is not None:
            await _report(guild_id, guild, channel, missing_permissions(channel))


@servers_loop.before_loop
async def before_servers():
    await client.wait_until_ready()
    await map_loop()                                  # (the map first: there's nothing to report without it)


@map_loop.before_loop
async def before_map():
    await client.wait_until_ready()


@tasks.loop(minutes=4)
async def warm_loop():
    """Keep what the first autocompletes ask for (each club's theatres and
    areas, the month's films, Find's kinds) cached in the bot, and the
    backend awake, so a command after a quiet spell answers as quickly as the next one."""
    from .games import fetch_years                       # Higher or lower's
    from .schedule import fetch_find_options             # Find's kinds: a month's genres, the slowest to build
    api_module.quick.set(True)
    for group_id, _ in connected_clubs():
        use_club(group_id)
        for fetch in (fetch_theatres, lambda: fetch_titles(30), fetch_find_options, fetch_years):
            try:
                await fetch()
            except Exception as e:
                print(f'warm: club {group_id}: {e!r}')


@warm_loop.before_loop
async def before_warm():
    await client.wait_until_ready()
    await backend_ready()


@client.event
async def on_ready():
    """Register the home server (the bot's own, from its settings) and load the map."""
    await backend_ready()
    channel = movies_channel()
    home = {'guild_id': str(channel.guild.id), 'channel_id': str(channel.id), 'name': channel.guild.name,
            'channel_name': getattr(channel, 'name', None)} if channel is not None else {}
    try:
        await api.post('/api/internal/servers/hello', {'application_id': str(client.application_id or ''), 'home': home})
    except Exception as e:
        print(f'servers: hello failed: {e}')
    await refresh_servers()
    stubs.listening_again()
    print(f'Logged in as {client.user} — home channel {getattr(channel, "id", None)}, '
          f'club {DEFAULT_GROUP_ID}; {len(client.guilds)} server(s)')


@client.event
async def on_guild_join(guild):
    try:
        await api.post(f'/api/internal/servers/{guild.id}/joined', {'name': guild.name})
    except Exception as e:
        print(f'servers: joined {guild.id} failed: {e}')
    channel = guild.system_channel
    if channel is not None and channel.permissions_for(guild.me).send_messages:
        try:
            await channel.send(embed=embeds.joined_server_embed())
        except Exception:
            pass


@client.event
async def on_guild_remove(guild):
    try:
        await api.post(f'/api/internal/servers/{guild.id}/left', {})
    except Exception as e:
        print(f'servers: left {guild.id} failed: {e}')
    await refresh_servers()


register(loops=(map_loop, servers_loop, warm_loop))
