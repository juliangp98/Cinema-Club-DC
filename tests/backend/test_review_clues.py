"""Guess from the reviews' clues (review_clues.py): TMDB's reviews read ahead, their best lines kept for six months at the
most, the club's own from the diaries of members who allow it, and nothing asked of anyone while somebody plays."""
import json
import random
from datetime import timedelta

import pytest

from helpers import client, setup_db

SAID = ['A slow burn that rewards patience every single minute of the way. The ending lands like a punch to the chest.',
        'Gorgeous photography from start to finish, honestly a feast. I could not look away for a second of it.']


@pytest.fixture
def game(monkeypatch):
    """A club that plays it (Bo, and Cy and Di with diaries), ten films of the pool's TMDB has told us about, and a TMDB
    whose reviews are game.says (a function of the film's id, or an exception). game.asked: what it was asked."""
    import enrich
    import film_facts
    import review_clues
    import tmdb_terms
    from app import _utcnow_naive, app, db, FilmFacts, Group, GroupMembership, Movie, PoolFilm, User
    setup_db()
    with app.app_context():
        Movie.query.update({'tmdb_id': None})
        g = Group(name='Clue Club', slug='clue-club', trivia_source='tmdb', quizzes_json=json.dumps({'reviews': True}))
        us = {n: User(name=n, email=f'{n.lower()}@clue.test', is_active=True) for n in ('Bo', 'Cy', 'Di')}
        db.session.add_all([g, *us.values()])
        db.session.flush()
        db.session.add_all([GroupMembership(user_id=u.id, group_id=g.id, status='active', role='member') for u in us.values()])
        for i in range(100, 110):
            db.session.add(PoolFilm(tmdb_id=i, title=f'Quiet Harbor {i}', year=1990, genres='drama', vote_count=9000, director='Ada Quill',
                                    details_at=_utcnow_naive(), refreshed_at=_utcnow_naive()))
            db.session.add(FilmFacts(tmdb_id=i, asked_at=_utcnow_naive(), tries=1, cast_names='x'))
        db.session.commit()
        ids = {'G': g.id, **{n: u.id for n, u in us.items()}}

    class Game:
        def __init__(self):
            self.asked, self.says = [], lambda tid: SAID
            self.__dict__.update(ids)

        def stock(self):
            with app.app_context():
                return review_clues.stock()

        def kept(self):
            from app import ReviewClues
            with app.app_context():
                return {r.tmdb_id: json.loads(r.lines_json) for r in ReviewClues.query}

        def age(self, **ago):
            from app import ReviewClues
            with app.app_context():
                ReviewClues.query.update({'asked_at': _utcnow_naive() - timedelta(**ago)})
                db.session.commit()

        def play(self, who='Bo'):
            return client(ids[who]).post('/api/quizzes/start', json={'group_id': ids['G'], 'kind': 'reviews'})

        def clues(self, r):
            from app import QuizRound
            with app.app_context():
                return json.loads(db.session.get(QuizRound, r.json['id']).state_json)['clues']

        def wrote(self, who, tid, text):
            from app import LetterboxdEntry
            with app.app_context():
                db.session.add(LetterboxdEntry(user_id=ids[who], guid=f'{who}-{tid}', watched_on=_utcnow_naive().date(),
                                               title=f'Quiet Harbor {tid}', year=1990, tmdb_id=tid, review=text))
                db.session.commit()
    me = Game()

    def ask(path, **params):
        me.asked.append(path)
        said = me.says(int(path.split('/')[2]))
        if isinstance(said, Exception):
            raise said
        return None if said is None else {'results': [{'author': 'someone', 'content': x} for x in said]}
    monkeypatch.setattr(film_facts, '_ask', ask)
    monkeypatch.setattr(enrich, '_tmdb_token', lambda: 'token')
    monkeypatch.setattr(enrich._http, 'get', lambda *a, **k: pytest.fail('nothing else is asked for'))
    monkeypatch.setattr(review_clues, 'PAUSE', 0)
    monkeypatch.setattr(tmdb_terms, '_off', {})
    return me


# ─── Reading TMDB's ───────────────────────────────────────────────────────────

def test_each_film_is_read_once_and_a_round_asks_nothing(game):
    assert game.play().json['error'] == 'No reviews to go by yet. More are read every hour, so try again later.'
    assert game.stock() == 10 and sorted(game.asked) == [f'/movie/{i}/reviews' for i in range(100, 110)]
    assert game.kept()[100] == ['A slow burn that rewards patience every single minute of the way.',
                                'Gorgeous photography from start to finish, honestly a feast.',
                                'The ending lands like a punch to the chest.', 'I could not look away for a second of it.']
    game.asked.clear()
    assert game.stock() == 0
    r = game.play()
    assert r.status_code == 200 and r.json['clues'][0]['from'] == 'tmdb' and game.asked == []


def test_only_the_lines_that_dont_name_it_are_kept(game):
    game.says = lambda tid: ['Quill has never been better, and neither has anyone else here. **Nobody** forgets that last half hour, or wants to.',
                             'Contains spoilers! The lighthouse keeper turns out to have been the brother all along.', None]
    game.stock()
    assert set(map(tuple, game.kept().values())) == {('Nobody forgets that last half hour, or wants to.',)}


def test_a_film_waits_until_we_know_whose_names_would_give_it_away(game):
    from app import app, db, FilmFacts, PoolFilm
    with app.app_context():
        FilmFacts.query.filter_by(tmdb_id=100).update({'tries': 0})
        PoolFilm.query.filter_by(tmdb_id=101).update({'director': None})
        db.session.commit()
    assert game.stock() == 9 and '/movie/100/reviews' not in game.asked
    import film_pool
    import review_clues
    with app.app_context():
        films = {f.tmdb_id: f for f in film_pool.films('tmdb')[0]}
        rng = random.Random(1)
        assert review_clues.three(films[101], SAID, rng) is None and review_clues.three(films[102], (), rng)


def test_a_name_we_learned_since_still_gives_it_away(game):
    game.says = lambda tid: ['Marlowe carries the whole thing without raising a voice.', *SAID]
    game.stock()
    from app import app, db, PoolFilm
    import film_pool
    import review_clues
    with app.app_context():
        assert any('Marlowe' in x for x in game.kept()[100])
        PoolFilm.query.update({'cast_json': json.dumps([{'name': 'Kit Marlowe', 'character': 'Sam'}])})
        db.session.commit()
        f = film_pool.films('tmdb')[0][0]
        assert not any('Marlowe' in c['text'] for n in range(30) for c in review_clues.three(f, (), random.Random(n)))


def test_five_months_on_theyre_read_again_and_after_six_theyre_gone(game):
    game.stock()
    game.age(days=149)
    assert game.stock() == 0
    game.age(days=151)
    game.says = lambda tid: ['It has aged better than most of the people who made it.'] if tid != 100 else None      # TMDB hasn't got it now
    assert game.stock() == 10 and game.kept() == {100: [], **{i: ['It has aged better than most of the people who made it.'] for i in range(101, 110)}}
    game.age(days=179)
    import film_facts
    game.says = lambda tid: film_facts.Unreachable()
    assert game.stock() == 0 and game.kept() == {}


def test_they_go_after_six_months_if_nobody_plays_or_we_have_no_token(game, monkeypatch):
    import enrich
    from app import app, db, Group
    game.stock()
    with app.app_context():
        db.session.get(Group, game.G).quizzes_json = '{}'
        db.session.commit()
    game.age(days=151)
    assert game.stock() == 0 and len(game.kept()) == 10                          # nobody plays: not read again
    monkeypatch.setattr(enrich, '_tmdb_token', lambda: None)
    game.age(days=179)
    assert game.stock() == 0 and game.kept() == {}


def test_when_tmdb_is_down_it_stops_and_one_bad_film_holds_nothing_up(game):
    import film_facts
    game.says = lambda tid: film_facts.Unreachable()
    assert game.stock() == 0 and len(game.asked) == 3
    game.asked.clear()
    game.says = lambda tid: SAID
    assert game.stock() == 7 and len(game.asked) == 7                             # those three tomorrow


def test_an_hours_films(game, monkeypatch):
    import review_clues
    monkeypatch.setattr(review_clues, 'A_TURN', 4)
    game.stock()
    game.age(days=151)
    game.asked.clear()
    first = set(game.kept())
    assert game.stock() == 4 and {int(p.split('/')[2]) for p in game.asked} == first          # those that run out come first


def test_its_one_of_the_jobs():
    import made_ahead
    import review_clues
    assert review_clues.stock in [job for _, job in made_ahead.jobs()]


# ─── The club's own ───────────────────────────────────────────────────────────

THREE = 'I walked out dizzy and strangely happy about it. Nobody in the room moved until the lights came up.'


def test_the_clubs_own_come_first_and_never_say_whose(game):
    game.stock()
    game.wrote('Cy', 105, THREE)
    r = game.play()
    clues = game.clues(r)
    assert [c['from'] for c in clues] == ['club', 'club', 'tmdb'] and r.json['clues'] == clues[:1]
    assert {c['text'] for c in clues if c['from'] == 'club'} == set(THREE.replace('it. N', 'it.|N').split('|'))
    assert 'Cy' not in r.get_data(as_text=True)


def test_diaries_alone_make_a_round(game):
    game.wrote('Cy', 105, THREE)
    assert game.play().status_code == 400                                         # two lines aren't enough
    game.wrote('Di', 105, 'Cold, patient and very sure of itself, right up to the last shot.')
    assert {c['from'] for c in game.clues(game.play())} == {'club'} and game.asked == []


def test_your_own_words_arent_a_clue_to_you(game):
    game.stock()
    game.wrote('Bo', 105, THREE)
    assert {c['from'] for c in game.clues(game.play('Bo'))} == {'tmdb'}
    assert 'club' in {c['from'] for c in game.clues(game.play('Cy'))}


def test_nor_to_whoever_you_challenge(game):
    from app import app, db, Challenge, Group
    game.stock()
    with app.app_context():
        db.session.get(Group, game.G).challenges_enabled = True
        db.session.commit()

    def clues(who, against):
        r = client(getattr(game, who)).post('/api/challenges', json={'group_id': game.G, 'kind': 'reviews', 'questions': 3, 'stake': 0,
                                                                     'opponents': [getattr(game, against)]})
        assert r.status_code in (200, 201), r.json
        with app.app_context():
            return {c['from'] for c in json.loads(db.session.get(Challenge, r.json['id']).state_json)['sets']['0'][0]['clues']}
    game.wrote('Di', 105, THREE)
    assert clues('Bo', 'Di') == clues('Di', 'Bo') == {'tmdb'} and 'club' in clues('Bo', 'Cy')


def test_a_random_game_isnt_one_with_nothing_to_play(game):
    import challenges
    from app import app, db, Group
    with app.app_context():
        g = db.session.get(Group, game.G)
        g.quizzes_json = json.dumps({'reviews': True, 'still': True})
        db.session.commit()
        drawn = lambda: {challenges.plan_rounds(g, {'kind': 'random'}, random.Random(n))[0][0]['kind'] for n in range(20)}
        assert drawn() == {'still'}
        game.stock()
        assert drawn() == {'still', 'reviews'}


@pytest.mark.parametrize('how', ['turned it off', 'left', 'only counts in another club', 'has an account that is off'])
def test_a_member_who_doesnt_want_to_isnt_in_it(game, how):
    from app import app, db, Group, GroupMembership, User
    game.stock()
    game.wrote('Cy', 105, THREE)
    with app.app_context():
        if how == 'turned it off':
            db.session.get(User, game.Cy).letterboxd_clues = False
        elif how == 'left':
            GroupMembership.query.filter_by(user_id=game.Cy).delete()
        elif how == 'has an account that is off':
            db.session.get(User, game.Cy).is_active = False
        else:
            db.session.get(User, game.Cy).letterboxd_club_id = Group.query.filter(Group.id != game.G).first().id
        db.session.commit()
    assert {c['from'] for c in game.clues(game.play())} == {'tmdb'}


# ─── Whether there's anything to play with ────────────────────────────────────

def test_play_says_so_when_there_are_none(game):
    def nothing():
        return client(game.Bo).get(f'/api/quizzes?group_id={game.G}').json['games'][0]['nothing']
    assert nothing() == 'No reviews to go by yet. More are read every hour, so try again later.'
    game.stock()
    assert nothing() is None
    from app import app, db, Group
    with app.app_context():
        db.session.get(Group, game.G).trivia_source = 'local'                      # and none of those films are ours
        db.session.commit()
    assert nothing()
