"""/cinemabot, and what the bot puts in the channel by itself, besides the games
(features/front_desk.py): what's on tonight, and milestones."""
import asyncio
import re
from datetime import datetime
from types import SimpleNamespace

import discord
import pytest

from discord_phone import Phone
from helpers import FakeInteraction, items_of, patch_bot, patch_bot_api, press
from news_club import c, clock, heard as tells, saw, says, shares, seen, show, wants  # noqa: F401 — fixtures


def gone():
    return discord.NotFound(SimpleNamespace(status=404, reason=''), 'no')


class Message:
    def __init__(self, channel, mid, **said):
        self.channel, self.id, self.said, self.edits = channel, mid, said, 0

    async def edit(self, **said):
        if self.id not in self.channel.up:
            raise gone()
        self.channel.up[self.id].said.update(said)
        self.channel.up[self.id].edits += 1

    async def delete(self):
        if self.id not in self.channel.up:
            raise gone()
        del self.channel.up[self.id]

    @property
    def embeds(self):
        """As Discord hands them back: a picture of ours has an address there by then."""
        mine = self.said.get('embeds') or [self.said['embed']]
        out = [e.copy() for e in mine]
        for e in out:
            if (e.image.url or '').startswith('attachment://'):
                e.set_image(url=e.image.url.replace('attachment://', 'https://cdn.discordapp.com/attachments/1/2/') + '?ex=1')
        return out

    attachments = property(lambda self: [SimpleNamespace(filename=self.said['file'].filename)] if self.said.get('file') else [])


class Channel:
    ids = iter(range(5000, 9000))

    def __init__(self, cid=77):
        self.id, self.name, self.mention, self.up, self.sent = cid, 'movies', f'<#{cid}>', {}, 0
        self.guild = SimpleNamespace(id=900, name='Club', me=object(), member_count=4)
        self.known, self.refuses = {}, None            # what's up, by its nonce; and what Discord says to a message with a picture

    def get_partial_message(self, mid):
        return Message(self, mid)

    async def fetch_message(self, mid):
        if mid not in self.up:
            raise gone()
        return self.up[mid]

    async def send(self, content=None, *, allowed_mentions, nonce, **said):
        assert allowed_mentions.everyone is False and allowed_mentions.users is False and len(nonce) <= 25
        if self.refuses and (said.get('files') or said.get('file')):
            raise self.refuses
        if nonce in self.known:                        # as Discord does, for a few minutes
            return self.known[nonce]
        self.sent += 1
        m = self.known[nonce] = Message(self, next(self.ids), content=content, **said)
        self.up[m.id] = m
        return m


@pytest.fixture
def w(c, clock, monkeypatch):  # noqa: F811
    """The club's bot, its channel (77), and another one (78)."""
    from features import front_desk, shared
    bot = patch_bot_api()
    channels = {77: Channel(), 78: Channel(78)}
    here = [77]
    monkeypatch.setattr(shared, '_servers', {900: {'group_id': 1, 'channel_id': 77, 'home': True}})
    monkeypatch.setattr(shared.client, 'get_channel', channels.get)
    monkeypatch.setattr(shared.client, 'get_guild', lambda gid: channels[77].guild)
    patch_bot(channel_for=lambda gid: channels[here[0]] if gid == 1 else None)
    for kept in (front_desk._said, shared._unmarked):
        kept.clear()

    def passes(n=1):
        from app import app, db, BotSetting
        for _ in range(n):
            with app.app_context():
                BotSetting.query.filter_by(key='games_tick_at').delete()
                db.session.commit()
            asyncio.run(bot.games_loop.coro())
    return SimpleNamespace(c=c, bot=bot, channels=channels, ch=channels[77], here=here, passes=passes, clock=clock, desk=front_desk)


def shared_servers(w):
    from features import shared
    return shared._servers


def labels(m):
    return [i.label for i in items_of(m.said['view'])]


# ─── /cinemabot ───────────────────────────────────────────────────────────────

def test_cinemabot_is_for_whoever_asks(w):
    bo = Phone('bo', uid=72).type(w.desk.cinemabot)
    assert bo.menu.private and bo.channel.up == [] and bo.also == []
    assert bo.labels == ["What's on tonight", 'For you', 'Films', 'My plans', 'My stubs', 'My watchlist', 'My profile', 'Leaderboard',
                         'Our theatres', 'The club', 'Games', 'Polls', 'Help', 'Open the site']
    assert bo.embed.description == 'Only you see this menu.' and not bo.embed.footer.text
    shared_servers(w)[900]['counts'] = True
    bo.type(w.desk.cinemabot)
    assert bo.embed.description.startswith('Saw something? Post the ticket in <#77>, or just type it.') and 'Groq' in bo.embed.footer.text


def test_its_buttons_open_in_place(w):
    bo = Phone('bo', uid=72).type(w.desk.cinemabot)
    for label, at in (('Games', 'play'), ('Polls', 'polls'), ('Leaderboard', 'leaderboard'), ('My stubs', 'stubs')):
        assert bo.press(label).at.startswith(at) and bo.also == [] and bo.channel.up == [], label
        bo.press('Home')


def test_the_bot_never_posts_it_by_itself(w):
    w.passes(3)
    assert w.ch.up == {} and w.ch.sent == 0


def test_the_buttons_on_menus_from_before_still_work(w):
    """desk:board and the rest: a menu somebody left open, from when these weren't screens."""
    saw(w.c, 'Bo', 2)
    patch_bot(club_now=lambda gid=None: __import__('places').now_in())
    for what, says in (('board', '**Bo** 2'), ('map', 'Nobody holds a key yet. 3 visits'), ('watchlist', ''), ('stubs', ''), ('letterboxd', ''),
                       ('play', 'You have'), ('polls', 'No polls are open')):
        it = press(w.desk.DeskButton, f'desk:{what}', FakeInteraction(uid=72, name='bo'))
        assert it.sent[0] == ('defer', None, {'ephemeral': True, 'thinking': True}) and says in in_full(it.last[2]['embed']), what


# ─── Tonight ──────────────────────────────────────────────────────────────────

def test_whats_on_tonight_runs_past_midnight(w):
    show('GILDA', hour=21), show('LATE SHOW', day=1, hour=0, minute=30), show('TOMORROW', day=1)
    from features import films
    patch_bot(club_now=lambda gid=None: __import__('places').now_in())
    films.club_now = lambda gid=None: __import__('places').now_in()
    text = Phone('bo', uid=72).type(w.desk.cinemabot).press("What's on tonight").text
    assert 'GILDA' in text and 'LATE SHOW' in text and 'TOMORROW' not in text


def test_tonight_goes_up_and_keeps_up(w):
    red = show('THE RED SHOES', format_label='35mm')
    show('ERASERHEAD', hour=20, minute=0, theatre='suns')
    says(w.c, 'Bo', red), tells(w.c, 'Bo', red), says(w.c, 'Cy', red, 'maybe'), wants(w.c, 'Ana', 'ERASERHEAD')
    w.passes(3)
    [m] = w.ch.up.values()
    assert m.edits == 0 and m.said['embed'].title == 'Tonight'
    assert re.sub(r'\(http\S+\)', '', m.said['embed'].description) == (
        '**7:15** [THE RED SHOES], AFI, 35mm\nGoing: Bo. 1 maybe\n\n**8:00** [ERASERHEAD], SUNS\nWatchlist: Ana')
    assert labels(m) == ["I'm in, 7:15", "I'm in, 8:00"]
    from features import threads
    press(threads.ThreadRsvpButton, items_of(m.said['view'])[0].custom_id, FakeInteraction(uid=71, name='ana'))
    w.passes(2)
    assert m.edits == 1 and 'Going: Bo and 1 more. 1 maybe' in m.said['embed'].description         # (pressing I'm in posts nothing: Ana's only counted)
    w.clock(hour=19, minute=30)
    w.passes(2)
    assert m.edits == 2 and labels(m) == ["I'm in, 8:00"] and w.ch.sent == 1
    w.ch.up.clear()                                          # someone deletes it
    w.clock(hour=20, minute=30)
    w.passes(2)
    assert w.ch.sent == 1


def test_tonight_stays_right_where_it_went_up(w):
    """The bot moves to another channel in the afternoon."""
    red = show('THE RED SHOES')
    says(w.c, 'Bo', red)
    w.passes(2)
    [m] = w.ch.up.values()
    w.here[0] = 78
    for n in (1, 2):
        says(w.c, 'Bo' if n == 2 else 'Cy', red, 'maybe')
        w.passes(2)
        assert m.edits == n and w.channels[78].sent == 0
    assert '2 maybe' in m.said['embed'].description and 'oing' not in m.said['embed'].description


def test_how_tonight_reads():
    import embeds
    row = lambda title, start, **kw: {'showtime_id': 1, 'title': title, 'start_time': f'2031-06-{start}:00', 'theatre': 'AFI', 'format_label': None, 'note': None, 'open': True,
                                      **{k: [] for k in ('going', 'maybe', 'watch')}, **{f'{k}_more': 0 for k in ('going', 'maybe', 'watch')}, **kw}
    two = [row('A *STAR*', '18T14:00', going=[f'P{i}' for i in range(10)], going_more=2), row('B', '18T19:00', note='sold out', watch_more=3), row('C' * 90, '18T19:00')]
    e = embeds.tonight_embed(two)
    assert e.title == 'Today' and '**2:00 PM** [A \\*STAR\\*]' in e.description
    assert 'Going: P0, P1, P2, P3, P4, P5, P6, P7 and 4 more\n' in e.description and ', AFI, sold out\nOn 3 watchlists\n' in e.description
    assert embeds.tonight_embed([row('B', '18T19:00', going_more=2, maybe_more=1, watch=['Ana'], watch_more=1)]).description.endswith('2 going. 1 maybe. Watchlist: Ana and 1 more')
    assert embeds.im_in(two)[:2] == ["I'm in, 2:00 PM", "I'm in, B"] and len(embeds.im_in(two)[2]) == 80      # two at seven: by name
    late = [row('A', '18T21:00'), row('B', '19T00:30')]
    assert embeds.tonight_embed(late).title == 'Tonight' and embeds.im_in(late) == ["I'm in, 9:00 PM", "I'm in, 12:30 AM"]


# ─── Milestones ───────────────────────────────────────────────────────────────

def test_milestones_in_one_message(w, monkeypatch):
    saw(w.c, 'Bo', 9), saw(w.c, 'Cy', 2, theatre='afi')
    w.passes()
    assert w.ch.up == {}
    saw(w.c, 'Bo'), saw(w.c, 'Cy', theatre='afi', day=-2)
    post, down = w.bot.api._send, [True]

    async def send(method, path, payload=None, **kw):
        if path == '/api/internal/games/posted' and down:
            down.clear()
            raise RuntimeError('no answer')
        return await post(method, path, payload, **kw)
    monkeypatch.setattr(w.bot.api, '_send', send)
    w.passes(3)
    [m] = w.ch.up.values()
    assert m.said['embed'].description == 'Bo just saw film number 10 this year.\nFirst key of the year: Cy, AFI Silver, three visits.' and w.ch.sent == 1
    file = m.said['file']
    assert png(file) and file.description == m.said['embed'].description and m.said['embed'].image.url == f'attachment://{file.filename}'


def png(file):
    return file.fp.read()[:4] == b'\x89PNG'


def test_a_milestone_without_a_key_has_no_picture(w, monkeypatch):
    saw(w.c, 'Bo', 9), saw(w.c, 'Cy', 2, theatre='afi')
    w.passes()
    saw(w.c, 'Bo')
    w.passes()
    [m] = w.ch.up.values()
    assert not m.said['embed'].image and 'file' not in m.said
    saw(w.c, 'Cy', theatre='afi', day=-2)
    monkeypatch.setattr(w.bot.api, 'picture', nothing)                 # it couldn't be drawn: the words go out anyway
    w.passes()
    [m] = [m.said for m in w.ch.up.values()][1:]
    assert not m['content'] and 'file' not in m and m['embed'].description == 'First key of the year: Cy, AFI Silver, three visits.' and not m['embed'].image


async def nothing(path, **params):
    return None


def sees(w, title, who, minutes=95, **about):
    seen(w.c, title, who, runtime_minutes=minutes, poster_url=f'https://image.tmdb.org/t/p/w500/{title}.jpg', **about)


def test_a_new_stat_goes_up_as_a_shared_one_looks(w):
    """The sentence and the film's poster, or its icon, and nobody it's from. Once, and pinging nobody (Channel.send looks)."""
    import icon_set
    icon_set._have.update(calendar='<:cc_calendar_0000:1>')
    sees(w, 'Short', 'Bo', day=-22, theatre='suns')
    w.passes()
    sees(w, 'Long', 'Bo', 200, theatre='suns')
    w.passes(3)
    [m] = w.ch.up.values()
    e = m.said['embed']
    assert (e.title, e.description) == ('200 minutes', "Bo's longest sit this year: Long, 3h\u00a020m.") and e.thumbnail.url.endswith('/Long.jpg')
    assert not e.footer.text and 'embeds' not in m.said and 'file' not in m.said
    for week in (2, 3):
        sees(w, f'week {week}', 'Cy', day=-1 - 7 * week, theatre='suns')
    sees(w, 'week 1', 'Cy', day=-8, theatre='avalon')
    w.passes()
    w.clock(day=1)
    sees(w, 'week 0', 'Cy', day=0, theatre='avalon', hour=7)
    w.passes()
    e = [m.said for m in w.ch.up.values()][1]['embed']
    assert (e.title, e.description) == ('4 weeks', '<:cc_calendar_0000:1> Cy has been to the movies four weeks in a row.') and not e.thumbnail.url


def test_a_milestone_and_a_stat_share_a_message(w):
    """…and the map a key brings goes with the milestone."""
    saw(w.c, 'Bo', 9), saw(w.c, 'Cy', 2, theatre='afi'), sees(w, 'Short', 'Ana', day=-20, theatre='suns')
    w.passes()
    saw(w.c, 'Bo'), saw(w.c, 'Cy', theatre='afi', day=-2), sees(w, 'Long', 'Ana', 200, theatre='suns')
    w.passes(3)
    [m] = w.ch.up.values()
    marks, stat = m.said['embeds']
    assert marks.description == 'Bo just saw film number 10 this year.\nFirst key of the year: Cy, AFI Silver, three visits.'
    assert png(m.said['file']) and m.said['file'].description == marks.description and marks.image.url == 'attachment://map.png' and not stat.image.url
    assert stat.description == "Ana's longest sit this year: Long, 3h\u00a020m." and w.ch.sent == 1


def never(c, who, how='milestones'):
    from app import app, db, User, _update_profile_fields
    if how == 'milestones':
        shares(c, who, 'milestones', 'never')
    else:
        with app.app_context():
            _update_profile_fields(db.session.get(User, c[who]), {'stats_shown': False})
            db.session.commit()


@pytest.mark.parametrize('how', ['milestones', 'stats'])
def test_never_takes_down_the_stats_that_are_up(w, how):
    """Its own message goes; out of one with a milestone in it, only its card does, and the map stays where it was."""
    from app import app, GamePost
    saw(w.c, 'Bo', 9), saw(w.c, 'Cy', 2, theatre='afi'), sees(w, 'Short', 'Ana', day=-20, theatre='suns')
    w.passes()
    saw(w.c, 'Bo'), saw(w.c, 'Cy', theatre='afi', day=-2), sees(w, 'Long', 'Ana', 200, theatre='suns')
    w.passes()
    w.clock(day=1)
    sees(w, 'Longer', 'Ana', 240, day=0, theatre='avalon', hour=7)
    w.passes()
    first, second = w.ch.up.values()
    assert len(first.said['embeds']) == 2 and second.said['embed'].title == '240 minutes'
    never(w.c, 'Ana', how)
    w.clock(day=1, hour=4)                                             # (it doesn't wait for morning)
    w.passes(3)
    [left] = w.ch.up.values()
    [card] = left.said['embeds']
    assert left is first and card.description.startswith('Bo just saw film number 10') and card.image.url == 'attachment://map.png' and left.edits == 1
    with app.app_context():
        assert {p.status for p in GamePost.query.filter(GamePost.ref.like('stat:%'))} == {'removed'}
        assert {p.status for p in GamePost.query.filter(GamePost.ref.like('films:%'))} == {'posted'}
    shares(w.c, 'Ana', 'milestones', 'always')
    w.clock(day=1, hour=20)
    w.passes(2)
    assert w.ch.sent == 2                                              # and saying yes again doesn't bring them back


def test_never_while_one_is_on_its_way(w, monkeypatch):
    """It's sent as they say it: it's taken down a minute later."""
    sees(w, 'Short', 'Ana', day=-20, theatre='suns')
    w.passes()
    sees(w, 'Long', 'Ana', 200, theatre='suns')
    send = w.ch.send

    async def and_then_never(*a, **k):
        m = await send(*a, **k)
        never(w.c, 'Ana')
        return m
    monkeypatch.setattr(w.ch, 'send', and_then_never)
    w.passes()
    assert len(w.ch.up) == 1
    w.passes()
    assert w.ch.up == {} and w.ch.sent == 1


def test_one_it_may_not_take_down_isnt_tried_forever(w, monkeypatch):
    tries = []
    sees(w, 'Short', 'Ana', day=-20, theatre='suns')
    w.passes()
    sees(w, 'Long', 'Ana', 200, theatre='suns')
    w.passes()

    async def no(self):
        tries.append(1)
        raise discord.Forbidden(SimpleNamespace(status=403, reason=''), 'no')
    monkeypatch.setattr(Message, 'delete', no)
    never(w.c, 'Ana')
    w.passes(3)
    assert len(tries) == 1


def test_overnight_they_wait_for_each_other(w):
    """Found at three in the morning: at nine it's one message, not one and then the other."""
    saw(w.c, 'Bo', 9), sees(w, 'Short', 'Ana', day=-20, theatre='suns')
    w.passes()
    w.clock(day=1, hour=3)
    saw(w.c, 'Bo', day=0), sees(w, 'Long', 'Ana', 200, day=0, theatre='suns')
    w.passes(2)
    assert w.ch.up == {}
    w.clock(day=1, hour=9, minute=0)
    asyncio.run(w.bot.games_loop.coro())                               # (the first ask after nine, with no check due)
    [m] = w.ch.up.values()
    assert [e.description for e in m.said['embeds']] == ['Bo just saw film number 10 this year.', "Ana's longest sit this year: Long, 3h\u00a020m."]


def test_a_stat_without_the_picture_beside_it(w):
    saw(w.c, 'Cy', 2, theatre='afi'), sees(w, 'Short', 'Ana', day=-20, theatre='suns')
    w.passes()
    w.ch.refuses = discord.Forbidden(SimpleNamespace(status=403, reason=''), 'Missing Permissions')
    saw(w.c, 'Cy', theatre='afi', day=-2), sees(w, 'Long', 'Ana', 200, theatre='suns')
    w.passes(2)
    [m] = w.ch.up.values()
    assert [e.image.url for e in m.said['embeds']] == [None, None] and w.ch.sent == 1


def test_our_theatres(w, monkeypatch):
    saw(w.c, 'Cy', 3, theatre='afi'), saw(w.c, 'Cy', 3, theatre='suns'), saw(w.c, 'Bo', 3, theatre='avalon')
    ask = lambda: Phone('bo', uid=72).type(w.desk.cinemabot).press('Our theatres')
    said = ask()
    assert said.embed.description == '**Cy**: AFI Silver, Suns\n**Bo**: Avalon' and said.embed.image.url == 'attachment://theatres.png'
    assert png(said.menu.said['files'][0]) and said.menu.private and said.channel.up == []
    monkeypatch.setattr(w.bot.api, 'picture', nothing)
    said = ask()
    assert not said.menu.said['files'] and not said.embed.image.url and 'Suns' in said.embed.description


# ─── The month's card ─────────────────────────────────────────────────────────

def test_the_months_card(w):
    saw(w.c, 'Bo', 3, theatre='afi')
    w.clock(day=13)                                                    # July 1
    w.passes(3)
    [m] = w.ch.up.values()
    [file] = m.said['files']
    assert m.said['content'] == 'June: 3 films. Bo saw the most, 3.' and png(file) and file.filename == '2031-06.png'
    assert file.description == '**June**: 3 films\nMost films: Bo, 3\nKeys taken: AFI Silver by Bo' and w.ch.sent == 1


@pytest.mark.parametrize('what', ['milestone', 'tonight', 'card'])
def test_a_restart_before_its_marked_doesnt_post_it_again(w, monkeypatch, what):
    """It went up, the site never heard, and the bot that knew is gone. Discord knows it by its nonce."""
    from features import shared
    saw(w.c, 'Bo', 9, theatre='afi')
    if what == 'card':
        w.clock(day=13)
    else:
        w.passes()
        saw(w.c, 'Bo') if what == 'milestone' else says(w.c, 'Bo', show('THE RED SHOES'))
    post, down = w.bot.api._send, [True]

    async def send(method, path, payload=None, **kw):
        if path == '/api/internal/games/posted' and down:
            raise RuntimeError('no answer')
        return await post(method, path, payload, **kw)
    monkeypatch.setattr(w.bot.api, '_send', send)
    w.passes()
    assert w.ch.sent == 1
    w.desk._said.clear(), shared._unmarked.clear(), down.clear()
    w.passes(2)
    assert w.ch.sent == 1 and len(w.ch.up) == 1


def test_the_months_card_in_words(w, monkeypatch):
    saw(w.c, 'Bo', 3, day=195)
    monkeypatch.setattr(w.bot.api, 'picture', nothing)
    w.clock(day=197)                                                   # January 1: the year's as well
    w.passes(2)
    [m] = w.ch.up.values()
    assert m.said == {'content': '**December**: 3 films\nMost films: Bo, 3\n\n**2031**: 3 films\nMost films: Bo, 3'}


def a_year(w):
    """Three films for Bo in December, eight weeks running for Cy before it, and New Year's Day."""
    saw(w.c, 'Bo', 3, day=195)
    for week in range(8):
        saw(w.c, 'Cy', theatre='suns', day=100 + 7 * week)
    from app import app, db, Attendance, DiscordPost, SharedRsvp
    with app.app_context():                                            # Cy said they were going, in the channel
        shows = [a.showtime_id for a in Attendance.query.filter_by(user_id=w.c['Cy'])]
        db.session.add(DiscordPost(group_id=1, kind='rsvp', user_id=w.c['Cy'], status='posted', post_at=datetime(2031, 9, 1), rsvps=[SharedRsvp(user_id=w.c['Cy'], showtime_id=s) for s in shows]))
        db.session.commit()
    w.clock(day=197)


LIST = '**A line for everyone, 2031**\nBo: Three films\nCy: '


def test_januarys_has_a_line_for_everyone(w):
    a_year(w)
    w.passes(3)
    [m] = w.ch.up.values()
    december, year, everyone = m.said['files']
    assert [f.filename for f in m.said['files']] == ['2031-12.png', '2031.png', '2031-everyone.png'] and all(map(png, m.said['files']))
    assert m.said['content'].split('\n')[1:] == ['2031: 11 films. Cy saw the most, 8.', 'And a line for each of you.']
    assert everyone.description.startswith(LIST) and 'Most films: Cy, 8' in year.description and w.ch.sent == 1


def test_everybodys_picture_failing_doesnt_stop_the_cards(w, monkeypatch):
    """One post, once: the two cards, and the list under them in words."""
    a_year(w)
    picture = w.bot.api.picture

    async def not_that_one(path, **params):
        return None if path.endswith('everyone') else await picture(path, **params)
    monkeypatch.setattr(w.bot.api, 'picture', not_that_one)
    w.passes(3)
    [m] = w.ch.up.values()
    assert [f.filename for f in m.said['files']] == ['2031-12.png', '2031.png'] and w.ch.sent == 1
    assert LIST in m.said['content'] and 'And a line for each of you' not in m.said['content']


def test_januarys_in_words(w, monkeypatch):
    a_year(w)
    w.ch.refuses = discord.Forbidden(SimpleNamespace(status=403, reason=''), 'Missing Permissions')
    w.passes(3)
    [m] = w.ch.up.values()
    assert m.said['content'].startswith('**December**: 3 films') and LIST in m.said['content'] and 'files' not in m.said


def test_a_long_list_in_words_fits_a_message(w):
    import embeds
    from features import front_desk
    rows = [[f'Maximiliana Featherstonehaugh {i}', 'Kept going back to The Assassination of Jesse James by the Coward Robert Ford, four times in all'] for i in range(20)]
    cards = [{'period': p, 'title': p, 'films': 900, 'together': 90, 'lines': [['Oldest', 'x' * 60]] * 8} for p in ('2031-12', '2031')]

    async def nothing_at_all(path, **params):
        return None
    w.bot.api.picture, kept = nothing_at_all, w.bot.api.picture
    try:
        asyncio.run(front_desk.show_recap(w.ch, {'id': 1, 'cards': cards, 'everyone': {'title': '2031', 'period': '2031', 'pages': [rows[:10], rows[10:]]}}))
    except Exception:                                                  # (there's no such post to mark)
        pass
    finally:
        w.bot.api.picture = kept
    [m] = w.ch.up.values()
    assert 1500 < len(m.said['content']) <= 2000 and m.said['content'].endswith('more') and len(embeds.everyone_text('2031', rows[:10], 1000)) <= 1000


def test_where_the_bot_cannot_attach_files_the_words_go_out(w):
    saw(w.c, 'Bo', 2, theatre='afi')
    w.passes()
    w.ch.refuses = discord.Forbidden(SimpleNamespace(status=403, reason=''), 'Missing Permissions')
    saw(w.c, 'Bo', theatre='afi', day=-2)
    w.passes(2)
    [m] = [m.said for m in w.ch.up.values()]
    assert not m['content'] and m['embed'].description == 'First key of the year: Bo, AFI Silver, three visits.' and not m['embed'].image
    w.clock(day=13)
    w.passes(2)
    assert [m.said for m in w.ch.up.values()][1:] == [{'content': '**June**: 3 films\nMost films: Bo, 3\nKeys taken: AFI Silver by Bo'}]


def test_one_that_fails_does_not_hold_up_the_rest(w):
    """Discord is having trouble with pictures: the card waits (it may have gone up), what's on tonight doesn't."""
    saw(w.c, 'Bo', 3, theatre='afi')
    says(w.c, 'Bo', show('GILDA', day=13, hour=21))
    w.ch.refuses = discord.DiscordServerError(SimpleNamespace(status=503, reason=''), 'later')
    w.clock(day=13)
    w.passes(2)
    assert ['embed' in m.said for m in w.ch.up.values()] == [True]
    w.ch.refuses = None
    w.passes(2)
    assert ['files' in m.said for m in w.ch.up.values()] == [False, True]


def test_the_invite_asks_for_what_setup_checks():
    from discord_servers import BOT_PERMISSIONS
    from features.servers import NEEDED
    assert discord.Permissions(BOT_PERMISSIONS) == discord.Permissions(**{p: True for p, _ in NEEDED})


def test_keeping_your_name_out_from_discord(w):
    bo = Phone('bo', uid=72).open('alerts').pick('Goes in the channel by itself', 'games')
    assert 'Milestones, stats' not in bo.text and bo.chosen('Goes in the channel by itself') == ['Your bingo wins']
    from app import app, db, User, share_prefs
    with app.app_context():
        assert share_prefs(db.session.get(User, w.c['Bo']))['milestones'] == 'never'


# ─── How the channel's posts read ─────────────────────────────────────────────

def the_posts(ana='Ana', film='The Hitch-Hiker', n=2):
    """Everything the bot posts or sends by itself, and the cards about people that members can post, as embeds or text. `ana`: who's in them, with Bo; `film`: what
    they're about; `n`: how many of whatever there's a list of."""
    import embeds
    import club_embeds
    import people_embeds
    import wording
    when = {'start_time': '2031-06-20T21:30:00', 'theatre': 'AFI Silver', 'format_label': '35mm'}
    show_ = {**when, 'showtime_id': 1, 'movie_id': 1, 'title': film, 'site_path': '/x', 'note': None, 'open': True, 'going': [ana, 'Bo'], 'going_more': 2, 'maybe': ['Cy'],
             'maybe_more': 0, 'watch': [], 'watch_more': 0, 'minutes': 170, 'last': True}
    q = {'id': 1, 'prompt': f'Who directed {film}?', 'options': ['Ida Lupino', film, 'c', 'd'], 'kind': 'quote', 'difficulty': 'easy', 'kernels': 2}
    was = {**q, 'answer': 1, 'right': film, 'stats': {'correct': 3, 'answered': 5}}
    scores = [{'name': ana, 'kernels': 12, 'correct': 5}, {'name': 'Bo', 'kernels': 9, 'correct': 4}, {'name': None, 'kernels': 9, 'correct': 4}] * (n // 2)
    poll = {'poll_id': 1, 'title': film, 'categories': 14, 'status': 'open', 'how': 'One kernel for each right pick.', 'creator': ana, 'scoring_mode': 'single', 'reveal': 'live',
            'closes_at': '2031-06-21T01:00:00+00:00'}
    call = {**poll, 'question': film, 'answer': film, 'detail': film, 'right': scores, 'missed': [{'name': 'Cy', 'kernels': 0}], 'decided': 3, 'of': 14, 'top': scores}
    seat = lambda name, status, **kw: {'name': name, 'status': status, 'invited': name != ana, 'score': None, 'net': None, 'rounds_won': None, 'winner': False, **kw}
    duel = {'game': 'Trivia', 'kind': 'trivia', 'by': ana, 'games': 1, 'questions': 5, 'stake': 10, 'pot': 20, 'status': 'open', 'challenge_id': 1, 'seats_left': 1,
            'closes_at': '2031-06-21T01:00:00+00:00', 'backing': {'count': 2, 'open': True, 'total': 15}, 'players': [seat(ana, 'accepted'), *[seat('Bo', 'invited')] * (n - 1)]}
    done = {**duel, 'status': 'done', 'backing': {'count': 0, 'open': False, 'total': 0}, 'players': [seat(ana, 'finished', score=4, winner=True, net=10), seat('Bo', 'finished', score=2, net=-10)]}
    match = lambda **kw: {'key': 'W1-0', 'label': 'Round 1', 'a': ana, 'b': 'Bo', 'winner': None, 'status': 'open', **kw}
    cup = {'tournament_id': 1, 'title': 'Double elimination', 'game': 'Trivia', 'by': ana, 'stake': 10, 'pot': 40, 'payout': '60 / 30 / 10', 'status': 'open', 'seats_left': 1,
           'closes_at': duel['closes_at'], 'places': [None] * 3, 'matches': [], 'backing': duel['backing'], 'players': [seat(ana, 'accepted')] * n}
    bracket = [match(), match(status='done', winner='b')] * n
    drop = {'theatre_name': 'AFI Silver', 'theatre_slug': 'afi', 'new_showtime_count': 23, 'date_min': '2031-06-20T10:00:00', 'date_max': '2031-07-02T10:00:00', 'on_film': 4,
            'movie_ids': list(range(30)), 'movie_summaries': [{'title': film, 'first_showtime': '2031-06-20T10:00:00', 'showtime_count': i + 1} for i in range(n)]}
    week = {'group_name': film, 'whos_going': [show_] * n, 'plans': [{**show_, 'wanters': [ana, 'Bo'], 'wanters_more': 1, 'once': True}] * n, 'layout': 'kinds', 'kinds': ['rare', 'opening', 'last_chance', 'loved'],
            'sections': [{'key': k, 'title': t, 'rows': [{**show_, 'note': note}] * n, 'more': n, 'path': path} for k, t, note, path in (
                ('rare', 'Rare this week', 'one night only · 35mm', '/browse?when=week&shelf=rare'), ('opening', 'Opening this week', 'and at two more theatres', '/browse?when=week&shelf=opening'),
                ('last_chance', 'Last chance', None, None), ('loved', "Films you've loved", 'three of you gave it four stars or more', None))],
            'last_chance': [show_] * n, 'open_polls': [{'id': 1, 'title': film}] * n, 'new_on_calendar': [{'theatre': 'AFI', 'showtimes': 23}],
            'watchlist': [{**show_, 'watchers': [{'watchlist_id': 1, 'name': ana, 'discord_user_id': None, 'fresh': True}], 'more': 1, 'quiet_ids': [], 'planned': False}] * n,
            'recap': {'films': 14, 'top_film': {'title': film, 'count': 3}, 'discussed': {'title': film, 'comments': 5, 'url': None}, 'poll': {'title': film, 'winner': ana, 'kernels': 12}}}
    card = {'title': 'June', 'films': 26, 'together': 9, 'lines': [['Most films', f'{ana} and Bo, 8'], ['Oldest', f'{film}, 1927'], ['Keys taken', f'AFI Silver by {ana}']]}
    share = lambda **kw: embeds.rsvp_share_embed({'user': ana, 'items': [{**when, 'title': film, 'status': 'going', **kw}]})
    asks = lambda **kw: {'by': ana, 'note': 'Rush line?', 'card': {**show_, 'going': [{'name': ana}] * n, 'maybe': []}, 'started': False, **kw}
    seen = [{**when, 'showtime_id': i, 'title': film, 'status': 'went', 'poster_url': None} for i in range(n)]
    wants_ = [{'movie_id': i, 'title': film, 'year': '1953', 'source': None, 'next_showtime': {'start_time': when['start_time'], 'theatre': {'name': 'AFI Silver'}}} for i in range(n)]
    pair = {'name': 'Bo', 'user_id': 2, 'both_going': [{**when, 'title': film}] * n, 'they_go_you_want': [{**when, 'title': film}] * n, 'you_go_they_want': [{**when, 'title': film}] * n,
            'seen_together': [{**when, 'title': film}] * n, 'both_want': [{'movie': {'title': film}, 'next': {**when}}] * n, 'taste': {'score': 50, 'shared': ['Horror'] * n}}
    stat = {'picture': {'poster': None, 'icon': 'calendar'}}
    us = {'name': film, 'emoji': None, 'description': film, 'members': n + 5, 'named': [ana] * n, 'on_site': 5, 'theatres': [{'short_name': 'Suns'}] * n,
          'announced': ['Suns'], 'month_label': 'June', 'screenings_together': 1, 'member_screenings': n, 'busiest_theatre': {'theatre': {'short_name': 'Suns'}, 'screenings': 3},
          'most_wanted': {'movie': {'title': film}, 'wanters': n, 'next': when['start_time']}, 'top': [{'place': 1, 'name': ana, 'kernels': 30}, {'place': 1, 'name': 'Bo', 'kernels': 30}]}
    places = [{'place': i + 1, 'user': {'name': ana}, 'films': 30 - i, 'theatre': 9} for i in range(min(n, 10))]
    return {
        'tonight': embeds.tonight_embed([show_] * n, wording.tonight([show_, {**show_, 'title': 'Heat'}])[1]),
        'news': embeds.milestones_embed([{'what': 'films', 'name': ana, 'n': 25, 'year': None, 'film': film, 'at': 'AFI Silver'},
                                     {'what': 'key', 'theatre': 'Suns', 'people': [['Bo', 4], [ana, 3]]}] * (n // 2)),
        'a stat': people_embeds.stat_embed({**stat, 'text': f'{ana} has been to the movies eight weeks in a row.', 'number': '8', 'unit': 'weeks', 'film': None}),
        'a stat, about a film': people_embeds.stat_embed({**stat, 'text': f"{ana}'s longest sit this year: {film}, 3h 20m.", 'number': '200', 'unit': 'minutes', 'film': {'title': film}}),
        **{f'stars moved, {i}': wording.stars_moved({'up': i % 2, 'by': 'a star and a half', 'since': day, 'on': '2031-06-18', 'times': times}, i // 2)
           for i, (day, times) in enumerate((d, t) for d in ('2031-06-02', '2030-10-04', '2031-02-01') for t in (None, None, None, None, 3))},
        'month': wording.month(card), 'month, in words': embeds.recap_text(card),
        'the year, for everyone': embeds.everyone_text('2031', [[ana, f'Went back to see {film} again'], ['Bo', 'Two films']] * n, 1000), 'the line over it': wording.EVERYONE,
        'question of the day': embeds.trivia_embed(q, was, posted=True), 'the first question': embeds.trivia_embed(q, None, posted=True),
        'bingo card': embeds.bingo_card_post_embed({'month_label': 'June', 'squares': [{'label': 'On film', 'hint': 'Anything on 35mm or 70mm'}], 'rules': {'line': 5, 'full': 15}}),
        'bingo win': embeds.bingo_win_embed({'name': ana, 'which': 'line', 'month_label': 'June', 'kernels': 5, 'first': True, 'square': 'On film'}),
        'bingo win, full': embeds.bingo_win_embed({'name': ana, 'which': 'full', 'month_label': 'June', 'kernels': 10, 'days_left': 9}),
        'digest': embeds.digest_message(week, line=wording.digest(week)[1])[1],
        'digest, by day': embeds.digest_message({**week, 'layout': 'days', 'sections': [{'key': d, 'title': d, 'rows': [{**show_, 'note': 'last chance'}] * n, 'more': 0, 'path': None} for d in ('Friday 6/20', 'Saturday 6/21')]})[1],
        'new showtimes': embeds.drop_embed({'payload': drop}), 'new showtimes, first': embeds.drop_embed({'payload': {**drop, 'first_scrape': True}}),
        'rsvp': share(), 'rsvp, not alone': share(makes=4), 'rsvp, maybe': share(status='maybe'),
        'rsvps': embeds.rsvp_share_embed({'user': ana, 'items': [{**when, 'title': film, 'status': s} for s in ('going', 'maybe')] * (n // 2)}),
        "who's in": embeds.invite_message(asks(going=True)), "who's in, asked": embeds.invite_message(asks()), "who's in, over": embeds.invite_message(asks(started=True)),
        "who's in, the card": embeds.invite_embed(asks()),
        'poll': embeds.poll_post_embed(poll), 'poll, live': embeds.poll_post_embed({**poll, 'decided': 3, 'live_top': scores[:5]}), 'poll, closed': embeds.poll_post_embed({**poll, 'status': 'closed'}),
        'poll, scored': embeds.poll_post_embed({**poll, 'status': 'scored'}),
        'an answer': embeds.poll_call_embed({**call, 'top': []}), 'an answer, a new leader': embeds.poll_call_embed({**call, 'top': scores[:5], 'changed': True}),
        'an answer nobody had': embeds.poll_call_embed({**call, 'right': [], 'top': []}), 'an answer nobody voted on': embeds.poll_call_embed({**call, 'right': [], 'missed': [], 'top': []}),
        'results': embeds.poll_results_embed({**poll, 'top': scores[:5], 'tied': 1, 'voters': 5, 'winners': [{'question': film, 'answer': film}] * n}),
        'results, tied': embeds.poll_results_embed({**poll, 'top': [scores[0], {**scores[0], 'name': 'Bo'}], 'tied': 2, 'voters': 2}),
        'results, nobody voted': embeds.poll_results_embed({**poll, 'top': [], 'tied': 0, 'voters': 0}),
        'challenge': embeds.challenge_post_embed(duel), 'challenge, a gauntlet': embeds.challenge_post_embed({**duel, 'game': 'Gauntlet: Trivia, Who said it', 'games': 2}),
        'challenge, done': embeds.challenge_post_embed(done), 'challenge, called off': embeds.challenge_post_embed({**duel, 'status': 'cancelled'}),
        'challenge, tied': embeds.challenge_post_embed({**done, 'players': [{**x, 'score': 4, 'winner': True, 'net': 0} for x in done['players']]}),
        'tournament': embeds.tournament_post_embed(cup), 'tournament, under way': embeds.tournament_post_embed({**cup, 'status': 'running', 'matches': bracket}),
        'tournament, done': embeds.tournament_post_embed({**cup, 'status': 'done', 'matches': bracket, 'places': [ana, 'Bo', None], 'came_back': True}),
        'leaderboard': embeds.leaderboard_embed({'rows': places, 'hidden': 0}, 'films', 'month', datetime(2031, 6, 18), wording.board({'rows': places, 'hidden': 0}, 'films', 'month')[0][1]),
        'the club': club_embeds.club_embed(us), 'the club, quiet': club_embeds.club_embed({**us, 'named': [], 'top': [], 'busiest_theatre': None, 'most_wanted': None, 'announced': [],
                                                                                          'member_screenings': 0, 'screenings_together': 0}),
        'the members': club_embeds.members_embed(us), 'the members, on the site': club_embeds.members_embed({'named': [], 'on_site': 3, 'members': 3}),
        "the month's card": club_embeds.month_embed(card, now=True, picture='x.png'), "the month's card, in words": club_embeds.month_embed(card),
        "the keys' map": club_embeds.keys_embed({'held': [{'name': ana, 'theatres': ['Suns']}], 'takes': 3}, 'x.png'),
        'keys': embeds.keys_text({'held': [{'name': ana, 'theatres': ['Suns', 'AFI Silver']}] * n, 'takes': 3, 'closest': {'name': 'Bo', 'holder': ana, 'theatre': 'Suns', 'behind': 1}}),
        'keys, none': embeds.keys_text({'held': [], 'takes': 3}),
        'a profile': people_embeds.profile_embed({'user': {'id': 1, 'name': ana, 'letterboxd_username': 'x'}, 'genres': [{'label': 'Horror'}] * n, 'kernels': {'kernels': 9},
                                                  'watchlist_count': 1, 'upcoming_rsvps': 2}),
        'stubs': people_embeds.stubs_embed({'name': ana, 'user_id': 1, 'own': False, 'items': seen, 'films': [], 'counts': {'films': n, 'year': 2031, 'top': {'name': 'AFI', 'visits': 3}}}),
        'a watchlist': people_embeds.watchlist_embed(wants_, ana),
        'compared': people_embeds.compare_embed(pair, by=ana), 'compared, nothing in common': people_embeds.compare_embed({'name': 'Bo'}, by=ana),
        'an alert': embeds.alerts_embed([{'headline': f'{film} is playing', 'detail': 'Fri 6/20 at AFI Silver', 'url': 'https://x.test/1', 'kind': 'watchlist'}]),
        'did you make it': __import__('features.alerts', fromlist=['x']).attendance_embed([{**when, 'showtime_id': 1, 'title': film}]),
        'did you make it, two': __import__('features.alerts', fromlist=['x']).attendance_embed([{**when, 'showtime_id': 1, 'title': film, 'letterboxd': {'rating': 4}}] * 2),
        'the owner, a theatre': embeds.error_embed({'payload': {'theatre_name': 'AFI Silver', 'error': 'timed out'}}), 'the owner': embeds.owner_embed('AMC accepted the API key.'),
        'missing something': embeds.missing_permissions_embed(film, SimpleNamespace(mention='#movies'), ['Send Messages', 'Attach Files']),
        'hello': embeds.joined_server_embed(),
        '/cinemabot': embeds.desk_embed(SimpleNamespace(mention='#movies')), '/cinemabot, quiet': embeds.desk_embed(),
    }


def in_full(post):
    if isinstance(post, str):
        return post
    return '\n'.join(str(v) for v in (post.title, post.description, *(x for f in post.fields for x in (f.name, f.value)), post.footer.text) if v)


def test_posts_are_plain(w):
    """The owner's rule for anything the bot posts by itself: it says what it has to and stops. A leaderboard is
    a leaderboard. No em dashes, no exclamation marks, no filler, and no emoji but a kernel by its number."""
    for name, post in the_posts().items():
        text = in_full(post)
        assert not re.search(r'—|!|\b(?:exciting|don\'t miss|amazing|dive in|unlock|journey|celebrate|congrat)', text, re.I), (name, text)
        assert not re.search(r'(?<!\d )🍿|[\U0001F000-\U0001F37E\U0001F380-\U0001FAFF\u2600-\u2712\u2714-\u27BF]', text), (name, text)
        assert not re.search(r'\bNone\b|\bno of\b|  |\.\.| ,|(?<!as )(?<!everyone gets )\b(?:they|their|he|she|his|her)\b', text), (name, text)
        assert len(text) < (2000 if name.startswith('digest') else 700 if name == 'compared' else 500), (name, len(text))


WHICH = {'question of the day': 'trivia', 'the first question': 'trivia', 'poll': 'poll', 'results': 'poll', 'challenge': 'challenge', 'tournament': 'tournament',
         'news': 'stub', 'a stat': 'calendar', 'a stat, about a film': None, 'the owner, a theatre': 'warning', 'missing something': 'lock'}


def test_a_games_post_starts_with_its_icon(w):
    """One a post, before the first line, so you can tell in the channel which game it is. Everything else has none, but the
    first three on a board. While Discord doesn't have them, the same words without."""
    import icon_set
    from discord_phone import OWN_ICON, check
    plain = the_posts()
    icon_set._have.update({p.stem: f'<:cc_{p.stem}_0000:{i}>' for i, p in enumerate(sorted(icon_set.FOLDER.glob('*.png')), 1410000000000000001)})
    for name, post in the_posts().items():
        text, which = in_full(post), WHICH.get(name, WHICH.get(name.split(',')[0]))
        if name == 'leaderboard':
            assert [x.split(' ')[0] for x in post.description.split('\n')[:2]] == [icon_set.icon('place_1'), icon_set.icon('place_2')], text
        elif which:
            assert post.description.startswith(icon_set.icon(which) + ' ') and len(OWN_ICON.findall(text)) == 1, (name, text)
            assert OWN_ICON.sub('', text).replace('\n ', '\n').strip() == in_full(plain[name]).strip(), (name, text)
        elif not name.startswith('bingo'):
            assert not OWN_ICON.search(text), (name, text)
        if not isinstance(post, str):
            check(embed=post)


@pytest.mark.parametrize('ana, film, n', [
    ('*Ana* [x](http://y.z)', '__M__ `A` S||H', 2),                      # names and titles with markdown in them
    ('A' * 80, 'The Assassination of Jesse James by the Coward ' * 4, 2),
    ('A' * 80, '*' * 200, 40),                                           # a lot of everything
])
def test_posts_fit_and_show_names_as_theyre_written(w, ana, film, n):
    """Discord refuses a whole message over one part that's too long, and draws a name with stars in it as bold."""
    for name, post in the_posts(ana, film, n).items():
        if isinstance(post, str):
            assert 0 < len(post) <= (4096 if name.startswith('keys') else 2000), (name, len(post))       # (the keys go in an embed)
        else:
            assert len(post) <= 6000 and len(post.title or '') <= 256 and len(post.description or '') <= 4096 and len(post.footer.text or '') <= 2048, (name, len(post))
            assert len(post.fields) <= 25 and all(0 < len(f.name) <= 256 and 0 < len(f.value) <= 1024 for f in post.fields), name
        drawn = post if isinstance(post, str) else '\n'.join([post.title or '', post.description or '', *(f.value for f in post.fields)])
        if '[x]' in ana and name not in ('month, in words', 'question of the day', 'the first question', 'an alert', 'did you make it'):
            assert ana not in drawn and film not in drawn, (name, drawn)
