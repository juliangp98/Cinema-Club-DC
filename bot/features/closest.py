"""Closest without going over, under /play: one film for the whole club, what everybody thinks it made, and whoever came
closest without going over. The rules live in the backend (closest.py), the same as the site's.

In an address: `r` which one, `f` the film you were dealt, `b` not that one, `c` when it closes (challenges.CLOSES), `t`
telling the channel, `i` this one's own key (Start carries it, so pressed twice it's one).
"""
import play_embeds
from api import ApiError
from . import challenges, films, menu
from .shared import SITE_URL, api, server_words

SITE = ('On the site', f'{SITE_URL}/play/challenges')


@menu.screen('closest', parent='play')
async def closest(m, r=''):
    """The one that's on (or `r`): how it stands and what you said. None on: how the last one came out, or what it is, and starting one."""
    got = await api.get('/api/internal/closest', **m.who, **({'round': r} if r else {}))
    c = got.get('round') or got['on'] or got['last']
    if not c:
        if not got['enabled']:
            raise menu.Sorry(challenges.OFF)
        return menu.Card(play_embeds.closest_none_embed(), [[menu.button('Start one', menu.to('closest-new'), 'main')]], site=SITE)
    on, may = c['status'] == 'open', got['takes_part']
    return menu.Card(play_embeds.closest_embed(c), films.rows_of(
        [on and may and menu.button('Change your guess' if c['mine'] else 'Guess', menu.to('closest-say', r=c['id']), None if c['mine'] else 'main'),
         c['can_cancel'] and may and menu.button('Call it off', menu.to('closest-off', r=c['id'])),
         not got['on'] and may and got['enabled'] and menu.button('Start another', menu.to('closest-new'), 'main')]), site=SITE)


@menu.form('closest-say', 'Your guess', [menu.Field('q', 'What did it make worldwide?', 'Like $250 million, or 1.2 billion. A number by itself is millions.', max=40)], members=True)
async def closest_say(m, q, r=''):
    try:
        c = await api.post('/api/internal/closest', {**m.who, 'action': 'guess', 'round': int(r), 'guess': q})
        m.say(f"You said {c['mine']['says']}. Nobody sees it until it closes, and you can change it until then.")
    except ApiError as e:
        if e.status != 400:
            raise
        m.say(server_words(e) or "That one's closed.")
    return menu.to('closest', r=r)


@menu.action('closest-off', members=True)
async def closest_off(m, r=''):
    try:
        await api.post('/api/internal/closest', {**m.who, 'action': 'cancel', 'round': int(r)})
        m.say('Called off.')
    except ApiError as e:
        if e.status != 400:
            raise
        m.say(server_words(e) or "It can't be called off now.")
        return menu.to('closest', r=r)
    return menu.to('closest')


# ─── Starting one ─────────────────────────────────────────────────────────────

@menu.screen('closest-new', parent='play', members=True)
async def closest_new(m, f='', b='', c='', t='', i=''):
    """The film you're dealt, or another, and when it closes."""
    s = await api.get('/api/internal/closest', **m.who, deal='1', **({'film': f} if f else {}), **({'but': b} if b else {}))
    if s['on']:
        m.say("There's one on already.")
        return menu.to('closest')
    if not s['enabled']:
        raise menu.Sorry(challenges.OFF)
    film = s['film']
    if not film:
        raise menu.Sorry("There's no film to guess about yet. Try again tomorrow.")
    if not f:                                                    # the film's in the address from here on: pressing anything else keeps it
        return menu.to('closest-new', f=film['id'], c=c, t=t, i=challenges.a_key())
    closes = challenges.CLOSES.get(c, 'tonight')
    return menu.Card(play_embeds.closest_new_embed(film, s['closes'][closes]), films.rows_of(
        menu.pick('Closes', challenges.CLOSING, m.same(c=menu.PICK), chosen=c),
        [menu.button('Start it', menu.to('closest-go', i=i), 'main'), menu.button('Another film', menu.to('closest-new', b=f, c=c, t=t)),
         challenges.switch(m, challenges.telling(m, 'challenges', s, t))]))


@menu.action('closest-go', members=True)
async def closest_go(m, i=''):
    """Start the one on the screen. Pressed twice, the second press gets the one the first made."""
    a = challenges.asked(m, 'closest-new')
    if not a.get('f'):
        return menu.to('closest-new')
    s = await api.get('/api/internal/closest', **m.who, deal='1', film=a['f'])
    tell = challenges.telling(m, 'challenges', s, a.get('t', ''))
    try:
        c = await api.post('/api/internal/closest', {**m.who, 'action': 'start', 'key': i, 'film': int(a['f']), 'deadline': challenges.CLOSES.get(a.get('c', ''), 'tonight'),
                                                     'announce': 'now' if tell else 'none', 'channel_id': str(m.interaction.channel_id)})
    except ApiError as e:
        if e.status != 400:
            raise
        m.say(server_words(e) or "That didn't work. Try again.")
        return menu.to('closest')
    await challenges.told(m, 'Started', {**c, 'players': []})
    return menu.to('closest', r=c['id'])


def post_content(data):
    """(embed, view) for its post in the channel (the shared-posts queue)."""
    say = [menu.button('Guess', menu.to('closest-say', r=data['id']), 'main')] if data['status'] == 'open' else []
    return play_embeds.closest_post(data), menu.view_of([[*say, menu.button('Open it', menu.to('closest', r=data['id'])), menu.link(*SITE)]], public=True)
