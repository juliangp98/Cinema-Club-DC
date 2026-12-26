"""Quotes, under /club: a line at random, find, add, fix, and take one off, over the seeded
list of built-in ones. Where a line's from is only for whoever's looking."""
import asyncio
import re
from collections import Counter
from types import SimpleNamespace

import discord
import pytest

from discord_phone import Phone
from helpers import in_club, patch_bot_api, setup_db
from features import chat      # the bot, by feature (bot.py gathers the public names)

ALIEN = 'In space, no one can hear you scream.'


def run(coro):
    return asyncio.run(coro)


def ana(**k):
    return Phone('Ana', uid=9201, **k)


def ben(**k):
    return Phone('Ben', uid=9202, **k)


def mod(**k):
    return Phone('Mod', uid=9203, manages=True, **k)


@pytest.fixture
def bot():
    from helpers import H, client
    setup_db()
    from features import posting
    client().post('/api/internal/servers/hello', headers=H, json={'home': {'guild_id': '900', 'channel_id': '1'}})
    b = patch_bot_api()
    run(posting.load_kinds())
    return b


@pytest.fixture
def seeded(bot):
    run(bot.seed_quotes())
    return bot


def rows(bot):
    return run(bot.api.get('/api/internal/quotes', group_id=1, public='1'))


def can_come_up():
    """What it picks from, in the club's channel."""
    in_club()
    return {q['text'] for q in run(chat.all_quotes())}


def id_of(bot, text):
    return next(r['id'] for r in rows(bot) if r['text'] == text)


def added(phone, text='  Mein Führer! I can walk!  ', movie='Dr. Strangelove', character='Dr. Strangelove'):
    """They add one; what they see then."""
    return phone.open('quotes', show='me').press('Add one').fill(text=text, movie=movie, character=character)


def test_seeding_the_built_in_quotes(bot):
    assert run(bot.random_quote()) in bot.quotes.QUOTES                       # before seeding: the built-in list
    run(bot.seed_quotes())
    assert len(rows(bot)) == 303
    alien = next(r for r in rows(bot) if r['text'] == ALIEN)
    assert alien['movie'] == 'Alien' and alien['character'] == 'tagline'      # sources kept
    run(bot.seed_quotes())
    assert len(rows(bot)) == 303                                              # again: no-op


def test_a_line_goes_in_the_channel_on_its_own(seeded):
    """The club's choice for quotes is the channel: the line, and nothing about where it's from."""
    a = ana().type(seeded.club_cmd, page=type('C', (), {'value': 'quotes'}))
    [post] = a.channel.up
    line = post.said['content'].removesuffix('\n-# From Ana')
    q = next(r for r in rows(seeded) if r['text'] == line)
    assert post.said['embed'] is None and post.labels == [] and a.at == f"quotes?i={q['id']}"
    assert a.embed.description == line and q['movie'] in a.embed.footer.text                          # she sees the film
    first, seen = a.at, set()
    for _ in range(4):
        seen.add(a.press('Another').at)
    assert seen - {first} and len(a.channel.up) == 1                                                  # looking for one posts nothing
    if a.at != first:                                                                                 # (it's random: that one's up already)
        a.press('Post it here')
        assert len(a.channel.up) == 2


def test_a_very_long_line_goes_up_whole(seeded):
    a = added(ana(), text='x' * 2000, character='').press('Post it here')
    assert a.channel.up[0].said['embed'].description == 'x' * 2000 and 'Strangelove' not in a.channel.up[0].text


def test_the_built_in_list_when_the_site_is_down(seeded, monkeypatch):
    async def down(path, **k):
        raise ConnectionError('down')
    monkeypatch.setattr(seeded.api, 'get', down)
    a = ana().open('quotes', show='channel')
    assert a.embed.description in seeded.quotes.QUOTES
    assert a.channel.up == [] and "I couldn't post that here" in a.words                              # it can't ask whether she may post
    assert 'Fix this one' not in a.labels


def test_adding_a_quote(seeded):
    a = ana().open('quotes', show='me').press('Add one')
    need = {b.component.custom_id: b.component.required for b in a.form.children}
    assert need == {'text': True, 'movie': True, 'character': False}
    a.fill(text='  Mein Führer! I can walk!  ', movie='Dr. Strangelove', character='Dr. Strangelove')
    assert a.words == 'Added.' and a.embed.description == 'Mein Führer! I can walk!'                 # trimmed
    assert a.embed.footer.text == 'Dr. Strangelove, Dr. Strangelove. Ana added it.' and a.channel.up == []
    assert 'Mein Führer! I can walk!' in can_come_up()                 # it can come up from now on


def test_the_same_line_twice_and_strangers(seeded):
    added(ana())
    assert added(ben(), text='mein führer! I CAN WALK!').words == "That line's in the list already."   # any capitalization
    from features import shared
    a = Phone('Stranger', uid=9300, guild_id=None).open('quotes')                                     # a DM: the club's are the club's
    assert a.text == shared.NO_CLUB_MSG and a.labels == ['Back', 'Home']


def test_anyone_can_fix_one(seeded):
    i = added(ana()).at.partition('i=')[2]
    b = ben().open('quotes', show='me', i=i).press('Fix this one')
    assert {x.component.custom_id: x.component.default for x in b.form.children} == {
        'text': 'Mein Führer! I can walk!', 'movie': 'Dr. Strangelove', 'character': 'Dr. Strangelove'}
    b.fill(movie='Dr. Strangelove or: How I Learned to Stop Worrying and Love the Bomb')
    assert b.words == 'Saved.' and 'Learned to Stop Worrying' in b.embed.footer.text and b.at == f'quotes?i={i}'


def test_finding_quotes(seeded):
    added(ana())
    b = ben().open('quotes', show='me').press('Find').fill(q='gin joints')
    assert 'gin joints' in b.embed.description and 'Casablanca' in b.embed.description               # the line
    b.press('Search again').fill(q='Jaws')
    assert "You're gonna need a bigger boat." in b.embed.description                                   # the film
    b.pick('Pick one', id_of(seeded, "You're gonna need a bigger boat."))
    assert b.embed.footer.text.startswith('Jaws') and b.press('Back').embed.title == 'Quotes with “Jaws”'
    b.press('Search again').fill(q='zzzz-nothing')
    assert b.embed.description.startswith('None.') and not [x for x in b.labels if x.startswith('[')]
    b.press('Search again').fill(q='')
    assert b.embed.title == 'The newest quotes' and b.options('Pick one')[0][0] == 'Mein Führer! I can walk!' and len(b.options('Pick one')) == 25
    assert 'There are more' in b.embed.footer.text


def test_who_can_take_a_quote_off(seeded):
    i, alien = added(ana()).at.partition('i=')[2], id_of(seeded, ALIEN)
    b = ben().open('quotes', show='me', i=i)
    assert 'Take it off the list' not in b.labels
    b.open('quote-off', i=i).press('Take it off the list')                                           # and the backend says so too
    assert b.words == 'Only Ana or a server admin can take that one off.\nTake this one off the list?'
    b.open('quote-off', i=alien).press('Take it off the list')
    assert 'Only the original list or a server admin' in b.words
    a = ana().open('quotes', show='me', i=i).press('Take it off the list')                           # your own, once you've said so twice
    assert a.words == 'Take this one off the list?' and a.press('Back').at == f'quotes?i={i}'
    a.press('Take it off the list').press('Take it off the list')
    assert a.words == "It's off the list. Here's another." and a.at != f'quotes?i={i}' and a.at.startswith('quotes?i=')
    m = mod().open('quotes', show='me', i=alien).press('Take it off the list').press('Take it off the list')      # admins: any
    assert "It's off the list" in m.words
    assert "isn't in the list anymore" in m.open('quotes', show='me', i=alien).text
    left = rows(seeded)
    assert len(left) == 302 and all(str(r['id']) not in (i, str(alien)) for r in left)
    assert ALIEN not in can_come_up()                                  # it doesn't come up anymore


def test_the_classics_are_looked_after_in_the_home_server(seeded):
    """Another club's server sees them, without the buttons; pressed all the same, it says where."""
    from app import app, db, DiscordServer, Group
    from features import shared
    with app.app_context():
        g = Group(name='Film Friends', slug='film-friends', is_public=False)
        db.session.add(g)
        db.session.flush()
        db.session.add(DiscordServer(guild_id='901', name='Friends', group_id=g.id, channel_id='5'))
        db.session.commit()
    run(shared.refresh_servers())
    alien = id_of(seeded, ALIEN)
    m = mod(guild_id=901).open('quotes', show='me', i=alien)
    assert m.embed.description == ALIEN and not {'Fix this one', 'Take it off the list'} & set(m.labels)
    assert "one of the classic quotes" in m.open('quote-off', i=alien).press('Take it off the list').words


def test_fixing_a_quote_when_the_site_is_slow(seeded, monkeypatch):
    """The form has to open within Discord's 3 seconds, or they're told privately."""
    from features import menu
    a = ana().open('quotes', show='me', i=id_of(seeded, ALIEN))

    async def slow(*k, **kw):
        await asyncio.sleep(5)
    monkeypatch.setattr(menu, 'FORM_WAIT', 0.01)
    monkeypatch.setattr(seeded.api, 'get', slow)
    a.press('Fix this one')
    assert a.form is None and [p.text for p in a.also] == [seeded.UNREACHABLE_MSG]


def test_every_built_in_quote_is_one_line_with_its_film(bot):
    """A missing comma once ran two of them together; the film is the comment beside each."""
    entries = {q['text']: q for q in bot.quotes.seed_entries()}
    assert [q['text'] for q in bot.quotes.seed_entries()] == bot.quotes.QUOTES                       # the same order: b0, b1…
    assert entries['Klaatu barada nikto.']['movie'] == 'The Day the Earth Stood Still'
    assert next(q for t, q in entries.items() if t.endswith('it even has a watermark.'))['movie'] == 'American Psycho'
    assert entries["I'm gonna make him an offer he can't refuse."]['character'] == 'Vito Corleone'
    assert not [t for t in entries if re.search(r'[a-z][.!?][A-Z][a-z]', t)]


# ─── Now and then, in the talk ────────────────────────────────────────────────

HERE = 77                                                                     # the club's channel


@pytest.fixture
def talk(seeded, monkeypatch):
    """The club's channel. `talk.says(text)`: somebody types it, and what the bot answered (None: nothing).
    `talk.roll`: what comes up (0 to 1). `talk.now`: the clock, in seconds."""
    from features import shared, stubs
    from helpers import patch_bot
    ch = SimpleNamespace(id=HERE)
    monkeypatch.setattr(shared, '_servers', {900: {'group_id': 1, 'channel_id': HERE}})
    patch_bot(channel_for=lambda gid: ch if gid == 1 else None)
    monkeypatch.setattr(type(shared.client), 'user', property(lambda self: SimpleNamespace(id=4242)))
    it = SimpleNamespace(roll=0.0, rolls=0, now=1e6, kw=None, asked=[], bot=seeded, line='A line of theirs', random=False)

    def rolled():
        it.rolls += 1
        return it.roll
    monkeypatch.setattr(chat.random, 'random', rolled)
    monkeypatch.setattr(chat, 'time', SimpleNamespace(monotonic=lambda: it.now, time=chat.time.time))

    async def post(path, payload=None, timeout=None):
        assert path == '/api/internal/quotes/named', path
        it.asked.append(payload)
        if isinstance(it.line, Exception):
            raise it.line
        return {'line': it.line, 'random': it.random}
    monkeypatch.setattr(chat, 'api', SimpleNamespace(post=post, get=seeded.api.get))

    async def not_a_film(message):
        return False
    monkeypatch.setattr(stubs, 'posted', not_a_film)

    def says(text, channel=HERE, guild=900, author=None, thread=False, may=True, **k):
        said = []

        async def reply(line, **kw):
            said.append(line)
            it.kw = kw
        can = SimpleNamespace(read_message_history=True, send_messages=may and not thread, send_messages_in_threads=may and thread)
        where = discord.Thread.__new__(discord.Thread) if thread else SimpleNamespace()
        where.id = channel
        monkeypatch.setattr(discord.Thread, 'permissions_for', lambda self, who: can)
        if not thread:
            where.permissions_for = lambda who: can
        m = SimpleNamespace(**{'id': 1, 'content': text, 'channel': where, 'guild': SimpleNamespace(id=guild, me=SimpleNamespace(id=4242)) if guild else None,
                               'author': author or SimpleNamespace(id=9201, bot=False), 'webhook_id': None, 'mentions': [], 'attachments': [], 'embeds': [],
                               'type': discord.MessageType.default, 'reply': reply, **k})
        run(chat.on_message(m))
        assert len(said) <= 1
        return said[0] if said else None
    it.says = says
    return it


def test_only_the_line_is_said_and_nobody_is_pinged(talk):
    talk.line = 'Hey @everyone, <@9201>!'
    assert talk.says('jaws is so good') == talk.line
    pings = talk.kw['allowed_mentions']
    assert talk.kw['mention_author'] is False and (pings.everyone, pings.users, pings.roles, pings.replied_user) == (False, False, False, False)


@pytest.mark.parametrize('roll, named, write', [(0.0, True, True), (0.0999, True, True), (0.1, True, False), (0.1499, True, False), (0.15, None, None), (0.9, None, None)])
def test_one_roll_covers_all_of_it(talk, roll, named, write):
    """Under 15% for a quote, under 10% for a line of the AI's: the same roll, so never one after the other."""
    talk.roll = roll
    assert talk.says('jaws is so good') == (talk.line if named else None)
    assert talk.rolls == 1 and [a['write'] for a in talk.asked] == ([write] if named else [])


@pytest.mark.parametrize('roll, text, any_quote', [(0.05, 'any good movies on?', True), (0.12, 'any good movies on?', False), (0.05, 'good morning', False)])
def test_talking_movies_with_nobody_named_still_gets_any_quote(talk, roll, text, any_quote):
    talk.roll, talk.line, talk.random = roll, None, True
    assert (talk.says(text) in talk.bot.quotes.QUOTES) is any_quote and talk.rolls == 1
    talk.now += 1000
    talk.random = False                                                       # somebody we have none of was named, or the club has it off
    assert talk.says(text) is None


def test_the_odds_over_many_messages(talk, monkeypatch):
    import random as R
    seeded = R.Random(1224)
    monkeypatch.setattr(chat.random, 'random', seeded.random)

    def share(n=6000):
        out = Counter()
        for _ in range(n):
            talk.now += 1000
            out[talk.says('that movie rules') is not None] += 1
        return out[True] / n
    assert abs(share() - 0.15) < 0.015                                        # a quote of ours
    talk.line, talk.random = None, True
    assert abs(share() - 0.10) < 0.015                                        # any quote, for a movie word

    async def written(path, payload=None, timeout=None):
        return {'line': 'one of its own' if payload['write'] else None, 'random': False}
    monkeypatch.setattr(chat, 'api', SimpleNamespace(post=written))
    assert abs(share() - 0.10) < 0.015                                        # the AI's


def test_never_two_close_together(talk):
    assert talk.says('jaws') and talk.says('jaws again') is None
    talk.now += 89
    talk.line, talk.random = None, True
    assert talk.says('what a movie') is None and len(talk.asked) == 1          # the movie-word ones share it
    talk.now += 1
    assert talk.says('what a movie') in talk.bot.quotes.QUOTES
    talk.now += 89
    assert talk.says('what a movie') is None


def test_a_roll_that_came_to_nothing_costs_nothing(talk):
    line, talk.line = talk.line, None
    assert talk.says('good morning') is None
    talk.line = line
    assert talk.says('jaws') == line
    talk.now += 95
    talk.line = None
    assert talk.says('good morning') is None
    talk.line = RuntimeError('the site is restarting')
    assert talk.says('what a movie') is None
    talk.line = line
    assert talk.says('jaws') == line


@pytest.mark.parametrize('what', [
    {'text': '/films jaws'}, {'text': '!play jaws'}, {'text': 'https://boxd.it/jaws'}, {'text': '<https://x.test/jaws> <:shark:123>'}, {'text': '> jaws is so good'}, {'text': ''},
    {'may': False}, {'may': False, 'thread': True}, {'guild': 901}, {'webhook_id': 5}, {'type': discord.MessageType.pins_add}, {'type': discord.MessageType.thread_created},
    {'author': SimpleNamespace(id=5, bot=True)}, {'author': SimpleNamespace(id=794271558570213409, bot=True)}])
def test_when_it_keeps_quiet(talk, what):
    """Commands, links by themselves, somebody else's words, channels and threads it can't write in, servers with
    no club, webhooks, Discord's own messages, other bots, and Filmlinkd's posts."""
    assert talk.says(**{'text': 'jaws is a great movie', **what}) is None and talk.asked == [] and talk.rolls == 0


def test_a_dm_is_answered_and_not_with_a_quote(talk):
    """It's a talk with the bot (test_bot_chat_stats.py): here, with somebody who's in no club."""
    assert 'a club you' in talk.says(text='jaws is a great movie', guild=None) and talk.asked == [] and talk.rolls == 0


@pytest.mark.parametrize('where', [{'channel': 78}, {'channel': 79, 'thread': True}, {'channel': 80, 'thread': True, 'screening': True}])
def test_any_channel_or_thread_will_do(talk, monkeypatch, where):
    """The club's channel isn't the only one, and a showing's own thread counts too. Each has its own 90 seconds."""
    from features import threads
    mirrored = []

    async def mirror(message):
        mirrored.append(message.content)
    monkeypatch.setattr(threads, 'mirror_to_site', mirror)
    if where.pop('screening', False):
        monkeypatch.setattr(threads, '_thread_ids', {'80'})
    assert talk.says('jaws is a great movie') == talk.line
    assert talk.says('jaws is a great movie', **where) == talk.line
    assert talk.says('jaws, again', **where) is None
    assert [a['group_id'] for a in talk.asked] == [1, 1] and mirrored == (['jaws is a great movie', 'jaws, again'] if where['channel'] == 80 else [])


def test_a_film_somebody_saw_gets_its_reaction_and_no_quote(talk, monkeypatch):
    from features import stubs

    async def counted(message):
        return True
    monkeypatch.setattr(stubs, 'posted', counted)
    assert talk.says('saw jaws at AFI last night') is None and talk.rolls == 0


def test_calling_the_bot_gets_its_own_answer(talk, monkeypatch):
    async def none(*a, **k):
        raise AssertionError('that is the chatbot\'s')
    monkeypatch.setattr(chat, 'chime_in', none)
    monkeypatch.setattr(chat, '_chat_gate', lambda *a: ('quip', 'one sec'))
    assert talk.says('@CinemaBot is jaws any good') == 'one sec'


def test_what_was_just_said_goes_along(talk):
    talk.roll = 0.9
    talk.says('saw Halloween (2018) last night')
    talk.now += 31 * 60
    for n in range(10):
        talk.says(f'message {n}')
    talk.says('elsewhere', channel=78)
    talk.roll = 0.0
    assert talk.says('halloween was great') and talk.asked[0]['earlier'] == [f'message {n}' for n in range(9, 1, -1)]
    assert talk.asked[0]['text'] == 'halloween was great' and talk.asked[0]['group_id'] == 1
    talk.now += 31 * 60
    talk.says('jaws')
    assert talk.asked[1]['earlier'] == []                                      # half an hour is long enough


def test_through_the_backend(talk, monkeypatch):
    """The real answer: a film on the list gets one of its lines, and a club that's turned it off gets nothing."""
    from app import app, db, Group, Quote
    monkeypatch.setattr(chat, 'api', talk.bot.api)
    with app.app_context():
        lines = {q.text for q in Quote.query.filter(Quote.movie == 'Jaws')}
    assert talk.says('"Jaws" is on tonight') in lines
    talk.now += 100
    assert talk.says('good morning everyone') is None
    assert talk.says('any good movies on?') in talk.bot.quotes.QUOTES
    with app.app_context():
        db.session.get(Group, 1).quote_replies = False
        db.session.commit()
    talk.now += 100
    assert talk.says('"Jaws" is on tonight') is None and talk.says('any good movies on?') is None
