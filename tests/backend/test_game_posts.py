"""What the club games post in Discord, and who hears about it (R14): each
post Never / Ask first / Always (wins Never / Always), an admin's OK (and
changes) for Ask first, posts that lapse, wins that name only people who said
so, and each person's own game notices."""
import json
import re
from datetime import datetime, timedelta

import pytest

from helpers import H, all_linked_present, client, setup_db

NOON = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)


@pytest.fixture(autouse=True)
def noon(monkeypatch):
    """The club's clock at noon, whatever time the tests run (from midnight to 2 AM it's still the day before to the bot)."""
    import game_posts
    import places
    monkeypatch.setattr(game_posts, '_local_now', lambda *_: NOON)
    monkeypatch.setattr(places, 'now_in', lambda *_: NOON)


@pytest.fixture
def club():
    """Club 1 (the Discord one): Ana (admin, Discord, takes DMs), Bo (member,
    Discord), Vi (read-only). Quotes to ask about; a 35mm 1950 film at AFI."""
    import notify
    from app import app, db, GroupMembership, Group, Movie, Quote, Showtime, Theatre, User
    setup_db()
    with app.app_context():
        us = {n: User(name=n, email=f'{n.lower()}@gp.test', is_active=True, discord_user_id=d)
              for n, d in (('Ana', '9701'), ('Bo', '9702'), ('Vi', None))}
        db.session.add_all(us.values())
        db.session.flush()
        for n, role in (('Ana', 'admin'), ('Bo', 'member'), ('Vi', 'viewer')):
            db.session.add(GroupMembership(user_id=us[n].id, group_id=1, status='active', role=role))
        for text, movie in (('Here’s looking at you, kid.', 'Casablanca'), ('I’ll be back.', 'The Terminator'),
                            ('You talking to me?', 'Taxi Driver'), ('Fasten your seatbelts.', 'All About Eve'),
                            ('Rosebud.', 'Citizen Kane'), ('Stella!', 'A Streetcar Named Desire')):
            db.session.add(Quote(text=text, movie=movie))
        m = Movie(title='OLD PRINT', release_year='1950', genres='drama')
        db.session.add(m)
        db.session.flush()
        afi = Theatre.query.filter_by(slug='afi').first()
        s = Showtime(movie_id=m.id, theatre_id=afi.id, start_time=datetime.now().replace(day=1, hour=19) + timedelta(days=1),
                     format_label='35mm')
        db.session.add(s)
        notify.set_prefs(us['Ana'], {'channels': {'discord': True}})
        db.session.commit()
        slug = db.session.get(Group, 1).slug
        ids = {n: u.id for n, u in us.items()}
        show = s.id
    all_linked_present()
    return {**ids, 'slug': slug, 'show': show}


def settings(c, **data):
    r = client(c['Ana']).put(f"/api/groups/{c['slug']}", json=data)
    assert r.status_code == 200, r.json
    return r.json


def quiet(c):
    """As any club but the home one starts."""
    settings(c, trivia_post='never', bingo_card_post='never', bingo_wins_post='never')


def tick(now=NOON):
    import game_posts
    from app import app
    with app.app_context():
        game_posts.tick(now)


def ready():
    return client().get('/api/internal/games/posts', query_string={'group_id': 1}, headers=H).json['posts']


def posts(c, who='Ana'):
    return client(c[who]).get(f"/api/groups/{c['slug']}/game-posts")


def decide(c, post_id, action, who='Ana'):
    return client(c[who]).post(f"/api/groups/{c['slug']}/game-posts/{post_id}", json={'action': action})


def bell(c, who):
    return [i['kind'] for i in client(c[who]).get('/api/notifications').json['items']]


def test_nothing_posts_until_a_club_says_so(club):
    """(The home club's start on: test_prepare_db.py.)"""
    quiet(club)
    s = settings(club, trivia_enabled=True, bingo_enabled=True)
    assert s['trivia']['post'] == 'never' and s['bingo']['card_post'] == 'never' and s['bingo']['wins_post'] == 'never'
    tick()
    assert ready() == [] and posts(club).json == {'waiting': [], 'skipped': [], 'puzzles': 0}
    assert 'trivia_daily' not in bell(club, 'Bo')                             # a personal notice is off until you say so
    assert settings(club, bingo_wins_post='ask')['bingo']['wins_post'] == 'never'   # wins: never / always only


def test_ask_first_waits_for_an_admin(club):
    settings(club, trivia_enabled=True, trivia_post='ask')
    tick()
    assert ready() == []
    [p] = posts(club).json['waiting']
    right, options = p['checked']['right'], p['checked']['options']
    assert all(o in right for o in options) if p['question']['shape'] == 'order' else right in options            # (which kind it is goes by the day)
    assert p['kind'] == 'trivia' and 'answer' not in p['question'] and p['can_swap']
    assert 'game_review' in bell(club, 'Ana') and posts(club, 'Bo').status_code == 403
    dm = client().get('/api/internal/notifications/dm', headers=H).json
    assert [i['card'] for d in dm if d['discord_user_id'] == '9701' for i in d['items']] == [['game_review', p['id']]]   # the DM is the post, with the buttons
    swapped = decide(club, p['id'], 'another').json
    assert swapped['status'] == 'waiting'
    q0, q1 = p['question'], swapped['question']                 # "Which came out first?" keeps its wording: the films change
    assert (q1['prompt'], q1['options']) != (q0['prompt'], q0['options'])
    assert decide(club, p['id'], 'post', who='Bo').status_code == 403
    assert decide(club, p['id'], 'post').json['status'] == 'approved'
    [r] = ready()
    assert r['id'] == p['id'] and r['question']['prompt'] == swapped['question']['prompt']
    client().post('/api/internal/games/posted', json={'post_id': r['id'], 'message_id': '777'}, headers=H)
    tick()
    assert ready() == [] and posts(club).json['waiting'] == []                # once a day


def test_a_question_someone_answered_cant_be_swapped(club):
    settings(club, trivia_enabled=True, trivia_post='ask')
    tick()
    [p] = posts(club).json['waiting']
    client(club['Bo']).post('/api/trivia/answer', json={'group_id': 1, 'question_id': p['question']['id'], 'choice': 0})
    r = decide(club, p['id'], 'another')
    assert r.status_code == 400 and 'answered' in r.json['error'] and r.json['can_swap'] is False


def test_unapproved_and_skipped_posts_dont_go_out(club):
    settings(club, trivia_enabled=True, trivia_post='ask')
    tick(NOON.replace(hour=8, minute=55))
    assert posts(club).json['waiting'] == []                                  # not before 9 AM
    tick()
    [p] = posts(club).json['waiting']
    tick(NOON.replace(hour=1, minute=55) + timedelta(days=1))
    assert [w['id'] for w in posts(club).json['waiting']] == [p['id']]        # after midnight it's still last night's
    tick(NOON.replace(hour=2, minute=5) + timedelta(days=1))
    assert posts(club).json['waiting'] == [] and ready() == []                # nobody said yes by 2 AM
    from app import app, db, GamePost
    with app.app_context():
        assert db.session.get(GamePost, p['id']).status == 'expired'


def test_always_posts_on_its_own(club):
    settings(club, trivia_enabled=True, trivia_post='always')
    tick()
    [r] = ready()
    assert r['kind'] == 'trivia' and 'game_review' not in bell(club, 'Ana')


def test_last_nights_question_runs_until_2_am(club, monkeypatch):
    """Same hours as Tonight: up at 9 AM, and after midnight it's still last night's, to post and to answer."""
    import game_posts
    import places
    import trivia
    from app import app, db, Group
    settings(club, trivia_enabled=True, trivia_post='always')
    at = {'now': NOON.replace(hour=1, minute=30) + timedelta(days=1)}
    monkeypatch.setattr(game_posts, '_local_now', lambda *_: at['now'])
    monkeypatch.setattr(places, 'now_in', lambda *_: at['now'])
    tick(at['now'])
    [r] = ready()
    assert r['ref'] == NOON.date().isoformat()
    right = client(club['Bo']).post('/api/trivia/answer', json={'group_id': 1, 'question_id': r['question']['id'], 'choice': 0})
    assert right.status_code == 200
    client().post('/api/internal/games/posted', json={'post_id': r['id'], 'message_id': '777'}, headers=H)
    at['now'] = NOON.replace(hour=2, minute=1) + timedelta(days=1)            # the day's over: the next one waits for 9
    tick(at['now'])
    assert ready() == []
    with app.app_context():
        assert trivia.today(db.session.get(Group, 1)) == NOON.date() + timedelta(days=1)
    r = client(club['Ana']).post('/api/trivia/answer', json={'group_id': 1, 'question_id': r['question']['id'], 'choice': 0})
    assert r.status_code == 400 and 'earlier day' in r.json['error']
    at['now'] = NOON.replace(hour=9, minute=0) + timedelta(days=1)
    tick(at['now'])
    assert [r['ref'] for r in ready()] == [(NOON.date() + timedelta(days=1)).isoformat()]


def test_the_months_card_reshuffle_then_post(club):
    settings(club, bingo_enabled=True, bingo_card_post='ask')
    client(club['Bo']).put('/api/me/notifications', json={'types': {'bingo_card': True}})
    tick()
    [p] = posts(club).json['waiting']
    before = [s['key'] for s in p['squares']]
    after = [s['key'] for s in decide(club, p['id'], 'reshuffle').json['squares']]
    assert len(after) == 8 and after != before
    assert client(club['Ana']).get('/api/bingo', query_string={'group_id': 1}).json['squares'][0]['key'] == after[0]
    assert decide(club, p['id'], 'post').json['status'] == 'approved'
    assert [r['kind'] for r in ready()] == ['bingo_card']
    assert 'bingo_card' in bell(club, 'Bo') and 'bingo_card' not in bell(club, 'Ana')   # Bo asked for it


def test_wins_go_up_by_themselves_unless_you_said_never(club):
    import bingo
    from app import app, db, Attendance, BingoCard
    settings(club, bingo_enabled=True, bingo_wins_post='always', bingo_card_post='never')
    with app.app_context():                     # a card where one 35mm 1950 screening completes a line (film · free · pre1960)
        db.session.add(BingoCard(group_id=1, month=bingo.month_of(), squares_json=json.dumps(
            ['horror', 'film', 'long', 'late', 'comedy', 'matinee', 'pre1960', 'documentary'])))
        db.session.add(Attendance(user_id=club['Bo'], showtime_id=club['show'], status='went', source='site',
                                  answered_at=datetime.utcnow()))
        db.session.commit()
    tick()
    [win] = ready()
    assert (win['kind'], win['which'], win['name'], win['first']) == ('bingo_win', 'line', 'Bo', True)
    assert win['square'] is None                                              # one film filled two squares of it: neither did it alone
    assert re.fullmatch(r'/api/poll-sheets/g\d+\.\d+-.+\.jpg', win['sheet'])   # the card as the channel sees it
    assert 'bingo_win' in bell(club, 'Bo')                                   # your own bingo: on to start with
    tick()
    assert len(ready()) == 1                                                  # not again
    client(club['Bo']).put('/api/discord/prefs', json={'games': 'never'})     # said before the bot got to it: it doesn't go up
    assert ready() == []
    from app import app, db, GamePost
    with app.app_context():
        GamePost.query.delete()
        db.session.commit()
    tick()
    assert ready() == [] and bell(club, 'Bo').count('bingo_win') == 1


LINE = ['horror', 'film', 'long', 'late', 'comedy', 'matinee', 'pre1960', 'documentary']      # one 35mm film from 1950 finishes a line


def bo_gets_bingo(club, hours_ago=1):
    import bingo
    from app import app, db, Attendance, BingoCard
    with app.app_context():
        db.session.add(BingoCard(group_id=1, month=bingo.month_of(), squares_json=json.dumps(LINE)))
        db.session.add(Attendance(user_id=club['Bo'], showtime_id=club['show'], status='went', source='site',
                                  answered_at=datetime.utcnow() - timedelta(hours=hours_ago)))
        db.session.commit()


@pytest.mark.parametrize('told', (True, False))
def test_the_update_posts_nothing_from_before_it(club, told):
    """The home club's wins are switched on for it: last night's bingo isn't news, whether Bo was told about it or takes no alerts."""
    from app import app, db, BotSetting, GamePost, migrate
    quiet(club)
    settings(club, bingo_enabled=True)
    if not told:
        client(club['Bo']).put('/api/me/notifications', json={'types': {'bingo_win': False}})
    bo_gets_bingo(club, hours_ago=3)
    tick()
    assert ready() == [] and ('bingo_win' in bell(club, 'Bo')) == told
    with app.app_context():
        GamePost.query.delete()                                                # as the version before left it
        BotSetting.query.filter_by(key='game_posts_home_done').delete()
        db.session.commit()
        migrate()
    tick()
    assert ready() == [] and settings(club)['bingo']['wins_post'] == 'always'


def test_switching_wins_on_never_brings_up_an_old_one(club):
    quiet(club)
    settings(club, bingo_enabled=True)
    bo_gets_bingo(club)
    tick()
    settings(club, bingo_wins_post='always')                                   # the club, then Bo, change their minds the same day
    tick()
    assert ready() == []


def test_always_from_the_dm_puts_a_win_up_once(club):
    from app import app, DiscordPost
    settings(club, bingo_enabled=True, bingo_wins_post='always', bingo_card_post='never')
    client(club['Bo']).put('/api/discord/prefs', json={'games': 'never'})
    bo_gets_bingo(club)
    tick()
    who = {'group_id': 1, 'discord_user_id': '9702'}
    look = lambda **q: client().get('/api/internal/bingo', query_string={**who, **q}, headers=H).json
    b = look()
    assert look(which='line')['win']['which'] == 'line' and look(which='full')['win'] is None            # each alert shows its own
    assert b['win'] and b['posted'] is None and (b['by_itself'], b['club_posts']) == (False, True)
    assert client().post('/api/internal/bingo/post', json={**who, 'month': b['month'], 'always': True}, headers=H).json['new']
    tick()
    assert ready() == []                                                       # their card is up: the club doesn't say it again
    with app.app_context():
        assert DiscordPost.query.filter_by(kind='bingo').count() == 1


def test_a_card_you_put_up_first_isnt_posted_again_by_the_club(club):
    settings(club, bingo_enabled=True, bingo_wins_post='always', bingo_card_post='never')
    bo_gets_bingo(club)
    assert client(club['Bo']).post('/api/discord/shares', json={'kind': 'bingo', 'group_id': 1}).status_code == 201
    tick()
    assert ready() == [] and 'bingo_win' in bell(club, 'Bo')


def test_a_win_that_couldnt_go_up_lapses(club):
    from app import app, db, GamePost
    settings(club, bingo_enabled=True, bingo_wins_post='always', bingo_card_post='never')
    bo_gets_bingo(club)
    tick()
    assert len(ready()) == 1
    settings(club, bingo_wins_post='never')
    assert ready() == []                                                       # switched off before the bot got to it
    settings(club, bingo_wins_post='always')
    with app.app_context():
        GamePost.query.filter_by(kind='bingo_win').one().created_at -= timedelta(days=3)
        db.session.commit()
    tick()
    assert ready() == []


def test_two_presses_at_once_put_one_card_up(club, monkeypatch):
    import threading
    import time
    import sharing
    from app import app, db, DiscordPost, Group, User
    settings(club, bingo_enabled=True)
    bo_gets_bingo(club)
    look = sharing.bingo_post

    def slowly(*a):
        found = look(*a)
        time.sleep(0.3)                                                        # long enough for the other press to look too
        return found
    monkeypatch.setattr(sharing, 'bingo_post', slowly)
    new = []

    def press():
        with app.app_context():
            new.append(sharing.post_bingo(db.session.get(User, club['Bo']), db.session.get(Group, 1))[1])
            db.session.commit()
    presses = [threading.Thread(target=press) for _ in range(2)]
    [t.start() for t in presses]
    [t.join() for t in presses]
    with app.app_context():
        assert sorted(new) == [False, True] and DiscordPost.query.filter_by(kind='bingo').count() == 1


def test_your_card_goes_up_from_the_site_once_as_it_stands(club):
    import bingo
    from app import app, db, Attendance, BingoCard
    quiet(club)
    settings(club, bingo_enabled=True)
    bo, share = client(club['Bo']), {'kind': 'bingo', 'group_id': 1}
    with app.app_context():
        db.session.add(BingoCard(group_id=1, month=bingo.month_of(), squares_json=json.dumps(
            ['horror', 'film', 'long', 'late', 'comedy', 'matinee', 'pre1960', 'documentary'])))
        db.session.add(Attendance(user_id=club['Bo'], showtime_id=club['show'], status='went', source='site', answered_at=datetime.utcnow()))
        db.session.commit()
    mine = lambda who=bo: who.get('/api/bingo?group_id=1').json['share']
    assert mine()['post'] is None and '/g' in mine()['picture']                # what the channel will see, before they post it
    first = bo.post('/api/discord/shares', json=share)
    assert first.status_code == 201 and bo.post('/api/discord/shares', json=share).status_code == 200      # not the same card twice
    assert mine()['post']['id'] == first.json['id'] and mine(client(club['Ana']))['post'] is None
    [post] = client().get('/api/internal/discord/posts/due', query_string={'group_id': 1}, headers=H).json
    assert (post['kind'], post['data']['by'], post['data']['filled']) == ('bingo', 'Bo', 2) and post['data']['sheet'] == mine()['picture']
    assert client(club['Vi']).post('/api/discord/shares', json=share).status_code == 403                      # not in the server


def test_the_email_and_the_push_show_the_card(club, monkeypatch):
    import app as A
    import bingo
    import notify
    from app import app, db, Attendance, BingoCard, Movie, Notification, PushSubscription, Showtime, User
    settings(club, bingo_enabled=True)
    mail, push = [], []
    monkeypatch.setattr(A, 'send_email', lambda to, subject, body: mail.append((subject, body)) or True)
    monkeypatch.setattr(notify, 'push_to', lambda user, message: push.append(message) or 1)
    with app.app_context():
        db.session.add(BingoCard(group_id=1, month=bingo.month_of(), squares_json=json.dumps(
            ['horror', 'film', 'long', 'late', 'comedy', 'matinee', 'pre1960', 'documentary'])))
        db.session.add(Attendance(user_id=club['Bo'], showtime_id=club['show'], status='went', source='site', answered_at=datetime.utcnow()))
        db.session.add(PushSubscription(user_id=club['Bo'], endpoint='https://fcm.googleapis.com/x', p256dh='k', auth='a'))
        db.session.flush()
        notify.set_prefs(db.session.get(User, club['Bo']), {'channels': {'email': True, 'push': True}})
        db.session.commit()
    tick()
    with app.app_context():
        n = Notification.query.filter_by(user_id=club['Bo'], kind='bingo_win').one()
        Notification.query.filter(Notification.id != n.id).delete()
        db.session.commit()
        notify.send_emails()
        notify.send_pushes()
        card = notify._picture(db.session.get(Notification, n.id))
    [(subject, body)], [message] = mail, push
    assert subject == 'You got bingo' and f'src="{card}"' in body and '+5 kernels' in body and message['image'] == card
    see = lambda: client(None).get(card[card.index('/api/'):]).status_code
    assert see() == 200
    with app.app_context():                                                    # opened days later, with more on the card by then
        s, scary = db.session.get(Showtime, club['show']), Movie(title='SCARY', release_year='1980', genres='horror')
        db.session.add(scary)
        db.session.flush()
        later = Showtime(movie_id=scary.id, theatre_id=s.theatre_id, start_time=s.start_time)
        db.session.add(later)
        db.session.flush()
        db.session.add(Attendance(user_id=club['Bo'], showtime_id=later.id, status='went', source='site', answered_at=datetime.utcnow()))
        db.session.commit()
        assert notify._picture(db.session.get(Notification, n.id)) != card
    assert see() == 200


def test_bingo_switched_off_doesnt_hold_up_the_email(club, monkeypatch):
    import app as A
    import notify
    from app import app, db, User
    settings(club, bingo_enabled=True, bingo_card_post='never')
    mail = []
    monkeypatch.setattr(A, 'send_email', lambda to, subject, body: mail.append(subject) or True)
    with app.app_context():
        notify.set_prefs(db.session.get(User, club['Bo']), {'channels': {'email': True}})
        db.session.commit()
    bo_gets_bingo(club)
    tick()
    settings(club, bingo_enabled=False)
    with app.app_context():
        notify.send_emails()
    assert mail


def test_yesterdays_answer_for_those_who_want_it(club):
    import trivia
    from app import app, db, Group, TriviaAnswer
    settings(club, trivia_enabled=True)
    client(club['Bo']).put('/api/me/notifications', json={'types': {'trivia_result': True, 'trivia_daily': True}})
    with app.app_context():
        q = trivia.question_for(db.session.get(Group, 1), trivia.today() - timedelta(days=1))
        db.session.add(TriviaAnswer(question_id=q.id, user_id=club['Bo'], choice=q.answer, correct=True))
        db.session.commit()
    tick()
    items = {i['kind']: i for i in client(club['Bo']).get('/api/notifications').json['items']}
    assert items['trivia_result']['detail'].endswith('You got it · 1 of 1 got it')
    assert items['trivia_daily']['headline'] == 'The question of the day is up'
    assert 'trivia_daily' not in bell(club, 'Vi')                             # read-only members can't play
    tick()
    assert [i['kind'] for i in client(club['Bo']).get('/api/notifications').json['items']].count('trivia_result') == 1


def test_the_old_discord_switch_carries_over():
    from app import app, db, Group, migrate
    setup_db()
    with app.app_context():
        g = db.session.get(Group, 1)
        g.trivia_discord, g.trivia_post = True, 'never'
        db.session.commit()
        migrate()
        migrate()
        g = db.session.get(Group, 1)
        assert g.trivia_post == 'always' and not g.trivia_discord


def test_the_scraper_runs_it_on_its_own(club):
    """scraper.py calls tick() outside any request — it makes its own context."""
    import game_posts
    settings(club, trivia_enabled=True, trivia_post='always')
    assert game_posts.tick(NOON) == 1
    assert [r['kind'] for r in ready()] == ['trivia']


def test_a_skipped_post_can_still_go_up_until_it_lapses(club):
    """R15: "Post it after all" — straight up, until 2 AM for the question."""
    settings(club, trivia_enabled=True, trivia_post='ask')
    tick()
    [p] = posts(club).json['waiting']
    assert decide(club, p['id'], 'skip').json['status'] == 'skipped'
    [s] = posts(club).json['skipped']
    assert s['id'] == p['id'] and s['until'] == '2 AM'
    assert decide(club, p['id'], 'post', who='Bo').status_code == 403
    assert decide(club, p['id'], 'post').json['status'] == 'approved'
    assert [r['id'] for r in ready()] == [p['id']]


def test_a_skipped_question_lapses_at_2_am(club, monkeypatch):
    import game_posts
    settings(club, trivia_enabled=True, trivia_post='ask')
    tick()
    [p] = posts(club).json['waiting']
    decide(club, p['id'], 'skip')
    late = NOON.replace(hour=2, minute=5) + timedelta(days=1)
    monkeypatch.setattr(game_posts, '_local_now', lambda *_: late)
    assert posts(club).json['skipped'] == []                                  # not offered any more
    r = decide(club, p['id'], 'post')
    assert r.status_code == 400 and 'too late' in r.json['error']
    tick(late)
    from app import app, db, GamePost
    with app.app_context():
        assert db.session.get(GamePost, p['id']).status == 'expired'


def test_an_old_win_nobody_approved_lapses(club):
    """A line from October isn't news in December."""
    import bingo
    from app import app, db, GamePost
    settings(club, bingo_enabled=True, bingo_wins_post='ask')
    start = NOON.replace(day=1)
    last, older = (bingo.month_of(start - timedelta(days=d)) for d in (1, 40))
    with app.app_context():
        db.session.add_all([GamePost(group_id=1, kind='bingo_win', ref=f'{m}:line:{club["Bo"]}', status='waiting') for m in (last, older)])
        db.session.commit()
    state = lambda: ({p.ref[:7]: p.status for p in GamePost.query.filter_by(kind='bingo_win')})
    tick(start.replace(day=3))
    with app.app_context():
        assert state() == {last: 'waiting', older: 'expired'}               # the end of a month is often checked in a few days later
    tick(start.replace(day=20))
    with app.app_context():
        assert state() == {last: 'expired', older: 'expired'}
