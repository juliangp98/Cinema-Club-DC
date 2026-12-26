"""Challenges in Discord, as the people in one meet them: Challenge someone (and what it costs, before
it's sent), playing, a gauntlet's games, backing, rematches, the lists, the channel post, invites in a
DM, and the buttons on messages from before the menus."""
import asyncio
import json
import types

import pytest

from discord_phone import Phone, Room
from helpers import FakeInteraction, all_linked_present, in_club, items_of, press


BEA = types.SimpleNamespace(id=502, display_name='Bea', name='bea', bot=False)


def ids(view):
    return [getattr(i, 'custom_id', None) for i in items_of(view)]


def button(phone, label):
    return next(i for i in phone.menu.items if getattr(getattr(i, 'item', i), 'label', None) == label)


def right(cid, r, i):
    from app import app, db, Challenge
    with app.app_context():
        return json.loads(db.session.get(Challenge, cid).state_json)['sets'][str(r)][i]['answer']


@pytest.fixture
def club(bot):
    """Ana (501), Bea and Cal in one channel, each with an account and ten kernels to put in."""
    from app import app, db, KernelGift, Poll, User
    from features import posting
    asyncio.run(posting.load_kinds())
    room = Room()
    people = {n: Phone(n, uid=u, channel=room) for n, u in (('ana', 501), ('bea', 502), ('cal', 503))}
    for p in people.values():
        p.open('play')
    all_linked_present()
    with app.app_context():
        Poll.query.delete()
        db.session.commit()
    return types.SimpleNamespace(bot=bot, room=room, **people)


@pytest.fixture
def kernels(monkeypatch):
    """What everyone has to put in, whatever they've done."""
    import stakes
    monkeypatch.setattr(stakes, 'available', lambda user_id, group_id: 10)


def cid(phone):
    from features import menu
    name, args = menu.read(phone.at)
    assert name == 'challenge', phone.at
    return int(args['c'])


def sent(who, *people, game='who_said', tell=False, more=None, **chosen):
    """Challenge `people` from /play, as somebody would. The challenge's id."""
    who.open('play').press('Challenge someone').pick('Which game', {'who_said': 'Who said it', 'higher_lower': 'Higher or lower', 'gauntlet': 'Gauntlet', 'connect': 'Connect two films'}[game])
    if people:
        who.pick('Who, up to 3', *[p.uid for p in people])
    for says, value in chosen.items():
        who.pick({'kernels': 'Kernels each', 'closes': 'Closes'}[says], value)
    if more:
        who.press('More options').fill(**more)
    if f"Tell the channel: {'no' if tell else 'yes'}" in who.labels:
        who.press(f"Tell the channel: {'no' if tell else 'yes'}")
    return cid(who.press('Send it'))


def challenges_made():
    from app import app, Challenge
    with app.app_context():
        return Challenge.query.count()


def answer(who, c, n, wrong=0, r=0):
    return who.press('ABCD'[(right(c, r, n) + wrong) % 4])


def played(c, *people):
    """Everybody plays it: the first one gets it right."""
    for i, p in enumerate(people):
        p.open('challenge', c=c).press('Play')
        answer(p, c, 0, wrong=min(i, 1))


# ─── Challenge someone ────────────────────────────────────────────────────────

def test_one_screen_to_set_it_up(club, kernels):
    ana = club.ana.open('play').press('Challenge someone')
    assert ana.embed.title == 'Challenge someone' and 'Nobody yet.' in ana.text and ana.menu.private
    assert ana.labels == ['[Which game]', '[Who, up to 3]', '[Kernels each]', '[Closes]', 'Send it', 'More options', 'Tell the channel: yes', 'Back', 'Home']
    with pytest.raises(AssertionError, match='greyed out'):
        ana.press('Send it')                                                               # nobody to send it to yet
    ana.pick('Which game', 'Who said it').pick('Who, up to 3', 502, 503).pick('Kernels each', '5 kernels each').pick('Closes', 'Closes in an hour')
    assert ana.embed.description.startswith('Against Bea and Cal.\n\nWho said it, 5 questions. 5 kernels each.\nCloses <t:')
    assert ana.text.endswith('Sending it puts 5 of your 10 🍿 on the line.') and challenges_made() == 0
    ana.press('Send it')
    assert ana.embed.title == 'Ana challenged Bea and Cal to Who said it' and '5 🍿 each, pot 5 🍿.' in ana.text
    assert ana.words == 'Sent, and the channel knows.' and 'Play' in ana.labels and 'Call it off' in ana.labels
    [post] = club.room.up
    assert post.said['embed'].title == 'Ana challenged Bea and Cal to Who said it' and '<@' not in post.text
    assert post.labels == ['Open it', 'Back a player', 'On the site']


def test_picking_yourself_says_so(club, kernels):
    ana = club.ana.open('new').pick('Who, up to 3', 501)
    assert ana.words == "You're in it already." and 'Nobody yet.' in ana.text


def test_read_only_people_are_told_before_they_set_one_up(club):
    from features import menu, play, shared
    from app import app, db, GroupMembership, User
    with app.app_context():
        GroupMembership.query.filter_by(user_id=User.query.filter_by(discord_user_id='503').one().id, group_id=1).one().role = 'viewer'
        db.session.commit()
    shared._takes_part.clear()                                 # (remembered for a minute)
    for at in ('new', 'cup-new'):
        assert club.bot.READ_ONLY_MSG in club.cal.open(at).text and club.cal.labels == ['Back', 'Home']
    assert club.cal.type(play.play).labels == ['Quiz games', 'Challenges', 'Tournaments', 'Who to challenge', 'Closest', 'Polls', 'My kernels',
                                               'Back', 'Home', 'Play on the site']               # no Challenge someone
    for at in (('quiz', {'g': 'higher_lower'}), ('cups', {}), ('challenges', {})):
        screen = club.cal.open(at[0], **at[1])
        assert screen.words == menu.LOOK_ON and not {'Years', 'Play', 'Start a tournament', 'Challenge someone'} & set(screen.labels)
    assert menu.LOOK_ON not in club.ana.open('quiz', g='higher_lower').text and {'[How to play]', 'Play'} <= set(club.ana.labels)


def test_a_tie_opens(club, kernels):
    """Everybody's kernels came back, and the screen says so."""
    c = sent(club.ana, club.bea, more={'q': '1'}, kernels='1 kernel each')
    club.bea.open('challenge', c=c).press('Accept (1 🍿)')
    for p in (club.ana, club.bea):
        p.open('challenge', c=c).press('Play')
        answer(p, c, 0)
    assert club.ana.open('challenge', c=c).embed.title == 'Ana and Bea tied at 1, so everyone gets their kernels back'


def test_what_wont_work_is_said_before_its_sent(club, kernels):
    ana = club.ana.open('new')
    ana.pick('Who, up to 3', 502).pick('Kernels each', '@new-amount')
    ana.fill(k='four')
    assert ana.words == 'A whole number of kernels, like 4.' and 'Against Bea.' in ana.text
    ana.pick('Kernels each', 'Other amount').fill(k='7')
    assert '7 kernels each' in ana.text and ('7 kernels each', '7') in ana.options('Kernels each') and 'puts 7 of your 10' in ana.text
    ana.pick('Kernels each', 'Other amount').fill(k='11')
    assert 'The most here is 10 🍿 each.' in ana.text and button(ana, 'Send it').item.disabled
    ana.pick('Kernels each', '-').pick('Which game', 'Who said it').press('More options')
    assert [x.text for x in ana.form.children] == ['Open seats', 'Questions', 'Games in a gauntlet', 'Scores', 'Who can see it']
    ana.fill(e='6', q='3', r='1')
    assert 'Against Bea and six open seats.' in ana.text and '3 questions' in ana.text and 'Scores show as each player finishes.' in ana.text
    ana.pick('Who, up to 3', 502, 503)
    assert "That's more than 8 players." in ana.text
    ana.pick('Who, up to 3', 501)                                                          # yourself: you're in already
    assert ana.embed.description.startswith('Six open seats, for anyone in the club.')
    ana.press('More options').fill(v='1')
    assert 'Only the players can see it.' in ana.text and not any(x.startswith('Tell') for x in ana.labels)


def test_more_kernels_than_you_have(club):
    from app import app, db, Group
    with app.app_context():
        db.session.get(Group, 1).challenge_max_stake = 25
        db.session.commit()
    ana = club.ana.open('new').pick('Who, up to 3', 502).pick('Kernels each', 'Other amount').fill(k='20')
    assert ana.text.endswith('You have 10 🍿 to put in right now.')                          # what everybody starts with


def test_the_longest_one_fits_in_its_buttons(club):
    """Three people, and every choice somewhere other than where it starts."""
    from features import challenges, menu
    far = [str(2 ** 63 + n) for n in range(3)]                                             # as long as Discord's ids will get
    assert challenges.unpack(challenges.pack([*far, '-12'])) == [*far, '-12']
    at = menu.to('new', g='m', w=challenges.pack(far), k='100', c='h', q='10', n='6', e='6', r='1', v='1', t='1', i='zzzz')
    assert len(at) <= menu.LONGEST
    import quizzes
    assert set(challenges.GAME_CODES) >= {*quizzes.GAMES, 'trivia', 'random', 'gauntlet'}   # a new game needs its letter
    assert len(set(challenges.GAME_CODES.values())) == len(challenges.GAME_CODES)


def test_send_pressed_twice_makes_one(club, kernels):
    """Twice on the screen, and again once the first press has taken the screen away."""
    ana = club.ana.open('new').pick('Who, up to 3', 502).pick('Kernels each', '5 kernels each')
    before = ana.menu
    send, view = button(ana, 'Send it'), before.said['view']
    first = cid(ana.press('Send it'))
    before.said['view'] = view                                                             # as it was when they pressed the second time
    assert cid(ana._dispatch(before, send)) == first and ana.words == "That one's already on, so here it is."
    assert challenges_made() == 1 and len(club.room.up) == 1
    ana.press('Back')                                                                      # going back is setting up another one
    assert ana.at.startswith('new?') and '5 kernels each' in ana.text
    assert cid(ana.press('Send it')) != first and challenges_made() == 2
    before.said['view'] = None                                                             # "One second…": no buttons left to read
    assert cid(ana._dispatch(before, send)) == first and challenges_made() == 2


def test_a_send_that_failed_can_be_pressed_again(club, monkeypatch):
    import stakes
    ana = club.ana.open('new').pick('Who, up to 3', 502)
    monkeypatch.setattr(stakes, 'may_start', lambda *a, **k: 'Not just now.')
    ana.press('Send it')
    assert ana.words == 'Not just now.' and ana.at.startswith('new?') and challenges_made() == 0
    monkeypatch.undo()
    assert cid(ana.press('Send it')) and challenges_made() == 1


def test_only_people_in_this_server(club):
    """Being invited makes somebody a member of the club, so it's never someone from elsewhere."""
    from app import app, User
    ana = club.ana.open('new').pick('Who, up to 3', 999)
    ana.press('Send it')
    assert "isn't in this server anymore" in ana.words and challenges_made() == 0
    with app.app_context():
        assert not User.query.filter_by(discord_user_id='999').first()


def test_someone_new_gets_their_account_when_its_sent(club):
    from app import app, User
    club.room.people[504] = 'Dot'
    ana = club.ana.open('new').pick('Who, up to 3', 504)
    with app.app_context():
        assert not User.query.filter_by(discord_user_id='504').first()
    ana.press('Send it')
    assert ana.embed.title == 'Ana challenged Dot to Higher or lower'


def test_from_a_dm_it_lists_the_clubs_members(club):
    dm = Phone('ana', uid=501, guild_id=None).open('new')
    assert ('Bea', '502') in dm.options('Who, up to 3') and 'Ana' not in [x for x, _ in dm.options('Who, up to 3')]
    assert not any(x.startswith('Tell') for x in dm.labels)
    dm.pick('Who, up to 3', 'Bea', 'Cal').press('Send it')
    assert dm.embed.title == 'Ana challenged Bea and Cal to Higher or lower' and 'tell Bea and Cal yourself' in dm.words
    assert not club.room.up


def test_play_against_somebody(club):
    from features import play as p
    ana = club.ana.type(p.play, game='gauntlet', against=BEA)
    assert ana.at.startswith('new?g=m&w=') and 'Against Bea.' in ana.text and 'A gauntlet: three random games' in ana.text and challenges_made() == 0
    assert club.ana.type(p.play, against=BEA).embed.title == 'Challenge someone'
    club.ana.type(p.play, against=types.SimpleNamespace(id=501, display_name='Ana', bot=False))
    assert club.ana.also[-1].text == "You can't challenge yourself."
    club.ana.type(p.play, game='bingo', against=BEA)
    assert club.ana.also[-1].text == "You can't challenge somebody to that. There's Higher or lower, Who said it, A random game and Gauntlet."
    it = FakeInteraction(501, 'ana')
    it.namespace = types.SimpleNamespace(against=BEA)
    in_club()
    assert [c.value for c in asyncio.run(p.game_autocomplete(it, ''))] == ['higher_lower', 'who_said', 'random', 'gauntlet']


# ─── Who finds out ────────────────────────────────────────────────────────────

def posts(kind='challenge'):
    from app import app, DiscordPost
    with app.app_context():
        return DiscordPost.query.filter_by(kind=kind).count()


def test_the_person_challenged_finds_out(club):
    """Nothing pings an invitee: the channel's told unless whoever sent it says no, and then they're told who to tell."""
    from app import app, db, User, set_share_pref
    sent(club.ana, club.bea, tell=True)
    assert posts() == 1 and club.ana.words == 'Sent, and the channel knows.'
    quiet = sent(club.ana, club.bea)
    assert posts() == 1 and "It isn't in the channel, so tell Bea yourself: it's waiting in their `/play`." in club.ana.words
    club.ana.press('Post it here')                                                         # it still can be, by hand
    assert len(club.room.up) == 2 and club.room.up[-1].said['embed'].url.partition('?k=')[0].endswith(f'/challenges/{quiet}')
    sent(club.ana, club.bea, more={'v': '1'})                                              # only the players: never the channel
    assert posts() == 1 and 'tell Bea yourself' in club.ana.words and 'Post it here' not in club.ana.labels
    with app.app_context():
        set_share_pref(User.query.filter_by(discord_user_id='501').one(), 'challenge', 'never')
        db.session.commit()
    assert 'Tell the channel: no' in club.ana.open('new').labels                           # Never is where it starts
    sent(club.ana, club.bea)
    assert posts() == 1


def test_posted_by_somebody_else_it_names_who_can_be_named(club):
    from app import app, db, User, set_share_pref
    c = sent(club.ana, club.bea)
    with app.app_context():
        set_share_pref(User.query.filter_by(discord_user_id='501').one(), 'challenge', 'never')
        db.session.commit()
    club.cal.open('challenges', w='club').pick('Open one', c).press('Post it here')
    [post] = club.room.up
    assert 'Ana' not in post.text and 'Bea' in post.text and 'Cal' in post.text            # signed by whoever posted it


def test_a_channel_that_wont_have_it(club):
    club.room.closed = True
    sent(club.ana, club.bea, tell=True)
    assert "I can't post in this channel, so nobody was told." in club.ana.words and 'tell Bea yourself' in club.ana.words


def test_the_channel_post_names_and_buttons():
    import embeds
    from features import challenges
    p = {'challenge_id': 7, 'game': 'Who said it', 'kind': 'who_said', 'status': 'open', 'stake': 3, 'pot': 6,
         'seats_left': 1, 'reveal': 'sealed', 'questions': 5, 'games': 1, 'closes_at': '2027-03-15T00:00:00+00:00', 'by': 'Ana',
         'backing': {'open': True, 'total': 4, 'count': 1},
         'players': [{'name': 'Ana', 'status': 'finished', 'score': None, 'winner': False, 'net': None, 'rounds_won': None},
                     {'name': None, 'status': 'accepted', 'score': None, 'winner': False, 'net': None, 'rounds_won': None}]}
    async def render():
        return challenges.post_content(p)
    embed, view = asyncio.run(render())
    assert embed.title == 'Ana started a challenge: Who said it' and '**Ana**' in embed.description and 'A member: in' in embed.description
    assert '<@' not in embed.description and '3 🍿 each, pot 6 🍿' in embed.description
    assert ids(view)[:3] == ['chal:view:7', 'chal:join:7', 'chal:back:7']
    done = embeds.challenge_post_embed({**p, 'status': 'done', 'players': [{**p['players'][0], 'score': 4, 'winner': True, 'net': 3}]})
    assert done.title == 'Ana wins with 4 and takes the 6 🍿' and '**Ana**: 4 (+3 🍿)' in done.description


def test_an_invite_by_dm_works_from_there(club, kernels):
    c = sent(club.ana, club.bea, kernels='5 kernels each')
    dm = Phone('bea', uid=502, guild_id=None)
    got = []

    class Bea:
        async def send(self, content=None, **k):
            got.append(k)
    dm._run(club.bot.send_invite(Bea(), 502, c))
    assert "You've been challenged." in got[0]['embed'].description
    dm._run(dm._new(False, **got[0]))
    [post] = dm.channel.up
    assert post.labels == ['Accept (5 🍿)', 'Decline', 'On the site', 'Stop these DMs', 'My alerts']
    dm.menu = post
    dm.press('Accept (5 🍿)')
    assert dm.words == "You're in. Press Play when you're ready." and 'pot 10 🍿' in dm.text and 'Post it here' not in dm.labels
    dm.press('Play').press('Back')
    assert dm.at == f'challenge?c={c}'
    got.clear()
    dm._run(club.bot.send_invite(Bea(), 502, c))                                           # they've answered: nothing to ask
    assert not got


# ─── Playing ──────────────────────────────────────────────────────────────────

def test_playing_one(club):
    c = sent(club.ana, club.bea, more={'q': '2'})
    bea = club.bea.open('play').press("Ana's challenge")
    assert bea.press('Accept').words == "You're in. Press Play when you're ready."
    ana = club.ana.open('challenge', c=c).press('Play')
    assert 'Who says it in' in ana.text and "Time's up <t:" in ana.text and ana.embed.footer.text.startswith('Question 1 of 2')
    assert ana.labels == ['A', 'B', 'C', 'D', 'Back', 'Home']                              # and nothing to post
    answer(ana, c, 0)
    assert ana.embed.description.startswith('Right. +1\n') and ana.embed.footer.text.startswith('Question 2 of 2')
    answer(ana, c, 1, wrong=1)
    assert ana.words == "Not quite. You've played. The results come once everyone has." and ana.at == f'challenge?c={c}'
    assert '**Ana**: 1' in ana.text and '**Bea**, in' in ana.text
    assert '**Ana**, played' in club.bea.open('challenge', c=c).text                       # sealed, for Bea
    played(c, club.bea)
    answer(club.bea, c, 1)
    assert "And everyone has, so here it is." in club.bea.words and club.bea.embed.title == 'Bea beat Ana 2 to 1'


def test_a_double_press_answers_once_and_says_nothing(club):
    c = sent(club.ana, club.bea, more={'q': '2'})
    ana = club.ana.press('Play')
    first = ana.menu.items[right(c, 0, 0)]
    answer(ana, c, 0)
    second = [i.custom_id for i in ana.menu.items[:4]]
    ana._dispatch(ana.menu, first)                                                         # the second press
    assert ana.embed.footer.text.startswith('Question 2 of 2') and not ana.words and [i.custom_id for i in ana.menu.items[:4]] == second
    last = ana.menu.items[right(c, 0, 1)]
    answer(ana, c, 1)
    ana._dispatch(ana.menu, last)                                                          # and on the last question
    assert not ana.words and ana.at == f'challenge?c={c}' and '**Ana**: 2' in ana.text


def test_two_films_to_connect(club):
    """A pick from a list for each step, the clock, and going back; and what they scored at the end."""
    import json
    from app import app, db, Challenge, Group
    from helpers import a_ring_of_films
    a_ring_of_films()
    with app.app_context():
        db.session.get(Group, 1).puzzle_enabled = True
        db.session.commit()
    c = sent(club.ana, club.bea, game='connect', more={'q': '1'})
    ana = club.ana.open('challenge', c=c)
    assert 'Connect two films, 1 pair, the fewest people wins, then the fastest.' in ana.text
    ana.press('Play')
    with app.app_context():
        way = json.loads(db.session.get(Challenge, c).state_json)['sets']['0'][0]['way']
    says = f"Who from {way[0]['title']}?"
    assert ana.labels == [f'[{says}]', 'Go back one', 'Give up', 'Back', 'Home'] and ana.embed.footer.text.startswith('Pair 1 of 1.')
    assert '10 more people to try.' in ana.text and "Time's up <t:" in ana.text
    ana.pick(says, way[1]['name'])
    assert f"Which of {way[1]['name']}'s films?" in ana.labels[0] and '9 more people to try.' in ana.text and way[1]['name'] in ana.text and '/api/poll-sheets/u' in ana.embed.image.url
    ana.press('Go back one').pick(says, way[1]['name'])
    for n, x in enumerate(way[2:-1], 2):
        ana.pick(ana.labels[0][1:-1], x.get('name') or f"{x['title']} ({x['year']})")
    assert ana.words == "Right. +4 You've played. The results come once everyone has." and '**Ana**: 4' in ana.text
    bea = club.bea.open('challenge', c=c).press('Accept').press('Play').press('Give up')
    assert bea.words == "Not quite. You've played. And everyone has, so here it is." and bea.embed.title == 'Ana beat Bea 4 to 0'
    assert f"{way[1]['name']} → " in bea.press('Question by question').text


def test_before_or_after_in_a_challenge(club):
    c = sent(club.ana, club.bea, game='higher_lower')
    ana = club.ana.open('challenge', c=c).press('Play')
    assert [x.split()[0] for x in ana.labels[:2]] == ['Before', 'After'] and 'came out' not in ana.words
    ana.press(ana.labels[0])
    assert 'Question 2.' in ana.text or "You've played." in ana.words


def test_films_put_in_order_against_the_clock(club, monkeypatch):
    """Pressed one after another, each in the next one's address. Once time's up, what was pressed isn't for the next question."""
    from datetime import timedelta
    from app import app, db, ChallengePlayer, Group
    import trivia
    with app.app_context():
        db.session.get(Group, 1).trivia_enabled = True
        db.session.commit()
    monkeypatch.setattr(trivia, 'make_question', lambda *a, **k: {
        'kind': 'order', 'prompt': 'Put these in order, oldest first.', 'shape': 'order', 'answer': 0, 'options': ['Vertigo', 'Stalker', 'Alien', 'Heat'],
        'ref': str(k.get('recent')), 'movie_id': None, 'tmdb_id': None, 'difficulty': 'hard', 'show': None})
    ana = club.ana
    ana.open('play').press('Challenge someone').pick('Which game', 'Trivia').pick('Who, up to 3', club.bea.uid)
    c = cid(ana.press('Send it'))
    ana.press('Play')
    assert ana.embed.title == 'Trivia: put in order' and ana.labels[:6] == [*'ABCD', 'Undo', 'Submit']
    ana.press('A').press('C')
    assert '**C.** Alien (2nd)' in ana.text and "Time's up <t:" in ana.text
    ana.press('Undo').press('B').press('C')
    assert 'One' not in ana.text and 'Three placed, one to go.' in ana.text
    ana.press('D').press('Submit')
    assert 'Right. +3' in ana.text and '(1st)' not in ana.text and 'Question 2 of' in ana.text
    ana.press('A').press('B')
    with app.app_context():
        p = ChallengePlayer.query.filter_by(challenge_id=c).order_by(ChallengePlayer.id).first()
        prog = json.loads(p.progress_json)
        from datetime import datetime
        prog['shown_at'] = (datetime.fromisoformat(prog['shown_at']) - timedelta(minutes=1)).isoformat()
        p.progress_json = json.dumps(prog)
        db.session.commit()
    ana.press('C')
    assert 'Time ran out on that one.' in ana.text and '(1st)' not in ana.text and 'Question 3 of' in ana.text


def test_a_gauntlet_and_picking_its_games(club):
    c = sent(club.ana, club.bea, game='gauntlet', more={'n': '2', 'q': '3'})
    assert club.ana.embed.title == 'Ana challenged Bea to a gauntlet' and '2 games: ' in club.ana.text
    assert {v for _, v in club.ana.options('Pick the games')} == {'who_said', 'higher_lower'}
    club.ana.pick('Pick the games', 'who_said', 'higher_lower')
    assert '2 games: Who said it, Higher or lower. Most games won takes it.' in club.ana.text
    assert club.ana.press('Play').embed.footer.text.startswith('Game 1 of 2, Who said it. Question 1 of 3.')
    assert not any('Pick' in x for x in club.ana.open('challenge', c=c).labels)            # not once somebody's playing


def test_backing_happens_once(club, kernels):
    from app import app, ChallengeBet
    c = sent(club.ana, club.bea)
    cal = club.cal.open('challenges', w='club').pick('Open one', c).press('Back a player')
    cal.pick('Who do you think wins?', 'Bea')
    assert 'How much on **Bea**?' in cal.text and cal.labels[1:6] == ['1 🍿', '2 🍿', '3 🍿', '5 🍿', '10 🍿']
    bet = button(cal, '5 🍿')
    cal.press('5 🍿')
    assert cal.words == '5 🍿 on Bea.' and 'You put 5 🍿 on Bea.' in cal.text and 'Back a player' not in cal.labels
    cal._dispatch(cal.menu, bet)
    with app.app_context():
        assert [b.amount for b in ChallengeBet.query.all()] == [5]
    assert "You can't back a player" in club.ana.open('chal-back', c=c).words              # you're in it


def test_back_from_a_bet_made_off_a_post_goes_somewhere(club, kernels):
    c = sent(club.ana, club.bea)
    cal = club.cal.open('chal-back', c=c).pick('Who do you think wins?', 'Bea').press('1 🍿')
    assert cal.at == f'challenge?c={c}' and cal.words == '1 🍿 on Bea.'
    cal.press('Back')                                  # not to the bet that's made, which would only lead here again
    assert cal.at == 'challenges' and "can't back" not in (cal.words or '')


def test_a_rematch_is_told_like_the_first_and_made_once(club, kernels):
    for tell in (True, False):
        c = sent(club.ana, club.bea, tell=tell, kernels='3 kernels each', more={'q': '1'})
        club.bea.open('challenge', c=c).press('Accept (3 🍿)')
        played(c, club.ana, club.bea)
        up, made = posts(), challenges_made()
        ana, bea = club.ana.open('challenge', c=c), club.bea.open('challenge', c=c)
        assert ('A rematch goes up in the channel' in ana.text) is tell
        assert 'Double or nothing (6 🍿)' in ana.labels and ana.embed.title == 'Ana beat Bea 1 to 0 and takes the 6 🍿'
        double = button(ana, 'Double or nothing (6 🍿)')
        new = cid(ana.press('Double or nothing (6 🍿)'))
        assert new != c and '6 🍿 each' in ana.text and ('Rematch on, and the channel knows.' if tell else 'tell Bea yourself') in ana.words
        assert cid(ana._dispatch(ana.menu, double)) == new and 'already on' in ana.words
        assert cid(bea.press('Rematch (3 🍿)')) == new and 'Accept (6 🍿)' in bea.labels       # Bea's own press finds it too
        assert challenges_made() == made + 1 and posts() == up + tell
        assert 'The rematch' in club.ana.open('challenge', c=c).labels


def test_calling_it_off(club):
    c = sent(club.ana, club.bea)
    ana = club.ana.press('Call it off')
    assert ana.words == 'Called off.' and ana.embed.title == 'Called off: Who said it' and 'Nothing changed hands.' in ana.text
    assert 'Post it here' not in ana.labels
    assert "**Ana**" in club.bea.open('challenge', c=c).text


# ─── The lists ────────────────────────────────────────────────────────────────

def test_yours_and_the_clubs(club):
    assert "You aren't in any challenges." in club.cal.open('play').press('Challenges').text
    c = sent(club.ana, club.bea)
    bea = club.bea.open('play').press('Challenges')
    assert '**Who said it**: Ana and Bea. Waiting for your answer.' in bea.text and 'to put in' in bea.text
    assert bea.options('Open one') == [('Who said it: Ana and Bea', str(c))]
    assert bea.pick('Open one', c).at == f'challenge?c={c}' and bea.press('Back').at == 'challenges'
    cal = club.cal.press("The club's")
    assert '**Who said it**: Ana and Bea. Open.' in cal.text and cal.press('Challenge someone').at.startswith('new?')


def test_one_you_cant_see(club):
    c = sent(club.ana, club.bea, more={'v': '1'})
    cal = club.cal.open('challenge', c=c)
    assert cal.text == "That challenge isn't one you can see." and cal.labels == ['Back', 'Home', 'Challenges on the site'][:len(cal.labels)]


def test_challenges_off(club):
    from app import app, db, Group
    with app.app_context():
        db.session.get(Group, 1).challenges_enabled = False
        db.session.commit()
    for at in ('new', 'challenges'):
        assert club.ana.open(at).text.startswith('Challenges are off in this club.')


# ─── Before the menus ─────────────────────────────────────────────────────────

def test_buttons_on_messages_already_up_still_work(club, kernels):
    """In channels and DMs: they open the menu on the right screen, for whoever pressed."""
    bot = club.bot
    c = sent(club.ana, club.bea, more={'e': '1', 'q': '2'})
    now = lambda it: (it.last[1] or '', it.last[2]['embed'].title, it.last[2]['embed'].description)
    who = lambda uid, name: FakeInteraction(uid, name)
    assert now(press(bot.ChallengeButton, f'chal:view:{c}', who(503, 'cal')))[1] == 'Ana challenged Bea to Who said it'
    assert "You're in" in now(press(bot.ChallengeButton, f'chal:accept:{c}', who(502, 'bea')))[0]
    assert 'You have a seat' in now(press(bot.ChallengeButton, f'chal:join:{c}', who(503, 'cal')))[0]
    assert "You can't back" in now(press(bot.ChallengeButton, f'chal:back:{c}', who(503, 'cal')))[0]
    assert 'Who says it in' in now(press(bot.ChallengeButton, f'chal:play:{c}', who(501, 'ana')))[2]
    assert now(press(bot.ChallengeAnswer, f'chans:{c}:0:t0-0-1:{right(c, 0, 0)}', who(501, 'ana')))[2].startswith('Right. +1')
    assert "You've played" in now(press(bot.ChallengeAnswer, f'chans:{c}:1:{right(c, 0, 1)}', who(501, 'ana')))[0]    # an id from before turns
    assert now(press(bot.ChallengeAnswer, f'chans:{c}:1:0', who(501, 'ana')))[0]                                       # long after: why not
    d = sent(club.ana, club.bea, game='gauntlet')
    it = press(bot.ChallengeBackSelect, f'chback:{d}', who(503, 'cal'), values=['2'])
    assert it.last[2]['embed'].title == 'Back a player'
    from app import app, User
    with app.app_context():
        uid = User.query.filter_by(discord_user_id='502').one().id
    assert '3 🍿 on Bea.' in now(press(bot.ChallengeBet, f'chbet:{d}:{uid}:3', who(503, 'cal')))[0]
    assert 'Those are its games now.' in now(press(bot.ChallengeGamesSelect, f'chgames:{d}:4', who(501, 'ana'), values=['higher_lower', 'who_said']))[0]
    assert '2 games: Higher or lower, Who said it.' in club.ana.open('challenge', c=d).text
    assert 'Called off.' in now(press(bot.ChallengeButton, f'chal:cancel:{d}', who(501, 'ana')))[0]


def test_a_refusal_is_in_words_not_codes(club):
    it = press(club.bot.ChallengeButton, 'chal:play:1', FakeInteraction(599, 'zed', guild_id=555))  # no account, no club here
    said = it.last[1] or it.last[2]['embed'].description
    assert said and '_' not in said.replace('`', '') and ' ' in said
    it = press(club.bot.ChallengeButton, 'chal:accept:4040', FakeInteraction(501, 'ana'))
    assert it.last[2]['embed'].description == "That challenge isn't one you can see."


def test_time_ran_out_is_said_on_the_next_question():
    import embeds
    assert embeds.said_last({'right': False, 'timeout': True}) == 'Time ran out on that one.'
    assert embeds.said_last({'right': True, 'points': 3, 'paid': 3}) == 'Right. +3'
    assert embeds.said_last({'right': True, 'paid': 1}) == 'Right. +1 🍿' and embeds.said_last(None) == ''


# ─── What was asked ───────────────────────────────────────────────────────────

def test_a_decided_one_question_by_question(club, kernels):
    """The right answer and who got it, for its players; and the card anyone in the club can post, with nobody's wrong answers."""
    c = sent(club.ana, club.bea, more={'q': '1'})
    assert 'Question by question' not in club.ana.labels                                    # not while it's on
    club.bea.open('challenge', c=c).press('Accept')
    played(c, club.ana, club.bea)
    ana = club.ana.open('challenge', c=c).press('Question by question')
    assert ana.menu.private and ana.embed.title == 'Ana beat Bea 1 to 0'
    first, = ana.embed.description.split('\n')
    assert first.startswith('1. “') and first.endswith('. Ana') and '**' in first
    assert [x for x in ana.labels if x.startswith(('Rematch', 'Back', 'Home'))] == ['Rematch', 'Back', 'Home']
    up = len(club.room.up)
    ana.press('Post it here')
    card = club.room.up[-1]
    assert len(club.room.up) == up + 1 and card.said['embed'].description == first and '<@' not in card.text
    assert club.cal.open('chal-asked', c=c).embed.title == 'Ana beat Bea 1 to 0'             # the club can see it
    assert cid(club.ana.open('chal-asked', c=sent(club.ana, club.cal, more={'q': '1'})))    # not decided: how it stands


def test_what_was_asked_with_names_left_out_and_several_games():
    import play_embeds
    q = lambda n, right, what=None: {'what': what, 'prompt': f'Line {n}', 'answer': f'Film {n}', 'right': right,
                                     'picture': {'title': f'Film {n}', 'poster_url': 'https://image.tmdb.org/t/p/w500/x.jpg' if n == 2 else None}}
    p = {'challenge_id': 7, 'players': [], 'results': [
        {'kind': 'who_said', 'label': 'Who said it', 'winners': ['Ana', None], 'questions': [q(1, ['Ana', None, None]), q(2, [])]},
        {'kind': 'trivia', 'label': 'Trivia', 'winners': [None], 'questions': [q(3, [None], 'Put in order')]}]}
    embed = play_embeds.asked_embed(p, 'Ana wins', posted=True)
    assert embed.description.split('\n') == ['**Game 1, Who said it**: Ana and one more', '1. Line 1: **Film 1**. Ana and two more',
                                             '2. Line 2: **Film 2**. Nobody', '', '**Game 2, Trivia**: 1 member', '1. Put in order: **Film 3**. 1 member']
    assert embed.thumbnail.url.endswith('/x.jpg')


def test_one_that_was_turned_down_says_so(club):
    c = sent(club.ana, club.bea)
    club.bea.open('challenge', c=c).press('Decline')
    ana = club.ana.open('challenge', c=c)
    assert ana.embed.title == 'Declined: Who said it' and 'Nothing changed hands.' in ana.text


@pytest.mark.parametrize('why, said', [(['You are dead even at 0–0.', "They've got 20 🍿 more than you: a bigger pot is on the table."], 0),
                                       (['You are dead even at 0–0.'], 1)])
def test_scouting_says_who_has_more_once(bot, why, said):
    import play_embeds
    text = play_embeds.scout_embed({'stats': {'club': []}, 'picks': [
        {'user': {'name': 'Bea'}, 'tag': {'label': 'Even'}, 'why': why, 'kernels': {'them': 30, 'you': 10}}]}).description
    assert text.count('30 🍿 to your 10.') == said


def test_switched_off_with_one_still_going(club):
    """It's in the lists, to finish, with nothing about starting another; and once it's over they only say it's off."""
    from app import app, db, Challenge, Group
    c = sent(club.ana, club.bea)
    with app.app_context():
        db.session.get(Group, 1).challenges_enabled = False
        db.session.commit()
    hub = club.bea.open('play')
    assert 'Challenges' in hub.labels and 'Challenge someone' not in hub.labels and any("Ana's challenge" in x for x in hub.labels)
    bea = club.bea.open('challenges')
    assert 'can still be finished' in bea.words and 'Challenge someone' not in bea.labels
    assert cid(bea.pick('Open one', str(c))) == c and 'Accept' in ' '.join(club.bea.labels)
    with app.app_context():
        db.session.get(Challenge, c).status = 'cancelled'
        db.session.commit()
    assert 'Challenges are off in this club' in club.bea.open('challenges').words + club.bea.text
