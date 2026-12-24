"""The club: /club, /help, where the bot's answers start, and who's in the server
(joins, leaves, the sync with the site).
"""

import discord
from discord.ext import tasks
import embeds
from .shared import (DEFAULT_GROUP_ID, SITE_URL, api, backend_ready, client, club, club_for_guild, connected_clubs,
                     is_home_guild, movies_channel, refresh_servers, register, reply_failure)
from . import front_desk, menu      # used at call time, so the order they load in doesn't matter


@menu.command('help', 'A quick guide to the club bot’s commands')
async def help_cmd(interaction: discord.Interaction):
    await menu.open(interaction, 'help')


@menu.screen('help', anywhere=True)
async def help_screen(m):
    return menu.Card(embeds.help_embed(admin=m.manages))


# ─── Where answers start ──────────────────────────────────────────────────────

@menu.screen('starts')
async def starts(m):
    """The club's choice for each kind of answer; the same eight as Club settings → Discord."""
    if m.dm:
        raise menu.Sorry("This is each server's own. Open it in your club's server.")
    now = await api.get('/api/internal/showing', **m.who, is_admin='1' if m.manages else None)
    channel = [k['key'] for k in now['kinds'] if now['show'][k['key']] == 'channel']
    rows = [menu.pick('Starts in the channel: tick any', [(k['label'], k['key'], k['about']) for k in now['kinds']],
                      menu.to('start'), chosen=channel, least=0, most=len(now['kinds']))] if now['may'] else []
    return menu.Card(embeds.starts_embed(now), rows, site=('The same on the site', f'{SITE_URL}/club?tab=settings#club-settings-answers')
                     if now['may'] else None)


@menu.action('start')
async def start(m):
    """What's ticked starts in the channel, the rest with whoever asked."""
    kinds = [k['key'] for k in (await api.get('/api/internal/showing'))['kinds']]
    await api.post('/api/internal/showing', {**m.who, 'is_admin': m.manages,
                                             'show': {k: 'channel' if k in m.picked else 'me' for k in kinds}})
    await refresh_servers()                                  # the map carries it: it counts from the next answer
    m.say('Saved.')
    return menu.to('starts')


@client.tree.command(name='club', description="The club at a glance: members, theatres, this month's numbers")
async def club_cmd(interaction: discord.Interaction):
    await interaction.response.defer()
    try:
        c = await api.get('/api/internal/club', group_id=club())
    except Exception as e:
        await reply_failure(interaction, e, '/club', ephemeral=False)
        return
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(label='Club page', url=f'{SITE_URL}/club'))
    view.add_item(front_desk.DeskButton('board', row=0))              # the bot's own, for whoever presses it
    await interaction.followup.send(embed=embeds.club_embed(c), view=view)


# ─── Who's in the server ──────────────────────────────────────────────────────
# The site only ever names (or posts for) members who've linked Discord and are
# in a club's server, so it needs each connected server's list: the whole of
# it once the bot is ready and every half hour after (member_sync_loop), and
# joins/leaves as they happen. Until a server's first sync, the site posts
# nothing there.

def home_guild():
    return getattr(movies_channel(), 'guild', None)


async def sync_members():
    for group_id, guild_id in connected_clubs():
        guild = client.get_guild(guild_id) if guild_id else None
        if guild is None and group_id == DEFAULT_GROUP_ID:
            guild = home_guild()
        if guild is None:
            continue
        if not guild.chunked:                 # never send a partial list as the whole one
            try:
                await guild.chunk()
            except Exception as e:
                print(f'member sync: fetching members of {guild.id} failed: {e}')
                continue
        try:
            r = await api.post('/api/internal/discord/members', {
                'full': True, 'ids': [str(m.id) for m in guild.members if not m.bot],
                'guild_id': str(guild.id), 'home': group_id == DEFAULT_GROUP_ID})
            if r.get('joined') or r.get('left'):
                print(f"member sync: {r['members']} in {guild.id} (+{r['joined']} / -{r['left']})")
        except Exception as e:
            print(f'member sync for {guild.id} failed: {e}')


@tasks.loop(minutes=30)
async def member_sync_loop():
    await sync_members()


@member_sync_loop.before_loop
async def before_member_sync():
    await client.wait_until_ready()
    await backend_ready()


async def member_changed(member, key):
    if member.bot or club_for_guild(member.guild.id) is None:     # only connected servers
        return
    try:
        await api.post('/api/internal/discord/members', {key: [str(member.id)], 'guild_id': str(member.guild.id),
                                                         'home': is_home_guild(member.guild.id)})
    except Exception as e:                    # the half-hourly sync catches up
        print(f'member sync ({key}) failed: {e}')


@client.event
async def on_member_join(member):
    await member_changed(member, 'joined')


@client.event
async def on_member_remove(member):
    await member_changed(member, 'left')


register(loops=(member_sync_loop,))
