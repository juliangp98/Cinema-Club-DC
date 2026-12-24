"""Club invites and who a browser is signed in as: nobody joins a club, or is
signed in, unless they said so themselves."""
import re
from datetime import datetime, timedelta

import pytest

from helpers import client, setup_db


@pytest.fixture
def mail(monkeypatch):
    """Emails that would have been sent: [(to, subject, html)]."""
    import app as A
    sent = []
    monkeypatch.setattr(A, 'send_email', lambda to, subject, html: sent.append((to, subject, html)) or True)
    return sent


@pytest.fixture
def club(mail):
    """Mallory runs a club; Vic, Ona (in no club) have accounts."""
    from app import app, db, Group, GroupMembership, User
    setup_db()
    with app.app_context():
        us = {n: User(name=n, email=f'{n.lower()}@inv.test', is_active=True, letterboxd_username=f'{n}lb', letterboxd_sync=True)
              for n in ('Mallory', 'Vic', 'Ona')}
        g = Group(name="Mallory's Club", slug='mallorys', is_public=True)
        db.session.add_all([*us.values(), g])
        db.session.flush()
        db.session.add(GroupMembership(user_id=us['Mallory'].id, group_id=g.id, role='admin', status='active'))
        db.session.commit()
        return {'G': g.id, **{n: u.id for n, u in us.items()}}


def invite(club, email, who='Mallory'):
    return client(club[who]).post('/api/admin/invite', json={'email': email, 'group_id': club['G']})


def link(mail):
    return re.search(r'/invite/([\w-]+)', mail[-1][2]).group(1)


def me(c):
    return c.get('/api/auth/me').json['user']


def status(club, uid):
    from app import app, GroupMembership
    with app.app_context():
        m = GroupMembership.query.filter_by(user_id=uid, group_id=club['G']).first()
        return m and m.status


# ─── Someone with an account ─────────────────────────────────────────────────

def test_an_account_is_only_in_once_it_says_yes(club, mail):
    r = invite(club, 'vic@inv.test')
    assert r.status_code == 200 and r.json['status'] == 'invited' and status(club, club['Vic']) == 'invited'
    assert '/groups' in mail[-1][2] and '/invite/' not in mail[-1][2]                    # no link that signs anyone in
    admin = client(club['Mallory'])
    assert admin.post(f"/api/groups/mallorys/members/{club['Vic']}/edit", json={'do': 'letterboxd', 'username': 'vic'}).status_code == 404
    assert admin.get(f"/api/people/{club['Vic']}").status_code in (403, 404)
    [row] = [m for m in admin.get('/api/groups/mallorys/members').json if m['status'] == 'invited']
    assert row['user'] == {'id': None, 'name': 'vic@inv.test'}                           # the address typed, not who it is
    assert 'pending' not in admin.get('/api/groups/mallorys').json
    vic = client(club['Vic'])
    assert vic.get('/api/groups').json == [] and [g['name'] for g in vic.get('/api/me/invites').json] == ["Mallory's Club"]
    assert vic.post('/api/groups/mallorys/invite', json={'accept': True}).json['status'] == 'active'
    assert [g['slug'] for g in vic.get('/api/groups').json] == ['mallorys'] and vic.get('/api/me/invites').json == []


def test_saying_no_and_withdrawing(club):
    vic = client(club['Vic'])
    invite(club, 'vic@inv.test')
    assert vic.post('/api/groups/mallorys/invite', json={}).json['status'] == 'declined' and status(club, club['Vic']) is None
    assert vic.post('/api/groups/mallorys/invite', json={'accept': True}).status_code == 404
    invite(club, 'vic@inv.test')
    admin = client(club['Mallory'])
    [row] = [m for m in admin.get('/api/groups/mallorys/members').json if m['status'] == 'invited']
    assert admin.delete(f"/api/groups/mallorys/members/{club['Vic']}").status_code == 404    # so it can't be asked who that is
    assert vic.delete(f"/api/groups/mallorys/invites/{row['id']}").status_code == 403
    assert admin.delete(f"/api/groups/mallorys/invites/{row['id']}").status_code == 200
    assert admin.delete(f"/api/groups/mallorys/invites/{row['id']}").status_code == 404
    assert vic.post('/api/groups/mallorys/invite', json={'accept': True}).status_code == 404 and status(club, club['Vic']) is None


def test_asking_to_join_and_an_invite_meet(club):
    client(club['Vic']).post('/api/groups/mallorys/join')
    assert status(club, club['Vic']) == 'pending' and invite(club, 'vic@inv.test').json['status'] == 'joined'
    assert status(club, club['Vic']) == 'active' and invite(club, 'vic@inv.test').status_code == 409
    invite(club, 'ona@inv.test')
    assert client(club['Ona']).post('/api/groups/mallorys/join').status_code == 200 and status(club, club['Ona']) == 'active'


def test_only_admins_invite_and_see_invites(club):
    from app import app, db, GroupMembership
    with app.app_context():
        db.session.add(GroupMembership(user_id=club['Ona'], group_id=club['G'], role='organizer', status='active'))
        db.session.commit()
    client(club['Vic']).post('/api/groups/mallorys/join')
    invite(club, 'new@inv.test')
    assert invite(club, 'x@inv.test', 'Ona').status_code == 403 and invite(club, 'x@inv.test', 'Vic').status_code == 403
    seen = {m['status'] for m in client(club['Ona']).get('/api/groups/mallorys/members').json}
    assert seen == {'active', 'pending'}                                                  # organizers answer join requests


# ─── Someone without one: the emailed link ───────────────────────────────────

def test_only_the_address_gets_the_link(club, mail):
    r = invite(club, 'new@inv.test')
    assert link(mail) not in r.get_data(as_text=True) and 'http' not in r.get_data(as_text=True)
    c = client()
    assert c.get(f'/api/auth/invite/{link(mail)}').json['club']['name'] == "Mallory's Club"
    assert c.post('/api/auth/accept-invite', json={'token': link(mail), 'name': ' '}).status_code == 400
    r = c.post('/api/auth/accept-invite', json={'token': link(mail), 'name': 'Newt'})
    assert r.status_code == 200 and me(c)['name'] == 'Newt' and status(club, me(c)['id']) == 'active'
    again = client().post('/api/auth/accept-invite', json={'token': link(mail), 'name': 'Thief'})
    assert again.status_code == 404 and again.json['code'] == 'expired'                   # it works once


def test_a_link_expires_and_a_new_one_replaces_it(club, mail):
    from app import app, db, LoginToken
    invite(club, 'new@inv.test')
    first = link(mail)
    invite(club, 'new@inv.test')
    assert client().get(f'/api/auth/invite/{first}').status_code == 404
    with app.app_context():
        LoginToken.query.filter_by(purpose='invite').update({'expires_at': datetime.utcnow() - timedelta(minutes=1)})
        db.session.commit()
    assert client().post('/api/auth/accept-invite', json={'token': link(mail), 'name': 'Late'}).status_code == 404


def test_an_invite_link_is_never_a_sign_in_link(club, mail):
    invite(club, 'new@inv.test')
    token = link(mail)
    assert client().post('/api/auth/verify', json={'token': token}).status_code == 400
    c = client()                                                       # they sign up by email instead, with the same address
    c.post('/api/auth/signup', json={'email': 'new@inv.test', 'name': 'Newt'})
    signup = re.search(r'token=([\w-]+)', mail[-1][2]).group(1)
    assert c.post('/api/auth/verify', json={'token': signup}).status_code == 200
    assert status(club, me(c)['id']) == 'invited' and len(c.get('/api/me/invites').json) == 1        # still theirs to answer
    r = client().post('/api/auth/accept-invite', json={'token': token, 'name': 'Someone'})
    assert (r.status_code, r.json['code']) == (409, 'sign_in')


def test_opened_where_someone_is_signed_in(club, mail):
    """The account they already use joins; the one made for the address goes."""
    from app import app, User
    invite(club, 'vic.other@inv.test')
    vic = client(club['Vic'])
    assert vic.post('/api/auth/accept-invite', json={'token': link(mail)}).status_code == 200
    assert me(vic)['id'] == club['Vic'] and status(club, club['Vic']) == 'active'
    with app.app_context():
        assert User.query.filter_by(email='vic.other@inv.test').first() is None


@pytest.mark.parametrize('by', ['Vic', 'Mallory'])
def test_somebody_elses_link_isnt_a_way_back_in(club, mail, by):
    """For somebody who left, or was taken out. Their own invite is."""
    vic = client(club['Vic'])
    invite(club, 'vic@inv.test')
    vic.post('/api/groups/mallorys/invite', json={'accept': True})
    assert client(club[by]).delete(f"/api/groups/mallorys/members/{club['Vic']}").status_code == 200
    invite(club, 'vic.other@inv.test')
    r = vic.post('/api/auth/accept-invite', json={'token': link(mail)})
    assert r.status_code == 403 and 'sent to someone else' in r.json['error'] and status(club, club['Vic']) == 'removed'
    assert client().post('/api/auth/accept-invite', json={'token': link(mail), 'name': 'Newt'}).status_code == 200       # still good for who it's for
    invite(club, 'vic@inv.test')
    vic.post('/api/groups/mallorys/invite', json={'accept': True})
    assert status(club, club['Vic']) == 'active'


def test_a_guest_brings_their_plans(club, mail):
    from app import app, db, Showtime, Theatre, Movie, Watchlist
    with app.app_context():
        m = Movie(title='GUEST PICK')
        db.session.add(m)
        db.session.commit()
        mid = m.id
    invite(club, 'new@inv.test')
    c = client()
    gid = c.post('/api/auth/guest').json['user']['id']
    with app.app_context():
        db.session.add(Watchlist(user_id=gid, movie_id=mid))
        db.session.commit()
    c.post('/api/auth/accept-invite', json={'token': link(mail), 'name': 'Newt'})
    with app.app_context():
        assert me(c)['id'] != gid and Watchlist.query.filter_by(user_id=me(c)['id'], movie_id=mid).count() == 1


def test_one_clubs_link_doesnt_join_another(club, mail):
    from app import app, db, Group, GroupMembership
    with app.app_context():
        g = Group(name='Other', slug='other')
        db.session.add(g)
        db.session.flush()
        db.session.add(GroupMembership(user_id=club['Ona'], group_id=g.id, role='admin', status='active'))
        db.session.commit()
        gid = g.id
    invite(club, 'new@inv.test')
    client(club['Ona']).post('/api/admin/invite', json={'email': 'new@inv.test', 'group_id': gid})
    c = client()
    c.post('/api/auth/accept-invite', json={'token': link(mail), 'name': 'Newt'})
    assert [g['slug'] for g in c.get('/api/groups').json] == ['other'] and [g['slug'] for g in c.get('/api/me/invites').json] == ['mallorys']


def test_invite_emails_are_capped(club, mail):
    got = [invite(club, 'vic@inv.test').status_code for _ in range(5)]
    assert got == [200, 200, 200, 429, 429] and len(mail) == 3                             # per address
    assert [invite(club, f'p{i}@inv.test').status_code for i in range(20)].count(200) == 17   # per admin
    r = client(club['Vic']).post('/api/auth/login', json={'email': 'vic@inv.test'})
    assert r.status_code == 200                                                            # their sign-in emails still work


def test_a_new_club_doesnt_reset_the_caps(club, mail):
    ona, codes = client(club['Ona']), []
    for i in range(2):
        g = ona.post('/api/groups', json={'name': f'Spam {i}'}).json
        codes += [ona.post('/api/admin/invite', json={'email': 'vic@inv.test', 'group_id': g['id']}).status_code for _ in range(3)]
        ona.post('/api/admin/invite', json={'email': f'new{i}@inv.test', 'group_id': g['id']})
        assert ona.delete(f"/api/groups/{g['slug']}").status_code == 200
        assert client().get(f'/api/auth/invite/{link(mail)}').status_code == 404               # its links stop with it
    assert codes == [200, 200, 200, 429, 429, 429]


def test_invites_from_before(club):
    """Links sent before they expired stop working; the person is still invited."""
    from app import app, db, GroupMembership, User, migrate
    with app.app_context():
        u = User(name='old', email='old@inv.test', invite_token='old-token', is_active=False)
        db.session.add(u)
        db.session.flush()
        db.session.add(GroupMembership(user_id=u.id, group_id=club['G'], status='pending'))
        db.session.commit()
        uid = u.id
        User.query.filter_by(id=uid).update({'session_key': None})
        db.session.commit()
        migrate()
        db.session.expire_all()
        assert db.session.get(User, uid).invite_token is None
        assert db.session.get(User, uid).session_key            # so a deleted account's old cookie never opens it
    assert status(club, uid) == 'invited' and client().get('/api/auth/invite/old-token').status_code == 404


def test_the_email_not_going_out_is_said(club, monkeypatch):
    import app as A
    monkeypatch.setattr(A, 'send_email', lambda *a: False)
    r = invite(club, 'vic@inv.test')
    assert "couldn't email" in r.json['message'] and len(client(club['Vic']).get('/api/me/invites').json) == 1


# ─── Whose browser this is ───────────────────────────────────────────────────

def test_a_deleted_accounts_browser_isnt_the_next_accounts(club):
    from app import app, db, User
    import accounts
    with app.app_context():
        u = User(name='Leaver', email='leaver@inv.test', is_active=True)
        db.session.add(u)
        db.session.commit()
        old = u.id
    left = client(old)
    assert me(left)['name'] == 'Leaver'
    with app.app_context():
        accounts.delete_account(db.session.get(User, old))
        db.session.commit()
    assert client(club['Vic']).get('/api/groups').status_code == 200 and left.get('/api/groups').status_code == 401
    left = client(old)                                                # (as it was: a cookie for that id)
    with left.session_transaction() as s:
        s['key'] = 'the-old-ones'
    with app.app_context():
        new = User(name='Next', email='next@inv.test', is_active=True)
        db.session.add(new)
        db.session.commit()
        assert new.id == old                                          # SQLite hands the id out again
    assert me(left) is None and left.get('/api/groups').status_code == 401


def test_browsers_signed_in_before_keys_stay_signed_in(club):
    from app import app, db, User
    with app.app_context():
        db.session.get(User, club['Vic']).session_key = None          # an account from before
        db.session.commit()
    old, fresh = client(), client(club['Vic'])
    with old.session_transaction() as s:
        s['user_id'] = club['Vic']                                     # a cookie from before has no key
    assert me(old)['id'] == me(fresh)['id'] == club['Vic']
    with old.session_transaction() as s:
        s.clear()
        s['user_id'] = club['Ona']                                     # but opens nothing made since
    assert me(old) is None


def test_asking_for_someone_elses_link_gets_no_way_in(club, mail):
    """A guest asks for a sign-up link to another person's address; that person opens it."""
    asker, owner = client(), client()
    asker.post('/api/auth/guest')
    asker.post('/api/auth/signup', json={'email': 'target@inv.test', 'name': 'Target'})
    token = re.search(r'token=([\w-]+)', mail[-1][2]).group(1)
    owner.post('/api/auth/verify', json={'token': token})
    assert me(owner)['email'] == 'target@inv.test' and me(asker) is None


def test_signing_up_in_the_same_browser_keeps_you_in(club, mail):
    c = client()
    gid = c.post('/api/auth/guest').json['user']['id']
    c.post('/api/auth/signup', json={'email': 'keep@inv.test', 'name': 'Keeper'})
    c.post('/api/auth/verify', json={'token': re.search(r'token=([\w-]+)', mail[-1][2]).group(1)})
    assert me(c)['id'] == gid and me(c)['email'] == 'keep@inv.test' and not me(c)['is_guest']
    c.post('/api/auth/logout')
    assert me(c) is None
