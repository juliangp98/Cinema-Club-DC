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
    assert rare['more'] == 22 - sum(1 + ('then' in r) for s in said['sections'] for r in s['rows']) > 0             # what isn't listed anywhere
    assert [r['start_time'] for r in rare['rows']] == sorted(r['start_time'] for r in rare['rows'])
    assert rare['rows'][0]['note'] == '2 showings · 35mm · 1961'


def test_what_just_opened_when_hardly_anything_does(club):
    club.film('Opens Friday', YEAR, 100, ('suns', 101), 120, 121)
    club.film('Opened Saturday', YEAR, -40, -20, 30, 31, 32, 33, 34, 200)
    club.film('Out a month', YEAR, -700, 30, 31, 32, 33, 34, 200)
    said = club.week()
    assert notes(said, 'opening') == {'Opens Friday': 'and at one more theatre', 'Opened Saturday': 'opened Saturday'}
    opening = section(said, 'opening')                                          # (its page has the one that opens, not the one that has: so no "1 more")
    assert (opening['title'], opening['path'], opening['more'], opening['see'], opening['here']) == ('New in theatres', '/browse?when=week&shelf=opening', 0, 'What opens this week', False)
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
    assert (said['sections'][0]['path'], said['sections'][0]['see']) == (f'/calendar?view=agenda&date={MONDAY.date().isoformat()}&only=1', 'Everything on Monday')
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


# ─── What Discover has besides its shelves ────────────────────────────────────

def section(said, key):
    return next((s for s in said['sections'] if s['key'] == key), None)


def bills(said):
    return [(r['title'], r['then']['title'], r['note']) for r in (section(said, 'doubles') or {'rows': []})['rows']]


@pytest.mark.parametrize('first, second, why', [
    ({'director': 'Agnès Varda'}, {'director': 'Agnès Varda'}, 'both by Agnès Varda'),
    ({'cast_json': json.dumps([{'name': 'Bill Murray'}])}, {'cast_json': json.dumps([{'name': 'Bill Murray'}])}, 'both with Bill Murray'),
    ({'fmt': '35mm'}, {'fmt': '35mm'}, 'both on 35mm'), ({'fmt': '35mm'}, {'fmt': '16mm'}, 'both on film'),
    ({'genres': 'Horror, Drama'}, {'genres': 'Horror'}, 'two horror films'),
    ({'year': 1984}, {'year': 1987}, "both from the '80s"), ({'year': 1984}, {'year': 1984}, 'both from 1984'),
    ({'genres': 'Drama'}, {'genres': 'Drama'}, None), ({}, {}, None)])
def test_two_that_go_together(club, first, second, why):
    """At one theatre, one night, with time in between. That they're on one after the other isn't a reason by itself."""
    for title, hours, facts in (('Early', 32, first), ('Late', 34.5, second)):
        year = facts.pop('year', 1995 if title == 'Early' else 2012)
        club.film(title, year, hours, runtime_minutes=100, **facts)
        club.film(f'{title} again', 2015, 400)
    if why and 'both by' in why:
        for n in range(3):                                                       # (or they'd be a spotlight: that's had its turn)
            club.film(f'Filler {n}', 2015, 12, 13)
    assert bills(club.week(last={'layout': 'kinds', 'kinds': ['spotlight'], 'sections': [{'key': 'spotlight', 'title': 'Spotlight: Agnès Varda', 'rows': []}]})) == (
        [('Early', 'Late', why)] if why else [])


def test_a_pairs_films_are_only_said_there(club):
    """Not among what's rare as well. One that's about to go stays where that's said."""
    horror = {'genres': 'Horror', 'runtime_minutes': 100}
    club.film('Rare', 1968, 32, fmt='35mm', **horror), club.film('After it', 2012, 34.5, **horror)
    club.film('Another', 1950, 60, fmt='35mm')
    said = club.week()
    assert bills(said) == [('Rare', 'After it', 'two horror films')] and titles(said, 'rare') == ['Another']
    club.film('Leaving', 1990, -90, -60, 80, **horror), club.film('And this', 1973, 82.5, **horror)
    club.film('Goes on', 2015, *range(-80, 320, 20))
    said = club.week()
    assert titles(said, 'last_chance') == ['Leaving'] and bills(said) == [('Rare', 'After it', 'two horror films')]


def test_not_with_something_playing_everywhere(club):
    from app import app, db, Group, Theatre
    with app.app_context():
        club.at['avalon'] = Theatre.query.filter_by(slug='avalon').one().id
        db.session.get(Group, club.gid).theatres = 'afi,suns,avalon'
        db.session.commit()
    for title, start in (('Big One', 30), ('Big Two', 32)):
        club.film(title, YEAR, *range(start, start + 20, 4), *(('suns', h) for h in range(start, start + 20, 4)), ('avalon', start), genres='Horror', runtime_minutes=90)
    assert bills(club.week()) == []


def test_a_turn_somebody_has_had_isnt_taken_back(club):
    """Films they've loved go first, and then a pair: made of what's left."""
    for n in range(4):
        club.film(f'Loved {n}', 2015, 30 + n, 31, 32, 33, 34, 35, 36, fmt='35mm')
        for who in (0, 1, 2):
            club.saw(who, f'Loved {n}', 5)
    club.film('Early', 1968, 57.5, genres='Horror', runtime_minutes=90), club.film('Late', 2012, 60, genres='Horror', runtime_minutes=90)
    said = club.week(last={'layout': 'days', 'kinds': []})
    assert set(titles(said, 'loved')) <= {f'Loved {n}' for n in range(4)} and bills(said) == [('Early', 'Late', 'two horror films')]


def test_somebody_with_a_run_of_films_on(club):
    """They go together under the name, not scattered among what's rare. Not the same person two weeks running."""
    for n, title in enumerate(('Cléo', 'Vagabond', 'Le Bonheur')):
        club.film(title, 1962 + n, 30 + 24 * n, fmt='35mm', director='Agnès Varda')
    for n in range(4):
        club.film(f'Rare {n}', 1950 + n, 35 + 24 * n, fmt='35mm')
    said = club.week(last={'layout': 'days', 'kinds': []})
    spot = section(said, 'spotlight')
    assert spot['title'] == 'Spotlight: Agnès Varda' and [r['title'] for r in spot['rows']] == ['Cléo', 'Vagabond', 'Le Bonheur']
    assert set(titles(said, 'rare')) == {f'Rare {n}' for n in range(4)}
    again = club.week(last={**said, 'layout': 'days'})
    assert not section(again, 'spotlight') and 'Cléo' in json.dumps(again, ensure_ascii=False)


def test_two_in_a_film_arent_a_run_for_an_actor(club):
    for n in range(2):
        club.film(f'With {n}', 1980 + n, 30 + 24 * n, 31 + 24 * n, cast_json=json.dumps([{'name': 'Isabelle Huppert'}]))
    assert not section(club.week(), 'spotlight')
    club.film('With 2', 1982, 100, 101, cast_json=json.dumps([{'name': 'Isabelle Huppert'}]))
    assert section(club.week(), 'spotlight')['title'] == 'Spotlight: Isabelle Huppert'


def test_the_longer_its_been_the_sooner_its_back(club, monkeypatch):
    """Two sections that are as good as each other, and room for one: the one that hasn't been in for longer."""
    import digest_sections as ds
    import discover
    from app import app, db, Group
    for n in range(4):
        club.film(f'Rare {n}', 1950 + n, 35 + 24 * n, fmt='35mm')
        club.film(f'New {n}', YEAR, 36 + n)
        club.film(f'Film {n}', 2015, *range(30, 50, 3))
    any_film = lambda key: lambda films, seen, ctx: ds.Section(key, key, [ds.Pick(f, f.next) for f in films])
    monkeypatch.setattr(ds, 'TAKING_TURNS', [any_film('one'), any_film('two')])
    monkeypatch.setattr(ds, 'TURNS', 1)

    def turn(kinds=(), **ago):
        with app.test_request_context():
            g = db.session.get(Group, club.gid)
            films, picks, ctx = discover.weekly(g, MONDAY, 7, 2)
            return [k for k in ds.arrange(g, MONDAY, picks, films, ctx, {'layout': 'days', 'kinds': kinds, 'ago': ago})['kinds'] if k in ('one', 'two')]
    assert turn(one=2, two=5) == ['two'] and turn(one=5, two=2) == ['one'] and turn(one=2) == ['two']            # (never is longest)
    assert turn(['one'], one=1, two=2) == ['two']


def test_how_long_its_been_is_counted_from_the_digests_before(club):
    import digest
    from app import app, db, ClubDigest, Group
    with app.test_request_context():
        for weeks, kinds in ((1, ['rare', 'classics']), (3, ['doubles', 'classics']), (20, ['epics'])):
            db.session.add(ClubDigest(group_id=club.gid, week_of=digest.week_of(MONDAY) - timedelta(days=7 * weeks), published_at=datetime.utcnow(),
                                      payload_json=json.dumps({'kinds': kinds, 'layout': 'kinds'})))
        db.session.commit()
        before = digest._before(db.session.get(Group, club.gid), MONDAY)
    assert before['kinds'] == ['rare', 'classics'] and before['ago'] == {'rare': 1, 'classics': 1, 'doubles': 2, 'epics': 3}      # digests, not weeks: one may not have gone out


def test_announced_with_no_tickets_yet(club):
    from app import app, db, Announcement, Movie
    with app.app_context():
        for n, days in enumerate((9, 12, 40)):
            db.session.add(m := Movie(title=f'Coming {n}', release_year='1970'))
            db.session.flush()
            db.session.add(Announcement(theatre_id=club.at['suns'], movie_id=m.id, expected_on=(MONDAY + timedelta(days=days)).date()))
        db.session.commit()
    coming = section(club.week(), 'announced')
    assert [(r['title'], r['start_time'], r['showtime_id']) for r in coming['rows']] == [      # (six weeks off is for later)
        (f'Coming {n}', (MONDAY + timedelta(days=d)).date().isoformat(), None) for n, d in enumerate((9, 12))]


def test_by_day_a_double_feature_keeps_its_own_heading(club):
    for n in range(10):
        club.film(f'Night {n}', 1961, 9 + 24 * (n % 6), fmt='35mm')
        club.film(f'Beyond {n}', 1961, 400)
    club.film('Early', 1968, 57.5, ('suns', 57), genres='Horror', runtime_minutes=90), club.film('Late', 2012, 60, ('suns', 90), genres='Horror', runtime_minutes=90)
    said = club.week()
    if said['layout'] == 'days' and 'doubles' in said['kinds']:
        assert said['sections'][-1]['key'] == 'doubles' and bills(said) == [('Early', 'Late', 'two horror films')]
    else:
        pytest.fail(json.dumps(said)[:600])


def test_by_day_a_spotlight_keeps_its_own_heading(club):
    """Or nothing would say whose films they are, and they could have it again the week after."""
    for n in range(10):
        club.film(f'Night {n}', 1961, 9 + 24 * (n % 6), fmt='35mm')
        club.film(f'Beyond {n}', 1961, 400)
    for n, title in enumerate(('Cléo', 'Vagabond', 'Le Bonheur')):
        club.film(title, 1962 + n, 32 + 24 * n, director='Agnès Varda')
    said = club.week()
    assert said['layout'] == 'days' and 'spotlight' in said['kinds'], json.dumps(said)[:600]
    spot = section(said, 'spotlight')
    assert spot['title'] == 'Spotlight: Agnès Varda' and [r['title'] for r in spot['rows']] == ['Cléo', 'Vagabond', 'Le Bonheur']
    every = [r['title'] for s in said['sections'] for r in s['rows']]
    assert len(every) == len(set(every)) and not section(club.week(last=said), 'spotlight')


def test_both_films_of_a_pair_have_their_poster(club):
    for title, year, hours in (('Early', 1968, 57.5), ('Late', 2012, 60)):
        club.film(title, year, hours, ('suns', 57), ('suns', 90), genres='Horror', runtime_minutes=90, poster_url=f'https://image.tmdb.org/t/p/w500/{title}.jpg')
    from app import app, Movie
    said = client().get('/api/internal/digest', query_string={'public': 1, 'group_id': club.gid}, headers=H).json
    assert bills(said) == [('Early', 'Late', 'two horror films')]
    with app.app_context():
        ids = {str(m.id) for m in Movie.query.filter(Movie.title.in_(('Early', 'Late')))}
    assert ids == set(said['posters']['sheet'].split('/')[-1].split('-')[0].lstrip('f').split('.')), said['posters']


# ─── Where each one leads ─────────────────────────────────────────────────────

def test_every_section_leads_to_its_own_place(club):
    """And what's there has every film the section lists."""
    from app import app, db, Announcement, Movie
    for n, title in enumerate(('Cléo', 'Vagabond', 'Le Bonheur')):
        club.film(title, 1962 + n, 30 + 24 * n, director='Agnès Varda')
    club.film('Early', 1968, 57.5, genres='Horror', runtime_minutes=90), club.film('Late', 2012, 60, genres='Horror', runtime_minutes=90)
    for n in range(7):
        club.film(f'Rare {n}', 1950 + n, 35 + 12 * n, fmt='35mm')
    with app.app_context():
        for n in (9, 12):
            db.session.add(m := Movie(title=f'Coming {n}', release_year='1970'))
            db.session.flush()
            db.session.add(Announcement(theatre_id=club.at['suns'], movie_id=m.id, expected_on=(MONDAY + timedelta(days=n)).date()))
        db.session.commit()
    seen = {}
    for kinds in ([], ['spotlight', 'doubles'], ['announced']):
        said = club.week(last={'layout': 'days', 'kinds': kinds, 'ago': {k: 1 for k in kinds}})
        for s in said['sections']:
            seen.setdefault(s['key'], s)
    assert seen['rare']['path'] == '/browse?when=week&shelf=rare' and seen['rare']['more'] > 0
    assert (seen['spotlight']['path'], seen['spotlight']['see']) == ('/browse?when=month&person=Agn%C3%A8s+Varda', 'Agnès Varda this month')
    assert (seen['doubles']['path'], seen['doubles']['see'], seen['doubles']['more']) == ('/discover/doubles', 'More double features', 0)
    assert (seen['announced']['path'], seen['announced']['more']) == ('/browse?when=month&tickets=soon', 0)
    me = client(club.people[0])
    for key in ('rare', 'spotlight', 'doubles', 'announced'):
        path = seen[key]['path'].replace('/browse', '/discover/browse')
        page = json.dumps(me.get(f"/api{path}{'&' if '?' in path else '?'}group_id={club.gid}").json, ensure_ascii=False)
        assert seen[key]['here'] and all(r['title'] in page for r in seen[key]['rows']), (key, page[:300])


def test_one_with_no_page_of_its_own_leads_nowhere(club):
    for n in range(4):
        club.film(f'Loved {n}', 2015, 30 + n, 31, 32, 33, 34, 35, 36)
        for who in (0, 1, 2):
            club.saw(who, f'Loved {n}', 5)
    loved = section(club.week(), 'loved')
    assert loved['rows'] and loved['path'] is None and loved['more'] == 0

