"""Challenges, under /play: Challenge someone (one screen to set it up), the lists, one
challenge and its questions, backing a player, who to challenge and the roasts. The rules live
in the backend (challenges.py, scout.py), the same as the site's. Tournaments: tournaments.py
(each match is a challenge, played here).

In an address: `c` which challenge, `t` the turn a question's on, `a` an answer (or what to do),
`u` a player, `n` how many kernels, `w` whose list. Challenge someone holds everything you've
chosen: `g` the game (GAME_CODES), `w` who (pack()), `k` kernels, `c` when it closes, `q` how many
questions, `n` how many games, `e` open seats, `r` scores live, `v` only the players see it, `t`
telling the channel, `i` this one's own key: Send carries it, so pressed twice it's one challenge.
"""
import asyncio
import secrets

import discord

import embeds
import play_embeds
from api import ApiError
from wording import both, plain
from . import films, menu, play, posting, threads
from .shared import AI_WAIT, HOW_ON, PUBLIC, SITE_URL, api, club, no_account, register, server_words, use_club

AMOUNTS = (1, 2, 3, 5, 10)       # to back somebody with


# ─── Setting one up ───────────────────────────────────────────────────────────

GAME_CODES = {'trivia': 't', 'higher_lower': 'h', 'who_said': 'w', 'still': 's', 'reviews': 'r', 'emoji': 'e', 'connect': 'c', 'random': 'x', 'gauntlet': 'm'}
CLOSES = {'h': 'hour', '': 'tonight', 'd': 'days'}
CLOSING = [('Closes in an hour', 'h'), ('Closes tonight', ''), ('Closes in 3 days', 'd')]
STEPS = (0, 1, 2, 3, 5, 10, 20, 50)
MOST = 3                         # people picked by name; open seats make room for more
OFF = f"Challenges are off in this club. {HOW_ON.format('them')}"
STILL_ON = 'Challenges are off in this club now. The ones that had started can still be finished.'
NO_GAMES = f"There's no game on in this club to play. {HOW_ON.format('some')}"
_DIGITS = '0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ'


def _short(n):
    out = ''
    while n or not out:
        n, r = divmod(n, 62)
        out = _DIGITS[r] + out
    return out


def pack(people):
    """People in an address: Discord ids (and -12, a member who isn't in Discord), as short as they go."""
    return '.'.join('-' * p.startswith('-') + _short(int(p.lstrip('-'))) for p in people)


def unpack(said):
    out = []
    for p in filter(None, said.split('.')):
        n = 0
        for d in p.lstrip('-'):
            n = n * 62 + _DIGITS.index(d)
        out.append('-' * p.startswith('-') + str(n))
    return out


def a_key():
    """A new one's own key."""
    return ''.join(secrets.choice(_DIGITS) for _ in range(4))


def asked(m, *names):
    """What's been chosen so far on the screen this was pressed on ({}: that's none of `names`)."""
    at, args = menu.read(m.here or '')
    return args if at in names else {}


def telling(m, kind, me, t=''):
    """Whether making one will say so in the channel: what they picked (`t`), their own Always or Never, or
    the club's choice. None where there's no channel to tell."""
    if m.dm or not me['can_share']:
        return None
    return t == '1' if t else m.starts(kind, me['share']) == 'channel'


def switch(m, tell_):
    """The button that says whether the channel gets told, and changes it."""
    there = 'this thread' if posting.in_thread(m.interaction) else 'the channel'
    return tell_ is not None and menu.button(f"Tell {there}: {'yes' if tell_ else 'no'}", m.same(t='0' if tell_ else '1'))


async def setup(m, path, who, key):
    """What a screen that makes one needs to know (stakes.for_starting, and who's in it by name)."""
    return await api.get(path, **m.who, users=','.join(p for p in who if p[0] != '-'), ids=','.join(p[1:] for p in who if p[0] == '-'),
                         key=key, **({'members': '1'} if m.dm else {}))


def who_list(m, s, who, at, most, says=None):
    """The list of people: the server's, or in a DM the club's members. `says`: how many it says, if that's fewer
    than are in it already."""
    says = says or most
    if m.dm:
        first = ', of the first 25 by name' if len(s['members']) == 25 else ''
        return s['members'] and menu.pick(f'Who, up to {says}{first}', [(x['name'], x['key']) for x in s['members']], at,
                                          chosen=who, least=0, most=most)
    return menu.people(f'Who, up to {says}', at, least=0, most=most, chosen=[p for p in (s['ids'].get(p, p) for p in who) if p[0] != '-'])


def who_picked(m):
    """Who was just picked: not the bots, and not you (you're in already)."""
    known = ((m.interaction.data or {}).get('resolved') or {}).get('users') or {}
    bots = [p for p in m.picked if (known.get(p) or {}).get('bot')]
    if bots:
        m.say("Bots don't play.")
    if m.uid in m.picked:
        m.say("You're in it already.")
    return [p for p in m.picked if p not in bots and p != m.uid]


async def invited(m, who):
    """Those people as the backend takes them. Only this server's: being invited makes somebody a member of the club."""
    guild = getattr(m.interaction, 'guild', None)

    async def one(p):
        if p[0] == '-':
            return {'user_id': int(p[1:])}
        if m.dm:
            return {'discord_user_id': p}
        try:
            them = guild.get_member(int(p)) or await guild.fetch_member(int(p))
        except discord.NotFound:
            raise menu.Sorry("Somebody you picked isn't in this server anymore. Pick again.")
        return {'discord_user_id': p, 'discord_name': them.display_name}
    return list(await asyncio.gather(*(one(p) for p in who)))


def amounts(top, now, say=play_embeds.each):
    """The kernels to pick from, up to the club's limit, and any other amount (`now`: the one that's chosen)."""
    on = sorted({n for n in (*STEPS, top, now) if n <= top or n == now})
    return [(say(n), str(n or '')) for n in on]


def chosen(s, a, usual='trivia'):
    """What the screen's address asks for, for its words and for sending it. `usual`: the game it starts on."""
    on = {x['value']: x['label'] for x in s['games']}
    kind = next((k for k in on if a.get('g') in (GAME_CODES.get(k), k)), None)
    if kind is None:
        kind = usual if usual in on else next(iter(on), None)
    return {'kind': kind, 'label': on.get(kind), 'who': unpack(a.get('w', '')), 'stake': int(a.get('k') or 0), 'closes': CLOSES.get(a.get('c', ''), 'tonight'),
            'questions': int(a.get('q') or 5), 'games': int(a.get('n') or 3), 'seats': int(a.get('e') or 0),
            'reveal': 'live' if a.get('r') else 'sealed', 'visibility': 'players' if a.get('v') else 'club'}


@menu.screen('new', parent='play', members=True)
async def new(m, g='', w='', k='', c='', q='', n='', e='', r='', v='', t='', i=''):
    """Challenge someone: the game, who, how much and until when, with what it costs before it's sent."""
    if not i:
        return m.same(i=a_key())
    who = unpack(w)
    s = await setup(m, '/api/internal/challenges/setup', who, i)
    if not s['enabled']:
        raise menu.Sorry(OFF)
    if not s['games']:
        raise menu.Sorry(NO_GAMES)
    if s['used']:                                                # sent already, and they came back: this is another one
        return m.same(i=a_key())
    b = chosen(s, menu.read(m.at)[1])
    if g and g not in (GAME_CODES.get(b['kind']), b['kind']):
        m.say(f"That game isn't on in this club, so this is {b['label']}.")
    wrong = (f"That's more than {s['max_players']} players." if 1 + len(who) + b['seats'] > s['max_players'] else
             f"The most here is {s['max_stake']} 🍿 each." if b['stake'] > s['max_stake'] else
             f"You have {s['available']} 🍿 to put in right now." if b['stake'] > s['available'] else None)
    tell_ = telling(m, 'challenges', s, t) if not v else None
    names = [s['names'].get(p) or f'<@{p}>' for p in who]
    return menu.Card(play_embeds.new_embed(b, s, names, wrong), films.rows_of(
        [menu.pick('Which game', [(x['label'], GAME_CODES.get(x['value'], x['value'])) for x in s['games']], m.same(g=menu.PICK),
                   chosen=GAME_CODES.get(b['kind'], b['kind']))],
        [who_list(m, s, who, menu.to('new-who'), MOST)],
        [menu.pick('Kernels each', [*amounts(s['max_stake'], b['stake']), ('Other amount', '@' + menu.to('new-amount'))], m.same(k=menu.PICK),
                   chosen=k)],
        [menu.pick('Closes', CLOSING, m.same(c=menu.PICK), chosen=c)]),
        last=[menu.button('Send it', menu.to('new-send', i=i), 'main', disabled=bool(wrong) or not (who or b['seats'])),
              menu.button('More options', menu.to('new-more')), switch(m, tell_)])


@menu.action('new-who')
async def new_who(m):
    """Who it's for (nobody picked: nobody)."""
    return menu.to('new', **{**asked(m, 'new'), 'w': pack(who_picked(m))})


async def _amount_field(m):
    s = await setup(m, '/api/internal/challenges/setup', [], '')
    return [menu.Field('k', 'Kernels each', f"0 to {s['max_stake']}. You have {s['available']} to put in.", value=asked(m, 'new').get('k'), max=4)]


@menu.form('new-amount', 'Other amount', _amount_field)
async def new_amount(m, k):
    if not k.isdigit():
        m.say('A whole number of kernels, like 4.')
        return menu.to('new', **asked(m, 'new'))
    return menu.to('new', **{**asked(m, 'new'), 'k': str(int(k)) if int(k) else ''})


def counts(least, most, usual):
    """Numbers to pick from; the usual one is the empty answer."""
    return [(str(n), '' if n == usual else str(n)) for n in range(least, most + 1)]


SEEN = [('The club', ''), ('Only the players', '1')]
SCORES = [('Sealed until everyone has played', ''), ('Live, as each player finishes', '1')]


async def _more_fields(m):
    b = asked(m, 'new')
    return [menu.Field('e', 'Open seats', 'Anyone in the club can take one', b.get('e'), options=[('None', ''), *counts(1, 6, 0)]),
            menu.Field('q', 'Questions', 'In each game. Higher or lower is one run; Connect two films, three pairs at most.', b.get('q'), options=counts(1, 10, 5)),
            menu.Field('n', 'Games in a gauntlet', None, b.get('n'), options=counts(2, 6, 3)),
            menu.Field('r', 'Scores', None, b.get('r'), options=SCORES),
            menu.Field('v', 'Who can see it', "Only the players: it's never in the channel", b.get('v'), options=SEEN)]


@menu.form('new-more', 'More options', _more_fields)
async def new_more(m, e, q, n, r, v):
    return menu.to('new', **{**asked(m, 'new'), 'e': e, 'q': q, 'n': n, 'r': r, 'v': v})


@menu.action('new-send')
async def new_send(m, i=''):
    """Send what's on the screen. Pressed twice, the second press gets the challenge the first one made."""
    a = asked(m, 'new')
    s = await setup(m, '/api/internal/challenges/setup', [], '')
    b = chosen(s, a)
    tell_ = b['visibility'] == 'club' and telling(m, 'challenges', s, a.get('t', ''))
    c = await api.post('/api/internal/challenges', {
        **m.who, 'action': 'create', 'key': i, 'kind': b['kind'], 'opponents': await invited(m, b['who']), 'stake': b['stake'],
        'seats': b['seats'], 'questions': b['questions'], 'games': b['games'], 'deadline': b['closes'], 'reveal': b['reveal'],
        'visibility': b['visibility'], 'announce': 'now' if tell_ else 'none', 'channel_id': str(m.interaction.channel_id)})
    await told(m, 'Sent', c)
    return menu.to('challenge', c=c['id'])


async def told(m, head, x, more=None):
    """Put a new one in the channel, if that was the choice, and say how that went (and `more` about it)."""
    wrong = await threads.do_now(m.interaction, x.get('posts'))
    m.say("That one's already on, so here it is." if x.get('again') else
          ' '.join(filter(None, [sent_note(head, {**x, 'posted': x.get('posted') and not wrong}), wrong, more])))


def sent_note(head, c):
    """What the creator reads once people are invited: that it's in the channel,
    or (nothing pings anyone) that it's up to them to say so."""
    if c.get('posted'):
        return f'{head}, and the channel knows.'
    names = [p['user']['name'] for p in c['players'] if p['status'] == 'invited' and p.get('user')]
    if not names:
        return f'{head}.'
    return f"{head}. It isn't in the channel, so tell {both(names)} yourself: it's waiting in their `/play`."


# ─── The lists ────────────────────────────────────────────────────────────────

@menu.screen('challenges', parent='play')
async def listed(m, w=''):
    """Your challenges, or (`w`) the club's open ones. Switched off, only the ones that are still being played."""
    got = await api.get('/api/internal/challenges', **m.who)
    if not got['enabled']:
        still = [c for c in got['challenges'] if c['status'] == 'open']
        if not still:
            raise menu.Sorry(OFF)
        return menu.Card(play_embeds.challenges_embed(still, got['available'], True), films.rows_of(
            menu.pick('Open one', [play_embeds.challenge_option(c) for c in still[:25]], menu.to('challenge', c=menu.PICK))), text=STILL_ON)
    rows = [c for c in got['challenges'] if (c['status'] == 'open' if w else c['you']['status'])]
    return menu.Card(play_embeds.challenges_embed(rows, got['available'], bool(w)), films.rows_of(
        rows and menu.pick('Open one', [play_embeds.challenge_option(c) for c in rows[:25]], menu.to('challenge', c=menu.PICK)),
        [menu.button('Yours', m.same(w=''), None if w else 'main'), menu.button("The club's", m.same(w='club'), 'main' if w else None)],
        [menu.button('Challenge someone', menu.to('new')), menu.button('Who to challenge', menu.to('scout'))]),
        site=('Challenges on the site', f'{SITE_URL}/play/challenges'))


# ─── One challenge ────────────────────────────────────────────────────────────

async def _one(m, c):
    try:
        ch = await api.get(f'/api/internal/challenges/{int(c)}', **m.who)
    except ApiError as e:
        if e.status == 404 and not no_account(e):
            raise menu.Sorry("That challenge isn't one you can see.")
        raise
    if m.dm:                                                     # an invite's buttons can be about any club of theirs
        use_club(ch['group_id'])
    return ch


def doing(c):
    """What a member can do with one now, a button each."""
    you, cid, stake = c['you'], c['id'], f" ({c['stake']} 🍿)" if c['stake'] else ''
    do = lambda label, a, style=None: menu.button(label, menu.to('chal-do', c=cid, a=a), style)
    each = next((r['questions'] for r in c['rounds'] if r['questions']), 5)
    return films.rows_of(
        [*([do(f'Accept{stake}', 'accept', 'yes'), do('Decline', 'decline')] if you['can_accept'] else []),
         you['can_join'] and do(f'Take a seat{stake}', 'join', 'yes'),
         you['can_play'] and menu.button('Play', menu.to('chal-play', c=cid), 'main'),
         you['can_back'] and menu.button('Back a player', menu.to('chal-back', c=cid))],
        [bool(c.get('results')) and menu.button('Question by question', menu.to('chal-asked', c=cid)),
         *([do(f'Rematch{stake}', 'rematch'), c['stake'] and do(f"Double or nothing ({c['double']} 🍿)", 'double')]
           if you['can_rematch'] and not c.get('rematch') else []),
         c.get('rematch') and menu.button('The rematch', menu.to('challenge', c=c['rematch'])),
         c.get('tournament') and menu.button('The bracket', menu.to('cup', c=c['tournament']['id'])),
         you['can_end'] and do('End it now', 'end'), you['can_cancel'] and do('Call it off', 'cancel')],
        you.get('can_set_games') and c.get('gauntlet') and len(c.get('game_choices') or []) > 1 and menu.pick(
            'Pick the games instead, in this order', [(g['label'], g['kind']) for g in c['game_choices']], menu.to('chal-games', c=cid, n=each),
            least=2, most=6))


def site_of(c):
    return 'On the site', f"{SITE_URL}/challenges/{c['id']}"


@menu.screen('challenge', parent='challenges', kind='challenges')
async def challenge(m, c=''):
    """One: who's in, what's on the line, and what you can do about it."""
    if not c:
        return menu.to('challenges')
    ch = await _one(m, c)
    rows = doing(ch)
    if ch['post_url'] and not m.dm:                              # in the channel already, and it keeps itself up to date
        rows = [*rows, [menu.link('See the post', ch['post_url'])]]
    return menu.Card(play_embeds.challenge_embed(ch), rows, site=site_of(ch), own=ch['share'],
                     post=ch['visibility'] == 'club' and ch['status'] != 'cancelled' and not ch['posted'])


@challenge.public
async def challenge_card(p, c=''):
    try:
        got = await api.get(f'/api/internal/challenges/{int(c)}/card', **PUBLIC, group_id=club())
    except ApiError as e:
        raise menu.Sorry("Only its players can see that one, so it can't be posted.") if e.status == 404 else e
    return menu.Card(embeds.challenge_post_embed(got), [post_buttons(got)])


@menu.screen('chal-asked', parent='challenge?c', kind='challenges')
async def chal_asked(m, c=''):
    """One that's been decided, question by question: the right answer, and who got it."""
    ch = await _one(m, c)
    if not ch.get('results'):
        return menu.to('challenge', c=c)
    again = [b for row in doing(ch) if isinstance(row, list) for b in row if b.at.startswith('chal-do')]      # a rematch
    return menu.Card(play_embeds.asked_embed(ch, play_embeds.challenge_title(ch)), [again], site=site_of(ch), own=ch['share'],
                     post=ch['visibility'] == 'club')


@chal_asked.public
async def chal_asked_card(_, c=''):
    try:
        got = await api.get(f'/api/internal/challenges/{int(c)}/card', **PUBLIC, group_id=club(), asked=1)
    except ApiError as e:
        raise menu.Sorry("Only its players can see that one, so it can't be posted.") if e.status == 404 else e
    if not got.get('results'):
        raise menu.Sorry("It isn't decided yet.")
    return menu.Card(play_embeds.asked_embed(got, embeds.wording.challenge_result(got)[0], posted=True), [post_buttons(got)])


async def _act(m, c, **body):
    """Do something about one: how it stands now, or None when it wouldn't (they're told why, above it)."""
    try:
        return await api.post('/api/internal/challenges', {**m.who, 'challenge_id': int(c), **body})
    except ApiError as e:
        if no_account(e) or not (server_words(e) or e.status == 404):
            raise
        if server_words(e):
            m.say(server_words(e))
        return None


DONE = {'accept': "You're in. Press Play when you're ready.", 'decline': 'Declined.', 'join': "You have a seat. Press Play when you're ready.",
        'end': 'Ended. Here are the results.', 'cancel': 'Called off.'}


@menu.action('chal-do')
async def chal_do(m, c='', a=''):
    """Accept, decline, take a seat, ask for a rematch, end it or call it off. A second press is told how it stands."""
    if a in ('rematch', 'double'):
        new_one = await _act(m, c, action='rematch', double=a == 'double')
        if new_one:
            await told(m, 'Rematch on', new_one)
        return menu.to('challenge', c=new_one['id'] if new_one else c)
    body = {'action': 'respond', 'accept': a == 'accept'} if a in ('accept', 'decline') else {'action': a}
    if await _act(m, c, **body):
        m.say(DONE[a])
    return menu.to('challenge', c=c)


@menu.action('chal-games')
async def chal_games(m, c='', n=''):
    """A gauntlet's creator picks its games instead of random ones (until anyone plays)."""
    if await _act(m, c, action='games', rounds=[{'kind': k, 'questions': int(n or 5)} for k in m.picked]):
        m.say('Those are its games now.')
    return menu.to('challenge', c=c)


# ─── Playing it ───────────────────────────────────────────────────────────────

@menu.screen('chal-play', parent='challenge?c')
async def chal_play(m, c='', t='', o=''):
    """The question you're on, whose clock starts when you first see it. None left: how it stands. `o`: what's put in
    order so far, for the question `t`."""
    r = await _act(m, c, action='play')
    if not r or not r['question']:
        return menu.to('challenge', c=c)
    if m.dm:
        use_club(r['challenge']['group_id'])
    q = r['question']
    order = play.placed(q, o if t == q['turn'] else '')
    return menu.Card(embeds.challenge_question_embed(q, order), play.answers(
        q, lambda a: menu.to('chal-say', c=c, t=q['turn'], a=a), lambda o: menu.to('chal-play', c=c, t=q['turn'], o=o), order))


@menu.action('chal-say')
async def chal_say(m, c='', t='', a=''):
    """An answer (or `more`: see more of it). `t` is what they were looking at, so a double press can't answer the next one too."""
    try:
        r = await api.post('/api/internal/challenges', {**m.who, 'action': 'answer', 'challenge_id': int(c), 'choice': play.said(a),
                                                        **({'turn': t} if t else {})})
    except ApiError as e:
        if e.status not in (400, 409):
            raise
        if e.status == 400 and not t:                            # a button from long ago, not a double press
            m.say(server_words(e) or "That one's already answered.")
        return menu.to('chal-play', c=c)
    if r['question']:
        return menu.to('chal-play', c=c)
    last = embeds.said_last((r.get('answered') or {}).get('last'))
    m.say(f"{last} You've played. {'The results come once everyone has.' if r['challenge']['status'] == 'open' else 'And everyone has, so here it is.'}".strip())
    return menu.to('challenge', c=c)


# ─── Backing a player ─────────────────────────────────────────────────────────

@menu.screen('chal-back', parent='challenge?c')
async def chal_back(m, c='', u=''):
    """Put kernels on somebody: who, then how much."""
    ch = await _one(m, c)
    if not ch['you']['can_back']:
        m.say("You can't back a player in this one now: it's closed, you're in it, or you've backed someone already.")
        return menu.to('challenge', c=c)
    options = [(p['user']['name'], str(p['user']['id'])) for p in ch['players'] if p['status'] in ('accepted', 'invited')][:25]
    return menu.Card(play_embeds.back_embed(ch, next((n for n, v in options if v == u), None)), films.rows_of(
        options and menu.pick('Who do you think wins?', options, m.same(u=menu.PICK), chosen=u),
        u and [menu.button(f'{n} 🍿', menu.to('chal-bet', c=c, u=u, n=n)) for n in AMOUNTS if n <= ch['backing']['max']]))


@menu.action('chal-bet')
async def chal_bet(m, c='', u='', n=''):
    """Once: the backend refuses a second one."""
    ch = await _act(m, c, action='back', user_id=int(u), amount=int(n))
    if ch:
        m.say(f"{n} 🍿 on {next((plain(p['user']['name']) for p in ch['players'] if str(p['user']['id']) == u), 'them')}.")
    return menu.to('challenge', c=c)


# ─── In the channel, and buttons from before the menus ────────────────────────

def post_buttons(p):
    """Under a challenge in the channel: anyone opens it for themselves, takes a seat, or backs a player."""
    on = p['status'] == 'open'
    return [*([ChallengeButton('view', p['challenge_id'], label='Open it', style=discord.ButtonStyle.primary)] if on else []),
            *([ChallengeButton('join', p['challenge_id'], label='Join')] if on and p['seats_left'] else []),
            *([ChallengeButton('back', p['challenge_id'], label='Back a player')] if on and p['backing']['open'] else []),
            menu.link('On the site', f"{SITE_URL}/challenges/{p['challenge_id']}")]


class ChallengeButton(discord.ui.DynamicItem[discord.ui.Button],
                      template=r'chal:(?P<act>view|accept|decline|join|play|back|rematch|double|end|cancel):(?P<cid>[0-9]+)'):
    """On a challenge's post, and on messages from before the menus: opens it for whoever pressed."""
    def __init__(self, act, cid, label='Open it', style=discord.ButtonStyle.secondary, row=None):
        super().__init__(discord.ui.Button(label=label[:80], style=style, custom_id=f'chal:{act}:{cid}', row=row))
        self.act, self.cid = act, int(cid)

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['act'], match['cid'])

    async def callback(self, interaction: discord.Interaction):
        at = {'view': 'challenge', 'play': 'chal-play', 'back': 'chal-back'}.get(self.act)
        await menu.press(interaction, menu.to(at, c=self.cid) if at else menu.to('chal-do', c=self.cid, a=self.act))


class ChallengeAnswer(discord.ui.DynamicItem[discord.ui.Button],
                      template=r'chans:(?P<cid>[0-9]+):(?P<q>[0-9]+)(?::t(?P<turn>[0-9-]+))?:(?P<choice>[a-z0-9]+)'):
    """An answer on a question from before the menus."""
    def __init__(self, cid, q, choice, turn=None):
        super().__init__(discord.ui.Button(label='A', custom_id=f'chans:{cid}:{q}:' + (f't{turn}:' if turn is not None else '') + choice))
        self.at = menu.to('chal-say', c=cid, t=turn, a=choice)

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['cid'], match['q'], match['choice'], match['turn'])

    async def callback(self, interaction: discord.Interaction):
        await menu.press(interaction, self.at)


class ChallengeBackSelect(discord.ui.DynamicItem[discord.ui.Select], template=r'chback:(?P<cid>[0-9]+)'):
    """Backing from before the menus, step one: who."""
    def __init__(self, cid):
        super().__init__(discord.ui.Select(custom_id=f'chback:{cid}', options=[discord.SelectOption(label='…', value='0')]))
        self.cid = int(cid)

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['cid'])

    async def callback(self, interaction: discord.Interaction):
        await menu.press(interaction, menu.to('chal-back', c=self.cid, u=((interaction.data or {}).get('values') or [''])[0]))


class ChallengeBet(discord.ui.DynamicItem[discord.ui.Button], template=r'chbet:(?P<cid>[0-9]+):(?P<uid>[0-9]+):(?P<amount>[0-9]+)'):
    """Step two: how much."""
    def __init__(self, cid, uid, amount):
        super().__init__(discord.ui.Button(label=f'{amount} 🍿', custom_id=f'chbet:{cid}:{uid}:{amount}'))
        self.at = menu.to('chal-bet', c=cid, u=uid, n=amount)

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['cid'], match['uid'], match['amount'])

    async def callback(self, interaction: discord.Interaction):
        await menu.press(interaction, self.at)


class ChallengeGamesSelect(discord.ui.DynamicItem[discord.ui.Select], template=r'chgames:(?P<cid>[0-9]+):(?P<each>[0-9]+)'):
    """A gauntlet's games, picked on a message from before the menus."""
    def __init__(self, cid, each):
        super().__init__(discord.ui.Select(custom_id=f'chgames:{cid}:{each}', options=[discord.SelectOption(label='…', value='random')]))
        self.at = menu.to('chal-games', c=cid, n=each)

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['cid'], match['each'])

    async def callback(self, interaction: discord.Interaction):
        await menu.press(interaction, self.at, picked=(interaction.data or {}).get('values') or [])


# ─── Who should I challenge? (scout.py) ───────────────────────────────────────

@menu.screen('scout', parent='play')
async def scout(m):
    """The club's challenge stats, yours, and the three best people to challenge, each with why."""
    got = await api.get('/api/internal/challenges/scout', **m.who)
    rows = []
    for p in got['picks'][:3]:
        name = p['user']['name']
        s = p['suggest']
        rows.append([s['kind'] and menu.button(f"Challenge {name}: {s['label']}"[:80], menu.to(
                         'new', g=GAME_CODES.get(s['kind'], s['kind']), w=pack([f"-{p['user']['id']}"]), k=s['stake']), 'main'),
                     p['roastable'] and menu.button(f'Roast {name}'[:80], menu.to('roast-me', u=p['user']['id']))])
    return menu.Card(play_embeds.scout_embed(got), films.rows_of(*rows), site=('Challenges on the site', f'{SITE_URL}/play/challenges'))


@menu.action('roast-me', slow=True)
async def roast_me(m, u='', a=''):
    """A roast of somebody's movie habits: today's, or (`a`) another. The AI takes a moment."""
    r = await api.post(f'/api/internal/challenges/scout/{int(u)}/roast', {**m.who, 'again': bool(a)}, timeout=AI_WAIT)
    return menu.to('roast', k=r['id'])


@menu.screen('roast', parent='scout', kind='games')
async def roast(m, k=''):
    """One roast (`k`: its id). It can be posted when whoever it's about lets challenges name them here."""
    r = await _roast(k, **m.who)
    return menu.Card(play_embeds.roast_embed(r), films.rows_of(
        [r['more'] and menu.button('Another one', menu.to('roast-me', u=r['uid'], a=True))]), post=r['public'])


@roast.public
async def roast_card(p, k=''):
    return menu.Card(play_embeds.roast_card(await _roast(k, **PUBLIC, group_id=club())), [[menu.button('Who to challenge', menu.to('scout'))]])


async def _roast(k, **who):
    try:
        return await api.get(f'/api/internal/roasts/{k}', **who)
    except ApiError as e:
        if e.status == 404 and not no_account(e):
            raise menu.Sorry('That roast is gone. Ask for another one.')
        raise


class ScoutButton(discord.ui.DynamicItem[discord.ui.Button],
                  template=r'scout:(?P<act>roast|again|challenge):(?P<uid>[0-9]+)(?::(?P<kind>[a-z_]+):(?P<stake>[0-9]+))?'):
    """On messages from before the menus: a roast, or Challenge someone with them and the suggested game filled in."""
    def __init__(self, act, uid, kind=None, stake=0):
        super().__init__(discord.ui.Button(label='…', custom_id=f'scout:{act}:{uid}' + (f':{kind}:{stake}' if kind else '')))
        self.act, self.uid, self.kind, self.stake = act, int(uid), kind, int(stake or 0)

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['act'], match['uid'], match['kind'], match['stake'] or 0)

    async def callback(self, interaction: discord.Interaction):
        await menu.press(interaction, menu.to('new', g=GAME_CODES.get(self.kind, self.kind), w=pack([f'-{self.uid}']), k=self.stake)
                         if self.act == 'challenge' else menu.to('roast-me', u=self.uid, a=self.act == 'again'))


# ─── In a DM ──────────────────────────────────────────────────────────────────

async def _dm(user, discord_user_id, cid, note, when):
    """DM one, with its buttons, if they can still do (`when`) what it's about."""
    c = await api.get(f'/api/internal/challenges/{cid}', discord_user_id=str(discord_user_id))
    if c['you'][when]:
        await menu.dm(user, c['group_id'], play_embeds.challenge_embed(c, note(c)), lambda: [*doing(c), [menu.link(*site_of(c))]], 'challenge_invite')


async def send_match(user, discord_user_id, cid):
    """A tournament match that's ready (members who chose Discord for challenge invites), with Play."""
    await _dm(user, discord_user_id, cid, lambda c: f"Your {(c.get('tournament') or {}).get('match', 'match')} is ready. {'Two minutes a pair' if c['kind'] == 'connect' else '30 seconds a question'}.", 'can_play')


async def send_invite(user, discord_user_id, cid):
    """An invite (members who chose Discord for them), with Accept and Decline."""
    await _dm(user, discord_user_id, cid, lambda c: "You've been challenged.", 'can_accept')


def post_content(data):
    """(embed, view) for a challenge's post in the channel (the shared-posts queue)."""
    return embeds.challenge_post_embed(data), menu.view_of([post_buttons(data)])


register(items=(ChallengeButton, ChallengeAnswer, ChallengeBackSelect, ChallengeBet, ChallengeGamesSelect, ScoutButton))
