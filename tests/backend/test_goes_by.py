"""What Higher or lower goes by besides the year (compare.py, quizzes.py): where each number's from, which are left out, that
a pair's fair, a bit of everything, one series, and what only a club sees. And where the numbers come from: TMDB's in one
refill (film_facts.py), OMDb's a few an hour (film_scores.py)."""
import json
from datetime import datetime, timedelta

import pytest

from helpers import client, setup_db

M = 1_000_000
# title, year, made, cost, audience, critics, Oscars, minutes, series
FILMS = [('Shark', 1975, 470 * M, 7 * M, 7.7, 97, 3, 124, 1), ('Shark Two', 1978, 208 * M, 20 * M, 5.9, 60, None, 116, 1), ('Shark Three', 1983, 88 * M, 18 * M, 4.4, 11, None, 99, 1),
         ('Shark Four', 1987, 52 * M, 23 * M, 3.5, 2, None, 89, 1), ('Boat', 1997, 2264 * M, 200 * M, 7.9, 88, 11, 194, None), ('Wet World', 1995, 264 * M, 175 * M, 6.3, 45, 0, 135, None),
         ('Drums', 2014, 50 * M, 3 * M + 300_000, 8.4, 94, 3, 107, None), ('Mob on a Stream', 2019, 968_853, 159 * M, 7.6, 95, 0, 209, None), ('Token Run', 2020, 5 * M, 160 * M, 6.0, 40, None, 118, None),
         ('Divorce at Home', 2019, 2_333_686, 18 * M, 7.7, 94, 1, 137, None), ('Real Flop', 1984, 5_500_000, 30 * M, 8.4, 87, None, 229, None), ('Tiny', 2003, 1_100_000, 9 * M + 900_000, 6.1, 50, None, 91, None),
         ('Slip', 2006, 3746, 4 * M, 6.2, None, None, 98, None), ('Quiet One', 1999, 14 * M, 9 * M, 7.0, 70, None, 101, None), ('Loud One', 2001, 700 * M, 90 * M, 7.2, 72, 1, 150, None)]


@pytest.fixture
def club(monkeypatch):
    import quizzes
    from app import app, db, FilmFacts, Group, GroupMembership, Movie, PoolFilm, User
    setup_db()
    monkeypatch.setattr(quizzes, 'MODE_FILMS', 4)
    with app.app_context():
        g = Group(name='Compare Club', slug='compare', is_public=False, trivia_source='tmdb', quizzes_json='{"higher_lower": true}')
        people = [User(name=n, email=f'{n}@c.test', is_active=True) for n in ('ana', 'bo', 'cy')]
        db.session.add_all([g, *people])
        db.session.flush()
        db.session.add_all(GroupMembership(user_id=u.id, group_id=g.id, status='active', role='member') for u in people)
        PoolFilm.query.delete()
        Movie.query.delete()
        for i, (title, year, made, cost, audience, critics, oscars, minutes, series) in enumerate(FILMS):
            db.session.add(PoolFilm(tmdb_id=870000 + i, title=title, year=year, vote_count=9000))
            db.session.add(FilmFacts(tmdb_id=870000 + i, cast_names='Someone', asked_at=datetime.utcnow(), revenue=made, budget=cost, audience=audience, critics=critics, oscars=oscars, runtime=minutes, series_id=series))
        db.session.commit()
        return {'G': g.id, 'ids': [u.id for u in people]}


def numbers(club, way):
    import compare
    import quizzes
    from app import app, db, Group
    with app.test_request_context():
        g = db.session.get(Group, club['G'])
        value = compare.WAYS[way].films(g)
        return {f.title: value(f) for f in quizzes.subjects(g) if value(f) is not None}


def ways(club):
    return [m['value'] for m in client(club['ids'][0]).get('/api/play/higher-lower', query_string={'group_id': club['G']}).json['modes']]


def play(club, mode, right=True):
    """A run to its end (or a miss): each round as it was shown."""
    c, seen = client(club['ids'][0]), []
    r = c.post('/api/quizzes/start', json={'group_id': club['G'], 'kind': 'higher_lower', 'mode': mode}).json
    while True:
        seen.append(r)
        if r['done']:
            return seen
        r = c.post('/api/quizzes/answer', json={'group_id': club['G'], 'round_id': r['id'], 'choice': call(r) if right else {'before': 'after', 'after': 'before'}[call(r)], 'turn': r['turn']}).json


def call(r):
    """The right answer."""
    from app import app, db, QuizRound
    import quizzes
    with app.app_context():
        chain = json.loads(db.session.get(QuizRound, r['id']).state_json)['chain']
    return 'before' if quizzes._hl_right(chain, 'before') else 'after'


def test_what_a_film_made_only_when_that_means_something(club):
    """Not a token run of a film made for streaming, and not a slip."""
    gross = numbers(club, 'gross')
    assert {'Shark', 'Boat', 'Quiet One', 'Real Flop'} <= set(gross) and not {'Mob on a Stream', 'Token Run', 'Divorce at Home', 'Slip'} & set(gross)
    back = numbers(club, 'back')
    assert back['Shark'] == 67.1 and back['Wet World'] == 1.5 and back['Real Flop'] == .2 and all(back.values()) and 'Token Run' not in back and 'Token Run' in numbers(club, 'budget')
    assert numbers(club, 'oscars') == {'Shark': 3, 'Boat': 11, 'Wet World': 0, 'Drums': 3, 'Mob on a Stream': 0, 'Loud One': 1, 'Divorce at Home': 1}


def test_in_words():
    import compare
    assert [compare.dollars(n) for n in (3_300_000, 7 * M, 14_600_000, 470_653_000, 999_700_000, 2_264_162_353)] == ['$3.3M', '$7M', '$15M', '$471M', '$1.00B', '$2.26B']
    assert [compare.says('back', n) for n in (1.5, 4.0, 67.1)] == ['1.5×', '4×', '67×'] and compare.says('oscars', 1) == '1 Oscar' and compare.says('gross', None) is None
    film = lambda t, v: {'title': t, 'year': 1975, 'value': v}
    said = compare.words('gross', film('Shark', 470 * M), film('Drums', None), False)
    assert (said['own'], said['ask'], said['less'], said['more']) == ('Shark (1975) made $470M worldwide', 'Did Drums (1975) make less or more than $470M?', 'Less than $470M', 'More than $470M')
    assert 'answer' not in said and compare.words('seen', film('Shark', 4), film('Drums', 2), True)['answer'] == '2 of you have seen Drums (1975)'


@pytest.mark.parametrize('awards, won', [('Won 11 Oscars. 126 wins & 83 nominations total', 11), ('Won 1 Oscar. 3 wins', 1), ('Nominated for 3 Oscars. 97 wins', 0), ('12 wins & 4 nominations', None), ('N/A', None), (None, None)])
def test_oscars_from_what_omdb_says(awards, won):
    import compare
    assert compare.oscars_in(awards) == won


@pytest.mark.parametrize('way', ['gross', 'budget', 'back', 'audience', 'critics', 'oscars', 'runtime'])
def test_every_pair_is_fair_and_the_next_ones_hidden(club, way):
    import compare
    own = numbers(club, way)
    assert way in ways(club)
    rounds = play(club, way)
    for r in rounds:
        cur, nxt = r['current'], r['next']
        assert r['by'] == way and cur['value'] == own[cur['title']] and cur['says'] == compare.says(way, cur['value'])
        assert compare.far(way, cur['value'], own[nxt['title']]) is not None                       # never too close to call
        if not r['done']:
            assert nxt['value'] is nxt['says'] is None and 'answer' not in r['words'] and 'size' not in cur
    assert 'ahead' not in json.dumps(rounds) and rounds[-1]['last']['right']                       # what's coming isn't sent, and a run can be finished
    miss = play(club, way, right=False)[-1]
    assert miss['score'] == 0 and miss['next']['says'] in miss['words']['answer'] and max(miss['current']['size'], miss['next']['size']) == 1


def test_a_bit_of_everything_asks_by_something_else_each_time(club):
    rounds = play(club, 'mixed')
    asked = [r['by'] for r in rounds]
    played = [r['by'] for r in rounds[:-1]]                                                      # (the last is the same question, over)
    assert len(played) > 3 and all(a != b for a, b in zip(played, played[1:])) and len(set(asked)) > 2
    for r in rounds:
        if r['by'] == 'year':
            assert 'words' not in r and (r['done'] or r['next']['year'] is None)
        else:
            assert r['current']['value'] == numbers(club, r['by'])[r['current']['title']] and r['next']['year']      # its own number, by this
    assert not {'by', 'than'} & {k for r in rounds for f in (r['current'], r['next'], *r['history']) for k in f}


def test_one_series(club):
    assert 'series' in ways(club)
    rounds = play(club, 'series')
    titles = {f['title'] for r in rounds for f in (r['current'], r['next'])}
    assert titles == {'Shark', 'Shark Two', 'Shark Three', 'Shark Four'} and rounds[-1]['mode_label'] == 'one series' and rounds[-1]['score'] == 3


def test_what_only_the_club_is_asked(club):
    """How many of them have seen a film, and their stars: counts, for members."""
    import visitors
    import quizzes
    import stubs
    from app import app, db, Stub, StubPost
    day = datetime.utcnow().date() - timedelta(days=30)
    with app.app_context():
        for i, (title, year, *_) in enumerate(FILMS[:8]):
            for uid in club['ids'][:1 + i % 3]:
                db.session.add(s := Stub(user_id=uid, title=title, title_key=stubs.title_key(title), year=year, tmdb_id=870000 + i, seen_on=day, logged_on=day, place='home', source='post', rating=3 + i % 3 / 2))
                db.session.flush()
                if i != 2:                                                                         # (one film.s are in their diaries: nobody else can see those)
                    db.session.add(StubPost(message_id=f'p{s.id}', group_id=club['G'], stub_id=s.id, username=f'u{uid}', read_json=json.dumps({'rating': s.rating})))
        db.session.commit()
    seen, rated = numbers(club, 'seen'), numbers(club, 'rated')
    assert set(seen.values()) == {2, 3} and set(rated) == {t for t, n in seen.items() if n == 3} - {FILMS[2][0]}
    with app.test_request_context():
        assert not {'seen', 'rated'} & {m['value'] for m in visitors.modes('higher_lower')}          # nobody without an account hears of them
        assert not {'seen', 'rated'} & set(quizzes._ways_for(visitors.Everyone))


def test_an_older_run_goes_on(club):
    """One that was open before runs were made ahead, by years or by running time."""
    from app import app, db, QuizRound
    c = client(club['ids'][0])
    for mode in ('', 'runtime'):
        r = c.post('/api/quizzes/start', json={'group_id': club['G'], 'kind': 'higher_lower', 'mode': mode}).json
        with app.app_context():
            row = db.session.get(QuizRound, r['id'])
            state = json.loads(row.state_json)
            state.pop('ahead')
            row.state_json = json.dumps(state)
            db.session.commit()
        r = c.post('/api/quizzes/answer', json={'group_id': club['G'], 'round_id': r['id'], 'choice': call(r), 'turn': r['turn']}).json
        assert r['last']['right'] and not r['done']
        while not r['done']:
            r = c.post('/api/quizzes/answer', json={'group_id': club['G'], 'round_id': r['id'], 'choice': {'before': 'after', 'after': 'before'}[call(r)], 'turn': r['turn']}).json


# ─── Where the numbers come from ──────────────────────────────────────────────

def test_one_refill_for_what_we_didnt_keep(club, monkeypatch):
    """Films looked up before there was more to keep are asked about again, once, after whatever's new."""
    import film_facts
    from app import app, db, FilmFacts
    with app.app_context():
        old = film_facts.due()
        assert {870000 + i for i in range(len(FILMS))} <= set(old)
        answer = {'title': 'Shark', 'release_date': '1975-06-20', 'revenue': 470653000, 'budget': 0, 'vote_average': 7.7, 'runtime': 124, 'vote_count': 9000,
                  'credits': {'cast': [{'id': 1, 'name': 'Roy', 'character': 'Brody'}], 'crew': []}, 'keywords': {'keywords': [{'id': 1, 'name': 'shark'}, {'id': 2, 'name': 'beach'}]},
                  'images': {'backdrops': [], 'posters': [{'file_path': '/b.jpg', 'vote_count': 1}, {'file_path': '/a.jpg', 'vote_count': 9}]}, 'genres': []}
        monkeypatch.setattr(film_facts, '_ask', lambda path, **k: answer if 'keywords' in k['append_to_response'] else None)
        film_facts._save(870000, film_facts._look_up(870000))
        db.session.commit()
        row = db.session.get(FilmFacts, 870000)
        assert (row.revenue, row.budget, row.audience, json.loads(row.keywords_json), json.loads(row.posters_json)) == (470653000, None, 7.7, ['shark', 'beach'], ['/a.jpg', '/b.jpg'])
        assert 870000 not in film_facts.due() and 870001 in film_facts.due()


def test_critics_and_oscars_a_few_at_a_time(club, monkeypatch):
    import enrich
    import film_scores
    from app import app, db, FilmFacts
    asked = []

    def omdb(title, year, imdb_id, **_):
        asked.append(imdb_id)
        return {'Ratings': [{'Source': 'Rotten Tomatoes', 'Value': '83%'}, {'Source': 'Metacritic', 'Value': '70/100'}], 'Awards': 'Won 2 Oscars. 9 wins total'} if len(asked) != 2 else None
    monkeypatch.setattr(enrich, '_omdb', omdb)
    monkeypatch.setattr(enrich, 'omdb_ready', lambda: True)
    monkeypatch.setattr(film_scores, 'A_TURN', 3)
    monkeypatch.setattr(film_scores, 'A_DAY', 5)
    with app.app_context():
        FilmFacts.query.update({'critics': None, 'oscars': None, 'imdb_id': FilmFacts.tmdb_id})
        db.session.commit()
        assert film_scores.stock() == 3 and film_scores.stock() == 2 and film_scores.stock() == 0      # so many a day, whoever asks
        assert len(set(asked)) == 5
        rows = FilmFacts.query.filter(FilmFacts.scores_at.isnot(None)).all()
        assert len(rows) == 5 and sorted((r.critics, r.oscars) for r in rows if r.critics) == [(83, 2)] * 4      # the one it hasn't got isn't asked about again
        monkeypatch.setattr(enrich, '_omdb', lambda *a, **k: enrich.OMDB_FAILED)
        monkeypatch.setattr(film_scores, 'A_DAY', 50)
        assert film_scores.stock() == 0 and FilmFacts.query.filter(FilmFacts.scores_at.isnot(None)).count() == 5
