"""Who can play what's posted: every kind of person, at every game, by the button in Discord (each as the very first thing they press),
by the link the bot gives them, and on the site. A new game goes in GAMES and a new kind of person in KINDS.

In the club's server is in the club, whichever way they come. Read-only looks on (and plays the puzzles). Out of it is out of it."""
import json
import re
import sqlite3

import pytest

import full_club
from all_buttons import dm, in_server, open_club, places
from full_club import CLUB_NAME, GUILD, PEOPLE, STRANGER
from helpers import H, browser, client

# {who: (are they let in, what makes them)}. Each is made fresh for each game, so every press is their first
KINDS = {'has no account': lambda new: None,
         'signed in on the site first': lambda new: new.account(),
         'has an email, and connected Discord': lambda new: new.account(email=True),
         'asked to join': lambda new: new.account('pending', email=True),
         'was invited by email': lambda new: new.account('invited', email=True),
         'was told no, and is in the server now': lambda new: new.account('refused'),
         'is a member who never pressed anything': lambda new: new.account('active', email=True)}


class New:
    def __init__(self, uid):
        self.uid = uid

    def account(self, status=None, email=False):
        from app import app, db, GroupMembership, User
        with app.app_context():
            u = User(name=f'Person {self.uid}', discord_user_id=str(self.uid), email=f'p{self.uid}@every.test' if email else None, is_active=True)
            db.session.add(u)
            db.session.flush()
            if status:
                db.session.add(GroupMembership(user_id=u.id, group_id=1, role='member', status=status))
            db.session.commit()
            return u.id


@pytest.fixture
def club(monkeypatch):
    i = open_club(monkeypatch)
    from app import app, db, TriviaQuestion
    import places as clocks
    with app.app_context():
        TriviaQuestion.query.filter_by(group_id=1, slot='daily').delete()
        q = TriviaQuestion(group_id=1, day=clocks.today_in('dc'), slot='daily', kind='year', prompt='When was it?', options_json=json.dumps(['1946', '1955', '1961', '1984']),
                           answer=0, movie_id=i.film, difficulty='easy')
        db.session.add(q)
        db.session.commit()
        i.today = q.id
    w = client(i.u['Wilhelmina'])
    start = lambda path, **k: w.post(path, json={'group_id': 1, 'visibility': 'club', 'rounds': [{'kind': 'higher_lower'}], 'deadline': 'tonight', **k}).json['id']
    i.seats = lambda: i.__dict__.update(free=start('/api/challenges', seats=3), staked=start('/api/challenges', seats=3, stake=2))
    i.seats()
    i.free_cup = start('/api/tournaments', format='double', seats=8)
    i.at = places(i)
    return i


# What's pressed for each, and the row it leaves: (ids, table, more to ask of it)
GAMES = {
    'a poll, from its post': (lambda i: [f'vote:b:open:{i.poll}:0:0:0', f"m:1:{i.at['vote']}"], 'poll_vote', ''),
    'a poll, straight from the list': (lambda i: [f"m:1:{i.at['vote']}"], 'poll_vote', ''),
    'the question of the day': (lambda i: [f'trivia:{i.today}:0'], 'trivia_answer', ''),
    'another question': (lambda i: ['trivia:more'], None, 'Trivia'),
    "today's puzzle": (lambda i: ['mo:1:pz', f"m:1:{i.at['pz-go']}"], 'puzzle_play', ''),
    'a quiz game': (lambda i: ['quiz:start:higher_lower'], 'quiz_round', ''),
    'Closest': (lambda i: [f"mo:1:{i.at['closest-say']}"], 'closest_guess', ''),
    'bingo': (lambda i: ['play:bingo'], None, 'of 8'),
    'a seat in a challenge': (lambda i: [f'chal:join:{i.free}'], 'challenge_player', "and status = 'accepted'"),
    'a seat that costs kernels': (lambda i: [f'chal:join:{i.staked}'], 'challenge_player', "and status = 'accepted'"),      # they've starter ones
    'a seat in a tournament': (lambda i: [f'tour:join:{i.free_cup}'], 'tournament_player', "and status = 'accepted'"),
}


def press(i, phone, game):
    for at in GAMES[game][0](i):
        phone.tap(at)
        if phone.form is not None and 'closest' in at:
            phone.fill(q='$90 million')
    return phone.shown[-1]


def left(game, uid):
    """How many rows that game has of theirs."""
    from app import app
    _, table, more = GAMES[game]
    with sqlite3.connect(app.config['SQLALCHEMY_DATABASE_URI'].removeprefix('sqlite:///')) as db:
        return db.execute(f'SELECT COUNT(*) FROM {table} WHERE user_id = (SELECT id FROM user WHERE discord_user_id = ?) {more}', (str(uid),)).fetchone()[0]


def standing(uid):
    from app import app, GroupMembership, User
    with app.app_context():
        u = User.query.filter_by(discord_user_id=str(uid)).one_or_none()
        m = u and GroupMembership.query.filter_by(user_id=u.id, group_id=1).one_or_none()
        return m and (m.status, m.role)


@pytest.mark.parametrize('game', GAMES)
def test_the_first_thing_they_press_counts(club, game):
    wrong = []
    for n, (kind, make) in enumerate(KINDS.items()):
        uid = 8300 + n
        make(New(uid))
        if n % 3 == 2 and 'challenge' in (GAMES[game][1] or ''):                            # (one has three seats)
            club.seats()
        said = press(club, in_server(uid), game)
        went = left(game, uid) == 1 if GAMES[game][1] else GAMES[game][2] in said
        if not went or standing(uid) != ('active', 'member'):
            wrong.append((kind, standing(uid), said[:300]))
    assert not wrong, '\n'.join(map(str, wrong))


@pytest.mark.parametrize('game', GAMES)
def test_who_isnt_let_in(club, game):
    """Read-only: the puzzles are for anybody, and the rest is to look at. Out of the club, or a stranger in a DM: nothing."""
    reads, table = PEOPLE['Ingrith'][0], GAMES[game][1]
    before = left(game, reads) if table else 0
    press(club, in_server(reads), game)
    if table:
        assert left(game, reads) - before == (1 if table == 'puzzle_play' else 0)
    for name in ('Remigius', 'Severin'):                                                    # taken out, and left
        assert "you're not in this club" in press(club, in_server(PEOPLE[name][0]), game) and standing(PEOPLE[name][0])[0] == 'removed'
    assert '/play' in press(club, dm(STRANGER), game) and standing(STRANGER) is None         # …and where anybody can play


def test_the_link_on_their_ballot(club):
    """No account → Vote on the post → On the site, on the ballot only they see → signed in there, in the club, with a ballot."""
    phone = in_server(8400)
    phone.tap(f'vote:b:open:{club.poll}:0:0:0')
    [link] = {u for u in re.findall(r'"url": "([^"]+)"', phone.shown[-1]) if '#' in u}
    b = browser()
    assert b.post('/api/auth/from-discord', json={'token': link.split('#')[1], 'go': True}).status_code == 200
    vote = {'votes': [{'category_id': club.category, 'option_id': club.option}]}
    assert b.post(f'/api/polls/{club.poll}/vote', json=vote).status_code == 200 and left('a poll, from its post', 8400) == 1
    assert b.post(f'/api/challenges/{club.staked}/join', json={}).status_code == 200 and b.post(f'/api/tournaments/{club.free_cup}/join', json={}).status_code == 200


def test_the_first_time_it_says_so_once(club):
    """Under what they asked for, never a message of its own: they're set up, with what they start with, and how to be one person."""
    first, later = in_server(8401), in_server(8401)
    first.tap(f'vote:b:open:{club.poll}:0:0:0')
    assert '10 🍿 to start' in first.shown[-1] and 'connect Discord' in first.shown[-1] and not first.also
    later.tap(f'vote:b:open:{club.poll}:0:0:0')
    assert 'First time here' not in later.shown[-1]
    phone = in_server(PEOPLE['Wilhelmina'][0])
    phone.tap(f'vote:b:open:{club.poll}:0:0:0')
    assert 'First time here' not in phone.shown[-1]
    New(8402).account(email=True)
    phone = in_server(8402)
    phone.tap(f'vote:b:open:{club.poll}:0:0:0')
    assert 'First time here' not in phone.shown[-1]                                          # (they'd an account)


def test_what_goes_up_links_to_a_way_in(club):
    """The poll's, the challenge's and the tournament's posts have the link anybody can take part by; what only one of them sees signs them in."""
    from app import app, db, Challenge, Poll, Tournament
    import embeds
    from features import challenges as chal, tournaments as cups
    from polls import poll_payload
    import challenges
    import links
    import tournaments
    with app.app_context():
        poll, ch, cup = db.session.get(Poll, club.poll), db.session.get(Challenge, club.free), db.session.get(Tournament, club.free_cup)
        said = {'poll': embeds.poll_post_embed(poll_payload(poll)).url, 'challenge': embeds.challenge_post_embed(challenges.post_payload(ch)).url,
                'tournament': embeds.tournament_post_embed(tournaments.post_payload(cup)).url}
        for x in (poll, ch, cup):
            assert said[links.kind_of(x)] == links.url(x)
            kind, ref, k = re.fullmatch(r'.*/(poll|challenge|tournament)s/(\d+)\?k=(\w+)', links.url(x)).groups()
            assert links.find(kind, int(ref), k).id == x.id
        assert chal.post_buttons(challenges.post_payload(ch))[-1].url == links.url(ch) and cups.post_buttons(tournaments.post_payload(cup))[-1].url == links.url(cup)
        private = db.session.get(Challenge, club.private)
        assert '?k=' not in links.path(private)
        from app import Group
        db.session.get(Group, 1).guest_links = False
        assert embeds.poll_post_embed(poll_payload(poll)).url == f'https://cinemaclubdc.com/polls/{poll.id}'


# ─── On the site ──────────────────────────────────────────────────────────────

def in_the_server(*uids, **k):
    from app import app
    r = app.test_client().post('/api/internal/discord/members', headers=H, json={'guild_id': str(GUILD), 'joined': [str(u) for u in uids], **k})
    assert r.status_code == 200


def tries(c, i):
    """What the site lets this browser do with what's posted: {what: status}."""
    vote = {'votes': [{'category_id': i.category, 'option_id': i.option}]}
    return {'see the poll': c.get(f'/api/polls/{i.poll}').status_code, 'vote': c.post(f'/api/polls/{i.poll}/vote', json=vote).status_code,
            'the question': c.get('/api/trivia/today?group_id=1').status_code, 'a seat': c.post(f'/api/challenges/{i.free}/join', json={}).status_code,
            'a staked seat': c.post(f'/api/challenges/{i.staked}/join', json={}).status_code, 'a cup': c.post(f'/api/tournaments/{i.free_cup}/join', json={}).status_code,
            'bingo': c.get('/api/bingo?group_id=1').status_code, 'puzzles': c.get('/api/puzzle').status_code, 'open games': c.get('/api/open').status_code}


OPEN = {'puzzles', 'open games'}


@pytest.mark.parametrize('kind', [k for k in KINDS if k != 'has no account'])
def test_in_the_server_is_in_the_club_on_the_site_too(club, kind):
    uid = 8500
    user_id = KINDS[kind](New(uid))
    c = client(user_id)
    if standing(uid) != ('active', 'member'):
        assert {k for k, v in tries(c, club).items() if v == 200} == OPEN                    # not in the server: the club's things aren't theirs
        assert c.get('/api/way-in').json['servers'] == [] and c.post('/api/me/come-in').json == {'clubs': []}
        in_the_server(uid)
        c = client(user_id)
        assert [s['name'] for s in c.get('/api/way-in').json['servers']] == [CLUB_NAME] and standing(uid) != ('active', 'member')    # looking doesn't
        assert [g['name'] for g in c.post('/api/me/come-in').json['clubs']] == [CLUB_NAME]
    assert standing(uid) == ('active', 'member') and set(tries(client(user_id), club).values()) == {200}
    assert [g['name'] for g in client(user_id).get('/api/groups').json] == [CLUB_NAME]


def test_somebody_out_of_it_stays_out(club):
    for name in ('Remigius', 'Severin'):
        in_the_server(PEOPLE[name][0])
        c = client(club.u[name])
        assert c.get('/api/way-in').json['servers'] == [] and c.post('/api/me/come-in').json == {'clubs': []}
        assert standing(PEOPLE[name][0])[0] == 'removed' and {k for k, v in tries(c, club).items() if v == 200} == OPEN


def test_somebody_taken_out_and_asked_back_is_in_with_a_press(club):
    """An admin invited them again: that's the yes, in Discord and on the site alike."""
    from app import app, db, GroupMembership
    for press_it in (True, False):
        with app.app_context():
            m = GroupMembership.query.filter_by(user_id=club.u['Remigius'], group_id=1).one()
            m.leave(taken_out=True)
            m.status = 'invited'
            db.session.commit()
        did = PEOPLE['Remigius'][0]
        in_the_server(did)
        if press_it:
            press(club, in_server(did), 'bingo')
        else:
            assert len(client(club.u['Remigius']).get('/api/way-in').json['servers']) == len(client(club.u['Remigius']).post('/api/me/come-in').json['clubs']) == 1
        assert standing(did) == ('active', 'member')


def test_another_account_isnt_a_way_back(club):
    """An admin took them out: their Discord on a new site account doesn't count either."""
    from app import app, db, GroupMembership, User
    did = PEOPLE['Remigius'][0]
    with app.app_context():
        was = db.session.get(User, club.u['Remigius'])
        GroupMembership.query.filter_by(user_id=was.id, group_id=1).one().removed_discord_id = str(did)
        was.discord_user_id = None
        db.session.commit()
    uid = New(did).account(email=True)
    in_the_server(did)
    assert client(uid).get('/api/way-in').json['servers'] == [] and client(uid).post('/api/me/come-in').json == {'clubs': []} and standing(did) is None


def test_the_servers_rules_come_first(club):
    """In the server, but hasn't said yes to its rules: not in the club yet. A press in it, which Discord let through, is."""
    uid = New(8600).account()
    in_the_server(8600, pending=['8600'])
    assert client(uid).post('/api/me/come-in').json == {'clubs': []}
    from app import app
    app.test_client().post('/api/internal/discord/members', headers=H, json={'guild_id': str(GUILD), 'accepted': ['8600']})
    assert len(client(uid).post('/api/me/come-in').json['clubs']) == 1


def test_a_server_thats_no_clubs_says_nothing(club):
    from app import app, db, DiscordServerMember
    uid = New(8601).account()
    with app.app_context():
        db.session.add(DiscordServerMember(guild_id='4040', discord_user_id='8601'))
        db.session.commit()
    assert client(uid).post('/api/me/come-in').json == {'clubs': []}
    assert client().post('/api/me/come-in').status_code == 401
