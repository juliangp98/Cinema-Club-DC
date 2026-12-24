"""Typed commands as a whole (features/commands.py): one that's gone says where it
went, and how often each is used is counted, with no names."""
import asyncio

import discord
import pytest
from discord import AppCommandType

from helpers import FakeInteraction, H, client


def run(coro):
    return asyncio.run(coro)


def sent_by_discord(*words):
    """What Discord sends for a command and its subcommands."""
    data = {'name': words[-1], 'options': []}
    for depth, word in enumerate(reversed(words[:-1])):
        data = {'name': word, 'options': [{**data, 'type': 1 if depth == 0 else 2}]}
    return data


def names():
    """Every command there is, as typed."""
    from features import shared

    def paths(c, at=''):
        here = f'{at}{c.name}'
        return set().union(*(paths(s, here + ' ') for s in c.commands)) if isinstance(c, discord.app_commands.Group) else {here}
    return set().union(*(paths(c) for c in shared.client.tree.get_commands(type=AppCommandType.chat_input)))


def through_the_tree(*words, guild=900, uid=500):
    """Run it as Discord would: the tree's check, then the command, or the error handler."""
    from features import shared
    it = FakeInteraction(uid=uid, guild_id=guild, data=sent_by_discord(*words))
    tree = shared.client.tree
    it.type, it.command, it._state = discord.InteractionType.application_command, None, shared.client._connection
    it.guild, it.command_failed = None, True                    # (so the client isn't asked to tell anyone it's done)

    async def go():
        try:
            await tree._call(it)
        except discord.app_commands.AppCommandError as e:
            await tree.on_error(it, e)
    run(go())
    return it


def test_every_pointer_is_from_a_command_thats_gone_to_one_that_exists(bot):
    from features import commands
    there = names()
    for old, (place, how) in commands.MOVED.items():
        assert not commands.exists(old) and old not in there, old
        assert commands.exists(place.lstrip('/')), (old, place)
        assert len(commands.moved(old)) < 200 and not how.endswith('.'), old
    assert all(commands.exists(n) for n in there) and commands.exists('Fix this film') and not commands.exists('play')


@pytest.mark.parametrize('guild', [900, 4040, None])
def test_a_command_thats_gone_says_where_it_went(bot, guild):
    """In the club's server, one with no club, and a DM: nobody has to be anybody to be told."""
    from features import commands
    it = through_the_tree('surprise', guild=guild)
    assert it.sent == [('message', commands.moved('surprise'), {'ephemeral': True})]
    assert it.last[1].startswith('`/surprise` is in `')
    assert through_the_tree('play', 'kernels', guild=guild).last[1].startswith('`/play kernels` is in `')
    assert "isn't a command anymore" in through_the_tree('nonsense', guild=guild).last[1]


def test_a_pickers_choices_for_a_command_thats_gone_say_nothing(bot):
    from features import shared
    it = FakeInteraction(data=sent_by_discord('surprise'))
    it.type = discord.InteractionType.autocomplete
    run(shared.on_tree_error(it, discord.app_commands.CommandNotFound('surprise', [])))
    assert it.sent == []


def test_a_command_that_breaks_still_says_so(bot):
    from features import shared
    it = FakeInteraction(data={'name': 'help'})
    run(shared.on_tree_error(it, discord.app_commands.AppCommandError('boom')))
    assert it.last[1].startswith('Something went wrong')


def test_uses_are_counted_a_week_with_no_names(bot, monkeypatch):
    from features import commands
    commands._used.clear()
    for _ in range(3):
        through_the_tree('help')
    through_the_tree('surprise')
    assert dict(commands._used) == {'help': 3, 'surprise': 1}
    run(commands.uses_loop.coro())
    through_the_tree('help')
    run(commands.uses_loop.coro())
    assert not commands._used
    rows = client().get('/api/internal/commands/used', headers=H).json
    assert [(r['name'], r['uses']) for r in rows] == [('help', 4), ('surprise', 1)] and set(rows[0]) == {'week_of', 'name', 'uses'}

    async def down(*a, **k):
        raise OSError('no answer')
    through_the_tree('help')
    monkeypatch.setattr(bot.api, 'post', down)
    run(commands.uses_loop.coro())
    assert dict(commands._used) == {'help': 1}                       # kept for next time
    commands._used.clear()
