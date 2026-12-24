"""/cinemabot, and what the bot puts in the channel by itself, besides the games
(features/front_desk.py): what's on tonight, and milestones."""
import asyncio
import re
from types import SimpleNamespace

import discord
import pytest

from discord_phone import Phone
from helpers import FakeInteraction, H, client, items_of, patch_bot, patch_bot_api, press
from news_club import c, clock, saw, says, show, wants  # noqa: F401 — fixtures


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


class Channel:
    ids = iter(range(5000, 9000))

    def __init__(self, cid=77):
        self.id, self.name, self.mention, self.up, self.sent = cid, 'movies', f'<#{cid}>', {}, 0
        self.guild = SimpleNamespace(id=900, name='Club', me=object(), member_count=4)
        self.refuses = None                            # what Discord says to a message with a picture

    def get_partial_message(self, mid):
        return Message(self, mid)

    async def send(self, content=None, *, allowed_mentions, **said):
        assert allowed_mentions.everyone is False and allowed_mentions.users is False
        if self.refuses and said.get('files'):
            raise self.refuses
        self.sent += 1
        m = Message(self, next(self.ids), content=content, **said)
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
    assert bo.labels == ["What's on tonight", 'For you', 'Films', 'My plans', 'My watchlist', 'My stubs', 'My Letterboxd', 'Leaderboard',
                         'Our theatres', 'Games', 'Polls', 'Help', 'Where answers start', 'Open the site']
    assert bo.embed.description == 'Only you see this menu.' and not bo.embed.footer.text
    shared_servers(w)[900]['counts'] = True
    bo.type(w.desk.cinemabot)
    assert bo.embed.description.startswith('Saw something? Post the ticket in <#77>, or just type it.') and 'Groq' in bo.embed.footer.text


def test_its_buttons_leave_the_menu_as_it_is(w):
    """The ones that answer in a message of their own."""
    bo = Phone('bo', uid=72).type(w.desk.cinemabot)
    was = bo.menu.text
    bo.press('My stubs')
    assert len(bo.also) == 1 and bo.menu.text == was and bo.channel.up == []


def test_the_bot_never_posts_it_by_itself(w):
    w.passes(3)
    assert w.ch.up == {} and w.ch.sent == 0


def test_its_buttons_answer_only_whoever_presses(w):
    show('GILDA', hour=21), show('LATE SHOW', day=1, hour=0, minute=30), show('TOMORROW', day=1)
    saw(w.c, 'Bo', 2), wants(w.c, 'Bo', 'GILDA')
    patch_bot(club_now=lambda gid=None: __import__('places').now_in())
    answers = {}
    for what in w.desk.DESK:
        it = press(w.desk.DeskButton, f'desk:{what}', FakeInteraction(uid=72, name='bo'))
        assert it.sent[0][0] == 'defer' and all(kw.get('ephemeral') for _, _, kw in it.sent), what
        text, kw = it.last[1], it.last[2]
        answers[what] = str(text or '') + str(kw['embed'].to_dict() if kw.get('embed') else kw.get('content') or '')
    assert 'home 0' in answers['stubs'] and 'Bo' in answers['board'] and 'GILDA' in answers['watchlist'].upper()
    assert 'Letterboxd' in answers['letterboxd'] and 'Play' in answers['play'] and 'No open polls' in answers['polls']
    assert 'Nobody holds a key yet. 3 visits' in answers['map']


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
    assert m.said['content'] == '🎬 **Bo**: 10 films this year\n🔑 AFI Silver: **Cy** 3' and w.ch.sent == 1
    [file] = m.said['files']
    assert png(file) and file.description == m.said['content']


def png(file):
    return file.fp.read()[:4] == b'\x89PNG'


def test_a_milestone_without_a_key_has_no_picture(w, monkeypatch):
    saw(w.c, 'Bo', 9), saw(w.c, 'Cy', 2, theatre='afi')
    w.passes()
    saw(w.c, 'Bo')
    w.passes()
    assert [m.said.keys() for m in w.ch.up.values()] == [{'content'}]
    saw(w.c, 'Cy', theatre='afi', day=-2)
    monkeypatch.setattr(w.bot.api, 'picture', nothing)                 # it couldn't be drawn: the words go out anyway
    w.passes()
    assert [m.said for m in w.ch.up.values()][1:] == [{'content': '🔑 AFI Silver: **Cy** 3'}]


async def nothing(path, **params):
    return None


def test_our_theatres(w, monkeypatch):
    saw(w.c, 'Cy', 3, theatre='afi'), saw(w.c, 'Cy', 3, theatre='suns'), saw(w.c, 'Bo', 3, theatre='avalon')
    ask = lambda: press(w.desk.DeskButton, 'desk:map', FakeInteraction(uid=72, name='bo')).last[2]
    said = ask()
    assert said['embed'].description == '🔑 **Cy**: AFI Silver, Suns\n🔑 **Bo**: Avalon' and said['embed'].image.url == 'attachment://theatres.png'
    assert png(said['file']) and said['ephemeral'] is True
    monkeypatch.setattr(w.bot.api, 'picture', nothing)
    said = ask()
    assert 'file' not in said and not said['embed'].image.url and 'Suns' in said['embed'].description


# ─── The month's card ─────────────────────────────────────────────────────────

def test_the_months_card(w):
    saw(w.c, 'Bo', 3, theatre='afi')
    w.clock(day=13)                                                    # July 1
    w.passes(3)
    [m] = w.ch.up.values()
    [file] = m.said['files']
    assert m.said['content'] is None and png(file) and file.filename == '2031-06.png'
    assert file.description == '**June**: 3 films\nMost films: Bo, 3\nKeys taken: AFI Silver by Bo' and w.ch.sent == 1


def test_the_months_card_in_words(w, monkeypatch):
    saw(w.c, 'Bo', 3, day=195)
    monkeypatch.setattr(w.bot.api, 'picture', nothing)
    w.clock(day=197)                                                   # January 1: the year's as well
    w.passes(2)
    [m] = w.ch.up.values()
    assert m.said == {'content': '**December**: 3 films\nMost films: Bo, 3\n\n**2031**: 3 films\nMost films: Bo, 3'}


def test_where_the_bot_cannot_attach_files_the_words_go_out(w):
    saw(w.c, 'Bo', 2, theatre='afi')
    w.passes()
    w.ch.refuses = discord.Forbidden(SimpleNamespace(status=403, reason=''), 'Missing Permissions')
    saw(w.c, 'Bo', theatre='afi', day=-2)
    w.passes(2)
    assert [m.said for m in w.ch.up.values()] == [{'content': '🔑 AFI Silver: **Bo** 3'}]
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
        'bingo win': embeds.bingo_win_embed({'name': 'Ana', 'which': 'full', 'month_label': 'June', 'kernels': 10}),
        'trivia': embeds.trivia_embed(q, None, title='🧠 Question of the day'),
        'month': embeds.recap_text({'title': 'June', 'films': 26, 'together': 9, 'lines': [['Most films', 'Ana, 8'], ['Keys taken', 'AFI Silver by Bo']]}),
        'keys': embeds.keys_text({'held': [{'name': 'Ana', 'theatres': ['Suns']}], 'takes': 3}),
        'keys, none': embeds.keys_text({'held': [], 'takes': 3}),
        '/cinemabot': embeds.desk_embed(SimpleNamespace(mention='#movies')),
        '/cinemabot, quiet': embeds.desk_embed(),
    }
    for name, post in posts.items():
        text = post if isinstance(post, str) else ' '.join(str(v) for v in (post.title, post.description, post.footer.text) if v)
        assert not re.search(r'—|!|\b(?:exciting|don\'t miss|amazing|dive in|unlock|journey|celebrate|congrat)', text, re.I), (name, text)
        assert len(text) < 400, name
