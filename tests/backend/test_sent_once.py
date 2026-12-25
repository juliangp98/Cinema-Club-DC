"""A button that takes kernels, pressed twice (sent_once.py): one is made, whichever press gets there first."""
import threading

import pytest

from helpers import H, all_linked_present, setup_db


@pytest.fixture
def two(monkeypatch):
    """Ana and Bea, in Discord, with 10 kernels each to put in."""
    from app import app, db, Group, GroupMembership, User
    import stakes
    setup_db()
    monkeypatch.setattr(stakes, 'available', lambda user_id, group_id: 10)
    with app.app_context():
        g = db.session.get(Group, 1)
        g.challenges_enabled = True
        g.quizzes_json = '{"higher_lower": true}'
        people = [User(name=n, email=f'{n}@once.test', discord_user_id=d, is_active=True) for n, d in (('Ana', '501'), ('Bea', '502'))]
        db.session.add_all(people)
        db.session.flush()
        db.session.add_all([GroupMembership(user_id=u.id, group_id=1, status='active') for u in people])
        db.session.commit()
    all_linked_present()


def send(path='challenges', **body):
    from app import app
    return app.test_client().post(f'/api/internal/{path}', headers=H, json={
        'discord_user_id': '501', 'group_id': 1, 'action': 'create', 'kind': 'higher_lower', 'opponents': [{'discord_user_id': '502'}],
        'players': [{'discord_user_id': '502'}], 'format': 'round_robin', 'seats': 1, 'stake': 5, 'visibility': 'club', 'announce': 'now', **body})


def made():
    from app import app, Challenge, DiscordPost
    with app.app_context():
        return Challenge.query.count(), DiscordPost.query.filter_by(kind='challenge').count()


def test_the_second_press_gets_the_firsts(two):
    a, b = send(key='k1'), send(key='k1')
    assert a.status_code == b.status_code == 201 and a.json['id'] == b.json['id']
    assert (a.json['again'], b.json['again']) == (False, True) and len(a.json['posts']) == 1 and b.json['posts'] == []
    assert b.json['posted'] and made() == (1, 1)
    assert send(key='k2').json['id'] != a.json['id'] and made() == (2, 2)
    assert send(key='k1', discord_user_id='502', opponents=[{'discord_user_id': '501'}]).json['id'] not in (a.json['id'],)      # a key is one person's


def test_all_at_the_same_moment(two):
    got, start = [], threading.Barrier(6)

    def press():
        start.wait()
        got.append(send(key='same'))
    threads = [threading.Thread(target=press) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert {r.status_code for r in got} == {201}, [r.get_data(as_text=True) for r in got]
    assert len({r.json['id'] for r in got}) == 1 and sum(not r.json['again'] for r in got) == 1 and made() == (1, 1)


def test_one_that_was_refused_can_be_sent_again(two, monkeypatch):
    import challenges
    assert send(key='k', stake=11).status_code == 400 and made() == (0, 0)
    assert send(key='k').status_code == 201 and made() == (1, 1)
    real = challenges.create
    monkeypatch.setattr(challenges, 'create', lambda *a, **k: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        send(key='broke')
    monkeypatch.setattr(challenges, 'create', real)
    assert send(key='broke').status_code == 201


def test_one_that_was_made_stays_made(two, monkeypatch):
    """Saved, and then telling the person challenged breaks: pressing again finds it."""
    import stakes
    monkeypatch.setattr(stakes, 'tell_invited', lambda *a, **k: 1 / 0)
    a, b = send(key='k'), send(key='k')
    assert a.status_code == b.status_code == 201 and a.json['id'] == b.json['id'] and b.json['again'] and made() == (1, 1)


def test_one_still_being_made_is_never_made_again(two, monkeypatch):
    """The first press died halfway, say: better nothing than two."""
    import sent_once
    from app import app, db, SentOnce, User, _utcnow_naive
    monkeypatch.setattr(sent_once, 'WAIT', 0.2)
    with app.app_context():
        ana = User.query.filter_by(discord_user_id='501').one().id
        db.session.add(SentOnce(key=f'{ana}:half', created_at=_utcnow_naive()))
        db.session.commit()
    r = send(key='half')
    assert r.status_code == 400 and 'still going through' in r.json['error'] and made() == (0, 0)


def test_what_the_screen_is_told(two):
    from app import app
    c = app.test_client()
    who = {'discord_user_id': '501', 'group_id': 1}
    s = c.get('/api/internal/challenges/setup', headers=H, query_string={**who, 'users': '502,777', 'key': 'k'}).json
    assert s['names'] == {'502': 'Bea'} and s['available'] == 10 and s['used'] is False and s['members'] is None
    assert [g['value'] for g in s['games']] == ['higher_lower', 'connect', 'random', 'gauntlet'] and set(s['closes']) == {'hour', 'tonight', 'days'}
    send(key='k')
    s = c.get('/api/internal/challenges/setup', headers=H, query_string={**who, 'key': 'k', 'members': '1'}).json
    assert s['used'] is True and {'key': '502', 'name': 'Bea'} in s['members'] and len(s['members']) <= 25


def at_once(*presses):
    """Those presses, all at the same moment: the status codes, sorted."""
    got, start = [], threading.Barrier(len(presses))

    def press(p):
        start.wait()
        got.append(p().status_code)
    threads = [threading.Thread(target=press, args=(p,)) for p in presses]
    [t.start() for t in threads], [t.join() for t in threads]
    return sorted(got)


def on_the_line(discord_id):
    from app import app, User
    import stakes
    with app.app_context():
        return stakes.on_the_line(User.query.filter_by(discord_user_id=discord_id).one().id, 1)


def test_two_menus_cant_both_put_in_the_same_kernels(two, monkeypatch):
    """Sent from different menus at the same moment, so under different keys: still no more than they have."""
    import kernels
    import stakes
    monkeypatch.undo()                                                # what they have less what's on the line, for real
    monkeypatch.setattr(kernels, 'breakdown', lambda user_id, group_id=None: {'kernels': 5})
    assert stakes.available.__name__ == 'available'
    assert at_once(*(lambda k=k: send(key=k, visibility='players', announce='none') for k in 'abcd')) == [201, 400, 400, 400]
    assert on_the_line('501') == 5
    assert 'You have 0 🍿' in send(key='e').json['error'] and send(key='e', stake=0).status_code == 201      # that button isn't used up
    # Bea has 5 too, and two invites for 5 each.
    monkeypatch.setattr(kernels, 'breakdown', lambda user_id, group_id=None: {'kernels': 10 if user_id == user('501') else 5})
    from app import Challenge, app
    with app.app_context():
        first = Challenge.query.filter_by(stake=5).one().id
    invites = first, send(key='f').json['id']
    assert at_once(*(lambda i=i: send(action='respond', discord_user_id='502', challenge_id=i, accept=True) for i in invites)) == [200, 400]
    assert on_the_line('502') == 5


def user(discord_id):
    from app import app, User
    with app.app_context():
        return User.query.filter_by(discord_user_id=discord_id).one().id


def test_a_post_said_in_a_channel_is_the_press_to_make(two):
    """The press posts it. The queue has it too, but only for when that didn't work."""
    from datetime import timedelta
    from app import app, db, DiscordPost
    from sharing import SAID_WAIT
    c = app.test_client()
    due = lambda: [p['id'] for p in c.get('/api/internal/discord/posts/due', headers=H, query_string={'group_id': 1}).json]
    [post] = send(key='k', channel_id='77').json['posts']
    assert post['action'] == 'post' and due() == []
    with app.app_context():
        p = db.session.get(DiscordPost, post['id'])
        p.post_at -= SAID_WAIT + timedelta(seconds=1)
        db.session.commit()
    assert due() == [post['id']]
    from_the_site = send(key='l').json['posts'][0]['id']              # no channel: the club's, by the queue
    assert from_the_site in due()


def test_a_rematch_goes_up_by_the_rule_of_whoever_asks(two):
    """Posted like the first one, unless they keep their challenges out of the channel."""
    from app import app, db, Challenge, User, _utcnow_naive
    from sharing import set_share_pref
    for says, posted in (('ask', True), ('never', False)):
        cid = send(channel_id='77').json['id']
        with app.app_context():
            set_share_pref(User.query.filter_by(discord_user_id='502').one(), 'challenge', says)
            ch = db.session.get(Challenge, cid)
            for p in ch.players:
                p.status = 'finished'
            ch.status, ch.decided_at = 'done', _utcnow_naive()
            db.session.commit()
        r = send(action='rematch', discord_user_id='502', challenge_id=cid).json
        assert r['posted'] is posted and [p['data']['by'] for p in r['posts']] == ['Bea'] * posted


def test_a_card_for_everyone_is_only_of_one_the_club_can_see(two):
    from app import app
    c = app.test_client()
    get = lambda i, group=1: c.get(f'/api/internal/challenges/{i}/card', headers=H, query_string={'public': 1, 'group_id': group})
    shown, hidden = send(visibility='club').json['id'], send(visibility='players').json['id']
    assert get(shown).json['by'] == 'Ana' and get(hidden).status_code == 404 and get(shown, 2).status_code == 404
    send(action='cancel', challenge_id=shown)
    assert get(shown).status_code == 404                               # called off since that menu was drawn
