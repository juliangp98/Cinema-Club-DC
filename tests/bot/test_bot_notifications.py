"""The bot's side of alerts (R8a): bundled DMs (not at night, never twice),
with their settings in test_bot_profile.py."""
import asyncio
import types
from datetime import datetime, timedelta

import pytest

from helpers import client, patch_bot_api, setup_db, patch_bot


@pytest.fixture
def bot_with_alerts():
    """Ana (Discord 7101) has two alerts ready to send; Bo (7102) has one
    and DMs closed."""
    import discord
    from app import app, db, Movie, Notification, User
    setup_db()
    with app.app_context():
        m = Movie(title='STALKER', release_year='1979', poster_url='https://img/stalker.jpg')
        db.session.add(m)
        ana = User(name='Ana', discord_user_id='7101', is_active=True)
        bo = User(name='Bo', discord_user_id='7102', is_active=True)
        db.session.add_all([ana, bo])
        db.session.flush()
        ready = datetime.utcnow()
        for u, title in ((ana, 'STALKER'), (ana, 'MIRROR'), (bo, 'SOLARIS')):
            db.session.add(Notification(user_id=u.id, kind='showings', movie_id=m.id, channels='discord', ready_at=ready,
                                        payload_json=f'{{"title": "{title}", "theatre": "Suns Cinema", '
                                                     f'"first": "{(datetime.now() + timedelta(days=2)).isoformat()}", "count": 1}}'))
        db.session.commit()
    bot = patch_bot_api()

    class DMUser:
        def __init__(self, closed=False):
            self.sent, self.closed = [], closed

        async def send(self, content=None, embed=None, **k):
            if self.closed:
                raise discord.Forbidden(types.SimpleNamespace(status=403, reason='Forbidden'), 'DMs closed')
            self.sent.append(embed)
    users = {7101: DMUser(), 7102: DMUser(closed=True)}

    async def fetch_user(uid):
        return users[uid]
    bot.client.fetch_user = fetch_user
    return bot, users


def at_hour(bot, h):
    from datetime import datetime as real

    class Fake(real):
        @classmethod
        def now(cls, tz=None):
            return real.now(tz).replace(hour=h)
    patch_bot(datetime=Fake)


def test_alerts_go_out_bundled_once_and_not_at_night(bot_with_alerts):
    import bot as B
    bot, users = bot_with_alerts
    try:
        at_hour(bot, 2)
        asyncio.run(bot.notify_loop.coro())
        assert users[7101].sent == []                                  # 2 AM: waits for the morning
        at_hour(bot, 9)
        asyncio.run(bot.notify_loop.coro())
        [embed] = users[7101].sent
        assert embed.title == '2 updates on your watchlist'
        assert 'STALKER is playing' in embed.description and 'MIRROR is playing' in embed.description
        assert embed.footer.text.endswith('/profile, Alerts')
        asyncio.run(bot.notify_loop.coro())
        assert len(users[7101].sent) == 1                              # never twice
        from helpers import H
        assert client().get('/api/internal/notifications/dm', headers=H).json == []   # Bo: DMs closed, not retried
    finally:
        B.datetime = datetime


def test_a_mixed_bundle_is_called_new_alerts(bot_with_alerts):
    import bot as B
    from app import app, db, Notification
    bot, users = bot_with_alerts
    with app.app_context():
        n = Notification.query.filter_by(user_id=Notification.query.first().user_id).first()
        n.kind = 'search'
        db.session.commit()
    try:
        at_hour(bot, 9)
        asyncio.run(bot.notify_loop.coro())
        assert users[7101].sent[0].title == '2 new alerts'
    finally:
        B.datetime = datetime


def test_alerts_the_site_couldnt_mark_arent_sent_again(bot_with_alerts, site_down):
    from app import app, db, Notification, User
    bot, users = bot_with_alerts
    at_hour(bot, 9)
    down = site_down(bot, '/dm-sent')
    for _ in range(3):
        asyncio.run(bot.notify_loop.coro())
    assert len(users[7101].sent) == 1
    with app.app_context():                                             # something new meanwhile: only that goes out
        ana = User.query.filter_by(discord_user_id='7101').one().id
        old = Notification.query.filter_by(user_id=ana).first()
        db.session.add(Notification(user_id=ana, kind='showings', movie_id=old.movie_id, channels='discord', ready_at=old.ready_at,
                                    payload_json=old.payload_json.replace('STALKER', 'NOSTALGHIA')))
        db.session.commit()
    asyncio.run(bot.notify_loop.coro())
    assert len(users[7101].sent) == 2
    said = f'{users[7101].sent[1].title} {users[7101].sent[1].description}'
    assert 'NOSTALGHIA' in said and 'MIRROR' not in said
    down.clear()
    asyncio.run(bot.notify_loop.coro())
    asyncio.run(bot.notify_loop.coro())
    from helpers import H
    assert len(users[7101].sent) == 2 and client().get('/api/internal/notifications/dm', headers=H).json == []
