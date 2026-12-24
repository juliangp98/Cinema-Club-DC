"""Somebody's own month, or year, on a card (person_recaps.py): what's on it, who's given which of the two there are of it, what goes in the
channel, and the cards for the odd cases."""
import json
from io import BytesIO

import pytest

from helpers import H, client
from news_club import c, clock, heard, saw, says, shares, show, wants  # noqa: F401 — fixtures
from test_second_looks import rated, shares_ratings
from test_stat_shares import due, quiet, went_out
from test_tidbits import by, logged, out

JUNE, YEAR = '2031-06', '2031'


def recap(c, who, about=None, period=JUNE, **q):
    r = client(c[who]).get(f'/api/users/{c[about or who]}/recap', query_string={'group_id': 1, 'period': period, **q})
    assert r.status_code == 200, r.json
    return r.json


def lines(c, who, about=None, period=JUNE):
    return dict(recap(c, who, about, period)['lines'])


def picture(c, who, about=None, period=JUNE, **q):
    return client(c[who]).get(f'/api/users/{c[about or who]}/recap.png', query_string={'group_id': 1, 'period': period, **q})


def drawn(monkeypatch):
    """What each picture made from here on has on it, and no posters from the web."""
    import map_pictures
    import poll_sheets
    from PIL import Image
    seen, person = [], map_pictures.person
    monkeypatch.setattr(poll_sheets, '_fetch', lambda url, size=poll_sheets.CELL: Image.new('RGB', size, (150, 40, 50)))
    monkeypatch.setattr(map_pictures, 'person', lambda card: seen.append(card) or person(card))
    return seen


def bot(path='', who=None, **q):
    asked = {'discord_user_id': who, 'discord_name': 'x'} if who else {'public': 1}
    return client().get(f'/api/internal/person-recap{path}', query_string={'group_id': 1, 'period': JUNE, **asked, **q}, headers=H)


def post(c, who, period=JUNE, **q):
    return client(c[who]).post('/api/discord/shares', json={'kind': 'recap', 'group_id': 1, 'period': period, **q})


# ─── What's on it ─────────────────────────────────────────────────────────────

def test_a_month(c, clock):
    for i in range(3):
        heard(c, 'Bo', out(c, f'Out {i}', 'Ana', 'Bo', day=-2 - i, runtime_minutes=100))
    out(c, 'The Long One', 'Ana', day=-8, theatre='suns', runtime_minutes=207, year='1954')
    logged(c, 'Ana', 'At home', day=-9)
    r = recap(c, 'Ana')
    assert (r['title'], r['so_far'], r['films'], r['where'], r['since'], r['own']) == ('June', True, 5, '4 at theatres', None, True)
    assert r['says'] == 'June so far: 5 films, 4 of them at theatres.'
    said = dict(r['lines'])
    assert said['Out with'] == 'Bo, 3 times' and said['Longest'] == 'The Long One, 3h 27m' and len(said) <= 5
    clock(day=30)
    assert recap(c, 'Ana')['says'] == 'June: 5 films, 4 of them at theatres.' and recap(c, 'Bo', 'Ana')['says'] == "Ana's June: 4 films, all at theatres."


def test_a_years_lines_are_the_best_one_of_a_kind(c, clock):
    clock(day=197)                                                                       # New Year's Day
    for i in range(12):
        sid = out(c, f'Film {i}', 'Ana', 'Bo', day=-160 + 25 * i, runtime_minutes=120 + i, year=str(1950 + i), poster_url=f'https://x/{i}', label='35mm' if i < 4 else None, **by('Billy Wilder'))
        heard(c, 'Bo', sid)
    rated(c, 'Ana', 'Heat', 0, 5), rated(c, 'Ana', 'Ran', 1, 3), rated(c, 'Ana', 'Ikiru', 2, 4), rated(c, 'Ana', 'Heat 2', 3, 3)
    r = recap(c, 'Ana', period=YEAR)
    said = dict(r['lines'])
    assert r['says'].startswith('2031: 16 films, 12 of them at theatres.') and len(r['lines']) == 8 == len(said)
    assert said['Out with'] == 'Bo, 12 times' and said['Top rated'] == 'Heat, 5 stars' and said['On film'] == '4 films, 35mm' and said['Director'] == 'Billy Wilder, 12 films'
    assert recap(c, 'Ana', period=YEAR)['lines'] == r['lines']                           # and the same every time


def test_the_big_month_is_what_its_own_card_says(c, clock):
    saw(c, 'Ana', 6, day=-40), saw(c, 'Ana', 2, day=-70), saw(c, 'Ana', 1, day=-1)
    assert lines(c, 'Ana', period=YEAR)['Big month'] == 'May, 6 films' and recap(c, 'Ana', period='2031-05')['films'] == 6


@pytest.mark.parametrize('n', (1, 2, 3))
def test_a_few_films_are_named(c, clock, n):
    """Too few to have anything to say about: so the card says which they were."""
    out(c, 'Paris, Texas', 'Ana', day=-1, theatre='suns')
    for i in range(n - 1):
        logged(c, 'Ana', f'Home {i}', day=-3 - i)
    r = recap(c, 'Ana')
    assert r['lines'] == [*[[f'Jun {15 - i}', f'Home {i}, at home'] for i in range(n - 1)][::-1], ['Jun 17', 'Paris, Texas, Suns']]
    assert r['says'] == ['June so far: 1 film, at a theatre.', 'June so far: 2 films, 1 of them at a theatre.', 'June so far: 3 films, 1 of them at a theatre.'][n - 1]


def test_nothing_then(c, clock):
    saw(c, 'Ana', 1)
    r = recap(c, 'Ana', period='2031-04')
    assert (r['says'], r['films'], r['lines'], r['only_you'], r['share']) == ('Nothing in April.', 0, [], None, None)
    assert picture(c, 'Ana', period='2031-04').status_code == 404 and post(c, 'Ana', '2031-04').status_code == 400
    assert recap(c, 'Bo')['says'] == 'Nothing this month yet.' and recap(c, 'Ana', 'Bo', YEAR)['says'] == 'Nothing this year yet.'


def test_a_year_that_began_in_november(c, clock):
    clock(day=170)                                                                       # December 5
    saw(c, 'Ana', 4, theatre='afi', day=140), saw(c, 'Ana', 1, day=168)
    r = recap(c, 'Ana', period=YEAR)
    assert (r['since'], r['says']) == ('November', '2031 so far: 5 films since November, 4 of them at theatres.')
    assert 'First and last' not in dict(r['lines']) and 'Opened with' not in dict(r['lines'])        # they weren't counting in January


def test_all_at_home_has_posters_where_the_map_would_be(c, clock, monkeypatch):
    seen = drawn(monkeypatch)
    from PIL import Image
    for i in range(12):
        logged(c, 'Ana', f'Home {i}', day=-1 - i, year=1990 + i, poster_url=f'https://x/{i}')
    assert recap(c, 'Ana')['where'] == 'all at home'
    im = Image.open(BytesIO(picture(c, 'Ana').data))
    [card] = seen
    assert card['map'] is None and len(card['posters']) == 10 and im.width == 1080
    out(c, 'Out', 'Ana', day=-1)
    picture(c, 'Ana')
    assert seen[1]['map']['theatres'][0]['visits'] == 1 and len(seen[1]['posters']) == 7


def test_only_at_a_theatre_the_map_doesnt_reach(c, clock, monkeypatch):
    seen = drawn(monkeypatch)
    logged(c, 'Ana', 'Away', place='theatre', theatre_name='The Paris', poster_url='https://x/1')
    assert recap(c, 'Ana')['lines'] == [['Jun 17', 'Away, The Paris']] and picture(c, 'Ana').status_code == 200 and seen[0]['map'] is None


NAMES = ['Bartholomew van der Something-Very-Long the Third of Greater Washington, D.C.', 'Zoë 🎬', '🎬', '王家衛', 'Ł']


@pytest.mark.parametrize('name', NAMES)
@pytest.mark.parametrize('films', (1, 9, 71))
def test_any_name_and_title_can_be_drawn(c, clock, monkeypatch, name, films):
    from PIL import Image
    from app import app, db, User
    drawn(monkeypatch)
    with app.app_context():
        db.session.get(User, c['Ana']).name = name
        db.session.commit()
    title = 'Dr. Strangelove or: How I Learned to Stop Worrying and Love the Bomb'
    for i in range(films):
        logged(c, 'Ana', f'{title} {i}', day=-1 - i, posted=True, year=1964, poster_url='https://x/1') if i % 2 else out(c, f'{title} {i}', 'Ana', day=-1 - i, runtime_minutes=95 + i)
    for period in (JUNE, YEAR):
        im = Image.open(BytesIO(picture(c, 'Ana', period=period).data))
        assert im.width == 1080 and 1000 <= im.height <= 1800, im.size


def test_a_poster_that_doesnt_load_is_tried_again(c, clock, monkeypatch):
    import map_pictures
    import poll_sheets
    from app import app, db, User
    out(c, 'Heat', 'Ana', poster_url='https://x/1')
    monkeypatch.setattr(poll_sheets, '_fetch', lambda url, size=None: None)
    with app.app_context():
        db.session.get(User, c['Ana']).avatar_url = 'https://cdn.test/face.png'
        db.session.commit()
    kept = []
    save = map_pictures.kept
    monkeypatch.setattr(map_pictures, 'kept', lambda *a: kept.append(save(*a)) or kept[-1])
    assert picture(c, 'Ana').status_code == 200 and kept[0].endswith('.part')            # good enough for now, with their initials


def test_their_face_is_their_picture(c, clock, monkeypatch, tmp_path):
    """One they uploaded is a file here; a name that isn't one is never read."""
    import map_pictures
    import media
    from PIL import Image
    from app import app
    data = BytesIO()
    Image.new('RGB', (300, 300), '#ff0000').save(data, 'PNG')
    with app.app_context():
        url = media.save(app.instance_path, data.getvalue(), 'avatar')
        r, g, b = map_pictures._photo(url).getpixel((99, 99))
        assert r > 200 > 60 > g and map_pictures._photo('/api/media/../../secret.webp') is None and map_pictures._photo('/etc/passwd') is None
        assert map_pictures._photo('/api/media/' + 'a' * 32 + '.webp') is None


@pytest.mark.parametrize('bad', ('soon', '2031-13', '31-06', '20310', '2031-06-01', '0000', '9999', '2031-12', '2032'))
def test_a_time_there_is_no_card_for(c, clock, bad):
    for path in ('recap', 'recap.png'):
        assert client(c['Ana']).get(f"/api/users/{c['Ana']}/{path}", query_string={'group_id': 1, 'period': bad}).status_code == 400
    assert post(c, 'Ana', bad).status_code == 400 and bot(who='71', period=bad).status_code == 400


def test_this_month_when_nobody_says(c, clock):
    assert client(c['Ana']).get(f"/api/users/{c['Ana']}/recap?group_id=1").json['period'] == JUNE
    assert client(c['Ana']).get(f"/api/users/{c['Ana']}/recap?group_id=1&period=2031-6").json['period'] == JUNE       # one way to write it


# ─── The two there are of it ──────────────────────────────────────────────────

SECRET = 'Secretfilm'


def private_things(c):
    """What only Ana knows: a diary film (its director, its stars, how old it is), at a theatre nobody else goes to, and one from a file, years ago."""
    from app import app, db, LetterboxdPast, Movie, Stub, Theatre
    with app.app_context():
        m = Movie(title=SECRET, release_year='1921', runtime_minutes=400, poster_url='https://x/secret', genres='horror', **by('Secretdirector', 'Secretactor'))
        db.session.add(m)
        suns = Theatre.query.filter_by(slug='suns').one().id
        db.session.commit()
    for i in range(4):
        rated(c, 'Ana', SECRET, -2 - 3 * i, 1.5 + i, year=1921, posted=False)
    with app.app_context():
        Stub.query.filter_by(title=SECRET).update({'place': 'theatre', 'theatre_id': suns, 'format': '70mm'})
        db.session.commit()
    logged(c, 'Ana', 'Secretly at home', day=-5)
    with app.app_context():
        import datetime as dt
        s = Stub(user_id=c['Ana'], title='Secretpast', title_key='secretpast', year=1935, seen_on=dt.date(2019, 5, 3), logged_on=dt.date(2019, 5, 3), place='home', source='export')
        db.session.add(s)
        db.session.flush()
        db.session.add(LetterboxdPast(user_id=c['Ana'], stub_id=s.id, title='Secretpast', title_key='secretpast', year=1935, watched_on=dt.date(2019, 5, 3), rating=5))
        db.session.commit()


def known_things(c):
    for i in range(4):
        out(c, f'Known {i}', 'Ana', day=-3 - i, runtime_minutes=100, year='2030', poster_url=f'https://x/{i}')


def as_if(c, monkeypatch, who, about, period, **q):
    """What the picture `who` is given has on it."""
    seen = drawn(monkeypatch)
    r = picture(c, who, about, period, **q)
    assert r.status_code == 200
    return seen[-1] if seen else None


def test_yours_has_everything_and_says_what_nobody_else_sees(c, clock):
    known_things(c), private_things(c)
    r = recap(c, 'Ana')
    assert r['films'] == 9 and 'Secret' in json.dumps(r['lines']) and r['only_you'] == "Only for you. It counts five films your club doesn't know you saw."
    assert 2019 in r['years'] and recap(c, 'Ana', period='2019-05')['lines'] == [['May 3', 'Secretpast, at home']]
    assert recap(c, 'Ana', period='2019-05')['only_you'] == "Only for you. Your club doesn't know about it."


@pytest.mark.parametrize('period', (JUNE, YEAR))
def test_the_clubs_is_as_if_the_rest_never_happened(c, clock, monkeypatch, period):
    """Not its title, its director, its stars, the theatre or a number that gives it away: on the page, in the picture, in the post, in Discord."""
    known_things(c)
    seen = drawn(monkeypatch)
    before, card = recap(c, 'Bo', 'Ana', period), None
    assert picture(c, 'Bo', 'Ana', period).status_code == 200
    card = seen[-1]
    assert (before['films'], [t['slug'] for t in card['map']['theatres']]) == (4, ['afi'])
    private_things(c)
    assert recap(c, 'Ana', period=period)['films'] == 9
    assert recap(c, 'Bo', 'Ana', period) == before                                       # the member page: words, numbers, years and all
    n = len(seen)
    assert picture(c, 'Bo', 'Ana', period).status_code == picture(c, 'Ana', period=period, goes=1).status_code == 200 and len(seen) == n      # the very same picture
    theirs = {k: v for k, v in recap(c, 'Ana', period=period)['share'].items() if k not in ('post', 'again')}
    assert theirs == {k: before[k] for k in theirs}
    assert post(c, 'Ana', period).status_code == 201
    [it] = due()
    assert {k: it['data'][k] for k in theirs} == theirs and 'ecret' not in json.dumps(it) and '1921' not in json.dumps(it)
    for r in (bot(by='71', period=period), bot(who='71', goes=1, period=period), bot(who='72', member_discord_id='71', period=period)):
        assert {k: r.json[k] for k in theirs} == theirs
    assert bot('/picture', by='71', period=period).status_code == bot('/picture', who='71', goes=1, period=period).status_code == 200
    assert bot('/picture', who='72', member_discord_id='71', period=period).status_code == 200 and len(seen) == n


def test_nothing_the_club_knows_of(c, clock):
    """All of it private: there's a card for her, and nothing for anyone else, not even that."""
    private_things(c)
    mine = recap(c, 'Ana')
    assert mine['films'] == 5 and mine['share'] is None and mine['only_you'] == "Only for you. Your club doesn't know about any of these."
    assert (recap(c, 'Bo', 'Ana')['says'], recap(c, 'Bo', 'Ana')['films']) == ('Nothing this month yet.', 0) and picture(c, 'Bo', 'Ana').status_code == 404
    r = post(c, 'Ana')
    assert r.status_code == 400 and r.json['error'] == "There's nothing on it to post yet." and due() == []
    assert bot(by='71').status_code == bot('/picture', by='71').status_code == 400 and bot(who='71').json['goes'] is None


def test_a_line_that_stands_only_on_a_private_film(c, clock):
    """Seven weeks in a row, one of them only in the diary: for the club that's three."""
    for i in range(7):
        logged(c, 'Ana', 'Hidden', day=-1 - 7 * i, place='theatre') if i == 3 else out(c, f'W{i}', 'Ana', day=-1 - 7 * i)
    assert lines(c, 'Ana', period=YEAR)['In a row'] == '7 weeks at the movies' and 'In a row' not in lines(c, 'Bo', 'Ana', YEAR)
    mine = recap(c, 'Ana', period=YEAR)
    assert mine['only_you'] == "Only for you. It counts a film your club doesn't know you saw."


def test_a_key_the_club_cant_see_why(c, clock):
    """The map says who has it. How often they went, from the visits it knows about, doesn't: then the card doesn't bring it up."""
    out(c, 'A', 'Ana', day=-2), out(c, 'B', 'Ana', day=-3), out(c, 'D', 'Ana', day=-5), logged(c, 'Ana', 'C', day=-4, place='theatre', theatre_id=theatre('afi'))
    out(c, 'E', 'Bo', day=-6), out(c, 'F', 'Bo', day=-7), out(c, 'G', 'Bo', day=-8)
    assert lines(c, 'Ana')['New key'] == 'AFI Silver'
    from app import app, db, Attendance
    with app.app_context():
        db.session.delete(Attendance.query.filter_by(user_id=c['Ana']).first())
        db.session.commit()
    logged(c, 'Ana', 'H', day=-9, place='theatre', theatre_id=theatre('afi'))
    assert lines(c, 'Ana')['New key'] == 'AFI Silver' and 'New key' not in lines(c, 'Bo', 'Ana')


def theatre(slug):
    from app import app, Theatre
    with app.app_context():
        return Theatre.query.filter_by(slug=slug).one().id


def test_a_key_taken_and_kept(c, clock):
    saw(c, 'Ana', 3, theatre='afi', day=-30)
    assert 'Keys' not in lines(c, 'Ana', period='2031-05') and lines(c, 'Ana', period='2031-05')['New key'] == 'AFI Silver'
    saw(c, 'Ana', 1, theatre='afi', day=-2), saw(c, 'Ana', 3, theatre='suns', day=-3)
    assert lines(c, 'Ana')['New key'] == 'Suns'                                         # the other one's from last month
    assert lines(c, 'Ana', period=YEAR)['Keys'] == 'AFI Silver and Suns' == lines(c, 'Bo', 'Ana', YEAR)['Keys']


def test_stars_the_club_cant_see(c, clock):
    for i, stars in enumerate((3, 4.5, 2, 3.5)):
        rated(c, 'Ana', f'F{i}', -2 - i, stars, posted=False)
        club_knows(c, f'F{i}')
    assert lines(c, 'Ana')['Top rated'] == 'F1, 4½ stars' and 'Top rated' not in lines(c, 'Bo', 'Ana')
    shares_ratings(c, 'Ana')
    assert lines(c, 'Bo', 'Ana')['Top rated'] == 'F1, 4½ stars'


def club_knows(c, title):
    """There's a post in the club's channel that says Ana saw it, with no stars."""
    from app import app, db, Stub, StubPost
    with app.app_context():
        s = Stub.query.filter_by(user_id=c['Ana'], title=title).one()
        db.session.add(StubPost(message_id=f'k{s.id}', group_id=1, stub_id=s.id))
        db.session.commit()


def test_a_film_she_said_not_to_share_is_counted_and_not_named(c, clock, monkeypatch):
    for i in range(3):
        out(c, f'Fine {i}', 'Ana', day=-2 - i, runtime_minutes=90, poster_url=f'https://x/{i}')
    out(c, 'Hushed', 'Ana', day=-9, runtime_minutes=230, year='1921', poster_url='https://x/hushed')
    wants(c, 'Ana', 'Hushed', share=False)
    mine, clubs = recap(c, 'Ana'), recap(c, 'Bo', 'Ana')
    assert dict(mine['lines'])['Longest'] == 'Hushed, 3h 50m' and mine['only_you'] == 'Only for you. What your club can see says a little less.'
    assert clubs['films'] == 4 and 'Hushed' not in json.dumps([clubs, mine['share']]) and '1921' not in json.dumps(clubs)
    card = as_if(c, monkeypatch, 'Ana', 'Ana', JUNE, goes=1)
    assert 'ushed' not in json.dumps(card) and len(card['posters']) == 3
    for title in ('Fine 0', 'Fine 1'):                                                    # three films, two of them hushed: one's named
        wants(c, 'Ana', title, share=False)
    from app import app, db, Attendance
    with app.app_context():
        db.session.delete(Attendance.query.filter_by(user_id=c['Ana']).first())
        db.session.commit()
    clubs = recap(c, 'Bo', 'Ana')
    assert clubs['films'] == 3 and clubs['lines'][0][1] == 'Fine 2, AFI Silver' and 'Fine 1' not in str(clubs['lines'])


def test_not_by_its_other_listing_either(c, clock):
    """Listed twice, and nothing from TMDB on either to say they're one film: she said it about the one she didn't go to."""
    from app import app, db, Movie, User, Watchlist
    out(c, 'Hushed', 'Ana', day=-2), out(c, 'Fine', 'Ana', day=-3)
    with app.app_context():
        assert not Movie.query.filter_by(title='Hushed').one().tmdb_id
        db.session.add(again := Movie(title='HUSHED'))
        db.session.flush()
        db.session.add(Watchlist(user_id=db.session.get(User, c['Ana']).id, movie_id=again.id, share_discord=False))
        db.session.commit()
    clubs = recap(c, 'Bo', 'Ana')
    assert clubs['films'] == 2 and 'ushed' not in json.dumps(clubs) and 'Fine, AFI Silver' in json.dumps(clubs)
    assert 'Hushed, AFI Silver' in json.dumps(recap(c, 'Ana')['lines'])


def test_a_plan_nobody_took_back_is_counted_and_not_said_to_be_seen(c, clock, monkeypatch):
    out(c, 'Went', 'Ana', day=-3), says(c, 'Ana', show('Planned', day=-2))
    r = recap(c, 'Ana')
    assert r['films'] == 2 and [which for _, which in r['lines']] == ['Went, AFI Silver']


# ─── Somebody else on it ──────────────────────────────────────────────────────

def test_who_they_go_with_is_there_by_what_the_channel_heard(c, clock):
    """Ana's posting it. Bo isn't: so for the club Bo's on it only once the channel has heard Bo was there."""
    sids = [out(c, f'F{i}', 'Ana', 'Bo', day=-2 - i) for i in range(4)]
    assert lines(c, 'Ana')['Out with'] == 'Bo, 4 times' and 'Out with' not in lines(c, 'Cy', 'Ana')
    assert recap(c, 'Ana')['share'] and 'Out with' not in dict(recap(c, 'Ana')['share']['lines'])
    heard(c, 'Bo', *sids[:3])
    assert lines(c, 'Cy', 'Ana')['Out with'] == 'Bo, 3 times'
    shares(c, 'Bo', 'milestones', 'never')                                               # …and Bo doesn't mind being named there
    assert 'Out with' not in lines(c, 'Cy', 'Ana') and lines(c, 'Ana')['Out with'] == 'Bo, 4 times'
    quiet(c, 'Bo')
    assert 'Out with' not in lines(c, 'Ana')


def test_in_a_club_with_no_discord_its_by_what_members_can_see(c, clock):
    from app import app, db, Group, GroupMembership
    for i in range(3):
        out(c, f'F{i}', 'Ana', 'Bo', day=-2 - i)
    with app.app_context():
        g = Group(name='Quiet', slug='quiet')
        db.session.add(g)
        db.session.flush()
        db.session.add_all([GroupMembership(user_id=c[n], group_id=g.id, status='active', role='member') for n in ('Ana', 'Bo', 'Cy')])
        db.session.commit()
        gid = g.id
    ask = lambda who: client(c[who]).get(f"/api/users/{c['Ana']}/recap", query_string={'group_id': gid, 'period': JUNE}).json
    assert dict(ask('Cy')['lines'])['Out with'] == 'Bo, 3 times' and ask('Ana')['share'] is None and ask('Ana')['only_you'] is None
    shares(c, 'Bo', 'milestones', 'never')
    assert 'Out with' not in dict(ask('Cy')['lines']) and dict(ask('Ana')['lines'])['Out with'] == 'Bo, 3 times'


def test_not_with_whoever_isnt_first(c, clock):
    """It's Cy she goes with. The channel's only heard about Bo: that isn't a reason to say Bo."""
    bos = [out(c, f'B{i}', 'Ana', 'Bo', day=-2 - i) for i in range(3)]
    for i in range(5):
        out(c, f'C{i}', 'Ana', 'Cy', day=-6 - i)
    heard(c, 'Bo', *bos)
    assert lines(c, 'Ana')['Out with'] == 'Cy, 5 times' and 'Out with' not in lines(c, 'Bo', 'Ana')


def test_more_than_anyone_takes_somebody_else(c, clock):
    saw(c, 'Ana', 4, theatre='suns', day=-2)
    assert lines(c, 'Ana')['Usual theatre'] == 'Suns, 4 visits'
    saw(c, 'Bo', 1, theatre='afi', day=-2)
    assert lines(c, 'Ana')['Regular at'] == 'Suns, 4 visits, more than anyone'


# ─── Who's given it ───────────────────────────────────────────────────────────

def test_off_there_is_none_to_open(c, clock):
    known_things(c)
    profile = lambda: client(c['Bo']).get(f"/api/users/{c['Ana']}/profile").json
    assert profile()['recaps_in'] == [1]
    quiet(c, 'Ana')
    for path in ('recap', 'recap.png'):
        r = client(c['Bo']).get(f"/api/users/{c['Ana']}/{path}?group_id=1&period={JUNE}")
        assert (r.status_code, r.json) == (404, {'error': "There's nothing here."})
    assert profile()['recaps_in'] == [] and 'stats_shown' not in profile()
    assert bot(who='72', member_discord_id='71').status_code == bot('/picture', who='72', member_discord_id='71').status_code == 404
    assert recap(c, 'Ana')['films'] == 4 and post(c, 'Ana').status_code == 201           # hers is still hers, and hers to post
    assert bot(who='71').json['goes'] and bot(by='71').status_code == 200


def test_nobody_outside_the_club(c, clock):
    from app import app, db, Group, GroupMembership, User
    known_things(c)
    with app.app_context():
        far, other, near = User(name='Far', email='far@x.test', is_active=True, discord_user_id='99'), Group(name='Other', slug='other'), User(name='Near', email='near@x.test', is_active=True)
        db.session.add_all([far, other, near])
        db.session.flush()
        db.session.add_all([GroupMembership(user_id=u, group_id=other.id, status='active', role='member') for u in (near.id, c['Ana'])])
        db.session.commit()
        far, near, other = far.id, near.id, other.id
    ask = lambda who, group: [client(who).get(f"/api/users/{c['Ana']}/{path}?group_id={group}&period={JUNE}").status_code for path in ('recap', 'recap.png')]
    assert ask(far, 1) == [403, 403] and ask(near, 1) == [404, 404] and ask(None, 1) == [401, 401] and ask(near, 999) == [404, 404]
    says(c, 'Ana', out(c, 'Planned here', 'Ana', day=-9))                                # (a check-in counts in each of her clubs, but for a plan made in one of them)
    assert ask(near, other) == [200, 200] and client(near).get(f"/api/users/{c['Ana']}/recap?group_id={other}&period={JUNE}").json['films'] == 4
    assert recap(c, 'Bo', 'Ana')['films'] == 5
    for who in ('99', '98'):
        assert bot(who=who, member_discord_id='71').status_code == bot('/picture', who=who, member_discord_id='71').status_code in (403, 404)
    assert bot().status_code == bot('/picture').status_code == 404                       # a post by nobody
    with app.app_context():
        GroupMembership.query.filter_by(user_id=c['Bo'], group_id=1).update({'status': 'removed'})
        db.session.commit()
    assert ask(c['Bo'], 1) == [403, 403] and bot(who='72', member_discord_id='71').status_code == 403


def test_the_picture_is_made_for_whoever_asks(c, clock, monkeypatch):
    """One address: hers for her, the club's for Bo, and no way for Bo to ask for the other. Nothing keeps it without asking again."""
    known_things(c), private_things(c)
    seen = drawn(monkeypatch)
    hers = picture(c, 'Ana')
    assert seen[-1]['films'] == 9 and hers.headers['Cache-Control'] == 'private, no-cache'
    for q in ({}, {'goes': 1}, {'goes': 0}, {'mine': 1}, {'own': 1}):
        assert picture(c, 'Bo', 'Ana', **q).data != hers.data and seen[-1]['films'] == 4
    r = client(c['Bo']).get(f"/api/users/{c['Ana']}/recap.png?group_id=1&period={JUNE}", headers={'If-None-Match': hers.headers['ETag']})
    assert r.status_code == 200 and r.data != hers.data
    assert {k for k in recap(c, 'Bo', 'Ana')} & {'share', 'only_you'} == set()


# ─── In the channel ───────────────────────────────────────────────────────────

def test_only_she_can_put_hers_there(c, clock):
    known_things(c)
    before = post(c, 'Bo', about=c['Ana'], user_id=c['Ana'])                             # (it's always about whoever's asking)
    assert before.status_code == 400 and due() == []
    assert client(c['Bo']).post('/api/discord/shares', json={'kind': 'stat', 'group_id': 1, 'stat': f"recap:{c['Ana']}:{JUNE}"}).status_code == 404
    assert post(c, 'Ana').status_code == 201
    [it] = due()
    assert it['data']['by'] == 'Ana' and it['data']['whose'] == '71' and it['data']['says'] == "Ana's June so far: 4 films, all at theatres."


def test_once_and_again_when_theres_more_on_it(c, clock):
    known_things(c)
    first = post(c, 'Ana')
    assert first.status_code == 201 and post(c, 'Ana').json['id'] == first.json['id'] and post(c, 'Ana').status_code == 200
    [it] = due()
    went_out(it['id'])
    share = recap(c, 'Ana')['share']
    assert (share['post']['jump_url'], share['again']) == ('https://discord.test/9', False) and post(c, 'Ana').status_code == 200 and due() == []
    out(c, 'One more', 'Ana', day=-1)
    share = recap(c, 'Ana')['share']
    assert share['post']['id'] == first.json['id'] and share['again']                    # the one that's up, and there's something to add
    assert post(c, 'Ana').status_code == 201 and recap(c, 'Ana')['share']['again'] is False
    assert recap(c, 'Ana', period=YEAR)['share']['post'] is None                         # the year's is another card


def test_it_can_come_down(c, clock):
    known_things(c)
    pid = post(c, 'Ana').json['id']
    went_out(pid)
    assert client(c['Bo']).delete(f'/api/discord/shares/{pid}').status_code == 403
    assert client(c['Ana']).delete(f'/api/discord/shares/{pid}').status_code == 200
    [it] = due()
    assert (it['action'], it['message_id']) == ('delete', '9') and recap(c, 'Ana')['share']['post'] is None
    client().post(f'/api/internal/discord/posts/{pid}/done', json={'action': 'deleted'}, headers=H)
    assert post(c, 'Ana').status_code == 201


@pytest.mark.parametrize('how', ('never', 'off'))
def test_a_no_later_leaves_what_she_posted_herself(c, clock, how):
    from app import app, DiscordPost
    known_things(c)
    went_out(post(c, 'Ana').json['id'])
    says_no(c, 'Ana', how)
    assert due() == []
    with app.app_context():
        assert DiscordPost.query.filter_by(kind='recap').one().status == 'posted'


def says_no(c, who, how):
    """To being named there: Never, or their stats turned off."""
    if how == 'never':
        shares(c, who, 'milestones', 'never')
    else:
        assert client(c[who]).put('/api/auth/profile', json={'stats_shown': False}).status_code == 200


def with_bo(c):
    """Ana and Bo, out together four times, and the channel has heard both were."""
    sids = [out(c, f'F{i}', 'Ana', 'Bo', day=-2 - i) for i in range(4)]
    heard(c, 'Ana', *sids), heard(c, 'Bo', *sids)


@pytest.mark.parametrize('how', ('never', 'off'))
def test_somebody_else_on_it_changes_their_mind(c, clock, how):
    """It's drawn again without them, and stays up. One they put up themselves stays as it is."""
    with_bo(c)
    hers, his = post(c, 'Ana').json['id'], post(c, 'Bo').json['id']
    assert all(dict(it['data']['lines'])['Out with'] for it in due())
    went_out(hers), went_out(his)
    assert due() == []
    shares(c, 'Cy', 'milestones', 'never')
    assert due() == []                                                                   # Cy's on neither
    says_no(c, 'Bo', how)
    [it] = due()
    assert (it['id'], it['action'], it['message_id']) == (hers, 'edit', '9') and 'Bo' not in json.dumps(it['data']) and it['data']['films'] == 4
    client().post(f'/api/internal/discord/posts/{hers}/done', json={'action': 'edited'}, headers=H)
    assert due() == [] and recap(c, 'Ana')['share']['post']['id'] == hers


def test_one_from_discord_too(c, clock):
    """There it's only a message: the bot says where it is, and it's kept if somebody else is on it."""
    from app import app, DiscordPost
    said = lambda who, message: client().post('/api/internal/person-recap', json={'discord_user_id': who, 'discord_name': 'x', 'group_id': 1, 'period': JUNE,
                                                                                  'message_id': message, 'channel_id': '555'}, headers=H)
    known_things(c)
    assert said('71', '30').status_code == 200 and said('71', 'x').status_code == 400
    with app.app_context():
        assert DiscordPost.query.count() == 0
    with_bo(c)
    assert said('71', '31').status_code == 200 and due() == []
    assert recap(c, 'Ana')['share']['post'] is None                                      # not one the site put up
    shares(c, 'Bo', 'milestones', 'never')
    [it] = due()
    assert (it['action'], it['message_id'], it['channel_id']) == ('edit', '31', '555') and 'Bo' not in json.dumps(it['data'])


def test_who_can_from_the_site(c, clock):
    from app import app, db, GroupMembership
    saw(c, 'Vi', 4, theatre='afi'), known_things(c)
    assert recap(c, 'Vi')['share'] is None and post(c, 'Vi').json['code'] == 'not_on_discord'        # not in its server
    with app.app_context():
        GroupMembership.query.filter_by(user_id=c['Ana'], group_id=1).update({'role': 'viewer'})
        db.session.commit()
    mine = recap(c, 'Ana')
    assert mine['films'] == 4 and mine['share'] is None and post(c, 'Ana').json['code'] == 'read_only'      # as with a stat or a bingo card there
    assert recap(c, 'Ana', 'Bo') and bot(who='71').json['goes'] == 'as it is' and bot(by='71').status_code == 200       # …and as there, in Discord it's theirs to post


def test_it_was_all_taken_back_before_it_went_out(c, clock):
    from app import app, db, Attendance, DiscordPost
    known_things(c)
    assert post(c, 'Ana').status_code == 201
    with app.app_context():
        Attendance.query.filter_by(user_id=c['Ana']).delete()
        db.session.commit()
    assert due() == []
    with app.app_context():
        assert DiscordPost.query.filter_by(kind='recap').one().status == 'cancelled'


def test_nothing_goes_up_or_out_by_itself(c, clock):
    """A month ends, a year ends, and the bot's queue has nothing of anybody's own in it."""
    from app import app, DiscordPost, Notification
    from test_club_news import due as clubs
    known_things(c)
    for day in (13, 197):
        clock(day=day)
        assert due() == [] and not [p for kind in ('recap', 'news') for p in clubs(kind) if 'says' in json.dumps(p)]
    with app.app_context():
        assert DiscordPost.query.count() == 0 and not Notification.query.filter(Notification.user_id == c['Ana']).count()


def test_what_the_bot_is_told(c, clock):
    known_things(c)
    assert (bot(who='71').json['goes'], bot(who='71').json['only_you'], bot(who='71').json['says']) == ('as it is', None, 'June so far: 4 films, all at theatres.')
    private_things(c)
    mine = bot(who='71').json
    assert (mine['goes'], mine['films'], mine['own']) == ('with less', 9, True) and mine['only_you'].startswith('Only for you.')
    theirs = bot(who='72', member_discord_id='71').json
    assert theirs['own'] is False and not {'goes', 'only_you'} & set(theirs) and theirs['user_id'] == c['Ana']
    assert bot('/picture', who='71').data != bot('/picture', who='72', member_discord_id='71').data
    assert bot(who='72', member_discord_id='71', goes=1).json == theirs                  # goes=1 is for your own
