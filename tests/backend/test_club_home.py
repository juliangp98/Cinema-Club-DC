"""The Club page's front (club_home.py): tonight, the map, the month so far, the latest films."""
from datetime import timedelta

from helpers import client
from news_club import NOON, c, change, clock, saw, says, show, wants  # noqa: F401 — fixtures


def home(c, who='Ana'):
    r = client(c[who]).get('/api/groups/1/home')
    assert r.status_code == 200, r.json
    return r.json


def logged(c, who, title, day=-1, posted=True, **fields):
    """A film from someone's diary; `posted`: in the club's channel, not only in their diary."""
    from app import app, db, Stub, StubPost
    with app.app_context():
        s = Stub(user_id=c[who], title=title, title_key=title.lower(), year=fields.pop('year', 1999), seen_on=(NOON + timedelta(days=day)).date(),
                 **{'place': 'home', 'source': 'letterboxd', **fields})
        db.session.add(s)
        db.session.flush()
        if posted:
            db.session.add(StubPost(message_id=f'm{s.id}', group_id=1, stub_id=s.id, username=who.lower(), created_at=NOON))
        db.session.commit()
        return s.id


def test_only_members_see_it(c):
    from app import app, db, User
    with app.app_context():
        u = User(name='Nobody', email='nobody@news.test', is_active=True)
        db.session.add(u)
        db.session.commit()
        uid = u.id
    assert client(uid).get('/api/groups/1/home').status_code == 403
    assert client().get('/api/groups/1/home').status_code == 401


def test_nothing_yet(c):
    h = home(c)
    assert (h['tonight'], h['latest'], h['month']['films'], h['month']['people']) == (None, [], 0, [])
    assert h['map']['theatres'] and 'map' not in h['month']


def test_tonight_is_what_most_are_going_to(c):
    gilda, laura, sunday = show('Gilda', hour=19), show('Laura', hour=21, theatre='suns'), show('M', day=3)
    says(c, 'Bo', gilda), says(c, 'Ana', gilda, 'maybe')
    for who in ('Ana', 'Bo', 'Cy'):
        says(c, who, sunday)
    t = home(c)['tonight']
    assert (t['showtime_id'], t['tonight'], [u['name'] for u in t['going']], t['you']) == (gilda, True, ['Bo'], 'maybe')
    says(c, 'Bo', laura), says(c, 'Cy', laura)
    t = home(c)['tonight']
    assert (t['showtime_id'], t['theatre']['name'], t['you']) == (laura, 'Suns', None)


def test_with_nothing_tonight_its_the_next_thing(c):
    friday, sunday = show('Gilda', day=2), show('M', day=4)
    says(c, 'Bo', friday), says(c, 'Ana', sunday), says(c, 'Cy', sunday)
    t = home(c)['tonight']
    assert (t['showtime_id'], t['tonight']) == (friday, False)
    change('is_cancelled', friday, True)
    assert home(c)['tonight']['showtime_id'] == sunday
    show('LATER', day=9)
    says(c, 'Bo', show('LATER', day=10))
    assert home(c)['tonight']['showtime_id'] == sunday


def test_the_latest_films(c, clock):
    clock(hour=14)
    saw(c, 'Bo', 1, theatre='afi', day=-3, title='gilda')
    logged(c, 'Bo', 'Heat', day=-2), logged(c, 'Cy', 'Heat', day=-2)
    logged(c, 'Ana', 'Only in her diary', posted=False)
    logged(c, 'Ana', 'Clue', day=-1, place='theatre', theatre_name='The Byrd')
    latest = home(c, 'Vi')['latest']
    assert [(f['title'], f['theatre'], sorted(u['name'] for u in f['people'])) for f in latest] == [
        ('Clue', 'The Byrd', ['Ana']), ('Heat', None, ['Bo', 'Cy']), ('gilda 0 -3', 'AFI Silver', ['Bo'])]
    assert latest[1]['place'] == 'home' and latest[1]['at'] == '2031-06-16'
    assert latest[2]['at'].endswith('12:15:00')


def test_a_film_still_playing_is_not_there_yet(c, clock):
    from app import app, db, Attendance
    sid = show('Gilda', hour=19)
    with app.app_context():
        db.session.add(Attendance(user_id=c['Bo'], showtime_id=sid, status='went', source='site'))
        db.session.commit()
    clock(hour=20)
    assert home(c)['latest'] == []
    clock(hour=23)
    assert [f['title'] for f in home(c)['latest']] == ['Gilda']


def test_ten_at_most(c):
    for i in range(12):
        logged(c, 'Bo', f'Film {i}', day=-i - 1)
    assert [f['title'] for f in home(c)['latest']] == [f'Film {i}' for i in range(10)]


def test_the_numbers_agree_with_the_map_and_the_card(c, clock):
    """One count for all of it: the same as asking for each on its own."""
    clock(day=2)
    saw(c, 'Bo', 3, theatre='afi', day=-1), saw(c, 'Cy', 2, theatre='suns', day=0), saw(c, 'Ana', 2, day=-1), saw(c, 'Cy', 4, theatre='afi', day=-60)
    show('WANTED', day=5), wants(c, 'Bo', 'WANTED')
    h, me = home(c), client(c['Ana'])
    card = me.get('/api/groups/1/recap').json
    card.pop('map'), h['month'].pop('tidbits')
    assert h['map'] == me.get('/api/groups/1/map').json and h['month'] == card
    assert h['month']['films'] == 7 and h['wanted']['movie']['title'] == 'WANTED'


def test_a_diary_title_the_club_has_not_seen_is_counted_but_not_named(c, clock):
    clock(day=2)
    logged(c, 'Bo', 'Secret Old Film', year=1931, posted=False), logged(c, 'Bo', 'Known Old Film', year=1950)
    card = client(c['Ana']).get('/api/groups/1/recap').json
    assert card['films'] == 2 and dict(card['lines'])['Oldest'] == 'Known Old Film, 1950'
    assert 'Secret' not in str(card) and 'Secret' not in str(home(c))
