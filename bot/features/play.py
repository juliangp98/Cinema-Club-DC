"""/play: what's waiting on you, trivia, the quiz games and the bingo card. Screens on the
menus' frame (menu.py). Challenges, tournaments and polls are under it too: challenges.py,
tournaments.py and polls.py have their screens.

In an address: `g` which game, `d` how it's played (line, 1980), `r` a round, `t` the turn it's on,
`c` the answer (or a level; all of them, 2013, to put in order), `o` the ones put in order so far, `q` a trivia
question, `u` whose card, `n` which day's puzzle.

A question of any kind is drawn by embeds.quiz_round_embed (its words, its picture) over the
answers it can take (answers()), so a new kind of question needs nothing here.
"""
import re

import discord
from discord import app_commands

import embeds
import play_embeds
from wording import both
from .shared import HOW_ON, PUBLIC, SITE_URL, ApiError, api, channel_for, club, no_account, server_words, tell
from . import challenges, films, games, menu, threads      # used at call time, so the order they load in doesn't matter

LEVELS = ('easy', 'medium', 'hard')
BINGO_OFF = f"Bingo is off in this club. {HOW_ON.format('it')}"
SITE = ('Play on the site', f'{SITE_URL}/play')


# ─── The start ────────────────────────────────────────────────────────────────

@menu.screen('play')
async def hub(m):
    """What's waiting on you, a button each, and then every part of it."""
    p = await api.get('/api/internal/play', **m.who)
    t, ch = p.get('trivia') or {}, p.get('challenges')
    d = p.get('puzzle')
    to_play = d and not d['done'] and p['takes_part']
    waiting = [menu.button("Today's puzzle", menu.to('daily'), 'main')] if to_play else []
    waiting += [menu.button("Today's question" if t.get('to_answer') else 'Your question', menu.to('trivia'), 'main')
               ] if t.get('to_answer') or t.get('waiting') else []
    if ch:
        waiting += [menu.button(f"{c['by']}'s challenge"[:80], menu.to('challenge', c=c['id']), 'main') for c in ch['invites'][:3]]
        waiting += [menu.button(f"{x['by']}'s tournament"[:80], menu.to('cup', c=x['id']), 'main') for x in ch['tournaments'][:2]]
        waiting += [menu.button(f"Your turn: {c['game']}"[:80], menu.to('challenge', c=c['id']), 'main') for c in ch['your_turn'][:3]]
    waiting += [menu.button(f"Vote: {x['title']}"[:80], menu.to('ballot', p=x['id']), 'main') for x in p['polls'] if not x['you_voted'] and p['takes_part']]
    none_on = not (d or t or p.get('bingo') or p['games'] or ch is not None)
    return menu.Card(play_embeds.hub_embed(p, challenges.NO_GAMES if none_on else None), films.rows_of(
        waiting[:5],
        [t and menu.button('Trivia', menu.to('trivia')), p.get('bingo') and menu.button('Bingo card', menu.to('bingo')),
         p['games'] and menu.button('Quiz games', menu.to('games')), d and not to_play and menu.button("Today's puzzle", menu.to('daily'))],
        ch is not None and [ch['on'] and menu.button('Challenge someone', menu.to('new')), menu.button('Challenges', menu.to('challenges')),
                            menu.button('Tournaments', menu.to('cups')), ch['on'] and menu.button('Who to challenge', menu.to('scout'))],
        [menu.button('Polls', menu.to('polls')), menu.button('My kernels', menu.to('my-kernels'))]), site=SITE)


async def games_on(against=False):
    """What `game:` lists: [(value, label)]. With somebody to play `against`, what you can challenge them to."""
    return [(g['value'], g['label']) for g in (await api.get('/api/internal/play/games', group_id=club()))['versus' if against else 'solo']]


async def game_autocomplete(interaction: discord.Interaction, current: str):
    try:
        on = await games_on(bool(getattr(getattr(interaction, 'namespace', None), 'against', None)))
    except Exception:
        return []
    return [app_commands.Choice(name=label, value=value) for value, label in on if current.lower().strip() in label.lower()][:25]


async def _which(typed, on):
    """The game picked from the list, or typed by its name (or part of it)."""
    said = typed.strip().lower()
    return next((v for v, label in on if said in (v, label.lower())), None) or next((v for v, label in on if said and said in label.lower()), None)


def _first(kind):
    """A game's first screen: one with more than one way to play asks which, any other starts."""
    return 'quiz' if kind in ('higher_lower', 'who_said', 'still') else 'quiz-go'


def way_in(kind):
    return menu.to(_first(kind), g=kind)


@menu.command('play', "What's waiting on you, trivia, quiz games, challenges, tournaments and polls")
@app_commands.describe(game='Go right to one', against='Challenge this person to it. You see what it costs before it goes')
@app_commands.autocomplete(game=game_autocomplete)
async def play(interaction: discord.Interaction, game: str = None, against: discord.Member = None, show: menu.SHOW = None):
    if against:
        await _challenge(interaction, game, against, show)
        return
    if not game:
        await menu.open(interaction, 'play', show)
        return
    try:
        on = await games_on()
    except Exception:                                            # the menu says what's wrong
        on = []
    kind = await _which(game, on)
    if kind is None:
        await tell(interaction, "That game isn't on in this club. " + (f"There's {both([label for _, label in on])}." if on
                                                                        else HOW_ON.format('some')))
    elif kind in ('daily', 'trivia', 'bingo'):
        await menu.open(interaction, kind, show)
    else:
        await menu.open(interaction, _first(kind), show, g=kind)


async def _challenge(interaction, game, against, show):
    """Challenge someone, with them and the game filled in. Nothing's sent until they press Send it."""
    if against.id == interaction.user.id or getattr(against, 'bot', False):
        await tell(interaction, "You can't challenge yourself." if against.id == interaction.user.id else "Bots don't play.")
        return
    kind = None
    if game:
        try:
            on = await games_on(True)
        except Exception:                                        # the menu says what's wrong
            on = []
        kind = await _which(game, on)
        if on and kind is None:
            await tell(interaction, f"You can't challenge somebody to that. There's {both([label for _, label in on])}.")
            return
    await menu.open(interaction, 'new', show, g=challenges.GAME_CODES.get(kind, kind), w=challenges.pack([str(against.id)]))


# ─── Trivia ───────────────────────────────────────────────────────────────────

def placed(q, o):
    """The answers put in order so far, from an address. (None, if that's not this question's.)"""
    if q.get('shape') != 'order' or not o.isdigit():
        return []
    order, n = [int(i) for i in o], len(q['options'])
    return order if len(set(order)) == len(order) and all(i < n for i in order) else []


def choices(q, at, more=None, order=()):
    """A button for each answer to a question. `at(answer)`: where one goes. To put in order, they're pressed in turn:
    `more(placed)` is the question again with those placed, Undo takes one back, and Submit answers it once they all are, as
    on the site. It's all in the addresses, so a restart loses nothing."""
    if q.get('shape') != 'order':
        return [[menu.button(says, at(str(i))) for i, says in enumerate(embeds.letters(q))]]
    so_far = ''.join(map(str, order))
    return [[menu.button(says, more(f'{so_far}{i}'), disabled=i in order, members=True) for i, says in enumerate(embeds.letters(q))],
            [menu.button('Undo', more(so_far[:-1]), disabled=not order, members=True),
             menu.button('Submit', at(so_far), 'main', disabled=len(order) < len(q['options']))]]


def said(c):
    """An answer from an address, as the backend takes it: a choice's index, all of them in order, or a word."""
    return c if not c.isdigit() else int(c) if len(c) == 1 else [int(i) for i in c]


def _question(q, title, yesterday=None, o=''):
    """A question to answer, a button for each answer."""
    order = placed(q, o)
    return menu.Card(embeds.trivia_embed(q, yesterday, title=title, placed=order), choices(
        q, lambda c: menu.to('trivia-say', q=q['id'], c=c), lambda o: menu.to('asked', q=q['id'], o=o), order),
        site=('Trivia on the site', f'{SITE_URL}/play/trivia'))


def _more():
    return [menu.button('Any level', menu.to('trivia-more'), 'main'),
            *(menu.button(level.title(), menu.to('trivia-more', c=level)) for level in LEVELS)]


@menu.screen('trivia', parent='play')
async def trivia(m):
    """Today's question, then the one you asked for, then more whenever you like."""
    t = await api.get('/api/internal/trivia/today', **m.who)
    if not t.get('enabled'):
        raise menu.Sorry(games.TRIVIA_OFF_MSG)
    if t['question'] and not t['question'].get('mine'):
        return _question(t['question'], 'Question of the day', t.get('yesterday'))
    if t.get('waiting'):
        return _question(t['waiting'], 'Trivia')
    daily = t['question']
    return menu.Card(play_embeds.trivia_more_embed(t), films.rows_of(
        _more() if t['anytime'] else [], [daily and menu.button("Today's question", menu.to('asked', q=daily['id']))]),
        site=('Trivia on the site', f'{SITE_URL}/play/trivia'))


@menu.screen('asked', parent='trivia')
async def asked(m, q='', o=''):
    """One question: how it went, or the question itself while it can still be answered."""
    try:
        got = await api.get(f'/api/internal/trivia/{int(q)}', **m.who)
    except ApiError as e:
        if e.status == 404 and not no_account(e):
            return menu.to('trivia')
        raise
    if got.get('mine'):
        return menu.Card(play_embeds.trivia_result_embed(got), [_more()] if got['anytime_on'] else [])
    if got['open']:
        return _question(got, 'Trivia' if got['anytime'] else 'Question of the day', o=o)
    if o:                                                        # pressed under an old one in the channel
        m.say("That was an earlier day's question. Here's today's.")
    return menu.to('trivia')


@menu.action('trivia-say', members=True)
async def trivia_say(m, q='', c=''):
    """One try. A second press shows how the first one went."""
    try:
        await api.post('/api/internal/trivia/answer', {**m.who, 'question_id': int(q), 'choice': said(c)})
    except ApiError as e:
        if e.status != 400:
            raise
        m.say(server_words(e) or "That one can't be answered now.")
    return menu.to('asked', q=q)


@menu.action('trivia-more', members=True)
async def trivia_more(m, c=''):
    """Another, at a level or any (the one they already asked for, if it's still to answer)."""
    q = await api.post('/api/internal/trivia/another', {**m.who, **({'difficulty': c} if c else {})})
    return menu.to('asked', q=q['id'])


# ─── The day's puzzle ─────────────────────────────────────────────────────────
# One a day (backend/daily.py), a different game from one day to the next. Everything it needs is on the backend: here each
# game is its buttons, and play_embeds.daily_embed its words.

TILES = 'abcdefghijklmnop'                                       # Four reels' films, in an address: 'adg' is 1, 4 and 7
PUZZLE_SITE = ("Today's puzzle on the site", f'{SITE_URL}/play/daily')


async def _puzzle(who):
    got = await api.get('/api/internal/daily', **who)
    if not got['puzzle']:
        raise menu.Sorry("There's no puzzle today. There'll be one tomorrow.")
    return got


@menu.screen('daily', parent='play')
async def daily(m, o=''):
    """Today's: where you are in it, or how it went. `o`: the films you've picked so far."""
    got = await _puzzle(m.who)
    p, now = got['puzzle'], got['puzzle']['play']
    if now and now['done']:
        return menu.to('daily-over', u=m.uid, n=p['day'])
    picked = [c for c in o if now and p['kind'] == 'four_reels' and TILES.index(c) + 1 in {t['n'] for t in now['tiles']}] if set(o) <= set(TILES) else []
    rows, last = _moves(p, now, picked)
    return menu.Card(play_embeds.daily_embed(p, got['sheet'], len(picked)), rows, site=PUZZLE_SITE, last=last)


def _moves(p, now, picked):
    """(the rows of buttons, the ones beside Back and Home) for where they are in it."""
    if not now:
        return [[menu.button('Play', menu.to('daily-go', c='start'), 'main')]], ()
    at = lambda **said: menu.to('daily-go', t=now['turn'], **said)
    if p['kind'] == 'deep_cuts':
        if now['question']:
            return [[menu.button('Name a film', menu.to('daily-say', t=now['turn']), 'main'), menu.button('Skip', at(c='skip'))]], ()
        return [[menu.button('Next question' if now['n'] else 'Show the first question', at(c='go'), 'main')]], ()
    if p['kind'] == 'four_reels':
        def tile(t):
            c = TILES[t['n'] - 1]
            on = c in picked
            return menu.button(f"{t['n']}. {t['title']}"[:80], menu.to('daily', o=''.join(x for x in picked if x != c) if on else ''.join([*picked, c])),
                               'yes' if on else None, disabled=len(picked) == 4 and not on)
        tiles = [tile(t) for t in now['tiles']]
        return [tiles[n:n + 4] for n in range(0, len(tiles), 4)], (
            menu.button('Submit', at(c=''.join(picked)), 'main', disabled=len(picked) < 4), menu.button('Clear', menu.to('daily'), disabled=not picked))
    return answers({**now, 'kind': 'higher_lower'}, lambda c: at(c=c)), ()


@menu.action('daily-go')
async def daily_go(m, t='', c=''):
    """One move: start, the next question, skip it, four films, or before and after."""
    said = {'start': {'start': True}, 'go': {'go': True}, 'skip': {'skip': True}}.get(c)
    if said is None and c in ('before', 'after'):
        said = {'choice': c}
    if said is None:                                             # four films, by their letters: the backend goes by which films they are
        tiles = {x['n']: x['id'] for x in ((await _puzzle(m.who))['puzzle']['play'] or {}).get('tiles', ())}
        said = {'pick': [tiles.get(TILES.find(x) + 1) for x in c]}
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
async def daily_say(m, q, t=''):
    return await _moved(m, t, {'say': q})


@menu.screen('daily-over', parent='play', kind='games')
async def daily_over(m, u='', n=''):
    """How today's went. (`u`, `n`: whose and which day's, for the card that goes in the channel.)"""
    got = await _puzzle(m.who)
    p = got['puzzle']
    if not (p['play'] and p['play']['done']) or u != m.uid or n != p['day']:
        return menu.to('daily') if not (p['play'] and p['play']['done']) else menu.to('daily-over', u=m.uid, n=p['day'])
    return menu.Card(play_embeds.daily_over_embed(p, got['sheet']), site=PUZZLE_SITE)


@daily_over.public
async def daily_card(p, u='', n=''):
    s = await api.get('/api/internal/daily/card', **PUBLIC, group_id=club(), member=u, day=n)
    return menu.Card(play_embeds.daily_card(s), [[menu.button("Play today's puzzle", menu.to('daily'))]])


# ─── Quiz games ───────────────────────────────────────────────────────────────
# The backend runs them (quizzes.py), each its own switch in Club settings.

@menu.screen('games', parent='play')
async def quiz_games(m):
    on = (await api.get('/api/internal/quizzes', **m.who))['games']
    buttons = [menu.button(g['label'], way_in(g['kind']), 'main' if g['round'] else None) for g in on if not g['nothing']]
    may = any(g.get('suggest') for g in on)                       # an emoji puzzle of your own
    return menu.Card(play_embeds.games_embed(on), [*(buttons[n:n + 5] for n in range(0, len(buttons[:15]), 5)),
                                                   may and [menu.button('Suggest a puzzle', menu.to('suggest'))]],
                     site=('Games on the site', f'{SITE_URL}/play/games'))


def answers(r, at, more=None, order=()):
    """The buttons a question takes, a round's or a challenge's. `at(answer)`: where one goes, which carries the turn
    it's for, so a double press can't answer the next one. `more`, `order`: choices()."""
    if r['kind'] == 'trivia':
        return choices(r, at, more, order)
    say = lambda label, c, style=None: menu.button(label, at(c), style)
    if r.get('options'):
        rows = [say(embeds.LETTERS[i], str(i)) for i in range(len(r['options']))]
        more = r.get('by_step') and r['step'] < r['steps']
        return [rows, *([[say(r.get('more') or ('Zoom out' if r.get('image') else 'Another line'), 'more')]] if more else [])]
    year = r['current']['year']
    less, more = (r['words']['less_short'], r['words']['more_short']) if r.get('words') else (f'Before {year}', f'After {year}')
    return [[say(less, 'before'), say(more, 'after')]]


@menu.screen('quiz', parent='games')
async def quiz(m, g='', d=''):
    """A game: the round you're in the middle of, or how it's played."""
    game = next((x for x in (await api.get('/api/internal/quizzes', **m.who))['games'] if x['kind'] == g), None)
    if game is None:
        raise menu.Sorry("That game isn't on in this club.")
    if game['round']:
        r = game['round']
        return menu.Card(embeds.quiz_round_embed(r), answers(r, lambda c: menu.to('quiz-say', r=r['id'], t=r.get('turn'), c=c)))
    ways = [] if game['nothing'] else await games.fetch_years() if g == 'higher_lower' else game['modes']
    play_it = lambda label, way, style='main': menu.button(label, menu.to('quiz-go', g=g, d=way), style)
    few = len(ways) <= 4                                         # a button each, or a list and Play
    return menu.Card(play_embeds.game_embed(game), films.rows_of(
        not few and menu.pick('How to play', [(x['label'], x['value']) for x in ways[:25]], m.same(d=menu.PICK), chosen=d, members=True),
        [] if game['nothing'] else [play_it(x['label'], x['value'], None if x['value'] else 'main') for x in ways] if ways and few else [play_it('Play', d)]),
        site=('Games on the site', f'{SITE_URL}/play/games'))


@menu.screen('quiz-go', parent='games', members=True)
async def quiz_go(m, g='', d=''):
    """Starts a round, or goes on with the one that's open, and shows it."""
    r = await api.post('/api/internal/quizzes', {**m.who, 'action': 'start', 'kind': g, 'mode': d})
    if d and r['mode'] != d:
        m.say("That isn't the one you picked: you were in the middle of this, or there isn't enough to play that with yet.")
    return menu.to('quiz', g=r['kind'])


@menu.screen('suggest', parent='games', members=True)
async def suggest(m, f='', e=''):
    """The emoji puzzles you've suggested, and one more. `f`, `e`: what you typed, when it couldn't go in as it was."""
    mine = await api.get('/api/internal/quizzes/suggested', **m.who)
    return menu.Card(play_embeds.suggested_embed(mine), [[menu.button('Write it again' if f or e else 'Write one', menu.fit('suggest-one', 'f', f=f, e=e), 'main')]],
                     site=('Quiz games on the site', f'{SITE_URL}/play/games'))


@menu.form('suggest-one', 'Suggest a puzzle', [
    menu.Field('f', 'Film', 'Like Solaris (1972)', max=200),
    menu.Field('e', 'Its story in emojis', '3 to 10 of them. No words or numbers, and one flag at a time', max=60)])
async def suggest_one(m, f, e):
    e = re.sub(r'[\s%&=?|~]', '', e)                             # none is an emoji, and each is longer in an address
    try:
        await api.post('/api/internal/quizzes/suggested', {**m.who, 'title': f, 'emojis': e})
    except ApiError as err:
        if err.status != 400:
            raise
        m.say(server_words(err) or "That one can't go in.")
        return menu.fit('suggest', 'f', f=f, e=e)
    m.say('Sent. An organizer or admin will have a look.')
    return menu.to('suggest')


@menu.action('quiz-say', members=True)
async def quiz_say(m, r='', t='', c=''):
    try:
        got = await api.post('/api/internal/quizzes', {**m.who, 'action': 'answer', 'round_id': int(r), 'choice': said(c),
                                                       **({'turn': t} if t else {})})
    except ApiError as e:
        if e.status not in (400, 409):
            raise
        return menu.to('over', r=r)                              # a double press, or an old message: where that round is now
    return menu.to('over', r=r) if got['done'] else menu.to('quiz', g=got['kind'])


@menu.screen('over', parent='games', kind='games')
async def over(m, r=''):
    """How a round went. (Still going: the question it's on.)"""
    try:
        got = await api.get(f'/api/internal/quizzes/{int(r)}', **m.who)
    except ApiError as e:
        if e.status == 404 and not no_account(e):
            raise menu.Sorry("I can't find that round. Start another from Quiz games.")
        raise
    if not got['done']:
        return menu.to('quiz', g=got['kind'])
    again = menu.to('quiz-go', g=got['kind'], d=got['mode'])
    rows = [[menu.button('Play again', again, 'main'), menu.button('Another game', menu.to('games'))]]
    if said := got.get('not_this'):                              # an organizer or admin, after a still
        rows.append([menu.button('Let it back in' if said['out'] else 'Not this one', menu.to('quiz-not', r=r, out='' if said['out'] else '1'))])
    return menu.Card(play_embeds.over_embed(got), rows)


@menu.action('quiz-not')
async def quiz_not(m, r='', out=''):
    """Never ask about that still again: the title's in it, say."""
    await api.post('/api/internal/quizzes', {**m.who, 'action': 'not-this', 'round_id': int(r), 'out': bool(out)})
    return menu.to('over', r=r)


@over.public
async def over_card(p, r=''):
    s = await api.get(f'/api/internal/quizzes/{int(r)}/card', **PUBLIC, group_id=club())
    return menu.Card(play_embeds.score_card(s), [[menu.button('Play it', way_in(s['kind']))]])


# ─── Bingo ────────────────────────────────────────────────────────────────────

@menu.screen('bingo', parent='play', kind='games')
async def bingo(m, u='', n=''):
    """Your card for the month (`n`: one that's over, from a DM about it)."""
    if u != m.uid:                                               # a card in the channel is somebody's: its address says whose
        return menu.to('bingo', u=m.uid)
    b = await _my_bingo(m.who, n)
    if not b.get('enabled'):
        raise menu.Sorry(BINGO_OFF)
    return menu.Card(play_embeds.bingo_embed(b), [_to_channel(b)] if m.dm else [], site=BINGO_SITE, own=b.get('share'))


BINGO_SITE = ('Bingo on the site', f'{SITE_URL}/play/bingo')


@bingo.public
async def bingo_card(p, u='', n=''):
    return menu.Card(play_embeds.bingo_card(await api.get('/api/internal/bingo/card', **PUBLIC, group_id=club(), member=u, **({'month': n} if n else {}))),
                     [[menu.button('My card', menu.to('bingo'))]])


async def _my_bingo(who, month='', which=''):
    return await api.get('/api/internal/bingo', **who, **({'month': month} if month else {}), **({'which': which} if which else {}))


def _to_channel(b):
    """In a DM, where nothing's posted from: a button that puts their card in the club's channel, or the way to it."""
    up, channel = b['posted'], channel_for(club())
    if up:
        return [menu.link('See it', up['url'])] if up['url'] else []
    if not (b['can_post'] and b['filled'] and channel):
        return []
    post = menu.button(f"Post it in #{getattr(channel, 'name', 'the channel')}"[:80], menu.to('bingo-post', n=b['month']), 'main')
    said_never = b['win'] and b['club_posts'] and not b['by_itself'] and b.get('share') != 'never'      # (not with their name kept out: it'd change nothing)
    return [post, menu.button('Always post my wins', menu.to('bingo-post', n=b['month'], a='1'))] if said_never else [post]


@menu.action('bingo-post')
async def bingo_post(m, n='', a=''):
    got = await api.post('/api/internal/bingo/post', {**m.who, 'month': n or None, 'always': a == '1'})
    m.say(await threads.do_now(m.interaction, got['posts']) or ("It's in the channel." if got['new'] else "It's in the channel already.")
          + (' From now on your wins go up by themselves.' if a == '1' else ''))
    return menu.to('bingo', u=m.uid, n=n)


# ─── What an alert is, by DM (alerts.notify_loop) ─────────────────────────────

async def dm_bingo_win(user, uid, group_id, month, which=''):
    """They got bingo, or filled the card: the card, and a button to put it in the channel."""
    b = await _my_bingo({'discord_user_id': uid, 'group_id': group_id}, month, which)
    if b.get('enabled') and b['win']:
        await menu.dm(user, group_id, play_embeds.bingo_won_embed(b), lambda: [
            [*_to_channel(b), menu.button('My card', menu.to('bingo', u=uid, n=month)), menu.link(*BINGO_SITE)]])


async def dm_bingo_card(user, uid, group_id, month):
    """A new month's card: theirs."""
    b = await _my_bingo({'discord_user_id': uid, 'group_id': group_id}, month)
    if b.get('enabled'):
        await menu.dm(user, group_id, play_embeds.bingo_embed(b), lambda: [[menu.button('My card', menu.to('bingo', u=uid, n=month)), menu.link(*BINGO_SITE)]])


async def dm_question(user, uid, group_id, question_id):
    """The question of the day, to answer right there. (Answered already: there's nothing to say.)"""
    q = await api.get(f'/api/internal/trivia/{question_id}', discord_user_id=uid, group_id=group_id)
    if q['open']:
        card = lambda: _question(q, 'Question of the day')
        await menu.dm(user, group_id, card().embed, lambda: [*card().rows, [menu.link(*card().site)]])


async def dm_answer(user, uid, group_id, question_id):
    """Yesterday's question: its answer, whether they had it, and how the club did."""
    q = await api.get(f'/api/internal/trivia/{question_id}', discord_user_id=uid, group_id=group_id)
    await menu.dm(user, group_id, play_embeds.trivia_yesterday_embed(q), lambda: [[menu.button("Today's question", menu.to('trivia'), 'main')]])
