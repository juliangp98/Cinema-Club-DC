"""Repertory bingo (R10e): off until a club admin turns it on; one 3×3 card a
month for the whole club (free middle), made only from squares this month's
calendar makes possible and kept once made; filled in from check-ins; a
first line +5, the full card +15 more. Each card has a square about you and one
about the club, and none a third month running."""
import json
from datetime import datetime, timedelta

import pytest

from helpers import client, setup_db


@pytest.fixture
def club():
    """Bingo Club (AFI): Ana (admin), Bo, Cy (members), Out (not in it)."""
    from app import app, db, Group, GroupMembership, User
    setup_db()
    with app.app_context():
        g = Group(name='Bingo Club', slug='bingo-club', is_public=False, theatres='afi')
        us = {n: User(name=n, email=f'{n.lower()}@b.test', is_active=True) for n in ('Ana', 'Bo', 'Cy', 'Out')}
        db.session.add_all([g, *us.values()])
        db.session.flush()
        for n in ('Ana', 'Bo', 'Cy'):
            db.session.add(GroupMembership(user_id=us[n].id, group_id=g.id, status='active',
                                           role='admin' if n == 'Ana' else 'member'))
        db.session.commit()
        return {**{n: u.id for n, u in us.items()}, 'G': g.id, 'slug': g.slug}


def show(title, when, fmt=None, year='1950', genres='horror', runtime=160, theatre='afi', **more):
    from app import app, db, Movie, Showtime, Theatre
    with app.app_context():
        m = Movie(title=title, release_year=year, genres=genres, runtime_minutes=runtime, **more)
        db.session.add(m)
        db.session.flush()
        s = Showtime(movie_id=m.id, theatre_id=Theatre.query.filter_by(slug=theatre).first().id, start_time=when,
                     format_label=fmt)
        db.session.add(s)
        db.session.commit()
        return s.id, m.id


def went(uid, sid, minutes=0):
    from app import app, db, Attendance
    with app.app_context():
        db.session.add(Attendance(user_id=uid, showtime_id=sid, status='went', source='site',
                                  answered_at=datetime.utcnow() + timedelta(minutes=minutes)))
        db.session.commit()


def turn_on(c):
    assert client(c['Ana']).put(f"/api/groups/{c['slug']}", json={'bingo_enabled': True}).json['bingo']['enabled'] is True


def this_month(day, hour):
    return datetime.now().replace(day=1, hour=hour, minute=0, second=0, microsecond=0) + timedelta(days=day)


def set_card(c, keys):
    """This month's card, with these squares (grid order, the middle free)."""
    import bingo
    from app import app, db, BingoCard
    with app.app_context():
        db.session.add(BingoCard(group_id=c['G'], month=bingo.month_of(), squares_json=json.dumps(keys)))
        db.session.commit()


def card(c, who):
    return client(c[who]).get('/api/bingo', query_string={'group_id': c['G']}).json


def test_bingo_starts_off_and_only_admins_switch_it(club):
    assert card(club, 'Bo') == {'enabled': False}
    assert client(club['Bo']).put(f"/api/groups/{club['slug']}", json={'bingo_enabled': True}).status_code == 403
    turn_on(club)
    assert card(club, 'Bo')['enabled'] is True
    assert client(club['Out']).get('/api/bingo', query_string={'group_id': club['G']}).status_code == 403


def test_a_card_only_has_squares_this_month_can_fill_and_stays_put(club):
    import bingo
    from app import app, db, Group
    for i in range(3):
        show(f'OLD HORROR {i}', datetime(2099, 1, 10 + i, 14), fmt='35mm')    # on film, matinee, pre-1960, horror, long
    with app.app_context():
        g = db.session.get(Group, club['G'])
        keys = json.loads(bingo.card_for(g, '2099-01').squares_json)
        assert len(keys) == len(set(keys)) == 8
        possible = {'film', 'matinee', 'pre1960', 'horror', 'long'} | {k for k in bingo.SQUARES if k not in bingo.SHOW_SQUARES}
        assert set(keys) <= possible
        show('LATE NEW COMEDY', datetime(2099, 1, 20, 22), year='2099', genres='comedy', runtime=90)
        show('LATE NEW COMEDY 2', datetime(2099, 1, 21, 22), year='2099', genres='comedy', runtime=90)
        assert json.loads(bingo.card_for(g, '2099-01').squares_json) == keys       # kept, even as the calendar changes


def deal(c, *months):
    """The club's cards for these months, dealt in that order."""
    import bingo
    from app import app, db, Group
    with app.app_context():
        return [json.loads(bingo.card_for(db.session.get(Group, c['G']), m).squares_json) for m in months]


def kinds(keys):
    import bingo
    return [bingo.SQUARES[k][1] for k in keys]


def busy(year, months):
    """Months with something for every square a showing decides."""
    for m in months:
        for day in (10, 20):
            show(f'OLD {m}.{day}', datetime(year, m, day, 14), fmt='35mm', genres='documentary,horror', original_language='sv', director='Vera Example')
            show(f'BIG {m}.{day}', datetime(year, m, day, 22), fmt='70mm', year='1975', genres='comedy')
            show(f'NEW {m}.{day}', datetime(year, m, day, 19), fmt='IMAX', year=str(year), genres='drama', runtime=90)


def test_every_card_has_one_about_you_and_one_about_the_club(club):
    busy(2098, range(1, 13))
    for keys in deal(club, *[f'2098-{m:02}' for m in range(1, 13)]):
        assert len(set(keys)) == 8 and 1 <= kinds(keys).count('you') <= 2 and kinds(keys).count('club') == 1
        assert all(kinds(keys).count(k) <= 2 for k in kinds(keys))


def test_no_square_three_months_running(club):
    busy(2098, range(1, 13))
    busy(2099, range(1, 13))
    cards = [set(k) for k in deal(club, *[f'{y}-{m:02}' for y in (2098, 2099) for m in range(1, 13)])]
    assert [a & b & c for a, b, c in zip(cards, cards[1:], cards[2:])] == [set()] * 22
    assert any(a & b for a, b in zip(cards, cards[1:]))                           # (two in a row is fine)


def test_cards_from_before_count_as_months_too(club):
    """The first one dealt this way looks back at two that weren't. Those stay as they are."""
    from app import app, db, BingoCard
    old = ['matinee', 'new', 'film', 'horror', 'crew', 'trailblazer', 'late', 'comedy']
    with app.app_context():
        db.session.add_all([BingoCard(group_id=club['G'], month=m, squares_json=json.dumps(old)) for m in ('2098-11', '2098-12')])
        db.session.commit()
    busy(2098, (11, 12))
    busy(2099, (1,))
    november, december, january = deal(club, '2098-11', '2098-12', '2099-01')
    assert (november, december) == (old, old)
    assert not {'matinee', 'new', 'film', 'horror', 'late', 'comedy'} & set(january) and len(set(january)) == 8


def test_a_reshuffle_deals_by_the_same_rules(club):
    import bingo
    from app import app, db, BingoCard
    busy(2099, (1, 2, 3))
    deal(club, '2099-01', '2099-02')
    with app.app_context():
        two = [set(json.loads(c.squares_json)) for c in BingoCard.query.filter(BingoCard.month.startswith('2099'))]
    deal(club, '2099-03')
    for _ in range(12):
        with app.app_context():
            card = BingoCard.query.filter_by(month='2099-03').one()
            bingo.reshuffle(card)
            keys = json.loads(card.squares_json)
            assert not set(keys) & two[0] & two[1] and 'you' in kinds(keys) and kinds(keys).count('club') == 1


def test_a_square_nobody_there_can_fill_isnt_dealt(club):
    """Crew night takes three members and Trailblazer two. A director's second film takes two of theirs on the calendar."""
    import bingo
    from app import app, db, Group, GroupMembership
    show('ONE', datetime(2099, 1, 10, 19), director='Vera Example')
    show('BY SOMEONE ELSE', datetime(2099, 1, 11, 19), director='Cole Sample')

    def possible():
        with app.app_context():
            return {'crew', 'trailblazer', 'director'} & set(bingo._possible(db.session.get(Group, club['G']), '2099-01'))

    def leave(who):
        with app.app_context():
            GroupMembership.query.filter_by(user_id=club[who]).delete()
            db.session.commit()
    assert possible() == {'crew', 'trailblazer'}
    leave('Cy')
    assert possible() == {'trailblazer'}
    leave('Bo')
    assert possible() == set()
    show('TWO', datetime(2099, 1, 12, 19), director='Lena Test, Vera Example')
    assert possible() == {'director'}
    assert 'club' not in kinds(deal(club, '2099-01')[0])


def test_a_directors_second_film(club):
    turn_on(club)
    set_card(club, ['director', 'film', 'horror', 'matinee', 'long', 'late', 'comedy', 'crew'])
    by = lambda who: next(s for s in card(club, who)['squares'] if s['key'] == 'director')
    first, _ = show('ONE', this_month(1, 19), director='Vera Example', genres='drama', runtime=90)
    second, _ = show('TWO', this_month(2, 19), director='Cole Sample', genres='drama', runtime=90,
                     crew_json=json.dumps([{'name': 'Cole Sample', 'job': 'Director'}, {'name': 'VERA EXAMPLE', 'job': 'Director'}, {'name': 'Pat Writer', 'job': 'Writer'}]))
    other, _ = show('OTHER', this_month(3, 19), director='Pat Writer', genres='drama', runtime=90)
    nobody, _ = show('NOBODY SAYS', this_month(4, 19), genres='drama', runtime=90)
    went(club['Bo'], first)
    went(club['Bo'], other, minutes=1)
    went(club['Bo'], nobody, minutes=2)
    assert not by('Bo')['done']
    went(club['Bo'], second, minutes=3)                                      # directed with someone: still hers
    assert by('Bo')['done'] and by('Bo')['by']['title'] == 'TWO'
    went(club['Cy'], second)
    assert not by('Cy')['done']                                              # everyone needs two of their own


def test_the_same_film_twice_isnt_a_second_film(club):
    from app import app, db, Showtime
    turn_on(club)
    set_card(club, ['director', 'film', 'horror', 'matinee', 'long', 'late', 'comedy', 'crew'])
    sid, mid = show('ONE', this_month(1, 19), director='Vera Example', genres='drama', runtime=90)
    with app.app_context():
        again = Showtime(movie_id=mid, theatre_id=db.session.get(Showtime, sid).theatre_id, start_time=this_month(2, 19))
        db.session.add(again)
        db.session.commit()
        again = again.id
    went(club['Bo'], sid)
    went(club['Bo'], again, minutes=1)
    assert not next(s for s in card(club, 'Bo')['squares'] if s['key'] == 'director')['done']


@pytest.mark.parametrize('title, language, fits', [
    ('In Swedish', 'sv', True), ('In English', 'en', False), ('Nobody talks', 'xx', False), ('Nobody knows', None, False),
    ('In Japanese (Dubbed)', 'ja', False)])
def test_a_subtitled_film(club, title, language, fits):
    turn_on(club)
    set_card(club, ['subtitled', 'film', 'horror', 'matinee', 'long', 'late', 'comedy', 'crew'])
    went(club['Bo'], show(title, this_month(1, 19), original_language=language, genres='drama', runtime=90)[0])
    assert next(s for s in card(club, 'Bo')['squares'] if s['key'] == 'subtitled')['done'] is fits


def test_one_screening_fills_every_square_it_fits(club):
    from app import app, db, Watchlist
    turn_on(club)
    set_card(club, ['film', 'pre1960', 'horror', 'matinee', 'long', 'double', 'watchlist', 'new_theatre'])
    sid, _ = show('NOSFERATU', this_month(2, 14), fmt='35mm')
    went(club['Bo'], sid)
    c = card(club, 'Bo')
    done = {s['key'] for s in c['squares'] if s['done']}
    assert done == {'free', 'film', 'pre1960', 'horror', 'matinee', 'long', 'new_theatre'}
    assert c['line'] and c['lines'] >= 1 and c['kernels'] == 5 and not c['full']
    by = next(s for s in c['squares'] if s['key'] == 'film')['by']
    assert by['title'] == 'NOSFERATU'
    sid2, mid2 = show('THE THING', this_month(2, 20), year='1982', genres='horror,science fiction', runtime=109)
    with app.app_context():
        db.session.add(Watchlist(user_id=club['Bo'], movie_id=mid2))
        db.session.commit()
    went(club['Bo'], sid2, minutes=5)                                        # same day, on the watchlist
    c = card(club, 'Bo')
    assert c['full'] and c['filled'] == 8 and c['kernels'] == 5 + 15
    import kernels
    with app.app_context():
        assert kernels.breakdown(club['Bo'], club['G'])['bingo'] == 20


def test_the_square_that_did_it(club):
    """The one that finished the first line, unless one film filled more than one of its squares."""
    import bingo
    from app import app, BingoCard
    turn_on(club)
    set_card(club, ['horror', 'film', 'long', 'late', 'comedy', 'matinee', 'pre1960', 'documentary'])    # film, free, pre1960: down the middle

    def did_it(who):
        with app.app_context():
            return bingo.last_square(bingo.progress(BingoCard.query.one(), club[who]))
    went(club['Bo'], show('OLD', this_month(2, 19), genres='drama', runtime=90)[0])
    assert did_it('Bo') is None                                              # no line yet
    went(club['Bo'], show('PRINT', this_month(3, 19), fmt='35mm', year='1990', genres='drama', runtime=90)[0], minutes=5)
    assert did_it('Bo') == 'film'
    went(club['Ana'], show('BOTH', this_month(4, 19), fmt='35mm', genres='drama', runtime=90)[0])
    assert did_it('Ana') is None


def test_only_this_months_screenings_count(club):
    turn_on(club)
    set_card(club, ['film', 'pre1960', 'horror', 'matinee', 'long', 'double', 'watchlist', 'new_theatre'])
    sid, _ = show('LAST MONTH', datetime.now().replace(day=1) - timedelta(days=3), fmt='35mm')
    went(club['Bo'], sid)
    assert card(club, 'Bo')['filled'] == 0


def test_crew_nights_and_trailblazers(club):
    from app import app, db, RSVP
    turn_on(club)
    set_card(club, ['crew', 'trailblazer', 'comedy', 'documentary', 'seventies', 'late', 'event', 'big'])
    sid, _ = show('TOGETHER', this_month(3, 19), genres='drama', year='2001', runtime=100)
    with app.app_context():
        for i, who in enumerate(('Ana', 'Bo')):                              # Ana first
            db.session.add(RSVP(user_id=club[who], showtime_id=sid, group_id=club['G'], status='going',
                                created_at=datetime.utcnow() + timedelta(seconds=i)))
        db.session.commit()
    for who in ('Ana', 'Bo'):
        went(club[who], sid)
    assert not any(s['done'] for s in card(club, 'Ana')['squares'] if s['key'] == 'crew')   # two isn't a crew
    went(club['Cy'], sid)
    squares = {s['key']: s['done'] for s in card(club, 'Ana')['squares']}
    assert squares['crew'] and squares['trailblazer']                        # Ana said she was going first
    bo = {s['key']: s['done'] for s in card(club, 'Bo')['squares']}
    assert bo['crew'] and not bo['trailblazer']
    club_rows = {r['user']['name']: r['filled'] for r in card(club, 'Ana')['club']}
    assert club_rows == {'Bo': 1, 'Cy': 1}                                   # how the club is doing (not you)


def test_bingo_shows_in_the_feed(club):
    turn_on(club)
    set_card(club, ['film', 'pre1960', 'horror', 'matinee', 'long', 'double', 'watchlist', 'new_theatre'])
    sid, _ = show('NOSFERATU', this_month(2, 14), fmt='35mm')
    went(club['Bo'], sid)
    feed = client(club['Ana']).get('/api/feed', query_string={'group_id': club['G'], 'type': 'games'}).json
    [b] = feed['cards']
    assert b['type'] == 'bingo' and [(w['user']['name'], w['kind']) for w in b['winners']] == [('Bo', 'line')]


def test_an_empty_calendar_still_makes_a_full_card(club):
    turn_on(club)
    c = card(club, 'Bo')
    assert len(c['squares']) == 9 and c['squares'][4]['key'] == 'free' and len({s['key'] for s in c['squares']}) == 9


def test_bingo_makes_the_monday_recap(club):
    """A line or a full card last week is in that week's recap."""
    from app import app, db, User
    from routes.social import _feed_recap
    with app.app_context():
        users = {u.id: u for u in User.query.filter(User.id.in_([club['Bo'], club['Cy']]))}
        at = datetime.utcnow() - timedelta(days=3)
        events = [('bingo', 'b2026-10', at, club['Bo'], 'line'), ('bingo', 'b2026-10', at, club['Bo'], 'full'),
                  ('bingo', 'b2026-10', at, club['Out'], 'line')]                # not in the club: left out
        r = _feed_recap(club['G'], '2026-10-05', events, users)
        assert [u['name'] for u in r['recap']['bingo']] == ['Bo']
        assert _feed_recap(club['G'], '2026-10-05', [], users) is None           # a quiet week: no card


def test_everyones_card_and_a_members_with_their_past_cards(club):
    """7g: the club's cards this month at a glance (most filled first, everyone in the club), and one
    member's card square by square with their last six — for members of the club only."""
    import bingo
    from app import app, db, BingoCard
    turn_on(club)
    set_card(club, ['film', 'pre1960', 'horror', 'matinee', 'long', 'double', 'watchlist', 'new_theatre'])
    with app.app_context():
        prev = (datetime.now().replace(day=1) - timedelta(days=1))
        db.session.add(BingoCard(group_id=club['G'], month=bingo.month_of(prev), squares_json=json.dumps(
            ['film', 'pre1960', 'horror', 'matinee', 'long', 'double', 'watchlist', 'new_theatre'])))
        db.session.commit()
    sid, _ = show('NOSFERATU', this_month(2, 14), fmt='35mm')
    went(club['Bo'], sid)
    strip = client(club['Cy']).get('/api/bingo/club', query_string={'group_id': club['G']}).json
    names = [c['user']['name'] for c in strip['cards']]
    assert names[0] == 'Bo' and set(names) == {'Ana', 'Bo', 'Cy'}                    # Out isn't in the club
    bo = strip['cards'][0]
    assert bo['line'] and bo['filled'] == 6 and len(bo['cells']) == 9 and bo['cells'][4] is True and 'email' not in bo['user']
    mine = client(club['Cy']).get(f"/api/bingo/people/{club['Bo']}", query_string={'group_id': club['G']}).json
    assert next(s for s in mine['squares'] if s['key'] == 'film')['by']['title'] == 'NOSFERATU'
    assert [h['month'] for h in mine['history']] == [bingo.month_of(prev)] and mine['history'][0]['filled'] == 0
    assert client(club['Cy']).get(f"/api/bingo/people/{club['Out']}", query_string={'group_id': club['G']}).status_code == 404
    assert client(club['Out']).get('/api/bingo/club', query_string={'group_id': club['G']}).status_code == 403


def test_the_bingo_page(club):
    """Phase 3: your cards played, lines, full cards, kernels, best month and most-filled square,
    your past cards, and the club's board (only members who've played)."""
    import bingo
    from app import app, db, BingoCard
    turn_on(club)
    keys = ['film', 'pre1960', 'horror', 'matinee', 'long', 'double', 'watchlist', 'new_theatre']
    set_card(club, keys)
    with app.app_context():
        prev = datetime.now().replace(day=1) - timedelta(days=1)
        db.session.add(BingoCard(group_id=club['G'], month=bingo.month_of(prev), squares_json=json.dumps(keys)))
        db.session.commit()
    sid, _ = show('NOSFERATU', this_month(2, 14), fmt='35mm')
    went(club['Bo'], sid)
    p = client(club['Bo']).get('/api/play/bingo', query_string={'group_id': club['G'], 'period': 'all'}).json
    you = p['you']
    assert (you['played'], you['lines'], you['cards']) == (1, 1, 0) and you['kernels'] > 0
    assert you['best']['filled'] == 6 and you['favorite']['count'] == 1
    assert [h['month'] for h in p['history']] == [bingo.month_of(prev)]
    assert [r['user']['name'] for r in p['board']] == ['Bo']
