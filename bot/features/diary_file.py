"""Somebody's whole Letterboxd history, from the file Letterboxd gives its members. They send it to the bot in a DM (or
bring it in on the site), and the backend reads it (letterboxd_export.py). How to get it, what's in and taking it out
again are under Letterboxd in /profile (members.py).

What comes of it is only ever said to them. One that's dropped in a channel isn't read: it's everything they've logged,
where everybody can download it, so they're told that in a DM, with a button to never hear it again. If they don't take DMs, nothing's said.
"""
import re
import types

import discord

import embeds
import people_embeds
from api import ApiError
from .shared import NO_CLUB_MSG, SITE_URL, api, api_failure, club_for_guild, discord_identity
from . import chat, menu      # used at call time, so the order they load in doesn't matter

EXPORT = '/api/internal/letterboxd/export'
PAGE = 'https://letterboxd.com/settings/data/'
A_FILE = re.compile(r'\.(?:zip|csv)$', re.I)
THE_ZIP = re.compile(r'^letterboxd\b.*\.zip$', re.I)         # as Letterboxd names it
READING = 180                                               # seconds: ten years of films, on a small computer
AT_ONCE = 6                                                 # files in one message (the zip has six lists we read)
HOW = ("On Letterboxd, go to Settings, Import & Export, Export your data, then send me the zip it gives you, just as it is.")
NOT_THAT = f"I can only read one kind of file here: your history from Letterboxd. {HOW}"
IN_PUBLIC = ("That zip in {channel} is your whole Letterboxd history, and everybody there can download it. I haven't read it. "
             "If it was meant for me, send it here instead, and delete the one there.")

DROPPED = '/api/internal/letterboxd/dropped'


def buttons(s):
    """The row for it under Letterboxd in /profile (`s`: the backend's letterboxd.status)."""
    row = [menu.link('Get your Letterboxd file', PAGE)]
    if s['history']['on'] or s['watchlist']['on']:
        row.append(menu.button('Remove what I brought in', menu.to('lb-file-off')))
    return row


@menu.action('lb-file-off', slow=True)
async def take_it_out(m):
    await api.delete(EXPORT, m.who, timeout=READING)
    m.say('Removed. Your check-ins, films posted in Discord and what your diary feed has are still there.')
    return menu.to('letterboxd')


async def handed_in(message):
    """A file in a DM: bring it in, and say what came of it. Returns whether that was what the message was for."""
    if message.guild or not message.attachments:
        return False
    files = [a for a in message.attachments if A_FILE.search(a.filename or '')][:AT_ONCE]
    if not files:                                           # (a picture is for the chat, if it's for anything)
        other = not chat.bot_called_out(message) and any(not (a.content_type or '').startswith('image/') for a in message.attachments)
        if other:
            await message.reply(NOT_THAT, mention_author=False)
        return other
    who, said = discord_identity(types.SimpleNamespace(user=message.author, guild_id=None)), []
    try:
        async with message.channel.typing():
            for a in files:
                got = (await api.post(EXPORT, {**who, 'url': a.url, 'name': a.filename}, timeout=READING))['said']
                said += [line for line in got if line not in said]
    except Exception as e:
        if not isinstance(e, ApiError):
            print(f'a Letterboxd file: {type(e).__name__}')  # (never which, or whose)
        said.append(NO_CLUB_MSG if isinstance(e, ApiError) and 'no_club' in (e.body or '') else api_failure(e))
        await message.reply('\n\n'.join(said), mention_author=False)
        return True
    view = discord.ui.View(timeout=None)
    view.add_item(menu.button('Remove what I brought in', menu.to('lb-file-off')))
    view.add_item(menu.link('Your stubs', f'{SITE_URL}/me?tab=stubs'))
    await message.reply(embed=people_embeds.brought_in_embed(said), view=view, mention_author=False)
    return True


async def dropped(message):
    """One in a channel of a club's server: whoever dropped it hears why nothing came of it, once a month at most, until they've had enough."""
    if not message.guild or not club_for_guild(message.guild.id) or not any(THE_ZIP.match(a.filename or '') for a in message.attachments):
        return
    try:
        if (await api.post(DROPPED, {'discord_user_id': str(message.author.id)}))['tell']:
            await message.author.send(IN_PUBLIC.format(channel=message.channel.mention), view=menu.view_of([[_enough(True)]]))
    except discord.HTTPException:                           # they don't take DMs from here
        pass
    except Exception as e:                                  # (not known whether they've had enough: then it's not said)
        print(f'a Letterboxd file in a channel: {type(e).__name__}')


def _enough(quiet):
    return menu.button("Don't tell me again" if quiet else 'Tell me after all', menu.to('zip-quiet', off='1' if quiet else ''))


@menu.screen('zip-quiet', anywhere=True)
async def zip_quiet(m, off=''):
    """The button under that message, and the way back."""
    await api.post(DROPPED, {'discord_user_id': m.uid, 'quiet': bool(off)})
    return menu.Card(discord.Embed(colour=embeds.AMBER, description=(
        "I won't message you about a Letterboxd zip in a channel again." if off else "If you put a Letterboxd zip in a channel, I'll tell you it's public.")),
        [[_enough(not off)]])
