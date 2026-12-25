"""Tournaments, under /play: Start a tournament (one screen, and More options), the lists, one
tournament, and backing somebody to win it all. Each match is a challenge, played with its own
screens (challenges.py). The rules live in the backend (tournaments.py), the same as the site's.

In an address: `c` which tournament, `a` what to do, `u` a player, `w` whose list. Start a
tournament holds everything you've chosen: `f` the format (`r` round robin), `g` the game, `w` who
(hold()), `k` the entry, `c` when entries close, `l` how long a match stays open, `p` prizes for the
top three, `e` open seats, `q` how many questions, `n` how many games, `r` scores live, `v` only the
players see it, `t` telling the channel, `i` this one's own key (challenges.py).
"""
import collections

import discord

import embeds
import play_embeds
from api import ApiError
from wording import plain
from . import challenges, films, menu      # challenges is used at call time, so the order they load in doesn't matter
from .shared import PUBLIC, SITE_URL, api, club, no_account, register, server_words, use_club

FORMATS = {'': 'double', 'r': 'round_robin'}
MATCH_TIMES = {'h': 'hour', 't': 'tonight', '': 'day'}
SETUP = '/api/internal/tournaments/setup'
LOST = "I've restarted since you picked who's in it, so pick them again."

# Everybody picked for a tournament doesn't fit in a button's address, so past ROOM they're kept here under
# a short name, until the bot restarts. (Then it says so, and everything else that was chosen is still there.)
ROOM = 11                        # one person: with every option changed, that's what's left (test_bot_tournaments.py)
_held = collections.OrderedDict()


def hold(people):
    said = challenges.pack(people)
    if len(said) <= ROOM:
        return said
    name = '!' + challenges.a_key()
    _held[name] = list(people)
    while len(_held) > 500:
        _held.popitem(last=False)
    return name


def held(said):
    """Who that was; None when it's from before a restart."""
    return _held.get(said) if said.startswith('!') else challenges.unpack(said)


# ─── Setting one up ───────────────────────────────────────────────────────────

def _chosen(s, a):
    b = challenges.chosen(s, {**a, 'w': ''}, usual='random')     # (who's in it: held())
    fmt = FORMATS.get(a.get('f', ''), 'double')
    return {**b, 'format': next(f for f in s['formats'] if f['value'] == fmt), 'match_time': MATCH_TIMES.get(a.get('l', ''), 'day'),
            'payout': 'top3' if a.get('p') else 'all'}


async def _building(m, a):
    """(what the screen's address asks for, what the backend says about it, who's in it, its card, whether it can be made)."""
    who = held(a.get('w', ''))
    s = await challenges.setup(m, SETUP, who or [], a['i'])
    if not s['enabled']:
        raise menu.Sorry(challenges.OFF)
    if not s['games']:
        raise menu.Sorry(challenges.NO_GAMES)
    b = _chosen(s, a)
    fmt, count = b['format'], 1 + len(who or []) + b['seats']
    wrong = (LOST if who is None else
             f"{fmt['label']} takes {fmt['max']} players at most, and that's {count}." if count > fmt['max'] else
             f"The most here is {s['max_stake']} 🍿 each." if b['stake'] > s['max_stake'] else
             f"You have {s['available']} 🍿 to put in right now." if b['stake'] > s['available'] else
             f"It needs {fmt['min']} players, you included: pick more, or leave open seats under More options." if count < fmt['min'] else None)
    names = [s['names'].get(p) or f'<@{p}>' for p in who or []]
    return b, s, who or [], play_embeds.new_cup_embed(b, s, names, wrong), not wrong


@menu.screen('cup-new', parent='play', members=True)
async def cup_new(m, f='', g='', w='', k='', c='', l='', p='', e='', q='', n='', r='', v='', t='', i=''):      # noqa: E741 (its letter in the address)
    """Start a tournament: the format, the game, who and the entry, with what it costs before it's made."""
    if not i:
        return m.same(i=challenges.a_key())
    a = menu.read(m.at)[1]
    b, s, who, card, ready = await _building(m, a)
    if s['used']:                                                # made already, and they came back: this is another one
        return m.same(i=challenges.a_key())
    if g and g not in (challenges.GAME_CODES.get(b['kind']), b['kind']):
        m.say(f"That game isn't on in this club, so this is {b['label']}.")
    top = b['format']['max'] - 1
    entry = lambda x: play_embeds.each(x, 'to enter')
    return menu.Card(card, films.rows_of(
        [menu.pick('Which format', [(x['label'], 'r' if x['value'] == 'round_robin' else '', f"{x['min']} to {x['max']} players") for x in s['formats']],
                   m.same(f=menu.PICK), chosen=f)],
        [menu.pick('Which game', [(x['label'], challenges.GAME_CODES.get(x['value'], x['value'])) for x in s['games']], m.same(g=menu.PICK),
                   chosen=challenges.GAME_CODES.get(b['kind'], b['kind']))],
        [challenges.who_list(m, s, who, menu.to('cup-who'), max(top, len(who)), top)],
        [menu.pick('Entry', [*challenges.amounts(s['max_stake'], b['stake'], entry), ('Other amount', '@' + menu.to('cup-amount'))],
                   m.same(k=menu.PICK), chosen=k)]),
        last=[menu.button('Set it up', menu.to('cup-make', i=i), 'main', disabled=not ready), menu.button('More options', menu.to('cup-more', **a)),
              challenges.switch(m, challenges.telling(m, 'challenges', s, t) if not v else None)])


@menu.screen('cup-more', parent='cup-new')
async def cup_more(m, f='', g='', w='', k='', c='', l='', p='', e='', q='', n='', r='', v='', t='', i=''):     # noqa: E741
    """The rest of it, in two forms: there are more than one can hold."""
    if not i:
        return menu.to('cup-new')
    _, _, _, card, _ = await _building(m, menu.read(m.at)[1])
    return menu.Card(card, [[menu.button('Times and prizes', menu.to('cup-times')), menu.button('The games', menu.to('cup-games'))]])


def _with(m, **changes):
    """Start a tournament as it was, with this changed."""
    return menu.to('cup-new', **{**challenges.asked(m, 'cup-new', 'cup-more'), **changes})


@menu.action('cup-who')
async def cup_who(m):
    """Who's invited (nobody picked: nobody)."""
    return _with(m, w=hold(challenges.who_picked(m)))


async def _amount_field(m):
    s = await challenges.setup(m, SETUP, [], '')
    return [menu.Field('k', 'Kernels to enter', f"0 to {s['max_stake']}. You have {s['available']} to put in.", value=challenges.asked(m, 'cup-new').get('k'), max=4)]


@menu.form('cup-amount', 'Other amount', _amount_field)
async def cup_amount(m, k):
    if not k.isdigit():
        m.say('A whole number of kernels, like 4.')
        return _with(m)
    return _with(m, k=str(int(k)) if int(k) else '')


async def _times_fields(m):
    b = challenges.asked(m, 'cup-more')
    return [menu.Field('c', 'Entries close', None, b.get('c'), options=[('In an hour', 'h'), ('Tonight', ''), ('In 3 days', 'd')]),
            menu.Field('l', 'Each match stays open', None, b.get('l'), options=[('An hour', 'h'), ('Till tonight', 't'), ('A day', '')]),
            menu.Field('p', 'Prizes', None, b.get('p'), options=[('Winner takes all', ''), ('60 / 30 / 10 to the top three', '1')]),
            menu.Field('e', 'Open seats', 'Anyone in the club can take one', b.get('e'), options=[('None', ''), *challenges.counts(1, 8, 0)])]


@menu.form('cup-times', 'Times and prizes', _times_fields)
async def cup_times(m, c, l, p, e):                               # noqa: E741
    return _with(m, c=c, l=l, p=p, e=e)


async def _games_fields(m):
    b = challenges.asked(m, 'cup-more')
    return [menu.Field('q', 'Questions', 'In each game. Higher or lower is one run.', b.get('q'), options=challenges.counts(1, 10, 5)),
            menu.Field('n', 'Games in a gauntlet', None, b.get('n'), options=challenges.counts(2, 6, 3)),
            menu.Field('r', 'Scores', None, b.get('r'), options=[('Sealed until both have played', ''), ('Live, as each player finishes', '1')]),
            menu.Field('v', 'Who can see it', "Only the players: it's never in the channel", b.get('v'), options=challenges.SEEN)]


@menu.form('cup-games', 'The games', _games_fields)
async def cup_games(m, q, n, r, v):
    return _with(m, q=q, n=n, r=r, v=v)


@menu.action('cup-make')
async def cup_make(m, i=''):
    """Make what's on the screen. Pressed twice, the second press gets the tournament the first one made."""
    a = challenges.asked(m, 'cup-new')
    who = held(a.get('w', ''))
    s = await challenges.setup(m, SETUP, [], i)
    if who is None and not s['used']:
        raise menu.Sorry(LOST)
    b = _chosen(s, a)
    tell_ = b['visibility'] == 'club' and challenges.telling(m, 'challenges', s, a.get('t', ''))
    t = await api.post('/api/internal/tournaments', {
        **m.who, 'action': 'create', 'key': i, 'format': b['format']['value'], 'kind': b['kind'], 'players': [] if s['used'] else await challenges.invited(m, who),
        'stake': b['stake'], 'seats': b['seats'], 'questions': b['questions'], 'games': b['games'], 'deadline': b['closes'],
        'match_time': b['match_time'], 'payout': b['payout'], 'reveal': b['reveal'], 'visibility': b['visibility'],
        'announce': 'now' if tell_ else 'none', 'channel_id': str(m.interaction.channel_id)})
    await challenges.told(m, 'Set up', t, "It starts once everyone's answered and the seats are taken, or when you press Start it now.")
    return menu.to('cup', c=t['id'])


# ─── The lists ────────────────────────────────────────────────────────────────

@menu.screen('cups', parent='play')
async def cups(m, w=''):
    """Your tournaments, or (`w`) the club's: open ones and the ones being played."""
    got = await api.get('/api/internal/challenges', **m.who)
    if not got['enabled']:
        still = [t for t in got['tournaments'] if t['status'] in ('open', 'running')]
        if not still:
            raise menu.Sorry(challenges.OFF)
        return menu.Card(play_embeds.cups_embed(still, True), films.rows_of(
            menu.pick('Open one', [play_embeds.cup_option(t) for t in still[:25]], menu.to('cup', c=menu.PICK))), text=challenges.STILL_ON)
    rows = [t for t in got['tournaments'] if (t['status'] in ('open', 'running') if w else t['you']['status'])]
    return menu.Card(play_embeds.cups_embed(rows, bool(w)), films.rows_of(
        rows and menu.pick('Open one', [play_embeds.cup_option(t) for t in rows[:25]], menu.to('cup', c=menu.PICK)),
        [menu.button('Yours', m.same(w=''), None if w else 'main'), menu.button("The club's", m.same(w='club'), 'main' if w else None)],
        [menu.button('Start a tournament', menu.to('cup-new'))]),
        site=('Tournaments on the site', f'{SITE_URL}/play/challenges'))


# ─── One tournament ───────────────────────────────────────────────────────────

async def _one(m, c):
    try:
        t = await api.get(f'/api/internal/tournaments/{int(c)}', **m.who)
    except ApiError as e:
        if e.status == 404 and not no_account(e):
            raise menu.Sorry("That tournament isn't one you can see.")
        raise
    if m.dm:                                                     # an invite's buttons can be about any club of theirs
        use_club(t['group_id'])
    return t


def doing(t):
    """What a member can do with one now, a button each."""
    you, tid, entry = t['you'], t['id'], f" ({t['stake']} 🍿)" if t['stake'] else ''
    do = lambda label, a, style=None: menu.button(label, menu.to('cup-do', c=tid, a=a), style)
    return films.rows_of(
        [*([do(f'Accept{entry}', 'accept', 'yes'), do('Decline', 'decline')] if you['can_accept'] else []),
         you['can_join'] and do(f'Take a seat{entry}', 'join', 'yes'),
         you.get('match') and menu.button('Play your match', menu.to('chal-play', c=you['match']), 'main'),
         you['can_back'] and menu.button('Back a player', menu.to('cup-back', c=tid))],
        [you['can_start'] and do('Start it now', 'start'), you['can_cancel'] and do('Call it off', 'cancel')])


def site_of(t):
    return 'The bracket', f"{SITE_URL}/tournaments/{t['id']}"


@menu.screen('cup', parent='cups', kind='challenges')
async def cup(m, c=''):
    """One: who's in, the matches so far, and what you can do about it."""
    if not c:
        return menu.to('cups')
    t = await _one(m, c)
    rows = doing(t)
    if t['post_url'] and not m.dm:                               # in the channel already, and it keeps itself up to date
        rows = [*rows, [menu.link('See the post', t['post_url'])]]
    return menu.Card(play_embeds.cup_embed(t), rows, site=site_of(t), own=t['share'],
                     post=t['visibility'] == 'club' and t['status'] != 'cancelled' and not t['posted'])


@cup.public
async def cup_card(p, c=''):
    try:
        got = await api.get(f'/api/internal/tournaments/{int(c)}/card', **PUBLIC, group_id=club())
    except ApiError as e:
        raise menu.Sorry("Only its players can see that one, so it can't be posted.") if e.status == 404 else e
    return menu.Card(embeds.tournament_post_embed(got), [post_buttons(got)])


async def _act(m, c, **body):
    """Do something about one: how it stands now, or None when it wouldn't (they're told why, above it)."""
    try:
        return await api.post('/api/internal/tournaments', {**m.who, 'tournament_id': int(c), **body})
    except ApiError as e:
        if no_account(e) or not (server_words(e) or e.status == 404):
            raise
        if server_words(e):
            m.say(server_words(e))
        return None


DONE = {'accept': "You're in. Your first match comes once it starts.", 'decline': 'Declined.', 'join': 'You have a seat. Your first match comes once it starts.',
        'start': 'Started. The first matches are open.', 'cancel': 'Called off.'}


@menu.action('cup-do')
async def cup_do(m, c='', a=''):
    """Accept, decline, take a seat, start it or call it off. A second press is told how it stands."""
    body = {'action': 'respond', 'accept': a == 'accept'} if a in ('accept', 'decline') else {'action': a}
    t = await _act(m, c, **body)
    if t:
        m.say("You're in, and it's started." if a in ('accept', 'join') and t['status'] == 'running' else DONE[a])
    return menu.to('cup', c=c)


# ─── Backing somebody to win it all ───────────────────────────────────────────

@menu.screen('cup-back', parent='cup?c')
async def cup_back(m, c='', u=''):
    """Put kernels on somebody: who, then how much."""
    t = await _one(m, c)
    if not t['you']['can_back']:
        m.say("You can't back a player in this one now: it's closed, you're in it, or you've backed someone already.")
        return menu.to('cup', c=c)
    options = [(p['user']['name'], str(p['user']['id'])) for p in t['players'] if p['status'] == 'accepted'][:25]
    return menu.Card(play_embeds.back_embed(t, next((n for n, v in options if v == u), None), 'tournaments'), films.rows_of(
        options and menu.pick('Who wins it all?', options, m.same(u=menu.PICK), chosen=u),
        u and [menu.button(f'{n} 🍿', menu.to('cup-bet', c=c, u=u, n=n)) for n in challenges.AMOUNTS if n <= t['backing']['max']]))


@menu.action('cup-bet')
async def cup_bet(m, c='', u='', n=''):
    """Once: the backend refuses a second one."""
    t = await _act(m, c, action='back', user_id=int(u), amount=int(n))
    if t:
        m.say(f"{n} 🍿 on {next((plain(p['user']['name']) for p in t['players'] if str(p['user']['id']) == u), 'them')}.")
    return menu.to('cup', c=c)


# ─── In the channel, and buttons from before the menus ────────────────────────

def post_buttons(p):
    """Under a tournament in the channel: anyone opens it for themselves, takes a seat, or backs a player."""
    on = p['status'] in ('open', 'running')
    return [*([TournamentButton('view', p['tournament_id'], label='Open it', style=discord.ButtonStyle.primary)] if on else []),
            *([TournamentButton('join', p['tournament_id'], label='Join')] if p['status'] == 'open' and p['seats_left'] else []),
            *([TournamentButton('back', p['tournament_id'], label='Back a player')] if on and p['backing']['open'] else []),
            menu.link('The bracket', f"{SITE_URL}/tournaments/{p['tournament_id']}")]


class TournamentButton(discord.ui.DynamicItem[discord.ui.Button],
                       template=r'tour:(?P<act>view|accept|decline|join|back|start|cancel):(?P<tid>[0-9]+)'):
    """On a tournament's post, and on messages from before the menus: opens it for whoever pressed."""
    def __init__(self, act, tid, label='Open it', style=discord.ButtonStyle.secondary, row=None):
        super().__init__(discord.ui.Button(label=label[:80], style=style, custom_id=f'tour:{act}:{tid}', row=row))
        self.act, self.tid = act, int(tid)

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['act'], match['tid'])

    async def callback(self, interaction: discord.Interaction):
        at = {'view': 'cup', 'back': 'cup-back'}.get(self.act)
        await menu.press(interaction, menu.to(at, c=self.tid) if at else menu.to('cup-do', c=self.tid, a=self.act))


class TournamentBackSelect(discord.ui.DynamicItem[discord.ui.Select], template=r'tback:(?P<tid>[0-9]+)'):
    """Backing from before the menus, step one: who."""
    def __init__(self, tid):
        super().__init__(discord.ui.Select(custom_id=f'tback:{tid}', options=[discord.SelectOption(label='…', value='0')]))
        self.tid = int(tid)

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['tid'])

    async def callback(self, interaction: discord.Interaction):
        await menu.press(interaction, menu.to('cup-back', c=self.tid, u=((interaction.data or {}).get('values') or [''])[0]))


class TournamentBet(discord.ui.DynamicItem[discord.ui.Button], template=r'tbet:(?P<tid>[0-9]+):(?P<uid>[0-9]+):(?P<amount>[0-9]+)'):
    """Step two: how much."""
    def __init__(self, tid, uid, amount):
        super().__init__(discord.ui.Button(label=f'{amount} 🍿', custom_id=f'tbet:{tid}:{uid}:{amount}'))
        self.at = menu.to('cup-bet', c=tid, u=uid, n=amount)

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['tid'], match['uid'], match['amount'])

    async def callback(self, interaction: discord.Interaction):
        await menu.press(interaction, self.at)


# ─── In a DM ──────────────────────────────────────────────────────────────────

async def send_tournament_invite(user, discord_user_id, tid):
    """An invite (members who chose Discord for challenge invites), with Accept and Decline."""
    t = await api.get(f'/api/internal/tournaments/{tid}', discord_user_id=str(discord_user_id))
    if t['you']['can_accept']:
        await menu.dm(user, t['group_id'], play_embeds.cup_embed(t, "You're invited to a tournament."), lambda: [*doing(t), [menu.link(*site_of(t))]],
                      'challenge_invite')


def tournament_post_content(p):
    """(embed, view) for a tournament's post in the channel (the shared-posts queue)."""
    return embeds.tournament_post_embed(p), menu.view_of([post_buttons(p)])


register(items=(TournamentButton, TournamentBackSelect, TournamentBet))
