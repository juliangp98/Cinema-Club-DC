"""The puzzles in Discord (backend/puzzles.py): the day's, the same for everybody, and any of them any time. The backend runs
them and says what's to be seen; here each game is its buttons and lists, and puzzle_embeds.py its words. Under /play, with a
button for the day's in the question of the day's post (games.py), and `/play answer:`, which lists TMDB's titles as they're
typed: a pop-up can't.

In an address: `g` which game (GAMES; none: the day's), `t` the turn it's on, `c` a move (MOVES, or a letter for what kind and
then what), `o` the films picked so far in Four reels, `x` what a typed title's for, `a` the title and `f` TMDB's number for it,
`r` a puzzle that's done.
"""
import re

import discord
from discord import app_commands

import puzzle_embeds
from .shared import PUBLIC, SITE_URL, ApiError, api, club, server_words
from . import menu

SITE = ('Puzzles on the site', f'{SITE_URL}/play/puzzles')
GAMES = {'dc': 'deep_cuts', 'fr': 'four_reels', 'tr': 'run', 'gr': 'grid', 'co': 'connect', 'ma': 'marquee', 'ti': 'timeline'}
CODES = {kind: code for code, kind in GAMES.items()}
TILES = 'abcdefghijklmnop'                                       # Four reels' films, in an address: 'adg' is 1, 4 and 7
MOVES = {'start': {'start': True}, 'new': {'new': True}, 'go': {'go': True}, 'skip': {'skip': True}, 'undo': {'back': True}, 'end': {'give_up': True}, 'before': {'choice': 'before'},
         'after': {'choice': 'after'}}


@menu.screen('pz-all', parent='play')
async def every(m):
    """The day's, and each game any time."""
    got = await api.get('/api/internal/puzzles', **m.who)
    buttons = [menu.button(g['label'], menu.to('pz', g=CODES[g['kind']]), 'main' if g['open'] else None) for g in got['games'] if g['kind'] in CODES]
    return menu.Card(puzzle_embeds.puzzles_embed(got), [got['today'] and [menu.button("Today's puzzle", menu.to('pz'), None if got['today']['done'] else 'main')],
                                                        *(buttons[n:n + 4] for n in range(0, len(buttons), 4))], site=SITE)


async def _puzzle(who, g=''):
    got = await api.get('/api/internal/puzzle', **who, **({'game': GAMES.get(g, g)} if g else {}))
    if not got['puzzle']:
        raise menu.Sorry("There's no puzzle today. There'll be one tomorrow." if not g else "There's no such game.")
    return got


class _At:
    """Where the buttons of a puzzle go: a move, the pop-up for a title, or the same screen with other films picked."""
    def __init__(self, g, turn):
        self.g, self.turn = g, turn

    def __call__(self, c):
        return menu.to('pz-go', g=self.g, t=self.turn, c=c)

    def say(self, x=''):
        return menu.to('pz-say', g=self.g, t=self.turn, x=x)

    def here(self, o):
        return menu.to('pz', g=self.g, o=o)


@menu.screen('pz', parent='pz-all')
async def puzzle(m, g='', o=''):
    """The day's or one of a game's: where you are in it, or how the day's went. `o`: the films you've picked so far, in Four reels."""
    got = await _puzzle(m.who, g)
    p, now = got['puzzle'], got['puzzle']['play']
    if now and now['done']:
        return menu.to('pz-over', r=now['id'])
    if not now:
        return menu.Card(puzzle_embeds.puzzle_embed(p, got['sheet']), [[menu.button('Play', menu.to('pz-go', g=g, c='start'), 'main')]], site=SITE)
    picked = [c for c in o[:4] if TILES.find(c) + 1 in {t['n'] for t in now['tiles']}] if p['kind'] == 'four_reels' else []
    rows, last = ROWS[p['kind']](now, _At(g, now['turn']), picked)
    another, site = g and menu.button('New one', menu.to('pz-go', g=g, c='new')), SITE
    if another and len(rows) > 3:                                # Four reels has no room for a row of its own, so it goes where the way to the site was
        last, site = (*last, another), None
    elif another and rows and isinstance(rows[-1], list) and len(rows[-1]) < 5:
        rows[-1].append(another)
    elif another:
        rows.append([another])
    if (first := next(iter(_unsent(p)), None)) and len(rows) < 5:         # (the latest: how it went has them all)
        counts = _should_count(now, first, g)
        if isinstance(rows[-1], list) and len(rows[-1]) < 5 and p['kind'] != 'grid' or len(rows) > 3:
            rows[-1].append(counts)
        else:
            rows.append([counts])
    return menu.Card(puzzle_embeds.puzzle_embed(p, got['sheet'], len(picked)), rows, site=site, last=last)


def _unsent(p):
    return [r for r in p.get('refused') or () if not r['sent']]


def _should_count(now, r, g=''):
    """An answer it wouldn't take, and they say it's right (backend/should_count.py)."""
    return menu.button(f"“{r['said']}” should count"[:80], menu.to('pz-ask', p=now['id'], n=str(r['n']), g=g))


@menu.action('pz-ask')
async def puzzle_ask(m, p='', n='', g=''):
    got = (await api.post('/api/internal/puzzle/ask', {**m.who, 'play': p, 'n': n}))['puzzle']
    m.say("Sent. If it's right, your score is put right too, and the bell on the site says so.")
    return menu.to('pz-over', r=p) if got['play']['done'] else menu.to('pz', g=g)


# ─── Each game's buttons: (the rows, the ones beside Back and Home) ───────────

def _deep_cuts(now, at, picked):
    if now['question']:
        return [[menu.button('Name a film', at.say(), 'main'), menu.button('Skip', at('skip'))]], ()
    return [[menu.button('Next question' if now['n'] else 'Show the first question', at('go'), 'main')]], ()


def _four_reels(now, at, picked):
    def tile(t):
        c = TILES[t['n'] - 1]
        on = c in picked
        return menu.button(f"{t['n']}. {t['title']}"[:80], at.here(''.join(x for x in picked if x != c) if on else ''.join([*picked, c])),
                           'yes' if on else None, disabled=len(picked) == 4 and not on)
    tiles = [tile(t) for t in now['tiles']]
    return [tiles[n:n + 4] for n in range(0, len(tiles), 4)], (
        menu.button('Submit', at('t' + ''.join(picked)), 'main', disabled=len(picked) < 4), menu.button('Clear', at.here(''), disabled=not picked))


def _run(now, at, picked):
    year = now['current']['year']
    less, more = (now['words']['less_short'], now['words']['more_short']) if now.get('words') else (f'Before {year}', f'After {year}')
    return [[menu.button(less, at('before')), menu.button(more, at('after'))]], ()


def _grid(now, at, picked):
    def square(c):
        who, what = now['rows'][c['n'] // 3]['name'], now['cols'][c['n'] % 3]
        return menu.button(f"{c['n'] + 1}. {c['film']['title'] if c['film'] else f'{who}, {what}'}"[:80], at.say(str(c['n'])), 'yes' if c['film'] else None, disabled=bool(c['film']))
    squares = [square(c) for c in now['cells']]
    return [squares[n:n + 3] for n in range(0, 9, 3)], ()


def _connect(now, at, picked=()):
    people = now['of'] == 'people'
    at_ = now['chain'][-1] if now['chain'] else now['from']
    says = f"Who from {at_['title']}?" if people else f"Which of {at_['name']}'s films?"
    options = [(x['name'] if people else f"{x['title']} ({x['year']})", f"p{x['id']}") for x in now['choices']]
    return [options and menu.pick(says, options, at(menu.PICK)), [menu.button('Go back one', at('undo'), disabled=not now['chain']), menu.button('Give up', at('end'))]], ()


connect_rows = lambda now, at: _connect(now, at)[0]              # the same in a challenge (play.answers)


def _marquee(now, at, picked):
    used = {u['letter'] for u in now['used']}
    lists = [[c for c in half if c not in used] for half in ('ABCDEFGHIJKLM', 'NOPQRSTUVWXYZ')]
    return [*(menu.pick(says, [(c, f'l{c}') for c in half], at(menu.PICK)) for says, half in zip(('A letter, A to M', 'A letter, N to Z'), lists) if half),
            [menu.button('Solve it', at.say('s'), 'main')]], ()


def _timeline(now, at, picked):
    years = [f['year'] for f in now['strip']]
    gaps = [(f'Before {years[0]}', 'g0'), *((f'Between {a} and {b}', f'g{n}') for n, (a, b) in enumerate(zip(years, years[1:]), 1)), (f'After {years[-1]}', f'g{len(years)}')]
    return [menu.pick(f"Where does {now['next']['title']} go?", gaps, at(menu.PICK))], ()


ROWS = {'deep_cuts': _deep_cuts, 'four_reels': _four_reels, 'run': _run, 'grid': _grid, 'connect': _connect, 'marquee': _marquee, 'timeline': _timeline}


# ─── Moves ────────────────────────────────────────────────────────────────────

@menu.action('pz-go')
async def puzzle_go(m, g='', t='', c=''):
    """One move: one of MOVES, a gap (g3), somebody or a film (p500), a letter (lE), or four films by their letters (tadgk)."""
    said = MOVES.get(c)
    if said is None and c[:1] in ('g', 'p') and c[1:].isdigit():
        said = {'gap' if c[0] == 'g' else 'pick': int(c[1:])}
    elif said is None and c[:1] == 'l':
        said = {'letter': c[1:]}
    elif said is None:                                           # the backend goes by which films they are, not where they stand
        tiles = {x['n']: x['id'] for x in ((await _puzzle(m.who, g))['puzzle']['play'] or {}).get('tiles', ())}
        said = {'pick': [tiles.get(TILES.find(x) + 1) for x in c[1:]]}
    return await _moved(m, g, t, said)


async def _moved(m, g, t, said):
    try:
        p = (await api.post('/api/internal/puzzle', {**m.who, **({'turn': t} if t else {}), **({'game': GAMES.get(g, g)} if g else {}), **said}))['puzzle']
        if p['play']['done']:
            return menu.to('pz-over', r=p['play']['id'])
    except ApiError as e:
        if e.status not in (400, 409):
            raise
        if e.status == 400:                                      # (a double press or an old message: just where it is now)
            m.say(server_words(e) or "That can't be played now.")
    return menu.to('pz', g=g)


def _title(a, x, f=''):
    """A title as the backend takes it. `x`: the grid's square it's for, or 's' to solve the marquee."""
    picked = {'film': int(f)} if f.isdigit() else {}
    return {'solve': a, **picked} if x == 's' else {'say': a, **({'cell': int(x)} if x else {}), **picked}


@menu.form('pz-say', 'Name a film', [menu.Field('q', 'Its title', 'Close enough will do. /play answer: has a list to pick from', max=150)])
async def puzzle_say(m, q, g='', t='', x=''):
    return await _moved(m, g, t, _title(q, x))


# ─── /play answer: ────────────────────────────────────────────────────────────

PICKED = re.compile(r'#(\d+) (.+)')                              # one from the list: TMDB's number, and its title


async def title_autocomplete(interaction: discord.Interaction, current: str):
    """TMDB's films for what's being typed. Nothing picked, it's sent as they typed it."""
    if len(current.strip()) < 2:
        return []
    try:
        found = (await api.get('/api/internal/puzzle/titles', q=current[:80], who=str(interaction.user.id)))['titles']
    except Exception:                                            # the box works without them
        return []
    named = [(f['id'], f"{f['title']}{' (' + str(f['year']) + ')' if f['year'] else ''}") for f in found]
    return [app_commands.Choice(name=name[:100], value=f'#{i} {name}'[:100]) for i, name in named]


def answered(text):
    """(TMDB's number for it if they picked it from the list, the title)."""
    m = PICKED.fullmatch(text.strip())
    return (m[1], m[2]) if m else ('', text.strip())


@menu.screen('pz-said', parent='pz-all')
async def puzzle_said(m, a='', f=''):
    """A title typed after /play answer:, for the puzzle they're in the middle of. If there's more than one it could be for, or
    it's for a square of the grid, they say which."""
    at = (await api.get('/api/internal/puzzles', **m.who))['typing']
    if not at:
        raise menu.Sorry("You're not in the middle of a puzzle that takes a title. Start one under /play, Puzzles.")
    first = next((p for p in at if p['clock']), at[0] if len(at) == 1 else None)
    if first and not first['squares']:
        return await _moved(m, CODES.get(first['game'], ''), first['turn'], _title(a, first['x'], f))
    place = lambda p, x: menu.fit('pz-put', 'a', g=CODES.get(p['game'], ''), t=p['turn'], x=x, f=f, a=a)
    rows = [menu.button(f"{p['label']}{', today' if not p['game'] else ''}", place(p, p['x']), 'main') for p in at if not p['squares']]
    squares = [[menu.button(s['label'][:80], place(p, str(s['n']))) for s in p['squares']] for p in at if p['squares']]
    return menu.Card(puzzle_embeds.which_embed(a, squares and squares[0]), [rows[:5], *(squares[0][n:n + 3] for n in range(0, len(squares[0]), 3))][:4] if squares else [rows[:5]])


@menu.action('pz-put')
async def puzzle_put(m, g='', t='', x='', f='', a=''):
    return await _moved(m, g, t, _title(a, x, f))


# ─── How it went ──────────────────────────────────────────────────────────────

@menu.screen('pz-over', parent='pz-all', kind='games')
async def puzzle_over(m, r=''):
    """How one of yours went."""
    got = await api.get('/api/internal/puzzle', **m.who, play=r)
    p = got['puzzle']
    if not p:
        raise menu.Sorry("I can't find that puzzle. There are more under /play, Puzzles.")
    g = '' if p['day'] else CODES[p['kind']]
    left = _unsent(p)
    sends = [[_should_count(p['play'], left[0])]] if len(left) == 1 else [menu.pick('One of these should have counted', [
        (f"“{x['said']}”", str(x['n']), x['asked']) for x in left], menu.to('pz-ask', p=r, n=menu.PICK))] if left else []
    return menu.Card(puzzle_embeds.over_embed(p, got['sheet']), [*sends, [*([menu.button('Another one', menu.to('pz-go', g=g, c='new'), 'main')] if g else []), menu.button('More puzzles', menu.to('pz-all'))]], site=SITE)


@puzzle_over.public
async def puzzle_card(p, r=''):
    s = await api.get('/api/internal/puzzle/card', **PUBLIC, group_id=club(), play=r)
    return menu.Card(puzzle_embeds.puzzle_card(s), [[menu.button("Play today's puzzle", menu.to('pz')) if s['day'] else menu.button('Play one', menu.to('pz', g=CODES[s['kind']]))]])
