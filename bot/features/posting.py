"""Putting an answer in the channel: where each kind starts, and the one way to
post a card. Everything a menu can show in public goes through here.

    posting.start(interaction, 'films', picked=show)     'me' or 'channel'
    posting.label(interaction)                           what the button says; None: not here (a DM)
    up = await posting.post(interaction, key, card)      card: what channel.send takes (embed, content, view, file)
    await posting.take_down(interaction, channel_id, message_id)

The kinds and where they start are the club's choice (backend/showing.py; the
server map carries it). A card goes in the channel or thread where it was asked
for, sent as an ordinary message, signed small with who it's from (unless they
keep their name out of the channel), and pings nobody. The same card again within half an hour links to the first instead.
"""
import time
from types import SimpleNamespace

import discord

from wording import plain
from . import shared
from .shared import api, club_of

SAME_CARD = 30 * 60              # the same card in the same channel: linked to, not posted again
KEEP = 500                       # cards remembered (in memory: after a restart, a second one is just posted)
STARTS = {'always': 'channel', 'never': 'me'}
NO_PINGS = discord.AllowedMentions.none()

_kinds = {}                      # the eight: key → {label, about, start, own}, from the backend
_up = {}                         # (channel, club, key) → what's posted: message_id, url, by, name, at


async def load_kinds():
    """The eight kinds, once (with the server map)."""
    if not _kinds:
        try:
            _kinds.update({k['key']: k for k in (await api.get('/api/internal/showing'))['kinds']})
        except Exception as e:
            print(f'posting: kinds: {e}')


def club_start(kind, group_id):
    """Where a club has this kind start; the built-in place where it hasn't said (or there's no club: None)."""
    show = next((s['show'] for s in shared._servers.values() if group_id and s['group_id'] == group_id and s.get('show')), {})
    return show.get(kind) or (_kinds.get(kind) or {}).get('start') or 'me'


def start(interaction, kind, picked=None, own=None):
    """Where an answer starts: 'me' or 'channel'. In order: what they picked this
    time, their own Always or Never (`own`), the club's choice, the built-in. A
    DM is always just them, and so is anything not in the club's list."""
    if not getattr(interaction, 'guild_id', None):
        return 'me'
    if picked in ('me', 'channel'):
        return picked
    return STARTS.get(own) or club_start(kind, club_of(interaction))


def in_thread(interaction):
    return isinstance(getattr(interaction, 'channel', None), discord.Thread)


def label(interaction):
    """What the Post button says here, or None where there's nobody to post to."""
    if not getattr(interaction, 'guild_id', None):
        return None
    return 'Post in this thread' if in_thread(interaction) else 'Post it here'


def _key(interaction, key):
    return (getattr(interaction, 'channel_id', None) or getattr(getattr(interaction, 'channel', None), 'id', None),
            club_of(interaction), key)


def is_up(interaction, key):
    """This card, if it went up here within the half hour."""
    got = _up.get(_key(interaction, key))
    return got if got and got.url and time.monotonic() - got.at < SAME_CARD else None


def signed(card, name):
    """The card with who it's from, small: under the embed, or as a last line. No name (they keep it out of the channel): as it is."""
    card = dict(card)
    if not name:
        return card
    embed = card.get('embed')
    if embed is not None:
        embed = embed.copy()
        said = embed.footer.text if embed.footer else None
        embed.set_footer(text=f'{said} · From {name}' if said else f'From {name}')
        card['embed'] = embed
    else:
        card['content'] = f"{card.get('content') or ''}\n-# From {plain(name)}"
    return card


async def _still_there(interaction, message_id):
    try:
        await interaction.channel.fetch_message(message_id)
    except discord.NotFound:
        return False
    except Exception:
        pass                             # can't look: take it that it is
    return True


async def post(interaction, key, card, unsigned=False):
    """Post a card where it was asked for. Returns {url, message_id, channel_id, by,
    name, new}: `new` False when it's up already (here's the first); None while
    another press of the same button is posting it. `unsigned`: whoever's posting it keeps their name out of the channel."""
    at, now = _key(interaction, key), time.monotonic()
    first = _up.get(at)
    if first and now - first.at < SAME_CARD:
        if not first.url:
            return None
        if await _still_there(interaction, first.message_id):
            return SimpleNamespace(**{**vars(first), 'new': False})
    name = None if unsigned else getattr(interaction.user, 'display_name', None) or interaction.user.name
    mine = _up[at] = SimpleNamespace(channel_id=at[0], message_id=None, url=None, by=interaction.user.id, name=name, at=now)
    kw = {k: v for k, v in signed(card, name).items() if v is not None}
    try:
        try:
            msg = await interaction.channel.send(**kw, allowed_mentions=NO_PINGS)
        except (discord.Forbidden, AttributeError):          # it can answer in this channel, but not write in it
            if kw.get('file') is not None:
                kw['file'].reset()
            if getattr(interaction.response, 'type', None) is discord.InteractionResponseType.deferred_channel_message:
                await interaction.edit_original_response(content='One second…')      # or Discord would put it there: private, then drawn over
            msg = await interaction.followup.send(**kw, allowed_mentions=NO_PINGS, wait=True)
    except BaseException:
        _up.pop(at, None)
        raise
    mine.message_id, mine.url = msg.id, msg.jump_url
    while len(_up) > KEEP:
        _up.pop(next(iter(_up)))
    return SimpleNamespace(**vars(mine), new=True)


async def take_down(interaction, channel_id, message_id):
    """Delete a card its poster no longer wants there. An error in words, or None."""
    at = next((k for k, v in _up.items() if v.message_id == message_id), None)
    if at and _up[at].by != interaction.user.id:
        return 'Only whoever posted it can take it down.'
    here = interaction.channel if getattr(interaction.channel, 'id', None) == channel_id else shared.client.get_channel(channel_id)
    try:
        await here.get_partial_message(message_id).delete()
    except discord.NotFound:
        pass                             # gone already
    except Exception as e:
        print(f'posting: take down failed: {e!r}')
        return "I couldn't take it down. You can ask whoever runs the server to delete it."
    if at:
        _up.pop(at, None)
    return None
