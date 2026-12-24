"""How what someone thinks of a film changes when they see it again (second_looks.py; its lines are in tidbits.py)."""
import json
from datetime import timedelta

import pytest

from helpers import client
from news_club import NOON, c, clock  # noqa: F401 — fixtures
from test_recaps import film, recap, went
from test_tidbits import JUNE, member, out, told


def rated(c, who, title, day, stars, year=2021, tmdb=None, posted=True, source=None, rewatch=False, **fields):
    """They logged it that day: in Filmlinkd's post, stars and all, or only in their diary."""
    from app import app, db, LetterboxdEntry, Stub, StubPost
    with app.app_context():
        on = (NOON + timedelta(days=day)).date()
        s = Stub(user_id=c[who], title=title, title_key=title.lower(), year=year, tmdb_id=tmdb, seen_on=on, place='home', rating=stars, rewatch=rewatch,
                 **{'source': source or ('post' if posted else 'letterboxd'), 'logged_on': on, **fields})
        db.session.add(s)
        db.session.flush()
        if posted:
            db.session.add(StubPost(message_id=f'r{s.id}', group_id=1, stub_id=s.id, username=who.lower(), read_json=json.dumps({'rating': stars})))
        else:
            db.session.add(LetterboxdEntry(user_id=c[who], guid=f'g{s.id}', watched_on=on, title=title, year=year, tmdb_id=tmdb, rating=stars, rewatch=rewatch))
        db.session.commit()
        return s.id


def shares_ratings(c, who):
    from app import app, db, User
    with app.app_context():
        u = db.session.get(User, c[who])
        u.letterboxd_username, u.letterboxd_sync, u.letterboxd_ratings = who.lower(), True, True
        db.session.commit()


# ─── Changed your mind ────────────────────────────────────────────────────────

def test_up_down_and_the_same(c, clock):
    rated(c, 'Ana', 'Heat', -40, 3), rated(c, 'Ana', 'Heat', -2, 4.5)
    assert told(c, 'changed', 'Ana') == 'Heat went from three stars to four and a half for Ana the second time.'
    assert told(c, 'changed', 'Ana', to='Ana') == 'Heat went from three stars to four and a half for you the second time.'
    rated(c, 'Bo', 'Heat', -40, 1), rated(c, 'Bo', 'Heat', -2, .5)
    assert told(c, 'changed', 'Bo') == 'Heat went from one star to half a star for Bo the second time.'
    rated(c, 'Cy', 'Heat', -40, 4), rated(c, 'Cy', 'Heat', -2, 4)
    assert told(c, 'changed', 'Cy') is None                                                                   # the same isn't a change
    assert told(c, 'changed', 'Cy', to='Cy') is None


def test_the_biggest_move_and_the_latest_of_two_level(c, clock):
    for title, day, first, last in (('Heat', -9, 3, 4), ('Ran', -5, 4, 2), ('Ikiru', -3, 3, 5)):
        rated(c, 'Ana', title, -60, first), rated(c, 'Ana', title, day, last)
    assert told(c, 'changed', 'Ana') == 'Ikiru went from three stars to five for Ana the second time.'
    rated(c, 'Ana', 'Alien', -60, 4), rated(c, 'Ana', 'Alien', -1, 1.5)
    assert told(c, 'changed', 'Ana') == 'Alien went from four stars to one and a half for Ana the second time.'


def test_from_the_first_to_the_latest(c, clock):
    for day, stars in ((-90, 3), (-30, 4), (-1, 4.5)):
        rated(c, 'Ana', 'Heat', day, stars)
    assert told(c, 'changed', 'Ana', to='Ana') == 'Heat went from three stars to four and a half for you over three viewings: 3, 4, 4½.'
    assert told(c, 'changed', 'Ana') == 'Heat went from three stars to four and a half for Ana on a rewatch.'
    assert told(c, 'changed', 'Ana', period='2031-04') is None                                                # the first time, in March, was no change
    assert told(c, 'changed', 'Ana', period='2031-05', to='Ana') == 'Heat went from three stars to four for you the second time.'


def test_a_remake_isnt_the_same_film(c, clock):
    rated(c, 'Ana', 'Suspiria', -40, 5, year=1977), rated(c, 'Ana', 'Suspiria', -2, 2, year=2018)
    assert told(c, 'changed', 'Ana', to='Ana') is None
    rated(c, 'Bo', 'Dune', -40, 2, year=2021, tmdb=841), rated(c, 'Bo', 'Dune', -2, 4, year=2021, tmdb=438631)
    assert told(c, 'changed', 'Bo', to='Bo') is None                                                          # TMDB says they're two
    rated(c, 'Bo', 'Dune: Part One', -1, 5, year=2021, tmdb=438631)
    assert told(c, 'changed', 'Bo', to='Bo') == 'Dune went from four stars to five for you the second time.'     # …and that this is one, under another name
    rated(c, 'Cy', 'Solaris', -40, 2, year=None), rated(c, 'Cy', 'Solaris', -2, 4, year=None)
    assert told(c, 'changed', 'Cy', to='Cy') is None                                                          # it could be either


def test_one_viewing_isnt_two(c, clock):
    """A rating put right, on the same day or the day after, isn't a change of mind."""
    from app import app, db, LetterboxdEntry
    s = rated(c, 'Ana', 'Heat', -2, 3)
    with app.app_context():                                                                                   # …and the diary has it too, with other stars
        db.session.add(LetterboxdEntry(user_id=c['Ana'], guid='same', watched_on=(NOON + timedelta(days=-2)).date(), title='Heat', year=2021, rating=5))
        db.session.commit()
    assert told(c, 'changed', 'Ana', to='Ana') is None and s
    rated(c, 'Bo', 'Heat', -3, 3, logged_on=None), rated(c, 'Bo', 'Heat', -2, 5)
    assert told(c, 'changed', 'Bo', to='Bo') is None                                                          # the first day was a guess
    out(c, 'Heat', 'Cy', day=-9, hour=14), out(c, 'Heat', 'Cy', day=-9, hour=20)                              # twice in one day
    rated(c, 'Cy', 'Heat', -9, 3, year=2031)
    assert told(c, 'changed', 'Cy', to='Cy') is None
    rated(c, 'Vi', 'Heat', -3, 3, posted=False), rated(c, 'Vi', 'Heat', -2, 5, posted=False)
    assert told(c, 'changed', 'Vi', to='Vi') == 'Heat went from three stars to five for you the second time.'  # their diary has both days


def test_a_rewatch_with_nothing_before_it(c, clock):
    rated(c, 'Ana', 'Heat', -2, 5, rewatch=True)
    rated(c, 'Bo', 'Heat', -40, None), rated(c, 'Bo', 'Heat', -2, 5)
    for who in ('Ana', 'Bo'):
        assert [told(c, key, who, to=who) for key in ('changed', 'second_time', 'holds_up')] == [None] * 3
    rated(c, 'Bo', 'Heat', -1, 4, logged_on=None), rated(c, 'Ana', 'Heat', 0, 4)
    clock(day=9)
    rated(c, 'Bo', 'Heat', 8, 3)
    assert told(c, 'changed', 'Bo', to='Bo') == 'Heat went from four stars to three for you on a rewatch.'     # not "the second time": there was one without stars
    assert told(c, 'changed', 'Ana', to='Ana') == 'Heat went from five stars to four for you on a rewatch.'    # …or one before we counted


def test_a_check_in_keeps_its_rating(c, clock):
    """The stub stands aside for a screening of ours. What it says about the film doesn't."""
    from app import app, db, LetterboxdEntry
    first = out(c, 'Heat', 'Ana', day=-30, tmdb_id=949)
    rated(c, 'Ana', 'Heat', -30, 2, year=2031, tmdb=949), rated(c, 'Ana', 'Heat', -2, 4, tmdb=949)
    assert told(c, 'changed', 'Ana') == 'Heat went from two stars to four for Ana the second time.' and first
    a, b = out(c, 'Ran', 'Bo', day=-30, tmdb_id=11645), out(c, 'Ran in 35mm', 'Bo', day=-2, tmdb_id=11645)
    with app.app_context():                                                                                   # only the diary has these, by their screening
        db.session.add_all([LetterboxdEntry(user_id=c['Bo'], guid=f'e{sid}', watched_on=(NOON + timedelta(days=day)).date(), title='Ran', year=1985, showtime_id=sid, rating=stars, status='checked_in')
                            for sid, day, stars in ((a, -30, 5), (b, -2, 3.5))])
        db.session.commit()
    assert told(c, 'changed', 'Bo', to='Bo') == 'Ran in 35mm went from five stars to three and a half for you the second time.'
    assert told(c, 'changed', 'Bo') is None                                                                   # nobody else has seen those
    shares_ratings(c, 'Bo')
    assert told(c, 'changed', 'Bo') == 'Ran in 35mm went from five stars to three and a half for Bo the second time.'


# ─── Whose ratings others see ─────────────────────────────────────────────────

def test_a_private_first_rating_is_never_shown(c, clock):
    rated(c, 'Ana', 'Heat', -60, 1, posted=False), rated(c, 'Ana', 'Heat', -30, 3)
    for key in ('changed', 'second_time', 'holds_up'):
        assert told(c, key, 'Ana', to='Bo', period='2031-05') is None is told(c, key, 'Ana', period='2031-05')
    assert told(c, 'changed', 'Ana', to='Ana', period='2031-05') == 'Heat went from one star to three for you the second time.'
    page = client(c['Bo']).get(f"/api/users/{c['Ana']}/tidbits?group_id=1").json
    assert 'one star' not in json.dumps(page) and 'Heat' not in json.dumps(page)
    mine = client(c['Ana']).get(f"/api/users/{c['Ana']}/tidbits?group_id=1").json
    assert [t['share'] for t in mine if t['name'].startswith('changed')] == [None]                            # nor sent on by mistake
    rated(c, 'Ana', 'Heat', -2, 4)
    assert told(c, 'changed', 'Ana', to='Bo') == 'Heat went from three stars to four for Ana on a rewatch.'     # and it isn't called the second time


def test_a_post_that_had_no_stars(c, clock):
    """Filmlinkd posted the film, and only the diary has what they gave it; or they typed it here themselves."""
    from app import app, db, StubPost
    first, second = rated(c, 'Ana', 'Heat', -40, 2), rated(c, 'Ana', 'Heat', -2, 4)
    typed = [rated(c, 'Bo', 'Heat', -40, 2), rated(c, 'Bo', 'Heat', -2, 4)]
    with app.app_context():
        StubPost.query.filter_by(stub_id=first).one().read_json = json.dumps({'rating': None})
        for p in StubPost.query.filter(StubPost.stub_id.in_(typed)):
            p.username = p.read_json = None
        db.session.commit()
    assert told(c, 'changed', 'Ana') is None is told(c, 'changed', 'Bo') and second
    assert told(c, 'changed', 'Ana', to='Ana') and told(c, 'changed', 'Bo', to='Bo')
    shares_ratings(c, 'Bo')
    assert told(c, 'changed', 'Bo') == 'Heat went from two stars to four for Bo the second time.'


def test_showing_your_ratings_doesnt_show_your_diary(c, clock):
    """"Show my star ratings with my check-ins" is about films the club knows they saw."""
    shares_ratings(c, 'Ana')
    rated(c, 'Ana', 'Secret', -40, 1, posted=False), rated(c, 'Ana', 'Secret', -2, 5, posted=False)
    assert told(c, 'changed', 'Ana', to='Ana') and told(c, 'changed', 'Ana', to='Bo') is None is told(c, 'changed')


def test_your_own_stars_on_a_films_page(c, clock):
    """All of yours, diary and all, and nobody else's to anybody."""
    from app import app, db, Movie
    with app.app_context():
        heat, new = Movie(title='Heat', release_year='1995', tmdb_id=949), Movie(title='Heat', release_year='2031')
        db.session.add_all([heat, new])
        db.session.commit()
        heat, new = heat.id, new.id
    rated(c, 'Ana', 'Heat', -60, 3, year=1995, tmdb=949, posted=False), rated(c, 'Ana', 'Heat', -30, None, year=1995, tmdb=949), rated(c, 'Ana', 'Heat', -2, 4.5, year=1995, tmdb=949)
    rated(c, 'Bo', 'Heat', -5, 2, year=1995, tmdb=949, posted=False)
    stars = lambda who, film: client(c[who]).get(f'/api/films/{film}?group_id=1').json['your_stars']
    assert stars('Ana', heat) == [3, 4.5] and stars('Bo', heat) == [2] and stars('Ana', new) == []
    assert 'your_stars' not in client(c['Ana']).get(f'/api/films/{heat}').json                                  # the public page


# ─── The habits, and the club's ───────────────────────────────────────────────

def test_better_the_second_time(c, clock):
    for i, (first, last) in enumerate(((3, 4), (4, 4))):
        rated(c, 'Ana', f'F{i}', -60 - i, first), rated(c, 'Ana', f'F{i}', -5 - i, last)
    assert told(c, 'second_time', 'Ana') is None                                                              # two films
    rated(c, 'Ana', 'F2', -70, 3), rated(c, 'Ana', 'F2', -9, 3.5)
    assert told(c, 'second_time', 'Ana') == 'Ana likes a film more on a rewatch, by half a star on average.'
    assert told(c, 'second_time', 'Ana', to='Ana') == 'You like a film more on a rewatch, by half a star on average.'
    rated(c, 'Ana', 'F3', -70, 4.5), rated(c, 'Ana', 'F3', -9, 3.5)
    assert told(c, 'second_time', 'Ana') is None                                                              # an eighth isn't worth saying
    for i in range(3):
        rated(c, 'Bo', f'F{i}', -60 - i, 4), rated(c, 'Bo', f'F{i}', -5 - i, 3 if i else 2)
    assert told(c, 'second_time', 'Bo') == 'Bo likes a film less on a rewatch, by about a star and a half on average.'


def test_it_holds_up(c, clock):
    rated(c, 'Ana', 'Heat', -90, 5), rated(c, 'Ana', 'Heat', -40, 5)
    assert told(c, 'holds_up', 'Ana') is None
    rated(c, 'Ana', 'Heat', -2, 5)
    assert told(c, 'holds_up', 'Ana') == 'Ana has seen Heat three times and given it five stars every time.'
    clock(day=300)
    assert told(c, 'holds_up', 'Ana', to='Ana') == 'You saw Heat for the third time in 2031 and gave it five stars every time.'
    clock()
    for day, stars, rewatch in ((-90, 4, True), (-40, 4, True), (-2, 4, True)):
        rated(c, 'Bo', 'Heat', day, stars, rewatch=rewatch)
    for day, stars in ((-90, 4), (-40, None), (-20, 4), (-2, 4)):
        rated(c, 'Cy', 'Heat', day, stars)
    assert told(c, 'holds_up', 'Bo', to='Bo') is None                                                         # there was one before those
    assert told(c, 'holds_up', 'Cy', to='Cy') is None                                                         # and one of these has no stars


def test_the_film_that_grew_on_the_club(c, clock):
    twice = lambda who, title, first, last, day=-2, **how: (rated(c, who, title, -60, first, **how), rated(c, who, title, day, last, **how))
    twice('Ana', 'Stalker', 3, 4)
    assert told(c, 'grew') is None
    twice('Cy', 'Stalker', 4, 5)
    assert told(c, 'grew') == 'Stalker grows on you: up a star for both Ana and Cy on a rewatch.'
    twice('Bo', 'Stalker', 2, 4.5)
    assert told(c, 'grew') == 'Stalker grows on you: up a star and a half on average for Ana, Bo and Cy on a rewatch.'
    for who in ('Ana', 'Bo'):
        twice(who, 'Heat', 5, 3)
    assert told(c, 'grew') == 'Heat wears off: down two stars for both Ana and Bo on a rewatch.'
    twice('Vi', 'Ran', 0.5, 5, posted=False), twice('Cy', 'Ran', .5, 5)
    assert 'Heat' in told(c, 'grew')                                                                          # Vi's are Vi's
    for who, first, last in (('Ana', 3, 5), ('Bo', 5, 3)):
        twice(who, 'Alien', first, last, day=-1)
    assert 'Heat' in told(c, 'grew')                                                                          # they don't agree: no move


def test_one_star_every_time(c, clock):
    import tidbits
    from app import app, db, Group
    for day in (-90, -40, -2):
        rated(c, 'Ana', 'Cats', day, 1)
    with app.test_request_context():
        look = tidbits.Look(tidbits.facts(db.session.get(Group, 1)), JUNE, c['Ana'])
        words = tidbits.METRICS['holds_up'].say(look, tidbits.find(look, 'holds_up'))
    assert (words.text, words.short) == ('Ana has seen Cats three times and given it one star every time.', '1 star every time, Cats')


def test_level_films_the_latest(c, clock):
    for title, day in (('Heat', -5), ('Ran', -3)):
        for who in ('Ana', 'Bo'):
            rated(c, who, title, -60, 3), rated(c, who, title, day, 4)
    assert told(c, 'grew') == 'Ran grows on you: up a star for both Ana and Bo on a rewatch.'


def test_asked_for_by_name(c, clock):
    """The way a share button or the bot asks: the same line, as whoever's reading it may see it."""
    import tidbits
    from app import app, db, Group, User
    rated(c, 'Ana', 'Heat', -40, 3), rated(c, 'Ana', 'Heat', -2, 4.5), rated(c, 'Ana', 'Ran', -40, .5, posted=False), rated(c, 'Ana', 'Ran', -2, 5, posted=False)
    with app.test_request_context():
        ask = lambda viewer: tidbits.one(db.session.get(Group, 1), f"changed:{c['Ana']}:{JUNE}", viewer and db.session.get(User, c[viewer]))
        mine, others, club = ask('Ana'), ask('Bo'), ask(None)
    assert mine['text'].startswith('Ran went') and others['text'] == club['text'] == 'Heat went from three stars to four and a half for Ana the second time.'
    assert (others['number'], others['unit'], others['film']['title'], others['picture']['icon']) == ('+1½', 'stars', 'Heat', 'edit')


# ─── On the pages and the cards ───────────────────────────────────────────────

def test_one_about_ratings_at_most(c, clock):
    for i in range(3):
        rated(c, 'Ana', f'F{i}', -60 - i, 3), rated(c, 'Ana', f'F{i}', -5 - i, 5)
    names = [t['name'].split(':')[0] for t in client(c['Ana']).get(f"/api/users/{c['Ana']}/tidbits?group_id=1").json if not t.get('more')]
    assert len({'changed', 'second_time', 'holds_up'} & set(names)) == 1
    for i in range(3):
        rated(c, 'Bo', f'F{i}', -60 - i, 3), rated(c, 'Bo', f'F{i}', -5 - i, 5)
    month = client(c['Ana']).get('/api/groups/1/home').json['month']
    assert [t['name'].split(':')[0] for t in month['tidbits']] == ['grew']                                    # nobody's alone there: that's for the cards


def test_on_the_cards(c, clock):
    """The month's has one if it's among the best, the year's always has room for it; only from stars the channel has seen."""
    import recaps
    from app import app, db, Group
    rated(c, 'Ana', 'Heat', -60, 2), rated(c, 'Ana', 'Heat', -2, 4.5)
    line = ['Second look', 'Ana went from 2 to 4½ on Heat']
    assert line in recap(c)['lines'] and line in recap(c, '2031')['lines']
    shares_ratings(c, 'Bo')
    first, last = out(c, 'Ran', 'Bo', day=-60, tmdb_id=11645), out(c, 'Ran', 'Bo', day=-1, tmdb_id=11645)
    rated(c, 'Bo', 'Ran', -60, .5, posted=False, tmdb=11645), rated(c, 'Bo', 'Ran', -1, 5, posted=False, tmdb=11645)
    assert told(c, 'changed', 'Bo', to='Ana') == 'Ran went from half a star to five for Bo the second time.' and first and last
    assert line in recap(c)['lines'] and line in recap(c, '2031')['lines']                                    # Bo's, bigger, aren't in the channel

    def card(period, *may):
        with app.app_context():
            return recaps.of(db.session.get(Group, 1), period, [c[n] for n in may])['lines']
    assert line in card(JUNE, 'Ana') and line in card('2031', 'Ana')
    assert not any('Second look' in l for l in card(JUNE, 'Bo') + card('2031', 'Bo'))                          # Ana said Never
    from app import User
    with app.app_context():
        db.session.get(User, c['Ana']).stats_shown = False
        db.session.commit()
    assert line not in recap(c)['lines'] and told(c, 'changed', 'Ana', to='Bo') is None


@pytest.mark.parametrize('stars, said', ((.5, 'half a star'), (1, 'one'), (1.5, 'one and a half'), (4, 'four'), (4.5, 'four and a half')))
def test_stars_in_words(stars, said):
    import tidbits
    assert tidbits.stars(stars) == said


@pytest.mark.parametrize('move, said, figure', ((.25, 'a quarter of a star', '+¼'), (.33, 'about a quarter of a star', '+¼'), (.5, 'half a star', '+½'), (.9, 'about a star', '+1'),
                                                (-1, 'a star', '−1'), (1.33, 'about a star and a half', '+1½'), (-2, 'two stars', '−2'), (2.5, 'two and a half stars', '+2½')))
def test_a_move_in_words(move, said, figure):
    import tidbits
    assert tidbits.a_star(abs(move)) == said and tidbits.moved(move) == figure
