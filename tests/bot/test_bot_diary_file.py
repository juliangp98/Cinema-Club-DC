"""Somebody's whole Letterboxd history, sent to the bot in a DM as the file Letterboxd gives them, and one dropped in a channel."""
import asyncio
import contextlib
from types import SimpleNamespace as NS

import discord
import pytest

from discord_phone import Phone, check
from helpers import patch_bot_api
from letterboxd_club import DISCORD, ago, brought_in as rows, channel, club, line, table, whole  # noqa: F401 — fixtures

ANA, NOBODY, NEW = int(DISCORD['Ana']), 999, 998


class Dm:
    """Somebody's messages with the bot, or (`guild`) a channel."""
    mention = '#movies'

    def __init__(self, uid, guild=None):
        self.id, self.guild, self.said = 5000 + uid, guild, []
        self.author = NS(id=uid, name='ana', display_name='Ana', bot=False, display_avatar=None, send=self._send)

    async def _send(self, content=None, where='a DM', **kw):
        check(content, **kw)
        self.said.append(NS(content=content, where=where, **{'embed': None, 'view': None, **kw}))

    async def _reply(self, content=None, **kw):
        await self._send(content, 'here', **kw)

    @contextlib.asynccontextmanager
    async def typing(self):
        yield

    def hands(self, *files, text=''):
        """Send these files, (name, address, what kind) each. The bot's answer, if it gives one."""
        from features import chat
        before = len(self.said)
        m = NS(id=1, author=self.author, guild=self.guild, channel=self, content=text, mentions=[], webhook_id=None, reference=None, embeds=[],
               type=discord.MessageType.default, reply=self._reply,
               attachments=[NS(filename=name, url=url, content_type=kind) for name, url, kind in files])
        asyncio.run(chat.on_message(m))
        return self.said[-1] if len(self.said) > before else None


ZIP = ('letterboxd-ana-2026-12-24-10-20-utc.zip', 'https://cdn.discordapp.com/x.zip', 'application/zip')


@pytest.fixture
def room(channel, monkeypatch):
    import photos
    from features import shared
    patch_bot_api()
    files = {ZIP[1]: whole(line('Heat', 1995, ago(3)), line('Ran', 1985, ago(4000)), watchlist=[line('Stalker', 1979)])}
    monkeypatch.setattr(photos, 'fetch', lambda url: files.get(url))
    monkeypatch.setattr(type(shared.client), 'user', property(lambda self: NS(id=1)))
    return {**channel, 'files': files}


def test_a_file_in_a_dm(room):
    dm = Dm(ANA)
    said = dm.hands(ZIP)
    assert said.embed.description.startswith('2 films in your diary since') and '1 on your watchlist' in said.embed.description
    assert 'January 1, 2026' in said.embed.description and 'Only you can see it' in said.embed.description
    assert [i.item.label if hasattr(i, 'item') else i.label for i in said.view.children] == ['Remove what I brought in', 'Your stubs']
    assert len(rows(room)) == 2 and len(dm.said) == 1


def test_undoing_it(room):
    """The button under the answer, and the same one under Letterboxd in /profile."""
    Dm(ANA).hands(ZIP)
    who = Phone('Ana', uid=ANA, guild_id=None).open('letterboxd')
    assert '2 films in your diary since' in str(who.embed.fields) and 'Remove what I brought in' in who.labels
    who.press('Remove what I brought in')
    assert 'Removed.' in who.words and rows(room) == [] and 'Remove what I brought in' not in who.labels
    from app import app, LetterboxdWatch
    with app.app_context():
        assert LetterboxdWatch.query.count() == 0


def test_profile_says_how(room):
    who = Phone('Ana', uid=ANA).open('letterboxd')
    assert 'Export your data' in str(who.embed.fields) and 'only you can see it, and nothing gets posted' in str(who.embed.fields)
    assert 'Get your Letterboxd file' in who.labels and who.menu.private


def test_a_read_only_member_can(room):
    from app import app, db, GroupMembership
    with app.app_context():
        GroupMembership.query.filter_by(user_id=room['Ana'], group_id=1).update({'role': 'viewer'})
        db.session.commit()
    assert '2 films in your diary' in Dm(ANA).hands(ZIP).embed.description


def test_somebody_whos_never_used_the_bot(room):
    """In the club's Discord server is enough."""
    from app import app, db, DiscordServerMember, User
    with app.app_context():
        db.session.add(DiscordServerMember(guild_id='900', discord_user_id=str(NEW)))
        db.session.commit()
    assert '2 films in your diary' in Dm(NEW).hands(ZIP).embed.description
    with app.app_context():
        assert User.query.filter_by(discord_user_id=str(NEW)).count() == 1


def test_somebody_in_no_club(room):
    from app import app, User
    said = Dm(NOBODY).hands(ZIP)
    assert "I don't know of a club you're in" in said.content and said.view is None
    with app.app_context():
        assert User.query.filter_by(discord_user_id=str(NOBODY)).count() == 0


def test_a_file_that_isnt_this(room):
    room['files']['https://cdn.discordapp.com/holiday.zip'] = b'PK\x03\x04 holiday photos'
    dm = Dm(ANA)
    assert "isn't Letterboxd's export" in dm.hands(('holiday.zip', 'https://cdn.discordapp.com/holiday.zip', 'application/zip')).content
    assert 'I can only read one kind of file here' in dm.hands(('taxes.pdf', 'https://cdn.discordapp.com/taxes.pdf', 'application/pdf')).content
    assert dm.hands(('cat.png', 'https://cdn.discordapp.com/cat.png', 'image/png')) is None      # a picture is just talk
    assert "couldn't open that file" in dm.hands(('letterboxd.zip', 'https://cdn.discordapp.com/gone.zip', 'application/zip')).content
    assert rows(room) == []


def test_its_files_one_by_one_in_one_message(room):
    names = {'diary.csv': table('diary', [line('Heat', 1995, ago(3))]), 'watched.csv': table('watched', [line('Heat', 1995), line('Jaws', 1975)])}
    for name, data in names.items():
        room['files'][f'https://cdn.discordapp.com/{name}'] = data
    said = Dm(ANA).hands(*((n, f'https://cdn.discordapp.com/{n}', 'text/csv') for n in names)).embed.description
    assert '1 film in your diary' in said and said.count('Only you can see it') == 1 and [r[0] for r in rows(room)] == ['Jaws', 'Heat']


def test_the_site_not_answering_is_said(room, monkeypatch, capsys):
    from features import diary_file

    async def down(*a, **k):
        raise RuntimeError('https://cdn.discordapp.com/secret')
    monkeypatch.setattr(diary_file, 'api', NS(post=down))
    assert "Couldn't reach the server" in Dm(ANA).hands(ZIP).content
    assert 'secret' not in capsys.readouterr().out                                # not even whose or where


# ─── In a channel ─────────────────────────────────────────────────────────────

def test_one_dropped_in_a_channel_isnt_read(room, monkeypatch):
    import photos
    asked = []
    monkeypatch.setattr(photos, 'fetch', lambda url: asked.append(url))
    there = Dm(ANA, guild=NS(id=900, me=NS(id=1), get_member=lambda i: None))
    there.permissions_for = lambda me: NS(read_message_history=True, send_messages=True)
    said = there.hands(ZIP)
    assert "I haven't read it" in said.content and '#movies' in said.content and rows(room) == [] and asked == []
    assert [s.where for s in there.said] == ['a DM']                              # and nothing in the channel
    assert there.hands(ZIP) is None                                               # once is enough


def in_channel():
    there = Dm(ANA, guild=NS(id=900, me=NS(id=1), get_member=lambda i: None))
    there.permissions_for = lambda me: NS(read_message_history=True, send_messages=True)
    return there


def a_month_goes_by():
    from datetime import datetime, timedelta
    from app import app, db, BotSetting
    with app.app_context():
        kept = db.session.get(BotSetting, f'zip-told:{ANA}')
        if kept.value != 'never':
            kept.value = (datetime.fromisoformat(kept.value) - timedelta(days=31)).isoformat()
            db.session.commit()


def test_the_same_switch_is_on_the_site(room):
    """Settings, Alerts: whether they're told, for anybody with a Discord account."""
    from app import app, User
    from helpers import client
    with app.app_context():
        uid = User.query.filter_by(discord_user_id=str(ANA)).one().id
    site = client(uid)
    assert site.get('/api/me/notifications').json['zips_quiet'] is False
    assert site.put('/api/me/notifications', json={'zips_quiet': True}).json['zips_quiet'] is True
    assert in_channel().hands(ZIP) is None
    assert site.put('/api/me/notifications', json={'zips_quiet': False}).json['zips_quiet'] is False
    a_month_goes_by()
    assert "I haven't read it" in in_channel().hands(ZIP).content


def test_dont_tell_me_again(room):
    """Under that message: it's kept for good, through a restart of the bot, and can be taken back."""
    said = in_channel().hands(ZIP)
    [button] = said.view.children
    assert button.item.label == "Don't tell me again"
    a_month_goes_by()
    assert in_channel().hands(ZIP) is not None and in_channel().hands(ZIP) is None                    # after a month, once more
    who = Phone('Ana', uid=ANA, guild_id=None)
    who.open(button.item.custom_id.split(':', 2)[2].split('?')[0], off='1')
    assert "I won't message you about a Letterboxd zip" in who.text
    a_month_goes_by()
    assert in_channel().hands(ZIP) is None
    who.press('Tell me after all')
    a_month_goes_by()
    assert in_channel().hands(ZIP) is not None


def test_nothing_is_said_when_it_cant_be_asked(room, monkeypatch):
    from features import diary_file

    async def down(*a, **k):
        raise RuntimeError('no answer')
    monkeypatch.setattr(diary_file, 'api', NS(post=down))
    assert in_channel().hands(ZIP) is None


def test_somebody_who_takes_no_dms_hears_nothing(room, monkeypatch):
    there = Dm(ANA, guild=NS(id=900, me=NS(id=1), get_member=lambda i: None))
    there.permissions_for = lambda me: NS(read_message_history=True, send_messages=True)

    async def closed(*a, **k):
        raise discord.Forbidden(NS(status=403, reason='Forbidden'), 'Cannot send messages to this user')
    there.author.send = closed
    assert there.hands(ZIP) is None and there.said == []


def test_any_other_file_in_a_channel_is_nobodys_business(room):
    there = Dm(ANA, guild=NS(id=900, me=NS(id=1), get_member=lambda i: None))
    there.permissions_for = lambda me: NS(read_message_history=True, send_messages=True)
    assert there.hands(('notes.zip', 'https://cdn.discordapp.com/notes.zip', 'application/zip')) is None
