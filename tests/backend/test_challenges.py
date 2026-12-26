"""Challenges (challenges.py): members play the same set of a game against
each other with kernels on the line, others back a player; scores sealed or
live, 30 seconds a question, open seats, rematches, records and rivalries —
and who hears about it, on the site and in Discord."""
import json
from datetime import datetime, timedelta

import pytest

from helpers import a_ring_of_films, client, keep_stills


def make(c, who='Ana', **body):
    data = {'group_id': c['G'], 'kind': 'who_said', 'opponents': [c['Bo'], c['Cy']], 'stake': 3, 'questions': 3,
            'deadline': 'tonight', 'visibility': 'club', 'reveal': 'sealed', **body}
    return client(c[who]).post('/api/challenges', json=data)


def act(c, who, cid, action, **body):
    return client(c[who]).post(f'/api/challenges/{cid}/{action}', json=body)


def truth(cid, r, i):
    """The right answer to question `i` of game `r`."""
    from app import app, db, Challenge
    with app.app_context():
        state = json.loads(db.session.get(Challenge, cid).state_json)
        if state['rounds'][r]['kind'] == 'higher_lower':
            chain = state['chains'][str(r)]
            return 'before' if chain[i + 1]['year'] < chain[i]['year'] else 'after'
        return state['sets'][str(r)][i]['answer']


def play(c, who, cid, rights):
    """Play every question: right where `rights` says so, wrong otherwise."""
    shown = []
    for right in rights:
        q = client(c[who]).get(f'/api/challenges/{cid}/play').json['question']
        if not q:
            break
        shown.append(q)
        good = truth(cid, q['round'], q['q'])
        choice = good if right else ((good + 1) % len(q['options']) if isinstance(good, int)
                                     else ('after' if good == 'before' else 'before'))
        r = client(c[who]).post(f'/api/challenges/{cid}/play', json={'choice': choice})
        assert r.status_code == 200, r.json
    return shown


def kernels(c, who):
    return client(c[who]).get(f"/api/kernels?group_id={c['G']}").json


def test_off_until_the_club_turns_it_on(club):
    from app import app, db, Group
    with app.app_context():
        db.session.get(Group, club['G']).challenges_enabled = False
        db.session.commit()
    r = make(club)
    assert r.status_code == 400 and 'off' in r.json['error']


def test_everyone_gets_the_same_set_and_the_top_score_takes_the_pot(club):
    r = make(club)
    assert r.status_code == 201, r.json
    cid = r.json['id']
    assert r.json['pot'] == 3 and [p['status'] for p in r.json['players']] == ['accepted', 'invited', 'invited']
    for who in ('Bo', 'Cy'):
        assert act(club, who, cid, 'respond', accept=True).status_code == 200
    a = play(club, 'Ana', cid, [True, True, True])
    b = play(club, 'Bo', cid, [True, False, True])
    assert [(q['quote'], q['options']) for q in a] == [(q['quote'], q['options']) for q in b]    # the identical set
    view = client(club['Di']).get(f'/api/challenges/{cid}').json
    assert view['status'] == 'open' and all(p['score'] is None for p in view['players'])        # sealed
    mine = client(club['Ana']).get(f'/api/challenges/{cid}').json
    assert next(p for p in mine['players'] if p['user']['id'] == club['Ana'])['score'] == 3    # but you see yours
    play(club, 'Cy', cid, [False, False, False])
    done = client(club['Di']).get(f'/api/challenges/{cid}').json
    assert done['status'] == 'done' and done['pot'] == 9
    by = {p['user']['name']: p for p in done['players']}
    assert (by['Ana']['score'], by['Bo']['score'], by['Cy']['score']) == (3, 2, 0)
    assert (by['Ana']['net'], by['Bo']['net'], by['Cy']['net']) == (6, -3, -3) and by['Ana']['winner']
    asked = done['results'][0]['questions']
    assert len(done['results']) == 1 and len(asked) == 3 and asked[1]['answers'][str(club['Bo'])]['right'] is False
    q, bo = a[1], asked[1]['answers'][str(club['Bo'])]
    assert asked[1]['prompt'] == f"“{q['quote']}”" and asked[1]['answer'] == q['options'][truth(cid, 0, 1)] and asked[1]['what'] is None
    assert bo['said'] in q['options'] and bo['said'] != asked[1]['answer'] and asked[0]['answers'][str(club['Bo'])]['said'] is None      # right: nothing to add
    assert asked[1]['picture']['title'] == q['film']['title']
    k = kernels(club, 'Ana')
    assert k['challenges'] == 6 and k['kernels'] == 36
    row = next(r for r in client(club['Ana']).get(f"/api/groups/{club['G']}/leaderboard").json['rows']
               if r['user']['id'] == club['Ana'])
    assert row['breakdown']['challenges'] == 6 and row['stats']['challenges'] == {'played': 1, 'won': 1, 'lost': 0, 'streak': 1, 'titles': 0}


def test_a_tie_splits_the_pot_and_a_no_show_forfeits(club):
    from app import app, db, Challenge
    cid = make(club, stake=5).json['id']
    act(club, 'Bo', cid, 'respond', accept=True)
    act(club, 'Cy', cid, 'respond', accept=True)
    play(club, 'Ana', cid, [True, False, False])
    play(club, 'Bo', cid, [False, True, False])
    with app.app_context():                                              # the deadline passes; Cy never played
        db.session.get(Challenge, cid).closes_at = datetime.utcnow() - timedelta(minutes=1)
        db.session.commit()
    done = client(club['Ana']).get(f'/api/challenges/{cid}').json
    by = {p['user']['name']: p for p in done['players']}
    assert by['Cy']['status'] == 'forfeit' and by['Cy']['net'] == -5
    assert sorted((by['Ana']['net'], by['Bo']['net'])) == [2, 3]       # 15 split two ways: the odd one to whoever finished first
    assert by['Ana']['net'] == 3


def test_if_nobody_plays_every_stake_comes_back_and_nobody_won(club):
    """E12: it used to count as a win, and a streak, for all of them. Bo starts but doesn't finish; Di backed Ana."""
    import challenges
    from app import app
    was = {n: kernels(club, n)['kernels'] for n in ('Ana', 'Bo', 'Cy', 'Di')}
    cid = make(club, stake=5).json['id']
    for who in ('Bo', 'Cy'):
        act(club, who, cid, 'respond', accept=True)
    assert act(club, 'Di', cid, 'back', user_id=club['Ana'], amount=4).status_code == 200
    play(club, 'Bo', cid, [True])
    with app.app_context():
        challenges.settle_due(datetime.utcnow() + timedelta(days=4))
        assert all(r['played'] == r['won'] == r['streak'] == 0
                   for r in challenges.records([club[n] for n in ('Ana', 'Bo', 'Cy')], club['G']).values())
        assert all(challenges.stakes.on_the_line(club[n], club['G']) == 0 for n in was)
    c = client(club['Ana']).get(f'/api/challenges/{cid}').json
    assert c['status'] == 'cancelled' and not any(p['winner'] or p['net'] for p in c['players'])
    assert {n: kernels(club, n)['kernels'] for n in was} == was
    bell = client(club['Di']).get('/api/notifications').json['items'][0]
    assert bell['headline'].startswith('Called off') and bell['detail'] == 'Not enough of you played, so nothing changed hands.'


def test_live_scores_show_as_each_player_finishes(club):
    cid = make(club, reveal='live').json['id']
    act(club, 'Bo', cid, 'respond', accept=True)
    play(club, 'Bo', cid, [True, True, False])
    view = client(club['Di']).get(f'/api/challenges/{cid}').json
    assert next(p for p in view['players'] if p['user']['id'] == club['Bo'])['score'] == 2


def test_thirty_seconds_a_question(club):
    from app import app, db, ChallengePlayer
    cid = make(club).json['id']
    q = client(club['Ana']).get(f'/api/challenges/{cid}/play').json['question']
    assert q['q'] == 0 and q['ends_at']
    with app.app_context():                                              # Ana walks away for a minute
        p = ChallengePlayer.query.filter_by(challenge_id=cid, user_id=club['Ana']).one()
        prog = json.loads(p.progress_json)
        prog['shown_at'] = (datetime.utcnow() - timedelta(seconds=60)).isoformat()
        p.progress_json = json.dumps(prog)
        db.session.commit()
    q = client(club['Ana']).get(f'/api/challenges/{cid}/play').json['question']
    assert q['q'] == 1                                                                            # the first ran out: on to the next
    r = client(club['Ana']).post(f'/api/challenges/{cid}/play', json={'choice': truth(cid, 0, 1)}).json
    assert r['answered']['q'] == 1 and r['answered']['last']['right']
    with app.app_context():
        answers = json.loads(ChallengePlayer.query.filter_by(challenge_id=cid, user_id=club['Ana']).one().progress_json)['answers']
    assert answers[0]['timeout'] and answers[0]['points'] == 0


def test_backing_a_player(club):
    cid = make(club, stake=2).json['id']
    act(club, 'Bo', cid, 'respond', accept=True)
    act(club, 'Cy', cid, 'respond', accept=True)
    assert act(club, 'Bo', cid, 'back', user_id=club['Ana'], amount=3).status_code == 400          # players can't back
    assert act(club, 'Di', cid, 'back', user_id=club['Bo'], amount=11).status_code == 400          # 1–10
    assert act(club, 'Di', cid, 'back', user_id=club['Bo'], amount=4).status_code == 200
    assert act(club, 'Di', cid, 'back', user_id=club['Cy'], amount=1).status_code == 400           # once
    assert client(club['Di']).get(f'/api/challenges/{cid}').json['backing']['total'] == 4
    assert client(club['Di']).get(f"/api/challenges?group_id={club['G']}").json['on_the_line'] == 4
    play(club, 'Bo', cid, [True, True, True])
    assert not client(club['Di']).get(f'/api/challenges/{cid}').json['backing']['open']             # closed once someone finishes
    play(club, 'Ana', cid, [True, False, False])
    play(club, 'Cy', cid, [False, False, False])
    done = client(club['Di']).get(f'/api/challenges/{cid}').json
    assert done['backing']['mine'] == {'backing_id': club['Bo'], 'amount': 4, 'net': 0}            # only backer of the winner: theirs back
    assert kernels(club, 'Di')['challenges'] == 0


def test_the_backing_pot_goes_to_whoever_backed_the_winner(club):
    from app import app, db, GroupMembership, KernelGift, User, Showtime
    with app.app_context():                                              # a second onlooker, with kernels
        fay = User(name='Fay', email='fay@versus.test', is_active=True)
        db.session.add(fay)
        db.session.flush()
        db.session.add(GroupMembership(user_id=fay.id, group_id=club['G'], status='active'))
        db.session.add(KernelGift(giver_id=club['Gift'], recipient_id=fay.id, group_id=club['G'],
                                  showtime_id=Showtime.query.first().id, week=datetime(2026, 1, 5).date(), amount=20))
        db.session.commit()
        club['Fay'] = fay.id
    cid = make(club, opponents=[club['Bo']], stake=0).json['id']
    act(club, 'Bo', cid, 'respond', accept=True)
    act(club, 'Di', cid, 'back', user_id=club['Bo'], amount=6)
    act(club, 'Fay', cid, 'back', user_id=club['Ana'], amount=3)
    play(club, 'Bo', cid, [True, True, True])
    play(club, 'Ana', cid, [False, False, False])
    assert kernels(club, 'Di')['challenges'] == 3 and kernels(club, 'Fay')['challenges'] == -3
    assert kernels(club, 'Bo')['challenges'] == 0                        # stake 0: bragging rights only


def test_you_can_only_put_in_what_you_have(club):
    from app import app, db, Group
    with app.app_context():
        db.session.get(Group, club['G']).challenge_max_stake = 50
        db.session.commit()
    r = make(club, stake=40)
    assert r.status_code == 400 and 'You have 30 🍿' in r.json['error']
    cid = make(club, stake=15).json['id']
    assert make(club, stake=10, opponents=[club['Di']]).status_code == 201
    assert 'You have 5 🍿' in make(club, stake=15, opponents=[club['Di']]).json['error']           # 25 already on the line
    assert act(club, 'Bo', cid, 'respond', accept=True).status_code == 200


def test_fewer_than_two_players_is_called_off(club):
    cid = make(club).json['id']
    act(club, 'Bo', cid, 'respond', accept=False)
    act(club, 'Cy', cid, 'respond', accept=False)
    done = client(club['Ana']).get(f'/api/challenges/{cid}').json
    assert done['status'] == 'cancelled' and kernels(club, 'Ana')['kernels'] == 30


def test_the_creator_can_call_it_off_or_end_it_early(club):
    cid = make(club).json['id']
    assert act(club, 'Bo', cid, 'cancel').status_code == 400                                       # not Bo's to call off
    assert act(club, 'Ana', cid, 'cancel').json['status'] == 'cancelled'
    cid = make(club, seats=2).json['id']
    act(club, 'Bo', cid, 'respond', accept=True)
    play(club, 'Ana', cid, [True, True, True])
    assert act(club, 'Ana', cid, 'end').status_code == 400                                         # Bo hasn't played
    play(club, 'Bo', cid, [True, False, False])
    r = act(club, 'Ana', cid, 'end').json
    assert r['status'] == 'done' and next(p for p in r['players'] if p['user']['id'] == club['Cy'])['status'] == 'expired'


def test_open_seats(club):
    cid = make(club, opponents=[], seats=1).json['id']
    assert act(club, 'Eve', cid, 'join').status_code == 404                                        # not in the club
    assert act(club, 'Di', cid, 'join').json['seats_left'] == 0
    assert act(club, 'Cy', cid, 'join').status_code == 400                                         # full
    play(club, 'Ana', cid, [True, True, False])
    play(club, 'Di', cid, [True, False, False])
    assert client(club['Di']).get(f'/api/challenges/{cid}').json['status'] == 'done'


def test_rematch_and_double_or_nothing(club):
    cid = make(club, opponents=[club['Bo']], stake=4).json['id']
    act(club, 'Bo', cid, 'respond', accept=True)
    play(club, 'Ana', cid, [True, True, True])
    play(club, 'Bo', cid, [False, False, False])
    r = act(club, 'Bo', cid, 'rematch', double=True)
    assert r.status_code == 201 and r.json['stake'] == 8 and r.json['rematch_of'] == cid
    assert [(p['user']['name'], p['status']) for p in r.json['players']] == [('Bo', 'accepted'), ('Ana', 'invited')]
    assert client(club['Ana']).get(f'/api/challenges/{cid}').json['rematch'] == r.json['id']


def test_a_rematch_asks_whoever_is_still_in_the_club(club):
    from app import app, GroupMembership
    import joining
    cid = make(club, opponents=[club['Bo'], club['Cy']], stake=0).json['id']
    for who in ('Bo', 'Cy'):
        act(club, who, cid, 'respond', accept=True)
    for who in ('Ana', 'Bo', 'Cy'):
        play(club, who, cid, [True, False, True])
    out = lambda who: joining.leave(GroupMembership.query.filter_by(user_id=club[who], status='active').one())
    offered = lambda: client(club['Ana']).get(f'/api/challenges/{cid}').json['you']['can_rematch']
    with app.app_context():
        out('Cy')
    assert offered()
    r = act(club, 'Ana', cid, 'rematch')
    assert r.status_code == 201 and [p['user']['name'] for p in r.json['players']] == ['Ana', 'Bo']
    with app.app_context():
        out('Bo')
    assert not offered() and act(club, 'Ana', cid, 'rematch').status_code == 400


def test_higher_or_lower_is_one_run_on_the_same_films(club):
    cid = make(club, kind='higher_lower', opponents=[club['Bo']]).json['id']
    act(club, 'Bo', cid, 'respond', accept=True)
    a = play(club, 'Ana', cid, [True, True, False, True])
    b = play(club, 'Bo', cid, [True, False, True])
    assert len(a) == 3 and len(b) == 2                                                             # a miss ends the run
    assert [q['current']['title'] for q in a[:2]] == [q['current']['title'] for q in b[:2]]
    done = client(club['Ana']).get(f'/api/challenges/{cid}').json
    assert {p['user']['name']: p['score'] for p in done['players']} == {'Ana': 2, 'Bo': 1}


def test_records_and_rivals(club):
    for winner in ('Ana', 'Ana', 'Bo'):
        cid = make(club, opponents=[club['Bo']], stake=1).json['id']
        act(club, 'Bo', cid, 'respond', accept=True)
        play(club, 'Ana', cid, [winner == 'Ana'] * 3)
        play(club, 'Bo', cid, [winner == 'Bo'] * 3)
    r = client(club['Bo']).get(f"/api/challenges/rivals?group_id={club['G']}&user_id={club['Ana']}").json
    assert r['record'] == {'played': 3, 'won': 2, 'lost': 1, 'streak': 0, 'titles': 0}
    assert r['rivals'][0]['user']['name'] == 'Bo' and (r['rivals'][0]['won'], r['rivals'][0]['lost']) == (2, 1)
    assert (r['versus_you']['won'], r['versus_you']['lost']) == (2, 1)                            # Ana against Bo, as Bo sees it


def test_who_sees_a_challenge(club):
    hidden = make(club, visibility='players').json['id']
    shown = make(club, opponents=[club['Bo']]).json['id']
    listed = [c['id'] for c in client(club['Di']).get(f"/api/challenges?group_id={club['G']}").json['challenges']]
    assert shown in listed and hidden not in listed
    assert client(club['Di']).get(f'/api/challenges/{hidden}').status_code == 404
    assert client(club['Eve']).get(f'/api/challenges/{shown}').status_code == 404


def test_who_hears_about_it(club):
    """Invites wait in the bell (and go out by DM, email or push only if
    chosen); results reach players and backers; new club challenges only those who asked."""
    import notify
    from app import app, db, Notification, User
    with app.app_context():
        notify.set_prefs(db.session.get(User, club['Cy']), {'types': {'challenge_open': True}})
        notify.set_prefs(db.session.get(User, club['Bo']), {'channels': {'discord': True}})
        db.session.commit()
    cid = make(club, opponents=[club['Bo']]).json['id']
    with app.app_context():
        notes = {(n.user_id, n.kind): n.channels for n in Notification.query.filter(Notification.kind.like('challenge_%'))}
    assert notes == {(club['Bo'], 'challenge_invite'): 'discord', (club['Cy'], 'challenge_open'): ''}
    bell = client(club['Bo']).get('/api/notifications').json['items'][0]
    assert bell['headline'] == 'Ana challenges you: Who said it' and bell['needs_answer'] and bell['link'] == f'/challenges/{cid}'
    act(club, 'Di', cid, 'back', user_id=club['Bo'], amount=2)
    act(club, 'Bo', cid, 'respond', accept=True)
    assert not client(club['Bo']).get('/api/notifications').json['items'][-1]['needs_answer']   # answered
    play(club, 'Ana', cid, [True, True, True])
    play(club, 'Bo', cid, [False, False, False])
    with app.app_context():
        got = sorted((n.user_id, n.kind) for n in Notification.query.filter(Notification.kind.in_(('challenge_result', 'challenge_backed'))))
    assert got == sorted([(club['Bo'], 'challenge_backed'), (club['Ana'], 'challenge_result'),
                          (club['Bo'], 'challenge_result'), (club['Di'], 'challenge_result')])
    di = client(club['Di']).get('/api/notifications').json['items'][0]
    assert di['headline'] == 'Who said it: Ana won'
    assert di['detail'] == 'You backed Bo · nobody backed Ana, so your 2 🍿 came back'


def test_discord_posts_follow_the_creators_setting_and_never_ping(club):
    import app as A
    from app import app, db, DiscordPost, User, render_post, set_share_pref
    from helpers import all_linked_present
    with app.app_context():
        for n, did in (('Ana', '9910'), ('Cy', '9912')):
            db.session.get(User, club[n]).discord_user_id = did
        set_share_pref(db.session.get(User, club['Cy']), 'challenge', 'never')
        db.session.commit()
    A.HOME_GROUP_ID = club['G']
    all_linked_present()
    cid = make(club, announce='now').json['id']
    with app.app_context():
        post = DiscordPost.query.filter_by(kind='challenge', ref_id=cid).one()
        payload = render_post(post)
    assert payload['game'] == 'Who said it' and payload['by'] == 'Ana' and payload['pot'] == 3
    assert [p['name'] for p in payload['players']] == ['Ana', 'Bo', None]                         # Cy said Never
    assert [p['invited'] for p in payload['players']] == [False, True, True]
    quiet = make(club, visibility='players', announce='now').json['id']
    with app.app_context():
        assert DiscordPost.query.filter_by(kind='challenge', ref_id=quiet).count() == 0              # not the club's to see


def test_posting_in_discord_is_the_creators_call_on_the_spot(club):
    """Whatever "Challenges I start or play" says, the creator can post this
    one (their name shows) or not post it."""
    import app as A
    from app import app, db, DiscordPost, User, render_post, set_share_pref
    from helpers import all_linked_present
    with app.app_context():
        ana = db.session.get(User, club['Ana'])
        ana.discord_user_id = '9910'
        set_share_pref(ana, 'challenge', 'never')
        db.session.commit()
    A.HOME_GROUP_ID = club['G']
    all_linked_present()
    posted = make(club, announce='now').json['id']
    with app.app_context():
        assert render_post(DiscordPost.query.filter_by(kind='challenge', ref_id=posted).one())['by'] == 'Ana'
        set_share_pref(db.session.get(User, club['Ana']), 'challenge', 'always')
        db.session.commit()
    kept = make(club, announce='none').json['id']
    default = make(club).json['id']
    with app.app_context():
        assert DiscordPost.query.filter_by(kind='challenge', ref_id=kept).count() == 0
        assert DiscordPost.query.filter_by(kind='challenge', ref_id=default).count() == 1           # Always, nothing said


def test_a_challenge_still_is_each_players_own(club, monkeypatch):
    import quizzes
    keep_stills(monkeypatch)
    monkeypatch.setattr(quizzes, 'crop_still', lambda state, step: b'jpeg-' + str(step).encode())
    cid = make(club, kind='still', opponents=[club['Bo']]).json['id']
    act(club, 'Bo', cid, 'respond', accept=True)
    a = client(club['Ana']).get(f'/api/challenges/{cid}/play').json['question']
    assert '/api/challenges/still/' in a['image'] and '/0/0/' in a['image']                        # game 0, question 0
    b = client(club['Bo']).get(f'/api/challenges/{cid}/play').json['question']
    assert a['image'] != b['image'] and a['options'] == b['options']
    assert client().get(a['image']).data == b'jpeg-1'
    assert client().get(a['image'].replace('-1.jpg', '-2.jpg')).status_code == 404                 # no peeking ahead
    client(club['Ana']).post(f'/api/challenges/{cid}/play', json={'choice': 'more'})
    assert client().get(a['image'].replace('-1.jpg', '-2.jpg')).data == b'jpeg-2'


def test_the_feed_shows_club_challenges(club):
    cid = make(club, opponents=[club['Bo']]).json['id']
    make(club, visibility='players', opponents=[club['Cy']])
    cards = client(club['Di']).get(f"/api/feed?group_id={club['G']}&type=games").json['cards']
    mine = [c for c in cards if c['type'] == 'challenge']
    assert len(mine) == 1 and mine[0]['challenge']['id'] == cid and mine[0]['challenge']['status'] == 'open'


def test_a_gauntlet_is_won_on_games_then_points(club):
    """Several games: each game's top scorer wins it; most games won takes it
    — here one each, so kernels scored decide."""
    r = make(club, opponents=[club['Bo']], rounds=[{'kind': 'who_said', 'questions': 2}, {'kind': 'higher_lower'}])
    assert r.status_code == 201, r.json
    c = r.json
    assert c['gauntlet'] and [x['kind'] for x in c['rounds']] == ['who_said', 'higher_lower']
    assert c['games_line'] == 'Gauntlet: Who said it, Higher or lower'
    act(club, 'Bo', c['id'], 'respond', accept=True)
    play(club, 'Ana', c['id'], [True, True, False])                 # Who said it 2, then a higher-or-lower miss
    play(club, 'Bo', c['id'], [False, False, True, False])          # Who said it 0, then a run of 1
    done = client(club['Ana']).get(f"/api/challenges/{c['id']}").json
    by = {p['user']['name']: p for p in done['players']}
    assert (by['Ana']['rounds_won'], by['Bo']['rounds_won']) == (1, 1)
    assert by['Ana']['winner'] and by['Ana']['round_scores'] == [2, 0] and by['Bo']['round_scores'] == [0, 1]
    assert [res['winners'] for res in done['results']] == [[club['Ana']], [club['Bo']]]
    assert len(done['results'][1]['questions']) == 2                # Bo's run: one right, then the miss


def test_games_can_be_random_and_any_length(club, monkeypatch):
    keep_stills(monkeypatch)
    c = make(club, kind='gauntlet', games=3, questions=12).json
    kinds = [x['kind'] for x in c['rounds']]
    assert sorted(kinds) == ['higher_lower', 'still', 'who_said']    # random: each of the club's games once
    assert {x['questions'] for x in c['rounds'] if x['kind'] != 'higher_lower'} == {10}       # 1–10 a game
    one = make(club, kind='random', questions=8).json
    assert len(one['rounds']) == 1 and one['rounds'][0]['kind'] in ('who_said', 'higher_lower', 'still')
    assert make(club, rounds=[{'kind': 'emoji'}]).json['error'] == "Pick from the club's games."   # not on here


def test_the_games_can_be_picked_again_until_someone_plays(club, monkeypatch):
    keep_stills(monkeypatch)                                        # if Name the film comes up
    cid = make(club, kind='gauntlet', games=2).json['id']
    r = act(club, 'Ana', cid, 'games', rounds=[{'kind': 'who_said', 'questions': 4}])
    assert r.status_code == 200 and [x['kind'] for x in r.json['rounds']] == ['who_said'] and not r.json['gauntlet']
    assert act(club, 'Bo', cid, 'games', rounds=[{'kind': 'higher_lower'}]).status_code == 400    # not Bo's to change
    client(club['Ana']).get(f'/api/challenges/{cid}/play')
    assert act(club, 'Ana', cid, 'games', rounds=[{'kind': 'higher_lower'}]).status_code == 400   # someone's started


def test_who_played_beats_who_didnt(club):
    """Bo got the first one right, then never came back; Ana played them all
    and got none: Ana played, so Ana takes the pot."""
    import challenges
    from app import app
    cid = make(club, opponents=[club['Bo']], questions=3, stake=2).json['id']
    act(club, 'Bo', cid, 'respond', accept=True)
    play(club, 'Bo', cid, [True])
    play(club, 'Ana', cid, [False] * 3)
    with app.app_context():
        challenges.settle_due(datetime.utcnow() + timedelta(days=4))
    done = client(club['Ana']).get(f'/api/challenges/{cid}').json
    nets = {p['user']['name']: (p['status'], p['net'], p['winner']) for p in done['players']}
    assert nets == {'Ana': ('finished', 2, True), 'Bo': ('forfeit', -2, False)}


def test_decided_the_moment_the_last_player_runs_out_of_time(club):
    """Found in the Play demo: the last player's last question ran out while they were away. Coming
    back finishes them (a miss), and that decides it then, not at the deadline."""
    from app import app, db, ChallengePlayer
    cid = make(club, opponents=[club['Bo']], questions=1, stake=0).json['id']
    act(club, 'Bo', cid, 'respond', accept=True)
    play(club, 'Bo', cid, [True])
    client(club['Ana']).get(f'/api/challenges/{cid}/play')                       # Ana sees her question, then walks away
    with app.app_context():
        p = ChallengePlayer.query.filter_by(challenge_id=cid, user_id=club['Ana']).one()
        prog = json.loads(p.progress_json)
        prog['shown_at'] = (datetime.utcnow() - timedelta(seconds=60)).isoformat()
        p.progress_json = json.dumps(prog)
        db.session.commit()
    r = client(club['Ana']).get(f'/api/challenges/{cid}/play').json
    assert r['question'] is None and r['challenge']['status'] == 'done'
    assert [p['user']['name'] for p in r['challenge']['players'] if p.get('winner')] == ['Bo']


def test_your_turn_says_who_its_against(club):
    """Found in the Play demo: two "Your turn: Trivia" lines on Today looked the same. Each names the
    other players (not anyone who declined)."""
    cid = make(club).json['id']
    turn = lambda: client(club['Ana']).get('/api/play', query_string={'group_id': club['G']}).json['challenges']['your_turn']
    assert [(c['id'], c['against']) for c in turn()] == [(cid, 'Bo, Cy')]
    act(club, 'Cy', cid, 'respond', accept=False)
    assert turn()[0]['against'] == 'Bo'


def test_a_double_tap_never_answers_the_next_question(club):
    """The same answer sent three times used to answer three questions, each with kernels on it."""
    cid = make(club).json['id']
    act(club, 'Bo', cid, 'respond', accept=True)
    ana = client(club['Ana'])
    q = ana.get(f'/api/challenges/{cid}/play').json['question']
    tap = {'choice': 0, 'turn': q['turn']}
    first = ana.post(f'/api/challenges/{cid}/play', json=tap)
    assert first.status_code == 200 and first.json['question']['q'] == 1
    again = [ana.post(f'/api/challenges/{cid}/play', json=tap) for _ in range(2)]
    assert [(r.status_code, r.json['code']) for r in again] == [(409, 'stale')] * 2
    assert ana.get(f'/api/challenges/{cid}/play').json['question']['q'] == 1
    assert 0 < first.json['question']['left_ms'] <= 30_000                  # the clock without trusting the phone's


def test_backing_someone_who_declines_comes_back(club):
    cid = make(club, opponents=[club['Bo'], club['Cy']], stake=0).json['id']
    act(club, 'Bo', cid, 'respond', accept=True)
    assert act(club, 'Di', cid, 'back', user_id=club['Cy'], amount=4).status_code == 200
    act(club, 'Cy', cid, 'respond', accept=False)
    di = client(club['Di'])
    assert di.get(f"/api/challenges?group_id={club['G']}").json['on_the_line'] == 0          # at once, not when it's decided
    assert act(club, 'Di', cid, 'back', user_id=club['Bo'], amount=2).status_code == 200     # and free to back someone else


def test_backing_someone_who_never_answers_comes_back(club):
    from app import app, db, Challenge
    from challenges import settle
    cid = make(club, opponents=[club['Bo'], club['Cy']], stake=0).json['id']
    act(club, 'Bo', cid, 'respond', accept=True)
    act(club, 'Di', cid, 'back', user_id=club['Cy'], amount=4)
    play(club, 'Ana', cid, [True, True, True])
    with app.app_context():
        settle(db.session.get(Challenge, cid))
    assert kernels(club, 'Di')['challenges'] == 0


def test_the_gauntlet_winners_note_says_first(club):
    """Games won decide it, so the winner is 1st even with fewer points."""
    from app import app, Notification
    r = make(club, opponents=[club['Bo']], rounds=[{'kind': 'who_said', 'questions': n} for n in (1, 1, 3)])
    assert r.status_code == 201, r.json
    cid = r.json['id']
    act(club, 'Bo', cid, 'respond', accept=True)
    play(club, 'Ana', cid, [True, True, False, False, False])
    play(club, 'Bo', cid, [False, False, True, True, True])
    with app.app_context():
        notes = {n.user_id: json.loads(n.payload_json) for n in Notification.query.filter_by(kind='challenge_result')}
    assert (notes[club['Ana']]['place'], notes[club['Bo']]['place']) == (1, 2)
    assert notes[club['Ana']]['score'] < notes[club['Bo']]['score']


def test_a_challenge_is_decided_once(club):
    """Two requests get there together: the second changes nothing and tells nobody again."""
    from app import app, db, Challenge, Notification
    import challenges
    cid = make(club, opponents=[club['Bo']]).json['id']
    act(club, 'Bo', cid, 'respond', accept=True)
    with app.app_context():
        ch = db.session.get(Challenge, cid)
        assert ch.status == 'open'                                          # what the slower request read
        with db.engine.begin() as other:
            other.exec_driver_sql("UPDATE challenge SET status = 'done' WHERE id = ?", (cid,))
        challenges.settle(ch)
        assert not Notification.query.filter_by(kind='challenge_result').count()


def test_one_bad_challenge_doesnt_hold_up_the_rest(club, monkeypatch):
    from app import app, db, Challenge
    import challenges
    ids = [make(club, opponents=[club['Bo']]).json['id'] for _ in range(2)]
    real = challenges.in_game
    monkeypatch.setattr(challenges, 'in_game', lambda ch: 1 / 0 if ch.id == ids[0] else real(ch))
    with app.app_context():
        for cid in ids:
            db.session.get(Challenge, cid).closes_at = datetime.utcnow() - timedelta(minutes=1)
        db.session.commit()
        challenges.settle_due()
        assert [db.session.get(Challenge, cid).status for cid in ids] == ['open', 'cancelled']


def add_quotes(texts, character='Rick'):
    from app import app, db, Quote
    with app.app_context():
        db.session.add_all([Quote(text=t, movie='Casablanca', character=character) for t in texts])
        db.session.commit()


LINES = ['We’ll always have Paris.', 'Round up the usual suspects.', 'I stick my neck out for nobody.']


def test_two_reaching_a_question_together_get_the_same_one(club, monkeypatch):
    """Making one can commit (it looks at what's stored), and what the other player got meanwhile was then written over:
    Bo was asked one thing, and marked on another."""
    import challenges
    import quizzes
    from app import app, db, Challenge
    cid = make(club, opponents=[club['Bo']]).json['id']
    act(club, 'Bo', cid, 'respond', accept=True)
    start, *rest = quizzes.RULES['who_said']
    ana, bo = client(club['Ana']), client(club['Bo'])
    for who in (ana, bo):
        who.get(f'/api/challenges/{cid}/play')                                   # both on the first one, which is there from the start
    bos = {}

    def slow(*a, **k):
        mine = start(*a, **k)
        if 'started' in bos:
            return mine
        bos['started'] = True                                                    # Bo gets there while Ana's is being made
        bos['second'] = bo.post(f'/api/challenges/{cid}/play', json={'choice': 0}).json['question']
        db.session.commit()
        return {**mine, 'options': bos['second']['options'][::-1]}
    monkeypatch.setitem(quizzes.RULES, 'who_said', (slow, *rest))
    anas = ana.post(f'/api/challenges/{cid}/play', json={'choice': 0}).json['question']
    again = bo.get(f'/api/challenges/{cid}/play').json['question']
    assert anas['q'] == again['q'] == 1 and anas['options'] == bos['second']['options'] == again['options']
    with app.app_context():
        assert len(challenges._made(challenges._state(db.session.get(Challenge, cid)), 0)) == 2


# ── Trivia's kinds, in a challenge ──

@pytest.fixture
def ordered(club, monkeypatch):
    """A challenge of three trivia questions, Ana against Bo; the first is four films to put in order."""
    import trivia
    from app import app, db, Group
    with app.app_context():
        db.session.get(Group, club['G']).trivia_enabled = True
        db.session.commit()
    n = iter(range(9))

    def made(*a, **k):
        i = next(n)
        order = {'kind': 'order', 'prompt': 'Put these in order, oldest first.', 'shape': 'order', 'answer': 5} if i == 0 else {}
        return {'kind': 'first', 'prompt': f'Which came first? {i}', 'shape': None, 'answer': 0, 'options': ['Vertigo', 'Heat', 'Alien', 'Stalker'],
                'ref': str(i), 'movie_id': None, 'tmdb_id': None, 'difficulty': 'hard', 'show': None, **order}
    monkeypatch.setattr(trivia, 'make_question', made)
    cid = make(club, kind='trivia', opponents=[club['Bo']]).json['id']
    act(club, 'Bo', cid, 'respond', accept=True)
    return cid


def test_films_put_in_order_in_a_challenge(club, ordered):
    import questions
    import trivia
    right = questions.order_of(5, 4)
    ana, bo = client(club['Ana']), client(club['Bo'])
    q = ana.get(f'/api/challenges/{ordered}/play').json['question']
    assert (q['kind'], q['what'], q['shape'], q['worth']) == ('trivia', 'Put in order', 'order', trivia.worth('daily', 'hard')) and 'order' not in q
    say = lambda who, choice: who.post(f'/api/challenges/{ordered}/play', json={'choice': choice, 'turn': q['turn']})
    assert [say(ana, x).status_code for x in ([0, 1], [0, 0, 1, 2], 24)] == [400] * 3
    got = say(ana, right).json
    assert got['answered']['last']['right'] and got['answered']['score'] == q['worth'] and got['answered']['order'] == got['answered']['yours'] == right
    assert bo.get(f'/api/challenges/{ordered}/play').json['question']['options'] == q['options']
    got = say(bo, [*right[:2], right[3], right[2]]).json                                  # two in place is nothing
    assert not got['answered']['last']['right'] and got['answered']['score'] == 0 and got['question']['shape'] == 'pick'


def test_what_trivia_can_be_in_a_challenge():
    import question_kinds as kinds
    left_out = {k for k, kind in kinds.KINDS.items() if kinds.CHALLENGE not in kind.where}
    assert left_out == {'plot', 'town', 'awards', 'still', 'emoji', 'who_said', 'higher_lower'}


def test_no_quote_comes_up_twice_while_others_are_left(club, monkeypatch):
    """E15: across a challenge's games, and trivia and Who said it draw from the same quotes."""
    import questions
    from app import app, db, Challenge, Group
    add_quotes(LINES)                                                            # four in all, with the fixture's
    for _ in range(3):
        cid = make(club, opponents=[club['Bo']], rounds=[{'kind': 'who_said', 'questions': 2}] * 2).json['id']
        assert len({q['quote'] for q in play(club, 'Ana', cid, [True] * 4)}) == 4
    with app.app_context():
        db.session.get(Group, club['G']).trivia_enabled = True
        db.session.commit()
    monkeypatch.setattr(questions, 'KINDS', {'quote': questions.KINDS['quote']})
    for _ in range(3):
        cid = make(club, opponents=[club['Bo']], rounds=[{'kind': 'trivia', 'questions': 2}, {'kind': 'who_said', 'questions': 2}]).json['id']
        assert len(play(club, 'Ana', cid, [True] * 4)) == 4
        with app.app_context():
            sets = json.loads(db.session.get(Challenge, cid).state_json)['sets']
        assert len({q['ref'] for qs in sets.values() for q in qs}) == 4


def test_a_game_that_runs_dry_ends_there_for_everyone(club, monkeypatch):
    """E11: TMDB went down for Ana after one still and was back for Bo, who got more questions (and won)."""
    up = [True]
    keep_stills(monkeypatch, lambda path: b'jpeg' if up[0] else None)
    cid = make(club, opponents=[club['Bo']], rounds=[{'kind': 'still', 'questions': 4}, {'kind': 'who_said', 'questions': 1}]).json['id']
    act(club, 'Bo', cid, 'respond', accept=True)
    first = client(club['Ana']).get(f'/api/challenges/{cid}/play').json['question']
    up[0] = False
    a = [first, *play(club, 'Ana', cid, [True] * 5)[1:]]
    up[0] = True
    b = play(club, 'Bo', cid, [True] * 5)
    assert [q['kind'] for q in a] == [q['kind'] for q in b] == ['still', 'who_said']
    assert [q['options'] for q in a] == [q['options'] for q in b] and b[0]['of'] == 1             # and it says so
    done = client(club['Ana']).get(f'/api/challenges/{cid}').json
    assert done['status'] == 'done' and {p['score'] for p in done['players']} == {4} and [len(r['questions']) for r in done['results']] == [1, 1]


def test_games_there_is_nothing_for_leave_the_old_ones_in_place(club):
    cid = make(club, opponents=[club['Bo']]).json['id']
    r = act(club, 'Ana', cid, 'games', rounds=[{'kind': 'still', 'questions': 3}])
    assert r.status_code == 400 and 'nothing to play that with' in r.json['error']
    assert [x['kind'] for x in client(club['Ana']).get(f'/api/challenges/{cid}').json['rounds']] == ['who_said']
    assert len(play(club, 'Ana', cid, [True] * 3)) == 3


def test_quitting_while_ahead_isnt_a_win(club):
    """E14: Bo was ahead and never finished. Ana took the pot, so Ana's ahead in their record too, and Bo won no game."""
    import challenges
    import scout
    from app import app, db, Challenge
    cid = make(club, opponents=[club['Bo']], rounds=[{'kind': 'who_said', 'questions': 2}, {'kind': 'who_said', 'questions': 2}]).json['id']
    act(club, 'Bo', cid, 'respond', accept=True)
    play(club, 'Bo', cid, [True, True, True])
    play(club, 'Ana', cid, [False, False, False, True])
    with app.app_context():
        challenges.settle_due(datetime.utcnow() + timedelta(days=4))
        assert challenges.head_to_head(club['G'], club['Bo'], club['Ana']) == {'won': 0, 'lost': 1, 'tied': 0, 'played': 1}
        assert challenges.head_to_head(club['G'], club['Ana'], club['Bo']) == {'won': 1, 'lost': 0, 'tied': 0, 'played': 1}
        assert scout._versus(club['G'], club['Bo'])[club['Ana']] == {'won': 0, 'lost': 1, 'tied': 0, 'played': 1}
        assert scout._games_by_member(club['G'])[club['Bo']] == {'who_said': [2, 0]}
        [post] = [challenges.post_payload(db.session.get(Challenge, cid))]
        assert {p['net']: p['rounds_won'] for p in post['players']} == {3: 1, -3: 0}
    done = client(club['Ana']).get(f'/api/challenges/{cid}').json
    assert [r['winners'] for r in done['results']] == [[], [club['Ana']]]
    assert {p['user']['name']: (p['rounds_won'], p['net']) for p in done['players']} == {'Ana': (1, 3), 'Bo': (0, -3)}


def test_two_who_quit_are_even(club):
    import challenges
    from app import app
    cid = make(club).json['id']
    for who in ('Bo', 'Cy'):
        act(club, who, cid, 'respond', accept=True)
    play(club, 'Bo', cid, [True])
    play(club, 'Cy', cid, [False] * 3)
    with app.app_context():
        challenges.settle_due(datetime.utcnow() + timedelta(days=4))
        assert challenges.head_to_head(club['G'], club['Ana'], club['Bo'])['tied'] == 1
        assert challenges.head_to_head(club['G'], club['Cy'], club['Bo'])['won'] == 1


def test_your_wrong_pick_is_shown_and_a_choice_off_the_list_is_refused(club):
    cid = make(club, opponents=[club['Bo']]).json['id']
    client(club['Ana']).get(f'/api/challenges/{cid}/play')
    for choice in (4, -1, None, True):
        assert client(club['Ana']).post(f'/api/challenges/{cid}/play', json={'choice': choice}).status_code == 400
    wrong = (truth(cid, 0, 0) + 1) % 4
    r = client(club['Ana']).post(f'/api/challenges/{cid}/play', json={'choice': wrong}).json
    assert r['answered']['picked'] == wrong and r['answered']['answer'] != wrong and r['question']['picked'] is None


def leave(c, who, by=None):
    from app import app, db, GroupMembership
    if by:
        with app.app_context():
            GroupMembership.query.filter_by(user_id=c[by], group_id=c['G']).one().role = 'admin'
            db.session.commit()
    r = client(c[by or who]).delete(f"/api/groups/{c['slug']}/members/{c[who]}")
    assert r.status_code == 200, r.json


@pytest.mark.parametrize('when', ['never', 'first', 'last', 'removed'])
def test_leaving_the_club_costs_what_never_playing_does(club, when):
    """E16: Cy answers one and goes. Whether Cy just never comes back (what always happened), leaves or is
    removed, everyone's kernels end up the same: only the wait for the deadline is gone."""
    import challenges
    import stakes
    from app import app, db, Challenge
    cid = make(club).json['id']
    for who in ('Bo', 'Cy'):
        act(club, who, cid, 'respond', accept=True)
    assert act(club, 'Di', cid, 'back', user_id=club['Cy'], amount=4).status_code == 200
    play(club, 'Cy', cid, [True])
    if when == 'first':
        leave(club, 'Cy')
        with app.app_context():
            assert stakes.on_the_line(club['Cy'], club['G']) == 3                       # still in the pot
            assert not challenges.betting_open(db.session.get(Challenge, cid)) or act(club, 'Gift', cid, 'back', user_id=club['Cy'], amount=1).status_code == 400
    play(club, 'Ana', cid, [True, True, False])
    play(club, 'Bo', cid, [True, False, False])
    if when in ('last', 'removed'):
        assert client(club['Ana']).get(f'/api/challenges/{cid}').json['status'] == 'open'
        leave(club, 'Cy', by='Ana' if when == 'removed' else None)
    if when == 'never':
        with app.app_context():
            challenges.settle_due(datetime.utcnow() + timedelta(days=4))
    with app.app_context():
        ch = db.session.get(Challenge, cid)
        assert ch.status == 'done'                                                      # and nobody had to wait
        assert {p.user.name: (p.status, p.net) for p in ch.players} == {'Ana': ('finished', 6), 'Bo': ('finished', -3), 'Cy': ('forfeit', -3)}
        assert [(b.user_id, b.net) for b in ch.bets] == [(club['Di'], 0)]


@pytest.mark.parametrize('cy', ['never plays', 'leaves', 'stops'])
def test_who_quits_a_gauntlet_wins_none_of_its_games(club, cy):
    """Cy scored the most in game one, then quit. The pot goes where it would have if Cy hadn't played a question:
    a game each, and Ana scored more."""
    import challenges
    from app import app, db, Challenge
    cid = make(club, rounds=[{'kind': 'who_said', 'questions': 3}, {'kind': 'who_said', 'questions': 1}]).json['id']
    for who in ('Bo', 'Cy'):
        act(club, who, cid, 'respond', accept=True)
    if cy != 'never plays':
        play(club, 'Cy', cid, [True, True, True])
    if cy == 'leaves':
        leave(club, 'Cy')
    play(club, 'Ana', cid, [True, True, False, False])
    play(club, 'Bo', cid, [False, False, False, True])
    with app.app_context():
        challenges.settle_due(datetime.utcnow() + timedelta(days=4))
        ch = db.session.get(Challenge, cid)
        assert {p.user.name: p.net for p in ch.players} == {'Ana': 6, 'Bo': -3, 'Cy': -3}
        assert json.loads(ch.state_json)['round_winners'] == [[club['Ana']], [club['Bo']]]


@pytest.mark.parametrize('first', ['finished', 'forfeit'])
def test_leaving_as_the_last_answer_lands_counts_once(club, first):
    """An admin's removal and Bo's last answer, both sure Bo is still playing: whichever is saved first stands."""
    import challenges
    from app import app, db, Challenge, ChallengePlayer, User
    cid = make(club, opponents=[club['Bo']]).json['id']
    act(club, 'Bo', cid, 'respond', accept=True)
    with app.app_context():
        ch, bo = db.session.get(Challenge, cid), db.session.get(User, club['Bo'])
        p = challenges.player(ch, club['Bo'])
        assert p.status == 'accepted'
        ChallengePlayer.query.filter_by(id=p.id).update({'status': first}, synchronize_session=False)      # the other request
        if first == 'finished':
            challenges.forfeit(ch, bo)
        else:
            challenges._finish(ch, p, datetime.utcnow())
        db.session.expire_all()
        assert (p.status, p.finished_at, ch.status) == (first, None, 'open')


def test_leaving_with_an_invite_or_everyone_gone(club):
    from app import app, db, Challenge
    invited = make(club, opponents=[club['Bo']]).json['id']                             # Bo never answered
    played = make(club, opponents=[club['Bo']], stake=2).json['id']
    act(club, 'Bo', played, 'respond', accept=True)
    play(club, 'Bo', played, [False] * 3)                                               # Bo finished: that one stands
    other = make(club, opponents=[club['Cy']]).json['id']
    leave(club, 'Bo')
    status = lambda cid: client(club['Ana']).get(f'/api/challenges/{cid}').json['status']
    assert (status(invited), status(played), status(other)) == ('cancelled', 'open', 'open')
    play(club, 'Ana', played, [True] * 3)
    with app.app_context():
        assert {p.user.name: p.net for p in db.session.get(Challenge, played).players} == {'Ana': 2, 'Bo': -2}
        assert {p.net for p in db.session.get(Challenge, invited).players} == {None}     # nothing changed hands


def test_declined_is_not_called_off(club):
    """Everybody who was asked said no. Called off is for one that was dropped, or that nobody played."""
    no = make(club, opponents=[club['Bo']], stake=0).json['id']
    act(club, 'Bo', no, 'respond', accept=False)
    one = lambda cid: client(club['Ana']).get(f"/api/challenges/{cid}").json
    assert (one(no)['status'], one(no)['declined']) == ('cancelled', True)
    dropped = make(club, opponents=[club['Bo']], stake=0).json['id']
    act(club, 'Ana', dropped, 'cancel')
    assert (one(dropped)['status'], one(dropped)['declined']) == ('cancelled', False)


def test_somebody_read_only_is_the_audience(club):
    """They can back a player and ask for a roast, and not play."""
    from app import app, db, GroupMembership
    with app.app_context():
        GroupMembership.query.filter_by(user_id=club['Di']).update({'role': 'viewer'})
        db.session.commit()
    cid = make(club, opponents=[club['Bo']], stake=0).json['id']
    act(club, 'Bo', cid, 'respond', accept=True)
    assert act(club, 'Di', cid, 'back', user_id=club['Bo'], amount=2).status_code == 200
    assert client(club['Di']).post(f"/api/challenges/scout/{club['Bo']}/roast", json={'group_id': club['G']}).status_code == 200
    assert make(club, who='Di', opponents=[club['Bo']]).status_code in (400, 403)


def test_switched_off_with_some_still_being_played(club):
    """Whoever's in one still has it on Play and in the list, to finish. No new ones, and nothing there once it's over."""
    from app import app, db, Group
    cid = make(club, opponents=[club['Bo']], stake=0).json['id']
    bo, play = client(club['Bo']), lambda: client(club['Bo']).get(f"/api/play?group_id={club['G']}").json['challenges']
    assert play()['on'] is True and [c['id'] for c in play()['invites']] == [cid]
    with app.app_context():
        db.session.get(Group, club['G']).challenges_enabled = False
        db.session.commit()
    assert play()['on'] is False and [c['id'] for c in play()['invites']] == [cid]
    listed = bo.get(f"/api/challenges?group_id={club['G']}").json
    assert listed['enabled'] is False and [c['id'] for c in listed['challenges'] if c['status'] == 'open'] == [cid]
    assert make(club, opponents=[club['Bo']], stake=0).status_code >= 400
    assert act(club, 'Bo', cid, 'respond', accept=True).status_code == 200 and [c['id'] for c in play()['your_turn']] == [cid]
    with app.app_context():
        from app import Challenge
        db.session.get(Challenge, cid).status = 'cancelled'
        db.session.commit()
    assert play() is None


# ─── Connect two films ────────────────────────────────────────────────────────

@pytest.fixture
def pairs(club):
    """The puzzles are on, and there are films to connect."""
    from app import app, db, Group
    a_ring_of_films()
    with app.app_context():
        db.session.get(Group, club['G']).puzzle_enabled = True
        db.session.commit()
    return club


def way(cid, i=0, r=0):
    from app import app, db, Challenge
    with app.app_context():
        return json.loads(db.session.get(Challenge, cid).state_json)['sets'][str(r)][i]['way']


def move(c, who, cid, choice, turn=None):
    turn = turn or client(c[who]).get(f'/api/challenges/{cid}/play').json['question']['turn']
    return client(c[who]).post(f'/api/challenges/{cid}/play', json={'choice': choice, 'turn': turn})


def connect(c, who, cid, i=0):
    """The shortest way there is, one move at a time. What the last one said."""
    client(c[who]).get(f'/api/challenges/{cid}/play')
    for x in way(cid, i)[1:-1]:
        r = move(c, who, cid, f"p{x['id']}")
        assert r.status_code == 200, r.json
    return r.json


def later(cid, uid, s):
    """As if they'd seen the pair `s` seconds ago."""
    from app import app, db, ChallengePlayer
    with app.app_context():
        p = ChallengePlayer.query.filter_by(challenge_id=cid, user_id=uid).one()
        prog = json.loads(p.progress_json)
        prog['shown_at'] = (datetime.fromisoformat(prog['shown_at']) - timedelta(seconds=s)).isoformat()
        p.progress_json = json.dumps(prog)
        db.session.commit()


def test_a_duel_on_two_films_goes_to_the_faster_of_two_who_did_as_well(pairs):
    c = pairs
    assert {'kind': 'connect', 'label': 'Connect two films'} in client(c['Ana']).get(f"/api/challenges?group_id={c['G']}").json['games']
    r = make(c, kind='connect', opponents=[c['Bo']], questions=1)
    assert r.status_code == 201 and r.json['questions'] == 1, r.json
    cid = r.json['id']
    act(c, 'Bo', cid, 'respond', accept=True)
    q = client(c['Ana']).get(f'/api/challenges/{cid}/play').json['question']
    assert q['seconds'] == 120 and q['play']['of'] == 'people' and 'way' not in q['play'] and 'par' not in q['play'] and 110000 < q['left_ms'] <= 120000
    got = connect(c, 'Ana', cid)
    assert got['question'] is None and got['answered']['play']['connected'] and got['answered']['last']['points'] == 5
    assert client(c['Bo']).get(f'/api/challenges/{cid}/play').json['question']['play']['to'] == q['play']['to']          # the same two
    later(cid, c['Bo'], 40)
    connect(c, 'Bo', cid)
    done = client(c['Di']).get(f'/api/challenges/{cid}').json
    by = {p['user']['name']: p for p in done['players']}
    assert done['status'] == 'done' and by['Ana']['score'] == by['Bo']['score'] == 5
    assert by['Ana']['winner'] and not by['Bo']['winner'] and by['Ana']['net'] == 3 and by['Bo']['net'] == -3
    asked = done['results'][0]['questions'][0]
    links = (len(way(cid)) - 1) // 2
    assert asked['prompt'] == f"From {q['play']['from']['title']} ({q['play']['from']['year']}) to {q['play']['to']['title']} ({q['play']['to']['year']})" and asked['answer'].count(' → ') == len(way(cid)) - 3
    assert asked['answers'][str(c['Bo'])] | {'ms': 0} == {'right': True, 'points': 5, 'ms': 0, 'timeout': False, 'said': None, 'how': f'through {links} people'}


def test_moves_in_a_duel(pairs):
    """Going back costs what was tried, a second press does nothing, giving up scores nothing, and three pairs are the most."""
    c = pairs
    r = make(c, kind='connect', opponents=[c['Bo']], questions=9)
    cid = r.json['id']
    assert r.json['questions'] == 3
    q = client(c['Ana']).get(f'/api/challenges/{cid}/play').json['question']
    assert q['of'] == 3 and move(c, 'Ana', cid, 'undo').json['error'] == 'You’re at the start.'
    for bad in ('p99999999', 'p', 7, None, {'pick': 1}, 'more', ['p1']):
        assert move(c, 'Ana', cid, bad).status_code == 400, bad
    first = f"p{q['play']['choices'][0]['id']}"
    now = move(c, 'Ana', cid, first, q['turn']).json['question']
    assert len(now['play']['chain']) == 1 and now['play']['of'] == 'films' and now['turn'] != q['turn']
    assert move(c, 'Ana', cid, first, q['turn']).status_code == 409                                                     # the same press again
    now = move(c, 'Ana', cid, 'undo').json['question']
    assert now['play']['chain'] == [] and now['play']['tried'] == 1
    assert connect(c, 'Ana', cid)['answered']['last']['points'] == 4
    end = move(c, 'Ana', cid, 'end').json
    assert end['answered']['last'] == {**end['answered']['last'], 'right': False, 'points': 0} and end['answered']['play']['way'] and end['question']['q'] == 2
    firsts = {tuple(x['id'] for x in way(cid, i)[::len(way(cid, i)) - 1]) for i in range(3)}
    assert len({i for two in firsts for i in two}) == 6                                                                 # never a film twice
    later(cid, c['Ana'], 200)
    assert client(c['Ana']).get(f'/api/challenges/{cid}/play').json['question'] is None                                 # two minutes are up: a miss, and the last pair
    assert client(c['Ana']).get(f'/api/challenges/{cid}').json['players'][0]['score'] == 4


def test_no_films_to_connect(club):
    """With the puzzles off it isn't offered; with nothing to make a pair from, it says so."""
    from app import app, db, Group, PoolFilm
    assert 'connect' not in [g['kind'] for g in client(club['Ana']).get(f"/api/challenges?group_id={club['G']}").json['games']]
    assert make(club, kind='connect').status_code == 400
    with app.app_context():
        db.session.get(Group, club['G']).puzzle_enabled = True
        PoolFilm.query.delete()
        db.session.commit()
    assert 'nothing to play' in make(club, kind='connect').json['error']


def test_the_picture_of_a_duel_in_discord(pairs, monkeypatch):
    import poll_sheets
    from app import app
    monkeypatch.setattr(poll_sheets, '_fetched', lambda urls: {})
    cid = make(pairs, kind='connect', opponents=[pairs['Bo']]).json['id']
    q = client(pairs['Ana']).get(f'/api/challenges/{cid}/play').json['question']
    q = move(pairs, 'Ana', cid, f"p{q['play']['choices'][0]['id']}").json['question']
    path = q['sheet'].split('/api/poll-sheets/')[1]
    assert path.startswith(f'u{cid}.0.0.c0.') and client().get(f'/api/poll-sheets/{path}').status_code == 200
    with app.app_context():
        assert poll_sheets.render('u999999.0.0.c0', '0' * 16, '0' * 20) is None


def test_two_films_nobody_connected_is_a_tie(pairs):
    """Giving up first isn't winning."""
    c = pairs
    cid = make(c, kind='connect', opponents=[c['Bo']], questions=1, stake=5).json['id']
    act(c, 'Bo', cid, 'respond', accept=True)
    for who, s in (('Ana', 90), ('Bo', 0)):
        client(c[who]).get(f'/api/challenges/{cid}/play')
        later(cid, c[who], s)
        move(c, who, cid, 'end')
    done = client(c['Di']).get(f'/api/challenges/{cid}').json
    assert done['status'] == 'done' and [(p['score'], p['net']) for p in done['players']] == [(0, 0), (0, 0)]


def test_a_random_game_isnt_one_with_nothing_to_play(club):
    """With no films to connect, a gauntlet is made of the others."""
    from app import app, db, Group, PoolFilm
    with app.app_context():
        db.session.get(Group, club['G']).puzzle_enabled = True
        PoolFilm.query.delete()
        db.session.commit()
    for _ in range(12):
        r = make(club, kind='gauntlet', games=3, stake=0)
        assert r.status_code == 201 and 'connect' not in [g['kind'] for g in r.json['rounds']], r.json
