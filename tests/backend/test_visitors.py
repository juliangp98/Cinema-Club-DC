"""The film games for anybody (visitors.py): nobody has to sign in, everyone gets the same rounds, answers stay on the server
until a round's over, nothing of a club's is in them, and none of it is kept for long."""
import json
from datetime import timedelta

import pytest

from helpers import client, keep_stills, setup_db

FILMS = [('ALPHA', 1950), ('BRAVO', 1962), ('CHARLIE', 1971), ('DELTA', 1984), ('ECHO', 1990), ('FOXTROT', 1999),
         ('GOLF', 2004), ('HOTEL', 2011), ('INDIA', 2018), ('JULIET', 1977), ('KILO', 1955), ('LIMA', 1968)]


@pytest.fixture
def site(monkeypatch):
    """Twelve films, one with characters and a line of Rick's; Zed's in the home club (admin), Nia's in none."""
    import visitors
    from app import app, db, Group, GroupMembership, Movie, Quote, User
    setup_db()
    visitors._tidied['day'] = None
    with app.app_context():
        g = db.session.get(Group, 1)
        zed, nia, mo = (User(name=n, email=f'{n}@v.test'.lower(), is_active=True) for n in ('Zed', 'Nia', 'Mo'))
        db.session.add_all([zed, nia, mo])
        db.session.flush()
        db.session.add_all([GroupMembership(user_id=zed.id, group_id=g.id, status='active', role='admin'),
                            GroupMembership(user_id=mo.id, group_id=g.id, status='active', role='member')])
        for i, (t, y) in enumerate(FILMS):
            db.session.add(Movie(title=t, release_year=str(y), tmdb_id=960000 + i, genres='drama', director=f'Dir {i}', runtime_minutes=80 + 9 * i))
        cast = [{'name': n, 'character': c} for n, c in (('Humphrey Bogart', 'Rick Blaine'), ('Ingrid Bergman', 'Ilsa Lund'), ('Paul Henreid', 'Victor Laszlo'),
                                                        ('Claude Rains', 'Captain Renault'), ('Conrad Veidt', 'Major Strasser'))]
        db.session.add(Movie(title='Casablanca', release_year='1942', tmdb_id=969999, genres='drama', cast_json=json.dumps(cast)))
        Quote.query.delete()
        db.session.add(Quote(text='Here’s looking at you, kid.', movie='Casablanca', character='Rick'))
        db.session.add(Quote(text='Ours alone, this one is.', movie='Casablanca', character='Ilsa', group_id=g.id))
        db.session.commit()
        return {'zed': zed.id, 'nia': nia.id, 'mo': mo.id, 'g': g.id}


def start(c, kind, **how):
    return c.post('/api/open/start', json={'kind': kind, **how})


def answer(c, r, choice):
    return c.post('/api/open/answer', json={'round_id': r['id'], 'choice': choice, 'turn': r['turn']})


def shared(round_id):
    from app import app, db, VisitorRound
    with app.app_context():
        return json.loads(db.session.get(VisitorRound, round_id).shared.state_json)


def call(r):
    """The right call for a run as it stands."""
    chain = shared(r['id'])['chain']
    i = next(i for i, f in enumerate(chain) if f['key'] == r['next']['key'])
    return 'before' if chain[i]['year'] < chain[i - 1]['year'] else 'after'


def test_nobody_has_to_sign_in(site):
    c = client()
    assert [g['kind'] for g in c.get('/api/open').json['games']] == ['higher_lower', 'who_said', 'still', 'trivia']
    r = start(c, 'higher_lower').json
    assert r['visitor'] and not r['done'] and r['next']['year'] is None and r['earned'] == 0
    r = answer(c, r, call(r)).json
    assert r['last'] == {'right': True, 'paid': 0} and r['score'] == 1 and not r['done']
    assert c.get('/api/open').json['games'][0]['round']['id'] == r['id']                    # still there after a reload
    wrong = {'before': 'after', 'after': 'before'}[call(r)]
    r = answer(c, r, wrong).json
    assert r['done'] and r['score'] == 1 and r['next']['year']
    assert c.get('/api/open').json['games'][0]['round'] is None


def test_everyone_gets_the_same_rounds(site):
    one, two = client(), client()
    for kind in ('higher_lower', 'who_said', 'trivia'):
        a, b = start(one, kind).json, start(two, kind).json
        assert a['id'] != b['id'] and {k: v for k, v in a.items() if k != 'id'} == {k: v for k, v in b.items() if k != 'id'}
    r = start(one, 'higher_lower').json
    assert answer(two, r, call(r)).status_code == 400                                        # and nobody plays another's
    done = answer(one, r, {'before': 'after', 'after': 'before'}[call(r)]).json
    second = start(one, 'higher_lower').json
    assert done['done'] and second['id'] != r['id'] and second['current']['key'] != r['current']['key']


def test_a_run_can_be_finished(site):
    c = client()
    r = start(c, 'higher_lower').json
    n = 0
    while not r['done']:
        r = answer(c, r, call(r)).json
        n += 1
    assert r['last']['right'] and r['score'] == n == len(shared(r['id'])['chain']) - 1


def test_the_answer_isnt_said_before_its_over(site):
    c = client()
    for kind, secret in (('who_said', 'answer'), ('trivia', 'answer')):
        r = start(c, kind).json
        assert secret not in r and 'made' not in r and r['picked'] is None
        assert 'answer' in answer(c, r, 0 if r.get('shape') != 'order' else [0, 1, 2, 3]).json
    r = start(c, 'higher_lower').json
    assert json.dumps(r).count('"year": null') == 1 and 'chain' not in r


def test_a_still_opens_step_by_step(site, monkeypatch):
    import quizzes
    keep_stills(monkeypatch)
    monkeypatch.setattr(quizzes, 'crop_still', lambda state, step: f'step {step}'.encode())
    c = client()
    r = start(c, 'still').json
    assert r['worth'] == 3 and r['image'].startswith('/api/open/still/') and 'film' not in r
    got = client().get(r['image'])                                                            # one picture for everybody
    assert got.data == b'step 1' and 'public' in got.headers['Cache-Control']
    assert client().get(r['image'].replace('-1-', '-3-')).status_code == 404                  # no looking ahead
    r = c.post('/api/open/answer', json={'round_id': r['id'], 'choice': 'more', 'turn': r['turn']}).json
    assert r['worth'] == 2 and client().get(r['image']).data == b'step 2'
    r = answer(c, r, shared(r['id'])['answer']).json
    assert r['done'] and r['score'] == 2 and r['film']['title']


def test_nothing_of_a_clubs_is_in_them(site):
    from app import app
    import quizzes
    import visitors
    with app.app_context():
        assert [q.text for q in quizzes._quotes(visitors.Everyone)] == ['Here’s looking at you, kid.']
    assert 'reviews' not in visitors.GAMES and 'emoji' not in visitors.GAMES                    # (made of what members wrote)


def test_somebody_with_no_club_plays_too_and_a_member_is_no_visitor(site):
    nia = client(site['nia'])
    r = start(nia, 'higher_lower').json
    assert client(site['nia']).get('/api/open').json['games'][0]['round']['id'] == r['id']      # their account's, on any device
    from app import app, QuizRound
    with app.app_context():
        assert QuizRound.query.count() == 0


def test_bad_answers_cost_nothing(site):
    c = client()
    r = start(c, 'higher_lower').json
    for bad in (None, 'banana', 99, True, ['before']):
        assert answer(c, r, bad).status_code == 400
    assert c.post('/api/open/answer', json={'round_id': r['id'], 'choice': call(r), 'turn': 'old'}).status_code == 409
    assert c.post('/api/open/answer', json={}).status_code == 400 and start(c, 'poker').status_code == 400
    q = start(c, 'trivia', mode='hard').json
    assert answer(c, q, 99).status_code == 400 and start(c, 'trivia').json['id'] == q['id']     # no skipping to an easier one


def test_so_many_a_day_and_so_many_from_one_place(site, monkeypatch):
    import visitors
    monkeypatch.setattr(visitors, 'MOST', 2)
    c = client()
    for _ in range(2):
        r = start(c, 'who_said').json
        answer(c, r, 0)
    assert start(c, 'who_said').json['error'] == "That's all of today's. There are new ones tomorrow."
    monkeypatch.setattr(visitors, 'LIMIT', 1)
    from helpers import forget_answers
    forget_answers()
    assert start(client(), 'trivia').status_code == 200 and start(client(), 'trivia').status_code == 429


def test_so_many_a_day_from_everybody(site, monkeypatch):
    import visitors
    monkeypatch.setattr(visitors, 'A_DAY', 2)
    assert start(client(), 'trivia').status_code == start(client(), 'who_said').status_code == 200
    assert "all the rounds this site can take" in start(client(), 'trivia').json['error']


def test_one_line_is_one_place_however_many_addresses_it_has(site, monkeypatch):
    import visitors
    monkeypatch.setattr(visitors, 'LIMIT', 2)
    ask = lambda ip: client().post('/api/open/start', json={'kind': 'trivia'}, headers={'CF-Connecting-IP': ip}).status_code
    assert [ask(f'2001:db8:1:2::{n}') for n in range(1, 4)] == [200, 200, 429]
    assert ask('2001:db8:1:3::1') == ask('203.0.113.7') == ask('not an address') == 200


def test_nonsense_is_only_refused(site):
    c = client()
    for body in ('[]', '"x"', '{', 'null'):
        assert {c.post(f'/api/open/{x}', data=body, content_type='application/json').status_code for x in ('start', 'answer')} == {400}
    assert start(c, 'trivia', mode='x' * 100_000).json['mode'] == ''


def test_a_still_is_cut_once_for_everybody(site, monkeypatch):
    import quizzes
    keep_stills(monkeypatch)
    cut = []
    monkeypatch.setattr(quizzes, 'crop_still', lambda state, step: cut.append(step) or b'jpeg')
    r = start(client(), 'still').json
    assert all(client().get(r['image'] + f'?x={n}').data == b'jpeg' for n in range(3)) and cut == [1]


def test_they_can_be_closed(site, monkeypatch):
    monkeypatch.setenv('OPEN_GAMES', 'off')
    c = client()
    assert c.get('/api/open').json == {'games': []} and 'only open to club members' in start(c, 'trivia').json['error']


def test_what_is_kept(site):
    """The rounds go after a few days. How many there were stays, for the home club's admins; never who."""
    import visitors
    from app import app, db, SharedRound, VisitorRound
    c = client()
    r = start(c, 'who_said').json
    answer(c, r, 0)
    start(c, 'trivia')
    played = lambda uid: client(uid).get('/api/open/played', query_string={'group_id': site['g']}).json['played']
    assert played(site['zed']) == {'started': 2, 'finished': 1, 'days': 7} and played(site['mo']) is None and played(site['nia']) is None
    assert client().get('/api/open/played').status_code == 401
    with app.app_context():
        assert '127.0.0.1' not in json.dumps([[str(v) for v in vars(x).values()] for x in VisitorRound.query.all()])
        VisitorRound.query.update({'day': visitors.today() - timedelta(days=4)})
        SharedRound.query.update({'day': visitors.today() - timedelta(days=4)})
        db.session.commit()
        visitors._tidied['day'] = None
        visitors.tidy()
        assert VisitorRound.query.count() == SharedRound.query.count() == 0
    assert played(site['zed'])['started'] == 2


def test_a_new_round_instead(site):
    """The next of the day's, and the one they had is over."""
    from app import app, VisitorRound
    c = client()
    start = lambda **k: c.post('/api/open/start', json={'kind': 'trivia', **k}).json
    first = start()
    assert start()['id'] == first['id']
    new = start(new=True)
    assert new['id'] != first['id'] and start()['id'] == new['id']
    assert c.post('/api/open/answer', json={'round_id': first['id'], 'choice': 0}).status_code == 400
    with app.app_context():
        assert sorted((r.n, r.status) for r in VisitorRound.query.all()) == [(1, 'left'), (2, 'open')]


def test_something_to_send_from_every_game(site):
    """With no account too, and never the answer."""
    c = client()
    for kind in ('who_said', 'trivia', 'higher_lower'):
        r = start(c, kind).json
        assert 'send' not in r
        while not r['done']:
            r = answer(c, r, 'before' if kind == 'higher_lower' else 0 if r.get('shape') != 'order' else [0, 1, 2, 3]).json
        right = r['last']['right']
        assert r['send']['marks'].endswith('🎟️' if right else '🍅') and r['send']['title'] and r['send']['path'].startswith('/play/')
        assert kind == 'higher_lower' or not any(str(o) in json.dumps(r['send'], ensure_ascii=False) for o in r.get('options') or [] if len(str(o)) > 3)
