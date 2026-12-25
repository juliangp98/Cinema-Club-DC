"""Goes everywhere in the bot, as one person in one place: every button, every choice of every list, every form (filled in
well and badly), and Back and Home from wherever that leads. bot/test_bot_crawl.py sends it round.

    stage = Stage(monkeypatch)                       # the made-up club (full_club.py), its channel, and all the bot posts there
    crawl = Crawl(stage, 'a member', 'the server')   # PEOPLE, PLACES
    crawl.start()                                    # everything they can type, everything in the channel, every old button
    crawl.go()                                       # and everything from there
    crawl.wrong, crawl.screens, crawl.presses        # what broke; what there was to read; how much was pressed

Every press is made on how things were when its screen was drawn (`Then`: the database, the channels and what the bot
remembers), so nothing one press does is there for the next. Screens that are alike (the same place, with the same
things to press) are walked once; how much counts as alike is `Crawl`'s `much`.
"""
import asyncio
import contextlib
import copy
import io
import json
import os
import random
import re
import sys
import zlib
from collections import Counter, OrderedDict, deque
from datetime import datetime, timedelta
from types import SimpleNamespace as NS

import discord

import all_buttons
from all_buttons import Watched, member, open_club
from discord_phone import Post, Room, parts
from full_club import GUILD, NEWCOMER, OTHER_GUILD, PEOPLE as THEM, RUNS_SERVER, told
from helpers import forget_answers, patch_bot, todays_puzzle

# Who presses: their Discord id, and whether they run the server.
PEOPLE = {'an admin': (THEM['Orsolya'][0], True), 'a member': (THEM['Wilhelmina'][0], False), 'an organizer': (THEM['Benedek'][0], False),
          'read-only': (THEM['Ingrith'][0], False), 'runs the server': (RUNS_SERVER, True), 'new there': (NEWCOMER, False),
          'removed': (THEM['Remigius'][0], False), 'left': (THEM['Severin'][0], False)}
# Where: the server, and the channel ('the server': where the bot posts).
CLUB_ROOM, SIDE_ROOM, OTHER_ROOM = 901, 903, 902
PLACES = {'the server': (GUILD, CLUB_ROOM), 'another channel': (GUILD, SIDE_ROOM), 'a server with no club': (OTHER_GUILD, OTHER_ROOM), 'a DM': (None, None),
          'the server with its games off': (GUILD, CLUB_ROOM)}                          # (and what they put in the channel still there)

DRAFT = {'title': 'Spookiest picks', 'poll_type': 'standard', 'scoring_mode': 'ranked',
         'categories': [{'title': 'Scariest', 'options': ['Hausu', 'Suspiria', 'The Thing']}], 'notes': ''}

BROKE = re.compile(r"[Cc]ouldn't reach the server|didn't come out right|part of the menu has moved|That didn't work \(|[Ss]omething went wrong|couldn't post that")
PRINTED = re.compile(r'fail|not drawn|Error|Traceback|: after ')
REFUSED = re.compile(r"read-only in this club|not in this club|access required|[Oo]nly (?:someone|the club's|club|organizers|an? )[^.\n]{0,70}(?:can|may)\b")
SENDS_ON = {('draft', 'poll'), ('chal-play', 'challenge'), ('chal-back', 'challenge'), ('cup-back', 'cup'), ('pz', 'pz-over')}     # a draft that's a poll now, a game they've finished, a bet that's made
SEARCHES = {'named'}                                                                     # goes right to the film if there's one: another search takes the last one's place
NOT_MEMORY = {'_registry', '_places', '_kinds', '_startup'}


# ─── How things were ──────────────────────────────────────────────────────────

class Then:
    """How things were at one point: `World.load` goes back to it."""
    def __init__(self, db, memory, rooms):
        self.db, self.memory, self.rooms = db, memory, rooms


class World:
    """The database, the channels and what the bot remembers."""
    def __init__(self, rooms):
        from app import app, db
        self.app, self.db, self.rooms = app, db, rooms
        self.path = app.config['SQLALCHEMY_DATABASE_URI'].removeprefix('sqlite:///')
        self.db_is = self.now = None

    def _touched(self):
        def when(path):
            with contextlib.suppress(FileNotFoundError):
                s = os.stat(path)
                return s.st_size and (s.st_mtime_ns, s.st_size)
            return 0
        return when(self.path), when(f'{self.path}-wal')

    def _let_go(self):
        with self.app.app_context():
            self.db.session.remove()
            self.db.engine.dispose()

    @staticmethod
    def _memory():
        from helpers import bot_modules
        for name in bot_modules():
            for k, v in vars(sys.modules[name]).items():
                if k[0] == '_' and k[1:2] != '_' and k not in NOT_MEMORY and isinstance(v, (dict, set, list, deque)):
                    yield v

    def changed(self):
        """Whether the database was written to since the last save or load."""
        return self.db_is is None or self._touched() != self.stamp

    def save(self):
        if self.changed():
            self._let_go()
            with open(self.path, 'rb') as f:
                self.db_is = zlib.compress(f.read(), 1)
            self.stamp = self._touched()
        one_down = lambda x: copy.copy(x) if isinstance(x, (dict, list, set, deque)) else x
        memory = [(v, {k: one_down(x) for k, x in v.items()} if isinstance(v, dict) else copy.copy(v)) for v in self._memory()]
        rooms = [(r, [(p, dict(p.said), list(p.reactions)) for p in r.up], dict(r.threads), list(r.hooks)) for r in self._rooms()]
        return Then(self.db_is, memory, rooms)

    def _rooms(self):
        return [r for room in self.rooms for r in (room, *room.threads.values())]

    def posts(self):
        """Everything up anywhere."""
        return [p for r in self._rooms() for p in r.up]

    def load(self, then):
        if self.changed() or then.db is not self.db_is:
            self._let_go()
            for suffix in ('-wal', '-shm'):
                with contextlib.suppress(FileNotFoundError):
                    os.remove(self.path + suffix)
            with open(self.path, 'wb') as f:
                f.write(zlib.decompress(then.db))
            self.db_is, self.stamp = then.db, self._touched()
            forget_answers()
        for v, was in then.memory:
            v.clear()
            if isinstance(v, dict):
                v.update((k, copy.copy(x) if isinstance(x, (dict, list, set, deque)) else x) for k, x in was.items())
            else:
                (v.update if isinstance(v, set) else v.extend)(was)
        for room, up, threads, hooks in then.rooms:
            room.up[:], room.threads, room.hooks = [p for p, *_ in up], dict(threads), list(hooks)
            for p, said, reactions in up:
                p.said, p.reactions = dict(said), list(reactions)


# ─── What's on a screen ───────────────────────────────────────────────────────

def inner(item):
    return getattr(item, 'item', item)


def says(item):
    i = inner(item)
    return getattr(i, 'label', None) or f"[{getattr(i, 'placeholder', None)}]"


def target(item):
    """(what kind of thing it is, the address or id it holds, without the club it's for)."""
    held = getattr(item, 'custom_id', None) or ''
    if m := re.fullmatch(r'm(o?)([su]?|b|h|p|x):(\d*)(?::(.*))?', held):
        return 'm' + m[2], re.sub(r'[?&]_=\d+', '', m[4] or '')
    if re.fullmatch(r'[0-9a-f]{32}', held):                                     # one of the bot's own views, still in memory
        return 'view', says(item)
    return 'old', held


def name_of(at):
    return (at or '').partition('?')[0]


def short(at):
    """An address without which film, person or poll it's about; and with a lot set (`much_set`), only which they are."""
    name, _, args = at.partition('?')
    return name + '?' * bool(args) + '&'.join(k + ('=' + v if v[:1].isalpha() and len(v) < 12 and not much_set(at) else '') for k, _, v in (a.partition('=') for a in args.split('&') if a))


def much_set(at):
    """Three things or more: a search with a day, a theatre and a format, say. Every two of them are tried together, and not every three."""
    return at.count('=') > 2


def shape(item, fine):
    """What a button or a list is, for telling screens apart: where it goes and what it says; and (`fine`) what it asks for there."""
    kind, held = target(item)
    if kind in ('mb', 'mh', 'mx', 'mp'):
        return kind
    goes = re.sub(r'\d+', '#', held) if kind in ('old', 'view') else short(held) if fine else name_of(held)
    return kind, goes, None if fine else re.sub(r'\d+', '#', says(item)), bool(getattr(inner(item), 'disabled', False))


class At:
    """A message on somebody's screen with something to press. `how`: 'menu', a message of its own beside it ('aside'), or a
    'post' everyone sees; or a `form` that's open, on what's `mine` (one of those)."""
    def __init__(self, how, said, path, here=None, back=(), form=None, mine=None):
        self.how, self.said, self.path, self.here, self.back, self.form, self.then, self.mine = how, said, path, here, list(back), form, None, mine
        self.looks = [(i, i.label, i.disabled) for i in map(inner, self.items) if isinstance(i, discord.ui.Button)]
        self.looked = drawn(said)

    def put_back(self):
        """A view of the bot's own changes its buttons where they are."""
        for button, label, disabled in self.looks:
            button.label, button.disabled = label, disabled

    @property
    def items(self):
        return [i for row in parts((self.said or {}).get('view')) for i in row]

    def key(self, fine):
        if self.form is not None:
            return 'form', (short if fine else name_of)(self.form.at) if hasattr(self.form, 'at') else type(self.form).__name__
        return (self.how, (short if fine else name_of)(self.here) if self.here else None,
                tuple(shape(i, fine) for i in self.items if not getattr(inner(i), 'url', None)))

    def leads_on(self):
        return self.form is not None or any(not getattr(inner(i), 'url', None) and not getattr(inner(i), 'disabled', False) for i in self.items)


def drawn(said):
    """All of what a message shows and holds, to see whether anything's different."""
    said = said or {}
    e, v = said.get('embed'), said.get('view')
    return json.dumps([said.get('content'), e and e.to_dict(), [[(target(i), getattr(inner(i), 'label', None), getattr(inner(i), 'disabled', None),
                       [(o.label, o.value, o.default) for o in getattr(inner(i), 'options', ())]) for i in row] for row in parts(v)], len(said.get('files') or ())], default=str)


def page(said):
    """A message as somebody reads it, in plain text."""
    e, lines = said.get('embed'), []
    if said.get('content'):
        lines.append(said['content'])
    if e:
        lines += [f'│ {line}' for bit in ((e.author and e.author.name), e.title and f'# {e.title}', e.description,
                                          *(f'## {f.name}\n{f.value}' for f in e.fields), e.image and e.image.url and '(a picture)', e.footer and e.footer.text and f'-- {e.footer.text}')
                  if bit for line in str(bit).split('\n')]
    if said.get('files'):
        lines.append(f"({len(said['files'])} picture{'s' * (len(said['files']) != 1)})")
    for row in parts(said.get('view')):
        out = []
        for i in map(inner, row):
            if isinstance(i, discord.ui.Button):
                out.append(f"[{i.label}{' ↗' if i.url else ''}{' (greyed out)' if i.disabled else ''}]")
            else:
                options = [f"{'✓' if o.default else ''}{o.label}{f' ({o.description})' if o.description else ''}" for o in getattr(i, 'options', ())]
                out.append(f'[{i.placeholder} ▾] {" | ".join(options)}')
        lines.append('  '.join(out))
    return '\n'.join(lines)


def form_page(form):
    out = [f'FORM # {form.title}']
    for box in form.children:
        i = getattr(box, 'component', box)
        about = getattr(box, 'description', None)
        default = getattr(i, 'default', None)
        out.append(f"  {getattr(box, 'text', None) or getattr(i, 'label', '')}{'' if i.required else ' (may be empty)'}: {default or ''}"
                   + (f' <{i.placeholder}>' if getattr(i, 'placeholder', None) else '') + (f'  -- {about}' if about else '')
                   + (' ' + ' | '.join(o.label for o in i.options) if hasattr(i, 'options') else ''))
    return '\n'.join(out)


# ─── The club, its channel, and everything the bot puts there ─────────────────

class Hall(Room):
    """A channel that takes what the bot's own posts say about themselves, too."""
    async def send(self, content=None, *, allowed_mentions=None, reference=None, delete_after=None, mention_author=None, **said):
        said = {k: v for k, v in said.items() if v is not discord.utils.MISSING}
        return await super().send(content, **said)


class Stage:
    """The made-up club as the bot knows it, with something of everything it posts up in the channel, and in people's DMs."""
    def __init__(self, monkeypatch):
        self.monkeypatch, self.ids, self.reached = monkeypatch, open_club(monkeypatch), Counter()
        self._noon()
        self.movies, side, self.dms = Hall(CLUB_ROOM), Hall(SIDE_ROOM), {}
        self.rooms = {r.id: r for r in (self.movies, side, Hall(OTHER_ROOM, guild_id=OTHER_GUILD))}
        for room in self.rooms.values():
            room.people.update((uid, name) for name, (uid, _) in THEM.items())
        self.world = World(list(self.rooms.values()))
        self._codes()
        self._discord()
        self._outside()
        self._watch()
        from club_posts import put_everything_up
        put_everything_up(self)
        self.first = self.world.save()

    def games_off(self):
        """How things are once an organizer has switched every game off."""
        import game_switches
        from app import Group, app, db
        self.world.load(self.first)
        with app.app_context():
            g = db.session.get(Group, 1)
            game_switches.choose(g, {row['key']: False for row in game_switches.rows(g)})
            db.session.commit()
            assert not any(row['on'] for row in game_switches.rows(g))
        forget_answers()
        return self.world.save()

    def a_day_of(self, kind):
        """How things are on a day whose puzzle is another one (full_club has Four reels up)."""
        import full_club
        from app import Puzzle, app, db
        self.world.load(self.first)
        with app.app_context():
            Puzzle.query.filter(Puzzle.day.isnot(None)).update({'kind': kind, 'state_json': json.dumps(full_club.PUZZLES[kind])})
            todays_puzzle(kind)
            db.session.commit()
        forget_answers()
        return self.world.save()

    def dm(self, uid):
        if uid not in self.dms:
            self.dms[uid] = Hall(100000 + uid, guild_id=None)
            self.world.rooms.append(self.dms[uid])
        return self.dms[uid]

    def _noon(self):
        """It's five past noon in every city, whenever this runs: the bot's up, and tonight's still to come."""
        import places
        at = datetime.now().replace(hour=12, minute=5, second=0, microsecond=0)
        self.monkeypatch.setattr(places, 'now_in', lambda city=None: at)
        patch_bot(club_now=lambda group_id=None: at, zone_now=lambda tz: at)

    def _discord(self):
        """What the bot asks Discord for: its channels, and people to send a DM to."""
        client = self.ids.bot.client
        rooms = lambda cid: next((r for r in self.world._rooms() if r.id == cid), None)

        async def fetch_channel(cid):
            return rooms(cid)

        async def fetch_user(uid):
            return NS(id=uid, name='somebody', send=self.dm(uid).send)
        for name, what in (('get_channel', rooms), ('fetch_channel', fetch_channel), ('fetch_user', fetch_user), ('get_user', lambda uid: None),
                           ('get_guild', lambda gid: next((r.guild for r in self.rooms.values() if r.guild.id == gid), None))):
            self.monkeypatch.setattr(client, name, what, raising=False)

    def _codes(self):
        """Two that work: one connects a server to the other club, one links an account made on the site."""
        import discord_servers
        from app import Group, User, _utcnow_naive, app, db
        with app.app_context():
            db.session.add(User(name='Perpetua', email='perpetua@elsewhere.test', is_active=True, discord_link_code='ABC234', discord_link_code_expires=_utcnow_naive() + timedelta(hours=1)))
            self.ids.connects = discord_servers.new_code(db.session.get(Group, self.ids.other), db.session.get(User, self.ids.u['Quillon']))

    def _outside(self):
        """Who the site asks things: an AI that drafts one poll and says one thing, a Letterboxd with one diary, and a web where every poster is brown."""
        import ai
        import letterboxd
        import llm
        import poll_sheets
        from PIL import Image
        from fake_groq import Fake
        from letterboxd_club import DIARY, feed

        last_night = {'guid': 5, 'title': 'BRAVO', 'year': 1962, 'tmdb': 960001, 'day': datetime.now().date() - timedelta(days=1)}       # (it was on at AFI: club_posts.py)
        self.monkeypatch.setattr(letterboxd, 'fetch', lambda username: (None, 'not_found') if username == 'nobody' else (letterboxd.parse(feed(*DIARY, last_night)), None))
        self.monkeypatch.setattr(poll_sheets, '_fetch', lambda url, size=poll_sheets.CELL: Image.new('RGB', size, '#4a2c17'))
        self.monkeypatch.setattr(llm, '_api', self.ids.bot.api)
        ai._client = Fake(['qwen/qwen3-32b'])
        ai._client.reply = lambda model, messages, kw: json.dumps(DRAFT) if 'JSON' in str(messages) else 'Popcorn first.'

    def _watch(self):
        """Keep count of every screen, action, form and card reached."""
        from features import menu
        reached, call, filled, made, post = self.reached, menu._Place.__call__, menu._Filled.__call__, menu.MenuForm.__init__, menu._post

        async def called(place, m, args):
            reached[place.name] += 1
            return await call(place, m, args)

        async def sent(form, m, args):
            reached[form.place.name] += 1
            return await filled(form, m, args)

        def opened(form, place, *a, **k):
            reached[f'{place.name} (opened)'] += 1
            made(form, place, *a, **k)

        async def posted(interaction, at, *a, **k):
            reached[f'{name_of(at)} (its card)'] += 1
            return await post(interaction, at, *a, **k)
        for where, name, what in ((menu._Place, '__call__', called), (menu._Filled, '__call__', sent), (menu.MenuForm, '__init__', opened), (menu, '_post', posted)):
            self.monkeypatch.setattr(where, name, what)


def everything():
    """What there is to reach, as `Stage.reached` counts it: every screen, card, action, form, button and list of the bot's."""
    from features import menu, shared
    from helpers import bot_modules
    for name, place in menu._places.items():
        yield name
        if isinstance(place, menu.Form):
            yield f'{name} (opened)'
        if getattr(place, 'card', None):
            yield f'{name} (its card)'
    yield from (cls.__name__ for cls in shared._registry['items'])
    for module in bot_modules():
        yield from (k for k, v in vars(sys.modules[module]).items() if isinstance(v, type) and issubclass(v, discord.ui.Modal) and v.__module__ == module)


class Finger(Watched):
    """A phone that counts which of the bot's buttons and lists were pressed."""
    reached = None

    def _dispatch(self, post, item, values=None):
        from features import shared
        for cls in shared._registry['items']:
            if re.fullmatch(cls.__discord_ui_compiled_template__, getattr(item, 'custom_id', None) or ''):
                self.reached[cls.__name__] += 1
        return super()._dispatch(post, item, values)


# ─── Going everywhere ─────────────────────────────────────────────────────────

class Crawl:
    """`typed`: what may be typed in each box of a form, the good one first. `much`: 'all', every screen about everything, and every
    choice of a list; 'some', the same screen about another film or person once, and of a long list the first, the last and one
    between; 'little', that, and the same press on the same screen once, whatever else is on it."""
    def __init__(self, stage, who, where, typed, much='some'):
        self.stage, self.world, self.who, self.where, self.typed, self.much = stage, stage.world, who, where, typed, much
        self.fine, self.pressed, self.first = much == 'all', set(), (
            stage.games_off() if where == 'the server with its games off' else stage.a_day_of(self._puzzle(who, where)))
        (self.uid, self.manages), (self.guild, room) = PEOPLE[who], PLACES[where]
        self.room = stage.rooms[room] if room else stage.dm(self.uid)
        self.todo, self.seen, self.wrong, self.refused, self.screens, self.presses = deque(), set(), [], [], OrderedDict(), 0
        self.puzzled = Counter()
        self.put_up = {}                                       # what puts something in a channel without being a Post button or `show:channel` → how to get there
        self.outside = who in ('removed', 'left') or self.guild == OTHER_GUILD or self.guild is None and who in ('runs the server', 'new there')      # nothing of the club's is theirs to see

    @staticmethod
    def _puzzle(who, where):
        """Whose day it is, of the seven: another for each round, and every one of them over all the rounds."""
        import puzzles
        return puzzles.rotation.ROTA[(list(PEOPLE).index(who) + 3 * list(PLACES).index(where) + 2) % 7]

    def phone(self):
        phone = Finger(self.who, uid=self.uid, guild_id=self.guild, channel=self.room, manages=self.manages)
        phone.reached = self.stage.reached
        return phone

    # ── one press ──
    def _do(self, then, path, act, seed=0):
        """`act(phone)`, as things were `then`. → the phone afterwards, or None if it broke."""
        self.world.load(then)
        phone, out, before = self.phone(), io.StringIO(), {id(r): len(r.up) for r in self.world._rooms()}
        random.seed(zlib.crc32('>'.join(path).encode()) + seed)
        self.presses += 1
        try:
            with contextlib.redirect_stdout(out):
                act(phone)
        except Exception as e:
            self.bad(path, f'{type(e).__name__}: {str(e)[:300]}', out.getvalue())
            return None
        printed = ' / '.join(line for line in out.getvalue().splitlines() if PRINTED.search(line))[:400]
        if not phone.log:
            return self.bad(path, 'no answer', out.getvalue())
        for shown in phone.shown:
            if m := BROKE.search(shown):
                return self.bad(path, f'said "…{m[0]}…"', printed or shown[:400])                      # (and that's as far as this one goes)
            self._inside(path, shown)
            from features import menu
            if m := REFUSED.search(shown.replace(menu.LOOK_ON, '')):                                   # (that line's why something isn't offered)
                self.refused.append((path, m[0], shown[:300]))
        if printed:
            self.bad(path, 'it worked, and the bot printed this', printed)
        phone.changed = self.world.changed()
        phone.new = [p for r in self.world._rooms() for p in r.up[before.get(id(r), 0):] if r is not self.room or r.guild]
        return phone

    def _inside(self, path, text):
        """Nothing of the club's, to somebody outside it. (What they typed or picked is no news to them, nor is their own name, and /setup says whose server it is.)"""
        theirs = ' '.join([*path, *(name for name, (uid, _) in THEM.items() if uid == self.uid)]).lower()
        if self.outside and (words := [w for w in told(re.sub('Connected to [^"]*', '', text)) if w not in theirs]):
            self.bad(path, f'told somebody outside the club: {", ".join(words)}', text)

    def bad(self, path, what, more=''):
        self.wrong.append((path, what, more.strip()[:800]))

    def offered_and_refused(self):
        """What a menu or a post offered them, and then said wasn't theirs to do. (Not what they typed, or a button from long ago.)"""
        return [r for r in self.refused if len(r[0]) > 1 and not r[0][0].startswith('an old ')]

    # ── starts ──
    def start(self):
        for command, options, words in typed_commands(self.stage.ids, self.uid):
            self.type(command, words, **options)
            if not options:
                self.suggested(command)
        for command, on, words in from_the_apps_menu(self.stage):
            if self.guild and (self.manages or not command.default_permissions):       # (Discord shows the others to whoever runs the server)
                self.from_menu(command, on, words)
        if self.guild == GUILD:
            for post in self.stage.movies.up:
                self.see(post, f'in the channel: {title(post.said)}')
            for thread in self.stage.movies.threads.values():
                for post in thread.up:
                    self.see(post, f'in a thread: {title(post.said)}')
        if self.guild is None:
            for post in self.stage.dm(self.uid).up:
                self.see(post, f'a DM: {title(post.said)}', how='aside')
        for cls, held in all_buttons.buttons(self.stage.ids).items():
            for custom_id in held:
                self.old(custom_id, f'an old {cls}: {custom_id}')

    def suggested(self, command):
        """What's listed while they type an option: nothing twice, and the first and the last of it work."""
        for option in [name for name, p in command._params.items() if p.autocomplete]:
            for said in ('', 'a', 'zzzz'):
                self.world.load(self.first)
                try:
                    listed = self.phone().suggest(command, option, said)
                except Exception as e:
                    self.bad((f'/{command.name} {option}:{said}…',), f'{type(e).__name__}: {e}')
                    continue
                if len({label for label, _ in listed}) < len(listed):
                    self.bad((f'/{command.name} {option}:{said}…',), 'two alike in the list', str(listed))
                for label, value in dict.fromkeys(listed[:1] + listed[-1:]):
                    self.type(command, f'/{command.name} {option}:{said}… {label}', **{option: value})

    def type(self, command, words, **options):
        phone = self._do(self.first, (words,), lambda p: p.type(command, **options))
        if phone:
            self._came(phone, (words,), show=getattr(options.get('show'), 'value', None))

    def from_menu(self, command, on, words):
        async def callback(it, **_):
            await command.callback(it, on)
        phone = self._do(self.first, (words,), lambda p: p.type(NS(name=command.name, callback=callback)))
        if phone:
            self._came(phone, (words,))

    def see(self, post, path, how='post'):
        self._add(At(how, dict(post.said), (path,), None if how == 'post' else 'home'), self.first)

    def old(self, custom_id, words):
        """Press a button on a message from before."""
        phone = self._do(self.first, (words,), lambda p: p.tap(custom_id))
        if phone:
            self._came(phone, (words,), step=custom_id[:2], old=True)

    # ── what a press led to ──
    def _add(self, at, then=None):
        """Put a screen on the list, unless one like it has been."""
        key = at.key(self.fine)
        self.screens.setdefault(key, []).append(at) if len(self.screens.get(key, ())) < 3 else None
        if key in self.seen:
            return
        self.seen.add(key)
        if at.leads_on():
            if then is None:
                self._now = self._now or self.world.save()
            at.then = then or self._now
            self.todo.append(at)

    def _came(self, phone, path, was=None, step=None, show=None, old=False, nothing_new=False):
        """Look at what's on the screen now, and put what's new on the list. → what there is; None: nothing happened.
        `was`: the screen it was pressed on (None: typed, or `old`, a button from before). `nothing_new`: it's no wonder if nothing did."""
        from features import menu
        self._now, found, asked = None, [], step == 'mp' or show == 'channel'
        if phone.form is not None:
            found.append(At('form', dict(was.said) if was and was.said else None, path, was and was.here, was.back if was else (), form=phone.form, mine=was.how if was else None))
        redrawn = phone.menu is not None and (was is None or was.how == 'post' or drawn(phone.menu.said) != was.looked)
        if redrawn:
            here, trail = menu._state(NS(message=phone.menu))
            frame = any(target(i)[0] == 'mh' for i in phone.menu.items)
            back = self._way_back(was, step, here)
            if frame and not old:
                self._check_frame(path, here, trail, back, was)
            found.append(At('aside' if was and was.how == 'aside' and not frame else 'menu', dict(phone.menu.said), path, here if frame or was is None or name_of(here) == 'home' else was.here, back))
        for post in phone.also:
            if was is None or drawn(post.said) != was.looked:
                found.append(At('aside', dict(post.said), path, 'home'))
        for post in phone.new:
            found.append(At('post', dict(post.said), path))
            self._check_post(path, found[-1], getattr(was, 'pressed', None) or path[-1], asked or was is None and not old and self._starts_there(phone))
        if asked and phone.menu and not phone.new and not phone.menu.said.get('content') and any(target(i)[0] == 'mp' for i in phone.menu.items):
            self.bad(path, "not posted, and it doesn't say why")
        if was is not None and was.how == 'post' and (after := next((p for p in self.world.posts() if p.id == was.post_id), None)) and drawn(after.said) != was.looked:
            if self.guild is None and any(target(i)[0] == 'mh' for i in after.items):                # in a DM it's theirs, and it's their menu now
                here, trail = menu._state(NS(message=after))
                self._check_frame(path, here, trail, ['home'], was)
                found.append(At('menu', dict(after.said), path, here, trail))
            else:
                found.append(At('post', dict(after.said), path))                                    # the post itself was drawn again
        if was is not None and not found and not phone.changed and 'taken away' not in phone.log and not nothing_new:
            return None
        for at in found:
            self._add(at)
        mine = [a for a in found if a.how != 'post']
        only_words = was is None and not phone.menu.said.get('embed') if redrawn else True          # (an answer to what was typed: they can type again)
        if not only_words and not (was and was.how == 'aside') and not any(a.leads_on() for a in mine):
            self.bad(path, 'a dead end', ' '.join(phone.shown)[:400])
        return found

    def _check_frame(self, path, here, trail, back, was):
        """The message's own Back holds where they came from."""
        if here != 'home' and (back[-len(trail):] if trail else back) != trail:                       # (it forgets the oldest when there's no room)
            self.bad(path, f'on {here}, Back holds {trail}, and they came by {back}')

    def _starts_there(self, phone):
        """Whether the club has what they typed for start in the channel (or does, where there's no club)."""
        from features import menu, posting
        place = menu._places.get(name_of(menu._state(NS(message=phone.menu))[0])) if phone.menu else None
        return getattr(place, 'kind', None) and posting.club_start(place.kind, 1 if self.guild == GUILD else None) == 'channel'

    def _check_post(self, path, at, pressed, asked):
        """What went up in the channel is for everyone, from somebody who may put it there, and because they asked for it."""
        held = [getattr(i, 'custom_id', None) or '' for i in at.items]
        if any(re.match(r'm[suhbpx]?:', h) for h in held):
            self.bad(path, 'a private menu, in the channel', str(held))
        self._inside(path, page(at.said))
        if not asked:
            old = re.match(r'an old (\w+)', pressed)
            self.put_up.setdefault(old[1] if old else name_of(pressed), (' > '.join(path), page(at.said)))

    def _way_back(self, was, step, there):
        """Where Back should lead from `there`, as whoever's pressing sees it: the screens they came through."""
        if was is None or was.how == 'post' or was.how == 'aside' and step == 'beside' or there in (None, 'home'):
            return []
        if step == 'mb':
            return self._steps(was, there)[:-1]
        if name_of(was.here) == name_of(there) or step == 'form' and name_of(was.here) in SEARCHES:
            return was.back
        steps = [*was.back, was.here or 'home']
        return next((steps[:n] for n, at in enumerate(steps) if name_of(at) == name_of(there)), steps)

    @staticmethod
    def _steps(at, there):
        """The screens behind them, now that Back went `there`: without one that would only have sent them on to the one they were on."""
        last = name_of(at.back[-1]) if at.back else None
        return at.back[:-1] if (last, name_of(at.here)) in SENDS_ON and name_of(there) != last else at.back

    # ── everything on it ──
    def go(self):
        while self.todo:
            at = self.todo.popleft()
            if at.form is not None:
                self._fill(at)
            else:
                for n, item in enumerate(at.items):
                    if not getattr(inner(item), 'url', None) and not getattr(inner(item), 'disabled', False):
                        for which, values in enumerate(self._choices(item)):
                            if self._first(at, item, which):
                                self._press(at, n, item, values)
            at.then = at.then if at.how == 'post' else None
        return self

    def _first(self, at, item, which):
        """Whether to press it (or pick the first, the second… of what `_choices` gives): not if they have on this screen before,
        with 'little' or with so much set on it that there's no end to them."""
        game = re.search(r'[?&]g=(\w+)', at.here or '')                                              # (each game asks its own way)
        what = at.how, name_of(at.here), game and game[1], shape(item, False), which
        duel = name_of(at.here) == 'chal-play' and any('a=undo' in (getattr(inner(i), 'custom_id', None) or '') for i in at.items)
        if duel or name_of(at.here) == 'pz':                                                      # a puzzle, the day's or two films in a challenge: there are thousands of ways through one, so a few of each press
            picked = re.search(r'[?&]o=([a-p]+)', at.here)
            self.puzzled[what := (*what, picked and len(picked[1]))] += 1
            return self.puzzled[what] <= (1 if picked else 6)
        new = what not in self.pressed or self.much != 'little' and not much_set(at.here or '')
        self.pressed.add(what)
        return new

    def _choices(self, item):
        """What to pick from it: None for a button."""
        i = inner(item)
        if isinstance(i, discord.ui.Button):
            return [None]
        if isinstance(i, discord.ui.UserSelect):
            them = list(OrderedDict.fromkeys(str(d) for d in (THEM['Thaddeus'][0], self.uid, THEM['Wilhelmina'][0], THEM['Ingrith'][0], THEM['Remigius'][0], NEWCOMER)))
            them = [d for d in them if [d] != [str(v.id) for v in i.default_values]]                       # (picking who's in it already is nothing new)
            return [[d] for d in them] + ([them[1:3]] if i.max_values > 1 else []) + ([[]] if i.min_values == 0 else [])
        values, chosen = [o.value for o in i.options], [o.value for o in i.options if o.default]
        if i.max_values > 1:
            some = [values[:i.max_values], values[:1], [] if i.min_values == 0 else values[-1:]]
            return [v for n, v in enumerate(some) if v != chosen and v not in some[:n]]
        values = [v for v in values if v not in chosen]
        if not self.fine and len(values) > 3 and len({short(v) for v in values}) < 3:                       # a list of films, people or days: some of them
            values = [values[0], values[len(values) // 2], values[-1]]
        return [[v] for v in values]

    def _press(self, at, n, item, values):
        kind, held = target(item)
        words = says(item)
        if values is not None:
            names = {o.value: o.label for o in getattr(inner(item), 'options', ())} or {str(uid): name for name, (uid, _) in THEM.items()}
            words += ': ' + (', '.join(names.get(v, v) for v in values)[:60] or 'nothing')
        path = (*at.path, words)
        at.put_back()
        at.pressed, at.post_id = held if kind[0] == 'm' else (getattr(item, 'custom_id', '') or ''), None

        def act(phone):
            post = self._up_there(at) or Post(self.room, at.how != 'post', **at.said)
            at.post_id = post.id
            if at.how != 'post':
                phone.menu = post
            phone._dispatch(post, post.items[n], values)
        for again in range(4):                                                                       # (one picked at random can be the same one)
            phone = self._do(at.then, path, act, seed=again)
            if phone is None:
                return
            beside = bool(re.match(r'mo[su]?:', getattr(item, 'custom_id', None) or ''))                     # it stays, and what it opens is another message
            if self._came(phone, path, was=at, step='beside' if beside else kind, nothing_new=self._on_already(at, item, values)) is not None:
                break
        else:
            self.bad(path, 'nothing happened', (at.said or {}).get('content') or '')
        if kind in ('mb', 'mh') and phone.menu is not None:
            self._went_back(at, kind, phone, path)

    @staticmethod
    def _on_already(at, item, values):
        """Whether it's the one that's on, of a few that do the same (the tab they're looking at, the answer they gave), it's what they were just told, or nobody was picked from nobody."""
        same = [i for i in map(inner, at.items) if isinstance(i, discord.ui.Button) and name_of(target(i)[1]) == name_of(target(item)[1])]
        told = (at.said or {}).get('content')                                                        # (said again: the same answer)
        return bool(told) or values == [] or getattr(inner(item), 'style', None) in (discord.ButtonStyle.primary, discord.ButtonStyle.success) and len(same) > 1

    def _up_there(self, at):
        """The post they're looking at, where it's up."""
        view = (at.said or {}).get('view')
        return next((p for p in self.world.posts() if view is not None and p.said.get('view') is view), None)

    def _went_back(self, at, kind, phone, path):
        from features import menu
        here, new = menu._state(NS(message=phone.menu))[0], lambda a: re.sub(r'&i=\w+', '', a)          # (i: a new one's own key, never the same twice)
        steps = self._steps(at, here)
        want = 'home' if kind == 'mh' else steps[-1] if steps else menu.above(at.here)
        if new(here) != new(want) and (steps or name_of(here) != want):                                         # (a parent may send them on: profile, to their own)
            self.bad(path, f"{'Home' if kind == 'mh' else 'Back'} went to {here}, not {want}")

    # ── forms ──
    def _fill(self, at):
        boxes = OrderedDict((b.custom_id, b) for b in at.form.walk_children() if isinstance(b, (discord.ui.TextInput, discord.ui.Select)))
        name = at.form.place.name if hasattr(at.form, 'place') else type(at.form).__name__
        self.stage.reached[type(at.form).__name__] += 1
        at.pressed, at.post_id = name, None
        for answers in self._answers(at.form, name, boxes):
            path = (*at.path, '(' + ', '.join(f'{self._box(at.form, k, boxes[k])}: {v}' for k, v in answers.items())[:90] + ')')

            def act(phone):
                on = at.said and (self._up_there(at) or Post(self.room, at.mine != 'post', **at.said))
                phone.form, phone.form_on, at.post_id = at.form, on, on and on.id
                if at.mine != 'post':
                    phone.menu = on
                phone.fill(**answers)
            phone = self._do(at.then, path, act)
            from features import menu
            same = set(answers.values()) <= set(menu.read(at.here)[1].values()) if at.here else not answers      # what's on the screen already
            if phone and self._came(phone, path, was=self._under(at), step='form', nothing_new=same) is None:
                self.bad(path, 'nothing happened')

    @staticmethod
    def _under(at):
        """The screen the form was opened on."""
        under = At(at.mine or 'menu', at.said, at.path, at.here, at.back)
        under.pressed, under.post_id = at.pressed, at.post_id
        return under

    @staticmethod
    def _box(form, key, box):
        """What a box is called: by the feature, or (one of the bot's own forms) by the class."""
        if hasattr(form, 'place'):
            return re.sub(r'\d+$', '', key)                       # (one for each of several people, by their id: u501)
        return next((k for k, v in vars(form).items() if v is box), key)

    def _answers(self, form, name, boxes):
        """Filled in well, and then with one box at a time as each other thing it could be."""
        could = OrderedDict()
        for key, box in boxes.items():
            if isinstance(box, discord.ui.Select):
                could[key] = [None] + [o.value for o in box.options if not o.default]
            else:
                called = self._box(form, key, box)
                good = self.typed.get((name, called), self.typed.get(called))
                assert good, f'say what may be typed in {name}, {called} (TYPED, in bot/test_bot_crawl.py)'
                could[key] = list(OrderedDict.fromkeys([v[:box.max_length or 4000] for v in good] + [''] * (not box.required)))
        first = {k: v[0] for k, v in could.items() if v[0] is not None}
        yield first
        for key, values in could.items():
            for v in values[1:]:
                yield {**first, key: v}


def title(said):
    e = said.get('embed')
    return ((e and (e.title or e.author.name or e.description)) or said.get('content') or 'a picture').split('\n')[0][:60]


# ─── What can be typed ────────────────────────────────────────────────────────

def typed_commands(ids, uid):
    """(command, options, how it reads) for every command, with each thing that may be typed after it: every choice
    Discord offers, and otherwise something good, something wrong, and somebody."""
    from features import shared
    choice = lambda v: NS(value=v, name=v)
    people = [member(ids.d[n], n) for n in ('Wilhelmina', 'Thaddeus', 'Ingrith', 'Remigius')] + [member(uid, 'Me'), member(NEWCOMER, 'New'), member(424242, 'Nobody')]
    could = {'film': ['THE BIG EVENING', 'wishmark', 'Nothing by this name'], 'theatre': ['afi', 'suns', 'Nowhere in particular'],
             'when': ['tonight', 'week', 'friday', '12/25 to 12/28', 'whenever'], 'game': ['trivia', 'bingo', 'higher_lower', 'who_said', 'emoji', 'puzzle', 'grid', 'closest', 'Chess'], 'answer': ['The Big Evening', '#969001 THE BIG EVENING (1946)', 'zzzz'],
             'against': people, 'member': people, 'code': [ids.connects, 'NOTACODE']}
    for command in shared.client.tree.get_commands(type=discord.AppCommandType.chat_input):
        params = command._params
        yield command, {}, f'/{command.name}'
        for name, p in params.items():
            choices = p.choices if isinstance(p.choices, list) else []
            assert choices or name in could, f'say what may be typed for /{command.name} {name}: (`could`, in tests/crawler.py)'
            for v in [choice(c.value) for c in choices] or could[name]:
                shown = getattr(v, 'value', None) or getattr(v, 'name', None) or v
                yield command, {name: v}, f'/{command.name} {name}:{shown}'
                if 'show' in params and name != 'show' and v is (could.get(name) or [v])[0]:
                    yield command, {name: v, 'show': choice('channel')}, f'/{command.name} {name}:{shown} show:channel'
        if {'film', 'theatre', 'when'} <= set(params):
            yield command, {'film': 'THE BIG EVENING', 'theatre': 'afi', 'when': 'week'}, '/films film:THE BIG EVENING theatre:afi when:week'
        if {'game', 'against'} <= set(params):
            for game in ('higher_lower', 'trivia', 'Chess'):
                yield command, {'game': game, 'against': people[1]}, f'/play game:{game} against:Thaddeus'


def from_the_apps_menu(stage):
    """(command, what it's used on, how it reads): the ones in Discord's Apps menu, on a person or a message."""
    from features import shared
    tree = shared.client.tree
    ids = stage.ids
    film = Post(stage.movies, False, content='A film they posted')
    film.id, film.author = 777001, member(ids.d['Wilhelmina'], 'Wilhelmina')
    other = Post(stage.movies, False, content='Just talking')
    other.id, other.author = 777999, member(ids.d['Thaddeus'], 'Thaddeus')
    a_bot = NS(**{**vars(member(4242, 'The bot')), 'bot': True})
    for c in tree.get_commands(type=discord.AppCommandType.user):
        for who in (member(ids.d['Wilhelmina'], 'Wilhelmina'), member(ids.d['Remigius'], 'Remigius'), member(NEWCOMER, 'New'), a_bot):
            yield c, who, f'Apps menu, {c.name}: {who.name}'
    for c in tree.get_commands(type=discord.AppCommandType.message):
        for post in (film, other):
            yield c, post, f'Apps menu, {c.name}: {post.said["content"]}'
