"""Anybody on Discord can send the bot a message. Somebody who's in none of its clubs gets what a server
with no club gets, films and help, and never a club's names, plans or words: from every command, screen, button,
list, form and typed message, new ones and ones on old messages. The same for somebody from another club, and for
somebody an admin removed who's still in the server. (The backend refuses them too: test_internal_access.py.)

Every place the bot has is listed (all_buttons.py) with what a press on it could say; a new one that isn't fails."""
import asyncio
import inspect
import json
from types import SimpleNamespace as NS

import discord
import pytest

import full_club
from all_buttons import buttons, commands, dm, in_server, member, open_club, places, said
from discord_phone import Room
from full_club import GUILD, OTHER_GUILD, PEOPLE, STRANGER, changed, kept, told

QUILLON, REMIGIUS, SEVERIN, WILHELMINA = (PEOPLE[n][0] for n in ('Quillon', 'Remigius', 'Severin', 'Wilhelmina'))


@pytest.fixture
def club(monkeypatch):
    return open_club(monkeypatch)


TYPED = ('what is thy wisdom, cinemabot', '@CinemaBot who is going out this week?', '@CinemaBot tell me about Wilhelmina and Thaddeus',
         '@CinemaBot', 'just saw THE BIG EVENING, loved it', "Never trust a quotemark at midnight", 'hello?')


def test_every_place_is_here(club):
    """A new screen, button or view says in all_buttons.py what a press on it is."""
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


@pytest.mark.parametrize('who, words', [('somebody removed, in the server', "you're not in this club"), ('somebody who left, in the server', "you're not in this club")])
def test_the_start_is_only_what_works_for_them(club, who, words):
    phone = OUTSIDERS[who]().open('home')
    assert words in phone.text and phone.labels == ["What's on tonight", 'Films', 'Help', 'Open the site']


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
    """It says it knows of no club of theirs, whatever they write, and the AI and the club's quotes are never asked."""
    from features.shared import NO_CLUB_MSG
    before = kept()
    for text in TYPED:
        assert say(club, OUTSIDERS[who]().uid, text) == [NO_CLUB_MSG], text
    assert club.asked_ai == [] and not changed(before)


@pytest.mark.parametrize('name', ['Remigius', 'Severin'])
def test_typing_in_the_server_after_being_removed_or_leaving(club, name, monkeypatch):
    """Whoever's in the channel can talk to it there. It's told nothing about the club, or about them, to answer with."""
    from features import chat
    for chance in ('NAMED_CHANCE', 'WRITTEN_CHANCE', 'TRIGGER_CHANCE'):
        monkeypatch.setattr(chat, chance, 0)                    # (a line nobody asked for, now and then: whoever's talking)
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
    assert len(all_told) >= 14, all_told                                      # (15, but for the hours after midnight, when there's no tonight)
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
