"""Films people watched, in the club's channel: the bot reads Filmlinkd's posts (it says
when someone logs a film on Letterboxd) and answers with reactions, not messages.

  🎟️ and the theatre   it counted, and where it was
  🏠                    it counted, watched at home
  🎟️ 🏠 together        only you know: tap one
  🎟️ by anyone else     "I was there too"; take it back to undo it

Older posts are counted without a word or a reaction (look_back). Nobody ever gets a DM about any of it.

It says something only when a tap needs one more answer (which theatre), and takes that
message down again. What anything means is decided on the backend (stubs.py); the emoji are
in stub_emoji.py.
"""
import types

import discord
from discord import app_commands
from discord.ext import tasks

import embeds
import stub_emoji
from .shared import (InItsClub, api, backend_ready, channel_for, client, club_for_guild, connected_clubs, discord_identity, refresh_servers, register, reply_failure,
                     use_club)

FILMLINKD = 794271558570213409                   # its Discord id: nobody else's posts are read
BATCH = 25                                       # older posts sent on at a time
QUESTION_FOR = 10 * 60                           # seconds an unanswered "which theatre?" stays up


def in_the_channel(guild_id, channel_id):
    """The club whose channel this is, or None."""
    group_id = club_for_guild(guild_id)
    ch = channel_for(group_id) if group_id else None
    return group_id if ch is not None and ch.id == channel_id else None


async def filmlinkd(message):
    """A post by Filmlinkd: count the film, and react."""
    group_id = in_the_channel(message.guild.id if message.guild else None, message.channel.id)
    if not group_id or not message.embeds:
        return
    use_club(group_id)
    try:
        said = await api.post('/api/internal/stubs/post', {'group_id': group_id, 'guild_id': str(message.guild.id), **passed_on(message)},
                              timeout=60)        # (the first post about someone reads their diary)
        await react(message, said['facts'])
    except Exception as err:
        print(f'Filmlinkd post {message.id}: {err!r}')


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


@tasks.loop(hours=24)
async def look_back_loop():
    await refresh_servers()                      # on start, this may run before the clubs are known
    for group_id, guild_id in connected_clubs():
        use_club(group_id)
        try:
            found = await look_back(group_id, guild_id)
            if found:
                print(f"Filmlinkd's older posts: {found} read in {guild_id}")
        except Exception as e:
            print(f'look back in {guild_id} failed: {e!r}')


@look_back_loop.before_loop
async def before_look_back():
    await client.wait_until_ready()
    await backend_ready()


async def react(message, facts):
    """Make the bot's reactions on a post say this: add what's missing, take back what's not so anymore."""
    want = stub_emoji.of(facts)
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
        if not said.get('facts'):
            return
        message = await ch.fetch_message(payload.message_id)
        await react(message, said['facts'])
        if said['which'] is not None:
            await ch.send(f"{said['name']}, which theatre was it?", view=WhichView(member.id, message, said['which']),
                          reference=message, mention_author=False, delete_after=QUESTION_FOR,
                          allowed_mentions=discord.AllowedMentions.none())
    except Exception as err:
        print(f'tap on {payload.message_id}: {err!r}')


# ─── Which theatre, and putting one right ─────────────────────────────────────

ELSEWHERE, REMOVE = 'theatre', 'off'


def showing(s, chosen=None):
    fmt = f" · {s['format_label']}" if s.get('format_label') else ''
    return discord.SelectOption(label=f"{s['theatre']} · {embeds.when_short(s['start_time'])}{fmt}"[:100], value=str(s['showtime_id']),
                                emoji='🎟️', default=s['showtime_id'] == chosen)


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
            *(showing(s) for s in which[:23]), discord.SelectOption(label='Another theatre…', value=ELSEWHERE, emoji='✏️')])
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
            discord.SelectOption(label='At home', value='home', emoji='🏠', default=form['place'] == 'home' and not form['off']),
            *(showing(s, at) for s in form['options'][:21]),
            discord.SelectOption(label=(form['theatre'] or 'At a theatre') if elsewhere else 'Another theatre…', value=ELSEWHERE, emoji='✏️',
                                 default=elsewhere),
            *([] if form['off'] else [discord.SelectOption(label='Take it off my history', value=REMOVE, emoji='✖️')])])
        if elsewhere:
            self._select('Format', self.format, [discord.SelectOption(label='No special format', value='none', default=not form['format_label']),
                                                 *(discord.SelectOption(label=f, value=f, default=f == form['format_label']) for f in form['formats'])])
        day = discord.ui.Button(label='Another day or theatre', style=discord.ButtonStyle.secondary)
        day.callback = self.other
        self.add_item(day)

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


register(loops=(look_back_loop,))
