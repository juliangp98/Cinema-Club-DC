"""Pages that list the whole club ask the database about the same number of
questions however many members there are, or screenings, or games. (The leaderboard
once asked 4,618 for a club of 32, and six weeks of the Calendar 5,609.)"""
from datetime import datetime, timedelta

from helpers import client, setup_db

ROOM = 12          # a few more is fine: caches and the odd lookup, not one per person


def build(members, showings=8):
    """A club where every member has a full life: plans, check-ins, watchlists, a diary, the rest of it from Letterboxd's file, comments, votes, a game."""
    import bingo
    from app import (app, db, Attendance, Challenge, ChallengePlayer, Group, GroupMembership, LetterboxdEntry, LetterboxdPast, Message, Movie, Poll, PollCategory, PollOption,
                     PollVote, Reaction, RSVP, Showtime, Stub, Theatre, User, Watchlist)
    with app.app_context():
        g = Group(name=f'Club of {members}-{showings}', slug=f'club-of-{members}-{showings}', is_public=False, bingo_enabled=True, bingo_home=True,
                  trivia_enabled=True, challenges_enabled=True)
        us = [User(name=f'M{members}-{i}', email=f'm{i}@c{members}-{showings}.test', is_active=True, letterboxd_sync=True) for i in range(members)]
        db.session.add_all([g, *us])
        db.session.flush()
        db.session.add_all([GroupMembership(user_id=u.id, group_id=g.id, status='active', role='admin' if u is us[0] else 'member') for u in us])
        shows = []
        for i in range(showings):
            m = Movie(title=f'SPEED {members}-{showings} {i}', genres='drama', release_year=str(1950 + i % 8 * 9))
            db.session.add(m)
            db.session.flush()
            s = Showtime(movie_id=m.id, theatre_id=Theatre.query.filter_by(slug='afi').one().id,
                         start_time=datetime.now() + timedelta(days=i % 8 - 5, hours=-1))
            db.session.add(s)
            shows.append(s)
        poll = Poll(group_id=g.id, created_by=us[0].id, title='P', status='scored', scored_at=datetime.utcnow())
        db.session.add(poll)
        db.session.flush()
        cat = PollCategory(poll_id=poll.id, title='C')
        db.session.add(cat)
        db.session.flush()
        opt = PollOption(category_id=cat.id, text='x')
        db.session.add(opt)
        db.session.flush()
        cat.correct_option_id = opt.id
        for u in us:
            db.session.add(PollVote(category_id=cat.id, option_id=opt.id, user_id=u.id))
            db.session.add(LetterboxdEntry(user_id=u.id, guid=f'{u.id}', watched_on=datetime.now().date(), title='HOME', year=1960,
                                           details_at=datetime.utcnow(), genres='horror', runtime=90))
            for back in (0, 1, 400, 4000):
                day = datetime.now().date() - timedelta(days=back)
                film = {'title': f'BROUGHT {back}', 'year': 1960, 'rating': 4}
                stub = Stub(user_id=u.id, title_key=f'brought {back}', seen_on=day, logged_on=day, source='export', place='home', **film)
                db.session.add_all([stub, LetterboxdPast(user_id=u.id, title_key=f'brought {back}', watched_on=day, stub=stub, movie_id=shows[0].movie_id, **film)])
            for i, s in enumerate(shows):
                db.session.add(RSVP(user_id=u.id, showtime_id=s.id, group_id=g.id, status='going'))
                db.session.add(Watchlist(user_id=u.id, movie_id=s.movie_id))
                if i < 5:
                    db.session.add(Attendance(user_id=u.id, showtime_id=s.id, status='went', source='site', answered_at=datetime.utcnow()))
            db.session.add(Message(user_id=u.id, showtime_id=shows[1].id, group_id=g.id, body='hi'))
            db.session.add(Reaction(user_id=u.id, showtime_id=shows[1].id, group_id=g.id, emoji='🍿'))
            db.session.add(Challenge(group_id=g.id, created_by=u.id, kind='trivia', status='done', closes_at=datetime.utcnow(), decided_at=datetime.utcnow(),
                                     players=[ChallengePlayer(user_id=x.id, status='finished', net=0) for x in {u, us[0]}]))
        bingo.card_for(g, bingo.month_of())
        db.session.commit()
        return {'g': g.id, 'slug': g.slug, 'me': us[0].id, 'film': shows[1].movie_id}


def questions(club, path):
    from sqlalchemy import event
    from app import app, db
    with app.app_context():
        engine = db.engine
    asked = []
    note = lambda conn, cur, sql, *a: asked.append(sql)
    c = client(club['me'])
    c.get(path.format(**club))                          # the first visit may set things up (today's question, the card)
    event.listen(engine, 'before_cursor_execute', note)
    try:
        r = c.get(path.format(**club))
    finally:
        event.remove(engine, 'before_cursor_execute', note)
    assert r.status_code == 200, r.data
    return len(asked)


PAGES = ('/api/groups/{g}/leaderboard', '/api/groups/{g}/leaderboard?period=month', '/api/feed?group_id={g}', '/api/bingo?group_id={g}',
         '/api/bingo/club?group_id={g}', '/api/groups/{g}/stats', '/api/groups/{slug}/members', '/api/challenges?group_id={g}',
         '/api/feed/unread?group_id={g}&since=2020-01-01T00:00:00Z', '/api/films/{film}?group_id={g}', '/api/play?group_id={g}',
         '/api/groups/{g}/home', '/api/groups/{g}/recap', '/api/users/{me}/recap?group_id={g}')
WEEKS = [f'/api/discover/calendar?group_id={{g}}&from={datetime.now() - timedelta(days=6):%Y-%m-%d}&to={datetime.now() + timedelta(days=30):%Y-%m-%d}',
         '/api/feed?group_id={g}', '/api/feed/unread?group_id={g}&since=2020-01-01T00:00:00Z', '/api/groups/{g}/home', '/api/groups/{g}/recap',
         '/api/users/{me}/recap?group_id={g}']


def test_a_bigger_club_asks_no_more_questions():
    setup_db()
    small, big = build(4), build(16)
    asked = {p: (questions(small, p), questions(big, p)) for p in PAGES}
    assert not {p: f'{a} for 4 members, {b} for 16' for p, (a, b) in asked.items() if b > a + ROOM}


def test_more_screenings_ask_no_more_questions():
    setup_db()
    quiet, busy = build(4, showings=8), build(4, showings=40)
    asked = {p: (questions(quiet, p), questions(busy, p)) for p in WEEKS}
    assert not {p: f'{a} for 8 screenings, {b} for 40' for p, (a, b) in asked.items() if b > a + ROOM}


def test_the_calendar_sends_each_film_once():
    """The site puts each showing back together: it gets films and theatres once each, and nothing that's empty."""
    setup_db()
    club = build(3)
    cal = client(club['me']).get(WEEKS[0].format(**club)).json
    ours = [s for s in cal['showtimes'] if s['movie_id'] == club['film']]
    assert ours and not ours[0].keys() & {'movie', 'theatre'} and cal['movies'][str(club['film'])]['title'] == 'SPEED 3-8 1'
    assert cal['theatres'][str(ours[0]['theatre_id'])]['slug'] == 'afi'
    assert {a['name'] for a in ours[0]['attendees']} == {'M3-0', 'M3-1', 'M3-2'} and ours[0]['message_count'] == 3
    assert ours[0]['reactions']['🍿']['count'] == 3 and ours[0]['user_rsvp'] == 'going'
    assert not any(v in (None, False, '', []) for s in cal['showtimes'] for v in s.values())


def test_every_index_reaches_a_database_that_was_here_before():
    """A new index in models.py builds itself only in a new database: the live one gets it from the upgrade."""
    from sqlalchemy import inspect, text
    from app import app, db, migrate
    setup_db()
    with app.app_context():
        named = {i.name for t in db.metadata.tables.values() for i in t.indexes}
        for name in named:
            db.session.execute(text(f'DROP INDEX IF EXISTS {name}'))
        db.session.commit()
        migrate()
        there = {i['name'] for t in db.metadata.tables for i in inspect(db.engine).get_indexes(t)}
    assert len(named) > 40 and not named - there


def test_a_request_asks_once_until_something_is_written():
    from app import app, db, Group, User
    from once import once
    setup_db()
    asked = []

    def look():
        asked.append(1)
        return Group.query.count()
    with app.app_context():
        once('groups', look), once('groups', look)
    assert len(asked) == 2                                              # outside a request: every time (a loop runs for days)
    with app.test_request_context():
        first = once('groups', look)
        assert once('groups', look) == first and len(asked) == 3
        db.session.add(Group(name='New', slug='new-one', is_public=False))
        assert once('groups', look) == first + 1                        # waiting to be saved counts
        db.session.commit()
        assert once('groups', look) == first + 1 and len(asked) == 5    # saved: asks again…
        assert once('groups', look) == first + 1 and len(asked) == 5    # …once
        User.query.filter_by(id=1).update({'name': 'Someone'})
        db.session.rollback()
        once('groups', look)
        assert len(asked) == 6
    with app.test_request_context():
        once('groups', look)
        assert len(asked) == 7                                          # the next request starts fresh
