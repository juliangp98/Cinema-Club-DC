"""What the bot puts in the channel by itself, besides the games (features/front_desk.py): the
message with buttons, what's on tonight, and milestones."""
import asyncio
import re
from types import SimpleNamespace

import discord
import pytest

from helpers import FakeInteraction, H, client, items_of, patch_bot, patch_bot_api, press
from news_club import c, clock, saw, says, show, wants  # noqa: F401 — fixtures

PINS = 1 << 51


def refused(what=discord.Forbidden, status=403):
    return what(SimpleNamespace(status=status, reason=''), 'no')


class Message:
    def __init__(self, channel, mid, **said):
        self.channel, self.id, self.said, self.pinned, self.edits = channel, mid, said, False, 0

    async def pin(self):
        self.channel.tries += 1
        if self.channel.no_pins:
            raise self.channel.no_pins
        self.pinned = self.channel.up[self.id].pinned = True

    async def edit(self, **said):
        if self.id not in self.channel.up:
            raise refused(discord.NotFound, 404)
        self.channel.up[self.id].said.update(said)
        self.channel.up[self.id].edits += 1

    async def delete(self):
        if self.channel.up.pop(self.id, None) is None:
            raise refused(discord.NotFound, 404)


class Channel:
    ids = iter(range(5000, 9000))

    def __init__(self, cid=77, perms=PINS):
        self.id, self.name, self.mention, self.perms, self.up, self.no_pins, self.sent, self.tries = cid, 'movies', f'<#{cid}>', perms, {}, None, 0, 0
        self.guild = SimpleNamespace(id=900, name='Club', me=object(), member_count=4)

    def permissions_for(self, me):
        p = discord.Permissions(self.perms)
        p.update(view_channel=True, send_messages=True, embed_links=True, add_reactions=True, read_message_history=True, manage_webhooks=True,
                 create_public_threads=True, send_messages_in_threads=True)
        return p

    def get_partial_message(self, mid):
        return Message(self, mid)

    async def send(self, content=None, *, allowed_mentions, **said):
        assert allowed_mentions.everyone is False and allowed_mentions.users is False
        self.sent += 1
        m = Message(self, next(self.ids), content=content, **said)
        self.up[m.id] = m
        return m


@pytest.fixture
def w(c, clock, monkeypatch):  # noqa: F811
    """The club's bot, its channel (77), another one (78), and what it has reported missing."""
    from features import front_desk, shared, servers
    bot = patch_bot_api()
    channels = {77: Channel(), 78: Channel(78)}
    here = [77]
    monkeypatch.setattr(shared, '_servers', {900: {'group_id': 1, 'channel_id': 77, 'home': True}})
    monkeypatch.setattr(shared.client, 'get_channel', channels.get)
    monkeypatch.setattr(shared.client, 'get_guild', lambda gid: channels[77].guild)
    patch_bot(channel_for=lambda gid: channels[here[0]] if gid == 1 else None)
    for kept in (front_desk._shown, front_desk._no_room, front_desk._said, shared._unmarked):
        kept.clear()
    missing = []

    async def report(guild_id, guild, channel, what):
        missing.append(what)
    monkeypatch.setattr(servers, '_report', report)

    def passes(n=1):
        from app import app, db, BotSetting
        for _ in range(n):
            with app.app_context():
                BotSetting.query.filter_by(key='games_tick_at').delete()
                db.session.commit()
            asyncio.run(bot.games_loop.coro())
    return SimpleNamespace(c=c, bot=bot, channels=channels, ch=channels[77], here=here, missing=missing, passes=passes, clock=clock, desk=front_desk)


def switch(w, **on):
    assert client(w.c['Ana']).put(f"/api/groups/{w.c['slug']}", json=on).status_code == 200


def settings(w):
    return client(w.c['Ana']).get(f"/api/groups/{w.c['slug']}").json


def labels(m):
    return [i.label for i in items_of(m.said['view'])]


# ─── The message with buttons ───────────────────────────────────────────────────────

def test_it_goes_up_once_and_is_pinned(w):
    w.passes(3)
    [m] = w.ch.up.values()
    assert m.pinned and w.ch.sent == w.ch.tries == 1 and m.edits == 0 and w.missing == []
    assert m.said['embed'].description == 'Saw something? Post the ticket in <#77>, or just type it.'
    assert labels(m) == ["What's on tonight", 'My stubs', 'Leaderboard', 'Add my Letterboxd', 'Open the site']
    w.desk._shown.clear()                                    # the bot restarts: it says the same thing, in today's words
    w.passes(2)
    assert m.edits == 1 and w.ch.sent == 1
    switch(w, count_posts=False)
    w.passes(2)
    assert m.edits == 2 and 'ticket' not in m.said['embed'].description and not m.said['embed'].footer.text


def test_without_pin_messages_it_goes_up_all_the_same(w):
    from features import servers
    w.ch.perms = 0
    w.passes(3)
    [m] = w.ch.up.values()
    assert not m.pinned and w.ch.tries == 0 and w.missing == [] and servers.missing_permissions(w.ch) == []
    assert settings(w)['pin_post'] is True and client(w.c['Ana']).get(f"/api/groups/{w.c['slug']}/discord").json['unpinned'] is True
    w.ch.perms = discord.Permissions(administrator=True).value          # an admin lets it: the same message
    w.passes(3)
    assert m.pinned and w.ch.sent == w.ch.tries == 1
    m.pinned = False                                         # someone takes it off again: that's theirs to say
    w.desk._shown.clear()
    w.passes(3)
    assert not m.pinned and w.ch.sent == 1 and settings(w)['pin_post'] is True


def test_when_discord_will_not_pin_it(w):
    """The channel has all the pins it can, or a rule for this channel says no."""
    w.ch.no_pins = refused(discord.HTTPException, 400)
    w.passes(4)
    [m] = w.ch.up.values()
    assert not m.pinned and w.ch.sent == w.ch.tries == 1 and settings(w)['pin_post'] is True


def test_when_discord_has_a_bad_minute(w):
    w.ch.no_pins = refused(discord.DiscordServerError, 503)
    w.passes(2)
    [m] = w.ch.up.values()
    w.ch.no_pins = None
    w.passes(2)
    assert m.pinned and w.ch.sent == 1 and w.ch.tries == 3 and settings(w)['pin_post'] is True


def test_the_server_is_disconnected(w):
    """Another club's: the one it left there comes down."""
    import json
    from app import app, db, BotSetting, Group
    m = asyncio.run(w.channels[78].send('x', allowed_mentions=discord.AllowedMentions.none()))
    with app.app_context():
        g = Group(name='Other', slug='other', city='dc', pin_post=True)
        db.session.add(g)
        db.session.flush()
        for gid, channel in ((g.id, 78), (g.id + 1, 9999)):                 # (and one in a server the bot isn't in now)
            db.session.add(BotSetting(key=f'pinned:{gid}', value=json.dumps({'message_id': str(m.id), 'channel_id': str(channel)})))
        db.session.add(Group(name='Third', slug='third', city='dc'))
        db.session.commit()
    w.passes(2)
    assert w.channels[78].up == {} and len(w.ch.up) == 1
    assert client().get('/api/internal/games/posts', query_string={'group_id': 1}, headers=H).json['left'] == []


def test_someone_deletes_it(w):
    w.passes()
    w.ch.up.clear()
    w.desk._shown.clear()                                    # …while the bot was off
    w.passes(3)
    assert w.ch.up == {} and w.ch.sent == 1 and settings(w)['pin_post'] is False


def test_switched_off_it_comes_down(w):
    w.passes()
    switch(w, pin_post=False)
    w.passes(2)
    assert w.ch.up == {} and w.ch.sent == 1
    switch(w, pin_post=True)
    w.passes(2)
    assert len(w.ch.up) == 1 and w.ch.sent == 2


def test_the_bot_moves_to_another_channel(w):
    w.passes()
    w.here[0] = 78
    w.passes(3)
    assert w.ch.up == {} and [m.pinned for m in w.channels[78].up.values()] == [True] and w.channels[78].sent == 1
    assert settings(w)['pin_post'] is True


def test_the_site_does_not_hear_it_went_up(w, monkeypatch):
    """The next pass marks it, and doesn't put up another."""
    post, down = w.bot.api._send, [True]

    async def send(method, path, payload=None, **kw):
        if path == '/api/internal/pin' and down.pop() if down else False:
            raise RuntimeError('no answer')
        return await post(method, path, payload, **kw)
    monkeypatch.setattr(w.bot.api, '_send', send)
    w.passes(3)
    assert len(w.ch.up) == 1 and w.ch.sent == 1


def test_its_buttons_answer_only_whoever_presses(w):
    show('GILDA', hour=21), show('LATE SHOW', day=1, hour=0, minute=30), show('TOMORROW', day=1)
    saw(w.c, 'Bo', 2)
    patch_bot(club_now=lambda gid=None: __import__('places').now_in())
    answers = {}
    for what in w.desk.DESK:
        it = press(w.desk.DeskButton, f'desk:{what}', FakeInteraction(uid=72, name='bo'))
        assert it.sent[0][0] == 'defer' and all(kw.get('ephemeral') for _, _, kw in it.sent), what
        answers[what] = str(it.last[2]['embed'].to_dict())
    assert 'GILDA' in answers['tonight'] and 'LATE SHOW' in answers['tonight'] and 'TOMORROW' not in answers['tonight']
    assert 'home 0' in answers['stubs'] and 'Bo' in answers['board']


# ─── Tonight ──────────────────────────────────────────────────────────────────

def pinless(w):
    switch(w, pin_post=False)
    return w


def test_tonight_goes_up_and_keeps_up(w):
    pinless(w)
    red = show('THE RED SHOES', format_label='35mm')
    show('ERASERHEAD', hour=20, minute=0, theatre='suns')
    says(w.c, 'Bo', red), says(w.c, 'Cy', red, 'maybe'), wants(w.c, 'Ana', 'ERASERHEAD')
    w.passes(3)
    [m] = w.ch.up.values()
    assert m.edits == 0 and m.said['embed'].title == 'Tonight'
    assert re.sub(r'\(http\S+\)', '', m.said['embed'].description) == (
        '**7:15** [THE RED SHOES], AFI, 35mm\nGoing: Bo. Maybe: Cy\n\n**8:00** [ERASERHEAD], SUNS\nWatchlist: Ana')
    assert labels(m) == ["I'm in, 7:15", "I'm in, 8:00"]
    from features import threads
    press(threads.ThreadRsvpButton, items_of(m.said['view'])[0].custom_id, FakeInteraction(uid=71, name='ana'))
    w.passes(2)
    assert m.edits == 1 and 'Going: Bo, Ana. Maybe: Cy' in m.said['embed'].description
    w.clock(hour=19, minute=30)
    w.passes(2)
    assert m.edits == 2 and labels(m) == ["I'm in, 8:00"] and w.ch.sent == 1
    w.ch.up.clear()                                          # someone deletes it
    w.clock(hour=20, minute=30)
    w.passes(2)
    assert w.ch.sent == 1


def test_tonight_stays_right_where_it_went_up(w):
    """The bot moves to another channel in the afternoon."""
    pinless(w)
    red = show('THE RED SHOES')
    says(w.c, 'Bo', red)
    w.passes(2)
    [m] = w.ch.up.values()
    w.here[0] = 78
    for n in (1, 2):
        says(w.c, 'Bo' if n == 2 else 'Cy', red, 'maybe')
        w.passes(2)
        assert m.edits == n and w.channels[78].sent == 0
    assert 'Maybe: ' in m.said['embed'].description and 'Going' not in m.said['embed'].description


def test_how_tonight_reads():
    import embeds
    row = lambda title, start, **kw: {'showtime_id': 1, 'title': title, 'start_time': f'2031-06-{start}:00', 'theatre': 'AFI', 'format_label': None, 'note': None, 'open': True,
                                      **{k: [] for k in ('going', 'maybe', 'watch')}, **{f'{k}_more': 0 for k in ('going', 'maybe', 'watch')}, **kw}
    two = [row('A *STAR*', '18T14:00', going=[f'P{i}' for i in range(10)], going_more=2), row('B', '18T19:00', note='sold out', watch_more=3), row('C' * 90, '18T19:00')]
    e = embeds.tonight_embed(two)
    assert e.title == 'Today' and '**2:00 PM** [A \\*STAR\\*]' in e.description
    assert 'Going: P0, P1, P2, P3, P4, P5, P6, P7 +2 · +2 on the site' in e.description and ', AFI, sold out\nWatchlist: 3 on the site' in e.description
    assert embeds.im_in(two)[:2] == ["I'm in, 2:00 PM", "I'm in, B"] and len(embeds.im_in(two)[2]) == 80      # two at seven: by name
    late = [row('A', '18T21:00'), row('B', '19T00:30')]
    assert embeds.tonight_embed(late).title == 'Tonight' and embeds.im_in(late) == ["I'm in, 9:00 PM", "I'm in, 12:30 AM"]


# ─── Milestones ───────────────────────────────────────────────────────────────

def test_milestones_in_one_message(w, monkeypatch):
    pinless(w)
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
    assert m.said['content'] == '🎬 **Bo**: 10 films this year\n🔑 AFI: **Cy** 3' and w.ch.sent == 1


def test_one_of_them_failing_leaves_the_rest_alone(w, monkeypatch):
    says(w.c, 'Bo', show('THE RED SHOES'))
    monkeypatch.setattr(w.desk, 'desk_view', None)           # the message with buttons breaks
    w.passes()
    assert [m.said['embed'].title for m in w.ch.up.values()] == ['Tonight']


def test_keeping_your_name_out_from_discord(w):
    from features import alerts
    it = FakeInteraction(uid=72, name='bo')
    asyncio.run(alerts.notifications_cmd.callback(it))
    button = next(i for i in items_of(it.last[2]['view']) if getattr(i, 'label', '') == 'Milestones: on')
    asyncio.run(button.callback(it))
    assert 'Milestones: off' in [getattr(i, 'label', '') for i in items_of(it.last[2]['view'])] and '⬜ Milestones' in str(it.last[2]['embed'].to_dict())
    from app import app, db, User, share_prefs
    with app.app_context():
        assert share_prefs(db.session.get(User, w.c['Bo']))['milestones'] == 'never'


# ─── How the channel's posts read ─────────────────────────────────────────────

def test_posts_are_plain():
    """The owner's rule for anything the bot posts by itself: it says what it has to and stops. A leaderboard is
    a leaderboard. No em dashes, no exclamation marks, no filler."""
    import embeds
    q = {'id': 1, 'prompt': 'Q', 'options': ['a', 'b', 'c', 'd'], 'kind': 'quote', 'difficulty': 'easy', 'kernels': 1}
    square = {'emoji': '🎞️', 'label': 'On film', 'hint': 'Anything on 35mm or 70mm'}
    duel = {'game': 'Trivia', 'by': 'Ana', 'games': 1, 'questions': 5, 'stake': 10, 'pot': 20, 'status': 'done', 'challenge_id': 1, 'seats_left': 0,
            'backing': {'count': 0, 'open': False, 'total': 0},
            'players': [{'name': 'Ana', 'status': 'done', 'score': 4, 'winner': True, 'net': 10}, {'name': 'Bo', 'status': 'done', 'score': 2, 'net': -10}]}
    poll = {'poll_id': 1, 'title': 'Golden Globes', 'categories': 2, 'status': 'open', 'how': 'One kernel for each right pick.', 'creator': 'Ana'}
    posts = {
        'bingo card': embeds.bingo_card_post_embed({'month_label': 'June', 'squares': [square], 'rules': {'line': 5, 'full': 15}}),
        'challenge': embeds.challenge_post_embed(duel),
        'poll': embeds.poll_post_embed(poll),
        'poll, closed': embeds.poll_post_embed({**poll, 'status': 'closed'}),
        'poll, an answer': embeds.poll_call_embed({**poll, 'question': 'Best Drama', 'answer': 'X', 'right': [{'name': 'Ana', 'kernels': 2}], 'missed': [], 'decided': 1, 'of': 2}),
        'poll, results': embeds.poll_results_embed({**poll, 'top': [{'name': 'Ana', 'kernels': 4, 'correct': 2}], 'voters': 1}),
        'news': embeds.news_message([{'what': 'films', 'name': 'Ana', 'n': 25, 'year': None}, {'what': 'key', 'theatre': 'AFI', 'people': [['Bo', 4], ['Ana', 3]]}]),
        'bingo win': embeds.bingo_win_embed({'name': 'Ana', 'which': 'full', 'month_label': 'June'}),
        'trivia': embeds.trivia_embed(q, None, title='🧠 Question of the day'),
        'desk': embeds.desk_embed(SimpleNamespace(mention='#movies'), True),
        'desk, quiet': embeds.desk_embed(SimpleNamespace(mention='#movies'), False),
    }
    for name, post in posts.items():
        text = post if isinstance(post, str) else ' '.join(str(v) for v in (post.title, post.description, post.footer.text) if v)
        assert not re.search(r'—|!|\b(?:exciting|don\'t miss|amazing|dive in|unlock|journey|celebrate|congrat)', text, re.I), (name, text)
        assert len(text) < 400, name
