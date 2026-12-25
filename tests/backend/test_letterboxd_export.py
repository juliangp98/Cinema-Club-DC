"""Someone's whole Letterboxd history, from the file Letterboxd gives its members (letterboxd_export.py): what's read of it, that it's never
counted twice, what it earns, and that nobody else sees or hears of any of it."""
import io
import json
import sqlite3
import zipfile
from datetime import datetime, timedelta
from itertools import permutations

import pytest

from helpers import H, client
from letterboxd_club import DISCORD, TODAY, ago, attendance, brought_in as rows, channel, club, export, line, showing, table, whole  # noqa: F401 — fixtures
from test_one_viewing import diary, entry, heat, listed, post, stub, types, viewings  # noqa: F401 — fixtures
from news_club import c, clock  # noqa: F401 — fixtures
from test_stubs import bot, earned, mid
from test_tidbits import out, told

FIRST = datetime(2026, 1, 1).date()                          # the club in the base data began in 2026


def send(c, data, name='letterboxd-ana-2026-12-24.zip', who='Ana'):
    return client(c[who]).post('/api/me/letterboxd/export', data={'file': (io.BytesIO(data), name)}, content_type='multipart/form-data')


def bring(c, data, **how):
    r = send(c, data, **how)
    assert r.status_code == 200, r.data
    return r.json


def take_out(c, name='Ana'):
    r = client(c[name]).delete('/api/me/letterboxd/export')
    assert r.status_code == 200
    return r.json['history']


# ─── Reading the file ─────────────────────────────────────────────────────────

def films(data, name='letterboxd.zip'):
    import letterboxd_export
    from app import app
    with app.app_context():
        return {(f.title, f.day and f.day.isoformat()): (f.rating, f.liked, f.rewatch, f.review) for f in letterboxd_export.read(data, name).films}


def test_reading_the_whole_thing():
    d = lambda text: datetime.fromisoformat(text).date()
    data = export(
        diary=[line('Heat', 1995, d('2019-05-05'), '3.5'), line('Heat', 1995, d('2026-02-01'), '4.5', 'Yes'), line('Ran', 1985, d('2020-02-29'))],
        reviews=[line('Heat', 1995, d('2026-02-01'), '4.5', 'Yes', 'Loud,\nthen "quiet".'), line('Tron', 1982, None, '2', '', 'No day on this one')],
        ratings=[line('Heat', 1995, rating='4.5'), line('Alien', 1979, rating='5'), line('Ran', 1985, rating='4')],
        watched=[line('Heat'), line('Ran', 1985), line('Alien', 1979), line('Jaws', 1975), line('Tron', 1982)],
        likes=[line('Heat'), line('Jaws', 1975)], watchlist=[line('Stalker', 1979)])
    assert films(data) == {
        ('Heat', '2019-05-05'): (3.5, True, False, None), ('Heat', '2026-02-01'): (4.5, True, True, 'Loud,\nthen "quiet".'),
        ('Ran', '2020-02-29'): (4, None, False, None),                              # rated, though not that day: it's what they gave it
        ('Alien', None): (5, None, None, None), ('Jaws', None): (None, True, None, None), ('Tron', None): (2, None, False, 'No day on this one')}


def test_reading_one_thats_not_quite_like_that():
    """Other columns, in another order, a folder around it, files missing: and what isn't their history is left out."""
    cols = 'Watched Date,Rating,Something new,Letterboxd URI,Year,Name'
    day = datetime(2020, 5, 5).date()
    data = export('letterboxd-ana/', diary=table('diary', [line(day=day, rating='4')], cols), **{
        'deleted/diary.csv': table('diary', [line('Gone', day=day)]), 'orphaned/diary.csv': table('diary', [line('Lost', day=day)]),
        'lists/watched.csv': table('watched', [line('Listed')]), 'profile.csv': b'Username\nana\n', '../../etc/ratings.csv': b'no'})
    assert films(data) == {('Heat', '2020-05-05'): (4, None, None, None)}
    odd = [line(day=day, rating='11'), {**line('Ran', 1985), 'Watched Date': 'soon'}, {**line('Tron', ''), 'Watched Date': '2999-01-01'}, line('', 1990, day)]
    assert films(export(diary=odd)) == {('Heat', '2020-05-05'): (None, None, False, None), ('Ran', None): (None, None, False, None), ('Tron', None): (None, None, False, None)}


@pytest.mark.parametrize('part', ['diary', 'reviews', 'ratings', 'watched'])
def test_one_of_its_files_by_itself(part):
    day = datetime(2020, 5, 5).date()
    data = table(part, [line(day=day, rating='4', review='Loud')])
    has = lambda name: (key := ('Heat', '2020-05-05' if part in ('diary', 'reviews') else None)) and list(films(data, name)) == [key]
    assert has(f'{part}.csv') and (part == 'watched' or has('export.csv'))          # (watched.csv and watchlist.csv look the same inside)


def test_a_file_that_isnt_right(club, monkeypatch):
    import letterboxd_export
    no = lambda data, name='x.zip': (r := send(club, data, name)).status_code == 400 and r.json['error']
    secret = io.BytesIO()
    with zipfile.ZipFile(secret, 'w') as z:
        z.writestr('diary.csv', table('diary', [line(day=ago(1))]))
    locked = bytearray(secret.getvalue())
    locked[6] |= 1                                                                  # "there's a password on this"
    locked[locked.index(b'PK\x01\x02') + 8] |= 1
    for bad in (b'hello', b'', b'%PDF-1.7 \0\0', b'PK\x03\x04 broken', bytes(locked), export(**{'photo.jpg': b'x'}), secret.getvalue()[:60]):
        assert "isn't Letterboxd's export" in no(bad)
    assert 'any films' in no(whole())
    monkeypatch.setattr(letterboxd_export, 'MAX_CSV_BYTES', 100_000)
    bomb = export(diary=table('diary', []) + b'0' * 5_000_000)
    assert len(bomb) < 20_000 and 'too big to read' in no(bomb)
    monkeypatch.setattr(letterboxd_export, 'MAX_FILES', 2)
    assert "isn't Letterboxd's export" in no(whole(line(day=ago(1))))
    assert rows(club) == []


def test_only_so_many_rows(club, monkeypatch):
    import letterboxd_export
    monkeypatch.setattr(letterboxd_export, 'MAX_ROWS', 3)
    said = bring(club, whole(*(line(f'Film {n}', 1990, ago(n)) for n in range(1, 9))))['said']
    assert len([r for r in rows(club) if r[1]]) == 3 and any('too long to read all of' in s for s in said)
    bring(club, whole(*(line(f'Film {n}', 1990, ago(n)) for n in range(4, 12))))
    assert len([r for r in rows(club) if r[1]]) == 6                                # one that's cut short doesn't say the others are gone


def test_a_list_that_breaks_off(club):
    bring(club, whole(line(day=ago(1)), line('Ran', 1985, ago(2))))
    broken = table('diary', [line(day=ago(1), rating='4')]) + b'2026-12-01,"' + b'x' * 1_100_000
    said = bring(club, export(diary=broken))['said']
    assert any("couldn't be read" in s for s in said) and [r[:3] for r in rows(club)] == [('Ran', ago(2), None), ('Heat', ago(1), 4)]


def test_nothing_of_it_is_logged(club, capsys):
    bring(club, whole(line('Unmentionable', 1999, ago(3), review='Unspeakable')))
    assert 'Unm' not in (out := capsys.readouterr()).out + out.err and 'Unsp' not in out.out + out.err


# ─── Bringing it in ───────────────────────────────────────────────────────────

def test_what_comes_in_is_said(club):
    r = bring(club, whole(line(day=ago(3)), line('Ran', 1985, datetime(2016, 3, 1).date()), watchlist=[line('Stalker', 1979)],
                          ratings=[line('Alien', 1979, rating='5')]))
    assert r['history'] == {'on': True, 'imported_at': r['history']['imported_at'], 'diary': 2, 'since': 2016, 'films': 1}
    assert r['said'][0] == "2 films in your diary since 2016, 1 more film you've seen or rated and 1 on your watchlist."
    assert 'January 1, 2026' in r['said'][-1] and 'Only you can see it' in r['said'][-2] and not any('Not in the file' in s for s in r['said'])
    r = bring(club, export(diary=[line(day=ago(3))], watchlist=[line('Stalker', 1979)]))
    assert 'Not in the file: your reviews, your ratings, the films you marked as watched and your likes.' in r['said']


def test_their_stubs_and_what_they_wrote(listed):
    bring(listed, whole(line(day=ago(2), rating='4.5', rewatch='Yes', review='Loud'), likes=[line()]))
    assert stub(listed) == {'rating': 4.5, 'liked': True, 'rewatch': True, 'review': 'Loud'} and heat(listed) == [2]


def test_a_film_with_no_day_is_in_no_month(listed):
    """Seen, some time: it isn't given a day anywhere."""
    import club_stats
    import taste
    from app import app, db, Group, Movie, Stub, User
    before = earned(listed)
    bring(listed, whole(ratings=[line(rating='5')], watched=[line(), line('Jaws', 1975)]))
    assert 'Heat' not in [t for t, _ in viewings(listed)] and earned(listed) == before
    with app.app_context():
        assert Stub.query.filter_by(user_id=listed['Ana']).count() == 0
        heat_id = Movie.query.filter_by(title='Heat').one().id
        p = taste.profile(db.session.get(User, listed['Ana']))
        assert heat_id in p['seen']                                                 # …but it's seen, and not picked for her again
        assert club_stats.member_stats(db.session.get(Group, 1), [listed['Ana']])[listed['Ana']]['home'] == 0
    page = lambda name: client(listed[name]).get(f'/api/films/{heat_id}?group_id=1').json
    assert page('Ana')['your_stars'] == [5] and page('Bo')['your_stars'] == [] and 'Ana' not in str(page('Bo')['club']['seen'])


def test_what_they_like_shapes_whats_picked(club):
    import taste
    from app import app, db, Movie, User
    with app.app_context():
        for title, by in (('One', 'Ada Marsh'), ('Two', 'Bea Voss'), ('Three', 'Cal Dunn')):
            db.session.add(Movie(title=title, release_year='1990', genres='horror', director=by))
        db.session.commit()
    bring(club, whole(line('One', 1990, datetime(2015, 5, 5).date(), '4.5'), line('Two', 1990, ago(5), '1'), watched=[line('Three', 1990)], likes=[line('Three', 1990)]))
    with app.app_context():
        assert set(taste.profile(db.session.get(User, club['Ana']))['learned_directors']) == {'ada marsh', 'cal dunn'}


# ─── One viewing is one watch ─────────────────────────────────────────────────

YESTERDAY = lambda: 'tonight' if datetime.now().hour < 5 else 'yesterday'     # in the small hours, "yesterday" is the day before (typed.when)
NTH = iter(range(10_000))                                    # (a message's id says when it was posted: a new one each time)
STEPS = {'feed': lambda c, d: d(entry(1, 1, rating='3.0')), 'post': lambda c, d: post(1, 4.5, n=f'order {next(NTH)}'),
         'typed': lambda c, d: types(f'saw Heat {YESTERDAY()}', n=f'order {next(NTH)}'),
         'export': lambda c, d: bring(c, whole(line(day=ago(1), rating='2'))),
         'check in': lambda c, d: client(c['Ana']).post('/api/attendance', json={'showtime_id': showing('HEAT', 1995, days=1, tmdb=949), 'status': 'went'})}


@pytest.mark.parametrize('order', [o for others in (('feed',), ('post',), ('typed',), ('check in',), ('feed', 'post'), ('post', 'typed'))
                                   for o in permutations(('export', *others))], ids='-'.join)
def test_one_day_is_one_viewing_in_any_order(listed, diary, order):
    diary()
    for step in order:
        STEPS[step](listed, diary)
    assert heat(listed) == [1]
    if 'check in' not in order:
        assert stub(listed)['rating'] == (3 if 'feed' in order else 4.5 if 'post' in order and order.index('post') > order.index('export') else 2)
    take_out(listed)
    assert heat(listed) == [1]                                                      # whatever else said so still does
    if 'check in' not in order:
        assert stub(listed)['rating'] == (3 if 'feed' in order else 4.5 if 'post' in order else None)


def test_the_same_file_again_changes_nothing(listed):
    data = whole(line(day=ago(1)), line(day=ago(2)), line('Ran', 1985, datetime(2015, 5, 5).date()), watched=[line('Jaws', 1975)])
    first, before = bring(listed, data), viewings(listed)
    for _ in range(2):
        again = bring(listed, data)
    assert {**again['history'], 'imported_at': 0} == {**first['history'], 'imported_at': 0} and viewings(listed) == before and heat(listed) == [1, 2]


def test_a_rewatch_the_next_day_is_two(listed, diary):
    bring(listed, whole(line(day=ago(2)), line(day=ago(1), rewatch='Yes')))
    assert heat(listed) == [1, 2]
    diary(entry(1, 2), entry(2, 1, rewatch='Yes')), post(2, 4), post(1, 4)
    assert heat(listed) == [1, 2]


def test_a_file_from_before_the_rewatch(listed, diary):
    bring(listed, whole(line(day=ago(2))))
    diary(entry(1, 2), entry(2, 1))                                                 # the feed has both, so the second is another
    assert heat(listed) == [1, 2]


def test_twice_in_one_day_is_one(listed):
    r = bring(listed, whole(line(day=ago(1), rating='3', uri='https://boxd.it/a'), line(day=ago(1), rating='4', uri='https://boxd.it/b')))
    assert heat(listed) == [1] and r['history']['diary'] == 1 and stub(listed)['rating'] == 4


@pytest.mark.parametrize('order', [('export', 'feed'), ('feed', 'export')], ids='-'.join)
def test_the_day_changed_between_the_file_and_the_feed(listed, diary, order):
    """The feed's is the later word."""
    diary()
    for step in order:
        bring(listed, whole(line(day=ago(4)))) if step == 'export' else diary(entry(1, 2))
    assert heat(listed) == [2]
    bring(listed, whole(line(day=ago(2))))                                          # the next file has it too
    assert heat(listed) == [2]


def test_the_day_changed_between_two_files(listed):
    """An entry's own link says it's the same one."""
    bring(listed, whole(line(day=ago(30), uri='https://boxd.it/own1')))
    assert fix_stub(listed, where='theatre', theatre='The Senator') == 200
    bring(listed, whole(line(day=ago(3), uri='https://boxd.it/own1')))
    assert heat(listed) == [3] and len(rows(listed)) == 1
    with_place = client(listed['Ana']).get(f"/api/users/{listed['Ana']}/history").json['films'][0]
    assert with_place['theatre'] == 'The Senator'                                   # what she said about it goes along


def test_a_link_thats_only_the_films_says_nothing(listed):
    """If the diary's links turn out to be the film's, two viewings of it stay two."""
    film = 'https://boxd.it/heat'
    bring(listed, whole(line(day=ago(30), uri=film), watched=[line(uri=film)]))
    bring(listed, whole(line(day=ago(3), uri=film), line(day=ago(30), uri=film), watched=[line(uri=film)]))
    assert heat(listed) == [3, 30]
    bring(listed, whole(line(day=ago(3), uri=film), watched=[line(uri=film)]))
    assert heat(listed) == [3]


def test_filmlinkd_posts_it_again_on_another_day(listed):
    """By the entry's own link, for somebody whose feed isn't connected."""
    from letterboxd_club import filmlinkd
    say = lambda n, day: bot().post('/api/internal/stubs/post', json={'group_id': 1, 'guild_id': '900', 'message_id': mid(n), 'embed': {
        **filmlinkd('Heat', 1995, day=ago(day)), 'url': 'https://boxd.it/own1'}})
    say('one', 5), say('two', 3)
    assert heat(listed) == [3]
    bring(listed, whole(line(day=ago(2), uri='https://boxd.it/own1')))
    assert heat(listed) == [2]


def test_one_moved_here_onto_another_day_of_theirs(listed):
    bring(listed, whole(line(day=ago(4))))
    assert fix_stub(listed, where='home', seen_on=ago(6).isoformat()) == 200
    bring(listed, whole(line(day=ago(4)), line(day=ago(6))))
    assert heat(listed) == [4, 6]
    take_out(listed)
    assert heat(listed) == [6]                                                      # the one she'd said something about


def fix_stub(c, title='Heat', **data):
    row = next(f for f in client(c['Ana']).get(f"/api/users/{c['Ana']}/history").json['films'] if f['title'] == title)
    return client(c['Ana']).put(f"/api/stubs/{row['stub_id']}", json=data).status_code


# ─── A newer file, and none ───────────────────────────────────────────────────

def test_a_newer_file_brings_it_up_to_date(listed):
    bring(listed, whole(line(day=ago(3), rating='3', review='Loud'), line('Ran', 1985, ago(9)), watched=[line('Jaws', 1975)], likes=[line()]))
    bring(listed, whole(line(day=ago(3), rating='4'), watched=[line('Alien', 1979)]))
    assert rows(listed) == [('Alien', None, None, None, None, None), ('Heat', ago(3), 4, None, False, None)]
    assert stub(listed) == {'rating': 4, 'liked': False, 'rewatch': False, 'review': ''} and stub(listed, 'Ran') is None


def test_one_file_from_it_leaves_the_rest(listed):
    bring(listed, whole(line(day=ago(3), rating='3', review='Loud'), watched=[line('Jaws', 1975)], likes=[line()]))
    before = rows(listed)
    bring(listed, table('diary', [line(day=ago(3), rating='4')]), name='diary.csv')
    assert rows(listed) == [before[0], ('Heat', ago(3), 4, True, False, 'Loud')]
    bring(listed, table('ratings', [line(rating='4'), line('Alien', 1979, rating='5')]), name='ratings.csv')
    assert [r[0] for r in rows(listed)] == ['Alien', 'Jaws', 'Heat'] and heat(listed) == [3]


def test_a_day_for_a_film_that_had_none(listed):
    bring(listed, whole(watched=[line()]))
    bring(listed, table('diary', [line(day=ago(3))]), name='diary.csv')
    assert [r[:2] for r in rows(listed)] == [('Heat', ago(3))]


def test_taking_it_out_takes_only_what_it_brought(channel, diary):
    from app import app, BingoKept, LetterboxdPast, Stub
    diary(entry(1, 1, rating='3.0'))
    post(5, 4, title='Brazil', year=1985)
    client(channel['Ana']).post('/api/attendance', json={'showtime_id': channel['VERTIGO'], 'status': 'went'})
    before, checked = viewings(channel), attendance(channel['Ana'], channel['VERTIGO'])
    kernels = earned(channel)
    bring(channel, whole(line(day=ago(1), rating='1', review='Awful'), line('Brazil', 1985, ago(5), '2', review='Long'), line('Vertigo', 1958, ago(1)), line('Ran', 1985, ago(3)),
                         line('Alien', 1979, datetime(2014, 1, 2).date()), watched=[line('Jaws', 1975)], likes=[line('Brazil', 1985)]))
    assert len(viewings(channel)) == len(before) + 1 and stub(channel, 'Brazil')['liked'] and earned(channel) != kernels
    assert take_out(channel) == {'on': False, 'imported_at': None, 'diary': 0, 'since': None, 'films': 0}
    assert viewings(channel) == before and attendance(channel['Ana'], channel['VERTIGO']) == checked and earned(channel) == kernels
    assert stub(channel)['rating'] == 3 and stub(channel, 'Brazil') == {'rating': 4, 'liked': False, 'rewatch': False, 'review': ''}
    with app.app_context():
        assert LetterboxdPast.query.count() == 0 and Stub.query.filter_by(source='export').count() == 0 and BingoKept.query.count() == 0


def test_disconnecting_the_feed_leaves_it(listed, diary):
    bring(listed, whole(line(day=ago(1), rating='2'))), diary(entry(1, 1, rating='3.0'), entry(2, 4))
    client(listed['Ana']).delete('/api/me/letterboxd')
    assert heat(listed) == [1] and stub(listed)['rating'] == 2                      # what the file says, again
    take_out(listed)
    assert heat(listed) == []


def test_not_my_account_leaves_it(channel, diary):
    """A diary an admin got wrong goes, whole. The file was their own."""
    client(channel['Adm']).post(f"/api/groups/{channel['slug']}/members/{channel['Bo']}/edit", json={'do': 'letterboxd', 'username': 'bo'})
    bring(channel, whole(line('Home Alone', 1990, ago(1), '2'), line('Ran', 1985, ago(3))), who='Bo')
    client(channel['Bo']).post('/api/me/letterboxd/owner', json={'mine': False})
    assert viewings(channel, 'Bo') == [('Home Alone', 1), ('Ran', 3)] and stub(channel, 'Home Alone', 'Bo')['rating'] == 2


def test_one_an_admin_took_off_stays_off(listed):
    post(3, 4)
    edit, adm = f"/api/groups/{listed['slug']}/members/{listed['Ana']}/edit", client(listed['Adm'])
    row = next(f for f in adm.get(edit).json['films'] if f['title'] == 'Heat')
    assert adm.post(edit, json={'do': 'watch_off', 'stub_id': row['stub_id']}).status_code == 200
    bring(listed, whole(line(day=ago(3)))), take_out(listed), bring(listed, whole(line(day=ago(3))))
    assert heat(listed) == [] and earned(listed) == (0, 0)


# ─── What it earns, and what it's for ─────────────────────────────────────────

def test_kernels_and_boards_start_with_the_clubs_first_year(listed):
    """Ten years of diary doesn't bury everybody."""
    import club_stats
    from app import app, db, Group
    old = [line(f'Old {n}', 1990, FIRST - timedelta(days=1 + n)) for n in range(50)]
    bring(listed, whole(*old, line('New', 1990, FIRST), line(day=ago(2))))
    assert earned(listed) == (0, 4)
    with app.app_context():
        [row] = [r for r in club_stats.leaderboard(db.session.get(Group, 1), 'all')['rows'] if r['user']['id'] == listed['Ana']]
        assert row['breakdown']['going_out'] == 4 and row['stats']['home'] == 2
    assert client(listed['Ana']).get('/api/kernels/me?group_id=1').status_code in (200, 404)
    mine = client(listed['Ana']).get(f"/api/users/{listed['Ana']}/history").json
    assert len(mine['films']) == 52 and mine['counts']['films'] == 4                # hers has them all; this year's count is this year's


def test_three_a_day_still(listed):
    bring(listed, whole(*(line(f'Film {n}', 1990, ago(2)) for n in range(6))))
    assert earned(listed) == (0, 6)


def test_what_filmlinkds_older_posts_earned_stays(listed):
    post((TODAY - FIRST).days + 200, 4)
    assert earned(listed) == (0, 2)
    bring(listed, whole(line(day=FIRST - timedelta(days=200))))
    assert earned(listed) == (0, 2)


def test_another_club_counts_from_its_own_year(listed):
    import kernels
    from app import app, db, Group, GroupMembership
    with app.app_context():
        g = Group(name='Older', slug='older', created_at=datetime(2024, 6, 1))
        db.session.add(g)
        db.session.flush()
        db.session.add(GroupMembership(user_id=listed['Ana'], group_id=g.id, status='active', role='member'))
        db.session.commit()
        older = g.id
    bring(listed, whole(line('A', 1990, datetime(2024, 1, 1).date()), line('B', 1990, datetime(2023, 12, 31).date()), line('C', 1990, FIRST)))
    with app.app_context():
        of = lambda gid: kernels.breakdown(listed['Ana'], gid)['detail']['home']
        assert (of(1), of(older), of(None)) == (2, 4, 4)


def test_rated_differently_than_in_2019(listed):
    """Her own rewatches go back as far as her diary. To anybody else there's nothing to say, and it isn't called the second time."""
    import tidbits
    from app import app, db, Group, User
    post(3, 4.5)
    post(1, 2, title='Ran', year=1985), post(40, 4, title='Ran', year=1985)
    bring(listed, whole(line(day=datetime(2019, 5, 5).date(), rating='2'), line(day=ago(3), rating='4.5'), line('Ran', 1985, datetime(2012, 1, 1).date(), '5'),
                        line('Ran', 1985, ago(40), '4'), line('Ran', 1985, ago(1), '2')))
    with app.test_request_context():
        says = lambda to, title: [t['text'] for t in tidbits.of_person(db.session.get(Group, 1), db.session.get(User, listed['Ana']), db.session.get(User, listed[to]), every=True)
                                  if t['name'].startswith('changed') and title in t['text']]
        assert says('Ana', 'Ran') == ['Ran went from five stars to two for you over three viewings: 5, 4, 2.']
        assert says('Bo', 'Ran') == ['Ran went from four stars to two for Ana on a rewatch.'] and says('Bo', 'Heat') == []


def test_nobodys_the_only_one_if_somebody_saw_it_long_ago(c, clock):
    """The club isn't told who, or why there's nothing to say."""
    out(c, 'Common', 'Bo', 'Cy', 'Vi', 'Ana'), out(c, 'Rarity', 'Bo', year='1950')    # (four people out, for it to be worth saying)
    assert told(c, 'only_one') == 'Bo is the only one who caught Rarity. It showed once.'
    bring(c, whole(line('Rarity', 1950, datetime(2015, 5, 5).date())), who='Ana')
    assert 'Rarity' not in (told(c, 'only_one') or '')


def test_the_digest_counts_them(listed):
    import digest_sections
    import places
    from app import app, db, Group, Movie
    with app.app_context():
        for title in ('Ran', 'Jaws'):
            db.session.add(Movie(title=title, release_year='1985'))
        db.session.commit()
        ran, jaws, heat_ = (Movie.query.filter_by(title=t).one().id for t in ('Ran', 'Jaws', 'Heat'))
    bring(listed, whole(line('Ran', 1985, datetime(2012, 1, 1).date(), '5'), ratings=[line('Jaws', 1985, rating='4')], watched=[line('Jaws', 1985)]))
    bring(listed, whole(line(day=ago(3), rating='3')), who='Bo')
    with app.test_request_context():
        seen = digest_sections.History(db.session.get(Group, 1), places.now_in())
        assert (seen.seen[ran], seen.seen[jaws], seen.seen['tmdb', 949]) == ({listed['Ana']}, {listed['Ana']}, {listed['Bo']}) and heat_
        assert (seen.stars[ran], seen.stars[jaws], seen.stars['tmdb', 949]) == ([5], [4], [3])
        assert ran not in seen.home and jaws not in seen.home and seen.home['tmdb', 949] == {listed['Bo']}       # nobody said where the old ones were
        client(listed['Ana']).put('/api/auth/profile', json={'stats_shown': False})
    from app import User
    with app.app_context():
        db.session.get(User, listed['Ana']).stats_shown = False
        db.session.commit()
    with app.test_request_context():
        assert ran not in digest_sections.History(db.session.get(Group, 1), places.now_in()).seen


def test_a_film_we_list_later_is_the_one_they_saw(club):
    import letterboxd
    import taste
    from app import app, db, Movie, User
    bring(club, whole(line('Stalker', 1979, datetime(2015, 5, 5).date(), '5')))
    with app.app_context():
        m = Movie(title='STALKER in 35mm', release_year='1979')
        db.session.add(m)
        db.session.flush()
        assert letterboxd.match_films([m]) == 1
        db.session.commit()
        assert m.id in taste.profile(db.session.get(User, club['Ana']))['seen']


def test_this_months_can_fill_squares(channel, monkeypatch):
    """As the feed's do, where the club counts those: only by what the film is, only in its own month, once, and it's never news."""
    import bingo
    import game_posts
    from app import app, BingoCard, db, GamePost, Group, Movie
    with app.app_context():
        g = db.session.get(Group, 1)
        g.bingo_enabled = g.bingo_home = True
        g.bingo_wins_post = 'always'
        BingoCard.query.delete()
        db.session.add(BingoCard(group_id=1, month=TODAY.strftime('%Y-%m'), squares_json=json.dumps(['pre1960', 'horror', 'seventies', 'film', 'big', 'late', 'crew', 'event'])))
        for title, year, kind in (('Old One', '1931', 'horror'), ('Seventy', '1975', 'drama')):
            db.session.add(Movie(title=title, release_year=year, genres=kind))
        db.session.commit()
    monkeypatch.setattr(game_posts, 'may_name', lambda *a: True)
    bring(channel, whole(line('Old One', 1931, TODAY), line('Seventy', 1975, TODAY)))
    squares = lambda viewer: {s['key']: (s['done'], (s.get('home') or {}).get('title')) for s in client(channel[viewer]).get(f"/api/bingo/people/{channel['Ana']}?group_id=1").json['squares']}
    assert [squares('Ana')[k] for k in ('pre1960', 'horror', 'seventies', 'film')] == [(True, 'Old One'), (True, 'Old One'), (True, 'Seventy'), (False, None)]
    assert [squares('Bo')[k] for k in ('pre1960', 'horror', 'seventies')] == [(True, None)] * 3          # which film it was is hers
    assert not [c for c in client(channel['Bo']).get('/api/feed?group_id=1').json['cards'] if c['type'] == 'bingo']
    with app.app_context():
        game_posts.tick()
        assert not GamePost.query.filter_by(kind='bingo_win').count()
        # What a film filled is written down before its details change, like a feed entry's
        Movie.query.filter_by(title='Old One').one().genres = 'comedy'
        db.session.commit()
    assert squares('Ana')['horror'] == (True, 'Old One')
    take_out(channel)
    assert squares('Ana')['horror'] == (False, None)


# ─── Nobody hears of it, and nobody sees it ───────────────────────────────────

def test_nothing_is_announced(channel):
    """No posts, alerts, milestones, keys or questions, and the feed page and the club's own say nothing."""
    import club_news
    import game_posts
    from app import app, db, DiscordPost, GamePost, Group, Notification
    with app.app_context():
        db.session.get(Group, 1).milestones_post = True
        db.session.commit()
        club_news.settle(db.session.get(Group, 1))
        db.session.commit()
        before = GamePost.query.count(), Notification.query.count(), DiscordPost.query.count()
    asks = client(channel['Ana']).get('/api/attendance/pending').json
    cards = client(channel['Bo']).get('/api/feed?group_id=1').json['cards']
    home = client(channel['Bo']).get('/api/groups/1/home').json['latest']
    bring(channel, whole(*(line(f'Film {n}', 1990, ago(n % 5)) for n in range(1, 30)), line('Vertigo', 1958, ago(1))))
    with app.app_context():
        game_posts.tick()
        db.session.commit()
        assert (GamePost.query.filter_by(kind='news').count(), Notification.query.count(), DiscordPost.query.count()) == (0, *before[1:])
    assert client(channel['Ana']).get('/api/attendance/pending').json == asks and attendance(channel['Ana'], channel['VERTIGO']) is None
    assert client(channel['Bo']).get('/api/feed?group_id=1').json['cards'] == cards and client(channel['Bo']).get('/api/groups/1/home').json['latest'] == home


def test_a_milestone_it_gets_somebody_to_isnt_news(listed):
    import club_news
    from app import app, db, GamePost, Group
    g = lambda: db.session.get(Group, 1)

    def news():
        with app.app_context():
            club_news.look(g())
            db.session.commit()
            return [json.loads(p.payload_json)['n'] for p in GamePost.query.filter_by(group_id=1, kind='news') if '"films"' in p.payload_json]
    with app.app_context():
        g().milestones_post = True
        have = len(viewings(listed))
    for n in range(8 - have):
        post(20 + n, 3, title=f'Early {n}', year=1990)
    with app.app_context():
        club_news.settle(g())
        db.session.commit()
    bring(listed, whole(*(line(f'Brought {n}', 1990, ago(1)) for n in range(2))))    # her tenth, yesterday
    assert news() == []
    for n in range(23 - 10):
        post(40 + n, 3, title=f'Later {n}', year=1990)
    news()
    post(1, 4, title='Posted 1', year=1990), post(1, 4, title='Posted 2', year=1990)   # …and the 25th, posted: that is
    assert news() == [25]


def test_nobody_else_sees_it(listed):
    from app import app, db, Movie, Stub, User
    with app.app_context():                                                         # whatever she shows of her diary, this isn't it
        ana = db.session.get(User, listed['Ana'])
        ana.letterboxd_username, ana.letterboxd_sync, ana.letterboxd_ratings = 'ana', True, True
        db.session.add(Movie(title='Secretfilm', release_year='1990', tmdb_id=77))
        db.session.commit()
        film = Movie.query.filter_by(title='Secretfilm').one().id
    post(2, 4)
    bring(listed, whole(line('Secretfilm', 1990, datetime(2015, 5, 5).date(), '1', review='Secretreview'), line('Secretfilm', 1990, ago(3), '5', review='Secretreview'),
                        line(day=ago(2), rating='1', review='Secretreview')))
    urls = [f"/api/users/{listed['Ana']}/history", f"/api/users/{listed['Ana']}/tidbits?group_id=1", f"/api/users/{listed['Ana']}/profile", '/api/feed?group_id=1',
            '/api/groups/1/home', '/api/groups/1/recap', '/api/groups/1/stats', '/api/groups/1/leaderboard', f'/api/films/{film}?group_id=1', f"/api/users/{listed['Ana']}/compare"]
    for who_ in ('Bo', 'Adm'):
        for url in urls:
            r = client(listed[who_]).get(url)
            told = r.get_data(as_text=True).replace('"title":"Secretfilm"', '', 1) if '/films/' in url else r.get_data(as_text=True)
            assert r.status_code == 200 and 'Secret' not in told, url
    assert client(listed['Bo']).get(f'/api/films/{film}?group_id=1').json['club']['seen'] == []
    [f] = [f for f in client(listed['Bo']).get(urls[0]).json['films'] if f['title'] == 'Heat']
    assert (f['rating'], f['review']) == (4, '') and stub(listed)['rating'] == 1    # the post's stars, not the file's
    edit = f"/api/groups/{listed['slug']}/members/{listed['Ana']}/edit"
    assert 'Secret' not in client(listed['Adm']).get(edit).get_data(as_text=True)
    with app.app_context():                                                         # nor by trying numbers: what they take off is written down by its title
        mine = Stub.query.filter_by(title='Secretfilm', seen_on=ago(3)).one().id
    assert client(listed['Adm']).post(edit, json={'do': 'watch_off', 'stub_id': mine}).status_code == 404


def test_stars_from_a_file_arent_shown_with_a_check_in(channel):
    import second_looks
    import tidbits
    from app import app, db, Group, User
    client(channel['Ana']).post('/api/attendance', json={'showtime_id': channel['VERTIGO'], 'status': 'went'})
    with app.app_context():
        ana = db.session.get(User, channel['Ana'])
        ana.letterboxd_ratings = True
        db.session.commit()
    bring(channel, whole(line('Vertigo', 1958, ago(1), '1')))
    with app.app_context():
        [v] = second_looks.viewings(tidbits.facts(db.session.get(Group, 1)))[channel['Ana'], ('tmdb', 426)]
        assert (v.stars, v.posted, v.open) == (1, False, False)


# ─── Slow and careful ─────────────────────────────────────────────────────────

def test_nobody_waits_while_its_read(club, monkeypatch):
    """Nothing's written until it's all worked out, and never much at a time."""
    import letterboxd
    import letterboxd_export
    from app import app, db
    with app.app_context():
        path = db.engine.url.database
    tried = []

    def someone_else_saves(*a, **k):
        con = sqlite3.connect(path, timeout=0.2)
        con.execute('UPDATE user SET name = name'), con.commit(), con.close()
        tried.append(1)
    for where, name in ((letterboxd_export, 'read'), (letterboxd_export, '_listings'), (letterboxd, 'playing'), (letterboxd_export, '_save')):
        real = getattr(where, name)
        monkeypatch.setattr(where, name, lambda *a, real=real, **k: (someone_else_saves(), real(*a, **k))[1])
    monkeypatch.setattr(letterboxd_export, 'BATCH', 10)
    bring(club, whole(*(line(f'Film {n}', 1990, ago(n)) for n in range(1, 60))))
    assert len(tried) >= 9 and len(rows(club)) == 59


def test_the_clubs_pages_dont_read_ten_years(listed):
    """What the boards don't count isn't even fetched: 15 people's diaries are 75,000 films."""
    from sqlalchemy import event
    from app import Stub
    bring(listed, whole(*(line(f'Old {n}', 1990, FIRST - timedelta(days=1 + n)) for n in range(400)), line(day=ago(2))))
    read = []
    note = lambda target, context: read.append(target.title)
    event.listen(Stub, 'load', note)
    try:
        for page in ('/api/feed?group_id=1', '/api/groups/1/leaderboard', '/api/groups/1/stats', '/api/groups/1/home', '/api/groups/1/recap', '/api/bingo?group_id=1',
                     f"/api/users/{listed['Ana']}/tidbits?group_id=1", '/api/play?group_id=1'):
            assert client(listed['Bo']).get(page).status_code == 200
            assert not [t for t in read if t.startswith('Old')], page
    finally:
        event.remove(Stub, 'load', note)


def test_the_same_film_comes_in_meanwhile(listed, monkeypatch):
    """Filmlinkd posts it between our looking for it and our saving it: still one."""
    from sqlalchemy.exc import IntegrityError
    import letterboxd_export
    from app import db
    real, tried = letterboxd_export._save, []

    def save(work, some):
        if tried:
            return real(work, some)
        tried.append(1)
        con = sqlite3.connect(db.engine.url.database, timeout=1)
        con.execute("INSERT INTO stub (user_id, title, title_key, year, seen_on, logged_on, source, place) VALUES (?, 'Heat', 'heat', 1995, ?, ?, 'post', 'home')",
                    (listed['Ana'], ago(1).isoformat(), ago(1).isoformat()))
        con.commit(), con.close()
        raise IntegrityError('INSERT INTO stub', {}, Exception('there is one already'))
    monkeypatch.setattr(letterboxd_export, '_save', save)
    bring(listed, whole(line(day=ago(1), rating='2')))
    assert heat(listed) == [1] and len(rows(listed)) == 1


def test_two_files_at_once(club, monkeypatch):
    import letterboxd_export
    real, second = letterboxd_export._keep, []

    def keep(user, export_):
        if not second:
            second.append(send(club, whole(line(day=ago(1)))))
        return real(user, export_)
    monkeypatch.setattr(letterboxd_export, '_keep', keep)
    bring(club, whole(line(day=ago(1))))
    assert second[0].status_code == 409 and len(rows(club)) == 1
    bring(club, whole(line(day=ago(1))))                                            # …and it's let go of afterwards


def test_it_lets_go_when_it_goes_wrong(club, monkeypatch):
    import letterboxd_export
    from app import app, BotSetting
    monkeypatch.setattr(letterboxd_export, '_listings', lambda: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        send(club, whole(line(day=ago(1))))
    monkeypatch.undo()
    with app.app_context():
        assert not BotSetting.query.filter(BotSetting.key.like('letterboxd_export%')).count()


def test_only_so_often(club, monkeypatch):
    import letterboxd_export
    monkeypatch.setattr(letterboxd_export, 'AN_HOUR', 2)
    data = whole(line(day=ago(1)))
    assert [send(club, data).status_code for _ in range(3)] == [200, 200, 429]


# ─── The account it's in ──────────────────────────────────────────────────────

def test_two_accounts_become_one(listed):
    """Somebody who only had Discord brings theirs in, then makes a site account."""
    import accounts
    from app import app, db, User
    post(1, 3)
    bring(listed, whole(line(day=ago(1), rating='4'), *(line(f'Film {n}', 1990, datetime(2015, 1, 1).date() + timedelta(days=n)) for n in range(300)), watched=[line('Jaws', 1975)]), who='Bo')
    with app.app_context():
        accounts.merge(db.session.get(User, listed['Ana']), db.session.get(User, listed['Bo']))
        db.session.commit()
    assert heat(listed) == [1] and stub(listed)['rating'] == 4 and len(rows(listed)) == 302 and take_out(listed)['diary'] == 0
    assert heat(listed) == [1] and stub(listed)['rating'] == 3


def test_when_both_had_brought_one_in_the_kept_ones_stays(listed):
    import accounts
    from app import app, db, Stub, User
    bring(listed, whole(line(day=ago(1)))), bring(listed, whole(line(day=ago(1)), line('Ran', 1985, ago(3))), who='Bo')
    with app.app_context():
        accounts.merge(db.session.get(User, listed['Ana']), db.session.get(User, listed['Bo']))
        db.session.commit()
        assert Stub.query.filter_by(user_id=listed['Ana']).count() == 1
    assert [r[0] for r in rows(listed)] == ['Heat']


def test_an_account_that_goes_takes_it(listed):
    import accounts
    from app import app, db, LetterboxdPast, Stub, User
    bring(listed, whole(line(day=ago(1)), watched=[line('Jaws', 1975)]))
    with app.app_context():
        accounts.delete_account(db.session.get(User, listed['Ana']))
        db.session.commit()
        assert LetterboxdPast.query.count() == 0 and Stub.query.count() == 0


def test_a_guest_makes_an_account_first(club):
    from app import app, db, User
    with app.app_context():
        g = User(name='Guest', is_guest=True, is_active=True)
        db.session.add(g)
        db.session.commit()
        club['Guest'] = g.id
    r = send(club, whole(line(day=ago(1))), who='Guest')
    assert r.status_code == 403 and 'account' in r.json['error']


def test_somebody_in_no_club_only_brings_a_watchlist(club):
    from app import app, db, LetterboxdPast, Stub, User, LetterboxdWatch
    with app.app_context():
        u = User(name='Stranger', email='s@x.test', is_active=True)
        db.session.add(u)
        db.session.commit()
        club['Stranger'] = u.id
    r = send(club, whole(line(day=ago(1))), who='Stranger')
    assert r.status_code == 403 and "once you're in a club" in r.json['error']
    r = send(club, whole(line(day=ago(1)), watchlist=[line('Stalker', 1979)]), who='Stranger')
    assert r.status_code == 200 and not r.json['history']['on']
    with app.app_context():
        mine = lambda model: model.query.filter_by(user_id=club['Stranger']).count()
        assert (mine(LetterboxdWatch), mine(LetterboxdPast), mine(Stub)) == (1, 0, 0)


def test_one_file_is_read_at_a_time(club):
    from app import app, db, BotSetting
    import letterboxd_export
    with app.app_context():
        with letterboxd_export._one_at_a_time():                                    # (somebody else's)
            r = send(club, whole(line(day=ago(1))))
            assert r.status_code == 409 and 'another file' in r.json['error']
        assert BotSetting.query.filter_by(key='letterboxd_export').count() == 0
    bring(club, whole(line(day=ago(1))))


def test_what_they_liked_by_itself_isnt_a_watchlist(club):
    from app import app, LetterboxdWatch
    bring(club, whole(watchlist=[line('Stalker', 1979)]))
    assert send(club, table('likes', [line('Heat', 1995)]), name='films.csv').status_code == 400
    with app.app_context():
        assert [w.title for w in LetterboxdWatch.query.filter_by(user_id=club['Ana'])] == ['Stalker']


def test_a_wrong_diary_leaves_nothing_on_their_own_file(channel):
    """An admin connected somebody else's, with two of the same films in it, and one of them on another day."""
    from app import app, Stub
    def now():
        with app.app_context():
            return sorted((s.title, s.seen_on, s.logged_on, s.source, s.rating, s.place, s.club_id) for s in Stub.query.filter_by(user_id=channel['Bo'])), earned(channel, 'Bo')
    bring(channel, whole(line('Home Alone', 1990, ago(1), '2'), line('Vertigo', 1958, ago(3), '1'), line('Ran', 1985, ago(3))), who='Bo')
    before = now()
    assert client(channel['Adm']).post(f"/api/groups/{channel['slug']}/members/{channel['Bo']}/edit", json={'do': 'letterboxd', 'username': 'bo'}).status_code == 200
    assert now() != before
    assert client(channel['Bo']).post('/api/me/letterboxd/owner', json={'mine': False}).status_code == 200
    assert now() == before
    take_out(channel, 'Bo')
    assert now() == ([], (0, 0))


# ─── From Discord ─────────────────────────────────────────────────────────────

def dm(did, method='post', **data):
    return getattr(client(), method)('/api/internal/letterboxd/export', headers=H, json={'discord_user_id': did, 'discord_name': 'Someone', 'create': '0', **data})


@pytest.fixture
def at_discord(monkeypatch):
    """What Discord has at an address: `at_discord[url] = bytes`."""
    import photos
    files = {}
    monkeypatch.setattr(photos, 'fetch', lambda url: files.get(url))
    return files


def test_the_bot_passes_one_on(channel, at_discord):
    from app import app, db, DiscordServerMember, GroupMembership, User
    at_discord['https://cdn.discordapp.com/x.zip'] = whole(line(day=ago(1)), watchlist=[line('Stalker', 1979)])
    sent = lambda did: dm(did, url='https://cdn.discordapp.com/x.zip', name='x.zip')
    r = sent(DISCORD['Ana'])
    assert r.status_code == 200 and r.json['said'][0].startswith('1 film in your diary') and [t for t, _ in viewings(channel)].count('Heat') == 1
    gone = dm(DISCORD['Ana'], 'delete').json
    assert not gone['history']['on'] and not gone['watchlist']['on'] and 'Heat' not in [t for t, _ in viewings(channel)]
    assert 'open that file' in dm(DISCORD['Ana'], url='https://evil.test/x.zip').json['error']
    r = sent('999')
    assert r.status_code == 403 and r.json['code'] == 'no_club'                     # nobody here: the file isn't even fetched
    with app.app_context():
        db.session.add(DiscordServerMember(guild_id='900', discord_user_id='999'))
        db.session.commit()
    assert sent('999').status_code == 200                                           # in the club's server, and never used the bot
    with app.app_context():
        new = User.query.filter_by(discord_user_id='999').one()
        assert new.name == 'Someone' and GroupMembership.query.filter_by(user_id=new.id, group_id=1, status='active').count() == 1
        GroupMembership.query.filter_by(user_id=new.id).update({'status': 'removed', 'removed_at': datetime.utcnow()})
        db.session.commit()
    assert sent('999').json['code'] == 'no_club'                                    # taken out of the club since: this isn't a way back in
