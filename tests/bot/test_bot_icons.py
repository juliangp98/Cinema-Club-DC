"""The bot's own icons (bot/icon_set.py): uploaded as it starts, by the real discord.py, to a Discord on this machine
(tests/fake_discord.py). Whatever goes wrong there, the bot starts and answers, no drawing is sent twice, and no
message is refused over an icon."""
import asyncio
import importlib.util
import shutil
from types import SimpleNamespace as NS

import discord
import pytest

import icon_set
from discord_phone import check
from fake_discord import FakeDiscord
from features import shared

ALL = sorted(p.stem for p in icon_set.FOLDER.glob('*.png'))


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    """discord.py waits a second or more between its own tries, and the bot minutes between its."""
    class Quick:
        sleep = staticmethod(lambda s: asyncio.sleep(0))

        def __getattr__(self, name):
            return getattr(asyncio, name)
    monkeypatch.setattr(discord.http, 'asyncio', Quick())
    monkeypatch.setattr(icon_set, 'AGAIN', ())
    monkeypatch.setattr(icon_set, 'WAIT', 5)


@pytest.fixture
def start(monkeypatch):
    """`bot = await start(there)`: the whole bot logs in and starts, as after a restart. `bot.began`: its loops did."""
    async def ready():
        return True
    monkeypatch.setattr(shared, 'wait_for_backend', ready)
    monkeypatch.setattr(shared, 'setup_llm', ready)
    monkeypatch.setattr(shared, '_startup', {})

    async def go(there):
        icon_set._have.clear()                                         # nothing is kept from one start to the next
        began = []
        monkeypatch.setattr(shared, '_registry', {'items': [], 'startup': [], 'loops': [NS(start=lambda: began.append(dict(icon_set._have)))]})
        bot = await there.log_in(shared.CinemaClubBot())
        bot.began = began
        return bot
    return go


def answer(bot):
    """Somebody types a command, and the bot answers with an icon in it (or without)."""
    it = discord.Interaction(state=bot._connection, data={
        'id': '77', 'application_id': '4242', 'type': 2, 'token': 'made-up', 'version': 1, 'data': {'id': '5', 'name': 'leaderboard', 'type': 1},
        'user': {'id': '500', 'username': 'ana', 'discriminator': '0', 'avatar': None}, 'entitlements': [], 'authorizing_integration_owners': {}, 'attachment_size_limit': 0})
    return it.response.send_message(embed=discord.Embed(description=f'{icon_set.place(1)} **Ana**'), ephemeral=True)


def works(bot, there):
    """It started its loops, and it answers."""
    async def go():
        assert len(bot.began) == 1
        before = len(there.answers)
        await answer(bot)
        assert len(there.answers) == before + 1
        return there.answers[-1]['data']['embeds'][0]['description']
    return go()


async def settled():
    """Whatever is still uploading in the background gets done."""
    while icon_set._running:
        await asyncio.wait(set(icon_set._running))


def test_the_first_start_sends_them_all(start):
    async def go():
        async with FakeDiscord() as there:
            bot = await start(there)
            assert sorted(icon_set._have) == ALL and len(there.sent) == len(set(there.sent)) == len(ALL) == 17
            assert bot.began == [icon_set._have]                       # they're there before the first loop can post
            assert (await works(bot, there)).startswith(f'<:{next(n for n in there.names if n.startswith("cc_place_1_"))}:')
    asyncio.run(go())


def test_a_restart_sends_none(start):
    async def go():
        async with FakeDiscord() as there:
            await start(there)
            first, ids = len(there.sent), dict(icon_set._have)
            bot = await start(there)
            assert len(there.sent) == first and icon_set._have == ids
            await works(bot, there)
    asyncio.run(go())


def test_only_the_missing_ones_are_sent(start):
    async def go():
        async with FakeDiscord() as there:
            await start(there)
            gone = there.emojis.pop(3)['name'], there.emojis.pop(7)['name']          # two taken away in the developer portal
            there.emojis.append({**there.emojis[0], 'id': '1', 'name': 'something_else'})
            there.sent.clear()
            await start(there)
            assert sorted(there.sent) == sorted(gone) and sorted(icon_set._have) == ALL
    asyncio.run(go())


def test_one_discord_wont_take(start, capsys):
    async def go():
        async with FakeDiscord() as there:
            there.refuses = {'place_2', 'poll'}
            bot = await start(there)
            assert sorted(icon_set._have) == [n for n in ALL if n not in there.refuses] and len(there.sent) == len(ALL)      # the ones after it still go
            assert icon_set.lead('poll', 'Vote.') == 'Vote.' and icon_set.lead('trivia', 'Which?').startswith('<:cc_trivia_')
            assert await works(bot, there) == '1\\. **Ana**'            # no gold 1 above a typed 2
    asyncio.run(go())
    assert "Discord won't take cc_poll_" in capsys.readouterr().out


@pytest.mark.parametrize('slow', ('the list', 'the uploads'))
def test_discord_is_slow(start, monkeypatch, slow):
    monkeypatch.setattr(icon_set, 'WAIT', 0.15)

    async def go():
        async with FakeDiscord() as there:
            there.slow = 0.3 if slow == 'the list' else 0.04
            loop = asyncio.get_running_loop()
            before = loop.time()
            bot = await start(there)
            assert loop.time() - before < 1 and len(icon_set._have) < len(ALL) and icon_set._running
            assert await works(bot, there) == '1\\. **Ana**'            # it answers meanwhile, in words
            there.slow = 0
            await settled()
            assert sorted(icon_set._have) == ALL and len(there.names) == len(set(there.names)) == len(ALL)
            assert (await works(bot, there)).startswith('<:cc_place_1_')
    asyncio.run(go())


@pytest.mark.parametrize('trouble', (503, 500, 403, 404, 429, 'drop'))
def test_discord_is_down(start, trouble, capsys):
    async def go():
        async with FakeDiscord() as there:
            there.trouble = trouble
            bot = await start(there)
            assert icon_set._have == {} and there.emojis == [] and bot.began == [{}]
            assert await works(bot, there) == '1\\. **Ana**' and icon_set.sign('lock') == '🔒' and icon_set.icon('poll') == ''
            there.trouble = None
            await start(there)
            assert sorted(icon_set._have) == ALL and len(there.names) == len(ALL)
    asyncio.run(go())
    assert 'The next start tries again' in capsys.readouterr().out


def test_it_tries_again_by_itself(start, monkeypatch):
    monkeypatch.setattr(icon_set, 'AGAIN', (0.05, 0.05))

    async def go():
        async with FakeDiscord() as there:
            there.trouble = 503
            await start(there)
            assert icon_set._have == {} and icon_set._running
            there.trouble = None
            await settled()
            assert sorted(icon_set._have) == ALL and len(there.names) == len(ALL)
    asyncio.run(go())


def test_a_changed_drawing(start, monkeypatch, tmp_path):
    folder = tmp_path / 'icons'
    shutil.copytree(icon_set.FOLDER, folder)
    monkeypatch.setattr(icon_set, 'FOLDER', folder)

    async def go():
        async with FakeDiscord() as there:
            await start(there)
            was, others = icon_set.icon('poll'), {n: x for n, x in icon_set._have.items() if n != 'poll'}
            there.sent.clear()
            with open(folder / 'poll.png', 'ab') as f:
                f.write(b'redrawn')
            await start(there)
            assert len(there.sent) == 1 and there.sent[0].startswith('cc_poll_') and icon_set.icon('poll') != was
            assert {n: x for n, x in icon_set._have.items() if n != 'poll'} == others
            assert was.split(':')[1] in there.names                    # posts from before still show theirs
    asyncio.run(go())


def test_a_restart_in_the_middle(start):
    async def go():
        async with FakeDiscord() as there:
            there.lasts, there.trouble = 5, None
            bot = await start(there)
            assert len(icon_set._have) == len(there.names) == 5
            await works(bot, there)
            there.lasts, there.trouble = None, None
            there.sent.clear()
            await start(there)
            assert len(there.sent) == len(ALL) - 5 and len(there.names) == len(set(there.names)) == len(ALL) and sorted(icon_set._have) == ALL
    asyncio.run(go())


def test_the_bot_stops_while_they_upload(start, monkeypatch):
    monkeypatch.setattr(icon_set, 'WAIT', 0.05)

    async def go():
        async with FakeDiscord() as there:
            there.slow = 0.03
            bot = await start(there)
            await bot.close()
            await asyncio.wait_for(settled(), 5)                       # it doesn't hang on, or bring anything down with it
            assert len(there.names) < len(ALL)
            there.slow = 0
            await start(there)
            await settled()
            assert len(there.names) == len(set(there.names)) == len(ALL) and sorted(icon_set._have) == ALL
    asyncio.run(go())


def another():
    """The bot's memory of its icons, in a second process."""
    spec = importlib.util.spec_from_file_location('icon_set_too', icon_set.__file__)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.AGAIN = ()
    return module


@pytest.mark.parametrize('once', (True, False))
def test_two_starts_at_once(once):
    """Both see an empty list, and both send. A name can only be there once, so whoever's second takes the one that is.
    (If Discord ever kept both, the next start would settle on the older one, and send nothing.)"""
    async def go():
        async with FakeDiscord() as there:
            there.once, there.together = once, 2
            one, two = icon_set, another()
            a, b = [await there.log_in(discord.Client(intents=discord.Intents.none())) for _ in range(2)]
            await asyncio.gather(one.start(a), two.start(b))
            assert sorted(one._have) == sorted(two._have) == ALL
            if once:
                assert one._have == two._have and len(there.names) == len(ALL)
            there.sent.clear()
            third, fourth = another(), another()
            await asyncio.gather(third.start(a), fourth.start(b))
            older = {e['name']: e['id'] for e in reversed(there.emojis)}
            assert there.sent == [] and third._have == fourth._have and sorted(x.split(':')[1:] for x in third._have.values()) == sorted([n, f'{i}>'] for n, i in older.items())
    asyncio.run(go())


def test_an_upload_that_worked_though_discord_said_otherwise(start):
    """discord.py tries a 500 again by itself, and the name is taken by then: by the one that did arrive."""
    async def go():
        async with FakeDiscord() as there:
            there.lost = 3
            await start(there)
            assert sorted(icon_set._have) == ALL and len(there.names) == len(set(there.names)) == len(ALL)
    asyncio.run(go())


def test_discord_asks_it_to_slow_down(start):
    async def go():
        async with FakeDiscord() as there:
            there.limited = 4
            await start(there)
            assert sorted(icon_set._have) == ALL and len(there.sent) == len(ALL) + 4 and len(there.names) == len(ALL)
    asyncio.run(go())


def test_a_folder_that_isnt_there(start, monkeypatch, tmp_path):
    monkeypatch.setattr(icon_set, 'FOLDER', tmp_path / 'nowhere')

    async def go():
        async with FakeDiscord() as there:
            bot = await start(there)
            assert there.sent == [] and await works(bot, there) == '1\\. **Ana**'
    asyncio.run(go())


def test_an_icon_discord_doesnt_know():
    """In text it's only text. On a button it gets the whole message refused, so the bot has none there (discord_phone.check)."""
    async def go():
        async with FakeDiscord() as there:
            client = await there.log_in(discord.Client(intents=discord.Intents.none()))
            icon_set._have.update({n: f'<:cc_{n}_0000:{i}>' for i, n in enumerate(ALL, 1410000000000000001)})      # none of them there
            channel = client.get_partial_messageable(1)
            embed = discord.Embed(title='A poll', description=icon_set.lead('poll', 'Vote.')).add_field(name='So far', value=f'{icon_set.place(1)} HEAT')
            await channel.send(f"{icon_set.sign('check')} Saved.", embed=embed)
            assert there.messages[0]['embeds'][0]['description'] == '<:cc_poll_0000:1410000000000000011> Vote.'
            view = discord.ui.View()
            view.add_item(discord.ui.Button(label='Vote', emoji=icon_set.icon('poll')))
            with pytest.raises(discord.HTTPException):
                await channel.send('Vote.', view=view)
            check(embed=embed)
            for wrong in ({'content': 'Vote.', 'view': view}, {'embed': discord.Embed(title=icon_set.icon('poll'))},
                          {'embed': discord.Embed(description='Vote.').set_footer(text=icon_set.icon('poll'))},
                          {'embed': discord.Embed().add_field(name=icon_set.icon('poll'), value='HEAT')}):
                with pytest.raises(AssertionError, match='where it doesn'):
                    check(**wrong)
    asyncio.run(go())


def test_the_plain_ones():
    assert [icon_set.sign(n) for n in ('check', 'cross', 'lock')] == ['✅', '❌', '🔒'] and [icon_set.square(d) for d in (True, False)] == ['🟩', '⬜']
    assert [icon_set.place(n) for n in (1, 2, 3, 4, 12)] == ['1\\.', '2\\.', '3\\.', '4\\.', '12\\.'] and icon_set.lead('poll', 'Vote.') == 'Vote.'
    icon_set._have.update(square='<:cc_square_1111:1>', place_1='<:cc_place_1_1111:2>', lock='<:cc_lock_1111:3>')
    assert icon_set.square(False) == '⬜' and icon_set.place(1) == '1\\.' and icon_set.sign('lock') == '<:cc_lock_1111:3>'
    icon_set._have.update(square_punched='<:cc_square_punched_1111:4>', place_2='<:cc_place_2_1111:5>', place_3='<:cc_place_3_1111:6>')
    assert icon_set.square(False) == '<:cc_square_1111:1>' and icon_set.place(1) == '<:cc_place_1_1111:2>' and icon_set.place(4) == '4\\.'
