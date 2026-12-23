"""/letterboxd, a club admin's Edit member, and telling someone privately what an
admin changed for them.

What an admin may change, and whether they may, is decided on the backend
(member_edits.py). Everything here is private: only the person who asked sees it,
and nothing about a member is posted in a channel.
"""
import asyncio
import time

import discord
from discord import app_commands

import embeds
from .shared import SITE_URL, InItsClub, api, client, discord_identity, register, reply_failure, tell

LINK_STYLE, GREEN = discord.ButtonStyle.secondary, discord.ButtonStyle.success


# ─── Your Letterboxd ──────────────────────────────────────────────────────────

def letterboxd_view(s):
    """Under your /letterboxd card: whatever there is to do about it."""
    view = discord.ui.View(timeout=None)
    if s.get('set_by'):                                  # an admin connected it: is it yours?
        view.add_item(LetterboxdButton('mine'))
        view.add_item(LetterboxdButton('not'))
    elif s['connected']:
        view.add_item(LetterboxdButton('change'))
        view.add_item(LetterboxdButton('off'))
    else:
        view.add_item(LetterboxdButton('connect'))
    if s.get('at_theatre'):
        view.add_item(LetterboxdButton('theatre', row=1))
    view.add_item(discord.ui.Button(label='More on the site', url=f'{SITE_URL}/me?tab=settings#settings-connections', row=1))
    return view


async def show_letterboxd(interaction, s, said=None):
    await interaction.followup.send(content=said, embed=embeds.letterboxd_embed(s), view=letterboxd_view(s), ephemeral=True)


async def connect_mine(interaction, username):
    """Connect your own (after a defer)."""
    try:
        s = await api.post('/api/internal/letterboxd', {**discord_identity(interaction), 'username': username})
    except Exception as e:
        await reply_failure(interaction, e, '/letterboxd')
        return
    await show_letterboxd(interaction, s)


class UsernameForm(InItsClub, discord.ui.Modal, title='Connect Letterboxd'):
    """Your username, or (`save` given) one an admin types for a member."""
    username = discord.ui.TextInput(label='Letterboxd username, or a link to the profile', max_length=200)

    def __init__(self, save=None):
        super().__init__()
        self.save = save

    async def on_submit(self, interaction: discord.Interaction):
        if self.save:
            await self.save(interaction, do='letterboxd', username=self.username.value)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        await connect_mine(interaction, self.username.value)


LETTERBOXD_BUTTONS = {'connect': ('Connect Letterboxd', GREEN), 'change': ('Change', LINK_STYLE), 'off': ('Disconnect', LINK_STYLE),
                      'mine': ("It's mine", GREEN), 'not': ('Not my account', LINK_STYLE),
                      'theatre': ('🎟️ Which did you see at a theatre?', LINK_STYLE)}


class LetterboxdButton(discord.ui.DynamicItem[discord.ui.Button], template=r'lb:(?P<what>connect|change|off|mine|not|theatre)'):
    """The buttons about your own Letterboxd: whoever presses it, it's theirs."""
    def __init__(self, what, row=None, label=None):
        name, style = LETTERBOXD_BUTTONS[what]
        super().__init__(discord.ui.Button(label=label or name, style=style, custom_id=f'lb:{what}', row=row))
        self.what = what

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['what'])

    async def callback(self, interaction: discord.Interaction):
        if self.what in ('connect', 'change'):
            await interaction.response.send_modal(UsernameForm())
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        me = discord_identity(interaction)
        try:
            if self.what == 'theatre':
                await send_guesses(interaction, (await api.get('/api/internal/letterboxd/theatre', **me))['items'])
                return
            s = (await api.delete('/api/internal/letterboxd', me) if self.what == 'off'
                 else await api.post('/api/internal/letterboxd/owner', {**me, 'mine': self.what == 'mine'}))
        except Exception as e:
            await reply_failure(interaction, e, '/letterboxd')
            return
        await show_letterboxd(interaction, s, {'mine': "It's yours now, in every club you're in.",
                                               'not': 'Disconnected, along with anything it added to your history.'}.get(self.what))


# ─── "Which of these did you see at the theatre?" ─────────────────────────────

class GuessesView(InItsClub, discord.ui.View):
    """Films in your diary that were playing here that day. One time per theatre fits;
    the site has the rest."""
    def __init__(self, items):
        super().__init__(timeout=900)
        rows = [(g, o) for g in items for o in g['options'] if o['usual']][:25]
        self.chosen = [f"{g['id']}:{o['showtime_id']}" for g, o in rows if o['showtime_id'] == g['pick']]
        self.select = discord.ui.Select(placeholder='None at a theatre', min_values=0, max_values=len(rows), options=[
            discord.SelectOption(label=g['title'][:100], description=f"{embeds.when_short(o['start_time'])} · {o['theatre']}"[:100],
                                 value=f"{g['id']}:{o['showtime_id']}", default=o['showtime_id'] == g['pick']) for g, o in rows])
        self.select.callback = self.pick
        self.add_item(self.select)
        self.asked = list({g['id'] for g, _ in rows})

    async def pick(self, interaction: discord.Interaction):
        self.chosen = self.select.values
        await interaction.response.defer()

    @discord.ui.button(label='Save', style=GREEN, row=1)
    async def save(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        try:
            r = await api.post('/api/internal/letterboxd/theatre', {
                **discord_identity(interaction), 'asked': self.asked, 'seen': dict(c.split(':') for c in self.chosen)})
        except Exception as e:
            await reply_failure(interaction, e, 'theatre list')
            return
        titles = ', '.join(f"**{o['title']}**" for o in r['added'])
        await interaction.edit_original_response(content=f'Added to your history: {titles} 🍿'[:1900] if titles else 'Saved.', view=None)


async def send_guesses(interaction, items):
    if not items:
        await tell(interaction, "Nothing in your diary was playing at your theatres that day.")
        return
    await interaction.followup.send("Which of these did you see at the theatre? They were playing here the day you logged them.",
                                    view=GuessesView(items), ephemeral=True)


# ─── Edit member (club admins) ────────────────────────────────────────────────

def target_of(member):
    """Who an admin picked, as the backend needs it: their account may not exist yet."""
    avatar = getattr(member, 'display_avatar', None)
    return {'member_discord_id': str(member.id), 'member_name': getattr(member, 'display_name', None) or member.name,
            'member_avatar': str(avatar.url) if avatar else None}


class EditView(InItsClub, discord.ui.View):
    """The buttons under a member's Edit card. Each makes one change and redraws it."""
    def __init__(self, target, data):
        super().__init__(timeout=900)
        self.target, self.data = target, data
        if data['letterboxd']:
            self._button('Disconnect Letterboxd', self.letterboxd_off)
        elif data['can_connect']:
            self._button('Connect Letterboxd', self.letterboxd)
        if data['can_give']:                             # not to yourself
            self._button('Kernels', self.kernels, '🍿')
        self._button('Add a watch', self.find_watch, '🎟️')
        self._button('Name here', self.name, '✏️')
        self._select('Role', self.role, [discord.SelectOption(label=label, value=key, default=key == data['role'], description=what)
                                         for key, label, what in embeds.ROLES])
        if data['watches'] or data['films']:
            self._select('Take a watch off, or put one back', self.watch, [discord.SelectOption(
                label=w['title'][:100], value=f"{'watch' if w.get('taken_off') else 'watch_off'}:"
                                              + (f"stub_id:{w['stub_id']}" if w.get('stub_id') else f"showtime_id:{w['showtime_id']}"),
                description=f"{'Taken off. ' if w.get('taken_off') else ''}{embeds.watched_when(w)}"[:100])
                for w in embeds.all_watched(data['watches'], data['films'])[:25]])
        undo = [e for e in data['log'] if e['can_undo']][:25]
        if undo:
            self._select('Undo a change', self.undo, [discord.SelectOption(
                label=e['text'][:100], description=f"by {e['by']}"[:100], value=str(e['id'])) for e in undo])

    def _button(self, label, callback, emoji=None):
        b = discord.ui.Button(label=label, emoji=emoji, style=LINK_STYLE, row=0)
        b.callback = callback
        self.add_item(b)

    def _select(self, placeholder, callback, options):
        s = discord.ui.Select(placeholder=placeholder, options=options)
        s.callback = lambda interaction: callback(interaction, s.values[0])
        self.add_item(s)

    async def change(self, interaction, **what):
        """Make one change, then show them as they are now."""
        await interaction.response.defer()
        try:
            data = await api.post('/api/internal/members/edit', {**discord_identity(interaction), **self.target, **what})
        except Exception as e:
            await reply_failure(interaction, e, 'edit member')
            return
        await interaction.edit_original_response(embed=embeds.edit_member_embed(data), view=EditView(self.target, data))

    async def letterboxd(self, interaction):
        await interaction.response.send_modal(UsernameForm(self.change))

    async def letterboxd_off(self, interaction):
        await self.change(interaction, do='letterboxd_off')

    async def kernels(self, interaction):
        await interaction.response.send_modal(KernelsForm(self.change))

    async def name(self, interaction):
        await interaction.response.send_modal(NameForm(self.change, self.data))

    async def find_watch(self, interaction):
        await interaction.response.send_modal(WatchForm(self))

    async def role(self, interaction, value):
        await self.change(interaction, do='role', role=value)

    async def watch(self, interaction, value):
        do, which, i = value.split(':')
        await self.change(interaction, **{'do': do, which: int(i)})

    async def undo(self, interaction, value):
        await self.change(interaction, do='undo', edit_id=int(value))


class KernelsForm(InItsClub, discord.ui.Modal, title='Give or take back kernels'):
    amount = discord.ui.TextInput(label='How many? (−5 takes back 5)', max_length=5, placeholder='5')
    note = discord.ui.TextInput(label="What for? They'll see this", max_length=140)

    def __init__(self, save):
        super().__init__()
        self.save = save

    async def on_submit(self, interaction: discord.Interaction):
        await self.save(interaction, do='kernels', amount=self.amount.value.replace('−', '-').strip(), note=self.note.value)


class NameForm(InItsClub, discord.ui.Modal, title='What they go by in this club'):
    def __init__(self, save, data):
        super().__init__()
        self.save = save
        self.name = discord.ui.TextInput(label='Name (empty: their own)', required=False, max_length=40,
                                         default=data['club_name'], placeholder=data['own_name'][:100])
        self.add_item(self.name)

    async def on_submit(self, interaction: discord.Interaction):
        await self.save(interaction, do='name', name=self.name.value)


class WatchForm(InItsClub, discord.ui.Modal, title='Add a watch'):
    film = discord.ui.TextInput(label='Which film?', max_length=100, placeholder='Vertigo')

    def __init__(self, panel):
        super().__init__()
        self.panel = panel

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer()
        try:
            found = await api.get('/api/internal/members/screenings', **discord_identity(interaction), q=self.film.value)
        except Exception as e:
            await reply_failure(interaction, e, 'edit member')
            return
        if not found:
            await tell(interaction, f'No past screening of “{self.film.value}” at the club’s theatres in the last few months.')
            return
        await interaction.edit_original_response(view=WatchPicker(self.panel, found))


class WatchPicker(InItsClub, discord.ui.View):
    """Which screening of it, in place of the panel's buttons."""
    def __init__(self, panel, found):
        super().__init__(timeout=900)
        self.panel = panel
        self.select = discord.ui.Select(placeholder='Which screening?', options=[discord.SelectOption(
            label=s['title'][:100], description=f"{embeds.when_short(s['start_time'])} · {s['theatre']}"[:100],
            value=str(s['showtime_id'])) for s in found[:25]])
        self.select.callback = self.pick
        self.add_item(self.select)

    async def pick(self, interaction: discord.Interaction):
        await self.panel.change(interaction, do='watch', showtime_id=int(self.select.values[0]))

    @discord.ui.button(label='Back', style=LINK_STYLE, row=1)
    async def back(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(view=EditView(self.panel.target, self.panel.data))


async def send_edit(interaction, target, **change):
    """The Edit card for a member, privately (after a defer), after making `change` if there's one."""
    me = discord_identity(interaction)
    try:
        data = (await api.post('/api/internal/members/edit', {**me, **target, **change}) if change
                else await api.get('/api/internal/members/edit', **me, **target))
    except Exception as e:
        await reply_failure(interaction, e, 'edit member')
        return
    await interaction.followup.send(embed=embeds.edit_member_embed(data), view=EditView(target, data), ephemeral=True)


async def edit_someone(interaction, member, **change):
    if member.bot:
        await interaction.response.send_message("That's a bot, not a member.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True, thinking=True)
    await send_edit(interaction, target_of(member), **change)


# In the Apps menu of a person or a message. Discord shows these to server managers;
# the backend decides who's a club admin (one without Manage Server has the button on
# /profile @member, and /letterboxd member:).
@client.tree.context_menu(name='Edit member')
@app_commands.default_permissions(manage_guild=True)
@app_commands.guild_only()
async def edit_member_menu(interaction: discord.Interaction, member: discord.Member):
    await edit_someone(interaction, member)


@client.tree.context_menu(name="Edit this member's watches")
@app_commands.default_permissions(manage_guild=True)
@app_commands.guild_only()
async def edit_author_menu(interaction: discord.Interaction, message: discord.Message):
    await edit_someone(interaction, message.author)


# ─── /letterboxd ──────────────────────────────────────────────────────────────

@client.tree.command(name='letterboxd', description='Connect your Letterboxd, so the films you log count here')
@app_commands.describe(username='Your Letterboxd username, or a link to your profile (leave out to see yours)',
                       member="Club admins: whose Letterboxd this is, if it isn't yours")
async def letterboxd(interaction: discord.Interaction, username: str = None, member: discord.User = None):
    if member and member.id != interaction.user.id:
        await edit_someone(interaction, member, **({'do': 'letterboxd', 'username': username} if username else {}))
        return
    await interaction.response.defer(ephemeral=True, thinking=True)
    if username:
        await connect_mine(interaction, username)
        return
    try:
        s = await api.get('/api/internal/letterboxd', **discord_identity(interaction))
    except Exception as e:
        await reply_failure(interaction, e, '/letterboxd')
        return
    await show_letterboxd(interaction, s)


# ─── What an admin changed for you ────────────────────────────────────────────
# Said once, privately, the next time you use the bot. Never a DM.

NEWS_EVERY = 5 * 60                      # seconds between looks for one person
WAIT_FOR_ANSWER = 90                     # seconds to let the command they used answer first
_looked = {}                             # Discord user id → when


@client.event
async def on_interaction(interaction: discord.Interaction):
    if interaction.type not in (discord.InteractionType.application_command, discord.InteractionType.component):
        return                                           # (a form being typed in, or an autocomplete)
    last = _looked.get(interaction.user.id)
    if last and time.monotonic() - last < NEWS_EVERY:
        return
    if len(_looked) > 5000:
        _looked.clear()
    _looked[interaction.user.id] = time.monotonic()
    try:
        await tell_news(interaction)
    except Exception as e:
        _looked.pop(interaction.user.id, None)
        print(f'member news failed: {e}')


async def tell_news(interaction):
    who = {'discord_user_id': str(interaction.user.id)}
    items = (await api.get('/api/internal/news', **who))['items']
    if not items:
        return
    if not await answered(interaction):
        _looked.pop(interaction.user.id, None)           # the next thing they do, then
        return
    view = discord.ui.View(timeout=None)
    if any(i['asks'] for i in items):
        view.add_item(LetterboxdButton('mine'))
        view.add_item(LetterboxdButton('not'))
    await interaction.followup.send(embed=embeds.news_embed(items), view=view, ephemeral=True)
    await api.post('/api/internal/news', {**who, 'ids': [i['id'] for i in items]})


async def answered(interaction):
    """Wait until what they asked for has been answered: the first message after a
    "thinking…" takes its place, and that has to be the answer. False: not now (it
    opened a form, or never answered)."""
    deadline = time.monotonic() + WAIT_FOR_ANSWER
    while time.monotonic() < deadline:
        kind = interaction.response.type
        if kind is discord.InteractionResponseType.modal:
            return False
        if kind is discord.InteractionResponseType.deferred_channel_message:
            if not (await interaction.original_response()).flags.loading:
                return True
        elif kind is not None:
            return True
        await asyncio.sleep(1)
    return False


register(items=(LetterboxdButton,))
