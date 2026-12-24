"""Somebody's own month or year on a card, in Discord: My month and Their month on /profile, what goes in the channel (what the club can see, and only
from whoever it's about), and one shared from the site. What's on a card is tested in backend/test_person_recaps.py."""
import asyncio
from datetime import datetime
from types import SimpleNamespace as NS

import discord
import pytest

from discord_phone import Phone, Room
from helpers import H, client, patch_bot, patch_bot_api
from test_bot_club import ids, seen  # noqa: F401 — the club: Ana (9201) saw three this month, Cy (9203) four, Oz (9204) none

ANA, CY, OZ = 9201, 9203, 9204
MINE = 'December so far: 3 films, all at theatres.'


@pytest.fixture
def bot(ids):  # noqa: F811
    from features import posting
    loaded = patch_bot_api()
    patch_bot(club_now=lambda gid=None: datetime(2026, 12, 23, 20))
    asyncio.run(posting.load_kinds())
    return loaded


def ana(**kw):
    return Phone('ana', uid=ANA, **kw)


def cy(**kw):
    return Phone('cy', uid=CY, **kw)


def diary(uid, title='Secretfilm'):
    """A film only they know they saw."""
    from app import app, db, Stub
    with app.app_context():
        db.session.add(Stub(user_id=uid, title=title, title_key=title.lower(), year=1921, seen_on=datetime(2026, 12, 12).date(), place='home', source='letterboxd', rating=5))
        db.session.commit()


def quiet(uid):
    from app import app, db, User
    with app.app_context():
        db.session.get(User, uid).stats_shown = False
        db.session.commit()


def pictures(post):
    return [f.filename for f in post.said['files']]


def test_your_month(bot, ids):  # noqa: F811
    a = ana().open('profile').press('My month')
    assert a.menu.private and a.at == f'my-month?p=2026-12&u={ANA}' and pictures(a.menu) == ['2026-12.png']
    assert a.embed.description == MINE and a.embed.image.url == 'attachment://2026-12.png' and not a.embed.footer.text
    assert a.options('Which month') == [('December so far', '2026-12'), ('November', '2026-11'), ('2026 so far', '2026')]
    assert a.labels == ['[Which month, or the year]', 'Back', 'Home', 'Post it here', 'Any month, on the site']
    a.pick('Which month', '2026')
    assert a.embed.description == '2026 so far: 3 films since December, all at theatres.' and pictures(a.menu) == ['2026.png']
    a.pick('Which month', '2026-11')
    assert a.embed.description == 'Nothing in November.' and pictures(a.menu) == [] and 'Post it here' not in a.labels
    assert a.press('Back').embed.title == 'Ana'


def test_posting_it(bot, ids):  # noqa: F811
    """As it is, when there's nothing on it that only she knows. Twice is once."""
    a = ana().open('my-month', u=str(ANA))
    [card] = a.press('Post it here').channel.up
    assert a.words == 'Posted.' and card.text == "Ana's December so far: 3 films, all at theatres.\nFrom Ana"
    assert pictures(card) == ['2026-12.png'] and card.labels == ['Their profile', 'My month'] and 'See it' in a.labels
    again = ana(channel=a.channel).open('my-month', u=str(ANA))
    assert 'Post it here' not in again.labels and len(a.channel.up) == 1
    c = cy(channel=a.channel).press('My month', on=card)                                 # whoever presses gets their own
    assert c.menu.private and c.at == f'my-month?p=2026-12&u={CY}' and c.embed.description == 'December so far: 4 films, all at theatres.'
    assert cy(channel=a.channel).press('Their profile', on=card).embed.title == 'Ana'
    assert again.press('Take it down').channel.up == []


def test_with_something_only_she_knows_she_sees_what_goes_up_first(bot, ids):  # noqa: F811
    diary(ids['Ana'])
    a = ana().open('my-month', u=str(ANA))
    assert a.embed.description == 'December so far: 4 films, 3 of them at theatres.' and 'Post it here' not in a.labels
    assert a.embed.footer.text == "Only for you. It counts a film your club doesn't know you saw."
    whole = a.menu.said['files'][0].fp.read()
    a.press("What I'd post")
    assert a.embed.description == "Ana's December so far: 3 films, all at theatres." and not a.embed.footer.text and a.menu.said['files'][0].fp.read() != whole
    assert a.channel.up == []
    [card] = a.press('Post it here').channel.up
    assert card.text == "Ana's December so far: 3 films, all at theatres.\nFrom Ana" and 'Secret' not in str(card.said['files'][0].description)
    assert a.press('Back').at == f'my-month?p=2026-12&u={ANA}'


def test_a_button_from_before_that_film(bot, ids):  # noqa: F811
    """The menu was open while the diary came in: it puts up what the club can see all the same, and says so once it has."""
    a = ana().open('my-month', u=str(ANA))
    diary(ids['Ana'])
    [card] = a.press('Post it here').channel.up
    assert card.text.startswith("Ana's December so far: 3 films") and 'Secret' not in str(card.said['files'][0].description)
    assert a.embed.footer.text.startswith('Only for you.')


def test_all_of_it_private(bot, ids):  # noqa: F811
    diary(ids['Oz'])
    o = Phone('oz', uid=OZ).open('my-month', u=str(OZ))
    assert o.embed.footer.text == "Only for you. Your club doesn't know about it." and 'Secretfilm' in str(o.menu.said['files'][0].description)
    assert 'Post it here' not in o.labels and "What I'd post" not in o.labels
    asked = Phone('oz', uid=OZ).open('month-to-post', p='2026-12', u=str(OZ))
    assert 'Post it here' not in asked.labels and pictures(asked.menu) == []


def test_theirs_is_to_look_at(bot, ids):  # noqa: F811
    diary(ids['Ana'])
    c = cy()
    c.open('person', u=str(ANA)).press('Their month')
    assert c.menu.private and c.embed.description == "Ana's December so far: 3 films, all at theatres." and pictures(c.menu) == ['2026-12.png']
    assert c.labels == ['[Which month, or the year]', 'Their profile', 'Back', 'Home', 'On the site'] and 'Only for you' not in c.text
    c.pick('Which month', '2026')
    assert c.labels[-3:] == ['Back', 'Home', 'On the site'] and '2026 so far: 3 films since December' in c.text
    assert cy().open('their-month', 'channel', u=str(ANA)).channel.up == []              # not by typing it either
    assert cy().open('my-month', p='2026-12', u=str(ANA)).at.startswith(f'their-month?p=2026-12&u={ANA}')      # her screens, with somebody else pressing
    assert cy().open('month-to-post', p='2026-12', u=str(ANA)).at == f'my-month?p=2026-12&u={CY}'
    assert ana().open('their-month', u=str(ANA)).at.startswith('my-month?')


def test_turned_off_theres_none_to_open(bot, ids):  # noqa: F811
    c = cy().open('person', u=str(ANA))
    quiet(ids['Ana'])
    c.press('Their month')                                                               # a button from before
    assert c.text == 'Nothing to say yet.' and 'Their month' not in cy().open('person', u=str(ANA)).labels
    a = ana().open('profile')
    assert 'My month' in a.labels
    [card] = a.press('Post it here').channel.up
    assert card.labels == ['Stubs', 'Watchlist', 'Stats', 'Compare']
    assert a.press('My month').press('Post it here').channel.up[-1].text.startswith("Ana's December")      # hers to post, still


def test_somebody_outside_the_club_gets_nothing(bot, ids):  # noqa: F811
    from features import shared
    for phone in (Phone('zed', uid=9999, guild_id=None, channel=Room(guild_id=None)), Phone('zed', uid=9999, guild_id=4040, channel=Room(guild_id=4040))):
        phone.open('their-month', p='2026-12', u=str(ANA))
        assert phone.text in (shared.NO_CLUB_MSG, shared.NOT_CONNECTED_MSG) and not phone.menu.said['files']


def test_in_a_dm_its_all_there_and_posted_from_nowhere(bot, ids):  # noqa: F811
    diary(ids['Ana'])
    a = ana(guild_id=None, channel=Room(guild_id=None)).open('my-month', u=str(ANA))
    assert a.embed.description == 'December so far: 4 films, 3 of them at theatres.' and pictures(a.menu)
    assert not {'Post it here', "What I'd post"} & set(a.labels)


def test_somebody_read_only_looks_and_posts_theirs(bot, ids):  # noqa: F811
    from app import app, db, GroupMembership
    with app.app_context():
        GroupMembership.query.filter_by(user_id=ids['Ana'], group_id=1).update({'role': 'viewer'})
        db.session.commit()
    assert len(ana().open('my-month', u=str(ANA)).press('Post it here').channel.up) == 1
    assert "Cy's December so far: 4 films" in ana().open('their-month', u=str(CY)).text


def test_without_its_picture(bot, ids, monkeypatch):  # noqa: F811
    async def nothing(path, **params):
        return None
    monkeypatch.setattr(bot.api, 'picture', nothing)
    a = ana().open('my-month', u=str(ANA))
    assert a.embed.description == f'{MINE}\nDec 18: CLUB NIGHT, AFI Silver\nDec 19: ANA 0, AFI Silver\nDec 20: ANA 1, AFI Silver\nNew key: AFI Silver'
    [card] = a.press('Post it here').channel.up
    assert "Ana's December so far: 3 films" in card.text and 'Dec 19: ANA 0' in card.text and not pictures(card)


# ─── Shared from the site ─────────────────────────────────────────────────────

class NoFiles(Room):
    """A channel the bot may write in, and not attach a file."""
    async def send(self, *a, file=None, **kw):
        if file:
            raise discord.Forbidden(NS(status=403, reason='no'), 'Missing Permissions')
        return await super().send(*a, **kw)


def from_the_site(bot, ids, room, period='2026-12'):  # noqa: F811
    r = client(ids['Ana']).post('/api/discord/shares', json={'kind': 'recap', 'group_id': 1, 'period': period})
    assert r.status_code == 201, r.json
    patch_bot(movies_channel=lambda: room, channel_for=lambda gid: room)
    asyncio.run(bot.share_loop.coro())
    return r.json['id']


def test_from_the_site_it_goes_up_with_its_picture(bot, ids):  # noqa: F811
    from app import app, db, DiscordPost
    diary(ids['Ana'])
    room = Room(1)
    pid = from_the_site(bot, ids, room)
    asyncio.run(bot.share_loop.coro())
    [card] = room.up
    assert card.text == "Ana's December so far: 3 films, all at theatres.\nFrom Ana" and pictures(card) == ['2026-12.png'] and card.labels == ['Their profile', 'My month']
    with app.app_context():
        assert (db.session.get(DiscordPost, pid).status, db.session.get(DiscordPost, pid).message_id) == ('posted', str(card.id))
    assert client(ids['Ana']).delete(f'/api/discord/shares/{pid}').status_code == 200
    asyncio.run(bot.share_loop.coro())
    assert room.up == []


def with_oz(ids):  # noqa: F811
    """Ana and Oz were at four together this month, and the channel has heard so."""
    from app import app, db, DiscordPost, SharedRsvp, Showtime
    with app.app_context():
        for i in range(4):
            seen(f'TOGETHER {i}', [ids['Ana'], ids['Oz']], day=2 + i)
        db.session.commit()
        for s in Showtime.query.filter(Showtime.start_time < datetime(2026, 12, 7)):
            db.session.add_all(DiscordPost(group_id=1, kind='rsvp', user_id=ids[who], status='posted', post_at=s.start_time, message_id=f'{s.id}{who}',
                                           rsvps=[SharedRsvp(user_id=ids[who], showtime_id=s.id)]) for who in ('Ana', 'Oz'))
        db.session.commit()


@pytest.mark.parametrize('where', ('the site', 'Discord'))
def test_somebody_on_it_says_never(bot, ids, where):  # noqa: F811
    """The picture goes with the words: it's drawn again, without them."""
    with_oz(ids)
    if where == 'the site':
        room = Room(1)
        from_the_site(bot, ids, room)
    else:
        room = ana().open('my-month', u=str(ANA)).press('Post it here').channel
        patch_bot(movies_channel=lambda: Room(1), channel_for=lambda gid: Room(1), _fetch_thread=lambda cid: found(room, cid))
    [card] = room.up
    before = card.said['files'][0]
    assert 'Out with: Oz, 4 times' in before.description
    assert client(ids['Oz']).put('/api/discord/prefs', json={'milestones': 'never'}).status_code == 200
    asyncio.run(bot.share_loop.coro())
    after = card.said['files'][0]
    assert room.up == [card] and after is not before and 'Oz' not in after.description and "Ana's December" in after.description
    assert "Ana's December" in card.text and card.text.endswith('From Ana') and card.labels == ['Their profile', 'My month']


async def found(room, cid):
    assert str(room.id) == str(cid)
    return room


def test_from_the_site_where_the_bot_may_not_attach_files(bot, ids):  # noqa: F811
    room = NoFiles(1)
    from_the_site(bot, ids, room, '2026')
    [card] = room.up
    assert card.text.startswith("Ana's 2026 so far: 3 films since December, all at theatres.\nDec 18: CLUB NIGHT, AFI Silver") and not pictures(card)


def test_the_words_fit_whatever_the_names(bot, ids):  # noqa: F811
    from app import app, db, User
    title = 'Dr. Strangelove or: How I Learned to Stop Worrying and Love the Bomb'
    with app.app_context():
        db.session.get(User, ids['Oz']).name = 'Bartholomew van der Something-Very-Long the Third of Greater Washington'
        for i in range(3):
            seen(f'{title} {i}', [ids['Oz']], day=10 + i)
        db.session.commit()
    o = Phone('oz', uid=OZ).open('my-month', u=str(OZ))
    assert len(o.menu.said['files'][0].description) <= 1000 and len(o.press('Post it here').channel.up) == 1


def test_the_route_for_a_post_is_about_whoever_posts_it(bot, ids):  # noqa: F811
    ask = lambda path='', **q: client().get(f'/api/internal/person-recap{path}', query_string={'public': 1, 'group_id': 1, 'period': '2026-12', **q}, headers=H)
    assert ask(by=ANA).json['name'] == 'Ana' and ask(by=ANA, member_discord_id=CY).json['name'] == 'Ana'
    assert ask(member_discord_id=ANA).status_code == ask('/picture', member_discord_id=ANA).status_code == 404
