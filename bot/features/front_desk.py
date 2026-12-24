"""/cinemabot: the main things the bot does, a button each, for whoever asks (only they see it).

And what the bot says in a club's channel by itself, besides the games: what's on tonight,
milestones, and the month's card on the 1st. Each is the club's choice (Club settings → Discord). What and when is the backend's
(club_news.py), handed out with the games' posts, so games_loop calls show() here. Nothing pings anyone.
"""
import io
from datetime import datetime, time, timedelta

import discord

import embeds
import wording
from .shared import NOT_CONNECTED_MSG, SITE_URL, api, channel_for, client, club, club_now, counts_posts, marked, register, reply_failure, send_once, where_args
from . import games, menu, polls, profile, schedule, threads      # used at call time, so the order they load in doesn't matter

_said = {}                       # milestones sent, but not marked yet: post id → message id


# ─── /cinemabot ───────────────────────────────────────────────────────────────

DESK = {'tonight': ("What's on tonight", 0), 'foryou': ('For you', 0), 'watchlist': ('My watchlist', 0),
        'stubs': ('My stubs', 1), 'board': ('Leaderboard', 1), 'letterboxd': ('My Letterboxd', 1),
        'map': ('Our theatres', 2), 'play': ('Games', 2), 'polls': ('Polls', 2)}         # what each button says, and its row


class DeskButton(discord.ui.DynamicItem[discord.ui.Button], template=rf"desk:(?P<what>{'|'.join(DESK)})"):
    """A button on it: a command's answer, for whoever pressed it."""
    def __init__(self, what, row=None):
        label, own = DESK[what]
        row = own if row is None else row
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
               'letterboxd': profile.send_letterboxd, 'map': send_map, 'play': games.send_play}[self.what](interaction)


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


def _file(picture, name, words):
    """A picture to attach; `words`: what's on it, for people who can't see it."""
    return discord.File(io.BytesIO(picture), filename=f'{name}.png', description=words[:1000]) if picture else None


async def send_map(interaction):
    """The club's theatres, by who goes, and who holds each one's key."""
    try:
        keys = await api.get('/api/internal/keys', group_id=club())
    except Exception as e:
        await reply_failure(interaction, e, 'the map')
        return
    words = embeds.keys_text(keys)
    file = _file(await api.picture('/api/internal/pictures/map', group_id=club()), 'theatres', words)
    embed = discord.Embed(title='Our theatres', url=f'{SITE_URL}/theatres', colour=embeds.AMBER, description=words)
    if file:
        embed.set_image(url=f'attachment://{file.filename}')
    await interaction.followup.send(embed=embed, ephemeral=True, **({'file': file} if file else {}))


@menu.screen(menu.HOME, anywhere=True)
async def home(m):
    """The start: a button each for the main things. The ones that aren't screens yet answer in a message of their own."""
    if club() is None and not m.dm:                          # a server with no club: what works there, and how to connect it
        return menu.Card(discord.Embed(title='CinemaBot', colour=embeds.AMBER, description=NOT_CONNECTED_MSG),
                         [[menu.button('Help', menu.to('help'))]], site=('Open the site', SITE_URL))
    desk = [[DeskButton(what) for what, (_, row) in DESK.items() if row == n] for n in range(3)]
    last = [menu.button('Help', menu.to('help'))] + ([] if m.dm else [menu.button('Where answers start', menu.to('starts'))])
    return menu.Card(embeds.desk_embed(channel_for(club()) if counts_posts() else None), [*desk, last], site=('Open the site', SITE_URL))


@menu.command('cinemabot', "Start here: tonight, picks for you, your stubs, the leaderboard, theatres, games and polls")
async def cinemabot(interaction: discord.Interaction):
    await menu.open(interaction, menu.HOME)


# ─── Tonight, and milestones ──────────────────────────────────────────────────

def tonight_view(shows):
    view = discord.ui.View(timeout=None)
    for s, label in zip(shows, embeds.im_in(shows)):
        if s['open']:
            view.add_item(threads.ThreadRsvpButton('going', s['showtime_id'], label=label))
    return view


async def show(channel, posts):
    """Put up (or bring up to date) what games_loop was handed: [{id, kind: tonight | news | recap, …}].
    One that fails is tried again in a minute, and doesn't hold up the others."""
    news = [p for p in posts if p['kind'] == 'news']
    todo = [(show_news, news)] if news else []
    todo += [({'tonight': show_tonight, 'recap': show_recap}[p['kind']], p) for p in posts if p['kind'] != 'news']
    for put_up, what in todo:
        try:
            await put_up(channel, what)
        except Exception as e:
            print(f'front_desk: {put_up.__name__} (club {club()}) failed: {e!r}')


async def send_pictures(channel, files, words, over):
    """Send pictures, with a line `over` them. Without any, or where Discord won't take
    them (the bot may not attach files there), just the words."""
    if files:
        try:
            return await channel.send(over, files=files, allowed_mentions=threads.NO_PINGS)
        except discord.HTTPException as e:
            if e.status >= 500:                                       # Discord's own trouble: it may have gone up
                raise
            print(f"front_desk: Discord wouldn't take a picture (club {club()}): {e!r}")
    return await channel.send(words, allowed_mentions=threads.NO_PINGS)


async def show_news(channel, news):
    """Milestones and keys, all in one message; a key brings the map around its theatre."""
    fresh = [p for p in news if p['id'] not in _said]
    if fresh:
        words, key = embeds.news_message(fresh), next((p['slug'] for p in fresh if p['what'] == 'key'), None)
        file = key and _file(await api.picture('/api/internal/pictures/map', group_id=club(), key=key), 'map', words)
        msg = await send_pictures(channel, [file] if file else [], words, words)
        _said.update({p['id']: msg.id for p in fresh})
    for p in news:
        await api.post('/api/internal/games/posted', {'post_id': p['id'], 'message_id': str(_said[p['id']])})
        _said.pop(p['id'])


async def show_recap(channel, post):
    """The month's card, and the year's with December's: the pictures, under a sentence each, or their words if one can't be had."""
    async def send():
        cards = post['cards']
        pictures = [await api.picture('/api/internal/pictures/card', group_id=club(), period=c['period']) for c in cards]
        files = [_file(p, c['period'], embeds.recap_text(c)) for p, c in zip(pictures, cards)] if all(pictures) else []
        return await send_pictures(channel, files, '\n\n'.join(embeds.recap_text(c) for c in cards)[:2000],
                                   '\n'.join(wording.month(c) for c in cards)[:2000])
    key = ('game', post['id'])
    msg = await send_once(key, send)
    await api.post('/api/internal/games/posted', {'post_id': post['id'], 'message_id': str(msg.id)})
    marked(key)


async def show_tonight(channel, post):
    said, line = wording.tonight(post['shows'], post.get('said'))
    embed, view, key = embeds.tonight_embed(post['shows'], line), tonight_view(post['shows']), ('game', post['id'])
    now_up = {**post['shown'], 'line': said}
    if post.get('edit'):
        channel = client.get_channel(int(post['channel_id'] or 0)) or channel        # where it went up: the bot may have moved since
        try:
            await channel.get_partial_message(int(post['edit'])).edit(embed=embed, view=view)
            up, shown = post['edit'], now_up
        except discord.NotFound:
            up, shown = None, now_up                         # someone deleted it: leave it at that
    else:
        async def send():
            return (await channel.send(embed=embed, view=view, allowed_mentions=threads.NO_PINGS)).id, now_up
        up, shown = await send_once(key, send)
    await api.post('/api/internal/games/posted', {'post_id': post['id'], 'message_id': up and str(up), 'shown': shown, 'channel_id': str(channel.id)})
    marked(key)


register(items=(DeskButton,))
