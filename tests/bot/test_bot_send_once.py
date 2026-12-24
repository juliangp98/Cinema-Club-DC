"""A post in the channel goes up once, however many ask for it at the same moment: the press that made it,
the loop that has it in its list, and a second press on the same button."""
import asyncio
import types
from datetime import timedelta

import pytest

from helpers import FakeInteraction, all_linked_present, setup_db

SLOW = 0.03                                      # Discord takes a moment


@pytest.fixture
def ana(bot, monkeypatch):
    """Ana, in a channel that's slow to answer."""
    from app import app, db, GroupMembership, User
    from features import threads
    setup_db()
    with app.app_context():
        u = User(name='Ana', email='ana@once.test', discord_user_id='501', is_active=True)
        db.session.add(u)
        db.session.flush()
        db.session.add(GroupMembership(user_id=u.id, group_id=1, status='active'))
        db.session.commit()
    all_linked_present()

    class Channel:
        id, sent = 1, []

        async def send(self, **said):
            await asyncio.sleep(SLOW)
            self.sent.append(said)
            return types.SimpleNamespace(id=7000 + len(self.sent), jump_url=f'https://discord.com/channels/900/1/{7000 + len(self.sent)}')
    it = FakeInteraction(uid=501, name='Ana', guild_id=900)
    it.channel, it.channel_id = Channel(), 1
    it.channel.sent = []

    async def there(_):
        return it.channel
    monkeypatch.setattr(threads, '_fetch_thread', there)
    return it


def going(ana):
    from app import app, db, Showtime
    from features import shared
    import places
    with app.app_context():
        s = Showtime.query.order_by(Showtime.id).first()
        s.start_time = places.now_in() + timedelta(days=1)                     # whatever time the tests run at
        db.session.commit()
        sid = s.id
    return shared.api.post('/api/internal/rsvp', {'discord_user_id': '501', 'group_id': 1, 'showtime_id': sid, 'status': 'going',
                                                  'say': True, 'channel_id': '1'})


def followed():
    from app import app, DiscordPost
    with app.app_context():
        return [(p.status, p.message_id) for p in DiscordPost.query]


def test_two_quick_presses_put_up_one(ana):
    from features import threads

    async def press():
        await threads.do_now(ana, (await going(ana))['posts'])

    async def both():
        await asyncio.gather(press(), press())
    asyncio.run(both())
    assert len(ana.channel.sent) == 1 and followed() == [('posted', '7001')]


def test_a_press_and_the_loop_put_up_one(ana):
    """The loop's list is from before the press was done: while it's sending, and just after."""
    from features import threads

    async def go():
        items = (await going(ana))['posts']

        async def loop(wait):
            await asyncio.sleep(wait)
            await threads.handle_said(items[0])
        await asyncio.gather(threads.do_now(ana, items), loop(SLOW / 3), loop(SLOW * 6))
    asyncio.run(go())
    assert len(ana.channel.sent) == 1 and followed() == [('posted', '7001')]


def test_one_that_failed_is_tried_again(bot):
    from features import shared
    tries = []

    async def send():
        tries.append(1)
        await asyncio.sleep(0)
        if len(tries) == 1:
            raise RuntimeError('Discord is down')
        return 'up'

    async def go():
        first = await asyncio.gather(shared.send_once('k', send), shared.send_once('k', send), return_exceptions=True)
        assert [str(e) for e in first] == ['Discord is down'] * 2 and len(tries) == 1
        assert [await shared.send_once('k', send), await shared.send_once('k', send)] == ['up', 'up'] and len(tries) == 2
        shared.marked('k')
        assert await shared.send_once('k', send) == 'up' and len(tries) == 3       # marked: the next one is another
    asyncio.run(go())


def test_whats_kept_is_let_go(bot, monkeypatch):
    from features import shared

    async def go():
        async def send():
            return 'up'
        await shared.send_once('k', send)
        shared.marked('k', keep=60)
        await shared.send_once('other', send)
        assert 'k' in shared._unmarked
        now = shared.time.monotonic()
        monkeypatch.setattr(shared.time, 'monotonic', lambda: now + 61)
        await shared.send_once('other', send)
        assert 'k' not in shared._unmarked and not shared._forget_at and not shared._sending
    asyncio.run(go())
