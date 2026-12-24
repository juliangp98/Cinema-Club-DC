"""Quotes, under /club: a line at random, find, add, fix, and take one off, over the seeded
list of built-in ones. Where a line's from is only for whoever's looking."""
import asyncio
import re

import pytest

from discord_phone import Phone
from helpers import patch_bot_api, setup_db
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
    return run(bot.api.get('/api/internal/quotes', group_id=1))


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
    a.press('Post it here')
    assert len(a.channel.up) == 2 or a.at == first


def test_a_very_long_line_goes_up_whole(seeded):
    a = added(ana(), text='x' * 2000, character='').press('Post it here')
    assert a.channel.up[0].said['embed'].description == 'x' * 2000 and 'Strangelove' not in a.channel.up[0].text


def test_the_built_in_list_when_the_site_is_down(seeded, monkeypatch):
    async def down(path, **k):
        raise ConnectionError('down')
    monkeypatch.setattr(seeded.api, 'get', down)
    a = ana().open('quotes', show='channel')
    assert a.embed.description in seeded.quotes.QUOTES and a.channel.up[0].said['content'].startswith(a.embed.description)
    assert 'Fix this one' not in a.labels


def test_adding_a_quote(seeded):
    a = ana().open('quotes', show='me').press('Add one')
    need = {b.component.custom_id: b.component.required for b in a.form.children}
    assert need == {'text': True, 'movie': True, 'character': False}
    a.fill(text='  Mein Führer! I can walk!  ', movie='Dr. Strangelove', character='Dr. Strangelove')
    assert a.words == 'Added.' and a.embed.description == 'Mein Führer! I can walk!'                 # trimmed
    assert a.embed.footer.text == 'Dr. Strangelove, Dr. Strangelove. Ana added it.' and a.channel.up == []
    assert 'Mein Führer! I can walk!' in {q['text'] for q in run(chat.all_quotes())}                 # it can come up from now on


def test_the_same_line_twice_and_strangers(seeded):
    added(ana())
    assert added(ben(), text='mein führer! I CAN WALK!').words == "That line's in the list already."   # any capitalization
    from features import servers
    servers._dm_clubs.clear()
    a = Phone('Stranger', uid=9300, guild_id=None).open('quotes')                                     # a DM: anyone can look,
    assert added(a, text='A brand new line').words == seeded.NO_ACCOUNT_MSG                            # and it takes an account to add one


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
    assert ALIEN not in {q['text'] for q in run(chat.all_quotes())}                                  # it doesn't come up anymore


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
