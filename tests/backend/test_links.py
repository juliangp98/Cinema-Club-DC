"""A link to one of a club's polls, challenges or tournaments (links.py): anybody it's sent to takes part with a name, and sees that one
thing and nothing else of the club's. The names they see are the ones the bot could say in its Discord."""
import json

import pytest

import full_club
from full_club import PEOPLE, WROTE, told
from helpers import browser, client
from test_lobbies import come, link_of, vote


@pytest.fixture
def club():
    i = full_club.build()
    from app import app, db, User, set_share_pref
    from sharing import keep_out
    with app.app_context():
        keep_out(db.session.get(User, i.u['Thaddeus']), True)                              # in the server, and keeps their name out of it
        db.session.commit()
    i.ben = client(i.u['Benedek'])
    i.wil = client(i.u['Wilhelmina'])
    i.p = i.wil.get(f'/api/polls/{i.poll}').json
    return i


def challenge(i, stake=0, **k):
    r = i.wil.post('/api/challenges', json={'group_id': 1, 'rounds': [{'kind': 'higher_lower'}], 'seats': 2, 'stake': stake, 'visibility': 'club', 'deadline': 'tonight', **k})
    assert r.status_code == 201, r.json
    return r.json


def test_a_name_is_enough_to_vote(club):
    ada = browser()
    it = ada.get('/api/way-in', query_string=link_of(club.p)).json['it']
    assert it == {'kind': 'poll', 'title': WROTE['poll'], 'lobby': False, 'club': full_club.CLUB_NAME, 'by': None, 'stake': 0}
    assert come(club.p, 'Ada', b=ada).came.status_code == 200 and vote(ada, club.p) == 200
    seen = ada.get(f'/api/polls/{club.poll}').json
    assert seen['link'] is None and not seen['member'] and not seen['you_run'] and seen['guests'] is None
    assert seen['categories'][0]['vote_count'] == 3
    assert [g['name'] for g in club.ben.get(f'/api/polls/{club.poll}').json['guests']] == ['Ada (guest)']
    assert club.wil.get(f'/api/polls/{club.poll}').json['guests'] is None                  # (whoever runs it)


def test_whats_been_sent_to_them_is_theirs_to_find_again(club):
    c = challenge(club)
    ada = come(club.p, 'Ada')
    come(c, b=ada)
    sent = ada.get('/api/friends').json['sent']
    assert [(s['kind'], s['title'], s['club'], s['open']) for s in sent] == [('challenge', 'Higher or lower', full_club.CLUB_NAME, True), ('poll', WROTE['poll'], full_club.CLUB_NAME, True)]
    assert f"https://cinemaclubdc.com{sent[1]['path']}" == club.p['link'] and club.wil.get('/api/friends').json['sent'] == []
    club.ben.delete(f"/api/polls/{club.poll}/guests/{ada.came.json['user']['id']}")
    assert [s['kind'] for s in ada.get('/api/friends').json['sent']] == ['challenge']


def test_nothing_else_of_the_clubs(club):
    """Every route, with a pass: not a word of the club's but what's in the poll itself."""
    from app import app
    from test_route_access import routes
    ada = come(club.p, 'Ada')
    vote(ada, club.p)
    ok = {WROTE['poll'].lower(), WROTE['nominee'].lower(), full_club.CLUB_NAME.lower(), 'benedek'}      # (who made it, and Discord says so)
    with app.app_context():
        before, wrong = full_club.kept(), []
    for method, rule, url in list(routes()):
        if rule.startswith('/api/internal/') or method != 'GET':
            continue
        for q in ({'group_id': 1}, {'group_id': 1, 'kind': 'poll', 'id': club.poll}):
            text = ada.get(url, query_string=q).get_data(as_text=True)
            if found := [w for w in told(text) if w not in ok]:
                wrong.append((rule, found))
    for path in (f'/api/polls/{club.closed}', f'/api/challenges/{club.challenge}', f'/api/challenges/{club.private}', f'/api/tournaments/{club.cup}', '/api/groups/1/polls',
                 '/api/groups/1/leaderboard', f"/api/people/{club.u['Wilhelmina']}", '/api/play?group_id=1', '/api/bingo?group_id=1', '/api/kernels?group_id=1'):
        assert ada.get(path).status_code >= 400, path
    assert not wrong, '\n'.join(map(str, wrong))
    assert ada.post(f'/api/polls/{club.closed}/vote', json={'votes': []}).status_code >= 400


def test_the_names_are_the_ones_discord_would_say(club):
    """Benedek and Wilhelmina are in the server; Thaddeus keeps their name out. In the club, everybody's named."""
    c = club.p['categories'][0]
    ada = come(club.p, 'Ada')
    vote(ada, club.p)
    club.ben.post(f'/api/polls/{club.poll}/score', json={'winners': {c['id']: c['options'][0]['id']}})
    board = lambda b: [s['user'] for s in b.get(f'/api/polls/{club.poll}/leaderboard').json]
    assert {u['name'] for u in board(ada)} == {'Wilhelmina', 'A member', 'Ada (guest)'}
    assert {u['name'] for u in board(club.wil)} == {'Wilhelmina', 'Thaddeus', 'Ada (guest)'}
    assert not any(u['bio'] or u['letterboxd_username'] or u['discord_username'] or u['avatar_url'] for u in board(ada) if u['name'] != 'Ada (guest)')
    assert any(u['bio'] for u in board(club.wil))
    assert ada.get(f'/api/polls/{club.poll}').json['creator_name'] == 'Benedek'


def test_a_guest_cant_pass_for_a_member(club):
    for name in ('Orsolya', ' orsolya ', 'THADDEUS'):
        assert come(club.p, name).came.json['code'] == 'name'
    ada = come(club.p, 'Ada')
    assert ada.put('/api/auth/profile', json={'name': 'Orsolya'}).status_code == 409
    assert come(club.p, 'ada', ip='203.0.113.77').came.status_code == 409                   # nor for another guest


def test_an_account_from_outside_is_a_guest_there_too(club):
    """Quillon's in another club, and goes by a member's name: here it says they're a guest. Somebody who left isn't one."""
    from app import app, db, User
    with app.app_context():
        db.session.get(User, club.u['Quillon']).own_name = 'Wilhelmina'
        db.session.commit()
    q, ada = client(club.u['Quillon']), come(club.p, 'Ada')
    assert q.post('/api/way-in', json=link_of(club.p)).status_code == 200 and vote(q, club.p) == 200
    vote(ada, club.p)
    c = club.p['categories'][0]
    club.ben.post(f'/api/polls/{club.poll}/score', json={'winners': {c['id']: c['options'][0]['id']}})
    names = lambda b: sorted(s['user']['name'] for s in b.get(f'/api/polls/{club.poll}/leaderboard').json)
    assert names(club.wil) == ['Ada (guest)', 'Thaddeus', 'Wilhelmina', 'Wilhelmina (guest)'] and names(ada) == ['A member', 'Ada (guest)', 'Wilhelmina', 'Wilhelmina (guest)']
    client(club.u['Thaddeus']).delete(f"/api/groups/{club.wil.get('/api/groups/by-id/1').json['slug']}/members/{club.u['Thaddeus']}")
    assert 'Thaddeus' in names(club.wil)


def test_free_seats_are_for_anybody_and_kernels_for_members(club):
    free, staked = challenge(club), challenge(club, stake=2)
    ada = come(free, 'Ada')
    got = ada.post(f"/api/challenges/{free['id']}/join", json={})
    assert got.status_code == 200 and got.json['you'] == {**got.json['you'], 'status': 'accepted', 'can_play': True, 'can_back': False, 'can_rematch': False}
    assert {p['user']['name'] for p in got.json['players']} == {'Wilhelmina', 'Ada (guest)'}
    assert ada.get(f"/api/challenges/{free['id']}/play").json['question']
    come(staked, b=ada)
    seen = ada.get(f"/api/challenges/{staked['id']}").json
    assert not seen['you']['can_join'] and seen['you']['guest'] and seen['available'] == 0
    assert "for the club's members" in ada.post(f"/api/challenges/{staked['id']}/join", json={}).json['error']
    assert ada.post(f"/api/challenges/{staked['id']}/back", json={'user_id': club.u['Wilhelmina'], 'amount': 1}).status_code == 400
    assert client(club.u['Benedek']).get(f"/api/challenges/{free['id']}").json['you']['can_back']


def test_a_guest_goes_all_the_way_through_a_tournament(club):
    """A match is its tournament's: the pass opens those too, and they aren't taken for somebody who left the club."""
    from app import app, db, Challenge, Tournament
    t = club.wil.post('/api/tournaments', json={'group_id': 1, 'format': 'round_robin', 'rounds': [{'kind': 'higher_lower'}], 'players': [club.u['Benedek']], 'seats': 1,
                                                 'visibility': 'club', 'deadline': 'tonight'}).json
    ada = come(t, 'Ada')
    assert ada.post(f"/api/tournaments/{t['id']}/join", json={}).status_code == 200
    started = club.ben.post(f"/api/tournaments/{t['id']}/respond", json={'accept': True}).json
    assert started['status'] == 'running'
    mine = [m for m in ada.get(f"/api/tournaments/{t['id']}").json['bracket']['league'] if ada.came.json['user']['id'] in [(m[s] or {}).get('user', {}).get('id') for s in ('a', 'b')]]
    with app.app_context():
        matches = {m.challenge_id: {m.a_id, m.b_id} for m in db.session.get(Tournament, t['id']).matches}
        theirs = [c for c, who in matches.items() if ada.came.json['user']['id'] in who]
        others = [c for c in matches if c and c not in theirs]
        assert theirs and others and all(db.session.get(Challenge, c).status == 'open' for c in matches if c)
    assert mine and all(ada.get(f'/api/challenges/{c}/play').json['question'] for c in theirs)
    assert all(ada.get(f'/api/challenges/{c}').status_code == 200 for c in others)         # and they can watch the rest


def test_what_a_guest_sets_off_names_everybody(club):
    """The mask is for what the guest reads, not for what's written while they're asking: a member's alert says who they play."""
    from app import app, Notification
    t = club.wil.post('/api/tournaments', json={'group_id': 1, 'format': 'round_robin', 'rounds': [{'kind': 'higher_lower'}], 'players': [club.u['Thaddeus']], 'seats': 1,
                                                 'visibility': 'club', 'deadline': 'tonight'}).json
    client(club.u['Thaddeus']).post(f"/api/tournaments/{t['id']}/respond", json={'accept': True})
    assert come(t, 'Ada').post(f"/api/tournaments/{t['id']}/join", json={}).json['status'] == 'running'
    with app.app_context():
        said = [json.loads(n.payload_json)['opponent'] for n in Notification.query.filter_by(kind='tournament_match') if n.user_id in (club.u['Wilhelmina'], club.u['Thaddeus'])]
    assert said and 'A member' not in said and 'Thaddeus' in said and any('Ada' in s for s in said)


def test_an_alert_names_nobody_the_page_wouldnt(club):
    """Thaddeus keeps their name out of the server: a guest who plays them reads "A member", in the bell as on the page. Members read
    everybody, the guest as a guest, by the name their club has for each."""
    from app import app, db, GroupMembership, Notification
    with app.app_context():
        GroupMembership.query.filter_by(user_id=club.u['Benedek'], group_id=1).one().club_name = 'Ben from the club'
        db.session.commit()
    t = club.wil.post('/api/tournaments', json={'group_id': 1, 'format': 'round_robin', 'rounds': [{'kind': 'higher_lower'}], 'players': [club.u['Thaddeus'], club.u['Benedek']], 'seats': 1,
                                                 'visibility': 'club', 'deadline': 'tonight'}).json
    for who in ('Thaddeus', 'Benedek'):
        client(club.u[who]).post(f"/api/tournaments/{t['id']}/respond", json={'accept': True})
    ada = come(t, 'Ada')
    assert ada.post(f"/api/tournaments/{t['id']}/join", json={}).json['status'] == 'running'
    uid, told_ = ada.came.json['user']['id'], {}
    with app.app_context():
        for n in Notification.query.filter_by(kind='tournament_match'):
            told_.setdefault(n.user_id, set()).add(json.loads(n.payload_json)['opponent'])
    assert told_[uid] == {'Wilhelmina', 'A member', 'Ben from the club'} and told_[club.u['Wilhelmina']] == {'Thaddeus', 'Ben from the club', 'Ada (guest)'}
    assert 'Thaddeus' not in ada.get('/api/notifications').get_data(as_text=True)


def test_a_guest_whos_gone_is_out_of_the_alerts_too(club):
    from app import app, Notification
    from test_lobbies import _gone_for
    t = club.wil.post('/api/tournaments', json={'group_id': 1, 'format': 'round_robin', 'rounds': [{'kind': 'higher_lower'}], 'players': [club.u['Benedek']], 'seats': 1,
                                                 'visibility': 'club', 'deadline': 'tonight'}).json
    club.ben.post(f"/api/tournaments/{t['id']}/respond", json={'accept': True})
    ada = come(t, 'Adalbertina')
    ada.post(f"/api/tournaments/{t['id']}/join", json={})
    said = lambda: ' '.join(n.payload_json for n in Notification.query.filter_by(kind='tournament_match'))
    with app.app_context():
        assert 'Adalbertina (guest)' in said()
    assert _gone_for(ada.came.json['user']['id'], 91) == 1
    with app.app_context():
        assert 'Adalbertina' not in said() and 'A former guest' in said()


def test_somebody_whos_joined_since_isnt_a_guest_to_take_out(club):
    from app import app, db, GroupMembership
    q = client(club.u['Quillon'])
    q.post('/api/way-in', json=link_of(club.p))
    vote(q, club.p)
    assert [g['name'] for g in club.ben.get(f'/api/polls/{club.poll}').json['guests']] == ['Quillon (guest)']
    with app.app_context():
        db.session.add(GroupMembership(user_id=club.u['Quillon'], group_id=1, role='member', status='active'))
        db.session.commit()
    assert club.ben.get(f'/api/polls/{club.poll}').json['guests'] == [] and club.ben.delete(f"/api/polls/{club.poll}/guests/{club.u['Quillon']}").status_code == 404
    assert club.ben.get(f'/api/polls/{club.poll}').json['categories'][0]['vote_count'] == 3


def test_a_club_can_switch_them_off(club):
    ada = come(club.p, 'Ada')
    slug = client(club.u['Orsolya']).get('/api/groups/by-id/1').json['slug']
    assert client(club.u['Benedek']).put(f'/api/groups/{slug}', json={'guest_links': False}).status_code == 403
    assert client(club.u['Orsolya']).put(f'/api/groups/{slug}', json={'guest_links': False}).json['guest_links'] is False
    assert ada.get(f'/api/polls/{club.poll}').status_code == 403 and vote(ada, club.p) == 403                       # the ones who came, too
    assert come(club.p, 'Bo').came.status_code == 404 and club.wil.get(f'/api/polls/{club.poll}').json['link'] is None
    client(club.u['Orsolya']).put(f'/api/groups/{slug}', json={'guest_links': True})
    assert vote(ada, club.p) == 200


def test_whoever_runs_a_poll_takes_a_guests_ballot_out(club):
    ada = come(club.p, 'Ada')
    uid = ada.came.json['user']['id']
    vote(ada, club.p)
    assert club.wil.delete(f'/api/polls/{club.poll}/guests/{uid}').status_code == 403
    assert club.ben.delete(f'/api/polls/{club.poll}/guests/{uid}').json == {'guests': []}
    assert club.ben.delete(f"/api/polls/{club.poll}/guests/{club.u['Wilhelmina']}").status_code == 404                # members' aren't theirs to
    assert club.ben.get(f'/api/polls/{club.poll}').json['categories'][0]['vote_count'] == 2
    assert vote(ada, club.p) == 403 and come(club.p, b=ada).came.json['code'] == 'stopped'


@pytest.mark.parametrize('who', ['Ingrith', 'Remigius', 'Quillon'])
def test_somebody_with_an_account(club, who):
    """Read-only in the club: they look on, as they do. Taken out of it, or in another: with the link they're a guest like anybody."""
    c = client(club.u[who])
    r = c.post('/api/way-in', json=link_of(club.p))
    assert r.status_code == 200
    assert vote(c, club.p) == (403 if who == 'Ingrith' else 200)
    assert c.get('/api/groups/1/polls').status_code == (200 if who == 'Ingrith' else 403)


def test_a_vote_goes_along_into_the_club(club):
    """The guest signs in with Discord, and is in the club's server: a member, with the vote they'd cast."""
    from app import app, db, User
    from routes.auth import keep_guest
    import joining
    from helpers import sign_in
    ada = come(club.p, 'Ada')
    vote(ada, club.p)
    uid = ada.came.json['user']['id']
    with app.app_context():
        u = keep_guest(db.session.get(User, uid), discord_user_id=str(full_club.NEWCOMER))
        db.session.add(__import__('app').DiscordServerMember(guild_id=str(full_club.GUILD), discord_user_id=str(full_club.NEWCOMER)))
        db.session.commit()
        assert [g.id for g in joining.come_in(u)] == [1]
    c = sign_in(browser(), uid)
    seen = c.get(f'/api/polls/{club.poll}').json
    assert seen['member'] and seen['link'] and seen['categories'][0]['vote_count'] == 3
    assert 'Ada' in [s['name'] for s in [c.get('/api/auth/me').json['user']]] and c.get('/api/kernels?group_id=1').json['kernels'] == 10
