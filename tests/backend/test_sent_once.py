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
    assert [g['value'] for g in s['games']] == ['higher_lower', 'random', 'gauntlet'] and set(s['closes']) == {'hour', 'tonight', 'days'}
    send(key='k')
    s = c.get('/api/internal/challenges/setup', headers=H, query_string={**who, 'key': 'k', 'members': '1'}).json
    assert s['used'] is True and {'key': '502', 'name': 'Bea'} in s['members'] and len(s['members']) <= 25


def test_a_card_for_everyone_is_only_of_one_the_club_can_see(two):
    from app import app
    c = app.test_client()
    get = lambda i, group=1: c.get(f'/api/internal/challenges/{i}/card', headers=H, query_string={'group_id': group})
    shown, hidden = send(visibility='club').json['id'], send(visibility='players').json['id']
    assert get(shown).json['by'] == 'Ana' and get(hidden).status_code == 404 and get(shown, 2).status_code == 404
