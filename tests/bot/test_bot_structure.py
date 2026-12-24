"""The bot is split by feature (bot/features/*); each module registers its
persistent buttons and background loops for setup_hook to start. Nothing may
be left out — an unregistered button stops working after a restart, an
unregistered loop never runs."""
import inspect

from discord import AppCommandType
from discord.ext import tasks
from discord.ui import DynamicItem

import bot  # noqa: F401 — loads every feature
from features import shared, chat, alerts, schedule, threads, profile, polls, admin, games, challenges, tournaments, club, servers, members, stubs, front_desk, commands, posting, menu, films, play

FEATURES = (shared, chat, alerts, schedule, threads, profile, polls, admin, games, challenges, tournaments, club, servers, members, stubs, front_desk, commands, posting, menu, films, play)


def test_every_button_and_loop_is_registered():
    items = {obj for m in FEATURES for obj in vars(m).values()
             if inspect.isclass(obj) and issubclass(obj, DynamicItem) and obj is not DynamicItem and obj.__module__ == m.__name__}
    loops = {obj for m in FEATURES for name, obj in vars(m).items() if isinstance(obj, tasks.Loop)}
    assert items and set(shared._registry['items']) == items
    assert loops and set(shared._registry['loops']) == loops
    assert len(shared._registry['items']) == len(items)            # each once


def test_every_command_is_on_the_tree():
    names = {c.name for c in shared.client.tree.get_commands(type=AppCommandType.chat_input)}
    assert {'cinemabot', 'films', 'profile', 'poll', 'play', 'llm', 'help', 'quote', 'setup', 'letterboxd'} <= names
    assert len(names) == 17
    menus = [c for kind in (AppCommandType.user, AppCommandType.message) for c in shared.client.tree.get_commands(type=kind)]
    assert {c.name for c in menus} == {'Edit member', "Edit this member's watches", 'Fix this film'}
    assert all(c.guild_only for c in menus)
    assert all(c.default_permissions.manage_guild for c in menus if c.name != 'Fix this film')      # not in members' menus


def test_the_admins_commands_are_only_shown_to_admins():
    """Discord leaves them out of everyone else's list (the backend and the commands check too)."""
    hidden = {c.name for c in shared.client.tree.get_commands(type=AppCommandType.chat_input)
              if c.default_permissions and c.default_permissions.manage_guild}
    assert hidden == {'setup', 'digest', 'llm'}                      # /announcements is the organizers' too, and anyone can look


def tree(c):
    """{subcommand: its options as members see them}, nested for a group."""
    from discord import app_commands
    if isinstance(c, app_commands.Group):
        return {s.name: tree(s) for s in c.commands}
    return {p.display_name for p in c.parameters}


def test_commands_with_options_and_the_two_trees():
    """Most commands are one command, its choices as options Discord shows
    (action:, period:…), like /leaderboard. /tournament and /poll do many different
    things, so they're trees: each subcommand carries only its own options."""
    from discord import app_commands
    by_name = {c.name: c for c in shared.client.tree.get_commands()}
    assert sorted(n for n, c in by_name.items() if isinstance(c, app_commands.Group)) == ['poll', 'tournament']
    for name, option in (('quote', 'action'), ('llm', 'action'), ('leaderboard', 'period'), ('leaderboard', 'by'),
                         ('announcements', 'action')):
        params = {p.name: p for p in by_name[name].parameters}
        assert params[option].choices and not params[option].required, (name, option)
    assert tree(by_name['play']) == {'game', 'against', 'show'}
    cups = tree(by_name['tournament'])
    assert set(cups) == {'start', 'list'}
    cup = cups['start']
    assert {'format', 'game', 'player', 'player5', 'entry', 'prizes', 'match_time', 'club'} <= cup and 'opponent' not in cup
    assert cups['list'] == {'which'}
    poll = tree(by_name['poll'])
    assert poll == {'vote': {'poll', 'post'}, 'answers': {'poll'},
                    'make': {'request', 'based_on', 'scoring', 'wrong_picks', 'answers', 'in_discord'}}


def test_a_challenge_offers_every_quiz_game():
    """Challenge someone lists the backend's quiz games (quizzes.GAMES), each with a letter of its own in the menu's addresses."""
    import quizzes
    codes = challenges.GAME_CODES
    assert set(codes) == {'random', 'gauntlet', *quizzes.GAMES, 'trivia'} and len(set(codes.values())) == len(codes)


def test_every_command_fits_discords_limits():
    """Discord refuses the whole tree at sync if one description, option or
    choice is too long (100 characters), so a restart would leave every
    command stale."""
    from discord import app_commands

    def walk(c):                                  # (name, its most, description) for each piece
        if isinstance(c, app_commands.ContextMenu):
            yield c.name, 32, c.name              # an Apps-menu item has no description
            return
        yield c.name, 32, c.description
        if isinstance(c, app_commands.Group):
            for s in c.commands:
                yield from walk(s)
            return
        for p in c.parameters:
            yield p.display_name, 32, p.description
            yield from ((ch.name, 100, ch.name) for ch in p.choices)
    too_long = [(n, d) for c in shared.client.tree.get_commands() for n, most, d in walk(c)
                if len(n) > most or not 1 <= len(d) <= 100]
    assert too_long == []
