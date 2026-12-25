"""Typed commands as a whole: where one that's gone went, and how often each is used.

A command that's been replaced goes in MOVED, in the same change that removes it: Discord
can go on offering it for a while (an app left open, a list not refreshed yet), and whoever
picks it gets told where it is now instead of "Something went wrong".
"""
import collections

from discord import AppCommandType, app_commands
from discord.ext import tasks

from .shared import api, client, register

# What it was called, subcommands with their command → (where it is now, how to get there from it).
MOVED = {
    'showtimes': ('/films', "What's on, or fill in `when` and `theatre`"),
    'movie': ('/films', 'fill in `film`, or pick one from any list'),
    'find': ('/films', 'press Find'),
    'theatre': ('/films', 'fill in `theatre`, or press Theatres'),
    'rsvp': ('/films', 'fill in `film`, then pick the showing. The ones you said yes to are under My plans'),
    'discuss': ('/films', 'pick the film, then the showing, then Discuss'),
    'watch': ('/films', 'pick the film, then + Watchlist'),
    'surprise': ('/films', 'press Find, then Surprise me'),
    'foryou': ('/films', 'press Find, then For you'),
    'play today': ('/play', 'the same screen, without the today'),
    'play solo': ('/play', 'fill in `game`, or press Trivia, Bingo card or Quiz games'),
    'play challenge scout': ('/play', 'press Who to challenge'),
    'play challenge list': ('/play', "press Challenges: yours, or the club's"),
    'play challenge': ('/play', 'press Challenge someone, or fill in `against`'),
    'challenge list': ('/play', "press Challenges: yours, or the club's"),
    'challenge': ('/play', 'press Challenge someone, or fill in `against`'),
    'play tournament list': ('/play', "press Tournaments: yours, or the club's"),
    'play tournament': ('/play', 'press Tournaments, then Start a tournament'),
    'tournament list': ('/play', "press Tournaments: yours, or the club's"),
    'tournament': ('/play', 'press Tournaments, then Start a tournament'),
    'play kernels': ('/leaderboard', 'My kernels is the button under it'),
    'poll make': ('/play', 'press Polls, then New poll'),
    'poll answers': ('/play', 'press Polls, pick the poll, then Answers'),
    'poll': ('/play', "press Polls: what's open, and your ballot"),
    'letterboxd': ('/profile', "press Letterboxd. To connect somebody else's, a club admin opens their profile, then Edit member"),
    'link': ('/profile', 'press Account, then Enter a code'),
    'notifications': ('/profile', 'press Alerts'),
    'quote': ('/club', 'fill in `page` with Quotes. Find, add, fix and remove are buttons there'),
    'announcements': ('/club', 'press Club settings, then What the bot posts'),
    'digest': ('/club', "press Club settings, What the bot posts, then This week's digest"),
    'llm': ('/setup', 'press AI models'),
}


def typed_name(interaction):
    """The command as Discord sent it: 'rsvp', or 'play challenge start'. (interaction.command is
    empty for one the bot doesn't have.)"""
    data = interaction.data or {}
    words, options = [str(data.get('name') or '?')], data.get('options') or []
    while options and options[0].get('type') in (1, 2):              # a subcommand, or a group of them
        words.append(options[0]['name'])
        options = options[0].get('options') or []
    return ' '.join(words)


def exists(name):
    """Whether the bot still has this command (typed_name's form)."""
    menus = (AppCommandType.user, AppCommandType.message)
    if any(c.name == name for kind in menus for c in client.tree.get_commands(type=kind)):
        return True
    first, *rest = name.split()
    found = client.tree.get_command(first)
    for word in rest:
        found = found.get_command(word) if isinstance(found, app_commands.Group) else None
    return found is not None and not isinstance(found, app_commands.Group)


def moved(name):
    """What to say to someone who used a command the bot no longer has."""
    parts = name.split()
    for n in range(len(parts), 0, -1):                               # 'play today' before 'play'
        old = ' '.join(parts[:n])
        if old in MOVED:
            place, how = MOVED[old]
            return f'`/{old}` is in `{place}` now: {how}.'
    return f"`/{name}` isn't a command anymore. `/help` lists what there is."


# ─── How often each is used ───────────────────────────────────────────────────
# A number per command per week, to know what's worth keeping where. Never who, or which club.

_used = collections.Counter()


def count(name):
    _used[name] += 1


@tasks.loop(minutes=5)
async def uses_loop():
    if not _used:
        return
    sent = dict(_used)
    _used.clear()
    try:
        await api.post('/api/internal/commands/used', {'used': sent})
    except Exception as e:                                           # next time, then
        _used.update(sent)
        print(f'commands: counts not saved: {e!r}')


@uses_loop.before_loop
async def before_uses():
    await client.wait_until_ready()


register(loops=(uses_loop,))
