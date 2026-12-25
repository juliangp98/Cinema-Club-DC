"""Name the film's other ways (quizzes.STILL_WAYS): its cast from fifth billed up, a blurred poster, and a corner of five
stills. The less you needed, the more it pays; what's still to come is never sent."""
import io
import json

import pytest

from helpers import client, setup_db

FACE = lambda n: f'Player {n}'


def poster(color=(200, 40, 40)):
    """A poster with a hard edge down the middle, so a blurred one can be told from it."""
    from PIL import Image
    img = Image.new('RGB', (300, 450), color)
    img.paste((0, 0, 255), (150, 0, 300, 450))
    out = io.BytesIO()
    img.save(out, 'PNG')
    return out.getvalue()


@pytest.fixture
def club(monkeypatch):
    """Eight films with everything there is to know about them: film n's cast is players n*5 to n*5+4, but the second film has
    the first one's star far down its list."""
    import stills
    from app import app, db, FilmFacts, Group, GroupMembership, Movie, User, _utcnow_naive
    setup_db()
    monkeypatch.setattr(stills, 'picture', lambda path: poster())
    with app.app_context():
        g = Group(name='Name Club', slug='name-club', is_public=False, trivia_source='local', quizzes_json=json.dumps({'still': True}))
        bo = User(name='Bo', email='bo@name.test', is_active=True)
        db.session.add_all([g, bo])
        db.session.flush()
        db.session.add(GroupMembership(user_id=bo.id, group_id=g.id, status='active', role='organizer'))
        Movie.query.update({'tmdb_id': None})
        for n in range(8):
            tid = 970000 + n
            db.session.add(Movie(title=f'Named {n}', release_year=str(1980 + n), tmdb_id=tid, genres='drama'))
            cast = [[n * 5 + k, FACE(n * 5 + k), f'/p{n * 5 + k}.jpg', 'Role'] for k in range(5)]
            names = [c[1] for c in cast] + ([FACE(0)] if n == 1 else [])
            db.session.merge(FilmFacts(tmdb_id=tid, cast_json=json.dumps(cast), cast_names='\n'.join(names), asked_at=_utcnow_naive(),
                                       stills_json=json.dumps([f'/{tid}-{k}.jpg' for k in range(5 if n else 4)]), posters_json=json.dumps([f'/{tid}-poster.jpg'] if n != 2 else [])))
        db.session.commit()
        return {'G': g.id, 'Bo': bo.id}


def start(c, mode):
    return client(c['Bo']).post('/api/quizzes/start', json={'group_id': c['G'], 'kind': 'still', 'mode': mode}).json


def answer(c, r, choice):
    return client(c['Bo']).post('/api/quizzes/answer', json={'group_id': c['G'], 'round_id': r['id'], 'choice': choice})


def state(r):
    from app import app, db, QuizRound
    with app.app_context():
        return json.loads(db.session.get(QuizRound, r['id']).state_json)


def test_four_ways_to_play(club):
    games = client(club['Bo']).get('/api/quizzes', query_string={'group_id': club['G']}).json['games']
    assert [(m['value'], m['label']) for m in games[0]['modes']] == [('', 'Close-up'), ('cast', 'The cast'), ('poster', 'Blurred poster'), ('stills', 'Five stills')]
    from app import app, db, FilmFacts
    with app.app_context():
        FilmFacts.query.update({'posters_json': '[]', 'stills_json': json.dumps(['/a.jpg'])})
        db.session.commit()
        import quizzes
        from app import Group
        assert [m['value'] for m in quizzes.modes(db.session.get(Group, club['G']), 'still')] == ['', 'cast']      # a way there's nothing for isn't one


def test_the_cast_from_fifth_billed_up(club):
    r = start(club, 'cast')
    s = state(r)
    n = s['tmdb_id'] - 970000
    assert r['ask'] == 'Which film are they all in?' and r['more'] == 'One higher up the bill' and r['steps'] == 5 and 'image' not in r
    assert r['faces'] == [{'name': FACE(n * 5 + 4), 'photo': f'https://image.tmdb.org/t/p/w185/p{n * 5 + 4}.jpg'}]
    assert FACE(n * 5) not in json.dumps(r)                                                         # the star's not sent till they're asked for
    worth = [(r['worth'], r['worth_next'])]
    for _ in range(4):
        r = answer(club, r, 'more').json
        worth.append((r['worth'], r['worth_next']))
    assert worth == [(3, 3), (3, 2), (2, 2), (2, 1), (1, None)] and [f['name'] for f in r['faces']] == [FACE(n * 5 + k) for k in (4, 3, 2, 1, 0)]
    assert answer(club, r, 'more').status_code == 400
    r = answer(club, r, s['answer']).json
    assert r['done'] and r['last'] == {'right': True, 'paid': 1} and r['film']['title'] == f'Named {n}' and r['not_this'] is None


def test_nobody_shown_is_in_a_wrong_answer(club):
    """However far down its cast they are; and a film whose cast isn't known isn't offered either."""
    import random
    import quizzes
    import stills
    from app import app, db, FilmFacts, Group
    with app.app_context():
        db.session.get(FilmFacts, 970007).cast_names = ''
        db.session.commit()
        fits = stills.without({FACE(0)})
        assert [fits(type('F', (), {'tmdb_id': 970000 + n})) for n in (0, 1, 2, 7)] == [False, False, True, False]
        assert stills.without({'Player'})(type('F', (), {'tmdb_id': 970002}))                       # part of a name isn't them
        g = db.session.get(Group, club['G'])
        asked = [quizzes._still_start(g, random.Random(seed), mode='cast') for seed in range(40)]
        about = [s for s in asked if s['tmdb_id'] == 970000]
        assert about and all('Named 1 (1981)' not in s['options'] and 'Named 7 (1987)' not in s['options'] for s in asked if s in about)


def test_a_poster_blurred_on_the_way_out(club):
    """What's sent has lost what it's hiding: the edge down the middle is nowhere sharp until the last step."""
    from PIL import Image
    r = start(club, 'poster')
    assert r['ask'] == 'Which film is this the poster of?' and r['steps'] == 3 and state(r)['tmdb_id'] != 970002

    def edge(address):
        img = Image.open(io.BytesIO(client().get(address).data)).convert('RGB')
        row = [img.getpixel((x, img.height // 2))[0] for x in range(img.width)]
        return max(abs(a - b) for a, b in zip(row, row[4:])), img.size
    (soft, size), first = edge(r['image']), r['image']
    assert client().get(first.replace('-1.jpg', '-3.jpg')).status_code == 404
    r = answer(club, r, 'more').json
    softer = edge(r['image'])[0]
    r = answer(club, r, 'more').json
    sharp = edge(r['image'])[0]
    assert soft < softer < sharp and soft < 30 and sharp > 100 and size == (500, 750)
    r = answer(club, r, state(r)['answer']).json
    assert r['last']['paid'] == 1 and r['not_this'] == {'out': False}                               # one with its title on it can be left out, too
    c = client(club['Bo'])
    assert c.post('/api/quizzes/not-this', json={'group_id': club['G'], 'round_id': r['id']}).json['not_this'] == {'out': True}
    import stills
    from app import app
    with app.app_context():
        assert state(r)['tmdb_id'] not in stills.films('poster') and state(r)['tmdb_id'] in stills.films()


def test_a_corner_of_five_stills(club, monkeypatch):
    import stills
    asked = []
    monkeypatch.setattr(stills, 'picture', lambda path: asked.append(path) or poster())
    r = start(club, 'stills')
    s = state(r)
    assert r['steps'] == 5 and s['tmdb_id'] != 970000 and len(set(s['stills'])) == 5 and '.jpg' not in json.dumps(s['stills'])      # (970000 has four)
    asked.clear()
    for n in range(1, 6):
        assert client().get(r['image']).status_code == 200
        if n < 5:
            r = answer(club, r, 'more').json
    assert len(set(asked)) == 5 and r['worth'] == 1
    assert client().get(r['image'].replace('-5.jpg', '-6.jpg')).status_code == 404


def test_visitors_play_them_too(club):
    """The same rounds for everybody, and pictures at a signed address."""
    import visitors
    from app import app
    visitors._modes.clear()
    c = client()
    assert [m['value'] for m in next(g for g in c.get('/api/open').json['games'] if g['kind'] == 'still')['modes']] == ['', 'cast', 'poster', 'stills']
    for mode, steps in (('cast', 5), ('poster', 3), ('stills', 5)):
        r = c.post('/api/open/start', json={'kind': 'still', 'mode': mode}).json
        assert (r['mode'], r['steps'], r['worth']) == (mode, steps, 3) and ('faces' in r) == (mode == 'cast')
        seen = [r.get('image')]
        for _ in range(steps - 1):
            r = c.post('/api/open/answer', json={'round_id': r['id'], 'choice': 'more', 'turn': r['turn']}).json
            seen.append(r.get('image'))
        assert r['worth'] == 1 and c.post('/api/open/answer', json={'round_id': r['id'], 'choice': 'more'}).status_code == 400
        if mode != 'cast':
            assert len(set(seen)) == steps and all(c.get(a).status_code == 200 for a in seen)
        with app.app_context():
            from app import db, VisitorRound
            right = json.loads(db.session.get(VisitorRound, r['id']).shared.state_json)['answer']
        r = c.post('/api/open/answer', json={'round_id': r['id'], 'choice': right, 'turn': r['turn']}).json
        assert r['done'] and r['score'] == 1
    visitors._modes.clear()


def test_the_casts_sheet_for_discord(club, monkeypatch):
    import poll_sheets
    monkeypatch.setattr(poll_sheets, '_fetched', lambda urls: {})
    r = answer(club, start(club, 'cast'), 'more').json
    assert f"/r{r['id']}.2-" in r['sheet'] and client().get(r['sheet']).status_code == 200
