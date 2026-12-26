"""What the bot says in a club's channel by itself (club_news.py): what's on tonight, and
milestones. Nothing new between 2 and 9 AM."""
import json
from datetime import timedelta

import pytest

from helpers import H, client
from news_club import NOON, c, change, clock, heard as tells, saw, says, shares, show, wants  # noqa: F401 — fixtures


def tick():
    """A check, before the bot asks what's up."""
    import game_posts
    from app import app
    with app.app_context():
        game_posts.tick()


def handed(kind, **asks):
    r = client().get('/api/internal/games/posts', query_string={'group_id': 1, **asks}, headers=H)
    assert r.status_code == 200, r.json
    return [p for p in r.json['posts'] if p['kind'] == kind]


def due(kind):
    """What the bot's handed now, after a check."""
    tick()
    return handed(kind, own=1)


def up(post, message_id='555'):
    assert client().post('/api/internal/games/posted', json={'post_id': post['id'], 'message_id': message_id, 'shown': post.get('shown')}, headers=H).status_code == 200


def lines(post):
    return [(s['title'], *((k, s[k], s[f'{k}_more']) for k in ('going', 'maybe', 'watch') if s[k] or s[f'{k}_more'])) for s in post['shows']]


# ─── Tonight ──────────────────────────────────────────────────────────────────

def test_it_waits_for_something_to_say(c, clock):
    sid = show('THE RED SHOES')
    clock(hour=9)
    assert due('tonight') == []
    clock(hour=17)
    assert due('tonight') == []
    says(c, 'Bo', sid)
    [post] = due('tonight')
    assert lines(post) == [('THE RED SHOES', ('going', [], 1))]


def test_from_nine_in_the_morning_until_two(c, clock):
    says(c, 'Bo', show('THE RED SHOES')), says(c, 'Bo', show('LATE SHOW', day=1, hour=1, minute=45)), says(c, 'Bo', show('GILDA', day=1))
    clock(hour=8, minute=59)
    assert due('tonight') == []
    clock(hour=9, minute=0)
    [post] = due('tonight')
    assert [s['title'] for s in post['shows']] == ['THE RED SHOES', 'LATE SHOW']
    clock(day=1, hour=1, minute=30)                  # after midnight it's still last night's
    [post] = due('tonight')
    assert [s['title'] for s in post['shows']] == ['LATE SHOW']
    clock(day=1, hour=2, minute=0)
    assert handed('tonight', own=1) == [] and due('tonight') == []
    clock(day=1, hour=9, minute=0)
    [post] = due('tonight')
    assert [s['title'] for s in post['shows']] == ['GILDA']


def test_a_bot_back_after_midnight_says_last_nights(c, clock):
    """Not the next evening's, which has all day to go up."""
    says(c, 'Bo', show('GILDA', day=1))
    clock(day=1, hour=0, minute=30)
    assert due('tonight') == []
    says(c, 'Bo', show('LATE SHOW', day=1, hour=1))
    [post] = due('tonight')
    assert [s['title'] for s in post['shows']] == ['LATE SHOW']


def test_who_is_going_and_who_wants_to(c, clock):
    red, eraser = show('THE RED SHOES', format_label='35mm'), show('ERASERHEAD', hour=20, minute=0, theatre='suns')
    show('NOBODY ASKED'), show('TOMORROW', day=1)
    says(c, 'Bo', red), says(c, 'Cy', red, 'maybe'), says(c, 'Vi', red), says(c, 'Ana', eraser, 'not_going')
    tells(c, 'Bo', red), tells(c, 'Vi', red), shares(c, 'Cy', 'rsvp', 'always')
    wants(c, 'Ana', 'ERASERHEAD'), wants(c, 'Bo', 'ERASERHEAD'), wants(c, 'Cy', 'ERASERHEAD', share=False), wants(c, 'Bo', 'THE RED SHOES')
    [post] = due('tonight')
    assert lines(post) == [('THE RED SHOES', ('going', ['Bo'], 1), ('maybe', ['Cy'], 0)), ('ERASERHEAD', ('watch', ['Bo'], 1))]      # Vi isn't in the server; Cy keeps it private; Ana can't go
    assert [(s['open'], s['note'], s['format_label']) for s in post['shows']] == [(True, None, '35mm'), (True, None, None)]
    shares(c, 'Bo', 'rsvp', 'never')
    [post] = due('tonight')
    assert lines(post)[0] == ('THE RED SHOES', ('going', [], 2), ('maybe', ['Cy'], 0))


@pytest.mark.parametrize('choice, told, named', [
    ('ask', None, False), ('ask', {}, True), ('ask', {'channel_id': '4242'}, True),
    ('ask', {'channel_id': '5'}, False),                       # said in another channel, or a thread
    ('ask', {'status': 'pending'}, False), ('ask', {'status': 'removed'}, False), ('ask', {'group_id': 2}, False),
    ('ask', {'sid': 'another'}, False), ('ask', {'who': 'Cy'}, False),
    ('always', None, True), ('never', {}, False)])
@pytest.mark.parametrize('status', ['going', 'maybe'])
def test_only_who_said_so_in_the_channel_is_named(c, clock, choice, told, named, status):
    """Going and Maybe: whoever posted that plan in the club's channel themselves, or always does. Everybody else is counted, and
    a post that's up already goes by the same when it's next changed."""
    from app import app, db, DiscordPost, DiscordServer, SharedRsvp
    red, other = show('THE RED SHOES'), show('GILDA', hour=21)
    says(c, 'Bo', red, status), shares(c, 'Bo', 'rsvp', choice)
    [post] = due('tonight')
    assert lines(post) == [('THE RED SHOES', (status, *((['Bo'], 0) if choice == 'always' else ([], 1))))]
    up(post)
    with app.app_context():
        db.session.add(DiscordServer(guild_id='900', group_id=1, channel_id='4242', home=True))
        if told is not None:
            told = dict(told)
            db.session.add(DiscordPost(group_id=told.pop('group_id', 1), kind='rsvp', user_id=c['Bo'], status=told.pop('status', 'posted'), post_at=NOON,
                                       channel_id=told.pop('channel_id', None),
                                       rsvps=[SharedRsvp(user_id=c[told.pop('who', 'Bo')], showtime_id={'another': other}.get(told.pop('sid', None), red))]))
        db.session.commit()
    says(c, 'Ana', red, status)
    [post] = due('tonight')
    assert post['edit'] == '555' and lines(post) == [('THE RED SHOES', (status, *((['Bo'], 1) if named else ([], 2))))]


def test_a_new_release_on_a_watchlist_is_not_news(c):
    from club_news import FEW_LEFT
    for i in range(FEW_LEFT + 1):
        show('BLOCKBUSTER', hour=13 + i)
    show('LAST CHANCE', hour=14), show('LAST CHANCE', hour=19), show('LAST CHANCE', hour=21), show('FROM LETTERBOXD')
    wants(c, 'Bo', 'BLOCKBUSTER'), wants(c, 'Bo', 'LAST CHANCE'), wants(c, 'Bo', 'FROM LETTERBOXD', source='letterboxd')       # (imported, and they didn't ask to hear about those)
    [post] = due('tonight')
    assert [(s['title'], s['start_time'][11:16]) for s in post['shows']] == [('LAST CHANCE', '19:15')]


def test_the_plans_come_first_when_there_is_a_lot_on(c):
    from club_news import MOST_SHOWS
    for i in range(MOST_SHOWS):
        show(f'WANTED {i}', hour=14)
        wants(c, 'Bo', f'WANTED {i}')
    says(c, 'Cy', show('MIDNIGHT MOVIE', day=1, hour=0, minute=30))
    [post] = due('tonight')
    assert len(post['shows']) == MOST_SHOWS and post['shows'][-1]['title'] == 'MIDNIGHT MOVIE'


def test_later_answers_change_the_same_post(c, clock):
    red = show('THE RED SHOES')
    says(c, 'Bo', red), tells(c, 'Bo', red)
    [post] = due('tonight')
    assert 'edit' not in post
    up(post)
    assert due('tonight') == []                      # it's right as it is
    gilda = show('GILDA', hour=21)
    says(c, 'Cy', gilda, 'maybe')
    [post] = due('tonight')
    assert post['edit'] == '555' and lines(post) == [('THE RED SHOES', ('going', ['Bo'], 0)), ('GILDA', ('maybe', [], 1))]
    up(post)
    says(c, 'Bo', red, 'not_going'), change('is_cancelled', gilda, True)
    [post] = due('tonight')
    assert [(s['title'], s['open'], s['note']) for s in post['shows']] == [('THE RED SHOES', True, None), ('GILDA', False, 'cancelled')]
    up(post)
    clock(hour=19, minute=30)                        # it's started: no more "I'm in"
    [post] = due('tonight')
    assert [s['open'] for s in post['shows']] == [False, False]
    up(post)
    clock(day=1, hour=0)
    assert due('tonight') == []
    says(c, 'Bo', red)
    [post] = due('tonight')                          # still last night's
    up(post, None)                                   # …but someone has deleted it
    says(c, 'Ana', red)
    assert due('tonight') == []
    clock(day=1)
    assert due('tonight') == []


def test_a_bot_that_stopped_before_putting_it_up(c, clock):
    """It goes up when the bot's back, with what's still to come."""
    says(c, 'Bo', show('THE RED SHOES')), says(c, 'Cy', show('GILDA', hour=23))
    tick()
    clock(hour=22)
    [post] = due('tonight')
    assert lines(post) == [('GILDA', ('going', [], 1))]
    clock(hour=23, minute=30)
    assert due('tonight') == []                      # they've all started
    clock(day=1, hour=3)
    assert due('tonight') == []


def test_the_last_showing_and_how_long_it_is(c):
    """By the digest's rule: it's had a few, and its theatre has the weeks after it out without another."""
    for d in range(1, 13):
        for h in (12, 15, 18, 21):
            show('REGULAR', day=d, hour=h)
    for d in (-4, -2):
        show('RAN', day=d), show('HEAT', day=d)
    show('HEAT', day=5)                              # one more after tonight's
    for title, hour in (('RAN', 19), ('HEAT', 20), ('ONE NIGHT', 21)):
        says(c, 'Bo', show(title, hour=hour))
    from app import app, db, Movie
    with app.app_context():
        Movie.query.filter_by(title='RAN').update({'runtime_minutes': 162}), Movie.query.filter_by(title='HEAT').update({'runtime_minutes': 120})
        db.session.commit()
    [post] = due('tonight')
    assert [(s['title'], s['last'], s['minutes']) for s in post['shows']] == [
        ('RAN', True, 162), ('HEAT', False, None), ('ONE NIGHT', False, None)]        # (a 120 nobody's checked isn't a length)


def test_it_isnt_the_last_showing_if_the_schedule_ends_there(c):
    for d in (-4, -2):
        show('RAN', day=d)
    says(c, 'Bo', show('RAN'))
    [post] = due('tonight')
    assert post['shows'][0]['last'] is False


def test_it_hears_which_line_the_night_before_had(c, clock):
    says(c, 'Bo', show('THE RED SHOES')), says(c, 'Bo', show('GILDA', day=1)), says(c, 'Bo', show('LAURA', day=2))
    [post] = due('tonight')
    assert post['said'] is None
    up({**post, 'shown': {**post['shown'], 'line': 'anyone else'}})
    assert due('tonight') == []                      # which line it was doesn't make it out of date
    says(c, 'Cy', post['shows'][0]['showtime_id'])
    [post] = due('tonight')
    assert post['edit'] and post['said'] is None     # its own line isn't the one before
    up({**post, 'shown': {**post['shown'], 'line': None}})
    clock(day=1)
    [post] = due('tonight')
    assert post['said'] is None                      # (last night's had none in the end)
    up({**post, 'shown': {**post['shown'], 'line': 'late'}})
    clock(day=2)
    assert due('tonight')[0]['said'] == 'late'


def test_a_bot_from_before_these_is_not_handed_them(c):
    """It would post them as a bingo win. (The site and the bot aren't updated in the same second.)"""
    says(c, 'Bo', show('THE RED SHOES'))
    assert due('tonight') and handed('tonight') == []


def test_switched_off_it_stays_down_but_what_is_up_stays_right(c, clock):
    path = f"/api/groups/{c['slug']}"
    red = show('THE RED SHOES')
    says(c, 'Bo', red), saw(c, 'Bo', 9)
    tick()
    client(c['Ana']).put(path, json={'tonight_post': False})
    assert due('tonight') == []
    client(c['Ana']).put(path, json={'tonight_post': True})
    [post] = due('tonight')
    up(post)
    client(c['Ana']).put(path, json={'tonight_post': False})
    says(c, 'Bo', red, 'not_going')
    [post] = due('tonight')
    assert post['edit'] == '555' and lines(post) == [('THE RED SHOES',)]
    clock(day=1, hour=3)
    saw(c, 'Bo', day=0)
    assert due('news') == []                         # it waits for the morning
    client(c['Ana']).put(path, json={'milestones_post': False})
    clock(day=1, hour=9)
    assert due('news') == []
    client(c['Ana']).put(path, json={'milestones_post': True})
    assert due('news') == []


# ─── Milestones ───────────────────────────────────────────────────────────────

def news():
    out = []
    for p in due('news'):
        up(p)
        out.append((p['name'], p['n'], p['year']) if p['what'] == 'films' else (p['theatre'], *map(tuple, p['people'])))
    return out


def test_the_tenth_film_of_the_year(c, clock):
    saw(c, 'Bo', 9), saw(c, 'Cy', 30), saw(c, 'Bo', 5, day=-300)       # (last year's)
    assert news() == []                              # what they'd seen already is no news
    assert news() == []
    saw(c, 'Bo')
    assert news() == [('Bo', 10, None)] and news() == []
    saw(c, 'Bo')
    assert news() == []


def the_film(c, who='Bo'):
    [p] = due('news')
    up(p)
    return p.get('film'), p.get('at')


def told(c, who, how, status='posted', theatre=True):
    """The channel has heard about the last screening someone was at: they shared their RSVP, or posted about the film."""
    from app import app, db, Attendance, DiscordPost, SharedRsvp, Stub, StubPost
    import letterboxd
    with app.app_context():
        s = Attendance.query.filter_by(user_id=c[who]).order_by(Attendance.id.desc()).first().showtime
        if how == 'rsvp':
            db.session.add(DiscordPost(group_id=1, kind='rsvp', user_id=c[who], status=status, post_at=s.start_time,
                                       rsvps=[SharedRsvp(user_id=c[who], showtime_id=s.id)]))
        else:
            stub = Stub(user_id=c[who], title=s.movie.title, title_key=letterboxd.clean_title(s.movie.title), seen_on=s.start_time.date(),
                        source='post', theatre_id=s.theatre_id if theatre else None)
            db.session.add(stub)
            db.session.flush()
            db.session.add(StubPost(message_id=f'told-{who}-{s.id}', group_id=1, stub_id=stub.id))
        db.session.commit()


def test_which_film_it_was(c):
    """Only when that's certain, and the channel has heard of it already."""
    everyone = ('Bo', 'Cy', 'Ana')
    for who in everyone:
        saw(c, who, 9, day=-3)
    assert news() == []
    saw(c, 'Bo', theatre='afi', title='PSYCHO')
    told(c, 'Bo', 'rsvp')
    assert the_film(c) == ('PSYCHO 0 -1', 'AFI Silver')
    saw(c, 'Cy')
    assert the_film(c) == (None, None)               # from a diary: it was never posted here
    shares(c, 'Ana', 'rsvp', 'never')
    saw(c, 'Ana', theatre='suns')
    told(c, 'Ana', 'rsvp')
    assert the_film(c) == (None, None)               # Ana's plans stay out of the channel now


@pytest.mark.parametrize('listed', (True, False))
def test_a_tenth_film_they_only_posted_about(c, listed):
    """No screening of ours, so there's a stub, and no poster on it: the one it has here, if we list it."""
    from app import app, db, Movie, Stub, StubPost
    saw(c, 'Bo', 9, day=-3)
    assert news() == []
    with app.app_context():
        if listed:
            db.session.add(Movie(title='Ran', release_year='1985', poster_url='https://posters.test/ran.jpg'))
        db.session.add(s := Stub(user_id=c['Bo'], title='Ran', title_key='ran', year=1985, seen_on=(NOON - timedelta(days=1)).date(), place='home', source='post'))
        db.session.flush()
        db.session.add(StubPost(message_id='ran', group_id=1, stub_id=s.id, username='bo'))
        db.session.commit()
    [p] = due('news')
    assert (p['film'], p['at'], p['poster_url']) == ('Ran', None, 'https://posters.test/ran.jpg' if listed else None)


def test_nor_does_tonight_once_its_up_or_a_games(c, clock, monkeypatch):
    import club_news
    import game_posts
    from app import app, db, GamePost
    clock(hour=17)
    says(c, 'Cy', show('GILDA', hour=21))
    [post] = due('tonight')
    up(post)
    with app.app_context():
        db.session.add(GamePost(group_id=1, kind='bingo_win', ref='nonsense', status='approved', payload_json='{}'))
        db.session.commit()
    saw(c, 'Bo', 9, day=-3)
    tick()
    saw(c, 'Bo')
    monkeypatch.setattr(club_news, '_to_show', lambda *a: 1 / 0)
    assert [p['n'] for p in due('news')] == [10]


def test_a_stat_that_failed_once_gets_another_go(c, clock, monkeypatch):
    import stat_news
    from app import app, db, GamePost
    with app.app_context():
        db.session.add(GamePost(group_id=1, kind='news', ref='stat:2031:weeks:%d:4' % c['Bo'], status='approved',
                                payload_json=json.dumps({'what': 'stat', 'user_id': c['Bo'], 'key': 'weeks', 'year': '2031', 'step': 4, 'films': [], 'day': NOON.date().isoformat()})))
        db.session.commit()
    status = lambda: [p.status for p in GamePost.query.filter(GamePost.ref.like('stat:%'))]
    with monkeypatch.context() as m:
        m.setattr(stat_news, 'told', lambda *a: 1 / 0)
        assert handed('news', own=1) == []
        with app.app_context():
            assert status() == ['approved']
    assert handed('news', own=1) == []                                                 # and one that doesn't stand is over
    with app.app_context():
        assert status() == ['expired']


def test_one_that_cant_be_shown_doesnt_hold_up_the_rest(c, clock, monkeypatch):
    import club_news
    saw(c, 'Bo', 9, day=-3)
    assert news() == []
    saw(c, 'Bo'), says(c, 'Cy', show('GILDA', hour=21))
    monkeypatch.setattr(club_news, '_which_film', lambda *a: 1 / 0)
    clock(hour=17)
    assert due('news') == [] and len(due('tonight')) == 1


@pytest.mark.parametrize('heard, says', [
    ({}, (None, None)),                                                             # a check-in alone is theirs
    ({'how': 'rsvp', 'status': 'pending'}, (None, None)), ({'how': 'rsvp', 'status': 'removed'}, (None, None)),
    ({'how': 'post'}, ('PSYCHO 0 -1', 'AFI Silver')), ({'how': 'post', 'theatre': False}, ('PSYCHO 0 -1', None))])
def test_a_screening_the_channel_may_not_have_heard_of(c, heard, says):
    saw(c, 'Bo', 9, day=-3)
    assert news() == []
    saw(c, 'Bo', theatre='afi', title='PSYCHO')
    if heard:
        told(c, 'Bo', **heard)
    assert the_film(c) == says


def test_which_film_it_was_isnt_guessed(c):
    """One at a theatre and one at home on the same day: nobody knows which came first."""
    saw(c, 'Bo', 8, day=-3)
    assert news() == []
    saw(c, 'Bo'), saw(c, 'Bo', theatre='afi')
    assert the_film(c) == (None, None)


def test_milestones_wait_for_the_morning_and_not_for_long(c, clock):
    saw(c, 'Bo', 9), saw(c, 'Cy', 24)
    assert news() == []
    saw(c, 'Bo'), saw(c, 'Cy')
    clock(day=1, hour=2, minute=0)
    assert news() == []
    clock(day=1, hour=8, minute=59)
    assert news() == []
    clock(day=1, hour=9, minute=0)
    assert news() == [('Bo', 10, None), ('Cy', 25, None)]
    saw(c, 'Cy', 3), saw(c, 'Cy', 3)                 # six at once were read from somewhere, not watched
    assert news() == []
    for n in (34, 37, 40, 43, 46, 49):
        saw(c, 'Cy', 3)
        assert news() == []
    saw(c, 'Cy', day=0)
    clock(day=2, hour=3)
    assert news() == []
    from app import app, db, GamePost
    with app.app_context():
        GamePost.query.filter_by(status='approved', kind='news').one().created_at -= timedelta(hours=25)
        db.session.commit()
    clock(day=2)
    assert news() == []
    with app.app_context():
        assert GamePost.query.filter(GamePost.ref.like('films:%:50')).one().status == 'expired'


def test_milestones_go_out_until_two(c, clock):
    saw(c, 'Bo', 9)
    assert news() == []
    saw(c, 'Bo')
    clock(day=1, hour=1, minute=59)
    assert news() == [('Bo', 10, None)]


def test_nobody_is_named_who_would_rather_not_be(c):
    saw(c, 'Bo', 9), saw(c, 'Cy', 9), saw(c, 'Vi', 9)
    assert news() == []
    shares(c, 'Bo', 'milestones', 'never')
    saw(c, 'Bo'), saw(c, 'Cy'), saw(c, 'Vi')         # Vi isn't in the Discord server
    assert news() == [('Cy', 10, None)]


def test_history_is_never_news(c):
    """Whatever reads old posts or a diary says so, and even one film from there says nothing."""
    import club_news
    from app import app, db, User
    saw(c, 'Bo', 8), saw(c, 'Cy', 9)
    assert news() == []
    saw(c, 'Cy')                                     # watched, before the history came
    with app.app_context():
        with club_news.quietly():
            saw(c, 'Bo', 2)
            assert news() == [('Cy', 10, None)]      # someone else's check, halfway: it leaves the rest alone
        with club_news.quietly(db.session.get(User, c['Cy'])), club_news.quietly():
            saw(c, 'Cy', 15)
        with pytest.raises(ValueError), club_news.quietly():
            saw(c, 'Ana', 10)
            raise ValueError
    assert news() == []
    saw(c, 'Bo', 3)
    assert news() == []
    saw(c, 'Bo', 3), saw(c, 'Cy', 1)
    assert news() == []


def test_two_readers_at_once(c):
    """One person's diary, and the channel's old posts: the first to finish doesn't start the news again for the other."""
    import club_news
    from app import app, db, User
    saw(c, 'Bo', 9), saw(c, 'Cy', 24)
    assert news() == []
    with app.app_context():
        diary, channel = club_news.quietly(db.session.get(User, c['Bo'])), club_news.quietly()
        diary.__enter__(), channel.__enter__()
        diary.__exit__(None, None, None)
        saw(c, 'Cy')
        assert news() == []
        channel.__exit__(None, None, None)
    assert news() == []
    saw(c, 'Bo')
    assert news() == [('Bo', 10, None)]              # and it's back


def test_a_film_from_a_while_ago_is_not_news(c):
    """However it got there: an old post, a diary read again, "I saw it last month"."""
    saw(c, 'Bo', 9, day=-60), saw(c, 'Cy', 9, day=-60), saw(c, 'Ana', 2, theatre='afi', day=-60)
    assert news() == []
    saw(c, 'Bo', day=-3), saw(c, 'Cy', day=-2), saw(c, 'Ana', theatre='afi', day=-30)
    assert news() == [('Cy', 10, None)]
    saw(c, 'Bo', 14, day=-40)
    assert news() == []
    saw(c, 'Bo', day=-40), saw(c, 'Ana', theatre='afi', day=-31)
    assert news() == []                              # their 25th, and hers is the key already


def test_what_an_admin_adds_is_not_news(c):
    from app import app, MemberEdit
    saw(c, 'Bo', 9), saw(c, 'Bo', 2, theatre='afi', day=-2)
    assert news() == []
    path = f"/api/groups/{c['slug']}/members/{c['Bo']}/edit"
    saw(c, 'Bo', 13)
    assert news() == []                              # 24 now, two of them at AFI
    last_night = show('THE RED SHOES', day=-1, theatre='afi')
    assert client(c['Ana']).post(path, json={'do': 'watch', 'showtime_id': last_night}).status_code == 200
    assert news() == []
    assert client(c['Ana']).post(path, json={'do': 'watch_off', 'showtime_id': last_night}).status_code == 200
    assert news() == []
    with app.app_context():
        off = MemberEdit.query.filter_by(kind='watch_off').one().id
    assert client(c['Ana']).post(path, json={'do': 'undo', 'edit_id': off}).status_code == 200
    assert news() == []


def test_a_diary_read_again(c, monkeypatch):
    """Not the first time: the check every few hours."""
    import letterboxd
    from app import app, db, User
    entry = lambda guid, days: {'guid': guid, 'watched_on': (NOON - timedelta(days=days)).date(), 'title': f'Film {guid}', 'year': 1950,
                                'tmdb_id': None, 'rating': None, 'rewatch': False, 'link': 'x'}
    saw(c, 'Bo', 9, day=-100)
    with app.app_context():
        u = db.session.get(User, c['Bo'])
        u.letterboxd_username, u.letterboxd_sync, u.letterboxd_checkin = 'bo', True, 'always'
        db.session.commit()
    assert news() == []

    def reads(*entries):
        monkeypatch.setattr(letterboxd, 'fetch', lambda name: (list(entries), None))
        with app.app_context():
            letterboxd.sync(db.session.get(User, c['Bo']))
        return news()
    assert reads(entry('a', 80)) == []
    assert reads(entry('a', 80), entry('b', 1)) == []        # their 11th
    saw(c, 'Bo', 13, day=-50)
    assert news() == []
    assert reads(entry('a', 80), entry('b', 1), entry('c', 0)) == [('Bo', 25, None)]


def test_a_server_that_is_not_connected_for_a_while(c, monkeypatch):
    import app as A
    saw(c, 'Bo', 9)
    assert news() == []
    home = A.HOME_GROUP_ID
    monkeypatch.setattr(A, 'HOME_GROUP_ID', 99)
    saw(c, 'Bo')
    tick()
    monkeypatch.setattr(A, 'HOME_GROUP_ID', home)
    assert news() == []


def test_two_accounts_that_were_one_person(c, clock):
    """What was said about the one that's gone isn't said again about the other, and the key stays theirs."""
    import accounts
    from app import app, db, BotSetting, GamePost, User
    saw(c, 'Bo', 8), saw(c, 'Bo', 3, theatre='afi')
    saw(c, 'Cy', 1)
    assert news() == []
    saw(c, 'Bo', theatre='suns', title='X'), saw(c, 'Bo', 12)
    assert news() == []
    clock(day=1, hour=3)
    saw(c, 'Bo', theatre='suns', title='Y'), saw(c, 'Bo', theatre='suns', title='Z')        # their 25th, and the key to Suns
    assert news() == []
    with app.app_context():
        said = {p.ref for p in GamePost.query.filter_by(kind='news')}
        accounts.merge(db.session.get(User, c['Vi']), db.session.get(User, c['Bo']))
        db.session.commit()
        assert {p.ref for p in GamePost.query.filter_by(kind='news')} == {r.replace(f":{c['Bo']}:", f":{c['Vi']}:") for r in said} and said
        kept = json.loads(db.session.get(BotSetting, 'news:1').value)
        assert set(kept['keys'].values()) == {c['Vi']} and str(c['Bo']) not in kept['films']
    clock(day=1, hour=9)
    assert {n[0] for n in news()} == {'Vi', 'Suns'}
    assert news() == []


def test_a_reader_that_died_halfway(c, monkeypatch):
    import club_news
    from app import app
    saw(c, 'Bo', 9)
    assert news() == []
    with app.app_context():
        reading = club_news.quietly()
        reading.__enter__()                          # …and never comes back
        saw(c, 'Bo')
    assert news() == []
    monkeypatch.setattr(club_news, 'HOLD', timedelta(0))
    assert news() == []                              # nobody knows what was history by now
    saw(c, 'Bo', 3)
    assert news() == []


def test_off_and_on_again(c):
    path = f"/api/groups/{c['slug']}"
    saw(c, 'Bo', 9)
    assert news() == []
    assert client(c['Ana']).put(path, json={'milestones_post': False}).status_code == 200
    saw(c, 'Bo')
    assert news() == []
    assert client(c['Ana']).put(path, json={'milestones_post': True}).json['milestones_post'] is True
    assert news() == []


def test_the_key_to_a_theatre(c):
    saw(c, 'Bo', 2, theatre='afi'), saw(c, 'Ana', 1, theatre='afi')
    assert news() == []
    saw(c, 'Bo', theatre='afi', day=-2)
    assert news() == [('AFI Silver', ('Bo', 3), ('Ana', 1))]
    saw(c, 'Ana', 2, theatre='afi', day=-2)
    assert news() == []                              # as many as Bo: it stays put
    saw(c, 'Ana', theatre='afi', title='LATER')
    assert news() == [('AFI Silver', ('Ana', 4), ('Bo', 3))]
    saw(c, 'Cy', 2, theatre='suns')
    assert news() == []
    shares(c, 'Ana', 'milestones', 'never')
    saw(c, 'Bo', 2, theatre='afi', title='LATER')
    assert news() == [('AFI Silver', ('Bo', 5))]


def test_the_first_key_of_the_year(c):
    saw(c, 'Bo', 2, theatre='afi'), saw(c, 'Cy', 2, theatre='suns')
    assert news() == []
    saw(c, 'Bo', theatre='afi', day=-2)
    [post] = due('news')
    assert post['first'] is True
    up(post)
    saw(c, 'Cy', theatre='suns', day=-2)
    [post] = due('news')
    assert post['theatre'] == 'Suns' and post['first'] is False
    up(post)


def test_two_keys_at_once_and_neither_is_the_first(c):
    saw(c, 'Bo', 2, theatre='afi'), saw(c, 'Cy', 2, theatre='suns')
    assert news() == []
    saw(c, 'Bo', theatre='afi', day=-2), saw(c, 'Cy', theatre='suns', day=-2)
    assert [p['first'] for p in due('news')] == [False, False]


def test_a_plan_counts_once_the_film_is_over(c, clock):
    saw(c, 'Bo', 9)
    assert news() == []
    says(c, 'Bo', show('THE RED SHOES', hour=19))
    clock(hour=20)
    assert news() == []
    clock(hour=22, minute=30)
    assert news() == [('Bo', 10, None)]


def test_a_new_year_starts_from_nothing(c, clock):
    clock(day=196, hour=9)                           # December 31
    saw(c, 'Bo', 9, day=190)
    assert news() == []
    saw(c, 'Bo', day=195)
    clock(day=196, hour=22, minute=55)
    from app import app
    import game_posts
    with app.app_context():
        game_posts.tick()
    clock(day=197, hour=9)
    assert news() == [('Bo', 10, 2031)]              # said on New Year's Day, about last year
    saw(c, 'Bo', 2, day=197)
    clock(day=197, hour=20)
    assert news() == []


def test_two_checks_at_once(c, monkeypatch):
    import club_news
    from app import app, db, GamePost, Group
    saw(c, 'Bo', 9)
    assert news() == []
    saw(c, 'Bo')
    counts, inside = club_news._counts, []

    def while_another_looks(group, at, *since):
        out = counts(group, at, *since)
        if not inside:
            inside.append(1)
            club_news.look(group)
            db.session.commit()
        return out
    monkeypatch.setattr(club_news, '_counts', while_another_looks)
    with app.app_context():
        club_news.look(db.session.get(Group, 1))
        db.session.commit()
        assert GamePost.query.filter_by(kind='news').count() == 1


def test_older_posts_and_diaries_are_read_quietly(c, monkeypatch):
    """The real ways history comes in."""
    import club_news
    from app import app, db, DiscordServer, User
    seen = []

    def quietly(user=None):
        seen.append(user and user.name)
        return was(user)
    was = club_news.quietly
    monkeypatch.setattr(club_news, 'quietly', quietly)
    with app.app_context():
        DiscordServer.query.filter_by(group_id=1).delete()
        db.session.add(DiscordServer(guild_id='900', group_id=1))
        db.session.commit()
    me = {'group_id': 1, 'guild_id': '900', 'channel_id': '78'}
    for path, batch in (('history', {'posts': [{'message_id': '1', 'embed': {}}]}), ('older', {'what': 'typed', 'messages': [{'message_id': '1', 'text': 'hm'}]})):
        assert client().post(f'/api/internal/stubs/{path}', json={**me, **batch}, headers=H).status_code == 200
    assert seen == [None, None]
    client().post('/api/internal/stubs/history', json=me, headers=H)          # (only asking where it got to)
    import letterboxd
    monkeypatch.setattr(letterboxd, 'fetch', lambda name: ([], None))
    with app.app_context():
        letterboxd.connect(db.session.get(User, c['Bo']), 'bo')
    assert seen == [None, None, 'Bo']


# ─── A club comes and goes ───────────────────────────────────────────────────────

def test_a_new_club_starts_with_all_of_it_off_and_leaves_nothing_behind(c):
    import references
    from app import app, db, BotSetting, Group
    with app.app_context():
        g = Group(name='New', slug='new', city='dc')
        db.session.add(g)
        db.session.commit()
        assert {g.to_dict()[k] for k in ('tonight_post', 'milestones_post', 'stats_post', 'recap_post')} == {False}
        for key in ('news:{}', 'stubs_older_typed:{}:78'):
            db.session.add(BotSetting(key=key.format(g.id), value=json.dumps({})))
        db.session.commit()
        gid = g.id
        references.delete_club(g)
        db.session.commit()
        assert not [r.key for r in BotSetting.query if f':{gid}' in r.key]
