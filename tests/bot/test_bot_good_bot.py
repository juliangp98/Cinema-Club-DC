"""Good bot, bad bot: what people say back to the bot, and the emoji or line it answers with (bot/good_bot.py, chat.said_back)."""
import asyncio
import time
from types import SimpleNamespace

import discord
import pytest

import good_bot
import quotes
import stub_emoji
from features import chat, stubs

US, FILMLINKD_LIKE, ANA, BEN = 4242, 777, 9201, 9202


@pytest.mark.parametrize('text, mood', [
    ('good bot', 'praise'), ('Gooooood bot!!', 'praise'), ('what a good bot', 'praise'), ('best fucking bot', 'praise'), ('this bot is so good', 'praise'),
    ('cinemabot is the best', 'praise'), ("CinemaBot's hilarious lol", 'praise'), ('bot cooked', 'praise'), ('not a bad bot', 'praise'), ("who's a good bot?", 'praise'),
    ('bad bot', 'scold'), ('baaaad bot', 'scold'), ('worst bot ever', 'scold'), ('not a good bot', 'scold'), ("this bot isn't funny", 'scold'), ('the bot sucks', 'scold'),
    ('bot is cooked', 'scold'), ('nice try bot', 'scold'), ('i love this bot', 'love'), ('i hate this bot', 'scold'),
    ('clanker', 'clanker'), ('lmao this clanker is so dumb', 'clanker'), ('good bot, thank you', 'praise')])
def test_words_that_say_who_they_are_about_count_anywhere(text, mood):
    assert good_bot.heard(text, False) == good_bot.heard(text, True) and good_bot.heard(text, False)[0] == mood


@pytest.mark.parametrize('text, mood', [
    ('nice', 'praise'), ('good one', 'praise'), ("you're the best", 'praise'), ('not bad', 'praise'), ('W', 'praise'), ('thanks', 'thanks'), ('thank you so much!', 'thanks'),
    ('thanks for the rec', 'thanks'), ('LMAOOO', 'laugh'), ('hahaha', 'laugh'), ('😂😂', 'laugh'), ('👎', 'scold'), ('you suck', 'scold'), ("that's not funny", 'scold'),
    ('shut up', 'hush'), ('who asked?', 'hush'), ('love you', 'love'), ('good night', 'night'), ('my bad', 'sorry'), ('toaster', 'clanker'), ('clankers', 'clanker')])
def test_words_that_could_be_about_anything_count_only_when_said_to_it(text, mood):
    assert good_bot.heard(text, True) == (mood, True)
    assert good_bot.heard(text, False) == (None, False)


@pytest.mark.parametrize('text', [
    'is this a good bot?', 'CinemaBot is that true', "what's on tonight", 'good bot or bad bot?', 'bot is heat good', 'thanks, what about Heat', 'great movie', 'good movies tonight', 'bad take, Heat is a masterpiece',
    'The Wild Robot is so good', 'I, Robot is a bad movie', 'bad robot made Lost', 'the iron giant is the best robot movie', 'clankers in The Clone Wars', 'mean girls', 'cool runnings',
    'sorry to bother you', 'the good the bad and the ugly', 'stop making sense', 'goodbye lenin', "don't stop", 'not a clanker', 'bad bot, wait, good bot', 'wrong', 'no', 'yes', 'ok', '🍿', '', None])
def test_film_talk_questions_and_answers_are_left_alone(text):
    assert good_bot.heard(text, True) == (None, False)


def test_more_than_that_is_for_the_chatbot_as_well():
    assert good_bot.heard('bad bot, Heat came out in 1995', True) == ('scold', False)


def test_the_emoji_mean_nothing_on_a_ticket_and_the_lines_are_quotes_it_has():
    taken = {stub_emoji.plain(e) for e in stub_emoji.OURS}
    for emoji, lines, often in good_bot.MOODS.values():
        assert emoji and not taken & {stub_emoji.plain(e) for e in emoji} and 0 <= often < .5
        assert set(lines) <= set(quotes.QUOTES)
    assert set(good_bot.STRONG) | set(good_bot.WEAK) | set(good_bot.FACES) == set(good_bot.MOODS)


@pytest.fixture
def channel(monkeypatch):
    """A channel of the club's: says(text) is what the bot did about it: an emoji, a line, 'AI' or None."""
    for held in (chat._last_bot, chat._said_back, chat._last_line, chat._chat_muted_until, chat._chat_times, chat._recent_msg, chat._channel_times,
                 chat._chat_history, chat._chat_strikes, chat._chat_nudged, chat._trigger_cooldown, chat._quiet_there):
        held.clear()
    it = SimpleNamespace(line=False, may=True, error=None)
    monkeypatch.setattr(chat, 'club_for_guild', lambda _: 1)
    monkeypatch.setattr(chat, 'client', SimpleNamespace(user=SimpleNamespace(id=US, display_name='CinemaBot')))
    monkeypatch.setattr(good_bot.random, 'random', lambda: 0 if it.line else .99)

    async def no(*_):
        return it.film
    it.film = False
    monkeypatch.setattr(stubs, 'posted', no)

    async def chime(message, counted=False):
        it.did.append('chimed')
    monkeypatch.setattr(chat, 'chime_in', chime)

    async def ai(messages, **_):
        return 'AI'
    monkeypatch.setattr(chat.llm, 'chat', ai)

    async def context(path, **_):
        return {'user': {'linked': False}, 'upcoming': []}
    monkeypatch.setattr(chat, 'api', SimpleNamespace(get=context))

    class Typing:
        async def __aenter__(self): ...
        async def __aexit__(self, *_): ...

    async def dm_club(_):
        return 1
    monkeypatch.setattr(chat, 'dm_club', dm_club)

    def says(text, to=None, by=ANA, bot=False, tags=(), webhook=None, dm=False, where=5):
        it.did = []

        async def reply(line, **_):
            it.did.append(line)

        async def add_reaction(emoji):
            if it.error:
                raise it.error
            it.did.append(emoji)
        reference = None if to is None else SimpleNamespace(resolved=SimpleNamespace(author=SimpleNamespace(id=to)) if to else None)
        asyncio.run(chat.on_message(SimpleNamespace(
            id=1, content=text, author=SimpleNamespace(id=by, bot=bot), webhook_id=webhook, attachments=[], embeds=[], reference=reference,
            mentions=[chat.client.user if t == US else SimpleNamespace(id=t, display_name='Ben') for t in tags], type=discord.MessageType.default,
            guild=None if dm else SimpleNamespace(id=900, me=SimpleNamespace(id=US)), reply=reply, add_reaction=add_reaction,
            channel=SimpleNamespace(id=where, typing=Typing, permissions_for=lambda _: SimpleNamespace(add_reactions=it.may)))))
        assert len(it.did) <= 2
        return it.did[0] if len(it.did) == 1 else it.did or None
    it.says = says
    return it


def is_(mood, did):
    return did in good_bot.MOODS[mood][0]


def test_a_reply_a_tag_and_a_dm_are_said_to_it(channel):
    assert is_('praise', channel.says('good bot', to=US, tags=[US]))                 # Discord tags whoever you reply to
    assert is_('thanks', channel.says('thanks', to=US, by=BEN))                      # unless you turn that off
    assert is_('clanker', channel.says(f'<@{US}> clanker', tags=[US]))
    assert is_('hush', channel.says('shut up', dm=True, by=BEN))


def test_said_right_after_it_speaks(channel):
    assert channel.says('good bot') == 'chimed'                                      # nobody's spoken: who's the bot?
    channel.says('Tonight', by=US, bot=True, webhook=US)
    assert is_('praise', channel.says('good bot')) and channel.says('nice') == 'chimed'
    assert channel.says('good bot', where=6) == 'chimed'                             # another channel
    channel.says('Ben watched Heat', by=FILMLINKD_LIKE, bot=True)
    assert channel.says('good bot') == 'chimed'                                      # that's the other bot's
    assert is_('praise', channel.says('cinemabot is a good bot'))                    # by name, any time


def test_not_long_after(channel):
    channel.says('Tonight', by=US, bot=True)
    chat._last_bot[5] = (True, time.monotonic() - chat.SAID_BACK_SEC - 1)
    assert channel.says('good bot') == 'chimed'


def test_said_to_somebody_else_it_stays_out_of_it(channel):
    channel.says('Tonight', by=US, bot=True)
    assert channel.says('clanker', to=BEN, tags=[BEN]) == 'chimed'
    assert channel.says(f'<@{BEN}> is a clanker', tags=[BEN]) == 'chimed'
    assert channel.says('good bot', to=FILMLINKD_LIKE) == 'chimed'
    assert channel.says('good bot', to=0) == 'chimed'                                # a reply to something that's gone


def test_the_chatbot_answers_the_rest(channel):
    emoji, answer = channel.says('bad bot, Heat came out in 1995', to=US, tags=[US])
    assert is_('scold', emoji) and answer == 'AI'
    assert channel.says('good bot. what should i see?', to=US, tags=[US], by=BEN) == 'AI'


def test_now_and_then_a_line_but_only_to_whoever_spoke_to_it(channel):
    channel.line = True
    assert channel.says('clanker', to=US) in good_bot.MOODS['clanker'][1]
    assert is_('clanker', channel.says('clanker', to=US))                            # one every two minutes
    chat._last_line.clear()
    channel.says('Tonight', by=US, bot=True)
    assert is_('clanker', channel.says('clanker'))                                   # nobody asked it


def test_four_a_minute_and_no_ai_for_the_rest(channel):
    assert [bool(channel.says('good bot', to=US, tags=[US])) for _ in range(6)] == [True] * 4 + [False] * 2
    assert is_('praise', channel.says('good bot', to=US, tags=[US], by=BEN))         # it's each person's own


def test_where_it_may_not_react_the_chatbot_answers(channel):
    channel.may = False
    assert channel.says('good bot', to=US, tags=[US]) == 'AI'
    channel.may, channel.error = True, discord.NotFound(SimpleNamespace(status=404, reason='gone'), 'gone')
    assert channel.says('good bot', to=US, tags=[US], by=BEN) is None                # they took it back


def test_a_film_somebody_saw_is_only_that(channel):
    channel.film = True
    channel.says('Tonight', by=US, bot=True)
    assert channel.says('saw Good Bot, bad bot') == 'chimed'
