"""Deleting an account (leaving.py) and signing out everywhere: nothing of theirs is left, nothing of anybody else's goes along, and
nobody does it but them."""
import json
import re
import time
from datetime import datetime, timedelta

import pytest

from helpers import client, setup_db
from test_accounts import loose_rows, one_of_everything


@pytest.fixture
def club(tmp_path, monkeypatch):
    """Ana (organizer, on Discord, with an email), Bo and Cy (admin) in the home club. Emails are kept in `mail`."""
    import app as core
    import backup
    from app import app, db, Group, GroupMembership, User
    setup_db()
    monkeypatch.setenv('BACKUP_DIR', str(tmp_path / 'backups'))
    monkeypatch.setattr(app, 'instance_path', str(tmp_path / 'instance'))
    mail = []
    monkeypatch.setattr(core, 'send_email', lambda to, subject, html, **_: mail.append((to, subject, html)) or True)
    with app.app_context():
        us = {n: User(name=n, email=f'{n.lower()}@gone.test', discord_user_id=str(9000 + i), is_active=True) for i, n in enumerate(('Anastasia', 'Bo', 'Cy'))}
        db.session.add_all(us.values())
        db.session.flush()
        g = db.session.get(Group, 1)
        GroupMembership.query.filter_by(group_id=1).delete()
        db.session.add_all(GroupMembership(user_id=u.id, group_id=1, status='active', role={'Anastasia': 'organizer', 'Cy': 'admin'}.get(n, 'member')) for n, u in us.items())
        db.session.commit()
        ids = {n: u.id for n, u in us.items()}
        assert g
    return type('Club', (), dict(ids=ids, mail=mail, backup=backup, folder=tmp_path / 'backups'))


def erase(uid):
    import leaving
    from app import db, User
    leaving.erase(db.session.get(User, uid))


def confirmed(club, who):
    """Their browser, with the emailed link opened in it."""
    c = client(club.ids[who])
    assert c.post('/api/me/leaving/email').json['sent']
    token = re.search(r'/delete-account\?token=([\w-]+)', club.mail[-1][2])[1]
    r = c.post('/api/auth/leaving', json={'token': token})
    assert r.status_code == 200, r.json
    return c, token


# ─── What goes, and what stays ────────────────────────────────────────────────

def test_a_row_in_every_table(club):
    """Each column that points at a person is gone, nobody's, or on the list of what stays (KEPT): a new table that's forgotten fails here."""
    import accounts
    import leaving
    from app import app, db
    ana, bo = club.ids['Anastasia'], club.ids['Bo']
    with app.app_context():
        one_of_everything(ana, bo)
        loose_rows(ana)
        theirs = {(m.__name__, c): m.query.filter(getattr(m, c) == bo).count() for m, c, _ in accounts.owned_columns()}
        erase(ana)
        left = {(m.__name__, c) for m, c, _ in accounts.owned_columns() if m.query.filter(getattr(m, c) == ana).count()}
        assert left <= leaving.KEPT and {('Poll', 'created_by'), ('ChallengePlayer', 'user_id'), ('KernelGift', 'giver_id')} <= left
        assert {k for m, c, _ in accounts.owned_columns() for k in [(m.__name__, c)]} >= leaving.KEPT | leaving.ALSO_GOES
        # Bo was in some of Anastasia's own rows (who a gift was for, who gave the edit), and those went. Nothing Bo owns did.
        for m, c, _ in accounts.owned_columns():
            if c == 'user_id' and theirs[m.__name__, c]:
                assert m.query.filter(getattr(m, c) == bo).count() == theirs[m.__name__, c], m.__name__


def test_nothing_says_who_they_were(club):
    from app import app, db, User
    ana = club.ids['Anastasia']
    with app.app_context():
        u = db.session.get(User, ana)
        for c in User.__table__.columns:                            # something in every box
            if type(c.type).__name__ in ('String', 'Text') and c.name not in ('name', 'email', 'share_prefs', 'notify_prefs', 'session_key'):
                setattr(u, c.name, 'letters'[:c.type.length] if getattr(c.type, 'length', None) else 'letters')
        u.letterboxd_sync = u.taste_public = True
        key = u.session_key
        db.session.commit()
        erase(ana)
        db.session.expire_all()
        u = db.session.get(User, ana)
        kept = {c.name: v for c in User.__table__.columns if (v := getattr(u, 'own_name' if c.name == 'name' else c.name)) not in (None, False)}
        assert set(kept) == {'id', 'name', 'avatar_color', 'session_key', 'created_at', 'gone_at'}
        assert u.name == 'A former member' and u.session_key != key and u.public_dict()['gone'] is True
        assert User.query.filter_by(discord_user_id='9000').first() is None                     # using the bot again starts a new one


def poll(maker, status, *voters):
    from app import db, Poll, PollCategory, PollOption, PollVote
    p = Poll(group_id=1, title='Best film', created_by=maker, status=status)
    db.session.add(p)
    db.session.flush()
    cat = PollCategory(poll_id=p.id, title='Best Picture')
    db.session.add(cat)
    db.session.flush()
    option = PollOption(category_id=cat.id, text='Heat')
    db.session.add(option)
    db.session.flush()
    db.session.add_all(PollVote(category_id=cat.id, option_id=option.id, user_id=v) for v in voters)
    db.session.commit()
    return p.id, cat.id


def test_everybodys_votes_stay_in_a_poll_they_started(club):
    from app import app, db, Poll, PollVote
    ana, bo = club.ids['Anastasia'], club.ids['Bo']
    with app.app_context():
        (going, open_), (over, closed) = poll(ana, 'open', ana, bo), poll(ana, 'scored', ana, bo)
        erase(ana)
        votes = lambda cat: {v.user_id for v in PollVote.query.filter_by(category_id=cat)}
        assert db.session.get(Poll, going) and votes(open_) == {bo} and votes(closed) == {ana, bo}
    r = client(bo).get(f'/api/polls/{over}')
    assert r.status_code == 200 and 'Anastasia' not in r.text


def test_whoever_they_gave_kernels_to_keeps_them(club):
    from app import app, db, KernelGift, Movie, Showtime, Theatre
    import kernels
    ana, bo = club.ids['Anastasia'], club.ids['Bo']
    with app.app_context():
        m = Movie(title='HEAT', release_year='1995')
        db.session.add(m)
        db.session.flush()
        s = Showtime(movie_id=m.id, theatre_id=Theatre.query.first().id, start_time=datetime.now() - timedelta(days=2))
        db.session.add(s)
        db.session.flush()
        week = (datetime.now() - timedelta(days=datetime.now().weekday())).date()
        db.session.add_all([KernelGift(giver_id=ana, recipient_id=bo, group_id=1, showtime_id=s.id, week=week, amount=2),
                            KernelGift(giver_id=bo, recipient_id=ana, group_id=1, showtime_id=s.id, week=week, amount=2)])
        db.session.commit()
        erase(ana)
        assert [(g.giver_id, g.recipient_id) for g in KernelGift.query] == [(ana, bo)] and kernels


def test_their_name_goes_from_other_peoples_alerts(club):
    from app import app, db, GroupMembership, Notification
    ana, bo = club.ids['Anastasia'], club.ids['Bo']
    said = [{'headline': "Anastasia's in", 'detail': 'They joined with your link.', 'link': f'/people/{ana}'}, {'by': 'Stasia', 'title': 'Anastasia'},
            {'winners': ['Bo', 'Anastasia'], 'title': 'Heat'}]
    with app.app_context():
        GroupMembership.query.filter_by(user_id=ana).one().club_name = 'Stasia'
        db.session.add_all(Notification(user_id=bo, kind='challenge_open', payload_json=json.dumps(p)) for p in said)
        db.session.commit()
        erase(ana)
        now = [json.loads(n.payload_json) for n in Notification.query.filter_by(user_id=bo).order_by(Notification.id)]
    assert now == [{'headline': "A former member's in", 'detail': 'They joined with your link.', 'link': '/club'}, {'by': 'A former member', 'title': 'Anastasia'},      # (the film)
                   {'winners': ['Bo', 'A former member'], 'title': 'Heat'}]


def test_what_the_bot_has_up_about_them_comes_down(club):
    from app import app, db, DiscordDeletion, DiscordPost, Message, ShowtimeThread
    ana, bo = club.ids['Anastasia'], club.ids['Bo']
    now = datetime.now()
    with app.app_context():
        posts = [DiscordPost(group_id=1, kind=k, user_id=u, status=s, post_at=now, message_id=str(i), note=n) for i, (k, u, s, n) in enumerate((
            ('recap', ana, 'posted', f'2026-11:{ana}:'), ('rsvp', ana, 'pending', None), ('bingo', bo, 'posted', None), ('poll', ana, 'posted', None)))]
        db.session.add_all([*posts, ShowtimeThread(showtime_id=5, group_id=1, guild_id='900', channel_id='901', thread_id='77')])
        db.session.add_all([Message(user_id=ana, showtime_id=5, group_id=1, body='see you there', source='site', discord_message_id='501'),
                            Message(user_id=ana, showtime_id=5, group_id=1, body='typed there', source='discord', discord_message_id='502'),
                            Message(user_id=bo, showtime_id=5, group_id=1, body='me too', source='site', discord_message_id='503')])
        db.session.commit()
        erase(ana)
        assert [p.status for p in DiscordPost.query.order_by(DiscordPost.id)] == ['removing', 'cancelled', 'posted', 'posted']
        assert [d.discord_message_id for d in DiscordDeletion.query] == ['501'] and [m.body for m in Message.query] == ['me too']


def test_a_club_needs_an_admin(club):
    import leaving
    from app import app, db, User
    from refused import Refused
    c, _ = confirmed(club, 'Cy')
    assert [g['slug'] for g in c.get('/api/me/leaving').json['clubs']]
    r = c.delete('/api/me')
    assert r.status_code == 409 and r.json['code'] == 'last_admin' and c.get('/api/auth/me').json['user']['name'] == 'Cy'
    with app.app_context():
        with pytest.raises(Refused):
            leaving.erase(db.session.get(User, club.ids['Cy']))


def test_an_admin_who_took_them_out_still_has_to_let_them_in(club):
    """Deleting the account isn't a way back in."""
    from app import app, db, GroupMembership
    from helpers import H
    import joining
    ana = club.ids['Anastasia']
    with app.app_context():
        joining.leave(GroupMembership.query.filter_by(user_id=ana).one(), taken_out=True)
        erase(ana)
        m = GroupMembership.query.filter_by(user_id=ana).one()
        assert m.removed_discord_id == '9000' and m.status != 'active' and not m.club_name
    app.test_client().post('/api/internal/profile', headers=H, json={'discord_user_id': '9000', 'discord_name': 'Ana again', 'group_id': 1})
    with app.app_context():
        assert not [m for m in GroupMembership.query.filter_by(group_id=1, status='active') if m.user.discord_user_id == '9000']


def test_a_name_somebody_else_has_too_is_left(club):
    from app import app, db, GroupMembership, Notification
    ana, bo = club.ids['Anastasia'], club.ids['Bo']
    with app.app_context():
        GroupMembership.query.filter_by(user_id=ana).one().club_name = 'Bo'
        db.session.add_all(Notification(user_id=club.ids['Cy'], kind='member_edit', payload_json=json.dumps(p)) for p in (
            {'winners': ['Bo', 'Anastasia']}, {'headline': 'Went to Anastasia: The Musical', 'detail': 'By Anastasia'}))
        db.session.commit()
        erase(ana)
        now = [json.loads(n.payload_json) for n in Notification.query.filter_by(user_id=club.ids['Cy'], kind='member_edit').order_by(Notification.id)]
    assert now == [{'winners': ['Bo', 'A former member']}, {'headline': 'Went to Anastasia: The Musical', 'detail': 'By A former member'}] and bo


def test_what_they_wrote_in_the_channel_doesnt_bring_them_back(club):
    """Their old messages may not have been read yet, and they may go on talking there. Only using the bot makes them somebody new."""
    import stubs
    from app import app, db, DiscordServer, DiscordServerMember, Group, GroupMembership, Movie, User
    from helpers import H
    ana = club.ids['Anastasia']
    with app.app_context():
        db.session.get(Group, 1).count_posts = True
        DiscordServer.query.filter_by(group_id=1).delete()
        db.session.add_all([Movie(title='HEAT', release_year='1995'), DiscordServer(guild_id='900', group_id=1), DiscordServerMember(guild_id='900', discord_user_id='9000')])
        db.session.commit()
    c, who = app.test_client(), {'discord_user_id': '9000', 'discord_name': 'Anastasia', 'group_id': 1, 'guild_id': '900', 'create': '1'}
    room = {'group_id': 1, 'guild_id': '900', 'channel_id': '78'}
    at = lambda **ago: str(stubs._id_from(datetime.utcnow() - timedelta(**ago)))
    said = lambda mid: {**who, 'message_id': mid, 'text': 'watched Heat at home'}
    there = lambda: User.query.filter_by(discord_user_id='9000').count()
    with app.app_context():
        erase(ana)
    for path, body in (('older', {**room, 'what': 'typed', 'messages': [said(at(days=20))]}), ('missed', {**room, 'messages': [said(at(minutes=9))]}), ('message', said(at(seconds=5)))):
        r = c.post(f'/api/internal/stubs/{path}', headers=H, json=body)
        assert r.status_code == 200, (path, r.json)
        with app.app_context():
            assert there() == 0, path
    assert c.post('/api/internal/watch', headers=H, json={**who, 'title': 'HEAT', 'action': 'add'}).status_code == 200                 # they use it again
    with app.app_context():
        assert there() == 1 and GroupMembership.query.join(User, User.id == GroupMembership.user_id).filter(User.discord_user_id == '9000').count() == 1
    old, new = (c.post('/api/internal/stubs/older', headers=H, json={**room, 'what': 'typed', 'channel_id': ch, 'messages': [said(mid)]}) for ch, mid in (
        ('81', at(days=30)), ('82', at(seconds=-2))))
    with app.app_context():
        from app import Stub
        assert old.status_code == new.status_code == 200 and Stub.query.count() == 1                 # what they said before they left still isn't


def test_nobody_can_let_the_empty_one_back_in(club):
    from app import app, GroupMembership
    import joining
    ana, cy = club.ids['Anastasia'], client(club.ids['Cy'])
    slug = cy.get('/api/groups/by-id/1').json['slug']
    with app.app_context():
        joining.leave(GroupMembership.query.filter_by(user_id=ana).one(), taken_out=True)
        erase(ana)
    assert 'A former member' not in cy.get(f'/api/groups/{slug}/members').text
    assert cy.post(f'/api/groups/{slug}/members/{ana}/approve').status_code == 404
    with app.app_context():
        assert GroupMembership.query.filter_by(user_id=ana).one().removed_discord_id == '9000'


# ─── Only them ────────────────────────────────────────────────────────────────

def test_it_takes_a_link_from_their_email(club):
    from app import app, db, User
    c = client(club.ids['Anastasia'])
    assert c.delete('/api/me').status_code == 403 and c.get('/api/me/leaving').json['sure'] is False
    c, token = confirmed(club, 'Anastasia')
    assert club.mail[-1][0] == 'anastasia@gone.test' and 'Nothing is deleted until' in club.mail[-1][2]
    assert c.get('/api/me/leaving').json['sure'] and c.post('/api/auth/leaving', json={'token': token}).status_code == 400          # once
    assert c.post('/api/auth/verify', json={'token': token}).status_code == 400
    assert c.delete('/api/me').json == {'gone': True} and c.get('/api/auth/me').json['user'] is None
    with app.app_context():
        assert db.session.get(User, club.ids['Anastasia']).gone_at
    assert client(club.ids['Bo']).get(f"/api/users/{club.ids['Anastasia']}").status_code == 404


def test_being_sure_wears_off_and_isnt_somebody_elses(club, monkeypatch):
    c, _ = confirmed(club, 'Anastasia')
    now = time.time()
    monkeypatch.setattr(time, 'time', lambda: now + 16 * 60)
    assert c.delete('/api/me').status_code == 403
    monkeypatch.undo()
    with c.session_transaction() as s:
        s['sure'] = {'id': club.ids['Bo'], 'at': int(now)}
    assert c.delete('/api/me').status_code == 403


def test_a_link_opened_in_another_browser(club):
    from app import app
    client(club.ids['Anastasia']).post('/api/me/leaving/email')
    token = re.search(r'token=([\w-]+)', club.mail[-1][2])[1]
    other = app.test_client()
    assert other.post('/api/auth/leaving', json={'token': token}).json['user']['name'] == 'Anastasia'
    assert other.delete('/api/me').json == {'gone': True}
    assert other.post('/api/auth/leaving', json={'token': 'nonsense'}).status_code == 400 and other.post('/api/auth/leaving', json={}).status_code == 400


def test_a_sign_in_link_doesnt_make_them_sure(club):
    from app import app
    c = app.test_client()
    c.post('/api/auth/login', json={'email': 'anastasia@gone.test'})
    token = re.search(r'token=([\w-]+)', club.mail[-1][2])[1]
    assert c.post('/api/auth/leaving', json={'token': token}).status_code == 400
    c.post('/api/auth/verify', json={'token': token})
    assert c.delete('/api/me').status_code == 403


@pytest.mark.parametrize('who, sure', (('9000', True), ('9001', False)))
def test_or_discord_says_its_them(club, monkeypatch, who, sure):
    import app as core
    import requests
    monkeypatch.setattr(core, 'DISCORD_CLIENT_ID', 'id')
    monkeypatch.setattr(core, 'DISCORD_CLIENT_SECRET', 'secret')
    answer = lambda d: type('R', (), {'raise_for_status': lambda s: None, 'json': lambda s: d})()
    monkeypatch.setattr(requests, 'post', lambda *a, **k: answer({'access_token': 't'}))
    monkeypatch.setattr(requests, 'get', lambda *a, **k: answer({'id': who, 'username': 'x'}))
    c = client(club.ids['Anastasia'])
    there = c.get('/api/auth/discord/start?mode=sure&next=/delete-account')
    assert 'prompt=consent' in there.location
    back = c.get('/api/auth/discord/callback?code=1&state=' + re.search(r'state=([\w-]+)', there.location)[1])
    assert ('discord=sure' in back.location) is sure and '/delete-account' in back.location
    assert c.get('/api/me/leaving').json['sure'] is sure and c.get('/api/auth/me').json['user']['id'] == club.ids['Anastasia']


def test_a_guest_has_nothing_to_delete(club):
    from app import app
    c = app.test_client()
    c.post('/api/auth/guest')
    assert c.get('/api/me/leaving').status_code == 404 and c.delete('/api/me').status_code == 403


# ─── A backup from before ─────────────────────────────────────────────────────

def test_an_old_backup_doesnt_bring_them_back(club):
    import leaving
    from app import app, db, GroupMembership, User
    ana = club.ids['Anastasia']
    with app.app_context():
        was = {c.name: getattr(db.session.get(User, ana), 'own_name' if c.name == 'name' else c.name) for c in User.__table__.columns}
        erase(ana)
        assert club.backup.gone() == [(ana, str(was['created_at']))] and leaving.again() == 0
        u = db.session.get(User, ana)
        for k, v in was.items():
            setattr(u, 'own_name' if k == 'name' else k, v)
        db.session.add(GroupMembership(user_id=ana, group_id=1, status='active', role='admin'))
        GroupMembership.query.filter_by(user_id=club.ids['Cy']).one().role = 'member'               # they hadn't handed the club over yet
        db.session.commit()
    assert leaving.again() == 1
    with app.app_context():
        assert db.session.get(User, ana).own_name == 'A former member' and GroupMembership.query.filter_by(group_id=1, role='admin', status='active').count() == 1
        u = db.session.get(User, club.ids['Bo'])                      # a number that's somebody else's now is left alone
        club.backup.note_gone(u.id, 'another day')
        assert leaving.again() == 0 and u.own_name == 'Bo'


def test_one_that_stopped_halfway_is_written_down_at_the_next_start(club, monkeypatch):
    import leaving
    import media
    from app import app, db, User
    ana = club.ids['Anastasia']

    def full(*_):
        raise PermissionError('no')
    monkeypatch.setattr(media, 'delete', full)
    with app.app_context():
        erase(ana)                                                    # the picture's trouble isn't theirs
        assert db.session.get(User, ana).gone_at and [i for i, _ in club.backup.gone()] == [ana]
        (club.folder / 'gone.txt').unlink()
    assert leaving.again() == 0 and [i for i, _ in club.backup.gone()] == [ana]
    monkeypatch.setattr(club.backup, 'gone', full)
    assert leaving.again() == 0                                       # it can't be read: the site starts all the same


def test_a_club_only_they_were_in_goes_with_them(club):
    """They'd deleted it, then their account; the backup has both."""
    import leaving
    from app import app, db, Group, GroupMembership, User
    ana = club.ids['Anastasia']
    with app.app_context():
        u = db.session.get(User, ana)
        g = Group(name='Just me', slug='just-me', created_by=ana)
        db.session.add(g)
        db.session.flush()
        db.session.add(GroupMembership(user_id=ana, group_id=g.id, status='active', role='admin'))
        db.session.commit()
        club.backup.note_gone(ana, u.created_at)
    assert leaving.again() == 1
    with app.app_context():
        assert db.session.get(User, ana).gone_at and not Group.query.filter_by(slug='just-me').first() and db.session.get(Group, 1)


def test_their_photo_goes_from_the_backups_too(club, tmp_path):
    from app import app, db, User
    ana, name = club.ids['Anastasia'], 'a' * 32 + '.webp'
    for where in (tmp_path / 'instance' / 'media', club.folder / 'media'):
        where.mkdir(parents=True)
        (where / name).write_bytes(b'a face')
    with app.app_context():
        db.session.get(User, ana).avatar_url = f'/api/media/{name}'
        db.session.commit()
        erase(ana)
    assert not list(tmp_path.rglob('*.webp'))


# ─── Signing out everywhere ───────────────────────────────────────────────────

def test_every_other_browser_is_signed_out(club):
    from app import app, db, LoginToken, PushSubscription, User
    ana = club.ids['Anastasia']
    here, there, bo = client(ana), client(ana), client(club.ids['Bo'])
    app.test_client().post('/api/auth/login', json={'email': 'anastasia@gone.test'})
    unused = re.search(r'token=([\w-]+)', club.mail[-1][2])[1]
    with app.app_context():
        db.session.add_all(PushSubscription(user_id=u, endpoint=f'https://push.test/{n}', p256dh='k', auth='a') for u, n in ((ana, 'here'), (ana, 'there'), (club.ids['Bo'], 'bo')))
        db.session.commit()
    signed_in = lambda c: (c.get('/api/auth/me').json['user'] or {}).get('name')
    assert signed_in(there) == 'Anastasia'
    assert here.post('/api/me/sign-out-everywhere', json={'endpoint': 'https://push.test/here'}).status_code == 200
    assert (signed_in(here), signed_in(there), signed_in(bo)) == ('Anastasia', None, 'Bo')
    assert app.test_client().post('/api/auth/verify', json={'token': unused}).status_code == 400
    with app.app_context():
        assert sorted(p.endpoint for p in PushSubscription.query) == ['https://push.test/bo', 'https://push.test/here'] and LoginToken and User
