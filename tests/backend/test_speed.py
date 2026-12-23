"""Pages that list the whole club ask the database about the same number of
questions however many members there are. (The leaderboard once asked 4,618 for
a club of 32.)"""
from datetime import datetime, timedelta

from helpers import client, setup_db

ROOM = 12          # a few more is fine: caches and the odd lookup, not one per person


def build(members):
    """A club where every member has a full life: plans, check-ins, watchlists, a diary, comments, votes."""
    import bingo
    from app import (app, db, Attendance, Group, GroupMembership, LetterboxdEntry, Message, Movie, Poll, PollCategory, PollOption,
                     PollVote, Reaction, RSVP, Showtime, Theatre, User, Watchlist)
    with app.app_context():
        g = Group(name=f'Club of {members}', slug=f'club-of-{members}', is_public=False, bingo_enabled=True, bingo_home=True,
                  trivia_enabled=True, challenges_enabled=True)
        us = [User(name=f'M{members}-{i}', email=f'm{i}@c{members}.test', is_active=True, letterboxd_sync=True) for i in range(members)]
        db.session.add_all([g, *us])
        db.session.flush()
        db.session.add_all([GroupMembership(user_id=u.id, group_id=g.id, status='active', role='admin' if u is us[0] else 'member') for u in us])
        shows = []
        for i in range(8):
            m = Movie(title=f'SPEED {members} {i}', genres='drama', release_year=str(1950 + i * 9))
            db.session.add(m)
            db.session.flush()
            s = Showtime(movie_id=m.id, theatre_id=Theatre.query.filter_by(slug='afi').one().id,
                         start_time=datetime.now() + timedelta(days=i - 5, hours=-1))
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
            for i, s in enumerate(shows):
                db.session.add(RSVP(user_id=u.id, showtime_id=s.id, group_id=g.id, status='going'))
                db.session.add(Watchlist(user_id=u.id, movie_id=s.movie_id))
                if i < 5:
                    db.session.add(Attendance(user_id=u.id, showtime_id=s.id, status='went', source='site', answered_at=datetime.utcnow()))
            db.session.add(Message(user_id=u.id, showtime_id=shows[1].id, group_id=g.id, body='hi'))
            db.session.add(Reaction(user_id=u.id, showtime_id=shows[1].id, group_id=g.id, emoji='🍿'))
        bingo.card_for(g, bingo.month_of())
        db.session.commit()
        return {'g': g.id, 'slug': g.slug, 'me': us[0].id}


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
         '/api/bingo/club?group_id={g}', '/api/groups/{g}/stats', '/api/groups/{slug}/members')


def test_a_bigger_club_asks_no_more_questions():
    setup_db()
    small, big = build(4), build(16)
    asked = {p: (questions(small, p), questions(big, p)) for p in PAGES}
    assert not {p: f'{a} for 4 members, {b} for 16' for p, (a, b) in asked.items() if b > a + ROOM}
