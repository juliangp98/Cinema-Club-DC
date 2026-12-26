"""Polls, challenges and tournaments with no club (lobbies.py): anybody starts one with just a name, friends come by its link with
one of their own, and none of it is ever any club's. Kept with an account, gone 90 days after a guest's last visit."""
import json
import re
from datetime import timedelta

import pytest

from helpers import browser, client, setup_db

NOMINEES = [{'text': 'Sinners'}, {'text': 'Hamnet'}]


def start(name='Zebulon', ip='198.51.100.7'):
    """Somebody with nothing but a name starts something with friends."""
    b = browser(ip=ip)
    r = b.post('/api/friends', json={'name': name})
    assert r.status_code == 200, r.json
    b.uid, b.lobby = r.json['user']['id'], r.json['group_id']
    return b


def poll(b, title='POLLMARK', **k):
    r = b.post(f'/api/groups/{b.lobby}/polls', json={'title': title, 'categories': [{'title': 'Best film', 'options': NOMINEES}], **k})
    assert r.status_code == 201, r.json
    return b.get(f"/api/polls/{r.json['id']}").json


def link_of(x):
    """(kind, id, k) of a link as it's sent."""
    kind, ref, k = re.fullmatch(r'https://cinemaclubdc\.com/(poll|challenge|tournament)s/(\d+)\?k=(\w+)', x['link']).groups()
    return {'kind': kind, 'id': int(ref), 'k': k}


def come(x, name=None, ip='198.51.100.9', b=None):
    b = b or browser(ip=ip)
    b.came = b.post('/api/way-in', json={**link_of(x), **({'name': name} if name else {})})
    return b


def vote(b, p, n=0):
    c = p['categories'][0]
    return b.post(f"/api/polls/{p['id']}/vote", json={'votes': [{'category_id': c['id'], 'option_id': c['options'][n]['id']}]}).status_code


@pytest.fixture
def zeb():
    setup_db()
    return start()


def test_a_poll_with_friends_needs_no_account(zeb):
    p = poll(zeb, scoring_mode='single', poll_type='prediction')
    assert p['lobby'] and p['you_run'] and vote(zeb, p) == 200
    ada = browser()
    seen = ada.get('/api/way-in', query_string=link_of(p)).json
    assert seen['it'] == {'kind': 'poll', 'title': 'POLLMARK', 'lobby': True, 'club': None, 'by': 'Zebulon', 'stake': 0} and not seen['signed_in']
    assert come(p, b=ada).came.status_code == 400                                          # a name, first
    assert come(p, 'Ada', b=ada).came.json['user']['is_guest']
    assert vote(ada, p, 1) == 200
    assert ada.get(f"/api/polls/{p['id']}").json['you_run'] is False
    assert ada.put(f"/api/polls/{p['id']}", json={'title': 'MINE'}).status_code == ada.delete(f"/api/polls/{p['id']}").status_code == 403
    right = p['categories'][0]
    assert zeb.post(f"/api/polls/{p['id']}/score", json={'winners': {right['id']: right['options'][1]['id']}}).status_code == 200
    board = ada.get(f"/api/polls/{p['id']}/leaderboard").json
    assert [(s['user']['name'], s['correct']) for s in board] == [('Ada', 1), ('Zebulon', 0)]
    [lobby] = zeb.get('/api/friends').json['lobbies']
    assert lobby['mine'] and [(x['name'], x['kernels']) for x in lobby['people']] == [('Ada', 11), ('Zebulon', 10)]
    [theirs] = ada.get('/api/friends').json['lobbies']
    assert not theirs['mine'] and theirs['by'] == 'Zebulon' and theirs['polls'][0]['you_picked'] == 1


def test_challenges_and_tournaments_too(zeb):
    s = zeb.get(f'/api/challenges?group_id={zeb.lobby}').json
    assert s['enabled'] and s['available'] == 10 and {'higher_lower', 'still', 'trivia', 'connect'} <= {g['kind'] for g in s['games']}
    assert not {'reviews', 'emoji'} & {g['kind'] for g in s['games']}                      # made of what a club's members wrote
    c = zeb.post('/api/challenges', json={'group_id': zeb.lobby, 'rounds': [{'kind': 'higher_lower'}], 'seats': 1, 'stake': 4, 'visibility': 'club'}).json
    ada = come(c, 'Ada')
    got = ada.post(f"/api/challenges/{c['id']}/join", json={})
    assert got.status_code == 200 and got.json['available'] == 6 and [p['user']['name'] for p in got.json['players']] == ['Zebulon', 'Ada']
    assert ada.get(f"/api/challenges/{c['id']}/play").json['question']
    t = zeb.post('/api/tournaments', json={'group_id': zeb.lobby, 'format': 'round_robin', 'rounds': [{'kind': 'higher_lower'}], 'seats': 3, 'visibility': 'club'}).json
    bo = come(t, 'Bo')
    assert bo.post(f"/api/tournaments/{t['id']}/join", json={}).json['you']['status'] == 'accepted'
    only_ours = zeb.post('/api/challenges', json={'group_id': zeb.lobby, 'rounds': [{'kind': 'higher_lower'}], 'opponents': [ada.came.json['user']['id']], 'visibility': 'players'}).json
    assert only_ours['link'] is None


def test_a_number_alone_opens_nothing_and_says_nothing(zeb):
    p = poll(zeb)
    link = link_of(p)
    for b in (browser(), start('Nosy', ip='203.0.113.4')):
        for bad in ({**link, 'k': 'nonsense'}, {**link, 'k': ''}, {'kind': 'poll', 'id': link['id']}, {**link, 'kind': 'tournament'}, {**link, 'id': 99999}, {**link, 'kind': 'group'}):
            assert b.get('/api/way-in', query_string=bad).json['it'] is None
            assert b.post('/api/way-in', json={**bad, 'name': 'X Y'}).status_code == 404
        assert b.get(f"/api/polls/{p['id']}").status_code in (401, 403) and vote(b, p) in (401, 403)
    for bad in (None, [], 'x', {'kind': ['poll'], 'id': {}, 'k': 3}):
        assert browser().post('/api/way-in', json=bad).status_code == 404


def test_the_next_poll_with_that_number_isnt_opened_by_the_old_link(zeb):
    p = poll(zeb)
    ada = come(p, 'Ada')
    zeb.delete(f"/api/polls/{p['id']}")
    other = start('Quill', ip='203.0.113.8')
    again = poll(other, 'ANOTHER')
    assert again['id'] == p['id'] and link_of(again)['k'] != link_of(p)['k']
    assert ada.get(f"/api/polls/{p['id']}").status_code == 403 and come(p, 'Bo').came.status_code == 404


def test_what_its_preview_says(zeb):
    """Where it's pasted: the poll and who started it. A number without its k is the site's own preview, like one that isn't there."""
    p = poll(zeb, title='Friday <night>?')
    link = link_of(p)
    page = browser().get(f"/api/og/sent/polls/{link['id']}", query_string={'k': link['k']}).get_data(as_text=True)
    assert 'Friday &lt;night&gt;?' in page and 'Started by Zebulon. Vote with just a name' in page and f"/polls/{link['id']}?k={link['k']}" in page
    none = browser().get('/api/og/sent/polls/99999').get_data(as_text=True)
    assert browser().get(f"/api/og/sent/polls/{link['id']}?k=x").get_data(as_text=True) == none == browser().get(f"/api/og/sent/groups/1?k={link['k']}").get_data(as_text=True) and 'Friday' not in none


def test_names(zeb):
    p = poll(zeb)
    for bad in ('', '   ', '🍿', '\u200b\u200b', 'Guest', 'a member', 'CinemaBot'):
        assert come(p, bad).came.status_code == 400, repr(bad)
    assert come(p, 'zebulon').came.json['code'] == 'name'                                   # taken here
    ada = come(p, '  Ada \u202e  Lovelace ' + 'x' * 60)
    assert ada.came.json['user']['name'].startswith('Ada Lovelace x') and len(ada.came.json['user']['name']) <= 40
    assert ada.put('/api/auth/profile', json={'name': 'Zebulon'}).status_code == 409        # nor by the back door
    assert ada.put('/api/auth/profile', json={'name': 'Ada L'}).json['user']['name'] == 'Ada L'


def test_a_room_full_of_friends_is_one_address(zeb):
    p = poll(zeb)
    assert [come(p, f'Friend {n}', ip='192.0.2.50').came.status_code for n in range(12)] == [200] * 12
    from app import app, db, User
    with app.app_context():
        import routes.auth as auth
        auth.LINK_CAP_PER_HOUR, was = 12, auth.LINK_CAP_PER_HOUR
        try:
            assert come(p, 'One more', ip='192.0.2.50').came.status_code == 429
        finally:
            auth.LINK_CAP_PER_HOUR = was


def test_whoever_started_it_can_take_somebody_out(zeb):
    p = poll(zeb)
    ada = come(p, 'Ada')
    uid = ada.came.json['user']['id']
    assert ada.delete(f'/api/friends/{zeb.lobby}/people/{zeb.uid}').status_code == 403
    assert zeb.delete(f'/api/friends/{zeb.lobby}/people/{zeb.uid}').status_code == 404       # not themselves
    assert zeb.delete(f'/api/friends/{zeb.lobby}/people/{uid}').status_code == 200
    assert ada.get(f"/api/polls/{p['id']}").status_code == 403 and come(p, b=ada).came.status_code == 403 and ada.get('/api/friends').json['lobbies'] == []


def test_no_more_than_so_many(zeb, monkeypatch):
    import lobbies
    monkeypatch.setattr(lobbies, 'POLLS_A_DAY', 2)
    monkeypatch.setattr(lobbies, 'MOST_PEOPLE', 2)
    p = poll(zeb), poll(zeb)
    assert zeb.post(f'/api/groups/{zeb.lobby}/polls', json={'title': 'Three', 'categories': [{'title': 'A', 'options': NOMINEES}]}).status_code == 429
    assert come(p[0], 'Ada').came.status_code == 200 and come(p[0], 'Bo').came.status_code == 429


def test_nobodys_profile_goes_along(zeb):
    """Somebody with an account, a bio, a picture and a Letterboxd starts one: whoever has the link gets their name and nothing else of theirs."""
    from app import app, db, User
    with app.app_context():
        u = User(name='Mel', email='mel@lobby.test', is_active=True, bio='BIOMARK', discord_username='HANDLEMARK', letterboxd_username='BOXMARK', avatar_url='https://x.test/FACEMARK.png', city='chi')
        db.session.add(u)
        db.session.commit()
        mel = client(u.id)
    mel.lobby = mel.post('/api/friends', json={}).json['group_id']
    p = poll(mel, scoring_mode='single', poll_type='prediction', reveal='live')
    vote(mel, p)
    c = mel.post('/api/challenges', json={'group_id': mel.lobby, 'rounds': [{'kind': 'higher_lower'}], 'seats': 1, 'visibility': 'club'}).json
    mel.put(f"/api/polls/{p['id']}/categories/{p['categories'][0]['id']}/winner", json={'option_id': p['categories'][0]['options'][0]['id']})
    ada = come(p, 'Ada')
    texts = [ada.get(x).get_data(as_text=True) for x in (f"/api/polls/{p['id']}", f"/api/polls/{p['id']}/leaderboard", f"/api/challenges/{c['id']}", '/api/friends')]
    assert all('Mel' in t for t in texts) and not [w for w in ('BIOMARK', 'HANDLEMARK', 'BOXMARK', 'FACEMARK', 'mel@lobby.test') for t in texts if w in t]
    assert 'FACEMARK' in mel.get('/api/friends').get_data(as_text=True)                    # (your own is there)


def test_only_whoever_made_it_starts_things_in_it(zeb):
    """The others in it play, and can have a rematch with the same people; they've their own to start things in."""
    from app import app, db, Challenge
    p = poll(zeb)
    ada = come(p, 'Ada')
    for path, body in (('/api/challenges', {'seats': 1}), ('/api/tournaments', {'format': 'round_robin', 'seats': 3})):
        r = ada.post(path, json={'group_id': zeb.lobby, 'rounds': [{'kind': 'higher_lower'}], 'visibility': 'club', **body})
        assert r.status_code == 400 and 'start your own' in r.json['error']
    assert ada.post(f'/api/groups/{zeb.lobby}/polls', json={'title': 'X', 'categories': [{'title': 'A', 'options': NOMINEES}]}).status_code == 403
    c = zeb.post('/api/challenges', json={'group_id': zeb.lobby, 'rounds': [{'kind': 'higher_lower'}], 'seats': 1, 'visibility': 'club'}).json
    ada.post(f"/api/challenges/{c['id']}/join", json={})
    with app.app_context():
        import challenges
        ch = db.session.get(Challenge, c['id'])
        for q in list(ch.players):
            challenges.forfeit(ch, q.user)
        ch.status = 'done'
        db.session.commit()
    assert ada.post(f"/api/challenges/{c['id']}/rematch", json={}).status_code == 201


def test_only_whats_won_in_it_counts_in_it(zeb):
    from app import app, db, User
    from full_club import build
    import kernels
    i = build()
    wil = client(i.u['Wilhelmina'])
    lobby = wil.post('/api/friends', json={}).json['group_id']
    assert wil.get(f'/api/challenges?group_id={lobby}').json['available'] == 10            # she's checked in to films, which counts in her club
    with app.app_context():
        assert kernels.breakdown(i.u['Wilhelmina'], 1)['going_out'] > 0 and kernels.breakdown(i.u['Wilhelmina'], lobby)['going_out'] == 0


def test_an_invite_stays_in_the_bell(zeb):
    """Somebody with every alert on, by email and Discord: what a friend's lobby has for them isn't sent anywhere, since the bot's buttons are for clubs."""
    from app import app, db, Notification, User
    p = poll(zeb)
    with app.app_context():
        u = User(name='Mel', email='mel@lobby.test', discord_user_id='7788', is_active=True)
        db.session.add(u)
        db.session.commit()
        uid = u.id
    mel = client(uid)
    kept = mel.put('/api/me/notifications', json={'channels': {'discord': True, 'email': True}, 'types': {'challenge_invite': True}}).json
    assert kept['channels']['discord'] and kept['channels']['email'] and kept['types']['challenge_invite']
    assert come(p, b=mel).came.status_code == 200
    r = zeb.post('/api/challenges', json={'group_id': zeb.lobby, 'rounds': [{'kind': 'higher_lower'}], 'opponents': [uid], 'stake': 0, 'visibility': 'club'})
    assert r.status_code == 201
    with app.app_context():
        [n] = Notification.query.filter_by(user_id=uid, kind='challenge_invite')
        assert n.channels == ''


def test_starting_too_many_in_a_day(zeb, monkeypatch):
    import lobbies
    monkeypatch.setattr(lobbies, 'GAMES_A_DAY', 1)
    one = lambda: zeb.post('/api/challenges', json={'group_id': zeb.lobby, 'rounds': [{'kind': 'higher_lower'}], 'seats': 1, 'visibility': 'club'}).status_code
    assert [one(), one()] == [201, 429]


def test_they_can_be_closed(zeb, monkeypatch):
    p = poll(zeb)
    monkeypatch.setenv('OPEN_GAMES', 'off')
    assert browser().post('/api/friends', json={'name': 'Late'}).status_code == 403 and come(p, 'Ada').came.status_code == 404


# ─── Apart from every club ────────────────────────────────────────────────────

def _of_lobby(gid):
    """Every row that's this lobby's, and its own."""
    from app import app, db
    out = {}
    with app.app_context():
        for table in db.metadata.sorted_tables:
            cols = [c for c in table.columns if c.name == 'group_id'] if table.name != 'group' else [table.c.id]
            for c in cols:
                out[table.name] = sorted(map(str, db.session.execute(table.select().where(c == gid)).fetchall()))
    return out


def test_every_other_route_is_closed_to_it(zeb):
    """Whoever's in a lobby, even its owner, gets nothing about it and changes nothing in it from any route that isn't in
    lobbies.ROUTES: a new route is closed until it's put there."""
    import lobbies
    from app import app, db, Group
    from test_route_access import routes
    p = poll(zeb)
    assert vote(zeb, p) == 200
    with app.app_context():
        slug = db.session.get(Group, zeb.lobby).slug
        names = {(m, r.rule): r.endpoint for r in app.url_map.iter_rules() for m in r.methods}
    assert lobbies.ROUTES <= set(names.values()), lobbies.ROUTES - set(names.values())
    before, wrong = _of_lobby(zeb.lobby), []
    for method, rule, _ in list(routes()):
        if names[method, rule] in lobbies.ROUTES or rule.startswith('/api/internal/') or rule in ('/api/auth/logout', '/api/me'):
            continue
        fill = lambda m: {'slug': slug, 'group_id': str(zeb.lobby), 'gid': str(zeb.lobby), 'club_id': str(zeb.lobby), 'user_id': str(zeb.uid), 'poll_id': str(p['id'])}.get(m.group(2), '1')
        url = re.sub(r'<(?:(\w+)(?:\([^)]*\))?:)?(\w+)>', fill, rule)
        body = {'group_id': zeb.lobby, 'group': slug, 'club': zeb.lobby, 'name': 'Zebulon', 'title': 'CHANGED', 'trivia': {'enabled': True}, 'is_public': True, 'puzzle_enabled': True,
                'quizzes': {'emoji': True}, 'prompt': 'best films of 1999', 'message': 'hello', 'showtime_id': 1, 'status': 'going', 'q': 'heat', 'user_id': zeb.uid}
        r = zeb.open(url, method=method, query_string={'group_id': zeb.lobby, 'group': slug}, json=None if method == 'GET' else body)
        text = r.get_data(as_text=True)
        if 'POLLMARK' in text or slug in text:
            wrong.append((method, rule, r.status_code, 'says'))
        if (now := _of_lobby(zeb.lobby)) != before:
            wrong.append((method, rule, r.status_code, [t for t in now if now[t] != before.get(t)]))
            before = now
    assert not wrong, '\n'.join(map(str, wrong))


def test_it_isnt_one_of_your_clubs(zeb, monkeypatch):
    """Not on anybody's list of clubs, not in what they've got in all, no way to the AI, and nothing the server does for clubs is done for it."""
    from app import app, db, Group, GroupMembership, User, ai_blocked, member_ids
    import digest
    import game_posts
    import kernels
    import places
    import puzzles
    p = poll(zeb, scoring_mode='single', poll_type='prediction')
    vote(zeb, p, 1)
    zeb.post(f"/api/polls/{p['id']}/score", json={'winners': {p['categories'][0]['id']: p['categories'][0]['options'][1]['id']}})
    assert zeb.get('/api/groups').json == [] and 'friends' not in str(zeb.get('/api/groups/discover').json)
    with app.app_context():
        user = db.session.get(User, zeb.uid)
        user.is_guest = False                                                            # (even with an account)
        assert kernels.breakdown(user.id, zeb.lobby)['kernels'] == 11 and kernels.breakdown(user.id)['kernels'] == 0
        assert ai_blocked(user) and not [g for g in Group.query.filter(Group.id == zeb.lobby) if g.trivia_enabled or g.puzzle_enabled or g.digest_enabled or g.is_public]
        assert GroupMembership.query.filter_by(group_id=zeb.lobby, status='active').count() == 0 and member_ids(zeb.lobby) == {zeb.uid}
        made = _of_lobby(zeb.lobby)
        game_posts.tick()
        digest.build_due() if hasattr(digest, 'build_due') else None
        db.session.rollback()
    assert _of_lobby(zeb.lobby) == made


def test_a_members_club_and_their_lobby_dont_mix(zeb):
    """Somebody with a club who starts one with friends has both: a poll in one isn't in the other."""
    from app import app, db, GroupMembership
    with app.app_context():
        uid = GroupMembership.query.filter_by(group_id=1, status='active', role='admin').first().user_id
    c = client(uid)
    c.lobby = c.post('/api/friends', json={}).json['group_id']
    theirs = poll(c, 'WITH FRIENDS')
    clubs = c.post('/api/groups/1/polls', json={'title': 'CLUBS', 'categories': [{'title': 'A', 'options': NOMINEES}]}).json
    assert [p['title'] for p in c.get(f'/api/groups/{c.lobby}/polls').json] == ['WITH FRIENDS']
    assert 'WITH FRIENDS' not in str(c.get('/api/groups/1/polls').json) and 'WITH FRIENDS' not in str(c.get('/api/play?group_id=1').json)
    ada = come(theirs, 'Ada')
    assert ada.get(f"/api/polls/{clubs['id']}").status_code == 403 and ada.get('/api/groups/1/polls').status_code == 403
    assert [g['id'] for g in c.get('/api/groups').json] == [1]


# ─── Kept, or not ─────────────────────────────────────────────────────────────

def test_an_account_keeps_it(zeb):
    """An email makes the guest an account: the same person, their poll and everybody's votes with them."""
    from app import app, db, User
    from routes.auth import keep_guest
    from helpers import sign_in
    p = poll(zeb)
    ada = come(p, 'Ada')
    vote(ada, p)
    with app.app_context():
        keep_guest(db.session.get(User, zeb.uid), email='zeb@lobby.test')
        db.session.commit()
    zeb2 = sign_in(browser(), zeb.uid)
    [lobby] = zeb2.get('/api/friends').json['lobbies']
    assert lobby['mine'] and lobby['polls'][0]['voters'] == 1 and zeb2.get(f"/api/polls/{p['id']}").json['you_run']
    assert zeb.get('/api/friends').json['lobbies'] == []                                  # (the browser that asked isn't always theirs)


def test_an_account_they_had_takes_it_over(zeb):
    from app import app, db, User
    import accounts
    p = poll(zeb)
    with app.app_context():
        had = User(name='Zebulon B', email='zb@lobby.test', is_active=True)
        db.session.add(had)
        db.session.commit()
        uid = had.id
    c = client(uid)
    c.lobby = c.post('/api/friends', json={}).json['group_id']                            # one of their own already
    poll(c, 'OLDER')
    with app.app_context():
        accounts.absorb_guest(db.session.get(User, uid), db.session.get(User, zeb.uid))
        db.session.commit()
    c = client(uid)
    assert {x['title'] for l in c.get('/api/friends').json['lobbies'] for x in l['polls']} == {'POLLMARK', 'OLDER'}
    assert all(l['mine'] for l in c.get('/api/friends').json['lobbies']) and c.get(f"/api/polls/{p['id']}").json['you_run']


def _gone_for(uid, days):
    from app import app, db, User
    import places
    from routes.auth import expire_guests
    with app.app_context():
        db.session.get(User, uid).last_seen_at = places.server_now() - timedelta(days=days)
        db.session.commit()
        n = expire_guests()
        db.session.commit()
        return n


def test_a_guest_who_never_comes_back(zeb):
    """Their own goes with them. What they did in somebody else's stays right, with nobody's name on it."""
    from app import app, db, Group, Poll, PollVote, User
    p = poll(zeb)
    ada = come(p, 'Ada')
    vote(ada, p)
    zeb.post(f"/api/polls/{p['id']}/score", json={'winners': {p['categories'][0]['id']: p['categories'][0]['options'][0]['id']}})
    aid = ada.came.json['user']['id']
    assert _gone_for(aid, 80) == 0 and _gone_for(aid, 91) == 1
    [lobby] = zeb.get('/api/friends').json['lobbies']
    assert lobby['polls'][0]['voters'] == 1 and 'Ada' not in json.dumps(lobby)
    assert [s['user']['name'] for s in zeb.get(f"/api/polls/{p['id']}/leaderboard").json] == ['A former guest']
    assert _gone_for(zeb.uid, 91) == 1
    with app.app_context():
        assert not db.session.get(Group, zeb.lobby) and not db.session.get(Poll, p['id']) and not PollVote.query.filter_by(user_id=aid).count() and not db.session.get(User, zeb.uid)


def test_deleting_an_account_takes_its_lobby(zeb):
    from app import app, db, Group, User
    import leaving
    p = poll(zeb)
    ada = come(p, 'Ada')
    with app.app_context():
        u = db.session.get(User, zeb.uid)
        u.is_guest, u.email = False, 'z@lobby.test'
        db.session.commit()
        leaving.erase(u)
        assert not db.session.get(Group, zeb.lobby)
    assert ada.get('/api/friends').json['lobbies'] == [] and ada.get(f"/api/polls/{p['id']}").status_code in (403, 404)
