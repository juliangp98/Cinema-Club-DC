"""Putting an answer in the channel (features/posting.py): where each kind starts
in every state, and the one way to post a card."""
import asyncio
import types

import discord
import pytest

from helpers import FakeInteraction


def run(coro):
    return asyncio.run(coro)


class Channel:
    """A channel that keeps what's in it."""
    def __init__(self, cid=1):
        self.id, self.sent, self.messages, self.closed = cid, [], {}, False

    async def send(self, content=None, **kw):
        if self.closed:
            raise discord.Forbidden(types.SimpleNamespace(status=403, reason='no'), 'Missing Access')
        self.sent.append((content, kw))
        mid = 7000 + len(self.sent)
        self.messages[mid] = types.SimpleNamespace(id=mid, jump_url=f'https://discord.com/channels/900/{self.id}/{mid}')
        return self.messages[mid]

    async def fetch_message(self, mid):
        if mid not in self.messages:
            raise discord.NotFound(types.SimpleNamespace(status=404, reason='gone'), 'Unknown Message')
        return self.messages[mid]

    def get_partial_message(self, mid):
        async def delete():
            await self.fetch_message(mid)
            del self.messages[mid]
        return types.SimpleNamespace(delete=delete)


def asked(channel, uid=500, name='ana', guild_id=900):
    it = FakeInteraction(uid=uid, name=name, guild_id=guild_id)
    it.channel, it.channel_id = channel, channel.id
    return it


KINDS = {'films': 'channel', 'lists': 'me', 'rsvp': 'channel', 'board': 'channel', 'games': 'me',
         'challenges': 'channel', 'polls': 'channel', 'quotes': 'channel'}


@pytest.mark.parametrize('kind', KINDS)
def test_where_each_kind_starts_in_every_state(bot, kind):
    """This time's pick, then the person's own Always or Never, then the club, then the built-in."""
    from features import posting, shared
    run(posting.load_kinds())
    it, dm, stranger = FakeInteraction(), FakeInteraction(guild_id=None), FakeInteraction(guild_id=4040)
    for club in (None, 'me', 'channel'):
        shared._servers[900]['show'] = {kind: club} if club else {}
        shared._club.set(shared._UNSET)
        for own in (None, 'ask', 'always', 'never'):
            for picked in (None, 'me', 'channel'):
                want = picked or {'always': 'channel', 'never': 'me'}.get(own) or club or KINDS[kind]
                assert posting.start(it, kind, picked, own) == want, (club, own, picked)
                assert posting.start(dm, kind, picked, own) == 'me'                # nobody else is there
    shared._club.set(shared._UNSET)
    assert posting.start(stranger, kind) == KINDS[kind]                            # no club: the built-in
    shared._club.set(shared._UNSET)


def test_what_isnt_in_the_clubs_list_starts_with_just_you(bot):
    from features import posting
    run(posting.load_kinds())
    assert [posting.start(FakeInteraction(), k) for k in ('own', None)] == ['me', 'me']


def test_the_button_says_where(bot):
    from features import posting
    it = asked(Channel())
    assert posting.label(it) == 'Post it here'
    it.channel = discord.Thread.__new__(discord.Thread)
    assert posting.label(it) == 'Post in this thread'
    assert posting.label(FakeInteraction(guild_id=None)) is None


def test_posting_a_card(bot):
    """Where it was asked for, signed, pinging nobody; again within the half hour links to the first."""
    from features import posting
    ch, embed = Channel(), discord.Embed(title='Heat').set_footer(text='AFI')
    up = run(posting.post(asked(ch), 'film?i=1', {'embed': embed, 'view': None}))
    (content, kw), = ch.sent
    assert content is None and 'view' not in kw and kw['embed'].footer.text == 'AFI · From Ana' and embed.footer.text == 'AFI'
    assert kw['allowed_mentions'].to_dict() == {'parse': []} and up.new and up.url.endswith('/7001')
    again = run(posting.post(asked(ch, 501, 'bo'), 'film?i=1', {'embed': embed}))
    assert not again.new and again.url == up.url and again.name == 'Ana' and len(ch.sent) == 1
    assert run(posting.post(asked(ch), 'film?i=2', {'embed': embed})).new               # another card
    assert run(posting.post(asked(Channel(2)), 'film?i=1', {'embed': embed})).new       # another channel
    del ch.messages[up.message_id]                                                     # someone deleted it
    assert run(posting.post(asked(ch), 'film?i=1', {'embed': embed})).new and len(ch.sent) == 3
    posting._up[(1, 1, 'film?i=1')].at -= posting.SAME_CARD
    assert posting.is_up(asked(ch), 'film?i=1') is None
    assert run(posting.post(asked(ch), 'film?i=1', {'embed': embed})).new


def test_words_are_signed_too(bot):
    from features import posting
    ch = Channel()
    run(posting.post(asked(ch, name='an_a'), 'quote', {'content': '"Rosebud."'}))
    assert ch.sent[0][0] == '"Rosebud."\n-# From An\\_A'


def test_two_quick_presses_post_once(bot):
    from features import posting
    ch = Channel()

    async def both():
        slow = ch.send

        async def send(*a, **k):
            await asyncio.sleep(0.01)
            return await slow(*a, **k)
        ch.send = send
        return await asyncio.gather(*(posting.post(asked(ch), 'board', {'content': 'x'}) for _ in range(2)))
    first, second = run(both())
    assert first.new and second is None and len(ch.sent) == 1


def test_a_channel_it_cant_write_in(bot):
    """It can still answer there, so it does; and a post that fails can be tried again."""
    from features import posting
    ch = Channel()
    ch.closed = True
    it = asked(ch)
    said = []

    async def send(content=None, **kw):
        said.append((content, kw))
        return types.SimpleNamespace(id=9, jump_url='https://discord.com/x/9')
    it.followup.send = send
    assert run(posting.post(it, 'board', {'content': 'x'})).new
    assert said[0][1]['wait'] is True and not said[0][1].get('ephemeral')

    async def broken(content=None, **kw):
        raise RuntimeError('down')
    it.followup.send = broken
    with pytest.raises(RuntimeError):
        run(posting.post(it, 'other', {'content': 'x'}))
    assert posting.is_up(it, 'other') is None and (1, 1, 'other') not in posting._up


def test_taking_it_down(bot):
    from features import posting
    ch = Channel()
    up = run(posting.post(asked(ch), 'board', {'content': 'x'}))
    assert run(posting.take_down(asked(ch, 501), 1, up.message_id)) == 'Only whoever posted it can take it down.'
    assert run(posting.take_down(asked(ch), 1, up.message_id)) is None and not ch.messages
    assert posting.is_up(asked(ch), 'board') is None
    assert run(posting.take_down(asked(ch), 1, up.message_id)) is None                 # gone already: fine
    ch.get_partial_message = lambda mid: types.SimpleNamespace(delete=ch.closed_door)
    assert "couldn't take it down" in run(posting.take_down(asked(ch), 1, 5))


def test_a_choice_on_the_site_reaches_the_bot(bot):
    """The map carries it, and is refreshed every two minutes."""
    from app import app, db, Group
    from features import posting, servers, shared
    from helpers import H, client
    client().post('/api/internal/servers/hello', headers=H, json={'home': {'guild_id': '900', 'channel_id': '901'}})
    with app.app_context():
        db.session.get(Group, 1).show_json = '{"lists": "channel"}'
        db.session.commit()
    run(servers.map_loop.coro())
    shared._club.set(shared._UNSET)
    assert posting.start(FakeInteraction(), 'lists') == 'channel' and len(posting._kinds) == 8
    assert servers.map_loop.minutes == 2 and servers.servers_loop.minutes == 30
    with app.app_context():
        db.session.get(Group, 1).show_json = None
        db.session.commit()
