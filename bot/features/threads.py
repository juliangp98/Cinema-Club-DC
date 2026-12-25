"""Screening discussions (threads mirrored with the site), and what members share:
from the site, or from Discord (going, who's in), where it's posted there and then.
"""

import asyncio
import json
import re
import time
import types
from datetime import datetime
import discord
from discord.ext import tasks
from api import ApiError
import embeds
import people_embeds
import play_embeds
from .shared import (DEFAULT_GROUP_ID, GONE_MSG, PUBLIC, READ_ONLY_MSG, SITE_URL, InItsClub, api, api_failure, channel_for, client, club, club_of, club_zone,
                     connected_clubs, discord_identity, dm_owner, known_as, marked, no_club_words, register, reply_failure, send_once, use_club)
from . import alerts, challenges, closest, games, menu, polls, posting, profile, servers, stubs, tournaments      # used at call time, so the order they load in doesn't matter


# ─── Screening discussion threads ─────────────────────────────────────────────
# Each screening's discussion can live in a thread in #movies, mirrored with
# the site. The thread hangs off a card post (with Going / Maybe buttons) and is
# created on the first comment from either side. Site comments are posted
# through a #movies webhook under the commenter's name; thread messages are
# saved as comments. The bot ignores its own webhook posts (no loops), and no
# ambient quotes are dropped into screening threads.

THREAD_ARCHIVE_MINUTES = 10080        # a week of quiet before Discord archives it
WEBHOOK_NAME = 'Cinema Club'
NEEDED_PERMS = ('Manage Webhooks, Create Public Threads, Send Messages in Threads, '
                'Read Message History')
_webhooks = {}                        # channel id → the bot's webhook there (one per club's channel)
_thread_ids = set()                   # linked thread ids in every connected server, as strings
_thread_ids_loaded = 0.0
_thread_locks = {}
_failed_posts = {}                    # site comment id -> failed attempts
_perm_warned = set()                  # clubs whose missing permissions were reported this run


class DiscussionUnavailable(Exception):
    pass


async def warn_permissions(err, group_id=None):
    """Say once (per run) that threads need permissions in a club's channel:
    the home server's to the bot's owner; another club's to whoever connected
    that server (servers.report_club, once per change)."""
    group_id = group_id or club()
    print(f'discussion threads (club {group_id}): missing permission: {err}')
    if group_id in _perm_warned:
        return
    _perm_warned.add(group_id)
    if group_id == DEFAULT_GROUP_ID:
        await dm_owner(embeds.owner_embed(f"Screening threads can't work in #movies yet. I need: {NEEDED_PERMS}. "
                                          "Turn them on in the channel's permissions, and I'll pick up where I left off."))
    else:
        await servers.report_club(group_id)


async def get_webhook(channel):
    """The bot's webhook in this channel (made the first time)."""
    if channel is None:
        raise DiscussionUnavailable('no channel')
    wh = _webhooks.get(channel.id)
    if wh is None:
        for found in await channel.webhooks():
            if found.name == WEBHOOK_NAME and found.user and found.user.id == client.user.id:
                wh = found
                break
        else:
            wh = await channel.create_webhook(name=WEBHOOK_NAME, reason='Mirror site discussions into screening threads')
        _webhooks[channel.id] = wh
    return wh


def _hook_name(name):
    """Webhook display names: 1–80 chars, and Discord rejects some words."""
    clean = re.sub(r'(?i)discord|clyde', '', name or '').strip()[:80]
    return clean or 'Cinema Club member'


async def refresh_thread_ids(force=False):
    global _thread_ids, _thread_ids_loaded
    if force or time.monotonic() - _thread_ids_loaded > 600:
        ids = set()
        for group_id, _ in connected_clubs():
            ids |= set(await api.get('/api/internal/discussion/threads', group_id=group_id))
        _thread_ids, _thread_ids_loaded = ids, time.monotonic()


def plans_row(plans):
    """Going buttons for the digest's "make plans" picks, in a menu."""
    label = lambda p: f"Going · {p['title']} {datetime.fromisoformat(p['start_time']).strftime('%a %-I:%M %p').replace(':00 ', ' ')}"
    return [im_in(p['showtime_id'], label(p)) for p in plans[:5]]


def on_the_site():
    """All of what the digest picks from: Discover, and the whole calendar."""
    return [menu.link('Discover', SITE_URL), menu.link('Calendar', f'{SITE_URL}/calendar')]


def digest_view(plans):
    """The buttons on a digest that's been sent: it stays, and the showing opens beside it."""
    return menu.view_of([plans_row(plans), on_the_site()], public=True)


def digest_rows(plans):
    """The same, as rows, for one that's sent by DM."""
    held = digest_view(plans).children
    return [[b for b in held if b.row == n] for n in (0, 1)]


def im_in(showtime_id, label):
    """Going, on a post in the channel. Opens the showing for whoever pressed, only for them, with a button to
    post it (it's posted at once only if that's what they or the club chose: films.go)."""
    return menu.button(label[:80], menu.to('go', s=showtime_id, a='g'), 'yes')


def thread_card_view(card):
    view = discord.ui.View(timeout=None)
    view.add_item(ThreadRsvpButton('going', card['showtime_id']))
    view.add_item(ThreadRsvpButton('maybe', card['showtime_id']))
    view.add_item(discord.ui.Button(label='Open on the site', url=f"{SITE_URL}{card['site_path']}"))
    return view


async def _fetch_thread(thread_id):
    thread = client.get_channel(int(thread_id))
    return thread if thread is not None else await client.fetch_channel(int(thread_id))


async def ensure_thread(showtime_id, group_id=None):
    """(thread, info, created) for a screening in a club's server (the current
    club's by default), creating the card post + thread (and copying in the
    last site comments) if it has none yet."""
    group_id = group_id or club()
    lock = _thread_locks.setdefault((group_id, showtime_id), asyncio.Lock())
    async with lock:
        info = await api.get('/api/internal/discussion/thread', showtime_id=showtime_id, group_id=group_id)
        if info['thread']:
            try:
                return await _fetch_thread(info['thread']['thread_id']), info, False
            except discord.NotFound:          # deleted in Discord: forget it and start over
                await api.post(f"/api/internal/discussion/threads/{info['thread']['thread_id']}/unlink")
                _thread_ids.discard(info['thread']['thread_id'])
                info = await api.get('/api/internal/discussion/thread', showtime_id=showtime_id,
                                     group_id=group_id)
        channel = channel_for(group_id)
        if channel is None:
            raise DiscussionUnavailable('no channel for this club')
        card = info['card']
        starter = await channel.send(embed=embeds.thread_card_embed(card), view=thread_card_view(card))
        thread = await starter.create_thread(name=embeds.thread_name(card),
                                             auto_archive_duration=THREAD_ARCHIVE_MINUTES)
        try:
            await api.post('/api/internal/discussion/threads', {
                'showtime_id': showtime_id, 'group_id': group_id, 'guild_id': str(channel.guild.id),
                'channel_id': str(channel.id), 'thread_id': str(thread.id), 'starter_message_id': str(starter.id)})
        except ApiError as e:
            if e.status != 409:
                raise
            existing = json.loads(e.body)['thread']   # lost a race: use the other one, drop ours
            for item in (thread, starter):
                try:
                    await item.delete()
                except discord.HTTPException:
                    pass
            return await _fetch_thread(existing['thread_id']), info, False
        _thread_ids.add(str(thread.id))
        await backfill_thread(thread, info)
        return thread, info, True


async def backfill_thread(thread, info):
    """Copy the last site comments into a brand-new thread, oldest first."""
    items = info.get('backfill') or []
    if not items:
        return
    await thread.send(embeds.backfill_intro(info['earlier_total'], len(items), info['card']['site_path']),
                      allowed_mentions=discord.AllowedMentions.none())
    mirrored = []
    for item in items:
        sent = await post_comment(thread, item['author'], embeds.backfilled_comment(item, club_zone()))
        mirrored.append({'message_id': item['message_id'], 'discord_message_id': str(sent.id)})
    await api.post('/api/internal/discussion/mirrored', {'items': mirrored})
    await thread.send('-# ── new ──', allowed_mentions=discord.AllowedMentions.none())


def _channel_of(thread):
    """The channel a screening thread hangs off (its club's)."""
    return getattr(thread, 'parent', None) or channel_for(club())


async def post_comment(thread, author, content):
    """Post into a thread under someone's name (webhook messages also reopen
    an archived thread)."""
    wh = await get_webhook(_channel_of(thread))
    return await wh.send(content[:2000], username=_hook_name(author.get('name')),
                         avatar_url=author.get('avatar_url') or discord.utils.MISSING,
                         thread=thread, wait=True, allowed_mentions=discord.AllowedMentions.none())


@tasks.loop(seconds=5)
async def discussion_loop():
    """Carry site activity into each connected club's Discord: new comments,
    deletions, card updates."""
    try:
        await refresh_thread_ids()
    except Exception as e:
        print(f'discussion_loop: thread list failed: {e}')
        return
    for group_id, _ in connected_clubs():
        channel = channel_for(group_id)
        if channel is None:
            continue
        use_club(group_id)
        try:
            await _discussion_pass(group_id, channel)
        except discord.Forbidden as e:
            await warn_permissions(e, group_id)
        except Exception as e:                 # anything uncaught would stop the loop until a restart
            print(f'discussion_loop (club {group_id}) failed: {e!r}')


async def _discussion_pass(group_id, channel):
    try:
        box = await api.get('/api/internal/discussion/outbox', group_id=group_id)
    except Exception as e:
        print(f'discussion_loop (club {group_id}): fetch failed: {e}')
        return
    for p in box.get('posts', []):
        if _failed_posts.get(p['message_id'], 0) >= 3:
            continue                           # give up on a comment that keeps failing
        key = ('comment', p['message_id'])
        try:
            thread, _, _ = await ensure_thread(p['showtime_id'], group_id)
            sent = await send_once(key, lambda: post_comment(thread, p['author'], p['body']))
            await api.post('/api/internal/discussion/mirrored',
                           {'items': [{'message_id': p['message_id'], 'discord_message_id': str(sent.id)}]})
            marked(key)
        except discord.Forbidden:
            raise
        except Exception as e:
            _failed_posts[p['message_id']] = _failed_posts.get(p['message_id'], 0) + 1
            print(f"discussion_loop: comment {p['message_id']} failed: {e}")
    for d in box.get('deletions', []):         # one that fails is tried again next pass; the rest go on
        try:
            try:
                await (await get_webhook(channel)).delete_message(int(d['discord_message_id']),
                                                                  thread=discord.Object(int(d['thread_id'])))
            except discord.NotFound:
                pass                           # already gone
            await api.post(f"/api/internal/discussion/deletions/{d['id']}/done")
        except discord.Forbidden:
            raise
        except Exception as e:
            print(f"discussion_loop: deletion {d.get('id')} failed: {e}")
    for c in box.get('cards', []):
        try:
            try:
                await channel.get_partial_message(int(c['starter_message_id'])).edit(
                    embed=embeds.thread_card_embed(c['card']), view=thread_card_view(c['card']))
            except discord.NotFound:
                pass                           # card deleted; the thread lives on
            await api.post(f"/api/internal/discussion/cards/{c['thread_id']}/refreshed")
        except discord.Forbidden:
            raise
        except Exception as e:
            print(f"discussion_loop: card {c.get('thread_id')} failed: {e}")


@discussion_loop.before_loop
async def before_discussion():
    await client.wait_until_ready()


def _identity_for(member, guild_id):
    return discord_identity(types.SimpleNamespace(user=member, guild_id=guild_id))


def _as_comment(message):
    """A thread's message as the site has it. Discord's address for a picture stops working after a day, so it says there is one."""
    said, n = message.clean_content.strip(), len(message.attachments)
    more = f"({'a file' if n == 1 else f'{n} files'}, in the Discord thread)" if n else ''
    return '\n'.join(p for p in (said, more) if p)[:2000]


async def mirror_to_site(message):
    """A message typed in a screening thread becomes that member's comment."""
    if message.type not in (discord.MessageType.default, discord.MessageType.reply):
        return
    body = _as_comment(message)
    if not body:
        return
    try:
        await api.post('/api/internal/discussion/messages', {
            **_identity_for(message.author, message.guild.id if message.guild else None),
            'thread_id': str(message.channel.id), 'discord_message_id': str(message.id), 'body': body})
    except Exception as e:
        print(f'mirror_to_site failed for {message.id}: {e}')


@client.event
async def on_raw_message_edit(payload):
    if str(payload.channel_id) not in _thread_ids:
        return
    msg = getattr(payload, 'message', None)
    if msg is None or msg.author.bot or msg.webhook_id:
        return
    body = _as_comment(msg)
    if body:
        try:
            await api.post('/api/internal/discussion/messages/edit',
                           {'discord_message_id': str(msg.id), 'body': body})
        except Exception as e:
            print(f'mirror edit failed for {msg.id}: {e}')


async def _mirror_deletes(channel_id, message_ids):
    if str(channel_id) in _thread_ids and message_ids:
        try:
            await api.post('/api/internal/discussion/messages/delete',
                           {'discord_message_ids': [str(i) for i in message_ids]})
        except Exception as e:
            print(f'mirror delete failed: {e}')


@client.event
async def on_raw_message_delete(payload):
    await stubs.deleted(payload.channel_id, [payload.message_id])
    await _mirror_deletes(payload.channel_id, [payload.message_id])


@client.event
async def on_raw_bulk_message_delete(payload):
    await stubs.deleted(payload.channel_id, list(payload.message_ids))
    await _mirror_deletes(payload.channel_id, list(payload.message_ids))


@client.event
async def on_raw_thread_delete(payload):
    if str(payload.thread_id) in _thread_ids:
        _thread_ids.discard(str(payload.thread_id))
        try:
            await api.post(f'/api/internal/discussion/threads/{payload.thread_id}/unlink')
        except Exception as e:
            print(f'thread unlink failed: {e}')


async def discussed(interaction, showtime_id, comment=None):
    """Open (creating if needed) a screening's thread, and post the member's comment there if they
    wrote one. Returns what to say about it. The interaction must be answered (deferred) already."""
    comment = (comment or '').strip()
    if club_of(interaction) is None:
        return no_club_words(interaction)
    try:
        # Starting one posts in the club's channel, and copies in what's been said: only for its own people.
        me = await api.get('/api/internal/clubs/mine', **discord_identity(interaction))
    except Exception as e:
        return api_failure(e)
    try:
        if not me['writes']:                              # read-only: they may open one that's there, as on the site
            there = await api.get('/api/internal/discussion/thread', showtime_id=showtime_id, group_id=club_of(interaction))
            if comment or not there['thread']:
                return READ_ONLY_MSG
        thread, info, created = await ensure_thread(showtime_id, club_of(interaction))
        if getattr(thread, 'archived', False) and not comment:
            await thread.edit(archived=False)
        if comment:
            member = interaction.user
            sent = await post_comment(thread, {'name': getattr(member, 'display_name', None) or member.name,
                                               'avatar_url': str(member.display_avatar.url)}, comment)
            try:
                await api.post('/api/internal/discussion/messages', {
                    **discord_identity(interaction), 'thread_id': str(thread.id),
                    'discord_message_id': str(sent.id), 'body': comment, 'source': 'discord_bot'})
            except ApiError as e:
                await (await get_webhook(_channel_of(thread))).delete_message(sent.id, thread=thread)
                return api_failure(e, "Couldn't save your comment ({status}).")
    except ApiError as e:
        return GONE_MSG if e.status == 404 else f"Couldn't open the discussion ({e.status})."
    except discord.Forbidden as e:
        await warn_permissions(e, club_of(interaction))
        return "Screening threads aren't set up yet: the bot is missing permissions (whoever connected this server has been told)."
    except Exception as e:
        print(f'discussed failed: {e!r}')
        return "Couldn't open the discussion. Try again in a bit."
    title = info['card']['title']
    if comment:
        return f"Posted in the **{title}** thread: {thread.jump_url}"
    if created:
        return f"Started the **{title}** thread: {thread.jump_url}\nComments there show up on the site too."
    return f"The **{title}** thread: {thread.jump_url}"


class DiscussModal(InItsClub, discord.ui.Modal, title='Discuss this screening'):
    comment = discord.ui.TextInput(label='Your comment (optional)', style=discord.TextStyle.paragraph,
                                   required=False, max_length=2000,
                                   placeholder='Leave empty to just open the thread')

    def __init__(self, showtime_id):
        super().__init__()
        self.showtime_id = showtime_id

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        await interaction.followup.send(await discussed(interaction, self.showtime_id, self.comment.value), ephemeral=True)


class DiscussButton(discord.ui.DynamicItem[discord.ui.Button], template=r'disc:open:(?P<sid>[0-9]+)'):
    """Discuss: on shared plans, "who's in?" and the "did you go?" follow-up."""
    def __init__(self, showtime_id, row=None):
        super().__init__(discord.ui.Button(label='Discuss', style=discord.ButtonStyle.secondary,
                                           custom_id=f'disc:open:{showtime_id}', row=row))
        self.showtime_id = showtime_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match['sid']))

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.send_modal(DiscussModal(self.showtime_id))


def discuss_view(showtime_id):
    view = discord.ui.View(timeout=None)
    view.add_item(DiscussButton(showtime_id))
    return view


class ThreadRsvpButton(discord.ui.DynamicItem[discord.ui.Button],
                       template=r'disc:rsvp:(?P<status>going|maybe):(?P<sid>[0-9]+)'):
    """Going / Maybe on a post that lists who's going itself (tonight, a thread's card, "who's in?"):
    only you see the answer, and the list catches up within a few minutes."""
    def __init__(self, status, showtime_id, label=None):
        super().__init__(discord.ui.Button(
            label=(label or ('Going' if status == 'going' else 'Maybe'))[:80],
            style=discord.ButtonStyle.success if status == 'going' else discord.ButtonStyle.secondary,
            custom_id=f'disc:rsvp:{status}:{showtime_id}'))
        self.status, self.showtime_id = status, showtime_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['status'], int(match['sid']))

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            result = await api.post('/api/internal/rsvp', {
                **discord_identity(interaction), 'showtime_id': self.showtime_id, 'status': self.status})
        except Exception as e:
            await reply_failure(interaction, e, 'thread RSVP', 'RSVP failed ({status}).', GONE_MSG)
            return
        dt = datetime.fromisoformat(result['start_time'])
        verb = "You're going to" if self.status == 'going' else 'You might go to'
        await interaction.followup.send(
            f"{verb} **{result['movie']['title']}** on {dt.strftime('%a %-m/%-d at %-I:%M %p')}. "
            "Everything you're going to is in `/films`, under My plans.", ephemeral=True,
            view=menu.view_of([[menu.button('Change it', menu.to('show', s=self.showtime_id))]]))
        await alerts.ask_after_going(interaction, result)


# ─── What members share (R3d) ─────────────────────────────────────────────────
# Members choose what reaches the channel (their RSVPs, "who's in?" invites, poll
# announcements and results, or starting a screening's thread). The backend
# keeps the queue; from the site, this posts what's due, edits posts whose content changed
# (an RSVP cancelled, more people going, a poll closed) and deletes ones with
# nothing left to show. Shared posts never @-ping anyone.

NO_PINGS = discord.AllowedMentions.none()


def share_content(kind, data):
    """(content, embed, view) for a shared post."""
    if kind == 'rsvp':
        buttons, items = [], data['items'][:4]
        for i in items:
            buttons.append(im_in(i['showtime_id'], "I'm in too" if len(items) == 1 else i['title']))
        if len(items) == 1:
            buttons.append(DiscussButton(items[0]['showtime_id']))
        return None, embeds.rsvp_share_embed(data), menu.view_of([buttons], public=True)
    if kind == 'invite':
        card = data['card']
        view = discord.ui.View(timeout=None)
        if not data.get('started'):
            view.add_item(ThreadRsvpButton('going', card['showtime_id']))
            view.add_item(ThreadRsvpButton('maybe', card['showtime_id']))
            view.add_item(DiscussButton(card['showtime_id']))
        view.add_item(discord.ui.Button(label='On the site', url=f"{SITE_URL}{card['site_path']}"))
        return embeds.invite_message(data), embeds.invite_embed(data), view
    if kind == 'stat':
        return None, posting.signed({'embed': people_embeds.stat_embed(data)}, data['by'])['embed'], None
    if kind == 'recap':                       # (its picture's put with it as it goes: send_recap)
        return None, posting.signed({'embed': people_embeds.recap_embed(data)}, data['by'])['embed'], menu.view_of([profile.under_a_month(data['whose'])], public=True)
    if kind == 'bingo':
        return None, posting.signed({'embed': play_embeds.bingo_card(data)}, data['by'])['embed'], games.my_card()
    if kind == 'poll':
        view = (polls.vote_open_view([{'id': data['poll_id'], 'title': data['title']}])
                if data.get('status', 'open') == 'open' else None)
        return None, embeds.poll_post_embed(data), view
    if kind == 'poll_results':
        return None, embeds.poll_results_embed(data), None
    if kind == 'poll_call':
        return None, embeds.poll_call_embed(data), None
    if kind == 'challenge':
        embed, view = challenges.post_content(data)
        return None, embed, view
    if kind == 'closest':
        embed, view = closest.post_content(data)
        return None, embed, view
    if kind == 'tournament':
        embed, view = tournaments.tournament_post_content(data)
        return None, embed, view
    raise ValueError(f'unknown share kind {kind}')


async def _with_its_picture(data):
    _, file = await profile.recap_card(PUBLIC, data['period'], by=data['whose'])
    return posting.signed({'embed': people_embeds.recap_embed(data, file and file.filename)}, data['by'])['embed'], file


async def _edit_share(message, kind, data, **said):
    """What's up, put right. A month is drawn again: its old picture still says what it did."""
    if kind == 'recap':
        embed, file = await _with_its_picture(data)
        if file:
            try:
                return await message.edit(**{**said, 'embed': embed}, attachments=[file], allowed_mentions=NO_PINGS)
            except discord.HTTPException as e:
                if e.status >= 500 or e.status in (404, 429):
                    raise
        said['attachments'] = []
    await message.edit(**said, allowed_mentions=NO_PINGS)


async def send_recap(channel, data, view, nonce):
    """Somebody's month, with its picture: the message, or None where that can't be had, or Discord won't take it (then it goes up in words)."""
    embed, file = await _with_its_picture(data)
    if not file:
        return None
    try:
        return await channel.send(embed=embed, file=file, view=view, allowed_mentions=NO_PINGS, nonce=nonce)
    except discord.HTTPException as e:
        if e.status >= 500 or e.status == 429:                        # Discord's own trouble: it may have gone up
            raise
        print(f"a month's picture wasn't taken (club {club()}): {e!r}")
        return None


async def handle_share(channel, item):
    pid, kind, action, data = item['id'], item['kind'], item['action'], item.get('data')
    done = lambda **body: api.post(f'/api/internal/discord/posts/{pid}/done', body)
    if action == 'delete':
        if item.get('message_id'):
            try:
                await channel.get_partial_message(int(item['message_id'])).delete()
            except discord.NotFound:
                pass
        await done(action='deleted')
        return
    if kind == 'thread':                      # "Start a Discord thread" from the site
        thread, _, _ = await ensure_thread(data['showtime_id'], club())
        await done(action='posted', message_id=str(thread.id), jump_url=thread.jump_url)
        return
    content, embed, view = share_content(kind, data)
    if action == 'post':
        reply = data.get('reply_to') if isinstance(data, dict) else None      # a live poll's answer: under its poll
        ref = (discord.MessageReference(message_id=int(reply), channel_id=channel.id, fail_if_not_exists=False)
               if reply else None)
        async def send():
            if kind == 'recap' and (up := await send_recap(channel, data, view, known_as('share', pid))):
                return up
            return await channel.send(content=content, embed=embed, view=view or discord.utils.MISSING,
                                      allowed_mentions=NO_PINGS, reference=ref or discord.utils.MISSING, nonce=known_as('share', pid))
        msg = await send_once(('share', pid), send)
        await done(action='posted', message_id=str(msg.id), jump_url=msg.jump_url)
        marked(('share', pid), keep=300)
        return
    try:
        await _edit_share(channel.get_partial_message(int(item['message_id'])), kind, data, content=content, embed=embed, view=view)
    except discord.NotFound:                  # deleted in Discord: stop tracking it
        await done(action='deleted')
        return
    await done(action='edited')


async def handle_said(item, here=None):
    """handle_share for something said from Discord, in the channel it was said in (`here`, if that's it). False if Discord won't have
    it there (no permission, the channel's gone, a thread that's closed): then that's the end of it."""
    try:
        await handle_share(here if str(getattr(here, 'id', None)) == item['channel_id'] else await _fetch_thread(item['channel_id']), item)
    except discord.HTTPException as e:
        if e.status >= 500 or e.status == 429:
            raise
        print(f"said in {item['channel_id']}: {item['action']} {item['kind']} {item['id']}: {e!r}")
        kept = item['action'] == 'edit' and e.status == 400
        await api.post(f"/api/internal/discord/posts/{item['id']}/done", {'action': 'edited' if kept else 'deleted'})
        return False
    return True


async def do_now(interaction, items):
    """Post, change or take down what a press just changed (`posts` in the backend's answer), without waiting for
    share_loop, which has the same list if this can't. What went wrong, in words, or None."""
    wrong = None
    for item in items or []:
        try:
            if item.get('channel_id'):
                if not await handle_said(item, interaction.channel) and item['action'] == 'post':
                    wrong = "I can't post in this channel, so nobody was told."
            elif channel_for(club_of(interaction)):
                await handle_share(channel_for(club_of(interaction)), item)
        except Exception as e:
            print(f"do_now: {item['action']} {item['kind']} {item['id']} failed: {e!r}")
    return wrong


@tasks.loop(seconds=10)
async def share_loop():
    """What members shared from the site, posted (and everything shared kept in step), in each club's server."""
    for group_id, _ in connected_clubs():
        channel = channel_for(group_id)
        if channel is None:
            continue
        use_club(group_id)
        try:
            due = await api.get('/api/internal/discord/posts/due', group_id=group_id)
        except Exception as e:
            print(f'share_loop (club {group_id}): fetch failed: {e}')
            continue
        for item in due:
            try:
                if item.get('channel_id'):    # said from Discord: where it was said
                    await handle_said(item)
                else:
                    await handle_share(channel, item)
            except discord.Forbidden as e:    # say so once; retried next round
                await warn_permissions(e, group_id)
                break
            except Exception as e:            # tried again next round
                print(f"share_loop: {item.get('action')} {item.get('kind')} {item.get('id')} failed: {e}")


@share_loop.before_loop
async def before_share():
    await client.wait_until_ready()


register(items=(DiscussButton, ThreadRsvpButton,), loops=(discussion_loop, share_loop,))
