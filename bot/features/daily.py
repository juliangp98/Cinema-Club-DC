"""The day's puzzle in Discord: one a day (backend/daily.py), a different game from one day to the next. The backend runs it
and says what's to be seen; here each game is its buttons and lists, and daily_embeds.py its words. Under /play, with a button
in the question of the day's post (games.py).

In an address: `t` the turn it's on, `c` a move (MOVES, or a letter for what kind and then what), `o` the films picked so far
in Four reels, `x` what a typed title's for, `u` and `n` whose result and which day's.
"""
import daily_embeds
from .shared import PUBLIC, SITE_URL, ApiError, api, club, server_words
from . import menu

SITE = ("Today's puzzle on the site", f'{SITE_URL}/play/daily')
TILES = 'abcdefghijklmnop'                                       # Four reels' films, in an address: 'adg' is 1, 4 and 7
MOVES = {'start': {'start': True}, 'go': {'go': True}, 'skip': {'skip': True}, 'undo': {'back': True}, 'end': {'give_up': True}, 'before': {'choice': 'before'}, 'after': {'choice': 'after'}}


async def _puzzle(who):
    got = await api.get('/api/internal/daily', **who)
    if not got['puzzle']:
        raise menu.Sorry("There's no puzzle today. There'll be one tomorrow.")
    return got


@menu.screen('daily', parent='play')
async def daily(m, o=''):
    """Today's: where you are in it, or how it went. `o`: the films you've picked so far, in Four reels."""
    got = await _puzzle(m.who)
    p, now = got['puzzle'], got['puzzle']['play']
    if now and now['done']:
        return menu.to('daily-over', u=m.uid, n=p['day'])
    picked = [c for c in o[:4] if TILES.find(c) + 1 in {t['n'] for t in now['tiles']}] if now and p['kind'] == 'four_reels' else []
    rows, last = ROWS[p['kind']](now, lambda c, **said: menu.to('daily-go', t=now['turn'], c=c, **said), picked) if now else (
        [[menu.button('Play', menu.to('daily-go', c='start'), 'main')]], ())
    return menu.Card(daily_embeds.daily_embed(p, got['sheet'], len(picked)), rows, site=SITE, last=last)


# ─── Each game's buttons: (the rows, the ones beside Back and Home) ───────────

def _deep_cuts(now, at, picked):
    if now['question']:
        return [[menu.button('Name a film', menu.to('daily-say', t=now['turn']), 'main'), menu.button('Skip', at('skip'))]], ()
    return [[menu.button('Next question' if now['n'] else 'Show the first question', at('go'), 'main')]], ()


def _four_reels(now, at, picked):
    def tile(t):
        c = TILES[t['n'] - 1]
        on = c in picked
        return menu.button(f"{t['n']}. {t['title']}"[:80], menu.to('daily', o=''.join(x for x in picked if x != c) if on else ''.join([*picked, c])),
                           'yes' if on else None, disabled=len(picked) == 4 and not on)
    tiles = [tile(t) for t in now['tiles']]
    return [tiles[n:n + 4] for n in range(0, len(tiles), 4)], (
        menu.button('Submit', at('t' + ''.join(picked)), 'main', disabled=len(picked) < 4), menu.button('Clear', menu.to('daily'), disabled=not picked))


def _run(now, at, picked):
    year = now['current']['year']
    less, more = (now['words']['less_short'], now['words']['more_short']) if now.get('words') else (f'Before {year}', f'After {year}')
    return [[menu.button(less, at('before')), menu.button(more, at('after'))]], ()


def _grid(now, at, picked):
    def square(c):
        who, what = now['rows'][c['n'] // 3]['name'], now['cols'][c['n'] % 3]
        return menu.button(f"{c['n'] + 1}. {c['film']['title'] if c['film'] else f'{who}, {what}'}"[:80], menu.to('daily-say', t=now['turn'], x=str(c['n'])), 'yes' if c['film'] else None, disabled=bool(c['film']))
    squares = [square(c) for c in now['cells']]
    return [squares[n:n + 3] for n in range(0, 9, 3)], ()


def _connect(now, at, picked):
    people = now['of'] == 'people'
    at_ = now['chain'][-1] if now['chain'] else now['from']
    says = f"Who from {at_['title']}?" if people else f"Which of {at_['name']}'s films?"
    options = [(x['name'] if people else f"{x['title']} ({x['year']})", f"p{x['id']}") for x in now['choices']]
    return [options and menu.pick(says, options, at(menu.PICK)), [menu.button('Go back one', at('undo'), disabled=not now['chain']), menu.button('Give up', at('end'))]], ()


def _marquee(now, at, picked):
    used = {u['letter'] for u in now['used']}
    lists = [[c for c in half if c not in used] for half in ('ABCDEFGHIJKLM', 'NOPQRSTUVWXYZ')]
    return [*(menu.pick(says, [(c, f'l{c}') for c in half], at(menu.PICK)) for says, half in zip(('A letter, A to M', 'A letter, N to Z'), lists) if half),
            [menu.button('Solve it', menu.to('daily-say', t=now['turn'], x='s'), 'main')]], ()


def _timeline(now, at, picked):
    years = [f['year'] for f in now['strip']]
    gaps = [(f'Before {years[0]}', 'g0'), *((f'Between {a} and {b}', f'g{n}') for n, (a, b) in enumerate(zip(years, years[1:]), 1)), (f'After {years[-1]}', f'g{len(years)}')]
    return [menu.pick(f"Where does {now['next']['title']} go?", gaps, at(menu.PICK))], ()


ROWS = {'deep_cuts': _deep_cuts, 'four_reels': _four_reels, 'run': _run, 'grid': _grid, 'connect': _connect, 'marquee': _marquee, 'timeline': _timeline}


# ─── Moves ────────────────────────────────────────────────────────────────────

@menu.action('daily-go')
async def daily_go(m, t='', c=''):
    """One move: one of MOVES, a gap (g3), somebody or a film (p500), a letter (lE), or four films by their letters (tadgk)."""
    said = MOVES.get(c)
    if said is None and c[:1] in ('g', 'p') and c[1:].isdigit():
        said = {'gap' if c[0] == 'g' else 'pick': int(c[1:])}
    elif said is None and c[:1] == 'l':
        said = {'letter': c[1:]}
    elif said is None:                                           # the backend goes by which films they are, not where they stand
        tiles = {x['n']: x['id'] for x in ((await _puzzle(m.who))['puzzle']['play'] or {}).get('tiles', ())}
        said = {'pick': [tiles.get(TILES.find(x) + 1) for x in c[1:]]}
    return await _moved(m, t, said)


async def _moved(m, t, said):
    try:
        p = (await api.post('/api/internal/daily', {**m.who, **({'turn': t} if t else {}), **said}))['puzzle']
        if p['play']['done']:
            return menu.to('daily-over', u=m.uid, n=p['day'])
    except ApiError as e:
        if e.status not in (400, 409):
            raise
        if e.status == 400:                                      # (a double press or an old message: just where it is now)
            m.say(server_words(e) or "That can't be played now.")
    return menu.to('daily')


@menu.form('daily-say', 'Name a film', [menu.Field('q', 'Its title', "Spelling doesn't have to be perfect", max=150)])
async def daily_say(m, q, t='', x=''):
    """A title, typed. `x`: the grid's square it's for, or 's' to solve the marquee."""
    return await _moved(m, t, {'solve': q} if x == 's' else {'say': q, **({'cell': int(x)} if x else {})})


# ─── How it went ──────────────────────────────────────────────────────────────

@menu.screen('daily-over', parent='play', kind='games')
async def daily_over(m, u='', n=''):
    """How today's went. (`u`, `n`: whose and which day's, for the card that goes in the channel.)"""
    got = await _puzzle(m.who)
    p = got['puzzle']
    if not (p['play'] and p['play']['done']):
        return menu.to('daily')
    if u != m.uid or n != p['day']:
        return menu.to('daily-over', u=m.uid, n=p['day'])
    return menu.Card(daily_embeds.daily_over_embed(p, got['sheet']), site=SITE)


@daily_over.public
async def daily_card(p, u='', n=''):
    s = await api.get('/api/internal/daily/card', **PUBLIC, group_id=club(), member=u, day=n)
    return menu.Card(daily_embeds.daily_card(s), [[menu.button("Play today's puzzle", menu.to('daily'))]])
