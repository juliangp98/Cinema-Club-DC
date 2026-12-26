"""@CinemaBot asked what somebody has seen: what the AI is sent, in the club's channel and in a DM. (The lines themselves:
tests/backend/test_chat_stats.py.)"""
import asyncio
import json
from datetime import timedelta
from types import SimpleNamespace

import discord
import pytest

from helpers import patch_bot_api
from news_club import NOON, c, clock, saw  # noqa: F401 — fixtures


def told_and_rated(c, who, title, *stars, posted=True):
    """They saw it in May, and again this week: in Filmlinkd's posts, or only in their diary."""
    from app import app, db, Stub, StubPost
    with app.app_context():
        for day, n in zip((-40, -4), stars):
            on = (NOON + timedelta(days=day)).date()
            s = Stub(user_id=c[who], title=title, title_key=title.lower(), year=1995, seen_on=on, logged_on=on, place='home', rating=n, source='post' if posted else 'letterboxd')
            db.session.add(s)
            db.session.flush()
            if posted:
                db.session.add(StubPost(message_id=f'r{s.id}', group_id=1, stub_id=s.id, username=who.lower(), read_json=json.dumps({'rating': n})))
        db.session.commit()


@pytest.fixture
def ask(c, clock, monkeypatch):  # noqa: F811
    """Ana says something to the bot; what the AI gets: {system, said}."""
    from features import chat, shared, stubs
    patch_bot_api()
    monkeypatch.setattr(shared, '_servers', {900: {'group_id': 1, 'channel_id': 77, 'home': True}})
    monkeypatch.setattr(shared.client, '_connection', SimpleNamespace(user=SimpleNamespace(id=1)))
    sent = []

    async def ai(messages, max_tokens=300):
        sent.append(messages)
        return 'twice, and you liked it more the second time'

    async def no(message):
        return False

    async def dm_club(uid, carried=None):
        return 1
    monkeypatch.setattr(chat.llm, 'chat', ai)
    monkeypatch.setattr(stubs, 'posted', no)
    monkeypatch.setattr(chat, 'dm_club', dm_club)
    for kept in (chat._chat_history, chat._chat_times, chat._channel_times, chat._recent_msg):
        kept.clear()

    class Typing:
        async def __aenter__(self): ...
        async def __aexit__(self, *a): ...

    def says(text, dm=False, mentions=(), called=True):
        replies = []

        async def reply(line, **kw):
            replies.append(line)
        chat._chat_times.clear(), chat._recent_msg.clear(), chat._channel_times.clear()
        where = SimpleNamespace(id=78 if dm else 77, typing=Typing)
        asyncio.run(chat.on_message(SimpleNamespace(
            id=len(sent), content=f'@CinemaBot {text}' if called else text, channel=where, guild=None if dm else SimpleNamespace(id=900), author=SimpleNamespace(id=71, bot=False), webhook_id=None,
            mentions=list(mentions), attachments=[], embeds=[], type=discord.MessageType.default, reply=reply)))
        assert replies == ['twice, and you liked it more the second time']
        return SimpleNamespace(system=sent[-1][0]['content'], said=sent[-1][-1]['content'], all=str(sent[-1]))
    return says


def test_the_numbers_go_with_the_question_and_nothing_else_does(ask, c):
    saw(c, 'Ana', 6, theatre='afi')
    told_and_rated(c, 'Ana', 'Heat', 3, 4.5)
    asked, chat = ask('what did I think of Heat?'), ask('what should I see this weekend')
    assert 'What they asked about, all true, and all you know of it:\n- Heat (1995), when Ana saw it: May 9 (3 stars), June 14 (4½ stars).' in asked.system
    assert 'the only true numbers' in asked.system and "say you don't know" in asked.system and 'Do NOT volunteer' in asked.system
    assert 'all true, and all you know' not in chat.system and 'Heat (1995)' not in chat.system
    extra = len(asked.system.split('REFERENCE ONLY')[1].split()) - len(chat.system.split('REFERENCE ONLY')[1].split())
    assert extra < 170


def test_a_channel_and_a_dm(ask, c):
    told_and_rated(c, 'Ana', 'Heat', 3, 4.5, posted=False)
    assert 'Heat (1995)' not in ask('what did I think of Heat?').system
    assert 'when Ana saw it: May 9 (3 stars), June 14 (4½ stars)' in ask('what did I think of Heat?', dm=True).system


def test_nobody_is_sent_as_a_number(ask, c):
    saw(c, 'Bo', 3)
    asked = ask('how many has <@72> seen? and <@!999>', mentions=[SimpleNamespace(id=72, display_name='Bo')])
    assert asked.said == 'how many has Bo seen? and someone' and 'Bo: three films this year' in asked.system
    assert '<@' not in asked.all and 'news.test' not in asked.all


def test_theres_less_of_whats_on_with_it(ask):
    """It costs about what any other message does."""
    from features.chat import format_context
    shows = [{'title': f'T{i}', 'theatre': 'AFI', 'date': 'Fri', 'time': '7'} for i in range(20)]
    picks = {'films': [{'title': f'T{i}', 'when': 'Fri', 'theatre': 'AFI'} for i in range(10)], 'label': 'x', 'total': 10}
    lines = lambda **ctx: sum(line.startswith('- T') for line in format_context({'user': {'linked': True, 'name': 'Ana'}, 'upcoming': shows, **ctx}).split('\n'))
    assert (lines(), lines(seen=['x']), lines(picks=picks), lines(picks=picks, seen=['x'])) == (12, 3, 10, 3)


def test_the_lines_are_never_pasted_back():
    from features.chat import _sanitize_reply
    assert _sanitize_reply('6 films. What they asked about, all true, and all you know of it:\n- Ana: 6') == '6 films.'


def test_a_dm_needs_no_name(ask, c):
    """There's nobody else to be talking to. In a channel it still waits to be called."""
    from features import chat
    told_and_rated(c, 'Ana', 'Heat', 3, 4.5)
    asked = ask('what did I think of Heat?', dm=True, called=False)
    assert 'when Ana saw it' in asked.system and asked.said == 'what did I think of Heat'
    line = lambda text, guild=None, kind=discord.MessageType.default: SimpleNamespace(content=text, guild=guild, mentions=[], type=kind)
    assert not chat.meant_for_it(line('what did I think of Heat?', guild=object()))
    assert not chat.meant_for_it(line('  ')) and not chat.meant_for_it(line('Ana pinned a message', kind=discord.MessageType.pins_add))


def test_and_the_next_film_is_looked_up_with_the_question_before(ask, c):
    """"What did I think of Heat?", "and Ronin?": the second says nothing by itself."""
    from features import chat
    told_and_rated(c, 'Ana', 'Heat', 3, 4.5)
    told_and_rated(c, 'Ana', 'Ronin', 2, 4)
    ask('what did I think of Heat?')
    assert 'Ronin (1995), when Ana saw it' in ask('and Ronin?').system
    chat._chat_history.clear()
    assert 'when Ana saw it' not in ask('and Ronin?').system                                    # (nothing before it to go with)
