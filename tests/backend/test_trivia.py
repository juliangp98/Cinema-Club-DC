"""Daily trivia (R10d): off until a club admin turns it on (and the Discord
post is a second yes); one question a day per club, made from our films and
quotes, the same for everyone; the answer stays hidden until you've
answered; one try each; +2 kernels for a right one."""
import json
import random
from datetime import datetime, timedelta

import pytest

from helpers import H, client, setup_db

FILMS = [  # title, year, director, cast, tagline
    ('VERTIGO', 1958, 'Alfred Hitchcock', ['James Stewart', 'Kim Novak', 'Barbara Bel Geddes'], 'A double-edged thriller'),
    ('STALKER', 1979, 'Andrei Tarkovsky', ['Alisa Freyndlikh', 'Aleksandr Kaydanovskiy', 'Anatoliy Solonitsyn'], None),
    ('HEAT', 1995, 'Michael Mann', ['Al Pacino', 'Robert De Niro', 'Val Kilmer'], 'A Los Angeles crime saga'),
    ('CLUELESS', 1995, 'Amy Heckerling', ['Alicia Silverstone', 'Stacey Dash', 'Brittany Murphy'], 'Sex. Clothes. Popularity.'),
    ('PARASITE', 2019, 'Bong Joon Ho', ['Song Kang-ho', 'Lee Sun-kyun', 'Cho Yeo-jeong'], 'Act like you own the place.'),
    ('ALIEN', 1979, 'Ridley Scott', ['Sigourney Weaver', 'Tom Skerritt', 'John Hurt'], 'In space no one can hear you scream.'),
    ('TAMPOPO', 1985, 'Juzo Itami', ['Tsutomu Yamazaki', 'Nobuko Miyamoto', 'Koji Yakusho'], None),
    ('MOONLIGHT', 2016, 'Barry Jenkins', ['Mahershala Ali', 'Naomie Harris', 'Trevante Rhodes'], 'This is the story of a lifetime'),
]
QUOTES = [('Here’s looking at you, kid.', 'Casablanca'), ('I’ll be back.', 'The Terminator'),
          ('You talking to me?', 'Taxi Driver'), ('Fasten your seatbelts.', 'All About Eve'),
          ('I’m walking here!', 'Midnight Cowboy')]


@pytest.fixture
def club():
    """Trivia Club (AFI): Ana (admin), Bo (member), Vi (read-only), Out (not
    in it). HEAT is on the calendar."""
    from app import app, db, Group, GroupMembership, Movie, Quote, Showtime, Theatre, User
    setup_db()
    with app.app_context():
        g = Group(name='Trivia Club', slug='trivia-club', is_public=False, theatres='afi')
        us = {n: User(name=n, email=f'{n.lower()}@q.test', is_active=True) for n in ('Ana', 'Bo', 'Vi', 'Out')}
        db.session.add_all([g, *us.values()])
        db.session.flush()
        for n, role in (('Ana', 'admin'), ('Bo', 'member'), ('Vi', 'viewer')):
            db.session.add(GroupMembership(user_id=us[n].id, group_id=g.id, status='active', role=role))
        for i, (title, year, director, cast, tagline) in enumerate(FILMS):
            m = Movie(title=title, release_year=str(year), director=director, tagline=tagline, tmdb_id=900000 + i,
                      cast_json=json.dumps([{'name': c} for c in cast]))
            db.session.add(m)
            db.session.flush()
            if title == 'HEAT':
                db.session.add(Showtime(movie_id=m.id, theatre_id=Theatre.query.filter_by(slug='afi').first().id,
                                        start_time=datetime.now() + timedelta(days=3)))
        for text, movie in QUOTES:
            db.session.add(Quote(text=text, movie=movie))
        db.session.commit()
        return {**{n: u.id for n, u in us.items()}, 'G': g.id, 'slug': g.slug}


def turn_on(c, post='never'):
    r = client(c['Ana']).put(f"/api/groups/{c['slug']}", json={'trivia_enabled': True, 'trivia_post': post})
    assert r.status_code == 200
    return r.json


def today(c, who='Bo'):
    return client(c[who]).get('/api/trivia/today', query_string={'group_id': c['G']}).json


def answer(c, who, q, choice):
    return client(c[who]).post('/api/trivia/answer', json={'group_id': c['G'], 'question_id': q['id'], 'choice': choice})


# ── switching it on ──

def test_trivia_starts_off(club):
    assert today(club) == {'enabled': False}
    assert client(club['Bo']).get(f"/api/groups/{club['slug']}").json['trivia'] == {'enabled': False, 'anytime': False,
                                                                                   'post': 'never', 'source': 'both'}
    r = client(club['Bo']).post('/api/trivia/answer', json={'group_id': club['G'], 'question_id': 1, 'choice': 0})
    assert r.status_code == 400 and 'off' in r.json['error']


def test_only_club_admins_switch_it(club):
    assert client(club['Bo']).put(f"/api/groups/{club['slug']}", json={'trivia_enabled': True}).status_code == 403
    assert turn_on(club, post='ask')['trivia'] == {'enabled': True, 'anytime': False, 'post': 'ask', 'source': 'both'}
    bad = client(club['Ana']).put(f"/api/groups/{club['slug']}", json={'trivia_post': 'sometimes'}).json
    assert bad['trivia']['post'] == 'ask'                                         # only never / ask / always


# ── the question of the day ──

def test_one_question_a_day_the_same_for_everyone(club):
    turn_on(club)
    bo, ana = today(club, 'Bo'), today(club, 'Ana')
    q = bo['question']
    assert bo['enabled'] and q['id'] == ana['question']['id'] and 2 <= len(q['options']) == len(set(q['options'])) <= 4
    assert not {'answer', 'stats', 'movie', 'mine'} & set(q)                    # nothing given away before you answer
    assert q['difficulty'] in ('easy', 'medium', 'hard') and bo['yesterday'] is None
    import trivia
    assert q['kernels'] == trivia.worth('daily', q['difficulty'])              # 1 / 2 / 3 by how hard it is


def test_answering_once(club):
    import trivia
    from app import app, db, TriviaQuestion
    turn_on(club)
    q = today(club)['question']
    with app.app_context():
        right = db.session.get(TriviaQuestion, q['id']).answer
    r = answer(club, 'Bo', q, right)
    assert r.status_code == 200 and r.json['mine'] == {'choice': right, 'correct': True}
    assert r.json['answer'] == right and r.json['stats'] == {'answered': 1, 'correct': 1}
    assert 'already answered' in answer(club, 'Bo', q, right).json['error']
    wrong = (right + 1) % 4
    assert answer(club, 'Ana', q, wrong).json['mine'] == {'choice': wrong, 'correct': False}
    with app.app_context():
        import kernels
        assert kernels.breakdown(club['Bo'], club['G'])['trivia'] == trivia.worth('daily', q['difficulty'])
        assert kernels.breakdown(club['Ana'], club['G'])['trivia'] == 0
    assert today(club)['question']['stats'] == {'answered': 2, 'correct': 1}


def test_who_can_answer(club):
    turn_on(club)
    q = today(club)['question']
    assert 'read-only' in answer(club, 'Vi', q, 0).json['error']
    assert answer(club, 'Out', q, 0).status_code == 403
    assert answer(club, 'Bo', q, 99).status_code == 400                          # none of its answers


def test_yesterdays_question_is_revealed_and_closed(club):
    import trivia
    from app import app, db, Group, TriviaAnswer
    turn_on(club)
    with app.app_context():
        q = trivia.question_for(db.session.get(Group, club['G']), trivia.today() - timedelta(days=1))
        db.session.add(TriviaAnswer(question_id=q.id, user_id=club['Ana'], choice=q.answer, correct=True))
        db.session.commit()
        qid, right = q.id, q.answer
    y = today(club)['yesterday']
    assert y['id'] == qid and y['answer'] == right and y['stats'] == {'answered': 1, 'correct': 1}
    assert 'earlier day' in answer(club, 'Bo', {'id': qid}, right).json['error']
    assert today(club)['question']['id'] != qid


def test_every_kind_asks_something_true(club):
    import film_pool
    import questions
    from app import app, Movie, Quote
    with app.app_context():
        films = [film_pool.from_movie(m) for m in Movie.query.filter(Movie.tmdb_id >= 900000)]
        c = {'subjects': films, 'everyone': films, 'on_calendar': set(), 'recent': set(), 'source': 'local',
             'quotes': Quote.query.all()}
        directors = {f.title: f.director for f in films}
        years = {f.title: f.year for f in films}
        for kind in ('director', 'cast', 'first', 'tagline', 'quote'):          # the rest: test_question_checker.py
            for seed in range(25):
                q = questions.KINDS[kind].make(random.Random(seed), c)
                assert q and q['kind'] == kind, kind
                assert q['difficulty'] in ('easy', 'medium', 'hard')
                right = q['options'][q['answer']]
                assert len(set(q['options'])) == 4
                if q['kind'] == 'director':
                    title = q['prompt'].removeprefix('Who directed ').rsplit(' (', 1)[0]
                    assert right == directors[title]
                elif q['kind'] == 'first':
                    assert years[right] == min(years[o] for o in q['options'])
                elif q['kind'] == 'quote':
                    text = q['prompt'].split('“', 1)[1].rstrip('”')
                    assert dict(QUOTES)[text] == right
                elif q['kind'] == 'tagline':
                    assert all(w not in q['prompt'].lower() for w in right.lower().split() if len(w) > 3 and not w.startswith('('))


def test_no_film_or_quote_twice_in_a_while(club):
    import trivia
    from app import app, db, Group
    turn_on(club)
    with app.app_context():
        g = db.session.get(Group, club['G'])
        refs = [trivia.question_for(g, trivia.today() - timedelta(days=d)).ref for d in range(10, 0, -1)]
    assert len(refs) == len(set(refs))


# ── Discord ──

def test_answering_from_discord(club):
    from app import app, db, User
    with app.app_context():
        db.session.get(User, club['Bo']).discord_user_id = '9501'
        db.session.commit()
    ident = {'discord_user_id': '9501', 'group_id': club['G']}
    assert client().get('/api/internal/trivia/today', query_string=ident, headers=H).json == {'enabled': False}
    turn_on(club)
    q = client().get('/api/internal/trivia/today', query_string=ident, headers=H).json['question']
    r = client().post('/api/internal/trivia/answer', json={**ident, 'question_id': q['id'], 'choice': 0}, headers=H)
    assert r.status_code == 200 and 'mine' in r.json


def test_kernel_rules_mention_trivia_only_when_on(club):
    rules = lambda: client(club['Bo']).get('/api/kernels', query_string={'group_id': club['G']}).json['rules']
    assert rules()['trivia'] is None
    turn_on(club)
    assert rules()['trivia'] == {'easy': 1, 'medium': 2, 'hard': 3}


# ── anytime questions ──

def another(c, who):
    return client(c[who]).post('/api/trivia/another', json={'group_id': c['G']})


def right_answer(qid):
    from app import app, db, TriviaQuestion
    with app.app_context():
        return db.session.get(TriviaQuestion, qid).answer


def anytime_on(c, on=True):
    assert client(c['Ana']).put(f"/api/groups/{c['slug']}", json={'trivia_anytime': on}).json['trivia']['anytime'] is on


def test_anytime_is_its_own_switch(club):
    turn_on(club)
    assert 'off' in another(club, 'Bo').json['error']                           # the daily alone doesn't allow extras
    client(club['Ana']).put(f"/api/groups/{club['slug']}", json={'trivia_enabled': False})
    assert client(club['Bo']).put(f"/api/groups/{club['slug']}", json={'trivia_anytime': True}).status_code == 403
    anytime_on(club)
    t = today(club)
    assert t['enabled'] and t['anytime'] and not t['daily'] and t['question'] is None
    q = another(club, 'Bo').json
    import trivia
    assert q['anytime'] and q['kernels'] == trivia.worth('anytime', q['difficulty']) and q['kernels_left_today'] == 5
    assert 'answer' not in q


def test_anytime_questions_are_private_and_one_at_a_time(club):
    turn_on(club)
    anytime_on(club)
    daily = today(club)['question']
    q1 = another(club, 'Bo').json
    assert another(club, 'Bo').json['id'] == q1['id']                           # no skipping to an easier one
    assert today(club)['waiting']['id'] == q1['id']
    assert "isn't yours" in answer(club, 'Ana', q1, 0).json['error']
    r = answer(club, 'Bo', q1, right_answer(q1['id'])).json
    assert r['mine']['correct'] and r['earned'] == q1['kernels'] and r['anytime_on'] is True
    assert r['kernels_left_today'] == 5 - q1['kernels']
    q2 = another(club, 'Bo').json
    asks = lambda q: (q['prompt'], q['options'])                                 # ("Put these in order" is said of any four)
    assert q2['id'] not in (q1['id'], daily['id']) and asks(q2) not in (asks(q1), asks(daily))
    assert another(club, 'Vi').status_code == 400                               # read-only members don't play


def test_anytime_kernels_stop_at_five_a_day(club):
    import kernels
    from app import app
    turn_on(club)
    anytime_on(club)
    earned, expected, left = [], [], 5
    for _ in range(7):
        q = another(club, 'Bo').json
        earned.append(answer(club, 'Bo', q, right_answer(q['id'])).json['earned'])
        expected.append(min(q['kernels'], left))
        left -= expected[-1]
    assert earned == expected and sum(earned) == 5 and earned[-1] == 0          # then just for fun
    daily = today(club)['question']
    answer(club, 'Bo', daily, right_answer(daily['id']))
    with app.app_context():
        assert kernels.breakdown(club['Bo'], club['G'])['trivia'] == 5 + daily['kernels']


def test_trivia_tables_from_before_anytime_are_rebuilt():
    from app import app, db, migrate, TriviaQuestion
    setup_db()
    with app.app_context():
        db.session.execute(db.text("DROP TABLE trivia_question"))
        db.session.execute(db.text("""CREATE TABLE trivia_question (id INTEGER PRIMARY KEY, group_id INTEGER NOT NULL,
            day DATE NOT NULL, kind VARCHAR(20) NOT NULL, prompt TEXT NOT NULL, options_json TEXT NOT NULL,
            answer INTEGER NOT NULL, movie_id INTEGER, ref VARCHAR(200), discord_message_id VARCHAR(30),
            created_at DATETIME, UNIQUE (group_id, day))"""))
        db.session.execute(db.text("""INSERT INTO trivia_question (id, group_id, day, kind, prompt, options_json, answer)
            VALUES (7, 1, '2026-10-12', 'quote', 'Q?', '["a","b","c","d"]', 2)"""))
        db.session.commit()
        migrate()
        old = db.session.get(TriviaQuestion, 7)
        assert old.slot == 'daily' and old.answer == 2 and old.asked_by is None
        db.session.add(TriviaQuestion(group_id=1, day=old.day, slot='5:1', asked_by=5, kind='quote', prompt='Q2?',
                                      options_json='["a","b","c","d"]', answer=0))
        db.session.commit()                                                      # a second question the same day fits now


# ── the trivia page (Phase 3, game_pages.py) ──

def page(c, who='Bo', game='trivia', period='month'):
    return client(c[who]).get(f'/api/play/{game}', query_string={'group_id': c['G'], 'period': period})


def test_the_trivia_page(club):
    """Your numbers (a streak of right daily answers, by difficulty), your latest answers with the
    right one, and the club's board; for club members only."""
    turn_on(club)
    anytime_on(club)
    daily = today(club)['question']
    answer(club, 'Bo', daily, right_answer(daily['id']))
    extra = another(club, 'Bo').json
    answer(club, 'Bo', extra, (right_answer(extra['id']) + 1) % 4)
    p = page(club).json
    you = p['you']
    assert (you['answered'], you['correct'], you['streak'], you['best_streak']) == (2, 1, 1, 1)
    assert sum(lv['answered'] for lv in you['levels'].values()) == 2 and you['kernels'] == daily['kernels']
    assert [h['id'] for h in p['history']] == [extra['id'], daily['id']]
    assert not p['history'][0]['correct'] and p['history'][1]['yours'] == p['history'][1]['answer'] and p['history'][1]['daily']
    assert [r['user']['name'] for r in p['board']] == ['Bo'] and 'email' not in p['board'][0]['user']
    assert page(club, 'Out').status_code == 403 and page(club, game='nope').status_code == 404


# ── kinds take turns (Dec 2026) ──

def kinds_of(monkeypatch, n=0, pictured=0, **levels):
    """The kinds there are: `n` in words and `pictured` with pictures, then any in `levels` ({kind: the levels it makes, in turn})."""
    import itertools
    import question_kinds
    import questions

    def kind(name, pictures, order=('medium',)):
        made = itertools.count()

        def make(rng, c):
            i = next(made)
            return question_kinds._question(rng, name, f'{name} {i}', 'a', ['b', 'c', 'd'], ref=f'{name}:{i}',
                                       difficulty=order[min(i, len(order) - 1)], beside=['film:1'] * 4 if pictures else None)
        return question_kinds.Kind(name, make, pictures=pictures)
    monkeypatch.setattr(questions, 'KINDS', {**{f'w{i}': kind(f'w{i}', False) for i in range(n)}, **{f'p{i}': kind(f'p{i}', True) for i in range(pictured)},
                                             **{k: kind(k, False, order) for k, order in levels.items()}})


def daily_run(c, days):
    import trivia
    from app import app, db, Group
    with app.app_context():
        g = db.session.get(Group, c['G'])
        return [trivia.question_for(g, trivia.today() - timedelta(days=d)).kind for d in range(days, 0, -1)]


def test_no_kind_comes_back_until_six_others_have_been_asked(club, monkeypatch):
    turn_on(club)
    kinds_of(monkeypatch, n=7, pictured=3)
    run = daily_run(club, 60)
    assert len(set(run)) == 10
    for i in range(6, 60):
        assert len(set(run[i - 6:i + 1])) == 7, run[i - 6:i + 1]
        assert sum(k.startswith('p') for k in run[i - 6:i + 1]) >= 2, run[i - 6:i + 1]      # two of any seven have pictures


def test_a_club_whose_films_do_for_few_kinds_gets_them_in_turn(club, monkeypatch):
    turn_on(club)
    kinds_of(monkeypatch, n=3)
    run = daily_run(club, 12)
    assert all(len(set(run[i:i + 3])) == 3 for i in range(10))                      # the one asked longest ago, each time


def test_a_members_own_run_has_its_own_turns(club, monkeypatch):
    turn_on(club)
    anytime_on(club)
    kinds_of(monkeypatch, n=8)

    def run(who):
        out = []
        for _ in range(16):
            q = another(club, who).json
            out.append(q['kind'])
            answer(club, who, q, 0)
        return out
    for who in ('Bo', 'Ana'):
        kinds = run(who)
        assert all(len(set(kinds[i:i + 7])) == 7 for i in range(10)), kinds


def test_trying_another_brings_another_kind(club, monkeypatch):
    import trivia
    from app import app, db, Group
    turn_on(club)
    kinds_of(monkeypatch, n=2)
    with app.app_context():
        q = trivia.question_for(db.session.get(Group, club['G']))
        was = q.kind
        for _ in range(6):
            assert trivia.swap(q) is None and q.kind != was
            was = q.kind


def test_an_anytime_question_at_a_difficulty(club, monkeypatch):
    """Ask for easy, medium or hard: the first kind in turn with one at that level, or the nearest found."""
    import trivia
    turn_on(club)
    anytime_on(club)
    ask = lambda level: client(club['Bo']).post('/api/trivia/another', json={'group_id': club['G'], 'difficulty': level}).json
    kinds_of(monkeypatch, one=('easy', 'medium', 'hard'), two=('easy',))
    q = ask('hard')
    assert q['difficulty'] == 'hard' and q['kernels'] == trivia.worth('anytime', 'hard') and q['kind'] == 'one'
    answer(club, 'Bo', q, right_answer(q['id']))
    kinds_of(monkeypatch, three=('easy', 'medium', 'easy'), four=('easy',))
    assert ask('hard')['difficulty'] == 'medium'                                    # none found: the nearest


def test_a_level_doesnt_decide_the_kind(club):
    """Easy used to mean a quote most of the time: quotes were the only easy ones among films few people know."""
    import trivia
    from app import app, db, Group, Movie, PoolFilm
    with app.app_context():
        for i, m in enumerate(Movie.query.filter(Movie.tmdb_id >= 900000)):
            db.session.add(PoolFilm(tmdb_id=m.tmdb_id, title=m.title.title(), year=int(m.release_year), vote_count=20000 if i % 2 else 100))
        db.session.commit()
        g = db.session.get(Group, club['G'])
        g.trivia_source = 'local'
        made = [trivia.make_question(g, trivia.today(), rng=random.Random(n), recent=set(), level='easy', where='anytime') for n in range(60)]
    assert all(q['difficulty'] == 'easy' for q in made)
    assert max(sum(q['kind'] == k for q in made) for k in {q['kind'] for q in made}) <= 25 and len({q['kind'] for q in made}) >= 4


def test_a_new_anytime_question_instead(club):
    """The one they had is over with, unanswered, and doesn't come back."""
    turn_on(club)
    anytime_on(club)
    new = lambda: client(club['Bo']).post('/api/trivia/another', json={'group_id': club['G'], 'new': True}).json
    first = another(club, 'Bo').json
    second = new()
    assert second['id'] != first['id'] and another(club, 'Bo').json['id'] == second['id'] == today(club)['waiting']['id']
    r = answer(club, 'Bo', first, 0)
    assert r.status_code == 400 and 'another instead' in r.json['error']
    answer(club, 'Bo', second, right_answer(second['id']))
    assert today(club)['waiting'] is None                                       # the skipped one isn't what's waiting now
    assert new()['id'] not in (first['id'], second['id'])
    assert client(club['Bo']).post('/api/trivia/answer', json={'group_id': club['G'], 'question_id': today(club)['question']['id'], 'choice': 0}).status_code == 200      # the day's is still the day's


def test_something_to_send_once_youve_answered(club):
    turn_on(club)
    q = today(club)['question']
    assert 'send' not in q
    said = answer(club, 'Bo', q, 0).json
    assert said['send']['marks'] == ('🎟️' if said['mine']['correct'] else '🍅') and said['send']['title'].startswith('Question of the day, ')
    assert q['prompt'] not in str(said['send']) and 'send' not in (today(club, 'Ana')['question'] or {})
