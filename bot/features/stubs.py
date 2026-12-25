"""Films people watched, in the club's channel: the bot reads Filmlinkd's posts (it says
when someone logs a film on Letterboxd) and what people type themselves ("saw Vertigo at AFI
last night") or photograph (their ticket, the marquee), and answers with reactions, not messages.

  🎟️ and the theatre   it counted, and where it was
  🏠                    it counted, watched at home
  🎟️ 🏠 together        only you know: tap one
  🎟️ ❓ together        at a theatre, but which one? Tap ❓ to say
  🤷                    a ticket, but for what film? Tap it to say
  🎟️ by anyone else     "I was there too"; take it back to undo it

Older posts are counted without a word or a reaction (look_back, read_older), and so are ones from while the bot or the site was off
(catch_up). Nobody ever gets a DM about any of it.

It says something only when a tap needs one more answer (which theatre), and takes that
message down again; and, seldom, a line under a post when their stars for a film have moved since the last time. What anything means is decided on the backend (stubs.py); the emoji are
in stub_emoji.py.
"""
import asyncio
import re
import time
import types
from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import tasks

import embeds
import stub_emoji
import wording
from .shared import (InItsClub, api, backend_ready, channel_for, client, club_for_guild, connected_clubs, discord_identity, refresh_servers, register, reply_failure,
                     use_club)

FILMLINKD = 794271558570213409                   # its Discord id: nobody else's posts are read
BATCH = 25                                       # older posts sent on at a time
OLDER = 10                                       # …and older messages people typed (some take the AI a second or two)
PAUSE = 5                                        # seconds between those
# Worth sending on (the backend's typed.py decides): most of what's typed isn't about a film watched
SAYS_SO = re.compile(r"\b(?:saw|watch(?:ed|ing)|rewatch(?:ed|ing)|seen|seeing|caught|went to|(?:got|came|walked) (?:out|back|home))\b", re.I)
PICTURES = ('image/jpeg', 'image/png', 'image/webp')
HEARD_EVERY = 5                                  # minutes between saying how far the channel's been heard
IN_HAND = timedelta(minutes=3)                   # what's newer than this may still be with on_message
NOT_NOW = 60 * 60                                # seconds until it's tried again, once the day's AI has run out
MISSED = '/api/internal/stubs/missed'
QUESTION_FOR = 10 * 60                           # seconds an unanswered "which theatre?" stays up


def in_the_channel(guild_id, channel_id):
    """The club whose channel this is, or None."""
    group_id = club_for_guild(guild_id)
    ch = channel_for(group_id) if group_id else None
    return group_id if ch is not None and ch.id == channel_id else None


async def filmlinkd(message):
    """A post by Filmlinkd: count the film, and react. Once in a while there's a word to say as well: their stars for it moved
    (backend/stat_news.py). If it can't be said now it isn't said later. (No quote answers these: chat.on_message ends here.)"""
    group_id = in_the_channel(message.guild.id if message.guild else None, message.channel.id)
    if not group_id or not message.embeds:
        return
    use_club(group_id)
    said = {}
    try:
        said = await api.post('/api/internal/stubs/post', {'group_id': group_id, 'guild_id': str(message.guild.id), **passed_on(message)},
                              timeout=60)        # (the first post about someone reads their diary)
        await react(message, said['facts'])
    except Exception as err:
        print(f'Filmlinkd post {message.id}: {err!r}')
    if said.get('reply'):
        try:
            mine = await message.reply(wording.stars_moved(said['reply'], message.id >> 22), mention_author=False, allowed_mentions=discord.AllowedMentions.none())
            await api.post('/api/internal/games/posted', {'post_id': said['reply']['post_id'], 'message_id': str(mine.id)})      # (so it can be taken down)
        except Exception as err:
            print(f'under Filmlinkd post {message.id}: {err!r}')


def picture(message):
    """The first picture on a message (its address at Discord), or None."""
    return next((a.url for a in message.attachments if (a.content_type or '').split(';')[0] in PICTURES), None)


async def posted(message):
    """Someone wrote something, or posted a photo: if it's a film they've just watched, count it
    and react. Returns whether there was anything to say about it."""
    group_id = in_the_channel(message.guild.id if message.guild else None, message.channel.id)
    photo = picture(message) if group_id else None
    if not group_id or not (photo or SAYS_SO.search(message.content or '')):
        return False
    who = discord_identity(types.SimpleNamespace(user=message.author, guild_id=message.guild.id))
    try:
        said = await api.post('/api/internal/stubs/message', {**who, 'message_id': str(message.id), 'text': (message.content or '')[:1000], 'picture': photo}, timeout=90)
        await react(message, said['facts'], said.get('say'))
        return bool(said['facts'] or said.get('say'))
    except Exception as err:
        print(f'message {message.id}: {err!r}')
        _unheard.add((message.channel.id, message.id))      # catch_up tries it again
        return False


def passed_on(message):
    e = message.embeds[0]
    return {'message_id': str(message.id), 'embed': {'author_name': e.author.name, 'author_url': e.author.url, 'title': e.title,
                                                     'url': e.url, 'description': e.description}}


async def look_back(group_id, guild_id):
    """Read the channel from where we got to: all of it the first time, then whatever was
    posted while the bot was off. It only counts them: no reactions, no messages."""
    ch = channel_for(group_id)
    if ch is None:
        return 0
    club = {'group_id': group_id, 'guild_id': str(guild_id), 'channel_id': str(ch.id)}
    after = (await api.post('/api/internal/stubs/history', club))['after']
    found, posts, last = 0, [], None

    async def send():
        await api.post('/api/internal/stubs/history', {**club, 'posts': posts, 'upto': str(last)}, timeout=120)
        posts.clear()
    async for message in ch.history(limit=None, after=discord.Object(int(after)) if after else None, oldest_first=True):
        last = message.id
        if message.author.id == FILMLINKD and message.embeds:
            found += 1
            posts.append(passed_on(message))
            if len(posts) == BATCH:
                await send()
    if last:
        await send()
    return found


def worth_reading(message, what):
    """What to pass on of an older message, or None: someone who's still in the server said they
    watched something ('typed'), or posted a picture ('photos'), or either ('missed')."""
    author = message.guild.get_member(message.author.id) if message.type in (discord.MessageType.default, discord.MessageType.reply) else None
    photo = picture(message) if what != 'typed' else None
    if author is None or author.bot or not (photo or (what != 'photos' and SAYS_SO.search(message.content or ''))):
        return None
    who = discord_identity(types.SimpleNamespace(user=author, guild_id=message.guild.id))
    return {**who, 'message_id': str(message.id), 'text': (message.content or '')[:1000], 'picture': photo}


async def read_older(group_id, guild_id, what):
    """What people posted themselves before the bot counted it, from the newest back: all that
    was typed (until the day's AI runs out), or one photo. It only counts them: no reactions,
    no messages. Returns how many were passed on."""
    ch = channel_for(group_id)
    if ch is None:
        return 0
    club = {'group_id': group_id, 'guild_id': str(guild_id), 'channel_id': str(ch.id), 'what': what}
    said = await api.post('/api/internal/stubs/older', club)
    if not said['more']:
        return 0
    found, batch = 0, []
    # (the last couple of minutes are on_message's: it may be at one of those right now)
    start = int(said['before'] or discord.utils.time_snowflake(discord.utils.utcnow() - timedelta(minutes=2)))
    async for message in ch.history(limit=None, before=discord.Object(start), oldest_first=False):
        passed = worth_reading(message, what)
        if passed:
            found += 1
            batch.append(passed)
        if len(batch) == (1 if what == 'photos' else OLDER):
            said = await api.post('/api/internal/stubs/older', {**club, 'messages': batch, 'upto': str(message.id)}, timeout=120)
            batch = []
            if said['looked'] or not said['more']:
                return found
            await asyncio.sleep(PAUSE if what == 'typed' else 0)
    await api.post('/api/internal/stubs/older', {**club, 'messages': batch, 'upto': '0'}, timeout=120)
    return found


# ─── While nobody was listening ───────────────────────────────────────────────
# The site keeps how far each channel has been heard, said every few minutes while all's well. When the bot starts, or Discord has had
# it on hold, what's after that is read; and so is any one message the site couldn't take. Counted, like the older ones, without a word.

_unheard = set()                                 # (channel, message) the site couldn't take when it was posted
_up_to_date = {}                                 # {club: 0, all of it's been read; or when to go on, where it had to stop}. Not here: not looked at yet
_deaf = {'since': None}                          # Discord stopped talking to us (a message id)


@client.event
async def on_disconnect():
    _deaf['since'] = _deaf['since'] or discord.utils.time_snowflake(discord.utils.utcnow())


@client.event
async def on_resumed():
    _deaf['since'] = None                        # what was missed has been sent again


def listening_again():
    """A new start with Discord (servers.on_ready): nothing from before it comes by itself."""
    _up_to_date.clear()
    _deaf['since'] = None


async def catch_up(group_id, guild_id):
    """Read what was missed in a club's channel, if anything was, and say how far it's been heard. How many were passed on."""
    ch, found = channel_for(group_id), 0
    if ch is None or _deaf['since'] or _up_to_date.get(group_id, 0) > time.monotonic():
        return 0
    club = {'group_id': group_id, 'guild_id': str(guild_id), 'channel_id': str(ch.id)}
    until = discord.utils.time_snowflake(discord.utils.utcnow() - IN_HAND)
    again = {m for c, m in _unheard if c == ch.id and m < until}
    if again or _up_to_date.get(group_id) != 0:
        after, batch = int((await api.post(MISSED, club))['after']), []

        async def send(upto):
            nonlocal batch
            said = await api.post(MISSED, {**club, 'messages': batch, 'upto': upto}, timeout=120)
            batch = []
            return said['stop']
        async for message in ch.history(limit=None, after=discord.Object(after), before=discord.Object(until), oldest_first=True):
            passed = worth_reading(message, 'missed')
            if passed:
                found += 1
                batch.append(passed)
            if len(batch) == OLDER and await send(None):
                _up_to_date[group_id] = time.monotonic() + NOT_NOW
                return found
        if batch and await send(None):
            _up_to_date[group_id] = time.monotonic() + NOT_NOW
            return found
        _unheard.difference_update({(ch.id, m) for m in again})
    left = [m for c, m in _unheard if c == ch.id]
    await api.post(MISSED, {**club, 'upto': str(min([until, *(m - 1 for m in left)]))})
    _up_to_date[group_id] = 0
    return found


@tasks.loop(minutes=HEARD_EVERY)
async def catch_up_loop():
    await refresh_servers()
    for group_id, guild_id in connected_clubs():
        use_club(group_id)
        try:
            found = await catch_up(group_id, guild_id)
            if found:
                print(f'messages from while nobody was listening: {found} read in {guild_id}')
        except Exception as e:
            _up_to_date.pop(group_id, None)
            print(f'catching up in {guild_id} failed: {e!r}')


@tasks.loop(hours=24)
async def look_back_loop():
    await refresh_servers()                      # on start, this may run before the clubs are known
    for group_id, guild_id in connected_clubs():
        use_club(group_id)
        try:
            found = await look_back(group_id, guild_id)
            if found:
                print(f"Filmlinkd's older posts: {found} read in {guild_id}")
            found = await read_older(group_id, guild_id, 'typed')
            if found:
                print(f'older messages about films: {found} read in {guild_id}')
        except Exception as e:
            print(f'look back in {guild_id} failed: {e!r}')


@tasks.loop(minutes=45)
async def older_photos_loop():
    """One older photo at a time, so they never crowd out new ones: about 20 a day."""
    await refresh_servers()
    for group_id, guild_id in connected_clubs():
        use_club(group_id)
        try:
            await read_older(group_id, guild_id, 'photos')
        except Exception as e:
            print(f'older photos in {guild_id} failed: {e!r}')


@catch_up_loop.before_loop
@older_photos_loop.before_loop
@look_back_loop.before_loop
async def before_look_back():
    await client.wait_until_ready()
    await backend_ready()


async def react(message, facts, say=None):
    """Make the bot's reactions on a post say this: add what's missing, take back what's not so
    anymore. `say`: 'unsure', for a ticket that doesn't say which film."""
    want = [stub_emoji.SAY[say]] if say and not facts else stub_emoji.of(facts)
    mine = [str(r.emoji) for r in message.reactions if r.me]
    for emoji in mine:
        if stub_emoji.plain(emoji) not in {stub_emoji.plain(w) for w in want} and stub_emoji.plain(emoji) in {stub_emoji.plain(o) for o in stub_emoji.OURS}:
            await message.remove_reaction(emoji, client.user)
    for emoji in want:
        if stub_emoji.plain(emoji) not in {stub_emoji.plain(m) for m in mine}:
            await message.add_reaction(emoji)


# ─── Taps ─────────────────────────────────────────────────────────────────────

@client.event
async def on_raw_reaction_add(payload):
    await tapped(payload, True)


@client.event
async def on_raw_reaction_remove(payload):
    await tapped(payload, False)


def _ask(name, question):
    """"Ana, what film was it?", or without a name for somebody who keeps theirs out of the channel."""
    return f'{name}, {question}' if name else question[0].upper() + question[1:]


async def tapped(payload, on):
    what = stub_emoji.meaning(payload.emoji)
    if not what or not payload.guild_id or (client.user and payload.user_id == client.user.id):
        return
    group_id = in_the_channel(payload.guild_id, payload.channel_id)
    if not group_id:
        return
    use_club(group_id)
    ch = channel_for(group_id)
    member = payload.member or ch.guild.get_member(payload.user_id)      # (Discord doesn't say who took one back)
    if member is None or member.bot:
        return
    who = discord_identity(types.SimpleNamespace(user=member, guild_id=payload.guild_id))
    try:
        said = await api.post('/api/internal/stubs/tap', {**who, 'message_id': str(payload.message_id), 'what': what, 'on': on})
        if said.get('film'):                                 # 🤷 on their own ticket
            message = await ch.fetch_message(payload.message_id)
            await ch.send(_ask(said['name'], 'what film was it?'), view=WhatView(member.id, message), reference=message, mention_author=False,
                          delete_after=QUESTION_FOR, allowed_mentions=discord.AllowedMentions.none())
            return
        if not said.get('facts'):
            return
        message = await ch.fetch_message(payload.message_id)
        await react(message, said['facts'])
        if said['which'] is not None:
            await ch.send(_ask(said['name'], 'which theatre was it?'), view=WhichView(member.id, message, said['which']),
                          reference=message, mention_author=False, delete_after=QUESTION_FOR,
                          allowed_mentions=discord.AllowedMentions.none())
    except Exception as err:
        print(f'tap on {payload.message_id}: {err!r}')


# ─── Which theatre, and putting one right ─────────────────────────────────────

ELSEWHERE, REMOVE = 'theatre', 'off'


def showing(s, chosen=None):
    fmt = f" · {s['format_label']}" if s.get('format_label') else ''
    return discord.SelectOption(label=f"{s['theatre']} · {embeds.when_short(s['start_time'])}{fmt}"[:100], value=str(s['showtime_id']),
                                default=s['showtime_id'] == chosen)


class WhereForm(InItsClub, discord.ui.Modal, title='Which theatre?'):
    """A theatre we don't list, or any other day."""
    theatre = discord.ui.TextInput(label='Theatre', required=False, max_length=80, placeholder='Leave empty if you’re not sure')
    seen_on = discord.ui.TextInput(label='Day', required=False, max_length=10, placeholder='2026-12-22')

    def __init__(self, save, form=None):
        super().__init__()
        self.save = save
        if form:
            self.theatre.default, self.seen_on.default = form['theatre'] if form['place'] == 'theatre' else None, form['seen_on']

    async def on_submit(self, interaction: discord.Interaction):
        await self.save(interaction, where=ELSEWHERE, theatre=self.theatre.value.strip(), seen_on=self.seen_on.value.strip())


class WhatForm(InItsClub, discord.ui.Modal, title='What film was it?'):
    """A film the bot couldn't make out, or took for another."""
    film = discord.ui.TextInput(label='Film', max_length=200, placeholder='Solaris (1972)')
    theatre = discord.ui.TextInput(label='Theatre', required=False, max_length=80, placeholder='Leave empty to keep what the ticket says')
    seen_on = discord.ui.TextInput(label='Day', required=False, max_length=10, placeholder='2026-12-22')

    def __init__(self, message, after):
        super().__init__()
        self.post, self.after = message, after

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer()
        try:
            said = await api.post('/api/internal/stubs/name', {**discord_identity(interaction), 'message_id': str(self.post.id), 'title': self.film.value.strip(),
                                                               'theatre': self.theatre.value.strip(), 'seen_on': self.seen_on.value.strip()}, timeout=60)
            await react(await self.post.channel.fetch_message(self.post.id), said['facts'])
            await self.after(interaction)
        except Exception as e:
            await reply_failure(interaction, e, 'what film it was')


class WhatView(InItsClub, discord.ui.View):
    """Under "what film was it?" in the channel. Only the person asked can answer; then it's gone."""
    def __init__(self, user_id, message):
        super().__init__(timeout=QUESTION_FOR)
        self.user_id, self.post = user_id, message

    async def interaction_check(self, interaction):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message('That one’s for the person who posted the ticket.', ephemeral=True)
            return False
        return await super().interaction_check(interaction)

    @discord.ui.button(label='Tell the bot', style=discord.ButtonStyle.primary)
    async def tell(self, interaction: discord.Interaction, button):
        async def after(done):
            await done.delete_original_response()
        await interaction.response.send_modal(WhatForm(self.post, after))


async def save_fix(interaction, message, **what):
    """The person's word on a film, then the post's reactions to match. The form as it is now."""
    said = await api.post('/api/internal/stubs/fix', {**discord_identity(interaction), 'message_id': str(message.id), **what})
    try:
        await react(await message.channel.fetch_message(message.id), said['facts'])
    except discord.HTTPException as err:
        print(f'reactions on {message.id}: {err!r}')
    return said['form']


class WhichView(InItsClub, discord.ui.View):
    """Under "which theatre was it?" in the channel. Only the person asked can answer; then it's gone."""
    def __init__(self, user_id, message, which):
        super().__init__(timeout=QUESTION_FOR)
        self.user_id, self.post = user_id, message
        self.pick = discord.ui.Select(placeholder='Which one?', options=[
            *(showing(s) for s in which[:23]), discord.SelectOption(label='Another theatre…', value=ELSEWHERE)])
        self.pick.callback = self.picked
        self.add_item(self.pick)

    async def interaction_check(self, interaction):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message('That one’s for the person who watched it. If you were there too, tap 🎟️ on the post.',
                                                    ephemeral=True)
            return False
        return await super().interaction_check(interaction)

    async def picked(self, interaction: discord.Interaction):
        if self.pick.values[0] == ELSEWHERE:
            await interaction.response.send_modal(WhereForm(self.save))
        else:
            await self.save(interaction, where=self.pick.values[0])

    async def save(self, interaction, **what):
        await interaction.response.defer()
        try:
            await save_fix(interaction, self.post, **what)
            await interaction.delete_original_response()
        except Exception as e:
            await reply_failure(interaction, e, 'which theatre')


class FixView(InItsClub, discord.ui.View):
    """"Fix this film": where and when you watched it. Only you see it; each choice saves at once."""
    def __init__(self, message, form):
        super().__init__(timeout=900)
        self.post, self.form = message, form
        at, elsewhere = form['showtime_id'], form['place'] == 'theatre' and not form['showtime_id'] and not form['off']
        self._select('Where was it?', self.where, [
            discord.SelectOption(label='At home', value='home', default=form['place'] == 'home' and not form['off']),
            *(showing(s, at) for s in form['options'][:21]),
            discord.SelectOption(label=(form['theatre'] or 'At a theatre') if elsewhere else 'Another theatre…', value=ELSEWHERE,
                                 default=elsewhere),
            *([] if form['off'] else [discord.SelectOption(label='Take it off my stubs', value=REMOVE)])])
        if elsewhere:
            self._select('Format', self.format, [discord.SelectOption(label='No special format', value='none', default=not form['format_label']),
                                                 *(discord.SelectOption(label=f, value=f, default=f == form['format_label']) for f in form['formats'])])
        day = discord.ui.Button(label='Another theatre or day', style=discord.ButtonStyle.secondary)
        day.callback = self.other
        self.add_item(day)
        if form.get('can_rename') and not form['off']:
            film = discord.ui.Button(label='Another film', style=discord.ButtonStyle.secondary)
            film.callback = self.film
            self.add_item(film)

    def _select(self, placeholder, callback, options):
        s = discord.ui.Select(placeholder=placeholder, options=options)
        s.callback = lambda interaction: callback(interaction, s.values[0])
        self.add_item(s)

    async def where(self, interaction, value):
        if value == ELSEWHERE:
            await interaction.response.send_modal(WhereForm(self.save, self.form))
        else:
            await self.save(interaction, where=value)

    async def format(self, interaction, value):
        await self.save(interaction, where=ELSEWHERE, theatre=self.form['theatre'], format=value)

    async def other(self, interaction):
        await interaction.response.send_modal(WhereForm(self.save, self.form))

    async def film(self, interaction):
        await interaction.response.send_modal(WhatForm(self.post, self.renamed))

    async def renamed(self, interaction):
        form = (await api.get('/api/internal/stubs/fix', **discord_identity(interaction), message_id=str(self.post.id)))['form']
        await interaction.edit_original_response(embed=embeds.film_embed(form), view=FixView(self.post, form))

    async def save(self, interaction, **what):
        await interaction.response.defer()
        try:
            form = await save_fix(interaction, self.post, **what)
        except Exception as e:
            await reply_failure(interaction, e, 'fix this film')
            return
        await interaction.edit_original_response(embed=embeds.film_embed(form), view=FixView(self.post, form))


@client.tree.context_menu(name='Fix this film')
@app_commands.guild_only()
async def fix_menu(interaction: discord.Interaction, message: discord.Message):
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        form = (await api.get('/api/internal/stubs/fix', **discord_identity(interaction), message_id=str(message.id)))['form']
    except Exception as e:
        await reply_failure(interaction, e, 'fix this film')
        return
    await interaction.followup.send(embed=embeds.film_embed(form), view=FixView(message, form), ephemeral=True)


async def deleted(channel_id, message_ids):
    """Messages deleted in a club's channel: a film only the post said goes with it."""
    if message_ids and any(ch is not None and ch.id == channel_id for ch in (channel_for(g) for g, _ in connected_clubs())):
        try:
            await api.post('/api/internal/stubs/gone', {'message_ids': [str(i) for i in message_ids]})
        except Exception as e:
            print(f'deleted posts: {e!r}')


register(loops=(catch_up_loop, look_back_loop, older_photos_loop))
