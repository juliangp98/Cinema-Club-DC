"""What people type about films they've just watched (typed.py, stubs.from_message): what
counts and what's left alone, which film, where and when, and when the AI is asked."""
from datetime import date, datetime, timedelta

import pytest

from helpers import client
from letterboxd_club import (DISCORD, TODAY, attendance, channel, club, connect, message_id, showing)  # noqa: F401 — fixtures
from test_stubs import bot, earned, films, fix, mid, post, tap, who

TUESDAY = datetime(2026, 12, 22, 21)                       # a Tuesday evening


@pytest.fixture
def listed(channel):
    """Films in our listings, none of them on lately (Vertigo is, last night at AFI)."""
    from app import app, db, Movie
    with app.app_context():
        for title, year in (('The Third Man', 1949), ('Heat', 1995), ('The General', 1926), ('Us', 2019), ('Interview with the Vampire', 1994),
                            ('SUSPIRIA in 35mm', 1977), ('Suspiria', 2018), ('2001: A SPACE ODYSSEY', 1968), ('News of the World', 2020), ('Schindler’s List', 1993)):
            db.session.add(Movie(title=title, release_year=str(year), vote_average=8 if title != 'Suspiria' else None))
        db.session.commit()
    return channel


def read(text, now=TUESDAY, ask=None):
    import typed
    from app import app, db, Group
    with app.app_context():
        return typed.read(text, db.session.get(Group, 1), now, ask)


def says(text, n='1', name='Ana', **more):
    """`name` types it in the channel: what the bot reacts with."""
    r = bot().post('/api/internal/stubs/message', json={**who(name), 'message_id': mid(n), 'text': text, **more})
    return r.json['facts'] if r.status_code == 200 else r


# ─── What counts ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize('text, title, day, place', [
    ('saw Heat at AFI last night', 'Heat', date(2026, 12, 21), 'theatre'),
    ('Just got out of The Third Man, wow', 'The Third Man', date(2026, 12, 22), 'theatre'),
    ('finally watched heat (1995)', 'Heat', date(2026, 12, 22), None),
    ('rewatched *Heat* on the plane', 'Heat', date(2026, 12, 22), 'home'),
    ('ok so i watched Heat at home and cried', 'Heat', date(2026, 12, 22), 'home'),
    ('me and my dad saw The General on Saturday', 'The General', date(2026, 12, 19), None),
    ('my dad and i saw the third man two nights ago', 'The Third Man', date(2026, 12, 20), None),
    ('caught a 35mm print of Heat yesterday', 'Heat', date(2026, 12, 21), 'theatre'),
    ('saw heat at afi yesterday', 'Heat', date(2026, 12, 21), 'theatre'),
    ('Long day. Saw “Heat” yesterday', 'Heat', date(2026, 12, 21), None),
    ('watched Schindlers List last night', 'Schindler’s List', date(2026, 12, 21), None),
    ('saw 2001: A Space Odyssey tonight', '2001: A SPACE ODYSSEY', date(2026, 12, 22), None),
    ('Saw Interview with the Vampire last night, that last scene!', 'Interview with the Vampire', date(2026, 12, 21), None),
    ('watched News of the World', 'News of the World', date(2026, 12, 22), None),
    ('watched *Us* last night', 'Us', date(2026, 12, 21), None),
    ('saw Heat last night, seeing The General tomorrow', 'Heat', date(2026, 12, 21), None),
    ('saw Heat at AFI last week', 'Heat', date(2026, 12, 15), 'theatre'),
])
def test_what_counts(listed, text, title, day, place):
    r = read(text)
    assert r and (r['title'], r['day'], r['place']) == (title, day, place)


@pytest.mark.parametrize('text', [
    'has anyone seen Heat?', "i haven't seen Heat", 'we should see Heat', 'I want to see Heat', 'saw the trailer for Heat', 'saw the Heat trailer',
    'saw Heat (1995) trailer', 'i saw Heat years ago', 'saw Heat back in 1995', 'my roommate saw Heat last night', 'my dad saw Heat', 'saw that lol',
    'watched it last night', 'watched us', 'did you guys see Heat', "I've seen Heat like 10 times", 'saw Heat last night?', 'i wish i saw Heat at AFI',
    'if i saw Heat i would tell you', 'never saw Heat', 'saw you at AFI', 'saw it at AFI last night', 'just got back from the AFI', 'got home from work',
    'AFI has Heat on Saturday', '> saw Heat last night', 'watched the first half of Heat', 'saw Heat is playing at AFI', 'saw Heat on the calendar',
    'saw Heat at AFI last month', 'saw Heat at AFI last year', 'saw Heat at AFI once', 'saw Heat back then', 'watched Heat a while ago', 'watched Heat?', 'saw Heat at AFI tomorrow',
    'saw that Heat is at AFI on Saturday', 'watched the heat', 'watched heat all day', 'saw a guy in a Heat shirt', 'caught the bus', '', 'saw', 'saw ' + '*' * 300])
def test_what_doesnt(listed, text):
    asked = []
    assert read(text, ask=lambda: asked.append(text)) is None
    assert asked == [], 'and the AI has no business with it'


def test_which_of_two(listed):
    assert read('saw Suspiria last night')['year'] == 1977                       # the one people know
    assert read('saw Suspiria (2018) last night')['year'] == 2018
    showing('Suspiria', 2018)
    assert read('saw suspiria', now=datetime.combine(TODAY, datetime.min.time()).replace(hour=20))['year'] == 2018      # …or the one that's on


def test_last_night_after_midnight_is_whichever_it_was_on(channel):
    import stubs
    from app import app, db, User
    film = {'title': 'VERTIGO', 'year': 1958, 'tmdb_id': 426}
    said = {'place': 'theatre', 'slugs': {'afi'}, 'day_said': True, 'day': TODAY - timedelta(days=2)}
    with app.app_context():
        ana = db.session.get(User, channel['Ana'])
        assert stubs._which_day(ana, film, {**said, 'small_hours': True})[0] == TODAY - timedelta(days=1)
        assert stubs._which_day(ana, film, {**said, 'small_hours': False}) == (TODAY - timedelta(days=2), [])


@pytest.mark.parametrize('text, day', [('saw Heat tonight', 21), ('just saw Heat', 21), ('saw Heat last night', 20), ('saw Heat on Tuesday', 15), ('saw Heat on Monday', 21)])
def test_after_midnight_its_still_tonight(listed, text, day):
    assert read(text, now=datetime(2026, 12, 22, 1, 30))['day'] == date(2026, 12, day)


def test_where(listed):
    r = read('saw Heat at the angelika in 70mm')
    assert r['slugs'] == {'angelika-mosaic', 'angelika-popup'} and r['format'] == '70mm'
    r = read('watched Heat at the Senator Theatre in Baltimore last night')
    assert (r['place'], r['theatre_name'], r['slugs']) == ('theatre', 'Senator Theatre', set())
    assert read("watched Heat at Bo's place")['place'] == 'home'


# ─── The AI ───────────────────────────────────────────────────────────────────

@pytest.fixture
def ai(monkeypatch):
    """What it answers with (`says`), and what it was sent."""
    import app
    import enrich

    class AI:
        says, sent, tmdb = '{"title": null, "year": null}', [], None

        def chat(self, messages, **kw):
            self.sent.append(messages[-1]['content'])
            if isinstance(self.says, Exception):
                raise self.says
            return self.says
    it = AI()
    it.sent = []
    monkeypatch.setattr(app, '_ai', lambda: it)
    monkeypatch.setattr(enrich, 'tmdb_title', lambda name, years=None, kind='film': it.tmdb)
    return it


def test_the_ai_is_only_asked_about_a_title_we_dont_know(listed, ai):
    assert says('saw Heat last night')['ask'] is False and ai.sent == []
    ai.says, ai.tmdb = '{"title": "One Battle After Another", "year": 2025}', {'title': 'One Battle After Another', 'year': 2025, 'tmdb_id': 5}
    f = says('saw the new pta at AFI with <@123456>, https://x.test/me incredible', '2')
    assert (f['place'], f['theatre']) == ('theatre', 'afi') and ('One Battle After Another', 'theatre') in films(listed)
    assert ai.sent == ['saw the new pta at AFI with ,  incredible']              # nobody's id, no links


@pytest.mark.parametrize('answer', ['{"title": null, "year": null}', 'no idea', '[]', '{"title": 5}', '{"title": "Severance"}', '{"title": "Dune 4", "year": 2099}', RuntimeError('busy')])
def test_when_the_ai_isnt_sure_nothing_happens(listed, ai, answer):
    ai.says = answer
    assert says('watched Severance last night') is None and len(ai.sent) == 1 and films(listed) == []


def test_the_ai_isnt_asked_often(listed, ai, monkeypatch):
    import app
    monkeypatch.setattr(app, '_tries', {})
    for i in range(9):
        says(f'watched Severance {i} last night', f'a{i}')
    assert len(ai.sent) == 6
    says('watched Severance last night', 'b', 'Bo')
    assert len(ai.sent) == 7


# ─── What becomes of it ───────────────────────────────────────────────────────

def test_at_a_screening_of_ours(channel):
    f = says('saw Vertigo at AFI last night', name='Bo')                         # no Letterboxd, no plan to go
    assert f == {'place': 'theatre', 'theatre': 'afi', 'format': None, 'midnight': False, 'first': True, 'ask': False, 'which': False}
    assert attendance(channel['Bo'], channel['VERTIGO']) == ('went', 'message') and earned(channel, 'Bo') == (5, 0)
    assert films(channel, of='Bo') == []


def test_with_no_day_its_the_last_time_it_was_on(channel):
    sid = showing('HEAT', 1995, days=4)
    showing('HEAT', 1995, days=9)
    assert says('caught heat at afi', name='Bo')['theatre'] == 'afi' and attendance(channel['Bo'], sid)[0] == 'went'


def test_a_plan_says_where(channel):
    assert says('watched Vertigo last night')['theatre'] == 'afi' and attendance(channel['Ana'], channel['VERTIGO'])[0] == 'went'
    f = says('watched Vertigo last night', '2', 'Bo')                            # it was on, and Bo hadn't said
    assert f['ask'] and attendance(channel['Bo'], channel['VERTIGO']) is None
    assert tap('Bo', n='2')['facts']['theatre'] == 'afi'


def test_somewhere_else(listed):
    f = says('watched Heat at the Senator Theatre last night in 35mm')
    assert (f['place'], f['theatre'], f['format'], f['which']) == ('theatre', None, '35mm', False)
    assert films(listed) == [('Heat', 'theatre')] and earned(listed) == (5, 0)
    assert says('watched The General at home', '2')['place'] == 'home' and earned(listed) == (5, 2)
    assert says('watched Heat last night', '3', 'Bo')['place'] == 'home'         # it wasn't on anywhere


def test_a_theatre_but_which(listed):
    """❓: they were at one, and only they know which."""
    f = says('just got out of Heat')
    assert f['place'] == 'theatre' and f['which'] and earned(listed) == (5, 0)
    assert tap('Bo', 'which') == {}
    r = tap('Ana', 'which')
    assert r['which'] == [] and r['name'] == 'Ana' and tap('Ana', 'which', on=False) == {}
    assert fix(where='theatre', theatre='The Senator').json['facts']['which'] is False
    assert tap('Ana', 'which') == {}


def test_said_and_logged_is_one_viewing(channel):
    says('saw Paddington (2014) at the Senator Theatre last night')
    assert films(channel) == []                                                 # not a film we know, and no AI here
    showing('PADDINGTON', 2014, days=30)
    says('saw Paddington at the Senator Theatre last night', '2')
    f = post('3', title='Paddington', year=2014)
    assert f['place'] == 'theatre' and films(channel) == [('PADDINGTON', 'theatre')] and earned(channel) == (5, 0)     # what they said stands
    assert says('watched Paddington at home last night', '4')['place'] == 'theatre'


def test_once_per_message(channel):
    assert says('saw Vertigo at AFI last night') and says('saw Vertigo at AFI last night') is None


def test_ten_a_day(channel, monkeypatch):
    import stubs
    monkeypatch.setattr(stubs, 'TYPED_A_DAY', 2)
    for i, (title, year) in enumerate((('HEAT', 1995), ('BRAZIL', 1985), ('ALIEN', 1979))):
        showing(title, year, days=60)
        assert bool(says(f'watched {title.title()} at home', f'a{i}')) == (i < 2)


def test_what_an_admin_took_off_stays_off(channel):
    from app import app, Stub
    from helpers import client
    showing('HEAT', 1995, days=60)
    says('watched Heat at home')
    with app.app_context():
        sid = Stub.query.one().id
    r = client(channel['Adm']).post(f"/api/groups/{channel['slug']}/members/{channel['Ana']}/edit", json={'do': 'watch_off', 'stub_id': sid})
    assert r.status_code == 200
    assert says('watched Heat at home', '2') is None and earned(channel) == (0, 0)


def test_taking_it_back(channel):
    """The message is deleted, and so is what it said: the check-in too, but not one they'd made themselves."""
    gone = lambda *ids: bot().post('/api/internal/stubs/gone', json={'message_ids': [mid(i) for i in ids]}).json['gone']
    says('saw Vertigo at AFI last night', name='Bo')
    assert gone('1') == 1 and attendance(channel['Bo'], channel['VERTIGO']) is None and earned(channel, 'Bo') == (0, 0)
    tap_id = channel['VERTIGO']
    from app import app, db, User, set_attendance
    with app.app_context():
        set_attendance(db.session.get(User, channel['Bo']), tap_id, 'went', 'site')
    says('saw Vertigo at AFI last night', '2', 'Bo')
    assert gone('2') == 1 and attendance(channel['Bo'], tap_id) == ('went', 'site')
    showing('HEAT', 1995, days=60)
    says('watched Heat at the Senator Theatre', '3')
    assert gone('3') == 1 and films(channel) == []


def test_who_and_where_from(channel):
    """Nobody is added for talking, only for a film; and only in the club's own server."""
    from app import app, User

    def count():
        with app.app_context():
            return User.query.count()
    n = count()
    new = {'discord_user_id': '99', 'discord_name': 'Zoe'}
    assert says('good morning', name='Bo', **new) is None and says('watched the game', '2', 'Bo', **new) is None and count() == n
    assert says('saw Vertigo at AFI last night', '3', guild_id='901').status_code == 403
    assert count() == n and says('saw Vertigo at AFI last night', '4', 'Bo', **new)['theatre'] == 'afi' and count() == n + 1
    r = bot().post('/api/internal/stubs/message', json={'text': 'saw Vertigo'}, headers={'X-Internal-Token': 'no'})
    assert r.status_code in (401, 403)


def test_others_see_it_in_the_feed(channel):
    from helpers import client
    showing('HEAT', 1995, days=60)
    says('watched Heat at the Senator Theatre last night')
    cards = [c for c in client(channel['Bo']).get('/api/feed?group_id=1').json['cards'] if c['type'] == 'films']
    assert [(f['title'], f['theatre']) for c in cards for f in c['films']] == [('HEAT', 'Senator Theatre')]
    assert films(channel, 'Bo') == [('HEAT', 'theatre')]


def test_saying_where_beats_the_plan(channel):
    """She'd said she was going to AFI's Vertigo last night. She says otherwise."""
    assert says(f'watched Vertigo at home on {TODAY - timedelta(days=1):%A}')['place'] == 'home'
    assert films(channel) == [('VERTIGO', 'home')] and attendance(channel['Ana'], channel['VERTIGO'])[0] == 'missed' and earned(channel) == (0, 2)


def test_at_home_today_says_nothing_about_last_night(channel):
    import stubs
    from app import app, db, Group, User
    said = {'title': 'VERTIGO', 'year': 1958, 'tmdb_id': 426, 'day': TODAY, 'day_said': True, 'small_hours': False, 'place': 'home', 'slugs': set(),
            'theatre_name': None, 'format': None}
    with app.app_context():
        assert stubs.from_message(db.session.get(Group, 1), db.session.get(User, channel['Ana']), mid('1'), said)['place'] == 'home'
    assert attendance(channel['Ana'], channel['VERTIGO']) is None


def test_no_message_takes_long():
    import time
    import typed
    began = time.time()
    for text in ('earlier today ' * 70, 'monday night ' * 75, 'so ' * 330, 'i and my ' * 110, 'just ' * 200, 'on monday, ' * 90):
        typed.claims(text + 'x saw')
    assert time.time() - began < 1
    assert typed.claims('earlier today, I saw Heat') and typed.claims('Earlier tonight we watched Heat')


def test_taken_off_and_said_with_another_day(channel):
    from app import app, Stub
    showing('HEAT', 1995, days=60)
    says('watched Heat at home')
    with app.app_context():
        sid = Stub.query.one().id
    assert client(channel['Adm']).post(f"/api/groups/{channel['slug']}/members/{channel['Ana']}/edit", json={'do': 'watch_off', 'stub_id': sid}).status_code == 200
    assert says('watched Heat at home three days ago', '2') is None and earned(channel) == (0, 0)


def test_another_film_leaves_their_own_check_in(channel):
    """They'd checked in on the site; then the bot misheard which film a message was about."""
    from app import app, db, User, set_attendance
    with app.app_context():
        set_attendance(db.session.get(User, channel['Bo']), channel['VERTIGO'], 'went', 'site')
    showing('HEAT', 1995, days=60)
    says('saw Vertigo at AFI last night', name='Bo')
    assert bot().post('/api/internal/stubs/name', json={**who('Bo'), 'message_id': mid('1'), 'title': 'Heat'}).status_code == 200
    assert attendance(channel['Bo'], channel['VERTIGO']) == ('went', 'site') and films(channel, of='Bo') == [('HEAT', 'theatre')]


def test_a_plan_it_took_back_comes_back(channel):
    """Going to Vertigo at AFI, "watched Vertigo at home": they didn't make it. Delete that, and
    it's as it was; or say where after all, and that's the check-in."""
    ana, sid = channel['Ana'], channel['VERTIGO']
    home = f'watched Vertigo at home on {TODAY - timedelta(days=1):%A}'
    says(home)
    assert attendance(ana, sid) == ('missed', 'tap')
    bot().post('/api/internal/stubs/gone', json={'message_ids': [mid('1')]})
    assert (attendance(ana, sid) or (None,))[0] is None
    assert says('saw Vertigo at AFI last night', '2')['theatre'] == 'afi' and attendance(ana, sid) == ('went', 'message') and films(channel) == []


def test_naming_the_theatre_beats_an_earlier_tap(channel):
    ana, sid = channel['Ana'], channel['VERTIGO']
    post()
    tap('Ana', 'home')
    assert attendance(ana, sid) == ('missed', 'tap')
    tap('Ana', 'home', on=False)
    says('saw Vertigo at AFI last night', '2')
    assert attendance(ana, sid)[0] == 'went'


def test_naming_one_only_where_its_on(channel):
    """A photo the bot couldn't place, and then the club stopped counting posts."""
    import json
    from app import app, db, Group, StubPost
    with app.app_context():
        db.session.add(StubPost(message_id=mid('1'), group_id=1, read_json=json.dumps({'kind': 'ticket', 'titles': [], 'by': DISCORD['Ana'], 'print': None})))
        db.session.get(Group, 1).count_posts = False
        db.session.commit()
    assert bot().post('/api/internal/stubs/name', json={**who('Ana'), 'message_id': mid('1'), 'title': 'Vertigo'}).status_code == 403
    assert tap('Ana', 'film') == {}


def test_the_same_film_twice_in_a_week(channel):
    """Typed as it lets out, both times: tonight's is tonight's, whatever they saw last week. Said again an hour later, it's the same one."""
    last, tonight = showing('HEAT', 1995, days=6, hour=10), showing('HEAT', 1995, days=1, hour=10)
    at_noon = lambda days, n=1: bot().post('/api/internal/stubs/message', json={**who('Bo'), 'message_id': message_id(n, days=days), 'text': 'saw Heat at AFI'})
    assert at_noon(6).status_code == at_noon(1).status_code == 200
    assert [attendance(channel['Bo'], sid)[0] for sid in (last, tonight)] == ['went', 'went'] and earned(channel, 'Bo') == (10, 0)
    at_noon(1, n=2)
    assert earned(channel, 'Bo') == (10, 0)


def test_one_thats_only_just_begun_isnt_the_one_they_saw(channel):
    """Heat starts again at 11:30, and at noon somebody says they saw it: that's last week's, still."""
    last = showing('HEAT', 1995, days=6, hour=10)
    at_noon = lambda days: bot().post('/api/internal/stubs/message', json={**who('Bo'), 'message_id': message_id(1, days=days), 'text': 'saw Heat at AFI'})
    at_noon(6)
    from app import app, db, Showtime
    with app.app_context():
        again = db.session.get(Showtime, showing('HEAT', 1995, days=1, hour=11))
        again.start_time += timedelta(minutes=30)
        db.session.commit()
    at_noon(1)
    assert attendance(channel['Bo'], last)[0] == 'went' and earned(channel, 'Bo') == (5, 0)
