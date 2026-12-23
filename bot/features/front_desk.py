"""What the bot says in a club's channel by itself, besides the games: the message it keeps
pinned (what to do here, and buttons), what's on tonight, and milestones. Each is the club's
choice (Club settings → Discord). What and when is the backend's (pinned.py, club_news.py), handed
out with the games' posts, so games_loop calls keep_pinned() and show() here. Nothing pings anyone.

The pinned message's buttons all answer privately. If someone deletes it, it stays gone.
"""
from datetime import datetime, time, timedelta

import discord

import embeds
from .shared import SITE_URL, api, client, club_now, marked, register, reply_failure, send_once, where_args
from . import games, members, profile, servers, threads      # used at call time, so the order they load in doesn't matter

PIN_MESSAGES = 1 << 51           # Discord's permission for it, its own since 2026 (discord.py 2.6 has no name for it)
_shown = {}                      # club → what its pinned message says now, as far as this run of the bot knows
_no_pins = set()                 # clubs the backend has been told lack the permission
_said = {}                       # milestones sent, but not marked yet: post id → message id


# ─── The pinned message ───────────────────────────────────────────────────────

DESK = {'tonight': "What's on tonight", 'stubs': 'My stubs', 'board': 'Leaderboard'}


class DeskButton(discord.ui.DynamicItem[discord.ui.Button], template=r'desk:(?P<what>tonight|stubs|board)'):
    """A button on the pinned message: a command's answer, for whoever pressed it."""
    def __init__(self, what):
        super().__init__(discord.ui.Button(label=DESK[what], custom_id=f'desk:{what}',
                                           style=discord.ButtonStyle.primary if what == 'tonight' else discord.ButtonStyle.secondary))
        self.what = what

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['what'])

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        if self.what == 'stubs':
            await profile.send_history(interaction)
        elif self.what == 'board':
            await games.send_leaderboard(interaction, private=True)
        else:
            await send_tonight(interaction)


async def send_tonight(interaction):
    """Everything that's still to come tonight, midnight shows too."""
    now = club_now()
    end = datetime.combine((now - timedelta(hours=5)).date() + timedelta(days=1), time(5))
    try:
        week = await api.get('/api/internal/showtimes/by-day', **where_args(), start=now.isoformat(timespec='seconds'), end=end.isoformat(timespec='seconds'))
    except Exception as e:
        await reply_failure(interaction, e, "what's on tonight")
        return
    await interaction.followup.send(embed=embeds.schedule_embed(week, 'Tonight'), ephemeral=True)


def desk_view():
    view = discord.ui.View(timeout=None)
    for what in DESK:
        view.add_item(DeskButton(what))
    view.add_item(members.LetterboxdButton('connect', label='Add my Letterboxd'))
    view.add_item(discord.ui.Button(label='Open the site', url=SITE_URL))
    return view


def can_pin(channel):
    perms = channel.permissions_for(channel.guild.me)
    return bool(perms.value & PIN_MESSAGES or perms.administrator)


async def keep_pinned(group_id, channel, want):
    """Make the pinned message what the backend wants it to be: {on, message_id, channel_id, counts}, or None: nothing to do."""
    if not want:
        return

    async def tell(what, **where):
        await api.post('/api/internal/pin', {'group_id': group_id, 'what': what, **where})
    where = client.get_channel(int(want['channel_id'])) if want['message_id'] else None
    old = where.get_partial_message(int(want['message_id'])) if where is not None else None
    if not want['on']:
        if old is not None:
            await take_down(old)
        await tell('down')
        _shown.pop(group_id, None)
        return
    embed, says = embeds.desk_embed(channel, want['counts']), (channel.id, want['counts'])
    if old is not None and where.id == channel.id:
        if _shown.get(group_id) != says:                     # (once a run too, for when the bot's words or buttons change)
            try:
                await old.edit(embed=embed, view=desk_view())
            except discord.NotFound:
                await tell('gone')
                return
            _shown[group_id] = says
        return
    if not can_pin(channel):
        if group_id not in _no_pins:                         # Club settings says so, and it goes up when that's fixed
            _no_pins.add(group_id)
            servers.wants_pins(group_id)
            await servers.report_club(group_id)
        return

    async def put_up():
        msg = await channel.send(embed=embed, view=desk_view(), allowed_mentions=threads.NO_PINGS)
        try:
            await msg.pin()
        except discord.HTTPException as e:                   # not allowed after all, or the channel has all the pins it can
            print(f'pinned message (club {group_id}): {e!r}')
            await msg.delete()
            return None
        return msg
    msg = await send_once(('pin', group_id), put_up)
    if msg is None:
        await tell('failed')
    else:
        await tell('up', message_id=str(msg.id), channel_id=str(channel.id))
        _shown[group_id] = says
    marked(('pin', group_id))
    if msg is not None and old is not None:                  # the bot's channel moved
        await take_down(old)
    if group_id in _no_pins:
        _no_pins.discard(group_id)
        await servers.report_club(group_id)


async def take_down(message):
    try:
        await message.delete()
    except (discord.NotFound, discord.Forbidden):            # gone already, or in a channel the bot can't see now
        pass


# ─── Tonight, and milestones ──────────────────────────────────────────────────

def tonight_view(shows):
    view = discord.ui.View(timeout=None)
    for s, label in zip(shows, embeds.im_in(shows)):
        if s['open']:
            view.add_item(threads.ThreadRsvpButton('going', s['showtime_id'], label=label))
    return view


async def show(channel, posts):
    """Put up (or bring up to date) what games_loop was handed: [{id, kind: tonight | news, …}]."""
    news = [p for p in posts if p['kind'] == 'news']
    fresh = [p for p in news if p['id'] not in _said]
    if fresh:
        msg = await channel.send(embeds.news_message(fresh), allowed_mentions=threads.NO_PINGS)
        _said.update({p['id']: msg.id for p in fresh})
    for p in news:
        await api.post('/api/internal/games/posted', {'post_id': p['id'], 'message_id': str(_said[p['id']])})
        _said.pop(p['id'])
    for p in posts:
        if p['kind'] == 'tonight':
            await show_tonight(channel, p)


async def show_tonight(channel, post):
    embed, view, key = embeds.tonight_embed(post['shows']), tonight_view(post['shows']), ('game', post['id'])
    if post.get('edit'):
        try:
            await channel.get_partial_message(int(post['edit'])).edit(embed=embed, view=view)
            up, shown = post['edit'], post['shown']
        except discord.NotFound:
            up, shown = None, post['shown']                  # someone deleted it: leave it at that
    else:
        async def send():
            return (await channel.send(embed=embed, view=view, allowed_mentions=threads.NO_PINGS)).id, post['shown']
        up, shown = await send_once(key, send)
    await api.post('/api/internal/games/posted', {'post_id': post['id'], 'message_id': up and str(up), 'shown': shown})
    marked(key)


register(items=(DeskButton,))
