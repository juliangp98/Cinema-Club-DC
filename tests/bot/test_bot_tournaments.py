"""Tournaments in Discord, as the people in one meet them: setting one up (and what it costs, before
it's made), a bracket played through, backing, the lists, the channel post, an invite in a DM, and the
buttons on messages from before the menus."""
import asyncio
import types

import pytest

from discord_phone import Phone, Room
from helpers import FakeInteraction, all_linked_present, press
from test_bot_challenges import ids, right

NAMES = ('ana', 'bea', 'cal', 'dot', 'eve', 'flo')


@pytest.fixture
def club(bot):
    """Six people in one channel, each with an account."""
    from app import app, db, Poll
    from features import posting, tournaments
    asyncio.run(posting.load_kinds())
    tournaments._held.clear()
    room = Room()
    people = {n: Phone(n, uid=501 + i, channel=room) for i, n in enumerate(NAMES)}
    for p in people.values():
        p.open('play')
    all_linked_present()
    with app.app_context():
        Poll.query.delete()
        db.session.commit()
    return types.SimpleNamespace(bot=bot, room=room, all=people, **people)


@pytest.fixture
def kernels(monkeypatch):
    import stakes
    monkeypatch.setattr(stakes, 'available', lambda user_id, group_id: 10)


def cup(phone):
    from features import menu
    name, args = menu.read(phone.at)
    assert name == 'cup', phone.at
    return int(args['c'])


def made():
    from app import app, Tournament
    with app.app_context():
        return Tournament.query.count()


def start(who, *people, game='Who said it', fmt=None, tell=False, entry=None, times=None, games=None):
    """Set one up from /play, as somebody would. Its id."""
    who.open('play').press('Tournaments').press('Start a tournament').pick('Which game', game)
    if fmt:
        who.pick('Which format', fmt)
    if people:
        who.pick('Who, up to', *[p.uid for p in people])
    if entry:
        who.pick('Entry', entry)
    if times:
        who.press('More options').press('Times and prizes').fill(**times)
    if games:
        who.press('More options').press('The games').fill(**games)
    if f"Tell the channel: {'no' if tell else 'yes'}" in who.labels:
        who.press(f"Tell the channel: {'no' if tell else 'yes'}")
    return cup(who.press('Set it up'))


# ─── Setting one up ───────────────────────────────────────────────────────────

def test_one_screen_to_set_it_up(club, kernels):
    ana = club.ana.open('play').press('Tournaments')
    assert "You aren't in any tournaments." in ana.text
    ana.press('Start a tournament')
    assert ana.labels == ['[Which format]', '[Which game]', '[Who, up to 15]', '[Entry]', 'Set it up', 'More options', 'Tell the channel: yes', 'Back', 'Home']
    assert 'Nobody yet.' in ana.text and 'Double elimination, for 3 to 16 players.' in ana.text and 'It needs 3 players, you included' in ana.text
    assert 'Each match: a random game, 5 questions, drawn again for each match. It stays open a day.' in ana.text
    with pytest.raises(AssertionError, match='greyed out'):
        ana.press('Set it up')
    ana.pick('Which game', 'Who said it').pick('Who, up to 15', 502, 503, 504, 505, 506).pick('Entry', '5 kernels to enter')
    assert ana.embed.description.startswith('With Bea, Cal, Dot, Eve and Flo.') and ana.text.endswith('Setting it up puts 5 of your 10 🍿 on the line.')
    ana.press('More options').press('Times and prizes')
    assert [x.text for x in ana.form.children] == ['Entries close', 'Each match stays open', 'Prizes', 'Open seats']
    ana.fill(c='h', l='t', p='1', e='2')
    assert ana.at.startswith('cup-new?') and 'With Bea, Cal, Dot, Eve, Flo and two open seats.' in ana.text and 'It stays open till tonight.' in ana.text
    assert '5 kernels to enter. Split 60 / 30 / 10 between the top three.' in ana.text
    ana.press('More options').press('The games')
    assert [x.text for x in ana.form.children] == ['Questions', 'Games in a gauntlet', 'Scores', 'Who can see it']
    ana.fill(q='3', r='1')
    assert 'Who said it, 3 questions.' in ana.text and 'Scores show as each player finishes.' in ana.text and 'two open seats' in ana.text and made() == 0
    ana.press('Set it up')
    assert ana.words == "Set up, and the channel knows. It starts once everyone's answered and the seats are taken, or when you press Start it now."
    assert ana.embed.title == 'Ana started a tournament' and '5 🍿 to enter, pot 5 🍿. Split 60 / 30 / 10 between the top three.' in ana.text
    assert '**Ana**, in' in ana.text and '**Flo**, invited' in ana.text and 'Two seats left' in ana.text and 'Call it off' in ana.labels
    [post] = club.room.up
    assert post.said['embed'].title == 'Ana started a tournament' and '<@' not in post.text and post.labels == ['Open it', 'Join', 'Back a player', 'The bracket']


def test_what_wont_work_is_said_before_its_made(club, kernels):
    ana = club.ana.open('cup-new').pick('Who, up to 15', *range(502, 507)).press('More options').press('Times and prizes').fill(e='4')
    ana.pick('Which format', 'Round robin + final')
    assert "Round robin + final takes 6 players at most, and that's 10." in ana.text and '[Who, up to 5]' in ana.labels
    ana.press('More options').press('Times and prizes').fill(e='')
    assert 'for 3 to 6 players.' in ana.text and 'at most' not in ana.text
    ana.pick('Entry', 'Other amount').fill(k='lots')
    assert ana.words == 'A whole number of kernels, like 4.' and 'With Bea, Cal' in ana.text
    ana.pick('Entry', 'Other amount').fill(k='12')
    assert 'The most here is 10 🍿 each.' in ana.text
    ana.pick('Entry', '-').press('More options').press('The games').fill(v='1')
    assert 'Only the players can see it.' in ana.text and not any(x.startswith('Tell') for x in ana.labels)


def test_the_longest_one_fits_in_its_buttons(club):
    """Every choice somewhere other than where it starts, with one person in the address or a list that's kept."""
    from features import challenges, menu, tournaments as T
    far = [str(2 ** 63 + n) for n in range(15)]
    options = dict(f='r', g='m', k='100', c='h', l='h', p='1', e='8', q='10', n='6', r='1', v='1', t='1', i='zzzz')
    assert T.hold(far[:1]) == challenges.pack(far[:1]) and T.held(T.hold(far[:1])) == far[:1]
    kept = T.hold(far)
    assert kept.startswith('!') and T.held(kept) == far
    for w in (T.hold(far[:1]), kept):
        assert len(menu.to('cup-new', w=w, **options)) <= menu.LONGEST and len(menu.to('cup-more', w=w, **options)) <= menu.LONGEST


def test_after_a_restart_it_says_to_pick_them_again(club):
    from features import tournaments
    ana = club.ana.open('cup-new').pick('Which game', 'Who said it').pick('Who, up to 15', *range(502, 507))
    made_it = ana.menu.items[[getattr(i.item, 'label', None) for i in ana.menu.items].index('Set it up')]
    tournaments._held.clear()
    ana._dispatch(ana.menu, made_it)                                                       # pressed right after
    assert ana.words == tournaments.LOST and made() == 0
    assert tournaments.LOST in ana.text and 'Who said it, 5 questions' in ana.text         # and the rest is still there
    with pytest.raises(AssertionError, match='greyed out'):
        ana.press('Set it up')
    assert cup(ana.pick('Who, up to 15', *range(502, 507)).press('Set it up'))


def test_pressed_twice_makes_one(club, kernels):
    from features import tournaments
    ana = club.ana.open('cup-new').pick('Who, up to 15', *range(502, 507)).pick('Entry', '5 kernels to enter')
    before = ana.menu
    button = next(i for i in before.items if getattr(i.item, 'label', None) == 'Set it up')
    first = cup(ana.press('Set it up'))
    before.said['view'] = None                                                             # "One second…": no buttons left to read
    assert cup(ana._dispatch(before, button)) == first and ana.words == "That one's already on, so here it is."
    tournaments._held.clear()                                                              # even if it's restarted since
    assert cup(ana._dispatch(before, button)) == first and made() == 1 and len(club.room.up) == 1


def test_a_challenges_key_isnt_a_tournaments(club):
    """The same key on both: each finds its own."""
    from app import app
    from helpers import H
    send = lambda path, **kw: app.test_client().post(f'/api/internal/{path}', headers=H, json={
        'discord_user_id': '501', 'group_id': 1, 'action': 'create', 'kind': 'who_said', 'key': 'same', 'announce': 'none', **kw})
    them = [{'discord_user_id': '502'}, {'discord_user_id': '503'}]
    a, b = send('challenges', opponents=them), send('tournaments', format='double', players=them)
    assert a.status_code == b.status_code == 201 and not b.json['again'] and b.json['format'] == 'double'
    assert send('tournaments', format='double', players=them).json['id'] == b.json['id'] and made() == 1


def test_from_a_dm_it_lists_the_clubs_members(club):
    dm = Phone('ana', uid=501, guild_id=None).open('cup-new')
    dm.pick('Who, up to 15', 'Bea', 'Cal', 'Dot').press('Set it up')
    assert dm.embed.title == 'Ana started a tournament' and 'tell Bea, Cal and Dot yourself' in dm.words and not club.room.up


# ─── One, played through ──────────────────────────────────────────────────────

def play_match(club, c, winner):
    """Whoever has a match plays it, `winner` better than anybody."""
    for n, p in club.all.items():
        p.open('cup', c=c)
        if 'Play your match' in p.labels:
            p.press('Play your match')
            from features import menu
            match = int(menu.read(p.at)[1]['c'])
            p.press('ABCD'[(right(match, 0, 0) + (n != winner)) % 4])


def test_a_tournament_to_the_end(club, kernels):
    from app import app, Tournament
    c = start(club.ana, club.bea, club.cal, entry='3 kernels to enter', times={'p': '1'}, games={'q': '1'}, tell=True)
    assert 'Start it now' not in club.ana.labels                                           # only one in so far
    bea = club.bea.open('play').press("Ana's tournament")
    assert bea.at == f'cup?c={c}' and bea.press('Accept (3 🍿)').words == "You're in. Your first match comes once it starts."
    dot = club.dot.open('cups', w='club').pick('Open one', c).press('Back a player').pick('Who wins it all?', 'Ana')
    assert 'How much on **Ana**?' in dot.text and dot.press('2 🍿').words == '2 🍿 on Ana.'
    cal = club.cal.open('cup', c=c).press('Accept (3 🍿)')
    assert cal.words == "You're in, and it's started." and cal.embed.title == "Ana's tournament is under way" and 'pot 9 🍿' in cal.text
    assert "Winners' round 1: " in cal.text and 'closes <t:' in cal.text
    for _ in range(8):
        with app.app_context():
            if Tournament.query.one().status == 'done':
                break
        play_match(club, c, 'ana')
    ana = club.ana.open('cup', c=c)
    assert ana.embed.title == 'Ana wins the tournament' and 'Won: #' in ana.text and '**Ana** (+' in ana.text and ' beat ' in ana.text
    assert not {'Play your match', 'Start it now', 'Call it off', 'Back a player'} & set(ana.labels)
    assert ana.press('Back') and 'Ana won.' in club.ana.open('cups').text


def test_a_round_robin_and_starting_it_early(club):
    c = start(club.ana, club.bea, club.cal, club.dot, fmt='Round robin + final', games={'q': '1'})
    for p in (club.bea, club.cal):
        p.open('cup', c=c).press('Accept')
    ana = club.ana.open('cup', c=c)
    assert ana.press('Start it now').words == 'Started. The first matches are open.' and '**Dot**' not in ana.text
    play_match(club, c, 'ana')
    assert 'Won, lost and scored so far:\n1\\. ' in club.ana.open('cup', c=c).text


def test_a_match_leads_back_to_its_bracket(club):
    c = start(club.ana, club.bea, club.cal, games={'q': '1'})
    for p in (club.bea, club.cal):
        p.open('cup', c=c).press('Accept')
    who = next(p for p in (club.ana, club.bea, club.cal) if 'Play your match' in p.open('cup', c=c).labels)
    who.press('Play your match').press('A')
    assert who.at.startswith('challenge?')
    title = who.embed.title
    who.press('Post it here')                              # in the channel it's that match, not somebody challenging somebody
    card = club.room.up[-1].said['embed']
    assert title == card.title and title.startswith("Winners' round 1: ") and 'challenged' not in title
    assert 'A tie goes to the faster player.' in who.embed.description and 'goes on' not in who.embed.description     # (nobody goes on from a final)
    assert card.description.split('\n')[0] in ('Double elimination. 1 question.', 'Double elimination. One run.')      # (which game is drawn)
    assert 'bragging' not in card.description and who.press('The bracket').at == f'cup?c={c}'


def test_a_level_match_says_the_faster_one_won_it():
    import play_embeds
    side = lambda i, name: {'user': {'id': i, 'name': name}, 'seed': i}
    x = {'label': 'Final', 'status': 'done', 'a': side(1, 'Ana'), 'b': side(2, 'Bea'), 'winner_id': 2, 'scores': {'1': 3, '2': 3}}
    assert play_embeds._match(x) == 'Final: **Bea** beat Ana by being faster, 3 each'
    assert play_embeds._match({**x, 'scores': {'1': 2, '2': 3}}) == 'Final: **Bea** beat Ana, 3 to 2'
    assert play_embeds._match({**x, 'scores': {}}) == 'Final: **Bea** beat Ana'                # Ana never played


def test_calling_it_off_and_open_seats(club):
    c = start(club.ana, club.bea, times={'e': '2'})
    assert club.cal.open('cup', c=c).press('Take a seat').words == 'You have a seat. Your first match comes once it starts.'
    ana = club.ana.open('cup', c=c).press('Call it off')
    assert ana.words == 'Called off.' and ana.embed.title == 'Called off: Double elimination' and 'Nothing changed hands.' in ana.text
    assert 'Post it here' not in ana.labels


# ─── In the channel ───────────────────────────────────────────────────────────

def test_posting_one_by_hand(club):
    from app import app, db, User, set_share_pref
    c = start(club.ana, club.bea, club.cal)
    assert "It isn't in the channel, so tell Bea and Cal yourself" in club.ana.words and not club.room.up
    with app.app_context():
        set_share_pref(User.query.filter_by(discord_user_id='501').one(), 'challenge', 'never')
        db.session.commit()
    club.bea.open('cups').pick('Open one', c).press('Accept').press('Post it here')
    [post] = club.room.up
    assert 'Ana' not in post.text and '**Bea**' in post.text and post.said['embed'].title == 'A new tournament'
    hidden = start(club.dot, club.bea, club.cal, games={'v': '1'})
    assert 'Post it here' not in club.dot.labels and club.eve.open('cup', c=hidden).text == "That tournament isn't one you can see."


def test_the_channel_post():
    import embeds
    from features import tournaments
    p = {'tournament_id': 4, 'title': 'Round robin + final', 'format': 'round_robin', 'game': 'Who said it',
         'status': 'running', 'stake': 2, 'pot': 6, 'payout': 'Winner takes all', 'seats_left': 0,
         'closes_at': '2027-03-15T00:00:00+00:00', 'by': 'Ana', 'places': [None, None, None],
         'backing': {'open': True, 'total': 3, 'count': 1},
         'players': [{'name': 'Ana', 'status': 'accepted', 'seed': 1, 'place': None},
                     {'name': None, 'status': 'accepted', 'seed': 2, 'place': None}],
         'matches': [{'key': 'R1-0', 'label': 'Round 1', 'a': 'Ana', 'b': None, 'winner': 'a', 'status': 'done'}]}

    async def render():
        return tournaments.tournament_post_content(p)
    embed, view = asyncio.run(render())
    assert embed.title == "Ana's tournament is under way" and 'Round 1: **Ana** beat a member' in embed.description
    assert '<@' not in embed.description and ids(view)[:2] == ['tour:view:4', 'tour:back:4']
    lost = embeds.tournament_post_embed({**p, 'matches': [{**p['matches'][0], 'b': 'Bo', 'winner': 'b'}, {**p['matches'][0], 'winner': 'b'}]}).description
    assert 'Round 1: **Bo** beat Ana\nRound 1: a member beat Ana' in lost                          # the winner first, whichever side they were on
    done = embeds.tournament_post_embed({**p, 'status': 'done', 'places': ['Ana', None, None]})
    assert done.title == 'Ana wins the tournament' and 'Second' not in done.description


def test_the_bracket_picture_takes_over_from_the_list(club):
    """With it there, the words are what's being played and the last two results. Without it, more of them."""
    import embeds
    results = [{'key': f'W1-{i}', 'label': f"Winners' round {i}", 'a': 'Ana', 'b': 'Bo', 'winner': 'a', 'status': 'done'} for i in range(1, 6)]
    p = {'tournament_id': 4, 'title': 'Double elimination', 'format': 'double', 'game': 'Who said it', 'status': 'running', 'stake': 0, 'pot': 0,
         'payout': 'Winner takes all', 'seats_left': 0, 'closes_at': '2027-03-15T00:00:00+00:00', 'by': 'Ana', 'places': [None, None, None],
         'backing': {'open': False, 'total': 0, 'count': 0}, 'players': [{'name': 'Ana', 'status': 'accepted', 'seed': 1, 'place': None}],
         'matches': [*results, {'key': 'GF', 'label': 'Grand final', 'a': 'Ana', 'b': 'Cy', 'winner': None, 'status': 'open'}]}
    said = lambda e: [i for i in range(1, 6) if f"Winners' round {i}:" in e.description]
    plain, drawn = embeds.tournament_post_embed(p), embeds.tournament_post_embed({**p, 'sheet': '/api/brackets/4p-ab-cd.png'})
    assert not plain.image.url and said(plain) == [1, 2, 3, 4, 5]
    assert drawn.image.url == f'{embeds.SITE_URL}/api/brackets/4p-ab-cd.png' and said(drawn) == [4, 5] and 'Grand final: Ana and Cy, on now' in drawn.description


def test_an_invite_by_dm_works_from_there(club):
    c = start(club.ana, club.bea, club.cal)
    dm, got = Phone('bea', uid=502, guild_id=None), []

    class Bea:
        async def send(self, content=None, **k):
            got.append(k)
    dm._run(club.bot.send_tournament_invite(Bea(), 502, c))
    assert "You're invited to a tournament." in got[0]['embed'].description
    dm._run(dm._new(False, **got[0]))
    [dm.menu] = dm.channel.up
    assert dm.menu.labels == ['Accept', 'Decline', 'The bracket', 'Stop these DMs', 'My alerts'] and "You're in." in dm.press('Accept').words
    got.clear()
    dm._run(club.bot.send_tournament_invite(Bea(), 502, c))                                # answered: nothing to ask
    assert not got


# ─── Before the menus ─────────────────────────────────────────────────────────

def test_buttons_on_messages_already_up_still_work(club, kernels):
    from app import app, User
    bot, c = club.bot, start(club.ana, club.bea, club.cal, times={'e': '1'})
    with app.app_context():
        ana = User.query.filter_by(discord_user_id='501').one().id
    now = lambda it: (it.last[1] or '', it.last[2]['embed'].title, it.last[2]['embed'].description)
    who = lambda uid, name: FakeInteraction(uid, name)
    assert now(press(bot.TournamentButton, f'tour:view:{c}', who(506, 'flo')))[1] == 'Ana started a tournament'
    assert "You're in" in now(press(bot.TournamentButton, f'tour:accept:{c}', who(502, 'bea')))[0]
    assert 'Declined.' in now(press(bot.TournamentButton, f'tour:decline:{c}', who(503, 'cal')))[0]
    assert now(press(bot.TournamentButton, f'tour:back:{c}', who(505, 'eve')))[1] == 'Back a player'
    assert 'How much on **Ana**' in now(press(bot.TournamentBackSelect, f'tback:{c}', who(505, 'eve'), values=[str(ana)]))[2]
    assert '3 🍿 on Ana.' in now(press(bot.TournamentBet, f'tbet:{c}:{ana}:3', who(505, 'eve')))[0]
    assert "You're in, and it's started." in now(press(bot.TournamentButton, f'tour:join:{c}', who(504, 'dot')))[0]
    assert 'before it starts' in now(press(bot.TournamentButton, f'tour:cancel:{c}', who(501, 'ana')))[0]
    d = start(club.ana, club.bea, club.cal, times={'e': '1'})
    for uid, name in ((502, 'bea'), (503, 'cal')):
        press(bot.TournamentButton, f'tour:accept:{d}', who(uid, name))
    assert 'Started.' in now(press(bot.TournamentButton, f'tour:start:{d}', who(501, 'ana')))[0]


def test_a_roast_waits_as_long_as_the_ai_can_take(bot, monkeypatch):
    import ai
    monkeypatch.setattr(ai, 'chat', lambda *a, **k: (_ for _ in ()).throw(ai.Unavailable('no AI here')))
    Phone('bea', uid=502).open('play')                                                      # Bea's account exists
    ana = Phone('ana', uid=501).open('scout')
    waits, real = [], bot.api.post

    async def post(path, payload=None, timeout=20):
        waits.append(timeout)
        return await real(path, payload)
    monkeypatch.setattr(bot.api, 'post', post)
    ana.press('Roast Bea')
    assert waits[-1] >= 80 and 'Bea' in ana.embed.description
