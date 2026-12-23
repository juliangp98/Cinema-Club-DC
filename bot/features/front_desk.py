"""/cinemabot: the main things the bot does, a button each, for whoever asks (only they see it).

And what the bot says in a club's channel by itself, besides the games: what's on tonight, and
milestones. Each is the club's choice (Club settings → Discord). What and when is the backend's
(club_news.py), handed out with the games' posts, so games_loop calls show() here. Nothing pings anyone.
"""
from datetime import datetime, time, timedelta

import discord

import embeds
from .shared import SITE_URL, api, channel_for, client, club, club_now, counts_posts, marked, register, reply_failure, send_once, where_args
from . import games, polls, profile, schedule, threads      # used at call time, so the order they load in doesn't matter

_said = {}                       # milestones sent, but not marked yet: post id → message id


# ─── /cinemabot ───────────────────────────────────────────────────────────────

DESK = {'tonight': ("What's on tonight", 0), 'foryou': ('For you', 0), 'watchlist': ('My watchlist', 0),
        'stubs': ('My stubs', 1), 'board': ('Leaderboard', 1), 'letterboxd': ('My Letterboxd', 1),
        'play': ('Games', 2), 'polls': ('Polls', 2)}         # what each button says, and its row


class DeskButton(discord.ui.DynamicItem[discord.ui.Button], template=rf"desk:(?P<what>{'|'.join(DESK)})"):
    """A button on it: a command's answer, for whoever pressed it."""
    def __init__(self, what):
        label, row = DESK[what]
        super().__init__(discord.ui.Button(label=label, custom_id=f'desk:{what}', row=row,
                                           style=discord.ButtonStyle.primary if what == 'tonight' else discord.ButtonStyle.secondary))
        self.what = what

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['what'])

    async def callback(self, interaction: discord.Interaction):
        if self.what == 'polls':
            await polls.poll_vote(interaction)               # (says it's thinking by itself)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        if self.what == 'board':
            await games.send_leaderboard(interaction, private=True)
            return
        await {'tonight': send_tonight, 'foryou': schedule.send_for_you, 'watchlist': profile.send_watchlist, 'stubs': profile.send_history,
               'letterboxd': profile.send_letterboxd, 'play': games.send_play}[self.what](interaction)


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
    view.add_item(discord.ui.Button(label='Open the site', url=SITE_URL, row=2))
    return view


@client.tree.command(name='cinemabot', description="Start here: tonight, picks for you, your stubs, the leaderboard, games and polls")
async def cinemabot(interaction: discord.Interaction):
    channel = channel_for(club()) if counts_posts() else None
    await interaction.response.send_message(embed=embeds.desk_embed(channel), view=desk_view(), ephemeral=True)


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
        channel = client.get_channel(int(post['channel_id'] or 0)) or channel        # where it went up: the bot may have moved since
        try:
            await channel.get_partial_message(int(post['edit'])).edit(embed=embed, view=view)
            up, shown = post['edit'], post['shown']
        except discord.NotFound:
            up, shown = None, post['shown']                  # someone deleted it: leave it at that
    else:
        async def send():
            return (await channel.send(embed=embed, view=view, allowed_mentions=threads.NO_PINGS)).id, post['shown']
        up, shown = await send_once(key, send)
    await api.post('/api/internal/games/posted', {'post_id': post['id'], 'message_id': up and str(up), 'shown': shown, 'channel_id': str(channel.id)})
    marked(key)


register(items=(DeskButton,))
