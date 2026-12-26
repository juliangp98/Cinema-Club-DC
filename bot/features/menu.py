"""The menus: one private message that redraws itself, with Back and Home on every
screen. A feature adds screens to it and never touches the message.

    @menu.screen('film', parent='films', kind='films')        # what Back does with nowhere to go back to ('film?f': that one's);
    async def film(m, f, when='month'):                        #   kind: posting.py's, or none for never posted
        card = await api.get('/api/internal/…', **m.who)
        return menu.Card(film_embed(card), [
            [menu.button('+ Watchlist', menu.to('keep', f=f))],
            menu.pick('When', WHENS, m.same(when=menu.PICK), chosen=when),
        ], site=('Film page', url))

    @film.public                                               # the card "Post it here" puts in the channel, built
    async def film_card(p, f, when='month'):                   #   on its own: `p` knows the club, and no person
        return menu.Card(film_embed(await api.get('/api/internal/…')), [[menu.button("I'm in", menu.to('film', f=f))]])

    @menu.action('keep')                                       # does something, then says where to go: an address,
    async def keep(m, f):                                      #   a Card, or nothing (this screen again)
        await api.post('/api/internal/watch', {…})
        m.say('It\'s on your watchlist.')                      # a line above whatever is drawn next
        m.later(lambda: ask(m.interaction))                    # and a question of its own, once that's drawn

    @menu.form('search', 'Search', [menu.Field('q', 'What are you looking for?', max=40)])
    async def search(m, q):                                    # a pop-up with text boxes; its button is
        return menu.to('found', q=q)                           #   menu.button('Search', menu.to('search'))

    @menu.command('films', 'What\'s on, …')                    # typed: the same screen, and the public card with it
    async def films(interaction, film: str = None, show: menu.SHOW = None):       # where that's what the club chose
        await menu.open(interaction, 'film', show, f=film)

How it holds together:
- A screen's address is its name and what it was asked ('film?f=12&when=week'). It's all there is: a
  screen draws the same thing from the same address, so anything picked at random is an action's to pick.
- Every button carries the address it goes to, and the message's own Home and Back buttons carry where it is
  and how it got there. Nothing is kept in memory, so menus go on working after a restart. A button's id
  holds 100 characters: keep names and answers short. to() refuses what won't fit; fit() cuts typed words until they do.
- In a server it's that server's club; in a DM, the one the buttons carry, if whoever presses is in it
  (shared.enter, before any button here is made).
- Discord is answered first, always. What takes over a second (or says slow=True) shows "One second…".
- menu.Sorry('…') anywhere gives those words. A backend that can't be reached gives Try again.
- Up to four rows a screen, five buttons or one list in each; the last row is the frame's.
- `members=True` on a screen, an action or a form (or on one button or list): it's for joining in, so whoever's read-only
  in the club isn't shown the way to it, and is told why. ('quietly': not told, where the screen's for something else.)
- `anywhere=True`: works in a server that isn't connected to a club, too, and in a DM from somebody who's in none.
"""
import asyncio
import inspect
import re
from urllib.parse import unquote

import discord
from discord import app_commands

import embeds
import site_links
from wording import plain
from .shared import (SITE_URL, InItsClub, Unreached, api, api_failure, client, club, club_of, discord_identity, dm_clubs, manages_server,
                     no_club_words, register, takes_part, use_club)

# Over the first card with a game on it, for somebody whose press just made their account
FIRST_TIME = (f"-# First time here? You're set up, with {{}} 🍿 to start and no sign-up. If you use the site with an email already, "
              f"[connect Discord there](<{SITE_URL}/me?tab=settings&page=account>) and it's all one account.")
PATIENCE = 1.2                   # seconds before a screen says it's coming
FORM_WAIT = 2                    # and for what's in a form: it has to be the first answer, and Discord waits 3
LONGEST = 88                     # an address, so that any button's id (100) can hold it
PICK = object()                  # in a list's address: whatever is picked goes here
NOTHING = '-'                    # what Discord gets for a choice of '' (it won't take an empty one)
HOME = 'home'
LOOK_ON = "-# You're read-only in this club. To RSVP, vote or play, ask an admin."
SHOW = app_commands.Choice[str]  # the `show:` option of a typed command (menu.command adds its two choices)
SHOW_CHOICES = [app_commands.Choice(name='Only me', value='me'), app_commands.Choice(name='The channel', value='channel')]
COMMANDS = set()                 # the commands that open menus: each screen says for itself where it works

_places = {}                     # name → Screen | Action | Form


class Sorry(Exception):
    """What to say instead of a screen, in words."""


# ─── Addresses ────────────────────────────────────────────────────────────────

def _safe(value):
    return '~' if value is PICK else re.sub(r'[%&=?|~\n]', lambda c: f'%{ord(c[0]):02X}', '1' if value is True else str(value))


def to(name, **args):
    """The address of a screen, an action or a form. Leaves out what's empty."""
    place = _places[name]
    if unknown := set(args) - set(place.takes):
        raise TypeError(f'{name} takes no {", ".join(sorted(unknown))}')
    said = '&'.join(f'{k}={_safe(args[k])}' for k in place.takes if args.get(k) not in (None, '', False))
    at = f'{name}?{said}' if said else name
    if len(at) > LONGEST:
        raise ValueError(f'too long for a button: {at}')
    return at


def fit(name, words, **args):
    """The same, with one answer that's typed words (`words`: its name) cut short until it all fits."""
    while True:
        try:
            return to(name, **args)
        except ValueError:
            if not args.get(words):
                raise
            args[words] = args[words][:-1].rstrip()


def _plain(at):
    """A screen's address the one way it's written: nothing that's empty, the usual, or not its own. (So the same card is known for the same.)"""
    place, args = _places.get(_name(at)), read(at)[1]
    if not isinstance(place, Screen):
        return at
    return to(place.name, **{k: args[k] for k in place.takes if args.get(k) and args[k] != place.usual.get(k)})


def read(at):
    """(name, {what: value}) of an address."""
    name, _, said = at.partition('?')
    return name, {k: unquote(v) for k, _, v in (part.partition('=') for part in said.split('&') if part)}


def _name(at):
    return at.partition('?')[0]


def above(at):
    """The address of a screen's parent. One that's about the same thing says what they share: 'challenge?c'."""
    name, _, shared = getattr(_places.get(_name(at)), 'parent', HOME).partition('?')
    return to(name, **{k: read(at)[1].get(k) for k in shared.split('&') if k})


def known(name):
    """Whether there's a screen, an action or a form called this."""
    return name in _places


def _step(trail, here, there):
    """The way back from `there`, coming from `here` (None, from a post: there's no way back, and Back does
    what it does after a typed command). A filter isn't a step, and going somewhere you've been cuts the way back to it."""
    if here is None:
        return []
    return trail if _name(there) == _name(here) else _cut([*trail, here], there)


def _cut(steps, there):
    """The way there, without having been there already."""
    return next((steps[:n] for n, at in enumerate(steps) if _name(at) == _name(there)), steps)


# ─── What a feature adds ──────────────────────────────────────────────────────

class _Place:
    """A screen, an action or a form: a name, and the function behind it."""
    def __init__(self, name, fn, anywhere=False, slow=False, members=False):
        if name in _places or not re.fullmatch(r'[a-z0-9-]{1,16}', name):
            raise ValueError(f'a menu name taken, or not a short one: {name}')
        self.name, self.fn, self.anywhere, self.slow, self.members = name, fn, anywhere, slow, members
        self.takes = list(inspect.signature(fn).parameters)[1:]
        self.usual = {k: p.default for k, p in inspect.signature(fn).parameters.items()}
        _places[name] = self

    async def __call__(self, m, args):
        return await self.fn(m, **{k: v for k, v in args.items() if k in self.takes})


class Screen(_Place):
    def __init__(self, name, fn, parent, kind, **how):
        super().__init__(name, fn, **how)
        self.parent, self.kind, self.card = parent, kind, None

    def public(self, fn):
        """The card everyone sees, when this screen is posted."""
        self.card = fn
        return fn


class Action(_Place):
    pass


class Form(_Place):
    def __init__(self, name, fn, title, fields, **how):
        super().__init__(name, fn, **how)
        self.title, self.fields = title, fields


def screen(name, parent=HOME, kind=None, anywhere=False, slow=False, members=False):
    return lambda fn: Screen(name, fn, parent, kind, anywhere=anywhere, slow=slow, members=members)


def action(name, anywhere=False, slow=False, members=False):
    return lambda fn: Action(name, fn, anywhere=anywhere, slow=slow, members=members)


def form(name, title, fields, anywhere=False, slow=False, members=False):
    """`fields`: up to five Fields, or `async def (m, …) -> [Field]` when what's in
    them has to be looked up (one quick read: past FORM_WAIT they're told it couldn't be reached).
    The function gets what was typed, by each field's key; one given in the address is filled in already."""
    return lambda fn: Form(name, fn, title, fields, anywhere=anywhere, slow=slow, members=members)


class Field:
    """A box in a form: words, or (`options`) one of a list."""
    def __init__(self, key, label, hint=None, value=None, required=True, long=False, max=None, options=None):
        self.key, self.label, self.hint, self.value = key, label, hint, value
        self.required, self.long, self.max, self.options = required, long, max, options

    def made(self, value=None):
        value = value or self.value
        if self.options:
            box = discord.ui.Select(custom_id=self.key, required=self.required, options=_options(self.options, value))
        else:
            box = discord.ui.TextInput(custom_id=self.key, required=self.required, default=str(value or '')[:self.max] or None,
                                       max_length=self.max, style=discord.TextStyle.paragraph if self.long else discord.TextStyle.short)
        return discord.ui.Label(text=self.label, description=self.hint, component=box)


class Card:
    """What a screen shows: an embed, up to four rows (a list of buttons, or one list to
    pick from), a link to the same thing on the site, and a picture. `post=False`: there's
    nothing here to post after all. `own`: the person's own Always or Never for this kind.
    `last`: up to three buttons for the frame's own row, before Back and Home, on a screen whose
    four rows are all lists. `posted`: on a public card, an async function (of the press) for once it's gone up."""
    def __init__(self, embed=None, rows=(), site=None, file=None, text=None, post=True, own=None, last=(), posted=None):
        self.embed, self.rows, self.site, self.file, self.text = embed, [r for r in rows if r], site, file, text
        self.post, self.own, self.last, self.posted = post, own, [b for b in last if b], posted


class Menu:
    """Who's asking, for what, and where. For an action or a form, `here` is the screen it was pressed on
    (None: on a post in the channel, or anything else that isn't their menu)."""
    def __init__(self, interaction, at, picked=(), here=None):
        self.interaction, self.at, self.notes, self.after, self.picked, self.here = interaction, at, [], [], list(picked), here
        self.uid, self.name = str(interaction.user.id), getattr(interaction.user, 'display_name', None) or interaction.user.name
        self.dm = not getattr(interaction, 'guild_id', None)

    @property
    def who(self):
        """What every personal call to the backend sends (and the club it's for)."""
        return discord_identity(self.interaction)

    async def takes_part(self):
        """Whether they may join in here. (Read-only in the club: they may not.)"""
        return await takes_part(self.interaction)

    @property
    def manages(self):
        """Whether they run the Discord server."""
        return manages_server(self.interaction)

    def say(self, words):
        """A line above whatever is drawn next."""
        self.notes.append(words)

    def later(self, ask):
        """Something to send once the screen's drawn: an async function of no arguments. (Before
        that, Discord would put it where the menu goes.)"""
        self.after.append(ask)

    def same(self, **changes):
        """This screen, asked for something else."""
        name, args = read(self.at)
        return to(name, **{**{k: v for k, v in args.items() if k in _places[name].takes}, **changes})

    def starts(self, kind, own=None):
        """Where an answer of this kind starts here: 'me' or 'channel'."""
        return posting.start(self.interaction, kind, own=own)


class Public:
    """What a card everyone sees is built from: its address, and which channel it's going in (for
    wording.pick_in: not the same line there twice). The club is the current one. There's no person
    here, so nothing of theirs can end up on it."""
    def __init__(self, at, channel=None):
        self.at, self.channel = at, channel

    def __getattr__(self, name):
        raise AttributeError(f'a card everyone sees has no {name}')


# ─── Buttons and lists ────────────────────────────────────────────────────────

STYLES = {None: discord.ButtonStyle.secondary, 'main': discord.ButtonStyle.primary, 'yes': discord.ButtonStyle.success,
          'no': discord.ButtonStyle.danger}


def button(label, at, style=None, disabled=False, members=False):
    """A button to an address. `style`: 'main', 'yes' or 'no'. `members`: only for whoever may join in, wherever it goes."""
    made = MenuButton(at, label=label, style=STYLES[style], disabled=disabled)
    made.members = members
    return made


def link(label, url):
    return discord.ui.Button(label=label, url=url)


def _options(options, chosen=None):
    out = []
    for o in options:
        label, value, about = (*o, None)[:3]
        out.append(discord.SelectOption(label=str(label)[:100], value=str(value) or NOTHING, description=str(about)[:100] if about else None,
                                        default=str(value) in (chosen if isinstance(chosen, (list, set, tuple)) else [str(chosen or '')])))
    return out


def _chosen(value):
    """What a list's choice stands for."""
    return '' if value == NOTHING else str(value)


def pick(says, options, at, chosen=None, least=1, most=1, members=False):
    """A list to pick from: options are (label, value) or (label, value, about), 25 at most; a value of ''
    is "none of them", and '@' with an address goes there instead (a form, for "Other…"). What's picked goes
    in the address where menu.PICK is; an action also has it in `m.picked` (for several)."""
    made = MenuPick(at, placeholder=says[:150], options=_options(options, chosen), min_values=least, max_values=min(most, len(options)))
    made.members = members
    return made


def people(says, at, least=1, most=1, chosen=()):
    """A list of the server's members: their Discord ids are in the action's `m.picked`. `chosen`: who's in it already."""
    return MenuPeople(at, placeholder=says[:150], min_values=least, max_values=most, default_values=[
        discord.SelectDefaultValue(id=int(uid), type=discord.SelectDefaultValueType.user) for uid in list(chosen)[:most]])


class MenuButton(discord.ui.DynamicItem[discord.ui.Button], template=r'm(?P<open>o?):(?P<club>\d*):(?P<at>.+)'):
    """Goes somewhere. `mo:`, on a card in the channel, opens it for whoever pressed."""
    def __init__(self, at, club_id=None, **look):
        super().__init__(discord.ui.Button(custom_id=f'm:{club_id or club() or ""}:{at}', **look))
        self.at, self.open = at, False

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        made = cls(match['at'], label='…')
        made.open = bool(match['open'])
        return made

    async def callback(self, interaction: discord.Interaction):
        await press(interaction, self.at, self.open)


class _MenuList:
    """What the two lists share."""
    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        made = cls(match['at'])
        made.open = bool(match['open'])
        return made

    async def callback(self, interaction: discord.Interaction):
        picked = [_chosen(v) for v in (interaction.data or {}).get('values') or []]
        if picked and picked[0][:1] == '@' and known(_name(picked[0][1:])):
            await press(interaction, picked[0][1:], self.open)
            return
        await press(interaction, self.at.replace('~', _safe(picked[0]) if picked else ''), self.open, picked)


class MenuPick(_MenuList, discord.ui.DynamicItem[discord.ui.Select], template=r'm(?P<open>o?)s:(?P<club>\d*):(?P<at>.+)'):
    def __init__(self, at, options=None, **look):
        super().__init__(discord.ui.Select(custom_id=f'ms:{club() or ""}:{at}', options=options or [discord.SelectOption(label='…', value='0')], **look))
        self.at, self.open = at, False


class MenuPeople(_MenuList, discord.ui.DynamicItem[discord.ui.UserSelect], template=r'm(?P<open>o?)u:(?P<club>\d*):(?P<at>.+)'):
    def __init__(self, at, **look):
        super().__init__(discord.ui.UserSelect(custom_id=f'mu:{club() or ""}:{at}', **look))
        self.at, self.open = at, False


class MenuBack(discord.ui.DynamicItem[discord.ui.Button], template=r'mb:(?P<club>\d*):(?P<trail>.*)'):
    """Where you were. Holds the way back (the oldest steps are forgotten when there's no room)."""
    def __init__(self, trail=()):
        steps, start = list(trail), f'mb:{club() or ""}:'
        while len(start + '|'.join(steps)) > 100:
            steps.pop(0)
        super().__init__(discord.ui.Button(label='Back', custom_id=start + '|'.join(steps), style=discord.ButtonStyle.secondary))
        self.trail = steps

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls([at for at in match['trail'].split('|') if at])

    async def callback(self, interaction: discord.Interaction):
        here, _ = _state(interaction)
        await press(interaction, self.trail[-1] if self.trail else above(here), trail=self.trail[:-1])


class MenuHome(discord.ui.DynamicItem[discord.ui.Button], template=r'mh:(?P<club>\d*):(?P<here>.*)'):
    """The start. Holds where the menu is now."""
    def __init__(self, here):
        super().__init__(discord.ui.Button(label='Home', custom_id=f'mh:{club() or ""}:{here}', style=discord.ButtonStyle.secondary))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['here'])

    async def callback(self, interaction: discord.Interaction):
        await press(interaction, HOME, trail=())


class MenuPost(discord.ui.DynamicItem[discord.ui.Button], template=r'mp:(?P<club>\d*)'):
    """Puts this screen's card in the channel."""
    def __init__(self, label='…', main=False):
        super().__init__(discord.ui.Button(label=label, custom_id=f'mp:{club() or ""}', style=STYLES['main' if main else None]))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls()

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        here, trail = _state(interaction)
        await _put(interaction, _posted(interaction, here, trail))


class MenuTakeDown(discord.ui.DynamicItem[discord.ui.Button], template=r'mx:(?P<club>\d*):(?P<channel>\d+):(?P<message>\d+)'):
    """Takes back what you posted from here."""
    def __init__(self, channel_id, message_id):
        super().__init__(discord.ui.Button(label='Take it down', custom_id=f'mx:{club() or ""}:{channel_id}:{message_id}',
                                           style=discord.ButtonStyle.secondary))
        self.channel_id, self.message_id = channel_id, message_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match['channel']), int(match['message']))

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        here, trail = _state(interaction)

        async def down():
            wrong = await posting.take_down(interaction, self.channel_id, self.message_id)
            return await _screen(interaction, here, trail, [wrong or 'Taken down.'])
        await _put(interaction, down())


# ─── Drawing ──────────────────────────────────────────────────────────────────

def _is_menu(interaction):
    """Whether the message pressed is somebody's own menu, to redraw. Never one that others see."""
    msg = getattr(interaction, 'message', None)
    return msg is not None and (not interaction.guild_id or bool(getattr(getattr(msg, 'flags', None), 'ephemeral', False)))


def _state(interaction):
    """(where the menu is, the way back), off its own Home and Back buttons."""
    here, trail = HOME, []
    for row in getattr(getattr(interaction, 'message', None), 'components', None) or ():
        for c in getattr(row, 'children', ()):
            held = (getattr(c, 'custom_id', None) or '').split(':', 2)
            if held[0] == 'mh':
                here = held[2] or HOME
            elif held[0] == 'mb':
                trail = [at for at in held[2].split('|') if at]
    return here, trail


def _waiting():
    return {'content': None, 'embed': discord.Embed(description='One second…', colour=embeds.AMBER), 'view': None, 'attachments': []}


async def press(interaction, at, new=False, picked=(), trail=None):
    """Go to an address: over the menu it was pressed on, or (`new`, or from anything
    that isn't a menu) in a message of its own, for whoever pressed."""
    place, here, back = _places.get(_name(at)), *_state(interaction)
    if isinstance(place, Form):
        try:
            made = await asyncio.wait_for(_form(interaction, place, at, new), FORM_WAIT)
        except Exception as e:
            await interaction.response.send_message(_why(e, at), ephemeral=True)
            return
        await interaction.response.send_modal(made)
        return
    over = not new and _is_menu(interaction)
    if not over:
        here, back = None, []
        await interaction.response.defer(ephemeral=True, thinking=True)
    elif getattr(place, 'slow', False):
        await interaction.response.edit_message(**_waiting())
    else:
        await interaction.response.defer()
    await _put(interaction, _go(interaction, at, here, back, picked, trail), over)
    await alerts.ask_waiting(interaction)


async def open(interaction, name, show=None, **args):
    """A typed command's answer: its screen, for whoever typed it, and the card everyone sees when that's
    what they picked (`show`), or else what the club has this kind do."""
    at, place = to(name, **args), _places[name]
    await interaction.response.defer(ephemeral=True, thinking=True)

    async def opened():
        drawn = await _screen(interaction, at, [])
        kind = _places[_name(drawn.at)].kind
        if kind and drawn.card.post and posting.start(interaction, kind, getattr(show, 'value', show), drawn.card.own) == 'channel':
            drawn.notes += await _post(interaction, drawn.at, quiet=True)
        elif getattr(show, 'value', show) == 'channel' and not kind:
            drawn.notes.append('This one is only for you, so it isn\'t in the channel.')
        return drawn
    assert isinstance(place, Screen)
    await _put(interaction, opened(), over=False)


async def _put(interaction, work, over=True):
    """Draw `work` over the message, saying it's coming if it takes a moment."""
    task = asyncio.ensure_future(work)
    if over:
        await asyncio.wait({task}, timeout=PATIENCE)
        if not task.done():
            try:
                await interaction.edit_original_response(**_waiting())
            except discord.HTTPException:
                pass
    drawn = await task
    try:
        await interaction.edit_original_response(**await drawn.message(interaction))
    except discord.NotFound:
        pass                                     # they closed it
    except Exception as e:
        print(f'menu: {drawn.at} not drawn: {e!r}')
        await interaction.edit_original_response(**await _Drawn(drawn.at, drawn.trail, _trouble(drawn.at, 'That screen didn\'t come out right.')).message(interaction))
    for ask in drawn.after:
        try:
            await ask()
        except Exception as e:
            print(f'menu: after {drawn.at}: {e!r}')


async def _go(interaction, at, here, back, picked=(), trail=None):
    """Whatever is at an address: a screen, or an action and then the screen it leads to."""
    place = _places.get(_name(at))
    if not isinstance(place, (Action, Form)):
        drawn = await _screen(interaction, at, _step(back, here, at) if trail is None else list(trail))
        last = [above(here)] if trail is not None and here else []
        while last and drawn.at == _plain(here):            # Back, to one that sends them on to where they are (a draft that's a poll now, a bet that's made)
            drawn = await _screen(interaction, drawn.trail[-1] if drawn.trail else last.pop(), drawn.trail[:-1])
        return drawn
    return await _do(interaction, place, at, read(at)[1], here, back, picked)


async def _do(interaction, place, at, args, here, back, picked=()):
    m, there = Menu(interaction, at, picked, here), None
    try:
        if _nowhere(interaction, place):
            raise Sorry(no_club_words(interaction))
        there = await place(m, args)
    except Exception as e:
        m.say(_why(e, at))
    if isinstance(there, Card):
        return _Drawn(here or HOME, back, there, m.notes, m.after)
    there = there or here or HOME
    return await _screen(interaction, there, _step(back, here, there), m.notes, m.after)


def _nowhere(interaction, place):
    """Whether this needs a club, and there isn't one: the server's not connected, or in a DM they're in none."""
    return club_of(interaction) is None and not place.anywhere


def _why(e, at):
    """What went wrong, in words."""
    if isinstance(e, Sorry):
        return str(e)
    if not hasattr(e, 'status'):
        print(f'menu: {at} failed: {e!r}')
    return api_failure(e)


def _trouble(at, words, again=True):
    return Card(discord.Embed(description=words, colour=embeds.AMBER), [[button('Try again', at)]] if again else [], post=False)


async def _screen(interaction, at, trail, notes=(), after=()):
    """Draw a screen (or the one it sends you on to)."""
    notes, after = list(notes), list(after)
    for _ in range(4):
        at = _plain(at)
        place, args = _places.get(_name(at)), read(at)[1]
        if not isinstance(place, Screen):
            at, trail = HOME, []
            notes.append('That part of the menu has moved. Here\'s the start.')
            continue
        m = Menu(interaction, at)
        try:
            card = _trouble(at, no_club_words(interaction), again=False) if _nowhere(interaction, place) else await place(m, args)
        except Exception as e:
            card = _trouble(at, _why(e, at), again=not isinstance(e, Sorry) and not 400 <= getattr(e, 'status', 500) < 500)      # (refused: it would be again)
        notes += m.notes
        after += m.after
        if not isinstance(card, str):
            break
        at, trail = card, _cut(trail, card)
    return _Drawn(at, trail, card, notes, after)


def _for_members(item):
    at = getattr(item, 'at', None)
    return getattr(item, 'members', False) or (at and getattr(_places.get(_name(at)), 'members', False))


async def _theirs(interaction, rows):
    """(the rows without what isn't theirs to press, whether to say why). Only asked about when it matters."""
    rows = [list(r) if isinstance(r, (list, tuple)) else [r] for r in rows]
    joining = {m for row in rows for item in row if (m := _for_members(item))}
    if not joining or await takes_part(interaction):
        return rows, False
    return [[item for item in row if not _for_members(item)] for row in rows], True in joining


class _Drawn:
    """A screen, ready to be a message."""
    def __init__(self, at, trail, card, notes=(), after=()):
        self.at, self.trail, self.card, self.notes, self.after = at, trail, card, list(notes), list(after)
        self.club = club()                               # a screen in a DM can turn out to be about another club's thing

    async def message(self, interaction):
        """What to make the message: the notes, the card, and the frame's own row under it."""
        if not interaction.guild_id:
            use_club(self.club)
        card, place = self.card, _places.get(_name(self.at))
        (*rows, last), fewer = await _theirs(interaction, [*self.card.rows, self.card.last])
        if self.at != HOME:
            last += [MenuBack(self.trail), MenuHome(self.at)]
        if getattr(place, 'kind', None) and card.post and posting.label(interaction):
            up = posting.is_up(interaction, self.at)
            if up and up.by == interaction.user.id:
                last += [link('See it', up.url), MenuTakeDown(up.channel_id, up.message_id)]
            else:
                last.append(MenuPost(posting.label(interaction), posting.start(interaction, place.kind, own=card.own) == 'channel'))
        if card.site:                                        # (only they see this message: a link to a game signs them in)
            label, url = card.site
            last.append(link(label, await site_links.signed_in(api, url, SITE_URL, discord_identity(interaction),
                                                               lambda got: self.notes.insert(0, FIRST_TIME.format(got['kernels'])))))
        embed = card.embed
        if embed is not None and club() and not interaction.guild_id and not embed.author.name:
            name = await _which_club(interaction)
            if name:
                embed.set_author(name=name[:256])           # in a DM nothing else says which club this is
        words = '\n'.join([*self.notes, *([LOOK_ON] if fewer else []), *([card.text] if card.text else [])])
        return {'content': words[:2000] or None, 'embed': embed, 'view': view_of([*rows, last]),
                'attachments': [card.file] if card.file else []}


async def _which_club(interaction):
    """The club's name, for somebody who's in more than one."""
    try:
        clubs = await dm_clubs(interaction.user.id)
    except Unreached:
        return None
    return next((c['name'] for c in clubs if len(clubs) > 1 and c['id'] == club()), None)


def view_of(rows, public=False):
    """The rows as Discord takes them. `public`: for a card in the channel, whose buttons open a menu of your own."""
    view, seen = discord.ui.View(timeout=None), set()
    for n, row in enumerate(r for r in rows if r):
        for item in row if isinstance(row, (list, tuple)) else [row]:
            if public and isinstance(item, (MenuButton, MenuPick, MenuPeople)):
                apart(item)
            held = getattr(item, 'custom_id', None)
            if held and held in seen:                                 # Discord takes each id once: two buttons to the same place
                item.custom_id = held = f"{held}{'&' if '?' in held else '?'}_={len(seen)}"
            seen.add(held)
            item.row = n
            view.add_item(item)
    return view


def apart(item):
    """Pressed, it answers in a message of its own, and this one stays."""
    item.custom_id, item.open = f'mo{item.custom_id[1:]}', True
    return item


async def dm(user, group_id, embed, rows=list, about=None):
    """Send somebody a card by DM, with a menu's buttons under it: in a DM those have to say which club they're for, so
    `rows` is a function, called once that's settled. (None: no club in particular.) Everything sent like this
    can be stopped from right there: `about`, what kind it is (notify.TYPES), or several as [(what it's called, kind)]."""
    use_club(group_id)
    view = view_of(rows())
    await user.send(embed=embed, view=my_alerts(view or discord.ui.View(timeout=None), about))


def my_alerts(view, about=None, row=None):
    """Under a DM: "Stop these DMs", and "My alerts", where all of them are. After its other buttons if there's room by the last of them,
    else in a row of their own. Several kinds in one DM have a list to pick from."""
    made = [button('My alerts', to('alerts'))]
    if isinstance(about, str):
        made.insert(0, apart(button('Stop these DMs', to('dm-stop', k=about))))
    elif about:
        several = apart(pick('Stop DMs about…', about, to('dm-stop', k=PICK)))
        several.row = max((item.row if item.row is not None else item._rendered_row for item in view.children), default=-1) + 1
        view.add_item(several)
    if row is None:
        full = {}                                                     # each row's width: a button is one of five, a list is all of it
        for item in view.children:
            at = item.row if item.row is not None else item._rendered_row
            full[at] = full.get(at, 0) + item.width
        last = max(full, default=0)
        row = last if full.get(last, 0) + len(made) <= 5 else last + 1
    for item in made if row < 5 else ():
        item.row = row
        view.add_item(item)
    return view


# ─── In the channel ───────────────────────────────────────────────────────────

async def _post(interaction, at, quiet=False):
    """Post a screen's card; what to say about it, as notes. `quiet`: nothing when it went well."""
    name, args = read(at)
    place = _places[name]
    try:
        unsigned = await _unsigned(interaction)      # the card's built with nobody asking: so first, may they? (An old menu's no proof)
        card = await place.card(Public(at, getattr(interaction, 'channel_id', None)), **{k: v for k, v in args.items() if k in place.takes})
        up = await posting.post(interaction, at, {'content': card.text, 'embed': card.embed, 'file': card.file,
                                                  'view': view_of(card.rows + ([[link(*card.site)]] if card.site else []), public=True)}, unsigned)
    except Exception as e:
        return [_why(e, f'posting {at}') if isinstance(e, Sorry) or hasattr(e, 'body') else _unposted(at, e)]
    if up and up.new and card.posted:
        try:
            await card.posted(interaction, up)
        except Exception as e:
            print(f'menu: after posting {at}: {e!r}')
    return [] if quiet and up and up.new else [_went_up(interaction, up)]


async def _unsigned(interaction):
    """Whether what they put up doesn't say who did: they keep their name out of the club's channel. Raises for somebody who isn't one of its people."""
    return bool(club() and (await api.get('/api/internal/clubs/mine', **discord_identity(interaction))).get('unsigned'))


def _went_up(interaction, up):
    """How posting.post went, in words."""
    if up is None:
        return 'It\'s on its way.'
    if not up.new:
        return f"{'You' if up.by == interaction.user.id else plain(up.name) if up.name else 'Somebody'} posted this a little while ago: {up.url}"
    return 'Posted.'


async def put_up(interaction, key, card, posted):
    """For an action that posts something itself (a screen's own card is the frame's to post): how it went, in
    words. `posted`: an async function for when it's gone up, and wasn't there already."""
    try:
        up = await posting.post(interaction, key, card, await _unsigned(interaction))
    except Exception as e:
        return _unposted(key, e)
    if up and up.new:
        await posted()
    return _went_up(interaction, up)


def _unposted(at, e):
    print(f'menu: posting {at} failed: {e!r}')
    return "I couldn't post that here. Try again in a bit."


async def _posted(interaction, here, trail):
    return await _screen(interaction, here, trail, await _post(interaction, here))


# ─── Forms ────────────────────────────────────────────────────────────────────

async def _form(interaction, place, at, new):
    if _nowhere(interaction, place):
        raise Sorry(no_club_words(interaction))
    if place.members and not _is_menu(interaction) and not await takes_part(interaction):      # on a post everyone sees, so it couldn't be left out: told before they type
        raise Sorry(LOOK_ON)
    args = read(at)[1]
    fields = place.fields
    if callable(fields):
        here = _state(interaction)[0] if _is_menu(interaction) else None
        fields = await fields(Menu(interaction, at, here=here), **{k: v for k, v in args.items() if k in inspect.signature(fields).parameters})
    return MenuForm(place, at, fields, new)


class MenuForm(InItsClub, discord.ui.Modal):
    def __init__(self, place, at, fields, new=False):
        super().__init__(title=place.title[:45], timeout=1800)
        self.place, self.at, self.new, self.club_id = place, at, new, club()
        given = read(at)[1]
        self.boxes = {f.key: f.made(given.get(f.key)) for f in fields}
        for box in self.boxes.values():
            self.add_item(box)

    async def on_submit(self, interaction: discord.Interaction):
        over = not self.new and _is_menu(interaction)
        if over:
            await interaction.response.defer()
        else:
            await interaction.response.defer(ephemeral=True, thinking=True)
        here, back = _state(interaction) if over else (None, [])
        said = {k: (b.component.value or '').strip() if isinstance(b.component, discord.ui.TextInput) else _chosen((b.component.values or [''])[0])
                for k, b in self.boxes.items()}
        await _put(interaction, self.filled(interaction, said, here, back), over)

    async def filled(self, interaction, said, here, back):
        return await _do(interaction, _Filled(self.place, said), self.at, read(self.at)[1], here, back)


class _Filled:
    """A form, with what was typed in it: from here on it's an action."""
    def __init__(self, place, said):
        self.place, self.said, self.anywhere = place, said, place.anywhere

    async def __call__(self, m, args):
        return await self.place.fn(m, **{**{k: v for k, v in args.items() if k in self.place.takes}, **self.said})


# ─── Typed commands ───────────────────────────────────────────────────────────

def command(name, description):
    """A command that opens a menu. It works everywhere; its screens say where they do. An
    option `show: menu.SHOW` gets its two choices and its words here, so they're the same on all of them."""
    COMMANDS.add(name)

    def made(fn):
        if 'show' in inspect.signature(fn).parameters:
            fn = app_commands.describe(show='Who sees the answer (normally: what the club chose for this)')(fn)
            fn = app_commands.choices(show=SHOW_CHOICES)(fn)
        return client.tree.command(name=name, description=description)(fn)
    return made


register(items=(MenuButton, MenuPick, MenuPeople, MenuBack, MenuHome, MenuPost, MenuTakeDown))

from . import alerts, posting      # noqa: E402 — last: features that load while these do find everything above
