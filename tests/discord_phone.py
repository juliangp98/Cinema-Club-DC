"""Somebody in Discord with the bot's menu open: what they'd see, and pressing it.

    phone = Phone('ana', uid=71)
    phone.type(bot.films, film='Heat')          # a slash command, through the bot's own check
    phone.press('Going')                        # a button, by what it says
    phone.pick('When', 'weekend')               # a list, by its placeholder (and an option's value)
    phone.fill(q='noir')                        # the form that opened
    phone.words, phone.embed, phone.labels      # what's on the screen now
    phone.channel.up                            # what everyone sees: [Post], newest last

Each press is rebuilt from the button's id, as after a restart, and every screen is
checked against Discord's limits as it's drawn. `phone.also`: private messages beside the menu.
"""
import asyncio
import itertools
import re
from types import SimpleNamespace as NS

import discord

from helpers import FakeInteraction

ids = itertools.count(70001)


def parts(view):
    """A view's buttons and lists, by row."""
    rows = {}
    for item in view.children if view else ():
        inner = getattr(item, 'item', item)
        placed = [x for x in (inner.row, item.row, item._rendered_row, 0) if x is not None]        # (discord.py finds room for one that doesn't say)
        rows.setdefault(placed[0], []).append(item)
    return [rows[n] for n in sorted(rows)]


OWN_ICON = re.compile(r'<a?:\w+:\d+>')


def words_only(embed):
    """The parts of an embed that show an icon's code instead of the icon, or might."""
    if embed is None:
        return []
    return [w for w in (embed.title, embed.footer.text, embed.author.name, *(f.name for f in embed.fields)) if w]


def said_on(item):
    """Everything on a button or a list, its emoji too: one Discord doesn't know gets the whole message refused."""
    on = [item, *getattr(item, 'options', ())]
    return [str(w) for x in on for w in (getattr(x, k, None) for k in ('label', 'emoji', 'placeholder', 'description')) if w]


def check(content=None, embed=None, view=None, **_):
    """Everything Discord would refuse this message for, or show as raw code."""
    assert content or embed, 'an empty message'
    assert len(content or '') <= 2000
    if embed is not None:
        assert len(embed) <= 6000 and len(embed.title or '') <= 256 and len(embed.description or '') <= 4096, (len(embed), embed.title)
        assert len(embed.fields) <= 25 and len((embed.footer and embed.footer.text) or '') <= 2048
        assert all(0 < len(f.name) <= 256 and 0 < len(f.value) <= 1024 for f in embed.fields), [(f.name, len(f.value)) for f in embed.fields]
        assert embed.title or embed.description or embed.fields or embed.image, 'an empty embed'
    rows, seen = parts(view), []
    for words in (*words_only(embed), *(w for row in rows for i in row for w in said_on(getattr(i, 'item', i)))):
        assert not OWN_ICON.search(words), f"the bot's own icon where it doesn't belong (icon_set.py): {words}"
    assert len(rows) <= 5
    for row in rows:
        inner = [getattr(i, 'item', i) for i in row]
        lists = [i for i in inner if not isinstance(i, discord.ui.Button)]
        assert len(inner) <= (1 if lists else 5), [getattr(i, 'label', i) for i in inner]
        for i in inner:
            if isinstance(i, discord.ui.Button):
                assert i.label and len(i.label) <= 80, i.label
            elif isinstance(i, discord.ui.Select):
                assert 1 <= len(i.options) <= 25 and len(i.placeholder or '') <= 150
                values = [o.value for o in i.options]
                assert len(set(values)) == len(values), f'the same value twice: {values}'
                assert all(len(o.label) <= 100 and len(o.value) <= 100 and len(o.description or '') <= 100 for o in i.options)
                assert sum(o.default for o in i.options) <= i.max_values <= len(i.options)
            if getattr(i, 'url', None):
                assert len(i.url) <= 512
            else:
                assert 1 <= len(i.custom_id) <= 100, i.custom_id
                seen.append(i.custom_id)
    assert len(set(seen)) == len(seen), f'an id twice: {seen}'


class Post:
    """A message, in the channel or somebody's own."""
    def __init__(self, channel, private, **said):
        self.id, self.channel, self.private = next(ids), channel, private
        self.flags = NS(ephemeral=private)
        self.jump_url = f'https://discord.com/channels/900/{getattr(channel, "id", 0)}/{self.id}'
        self.said = {'content': None, 'embed': None, 'view': None, 'files': [], **said}
        self.reactions = []

    async def add_reaction(self, emoji):
        self.reactions.append(NS(emoji=emoji, me=True))

    async def remove_reaction(self, emoji, _):
        self.reactions = [r for r in self.reactions if r.emoji != emoji]

    async def create_thread(self, name, **_):
        """A thread under it: a room of its own, kept with its channel's."""
        thread = Room(next(ids), guild_id=self.channel.guild.id)
        thread.name, thread.jump_url, thread.archived = name, self.jump_url, False
        self.channel.threads[thread.id] = thread
        return thread

    def change(self, content='', embed='', view='', attachments=None, **_):
        for k, v in (('content', content), ('embed', embed), ('view', view)):
            if v != '':
                self.said[k] = v
        if attachments is not None:
            self.said['files'] = list(attachments)
        check(**self.said)

    async def edit(self, **kw):
        self.change(**kw)
        return self

    @property
    def embeds(self):
        return [self.said['embed']] if self.said['embed'] else []

    @property
    def components(self):
        on = lambda i: NS(custom_id=getattr(i, 'custom_id', None), **{k: getattr(getattr(i, 'item', i), k, None) for k in ('label', 'style', 'url', 'disabled')})
        return [NS(children=[on(i) for i in row]) for row in parts(self.said['view'])]

    @property
    def items(self):
        return [i for row in parts(self.said['view']) for i in row]

    @property
    def labels(self):
        return [getattr(getattr(i, 'item', i), 'label', None) or f"[{getattr(i, 'item', i).placeholder}]" for i in self.items]

    @property
    def text(self):
        """Everything it says."""
        e = self.said['embed']
        bits = [self.said['content']] + ([e.title, e.description, *(b for f in e.fields for b in (f.name, f.value)), e.footer and e.footer.text,
                                          e.author and e.author.name] if e else [])
        return '\n'.join(b for b in bits if b)


class Server(NS):
    """The server a channel is in."""
    @property
    def members(self):
        return [self.get_member(uid) for uid in {**self.room.people, **self.room.members}]


class Room:
    """A channel, and what everyone sees in it."""
    def __init__(self, cid=1, guild_id=900):
        self.id, self.name, self.mention, self.up, self.closed = cid, 'movies', f'<#{cid}>', [], False
        self.people, self.members = {}, {}                       # who's in the server: {id: name}, or {id: a member} for one with more to them
        self.threads, self.hooks = {}, []                         # {id: Room}, and the webhooks (whose words go up as somebody else's)
        self.guild = Server(id=guild_id, name='Club', me=object(), room=self, get_member=self._member, fetch_member=self._fetch_member) if guild_id else None

    def permissions_for(self, _):
        return discord.Permissions.none() if self.closed else discord.Permissions.all()

    def _member(self, uid):
        return self.members.get(uid) or (NS(id=uid, name=self.people[uid].lower(), display_name=self.people[uid], bot=False) if uid in self.people else None)

    async def _fetch_member(self, uid):
        if not self._member(uid):
            raise discord.NotFound(NS(status=404, reason='gone'), 'Unknown Member')
        return self._member(uid)

    async def send(self, content=None, *, allowed_mentions=None, file=None, files=(), **said):
        if self.closed:
            raise discord.Forbidden(NS(status=403, reason='no'), 'Missing Access')
        assert allowed_mentions is None or allowed_mentions.to_dict() == {'parse': []}
        post = Post(self, False, content=content, files=[file] if file else list(files), **said)
        check(**post.said)
        self.up.append(post)
        return post

    async def edit(self, **changes):
        self.__dict__.update(changes)

    async def webhooks(self):
        return self.hooks

    async def create_webhook(self, name, **_):
        self.hooks.append(Hook(name))
        return self.hooks[-1]

    def _find(self, mid):
        post = next((p for p in self.up if p.id == mid), None)
        if post is None:
            raise discord.NotFound(NS(status=404, reason='gone'), 'Unknown Message')
        return post

    async def fetch_message(self, mid):
        return self._find(mid)

    def get_partial_message(self, mid):
        def reach():
            if self.closed:
                raise discord.Forbidden(NS(status=403, reason='no'), 'Missing Access')

        async def delete():
            reach()
            self.up.remove(self._find(mid))

        async def edit(**kw):
            reach()
            self._find(mid).change(**kw)
            return self._find(mid)
        return NS(id=mid, delete=delete, edit=edit)


class Hook:
    """A webhook of the bot's: it says things in a thread under somebody's name."""
    def __init__(self, name):
        self.name, self.user = name, NS(id=4242)

    async def send(self, content, username=None, avatar_url=None, thread=None, wait=False, allowed_mentions=None):
        return await thread.send(content, allowed_mentions=allowed_mentions)


class Phone:
    def __init__(self, name='ana', uid=500, guild_id=900, channel=None, manages=False):
        self.name, self.uid, self.guild_id, self.manages = name, uid, guild_id, manages
        self.channel = channel or Room(guild_id=guild_id)
        self.menu, self.form, self.also, self.log = None, None, [], []
        self.channel.people[uid] = name.title()

    # ── what they do ──
    def type(self, command, **options):
        """Type a slash command, as Discord delivers it: the bot's check, then the command."""
        from features import servers
        it = self._interaction()
        it.type, it.data, it.command, it.namespace = discord.InteractionType.application_command, {'name': command.name}, command, NS()

        async def go():
            if await servers.interaction_check(it):
                await command.callback(it, **options)
        return self._run(go())

    def suggest(self, command, option, said='', **filled):
        """What Discord lists while they're typing an option: [(what it says, what it types)]."""
        from features import servers
        it = self._interaction()
        it.type, it.data, it.command = discord.InteractionType.autocomplete, {'name': command.name}, command
        it.namespace = NS(**{**dict.fromkeys(command._params), **filled})

        async def go():
            return await command._params[option].autocomplete(it, said) if await servers.interaction_check(it) else []
        listed = [(c.name, c.value) for c in asyncio.run(go())]
        assert len(listed) <= 25 and all(1 <= len(str(x)) <= 100 for c in listed for x in c), f'Discord would refuse: {listed}'
        return listed

    def open(self, name, show=None, **args):
        """Type a command that opens this screen (features/menu.py), which any screen's can."""
        from features import menu

        async def callback(it, **_):
            await menu.open(it, name, show, **args)
        return self.type(NS(name='cinemabot', callback=callback))

    def press(self, label, on=None):
        """Press a button by what it says: on the menu, or `on` a message in the channel."""
        post = on or self.menu
        for item in post.items:
            if getattr(getattr(item, 'item', item), 'label', None) == label:
                assert not getattr(item, 'item', item).disabled, f'{label} is greyed out'
                return self._dispatch(post, item)
        raise AssertionError(f'no {label!r} among {post.labels}')

    def pick(self, says, *values, on=None):
        """Pick from a list by the start of its placeholder; `values` as in the option (or its label)."""
        post = on or self.menu
        item = next((i for i in post.items if (getattr(getattr(i, 'item', i), 'placeholder', None) or '').startswith(says)), None)
        assert item is not None, f'no list {says!r} among {post.labels}'
        inner = getattr(item, 'item', item)
        if isinstance(inner, discord.ui.Select):
            by = {**{o.label: o.value for o in inner.options}, **{o.value: o.value for o in inner.options}}
            assert all(str(v) in by for v in values), f'{values} not among {list(by)}'
            values = [by[str(v)] for v in values]
        return self._dispatch(post, item, [str(v) for v in values])

    def fill(self, **typed):
        """Fill in the form that opened, and send it."""
        form, on = self.form, self.form_on
        assert form is not None, 'no form is open'
        filled = set(typed)
        for box in form.walk_children():
            inner = getattr(box, 'component', box)
            key = getattr(inner, 'custom_id', None)
            if key in typed:
                value = typed.pop(key)
                if isinstance(inner, discord.ui.Select):
                    inner._values = [value]
                else:
                    assert inner.max_length is None or len(value) <= inner.max_length, 'Discord stops them typing that much'
                    inner._value = value
            elif key in filled:                                         # (each box comes up twice: in its label, and by itself)
                continue
            elif isinstance(inner, discord.ui.Select):                  # left as it was: Discord sends what was filled in already
                inner._values = [o.value for o in inner.options if o.default]
            elif isinstance(inner, discord.ui.TextInput):
                inner._value = inner.default
        assert not typed, f'no box for {typed}'
        self.form = None
        it = self._interaction(on)

        async def go():
            if await form.interaction_check(it):
                await form.on_submit(it)
        return self._run(go())

    # ── what they see ──
    @property
    def labels(self):
        return self.menu.labels

    @property
    def embed(self):
        return self.menu.said['embed']

    @property
    def text(self):
        return self.menu.text

    @property
    def words(self):
        """The line above the embed."""
        return self.menu.said['content'] or ''

    @property
    def at(self):
        """The address of the screen they're on."""
        from features import menu
        return menu._state(NS(message=self.menu))[0]

    def _list(self, says):
        item = next(i for i in self.menu.items if (getattr(getattr(i, 'item', i), 'placeholder', None) or '').startswith(says))
        return getattr(item, 'item', item).options

    def options(self, says):
        return [(o.label, o.value) for o in self._list(says)]

    def chosen(self, says):
        """What's ticked in a list already."""
        return [o.label for o in self._list(says) if o.default]

    # ── how it's delivered ──
    def _run(self, coro):
        from features import shared
        shared._club.set(shared._UNSET)
        asyncio.run(coro)
        return self

    def _dispatch(self, post, item, values=None):
        from features import shared
        it = self._interaction(post)
        it.type, it.data = discord.InteractionType.component, {'custom_id': item.custom_id, 'values': values or []}
        kinds = [(cls, m) for cls in shared._registry['items'] if (m := re.fullmatch(cls.__discord_ui_compiled_template__, item.custom_id))]

        async def go():
            if kinds:                                              # rebuilt from its id, as after a restart
                (cls, match), = kinds
                made = await cls.from_custom_id(it, getattr(item, 'item', item), match)
                if await made.interaction_check(it):
                    await made.callback(it)
            else:                                                  # one of the bot's own views, still in memory
                if values:
                    item._values = values
                if await item.view.interaction_check(it):
                    await item.callback(it)
        return self._run(go())

    def _interaction(self, on=None):
        phone = self
        it = FakeInteraction(uid=self.uid, name=self.name, guild_id=self.guild_id)
        it.channel, it.channel_id, it.message = self.channel, self.channel.id, on
        it.guild = self.channel.guild
        it.user.display_avatar = NS(url='https://cdn.test/a.png')
        it.user.guild_permissions = discord.Permissions(manage_guild=self.manages)
        state = {'answered': None, 'post': None}

        def answer(how, private=False):
            assert state['answered'] is None, f'answered twice: {state["answered"]}, then {how}'
            state['answered'] = how
            phone.log.append(how)
            if how == 'thinking':
                state['private'] = private

        class Response:
            def is_done(self):
                return state['answered'] is not None

            @property
            def type(self):
                kinds = discord.InteractionResponseType
                return {'thinking': kinds.deferred_channel_message, 'defer': kinds.deferred_message_update}.get(state['answered'])

            async def defer(self, ephemeral=False, thinking=False):
                answer('defer' if on is not None and not thinking else 'thinking', ephemeral)
                if state['answered'] == 'defer':
                    state['post'] = on

            async def send_message(self, content=None, ephemeral=False, **kw):
                answer('message')
                await phone._new(ephemeral, content=content, **kw)

            async def edit_message(self, **kw):
                answer('edit')
                state['post'] = on
                on.change(**kw)

            async def send_modal(self, modal):
                answer('form')
                assert 1 <= len(modal.children) <= 5 and len(modal.title) <= 45 and not OWN_ICON.search(modal.title)
                for box in modal.walk_children():
                    if isinstance(box, discord.ui.Label):
                        assert len(box.text) <= 45 and len(box.description or '') <= 100
                phone.form, phone.form_on = modal, on

        class Followup:
            async def send(self, content=None, ephemeral=False, wait=False, **kw):
                assert state['answered'], 'a follow-up before an answer'
                if state['answered'] == 'thinking' and state['post'] is None:      # Discord puts the first one where "thinking…" was
                    state['post'] = await phone._new(state['private'], content=content, **kw)
                    return state['post']
                return await phone._new(ephemeral, content=content, **kw)

        async def edit_original_response(**kw):
            assert state['answered'], 'an edit before an answer'
            if state['post'] is None:                              # "thinking…" becomes the message
                assert state['private'], 'a menu everyone sees'
                state['post'] = phone.menu = Post(phone.channel, True)
            assert state['post'] not in phone.also, 'drawn over a message of its own'
            state['post'].change(**kw)
            phone.log.append('drawn')

        async def delete_original_response():
            (state['post'].channel.up if not state['post'].private else phone.also).remove(state['post'])
            phone.log.append('taken away')
        it.response, it.followup, it.edit_original_response, it.delete_original_response = Response(), Followup(), edit_original_response, delete_original_response
        return it

    async def _new(self, private, content=None, file=None, **said):
        said.pop('allowed_mentions', None)
        post = Post(self.channel, private, content=content, files=[file] if file else [], **said)
        check(**post.said)
        (self.also if private else self.channel.up).append(post)
        return post
