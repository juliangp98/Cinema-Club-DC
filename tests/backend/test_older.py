"""What people posted in the channel before the bot counted it (stubs.read_older): read back
from the newest, silently, and only as fast as the day's AI allows."""
from datetime import timedelta

import pytest

from letterboxd_club import DISCORD, TODAY, attendance, channel, club, filmlinkd, message_id, showing  # noqa: F401 — fixtures
from test_photos import URL, camera, ticket  # noqa: F401 — fixtures
from test_pictures import jpeg
from test_stubs import bot, earned, films, fix, mid, post, who


def older(*messages, what='typed', upto=None, ch='78'):
    r = bot().post('/api/internal/stubs/older', json={'group_id': 1, 'guild_id': '900', 'channel_id': ch, 'what': what, 'messages': list(messages), 'upto': upto})
    assert r.status_code == 200, r.json
    return r.json


def said(text, days, name='Bo', n=1, **more):
    return {**who(name), 'message_id': message_id(n, days=days), 'text': text, **more}


@pytest.fixture
def asked(camera, monkeypatch):
    """The messages the AI was asked about; it knows only Stalker."""
    out = []

    def chat(messages, **kw):
        out.append(messages[-1]['content'])
        return '{"title": "Stalker", "year": 1979}' if 'Stalker' in out[-1] else '{"title": null}'
    camera.chat = chat
    camera.tmdb = {'stalker': {'title': 'Stalker', 'year': 1979, 'tmdb_id': 1398}}
    return out


def test_what_they_typed_before(channel):
    from app import app, Stub, StubPost
    showing('HEAT', 1995, days=60)
    assert older() == {'before': None, 'more': True, 'looked': 0}
    m = said('watched Heat at home', 50)
    r = older(said('who has the popcorn', 49), m, upto=m['message_id'])
    assert r == {'before': m['message_id'], 'more': True, 'looked': 0} and older() == r
    assert films(channel, of='Bo') == [('HEAT', 'home')] and earned(channel, 'Bo') == (0, 2)
    with app.app_context():
        row, s = StubPost.query.one(), Stub.query.one()
        assert row.message_id == m['message_id'] and s.seen_on == TODAY - timedelta(days=50) and (TODAY - s.created_at.date()).days >= 49      # no news in the feed
    assert older(upto='0') == {'before': '0', 'more': False, 'looked': 0} and older(ch='79')['before'] is None
    older(m)
    assert len(films(channel, of='Bo')) == 1                                                                 # once


def test_a_screening_of_ours_back_then(channel):
    sid = showing('HEAT', 1995, days=30)
    older(said('saw Heat at AFI last night', 29))
    assert attendance(channel['Bo'], sid) == ('went', 'message')


def test_said_again_days_later(channel):
    """Their diary has it, and then "saw Heat" with no day: one viewing."""
    showing('HEAT', 1995, days=60)
    post(title='Heat', year=1995, day=TODAY - timedelta(days=40))
    older(said('saw Heat. what a movie', 36, 'Ana'))
    assert films(channel) == [('Heat', 'home')]
    older(said('watched Heat at home', 10, 'Ana', n=2))
    assert len(films(channel)) == 2


@pytest.mark.parametrize('text, more', [('saw Heat', 0), ('watched Heat at home', 0), ('saw Heat at the Senator', 1), ('watched Heat again', 1), ('rewatched Heat at home', 1)])
def test_which_time_was_that(channel, text, more):
    """At home four days ago; then this, with no day in it."""
    showing('HEAT', 1995, days=60)
    post(title='Heat', year=1995, day=TODAY - timedelta(days=4))
    bot().post('/api/internal/stubs/message', json=said(text, 0, 'Ana', n=2))
    assert len(films(channel)) == 1 + more


def test_taken_off_stays_off(channel):
    showing('HEAT', 1995, days=60)
    post(title='Heat', year=1995, day=TODAY - timedelta(days=40))
    assert fix(where='off').status_code == 200
    older(said('watched Heat at home last night', 39, 'Ana'))
    assert films(channel) == []


DATED, UNDATED = 'watched Heat at home last night', 'saw Heat. what a movie'


@pytest.mark.parametrize('first, then, viewings', [
    ((DATED, 40), (UNDATED, 36), 1), (('watched Heat', 40), (UNDATED, 36), 1), ((DATED, 40), ('saw Heat last night', 36), 2),
    ((DATED, 40), ('watched Heat again', 36), 2), ((DATED, 40), ('saw Heat at the Senator', 36), 2), ((DATED, 40), (UNDATED, 30), 2)])
def test_the_same_viewing_whichever_is_read_first(channel, first, then, viewings):
    """They're read from the newest back, and it comes to what it would have the other way round."""
    showing('HEAT', 1995, days=60)
    a, b = said(first[0], first[1], 'Bo'), said(then[0], then[1], 'Bo', n=2)
    older(b, a)
    older({**a, **who('Ana'), 'message_id': message_id(3, days=first[1])})
    older({**b, **who('Ana'), 'message_id': message_id(4, days=then[1])})
    assert len(films(channel, of='Bo')) == len(films(channel)) == viewings
    out = 5 * ('Senator' in then[0])
    assert earned(channel, 'Bo') == earned(channel) == (out, 2 * (viewings - bool(out)))


def test_one_they_typed_today_was_that_time(channel):
    """The last thing they typed is counted at once; then the older pass finds when that was."""
    from app import app, Stub, StubPost
    showing('HEAT', 1995, days=60)
    assert bot().post('/api/internal/stubs/message', json=said(UNDATED, 0, n=2)).json['facts']
    older(said(DATED, 3))
    with app.app_context():
        s = Stub.query.one()
        assert s.seen_on == TODAY - timedelta(days=4) and s.place == 'home' and StubPost.query.filter_by(stub_id=s.id).count() == 2


def test_the_right_showing_of_two(channel):
    """"Saw Heat at AFI" was put down as its last showing; an older message says it was the one before."""
    first, last = showing('HEAT', 1995, days=9), showing('HEAT', 1995, days=5)
    older(said('saw Heat at AFI', 4, n=2))
    assert attendance(channel['Bo'], last) == ('went', 'message')
    older(said('saw Heat at AFI last night', 8))
    assert attendance(channel['Bo'], first) == ('went', 'message') and not attendance(channel['Bo'], last)
    assert earned(channel, 'Bo')[0] == 5


def test_a_check_in_of_their_own_stays(channel):
    from helpers import client
    showing('HEAT', 1995, days=9)
    sid = showing('HEAT', 1995, days=5)
    client(channel['Bo']).post('/api/attendance', json={'showtime_id': sid, 'status': 'went'})
    older(said(UNDATED, 4, n=2), said('saw Heat at AFI last night', 8))
    assert attendance(channel['Bo'], sid)[0] == 'went' and earned(channel, 'Bo')[0] == 10


def test_taken_off_and_mentioned_later(channel):
    """Neither the mention after it nor the one before brings it back."""
    showing('HEAT', 1995, days=60)
    post(title='Heat', year=1995, day=TODAY - timedelta(days=40))
    assert fix(where='off').status_code == 200
    older(said(UNDATED, 36, 'Ana', n=2), said('watched Heat', 41, 'Ana', n=3))
    assert films(channel) == []


def test_taken_off_the_later_mention(channel):
    from app import app, db, Stub
    showing('HEAT', 1995, days=60)
    older(said(UNDATED, 36, 'Ana', n=2))
    with app.app_context():
        Stub.query.one().undone_at = Stub.query.one().created_at
        db.session.commit()
    older(said(DATED, 40, 'Ana'))
    assert films(channel) == []


def test_new_here_isnt_news(channel):
    """An account made from an old message isn't "joined the club" in today's feed."""
    from helpers import client
    showing('HEAT', 1995, days=60)
    older({**said('watched Heat at home', 5), 'discord_user_id': '4242', 'discord_name': 'New Here', 'discord_username': 'newhere'})
    feed = client(channel['Ana']).get('/api/feed?group_id=1')
    joined = [u['name'] for card in feed.json['cards'] if card['type'] == 'joined' for u in card['users']]
    assert 'Ana' in joined and 'New Here' not in joined and 'New Here' in feed.text            # (the film is there, on its own day)


def test_when_the_ai_is_away(channel, camera, monkeypatch):
    """It waits, rather than skip a message for good; and one that always goes wrong isn't in the way for ever."""
    import ai
    import places
    from datetime import datetime
    m, before = said('finally watched Stalker', 20), said('watched Heat at home', 30, n=2)
    showing('HEAT', 1995, days=60)

    def away(*a, **kw):
        raise ai.Unavailable('gone')
    camera.chat = away
    assert older(m, before, upto=before['message_id']) == {'before': None, 'more': False, 'looked': 0}
    assert older(m, before)['before'] is None                                                      # twice in a day is once
    for n in (1, 2):
        monkeypatch.setattr(places, 'server_now', lambda n=n: datetime.now() + timedelta(days=n))
        r = older(m, before, upto=before['message_id'])
    assert r['before'] == before['message_id'] and films(channel, of='Bo') == [('HEAT', 'home')]


def test_the_ai_for_so_many_a_day(channel, asked, monkeypatch):
    import typed
    monkeypatch.setattr(typed, 'OLDER_AI_A_DAY', 1)
    ms = [said('finally watched Stalker', 20), said('watched Severance', 21), said('watched Severance', 22)]
    assert older(*ms, upto=ms[-1]['message_id']) == {'before': ms[0]['message_id'], 'more': False, 'looked': 0}
    assert len(asked) == 1 and films(channel, of='Bo')[0][0] == 'Stalker'


def test_photos(camera):
    camera.shows = {'kind': 'ticket', **ticket()}
    m = said('', 0, picture=URL)
    assert older(m, what='photos') == {'before': m['message_id'], 'more': True, 'looked': 1}
    assert attendance(camera.c['Bo'], camera.c['VERTIGO']) == ('went', 'photo')
    assert older(m, what='photos')['looked'] == 0 and len(camera.sent) == 1                                    # known: not read again
    assert older() == {'before': None, 'more': True, 'looked': 0}                                             # what's typed is read apart


def test_a_photo_that_doesnt_say_which(camera):
    from app import app, StubPost
    camera.shows = {'kind': 'ticket', **ticket(titles=['MYSTERY MOVIE'])}
    assert older(said('', 9, picture=URL), what='photos')['looked'] == 1
    with app.app_context():
        assert StubPost.query.count() == 0                                                                    # nobody's asked, nothing's kept


def test_the_days_photos_run_out(camera):
    import ai
    m = said('', 9, picture=URL)
    camera.shows = ai.RateLimited(60, 'that was 30')
    assert older(m, what='photos', upto=m['message_id']) == {'before': None, 'more': False, 'looked': 0}
    camera.shows = RuntimeError('Groq fell over')
    assert older(m, what='photos', upto=m['message_id']) == {'before': None, 'more': False, 'looked': 0}      # another time
    camera.shows = ai.Unreadable('no')
    assert older(m, what='photos', upto=m['message_id']) == {'before': m['message_id'], 'more': True, 'looked': 1}


def test_only_where_its_on_and_for_people_who_are_there(channel):
    from app import app, db, Group, User
    showing('HEAT', 1995, days=60)
    with app.app_context():
        db.session.get(Group, 1).count_posts = False
        db.session.commit()
    assert older(said('watched Heat at home', 5)) == {'before': None, 'more': False, 'looked': 0} and films(channel, of='Bo') == []
    with app.app_context():
        db.session.get(Group, 1).count_posts = True
        db.session.commit()
    older(said('i love this channel', 5, name='4242'))
    with app.app_context():
        assert not User.query.filter_by(discord_user_id='4242').first()
    assert bot().post('/api/internal/stubs/older', json={'group_id': 1, 'guild_id': '901', 'what': 'typed'}).status_code == 403


def test_an_old_message_lets_nobody_back_in(channel):
    """Bo left the club; someone new to it gets an account, as they would today."""
    from app import app, db, GroupMembership, Stub, User
    showing('HEAT', 1995, days=60)
    with app.app_context():
        GroupMembership.query.filter_by(user_id=channel['Bo'], group_id=1).delete()
        db.session.commit()
    older(said('watched Heat at home', 5))
    with app.app_context():
        assert Stub.query.count() == 0 and not GroupMembership.query.filter_by(user_id=channel['Bo'], group_id=1).first()
    new = {**who('Bo'), 'discord_user_id': '4242', 'discord_name': 'New Here', 'discord_username': 'newhere'}
    older({**said('watched Heat at home', 5, n=2), **new})
    with app.app_context():
        u = User.query.filter_by(discord_user_id='4242').one()
        assert u.name == 'New Here' and GroupMembership.query.filter_by(user_id=u.id, group_id=1, status='active').first()
