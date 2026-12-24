"""The basics: email sign-in, profiles, clubs (create, join, approve), RSVPs,
watchlists, reactions, comments, and the internal API's lock.

Written in the suite's preferred style: small tests, each on a fresh database
(see conftest.py), sharing setup through the helpers below.
"""
from datetime import datetime, timedelta

import pytest

from helpers import H, client, setup_db


@pytest.fixture
def world():
    """A club with an admin and a member, an outsider, and a screening next week."""
    from app import app, db, User, Group, GroupMembership, Showtime, Movie, Theatre
    setup_db()
    with app.app_context():
        th = Theatre.query.filter_by(slug='afi').first()
        m = Movie(title='BASICS FILM', runtime_minutes=100)
        db.session.add(m)
        db.session.flush()
        s = Showtime(movie_id=m.id, theatre_id=th.id, start_time=datetime.now() + timedelta(days=3))
        g = Group(name='Basics Club', slug='basics-club', is_public=True)
        users = [User(email=f'{n}@basics.test', name=n.title(), is_active=True) for n in ('admin', 'member', 'outsider', 'friend')]
        db.session.add_all([s, g, *users])
        db.session.flush()
        db.session.add_all([GroupMembership(user_id=users[0].id, group_id=g.id, role='admin', status='active'),
                            GroupMembership(user_id=users[1].id, group_id=g.id, role='member', status='active')])
        db.session.commit()
        return {'admin': users[0].id, 'member': users[1].id, 'outsider': users[2].id, 'friend': users[3].id,
                'group': g.id, 'slug': g.slug, 'showtime': s.id, 'movie': m.id}


@pytest.fixture
def mailbox(monkeypatch):
    """Sign-in emails, caught instead of sent: [(email, link, purpose)]."""
    import app as A
    sent = []
    monkeypatch.setattr(A, 'email_signin_link', lambda email, link, purpose: sent.append((email, link, purpose)) or True)
    return sent


def token_of(link):
    return link.split('token=', 1)[1]


# ─── Signing in ───────────────────────────────────────────────────────────────

def test_sign_up_by_email(mailbox):
    setup_db()
    c = client()
    assert c.post('/api/auth/signup', json={'email': 'New@Person.test', 'name': 'New Person'}).status_code == 200
    (email, link, purpose), = mailbox
    assert (email, purpose) == ('new@person.test', 'signup')
    r = c.post('/api/auth/verify', json={'token': token_of(link)})
    assert r.status_code == 200 and r.json['user']['name'] == 'New Person'
    assert c.get('/api/auth/me').json['user']['email'] == 'new@person.test'


def test_sign_in_link_is_single_use(mailbox):
    setup_db()
    c = client()
    c.post('/api/auth/signup', json={'email': 'once@person.test', 'name': 'Once'})
    token = token_of(mailbox[0][1])
    assert c.post('/api/auth/verify', json={'token': token}).status_code == 200
    assert client().post('/api/auth/verify', json={'token': token}).status_code == 400
    assert client().post('/api/auth/verify', json={'token': 'made-up'}).status_code == 400


def test_sign_in_needs_an_account_and_signup_rejects_duplicates(world, mailbox):
    c = client()
    assert c.post('/api/auth/login', json={'email': 'nobody@basics.test'}).status_code == 404
    assert c.post('/api/auth/signup', json={'email': 'member@basics.test', 'name': 'Again'}).status_code == 409
    assert c.post('/api/auth/signup', json={'email': 'not-an-email', 'name': 'X'}).status_code == 400
    assert c.post('/api/auth/login', json={'email': 'member@basics.test'}).status_code == 200
    r = c.post('/api/auth/verify', json={'token': token_of(mailbox[-1][1])})
    assert r.json['user']['id'] == world['member']


def test_sign_in_emails_are_rate_limited(world, mailbox):
    codes = [client().post('/api/auth/login', json={'email': 'member@basics.test'}).status_code for _ in range(7)]
    assert codes[:5] == [200] * 5 and codes[5] == 429


def test_sign_out(world):
    c = client(world['member'])
    assert c.get('/api/auth/me').json['user']['id'] == world['member']
    c.post('/api/auth/logout')
    assert c.get('/api/auth/me').json['user'] is None


# ─── Profiles ─────────────────────────────────────────────────────────────────

def test_profile_update_cleans_input(world):
    c = client(world['member'])
    r = c.put('/api/auth/profile', json={'name': '  Member Prime  ', 'avatar_color': '#000000', 'genres': 'horror,NOPE,comedy',
                                          'bio': 'x' * 900, 'letterboxd_username': 'mem ber!'}).json['user']
    assert r['name'] == 'Member Prime'
    assert r['avatar_color'] != '#000000'                      # only the palette's colors
    assert c.get('/api/me/taste').json['genres'] == ['comedy', 'horror']
    assert len(r['bio']) == 500 and r['letterboxd_username'] == ''      # connected on its own, once it's checked


# ─── Clubs ────────────────────────────────────────────────────────────────────

def test_creating_a_club_makes_you_its_admin(world):
    c = client(world['outsider'])
    r = c.post('/api/groups', json={'name': 'Outsider Club', 'theatres': ['afi', 'not-a-theatre']})
    assert r.status_code == 201 and r.json['theatres'] == ['afi']
    mine = c.get('/api/groups').json
    assert [(g['name'], g['role']) for g in mine] == [('Outsider Club', 'admin')]
    assert c.post('/api/groups', json={'name': 'Outsider Club'}).status_code == 409


def test_joining_needs_an_admins_approval(world):
    out, admin, member = client(world['outsider']), client(world['admin']), client(world['member'])
    slug, uid = world['slug'], world['outsider']
    assert out.post(f'/api/groups/{slug}/join').status_code == 202
    assert out.get(f'/api/groups/{slug}/members').status_code == 403            # pending isn't in yet
    assert not any(m['user']['id'] == uid for m in member.get(f'/api/groups/{slug}/members').json)   # members don't see requests
    assert any(m['user']['id'] == uid and m['status'] == 'pending' for m in admin.get(f'/api/groups/{slug}/members').json)
    assert member.post(f'/api/groups/{slug}/members/{uid}/approve').status_code == 403
    assert admin.post(f'/api/groups/{slug}/members/{uid}/approve').status_code == 200
    assert out.get(f'/api/groups/{slug}/members').status_code == 200


def test_denied_and_removed_members_lose_access(world):
    out, admin = client(world['outsider']), client(world['admin'])
    slug = world['slug']
    out.post(f'/api/groups/{slug}/join')
    admin.post(f'/api/groups/{slug}/members/{world["outsider"]}/deny')
    assert out.get(f'/api/groups/{slug}/members').status_code == 403
    assert admin.delete(f'/api/groups/{slug}/members/{world["member"]}').status_code == 200
    assert client(world['member']).get(f'/api/groups/{slug}/members').status_code == 403


def test_private_clubs_are_not_listed(world):
    client(world['admin']).post('/api/groups', json={'name': 'Hidden Club', 'is_public': False})
    names = [g['name'] for g in client(world['outsider']).get('/api/groups/discover').json['groups']]
    assert 'Basics Club' in names and 'Hidden Club' not in names


# ─── RSVPs, watchlists, reactions, comments ──────────────────────────────────

def test_rsvp_going_maybe_and_clear(world):
    m = client(world['member'])
    body = {'showtime_id': world['showtime'], 'group_id': world['group']}
    d = m.post('/api/rsvp', json={**body, 'status': 'going'}).json
    assert d['user_rsvp'] == 'going' and [a['name'] for a in d['attendees']] == ['Member']
    d = m.post('/api/rsvp', json={**body, 'status': 'maybe'}).json
    assert d['user_rsvp'] == 'maybe' and d['attendees'] == [] and [a['name'] for a in d['maybes']] == ['Member']
    assert m.post('/api/rsvp', json={**body, 'status': None}).json['user_rsvp'] is None
    assert m.post('/api/rsvp', json={**body, 'status': 'sideways'}).status_code == 400


def test_rsvp_needs_club_membership(world):
    out = client(world['outsider'])
    r = out.post('/api/rsvp', json={'showtime_id': world['showtime'], 'group_id': world['group'], 'status': 'going'})
    assert r.status_code == 403
    assert client().post('/api/rsvp', json={'showtime_id': world['showtime'], 'status': 'going'}).status_code == 401


def test_watchlist_add_list_remove(world):
    m = client(world['member'])
    assert m.post('/api/watchlist', json={'movie_id': world['movie']}).json['watching'] is True
    assert [i['movie']['id'] for i in m.get('/api/watchlist').json] == [world['movie']]
    assert m.post('/api/watchlist', json={'movie_id': world['movie']}).json['watching'] is False
    assert m.get('/api/watchlist').json == []
    assert m.post('/api/watchlist', json={'movie_id': 999999}).status_code == 404


def test_reactions_toggle(world):
    from app import CINEMA_EMOJIS
    m = client(world['member'])
    body = {'showtime_id': world['showtime'], 'group_id': world['group'], 'emoji': CINEMA_EMOJIS[0]}
    on = m.post('/api/reactions', json=body).json
    assert on[CINEMA_EMOJIS[0]]['count'] == 1 and on[CINEMA_EMOJIS[0]]['user_reacted']
    assert m.post('/api/reactions', json=body).json == {}
    assert m.post('/api/reactions', json={**body, 'emoji': '🦖'}).status_code == 400
    assert client(world['outsider']).post('/api/reactions', json=body).status_code == 403


def test_comments_post_list_delete(world):
    m, a = client(world['member']), client(world['admin'])
    q = {'showtime_id': world['showtime'], 'group_id': world['group']}
    r = m.post('/api/messages', json={**q, 'body': 'See you there'})
    assert r.status_code == 201 and r.json['can_delete']
    assert [x['body'] for x in a.get('/api/messages', query_string=q).json] == ['See you there']
    assert a.delete(f"/api/messages/{r.json['id']}").status_code in (403, 404)          # not yours
    assert m.post('/api/messages', json={**q, 'body': '   '}).status_code == 400
    assert m.post('/api/messages', json={**q, 'body': 'x' * 2001}).status_code == 400
    assert m.delete(f"/api/messages/{r.json['id']}").status_code == 200
    assert a.get('/api/messages', query_string=q).json == []
    assert client(world['outsider']).get('/api/messages', query_string=q).status_code == 403


# ─── The internal API ─────────────────────────────────────────────────────────

@pytest.mark.parametrize('path', ['/api/internal/showtimes', '/api/internal/digest'])
def test_internal_api_needs_the_token(world, path):
    c = client()
    assert c.get(path).status_code == 403
    assert c.get(path, headers={'X-Internal-Token': 'wrong'}).status_code == 403
    assert c.get(path, query_string={'group_id': 1, 'public': 1}, headers=H).status_code == 200


# ─── The same tap twice ───────────────────────────────────────────────────────

def racing(monkeypatch, other):
    """The next commit loses a race: `other()` runs in another connection just
    before it (what two servers do with two taps at once)."""
    import app as A
    real, state = A.db.session.commit, {'raced': False}

    def commit():
        if not state['raced']:
            state['raced'] = True
            A.db.session.rollback()          # SQLite: one writer at a time; ours comes second
            other()
            raise A.IntegrityError('INSERT', {}, Exception('UNIQUE constraint failed'))
        return real()
    monkeypatch.setattr(A.db.session, 'commit', commit)


@pytest.mark.parametrize('personal', [False, True])
def test_two_taps_on_going_at_once_make_one_rsvp(world, monkeypatch, personal):
    import app as A
    gid = None if personal else world['group']

    def other():
        with A.db.engine.begin() as con:
            con.execute(A.RSVP.__table__.insert().values(user_id=world['member'], showtime_id=world['showtime'], group_id=gid,
                                                         status='maybe'))
    with A.app.app_context():
        user = A.db.session.get(A.User, world['member'])
        racing(monkeypatch, other)
        _, err = A.apply_rsvp(user, world['showtime'], 'going', gid)
        assert err is None
        assert [r.status for r in A.RSVP.query.filter_by(user_id=world['member'])] == ['going']


def test_a_personal_plan_is_one_per_screening(world):
    """No club never equals no club, so the table's own rule let these through."""
    from app import app, db, IntegrityError, RSVP
    with app.app_context():
        db.session.add_all([RSVP(user_id=world['member'], showtime_id=world['showtime'], status=s) for s in ('going', 'maybe')])
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_two_check_ins_at_once_make_one(world, monkeypatch):
    import app as A
    with A.app.app_context():
        A.Showtime.query.filter_by(id=world['showtime']).update({'start_time': datetime.now() - timedelta(hours=5)})
        A.db.session.commit()

        def other():
            with A.db.engine.begin() as con:
                con.execute(A.Attendance.__table__.insert().values(user_id=world['member'], showtime_id=world['showtime']))
        user = A.db.session.get(A.User, world['member'])
        racing(monkeypatch, other)
        _, err = A.set_attendance(user, world['showtime'], 'went', 'site')
        assert err is None and [a.status for a in A.Attendance.query.all()] == ['went']


# ─── Clubs: names, addresses, who sees them ──────────────────────────────────

def test_any_name_makes_a_club_you_can_open(world):
    c = client(world['member'])
    for name in ('映画クラブ', '🎬🍿', '¡¿?!', 'Discover', 'By ID'):
        made = c.post('/api/groups', json={'name': name})
        assert made.status_code == 201, name
        assert c.get(f"/api/groups/{made.json['slug']}").json['name'] == name
    assert c.post('/api/groups', json={'name': '映画クラブ'}).status_code == 201           # the same name, its own address
    for nothing in (None, '', '   '):
        assert c.post('/api/groups', json={'name': nothing}).status_code == 400
    assert c.post('/api/groups', json={'name': 'x' * 300}).json['name'] == 'x' * 100


def test_an_invite_only_club_shows_itself_to_its_people(world):
    from app import app, db, Group, GroupMembership
    with app.app_context():
        db.session.get(Group, world['group']).is_public = False
        db.session.commit()
    urls = [f"/api/groups/{world['slug']}", f"/api/groups/by-id/{world['group']}"]
    seen = lambda who: [client(world[who]).get(u).status_code for u in urls]
    assert seen('member') == [200, 200] and seen('outsider') == [404, 404]
    out = client(world['outsider'])
    for method, path in (('post', '/join'), ('get', '/members'), ('get', '/discord'), ('get', '/game-posts'), ('put', ''), ('delete', ''),
                         ('delete', f"/members/{world['outsider']}"), ('post', '/photo')):
        real, none = (getattr(out, method)(f'/api/groups/{slug}{path}', json={}) for slug in (world['slug'], 'no-such-club'))
        assert (real.status_code, real.json) == (none.status_code, none.json), f'{method} {path} gives the club away'
    for status, code in (('invited', 200), ('removed', 404)):
        with app.app_context():
            GroupMembership.query.filter_by(user_id=world['outsider']).delete()
            db.session.add(GroupMembership(user_id=world['outsider'], group_id=world['group'], status=status))
            db.session.commit()
        assert seen('outsider') == [code, code], status


def test_someone_elses_kernels_need_a_club_in_common(world):
    assert client(world['admin']).get(f"/api/users/{world['member']}/kernels").status_code == 200
    assert client(world['outsider']).get(f"/api/users/{world['member']}/kernels").status_code == 403


# ─── Taken out of a club ──────────────────────────────────────────────────────

def bot_token():
    from app import INTERNAL_API_TOKEN
    return {'X-Internal-Token': INTERNAL_API_TOKEN}


def bot_use(world, discord_id):
    """They use the bot in the club's Discord server."""
    from app import app, db, DiscordServer, INTERNAL_API_TOKEN
    with app.app_context():
        db.session.merge(DiscordServer(guild_id='77', group_id=world['group']))
        db.session.commit()
    return client().get(f"/api/internal/profile?discord_user_id={discord_id}&create=1&group_id={world['group']}&guild_id=77",
                        headers={'X-Internal-Token': INTERNAL_API_TOKEN})


def test_a_removed_member_stays_out_until_asked_back(world):
    from app import app, db, GroupMembership, RSVP, User
    admin, member = client(world['admin']), client(world['member'])
    with app.app_context():
        db.session.get(User, world['member']).discord_user_id = '7788'
        db.session.commit()
    member.post('/api/rsvp', json={'showtime_id': world['showtime'], 'group_id': world['group'], 'status': 'going'})
    status = lambda: [m['status'] for m in admin.get(f"/api/groups/{world['slug']}/members").json if m['user']['id'] == world['member']]
    where = lambda: (db.session.expire_all(), [(r.group_id, r.status) for r in RSVP.query.filter_by(user_id=world['member'])])[1]

    assert admin.delete(f"/api/groups/{world['slug']}/members/{world['member']}").status_code == 200
    with app.app_context():
        assert where() == [(None, 'going')]                      # still their plan, off the club's list
    assert bot_use(world, '7788').status_code == 200 and status() == ['removed']          # the bot works; the club stays closed
    assert member.get('/api/groups').json == []
    assert member.get(f"/api/groups/{world['slug']}/members").status_code == 403

    assert member.post(f"/api/groups/{world['slug']}/join").status_code == 202 and status() == ['pending']
    assert bot_use(world, '7788').status_code == 200 and status() == ['pending']          # using the bot isn't an answer
    member.delete(f"/api/groups/{world['slug']}/members/{world['member']}")               # nor is asking and taking it back
    assert bot_use(world, '7788').status_code == 200 and status() == ['removed']
    member.post(f"/api/groups/{world['slug']}/join")
    admin.post(f"/api/groups/{world['slug']}/members/{world['member']}/deny")
    assert bot_use(world, '7788').status_code == 200 and status() == ['removed']
    member.post(f"/api/groups/{world['slug']}/join")
    admin.post(f"/api/groups/{world['slug']}/members/{world['member']}/approve")
    assert status() == ['active']
    with app.app_context():
        assert GroupMembership.query.filter_by(user_id=world['member']).one().role == 'member'


def test_somebody_who_left_is_out_for_the_bot_too(world):
    """Being in the club's Discord server doesn't put them back in, or show them to it. They ask, and somebody says yes."""
    from app import app, db, Group, GroupMembership, User, on_discord, present_user_ids
    admin, member = client(world['admin']), client(world['member'])
    with app.app_context():
        db.session.get(User, world['member']).discord_user_id = '7788'
        db.session.get(User, world['admin']).discord_user_id = '7711'
        db.session.commit()
    club = f"/api/groups/{world['slug']}"
    rows = lambda: [m for m in admin.get(f'{club}/members').json if m['user']['id'] == world['member']]
    seen = lambda: (on_discord(db.session.get(User, world['member']), world['group']), world['member'] in present_user_ids(world['group']))
    bot_use(world, '7711'), bot_use(world, '7788')
    with app.app_context():
        assert seen() == (True, True)

    assert member.delete(f"{club}/members/{world['member']}").status_code == 200
    assert bot_use(world, '7788').status_code == 200 and [m['status'] for m in rows()] == ['removed']
    assert 'was_removed' not in rows()[0] and rows()[0]['left_before']          # nobody took them out
    with app.app_context():
        assert seen() == (False, False)
    assert member.get('/api/groups').json == [] and member.get(f'{club}/members').status_code == 403
    looked_up = client().get(f"/api/internal/profile?discord_user_id=7711&member_discord_id=7788&group_id={world['group']}", headers=bot_token())
    assert looked_up.status_code == 404 and looked_up.json['error'] == 'unknown_member'

    for came_to_nothing in (lambda: member.delete(f"{club}/members/{world['member']}"), lambda: admin.post(f"{club}/members/{world['member']}/deny")):
        assert member.post(f'{club}/join').status_code == 202
        bot_use(world, '7788')
        assert [m['status'] for m in rows()] == ['pending']                     # using the bot isn't an answer
        came_to_nothing()
        bot_use(world, '7788')
        assert [m['status'] for m in rows()] == ['removed']
    member.post(f'{club}/join')
    assert admin.post(f"{club}/members/{world['member']}/approve").status_code == 200
    with app.app_context():
        assert seen() == (True, True)
        me = GroupMembership.query.filter_by(user_id=world['member'], group_id=world['group']).one()
        assert me.status == 'active' and me.left_at is None


def test_an_organizer_lets_back_in_who_left_once_they_ask(world):
    from app import app, db, GroupMembership
    member, organizer = client(world['member']), client(world['friend'])
    club = f"/api/groups/{world['slug']}"
    with app.app_context():
        GroupMembership.query.filter_by(user_id=world['friend'], group_id=world['group']).delete()
        db.session.add(GroupMembership(user_id=world['friend'], group_id=world['group'], role='organizer', status='active'))
        db.session.commit()
    member.delete(f"{club}/members/{world['member']}")
    yes = lambda: organizer.post(f"{club}/members/{world['member']}/approve")
    assert yes().status_code == 403 and standing(world, 'member') == ['removed']      # they haven't asked
    member.post(f'{club}/join')
    assert yes().status_code == 200 and standing(world, 'member') == ['active']


def test_an_invite_that_comes_to_nothing_leaves_a_removed_member_out(world, monkeypatch):
    import app as A
    monkeypatch.setattr(A, 'send_email', lambda *a: True)
    admin, member = client(world['admin']), client(world['member'])
    with A.app.app_context():
        A.db.session.get(A.User, world['member']).discord_user_id = '7788'
        A.db.session.commit()
    club, me = f"/api/groups/{world['slug']}", lambda: A.GroupMembership.query.filter_by(user_id=world['member'], group_id=world['group']).one()
    admin.delete(f"{club}/members/{world['member']}")
    for answer in ('declined', 'withdrawn'):
        assert admin.post('/api/admin/invite', json={'email': 'member@basics.test', 'group_id': world['group']}).status_code < 300
        with A.app.app_context():
            assert me().status == 'invited'
            row = me().id
        r = member.post(f'{club}/invite', json={'accept': False}) if answer == 'declined' else admin.delete(f'{club}/invites/{row}')
        assert r.status_code == 200, r.data
        bot_use(world, '7788')
        with A.app.app_context():
            assert me().status == 'removed', answer


def take_out(world, who, public=True, **more):
    """`who` was in the club until an admin took them out. Their membership."""
    from app import app, db, Group, GroupMembership, User
    with app.app_context():
        db.session.get(Group, world['group']).is_public = public
        for k, v in more.items():
            setattr(db.session.get(User, world[who]), k, v)
        if not GroupMembership.query.filter_by(user_id=world[who], group_id=world['group']).first():
            db.session.add(GroupMembership(user_id=world[who], group_id=world['group'], status='active'))
        db.session.commit()
    assert client(world['admin']).delete(f"/api/groups/{world['slug']}/members/{world[who]}").status_code == 200


def standing(world, who):
    from app import app, GroupMembership
    with app.app_context():
        return [m.status for m in GroupMembership.query.filter_by(user_id=world[who], group_id=world['group'])]


def test_asking_from_a_second_account_isnt_a_way_back_in(world):
    """Taken out as a Discord-only member, they sign up by email, ask to join, then connect Discord."""
    from app import app, db, User
    import accounts
    take_out(world, 'friend', discord_user_id='4242', email=None)
    assert client(world['outsider']).post(f"/api/groups/{world['slug']}/join").status_code == 202
    with app.app_context():
        accounts.merge(db.session.get(User, world['outsider']), db.session.get(User, world['friend']))
        db.session.commit()
    bot_use(world, '4242')
    assert standing(world, 'outsider') == ['pending']


def test_someone_elses_invite_isnt_a_way_back_in(world, monkeypatch):
    import routes.clubs as clubs
    links = []
    monkeypatch.setattr(clubs, 'email_invite', lambda to, name, link: links.append(link) or True)
    take_out(world, 'member')
    client(world['admin']).post('/api/admin/invite', json={'email': 'new@basics.test', 'group_id': world['group']})
    use = lambda who: client(world[who]).post('/api/auth/accept-invite', json={'token': links[-1].rsplit('/', 1)[1]})
    assert use('member').status_code == 403 and standing(world, 'member') == ['removed']
    assert use('outsider').status_code == 200 and standing(world, 'outsider') == ['active']       # the link still works


def test_an_admin_can_let_someone_back_in(world, monkeypatch):
    """Even a Discord-only member of an invite-only club, who can't ask and has no address to invite."""
    import app as A
    monkeypatch.setattr(A, 'send_email', lambda *a: pytest.fail("they didn't ask, so there's no answer to send"))
    take_out(world, 'friend', public=False, discord_user_id='4242', email=None)
    club = f"/api/groups/{world['slug']}"
    row = lambda who: next((m for m in client(world[who]).get(f'{club}/members').json if m['user']['id'] == world['friend']), None)
    assert row('admin')['was_removed'] and row('member') is None
    assert client(world['friend']).post(f'{club}/join').status_code == 404
    assert client(world['admin']).post(f"{club}/members/{world['friend']}/approve").status_code == 200
    assert standing(world, 'friend') == ['active'] and 'was_removed' not in row('admin')


def test_an_organizer_cant_undo_an_admins_removal(world):
    from app import app, db, GroupMembership
    take_out(world, 'friend')
    with app.app_context():
        GroupMembership.query.filter_by(user_id=world['member']).one().role = 'organizer'
        db.session.commit()
    club, answer = f"/api/groups/{world['slug']}", lambda who: client(world[who]).post(f"{club}/members/{world['friend']}/approve").status_code
    assert answer('member') == 403
    client(world['friend']).post(f'{club}/join')
    assert answer('member') == 403 and standing(world, 'friend') == ['pending'] and answer('admin') == 200


def test_asking_over_and_over_sends_one_email_a_day(world, monkeypatch):
    import app as A
    sent = []
    monkeypatch.setattr(A, 'send_email', lambda to, *a: sent.append(to) or True)
    c = client(world['outsider'])
    for _ in range(4):
        assert c.post(f"/api/groups/{world['slug']}/join").status_code == 202
        c.delete(f"/api/groups/{world['slug']}/members/{world['outsider']}")
    assert sent == ['admin@basics.test']


def test_an_error_while_saving_has_nobodys_words_in_it(world):
    """What was being saved (a review, an address) would be in the server's log."""
    import pytest
    from sqlalchemy.exc import IntegrityError
    from app import app, db
    with app.app_context(), pytest.raises(IntegrityError) as e:
        db.session.execute(db.text('INSERT INTO "group" (id, name, slug) VALUES (1, :name, :name)'), {'name': 'somebody@private.test'})
    assert 'private' not in str(e.value)


def test_a_note_to_the_owner_waits_for_the_bot(world):
    """The bot was off for a day: what the AI did then is old news, but what the owner has to know isn't."""
    from datetime import timedelta
    from app import app, db, ActivityEvent, _utcnow_naive
    with app.app_context():
        for kind, days in (('owner_note', 1), ('llm_switch', 1), ('owner_note', 8)):
            db.session.add(ActivityEvent(kind=kind, payload_json='{}', created_at=_utcnow_naive() - timedelta(days=days)))
        db.session.commit()
    from helpers import H
    got = client().get('/api/internal/activity-events?unannounced=1', headers=H).json
    assert [e['kind'] for e in got] == ['owner_note']


def test_the_log_doesnt_have_whole_addresses(monkeypatch, capsys):
    import smtplib
    import app as A
    import emails

    class Server:
        def __init__(self, *a, **k):
            pass
        __enter__, __exit__ = lambda self: self, lambda self, *a: False
        login = lambda self, *a: None

        def sendmail(self, sender, to, msg):
            if to.startswith('no'):
                raise smtplib.SMTPRecipientsRefused({to: (550, b'no such user')})
    monkeypatch.setattr(smtplib, 'SMTP_SSL', Server)
    monkeypatch.setattr(A, 'SMTP_EMAIL', 'club@x.test'), monkeypatch.setattr(A, 'SMTP_PASSWORD', 'x'), monkeypatch.setattr(emails.time, 'sleep', lambda s: None)
    assert emails.send_email('yes.me@private.test', 'Hello', '<p>Hi</p>') and not emails.send_email('no.one@private.test', 'Hello', '<p>Hi</p>')
    out = capsys.readouterr().out
    assert 'Email sent to y…@private.test: Hello' in out and 'Email failed to n…@private.test' in out and 'yes.me' not in out and 'no.one' not in out
