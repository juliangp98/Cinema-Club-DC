"""/cinemabot: the main things the bot does, a button each, for whoever asks (only they see it).

And what the bot says in a club's channel by itself, besides the games: what's on tonight,
milestones, somebody's new stats, and the month's card on the 1st. Each is the club's choice (Club settings → What the bot posts). What and when is the backend's
(club_news.py), handed out with the games' posts, so games_loop calls show() here. Nothing pings anyone.
"""
import io

import discord

import embeds
import people_embeds
import wording
from .shared import (NOT_MEMBER_MSG, PUBLIC, SITE_URL, api, channel_for, client, club, counts_posts, is_out, known_as, marked, no_club_words, register,
                     send_once)
from . import menu, threads      # used at call time, so the order they load in doesn't matter

_said = {}                       # milestones sent, but not marked yet: post id → message id


# ─── /cinemabot ───────────────────────────────────────────────────────────────

SCREENS = {'tonight': 'on?w=tonight', 'foryou': 'foryou', 'watchlist': 'watchlist', 'stubs': 'stubs', 'letterboxd': 'letterboxd',
           'board': 'leaderboard', 'map': 'keys', 'play': 'play', 'polls': 'polls'}      # what the buttons on menus from before open


class DeskButton(discord.ui.DynamicItem[discord.ui.Button], template=rf"desk:(?P<what>{'|'.join(SCREENS)})"):
    """A button on a menu from before everything on it was a screen."""
    def __init__(self, what):
        super().__init__(discord.ui.Button(label='…', custom_id=f'desk:{what}'))
        self.what = what

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['what'])

    async def callback(self, interaction: discord.Interaction):
        await menu.press(interaction, SCREENS[self.what], new=True)


def _file(picture, name, words):
    """A picture to attach; `words`: what's on it, for people who can't see it."""
    return discord.File(io.BytesIO(picture), filename=f'{name}.png', description=words[:1000]) if picture else None


@menu.screen(menu.HOME, anywhere=True)
async def home(m):
    """The start: a button each for the main things."""
    tonight, films, help_ = menu.button("What's on tonight", SCREENS['tonight'], 'main'), menu.button('Films', menu.to('films')), menu.button('Help', menu.to('help'))
    out = await is_out(m.interaction)
    if club() is None or out:                                # a server with no club, a DM from somebody in none, or not in this one: what works, and what to do
        return menu.Card(discord.Embed(title='CinemaBot', colour=embeds.AMBER, description=NOT_MEMBER_MSG if out else no_club_words(m.interaction)),
                         [[tonight, films, help_]], site=('Open the site', SITE_URL))
    return menu.Card(embeds.desk_embed(channel_for(club()) if counts_posts() else None), [
        [tonight, menu.button('For you', SCREENS['foryou']), films, menu.button('My plans', menu.to('plans'))],
        [menu.button('My stubs', menu.to('stubs')), menu.button('My watchlist', menu.to('watchlist')), menu.button('My profile', menu.to('profile'))],
        [menu.button('Leaderboard', menu.to('leaderboard')), menu.button('Our theatres', menu.to('keys')), menu.button('The club', menu.to('club')),
         menu.button('Games', menu.to('play')), menu.button('Polls', menu.to('polls'))],
        [help_]], site=('Open the site', SITE_URL))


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
    news = [p for p in posts if p['kind'] == 'news' and not p.get('gone')]
    todo = [(show_news, news)] if news else []
    todo += [(take_back, p) for p in posts if p.get('gone')]
    todo += [({'tonight': show_tonight, 'recap': show_recap}[p['kind']], p) for p in posts if p['kind'] != 'news']
    for put_up, what in todo:
        try:
            await put_up(channel, what)
        except Exception as e:
            print(f'front_desk: {put_up.__name__} (club {club()}) failed: {e!r}')


async def send_pictures(channel, files, words, over, nonce=None):
    """Send pictures, with a line `over` them. Without any, or where Discord won't take
    them (the bot may not attach files there), just the words."""
    if files:
        try:
            return await channel.send(over, files=files, allowed_mentions=threads.NO_PINGS, nonce=nonce)
        except discord.HTTPException as e:
            if e.status >= 500:                                       # Discord's own trouble: it may have gone up
                raise
            print(f"front_desk: Discord wouldn't take a picture (club {club()}): {e!r}")
    return await channel.send(words, allowed_mentions=threads.NO_PINGS, nonce=nonce)


async def _send_card(channel, cards, file=None, nonce=None):
    """Send a card or two in one message, the first with a picture of ours in it. Where Discord won't take that (the bot may not attach
    files there), without."""
    said = lambda *all_: {'embed': all_[0]} if len(all_) == 1 else {'embeds': list(all_)}
    if file:
        try:
            return await channel.send(**said(cards[0].copy().set_image(url=f'attachment://{file.filename}'), *cards[1:]), file=file, allowed_mentions=threads.NO_PINGS, nonce=nonce)
        except discord.HTTPException as e:
            if e.status >= 500:                                       # Discord's own trouble: it may have gone up
                raise
            print(f"front_desk: Discord wouldn't take a picture (club {club()}): {e!r}")
    return await channel.send(**said(*cards), allowed_mentions=threads.NO_PINGS, nonce=nonce)


async def show_news(channel, news):
    """Milestones and keys, and somebody's new stat, all in one message; a key brings the map around its theatre."""
    fresh = [p for p in news if p['id'] not in _said]
    if fresh:
        stats, marks = [p for p in fresh if p['what'] == 'stat'], [p for p in fresh if p['what'] != 'stat']
        cards, key = [embeds.milestones_embed(marks)] if marks else [], next((p['slug'] for p in marks if p['what'] == 'key'), None)
        file = key and _file(await api.picture('/api/internal/pictures/map', **PUBLIC, group_id=club(), key=key), 'map', '\n'.join(map(wording.milestone, marks)))
        msg = await _send_card(channel, cards + [people_embeds.stat_embed(p) for p in stats], file, known_as('news', *(p['id'] for p in fresh)))
        _said.update({p['id']: msg.id for p in fresh})
    for p in news:
        await api.post('/api/internal/games/posted', {'post_id': p['id'], 'message_id': str(_said[p['id']]), 'channel_id': str(channel.id)})
        _said.pop(p['id'])


async def take_back(channel, post):
    """Whoever this stat is about would rather it wasn't there: its message goes, or its card out of a message with others in it."""
    try:
        if post['alone']:
            await channel.get_partial_message(int(post['gone'])).delete()
        else:
            message = await channel.fetch_message(int(post['gone']))
            left = [e for i, e in enumerate(message.embeds) if i != post['at']]
            for e in left:                                               # a map of ours stays in its card, by its own name
                mine = next((a.filename for a in message.attachments if e.image and f'/{a.filename}' in (e.image.url or '')), None)
                if mine:
                    e.set_image(url=f'attachment://{mine}')
            await message.edit(embeds=left)
    except discord.HTTPException as e:
        if e.status >= 500 or e.status == 429:                           # Discord's own trouble: in a minute
            raise
        if not isinstance(e, discord.NotFound):                          # (that's somebody having deleted it already)
            print(f"front_desk: couldn't take message {post['gone']} down (club {club()}): {e!r}")
    await api.post('/api/internal/games/posted', {'post_id': post['id'], 'gone': True})


async def show_recap(channel, post):
    """The month's card, and with December's the year's and a line for everyone: the pictures, under a sentence each, or their words if one
    can't be had. The cards don't wait for everyone's: without its picture, that one's in words under them."""
    async def send():
        cards, everyone = post['cards'], post.get('everyone')
        ask = lambda what, **which: api.picture(f'/api/internal/pictures/{what}', **PUBLIC, group_id=club(), **which)
        pictures = [await ask('card', period=c['period']) for c in cards]
        files = [_file(p, c['period'], embeds.recap_text(c)) for p, c in zip(pictures, cards)] if all(pictures) else []
        over, words = '\n'.join(wording.month(c) for c in cards), '\n\n'.join(embeds.recap_text(c) for c in cards)
        if everyone:
            title, pages = everyone['title'], everyone['pages']
            lists = [await ask('everyone', period=everyone['period'], page=i + 1) for i in range(len(pages))] if files else []
            if lists and all(lists):
                files += [_file(p, f"{everyone['period']}-everyone{f'-{i + 1}' if i else ''}", embeds.everyone_text(title, rows, 1000)) for i, (p, rows) in enumerate(zip(lists, pages))]
                over += f'\n{wording.EVERYONE}'
            rows = [r for page in pages for r in page]
            if len(files) == len(cards):
                over += '\n\n' + embeds.everyone_text(title, rows, 1998 - len(over))
            words += '\n\n' + embeds.everyone_text(title, rows, 1998 - len(words))
        return await send_pictures(channel, files, words[:2000], over[:2000], known_as(*key))
    key = ('game', post['id'])
    msg = await send_once(key, send)
    await api.post('/api/internal/games/posted', {'post_id': post['id'], 'message_id': str(msg.id), 'channel_id': str(channel.id)})
    marked(key)


async def show_tonight(channel, post):
    said, line = wording.tonight(post['shows'], post.get('said'))
    embed, view, key = embeds.tonight_embed(post['shows'], line, post.get('posters')), tonight_view(post['shows']), ('game', post['id'])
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
            return (await channel.send(embed=embed, view=view, allowed_mentions=threads.NO_PINGS, nonce=known_as(*key))).id, now_up
        up, shown = await send_once(key, send)
    await api.post('/api/internal/games/posted', {'post_id': post['id'], 'message_id': up and str(up), 'shown': shown, 'channel_id': str(channel.id)})
    marked(key)


register(items=(DeskButton,))
