"""Where a day, month or year ends. A club's periods start on its own clock;
activity is kept in UTC, five hours ahead of DC on New Year's Eve: what
happened that evening belongs to the old year. And the hours either side of
midnight: last month's bingo, and shows at 12:01 AM."""
import json
from datetime import datetime, timedelta

import pytest

EVE, DAY = datetime(2027, 1, 1, 2, 0), datetime(2027, 1, 1, 18, 0)      # UTC: 9 PM on Dec 31 and 1 PM on Jan 1, in DC
NEW_YEAR = datetime(2027, 1, 1, 14, 0)                                    # the club's clock


@pytest.fixture
def new_year(club):
    """A gift, a challenge, a tournament, a poll and a comment, each at 9 PM on
    New Year's Eve and at 1 PM the next day."""
    from app import (app, db, Challenge, ChallengePlayer, KernelGift, Message, Poll, PollCategory, PollOption, PollVote,
                     Showtime, Tournament, TournamentPlayer)
    G, bo, ana = club['G'], club['Bo'], club['Ana']
    with app.app_context():
        show = Showtime.query.first().id
        KernelGift.query.delete()
        for n, at in ((1, EVE), (2, DAY)):
            db.session.add(KernelGift(giver_id=club['Cy'], recipient_id=bo, group_id=G, showtime_id=show, amount=n,
                                      week=(at - timedelta(days=7 * n)).date(), created_at=at))
            ch = Challenge(group_id=G, created_by=ana, status='done', kind='who_said', closes_at=at, decided_at=at, state_json=json.dumps({'winners': [bo]}))
            tr = Tournament(group_id=G, created_by=ana, status='done', closes_at=at, decided_at=at)
            poll = Poll(title='Oscars', group_id=G, created_by=ana, status='scored', scored_at=at, scoring_mode='single')
            db.session.add_all([ch, tr, poll, Message(showtime_id=show, user_id=bo, group_id=G, body='hi', created_at=at)])
            db.session.flush()
            db.session.add(ChallengePlayer(challenge_id=ch.id, user_id=bo, status='finished', net=10 * n))
            db.session.add(TournamentPlayer(tournament_id=tr.id, user_id=bo, status='accepted', net=100 * n, place=1))
            cat = PollCategory(poll_id=poll.id, title='Best Picture')
            db.session.add(cat)
            db.session.flush()
            option = PollOption(category_id=cat.id, text='A')
            db.session.add(option)
            db.session.flush()
            cat.correct_option_id = option.id
            db.session.add(PollVote(category_id=cat.id, user_id=bo, option_id=option.id))
        db.session.commit()
    return club


@pytest.mark.parametrize('period', ['month', 'year'])
def test_new_years_eve_counts_in_the_old_year(new_year, period):
    import club_stats
    from app import app, db, Group
    with app.app_context():
        board = club_stats.leaderboard(db.session.get(Group, new_year['G']), period, NEW_YEAR)
    row = next(r for r in board['rows'] if r['user']['id'] == new_year['Bo'])
    assert row['breakdown']['members'] == 2                  # not the gift from last night
    assert row['breakdown']['challenges'] == 220             # nor its challenge (10) or tournament (100)
    assert row['correct'] == 1 and row['stats']['comments'] == 1
    assert row['stats']['challenges']['won'] == 1 and row['stats']['challenges']['titles'] == 1


def test_and_in_the_old_years_standings(new_year):
    import club_stats
    from app import app, db, Group
    with app.app_context():
        board = club_stats.leaderboard(db.session.get(Group, new_year['G']), 'year', datetime(2026, 12, 31, 23, 0))
    row = next(r for r in board['rows'] if r['user']['id'] == new_year['Bo'])
    assert row['correct'] == 2                               # (everything after it too: a period has only a start)


# ─── Last month's bingo ──────────────────────────────────────────────────────

SQUARES = ['horror', 'film', 'long', 'late', 'comedy', 'matinee', 'pre1960', 'documentary']   # film · free · pre1960 is a line


def bingo_wins(club, on_day):
    """Bo checks in now to a 35mm film from the last night of last month; it's the `on_day`th."""
    import bingo
    import game_posts
    from app import app, db, Attendance, BingoCard, Group, Movie, Notification, Showtime, Theatre
    today = datetime.now().replace(day=on_day, hour=12, minute=0, second=0, microsecond=0)
    last_night = today.replace(day=1, hour=19) - timedelta(days=1)
    with app.app_context():
        group = db.session.get(Group, club['G'])
        group.bingo_enabled, group.bingo_wins_post = True, 'always'
        m = Movie(title='OLD PRINT', release_year='1950', genres='drama', runtime_minutes=90)
        db.session.add(m)
        db.session.flush()
        s = Showtime(movie_id=m.id, theatre_id=Theatre.query.first().id, start_time=last_night, format_label='35mm')
        db.session.add_all([s, BingoCard(group_id=group.id, month=bingo.month_of(last_night), squares_json=json.dumps(SQUARES))])
        db.session.flush()
        db.session.add(Attendance(user_id=club['Bo'], showtime_id=s.id, status='went', answered_at=datetime.utcnow()))
        db.session.commit()
        game_posts.tick(today)
        game_posts.tick(today)
        told = [json.loads(n.payload_json)['month'] for n in Notification.query.filter_by(user_id=club['Bo'], kind='bingo_win')]
        return told, bingo.month_of(last_night)


def test_a_line_finished_on_the_last_night_is_announced_the_next_day(club):
    told, month = bingo_wins(club, on_day=1)
    assert told == [month]                                   # once


def test_but_not_weeks_later(club):
    assert bingo_wins(club, on_day=20)[0] == []


# ─── The hours after midnight ────────────────────────────────────────────────

@pytest.mark.parametrize('hour, minute, matinee, late', [
    (0, 1, False, True), (3, 0, False, True), (5, 0, True, False), (11, 0, True, False), (16, 59, True, False),
    (17, 0, False, False), (21, 29, False, False), (21, 30, False, True)])
def test_a_midnight_show_is_a_late_show(club, hour, minute, matinee, late):
    import bingo
    from app import app, Showtime
    with app.app_context():
        s = Showtime.query.first()
        s.start_time = datetime(2027, 1, 1, hour, minute)
        assert (bingo.show_fits('matinee', s), bingo.show_fits('late', s)) == (matinee, late)
