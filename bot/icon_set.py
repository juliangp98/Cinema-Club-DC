"""The bot's own icons: the drawings in bot/icons, uploaded as emoji that belong to the bot and work wherever it writes.

Each start asks Discord which it has and sends the rest. A drawing's name there carries a bit of its file
(cc_poll_3f2a), so a changed drawing is a new emoji and old posts keep the one they were sent with: none is ever
deleted. Their ids are only remembered while the bot runs, since every bot has its own. Nothing that goes wrong here
stops the bot or a message: without an icon there are just the words, or a plain sign where one says something by itself.

They go in text only: a message's words, an embed's description, a field's value. Titles aren't sure to show them, and
footers, lists, forms and thread names don't. On a button, an id Discord doesn't know gets the whole message refused,
so there are none on buttons either (tests/discord_phone.py checks every message for it).
"""
import asyncio
import hashlib
from pathlib import Path

import discord

FOLDER = Path(__file__).resolve().parent / 'icons'
WAIT = 10                            # seconds a start waits for them, then it goes on without
AGAIN = (10 * 60, 2 * 60 * 60)       # when Discord is in trouble: two more tries, and then the next start's
# Signs that say something by themselves. Each group is ours or plain together: a gold 1 above a typed 2 looks broken.
# (The dot is escaped: Discord takes "1." for a list and numbers it again.)
PLAIN = ({'check': '✅', 'cross': '❌'}, {'lock': '🔒'}, {'square': '⬜', 'square_punched': '🟩'},
         {'place_1': '1\\.', 'place_2': '2\\.', 'place_3': '3\\.'})

_have = {}                           # its name here → how it's written in a message, for those Discord has
_running = set()                     # (a task nobody holds on to can vanish halfway)


# ─── In a message ─────────────────────────────────────────────────────────────

def icon(name):
    """As it's written in a message, or nothing while Discord doesn't have it."""
    return _have.get(name, '')


def sign(name):
    """One that says something by itself: check, cross, lock."""
    group = next(g for g in PLAIN if name in g)
    return _have[name] if all(n in _have for n in group) else group[name]


def square(done):
    """A square of a bingo card: punched, or still empty."""
    return sign('square_punched' if done else 'square')


def place(n):
    """Before a name on a board: the first three in gold, then "4."."""
    return sign(f'place_{n}') if n in (1, 2, 3) else f'{n}\\.'


def lead(name, words):
    """A post in the channel, where every game's posts are mixed: its icon before the first line."""
    return f'{icon(name)} {words}' if icon(name) else words


# ─── Uploading them ───────────────────────────────────────────────────────────

def drawings():
    """{what Discord calls it: (its name here, the picture)}."""
    out = {}
    for path in sorted(FOLDER.glob('*.png')):
        data = path.read_bytes()
        out[f'cc_{path.stem}_{hashlib.sha256(data).hexdigest()[:4]}'] = path.stem, data
    return out


async def sync(client):
    """Learn which ones Discord has, and send it the rest. Raises when Discord is in trouble. Being told no about one
    isn't trouble: it would say no again."""
    ours = drawings()

    async def learn():
        for e in sorted(await client.fetch_application_emojis(), key=lambda e: e.id, reverse=True):      # of two with one name, the first made
            if e.name in ours:
                _have[ours[e.name][0]] = str(e)
    await learn()
    for name, (here, data) in ours.items():
        if here in _have:
            continue
        try:
            _have[here] = str(await client.create_application_emoji(name=name, image=data))
        except discord.HTTPException as e:
            if e.status != 400:
                raise
            await learn()                    # a name can be there once: another start may have just sent it
            if here not in _have:
                print(f"icons: Discord won't take {name}: {e}")


async def _keep_at_it(client, tried):
    for wait in (*AGAIN, None):
        try:
            await sync(client)
            print(f'icons: {len(_have)} ready')
            return
        except Exception as e:
            print(f"icons: {len(_have)} ready, the rest not yet ({e!r}). {f'Trying again in {wait // 60} minutes' if wait else 'The next start tries again'}")
        finally:
            tried.set()
        if wait is None:
            return
        await asyncio.sleep(wait)


async def start(client):
    """As the bot starts. It waits a little, so the first messages have them, and never longer than WAIT."""
    tried = asyncio.Event()
    task = asyncio.create_task(_keep_at_it(client, tried))
    _running.add(task)
    task.add_done_callback(_running.discard)
    try:
        await asyncio.wait_for(tried.wait(), WAIT)
    except TimeoutError:
        print(f'icons: Discord is slow. The bot starts with {len(_have)} and the rest follow')
