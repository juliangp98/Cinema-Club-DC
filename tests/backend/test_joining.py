"""Members' invite links, asking to join, and the three answers (joining.py): who can ask, what a link
says to whom, what stops one, and what an answer does to everybody it's about."""
import json
import re
import threading
import time
from datetime import timedelta

import pytest

from helpers import H, client, setup_db


@pytest.fixture
def mail(monkeypatch):
    """Emails that would have been sent: [(to, subject, html)]."""
    import app as A
    sent = []
    monkeypatch.setattr(A, 'send_email', lambda to, subject, html: sent.append((to, subject, html)) or bool(to))
    return sent


@pytest.fixture
def club(mail):
    """Matinee Club, invite-only: Ana admin, Ben organizer, Dee and Eli members, Otis read-only. Lou, Pia and Sam aren't in it."""
    from app import app, db, Group, GroupMembership, User
    setup_db()
    with app.app_context():
        us = {n: User(name=n, email=f'{n.lower()}@join.test', is_active=True) for n in ('Ana', 'Ben', 'Dee', 'Eli', 'Otis', 'Lou', 'Pia', 'Sam')}
        g = Group(name='Matinee Club', slug='matinee', is_public=False, emoji='🎟️', description='Old films, big screens.')
        db.session.add_all([*us.values(), g])
        db.session.flush()
        for n, role in (('Ana', 'admin'), ('Ben', 'organizer'), ('Dee', 'member'), ('Eli', 'member'), ('Otis', 'viewer')):
            db.session.add(GroupMembership(user_id=us[n].id, group_id=g.id, role=role, status='active'))
        db.session.commit()
        return {'G': g.id, **{n: u.id for n, u in us.items()}}


def token(club, who='Dee', new=False):
    r = client(club[who]).open('/api/groups/matinee/link', method='POST' if new else 'GET')
    assert r.status_code == 200, r.json
    return r.json['url'].rsplit('/join/', 1)[1]


def ask(club, who='Lou', by='Dee'):
    return client(club[who]).post(f'/api/join/{token(club, by)}')


def waiting(club, who='Ben', which='waiting'):
    return client(club[who]).get('/api/groups/matinee/requests').json[which]


def answer(club, do, who='Ben', name='Lou'):
    [r] = [r for w in ('waiting', 'ignored') for r in waiting(club, 'Ana', w) if r['user']['name'] == name]
    return client(club[who]).post(f"/api/groups/matinee/requests/{r['id']}", json={'say': do})


def row(club, who='Lou', **change):
    """Their membership, as {column: value}; `change`: set these first."""
    from app import app, db, GroupMembership
    with app.app_context():
        q = GroupMembership.query.filter_by(user_id=club[who], group_id=club['G'])
        if change:
            q.update(change)
            db.session.commit()
        m = q.first()
        return m and {c.name: getattr(m, c.name) for c in m.__table__.columns}


def group(club, **change):
    from app import app, db, Group
    with app.app_context():
        for k, v in change.items():
            setattr(db.session.get(Group, club['G']), k, v)
        db.session.commit()


def said_no(club, days):
    from app import _utcnow_naive
    return row(club, refused_at=_utcnow_naive() - timedelta(days=days))


# ─── What a link says ────────────────────────────────────────────────────────

def test_a_visitor_sees_the_clubs_name_its_picture_and_who_asked_them(club):
    r = client().get(f'/api/join/{token(club)}')
    assert r.json == {'club': {'name': 'Matinee Club', 'emoji': '🎟️', 'photo_url': None}, 'by': 'Dee', 'you': None}
    assert client().post(f'/api/join/{token(club)}').status_code == 401


def test_a_link_is_long_and_everybodys_own(club):
    dee, eli = token(club), token(club, 'Eli')
    assert dee != eli and dee == token(club) and len(dee) >= 24
    assert client().get(f'/api/join/{eli}').json['by'] == 'Eli'
    for guess in (dee[:-1], dee.swapcase(), 'x' * 24, '1', '%'):
        r = client().get(f'/api/join/{guess}')
        assert (r.status_code, r.json['code']) == (404, 'stopped')


def test_read_only_members_and_outsiders_have_none(club):
    assert client(club['Otis']).get('/api/groups/matinee/link').status_code == 403
    assert client(club['Lou']).get('/api/groups/matinee/link').status_code == 404 and client().get('/api/groups/matinee/link').status_code == 401


STOPS = {
    'a new one': lambda club: token(club, new=True),
    'turned off': lambda club: client(club['Ana']).put('/api/groups/matinee', json={'member_links': False}),
    'they left': lambda club: client(club['Dee']).delete(f"/api/groups/matinee/members/{club['Dee']}"),
    'they were removed': lambda club: client(club['Ana']).delete(f"/api/groups/matinee/members/{club['Dee']}"),
    'read-only now': lambda club: client(club['Ana']).put(f"/api/groups/matinee/members/{club['Dee']}/role", json={'role': 'viewer'}),
}


@pytest.mark.parametrize('how', STOPS)
def test_a_stopped_link_says_nothing_about_the_club(club, how):
    link = token(club)
    STOPS[how](club)
    for c in (client(), client(club['Lou']), client(club['Eli'])):
        r = c.get(f'/api/join/{link}')
        assert r.status_code == 404 and set(r.json) == {'error', 'code'} and 'Matinee' not in r.get_data(as_text=True) and 'Dee' not in r.get_data(as_text=True)
    assert client(club['Lou']).post(f'/api/join/{link}').status_code == 404 and row(club) is None


def test_only_an_admin_turns_links_off_and_the_same_ones_work_again(club):
    link = token(club)
    assert client(club['Ben']).put('/api/groups/matinee', json={'member_links': False}).status_code == 403
    assert client(club['Ana']).put('/api/groups/matinee', json={'member_links': False}).json['member_links'] is False
    off = client(club['Dee']).get('/api/groups/matinee/link').json
    assert off['on'] is False and off['url'] is None and client(club['Dee']).post('/api/groups/matinee/link').status_code == 403
    client(club['Ana']).put('/api/groups/matinee', json={'member_links': True})
    assert client().get(f'/api/join/{link}').status_code == 200 and token(club) == link


def test_a_link_from_before_they_were_read_only_stays_stopped(club):
    link, role = token(club), f"/api/groups/matinee/members/{club['Dee']}/role"
    client(club['Ana']).put(role, json={'role': 'viewer'})
    client(club['Ana']).put(role, json={'role': 'member'})
    assert client().get(f'/api/join/{link}').status_code == 404 and token(club) != link


def test_the_preview_says_nothing_about_the_club(club):
    link = token(club)
    page = client().get(f'/api/og/join/{link}').get_data(as_text=True)
    assert 'Club invite' in page and 'Matinee' not in page and 'Dee' not in page and page.replace(link, '') == client().get('/api/og/join/x').get_data(as_text=True).replace('/join/x', '/join/')


# ─── Asking ──────────────────────────────────────────────────────────────────

def test_asking_with_a_link(club, mail):
    r = ask(club)
    assert r.status_code == 200 and r.json['you'] == {'status': 'asked', 'email': True}
    [q] = waiting(club)
    assert (q['user']['name'], q['how'], q['before'], q['can_answer']) == ('Lou', 'Dee asked them along', None, True) and 'email' not in q['user']
    assert [m[0] for m in mail] == ['ana@join.test']                                       # admins; organizers only if they turned it on
    assert client(club['Lou']).get('/api/groups').json == []


def test_somebody_waiting_learns_no_more_about_an_invite_only_club(club):
    ask(club)
    lou = client(club['Lou'])
    assert lou.get('/api/groups/matinee').status_code == 404 and lou.get(f"/api/groups/by-id/{club['G']}").status_code == 404
    assert lou.get('/api/groups/matinee/members').status_code == 404 and lou.get('/api/groups/matinee/requests').status_code == 404
    [mine] = lou.get('/api/me/asks').json
    assert mine == {'id': row(club)['id'], 'name': 'Matinee Club', 'emoji': '🎟️', 'photo_url': None, 'status': 'asked', 'again': None}


def test_asking_twice_is_one_request_and_the_first_keeps_the_credit(club, mail):
    ask(club)
    assert ask(club, by='Eli').json['you']['status'] == 'asked'
    [q] = waiting(club)
    assert q['how'] == 'Dee asked them along' and len(mail) == 1
    assert client(club['Eli']).get('/api/groups/matinee/link').json['people'] == []


def test_a_member_who_opens_one_is_in_already(club):
    r = client(club['Eli']).get(f'/api/join/{token(club)}')
    assert r.json['you'] == {'status': 'in', 'group_id': club['G']}
    ask(club, 'Eli')
    assert row(club, 'Eli')['status'] == 'active' and row(club, 'Eli')['invited_by'] is None


def test_the_link_changing_or_its_owner_leaving_keeps_the_request(club):
    ask(club)
    token(club, new=True)
    client(club['Dee']).delete(f"/api/groups/matinee/members/{club['Dee']}")
    [q] = waiting(club)
    assert q['how'] == 'Dee asked them along'
    assert answer(club, 'in').status_code == 200 and row(club)['status'] == 'active'
    assert client(club['Dee']).get('/api/notifications').json['items'] == []             # who's not in it anymore isn't told


def test_somebody_an_admin_had_invited_is_in(club, mail):
    client(club['Ana']).post('/api/admin/invite', json={'email': 'lou@join.test', 'group_id': club['G']})
    assert client(club['Lou']).get(f'/api/join/{token(club)}').json['you'] == {'status': 'new', 'straight_in': True}
    assert ask(club).json['you']['status'] == 'in' and row(club)['status'] == 'active'


def test_somebody_who_left_can_ask_and_an_organizer_can_answer(club):
    client(club['Eli']).delete(f"/api/groups/matinee/members/{club['Eli']}")
    assert client(club['Eli']).get(f'/api/join/{token(club)}').json['you'] == {'status': 'new', 'straight_in': False}
    ask(club, 'Eli')
    [q] = waiting(club)
    assert q['before'] == 'Left the club before' and q['can_answer'] and answer(club, 'in', name='Eli').status_code == 200
    assert row(club, 'Eli')['left_at'] is None


def test_somebody_an_admin_removed_can_ask_and_only_an_admin_answers(club, mail):
    from app import app, db, User
    import notify
    with app.app_context():
        notify.set_prefs(db.session.get(User, club['Ben']), {'types': {'join_requests': True}})
        db.session.commit()
    client(club['Ana']).delete(f"/api/groups/matinee/members/{club['Eli']}")
    r = ask(club, 'Eli')
    assert r.json['you'] == {'status': 'asked', 'email': True} and 'remov' not in r.get_data(as_text=True)      # it isn't mentioned to them
    [q] = waiting(club)
    assert q['before'] == 'An admin removed them before' and q['can_answer'] is False
    assert waiting(club, 'Ana')[0]['can_answer'] is True and [m[0] for m in mail] == ['ana@join.test']
    for do in ('in', 'no', 'ignore'):
        assert answer(club, do, name='Eli').status_code == 403
    assert client(club['Ben']).post(f"/api/groups/matinee/members/{club['Eli']}/deny").status_code == 403
    assert answer(club, 'in', 'Ana', 'Eli').status_code == 200 and row(club, 'Eli')['removed_at'] is None


def test_a_guest_makes_an_account_first(club):
    c = client()
    c.post('/api/auth/guest')
    link = token(club)
    assert c.get(f'/api/join/{link}').json['you'] is None
    r = c.post(f'/api/join/{link}')
    assert r.status_code == 403 and r.json['code'] == 'guest' and waiting(club) == []


def test_in_the_clubs_discord_server_a_link_goes_straight_in(club):
    from app import app, db, DiscordServer, DiscordServerMember, User
    with app.app_context():
        db.session.get(User, club['Lou']).discord_user_id = '77001'
        db.session.get(User, club['Eli']).discord_user_id = '77002'
        db.session.add_all([DiscordServer(guild_id='4400', group_id=club['G'], channel_id='1'),
                            *(DiscordServerMember(guild_id='4400', discord_user_id=d) for d in ('77001', '77002'))])
        db.session.commit()
    assert ask(club).json['you']['status'] == 'in' and row(club)['status'] == 'active'
    client(club['Ana']).delete(f"/api/groups/matinee/members/{club['Eli']}")
    assert ask(club, 'Eli').json['you']['status'] == 'asked'                               # not somebody who was taken out


def test_asking_on_the_clubs_page_still_works(club):
    group(club, is_public=True)
    assert client(club['Lou']).post('/api/groups/matinee/join').status_code == 202
    assert client(club['Lou']).post('/api/groups/matinee/join').status_code == 409
    [q] = waiting(club)
    assert q['how'] == 'Asked from the Clubs page'
    [g] = [g for g in client(club['Lou']).get('/api/groups/discover').json['groups'] if g['slug'] == 'matinee']
    assert g['membership_status'] == 'pending'


# ─── How much it can bother anyone ───────────────────────────────────────────

def crowd(club, n, by='Dee'):
    """`n` more people who've asked with a link. Their ids."""
    from app import app, db, GroupMembership, User, _utcnow_naive
    with app.app_context():
        us = [User(name=f'Extra {i}', email=f'extra{by}{i}@join.test', is_active=True) for i in range(n)]
        db.session.add_all(us)
        db.session.flush()
        db.session.add_all(GroupMembership(user_id=u.id, group_id=club['G'], status='pending', invited_by=club[by], asked_at=_utcnow_naive()) for u in us)
        db.session.commit()
        return [u.id for u in us]


def test_ten_can_wait_from_one_link(club):
    from app import app, db, GroupMembership, _utcnow_naive
    ids = crowd(club, 9)
    assert ask(club).status_code == 200
    r = ask(club, 'Pia')
    assert (r.status_code, r.json['code']) == (429, 'full') and 'few days' in r.json['error'] and row(club, 'Pia') is None
    assert client(club['Pia']).post(f'/api/join/{token(club, new=True)}').status_code == 429      # a new link doesn't make more room
    assert ask(club, 'Pia', by='Eli').status_code == 200                                       # it's that link's, not the club's
    # Ignoring one doesn't make room at once, but it does in a week
    with app.app_context():
        GroupMembership.query.filter_by(user_id=ids[0]).update({'ignored_at': _utcnow_naive()})
        db.session.commit()
    assert ask(club, 'Sam').status_code == 429
    with app.app_context():
        GroupMembership.query.filter_by(user_id=ids[0]).update({'asked_at': _utcnow_naive() - timedelta(days=8)})
        db.session.commit()
    assert ask(club, 'Sam').status_code == 200


def test_five_emails_a_day_about_a_club(club, mail):
    from app import app, db, User
    with app.app_context():
        us = [User(name=f'Many {i}', email=f'many{i}@join.test', is_active=True) for i in range(7)]
        db.session.add_all(us)
        db.session.commit()
        ids = [u.id for u in us]
    link = token(club)
    assert all(client(i).post(f'/api/join/{link}').status_code == 200 for i in ids)
    assert len(mail) == 5 and len(waiting(club)) == 7


def test_asking_again_after_taking_it_back_sends_no_other_email(club, mail):
    group(club, is_public=True)
    lou = client(club['Lou'])
    lou.post('/api/groups/matinee/join')
    assert lou.delete(f"/api/groups/matinee/members/{club['Lou']}").status_code == 200 and row(club) is None
    lou.post('/api/groups/matinee/join')
    assert len(mail) == 1


def test_the_emails_button_opens_the_request(club, mail):
    ask(club)
    to, subject, html = mail[-1]
    [q] = waiting(club)
    assert f"/club?tab=members&club={club['G']}#ask-{q['id']}" in html and 'Dee asked them along.' in html and subject == 'Lou wants to join Matinee Club'
    assert '/join/' not in html and '/groups' not in html


# ─── The three answers ───────────────────────────────────────────────────────

def test_let_them_in(club, mail):
    ask(club)
    r = answer(club, 'in')
    assert r.json['said'] == "Lou's in." and r.json['waiting'] == [] and row(club)['status'] == 'active' and row(club)['role'] == 'member'
    assert mail[-1][0] == 'lou@join.test' and 'Welcome' in mail[-1][1]
    [n] = client(club['Dee']).get('/api/notifications').json['items']
    assert (n['kind'], n['headline'], n['link']) == ('invited_in', "Lou's in", f"/people/{club['Lou']}")
    [lou] = client(club['Dee']).get('/api/groups/matinee/link').json['people']
    assert lou['name'] == 'Lou' and lou['said'].startswith('In since ') and lou['id'] == club['Lou']


def test_whoever_invited_them_is_told_in_the_bell_only(club):
    from app import app, db, Notification, User
    import notify
    with app.app_context():
        u = db.session.get(User, club['Dee'])
        u.discord_user_id = '77010'
        notify.set_prefs(u, {'channels': {'discord': True, 'email': True}})
        db.session.commit()
    ask(club)
    answer(club, 'in')
    with app.app_context():
        [n] = Notification.query.filter_by(user_id=club['Dee']).all()
        assert n.channels == '' and notify.pending_dms() == [] and json.loads(n.payload_json)['group_id'] == club['G']


def test_say_no(club, mail):
    ask(club)
    r = answer(club, 'no')
    assert r.json['said'] == 'You said no to Lou. Nobody tells them.' and len(mail) == 1          # nothing's sent
    assert client(club['Lou']).get('/api/notifications').json['items'] == []
    lou = client(club['Lou'])
    you = lou.get(f'/api/join/{token(club)}').json['you']
    assert you['status'] == 'no' and you['again'] and [a['status'] for a in lou.get('/api/me/asks').json] == ['no']
    assert client(club['Dee']).get('/api/groups/matinee/link').json['people'][0]['said'] == 'Not this time'
    assert client(club['Dee']).get('/api/notifications').json['items'] == []                      # only if they look
    assert waiting(club) == [] and all(m['user']['name'] != 'Lou' for m in client(club['Ana']).get('/api/groups/matinee/members').json)


def test_they_can_ask_again_after_30_days(club):
    ask(club)
    answer(club, 'no')
    r = ask(club, by='Eli')
    assert (r.status_code, r.json['code']) == (409, 'refused') and waiting(club) == []
    group(club, is_public=True)
    assert client(club['Lou']).post('/api/groups/matinee/join').status_code == 409                 # nor from the Clubs page
    [g] = [g for g in client(club['Lou']).get('/api/groups/discover').json['groups'] if g['slug'] == 'matinee']
    assert g['membership_status'] == 'refused'
    assert client(club['Lou']).delete(f"/api/groups/matinee/members/{club['Lou']}").status_code == 404      # nothing to take back and start over with
    said_no(club, 31)
    assert client(club['Lou']).get('/api/me/asks').json == [] and client(club['Dee']).get('/api/groups/matinee/link').json['people'] == []
    assert ask(club, by='Eli').status_code == 200 and waiting(club)[0]['how'] == 'Eli asked them along' and row(club)['refused_at'] is None


def test_a_no_to_somebody_who_left_leaves_them_out(club):
    client(club['Eli']).delete(f"/api/groups/matinee/members/{club['Eli']}")
    ask(club, 'Eli')
    answer(club, 'no', name='Eli')
    assert row(club, 'Eli')['status'] == 'removed' and ask(club, 'Eli').status_code == 409


def test_ignoring_looks_like_waiting(club):
    before = ask(club).json
    link = client(club['Dee']).get('/api/groups/matinee/link').json
    r = answer(club, 'ignore')
    assert r.json['said'] == 'Ignored. Nobody tells Lou.' and r.json['waiting'] == [] and len(r.json['ignored']) == 1
    lou = client(club['Lou'])
    assert lou.get(f'/api/join/{token(club)}').json == before and ask(club, by='Eli').json['you'] == before['you']
    assert client(club['Dee']).get('/api/groups/matinee/link').json == link and link['people'][0]['said'] == 'Waiting for a yes'
    assert waiting(club) == [] and len(waiting(club, which='ignored')) == 1
    assert answer(club, 'in').status_code == 200 and row(club)['status'] == 'active' and row(club)['ignored_at'] is None


def test_taking_it_back_isnt_a_way_around_being_ignored(club, mail):
    group(club, is_public=True)
    lou = client(club['Lou'])
    lou.post('/api/groups/matinee/join')
    answer(club, 'ignore')
    lou.delete(f"/api/groups/matinee/members/{club['Lou']}")
    assert lou.get('/api/me/asks').json == []
    assert lou.post('/api/groups/matinee/join').status_code == 202
    assert waiting(club) == [] and len(waiting(club, which='ignored')) == 1 and len(mail) == 1


def test_an_invite_after_a_no_starts_over(club):
    ask(club)
    answer(club, 'no')
    assert client(club['Ana']).post('/api/admin/invite', json={'email': 'lou@join.test', 'group_id': club['G']}).json['status'] == 'invited'
    assert client(club['Lou']).post('/api/groups/matinee/invite', json={'accept': True}).json['status'] == 'active'


def test_an_admins_email_lets_in_somebody_whos_waiting(club):
    ask(club)
    answer(club, 'ignore')
    assert client(club['Ana']).post('/api/admin/invite', json={'email': 'lou@join.test', 'group_id': club['G']}).json['status'] == 'joined'
    assert row(club)['status'] == 'active' and len(client(club['Dee']).get('/api/notifications').json['items']) == 1


def test_only_organizers_and_admins_see_and_answer(club):
    ask(club)
    [q] = waiting(club)
    for who, code in (('Dee', 403), ('Otis', 403), ('Lou', 404), ('Pia', 404)):
        assert client(club[who]).get('/api/groups/matinee/requests').status_code == code
        assert client(club[who]).post(f"/api/groups/matinee/requests/{q['id']}", json={'say': 'in'}).status_code == code
    assert client().get('/api/groups/matinee/requests').status_code == 401
    client(club['Ana']).put(f"/api/groups/matinee/members/{club['Ben']}/role", json={'role': 'member'})
    assert client(club['Ben']).post(f"/api/groups/matinee/requests/{q['id']}", json={'say': 'in'}).status_code == 403      # since they looked
    assert row(club)['status'] == 'pending'


def test_one_clubs_organizers_dont_answer_anothers(club):
    from app import app, db, Group, GroupMembership
    with app.app_context():
        g = Group(name='Other', slug='other')
        db.session.add(g)
        db.session.flush()
        db.session.add(GroupMembership(user_id=club['Sam'], group_id=g.id, role='admin', status='active'))
        db.session.commit()
    ask(club)
    [q] = waiting(club)
    assert client(club['Sam']).post(f"/api/groups/other/requests/{q['id']}", json={'say': 'in'}).status_code == 409
    assert row(club)['status'] == 'pending'


def test_the_first_answer_is_the_one(club):
    ask(club)
    [q] = waiting(club)
    url = f"/api/groups/matinee/requests/{q['id']}"
    assert client(club['Ben']).post(url, json={'say': 'no'}).status_code == 200
    late = client(club['Ana']).post(url, json={'say': 'in'})
    assert late.status_code == 409 and late.json == {'error': "Somebody's answered that one already.", 'code': 'answered'} and row(club)['status'] == 'refused'
    ask(club, 'Pia')
    [q] = waiting(club)
    client(club['Ben']).post(f"/api/groups/matinee/requests/{q['id']}", json={'say': 'in'})
    assert client(club['Ana']).post(f"/api/groups/matinee/requests/{q['id']}", json={'say': 'no'}).json['error'] == "Pia's in already."
    assert client(club['Ana']).post(f"/api/groups/matinee/requests/{q['id']}", json={'say': 'maybe'}).status_code == 400


def at_once(*calls):
    """Make these calls at the same moment, each on its own. What each answered."""
    gate, out = threading.Barrier(len(calls)), [None] * len(calls)

    def go(i, call):
        gate.wait()
        out[i] = call()
    threads = [threading.Thread(target=go, args=(i, c)) for i, c in enumerate(calls)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return out


def test_two_answers_at_the_same_moment(club, mail):
    """One counts, whichever it was, and the other's told so."""
    ids = crowd(club, 6)
    asked = {r['user']['id']: r['id'] for r in waiting(club)}
    ben, ana = client(club['Ben']), client(club['Ana'])
    for uid in ids:
        url = f'/api/groups/matinee/requests/{asked[uid]}'
        a, b = at_once(lambda: ben.post(url, json={'say': 'no'}), lambda: ana.post(url, json={'say': 'in'}))
        assert sorted((a.status_code, b.status_code)) == [200, 409]
        club['X'] = uid
        assert row(club, 'X')['status'] == ('refused' if a.status_code == 200 else 'active')


def test_two_asks_at_the_same_moment(club, mail):
    link, lou = token(club), [client(club['Lou']) for _ in range(2)]
    crowd(club, 8)
    assert {r.status_code for r in at_once(*(lambda c=c: c.post(f'/api/join/{link}') for c in lou))} == {200}
    assert len([r for r in waiting(club) if r['user']['name'] == 'Lou']) == 1 and len(mail) == 1
    pia, sam = client(club['Pia']), client(club['Sam'])                                          # one place left, and two for it
    assert sorted(r.status_code for r in at_once(lambda: pia.post(f'/api/join/{link}'), lambda: sam.post(f'/api/join/{link}'))) == [200, 429]


def test_two_asks_at_once_from_the_clubs_server(club, monkeypatch):
    import app as A
    monkeypatch.setattr(A, 'on_discord', lambda user, group_id: True)
    link, lou = token(club), [client(club['Lou']) for _ in range(2)]
    assert {r.status_code for r in at_once(*(lambda c=c: c.post(f'/api/join/{link}') for c in lou))} == {200}
    assert row(club)['status'] == 'active' and len(client(club['Dee']).get('/api/notifications').json['items']) == 1


# ─── From before, and what goes with an account ──────────────────────────────

def test_a_request_from_before_is_still_there(club, mail):
    """What was waiting when this shipped: no idea who asked them along, and it says when they asked."""
    from app import app, db, GroupMembership
    with app.app_context():
        db.session.add(GroupMembership(user_id=club['Lou'], group_id=club['G'], role='member', status='pending'))
        db.session.commit()
    [q] = waiting(club)
    assert q['how'] == 'Asked from the Clubs page' and q['at'] and client(club['Lou']).get(f'/api/join/{token(club)}').json['you']['status'] == 'asked'
    r = client(club['Ben']).post(f"/api/groups/matinee/members/{club['Lou']}/approve")             # (a page that was open meanwhile)
    assert r.status_code == 200 and row(club)['status'] == 'active'


def test_the_columns_arrive_once_and_links_start_on(club):
    from app import app, db, migrate
    with app.app_context():
        for table, cols in (('group_membership', ('join_token', 'asked_at', 'invited_by', 'ignored_at', 'refused_at')), ('"group"', ('member_links',)), ('login_token', ('join_token',))):
            have = {r[1] for r in db.session.execute(db.text(f'PRAGMA table_info({table})'))}
            assert set(cols) <= have
        assert {v for (v,) in db.session.execute(db.text('SELECT member_links FROM "group" WHERE slug <> \'matinee\''))} == {1}
    link = token(club)
    with app.app_context():
        migrate()
    assert token(club) == link


def test_two_accounts_becoming_one(club):
    """Lou's Discord-only account asked with Lou's own link once: nobody asked themselves along."""
    import accounts
    from app import app, db, User
    with app.app_context():
        other = User(name='Lou', discord_user_id='77020', is_active=True)
        db.session.add(other)
        db.session.commit()
        club['LouD'] = other.id
    ask(club, 'LouD')
    answer(club, 'ignore')
    row(club, 'LouD', invited_by=club['Lou'])
    with app.app_context():
        accounts.merge(db.session.get(User, club['Lou']), db.session.get(User, club['LouD']))
        db.session.commit()
    assert row(club)['status'] == 'pending' and row(club)['ignored_at'] and row(club)['invited_by'] is None


def test_two_accounts_becoming_one_keeps_a_no(club):
    """Lou left once; the other account asked since, and was told no: that goes along, or Lou could ask again at once."""
    import accounts
    from app import app, db, User, _utcnow_naive
    ask(club), answer(club, 'in')
    client(club['Lou']).delete(f"/api/groups/matinee/members/{club['Lou']}")
    with app.app_context():
        db.session.add(other := User(name='Lou', discord_user_id='77021', is_active=True))
        db.session.commit()
        club['LouD'] = other.id
    ask(club, 'LouD'), answer(club, 'no')
    with app.app_context():
        accounts.merge(db.session.get(User, club['Lou']), db.session.get(User, club['LouD']))
        db.session.commit()
    assert row(club)['refused_at'] and row(club)['left_at'] and ask(club).status_code == 409


def test_somebody_with_no_date_on_them(club):
    """Added by an admin, from Discord: nobody wrote down when. Whoever invited them still sees their people."""
    ask(club), answer(club, 'in')
    row(club, joined_at=None, asked_at=None)
    [p] = client(club['Dee']).get('/api/groups/matinee/link').json['people']
    assert (p['name'], p['said']) == ('Lou', 'In the club')


@pytest.mark.parametrize('listed', (True, False))
def test_a_request_can_be_taken_back(club, listed):
    """Whatever club it's to: they may never have meant to ask."""
    group(club, is_public=listed)
    ask(club)
    lou = client(club['Lou'])
    [mine] = lou.get('/api/me/asks').json
    assert client(club['Pia']).delete(f"/api/me/asks/{mine['id']}").status_code == 409 and len(waiting(club)) == 1      # nobody else's
    assert lou.delete(f"/api/me/asks/{mine['id']}").status_code == 200
    assert row(club) is None and waiting(club) == [] and lou.get('/api/me/asks').json == []
    assert lou.delete(f"/api/me/asks/{mine['id']}").status_code == 409
    ask(club), answer(club, 'in')
    [in_now] = [m for m in client(club['Ana']).get('/api/groups/matinee/members').json if m['user']['id'] == club['Lou']]
    assert lou.delete(f"/api/me/asks/{row(club)['id']}").status_code == 409 and row(club)['status'] == 'active' and in_now      # it's no way to leave


def test_read_only_stays_read_only(club):
    """Leaving and asking again isn't a way to be more than an admin made them."""
    otis = client(club['Otis'])
    assert otis.delete(f"/api/groups/matinee/members/{club['Otis']}").status_code == 200
    ask(club, 'Otis')
    [q] = waiting(club)
    assert q['before'] == 'Left the club before, and comes back read-only'
    answer(club, 'in', name='Otis')
    assert (row(club, 'Otis')['status'], row(club, 'Otis')['role']) == ('active', 'viewer')
    client(club['Ben']).delete(f"/api/groups/matinee/members/{club['Ben']}")                      # an organizer comes back as a member
    ask(club, 'Ben'), answer(club, 'in', 'Ana', 'Ben')
    assert row(club, 'Ben')['role'] == 'member'


def test_another_account_isnt_a_way_back_in(club):
    """Eli's on the club's Discord server. An admin takes Eli out, and Eli links that Discord account to a second site account."""
    from app import app, db, DiscordServer, DiscordServerMember, User
    with app.app_context():
        db.session.add_all([DiscordServer(guild_id='777', group_id=club['G'], channel_id='1'), DiscordServerMember(guild_id='777', discord_user_id='77040')])
        db.session.get(User, club['Eli']).discord_user_id = '77040'
        db.session.commit()
    uses = lambda: client().get('/api/internal/clubs/mine', query_string={'discord_user_id': '77040', 'discord_name': 'Eli', 'group_id': club['G'], 'guild_id': '777'}, headers=H)
    assert uses().status_code == 200
    assert client(club['Ana']).delete(f"/api/groups/matinee/members/{club['Eli']}").status_code == 200
    assert uses().status_code == 403
    with app.app_context():
        db.session.get(User, club['Eli']).discord_user_id = None
        db.session.flush()
        db.session.get(User, club['Pia']).discord_user_id = '77040'
        db.session.commit()
    assert uses().status_code == 403 and (row(club, 'Pia') or {}).get('status') != 'active'
    assert client(club['Pia']).get(f'/api/join/{token(club)}').json['you'] == {'status': 'new', 'straight_in': False}
    assert ask(club, 'Pia').json['you']['status'] == 'asked' and uses().status_code == 403
    [q] = waiting(club)
    assert q['before'] == 'An admin removed them before' and q['can_answer'] is False and answer(club, 'in', name='Pia').status_code == 403
    assert answer(club, 'in', 'Ana', 'Pia').status_code == 200 and uses().status_code == 200


def test_taking_it_back_while_somebody_answers(club, monkeypatch):
    """Ben lets Lou in after Lou's page was read and before Lou's DELETE changes anything: it goes by how things are now."""
    import joining
    from routes import clubs
    group(club, is_public=True)
    ask(club)
    hold, once = joining.hold, []

    def late(m):
        if not once:
            once.append(1)
            threading.Thread(target=lambda: answer(club, 'in')).start() or time.sleep(.6)
        return hold(m)
    monkeypatch.setattr(clubs.joining, 'hold', late)
    assert client(club['Lou']).delete(f"/api/groups/matinee/members/{club['Lou']}").status_code == 200
    assert row(club)['status'] == 'removed' and row(club)['left_at']                              # in for a moment, and left: not a row that's vanished


def test_a_deleted_club_takes_its_links_with_it(club):
    link = token(club)
    ask(club)
    assert client(club['Ana']).delete('/api/groups/matinee').status_code == 200
    assert client().get(f'/api/join/{link}').status_code == 404 and client(club['Lou']).get('/api/me/asks').json == []


# ─── Signing in on the way ───────────────────────────────────────────────────

@pytest.mark.parametrize('email, how', [('new@join.test', 'signup'), ('lou@join.test', 'login')])
def test_the_email_remembers_the_link(club, mail, email, how):
    """The email is often opened in another browser, which has never heard of the link."""
    link = token(club)
    assert client().post(f'/api/auth/{how}', json={'email': email, 'name': 'Newt', 'join': link}).status_code == 200
    html = mail[-1][2]
    assert link not in html and '&join=1' in html.replace('&amp;', '&')
    signin = re.search(r'token=([\w-]+)', html).group(1)
    c = client()
    assert c.post('/api/auth/verify', json={'token': signin}).json['join'] == link
    assert waiting(club) == []                                                                    # signing in doesn't ask by itself: the page does
    assert c.post(f'/api/join/{link}').json['you']['status'] == 'asked'


def test_a_plain_sign_in_says_nothing_of_it(club, mail):
    for join in (None, 'nope', 7, '../../x' * 5):
        client().post('/api/auth/login', json={'email': 'lou@join.test', 'join': join})
        assert 'join=1' not in mail[-1][2]
        assert 'join' not in client().post('/api/auth/verify', json={'token': re.search(r'token=([\w-]+)', mail[-1][2]).group(1)}).json


# ─── The bot's side ──────────────────────────────────────────────────────────

def test_in_discord(club):
    from app import app, db, User
    with app.app_context():
        for i, n in enumerate(('Ana', 'Ben', 'Dee', 'Otis')):
            db.session.get(User, club[n]).discord_user_id = str(77030 + i)
        db.session.commit()
    bot, who = client(), lambda i: {'discord_user_id': str(77030 + i), 'group_id': club['G'], 'create': '0'}
    get = lambda path, i: bot.get(f'/api/internal/members/{path}', query_string=who(i), headers=H)
    ask(club)
    assert [get('mine', i).json['role'] for i in range(4)] == ['admin', 'organizer', 'member', 'viewer']
    assert [len(get('mine', i).json['asking']) for i in range(4)] == [1, 1, 0, 0] and [get('mine', i).json['invite'] for i in range(4)] == [True, True, True, False]
    assert get('link', 2).json['url'].endswith(token(club)) and get('link', 2).json['club'] == 'Matinee Club' and get('link', 3).status_code == 403
    [q] = get('mine', 1).json['asking']
    press = lambda i, **k: bot.post('/api/internal/members/answer', json={**who(i), 'id': q['id'], **k}, headers=H)
    assert press(2, say='in').status_code == 403 and press(3, say='in', is_admin=True).status_code == 403      # running the server isn't enough
    assert press(1, say='in').json['said'] == "Lou's in." and row(club)['status'] == 'active'


def test_somebody_taken_out_before_the_update(club):
    """Who they were on Discord is filled in on first start, and starting again changes nothing."""
    from app import app, db, User, _utcnow_naive
    from migrations import migrate
    with app.app_context():
        db.session.get(User, club['Eli']).discord_user_id = '77041'
        db.session.commit()
    row(club, 'Eli', status='removed', removed_at=_utcnow_naive(), removed_discord_id=None)
    for _ in range(2):
        with app.app_context():
            migrate()
        assert row(club, 'Eli')['removed_discord_id'] == '77041' and row(club, 'Dee')['removed_discord_id'] is None
