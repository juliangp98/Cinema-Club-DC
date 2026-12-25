"""One viewing is one watch, whichever way we hear of it and in whatever order: their Letterboxd feed, Filmlinkd's post,
what they type, a photo, a tap, a check-in. And what they say about it is their feed's first; the rest fills in what that doesn't say."""
from datetime import datetime, timedelta
from itertools import permutations

import pytest

from helpers import client
from letterboxd_club import (AGAIN, HALF, LIKED, STAR, TODAY, ago, attendance, channel, club, filmlinkd, message_id, showing)  # noqa: F401 — fixtures
from test_stubs import IDS, bot, earned, fix, mid, read_diary, tap, who


def entry(guid, day, title='Heat', year=1995, tmdb=949, **more):
    return {'guid': guid, 'title': title, 'year': year, 'tmdb': tmdb, 'day': ago(day), **more}


@pytest.fixture
def diary(channel, monkeypatch):
    """`diary(entries…)`: what Ana's feed has from now on, and it's read."""
    def read(*entries, **choices):
        monkeypatch.setattr('letterboxd_club.DIARY', list(entries))
        read_diary(channel, **choices)
    return read


def post(day, stars=4, n=None, title='Heat', year=1995, review='', marks=None, name='ana'):
    """Filmlinkd posts it (the same message, for the same `n`)."""
    n = n or f'post {title} {day} {stars}'
    r = bot().post('/api/internal/stubs/post', json={'group_id': 1, 'guild_id': '900', 'message_id': mid(n), 'embed': filmlinkd(
        title, year, day=ago(day), review=review, marks=marks or STAR * int(stars) + HALF * (stars % 1 > 0), who=name)})
    assert r.status_code == 200, r.data
    return r.json['facts']


def types(text, n=None, name='Ana', days=0):
    m = IDS.setdefault(n or text, message_id(len(IDS) + 1, days=days))
    return bot().post('/api/internal/stubs/message', json={**who(name), 'message_id': m, 'text': text}).json['facts']


def viewings(c, name='Ana', group_id=1):
    """Every time they saw a film, as the club counts it: [(title, days ago)], the latest first."""
    import club_stats
    from app import app, db, Group, Showtime
    with app.app_context():
        seen = club_stats.watched(db.session.get(Group, group_id), [c[name]], None, __import__('places').now_in() + timedelta(days=2))[c[name]]
        return sorted(((s.movie.title.title() if isinstance(s, Showtime) else s.title, (TODAY - s.start_time.date()).days) for s in seen), key=lambda x: x[1])


def heat(c, name='Ana'):
    return [day for title, day in viewings(c, name) if title == 'Heat']


def stub(c, title='Heat', name='Ana'):
    """What their page says of it, to them: {rating, liked, rewatch, review}."""
    rows = [f for f in client(c[name]).get(f'/api/users/{c[name]}/history').json['films'] if f['title'] == title]
    return {k: rows[0][k] for k in ('rating', 'liked', 'rewatch', 'review')} if rows else None


# ─── One day, however many of them say so ─────────────────────────────────────

@pytest.fixture
def listed(channel):
    """Heat is in our listings (so typing its name is enough), and wasn't on lately."""
    from app import app, db, Movie
    with app.app_context():
        db.session.add(Movie(title='Heat', release_year='1995', tmdb_id=949))
        db.session.commit()
    return channel


YESTERDAY = lambda: 'tonight' if datetime.now().hour < 5 else 'yesterday'     # in the small hours, "yesterday" is the day before (typed.when)
STEPS = {'feed': lambda d: d(entry(1, 1, rating='3.0')), 'post': lambda d: post(1, 4.5), 'typed': lambda d: types(f'saw Heat {YESTERDAY()}'),
         'site': lambda d: None}


@pytest.mark.parametrize('order', [o for n in (2, 3) for o in permutations(('feed', 'post', 'typed'), n)], ids='-'.join)
def test_one_day_is_one_viewing_in_any_order(listed, diary, order):
    diary()
    for step in order:
        STEPS[step](diary)
    assert heat(listed) == [1]
    assert stub(listed)['rating'] == (3 if 'feed' in order else 4.5)              # the feed's word, whenever it came


def test_twice_from_each_is_still_one(listed, diary):
    for _ in range(2):
        diary(entry(1, 1)), post(1, n='a'), post(1, 5, n='b'), types('saw Heat yesterday'), types('watched Heat last night', n='again')
    assert heat(listed) == [1] and earned(listed) == (0, 2)


@pytest.mark.parametrize('order', [('typed', 'feed'), ('feed', 'typed')], ids='-'.join)
def test_typed_the_day_after(listed, diary, order):
    """"saw Heat", with no day, is down for the day they said it, until their diary has the day."""
    diary()
    for step in order:
        types('saw Heat') if step == 'typed' else diary(entry(1, 1))
    assert heat(listed) == [1]
    diary(entry(1, 1), entry(2, 0, rewatch='Yes'))                                 # …which leaves today free for seeing it again
    assert heat(listed) == [0, 1]


def test_a_rewatch_the_next_day_is_two(listed, diary):
    diary(entry(1, 2)), diary(entry(1, 2), entry(2, 1, rewatch='Yes'))
    assert heat(listed) == [1, 2]
    post(2, 3), post(1, 4)
    assert heat(listed) == [1, 2]
    post(4, 3, name='bo'), post(3, 4, name='bo')                                   # Bo has only the posts (his name's on them), and what he types
    assert [d for d in heat(listed, 'Bo') if d > 2] == [3, 4]


def test_the_diary_has_both_days_of_one_we_had_moved(listed, diary):
    post(1, 4)
    assert bot().post('/api/internal/stubs/fix', json={**who('Ana'), 'message_id': mid('post Heat 1 4'), 'where': 'home', 'seen_on': ago(2).isoformat()}).status_code == 200
    diary(entry(1, 1))
    assert heat(listed) == [2]                                                     # she'd said it was the day before: that stays
    diary(entry(1, 1), entry(2, 2))
    assert heat(listed) == [1, 2]                                                  # her diary has it on both


def test_twice_in_one_day_is_one(listed, diary):
    diary(entry(1, 1, rating='3.0'), entry(2, 1, rating='4.0', rewatch='Yes'))
    assert heat(listed) == [1] and stub(listed)['rating'] == 4                     # the later of the two
    diary(entry(1, 1, rating='3.0'), entry(2, 3, rating='4.0', rewatch='Yes'))
    assert heat(listed) == [1, 3] and stub(listed)['rating'] == 3                  # one of them was another day: two


def test_two_people_are_two(listed, diary):
    diary(entry(1, 1)), post(1, 4), post(1, 2, name='bo'), tap('Bo', 'theatre', n='post Heat 1 4')
    assert heat(listed) == [1] and heat(listed, 'Bo').count(1) == 1


def test_a_tap_then_their_diary(listed, diary):
    """"I was there too" is on the poster's day; whoever tapped logs their own."""
    post(1, 2, name='bo')
    bot().post('/api/internal/stubs/fix', json={**who('Bo'), 'message_id': mid('post Heat 1 2'), 'where': 'theatre', 'theatre': 'The Senator'})
    tap('Ana', n='post Heat 1 2')
    assert heat(listed) == [1]
    diary(entry(1, 2))
    assert heat(listed) == [2] and earned(listed) == (5, 0)
    tap('Ana', on=False, n='post Heat 1 2')
    assert heat(listed) == [2]                                                     # it's in her diary, tap or no tap


def test_a_remake_is_another_film(listed, diary):
    diary(entry(1, 1, title='Suspiria', year=1977, tmdb=11906), entry(2, 3, title='Suspiria', year=2018, tmdb=361292))
    assert [d for t, d in viewings(listed) if t == 'Suspiria'] == [1, 3]
    post(4, 4, title='Suspiria', year=1977)                                        # the day before the other one: still not that one
    assert [d for t, d in viewings(listed) if t == 'Suspiria'] == [1, 3, 4]


# ─── Midnight, and our own screenings ─────────────────────────────────────────

@pytest.mark.parametrize('starts, logged', [((2, 23), 2), ((2, 23), 1), ((1, 0), 1), ((1, 0), 2)],
                         ids=['before midnight, that day', 'before midnight, the day after', 'after midnight, that day', 'after midnight, the evening before'])
@pytest.mark.parametrize('order', [('feed', 'check in'), ('check in', 'feed'), ('check in', 'post'), ('post', 'check in')], ids='-'.join)
def test_either_side_of_midnight(channel, diary, starts, logged, order):
    diary()
    sid = showing('HEAT', 1995, days=starts[0], hour=starts[1], tmdb=949)
    for step in order:
        if step == 'check in':
            assert client(channel['Ana']).post('/api/attendance', json={'showtime_id': sid, 'status': 'went'}).status_code == 200
        else:
            diary(entry(1, logged)) if step == 'feed' else post(logged)
    assert heat(channel) == [starts[0]]


def test_a_plan_after_midnight_is_the_one_they_logged(channel, diary):
    from app import app, db, RSVP
    sid = showing('HEAT', 1995, days=1, hour=0, tmdb=949)
    with app.app_context():
        db.session.add(RSVP(user_id=channel['Ana'], showtime_id=sid, group_id=1, status='going'))
        db.session.commit()
    diary(entry(1, 2), letterboxd_checkin='always')
    assert attendance(channel['Ana'], sid) == ('went', 'letterboxd') and heat(channel) == [1]


# ─── They change it on Letterboxd ─────────────────────────────────────────────

def test_what_changes_in_the_feed_changes_here(listed, diary):
    diary(entry(1, 1, kind='watch'))
    assert stub(listed) == {'rating': None, 'liked': False, 'rewatch': False, 'review': ''}
    diary(entry(1, 1, rating='3.0', liked='Yes', rewatch='Yes', review='Loud'))   # (with a review, it has another guid)
    assert stub(listed) == {'rating': 3, 'liked': True, 'rewatch': True, 'review': 'Loud'}
    diary(entry(1, 1, rating='4.5', liked='No', review='Louder'))
    assert stub(listed) == {'rating': 4.5, 'liked': False, 'rewatch': False, 'review': 'Louder'}
    diary(entry(1, 1, kind='watch'))
    assert stub(listed) == {'rating': None, 'liked': False, 'rewatch': False, 'review': ''} and heat(listed) == [1]
    from app import app, LetterboxdEntry
    with app.app_context():
        assert LetterboxdEntry.query.filter_by(user_id=listed['Ana']).count() == 1


def test_one_read_twice_before_is_one(listed, diary):
    """An entry reviewed later was a second one, until it was known to be the same."""
    from app import app, db, LetterboxdEntry
    diary(entry(1, 1, kind='watch'))
    with app.app_context():
        db.session.add(LetterboxdEntry(user_id=listed['Ana'], guid='letterboxd-review-1', watched_on=ago(1), title='Heat', year=1995, review='Loud', status='unmatched'))
        db.session.commit()
    diary(entry(1, 1, review='Loud'))
    with app.app_context():
        assert [(e.guid, e.review) for e in LetterboxdEntry.query.filter_by(user_id=listed['Ana'])] == [('letterboxd-watch-1', 'Loud')]


def test_posts_fill_in_what_the_feed_doesnt_say(listed, diary):
    diary(entry(1, 1))
    post(1, 4, review='Kind of loud', marks=STAR * 4 + AGAIN + LIKED)
    assert stub(listed) == {'rating': 4, 'liked': True, 'rewatch': False, 'review': 'Kind of loud'}      # the feed says it wasn't a rewatch
    diary(entry(1, 1, rating='2.0', review='Too loud'))
    assert stub(listed) == {'rating': 2, 'liked': True, 'rewatch': False, 'review': 'Too loud'}
    post(1, 5, n='another', review='Just right')
    assert stub(listed)['rating'] == 2 and stub(listed)['review'] == 'Too loud'


def test_what_they_take_back_isnt_filled_in_from_before(listed, diary):
    post(1, 4, review='Loud'), diary(entry(1, 1, rating='4.0', review='Loud'))
    diary(entry(1, 1))
    assert stub(listed)['rating'] is None and stub(listed)['review'] == ''
    diary(entry(1, 1, rating='3.5'))
    assert stub(listed)['rating'] == 3.5


def test_spoilers_stay_out(listed, diary):
    post(1, 4, review='He was dead all along')
    assert stub(listed)['review'] == 'He was dead all along'
    diary(entry(1, 1, review='He was dead all along', spoilers=True))
    assert stub(listed)['review'] == ''
    diary(entry(1, 1, review='Quite a twist'))
    assert stub(listed)['review'] == 'Quite a twist'


def test_a_long_review_is_all_there(listed, diary):
    review = 'This year I went back to it. ' * 30
    post(1, 4, review=review[:200].rstrip() + '...')
    assert stub(listed)['review'].endswith('...')
    diary(entry(1, 1, review=review))
    assert not stub(listed)['review'].endswith('...') and len(stub(listed)['review']) == 400


# ─── …the day, too: the same viewing on another one ───────────────────────────

def test_another_day_is_the_same_viewing(listed, diary):
    diary(entry(1, 1, rating='3.0'))
    diary(entry(1, 9, rating='3.0'))
    assert heat(listed) == [9] and earned(listed) == (0, 2)
    diary(entry(1, 9, rating='3.0'))
    assert heat(listed) == [9]


def test_another_day_that_filmlinkd_posted_first(listed, diary):
    diary(entry(1, 3)), post(3, 4)
    post(1, 4)                                                                     # posted again with the new day, before the feed is read
    assert heat(listed) == [1, 3]
    diary(entry(1, 1))
    assert heat(listed) == [1] and stub(listed)['rating'] == 4


def test_another_day_before_we_ever_read_their_diary(listed, diary):
    """Filmlinkd posted it, they put the day right, and only then did anybody connect their Letterboxd."""
    post(5)
    assert heat(listed) == [5]
    diary(entry('a', 3))
    assert heat(listed) == [3]
    post(9, n='another')                                                       # a week before: that's its own
    diary(entry('a', 3), entry('b', 9))
    assert sorted(heat(listed)) == [3, 9]


def test_a_day_they_gave_it_here_stays(listed, diary):
    post(1, 4), diary(entry(1, 1))
    bot().post('/api/internal/stubs/fix', json={**who('Ana'), 'message_id': mid('post Heat 1 4'), 'where': 'theatre', 'theatre': 'The Senator', 'seen_on': ago(4).isoformat()})
    diary(entry(1, 2))
    assert heat(listed) == [4] and earned(listed) == (5, 0)


def test_the_check_in_goes_along(channel, diary):
    from app import app, LetterboxdEntry
    vertigo = lambda day, **more: entry(1, day, title='Vertigo', year=1958, tmdb=426, **more)
    status = lambda: [(e.status, e.showtime_id) for e in LetterboxdEntry.query.filter_by(user_id=channel['Ana'])]
    diary(vertigo(1), letterboxd_checkin='always')
    assert attendance(channel['Ana'], channel['VERTIGO']) == ('went', 'letterboxd')
    diary(vertigo(0))                                                              # logged as the day after: the same screening
    assert attendance(channel['Ana'], channel['VERTIGO']) == ('went', 'letterboxd')
    diary(vertigo(9))
    assert attendance(channel['Ana'], channel['VERTIGO']) is None                  # the diary made it, and it wasn't then
    with app.app_context():
        assert status() == [('unmatched', None)]
    diary(vertigo(1))
    assert attendance(channel['Ana'], channel['VERTIGO']) == ('went', 'letterboxd') and ('Vertigo', 1) in viewings(channel)


def test_a_check_in_of_their_own_stays(channel, diary):
    vertigo = lambda day: entry(1, day, title='Vertigo', year=1958, tmdb=426)
    diary(vertigo(1))
    assert client(channel['Ana']).post('/api/attendance', json={'showtime_id': channel['VERTIGO'], 'status': 'went'}).status_code == 200
    diary(vertigo(9))
    assert [d for t, d in viewings(channel) if t == 'Vertigo'] == [1]              # one viewing: the one she said


def test_did_you_make_it_follows_the_day(channel, diary):
    asked = lambda: {p['title']: p['letterboxd'] for p in client(channel['Ana']).get('/api/attendance/pending').json}['VERTIGO']
    vertigo = lambda day, **more: entry(1, day, title='Vertigo', year=1958, tmdb=426, **more)
    diary(vertigo(1, rating='4.0'))
    assert asked()['rating'] == 4
    diary(vertigo(1, rating='5.0'))
    assert asked()['rating'] == 5
    diary(vertigo(20))
    assert asked() is None
    diary(vertigo(1))
    assert asked() is not None


def test_a_new_rating_leaves_the_rest_alone(channel, diary, monkeypatch):
    """Not asked about again, not looked up again, and still what filled the square."""
    import enrich
    from app import app, LetterboxdEntry
    asked = []
    monkeypatch.setattr(enrich, 'tmdb_details', lambda tid: asked.append(tid) or {'genres': 'crime', 'runtime_minutes': 170})
    client(channel['Ana']).put('/api/me/letterboxd', json={'checkin': 'ask'})
    diary(entry(1, 0))
    with app.app_context():
        before = [(e.details_at, e.genres, e.status, e.created_at) for e in LetterboxdEntry.query.filter_by(user_id=channel['Ana'])]
    diary(entry(1, 0, rating='4.0', review='Loud'))
    with app.app_context():
        assert [(e.details_at, e.genres, e.status, e.created_at) for e in LetterboxdEntry.query.filter_by(user_id=channel['Ana'])] == before
    assert asked == [949]


# ─── What the channel has seen is what was posted ─────────────────────────────

def test_others_see_what_was_posted_not_what_changed_since(listed, diary):
    seen_by_bo = lambda: next(f for f in client(listed['Bo']).get(f"/api/users/{listed['Ana']}/history").json['films'] if f['title'] == 'Heat')
    post(1, 4, review='Loud')
    diary(entry(1, 1, rating='1.0', review='I take it back', liked='Yes'))
    assert stub(listed) == {'rating': 1, 'liked': True, 'rewatch': False, 'review': 'I take it back'}
    f = seen_by_bo()
    assert (f['rating'], f['review'], f['liked']) == (4, 'Loud', False)
    card = next(c for c in client(listed['Bo']).get('/api/feed?group_id=1&type=films').json['cards'])
    assert [(x['rating'], x['review']) for x in card['films'] if x['title'] == 'Heat'] == [(4, 'Loud')]


def test_a_film_they_typed_about_shows_no_stars_of_their_diarys(listed, diary):
    types('saw Heat yesterday')
    diary(entry(1, 1, rating='1.0', review='Awful'))
    f = next(f for f in client(listed['Bo']).get(f"/api/users/{listed['Ana']}/history").json['films'] if f['title'] == 'Heat')
    assert (f['rating'], f['review'], f['link']) == (None, '', None) and stub(listed)['rating'] == 1


def test_a_second_look_the_channel_has_seen(listed, diary):
    """A rating they've changed since it was posted isn't one the channel knows."""
    import second_looks
    import tidbits
    from app import app, db, Group
    post(9, 2), post(1, 4)
    ask = lambda: [[(v.stars, v.posted) for v in vs] for (uid, _), vs in second_looks.viewings(tidbits.facts(db.session.get(Group, 1))).items() if uid == listed['Ana'] and len(vs) == 2]
    with app.app_context():
        assert ask() == [[(2, True), (4, True)]]
    diary(entry(1, 9, rating='2.0'), entry(2, 1, rating='5.0'))
    with app.app_context():
        assert ask() == [[(2, True), (5, False)]]


# ─── Its sources go ───────────────────────────────────────────────────────────

def test_disconnecting_leaves_what_was_posted_as_it_was_posted(listed, diary):
    post(1, 4, review='Loud'), diary(entry(1, 1, rating='1.0', review='Awful'), entry(2, 5, title='Tron', year=1982, tmdb=97))
    client(listed['Ana']).delete('/api/me/letterboxd')
    assert [t for t, _ in viewings(listed)].count('Tron') == 0 and heat(listed) == [1]
    assert stub(listed)['rating'] == 4 and stub(listed)['review'] == 'Loud'


def test_a_post_thats_deleted_leaves_the_diarys(listed, diary):
    post(1, 4, marks=STAR * 4 + LIKED), diary(entry(1, 1, rating='1.0'))
    bot().post('/api/internal/stubs/gone', json={'message_ids': [mid('post Heat 1 4')]})
    assert heat(listed) == [1] and stub(listed) == {'rating': 1, 'liked': False, 'rewatch': False, 'review': ''}
    client(listed['Ana']).delete('/api/me/letterboxd')
    assert heat(listed) == []                                                      # nothing says so anymore


def test_a_day_ahead_of_ours(listed, diary):
    """Their diary can be on tomorrow's date already."""
    post(-1, 4)
    diary(entry(1, -1))
    assert heat(listed) == [-1]
