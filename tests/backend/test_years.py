"""A club's year (years.py): the lines only a year's card has, the line for everyone, and what neither gives away."""
import json
from datetime import datetime

import pytest

from helpers import H, all_linked_present, client
from news_club import c, clock, saw, says, shares, show  # noqa: F401 — fixtures
from test_club_news import due, up
from test_recaps import recap
from test_second_looks import rated
from test_tidbits import by, logged, member, out

YEAR = '2031'
OVER, NEW_YEAR = 200, 197                    # days from the tests' June 18 to the next January 4, and to January 1
JANUARY, DECEMBER = -160, 190                # …and to the 9th, and to December 25


def line(c, key, as_the_bot=False):
    """What one of the club's says on a card, or None."""
    import club_news
    import recaps
    import tidbits
    from app import app, db, Group
    with app.test_request_context():
        g = db.session.get(Group, 1)
        look = tidbits.Look(tidbits.facts(g), YEAR, **({'named': set(club_news.nameable(g)), 'heard': recaps.knows(g)} if as_the_bot else {}))
        f = tidbits.find(look, key)
        return f and tidbits.METRICS[key].say(look, f)


def everyone(c, as_the_bot=False, year=YEAR):
    """{name: their line}"""
    import club_news
    import recaps
    from app import app, db, Group
    with app.test_request_context():
        g = db.session.get(Group, 1)
        return {r['user']['name']: r['line'] for r in recaps.everyone(g, year, club_news.nameable(g) if as_the_bot else None)}


def told_all(c, *names):
    """The channel has heard about everywhere these people went: they shared they were going."""
    from app import app, db, Attendance, DiscordPost, SharedRsvp, Showtime
    with app.app_context():
        for n in names:
            for (sid,) in db.session.query(Attendance.showtime_id).filter_by(user_id=c[n]).all():
                at = db.session.get(Showtime, sid).start_time
                db.session.add(DiscordPost(group_id=1, kind='rsvp', user_id=c[n], status='posted', post_at=at, rsvps=[SharedRsvp(user_id=c[n], showtime_id=sid)]))
        db.session.commit()


def quiet(c, *names):
    from app import app, db, User
    with app.app_context():
        for n in names:
            db.session.get(User, c[n]).stats_shown = False
        db.session.commit()


# ─── The club's lines: just under what each takes, on it, and level ───────────

def test_the_biggest_month_leads_by_three_of_six(c, clock):
    clock(day=OVER)
    for month in range(5):                                             # June to October: one film each…
        saw(c, 'Ana', day=30 * month)
    saw(c, 'Ana', 3, day=31)                                           # …and July, four
    assert line(c, 'big_month') is None                                # five months
    saw(c, 'Bo', day=150)
    assert line(c, 'big_month').text == 'July was the big one: 4 films.' and line(c, 'big_month').short == 'July, 4 films'
    saw(c, 'Bo', day=61)
    assert line(c, 'big_month') is None                                # ahead by two
    clock()
    assert line(c, 'big_month') is None


def test_the_biggest_month_so_far(c, clock):
    for month in range(6):
        saw(c, 'Ana', 5 if month == 2 else 1, day=-30 * month - 1)
    assert line(c, 'big_month').text == 'April is the big one so far: 5 films.'


def test_what_the_year_opened_and_closed_with(c, clock):
    clock(day=OVER)
    out(c, 'Stalker', 'Ana', day=JANUARY), out(c, 'Wonderful', 'Bo', day=DECEMBER)
    for i in range(7):
        out(c, f'f{i}', 'Ana', day=i)
    assert line(c, 'bookends') is None                                 # nine films
    out(c, 'f7', 'Ana', day=20)
    assert line(c, 'bookends')[:3] == ('2031 opened with Stalker and closed with Wonderful.', 'First and last', 'Stalker, then Wonderful')
    out(c, 'Heat', 'Cy', day=JANUARY, hour=14)
    assert line(c, 'bookends').short == 'Heat, then Wonderful'         # the same day, and earlier
    logged(c, 'Cy', 'Ran', day=DECEMBER, posted=True)
    assert line(c, 'bookends').short == 'Heat, then Ran and Wonderful'  # nobody can say which was last
    logged(c, 'Cy', 'Ikiru', day=DECEMBER, posted=True)
    assert line(c, 'bookends') is None                                 # …of three


def test_a_year_that_isnt_over_has_only_opened(c, clock):
    out(c, 'Stalker', 'Ana', day=JANUARY), saw(c, 'Ana', 9, theatre='afi')
    assert line(c, 'bookends')[:3] == ('The year opened with Stalker.', 'Opened with', 'Stalker')


def test_a_club_that_began_in_november_opened_nothing_and_has_no_biggest_month(c, clock):
    clock(day=OVER)
    for d in range(140, 192):
        out(c, f'f{d}', *(['Ana', 'Bo', 'Cy'] if d < 165 else ['Ana'] if d % 7 == 0 else []), day=d, year='1931')
    r = recap(c, YEAR)
    said = dict(r['lines'])
    assert r['since'] == 'November' and not said.keys() & {'First and last', 'Opened with', 'Big month'} and len(r['lines']) <= 8
    assert all('since' not in x and 'the year' not in x for x in everyone(c).values()) and len(everyone(c)) == 3


def test_a_plan_nobody_took_back_didnt_open_the_year(c, clock):
    clock(day=OVER)
    says(c, 'Ana', show('Planned', day=JANUARY - 2)), out(c, 'Heat', 'Ana', day=JANUARY), out(c, 'Ran', 'Ana', day=DECEMBER)
    saw(c, 'Ana', 9, theatre='afi')
    assert line(c, 'bookends').short == 'Heat, then Ran'


def test_the_pair_of_the_year(c, clock):
    for n in ('Di', 'Ed'):
        member(c, n)
    for i in range(6):
        out(c, f'all{i}', 'Ana', 'Bo', 'Cy', 'Di', 'Ed', day=-10 - i)
    out(c, 'Heat', 'Ana', 'Cy', day=-2)
    assert line(c, 'pair') is None                                     # seven
    out(c, 'Ran', 'Ana', 'Cy', day=-3)
    assert line(c, 'pair')[:3] == ('Ana and Cy have seen 8 films together this year.', 'Pair of the year', 'Ana and Cy, 8 films together')
    out(c, 'Ikiru', 'Bo', 'Di', day=-4), out(c, 'Rope', 'Bo', 'Di', day=-5)
    assert line(c, 'pair') is None                                     # level
    out(c, 'Bend', 'Bo', 'Di', 'Ed', day=-6)
    assert line(c, 'pair').short == 'Bo and Di, 9 films together'      # three of them is still a small night
    quiet(c, 'Di')
    assert line(c, 'pair') is None                                     # and nobody's put in their place


def test_a_crowd_makes_no_pair(c, clock):
    member(c, 'Di')
    for i in range(12):
        out(c, f'all{i}', 'Ana', 'Bo', 'Cy', 'Di', day=-10 - i)
    out(c, 'Heat', 'Ana', 'Bo', day=-2)
    assert line(c, 'pair') is None                                     # once by themselves
    out(c, 'Ran', 'Ana', 'Bo', day=-3)
    assert line(c, 'pair').short == 'Ana and Bo, 14 films together'


def test_a_pair_in_the_channel_is_only_what_it_has_heard(c, clock):
    for i in range(9):
        out(c, f'f{i}', 'Ana', 'Bo', day=-10 - i)
    assert line(c, 'pair').short == 'Ana and Bo, 9 films together' and line(c, 'pair', as_the_bot=True) is None      # they checked in, and never said
    told_all(c, 'Ana')
    assert line(c, 'pair', as_the_bot=True) is None                    # only about one of them
    told_all(c, 'Bo')
    out(c, 'unsaid', 'Ana', 'Bo', day=-1)
    assert line(c, 'pair', as_the_bot=True).short == 'Ana and Bo, 9 films together'
    shares(c, 'Bo', 'milestones', 'never')
    assert line(c, 'pair', as_the_bot=True) is None


def test_the_pair_of_the_year_is_by_films(c, clock):
    """The same one twice is one film, and a plan nobody took back isn't having been there."""
    for i in range(8):
        out(c, f'f{i}', 'Ana', 'Cy', day=-3 - i)
    out(c, 'f0', 'Ana', 'Cy', day=-2)
    sid = show('Planned', day=-20)
    says(c, 'Ana', sid), says(c, 'Cy', sid)
    assert line(c, 'pair').short == 'Ana and Cy, 8 films together'


def test_hours_in_the_dark(c, clock):
    for i in range(33):
        out(c, f'f{i}', 'Ana', day=-1 - i, runtime_minutes=180)
    assert line(c, 'hours') is None                                    # 99
    out(c, 'last', 'Bo', day=-40, runtime_minutes=65)
    assert line(c, 'hours')[:3] == ('About 100 hours in the dark between you this year.', 'In the dark', 'About 100 hours between you')
    saw(c, 'Bo', 40)                                                   # at home doesn't count, one way or the other
    assert line(c, 'hours')
    for i in range(3):
        out(c, f'some{i}', 'Cy', day=-1 - i, runtime_minutes=None)
    assert line(c, 'hours').short == 'At least 100 hours between you'  # some of them, nobody knows the length of
    for i in range(9):
        out(c, f'unknown{i}', 'Cy', day=-1 - i, runtime_minutes=None)
    assert line(c, 'hours') is None                                    # too many nobody knows the length of


def test_every_decade(c, clock):
    for y in range(1960, 2030, 10):
        logged(c, 'Ana', f'f{y}', posted=True, year=y + 3)
    assert line(c, 'decades') is None                                  # seven
    logged(c, 'Bo', 'private', year=1955)
    assert line(c, 'decades') is None
    logged(c, 'Bo', 'f1941', posted=True, year=1941)
    assert line(c, 'decades').short == 'Every one from the 1940s to the 2020s, except the 1950s'
    logged(c, 'Bo', 'f1955', posted=True, year=1955)
    assert line(c, 'decades').text == 'A film from every decade from the 1940s to the 2020s.'
    logged(c, 'Bo', 'f1911', posted=True, year=1911)
    assert line(c, 'decades') is None                                  # two are missing


# ─── The card ─────────────────────────────────────────────────────────────────

def a_full_year(c):
    """A bit of everything, for four people who share it all."""
    member(c, 'Di', discord_user_id='74')
    all_linked_present()
    out(c, 'Stalker', 'Ana', day=JANUARY, year='1979'), out(c, 'Wonderful', 'Bo', day=DECEMBER, year='1946')
    for m in range(6):
        for i in range(5 if m == 3 else 2):
            out(c, f'm{m} {i}', 'Ana', 'Bo', *(['Cy', 'Di'] if i else []), day=30 * m + i, year=str(1921 + 10 * m + i), runtime_minutes=200 + m, **by(f'd{i}', 'James Stewart' if i == 1 else f'a{m}{i}'))
    rated(c, 'Cy', 'Heat', JANUARY + 9, 2), rated(c, 'Cy', 'Heat', 60, 5)
    told_all(c, 'Ana', 'Bo', 'Cy', 'Di')


def chosen(c):
    """Which of the club's stats are on the year's card, besides the pair."""
    import tidbits
    import years
    from app import app, db, Group
    with app.test_request_context():
        look = years._Card(tidbits.facts(db.session.get(Group, 1)), YEAR)
        return [key for key, _ in tidbits.pick(look, years.CLUBS, 5)]


def test_eight_lines_and_the_first_three_always(c, clock):
    import map_pictures
    import tidbits
    import years
    a_full_year(c), clock(day=OVER)
    r = recap(c, YEAR)
    said = [what for what, _ in r['lines']]
    assert len(said) == 8 == len(set(said)) and said[:3] == ['Most films', 'Most keys', 'Pair of the year']
    kinds = [m.family for m in tidbits.METRICS.values() if m.key in years.CLUBS and any(m.key == k for k in chosen(c))]
    assert len(kinds) == 5 == len(set(kinds)) and recap(c, YEAR)['lines'] == r['lines']      # one of a kind, and the same every time
    assert map_pictures.card(r).size == (1080, 1350)


@pytest.mark.parametrize('words', ('Ana, 10', 'The Man Who Came Back to the Village, then The Shop Around the Corner'))
def test_eight_lines_leave_the_map_room(words, monkeypatch):
    """However long they are, everywhere they went is on its map: not under the title, not cut off."""
    import map_pictures
    spots = [(995, 125, 92), (983, 947, 46), (1218, 524, 65), (151, 869, 59)]
    theatres = [{'slug': str(x), 'label': 'Suns', 'x': x, 'y': y, 'off': None, 'visits': 3, 'key': None, 'r': {'who': r}} for x, y, r in spots]
    placed, feet = [], []
    monkeypatch.setattr(map_pictures, '_bubbles', lambda sheet, m, view, at, k, *_, bottom, **__: (feet.append(bottom), placed.extend((at(x, y), r * k) for x, y, r in spots)))
    map_pictures.card({'title': YEAR, 'club': 'Suns', 'films': 1240, 'together': 230, 'since': 'September', 'lines': [['Pair of the year', words]] * 8,
                       'map': {'city': 'dc', 'size': [1760, 1428], 'people': {}, 'theatres': theatres}})
    assert len(placed) == 4 and all(0 <= x - r and x + r <= 1080 and y - r >= 230 and y + r <= feet[0] for (x, y), r in placed), (placed, feet)


def test_two_actors_who_come_as_a_pair_are_said_in_one_order(c, clock):
    import tidbits
    import years
    from app import app, db, Group
    for i, cast in enumerate((('Ginger Rogers', 'Fred Astaire'), ('Fred Astaire', 'Ginger Rogers'), ('Ginger Rogers', 'Fred Astaire'))):
        out(c, f'f{i}', 'Ana', day=-1 - i, **by(f'd{i}', *cast))
    with app.test_request_context():
        f = tidbits.find(tidbits.Look(tidbits.facts(db.session.get(Group, 1)), YEAR, c['Ana']), 'actor')
        assert years.LINES['actor'](f) == 'three films with Fred Astaire and Ginger Rogers'


def test_what_happens_next_year_changes_nothing(c, clock):
    """The card on the site in March is the one that went up on New Year's Day, and so is everybody's line."""
    a_full_year(c)
    for n in ('Ana', 'Bo', 'Cy', 'Di'):
        out(c, f'only {n}', n, day=100, year='2031')
    clock(day=NEW_YEAR)
    lines, each = recap(c, YEAR)['lines'], everyone(c)
    assert 'Only one' in dict(lines) or any('only one who' in x for x in each.values())
    clock(day=NEW_YEAR + 80)
    for n in ('Ana', 'Bo', 'Cy', 'Di'):
        show(f'only {n}', day=NEW_YEAR + 60), show(f'only {n}', day=NEW_YEAR + 90)      # it's shown again
        saw(c, n, 3, theatre='afi', day=NEW_YEAR + 50)
    assert recap(c, YEAR)['lines'] == lines and everyone(c) == each


def test_an_empty_year_and_one_person(c, clock):
    r = recap(c, YEAR)
    assert r['lines'] == [] == r['everyone'] and everyone(c, as_the_bot=True) == {}
    for i in range(4):
        saw(c, 'Ana', theatre='afi', day=-1 - i)
    assert recap(c, YEAR)['everyone'] == []                            # four: only how many, and the card says that
    saw(c, 'Ana', theatre='afi', day=-5)
    assert everyone(c) == {'Ana': 'Five trips to AFI Silver, more than anyone'}
    assert dict(recap(c, YEAR)['lines'])['Most films'] == 'Ana, 5'


# ─── A line for everyone ──────────────────────────────────────────────────────

def test_five_viewings_make_a_line(c, clock):
    for i in range(5):
        out(c, f'a{i}', 'Ana', day=-1 - 7 * i, theatre='afi')
    for i in range(4):
        out(c, f'b{i}', 'Bo', day=-1 - 8 * i, theatre='suns')
    logged(c, 'Cy', 'One', day=-3, posted=True)
    assert everyone(c) == {'Ana': 'Five trips to AFI Silver, more than anyone', 'Bo': 'Four films', 'Cy': 'One film'}                 # by name; Vi saw nothing, and isn't on it
    logged(c, 'Bo', 'private', day=-1)
    assert everyone(c)['Bo'] == 'Four trips to Suns, more than anyone'  # the fifth counts, and that's all that's said of it


def test_whoever_is_ahead_has_it_and_the_other_their_next(c, clock):
    """Ana and Bo are both best at weeks in a row. Ana has nine."""
    for i in range(9):
        out(c, f'a{i}', 'Ana', day=-1 - 7 * i, hour=22 if i < 3 else 19)
    for i in range(7):
        out(c, f'b{i}', 'Bo', day=-1 - 7 * i, theatre='suns')
    assert everyone(c) == {'Ana': 'At the movies nine weeks in a row', 'Bo': 'Seven trips to Suns, more than anyone'}


def test_giving_them_out():
    """Everybody's best, by who's ahead; whoever loses it has their next; and with nothing left, the same kind of thing about something else."""
    import years
    from tidbits import Found
    f = lambda value, subject=None: Found(value, None, subject=subject or 'x')
    give = lambda theirs: {uid: key for uid, (key, _) in years._give_out(theirs).items()}
    assert give({}) == {} and give({1: []}) == {}
    assert give({1: [('weeks', f(9)), ('late', f(3))], 2: [('weeks', f(5)), ('late', f(8))]}) == {1: 'weeks', 2: 'late'}
    assert give({1: [('weeks', f(5)), ('late', f(9))], 2: [('weeks', f(9))], 3: [('late', f(4)), ('age', f(30))]}) == {1: 'late', 2: 'weeks', 3: 'age'}      # …and on down
    assert give({1: [('weeks', f(5)), ('late', f(3))], 2: [('weeks', f(5))]}) == {1: 'late', 2: 'weeks'}               # level: whoever has nothing else
    assert give({1: [('weeks', f(5))], 2: [('weeks', f(9))]}) == {1: 'weeks', 2: 'weeks'}                            # it can't be helped
    two = {1: [('genre', f(2.5, 'war')), ('genre', f(2, 'music'))][:1], 2: [('genre', f(2, 'war'))], 3: [('genre', f(2, 'horror'))]}
    assert give(two) == {1: 'genre', 2: 'genre', 3: 'genre'}
    many = {uid: [(key, f(uid % 7 + i)) for i, key in enumerate('abcdefghijklmnopqrst')] for uid in range(20)}
    assert len(set(give(many).values())) == 20 and give(many) == give(dict(reversed(many.items())))                  # and never by the order they come in


def at_tmdb(c, n):
    """Ten films audiences give eight of ten, and Ana has given `n` of them three stars."""
    from app import app, db, FilmFacts
    with app.app_context():
        db.session.add_all([FilmFacts(tmdb_id=i, audience=8, votes=900, asked_at=datetime(2031, 6, 1)) for i in range(1, 11)])
        db.session.commit()
    for i in range(1, n + 1):
        rated(c, 'Ana', f'f{i}', -2 - i, 3, tmdb=i)


EACH = [                                                               # (key, one short of it, what makes it, the line)
    ('late', lambda c: [out(c, f'l{i}', 'Ana', day=-1 - i, hour=22) for i in range(2)], lambda c: out(c, 'l3', 'Ana', day=-9, hour=22), 'more late shows than anyone, three'),
    ('late', lambda c: [out(c, f'l{i}', 'Ana', 'Bo', day=-1 - i, hour=22) for i in range(5)], lambda c: out(c, 'l6', 'Ana', day=-9, hour=22), 'more late shows than anyone, six'),          # level, till then
    ('theatres', lambda c: [saw(c, 'Ana', theatre=t) for t in ('afi', 'suns', 'avalon')], lambda c: saw(c, 'Ana', theatre='nga'), 'four theatres, more than anyone'),
    ('regular', lambda c: saw(c, 'Ana', 3, theatre='suns'), lambda c: saw(c, 'Ana', theatre='suns', day=-5), 'four trips to Suns, more than anyone'),
    ('regular', lambda c: [saw(c, n, 5, theatre='suns') for n in ('Ana', 'Bo')], lambda c: saw(c, 'Ana', theatre='suns', day=-5), 'six trips to Suns, more than anyone'),
    ('double', lambda c: (out(c, 'A', 'Ana', hour=14), out(c, 'A', 'Ana', hour=18), logged(c, 'Ana', 'Home')), lambda c: out(c, 'B', 'Ana', hour=20), 'two in one day: A and B'),
    ('double', lambda c: out(c, 'A', 'Ana', hour=14), lambda c: [out(c, t, 'Ana', day=d, hour=h) for t, d, h in (('B', -1, 19), ('C', 0, 0))], 'three films in one day'),        # midnight is still that night
    ('director', lambda c: [out(c, t, 'Ana', day=-i, **by('Kurosawa')) for i, t in enumerate(('Ran', 'Ikiru', 'Ran'), 1)], lambda c: out(c, 'Dreams', 'Ana', day=-9, **by('Kurosawa')), 'three Kurosawa films'),
    ('actor', lambda c: [out(c, t, 'Ana', day=-i, **by(t, 'James Stewart')) for i, t in enumerate(('Rope', 'Harvey'), 1)], lambda c: out(c, 'Bend', 'Ana', day=-9, **by('Mann', 'James Stewart')),
     'three films with James Stewart'),
    ('month', lambda c: [saw(c, 'Ana', 3, theatre='afi', day=-1), saw(c, 'Ana', 3, theatre='afi', day=-31)], lambda c: saw(c, 'Ana', theatre='suns', day=-40), 'four films in May alone'),
    ('decade', lambda c: [out(c, f's{i}', 'Ana', day=-1 - i, year='1975') for i in range(3)] + [out(c, f'n{i}', 'Ana', day=-1 - i, year='2031') for i in range(3)],
     lambda c: out(c, 's4', 'Ana', day=-9, year='1971'), 'four films from the 1970s'),
    ('age', lambda c: [out(c, f'o{i}', 'Ana', day=-1 - i, year='1981') for i in range(9)], lambda c: out(c, 'o9', 'Ana', day=-20, year='1981'), 'films 50 years old on average'),
    ('longest_sit', lambda c: out(c, 'Short', 'Ana', runtime_minutes=149), lambda c: out(c, 'Heat', 'Ana', runtime_minutes=170), '2h 50m of Heat in one sitting'),
    ('again', lambda c: out(c, 'Heat', 'Ana', day=-5), lambda c: out(c, 'Heat', 'Ana', day=-2), 'went back to see Heat again'),
    ('again', lambda c: out(c, 'Heat', 'Ana', day=-5), lambda c: [out(c, 'Heat', 'Ana', day=d) for d in (-2, -9)], 'kept going back to Heat, three times in all'),
    ('on_film', lambda c: [out(c, f'p{i}', 'Ana', 'Bo', day=-1 - i, label='35mm') for i in range(2)], lambda c: out(c, 'p3', 'Ana', 'Bo', day=-9, label='70mm'), 'three films on 35mm or 70mm'),
    ('on_film', lambda c: [out(c, f'p{i}', 'Ana', 'Bo', day=-1 - i, label='35mm') for i in range(2)], lambda c: out(c, 'p3', 'Ana', day=-9, label='35mm'), 'three films on 35mm, the most of anyone'),
    ('changed', lambda c: rated(c, 'Ana', 'Heat', -40, .5), lambda c: rated(c, 'Ana', 'Heat', -2, 4.5), 'took Heat from half a star to four and a half'),
    ('holds_up', lambda c: [rated(c, 'Ana', 'Heat', d, 5) for d in (-40, -20)], lambda c: rated(c, 'Ana', 'Heat', -2, 5), 'five stars for Heat, all three times'),
    ('second_time', lambda c: [rated(c, 'Ana', t, d, s) for t in ('A', 'B') for d, s in ((-40, 3), (-2, 4))], lambda c: [rated(c, 'Ana', 'C', d, s) for d, s in ((-40, 3), (-2, 4))],
     'likes a film more on a rewatch, by a star on average'),
    ('next_to_club', lambda c: [rated(c, n, f'f{i}', -2 - i, s) for i in range(4) for n, s in (('Ana', 5), ('Bo', 3), ('Cy', 4))],
     lambda c: [rated(c, n, 'f9', -20, s) for n, s in (('Ana', 5), ('Bo', 3), ('Cy', 4))], 'rates films higher than the rest of the club, by a star and a half on average'),
    ('next_to_all', lambda c: at_tmdb(c, 9), lambda c: rated(c, 'Ana', 'Last', -30, 3, tmdb=10), 'rates films lower than audiences, by a star on average'),
    ('apart', lambda c: [rated(c, n, 'Heat', -5, s) for n, s in (('Ana', 1), ('Bo', 4))], lambda c: rated(c, 'Cy', 'Heat', -5, 4.5), 'gave Heat one star, and the rest of the club 4.2'),
    ('time_of_day', lambda c: [out(c, f't{i}', 'Ana', day=-1 - i, hour=13) for i in range(7)], lambda c: out(c, 't8', 'Ana', day=-9, hour=19), 'seven of eight screenings before 5 PM'),
    ('weeks', lambda c: [saw(c, 'Ana', theatre='afi', day=-1 - 7 * i) for i in range(3)], lambda c: saw(c, 'Ana', theatre='afi', day=-22), 'at the movies four weeks in a row'),
    ('genre', lambda c: [out(c, f'{n}{i}', n, day=-1 - i, genres='western' if n == 'Ana' and i < 7 else 'comedy') for n in ('Ana', 'Bo') for i in range(8 if n == 'Bo' else 7)],
     lambda c: out(c, 'w8', 'Ana', day=-9, genres='western'), 'more westerns than anyone, eight of eight'),
]


@pytest.mark.parametrize('key, short, makes, said', EACH, ids=[f'{k}-{i}' for i, (k, *_) in enumerate(EACH)])
def test_each_line_of_somebodys(c, clock, key, short, makes, said):
    """Just under what it takes there's nothing to say; on it, there is."""
    import tidbits
    import years
    from app import app, db, Group

    def says_():
        with app.test_request_context():
            f = tidbits.find(tidbits.Look(tidbits.facts(db.session.get(Group, 1)), YEAR, c['Ana']), key)
            return f and years.LINES[key](f)
    short(c)
    assert says_() is None
    makes(c)
    assert says_() == said


def test_every_kind_has_its_words():
    import tidbits
    import years
    assert set(tidbits.THEIRS) <= set(years.LINES) and set(years.CLUBS) | set(years.LINES) <= set(tidbits.METRICS)
    assert {key for key, *_ in EACH} == set(years.LINES) - {'caught'}   # (test_the_only_one_who_caught_it)


def test_the_only_one_who_caught_it(c, clock):
    member(c, 'Di')
    for n in ('Bo', 'Cy', 'Di'):
        out(c, f'{n} film', n, day=-4), [show(f'{n} film', day=-10 - i) for i in range(4)]
    out(c, 'Untamable', 'Ana', day=-3), saw(c, 'Ana', 4), saw(c, 'Cy', 5, theatre='suns'), told_all(c, 'Cy')
    assert everyone(c)['Ana'] == 'The only one who caught Untamable'
    assert everyone(c, as_the_bot=True)['Ana'] == 'Five films'         # she checked in, and the channel never heard
    told_all(c, 'Ana')
    assert everyone(c, as_the_bot=True)['Ana'] == 'The only one who caught Untamable'
    logged(c, 'Bo', 'Untamable', day=-60, year=2031)
    assert everyone(c)['Ana'] == 'Five films'                          # somebody has, and it isn't said who


# ─── What it never says ───────────────────────────────────────────────────────

def test_a_private_film_is_only_ever_counted(c, clock):
    """Not its title, its director or how old it is, in a line of theirs or of the club's, on the site or in the channel."""
    for i in range(12):
        logged(c, 'Ana', f'Private {i}', day=-2 - 7 * i, year=1931, place='theatre')
        rated(c, 'Ana', 'Private twice', -60 + i * 4, 1 + i % 5, year=1931, posted=False)
    out(c, 'Heat', 'Ana', 'Bo', day=-2, runtime_minutes=170, year='2031'), saw(c, 'Bo', 4, theatre='afi')
    told_all(c, 'Ana', 'Bo')
    n = recap(c, YEAR)['people'][0]['films']
    for bot in (False, True):
        said = everyone(c, as_the_bot=bot)
        assert said['Ana'] == '2h 50m of Heat in one sitting' and 'Private' not in str(said)
    assert n > 20 and 'Private' not in json.dumps(recap(c, YEAR)) and '1931' not in json.dumps(recap(c, YEAR)['lines'])


def test_who_is_on_it(c, clock):
    """Milestones, stats and the month's card off: not at all, here or there. Stats off: only how many. Not in the server: only on the site."""
    for n in ('Ana', 'Bo', 'Cy', 'Vi'):
        for i in range(5):
            out(c, f'{n}{i}', n, day=-1 - 7 * i)
    told_all(c, 'Ana', 'Bo', 'Cy', 'Vi')
    assert set(everyone(c)) == {'Ana', 'Bo', 'Cy', 'Vi'} and set(everyone(c, as_the_bot=True)) == {'Ana', 'Bo', 'Cy'}
    shares(c, 'Bo', 'milestones', 'never'), quiet(c, 'Cy')
    assert set(everyone(c)) == {'Ana', 'Cy', 'Vi'} and everyone(c)['Cy'] == 'Five films' != everyone(c)['Ana']
    assert set(everyone(c, as_the_bot=True)) == {'Ana', 'Cy'} and everyone(c, as_the_bot=True)['Cy'] == 'Five films'
    assert client(c['Bo']).get('/api/groups/1/recap?period=2031').json['everyone'] == client(c['Ana']).get('/api/groups/1/recap?period=2031').json['everyone']


def test_everybody_hidden(c, clock):
    for n in ('Ana', 'Bo', 'Cy'):
        saw(c, n, 6, theatre='afi')
        shares(c, n, 'milestones', 'never')
    assert everyone(c, as_the_bot=True) == {} == everyone(c)
    for n in ('Ana', 'Bo', 'Cy'):
        shares(c, n, 'milestones', 'always')
    quiet(c, 'Ana', 'Bo', 'Cy')
    assert everyone(c) == {}                                           # only counts: there's nothing to put up
    clock(day=NEW_YEAR), saw(c, 'Ana', 3, day=DECEMBER)
    [post] = due('recap')
    assert [x['title'] for x in post['cards']] == ['December', YEAR] and 'everyone' not in post


# ─── Its picture, and the post ────────────────────────────────────────────────

def test_twenty_people_go_on_two_pictures(c, monkeypatch):
    import map_pictures as m
    import poll_sheets
    from PIL import Image
    monkeypatch.setattr(poll_sheets, '_fetch', lambda url: Image.new('RGB', poll_sheets.CELL, 'red'))
    assert [[len(p) for p in m.pages([{}] * n)] for n in (0, 1, 10, 11, 20, 21)] == [[], [1], [10], [6, 5], [10, 10], [7, 7, 7]]
    title = 'The Assassination of Jesse James by the Coward Robert Ford: The Complete Roadshow Version'
    row = lambda name, line, poster=None: {'user': {'name': name, 'avatar_color': None}, 'line': line, 'film': {'id': None, 'title': 'x', 'poster': poster} if poster else None}
    tall = lambda rows: m.everyone(m.one_page('Club', YEAR, rows)).size
    wide, high = tall([row('Maximiliana Featherstonehaugh-Cholmondeley the Third 🎬', f'Kept going back to {title}, ten times in all', 'https://x/1')] * 10)
    assert wide == 1080 and high < 2300 and tall([row('Bo', 'Two films')])[1] < 500
    texts, text = [], m._Sheet.text
    monkeypatch.setattr(m._Sheet, 'text', lambda self, x, y, said, *a, **k: texts.append((x, y, said)) or text(self, x, y, said, *a, **k))
    tall([row('Bo', f'Took {title} from three stars to four and a half', 'https://x/1')])
    assert texts[-1][2].endswith('four and a half')                    # three rows of it if need be: the end is what it's about


def test_twenty_members(c, clock):
    """Everybody has theirs, by name, and there are two pictures of them."""
    names = ['Ana', 'Bo', 'Cy'] + [f'M{i:02}' for i in range(17)]
    for i, n in enumerate(names[3:]):
        member(c, n, discord_user_id=str(900 + i))
    all_linked_present()
    for i, n in enumerate(names):
        for k in range(5 + i % 3):
            out(c, f'{n} {k}' if i % 4 else f'both {k}', n, day=-1 - k * (7 if i % 2 else 1), hour=22 if i % 5 == 0 else 19, runtime_minutes=150 + i, year=str(1950 + 4 * i))
    told_all(c, *names)
    said = everyone(c, as_the_bot=True)
    assert list(said) == names and not any(x.endswith(' films') for x in said.values()) and len(set(said.values())) > 16, said
    ask = lambda page: client().get('/api/internal/pictures/everyone', query_string={'public': 1, 'group_id': 1, 'period': YEAR, 'page': page}, headers=H).status_code
    assert [ask(p) for p in (1, 2, 3)] == [200, 200, 404]


def test_a_poster_that_wont_load_is_tried_again(c, monkeypatch):
    import map_pictures as m
    import poll_sheets
    from app import app
    from PIL import Image
    page = m.one_page('Club', YEAR, [{'user': {'name': 'Bo'}, 'line': 'Went back to see Heat again', 'film': {'poster': 'https://x/1'}}])
    asked, loads = [], [None]
    monkeypatch.setattr(poll_sheets, '_fetch', lambda url: asked.append(url) or loads[0])
    with app.app_context():
        half = m.kept(m.everyone, page)
        assert half.endswith('.part') and m.kept(m.everyone, page) == half and len(asked) == 1
        loads[0] = Image.new('RGB', poll_sheets.CELL, 'red')
        monkeypatch.setattr(poll_sheets, 'RETRY_AFTER', -1)
        whole = m.kept(m.everyone, page)
        assert whole.endswith('.png') and m.kept(m.everyone, page) == whole and len(asked) == 2


def test_its_picture_is_the_bots_only_and_a_years(c, clock):
    saw(c, 'Bo', 6, theatre='afi'), told_all(c, 'Bo')
    ask = lambda headers=H, **q: client().get('/api/internal/pictures/everyone', query_string={'public': 1, 'group_id': 1, **q}, headers=headers).status_code
    assert ask(period=YEAR) == ask(period=YEAR, page=1) == 200
    assert ask(headers={}, period=YEAR) in (401, 403)
    assert ask(period=YEAR, page=2) == ask(period=YEAR, page=0) == ask(period='2030') == ask(period='2031-06') == ask(period='soon') == ask(period='0000') == ask(period='9999') == ask() == 404


def test_the_post_says_it_too_and_once(c, clock):
    """What the bot's handed in January: the two cards, and everybody's line, by page."""
    for n in ('Ana', 'Bo'):
        for i in range(5):
            saw(c, n, theatre='afi' if n == 'Ana' else 'suns', day=DECEMBER - 2 * i)
    told_all(c, 'Ana', 'Bo'), clock(day=NEW_YEAR)
    [post] = due('recap')
    assert [x['title'] for x in post['cards']] == ['December', YEAR]
    assert post['everyone'] == {'title': YEAR, 'period': YEAR, 'pages': [[['Ana', 'Five films in December alone'], ['Bo', 'Five trips to Suns, more than anyone']]]}
    up(post)
    assert due('recap') == []


def test_the_cards_go_up_when_everybodys_line_cant_be_worked_out(c, clock, monkeypatch):
    import years
    saw(c, 'Ana', 6, theatre='afi', day=DECEMBER), clock(day=NEW_YEAR)
    monkeypatch.setattr(years, 'everyone', lambda *a, **k: 1 / 0)
    [post] = due('recap')
    assert [x['title'] for x in post['cards']] == ['December', YEAR] and 'everyone' not in post


def test_other_months_have_no_list(c, clock):
    saw(c, 'Bo', 6, theatre='afi'), clock(day=13)
    [post] = due('recap')
    assert 'everyone' not in post and 'everyone' not in recap(c)



def test_a_year_that_cant_be_worked_out_doesnt_take_december_with_it(c, clock, monkeypatch):
    """Without its best lines it has the few that every page has. Without anything, December's goes up by itself."""
    import recaps
    import years
    saw(c, 'Ana', 6, theatre='afi', day=DECEMBER), clock(day=NEW_YEAR)
    real = recaps.of
    monkeypatch.setattr(years, 'lines', lambda *a, **k: 1 / 0)
    [post] = due('recap')
    assert [x['title'] for x in post['cards']] == ['December', YEAR] and ['Most films', 'Ana, 6'] in post['cards'][1]['lines']
    monkeypatch.setattr(recaps, 'of', lambda group, period, *a, **k: 1 / 0 if len(period) == 4 else real(group, period, *a, **k))
    [post] = due('recap')
    assert [x['title'] for x in post['cards']] == ['December']
