"""The map of theatres (theatre_map.py, map_shapes.py): where each goes, who's been, whose key it is,
what plays there and what's on tonight. The club's own is its members'; the rest is anyone's."""
import json
from datetime import timedelta

from helpers import client
from news_club import NOON, c, change, clock, saw, says, shares, show  # noqa: F401 — fixtures


def the_map(c, who='Ana', **asked):
    r = client(c[who]).get('/api/groups/1/map', query_string=asked)
    assert r.status_code == 200, r.json
    return r.json


def at(m, slug):
    return next(t for t in m['theatres'] if t['slug'] == slug)


def going(m, slug):
    return [(m['people'][str(uid)]['name'], n) for uid, n in at(m, slug)['going']]


# ─── Where everything is ──────────────────────────────────────────────────────

def test_the_outlines_are_whole():
    import map_shapes
    for city, shape in map_shapes.all_shapes().items():
        w, h = shape['size']
        assert shape['water'] and shape['home'], city
        for outline in (o for kind in ('water', 'home', 'ring') for o in shape.get(kind, ())):
            assert len(outline) % 2 == 0 and len(outline) >= 6
            assert all(-200 <= x <= w + 200 for x in outline[::2]) and all(-40 <= y <= h + 40 for y in outline[1::2]), city


def test_every_theatre_is_on_its_citys_map_or_at_its_edge(c):
    """And none covers another, or another's name."""
    from app import app
    import cities
    import scrapers
    import theatre_map
    from places import _flags
    for city in cities.CITIES:
        for busy in (0, 40):
            rows = [{'slug': t.slug, 'label': _flags()[2].get(t.slug, t.name), 'lat': t.lat, 'lon': t.lon, 'visits': busy, 'films': busy * 3, 'tonight': busy}
                    for t in scrapers.THEATRE_REGISTRY if t.city == city.slug]
            with app.app_context():
                shape = theatre_map.frame(city.slug, rows)
                placed = theatre_map.lay_out(shape, rows)
            w, h = shape['size']
            assert len(placed) == len(rows)
            on = [t for t in placed if not t['off']]
            assert [t['slug'] for t in placed if t['off']] == (['smi-udvar'] if city.slug == 'dc' else [])
            for i, a in enumerate(on):
                r = max(a['r'].values())
                assert r <= a['x'] <= w - r and r <= a['y'] <= h - r
                for b in on[i + 1:]:
                    assert (a['x'] - b['x']) ** 2 + (a['y'] - b['y']) ** 2 > (r + max(b['r'].values())) ** 2, (a['slug'], b['slug'])


def test_a_city_nobody_has_drawn():
    import theatre_map
    rows = [{'slug': s, 'label': s, 'lat': lat, 'lon': lon, 'films': 3, 'tonight': 0} for s, lat, lon in (('a', 41.88, -87.63), ('b', 41.95, -87.65), ('c', None, None))]
    shape = theatre_map.frame('chicago', rows)
    placed = theatre_map.lay_out(shape, rows)
    assert [t['slug'] for t in placed] == ['a', 'b'] and not any(t['off'] for t in placed)
    assert placed[0]['y'] > placed[1]['y']           # further south, further down
    assert theatre_map.frame('nowhere', rows[2:]) is None
    one = [{'slug': 'a', 'label': 'a', 'lat': 41.88, 'lon': -87.63, 'films': 0, 'tonight': 0}]
    assert theatre_map.lay_out(theatre_map.frame('chicago', one), one)[0]['off'] is None


# ─── Who goes ─────────────────────────────────────────────────────────────────

def test_who_goes_and_whose_key_it_is(c, clock):
    saw(c, 'Bo', 3, theatre='afi', day=-30), saw(c, 'Cy', 2, theatre='afi', day=-20), saw(c, 'Cy', 2, theatre='suns', day=-10)
    saw(c, 'Ana', 4, theatre='afi', day=-250), saw(c, 'Ana', 5)          # last year's, and films at home
    m = the_map(c)
    assert m['year'] == 2031 and m['years'][:2] == [2031, 2030] and m['taken'] is None
    assert going(m, 'afi') == [('Bo', 3), ('Cy', 2)] and at(m, 'afi')['key'] == c['Bo'] and at(m, 'afi')['visits'] == 5
    assert going(m, 'suns') == [('Cy', 2)] and at(m, 'suns')['key'] is None       # two visits don't take it
    assert at(m, 'avalon')['visits'] == 0 and at(m, 'avalon')['going'] == []       # they follow it
    assert at(m, 'afi')['r']['who'] > at(m, 'suns')['r']['who'] > at(m, 'avalon')['r']['who']

    m = the_map(c, year=2030)
    assert going(m, 'afi') == [('Ana', 4)] and at(m, 'afi')['key'] == c['Ana'] and at(m, 'suns')['visits'] == 0
    assert the_map(c, year=1999)['year'] == m['years'][-1] and the_map(c, year=2050)['year'] == 2031


def test_a_tie_leaves_the_key_where_it_is_and_the_map_agrees_with_the_bot(c, clock):
    """Cy got to three first, but it was Bo who had it when the bot last counted."""
    import club_news
    from app import app, db, Group
    saw(c, 'Bo', 3, theatre='afi', day=-3)
    with app.app_context():
        club_news.settle(db.session.get(Group, 1))
        db.session.commit()
    saw(c, 'Cy', 3, theatre='afi', day=-10)
    assert at(the_map(c), 'afi')['key'] == c['Bo']
    saw(c, 'Cy', theatre='afi', day=-1)
    m = the_map(c)
    assert at(m, 'afi')['key'] == c['Cy'] and going(m, 'afi') == [('Cy', 4), ('Bo', 3)]
    assert m['taken'] == {'theatre': 'afi', 'by': c['Cy'], 'from': None}           # (two weeks ago nobody had it)


def test_the_last_key_to_change_hands(c, clock):
    saw(c, 'Bo', 3, theatre='afi', day=-40), saw(c, 'Cy', 4, theatre='afi', day=-3), saw(c, 'Ana', 3, theatre='suns', day=-5)
    m = the_map(c)
    assert m['taken'] == {'theatre': 'afi', 'by': c['Cy'], 'from': c['Bo']} and m['people'][str(c['Bo'])]['name'] == 'Bo'


def test_early_in_january_it_is_still_last_years(c, clock):
    saw(c, 'Bo', 3, theatre='afi', day=-1)
    clock(day=197, hour=12)                          # January 1
    m = the_map(c)
    assert m['year'] == 2031 and m['years'][0] == 2032 and at(m, 'afi')['key'] == c['Bo']
    saw(c, 'Cy', theatre='suns', day=196)            # New Year's Eve: that's last year's too
    assert the_map(c)['year'] == 2031
    saw(c, 'Cy', theatre='suns', day=197)
    clock(day=198)
    m = the_map(c)
    assert m['year'] == 2032 and at(m, 'afi')['visits'] == 0 and going(m, 'suns') == [('Cy', 1)]


def test_a_screening_counts_once_it_is_over(c, clock):
    says(c, 'Bo', show('THE RED SHOES', hour=19))
    clock(hour=20)
    assert at(the_map(c), 'afi')['visits'] == 0
    clock(hour=22, minute=30)
    assert at(the_map(c), 'afi')['visits'] == 1


# ─── What plays, and tonight ──────────────────────────────────────────────────

def film(title, year, genres='', *theatres, day=1, n=1):
    from app import app, db, Movie, Showtime
    for t in theatres:
        for i in range(n):
            sid = show(title, day=day + i, theatre=t)
    with app.app_context():
        m = db.session.get(Showtime, sid).movie
        m.release_year, m.genres = str(year), genres
        db.session.commit()


def test_what_plays_goes_by_the_film(c):
    """Not by the showing: a new release six times a day is one film."""
    film('OLD', 1948, 'drama', 'afi'), film('OLDER', 1927, '', 'afi', day=-20), film('ABOUT A FILM', 1990, 'Documentary, History', 'afi')
    film('SMALL NEW ONE', 2031, 'drama', 'afi', n=9), film('LONG AGO', 1950, '', 'suns', day=-200)
    film('EVERYWHERE', 2031, 'action', 'afi', 'alamo-dc', 'avalon')
    r = client().get('/api/theatres-map', query_string={'city': 'dc'}).json
    afi = at(r, 'afi')
    assert afi['films'] == 5 and [(m['kind'], m['share']) for m in afi['mix']] == [('repertory', 40), ('documentary', 20), ('big', 20), ('independent', 20)]
    assert at(r, 'suns')['films'] == 0 and at(r, 'suns')['mix'] == []


def test_the_shares_always_make_a_hundred():
    from theatre_map import _shares
    for kinds in (['big'] * 1 + ['repertory'] * 1 + ['independent'] * 1, ['big'] * 2 + ['repertory'] * 4 + ['documentary'], ['big'] * 199 + ['repertory']):
        assert sum(m['share'] for m in _shares(kinds)) == 100
    assert _shares([]) == []


def test_tonight_is_what_has_not_started(c, clock):
    show('MATINEE', hour=11), show('GILDA', hour=19), show('LATE', hour=22), show('TOMORROW', day=1)
    change('is_cancelled', show('OFF', hour=20), True)
    assert at(client().get('/api/theatres-map').json, 'afi')['tonight'] == 2


# ─── Whose it is ──────────────────────────────────────────────────────────────

def test_who_goes_is_the_clubs_own(c):
    from app import app, db, GroupMembership, User
    saw(c, 'Bo', 3, theatre='afi')
    public = client().get('/api/theatres-map')
    assert public.status_code == 200 and not {'people', 'taken', 'years'} & set(public.json)
    assert not any({'going', 'key', 'visits'} & set(t) for t in public.json['theatres']) and 'Bo' not in json.dumps(public.json)
    with app.app_context():
        out = User(name='Out', email='out@news.test', is_active=True)
        db.session.add(out)
        db.session.flush()
        db.session.add(GroupMembership(user_id=out.id, group_id=1, status='pending', role='member'))
        db.session.commit()
        out = out.id
    for path in ('map', 'recap', 'recap.png'):
        assert client().get(f'/api/groups/1/{path}').status_code == 401 and client(out).get(f'/api/groups/1/{path}').status_code == 403


def test_two_cities(c):
    """A club's map is its own city's, or another one's it follows theatres in."""
    from app import app, db, Group, Theatre
    with app.app_context():
        far = Theatre.query.filter_by(slug='amc-empire').first() or Theatre(slug='amc-empire', name='AMC Empire 25', city='nyc')
        far.is_active, far.latitude, far.longitude = True, 40.7565, -73.9885
        db.session.add(far)
        db.session.commit()
    assert the_map(c, city='nyc')['city'] == 'dc'
    with app.app_context():
        db.session.get(Group, 1).theatres = 'afi,amc-empire'
        db.session.commit()
    saw(c, 'Bo', theatre='amc-empire')
    m = the_map(c, city='nyc')
    assert m['city'] == 'nyc' and [t['slug'] for t in m['theatres']] == ['amc-empire'] and going(m, 'amc-empire') == [('Bo', 1)]
    assert [t['slug'] for t in the_map(c)['theatres']] == ['afi']
