"""@CinemaBot asked how something works: it answers from the Help guide, in its own words, with a button for the place and a link to the
topic; in the guide's words when there's no AI, or when the AI says something that isn't in there. And every way it sends somebody
("/play, then Bingo card") is one they can press. Which questions count: tests/backend/test_help_chat.py."""
import asyncio
import re
from types import SimpleNamespace as NS

import discord
import pytest

from all_buttons import in_server, open_club
from discord_phone import Post, Room
from full_club import GUILD, PEOPLE, STRANGER, told
from test_bot_strangers import message

WILHELMINA, ORSOLYA = PEOPLE['Wilhelmina'][0], PEOPLE['Orsolya'][0]
US = 4242


@pytest.fixture
def club(monkeypatch):
    """The made-up club. `says`: what the AI answers next, or an error; `ask(…)`: somebody types it, and what they get back."""
    from features import chat, shared
    i = open_club(monkeypatch)
    i.answer, i.sent = "three in a row on a 3x3 card, that's 5 kernels", []
    i.room = Room(901, guild_id=GUILD)

    async def ai(messages, max_tokens=300, **how):
        i.sent.append((messages, how))
        said = i.answer.pop(0) if isinstance(i.answer, list) else i.answer
        if isinstance(said, Exception):
            raise said
        return said
    monkeypatch.setattr(chat.llm, 'chat', ai)
    for memory in (chat._chat_history, chat._recent_msg, chat._chat_times, chat._channel_times, chat._explained, chat._last_topic, chat._last_bot, chat._chat_strikes,
                   chat._chat_nudged, chat._chat_muted_until):
        memory.clear()

    def ask(text, uid=WILHELMINA, dm=False, to=None, patient=True):
        if patient:
            for memory in (chat._chat_times, chat._recent_msg, chat._channel_times, shared._dm_clubs):
                memory.clear()
        room = Room(77, guild_id=None) if dm else i.room
        m = message(room, uid, text if dm else f'@CinemaBot {text}', None if dm else NS(id=GUILD, me=NS(id=US), get_member=lambda _: None))
        m.reference, m.under = to and NS(resolved=to), []

        async def reply(words=None, view=None, **_):
            m.said.append(words)
            m.under.append(Post(room, False, content=words, view=view))
        m.reply = reply
        shared._club.set(shared._UNSET)
        asyncio.run(chat.on_message(m))
        assert len(m.said) <= 1
        return NS(text=m.said[0] if m.said else None, post=m.under[0] if m.under else None)
    i.ask = ask
    return i


def ours(**embed):
    """A post of the bot's own."""
    return NS(author=NS(id=US), content='', embeds=[discord.Embed(**embed)])


def test_how_does_bingo_work(club):
    got = club.ask('how does bingo work?')
    assert got.text.startswith(club.answer) and got.text.endswith('-# more: [How does repertory bingo work?](<https://cinemaclubdc.com/help#bingo>)')
    [(messages, how)] = club.sent
    assert [m['role'] for m in messages] == ['system', 'user'] and messages[1]['content'] == 'how does bingo work' and how == {'temperature': .6}
    system = messages[0]['content']
    assert 'three in a row is a line' in system and "It's in /play, then Bingo card" in system
    assert len(system) < 4000 and not told(system)                                  # a third of what a film costs, and nobody's in it
    assert got.post.labels == ['Bingo card']
    phone = in_server(WILHELMINA)
    phone.press('Bingo card', on=got.post)
    assert phone.menu.private and phone.at.startswith('bingo') and phone.embed.title.startswith('Bingo')


def test_a_film_is_still_a_film(club):
    club.answer = 'dreams, all the way down'
    got = club.ask('how does inception work?')
    assert got.text == club.answer and got.post.said['view'] is None and "What's playing" in club.sent[0][0][0]['content']


@pytest.mark.parametrize('wrong', ['just type /bingo and it starts', "you get 50 kernels for a line", 'a line is +12', '', RuntimeError('down')])
def test_what_isnt_in_the_guide_isnt_said(club, wrong):
    """A command there isn't, a number of kernels that's not in there, nothing, or no AI at all: the guide's own words."""
    club.answer = wrong
    got = club.ask('how does bingo work?')
    assert got.text.startswith("it's a 3×3 card") and 'help#bingo' in got.text and got.post.labels == ['Bingo card']


def test_out_of_ai_for_the_day(club):
    from features import chat
    club.answer = chat.llm.RateLimited(600)
    assert club.ask('how do i get kernels').text.startswith("kernels are the club's points")
    assert 'brain juice' in club.ask('is heat any good').text                          # (a film has to wait)


def test_links_and_labels_are_tidied():
    import how_to
    how = {'topics': [{'id': 'bingo', 'q': 'q', 'a': 'a line is +5'}], 'said': 's', 'off': None}
    ok = lambda said: how_to.checked(said, how, {'play'})
    assert ok('SHORT: a line is [5 kernels](https://evil.test), see https://evil.test/x in /play') == 'a line is 5 kernels, see in /play'
    assert ok('and/or 9/10, w/e') == 'and/or 9/10, w/e' and ok('/nothing here') is None and ok('6 kernels') is None and ok('5 more kernels')
    assert how_to.checked('7 kernels', {**how, 'said': 'that is 7 kernels'}, {'play'})


def test_the_same_question_is_free_for_a_day(club):
    first = club.ask('how does bingo work?').text
    club.answer = 'something else'
    assert club.ask('How does BINGO work', uid=ORSOLYA).text == first and len(club.sent) == 1
    assert club.ask('explain bingo').text.startswith('something else')


def test_it_goes_back_to_talking(club):
    """The day it got stuck: a post about trivia, a help answer, and then only talk. No help in any of it, nor in what the AI's told was said before."""
    from features import chat
    asyncio.run(chat.on_message(NS(author=NS(id=US, bot=True), webhook_id=None, content='', channel=club.room, attachments=[],
                                   embeds=[discord.Embed(title='Question of the day: odd one out', url='https://cinemaclubdc.com/play/trivia')])))
    assert 'help#trivia' in club.ask('how does this work?').text
    club.sent.clear()
    club.answer = 'heat, obviously'
    for said in ('answer my question', "what's your favorite movie", 'why are you like this', 'you fucking suck at this'):
        got = club.ask(said)
        assert got.text.startswith('heat, obviously') and '/help' not in got.text and got.post.said['view'] is None, said
    talk = [m['content'] for messages, _ in club.sent for m in messages if m['role'] != 'system']
    assert 'answer my question' in talk and not any('how does this work' in x or '3x3' in x for x in talk)
    assert all('You are CinemaBot, a member of' in messages[0]['content'] for messages, _ in club.sent)


def test_the_ai_can_leave_help_and_never_start_it(club):
    club.answer = ['[[TALK]]', 'because they have no taste']
    got = club.ask('how do i find out why ben plays trivia so badly')
    assert got.text == 'because they have no taste' and got.post.said['view'] is None and len(club.sent) == 2
    assert 'You are CinemaBot, a member of' in club.sent[1][0][0]['content'] and '[[TALK]]' not in club.sent[1][0][0]['content']
    assert not any('[[' in m['content'] for m in club.sent[1][0])                           # it has no way in from there


def test_how_does_this_work_under_a_post(club):
    from features import chat
    post = ours(title="December's bingo card", url='https://cinemaclubdc.com/play/bingo')
    assert 'help#bingo' in club.ask('how does this work?', to=post).text
    chat._last_topic.clear()
    assert 'help#bot' in club.ask('how does this work?').text                             # nothing it could mean but us
    chat._last_topic.clear()
    asyncio.run(chat.on_message(NS(author=NS(id=US, bot=True), webhook_id=None, content='', embeds=post.embeds, channel=club.room, attachments=[])))
    assert 'help#bingo' in club.ask('how does this work?').text                           # said soon after it, without a reply
    assert 'help#bingo' in club.ask('and what do i win?').text                            # and after it's explained it
    asyncio.run(chat.on_message(NS(author=NS(id=US, bot=True), webhook_id=None, content='heat, obviously', embeds=[], channel=club.room, attachments=[])))
    assert 'help#bingo' not in club.ask('what is this').text                              # it's said something else since
    somebody = NS(author=NS(id=WILHELMINA), content='bingo is my favorite', embeds=[])
    assert 'help#bingo' not in club.ask('what is this', to=somebody).text


def test_which_post_is_about_what():
    import how_to
    of = lambda text='', **embed: how_to.topic_of(NS(content=text, embeds=[discord.Embed(**embed)] if embed else []))
    page = 'https://cinemaclubdc.com'
    assert of(title='Question of the day', url=f'{page}/play/trivia') == 'trivia' and of(title='Best Picture', url=f'{page}/polls/3') == 'polls'
    assert of(title='The leaderboard', url=f'{page}/club?tab=leaderboard') == 'leaderboard' and of(title='x', url=f'{page}/club?tab=leaderboard&of=films') == 'film-ranking'
    assert of(description='Ana just saw film number 25 this year.') == 'milestones' and of(title='This week at the movies: Us') == 'monday-digest'
    assert of('three in a row\n-# more: [How does repertory bingo work?](<https://cinemaclubdc.com/help#bingo>)') == 'bingo'
    assert of(title='Heat', url=f'{page}/films/3') is None and of('i mean heat is fine') is None


def test_asking_a_lot_at_once(club):
    """A third question in a minute isn't told to pipe down: it gets the guide's words, without the AI."""
    for q in ('how does bingo work?', 'how do polls work?'):
        club.ask(q, patient=False)
        from features import chat
        chat._chat_times[str(WILHELMINA)] = type(chat._chat_times[str(WILHELMINA)])(t - 5 for t in chat._chat_times[str(WILHELMINA)])
    got = club.ask('how do i get kernels', patient=False)
    assert got.text.startswith("kernels are the club's points") and len(club.sent) == 2


def test_a_game_the_club_turned_off(club):
    from app import Group, app, db
    with app.app_context():
        db.session.get(Group, 1).bingo_enabled = False
        db.session.commit()
    club.answer = RuntimeError('down')
    got = club.ask('how does bingo work?')
    assert got.text.startswith('Bingo: turned off in this club right now. An organizer can change that') and got.post.said['view'] is None


def test_in_a_dm(club):
    got = club.ask('how does bingo work?', dm=True)
    assert got.text.startswith(club.answer) and got.post.items[0].item.custom_id == 'mo:1:bingo'      # says which club it's for


def test_somebody_in_no_club_may_ask_too(club):
    """The guide's words, and nothing of the AI's or the club's."""
    from features.shared import NO_CLUB_MSG
    got = club.ask('how does bingo work?', uid=STRANGER, dm=True)
    assert got.text.startswith("it's a 3×3 card") and got.post.said['view'] is None and club.sent == []
    assert club.ask('is heat any good', uid=STRANGER, dm=True).text == NO_CLUB_MSG


# ─── The ways it sends them ───────────────────────────────────────────────────

def follow(phone, way):
    """Type the command, then press each button in turn (one that's named for more than it says: by how it starts)."""
    from features import shared
    command, *buttons = way
    phone.type(next(c for c in shared.client.tree.get_commands() if c.name == command[1:]))
    for says in buttons:
        label = next((x for x in phone.labels if x == says or x.startswith(f'{says} ')), None)
        assert label, f'{way}: no {says!r} among {phone.labels}'
        item = next(x for x in phone.menu.items if getattr(getattr(x, 'item', x), 'label', None) == label)
        if getattr(getattr(item, 'item', item), 'url', None):
            return
        phone.press(label)


def test_every_way_leads_there(club):
    import how_to
    from features import menu
    for place, way in how_to.WAYS.items():
        assert isinstance(menu._places[place], menu.Screen), place
        phone = in_server(ORSOLYA, manages=True)
        follow(phone, way)
        assert phone.at.partition('?')[0] == place, (way, phone.at)


def test_every_topic_with_a_place_is_in_the_guide(club):
    import help_ai
    import how_to
    topics = help_ai.guide()['topics']
    assert set(how_to.PLACE) <= set(topics) and {t for _, t in how_to.POSTS} <= set(topics) and set(how_to.ALONE) == {p for p, way in how_to.WAYS.items() if len(way) == 1}


def test_the_ways_in_the_short_answers_are_there_too(club):
    """"/club, Members, Invite someone": each `says` in help.json, pressed by an organizer or admin."""
    import help_ai
    from features import shared
    commands, pressed = {c.name for c in shared.client.tree.get_commands()}, 0
    for tid, t in help_ai.guide()['topics'].items():
        for command, rest in re.findall(r'(?<![\w/])/([a-z]+)((?:, (?:Films, ranked|[A-Z][^,.:]*))*)', t.get('says') or ''):
            assert command in commands, (tid, command)
            buttons = re.findall(r', (Films, ranked|[A-Z][^,.:]*)', rest)
            way = [f'/{command}', *(re.split(r' (?:has|and|is|if|to|that) ', b)[0] for b in buttons)]
            follow(in_server(ORSOLYA, manages=True), way)
            pressed += len(way) > 1
    assert pressed > 25
