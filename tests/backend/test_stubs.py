"""Films watched anywhere (stubs.py): Filmlinkd's posts in the club's channel, the taps on
them, the diary, and putting one right. One viewing counts once, wherever it's heard from."""
from datetime import date, datetime, timedelta

import pytest

from helpers import H, client
from letterboxd_club import (DIARY, DISCORD, TODAY, attendance, channel, club, connect, filmlinkd, message_id, showing, AGAIN, HALF, LIKED, STAR)  # noqa: F401 — fixtures


def bot():
    """The bot asking the backend."""
    from app import app
    c = app.test_client()
    c.environ_base['HTTP_X_INTERNAL_TOKEN'] = H['X-Internal-Token']
    return c


YESTERDAY = TODAY - timedelta(days=1)


IDS = {}


def mid(n):
    """Message `n`: the same id each time it's named."""
    return IDS.setdefault(str(n), message_id(len(IDS) + 1))


def post(n='1', guild='900', **film):
    """Filmlinkd posts: what to react with."""
    film.setdefault('day', YESTERDAY)
    r = bot().post('/api/internal/stubs/post', json={'group_id': 1, 'guild_id': guild, 'message_id': mid(n), 'embed': filmlinkd(**film)})
    return r.json['facts'] if r.status_code == 200 else r


def who(name):
    return {'discord_user_id': DISCORD.get(name, name), 'discord_name': name, 'create': '1', 'group_id': 1, 'guild_id': '900'}


def tap(name, what='theatre', on=True, n='1'):
    return bot().post('/api/internal/stubs/tap', json={**who(name), 'message_id': mid(n), 'what': what, 'on': on}).json


def fix(name='Ana', n='1', **data):
    return bot().post('/api/internal/stubs/fix', json={**who(name), 'message_id': mid(n), **data})


def films(c, viewer='Ana', of='Ana'):
    """[(title, place)] on someone's history, besides screenings."""
    return [(f['title'], f['place']) for f in client(c[viewer]).get(f'/api/users/{c[of]}/history').json['films']]


def earned(c, name='Ana', group_id=1):
    import kernels
    from app import app
    with app.app_context():
        d = kernels.breakdown(c[name], group_id)['detail']
        return d['went'], d['home']


def read_diary(c, name='Ana', **changes):
    """The next read of their diary."""
    import letterboxd
    from app import app, db, User
    with app.app_context():
        u = db.session.get(User, c[name])
        for col, value in changes.items():
            setattr(u, col, value)
        letterboxd.sync(u)


# ─── Reading a post ───────────────────────────────────────────────────────────

def test_reading_filmlinkds_posts():
    import filmlinkd as f
    today = date(2027, 1, 3)
    read = lambda **kw: f.read({**filmlinkd(day=date(2027, 1, 2)), **kw}, today)
    assert read() == {'username': 'ana', 'title': 'Vertigo', 'year': 1958, 'watched_on': date(2027, 1, 2), 'review': '', 'spoilers': False, 'name': 'Ana',
                      'rating': 4.5, 'liked': False, 'rewatch': False, 'link': 'https://letterboxd.com/ana/film/vertigo/'}
    assert read(description='**Dec 30** ★★★')['watched_on'] == date(2026, 12, 30)            # last year's
    assert read(description='**Dec 30 2019** ★★★')['watched_on'] == date(2019, 12, 30)
    r = read(description=f'**Jan 1** {STAR}{STAR}{AGAIN}{LIKED}', url='javascript:alert(1)')
    assert (r['rating'], r['liked'], r['rewatch'], r['link']) == (2, True, True, None)
    assert read(description=HALF)['rating'] == .5 and read(description='')['rating'] is None
    assert read(description=STAR)['watched_on'] is None and read(description='**Feb 30**')['watched_on'] is None
    r = read(author_name='Ana reviewed...', title=':underage: Showgirls (1995)', description='**Jan 1** ★\n┈┈┈┈┈┈\n||Loud at the AFI||')
    assert (r['title'], r['review']) == ('Showgirls', 'Loud at the AFI')
    # Two as they were in the club's channel (December 23, 2026), and their code's zero-width space before each line's end
    r = read(author_name='Ana Maria reviewed...', title='Paint Your Wagon (1969)', url='https://boxd.it/abc',
             description=f"**Dec 23**{STAR * 3}{HALF} {LIKED}\u200b\n{'┈' * 12}\nThis year, I didn't think I'd watch a Western from 1969.")
    assert r == {'username': 'ana', 'name': 'Ana Maria', 'title': 'Paint Your Wagon', 'year': 1969, 'watched_on': date(2026, 12, 23), 'rating': 3.5, 'liked': True,
                 'rewatch': False, 'spoilers': False, 'link': 'https://boxd.it/abc', 'review': "This year, I didn't think I'd watch a Western from 1969."}
    r = read(author_name='Ana watched...', title='The Odyssey (2026)', description=f'**Dec 23**{STAR * 3}{HALF} {AGAIN}\u200b\n')
    assert (r['title'], r['year'], r['rating'], r['rewatch'], r['liked'], r['review']) == ('The Odyssey', 2026, 3.5, True, False, '')
    r = read(author_name='Ana reviewed...', description='No date, no stars, just this.')
    assert (r['review'], r['rating'], r['watched_on']) == ('No date, no stars, just this.', None, None)
    for sent, wrote in (('A _proper_ musical, **really**.', 'A proper musical, really.'), (r'Five \*\*\*\*\* from me', 'Five ***** from me'),
                        ('_**Both**_ at once', 'Both at once'), (r'snake\_case and \_this\_', 'snake_case and _this_'), (r'1\. The hats', '1. The hats'),
                        ('> I talk to the trees\nHe does.', 'I talk to the trees\nHe does.'), ('[A list](https://boxd.it/x) of these', 'A list of these'),
                        (r'¯\\\_(ツ)\_/¯', r'¯\_(ツ)_/¯'), ('2 * 3 and a_b', '2 * 3 and a_b'), ('No marks at all.', 'No marks at all.')):
        assert read(description=f'**Jan 1**{STAR}\u200b\n┈┈┈┈┈┈\n{sent}')['review'] == wrote
    for other in ({'author_name': 'Ana follows'}, {'author_url': 'https://evil.test/ana/'}, {'title': 'Following 12 people'},
                  {'author_url': 'https://letterboxd.com/ana/list/x/'}, {'author_name': None}):
        assert read(**other) is None
    assert f.read(None, today) is None


# ─── What counts, and where it was ────────────────────────────────────────────

def test_a_film_you_said_youd_see_checks_you_in(channel):
    assert post() == {'place': 'theatre', 'theatre': 'afi', 'format': None, 'midnight': False, 'first': True, 'ask': False, 'which': False}
    assert attendance(channel['Ana'], channel['VERTIGO']) == ('went', 'post')                # even on "ask": they posted it
    assert films(channel) == [] and earned(channel) == (5, 0)                                 # the check-in is what counts


def test_a_film_that_wasnt_playing_was_at_home(channel):
    f = post(title='Paddington', year=2014)
    assert f['place'] == 'home' and not f['first'] and not f['ask']
    assert films(channel) == [('Paddington', 'home')] and earned(channel) == (0, 2)
    for i in range(2, 6):
        post(str(i), title=f'Paddington {i}', year=2014)
    assert len(films(channel)) == 5 and earned(channel) == (0, 6)                             # three a day earn


def test_old_films_earn_too_in_their_own_month(channel):
    import kernels
    from app import app
    post(title='Paddington', year=2014, day=TODAY - timedelta(days=40))
    assert films(channel) == [('Paddington', 'home')] and earned(channel) == (0, 2)
    with app.app_context():
        lately = kernels.going_out([channel['Ana']], 1, since=__import__('datetime').datetime.now() - timedelta(days=20))
        assert lately[channel['Ana']]['home'] == 0


def test_a_film_that_was_playing_is_asked_about(channel):
    sid = showing('HEAT', 1995, fmt='35mm')
    assert post(title='Heat', year=1995)['ask'] and attendance(channel['Ana'], sid) is None
    assert earned(channel) == (0, 2)                                                           # it counts meanwhile
    r = tap('Ana')
    assert r['facts'] == {'place': 'theatre', 'theatre': 'afi', 'format': '35mm', 'midnight': False, 'first': True, 'ask': False, 'which': False}
    assert r['which'] is None and attendance(channel['Ana'], sid) == ('went', 'tap') and earned(channel) == (5, 0)
    assert tap('Ana', on=False)['facts']['ask'] and attendance(channel['Ana'], sid) is None    # taken back
    assert tap('Ana', 'home')['facts']['place'] == 'home' and earned(channel) == (0, 2)


@pytest.mark.parametrize('review, there', [('Packed house at the AFI', True), ('That 35mm print!', True),
                                           ('An afi-worthy performance', False), ('Loved it', False), ('Saw it at Suns', False)])
def test_a_review_can_say_where(channel, review, there):
    showing('HEAT', 1995, fmt='35mm')
    assert post(title='Heat', year=1995, review=review, verb='reviewed')['ask'] is not there


def test_two_theatres_had_it(channel):
    afi, suns = showing('HEAT', 1995), showing('HEAT', 1995, theatre='suns')
    post(title='Heat', year=1995)
    r = tap('Ana')
    assert r['facts']['place'] == 'theatre' and r['facts']['theatre'] is None and r['name'] == 'Ana'
    assert {o['showtime_id'] for o in r['which']} == {afi, suns} and attendance(channel['Ana'], afi) is None
    assert fix(where=str(suns)).json['facts']['theatre'] == 'suns' and attendance(channel['Ana'], suns) == ('went', 'tap')


def test_your_own_word_beats_the_plan(channel):
    post()
    assert tap('Ana', 'home')['facts']['place'] == 'home'
    assert attendance(channel['Ana'], channel['VERTIGO'])[0] == 'missed' and earned(channel) == (0, 2)
    assert post('2')['place'] == 'home' and films(channel) == [('Vertigo', 'home')]           # posted again (they edited it)


def test_late_shows_and_the_day_after(channel):
    late = showing('HEAT', 1995, days=2, hour=23)
    assert post(title='Heat', year=1995)['ask']                                                # logged the day after
    assert tap('Ana')['facts']['midnight'] and attendance(channel['Ana'], late) == ('went', 'tap')
    assert films(channel) == []


def test_no_date_means_the_last_time(channel):
    post(title='Paddington', year=2014, day=TODAY - timedelta(days=5))
    post('2', title='Paddington', year=2014, day=None, review='Marmalade', verb='reviewed')
    assert len(films(channel)) == 1
    post('3', title='Brazil', year=1985, day=None)
    assert client(channel['Ana']).get(f"/api/users/{channel['Ana']}/history").json['films'][0]['seen_on'] == TODAY.isoformat()


# ─── Everyone else ────────────────────────────────────────────────────────────

def test_i_was_there_too(channel):
    post()
    assert tap('Bo')['facts'] is None and attendance(channel['Bo'], channel['VERTIGO']) == ('went', 'tap')
    tap('Bo', on=False)
    assert attendance(channel['Bo'], channel['VERTIGO']) is None
    client(channel['Bo']).post('/api/attendance', json={'showtime_id': channel['VERTIGO'], 'status': 'went'})
    tap('Bo')
    tap('Bo', on=False)
    assert attendance(channel['Bo'], channel['VERTIGO'])[0] == 'went'                           # their own check-in stays


def test_there_too_at_a_theatre_we_dont_list(channel):
    post(title='Paddington', year=2014)
    tap('Bo')
    assert films(channel, 'Bo', 'Bo') == []                                                    # Ana was at home: nothing to join
    fix(where='theatre', theatre='The Senator, Baltimore', format='70mm')
    tap('Bo')
    row = client(channel['Bo']).get(f"/api/users/{channel['Bo']}/history").json['films'][0]
    assert (row['theatre'], row['format_label'], row['place']) == ('The Senator, Baltimore', '70mm', 'theatre')
    assert earned(channel, 'Bo') == (5, 0) and earned(channel) == (5, 0)
    tap('Bo', on=False)
    assert films(channel, 'Bo', 'Bo') == [] and tap('Bo', 'home') == {}


def test_taps_on_anything_else_do_nothing(channel):
    from app import app, User
    assert tap('99', n='555') == {}
    with app.app_context():
        assert not User.query.filter_by(discord_user_id='99').first()                          # and nobody's added for it


def test_only_the_clubs_own_server(channel):
    assert post(guild='901').status_code == 403
    assert bot().post('/api/internal/stubs/tap', json={**who('Ana'), 'guild_id': '901', 'message_id': mid(1), 'what': 'home', 'on': True}).status_code == 403


def test_someone_nobody_knows(channel):
    assert post(who='zed') is None and post('2', who='zed') is None and post('3', who='nope') is None
    url = f"/api/groups/{channel['slug']}/letterboxd-names"
    assert client(channel['Ana']).get(url).status_code == 403
    names = client(channel['Adm']).get(url).json
    assert {n['username']: n['posts'] for n in names} == {'zed': 2, 'nope': 1}
    client(channel['Adm']).post(f"/api/groups/{channel['slug']}/members/{channel['Bo']}/edit", json={'do': 'letterboxd', 'username': 'zed'})
    assert [n['username'] for n in client(channel['Adm']).get(url).json] == ['nope']
    assert post('4', who='Zed', title='Paddington', year=2014)['place'] == 'home'


def test_never_means_never(channel):
    client(channel['Ana']).put('/api/me/letterboxd', json={'checkin': 'never'})
    assert post() is None and attendance(channel['Ana'], channel['VERTIGO']) is None
    read_diary(channel)
    assert films(channel) == []


# ─── The diary ────────────────────────────────────────────────────────────────

def test_the_diary_and_the_post_are_one_film(channel):
    post(title='Home Alone', year=1990)
    read_diary(channel)
    assert films(channel).count(('Home Alone', 'home')) == 1
    read_diary(channel)
    post('2', title='Home Alone', year=1990)
    assert films(channel).count(('Home Alone', 'home')) == 1


def test_connecting_brings_the_past_with_its_kernels(channel):
    connect(channel, 'Bo', 'bo')
    assert ('Home Alone', 'home') in films(channel, 'Bo', 'Bo') and earned(channel, 'Bo')[1] > 0


# ─── Whose Letterboxd it is ───────────────────────────────────────────────────

def letterboxd_of(c, name):
    from app import app, db, User
    with app.app_context():
        u = db.session.get(User, c[name])
        return u.letterboxd_username, u.letterboxd_club_id


@pytest.mark.parametrize('username, shown, whose', [('bo', 'Someone', 'Bo'), ('b_o', '', 'Bo'), ('cinephile', 'Bo', 'Bo'),
                                                    ('bobby', 'Bobby', None), ('x', '✨', None)])
def test_a_letterboxd_with_a_members_name_is_connected_for_them(channel, username, shown, whose):
    from app import app, db, User
    with app.app_context():
        db.session.get(User, channel['Bo']).name = 'Boo' if username == 'x' else 'Bo'
        db.session.commit()
    f = post(who=username, name=shown, title='Paddington', year=2014)
    assert (f is not None) is (whose is not None)
    assert letterboxd_of(channel, 'Bo') == ((username, 1) if whose else (None, None))


def test_the_member_is_told_and_can_say_no(channel):
    c = client(channel['Bo'])
    post(who='bo', name='Boris', title='Paddington', year=2014)
    change = c.get('/api/me/changes').json['items'][0]
    assert change['headline'] == 'CinemaBot connected your Letterboxd: @bo' and change['can_undo']
    assert c.get('/api/me/letterboxd').json['set_by']['by'] == 'CinemaBot'
    assert c.post('/api/me/letterboxd/owner', json={'mine': False}).status_code == 200
    assert letterboxd_of(channel, 'Bo') == (None, None) and films(channel, 'Bo', 'Bo') == []
    assert post('2', who='bo', name='Boris', title='Paddington', year=2014) is None                  # and never again
    assert letterboxd_of(channel, 'Bo') == (None, None)


def test_two_members_with_the_name_means_neither(channel):
    from app import app, db, User
    with app.app_context():
        db.session.get(User, channel['Adm']).name = 'B.O.'
        db.session.commit()
    assert post(who='bo') is None and letterboxd_of(channel, 'Bo') == (None, None)


def test_what_was_posted_before_is_theirs_once_connected(channel):
    assert post(who='zed', title='Paddington', year=2014, day=TODAY - timedelta(days=90)) is None
    post('2', who='zed', title='Brazil', year=1985)
    connect(channel, 'Bo', 'zed')
    assert {('Paddington', 'home'), ('Brazil', 'home')} <= set(films(channel, 'Bo', 'Bo'))


def test_a_name_that_matches_nobody_waits_for_an_admin(channel):
    adm, names = client(channel['Adm']), f"/api/groups/{channel['slug']}/letterboxd-names"
    reads = len(channel['calls'])
    assert post(who='moviefan88', name='Movie Fan', title='Paddington', year=2014) is None           # no emojis, no error
    assert post('2', who='moviefan88', name='Movie Fan', title='Brazil', year=1985) is None
    assert len(channel['calls']) == reads                                                            # and Letterboxd isn't asked
    assert all(letterboxd_of(channel, n)[0] is None for n in ('Bo', 'Adm'))
    assert [(n['username'], n['posts']) for n in adm.get(names).json] == [('moviefan88', 2)]
    assert client(channel['Bo']).get(names).status_code == 403
    r = adm.post(f"/api/groups/{channel['slug']}/members/{channel['Bo']}/edit", json={'do': 'letterboxd', 'username': 'moviefan88'})
    assert r.status_code == 200 and adm.get(names).json == []
    assert {('Paddington', 'home'), ('Brazil', 'home')} <= set(films(channel, 'Bo', 'Bo'))
    assert post('3', who='moviefan88', name='Movie Fan', title='Heat', year=1995)['place'] == 'home'    # from now on it's theirs


def test_films_we_dont_list_get_tmdbs_poster(channel, monkeypatch):
    import enrich
    import stubs
    from app import Stub, app
    asked, answers = [], {}
    answer = {'Paddington': {'poster_url': 'https://image.tmdb.org/p.jpg', 'tmdb_id': 116149}}

    def ask(name, years=None, sure=False):
        asked.append((name, years))
        if not answers:
            raise ConnectionError('TMDB did not answer')
        return answers.get(name)
    monkeypatch.setattr(enrich, 'tmdb_title', ask)
    post(title='Paddington', year=2014), post('2', title='Nobody Has This', year=2001)

    def posters():
        with app.app_context():
            return stubs.fill_posters(), {s.title: s.poster_url for s in Stub.query.filter(Stub.title.in_(['Paddington', 'Nobody Has This']))}
    assert posters() == (0, {'Paddington': None, 'Nobody Has This': None})                         # TMDB may be down: asked again
    answers.update(answer)
    assert posters() == (1, {'Paddington': 'https://image.tmdb.org/p.jpg', 'Nobody Has This': ''})
    asked.clear()
    assert posters()[0] == 0 and not asked                                                         # each film once


def test_a_film_tmdb_has_no_poster_for_is_asked_about_once(channel, monkeypatch):
    """Even when it's the only one left, and one TMDB knows but has no picture of keeps which film it is."""
    import enrich
    import stubs
    from app import Stub, app, db
    asked, said = [], {'results': []}
    monkeypatch.setattr(enrich, '_tmdb_get', lambda path, **k: asked.append(k['query']) or said)
    post(title='Nobody Has This', year=2001)
    left = lambda: {s.title: (s.poster_url, s.poster_of) for s in Stub.query.filter(Stub.title.in_(['Nobody Has This', 'Bare']))}
    with app.app_context():
        said.clear()
        assert stubs.fill_posters() == 0 and left() == {'Nobody Has This': (None, None)} and asked           # no answer: next time again
        said['results'] = []
        assert stubs.fill_posters() == 0 and left() == {'Nobody Has This': ('', None)}
        asked.clear()
        assert stubs.fill_posters() == 0 and not asked
    post('2', title='Bare', year=1999)
    with app.app_context():
        Stub.query.filter_by(title='Bare').update({'poster_url': 'https://image.tmdb.org/t/p/w342/old.jpg'})
        db.session.commit()
        said['results'] = [{'id': 8, 'title': 'Bare', 'release_date': '1999-01-01'}]
        stubs.fill_posters()
        asked.clear()
        assert left()['Bare'] == ('', 8) and stubs.fill_posters() == 0 and not asked


SEARCHES = {'Casablanca': [('Casablanca', 1943, 289), ('Casablanca', 2019, 2)], 'Heat': [('Heat', 1996, 3), ('Heat', 1995, 949)], 'Dune': [('Dune: Part One', 2021, 4), ('Dune', 2020, 5)],
            'F1 The Movie': [('F1', 2025, 911430), ('Silver Spoon', 2025, 6)], 'Home for Christmas': [('Coming Home', 2009, 7)]}


def test_a_poster_for_a_year_either_side(channel, monkeypatch):
    """Letterboxd has a film from when it was first shown, TMDB from when it opened. The same year first, then the same title, and never another film."""
    import enrich
    also = {911430: ['F1: The Movie'], 7: ['Something Else']}
    seen = lambda t, y, i: {'id': i, 'title': t, 'release_date': f'{y}-01-15', 'poster_path': f'/{i}.jpg'}

    def tmdb(path, query=None, year=None, **_):
        if query is None:
            return {'titles': [{'title': t} for t in also.get(int(path.split('/')[2]), [])]}
        return {'results': [seen(*f) for f in SEARCHES[query] if year in (None, f[1])]}
    monkeypatch.setattr(enrich, '_tmdb_get', tmdb)
    of = lambda title, y: (enrich.tmdb_title(title, [y, y + 1, y - 1]) or {}).get('tmdb_id')
    assert (of('Casablanca', 1942), of('Heat', 1995), of('Dune', 2021), of('F1 The Movie', 2025), of('Home for Christmas', 2009)) == (289, 949, 5, 911430, None)
    assert of('Casablanca', 1960) is None


def test_a_listing_with_no_poster_borrows_one(channel, monkeypatch):
    import enrich
    import stubs
    import tidbits
    from app import Group, Movie, Stub, app, db
    monkeypatch.setattr(enrich, 'tmdb_title', lambda *a, **k: {'poster_url': 'https://image.tmdb.org/t/p/w342/p.jpg', 'tmdb_id': 9})
    with app.app_context():
        db.session.add(Movie(title='PLAIN LISTING', release_year='2001'))
        db.session.commit()
    post(title='Plain Listing', year=2001)
    with app.app_context():
        assert stubs.fill_posters() == 1
        s = Stub.query.filter_by(title='Plain Listing').one()
        assert stubs.item(s)['poster_url'].endswith('/p.jpg') and stubs.item(s)['movie_id']
        views = [v for v in tidbits.facts(db.session.get(Group, 1)).views if v.film.title == 'PLAIN LISTING']
        assert views and all(v.film.poster.endswith('/p.jpg') for v in views)


# ─── Looking back ─────────────────────────────────────────────────────────────

def look_back(*posts, upto=None, ch='78'):
    return bot().post('/api/internal/stubs/history', json={'group_id': 1, 'guild_id': '900', 'channel_id': ch, 'posts': list(posts), 'upto': upto}).json


def test_looking_back_counts_everything_and_says_nothing(channel):
    old = message_id(1, days=60)
    assert look_back() == {'after': None}
    r = look_back({'message_id': old, 'embed': filmlinkd('Paddington', 2014, TODAY - timedelta(days=61))},
                  {'message_id': message_id(2, days=1), 'embed': filmlinkd('Brazil', 1985, YESTERDAY)},
                  {'message_id': message_id(3), 'embed': {'title': 'Help'}}, upto=message_id(3))
    assert r['after'] and look_back()['after'] == r['after']                                    # that's all it answers
    assert films(channel) == [('Brazil', 'home'), ('Paddington', 'home')] and earned(channel) == (0, 4)
    look_back({'message_id': old, 'embed': filmlinkd('Paddington', 2014, TODAY - timedelta(days=61))}, upto='5')
    assert len(films(channel)) == 2 and look_back()['after'] == r['after']                       # never backwards
    assert look_back(ch='79') == {'after': None}                                                 # another channel is read from its start


def test_an_old_screening_isnt_news(channel):
    from app import app, db, RSVP
    old = showing('Paddington', 2014, days=40)
    with app.app_context():
        then = datetime.now() - timedelta(days=45)
        db.session.add(RSVP(user_id=channel['Ana'], showtime_id=old, group_id=1, status='going', created_at=then, updated_at=then))
        db.session.commit()
    look_back({'message_id': message_id(1, days=39), 'embed': filmlinkd('Paddington', 2014, TODAY - timedelta(days=40))})
    assert attendance(channel['Ana'], old) == ('went', 'post') and earned(channel) == (5, 0)
    card = next(c for c in client(channel['Bo']).get('/api/feed?group_id=1').json['cards']
                if c['type'] == 'screening' and c['showtime']['movie']['title'] == 'Paddington')
    assert max(a['at'] for a in card['activity'])[:10] <= str(TODAY - timedelta(days=37))         # it's down as said when it was posted


def test_a_name_nobody_has_is_looked_up_once(channel, monkeypatch):
    import letterboxd
    asked = []
    monkeypatch.setattr(letterboxd, 'fetch', lambda name: asked.append(name) or (None, 'unreachable'))
    look_back(*[{'message_id': message_id(n, days=9 - n), 'embed': filmlinkd(f'Film {n}', 1990, YESTERDAY, who='bo')} for n in range(4)])
    assert asked == ['bo'] and letterboxd_of(channel, 'Bo') == (None, None)


def test_a_layout_we_dont_know_is_said_in_the_log(channel, capsys):
    odd = {**filmlinkd('Paddington', 2014), 'author_name': 'Ana gave a like to'}
    look_back({'message_id': message_id(1), 'embed': odd}, {'message_id': message_id(2), 'embed': {'author_name': 'Filmlinkd', 'title': 'Help'}})
    assert capsys.readouterr().out.count("filmlinkd: couldn't read") == 1 and films(channel) == []


def test_a_post_with_no_date_is_about_when_it_was_posted(channel):
    look_back({'message_id': message_id(1, days=60), 'embed': filmlinkd('Paddington', 2014)})
    row = client(channel['Ana']).get(f"/api/users/{channel['Ana']}/history").json['films'][0]
    assert abs((date.fromisoformat(row['seen_on']) - (TODAY - timedelta(days=60))).days) <= 1


# ─── What they wrote about it ─────────────────────────────────────────────────

def test_the_site_shows_what_they_wrote(channel):
    post(title='Paddington', year=2014, review='A <b>very</b> kind bear', marks=STAR * 5 + LIKED)
    post('2', review='Dizzying')                                                                  # Vertigo, at the AFI
    for viewer in ('Ana', 'Bo'):
        d = client(channel[viewer]).get(f"/api/users/{channel['Ana']}/history").json
        f = d['films'][0]
        assert (f['rating'], f['liked'], f['review'], f['link'][:23]) == (5, True, 'A <b>very</b> kind bear', 'https://letterboxd.com/')
        assert next(i for i in d['items'] if i['title'] == 'VERTIGO')['log']['review'] == 'Dizzying'
    post('3', title='Paddington', year=2014, review='Even better', marks=STAR * 4)                 # they changed it
    f = client(channel['Bo']).get(f"/api/users/{channel['Ana']}/history").json['films'][0]
    assert (f['rating'], f['review']) == (4, 'Even better')


def test_a_review_with_spoilers_stays_in_discord(channel):
    post(title='Paddington', year=2014, review='||He is a bear||')
    f = client(channel['Bo']).get(f"/api/users/{channel['Ana']}/history").json['films'][0]
    assert (f['rating'], f['review']) == (4.5, '')


def test_ratings_only_the_diary_has_stay_private(channel):
    read_diary(channel, letterboxd_checkin='always')
    item = lambda viewer: next(i for i in client(channel[viewer]).get(f"/api/users/{channel['Ana']}/history").json['items'] if i['title'] == 'VERTIGO')
    assert item('Ana')['log']['rating'] == 4.5 and item('Bo')['log'] is None


def test_an_admin_sees_the_film_not_what_the_diary_says(channel, monkeypatch):
    monkeypatch.setitem(DIARY[2], 'rating', '1.5')
    post(title='Paddington', year=2014, review='Kind bear')
    read_diary(channel)
    rows = client(channel['Adm']).get(f"/api/groups/{channel['slug']}/members/{channel['Ana']}/edit").json['films']
    assert {f['title']: (f['rating'], f['review'], bool(f['link'])) for f in rows} == {
        'Paddington': (4.5, 'Kind bear', True), 'Home Alone': (None, '', False)}


def other_club(c, *names):
    """Club "Other" and its server (901): Cy, and these members. Returns (its id, Cy's)."""
    from app import app, db, DiscordServer, Group, GroupMembership, User
    with app.app_context():
        g, cy = Group(name='Other', slug='other'), User(name='Cy', email='cy@lb.test', is_active=True)
        db.session.add_all([g, cy])
        db.session.flush()
        db.session.add_all([DiscordServer(guild_id='901', group_id=g.id), *(
            GroupMembership(user_id=u, group_id=g.id, status='active', role='member') for u in (cy.id, *(c[n] for n in names)))])
        db.session.commit()
        return g.id, cy.id


def test_a_tap_shows_in_the_club_it_was_in(channel):
    _, cy = other_club(channel, 'Bo')
    post(title='Paddington', year=2014)
    fix(where='theatre', theatre='The Senator')
    tap('Bo')
    seen_by = lambda uid: [f['title'] for f in client(uid).get(f"/api/users/{channel['Bo']}/history").json['films']]
    assert seen_by(cy) == [] and seen_by(channel['Ana']) == ['Paddington']
    tap('Bo', on=False)
    assert seen_by(channel['Ana']) == []


def test_a_tapped_film_outlives_the_club(channel):
    import references
    from app import app, db, Group
    post(title='Paddington', year=2014)
    fix(where='theatre', theatre='The Senator')
    tap('Bo')
    with app.app_context():
        references.delete_club(db.session.get(Group, 1))
        db.session.commit()
    assert films(channel, 'Bo', 'Bo') == [('Paddington', 'theatre')]


def test_joining_a_club_brings_what_was_posted_there(channel):
    import letterboxd
    from app import app, db, GroupMembership
    gid, _ = other_club(channel)
    bot().post('/api/internal/stubs/post', json={'group_id': gid, 'guild_id': '901', 'message_id': message_id(50, days=200),
                                                 'embed': filmlinkd('Paddington', 2014, TODAY - timedelta(days=200))})
    with app.app_context():
        db.session.add(GroupMembership(user_id=channel['Ana'], group_id=gid, status='active', role='member'))
        db.session.commit()
    assert films(channel) == []
    letterboxd.sync_due()
    assert ('Paddington', 'home') in films(channel)


def test_its_mine_brings_the_other_clubs_posts(channel):
    gid, _ = other_club(channel, 'Bo')
    from app import app, db, User
    with app.app_context():
        db.session.get(User, channel['Bo']).name = 'Robert'                                       # (there, nobody has the name)
        db.session.commit()
    bot().post('/api/internal/stubs/post', json={'group_id': gid, 'guild_id': '901', 'message_id': message_id(50),
                                                 'embed': filmlinkd('Brazil', 1985, YESTERDAY, who='bo', name='B')})
    with app.app_context():
        db.session.get(User, channel['Bo']).name = 'Bo'
        db.session.commit()
    post(who='bo', name='B', title='Paddington', year=2014)
    assert letterboxd_of(channel, 'Bo') == ('bo', 1) and ('Brazil', 'home') not in films(channel, 'Bo', 'Bo')
    assert client(channel['Bo']).post('/api/me/letterboxd/owner', json={'mine': True}).status_code == 200
    assert ('Brazil', 'home') in films(channel, 'Bo', 'Bo')


def test_two_posts_at_once_connect_someone_once(channel, monkeypatch):
    import letterboxd
    real, posts = letterboxd.find, []

    def slow(*a, **k):                                                                            # the next post arrives while Letterboxd answers
        if not posts:
            posts.append(1)
            posts.append(post('2', who='bo', title='Brazil', year=1985))
        return real(*a, **k)
    monkeypatch.setattr(letterboxd, 'find', slow)
    assert post(who='bo', title='Paddington', year=2014) and posts[1]
    changes = client(channel['Bo']).get('/api/me/changes').json['items']
    assert len(changes) == 1 and {('Paddington', 'home'), ('Brazil', 'home')} <= set(films(channel, 'Bo', 'Bo'))


def test_three_films_a_day_count(channel):
    names = [('Paddington', 2014), ('Brazil', 1985), ('Heat', 1995), ('Alien', 1979), ('Tron', 1982)]
    for n, (title, year) in enumerate(names):
        post(str(n), title=title, year=year)
    assert earned(channel) == (0, 6)
    for n in range(5):
        tap('Ana', n=str(n))
    assert earned(channel) == (15, 0)                                                             # at theatres we don't list
    for n in range(5):
        fix(n=str(n), where='home', seen_on=str(YESTERDAY - timedelta(days=n)))
    assert earned(channel) == (0, 6)                                                              # moving them makes no room


def test_not_my_account_takes_all_of_it(channel):
    post(who='bo', title='Paddington', year=2014)
    edit, adm = f"/api/groups/{channel['slug']}/members/{channel['Bo']}/edit", client(channel['Adm'])
    stub = next(f for f in adm.get(edit).json['films'] if f['title'] == 'Paddington')['stub_id']
    adm.post(edit, json={'do': 'watch_off', 'stub_id': stub})
    client(channel['Bo']).post('/api/me/letterboxd/owner', json={'mine': False})
    assert films(channel, 'Bo', 'Bo') == [] and adm.get(edit).json['films'] == []
    assert adm.post(edit, json={'do': 'watch', 'stub_id': stub}).status_code == 404 and earned(channel, 'Bo') == (0, 0)


def test_an_account_that_goes_takes_its_films(channel):
    import accounts
    from app import app, db, Stub, StubPost, User
    post(title='Paddington', year=2014)
    with app.app_context():
        accounts.delete_account(db.session.get(User, channel['Ana']))
        db.session.commit()
        assert Stub.query.count() == 0 and StubPost.query.one().stub_id is None
    assert client(channel['Bo']).get('/api/feed?group_id=1').status_code == 200


def test_the_feed(channel):
    cards = lambda kind='': client(channel['Bo']).get(f'/api/feed?group_id=1&type={kind}').json['cards']
    post(title='Paddington', year=2014, review='Kind bear')
    post('2', title='Paddington', year=2014)                                                      # again: still one
    post('3', title='Brazil', year=1985)
    post('4', review='Dizzying')
    card, = [c for c in cards('films')]
    assert card['type'] == 'films' and card['user']['name'] == 'Ana' and [f['title'] for f in card['films']] == ['Brazil', 'Paddington']
    show = next(c for c in cards() if c['type'] == 'screening' and c['showtime']['movie']['title'] == 'VERTIGO')
    assert show['letterboxd'][0]['review'] == 'Dizzying'
    fix(where='off')
    assert [f['title'] for c in cards('films') for f in c['films']] == ['Brazil']
    read_diary(channel)
    assert len(cards('films')) == 1                                                               # the diary alone isn't news


def test_a_moved_film_isnt_added_again(channel):
    post(title='Home Alone', year=1990)
    assert fix(where='home', seen_on=(TODAY - timedelta(days=4)).isoformat()).status_code == 200
    read_diary(channel)
    post('2', title='Home Alone', year=1990)
    assert films(channel).count(('Home Alone', 'home')) == 1


def test_always_settles_what_it_can(channel):
    read_diary(channel, letterboxd_checkin='always')
    assert attendance(channel['Ana'], channel['VERTIGO'])[0] == 'went' and films(channel) == [('Home Alone', 'home')]


def test_not_at_a_theatre_here_means_at_home(channel):
    showing('HOME ALONE', 1990, tmdb=771)
    read_diary(channel)
    assert ('Home Alone', None) in films(channel)
    from app import app, LetterboxdEntry
    with app.app_context():
        entry = LetterboxdEntry.query.filter_by(title='Home Alone').first().id
    assert bot().post('/api/internal/letterboxd/theatre', json={'discord_user_id': DISCORD['Ana'], 'seen': {}, 'asked': [entry]}).status_code == 200
    assert ('Home Alone', 'home') in films(channel)


def test_disconnecting(channel):
    post(title='Paddington', year=2014)
    read_diary(channel)
    client(channel['Ana']).delete('/api/me/letterboxd')
    assert films(channel) == [('Paddington', 'home')]                                          # said in the channel: stays


def test_a_diary_an_admin_connected_counts_in_that_club(channel):
    from app import app, db, Group, GroupMembership
    with app.app_context():
        g = Group(name='Other', slug='other')
        db.session.add(g)
        db.session.flush()
        db.session.add(GroupMembership(user_id=channel['Bo'], group_id=g.id, status='active', role='member'))
        db.session.commit()
        other = g.id
    client(channel['Adm']).post(f"/api/groups/{channel['slug']}/members/{channel['Bo']}/edit", json={'do': 'letterboxd', 'username': 'bo'})
    post(who='bo', title='Paddington', year=2014)
    assert earned(channel, 'Bo') == (0, 8) and earned(channel, 'Bo', other) == (0, 0)            # Paddington and the diary's three
    connect(channel, 'Bo', 'bo')                                                                # "it's mine"
    assert earned(channel, 'Bo', other) == (0, 8)


# ─── Putting one right ────────────────────────────────────────────────────────

def test_fixing_where_and_when(channel):
    sid = showing('PADDINGTON', 2014, days=3)
    post(title='Paddington', year=2014)
    form = bot().get('/api/internal/stubs/fix', query_string={**who('Ana'), 'message_id': mid(1)}).json['form']
    assert form['place'] == 'home' and form['options'] == [] and '70mm' in form['formats']
    day = (TODAY - timedelta(days=3)).isoformat()
    url = f"/api/stubs/{form['stub_id']}"
    c = client(channel['Ana'])
    assert [o['showtime_id'] for o in c.get(f'{url}?day={day}').json['options']] == [sid]
    assert c.put(url, json={'where': 'theatre', 'theatre': 'afi silver', 'seen_on': day}).status_code == 200
    assert attendance(channel['Ana'], sid) == ('went', 'tap') and films(channel) == []          # that was one of ours
    for bad in ({'where': 'moon'}, {'where': 'home', 'seen_on': 'soon'}, {'where': str(channel['VERTIGO'])},
                {'where': 'home', 'seen_on': (TODAY + timedelta(days=3)).isoformat()}):
        assert c.put(url, json=bad).status_code in (400, 409)
    assert client(channel['Bo']).put(url, json={'where': 'home'}).status_code == 404
    assert fix('Bo', where='home').status_code == 403


def test_taking_one_off_and_putting_it_back(channel):
    post(title='Paddington', year=2014)
    r = fix(where='off').json
    assert r['facts'] is None and r['form']['off'] and films(channel) == [] and earned(channel) == (0, 0)
    assert post('2', title='Paddington', year=2014) is None and films(channel) == []            # posted again: still off
    assert fix(where='back').json['facts']['place'] == 'home' and films(channel) == [('Paddington', 'home')]
    fix(where='off')
    assert tap('Bo') == {} and tap('Ana', 'home')['facts']['place'] == 'home'                    # a tap of your own does too


def test_an_admin_can_take_one_off(channel):
    sid = showing('PADDINGTON', 2014)
    post(title='Paddington', year=2014)
    tap('Ana', 'home')
    edit = f"/api/groups/{channel['slug']}/members/{channel['Ana']}/edit"
    adm = client(channel['Adm'])
    stub = adm.get(edit).json['films'][0]['stub_id']
    r = adm.post(edit, json={'do': 'watch_off', 'stub_id': stub})
    assert r.status_code == 200 and r.json['films'][0]['taken_off'] and 'Paddington' in r.json['log'][0]['text']
    assert earned(channel) == (0, 0) and client(channel['Ana']).get(f"/api/users/{channel['Ana']}/history").json['films'][0]['taken_off']
    assert post('2', title='Paddington', year=2014) is None and tap('Ana') == {}
    assert fix(where=str(sid)).status_code == 403 and attendance(channel['Ana'], sid) is None   # no way around it
    r = client(channel['Ana']).post('/api/attendance', json={'showtime_id': sid, 'status': 'went'})
    assert r.status_code == 403 and r.json['code'] == 'taken_off' and earned(channel) == (0, 0)
    client(channel['Ana']).delete('/api/me/letterboxd')
    connect(channel)
    assert earned(channel) == (0, 6)                                                            # the diary's three, still not this one
    adm.post(edit, json={'do': 'watch', 'stub_id': stub})
    assert earned(channel) == (0, 8)
    assert adm.post(edit, json={'do': 'watch_off', 'stub_id': 9999}).status_code == 404


def test_a_deleted_post(channel):
    post(title='Paddington', year=2014)
    post('2', title='Home Alone', year=1990)
    read_diary(channel)
    gone = lambda *ids: bot().post('/api/internal/stubs/gone', json={'message_ids': [mid(i) for i in ids]}).json['gone']
    assert gone('1', '2', '77') == 2
    assert ('Paddington', 'home') not in films(channel) and ('Home Alone', 'home') in films(channel)   # that one's in the diary


# ─── Where it's counted, and who sees it ──────────────────────────────────────

def test_others_see_what_was_posted(channel):
    post(title='Paddington', year=2014)
    read_diary(channel)
    assert len(films(channel)) > 1 and films(channel, 'Bo') == [('Paddington', 'home')]
    r = bot().get('/api/internal/history', query_string={**who('Bo'), 'member_discord_id': DISCORD['Ana']}).json
    assert [f['title'] for f in r['films']] == ['Paddington']


def test_the_clubs_numbers(channel):
    import club_stats
    from app import app, db, Group
    post(title='Paddington', year=2014)
    post('2', title='Brazil', year=1985)
    fix(n='2', where='theatre', theatre='The Senator', format='35mm')
    with app.app_context():
        s = club_stats.member_stats(db.session.get(Group, 1), [channel['Ana']])[channel['Ana']]
    # Brazil at the Senator, and the two she said she was going to
    assert (s['screenings'], s['home'], s['film_prints'], s['theatres']) == (3, 1, 1, 2)


def test_the_films_page_and_your_taste_know(channel):
    import taste
    from app import app, db, Movie, User
    showing('HOME ALONE', 1990, days=9, tmdb=771)
    post(title='Home Alone', year=1990)
    read_diary(channel)
    with app.app_context():
        mid = Movie.query.filter_by(title='HOME ALONE').first().id
        assert mid in taste.profile(db.session.get(User, channel['Ana']))['seen']
    page = client(channel['Bo']).get(f'/api/films/{mid}?group_id=1').json
    assert 'Ana' in str(page['club'])


def test_merging_two_accounts_with_the_same_film(channel):
    import accounts
    from app import app, db, Stub, StubPost, User
    post(title='Paddington', year=2014)
    fix(where='theatre', theatre='The Senator')
    tap('Bo')
    with app.app_context():
        assert Stub.query.count() == 2
        accounts.merge(db.session.get(User, channel['Bo']), db.session.get(User, channel['Ana']))
        db.session.commit()
        only = Stub.query.one()
        assert only.user_id == channel['Bo'] and only.theatre_name == 'The Senator' and StubPost.query.one().stub_id == only.id
