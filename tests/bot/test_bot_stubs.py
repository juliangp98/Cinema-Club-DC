"""Films people watched, in the club's channel: the bot reads Filmlinkd's posts and answers
with reactions; a tap says where it was; the real bot against the real backend."""
import asyncio
import itertools
from datetime import timedelta
from types import SimpleNamespace

import discord
import pytest

from helpers import FakeInteraction, items_of, patch_bot, patch_bot_api
from letterboxd_club import DISCORD, TODAY, attendance, channel, club, filmlinkd, message_id, showing  # noqa: F401 — fixtures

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
        self.mine, self.theirs = [], list(reactions)

    @property
    def reactions(self):
        return [SimpleNamespace(emoji=e, me=True) for e in self.mine] + [SimpleNamespace(emoji=e, me=False) for e in self.theirs]

    async def add_reaction(self, emoji):
        assert emoji not in self.mine
        self.mine.append(emoji)

    async def remove_reaction(self, emoji, member):
        assert member.id == ME                                            # never anyone else's
        self.mine.remove(emoji)


class Room:
    def __init__(self, cid=HERE):
        self.id, self.posts, self.sent = cid, {}, []
        self.guild = SimpleNamespace(id=900, get_member=lambda i: next((p for p in PEOPLE if p.id == i), None))

    async def fetch_message(self, mid):
        return self.posts[mid]

    async def send(self, content, **kw):
        self.sent.append((content, kw))

    async def history(self, limit, after, oldest_first):
        assert limit is None and oldest_first
        for mid in sorted(self.posts):
            if after is None or mid > after.id:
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
        got = [e.plain(x) for x in e.of({'place': 'theatre', 'theatre': slug, 'format': fmt, 'midnight': late, 'first': first, 'ask': False})]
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
    assert 'Off your history' in it.last[2]['embed'].description and m.mine == []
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


# ─── The rest of the bot knows about them ─────────────────────────────────────

def test_history_and_edit_member_list_them(room):
    import embeds
    from features import members
    says(room, title='Paddington', year=2014)
    it = FakeInteraction(uid=int(DISCORD['Bo']), name='Bo')
    data = run(room.s.api.get('/api/internal/history', **room.s.discord_identity(it), member_discord_id=DISCORD['Ana']))
    e = embeds.history_embed(data)
    assert '🏠 **Paddington**' in e.description and '1 other film' in e.footer.text and not e.thumbnail.url
    data['films'][0]['poster_url'] = 'https://image.tmdb.org/p.jpg'
    assert embeds.history_embed(data).thumbnail.url == embeds.film_embed({**data['films'][0], 'off': False, 'options': [], 'showtime_id': None}).thumbnail.url == 'https://image.tmdb.org/p.jpg'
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
