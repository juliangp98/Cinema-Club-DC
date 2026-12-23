"""Photos of tickets and marquees in the club's channel (photos.py, stubs.from_photo): what's
sent to be read, what's believed of the answer, what counts, and taking it back."""
import io
import json
from datetime import datetime, timedelta

import pytest
from PIL import Image

from helpers import client
from letterboxd_club import DISCORD, TODAY, attendance, channel, club, message_id, showing  # noqa: F401 — fixtures
from test_pictures import jpeg
from test_stubs import bot, earned, films, mid, post, tap, who

URL = 'https://cdn.discordapp.com/attachments/1/2/ticket.jpg?ex=1'
YESTERDAY = TODAY - timedelta(days=1)


@pytest.fixture
def camera(channel, monkeypatch):
    """A photo in the channel: `shows` is what the model answers, `sent` what it was given.
    TMDB knows only what's in `tmdb`."""
    import app
    import enrich
    import photos

    class Camera:
        data, shows, tmdb = jpeg(), {}, {}

        def look(self, feature, ask, picture, **kw):
            self.sent.append(picture)
            if isinstance(self.shows, Exception):
                raise self.shows
            return self.shows if isinstance(self.shows, str) else json.dumps(self.shows)

        def chat(self, *a, **kw):
            return '{"title": null}'
    it = Camera()
    it.sent, it.c = [], channel
    monkeypatch.setattr(app, '_ai', lambda: it)
    monkeypatch.setattr(app, '_tries', {})
    monkeypatch.setattr(photos, 'fetch', lambda url: it.data)
    monkeypatch.setattr(enrich, 'tmdb_title', lambda name, years=None, kind='film': it.tmdb.get(name.lower()))
    return it


def snap(it, n='1', name='Ana', text='', raw=False, **shows):
    """`name` posts a photo: what the bot reacts with (`raw`: everything it's told)."""
    if shows:
        it.shows = {'kind': 'ticket', 'titles': [], 'theatre': None, 'date': None, 'time': None, 'format': None, **shows}
    r = bot().post('/api/internal/stubs/message', json={**who(name), 'message_id': mid(n), 'text': text, 'picture': URL})
    assert r.status_code == 200, r.json
    return r.json if raw else r.json['facts']


def ticket(day=YESTERDAY, **more):
    return {'titles': ['VERTIGO'], 'theatre': 'AFI Silver Theatre', 'date': day.isoformat(), 'time': '19:00', **more}


# ─── The picture ──────────────────────────────────────────────────────────────

def test_only_the_pixels_are_sent(camera):
    snap(camera, kind='other')
    img = Image.open(io.BytesIO(camera.sent[0]))
    assert img.format == 'JPEG' and not img.getexif() and b'PhoneMaker' not in camera.sent[0]


def test_big_clear_and_broken_pictures(camera, monkeypatch):
    import media
    big = Image.open(io.BytesIO(media.for_reading(jpeg(4000, 3000))))
    assert big.size == (1280, 960)
    out = io.BytesIO()
    Image.new('RGBA', (40, 20), (0, 0, 0, 0)).save(out, 'PNG')
    assert Image.open(io.BytesIO(media.for_reading(out.getvalue()))).getpixel((5, 5)) == (255, 255, 255)
    monkeypatch.setattr(media, 'SMALL_PIXELS', 500)
    with pytest.raises(media.BadImage):
        media.for_reading(out.getvalue())                   # (that much memory for nothing)
    assert media.for_reading(jpeg(400, 300))                # (a JPEG is opened small)
    camera.data = b'not a picture'
    assert snap(camera, **ticket()) is None and camera.sent == []


@pytest.mark.parametrize('url', ['http://cdn.discordapp.com/a.jpg', 'https://cdn.discordapp.com.evil.test/a.jpg', 'https://evil.test/a.jpg', 'https://u@cdn.discordapp.com/a',
                                 'https://cdn.discordapp.com:8443/a', 'https://127.0.0.1/a', 'file:///etc/passwd', '', None])
def test_pictures_come_from_discord_only(url, monkeypatch):
    import photos
    import requests
    monkeypatch.setattr(requests, 'get', lambda *a, **kw: pytest.fail('fetched it'))
    assert photos.fetch(url) is None


@pytest.mark.parametrize('status, gone', [(404, True), (403, True), (500, False), (429, False), (None, False)])
def test_discord_without_the_picture(status, gone, monkeypatch):
    """Gone for good, or only not now: an older photo waits for that (stubs.read_older)."""
    import photos
    import requests

    class Reply:
        status_code = status
        __enter__ = lambda self: self
        __exit__ = lambda self, *a: None

    def get(url, **kw):
        if status is None:
            raise requests.ConnectionError('no')
        return Reply()
    monkeypatch.setattr(requests, 'get', get)
    assert photos.look(URL) is None
    if gone:
        assert photos.look(URL, older=True) is None
    else:
        with pytest.raises(photos.Away):
            photos.look(URL, older=True)


def test_there_again_the_same_week(camera):
    """A photo from a showing with no date on it is that showing, though they saw it five days ago too."""
    before = showing('HEAT', 1995, days=5)
    now, _ = soon(-1)
    bot().post('/api/internal/stubs/message', json={**who('Ana'), 'message_id': message_id(5, days=4), 'text': 'saw Heat at AFI last night'})
    assert attendance(camera.c['Ana'], before)[0] == 'went'
    snap(camera, n='6', kind='marquee', titles=['HEAT'], theatre='AFI Silver Theatre')
    assert attendance(camera.c['Ana'], now)[0] == 'went'


def test_a_huge_file_is_left(monkeypatch):
    import photos
    import requests

    class Reply:
        status_code, read = 200, 0
        __enter__ = lambda self: self
        __exit__ = lambda self, *a: None

        def iter_content(self, n):
            while True:
                Reply.read += n
                yield b'x' * n
    monkeypatch.setattr(requests, 'get', lambda url, **kw: Reply() if kw['allow_redirects'] is False and kw['stream'] else None)
    assert photos.fetch(URL) is None and Reply.read < photos.MAX_BYTES + 2 ** 20


def test_only_what_was_asked_for_is_believed():
    import photos
    said = {'kind': 'ticket', 'titles': ['  Heat\n1995 ', 5, '', 'x' * 500], 'theatre': ['AFI'], 'date': '12-19', 'time': '7pm', 'format': 'IMAX 70MM', 'name': 'Ana Doe', 'card': '4111'}
    got = photos.checked('Sure: ' + json.dumps(said), 'abc')
    assert got == {'kind': 'ticket', 'titles': ['Heat 1995', 'x' * 120], 'theatre': None, 'date': '12-19', 'time': None, 'format': '70mm', 'print': 'abc'}
    for bad in ('', 'no', '[]', '{"kind": "receipt"}', '{"kind": 3}', None, '{'):
        assert photos.checked(bad) is None
    assert photos.checked('{"kind": "ticket", "titles": "Heat", "date": "2026-13-40"}')['date'] is None


# ─── Tickets ──────────────────────────────────────────────────────────────────

def test_a_ticket_for_one_of_ours(camera):
    f = snap(camera, name='Bo', **ticket())
    assert f == {'place': 'theatre', 'theatre': 'afi', 'format': None, 'midnight': False, 'first': True, 'ask': False, 'which': False}
    assert attendance(camera.c['Bo'], camera.c['VERTIGO']) == ('went', 'photo') and earned(camera.c, 'Bo') == (5, 0) and films(camera.c, of='Bo') == []


def test_the_time_on_it_picks_the_showing(camera):
    late = showing('VERTIGO', 1958, hour=22)
    snap(camera, name='Bo', **ticket(time='22:00'))
    assert attendance(camera.c['Bo'], late) == ('went', 'photo') and attendance(camera.c['Bo'], camera.c['VERTIGO']) is None


@pytest.mark.parametrize('title', ['VERTIGO (PG)', 'Vertigo - 70mm', 'VERTIGO 3D', 'vertigo'])
def test_titles_as_tickets_print_them(camera, title):
    assert snap(camera, name='Bo', **ticket(titles=[title]))['theatre'] == 'afi'


def test_a_title_cut_short(camera):
    sid = showing('THE UNBEARABLE LIGHTNESS OF BEING', 1988)
    assert snap(camera, **ticket(titles=['THE UNBEARABLE LIGHTN']))['theatre'] == 'afi' and attendance(camera.c['Ana'], sid)[0] == 'went'


def test_a_theatre_we_dont_list(camera):
    camera.tmdb = {'heat': {'title': 'Heat', 'year': 1995, 'tmdb_id': 949}}
    f = snap(camera, titles=['Heat'], theatre='The Senator', date=YESTERDAY.isoformat(), format='35mm')
    assert (f['place'], f['theatre'], f['format'], f['which']) == ('theatre', None, '35mm', False)
    assert films(camera.c) == [('Heat', 'theatre')] and earned(camera.c) == (5, 0)


def test_a_ticket_with_no_year(camera):
    snap(camera, name='Bo', **ticket(date=YESTERDAY.strftime('%m-%d')))
    assert attendance(camera.c['Bo'], camera.c['VERTIGO'])[0] == 'went'


def test_the_day_a_ticket_with_no_year_means():
    import stubs
    now = datetime(2027, 1, 3, 12)
    day = lambda s: stubs._printed_day(s, now).isoformat()
    assert (day('12-30'), day('01-02'), day('01-20'), day('03-01'), day('05-01'), day('02-29')) == ('2026-12-30', '2027-01-02', '2027-01-20', '2027-03-01', '2026-05-01', '2024-02-29')
    assert day('2019-05-04') == '2019-05-04' and stubs._printed_day(None, now) is None


def test_a_ticket_for_later(camera):
    """It counts the day it's posted, on every leaderboard, and can still be put right."""
    import kernels
    from app import app
    later = TODAY + timedelta(days=20)
    assert snap(camera, **ticket(later))['theatre'] == 'afi' and films(camera.c) == [('VERTIGO', 'theatre')] and earned(camera.c) == (5, 0)
    with app.app_context():
        assert kernels.going_out([camera.c['Ana']], since=datetime.combine(TODAY, datetime.min.time()))[camera.c['Ana']]['went'] == 5
    me = client(camera.c['Ana'])
    film, = me.get(f"/api/users/{camera.c['Ana']}/history").json['films']
    assert film['seen_on'] == later.isoformat()
    assert me.put(f"/api/stubs/{film['stub_id']}", json={'where': 'theatre', 'theatre': 'The Senator', 'seen_on': film['seen_on']}).status_code == 200


def test_an_earlier_showing_that_day_isnt_theirs(camera):
    from app import app
    early, _ = soon(-1)
    late, printed = soon(2)
    snap(camera, titles=['HEAT'], theatre='AFI Silver', **printed)
    with app.app_context():
        __import__('stubs').started()
    assert attendance(camera.c['Ana'], early) is None and attendance(camera.c['Ana'], late) is None and earned(camera.c) == (5, 0)


def soon(hours):
    """A showing of HEAT at AFI that starts in `hours`: (its id, its day and time as a ticket has them)."""
    import places
    from app import app, db, Showtime
    sid = showing('HEAT', 1995)
    with app.app_context():
        s = db.session.get(Showtime, sid)
        s.start_time = (places.now_in() + timedelta(hours=hours)).replace(second=0, microsecond=0)
        db.session.commit()
        return sid, {'date': s.start_time.date().isoformat(), 'time': s.start_time.strftime('%H:%M')}


@pytest.fixture
def later(monkeypatch):
    """later(2): two hours on, and the bot has looked in since."""
    import places
    now = places.now_in

    def on(hours):
        monkeypatch.setattr(places, 'now_in', lambda city=None: now(city) + timedelta(hours=hours))
        assert bot().get('/api/internal/attendance/prompts').status_code == 200
    return on


def answers(uid, sid, status):
    from app import app, db, User, set_attendance
    with app.app_context():
        set_attendance(db.session.get(User, uid), sid, status, 'site')


def going(uid, sid):
    from app import app, db, RSVP
    with app.app_context():
        db.session.add(RSVP(user_id=uid, showtime_id=sid, group_id=1, status='going'))
        db.session.commit()


def test_posted_on_the_way_in(camera, later):
    """It counts then and there, and it's the check-in once the film has begun. Just once: they
    may take that back."""
    sid, printed = soon(1)
    assert snap(camera, titles=['HEAT'], theatre='AFI Silver', **printed)['theatre'] == 'afi'
    later(0)
    assert attendance(camera.c['Ana'], sid) is None and earned(camera.c) == (5, 0)
    later(2)
    assert attendance(camera.c['Ana'], sid) == ('went', 'photo') and earned(camera.c) == (5, 0) and films(camera.c) == []
    answers(camera.c['Ana'], sid, None)
    later(3)
    assert attendance(camera.c['Ana'], sid) in (None, (None, 'site'))


@pytest.mark.parametrize('hours', [0, 4])
def test_a_showing_we_dont_have(camera, later, hours):
    """The only one we list that day began before theirs: not that one, then or once it's on."""
    import places
    early, _ = soon(-1)
    t = places.now_in() + timedelta(hours=3)
    assert snap(camera, titles=['HEAT'], theatre='AFI Silver', date=t.date().isoformat(), time=t.strftime('%H:%M'))['theatre'] == 'afi'
    later(hours)
    assert attendance(camera.c['Ana'], early) is None and earned(camera.c) == (5, 0)
    stub, = client(camera.c['Ana']).get(f"/api/users/{camera.c['Ana']}/history").json['films']
    r = client(camera.c['Ana']).put(f"/api/stubs/{stub['stub_id']}", json={'where': 'theatre', 'theatre': 'AFI Silver', 'seen_on': stub['seen_on']})
    assert r.status_code == 200 and attendance(camera.c['Ana'], early) is None                       # (nor by looking the form over)


@pytest.mark.parametrize('theatre', ['suns', 'afi'])
def test_a_plan_for_another_showing(camera, later, theatre):
    """Going to one, and then a ticket for another, there or elsewhere: they were at one."""
    from app import app, db, Showtime
    plan, _ = soon(1)
    ours, printed = soon(3)
    with app.app_context():
        from app import Theatre
        db.session.get(Showtime, ours).theatre_id = Theatre.query.filter_by(slug=theatre).first().id
        name = Theatre.query.filter_by(slug=theatre).first().name
        db.session.commit()
    going(camera.c['Ana'], plan)
    snap(camera, titles=['HEAT'], theatre=name, **printed)
    later(4)
    if printed['date'] == soon(1)[1]['date']:               # (not when midnight's between them)
        assert attendance(camera.c['Ana'], plan)[0] == 'missed'
    assert attendance(camera.c['Ana'], ours) == ('went', 'photo') and gone() == 1
    assert (attendance(camera.c['Ana'], plan) or (None,))[0] is None and (attendance(camera.c['Ana'], ours) or (None,))[0] is None


def test_one_bad_ticket_isnt_in_the_others_way(camera, later, monkeypatch, capsys):
    from app import app, db, StubPost
    a, printed = soon(1)
    snap(camera, titles=['HEAT'], theatre='AFI Silver', **printed)
    camera.data = jpeg(330, 200)
    snap(camera, '2', 'Bo', titles=['HEAT'], theatre='AFI Silver', **printed)
    with app.app_context():
        StubPost.query.filter_by(message_id=mid('1')).one().read_json = '{"kind": "ticket", "time": "late"}'
        db.session.commit()
    later(2)
    assert attendance(camera.c['Bo'], a) == ('went', 'photo') and 'late' in capsys.readouterr().out


def test_chat_isnt_a_ticket(camera, later):
    """What they typed about the past is never a check-in for something still to come."""
    sid, _ = soon(1)
    snap(camera, kind='other', text='saw Heat at AFI')
    later(2)
    assert attendance(camera.c['Ana'], sid) is None


@pytest.mark.parametrize('day', ['2099-01-01', '0001-01-01', '1899-12-31'])
def test_a_day_that_cant_be_right(camera, day):
    """…is no day: it's the last time it was on."""
    assert snap(camera, name='Bo', **ticket(date=day, time=None))['theatre'] == 'afi'
    assert attendance(camera.c['Bo'], camera.c['VERTIGO'])[0] == 'went'


def test_the_words_and_the_ticket_are_one_viewing(camera):
    """The ticket knows best when and where; deleting the message takes all of it back."""
    from app import app, Stub
    showing('HEAT', 1995, days=60)
    four = TODAY - timedelta(days=4)
    snap(camera, name='Bo', text='just got out of Heat', titles=['HEAT'], theatre='The Senator', date=four.isoformat())
    with app.app_context():
        s = Stub.query.one()
        assert (s.seen_on, s.place, s.theatre_name) == (four, 'theatre', 'The Senator')
    assert earned(camera.c, 'Bo') == (5, 0) and gone() == 1 and earned(camera.c, 'Bo') == (0, 0) and films(camera.c, of='Bo') == []


def test_the_words_and_a_ticket_for_a_film_logged_that_day(camera):
    """The ticket's day is in their diary already: that's the one."""
    showing('HEAT', 1995, days=60)
    post(title='Heat', year=1995, day=TODAY - timedelta(days=4))
    snap(camera, '2', text='just got out of Heat', titles=['HEAT'], theatre='The Senator', date=(TODAY - timedelta(days=4)).isoformat())
    assert films(camera.c) == [('Heat', 'theatre')] and earned(camera.c) == (5, 0)


def test_the_words_and_a_marquee(camera):
    """A photo with no day on it goes by when they said, and says where."""
    from app import app, Stub
    showing('HEAT', 1995, days=-5, theatre='suns')
    assert snap(camera, name='Bo', text='just got out of Heat', kind='marquee', titles=['HEAT'], theatre='Suns Cinema')['theatre'] == 'suns'
    with app.app_context():
        assert (Stub.query.one().seen_on - TODAY).days in (0, -1) and earned(camera.c, 'Bo') == (5, 0)


def test_a_ticket_counts_in_one_month(camera):
    """The month it was posted, whenever it's asked about."""
    import stubs
    from app import app
    snap(camera, name='Bo', **ticket(TODAY + timedelta(days=20)))
    at = lambda n: datetime.combine(TODAY + timedelta(days=n), datetime.min.time())
    with app.app_context():
        counts = [len(stubs.seen([camera.c['Bo']], since=at(a), until=at(b))) for a, b in ((-5, 0), (-30, 1), (1, 10), (1, 40))]
    assert counts == [1, 1, 0, 0]


def test_a_film_nobody_knows(camera):
    """🤷, and its owner can say what it was."""
    r = snap(camera, raw=True, name='Bo', **ticket(titles=['MYSTERY MOVIE NIGHT']))
    assert r == {'facts': None, 'say': 'unsure'} and films(camera.c, of='Bo') == []
    assert tap('Ana', 'film') == {} and tap('Bo', 'film', on=False) == {} and tap('Bo', 'film') == {'film': True, 'name': 'Bo'}
    name = lambda who_, **d: bot().post('/api/internal/stubs/name', json={**who(who_), 'message_id': mid('1'), **d})
    assert name('Ana', title='Vertigo').status_code == 403
    assert name('Bo', title='Nothing Like It').status_code == 404 and name('Bo', title='').status_code == 404
    assert name('Bo', title='Vertigo').json['facts']['theatre'] == 'afi'
    assert attendance(camera.c['Bo'], camera.c['VERTIGO']) == ('went', 'photo') and tap('Bo', 'film') == {}


def test_it_was_another_film(camera):
    """Fix this film → Another film, in Discord and on the site."""
    showing('HEAT', 1995)
    snap(camera, name='Bo', **ticket())
    assert bot().get('/api/internal/stubs/fix', query_string={**who('Bo'), 'message_id': mid('1')}).json['form']['can_rename'] is True
    r = bot().post('/api/internal/stubs/name', json={**who('Bo'), 'message_id': mid('1'), 'title': 'heat'})
    assert r.json['facts']['theatre'] == 'afi' and attendance(camera.c['Bo'], camera.c['VERTIGO']) is None
    camera.tmdb = {'solaris': {'title': 'Solaris', 'year': 1972, 'tmdb_id': 593}}
    snap(camera, '2', 'Bo', titles=['Solaris'], theatre='The Senator', date=TODAY.isoformat())
    me = client(camera.c['Bo'])
    film = next(f for f in me.get(f"/api/users/{camera.c['Bo']}/history").json['films'] if f['title'] == 'Solaris')
    assert me.get(f"/api/stubs/{film['stub_id']}").json['can_rename'] is True
    assert me.put(f"/api/stubs/{film['stub_id']}", json={'title': 'Not A Film'}).status_code == 404
    assert me.put(f"/api/stubs/{film['stub_id']}", json={'title': 'North by Northwest'}).json == {'ok': True}
    assert films(camera.c, of='Bo') == [('NORTH BY NORTHWEST in 70mm', 'theatre')]


def test_the_same_film_named_again_keeps_it(camera):
    snap(camera, **ticket(theatre='The Senator'))
    r = bot().post('/api/internal/stubs/name', json={**who('Ana'), 'message_id': mid('1'), 'title': 'Vertigo', 'theatre': 'The Charles'})
    film, = client(camera.c['Ana']).get(f"/api/users/{camera.c['Ana']}/history").json['films']
    assert r.status_code == 200 and (film['title'], film['theatre']) == ('VERTIGO', 'The Charles')
    assert attendance(camera.c['Ana'], camera.c['VERTIGO'])[0] == 'missed'        # she'd said she was going to AFI's


# ─── Marquees ─────────────────────────────────────────────────────────────────

def test_a_marquee_counts_when_one_of_its_films_is_on(camera):
    sid, _ = soon(-1)
    f = snap(camera, kind='marquee', titles=['HEAT', 'SOLARIS', 'PLAYTIME'], theatre='AFI Silver')
    assert f['theatre'] == 'afi' and attendance(camera.c['Ana'], sid) == ('went', 'photo')


def test_a_marquee_that_could_be_anything(camera):
    import places
    from app import app, db, Showtime
    soon(-1)
    other = showing('PLAYTIME', 1967)
    with app.app_context():
        db.session.get(Showtime, other).start_time = places.now_in() - timedelta(hours=1)
        db.session.commit()
    assert snap(camera, raw=True, kind='marquee', titles=['HEAT', 'PLAYTIME'], theatre='AFI Silver') == {'facts': None, 'say': 'unsure'}
    assert films(camera.c) == [] and tap('Ana', 'film')['film']


@pytest.mark.parametrize('kind', ['marquee', 'there'])
def test_one_film_counts_whenever_it_was(camera, kind):
    assert snap(camera, name='Bo', kind=kind, titles=['VERTIGO'], theatre='AFI Silver')['theatre'] == 'afi'
    assert attendance(camera.c['Bo'], camera.c['VERTIGO']) == ('went', 'photo')        # yesterday's
    sid, _ = soon(30)
    assert snap(camera, '2', 'Bo', kind=kind, titles=['HEAT'])['theatre'] == 'afi' and attendance(camera.c['Bo'], sid) is None
    camera.data = jpeg(320, 200)
    assert snap(camera, '3', kind=kind, titles=['HEAT'], theatre='The Senator')['place'] == 'theatre' and films(camera.c) == [('HEAT', 'theatre')]


# ─── What's left alone ────────────────────────────────────────────────────────

def test_any_other_picture_is_nothing_to_us(camera):
    from app import app, StubPost, User
    assert '99' not in DISCORD.values() and snap(camera, name='99', raw=True, kind='other', titles=['Vertigo']) == {'facts': None, 'say': None}
    camera.shows = RuntimeError('busy')
    assert snap(camera, '2') is None
    with app.app_context():
        assert StubPost.query.count() == 0 and not User.query.filter_by(discord_user_id='99').first()       # nobody's added, nothing's kept


def test_a_club_that_doesnt_have_it_on(camera):
    from app import app, db, Group
    path = f"/api/groups/{camera.c['slug']}"
    assert client(camera.c['Bo']).put(path, json={'count_posts': False}).status_code == 403
    assert client(camera.c['Adm']).put(path, json={'count_posts': False}).status_code == 200
    assert snap(camera, name='Bo', text='saw Vertigo at AFI last night', **ticket()) is None and camera.sent == []
    with app.app_context():
        assert db.session.get(Group, 1).to_dict()['count_posts'] is False


def test_an_organizer_cant_turn_it_on(camera):
    from app import app, db, GroupMembership
    with app.app_context():
        GroupMembership.query.filter_by(user_id=camera.c['Bo'], group_id=1).first().role = 'organizer'
        db.session.commit()
    assert client(camera.c['Bo']).put(f"/api/groups/{camera.c['slug']}", json={'count_posts': True}).status_code == 403


def test_the_words_come_first(camera):
    assert snap(camera, name='Bo', text='saw Vertigo at AFI last night', **ticket(titles=['HEAT']))['theatre'] == 'afi' and camera.sent == []
    f = snap(camera, '2', 'Bo', text='just got out of North by Northwest', titles=['North by Northwest'], theatre='AFI Silver', date=(TODAY - timedelta(days=2)).isoformat())
    assert not f['which'] and len(camera.sent) <= 1                              # which theatre? the ticket says


def test_the_words_and_the_photo_are_two_films(camera):
    showing('HEAT', 1995, days=60)
    assert snap(camera, name='Bo', text='just got out of Heat', **ticket())['which'] and attendance(camera.c['Bo'], camera.c['VERTIGO']) is None


def test_an_account_that_goes_takes_whats_kept_of_its_photos(camera):
    import accounts
    from app import app, db, StubPost, User
    snap(camera, **ticket(theatre='The Senator'))
    snap(camera, '2', raw=True, **ticket(titles=['MYSTERY MOVIE NIGHT']))
    camera.data = jpeg(320, 200)
    snap(camera, '3', 'Bo', **ticket())
    with app.app_context():
        accounts.delete_account(db.session.get(User, camera.c['Ana']))
        db.session.commit()
        assert [p.message_id for p in StubPost.query] == [mid('3')]


def test_not_too_many_a_day(camera, monkeypatch):
    import photos
    monkeypatch.setattr(photos, 'A_DAY', 2)
    for n in '1234':
        snap(camera, n, kind='other')
    assert len(camera.sent) == 2
    snap(camera, '5', 'Bo', kind='other')
    assert len(camera.sent) == 3


def test_someone_elses_ticket(camera):
    assert snap(camera, **ticket(theatre='The Senator'))['place'] == 'theatre'
    assert snap(camera, '2', 'Bo', raw=True) == {'facts': None, 'say': None} and films(camera.c, of='Bo') == []
    camera.data = jpeg(300, 200)                                                  # Bo's own
    assert snap(camera, '3', 'Bo')['place'] == 'theatre'


def gone(n='1'):
    return bot().post('/api/internal/stubs/gone', json={'message_ids': [mid(n)]}).json['gone']


def test_deleting_the_message_takes_it_back(camera):
    from app import app, StubPost
    snap(camera, name='Bo', **ticket())
    snap(camera, '2', 'Bo', raw=True, **ticket(titles=['MYSTERY MOVIE NIGHT']))
    with app.app_context():
        kept = [json.loads(p.read_json) for p in StubPost.query]
        assert len(kept) == 2 and all(set(k) == {'kind', 'titles', 'theatre', 'date', 'time', 'format', 'print', 'by'} for k in kept)
    assert [gone(n) for n in '12'] == [1, 1]
    with app.app_context():
        assert StubPost.query.count() == 0
    assert attendance(camera.c['Bo'], camera.c['VERTIGO']) is None and earned(camera.c, 'Bo') == (0, 0)


def test_an_admin_can_take_it_off(camera):
    """…and posting another photo, or calling it another film and back, is no way around it."""
    snap(camera, **ticket(theatre='The Senator'))                                # (not at AFI, where she'd said she was going)
    edit = f"/api/groups/{camera.c['slug']}/members/{camera.c['Ana']}/edit"
    adm = client(camera.c['Adm'])
    stub = adm.get(edit).json['films'][0]['stub_id']
    assert adm.post(edit, json={'do': 'watch_off', 'stub_id': stub}).status_code == 200 and earned(camera.c) == (0, 0)
    camera.data = jpeg(310, 200)
    assert snap(camera, '2') is None and earned(camera.c) == (0, 0)
    r = bot().post('/api/internal/stubs/name', json={**who('Ana'), 'message_id': mid('1'), 'title': 'North by Northwest'})
    assert r.status_code == 403 and earned(camera.c) == (0, 0)
