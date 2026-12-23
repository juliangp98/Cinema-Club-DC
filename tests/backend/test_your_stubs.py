"""Your stubs, the page (your_stubs.py): what your films add up to, who was there with you, saying
where the ones nobody could place were, and adding one by hand."""
from datetime import timedelta

import pytest

from helpers import client
from letterboxd_club import DIARY, TODAY, attendance, channel, club, showing  # noqa: F401 — fixtures
from test_stubs import earned, films, post

YESTERDAY = TODAY - timedelta(days=1)
PADDINGTON = {'tmdb_title': 'Paddington', 'release_year': '2014', 'poster_url': 'https://image.tmdb.org/p.jpg'}


@pytest.fixture
def tmdb(monkeypatch):
    """TMDB knows Paddington (116149), and nothing else."""
    import enrich
    asked = []
    monkeypatch.setattr(enrich, 'tmdb_details', lambda i: asked.append(i) or (PADDINGTON if i == 116149 else None))
    return asked


def page(c, viewer='Ana', of='Ana'):
    return client(c[viewer]).get(f'/api/users/{c[of]}/history').json


def add(c, who='Ana', **data):
    return client(c[who]).post('/api/stubs', json={'tmdb_id': 116149, 'seen_on': YESTERDAY.isoformat(), 'where': 'home', 'group_id': 1, **data})


def unplaced(c, who='Ana'):
    return client(c[who]).get('/api/stubs/unplaced').json


# ─── The count ────────────────────────────────────────────────────────────────

@pytest.fixture
def midyear(monkeypatch):
    """Late enough in a month and a year that "two days ago" is in both."""
    import places
    real = places.now_in
    if TODAY.day < 4:
        pytest.skip('the first days of a month: these films are in two of them')
    return real


def test_the_count_is_the_leaderboards(channel, midyear):
    import club_stats
    from app import app, db, Group
    post(title='Paddington', year=2014)
    now = page(channel)['counts']
    assert (now['films'], now['theatre'], now['home'], now['month']) == (3, 2, 1, 3)             # the two plans nobody took back, and the film
    assert now['top'] == {'name': 'AFI', 'slug': 'afi', 'visits': 2} and now['year'] == TODAY.year
    with app.app_context():
        import places
        shows, home = club_stats._club_screenings(db.session.get(Group, 1), [channel['Ana']], club_stats.since_of('year'), places.now_in())
        assert (len(shows[channel['Ana']]), home[channel['Ana']]) == (now['theatre'], now['home'])
    assert page(channel, 'Bo')['counts'] == now                                                    # someone else sees the same number
    assert page(channel, 'Bo', 'Bo')['counts'] == {'year': TODAY.year, 'films': 0, 'theatre': 0, 'home': 0, 'month': 0, 'top': None}


def test_last_year_isnt_this_year(channel, tmdb):
    assert add(channel, seen_on=f'{TODAY.year - 1}-06-01').status_code == 200
    assert page(channel)['counts']['home'] == 0 and ('Paddington', 'home') in films(channel)


# ─── Who was there ────────────────────────────────────────────────────────────

def test_with_whom(channel):
    ana, bo = client(channel['Ana']), client(channel['Bo'])
    bo.post('/api/attendance', json={'showtime_id': channel['VERTIGO'], 'status': 'went'})
    theirs = {i['title']: i['with'] for i in page(channel)['items']}
    assert theirs['VERTIGO'] == [{'id': channel['Bo'], 'name': 'Bo'}] and theirs['NORTH BY NORTHWEST in 70mm'] == []
    assert page(channel, 'Bo')['items'][-1]['with'] == [] and page(channel, 'Ana', 'Bo')['items'][0]['with'] == [{'id': channel['Ana'], 'name': 'Ana'}]
    ana.post('/api/attendance', json={'showtime_id': channel['VERTIGO'], 'status': 'missed'})
    assert next(i for i in page(channel)['items'] if i['title'] == 'VERTIGO')['with'] == []         # you weren't there, so with nobody


def test_only_people_in_a_club_you_share(channel):
    """Cy went too, but isn't in a club with Ana."""
    from app import app, db, Attendance, User
    with app.app_context():
        cy = User(name='Cy', email='cy@lb.test', is_active=True)
        db.session.add(cy)
        db.session.flush()
        db.session.add(Attendance(user_id=cy.id, showtime_id=channel['VERTIGO'], status='went', source='site'))
        db.session.commit()
    assert all(i['with'] == [] for i in page(channel)['items'])


# ─── "Where did you see these?" ───────────────────────────────────────────────

def test_where_did_you_see_these(channel):
    afi, suns = showing('Paddington', theatre='afi', year='2014'), showing('Paddington', theatre='suns', year='2014')
    late = showing('Paddington', theatre='afi', year='2014', hour=22)
    post(title='Paddington', year=2014)
    post(n='2', title='Brazil', year=1985)
    d = unplaced(channel)
    assert [f['title'] for f in d['films']] == ['Paddington'] and d['ids'] == [d['films'][0]['stub_id']]      # Brazil wasn't on: at home
    assert {o['showtime_id'] for o in d['films'][0]['options']} == {afi, suns}                                # each theatre once, at its likeliest time
    assert late not in {o['showtime_id'] for o in d['films'][0]['options']}
    before = earned(channel)
    ana = client(channel['Ana'])
    assert ana.put(f"/api/stubs/{d['ids'][0]}", json={'where': str(suns)}).status_code == 200
    assert attendance(channel['Ana'], suns) == ('went', 'tap') and unplaced(channel) == {'ids': [], 'films': []}
    assert earned(channel) == (before[0] + 5, before[1] - 2)


def test_one_you_said_you_missed_isnt_offered(channel):
    afi = showing('Paddington', theatre='afi', year='2014')
    client(channel['Ana']).post('/api/attendance', json={'showtime_id': afi, 'status': 'missed'})
    suns = showing('Paddington', theatre='suns', year='2014')
    post(title='Paddington', year=2014)
    assert [[o['showtime_id'] for o in f['options']] for f in unplaced(channel)['films']] == [[suns]]


def test_the_rest_were_at_home(channel):
    for n, title in enumerate(('Paddington', 'Brazil')):
        showing(title, theatre='afi', year='2014')
        post(n=str(n), title=title, year=2014)
    ids = unplaced(channel)['ids']
    before = page(channel)['counts']
    assert len(ids) == 2
    bo = client(channel['Bo'])
    assert bo.put('/api/stubs/unplaced', json={'home': ids}).json == {'done': 0}                              # only your own
    assert client(channel['Ana']).put('/api/stubs/unplaced', json={'home': ids + [999, 'x', None]}).json == {'done': 2}
    assert unplaced(channel)['ids'] == [] and set(films(channel)) == {('Paddington', 'home'), ('Brazil', 'home')}
    now = page(channel)['counts']
    assert now['films'] == before['films'] and now['home'] == before['home'] + 2                              # they counted already, just not as home
    for junk in ({}, {'home': 'all'}, {'home': None}):
        assert client(channel['Ana']).put('/api/stubs/unplaced', json=junk).json == {'done': 0}


# ─── Adding one ───────────────────────────────────────────────────────────────

def test_adding_one(channel, tmdb):
    before = earned(channel)
    r = add(channel, where='theatre', theatre='Senator Theatre', format='35mm').json
    assert r['had'] is False
    f = next(f for f in page(channel)['films'] if f['stub_id'] == r['stub_id'])
    assert (f['title'], f['year'], f['place'], f['theatre'], f['format_label'], f['poster_url']) == ('Paddington', 2014, 'theatre', 'Senator Theatre', '35mm', 'https://image.tmdb.org/p.jpg')
    assert earned(channel) == (before[0] + 5, before[1])
    assert ('Paddington', 'theatre') in films(channel, 'Bo')                                                  # listed in the club they added it from


def test_adding_one_we_were_showing_checks_you_in(channel, tmdb):
    suns = showing('Paddington', theatre='suns', year='2014', tmdb=116149)
    form = client(channel['Ana']).get(f'/api/stubs/playing?tmdb_id=116149&title=Paddington&year=2014&day={YESTERDAY}').json
    assert [o['showtime_id'] for o in form['options']] == [suns] and '35mm' in form['formats']
    assert add(channel, where=str(suns)).status_code == 200
    assert attendance(channel['Ana'], suns) == ('went', 'tap') and films(channel) == [] and tmdb == []        # (a film of ours isn't looked up)


def test_adding_it_twice_is_one_film(channel, tmdb):
    first, again = add(channel).json, add(channel, where='theatre', theatre='Senator').json
    assert (first['had'], again['had'], first['stub_id'] == again['stub_id']) == (False, True, True)
    assert films(channel) == [('Paddington', 'theatre')]


def test_adding_the_one_letterboxd_has(channel, tmdb):
    post(title='Paddington', year=2014)
    assert add(channel).json['had'] is True and films(channel) == [('Paddington', 'home')]


@pytest.mark.parametrize('data, status', [({'tmdb_id': None}, 400), ({'tmdb_id': 5}, 503), ({'where': None}, 400), ({'where': 'moon'}, 400),
                                          ({'seen_on': 'soon'}, 400), ({'seen_on': (TODAY + timedelta(days=2)).isoformat()}, 400), ({'where': '999999'}, 409)])
def test_what_cant_be_added(channel, tmdb, data, status):
    r = add(channel, **data)
    assert r.status_code == status and r.json['error'] and films(channel) == []


def test_one_an_admin_took_off_stays_off(channel, tmdb):
    from app import app, db, Stub
    sid = add(channel).json['stub_id']
    r = client(channel['Adm']).post(f"/api/groups/{channel['slug']}/members/{channel['Ana']}/edit", json={'do': 'watch_off', 'stub_id': sid})
    assert r.status_code == 200, r.json
    assert add(channel, where='theatre', theatre='Senator').status_code == 403
    with app.app_context():
        assert db.session.get(Stub, sid).place == 'home'


def test_a_club_youre_not_in_doesnt_list_it(channel, tmdb):
    from app import app, db, Stub
    sid = add(channel, group_id=999).json['stub_id']
    with app.app_context():
        assert db.session.get(Stub, sid).tap_club_id is None
    assert films(channel) and films(channel, 'Bo') == []


def test_so_many_an_hour(channel, tmdb, monkeypatch):
    import your_stubs
    monkeypatch.setattr(your_stubs, 'ADDED_AN_HOUR', 1)
    assert add(channel).status_code == 200 and add(channel).status_code == 429
