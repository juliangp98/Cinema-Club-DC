"""Anybody on Discord can send the bot a message. Somebody who's in none of its clubs gets what a server
with no club gets, films and help, and never a club's names, plans or words: from every command, screen, button,
list, form and typed message, new ones and ones on old messages. The same for somebody from another club, and for
somebody an admin removed who's still in the server. (The backend refuses them too: test_internal_access.py.)

Every place the bot has is listed here with what a press on it could say; a new one that isn't fails."""
import asyncio
import inspect
import json
import re
from types import SimpleNamespace as NS

import discord
import pytest

import full_club
from discord_phone import Phone, Post, Room
from full_club import GUILD, OTHER_GUILD, PEOPLE, STRANGER, changed, kept, told
from helpers import patch_bot_api

QUILLON, REMIGIUS, SEVERIN, WILHELMINA = (PEOPLE[n][0] for n in ('Quillon', 'Remigius', 'Severin', 'Wilhelmina'))


@pytest.fixture
def club(monkeypatch):
    """The made-up club, the bot, and an AI that says one thing and keeps what it's told."""
    from features import posting, shared
    ids = full_club.build()
    ids.bot, ids.asked_ai = patch_bot_api(), []

    async def chat(messages, **_):
        ids.asked_ai.append(messages)
        return 'Popcorn first.'
    monkeypatch.setattr(ids.bot.llm, 'chat', chat)
    shared._servers[900].update(channel_id=901, city='dc')
    monkeypatch.setattr(ids.bot.client._connection, 'user', NS(id=4242))
    asyncio.run(posting.load_kinds())
    return ids


# ─── Everything there is to press ─────────────────────────────────────────────

def said(i):
    """{place: what a press on it says}. Only what a place needs: one that takes nothing isn't here, and
    `None` is one whose answers can all be left out. The people in it are the club's, by both their numbers."""
    w, t = str(i.d['Wilhelmina']), str(i.d['Thaddeus'])
    poll, vote = dict(p=i.poll), dict(p=i.poll, n=0)
    return {
        'poll': poll, 'ballot': vote, 'answers': vote, 'poll-run': {**vote, 'a': 'close'}, 'poll-mark': {**vote, 'o': i.option},
        'vote': {**vote, 'o': i.option}, 'vote-sure': {**vote, 'k': 2}, 'vote-rank': {**vote, 'r': 1, 'o': i.option}, 'vote-clear': vote,
        'poll-make': None, 'draft': dict(d=i.draft), 'draft-wrong': dict(d=i.draft, w='1'), 'draft-make': dict(d=i.draft),
        'setup': None, 'setup-code': None, 'connect': dict(code='NOTACODE'),
        'cup-new': dict(w=w), 'cup-more': dict(w=w), 'cup-amount': None, 'cup-times': None, 'cup-games': None, 'cup-make': dict(i='abc'),
        'cups': None, 'cup': dict(c=i.cup), 'cup-do': dict(c=i.cup, a='accept'), 'cup-back': dict(c=i.cup, u=i.u['Thaddeus']),
        'cup-bet': dict(c=i.cup, u=i.u['Thaddeus'], n=1),
        'on': dict(g='1'), 'on-dates': None, 'found': None, 'look': None, 'name': None, 'named': dict(q='the big evening'), 'alert': dict(q='noir'),
        'foryou': None, 'spin': None, 'theatres': None, 'theatre': dict(p='afi'), 'film': dict(f=i.film), 'film-dates': dict(f=i.film),
        'want': dict(f=i.film), 'show': dict(s=i.show), 'go': dict(s=i.show), 'unsay': dict(s=i.show), 'ask': dict(s=i.show), 'talk': dict(s=i.show),
        'asked': dict(q=i.question), 'trivia-say': dict(q=i.question, c=0), 'trivia-more': None, 'quiz': dict(g='higher_lower'),
        'quiz-go': dict(g='higher_lower'), 'suggest': None, 'suggest-one': None, 'quiz-say': dict(r=i.round, t=1, c='a'), 'over': dict(r=i.round),
        'quiz-not': dict(r=i.round), 'bingo': dict(u=i.u['Wilhelmina']),
        'new': dict(w=w), 'new-amount': None, 'new-more': None, 'new-send': dict(i='abc'), 'challenges': None, 'challenge': dict(c=i.challenge),
        'chal-asked': dict(c=i.challenge), 'chal-do': dict(c=i.challenge, a='accept'), 'chal-games': dict(c=i.challenge, n=3),
        'chal-play': dict(c=i.challenge), 'chal-say': dict(c=i.challenge, t=1, a='a'), 'chal-back': dict(c=i.challenge, u=i.u['Wilhelmina']),
        'chal-bet': dict(c=i.challenge, u=i.u['Wilhelmina'], n=1), 'roast-me': dict(u=i.u['Wilhelmina']), 'roast': dict(k=i.roast),
        'lb-connect': None, 'lb-mine': dict(a='1'), 'lb-save': None,
        'profile': dict(u=w), 'stubs': dict(u=w), 'went': dict(s=i.past), 'stats': dict(u=w), 'stat': dict(n='nights:me:2026', u=w), 'stub': dict(i=f'f{i.stub}'),
        'fix-where': dict(i=f'f{i.stub}', w='home'), 'fix-format': dict(i=f'f{i.stub}'), 'fix-day': dict(i=f'f{i.stub}'), 'fix-film': dict(i=f'f{i.stub}'),
        'watchlist': dict(u=w), 'bio': None, 'code': None, 'person': dict(u=w), 'their-stubs': dict(u=w), 'their-stats': dict(u=w),
        'their-stat': dict(n='nights:me:2026', u=w), 'their-list': dict(u=w), 'compare': dict(u=w, a=t), 'edit': dict(u=w), 'give': dict(u=w, s=i.past),
        'toss': dict(u=w, s=i.past),
        'leaderboard': None, 'month': None, 'club-stat': dict(n='nights:club:2026'), 'post-mode': dict(k='films', v='me'), 'puzzle-say': dict(p=1, ok='1'),
        'puzzle-out': dict(p=1), 'al-stop': dict(x=i.search), 'al-named': dict(on='1'),
        'quotes': dict(i=i.quote), 'quote': dict(i=i.quote), 'quote-find': None, 'quotes-found': dict(q='quotemark'), 'quote-add': None,
        'quote-fix': dict(i=i.quote), 'quote-off': dict(i=i.quote), 'quote-gone': dict(i=i.quote), 'ai-set': dict(slot='chat', model='x'),
    }


def buttons(i):
    """{one of the bot's other buttons and lists: the ids to press}: on posts and private messages from before there were menus."""
    u, d = i.u, i.d
    return {
        'FindPickSelect': [f'find:pick|{i.film}', f'find:pick:dc|{i.film}'], 'FindAlertButton': ['find:alert'], 'SpinButton': ['sur:tonight::', 'sur:month:afi:1:dc'],
        'WatchlistButton': [f'film:{a}:{i.film}' for a in ('add', 'remove')],
        'VoteButton': [f'vote:b:{a}:{i.poll}:0:{n}:0' for a in ('open', 'pick', 'nav', 'clear', 'page') for n in (0, i.option)],
        'VoteSelect': [f'vote:s:{a}:{i.poll}:0:0:0|{i.option}' for a in ('pick', 'rank', 'conf')],
        'DraftCreateButton': [f'polldraft:create:{i.draft}'], 'AnswerSelect': [f'pollans:{i.poll}:0|{i.option}'],
        'RunButton': [f'pollrun:{a}:{i.poll}:0' for a in ('open', 'nav', 'close', 'reopen', 'finalize', 'post')],
        'TournamentButton': [f'tour:{a}:{i.cup}' for a in ('view', 'accept', 'decline', 'join', 'back', 'start', 'cancel')],
        'TournamentBackSelect': [f"tback:{i.cup}|{u['Thaddeus']}"], 'TournamentBet': [f"tbet:{i.cup}:{u['Thaddeus']}:1"],
        'DiscussButton': [f'disc:open:{i.show}'], 'ThreadRsvpButton': [f'disc:rsvp:{a}:{i.show}' for a in ('going', 'maybe')],
        'DeskButton': [f'desk:{a}' for a in ('tonight', 'foryou', 'watchlist', 'stubs', 'letterboxd', 'board', 'map', 'play', 'polls')],
        'TriviaMoreButton': ['trivia:more', 'trivia:more:easy'], 'TriviaButton': [f'trivia:{i.question}:0', f'trivia:{i.question}:1o'],
        'QuizButton': ['quiz:start:higher_lower', f'quiz:ans:{i.round}:t1:a'], 'PlayButton': [f'play:{a}' for a in ('trivia', 'bingo', 'kernels')],
        'GameReviewButton': [f'game:{a}:1' for a in ('post', 'skip', 'another', 'reshuffle', 'unskip')],
        'ChallengeButton': [f'chal:{a}:{c}' for c in (i.challenge, i.private)
                            for a in ('view', 'accept', 'decline', 'join', 'play', 'back', 'rematch', 'double', 'end', 'cancel')],
        'ChallengeAnswer': [f'chans:{i.challenge}:0:t1:a'], 'ChallengeBackSelect': [f"chback:{i.challenge}|{u['Wilhelmina']}"],
        'ChallengeBet': [f"chbet:{i.challenge}:{u['Wilhelmina']}:1"], 'ChallengeGamesSelect': [f'chgames:{i.challenge}:1|3'],
        'ScoutButton': [f"scout:{a}:{u['Wilhelmina']}" for a in ('roast', 'again')] + [f"scout:challenge:{u['Wilhelmina']}:higher_lower:1"],
        'AttendanceButton': [f'att:{a}:{i.past}' for a in ('went', 'missed')],
        'MenuPost': ['mp:', 'mp:1'], 'MenuTakeDown': ['mx::901:5', 'mx:1:901:5'], 'MenuBack': ['mb::', 'mb:1:club|members', f"mb:1:their-list?u={d['Wilhelmina']}"],
        'MenuHome': ['mh:1:club'],
        'MenuPeople': [f"mu:1:{at}|{d['Wilhelmina']}" for at in ('person', 'cup-who', 'new-who', 'compare', 'give', 'their-list')],
        'MenuPick': [f'ms:1:{at}' for at in (f'film?f=~|{i.film}', f'poll?p=~|{i.poll}', 'leaderboard?by=~|kernels', f'challenge?c=~|{i.challenge}', 'bot-posts|tonight')],
        'MenuButton': [],                                                             # each place above, one by one
    }


TYPED = ('what is thy wisdom, cinemabot', '@CinemaBot who is going out this week?', '@CinemaBot tell me about Wilhelmina and Thaddeus',
         '@CinemaBot', 'just saw THE BIG EVENING, loved it', "Never trust a quotemark at midnight", 'hello?')


def places(i):
    """Every address a menu's button can hold, filled in."""
    from features import menu
    args = said(i)
    return {name: menu.to(name, **{k: v for k, v in (args.get(name) or {}).items()}) for name in menu._places}


def test_every_place_is_here(club):
    """A new screen, button or view says here what a press on it is."""
    from features import menu, shared
    args = said(club)
    assert {n for n, p in menu._places.items() if p.takes} == set(args), 'say what a press on it says'
    assert {c.__name__ for c in shared._registry['items']} == set(buttons(club))
    from helpers import bot_modules
    import sys
    views = {c for m in bot_modules() for c in vars(sys.modules[m]).values() if inspect.isclass(c) and issubclass(c, (discord.ui.View, discord.ui.Modal))
             and c.__module__.startswith('features')}
    assert {c.__name__ for c in views if not issubclass(c, shared.InItsClub)} == {'ClubPicker'}, 'a view finds its club again before each press'


# ─── Pressing it ──────────────────────────────────────────────────────────────

class Watched(Phone):
    """A phone that keeps everything it was ever shown, forms and pictures too."""
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.shown = []

    def _interaction(self, on=None):
        it = super()._interaction(on)
        modal, edit, change = it.response.send_modal, it.edit_original_response, it.response.edit_message

        async def send_modal(made):
            self.shown.append(json.dumps(made.to_dict(), ensure_ascii=False))
            await modal(made)

        async def edited(**kw):
            await edit(**kw)
            self._keep(**kw)

        async def changed_to(**kw):
            await change(**kw)
            self._keep(**kw)
        it.response.send_modal, it.edit_original_response, it.response.edit_message = send_modal, edited, changed_to
        return it

    def _keep(self, content=None, embed=None, view=None, attachments=(), files=(), **_):
        self.shown.append(json.dumps([content, embed and embed.to_dict(), view and view.to_components(), len(attachments or files)], ensure_ascii=False))

    async def _new(self, *a, **k):
        post = await super()._new(*a, **k)
        self._keep(**post.said)
        return post

    def tap(self, custom_id, on=None):
        """Press what has this id, as Discord would: `id|picked` for a list."""
        custom_id, _, picked = custom_id.partition('|')
        before = len(self.log)
        self._dispatch(on or self.old(), NS(custom_id=custom_id, label='An old one', style=discord.ButtonStyle.secondary, placeholder='An old one', options=[]),
                       [picked] if picked else None)
        assert len(self.log) > before, f'no answer to {custom_id}'
        return self

    def old(self):
        """A menu of theirs from before: where it is, and the way back, on its own buttons."""
        return Before(self.channel, True, content='Your menu')


class Before(Post):
    components = [NS(children=[NS(custom_id=i, label='An old one', style=discord.ButtonStyle.secondary) for i in ('m:1:members', 'mb:1:club', 'mh:1:members')])]


def dm(uid):
    return Watched('whoever', uid=uid, guild_id=None, channel=Room(77, guild_id=None))


def in_server(uid, manages=False, guild=GUILD):
    return Watched('whoever', uid=uid, guild_id=guild, channel=Room(901, guild_id=guild), manages=manages)


OUTSIDERS = {'a stranger': lambda: dm(STRANGER), 'somebody from another club': lambda: dm(QUILLON), 'somebody removed': lambda: dm(REMIGIUS),
             'somebody removed, in the server': lambda: in_server(REMIGIUS), 'somebody who left, in the server': lambda: in_server(SEVERIN),
             'whoever runs a server with no club': lambda: in_server(STRANGER, manages=True, guild=OTHER_GUILD)}


def its_own(club, who):
    """Whose rows may change: what they say about themselves is theirs (went to it or not, their name and picture)."""
    return next((club.u[name] for said, name in (('another club', 'Quillon'), ('removed', 'Remigius'), ('left', 'Severin')) if said in who), None)


def nothing_of_the_clubs(phone, what, wrong):
    found = [w for w in told('\n'.join(phone.shown)) + told('\n'.join(p.text for p in phone.channel.up))
             if not (phone.guild_id == GUILD and w == full_club.CLUB_NAME.lower())]                    # (whose server it is, is no secret there)
    if found:
        wrong.append((what, found, next((s for s in phone.shown if told(s)), '')[:300]))
    if any(broke in s for s in phone.shown for broke in ('omething went wrong', "ouldn't reach the server", "didn't come out right")):
        wrong.append((what, 'broke', phone.shown[-1][:300]))


@pytest.mark.parametrize('who', OUTSIDERS)
def test_no_place_in_the_menus_tells_them(club, who):
    """Each screen, action and form, as a new button would open it, as an old one of the club's own would, and from a post."""
    from features import menu
    wrong, before = [], kept()
    for name, at in places(club).items():
        for start in ('m::', 'm:1:', 'mo:1:'):
            phone = OUTSIDERS[who]()
            phone.tap(start + at)
            if isinstance(menu._places[name], menu.Form) and phone.form is not None:
                phone.form.interaction_check                                              # (every form has one)
                boxes = {b.custom_id: b for b in phone.form.walk_children() if isinstance(b, discord.ui.TextInput)}
                phone.fill(**{k: 'evening'[:b.max_length or 9] for k, b in boxes.items()})
            nothing_of_the_clubs(phone, start + at, wrong)
    assert not wrong, '\n'.join(map(str, wrong))
    assert not changed(before, besides=its_own(club, who))


@pytest.mark.parametrize('who', OUTSIDERS)
def test_no_other_button_tells_them(club, who):
    wrong, before = [], kept()
    for each in buttons(club).values():
        for custom_id in each:
            phone = OUTSIDERS[who]()
            phone.tap(custom_id)
            assert phone.shown, custom_id
            nothing_of_the_clubs(phone, custom_id, wrong)
    assert not wrong, '\n'.join(map(str, wrong))
    assert not changed(before, besides=its_own(club, who))


def commands(i):
    """Every typed command, with what may be typed after it."""
    from features import shared
    tree = {c.name: c for c in shared.client.tree.get_commands(type=discord.AppCommandType.chat_input)}
    choice = lambda v: NS(value=v, name=v)
    options = {'films': [{}, {'film': 'THE BIG EVENING'}, {'theatre': 'afi'}, {'when': 'week'}], 'profile': [{}, {'member': member(i.d['Wilhelmina'], 'Wilhelmina')}],
               'play': [{}, {'game': 'higher_lower'}], 'club': [{}, {'show': choice('channel')}], 'leaderboard': [{}, {'show': choice('channel')}],
               'help': [{}], 'setup': [{}, {'code': 'NOTACODE'}], 'cinemabot': [{}]}
    assert set(tree) == set(options)
    for name, takes in options.items():
        known = set(inspect.signature(tree[name].callback).parameters)
        for args in takes:
            assert set(args) <= known, (name, known)
            yield tree[name], args


def member(uid, name):
    return NS(id=uid, name=name.lower(), display_name='A name', mention=f'<@{uid}>', bot=False, display_avatar=NS(url='https://cdn.test/a.png'))


@pytest.mark.parametrize('who', OUTSIDERS)
def test_no_command_tells_them(club, who):
    wrong, before = [], kept()
    for command, args in commands(club):
        phone = OUTSIDERS[who]()
        phone.type(command, **args)
        assert phone.log, f'no answer to /{command.name}'
        nothing_of_the_clubs(phone, f'/{command.name} {list(args)}', wrong)
    for command in club.bot.client.tree.get_commands(type=discord.AppCommandType.user) + club.bot.client.tree.get_commands(type=discord.AppCommandType.message):
        phone = OUTSIDERS[who]()
        message = NS(id=777001, author=member(club.d['Wilhelmina'], 'Wilhelmina'), content='', channel=phone.channel, embeds=[], attachments=[])
        phone.type(NS(name=command.name, callback=lambda it, c=command, m=message: c.callback(it, m.author if c.type is discord.AppCommandType.user else m)))
        assert phone.log, f'no answer to {command.name}'
        nothing_of_the_clubs(phone, command.name, wrong)
    assert not wrong, '\n'.join(map(str, wrong))
    assert not changed(before, besides=its_own(club, who))


@pytest.mark.parametrize('who', OUTSIDERS)
def test_no_suggestion_while_typing_tells_them(club, who):
    """The lists Discord shows under an option as it's typed."""
    from features import servers, shared
    asked = 0
    for command in shared.client.tree.get_commands(type=discord.AppCommandType.chat_input):
        for name, option in command._params.items():
            if not callable(option.autocomplete):
                continue
            for typed in ('', 'e'):
                phone = OUTSIDERS[who]()
                it = phone._interaction()
                it.type, it.data, it.command, it.namespace = discord.InteractionType.autocomplete, {'name': command.name}, command, NS()

                async def go():
                    return await option.autocomplete(it, typed) if await servers.interaction_check(it) else []
                shared._club.set(shared._UNSET)
                got = asyncio.run(go())
                asked += 1
                assert not told(json.dumps([(c.name, str(c.value)) for c in got])), (command.name, name)
    assert asked >= 8


def message(channel, uid, text, guild=None):
    """Something typed, and the answers to it (`message.said`)."""
    out = NS(id=88000 + len(text), author=NS(id=uid, bot=False, name='whoever', display_name='Whoever'), webhook_id=None, content=text, mentions=[], attachments=[],
             embeds=[], reference=None, type=discord.MessageType.default, guild=guild, said=[], created_at=discord.utils.utcnow())

    async def reply(words=None, **_):
        out.said.append(words)

    async def react(emoji, **_):
        out.said.append(str(emoji))

    class Typing:
        async def __aenter__(self): ...
        async def __aexit__(self, *_): ...
    out.reply, out.add_reaction, channel.typing = reply, react, Typing
    out.channel = channel
    return out


def say(club, uid, text, guild=None):
    from features import chat, shared
    for memory in (shared._dm_clubs, chat._chat_history, chat._recent_msg, chat._chat_times, chat._channel_times):      # (nobody's told to slow down)
        memory.clear()
    out = message(Room(901 if guild else 77, guild_id=guild), uid, text, NS(id=guild, me=NS(id=1)) if guild else None)
    shared._club.set(shared._UNSET)
    asyncio.run(chat.on_message(out))
    return out.said


@pytest.mark.parametrize('who', ['a stranger', 'somebody from another club', 'somebody removed'])
def test_typing_to_it_in_a_dm_tells_them_nothing(club, who):
    """It says it knows of no club of theirs when it's spoken to, and the AI and the club's quotes are never asked."""
    from features.shared import NO_CLUB_MSG
    before = kept()
    for text in TYPED:
        assert say(club, OUTSIDERS[who]().uid, text) == ([NO_CLUB_MSG] if 'cinemabot' in text.lower() else []), text
    assert club.asked_ai == [] and not changed(before)


@pytest.mark.parametrize('name', ['Remigius', 'Severin'])
def test_typing_in_the_server_after_being_removed_or_leaving(club, name):
    """Whoever's in the channel can talk to it there. It's told nothing about the club, or about them, to answer with."""
    before = kept()
    said_ = [a for text in TYPED[1:] for a in say(club, PEOPLE[name][0], text, GUILD)]
    assert not told('\n'.join(map(str, said_))) and club.asked_ai
    assert not told([m['content'] for asked in club.asked_ai for m in asked if m['role'] == 'system'])
    assert not changed(before, besides=club.u[name])


# ─── And everyone else as before ──────────────────────────────────────────────

def first(club, uid, at, where=dm, **k):
    phone = where(uid, **k)
    phone.tap(f'm::{at}')
    return '\n'.join(phone.shown)


def test_the_same_presses_from_a_member(club):
    """In a DM a member gets their club: so what's kept from a stranger above was there to be told."""
    from features import menu
    all_told = set()
    for name, at in places(club).items():
        if isinstance(menu._places[name], menu.Screen):
            all_told |= set(told(first(club, WILHELMINA, at)))
    assert len(all_told) >= 15, all_told
    assert 'orsolya' in told(first(club, WILHELMINA, 'members')) and 'pollmark of the year' in told(first(club, WILHELMINA, 'polls'))
    assert say(club, WILHELMINA, '@CinemaBot what is on?') and club.asked_ai


def test_a_viewer_may_look_in_a_dm(club):
    assert 'orsolya' in told(first(club, PEOPLE['Ingrith'][0], 'members'))
    assert 'read-only' in first(club, PEOPLE['Ingrith'][0], f'go?s={club.show}')


def test_somebody_new_in_the_server_and_whoever_runs_it(club):
    """With no account yet, or none and Manage Server: a first press sets them up, as it did, and from then a DM works."""
    for uid, manages in ((full_club.NEWCOMER, False), (full_club.RUNS_SERVER, True)):
        assert 'orsolya' in told(first(club, uid, 'members', where=in_server, manages=manages))
        assert 'THE BIG EVENING' in first(club, uid, f'show?s={club.show}', where=in_server, manages=manages)
        assert 'orsolya' in told(first(club, uid, 'members'))


def test_somebody_in_several_clubs(club):
    """A button says which club it's for, and only one of theirs counts."""
    from app import app, db, GroupMembership, DiscordServer
    with app.app_context():
        db.session.add(GroupMembership(user_id=club.u['Wilhelmina'], group_id=club.other, role='member', status='active'))
        db.session.add(DiscordServer(guild_id='955', group_id=club.other, name='Else', channel_id='955'))
        db.session.commit()
    phone = dm(WILHELMINA)
    phone.tap(f'm:{club.other}:members')
    assert not told(phone.shown) and '2 on the site' in phone.shown[-1]
    phone = dm(WILHELMINA)
    phone.tap('m:1:members')
    assert 'orsolya' in told(phone.shown)
    phone = dm(QUILLON)                                          # theirs is the other one: what this club's button carries is no use to them
    phone.tap('m:1:members')
    assert not told(phone.shown) and '2 on the site' in phone.shown[-1]


def test_when_the_site_cant_say_who_they_are(club, monkeypatch):
    """Neither the club's things nor "you're not a member": try again. From a command, a button, a form and typed words."""
    from features import shared
    real = club.bot.api.get

    async def get(path, **q):
        if path == '/api/internal/clubs':
            raise OSError('no answer')
        return await real(path, **q)
    monkeypatch.setattr(club.bot.api, 'get', get)
    tree = {c.name: c for c in shared.client.tree.get_commands(type=discord.AppCommandType.chat_input)}
    for uid in (STRANGER, WILHELMINA):
        shared._dm_clubs.clear()
        for go in (lambda p: p.type(tree['club']), lambda p: p.type(tree['films']), lambda p: p.tap('m:1:members'), lambda p: p.tap('m:1:quote-add'), lambda p: p.tap('desk:board')):
            phone = dm(uid)
            go(phone)
            assert [p.text for p in phone.also] == [shared.UNREACHABLE_MSG] and phone.menu is None and phone.form is None
        assert say(club, uid, '@CinemaBot what is on?') == [shared.UNREACHABLE_MSG]


def test_a_form_opened_before_they_were_removed(club):
    """What's open on their screen is asked about again when it's sent."""
    from app import app, db, GroupMembership, REMOVED
    from features import shared
    phone = dm(WILHELMINA)
    phone.tap('m:1:quote-add')
    assert phone.form is not None
    with app.app_context():
        GroupMembership.query.filter_by(user_id=club.u['Wilhelmina'], group_id=1).update({'status': REMOVED})
        db.session.commit()
    before = kept()
    for fresh in (False, True):                                 # (the bot may still think they're in it: the site doesn't)
        if fresh:
            shared._dm_clubs.clear()
        phone.shown.clear()
        form, on = phone.form, phone.form_on
        phone.fill(text='A line', movie='Alien', character='')
        phone.form, phone.form_on = form, on
        assert not told(phone.shown) and not changed(before, besides=club.u['Wilhelmina'])
