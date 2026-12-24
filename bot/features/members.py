"""Your Letterboxd (under /profile), a club admin's Edit member, and telling someone
privately what an admin changed for them.

What an admin may change, and whether they may, is decided on the backend
(member_edits.py). Everything here is private: only the person who asked sees it,
and nothing about a member is posted in a channel.
"""
import asyncio
import time

import discord
from discord import app_commands

import embeds
import people_embeds
from film_embeds import day_and_time
from .shared import SITE_URL, InItsClub, api, client, discord_identity, reply_failure, tell
from . import diary_file, menu      # used at call time, so the order they load in doesn't matter

LINK_STYLE = discord.ButtonStyle.secondary


# ─── Your Letterboxd ──────────────────────────────────────────────────────────
# Under /profile. Never posted.

LETTERBOXD = '/api/internal/letterboxd'


@menu.screen('letterboxd', parent='profile')
async def your_letterboxd(m):
    s = await api.get(LETTERBOXD, **m.who)
    if s.get('set_by'):                                  # an admin connected it: is it yours?
        do = [menu.button("It's mine", menu.to('lb-mine', a='1'), 'yes'), menu.button('Not my account', menu.to('lb-mine', a='0'))]
    elif s['connected']:
        do = [menu.button('Change', menu.to('lb-connect', username=s['username'])), menu.button('Disconnect', menu.to('lb-off'))]
    else:
        do = [menu.button('Connect Letterboxd', menu.to('lb-connect'), 'yes')]
    return menu.Card(people_embeds.letterboxd_embed(s), [do, [menu.button('Which were at a theatre?', menu.to('lb-seen'))] if s.get('at_theatre') else [],
                                                         diary_file.buttons(s)],
                     site=('More on the site', f'{SITE_URL}/me?tab=settings#settings-connections'))


@menu.form('lb-connect', 'Connect Letterboxd', [menu.Field('username', 'Letterboxd username', 'Or a link to your profile', max=200)])
async def letterboxd_connect(m, username):
    await api.post(LETTERBOXD, {**m.who, 'username': username})
    return menu.to('letterboxd')


@menu.action('lb-off')
async def letterboxd_off(m):
    await api.delete(LETTERBOXD, m.who)
    return menu.to('letterboxd')


@menu.action('lb-mine')
async def letterboxd_mine(m, a='0'):
    """Whether the one an admin connected is theirs."""
    await api.post(f'{LETTERBOXD}/owner', {**m.who, 'mine': a == '1'})
    m.say("It's yours now, in every club you're in." if a == '1' else 'Disconnected, along with anything it added to your stubs.')
    return menu.to('letterboxd')


def _asked(items):
    """[(film, showing)] to ask about: one time for each theatre, as many as a list holds (the site has the rest)."""
    return [(g, o) for g in items for o in g['options'] if o['usual']][:25]


@menu.screen('lb-seen', parent='letterboxd')
async def letterboxd_seen(m):
    """Films in your diary that were playing here that day. The likely ones are ticked, and nothing's saved until you say."""
    rows = _asked((await api.get(f'{LETTERBOXD}/theatre', **m.who))['items'])
    likely, last = [f"{g['id']}:{o['showtime_id']}" for g, o in rows if o['showtime_id'] == g['pick']], max([g['id'] for g, _ in rows], default=0)
    return menu.Card(people_embeds.at_theatre_embed(rows), rows and [
        menu.pick('Seen at a theatre: tick any', [(g['title'], f"{g['id']}:{o['showtime_id']}", f"{day_and_time(o['start_time'])}, {o['theatre']}") for g, o in rows],
                  menu.to('lb-save', n=last), chosen=likely, least=0, most=len(rows)),
        ([menu.button('Save the ticked ones', menu.to('lb-save', n=last, a='ticked'), 'yes')] if likely else [])
        + [menu.button('None of them', menu.to('lb-save', n=last, a='none'))]])


@menu.action('lb-save')
async def letterboxd_save(m, n='0', a=''):
    """What's picked, the likely ones (`a`), or none. Only films that were on the list count as asked about: none newer than `n`."""
    rows = _asked([g for g in (await api.get(f'{LETTERBOXD}/theatre', **m.who))['items'] if g['id'] <= int(n)])
    seen = [p.split(':') for p in m.picked] if not a else [(g['id'], o['showtime_id']) for g, o in rows if a == 'ticked' and o['showtime_id'] == g['pick']]
    r = await api.post(f'{LETTERBOXD}/theatre', {**m.who, 'asked': list({g['id'] for g, _ in rows}), 'seen': {str(g): str(s) for g, s in seen}})
    titles = ', '.join(f"**{embeds.plain(o['title'])}**" for o in r['added'])
    m.say(f'On your stubs now: {titles}'[:1900] if titles else 'Saved.')
    return menu.to('letterboxd')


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
            self._button('Kernels', self.kernels)
        self._button('Add a watch', self.find_watch)
        self._button('Name here', self.name)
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

    def _button(self, label, callback):
        b = discord.ui.Button(label=label, style=LINK_STYLE, row=0)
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


class UsernameForm(InItsClub, discord.ui.Modal, title='Connect Letterboxd'):
    """Their username, typed by an admin."""
    username = discord.ui.TextInput(label='Letterboxd username, or a link to the profile', max_length=200)

    def __init__(self, save):
        super().__init__()
        self.save = save

    async def on_submit(self, interaction: discord.Interaction):
        await self.save(interaction, do='letterboxd', username=self.username.value)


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
# someone's /profile).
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
        view.add_item(menu.button("It's mine", menu.to('lb-mine', a='1'), 'yes'))
        view.add_item(menu.button('Not my account', menu.to('lb-mine', a='0')))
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
