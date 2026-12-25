"""Films people watched, in the club's channel: the bot reads Filmlinkd's posts and answers
with reactions; a tap says where it was; the real bot against the real backend."""
import asyncio
import itertools
import time
from datetime import timedelta
from types import SimpleNamespace

import discord
import pytest

from helpers import FakeInteraction, items_of, patch_bot, patch_bot_api
from letterboxd_club import DISCORD, STAR, TODAY, attendance, channel, club, filmlinkd, message_id, showing  # noqa: F401 — fixtures

ME, HERE = 4242, 77
IDS = [int(message_id(n)) for n in range(10)]                               # post n's message id


def run(coro):
    return asyncio.run(coro)


class Post:
    """A message in the channel; `reactions` as people would see the bot's."""
    def __init__(self, room, mid, embed, author, reactions=()):
        self.channel, self.id, self.guild, self.webhook_id = room, mid, room.guild, None
        self.author = SimpleNamespace(id=author, bot=True)
        self.embeds = [SimpleNamespace(author=SimpleNamespace(name=embed['author_name'], url=embed['author_url']),
                                       title=embed['title'], url=embed['url'], description=embed['description'])] if embed else []
        self.mine, self.theirs, self.replies = [], list(reactions), []

    @property
    def reactions(self):
        return [SimpleNamespace(emoji=e, me=True) for e in self.mine] + [SimpleNamespace(emoji=e, me=False) for e in self.theirs]

    async def reply(self, text, **how):
        self.replies.append((text, how))

    async def add_reaction(self, emoji):
        assert emoji not in self.mine
        self.mine.append(emoji)

    async def remove_reaction(self, emoji, member):
        assert member.id == ME                                            # never anyone else's
        self.mine.remove(emoji)


class Room:
    def __init__(self, cid=HERE):
        self.id, self.posts, self.sent = cid, {}, []
        self.guild = SimpleNamespace(id=900, me=None, get_member=lambda i: next((p for p in PEOPLE if p.id == i), None))

    def permissions_for(self, _):
        return discord.Permissions.all()

    async def fetch_message(self, mid):
        return self.posts[mid]

    async def send(self, content, **kw):
        self.sent.append((content, kw))

    async def history(self, limit, oldest_first, after=None, before=None):
        assert limit is None and oldest_first is (before is None or after is not None)
        for mid in sorted(self.posts, reverse=not oldest_first):
            if (after is None or mid > after.id) and (before is None or mid < before.id):
                yield self.posts[mid]


PEOPLE = [SimpleNamespace(id=int(did), name=n.lower(), display_name=n, bot=False, display_avatar=None) for n, did in DISCORD.items()]


@pytest.fixture
def room(channel, monkeypatch):
    from features import shared, stubs
    patch_bot_api()
    room = Room()
    monkeypatch.setattr(shared, '_servers', {900: {'group_id': 1, 'channel_id': HERE}})
    patch_bot(channel_for=lambda gid: room if gid == 1 else None)
    monkeypatch.setattr(type(shared.client), 'user', property(lambda self: SimpleNamespace(id=ME)))
    return SimpleNamespace(**{'c': channel, 'room': room, 's': stubs, 'posts': room.posts})


def says(w, mid=1, author=None, room=None, **film):
    """Filmlinkd posts, and the bot hears it."""
    from features import chat
    film.setdefault('day', TODAY - timedelta(days=1))
    m = w.posts[IDS[mid]] = Post(room or w.room, IDS[mid], filmlinkd(**film), author or w.s.FILMLINKD)
    run(chat.on_message(m))
    return m


def tap(w, name, emoji='🎟️', on=True, mid=1, channel_id=HERE):
    who = next(p for p in PEOPLE if p.display_name == name)
    payload = SimpleNamespace(emoji=discord.PartialEmoji(name=emoji), guild_id=900, channel_id=channel_id, message_id=IDS[mid],
                              user_id=who.id, member=who if on else None)
    run((w.s.on_raw_reaction_add if on else w.s.on_raw_reaction_remove)(payload))


# ─── The reactions ────────────────────────────────────────────────────────────

def test_every_mix_of_reactions_fits_on_a_post():
    """Discord takes each emoji once, and twenty of them."""
    import json
    import pathlib
    import stub_emoji as e
    slugs = [t['slug'] for c in json.loads((pathlib.Path(__file__).parents[2] / 'backend/cities.json').read_text())['cities'] for t in c['theatres']]
    assert 'afi' in slugs
    for slug, fmt, late, first in itertools.product([*slugs, None], [None, *e.FORMATS], (True, False), (True, False)):
        got = [e.plain(x) for x in e.of({'place': 'theatre', 'theatre': slug, 'format': fmt, 'midnight': late, 'first': first, 'ask': False, 'which': not slug})]
        assert len(got) == len(set(got)) <= 20 and got[0] == e.plain(e.TICKET), slug
        assert not slug or len(got) > 1 + bool(fmt) * len(e.FORMATS.get(fmt, ())) + late + first, f'{slug} has no emoji'
    from stubs import FORMATS                                              # the backend's
    assert set(FORMATS) == set(e.FORMATS)


def test_what_a_post_gets(room):
    showing('HEAT', 1995, fmt='70mm', hour=23, days=2)
    assert says(room).mine == ['🎟️', '🇦', '🇫', '🇮', '🥇']
    assert says(room, 2, title='Paddington', year=2014).mine == ['🏠']
    heat = says(room, 3, title='Heat', year=1995)
    assert heat.mine == ['🎟️', '🏠'] and room.room.sent == []
    tap(room, 'Ana', mid=3)
    assert set(heat.mine) == {'🎟️', '🇦', '🇫', '🇮', '7️⃣', '0️⃣', '🌙', '🥇'} and room.room.sent == []      # no message at all


def test_only_filmlinkd_only_in_the_channel(room):
    assert says(room, author=555).mine == []                               # another bot, dressed the same
    assert says(room, 2, room=Room(78)).mine == []
    assert says(room, 3, who='zed').mine == []                             # nobody's Letterboxd here
    assert says(room, 4, title='Paddington', year=2014, verb='follows').mine == []


def test_a_failure_stays_quiet(room, capsys, monkeypatch):
    async def down(*a, **kw):
        raise RuntimeError('backend down')
    monkeypatch.setattr(room.s, 'api', SimpleNamespace(post=down, get=down))
    assert says(room).mine == [] and 'backend down' in capsys.readouterr().out
    tap(room, 'Ana')
    assert room.room.sent == []


# ─── What people type ─────────────────────────────────────────────────────────

class Said(Post):
    """Something a member typed, or a photo they posted."""
    def __init__(self, room, mid, name, text, files=()):
        super().__init__(room, mid, None, 0)
        self.author, self.content = next(p for p in PEOPLE if p.display_name == name), text
        self.mentions, self.reference, self.type, self.attachments = [], None, discord.MessageType.default, list(files)

    async def reply(self, *a, **kw):
        self.channel.sent.append((a, kw))


def types(w, text, name='Bo', mid=1, room=None, files=()):
    from features import chat
    m = w.posts[IDS[mid]] = Said(room or w.room, IDS[mid], name, text, files)
    run(chat.on_message(m))
    return m


def test_a_film_someone_types(room):
    m = types(room, 'saw Vertigo at AFI last night')
    assert m.mine == ['🎟️', '🇦', '🇫', '🇮', '🥇'] and room.room.sent == []
    assert attendance(room.c['Bo'], room.c['VERTIGO']) == ('went', 'message')
    showing('HEAT', 1995, days=60)
    m = types(room, 'watched Heat at home', mid=2)
    assert m.mine == ['🏠']
    tap(room, 'Bo', mid=2)
    assert m.mine == ['🎟️', '❓', '🥇'] or set(m.mine) == {'🎟️', '❓', '🥇'}
    assert types(room, 'watched Heat at home', mid=3, room=Room(78)).mine == []      # another channel


def test_which_theatre_is_only_asked_when_they_tap_it(room):
    showing('HEAT', 1995, days=60)
    m = types(room, 'just got out of Heat')
    assert '❓' in m.mine and room.room.sent == []
    tap(room, 'Ana', '❓')
    assert room.room.sent == []
    tap(room, 'Bo', '❓')
    (text, kw), = room.room.sent
    assert text == 'Bo, which theatre was it?' and kw['reference'] is m
    it = Tap(uid=int(DISCORD['Bo']), name='Bo')
    form = choose(it, kw['view'], 'theatre').last[1]
    form.theatre._value, form.seen_on._value = 'The Senator', ''
    run(form.on_submit(it))
    assert '❓' not in m.mine and m.mine[0] == '🎟️'


PHOTO = SimpleNamespace(url='https://cdn.discordapp.com/attachments/1/2/t.jpg?ex=1', filename='t.jpg', content_type='image/jpeg')


@pytest.fixture
def camera(room, monkeypatch):
    """What a photo shows, as photos.look tells it; `urls`, the ones looked at."""
    import photos
    room.shows, room.urls = None, []
    monkeypatch.setattr(photos, 'look', lambda url, older=False: room.urls.append(url) or room.shows)
    monkeypatch.setattr(__import__('app'), '_tries', {})
    return room


def ticket(**more):
    return {'kind': 'ticket', 'titles': ['VERTIGO'], 'theatre': 'AFI Silver', 'date': (TODAY - timedelta(days=1)).isoformat(), 'time': '19:00', 'format': None, 'print': 'a', **more}


def test_a_photo_of_a_ticket(camera):
    camera.shows = ticket()
    m = types(camera, '', files=[SimpleNamespace(url='x', filename='x.mp4', content_type='video/mp4'), PHOTO, PHOTO])
    assert m.mine == ['🎟️', '🇦', '🇫', '🇮', '🥇'] and camera.room.sent == [] and camera.urls == [PHOTO.url]
    assert attendance(camera.c['Bo'], camera.c['VERTIGO']) == ('went', 'photo')
    camera.shows = None                                                             # anything else: not a word
    assert types(camera, 'look at this', mid=2, files=[PHOTO]).mine == []
    camera.shows = ticket(date=(TODAY + timedelta(days=3)).isoformat(), print='b')
    assert types(camera, '', mid=3, files=[PHOTO]).mine == m.mine and camera.room.sent == []


def test_a_ticket_for_what_film(camera):
    camera.shows = ticket(titles=['MYSTERY MOVIE'])
    m = types(camera, '', files=[PHOTO])
    assert m.mine == ['🤷'] and camera.room.sent == []
    tap(camera, 'Ana', '🤷')
    assert camera.room.sent == []
    tap(camera, 'Bo', '🤷')
    (text, kw), = camera.room.sent
    assert text == 'Bo, what film was it?' and kw['reference'] is m and kw['delete_after'] and not kw['allowed_mentions'].users
    view, ana, bo = kw['view'], Tap(uid=int(DISCORD['Ana']), name='Ana'), Tap(uid=int(DISCORD['Bo']), name='Bo')
    assert run(view.interaction_check(ana)) is False and ana.last[2]['ephemeral'] and run(view.interaction_check(bo))
    run(view.tell.callback(bo))
    form = bo.last[1]
    form.film._value, form.theatre._value, form.seen_on._value = 'Nothing Like It', '', ''
    run(form.on_submit(bo))
    assert "can't find a film" in str(bo.last) and m.mine == ['🤷'] and not bo.gone
    form.film._value = 'vertigo'
    run(form.on_submit(bo))
    assert bo.gone and m.mine == ['🎟️', '🇦', '🇫', '🇮', '🥇'] and attendance(camera.c['Bo'], camera.c['VERTIGO'])[0] == 'went'


def test_fix_can_change_the_film(camera):
    showing('HEAT', 1995)
    m = types(camera, 'saw Vertigo at AFI last night')
    it = Tap(uid=int(DISCORD['Bo']), name='Bo')
    run(camera.s.fix_menu.callback(it, m))
    another = next(b for b in items_of(it.last[2]['view']) if getattr(b, 'label', '') == 'Another film')
    run(another.callback(it))
    form = it.last[1]
    form.film._value, form.theatre._value, form.seen_on._value = 'Heat (1995)', '', ''
    run(form.on_submit(it))
    assert 'HEAT' in str(it.last[2]['embed'].to_dict()) and attendance(camera.c['Bo'], camera.c['VERTIGO']) is None
    m = says(camera, mid=2, title='Paddington', year=2014)                          # Filmlinkd's own: Letterboxd knows what it was
    it = Tap(uid=int(DISCORD['Ana']), name='Ana')
    run(camera.s.fix_menu.callback(it, m))
    assert 'Another film' not in [getattr(b, 'label', '') for b in items_of(it.last[2]['view'])]


def test_talk_never_reaches_the_backend(room, monkeypatch):
    called = []

    async def post(path, *a, **kw):
        called.append(path)
        return {'facts': None}
    monkeypatch.setattr(room.s, 'api', SimpleNamespace(post=post))
    types(room, 'good morning everyone')
    assert called == []
    types(room, 'saw you at the thing', mid=2)
    assert called == ['/api/internal/stubs/message']


def test_a_word_when_their_stars_have_moved(room, monkeypatch):
    """Under the post itself, once, pinging nobody. The reactions are as ever, and no quote is ever rolled for one of Filmlinkd's."""
    from features import chat
    monkeypatch.setattr(chat.random, 'random', lambda: pytest.fail('a quote'))
    monkeypatch.setattr('test_bot_stubs.IDS', [int(message_id(0)), int(message_id(1, 70)), *(int(message_id(n)) for n in range(2, 10))])
    then, now = TODAY - timedelta(days=70), TODAY - timedelta(days=1)
    first = says(room, 1, title='Paddington', year=2014, day=then, marks=STAR * 3)
    assert first.replies == [] and first.mine == ['🏠']
    again = says(room, 2, title='Paddington', year=2014, day=now, marks=STAR * 5)
    [(text, how)] = again.replies
    month = then.strftime('%B' if then.year == now.year else '%B %Y')
    assert text in (f'Up two stars since {month}.', f'Two stars higher than in {month}.') and again.mine == ['🏠'] and room.room.sent == []
    assert how['mention_author'] is False and how['allowed_mentions'].to_dict() == {'parse': []}


@pytest.mark.parametrize('trouble', ['the reply', 'the reaction'])
def test_a_word_that_cant_be_said_is_dropped(room, monkeypatch, capsys, trouble):
    """It isn't tried again; and it doesn't wait for a reaction Discord wouldn't take."""
    monkeypatch.setattr('test_bot_stubs.IDS', [int(message_id(0)), int(message_id(1, 70)), *(int(message_id(n)) for n in range(2, 10))])

    async def refused(self, *a, **kw):
        raise discord.Forbidden(SimpleNamespace(status=403, reason=''), 'Missing Permissions')
    says(room, 1, title='Paddington', year=2014, day=TODAY - timedelta(days=70), marks=STAR * 3)
    with monkeypatch.context() as m:
        m.setattr(Post, 'reply' if trouble == 'the reply' else 'add_reaction', refused)
        again = says(room, 2, title='Paddington', year=2014, day=TODAY - timedelta(days=1), marks=STAR * 5)
    assert 'Missing Permissions' in capsys.readouterr().out
    assert (again.mine, len(again.replies)) == ((['🏠'], 0) if trouble == 'the reply' else ([], 1))
    from features import chat
    run(chat.on_message(again))
    assert len(again.replies) == (0 if trouble == 'the reply' else 1)


def test_a_counted_film_never_sets_off_a_quote(room, monkeypatch):
    from features import chat
    quoted = []
    monkeypatch.setattr(chat, 'TRIGGER_REGEX', __import__('re').compile('vertigo', __import__('re').I))
    monkeypatch.setattr(chat, 'TRIGGER_CHANCE', 1)
    monkeypatch.setattr(chat.random, 'random', lambda: quoted.append(1) or 1)
    types(room, 'saw Vertigo at AFI last night')
    assert quoted == []
    types(room, 'is Vertigo any good', mid=2)
    assert quoted == [1]


def test_whatever_counts_gets_past_the_bots_own_filter():
    from features import stubs
    for says in ('saw', 'I watched', 'just rewatched', 're-watched', 'caught', 'just seen', 'finished watching', 'went to see', 'went to a screening of',
                 'got out of', 'just got back from', 'came home from', 'walked out of'):
        from typed import claims
        assert claims(f'{says} Heat') and stubs.SAYS_SO.search(f'{says} Heat'), says


# ─── Taps ─────────────────────────────────────────────────────────────────────

def test_changing_your_mind(room):
    m = says(room)
    m.theirs = ['🏠', '❤️']
    tap(room, 'Ana', '🏠')
    assert m.mine == ['🏠'] and attendance(room.c['Ana'], room.c['VERTIGO'])[0] == 'missed'
    tap(room, 'Ana', '🏠', on=False)
    assert m.mine == ['🏠', '🎟️'] or set(m.mine) == {'🏠', '🎟️'}


def test_someone_else_was_there(room):
    m = says(room)
    before = list(m.mine)
    tap(room, 'Bo')
    assert attendance(room.c['Bo'], room.c['VERTIGO']) == ('went', 'tap') and m.mine == before and room.room.sent == []
    tap(room, 'Bo', on=False)
    assert attendance(room.c['Bo'], room.c['VERTIGO']) is None
    tap(room, 'Bo', '❤️')
    tap(room, 'Bo', channel_id=78)
    assert attendance(room.c['Bo'], room.c['VERTIGO']) is None


def asked(room):
    """Two theatres had it: the bot asks which. (its view, the options' values)"""
    showing('HEAT', 1995)
    suns = showing('HEAT', 1995, theatre='suns')
    m = says(room, title='Heat', year=1995)
    tap(room, 'Ana')
    (text, kw), = room.room.sent
    assert text == 'Ana, which theatre was it?' and kw['reference'] is m and kw['delete_after'] and not kw['allowed_mentions'].users
    return m, kw['view'], suns


class Tap(FakeInteraction):
    gone = False

    async def delete_original_response(self):
        self.gone = True


def choose(it, view, value, i=0):
    menu = items_of(view)[i]
    menu._values = [value]
    run(menu.callback(it))
    return it


def test_which_theatre(room):
    m, view, suns = asked(room)
    bo, ana = Tap(uid=int(DISCORD['Bo']), name='Bo'), Tap(uid=int(DISCORD['Ana']), name='Ana')
    assert run(view.interaction_check(bo)) is False and bo.last[2]['ephemeral'] and run(view.interaction_check(ana))
    assert len(items_of(view)[0].options) == 3
    choose(ana, view, str(suns))
    assert ana.gone and attendance(room.c['Ana'], suns) == ('went', 'tap') and '☀️' in m.mine


def test_a_theatre_we_dont_list(room):
    m, view, _ = asked(room)
    form = choose(Tap(uid=int(DISCORD['Ana']), name='Ana'), view, 'theatre').last[1]
    form.theatre._value, form.seen_on._value = 'The Senator', ''
    it = Tap(uid=int(DISCORD['Ana']), name='Ana')
    run(form.on_submit(it))
    assert it.gone and m.mine[0] == '🎟️' and '☀️' not in m.mine


def test_fix_this_film(room):
    m = says(room, title='Paddington', year=2014)
    it = Tap(uid=int(DISCORD['Ana']), name='Ana')
    run(room.s.fix_menu.callback(it, m))
    kw = it.last[2]
    assert kw['ephemeral'] and 'at home' in kw['embed'].description
    form = choose(it, kw['view'], 'theatre').last[1]
    form.theatre._value, form.seen_on._value = 'The Senator', ''
    run(form.on_submit(it))
    assert 'The Senator' in it.last[2]['embed'].description and m.mine == ['🎟️', '🥇']
    choose(it, it.last[2]['view'], '35mm', 1)
    assert '35mm' in it.last[2]['embed'].description and '3️⃣' in m.mine
    choose(it, it.last[2]['view'], 'off')
    assert 'Off your stubs' in it.last[2]['embed'].description and m.mine == []
    choose(it, it.last[2]['view'], 'home')
    assert m.mine == ['🏠']
    bo = Tap(uid=int(DISCORD['Bo']), name='Bo')
    run(room.s.fix_menu.callback(bo, m))
    assert "Ana's film" in str(bo.last)
    run(room.s.fix_menu.callback(it, Post(room.room, IDS[9], None, 5)))
    assert 'no film on that message' in str(it.last)


def test_deleted_posts(room):
    from features import threads
    says(room, title='Paddington', year=2014)
    from app import app, Stub
    run(threads.on_raw_message_delete(SimpleNamespace(channel_id=78, message_id=IDS[1])))
    with app.app_context():
        assert Stub.query.count() == 1                                     # another channel
    run(threads.on_raw_message_delete(SimpleNamespace(channel_id=HERE, message_id=IDS[1])))
    with app.app_context():
        assert Stub.query.count() == 0


def test_older_posts_are_counted_without_a_sound(room, monkeypatch):
    monkeypatch.setattr(room.s, 'BATCH', 2)
    old = [int(message_id(n, days=100 - n)) for n in range(5)]
    for n, mid in enumerate(old):
        room.posts[mid] = Post(room.room, mid, filmlinkd(f'Film {n}', 1990, TODAY - timedelta(days=101 - n)), room.s.FILMLINKD if n else 555)
    m = says(room, title='Paddington', year=2014)                          # one it heard as it came
    assert run(room.s.look_back(1, 900)) == 5
    from app import app, Stub
    with app.app_context():
        assert sorted(s.title for s in Stub.query) == ['Film 1', 'Film 2', 'Film 3', 'Film 4', 'Paddington']
    assert room.room.sent == [] and all(room.posts[mid].mine == [] for mid in old) and m.mine == ['🏠']
    assert run(room.s.look_back(1, 900)) == 0                              # and only once
    missed = int(message_id(9))
    room.posts[missed] = Post(room.room, missed, filmlinkd('Brazil', 1985, TODAY), room.s.FILMLINKD)      # while the bot was off
    assert run(room.s.look_back(1, 900)) == 1 and room.posts[missed].mine == []


def test_what_people_posted_before(camera, monkeypatch):
    """Read back from the newest: people still in the server, no reactions, nothing said."""
    from app import app, Stub
    monkeypatch.setattr(camera.s, 'OLDER', 2)
    monkeypatch.setattr(camera.s, 'PAUSE', 0)
    showing('HEAT', 1995, days=60)

    def before(n, name, text='', files=()):
        mid = int(message_id(n, days=n))
        camera.posts[mid] = Said(camera.room, mid, name, text, files)
        return camera.posts[mid]
    old = [before(20, 'Bo', 'watched Heat at home last night'), before(30, 'Ana', 'watched Heat at home'), before(31, 'Ana', 'pizza?'), before(40, 'Bo', 'saw Heat'),
           before(1, 'Bo', files=[PHOTO]), before(2, 'Bo', files=[PHOTO])]
    old[3].author = SimpleNamespace(id=4242, bot=False, name='gone', display_name='Gone')           # has left the server
    now = discord.utils.time_snowflake(discord.utils.utcnow())
    camera.posts[now] = Said(camera.room, now, 'Bo', 'saw Vertigo')                                  # on_message has this one
    assert run(camera.s.read_older(1, 900, 'typed')) == 2 and run(camera.s.read_older(1, 900, 'typed')) == 0
    with app.app_context():
        assert sorted((s.title, s.user_id) for s in Stub.query) == sorted((('HEAT', camera.c['Bo']), ('HEAT', camera.c['Ana'])))
    camera.shows = ticket(date=None)
    assert run(camera.s.read_older(1, 900, 'photos')) == 1 and len(camera.urls) == 1                 # one at a time
    assert run(camera.s.read_older(1, 900, 'photos')) == 1 and len(camera.urls) == 2
    assert run(camera.s.read_older(1, 900, 'photos')) == 0 and len(camera.urls) == 2
    assert attendance(camera.c['Bo'], camera.c['VERTIGO'])[0] == 'went'
    assert camera.room.sent == [] and all(m.mine == [] for m in old)


# ─── While nobody was listening ───────────────────────────────────────────────

@pytest.fixture
def gap(camera, monkeypatch):
    """The bot was heard from an hour ago; `at(minutes, …)`: somebody posts that long ago, and nobody hears it."""
    from app import app, db, BotSetting
    monkeypatch.setattr(camera.s, '_unheard', set())
    monkeypatch.setattr(camera.s, '_up_to_date', {})
    monkeypatch.setitem(camera.s._deaf, 'since', None)
    showing('HEAT', 1995, days=60)
    ids = lambda minutes: discord.utils.time_snowflake(discord.utils.utcnow() - timedelta(minutes=minutes))
    with app.app_context():
        db.session.add(BotSetting(key=f'stubs_heard:1:{HERE}', value=str(ids(60))))
        db.session.commit()

    def at(minutes, name, text='', files=()):
        mid = ids(minutes)
        camera.posts[mid] = Said(camera.room, mid, name, text, files)
        return camera.posts[mid]

    def heard():
        with app.app_context():
            return int(db.session.get(BotSetting, f'stubs_heard:1:{HERE}').value)
    camera.at, camera.ids, camera.heard = at, ids, heard
    camera.films = lambda: _films(camera)
    return camera


def _films(w):
    from app import app, Stub
    names = {v: k for k, v in w.c.items() if k in ('Ana', 'Bo')}
    with app.app_context():
        return sorted((names[s.user_id], s.title, s.source) for s in Stub.query)


def test_films_from_while_the_bot_was_off(gap):
    before = gap.at(90, 'Ana', 'watched Heat at home')                              # heard, and nothing made of it: not read twice
    said = [gap.at(40, 'Bo', 'watched Heat at home'), gap.at(30, 'Ana', 'pizza?'), gap.at(20, 'Ana', 'my night', files=[PHOTO])]
    just_now = gap.at(1, 'Ana', 'watched Heat at home')                             # on_message has this one
    gap.shows = ticket()
    assert run(gap.s.catch_up(1, 900)) == 2
    assert gap.films() == [('Ana', 'VERTIGO', 'photo'), ('Bo', 'HEAT', 'message')] and attendance(gap.c['Ana'], gap.c['VERTIGO']) == ('went', 'photo')
    assert gap.room.sent == [] and all(m.mine == [] for m in (before, *said, just_now))
    assert gap.ids(4) < gap.heard() < just_now.id
    asked = len(gap.urls)
    assert run(gap.s.catch_up(1, 900)) == 0 and len(gap.urls) == asked              # and only once


def test_one_the_site_couldnt_take_is_read_again(gap, monkeypatch):
    from features import chat
    gap.s._up_to_date[1] = 0                                                        # all's been well since it started
    m = gap.at(10, 'Bo', 'watched Heat at home')
    real = gap.s.api.post

    async def restarting(path, *a, **k):
        if path.endswith('stubs/message'):
            raise OSError('the site is restarting')
        return await real(path, *a, **k)
    monkeypatch.setattr(gap.s.api, 'post', restarting)
    run(chat.on_message(m))
    assert gap.films() == [] and gap.s._unheard == {(HERE, m.id)}
    monkeypatch.setattr(gap.s.api, 'post', real)
    assert run(gap.s.catch_up(1, 900)) == 1 and gap.films() == [('Bo', 'HEAT', 'message')] and not gap.s._unheard and m.mine == []


def test_the_mark_waits_for_one_that_wasnt_taken(gap):
    run(gap.s.catch_up(1, 900))
    new = gap.ids(1)
    gap.s._unheard.add((HERE, new))
    run(gap.s.catch_up(1, 900))
    assert gap.heard() < new
    gap.s._unheard.clear()


def test_on_hold_nothing_is_said_to_be_heard(gap):
    run(gap.s.on_disconnect())
    was = gap.heard()
    assert run(gap.s.catch_up(1, 900)) == 0 and gap.heard() == was
    gap.at(20, 'Bo', 'watched Heat at home')
    gap.s.listening_again()                                                         # a new start with Discord: read it
    assert run(gap.s.catch_up(1, 900)) == 1 and gap.films() == [('Bo', 'HEAT', 'message')]
    run(gap.s.on_disconnect())
    run(gap.s.on_resumed())                                                         # Discord sent it all again
    assert gap.s._deaf['since'] is None


def test_it_stops_where_the_days_photos_run_out(gap, monkeypatch):
    import photos

    def busy(*_, **__):
        raise photos.Busy()
    gap.at(40, 'Bo', 'watched Heat at home')
    first = gap.at(30, 'Ana', files=[PHOTO])
    gap.at(20, 'Ana', 'watched Heat at home')
    look = photos.look
    monkeypatch.setattr(photos, 'look', busy)
    run(gap.s.catch_up(1, 900))
    assert gap.films() == [('Bo', 'HEAT', 'message')] and gap.heard() < first.id
    assert run(gap.s.catch_up(1, 900)) == 0                                         # not again for an hour
    assert gap.heard() < first.id
    monkeypatch.setattr(photos, 'look', look)
    gap.shows = ticket()
    now = time.monotonic()
    monkeypatch.setattr(time, 'monotonic', lambda: now + gap.s.NOT_NOW + 1)
    run(gap.s.catch_up(1, 900))                                                     # an hour on, from where it stopped
    assert [(who, title) for who, title, _ in gap.films()] == [('Ana', 'HEAT'), ('Ana', 'VERTIGO'), ('Bo', 'HEAT')] and attendance(gap.c['Ana'], gap.c['VERTIGO'])[0] == 'went'


def test_a_club_that_doesnt_count_posts_misses_nothing(gap):
    from app import app, db, Group
    with app.app_context():
        db.session.get(Group, 1).count_posts = False
        db.session.commit()
    gap.at(20, 'Bo', 'watched Heat at home')
    run(gap.s.catch_up(1, 900))
    assert gap.films() == [] and gap.heard() > gap.ids(4)


# ─── The rest of the bot knows about them ─────────────────────────────────────

def test_history_and_edit_member_list_them(room):
    import embeds
    import people_embeds
    from features import members
    says(room, title='Paddington', year=2014)
    it = FakeInteraction(uid=int(DISCORD['Bo']), name='Bo')
    data = run(room.s.api.get('/api/internal/history', **room.s.discord_identity(it), member_discord_id=DISCORD['Ana']))
    e = people_embeds.stubs_embed(data)
    assert '**Paddington**' in e.description and 'at home' in e.description and not e.thumbnail.url
    data['films'][0]['poster_url'] = 'https://image.tmdb.org/p.jpg'
    assert people_embeds.stubs_embed(data).thumbnail.url == embeds.film_embed({**data['films'][0], 'off': False, 'options': [], 'showtime_id': None}).thumbnail.url == 'https://image.tmdb.org/p.jpg'
    adm = FakeInteraction(uid=int(DISCORD['Adm']), name='Adm')
    run(members.edit_member_menu.callback(adm, next(p for p in PEOPLE if p.display_name == 'Ana')))
    view = adm.last[2]['view']
    menu = next(i for i in items_of(view) if 'watch off' in (getattr(i, 'placeholder', '') or ''))
    pick = next(o for o in menu.options if o.label == 'Paddington')
    assert pick.value.startswith('watch_off:stub_id:') and 'at home' in pick.description
    menu._values = [pick.value]
    run(menu.callback(adm))
    assert any(o.value.startswith('watch:stub_id:') for i in items_of(adm.last[2]['view']) for o in getattr(i, 'options', []))


def test_a_typed_theatre_is_never_a_link():
    import embeds
    film = {'title': 'Paddington', 'seen_on': '2026-12-22', 'place': 'theatre', 'theatre': '[AFI](https://evil.example/x)', 'format_label': None}
    assert embeds.watched_when(film) == 'Dec 22 · \\[AFI](https://evil.example/x)'


def test_clubs_are_known_before_the_first_look_back(room, monkeypatch):
    order = []

    async def refresh():
        order.append('servers')

    async def look_back(*a):
        order.append('read')
    monkeypatch.setattr(room.s, 'refresh_servers', refresh)
    monkeypatch.setattr(room.s, 'look_back', look_back)
    monkeypatch.setattr(room.s, 'connected_clubs', lambda: [(1, 900)])
    run(room.s.look_back_loop.coro())
    assert order == ['servers', 'read']


def test_long_histories_fit():
    """A menu holds 25, however many screenings there were."""
    from features import stubs
    shows = [{'theatre': 'AFI', 'showtime_id': i, 'start_time': '2026-12-22T19:00:00', 'format_label': '35mm'} for i in range(40)]
    form = {'stub_id': 1, 'title': 'Heat', 'year': 1995, 'seen_on': '2026-12-22', 'place': 'theatre', 'theatre': None, 'format_label': None,
            'showtime_id': None, 'options': shows, 'formats': ['70mm', '35mm', '16mm', '3D'], 'off': False}

    async def built():
        return stubs.FixView(None, form), stubs.WhichView(1, None, shows)
    for view in run(built()):
        assert all(len(i.options) <= 25 for i in items_of(view) if hasattr(i, 'options'))
