"""The small true things (tidbits.py): which are worth saying, what they say, and what they never give away."""
import json
from datetime import datetime, timedelta

import pytest

from helpers import client
from news_club import NOON, c, clock, saw, says, shares, show  # noqa: F401 — fixtures
from test_recaps import film, recap, went

THIS_YEAR, JUNE = '2031', '2031-06'


def facts():
    import tidbits
    from app import db, Group
    return tidbits.Facts(db.session.get(Group, 1))


def out(c, title, *who, day=-1, hour=19, minute=15, theatre='afi', label=None, **movie):
    """These people went to it. The film's `genres`, `runtime_minutes`, `director`…"""
    sid = show(title, day=day, hour=hour, minute=minute, theatre=theatre, year=movie.pop('year', '2031'), format_label=label)
    film(sid, **movie), went(c, sid, *who)
    return sid


def logged(c, who, title, day=-1, posted=False, place='home', **fields):
    """A film of theirs from Letterboxd: only they know, or it's been in the club's channel."""
    from app import app, db, Stub, StubPost
    with app.app_context():
        s = Stub(user_id=c[who], title=title, title_key=title.lower(), seen_on=(NOON + timedelta(days=day)).date(), place=place, source='letterboxd', **fields)
        db.session.add(s)
        db.session.flush()
        if posted:
            db.session.add(StubPost(message_id=f'p{s.id}', group_id=1, stub_id=s.id))
        db.session.commit()


def member(c, name, **fields):
    from app import app, db, GroupMembership, User
    with app.app_context():
        u = User(name=name, email=f'{name.lower()}@news.test', is_active=True, **fields)
        db.session.add(u)
        db.session.flush()
        db.session.add(GroupMembership(user_id=u.id, group_id=1, status='active', role='member'))
        db.session.commit()
        c[name] = u.id


def told(c, key, who=None, to=None, period=None):
    """What one of them says, about someone or the club, to a member (None: as the club would be told it)."""
    import tidbits
    from app import app, db, Group, User
    with app.test_request_context():
        t = tidbits.one(db.session.get(Group, 1), f"{key}:{c[who] if who else 'club'}:{period or (THIS_YEAR if who else JUNE)}", to and db.session.get(User, c[to]))
        return t and t['text']


def test_a_film_is_the_same_one_whichever_list_it_came_from(c, clock):
    """Ours, or somebody's diary: by our id, else TMDB's, else its title and year (a remake is another film)."""
    from app import app, db, LetterboxdEntry, Stub
    sid = show('The Red Shoes', day=-3)
    film(sid, tmdb_id=19542), went(c, sid, 'Ana')
    day = (NOON - timedelta(days=5)).date()
    with app.app_context():
        logged = lambda who, title, year, tmdb=None, **how: db.session.add(Stub(
            user_id=c[who], title=title, title_key=title.lower(), year=year, tmdb_id=tmdb, seen_on=day, source='letterboxd', place='home', **how))
        logged('Bo', 'The Red Shoes', 1948, 19542), logged('Ana', 'Heat', 1995, 949), logged('Bo', 'Heat', 1995), logged('Cy', 'Heat', 1986)
        db.session.add(LetterboxdEntry(user_id=c['Bo'], guid='h', watched_on=day, title='Heat', year=1995, tmdb_id=949, runtime=170))
        db.session.commit()
        by = {(v.who, v.film.title, v.film.year): v.film for v in facts().views}
        assert by[c['Bo'], 'The Red Shoes', 1948] is by[c['Ana'], 'The Red Shoes', 1948]
        assert by[c['Bo'], 'Heat', 1995] is by[c['Ana'], 'Heat', 1995] is not by[c['Cy'], 'Heat', 1986]
        assert by[c['Bo'], 'Heat', 1995].minutes == 170 and by[c['Cy'], 'Heat', 1986].minutes is None


def test_a_private_film_is_counted_and_never_told(c, clock):
    from app import app
    saw(c, 'Bo', 2, day=-1), saw(c, 'Bo', 1, theatre='afi', day=-2)
    with app.app_context():
        import tidbits
        f = facts()
        seen = lambda period=JUNE, **who: [v.film.title for v in tidbits.Look(f, period, **who).views]
        assert len(f.between(datetime(2031, 6, 1), datetime(2031, 7, 1))) == 3
        assert seen() == ['Bo 0 -2'] == seen(who=c['Bo']) and len(seen(who=c['Bo'], mine=True)) == 3 and seen('2031-05') == []


def test_films_are_matched_to_ours_as_they_were_one_by_one(c, clock):
    """stubs.ours looks only at the films it could be, and picks the one it always did."""
    import letterboxd
    import stubs
    from app import app, db, Movie, Stub
    with app.app_context():
        for title, year, tmdb in (('Solaris', '1972', None), ('SOLARIS in 35mm', '1972', 593), ('Solaris', '2002', 2103), ('Ran', '', 11645), ("Schindler's List", '1993', None)):
            db.session.add(Movie(title=title, release_year=year, tmdb_id=tmdb))
        for i, (title, year, tmdb) in enumerate((('Solaris', 1972, None), ('Solaris', 1972, 593), ('Solaris', 2002, None), ('Solaris', 1973, None), ('Ran', 1985, 11645),
                                  ('Schindler’s List', 1994, 424), ('Schindlers List', 1993, None), ('Nothing of Ours', 1993, None))):
            db.session.add(Stub(user_id=c['Bo'], title=title, title_key=title.lower(), year=year, tmdb_id=tmdb, seen_on=(NOON - timedelta(days=i)).date(), source='letterboxd'))
        db.session.commit()
        logged, movies = Stub.query.all(), Movie.query.all()
        slowly = {s.id: next((m.id for m in movies if letterboxd.same_film(m, s.film)), None) for s in logged}
        got = stubs.ours(logged)
        assert {sid: m.id for sid, m in got.items()} == {sid: m for sid, m in slowly.items() if m} and len(got) == 7


# ─── Each of them: just under what it takes, on it, and level with someone ────

def test_more_of_a_kind_than_anyone(c, clock):
    for i in range(8):
        out(c, f'a{i}', 'Ana', day=-20 - i, genres='thriller,drama' if i < 3 else 'comedy,drama')
        out(c, f'b{i}', 'Bo', day=-20 - i, genres='thriller,drama' if i < 1 else 'western,drama')
    assert told(c, 'genre', 'Ana') == 'Ana goes to more comedies than anyone: 5 of 8 films this year.'        # (never drama; three thrillers aren't many)
    assert told(c, 'genre', 'Bo', to='Bo') == 'You go to more westerns than anyone: 7 of 8 films this year.'
    for i in range(5):
        out(c, f'more{i}', 'Bo', day=-5, genres='comedy')
    assert told(c, 'genre', 'Ana') is None                                                                    # level: nobody's
    logged(c, 'Ana', 'a5', day=-2), logged(c, 'Ana', 'a6', day=-3)
    assert told(c, 'genre', 'Ana', to='Ana') is None                                                          # …and what's at home doesn't count


def test_how_old_the_films_are(c, clock):
    for i in range(9):
        out(c, f'old{i}', 'Ana', day=-20 - i, year='1971')
    assert told(c, 'age', 'Ana') is None
    out(c, 'old9', 'Ana', day=-2, year='2031')
    assert told(c, 'age', 'Ana') == "Ana's films this year are 54 years old on average."
    assert told(c, 'age', 'Ana', to='Ana') == 'Your films this year are 54 years old on average.'
    clock(day=300)
    assert told(c, 'age', 'Ana', to='Ana') == 'Your films in 2031 were 54 years old on average.'


def test_weeks_in_a_row(c, clock):
    for week in (0, 1, 2):
        saw(c, 'Ana', theatre='afi', day=-1 - 7 * week)
    logged(c, 'Ana', 'At home', day=-22)
    assert told(c, 'weeks', 'Ana') is None                          # the week at home isn't one out
    saw(c, 'Ana', theatre='afi', day=-22)
    assert told(c, 'weeks', 'Ana') == 'Ana has been to the movies four weeks in a row.'
    clock(day=6)
    assert told(c, 'weeks', 'Ana', to='Ana') == "You've been to the movies four weeks in a row."
    clock(day=14)                                                    # a week without
    assert told(c, 'weeks', 'Ana', to='Ana') == 'You went to the movies four weeks in a row, up to June 17.'


def test_weeks_are_counted_across_the_new_year(c, clock):
    for week in range(5):
        saw(c, 'Ana', theatre='afi', day=212 - 7 * week)             # the last one's January 16
    clock(day=213)
    assert told(c, 'weeks', 'Ana', period='2032') == 'Ana has been to the movies five weeks in a row.'


def test_late_shows_and_matinees_are_ones_with_a_time(c, clock):
    for i in range(7):
        out(c, f'late{i}', 'Ana', day=-10 - i, hour=22 if i < 4 else 19)
    for i in range(6):
        logged(c, 'Ana', f'stub {i}', day=-30 - i, place='theatre', posted=True)                              # (noon, as far as we know)
    assert told(c, 'time_of_day', 'Ana') is None
    out(c, 'late7', 'Ana', day=-2, hour=22)
    assert told(c, 'time_of_day', 'Ana') == 'Ana likes the late show: five of eight screenings this year started at 9:30 PM or later.'
    out(c, 'early', 'Ana', day=-2, hour=13), out(c, 'early2', 'Ana', day=-3, hour=13)
    assert told(c, 'time_of_day', 'Ana') is None                                                              # half isn't most
    for i in range(8):
        out(c, f'noon{i}', 'Bo', day=-10 - i, hour=12)
    assert told(c, 'time_of_day', 'Bo', to='Bo') == 'You like a matinee: all eight of your screenings this year started before 5 PM.'


def test_the_longest_sit(c, clock):
    out(c, 'Long', 'Ana', runtime_minutes=149), out(c, 'Unknown', 'Ana', runtime_minutes=None)
    assert told(c, 'longest_sit', 'Ana') is None
    out(c, 'Longer', 'Ana', 'Bo', day=-3, runtime_minutes=238)
    assert told(c, 'longest_sit', 'Ana') == "Ana's longest sit this year: Longer, 3h 58m."
    clock(day=300)
    assert told(c, 'longest_sit', 'Bo', to='Bo') == 'Your longest sit of 2031: Longer, 3h 58m.'


def test_films_on_film(c, clock):
    out(c, 'One', 'Ana', 'Bo', label='35mm'), out(c, 'One', 'Ana', day=-4, label='35mm'), out(c, 'Two', 'Ana', 'Bo', day=-2, label='70mm IMAX')
    assert told(c, 'on_film', 'Ana') is None                                                                  # two films, one of them twice
    out(c, 'Three', 'Ana', 'Bo', day=-3, label='Nitrate')
    assert told(c, 'on_film', 'Ana') == 'Ana has seen three films on 35mm or 70mm this year.'                 # level with Bo
    out(c, 'Four', 'Bo', day=-3, label='35mm')
    assert told(c, 'on_film', 'Bo', to='Bo') == "You've seen four films on 35mm or 70mm this year, the most of anyone."


def test_going_back_for_it(c, clock):
    first = show('Heat', day=-4)
    says(c, 'Ana', first), out(c, 'Heat', 'Ana', day=-2)
    assert told(c, 'again', 'Ana') is None                                                                    # a plan nobody took back isn't having been
    went(c, first, 'Ana')
    assert told(c, 'again', 'Ana') == 'Ana saw Heat on June 14, then again on the 16th.'
    out(c, 'Ran', 'Bo', day=-3), logged(c, 'Bo', 'Ran', day=-2, posted=True, year=2031)
    assert told(c, 'again', 'Bo') is None                                                                     # logged the day after: the same viewing
    logged(c, 'Bo', 'Ran', day=-40, posted=True, year=2031), out(c, 'Ran', 'Bo', day=-1)
    assert told(c, 'again', 'Bo', to='Bo') == "You've seen Ran three times, most recently on June 17."


def by(name, *cast):
    return {'director': name, 'crew_json': json.dumps([{'name': name, 'job': 'Director'}]), 'cast_json': json.dumps([{'name': n} for n in cast])}


def test_who_the_club_keeps_running_into(c, clock):
    out(c, 'Rope', 'Ana', day=-9, **by('Hitchcock', 'James Stewart')), out(c, 'Harvey', 'Ana', day=-8, **by('Koster', 'James Stewart'))
    assert told(c, 'running_into') is None
    out(c, 'Bend', 'Ana', day=-7, **by('Mann', 'James Stewart'))
    assert told(c, 'running_into') is None                                                                    # three, all Ana's
    went(c, show('Bend', day=-6), 'Bo')
    assert told(c, 'running_into') == 'James Stewart has turned up three times this month: Rope, Harvey and Bend.'
    for i, title in enumerate(('Ran', 'Ikiru', 'Kagemusha')):
        out(c, title, 'Bo', 'Cy', day=-5 + i, **by('Akira Kurosawa', f'someone {i}'))
    assert told(c, 'running_into') is None                                                                    # two are level
    out(c, 'Dreams', 'Bo', day=-1, **by('Akira Kurosawa'))
    assert told(c, 'running_into') == 'Four Akira Kurosawa films this month, most recently Dreams.'
    clock(day=30)
    assert told(c, 'running_into') == 'Four Akira Kurosawa films in June, most recently Dreams.'


def test_two_who_come_as_a_pair_and_a_whole_cast(c, clock):
    for i, t in enumerate(('A', 'B', 'C')):
        out(c, t, 'Ana', 'Bo', day=-5 + i, **by(f'director {i}', 'Fred Astaire', 'Ginger Rogers'))
    assert told(c, 'running_into') == 'Fred Astaire and Ginger Rogers have turned up together three times this month: A, B and C.'
    for t in 'ABC':
        film(show(t, day=5), cast_json=json.dumps([{'name': n} for n in ('Fred Astaire', 'Ginger Rogers', 'Someone Else')]))
    assert told(c, 'running_into') is None


def test_the_one_most_of_you_saw_and_the_biggest_night(c, clock):
    for n in ('Di', 'Ed'):
        member(c, n)
    night = out(c, 'Ran', 'Ana', 'Bo', day=-9)
    out(c, 'Ran', 'Cy', day=-5)
    assert told(c, 'most_seen') is None is told(c, 'biggest_night')
    logged(c, 'Vi', 'Ran', day=-3, year=2031)
    assert told(c, 'most_seen') is None                                                                       # Vi's is private
    out(c, 'Ran', 'Di', day=-2)
    assert told(c, 'most_seen') == 'Four of you have seen Ran this month, more than half the club.' and told(c, 'biggest_night') is None
    went(c, night, 'Cy', 'Ed')
    assert told(c, 'biggest_night') == 'Four of you were at Ran on June 9.'
    out(c, 'Heat', 'Ana', 'Bo', 'Cy', 'Di', day=-1)
    assert told(c, 'biggest_night') == 'Four of you were at Heat on June 17.'                                 # level: the latest
    assert told(c, 'most_seen') == 'Five of you have seen Ran this month, more than half the club.'


def test_only_one_of_you_saw_it(c, clock):
    rare = out(c, 'Rare', 'Ana', day=-3)
    out(c, 'Rare Birds', 'Bo', day=-3), show('Rare', day=-4, hour=21), show('Rare', day=-5)
    for n, day in (('Bo', -4), ('Cy', -5)):
        for i in range(4):
            show(f'{n} film', day=day - i)
        out(c, f'{n} film', n, day=day)                                                                       # (five showings each: anybody could have gone)
    assert told(c, 'only_one') is None                                                                        # three people are too few to be "the only one"
    out(c, 'Vi film', 'Vi', day=-6), [show('Vi film', day=-10 - i) for i in range(3)]
    assert told(c, 'only_one') is None                                                                        # "Rare" and "Rare Birds" could be one film listed twice
    film(show('Rare Birds', day=-20), title='Birds')
    assert told(c, 'only_one') == 'Bo is the only one who caught Birds. It showed twice.'
    [show('Birds', day=-30 - i) for i in range(2)]
    assert told(c, 'only_one') == 'Ana is the only one who caught Rare. It showed three times.'
    from app import app, db, Showtime, User
    with app.app_context():
        db.session.get(User, c['Ana']).stats_shown = False
        db.session.commit()
    assert told(c, 'only_one') is None                                                                        # Ana's turned these off
    with app.app_context():
        db.session.get(User, c['Ana']).stats_shown = True
        db.session.commit()
    later = show('Rare', day=3)
    assert told(c, 'only_one') is None                                                                        # there's another chance
    with app.app_context():
        db.session.get(Showtime, later).is_cancelled = True
        db.session.commit()
    logged(c, 'Cy', 'Rare', day=-100, year=2031)
    assert told(c, 'only_one') is None and rare                                                               # somebody has, and it isn't said who


def test_nights_in_a_row(c, clock):
    for i, who in enumerate(('Ana', 'Ana', 'Ana')):
        out(c, f'n{i}', who, day=-8 + i)
    assert told(c, 'nights') is None
    out(c, 'n3', 'Ana', day=-5)
    assert told(c, 'nights') is None                                                                          # one person's
    out(c, 'n3', 'Bo', day=-5)
    assert told(c, 'nights') == 'Somebody was out four nights in a row, June 10 to 13.'
    out(c, 'n4', 'Bo', day=-4, hour=13), out(c, 'n5', 'Bo', day=-2, hour=0, minute=30)                        # half past midnight is the night before's
    assert told(c, 'nights') == 'Somebody was out six days in a row, June 10 to 15.'
    for d in (-2, -1):
        out(c, f'd{d}', 'Cy', day=d)
    assert told(c, 'nights') == 'Somebody has been out eight days in a row, since June 10.'


# ─── What they never do ───────────────────────────────────────────────────────

def everything(to=None):
    """Every one there is to say to somebody, about anyone and the club, this year and by the month."""
    import tidbits
    from app import app, db, Group, User
    with app.test_request_context():
        g, viewer = db.session.get(Group, 1), to and db.session.get(User, to)
        f = tidbits.facts(g)
        periods = [str(f.now.year)] + [f'{f.now.year}-{m:02d}' for m in range(1, f.now.month + 1)]
        names = [f'{key}:{uid}:{p}' for key in tidbits.THEIRS for uid in f.members for p in periods] + [f'{key}:club:{p}' for key in tidbits.CARD for p in periods]
        return [t for n in names if (t := tidbits.one(g, n, viewer))]


def test_nothing_to_say_is_nothing(c, clock):
    import tidbits
    from app import app, db, Group, User
    assert everything() == []                                                                                 # nobody's seen anything
    saw(c, 'Ana', 1, theatre='afi')
    assert everything() == [] == everything(c['Ana'])
    with app.test_request_context():
        g = Group(name='Just me', slug='just-me')
        db.session.add(g)
        db.session.commit()
        assert tidbits.of_club(g, JUNE) == [] == tidbits.card(g, JUNE)
        assert tidbits.of_person(db.session.get(Group, 1), db.session.get(User, c['Ana']), db.session.get(User, c['Ana'])) == []


def test_no_sentence_has_a_hole_in_it():
    """Over the data the site starts with: no zero, nothing missing, no guessed length."""
    from helpers import setup_db
    from app import app, User
    setup_db()
    with app.app_context():
        first = User.query.order_by(User.id).first().id
    for t in everything() + everything(first):
        for text in (t['text'], t['short']):
            assert not any(bad in text for bad in (' 0 ', 'None', '2h 00m', '  ')), t


def test_a_private_film_is_on_your_own_page_only(c, clock):
    """Not its title, nor its director, its genre or how old it is: others hear of it only once it's posted."""
    for i in range(12):
        logged(c, 'Bo', f'Private {i}', day=-2 - i, year=1931, place='theatre')
    out(c, 'Seen by all', 'Ana', 'Bo', 'Cy', genres='comedy', runtime_minutes=100)
    assert told(c, 'age', 'Bo', to='Bo') == 'Your films this year are 92 years old on average.' and told(c, 'weeks', 'Bo', to='Bo') is None
    assert everything(c['Ana']) == [] == everything()
    mine = client(c['Bo']).get(f"/api/users/{c['Bo']}/tidbits?group_id=1").json
    assert [t['share'] for t in mine] == [None] * len(mine) != []                                             # and there's nothing to share
    assert client(c['Ana']).get(f"/api/users/{c['Bo']}/tidbits?group_id=1").json == []


def test_a_plan_made_in_another_club_stays_there(c, clock):
    from app import app, db, Group, GroupMembership, RSVP
    sid = out(c, 'Elsewhere', 'Ana', runtime_minutes=200)
    with app.app_context():
        g = Group(name='Other', slug='other')
        db.session.add(g)
        db.session.flush()
        db.session.add_all([GroupMembership(user_id=c['Ana'], group_id=g.id, status='active', role='member'), RSVP(user_id=c['Ana'], showtime_id=sid, group_id=g.id, status='going')])
        db.session.commit()
    assert told(c, 'longest_sit', 'Ana') is None and told(c, 'longest') is None
    assert told(c, 'longest_sit', 'Ana', to='Ana') == 'Your longest sit this year: Elsewhere, 3h 20m.'


def test_someone_who_turned_it_off(c, clock):
    import tidbits
    out(c, 'Long', 'Ana', 'Bo', runtime_minutes=200)
    page = lambda viewer: client(c[viewer]).get(f"/api/users/{c['Ana']}/tidbits?group_id=1").json
    assert [t['text'] for t in page('Bo')] == ["Ana's longest sit this year: Long, 3h 20m."]
    r = client(c['Ana']).put('/api/auth/profile', json={'stats_shown': False})
    assert r.json['user']['stats_shown'] is False
    assert page('Bo') == [] and told(c, 'longest_sit', 'Ana', to='Bo') is None is told(c, 'longest_sit', 'Ana')
    assert [t['text'] for t in page('Ana')] == ['Your longest sit this year: Long, 3h 20m.'] and tidbits.YOURS == 3
    assert 'stats_shown' not in client(c['Bo']).get(f"/api/users/{c['Ana']}/profile").json


# ─── Which ones show ──────────────────────────────────────────────────────────

def busy(c):
    """Ana, with something to say of every kind."""
    for i in range(12):
        out(c, f'A{i}', 'Ana', day=-1 - 3 * i, hour=22, year='1961', label='35mm' if i < 5 else None, genres='horror', runtime_minutes=100 + 10 * i)
        out(c, f'B{i}', 'Bo', day=-1 - 3 * i, hour=19, genres='comedy')
    out(c, 'A3', 'Ana', day=-1, hour=22)


def test_the_best_few_no_two_of_a_kind(c, clock):
    import tidbits
    busy(c)
    everyone = client(c['Ana']).get(f"/api/users/{c['Ana']}/tidbits?group_id=1").json
    mine, theirs = ([t for t in client(c[who]).get(f"/api/users/{c['Ana']}/tidbits?group_id=1").json if not t.get('more')] for who in ('Ana', 'Bo'))
    kinds = [tidbits.METRICS[t['name'].split(':')[0]].family for t in mine]
    assert len(mine) == 3 == len(set(kinds)) and len(theirs) == 2
    assert all(t['text'].startswith(('You', 'The films you')) or 'your' in t['text'] for t in mine) and not any('You' in t['text'] for t in theirs)
    assert [t['share']['text'] for t in mine] == [told(c, t['name'].split(':')[0], 'Ana') for t in mine]       # what the club would be told
    assert everyone[:3] == mine and len({t['name'] for t in everyone}) == len(everyone) > 3                    # and the rest, once you ask
    assert everyone == client(c['Ana']).get(f"/api/users/{c['Ana']}/tidbits?group_id=1").json


def test_another_goes_first_each_week(c, clock):
    busy(c)
    first = lambda: client(c['Ana']).get(f"/api/users/{c['Ana']}/tidbits?group_id=1").json[0]['name']
    a = first()
    clock(day=2)
    assert first() == a
    seen = {a}
    for week in (1, 2, 3):
        clock(day=7 * week)
        seen.add(first())
    assert len(seen) > 1


def test_until_theres_something_this_year_its_last_years(c, clock):
    out(c, 'Long', 'Ana', runtime_minutes=200)
    clock(day=210)
    page = lambda: [t['text'] for t in client(c['Ana']).get(f"/api/users/{c['Ana']}/tidbits?group_id=1").json]
    assert page() == ['Your longest sit of 2031: Long, 3h 20m.']
    out(c, 'New', 'Ana', day=205, runtime_minutes=160)
    assert page() == ['Your longest sit this year: New, 2h 40m.']


def test_the_same_words_everywhere(c, clock):
    """The Club page, the card's data, and asking for one by its name."""
    member(c, 'Di'), out(c, 'Ran', 'Ana', 'Bo', 'Cy', 'Di', year='1985', runtime_minutes=162)
    month = client(c['Ana']).get('/api/groups/1/home').json['month']
    [t] = month['tidbits']
    assert t['text'] == told(c, t['name'].split(':')[0]) == t['share']['text'] and t['film']['title'] == 'Ran' and t['picture'].keys() == {'poster', 'icon'}
    assert (t['number'], t['unit']) == ('4', 'of you')
    assert month['lines'][-2:] == [['Oldest', 'Ran, 1985'], ['Longest', 'Ran, 2h 42m']]                       # a page's list is the same few every time
    assert [what for what, which in recap(c)['lines'] if 'Ran' in which] == [t['label'], 'Oldest', 'Longest']   # a card has the same, while there's room


def test_a_full_card_says_one_thing_about_a_film(c, clock):
    member(c, 'Di'), member(c, 'Ed')
    for i in range(4):
        out(c, f'Night {i}', 'Ana', 'Bo', day=-5 + i, genres='comedy', runtime_minutes=90 + i, **by('Same Hands'))
    out(c, 'Ran', 'Ana', 'Bo', 'Cy', 'Di', year='1951', runtime_minutes=170), out(c, 'Long', 'Ed', runtime_minutes=169)
    lines = recap(c)['lines']
    assert len([what for what, which in lines if 'Ran' in which]) == 1 and [what for what, _ in lines] == ['Most films', 'Keys taken', 'Kept seeing', 'Only one', 'In a row', 'Oldest']


def test_a_card_doesnt_say_what_the_last_one_did(c, clock):
    for m, day in ((-60, -60), (-30, -30), (0, -1)):
        out(c, 'Ran', 'Ana', day=day, year='1985', runtime_minutes=162)
    said = lambda period: [what for what, which in recap(c, period)['lines'] if 'Ran' in which]
    assert [len(said(p)) for p in ('2031-04', '2031-05', '2031-06')] == [2, 0, 2]
    assert said('2031-04') == said('2031-04')
    assert [what for what, _ in recap(c, '2031')['lines']][-2:] == ['Oldest', 'Longest']                       # the year's says what it did


def test_the_bot_names_nobody_who_said_never(c, clock):
    """Who saw a film goes on the channel's card only if they can be named, and the channel has heard they saw it."""
    import recaps
    from app import app, db, Group
    out(c, 'Rare', 'Ana', day=-3)
    for n in ('Bo', 'Cy', 'Vi'):
        out(c, f'{n} film', n, day=-4), [show(f'{n} film', day=-10 - i) for i in range(4)]

    def card(*may):
        with app.app_context():
            return dict(recaps.of(db.session.get(Group, 1), JUNE, [c[n] for n in may])['lines'])
    assert dict(recap(c)['lines'])['Only one'] == 'Ana, at Rare'                                          # the site's: members can see that
    assert 'Only one' not in card('Ana', 'Bo')                                                                 # only a check-in: the channel hasn't heard
    logged(c, 'Ana', 'Rare', day=-3, posted=True, year=2031)
    assert card('Ana', 'Bo')['Only one'] == 'Ana, at Rare' and 'Only one' not in card('Bo')


@pytest.mark.parametrize('name', ('weeks', 'weeks:club:2031', 'nights:1:2031', 'oldest:club:soon', 'nope:club:2031', 'weeks:999999:2031', ''))
def test_a_name_that_asks_for_nothing(c, clock, name):
    import tidbits
    from app import app, db, Group
    with app.test_request_context():
        assert tidbits.one(db.session.get(Group, 1), name) is None


def test_only_a_member_of_a_club_you_share(c, clock):
    from app import app, db, Group, User
    out(c, 'Long', 'Ana', runtime_minutes=200)
    with app.app_context():
        other = User(name='Out', email='out@news.test', is_active=True)
        g = Group(name='Other', slug='other')
        db.session.add_all([other, g])
        db.session.commit()
        uid, gid = other.id, g.id
    assert client(uid).get(f"/api/users/{c['Ana']}/tidbits?group_id=1").status_code == 403
    assert client(c['Bo']).get(f"/api/users/{c['Ana']}/tidbits?group_id={gid}").json == [] == client(c['Bo']).get(f"/api/users/{c['Ana']}/tidbits").json


def test_a_card_has_room_for_the_longest_names(c, clock):
    """Six lines, each as long as they come: two rows apiece, and every one is on the picture."""
    import map_pictures
    long = 'The Assassination of Jesse James by the Coward Robert Ford: The Complete Roadshow Version'
    for n in ('Maximiliana Featherstonehaugh', 'Ed'):
        member(c, n)
    out(c, long, 'Ana', 'Bo', 'Cy', 'Ed', year='1927', runtime_minutes=401), out(c, f'{long} II', 'Maximiliana Featherstonehaugh', runtime_minutes=90)
    for i in range(4):
        out(c, f'Night {i}', 'Ana', 'Bo', day=-6 + i, **by('Bartholomew Featherstonehaugh-Cholmondeley'))
    r = recap(c)
    assert len(r['lines']) == 6 and max(len(which) for _, which in r['lines']) > 90
    assert map_pictures.card(r).size == (1080, 1350)


@pytest.mark.parametrize('words', ('Ana, 10', 'The Man Who Came Back to the Village, 1924'))
def test_six_lines_leave_the_map_room(words, monkeypatch):
    """However many lines a card has, everywhere they went is on its map: not under the title, not cut off."""
    import map_pictures
    spots = [(995, 125, 92), (983, 947, 46), (1218, 524, 65), (151, 869, 59)]
    theatres = [{'slug': str(x), 'label': 'Suns', 'x': x, 'y': y, 'off': None, 'visits': 3, 'key': None, 'r': {'who': r}} for x, y, r in spots]
    placed = []
    monkeypatch.setattr(map_pictures, '_bubbles', lambda sheet, m, view, at, k, *_, **__: placed.extend((at(x, y), r * k) for x, y, r in spots))
    map_pictures.card({'title': 'November', 'club': 'Suns', 'films': 110, 'together': 23, 'since': None, 'lines': [['Oldest', words]] * 6,
                       'map': {'city': 'dc', 'size': [1760, 1428], 'people': {}, 'theatres': theatres}})
    long = 6 * len(map_pictures._wrap(map_pictures._Sheet(9, 9), words, 462, 30))
    foot = 1350 - max(6 * 15 + 36 * long, 260) - 100
    assert len(placed) == 4 and all(0 <= x - r and x + r <= 1080 and y - r >= 230 and y + r <= foot for (x, y), r in placed), (placed, foot)


def test_a_crowded_map_covers_no_name(monkeypatch):
    """Ten busy theatres, half of them in one corner: every name is on the map, over the bubbles, and none's on another."""
    import map_pictures
    import theatre_map
    spots = [('AFI Silver', 590, 90), ('Majestic', 660, 92), ('Avalon', 520, 160), ('Suns', 585, 225), ('Alamo DC', 662, 230), ('Gallery Place', 620, 290),
             ('Angelika Pop-Up', 700, 292), ('National Gallery', 660, 330), ('Air and Space IMAX', 610, 350), ('Alamo Crystal City', 575, 400), ('Angelika Mosaic', 260, 360)]
    at = [{'slug': n, 'label': n, 'x': x, 'y': y, 'off': None, 'visits': 40, 'key': None, 'r': {'who': 34}} for n, x, y in spots]
    left, sides = [], theatre_map.name_sides
    monkeypatch.setattr(theatre_map, 'name_sides', lambda *a, **k: left.append(sides(*a, **k)) or left[-1])
    drawn = []
    monkeypatch.setattr(map_pictures._Sheet, 'dot', lambda self, *a, **k: drawn.append('dot'))
    text = map_pictures._Sheet.text
    monkeypatch.setattr(map_pictures._Sheet, 'text', lambda self, x, y, said, *a, **k: drawn.append(said) or text(self, x, y, said, *a, **k))
    map_pictures.card({'club': 'Club', 'title': '2026', 'films': 874, 'together': 87, 'since': None, 'lines': [['Most films', 'Ana, 272']] * 4,
                       'map': {'city': 'dc', 'size': (1000, 760), 'people': {}, 'theatres': at}})
    assert left[0] > 0 == left[-1]                            # it had to make room, and did
    names = {n for n, *_ in spots}
    assert names <= set(drawn) and max(i for i, d in enumerate(drawn) if d == 'dot') < min(i for i, d in enumerate(drawn) if d in names)
