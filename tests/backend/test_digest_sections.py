"""What the Monday digest lists (digest_sections.py): more of what's rare, new and about to go, two more sections that take
turns, from what the club has watched or what's on, and a week of one-night showings set out by day."""
import json
from datetime import datetime, timedelta

import pytest

from helpers import H, client, setup_db

MONDAY = (datetime.now() - timedelta(days=datetime.now().weekday()) + timedelta(days=7)).replace(hour=10, minute=0, second=0, microsecond=0)
YEAR = str(MONDAY.year)


@pytest.fixture
def club(monkeypatch):
    """A club of five at AFI and Suns, on a Monday morning, with nothing on: each test puts up its own week."""
    import digest
    import places
    from app import app, db, Group, GroupMembership, Theatre, User
    setup_db()
    monkeypatch.setattr(places, 'club_now', lambda *_: MONDAY)
    monkeypatch.setattr(digest, '_local_now', lambda *_: MONDAY)
    with app.app_context():
        g = Group(name='Digest Club', slug='digest-club', is_public=False, theatres='afi,suns', digest_enabled=True)
        people = [User(name=n, email=f'{n}@ds.test', is_active=True) for n in ('Ana', 'Bo', 'Cy', 'Di', 'Ed')]
        db.session.add_all([g, *people])
        db.session.flush()
        db.session.add_all(GroupMembership(user_id=u.id, group_id=g.id, status='active') for u in people)
        db.session.commit()
        return Club(g.id, [u.id for u in people], {t.slug: t.id for t in Theatre.query.filter(Theatre.slug.in_(('afi', 'suns')))})


class Club:
    def __init__(self, gid, people, at):
        self.gid, self.people, self.at = gid, people, at

    def film(self, title, year, *shows, fmt=None, **facts):
        """A film with showings: hours from Monday morning, at AFI (or ('suns', hours))."""
        from app import app, db, Movie, Showtime
        with app.app_context():
            m = Movie(title=title, release_year=str(year), **facts)
            db.session.add(m)
            db.session.flush()
            for s in shows:
                where, hours = s if isinstance(s, tuple) else ('afi', s)
                db.session.add(Showtime(movie_id=m.id, theatre_id=self.at[where], start_time=MONDAY + timedelta(hours=hours), format_label=fmt))
            db.session.commit()

    def saw(self, who, title, stars=None, days=30, place='home', **film):
        from app import app, db, Movie, Stub
        import stubs
        with app.app_context():
            m = Movie.query.filter_by(title=title).first()
            day = (MONDAY - timedelta(days=days)).date()
            db.session.add(Stub(user_id=self.people[who], title=title, title_key=stubs.title_key(title), year=int(m.release_year) if m else film.get('year', 1990), seen_on=day,
                                logged_on=day, place=place, source='letterboxd', rating=stars))
            db.session.commit()

    def week(self, last=None):
        from app import app, db, Group
        import digest
        with app.test_request_context():
            g = db.session.get(Group, self.gid)
            if last:
                from app import ClubDigest
                ClubDigest.query.delete()
                db.session.add(ClubDigest(group_id=g.id, week_of=digest.week_of(MONDAY) - timedelta(days=7), published_at=datetime.utcnow(), payload_json=json.dumps(last)))
                db.session.commit()
            return digest.week(g, MONDAY)[2]


def titles(said, key):
    return next(([r['title'] for r in s['rows']] for s in said['sections'] if s['key'] == key), None)


def notes(said, key):
    return next(({r['title']: r['note'] for r in s['rows']} for s in said['sections'] if s['key'] == key), None)


def test_up_to_five_and_a_way_to_the_rest(club):
    for n in range(22):
        club.film(f'Rare {n:02}', 1961, 30 + n, 32 + n, fmt='35mm')              # two showings each, close together: not a week to set out by day
    said = club.week()
    rare = said['sections'][0]
    assert (said['layout'], rare['key'], len(rare['rows']), rare['path']) == ('kinds', 'rare', 5, '/browse?when=week&shelf=rare')
    assert rare['more'] == 22 - sum(len(s['rows']) for s in said['sections']) > 0             # what isn't listed anywhere
    assert [r['start_time'] for r in rare['rows']] == sorted(r['start_time'] for r in rare['rows'])
    assert rare['rows'][0]['note'] == '2 showings · 35mm · 1961'


def test_what_just_opened_when_hardly_anything_does(club):
    club.film('Opens Friday', YEAR, 100, ('suns', 101), 120, 121)
    club.film('Opened Saturday', YEAR, -40, -20, 30, 31, 32, 33, 34, 200)
    club.film('Out a month', YEAR, -700, 30, 31, 32, 33, 34, 200)
    said = club.week()
    assert notes(said, 'opening') == {'Opens Friday': 'and at one more theatre', 'Opened Saturday': 'opened Saturday'}
    assert next(s['title'] for s in said['sections'] if s['key'] == 'opening') == 'New in theatres'
    for n in range(3):
        club.film(f'Another {n}', YEAR, 101 + n, 121, 122, 123)
    said = club.week()
    assert 'Opened Saturday' not in titles(said, 'opening') and next(s['title'] for s in said['sections'] if s['key'] == 'opening') == 'Opening this week'


def test_a_last_chance_says_how_sure_it_is(club):
    """A run that ends well before the theatre's calendar does is on its last showing. One that just stops there might be added to."""
    club.film('Ends', 2015, -90, -60, 20)
    club.film('Goes on', 2015, *range(-80, 320, 20))                            # AFI's calendar runs on
    club.film('Two left', 2015, *(('suns', h) for h in (-90, -70, -50, 40, 60)))
    said = club.week()
    assert notes(said, 'last_chance') == {'Ends': None, 'Two left': 'two left on the calendar'}


def test_films_the_club_knows(club):
    """What they've seen is counted, and never whose it was. Whoever turned their stats off isn't."""
    from app import app, db, User
    club.film('Loved', 2015, 30, 31, 32, 33, 34, 35, 36)
    club.film('Liked by one', 2015, 30, 31, 32, 33, 34, 35, 36)
    club.film('Split', 2015, 30, 31, 32, 33, 34, 35, 36)
    for who, stars in ((0, 4.5), (1, 4), (2, 5)):
        club.saw(who, 'Loved', stars, place='theatre')
    club.saw(0, 'Liked by one', 5, place='theatre')
    for who, stars in ((0, 5), (1, 4), (3, 2), (4, 1)):
        club.saw(who, 'Split', stars, place='theatre')
    said = club.week()
    assert notes(said, 'loved') == {'Loved': 'three of you gave it four stars or more'}
    assert not any(n in json.dumps(said) for n in ('Ana', 'Bo', 'Cy'))
    with app.app_context():
        db.session.get(User, club.people[2]).stats_shown = False
        db.session.commit()
    assert notes(club.week(), 'loved') == {'Loved': 'two of you gave it four stars or more'}


def test_seen_at_home_and_more_by_a_director(club):
    club.film('Known', 2015, 30, 31, 32, 33, 34, 35, 36)
    for who in (0, 1):
        club.saw(who, 'Known')
    club.saw(2, 'Known', place='theatre')
    for n in range(2):
        club.film(f'Early Lupino {n}', 1950, director='Ida Lupino')
        club.saw(n, f'Early Lupino {n}', days=10)
    club.film('Late Lupino', 2015, 30, 31, 32, 33, 34, 35, 36, director='Ida Lupino')
    said = club.week()
    assert notes(said, 'from_home') == {'Known': 'two of you saw it at home'}
    assert notes(said, 'director') == {'Late Lupino': "you've seen two others by Ida Lupino lately"}


def test_the_others_take_turns(club):
    """Two of them a week, and last week's wait if there are others. A film's only ever said once."""
    for n in range(4):
        club.film(f'Loved {n}', 2015, 30 + n, 31, 32, 33, 34, 35, 36, fmt='35mm')
        for who in (0, 1):
            club.saw(who, f'Loved {n}', 5)
    for n in range(4):
        club.film(f'Late {n}', 2015, 12, 13, 36, 37, 60, 61, 84, 85)
    first = club.week()
    assert len([k for k in first['kinds'] if k not in ('rare', 'opening', 'last_chance')]) == 2
    then = club.week(last=first)
    turns = lambda said: {k for k in said['kinds'] if k not in ('rare', 'opening', 'last_chance')}
    assert turns(then) - turns(first)
    for said in (first, then):
        every = [r['title'] for s in said['sections'] for r in s['rows']]
        assert len(every) == len(set(every))


def test_a_week_of_one_nighters_goes_by_day_and_not_twice_running(club):
    for n in range(10):
        club.film(f'Night {n}', 1961, 9 + 24 * (n % 6), fmt='35mm')
        club.film(f'Beyond {n}', 1961, 400)
    said = club.week()
    if said['layout'] != 'days':                                                 # (five fit in the first section: the rest have to be in others)
        pytest.fail(json.dumps(said)[:600])
    assert said['sections'][0]['title'] == MONDAY.strftime('%A %-m/%-d') and [s['key'] for s in said['sections']] == sorted(s['key'] for s in said['sections'])
    assert club.week(last=said)['layout'] == 'kinds'


def test_the_site_and_the_bot_say_the_same(club):
    from app import app, ClubDigest
    import digest
    for n in range(6):
        club.film(f'Rare {n}', 1961, 30 + n, 32 + n, fmt='35mm')
    with app.app_context():
        assert digest.publish_due(MONDAY) >= 1
        kept = json.loads(ClubDigest.query.filter_by(group_id=club.gid).one().payload_json)
    bots = client().get('/api/internal/digest', query_string={'public': 1, 'group_id': club.gid}, headers=H).json
    card = client(club.people[0]).get('/api/feed', query_string={'group_id': club.gid, 'type': 'digests'}).json['cards'][0]['digest']
    assert kept['sections'] == bots['sections'] == card['sections'] and bots['kinds'] == kept['kinds']


def test_digests_from_before_still_open(club):
    import digest
    old = digest._as_now({'plans': [], 'rare': [{'title': 'X', 'reasons': ['35mm', '1961']}], 'last_chance': [], 'opening': [{'title': 'Y', 'theatres': 3}], 'polls': [], 'said': 'once'})
    assert [(s['title'], s['rows'][0]['note']) for s in old['sections']] == [('Rare this week', '35mm · 1961'), ('Opening this week', 'at 3 theatres')]
    assert 'said' not in old and old['new_on_calendar'] == []
