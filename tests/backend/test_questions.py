"""What a trivia question can be besides four texts (questions.py): something to put in order, and pictures, which are kept
as what they're of and found when it's shown."""
import json

import pytest

from helpers import client
from test_trivia import answer, club, page, today, turn_on      # noqa: F401 (club is a fixture)

TMDB = 'https://image.tmdb.org/t/p/'


def ask(c, **made):
    """Today's question in the club is this one."""
    import trivia
    from app import app, db, Group
    made = {'kind': 'first', 'prompt': 'Which?', 'options': ['Vertigo', 'Heat', 'Alien', 'Stalker'], 'answer': 0, 'shape': None, 'ref': 'x',
            'movie_id': None, 'tmdb_id': None, 'difficulty': 'medium', 'show': None, **made}
    turn_on(c)
    with app.app_context():
        q = trivia._save(db.session.get(Group, c['G']), trivia.today(), 'daily', made)
        db.session.commit()
        return q.id


@pytest.fixture
def known(club):
    """Four of the club's films with posters, and Heat's facts: two actors, one without a photo."""
    from app import app, db, FilmFacts, Movie, _utcnow_naive
    with app.app_context():
        films = {m.title: m for m in Movie.query.filter(Movie.tmdb_id >= 900000)}
        for t in ('VERTIGO', 'HEAT', 'ALIEN', 'STALKER'):
            films[t].poster_url = f'{TMDB}w500/{t.lower()}.jpg'
        db.session.add(FilmFacts(tmdb_id=films['HEAT'].tmdb_id, cast_names='', asked_at=_utcnow_naive(), tries=1,
                                 directors_json='[[9, "Dee Rector", "/dee.jpg"]]',
                                 cast_json='[[1, "Ada Reel", "/ada.jpg", "Sue"], [2, "Bob Foley", null, "Al"]]'))
        db.session.commit()
        return {**club, 'film': {t: f'film:{m.id}' for t, m in films.items()}, 'heat': films['HEAT'].tmdb_id}


def test_an_order_is_one_number():
    import questions
    orders = [questions.order_of(n, 4) for n in range(24)]
    assert [questions.number_of(o) for o in orders] == list(range(24)) and len({tuple(o) for o in orders}) == 24
    assert orders[0] == [0, 1, 2, 3] and orders[23] == [3, 2, 1, 0]
    four, order = {'options': list('abcd')}, {'options': list('abcd'), 'shape': 'order'}
    assert [questions.read_choice(four, x) for x in (0, 3, 4, -1, True, None, '1', [0, 1, 2, 3])] == [0, 3] + [None] * 6
    assert [questions.read_choice(order, x) for x in (23, 24, [3, 2, 1, 0], [0, 1, 2], [0, 0, 1, 2], [True, 0, 2, 3])] == [23, None, 23, None, None, None]
    assert questions.in_words(order, 23) == 'd, c, b, a' and questions.in_words(four, 2) == 'c' and questions.in_words(four, 9) is None


def test_putting_in_order_pays_only_when_all_of_it_is_right(club):
    import questions
    import trivia
    from app import app
    right = [2, 0, 3, 1]
    ask(club, shape='order', answer=questions.number_of(right), show={'notes': ['1958', '1995', '1979', '1960']})
    q = today(club)['question']
    assert q['shape'] == 'order' and not {'answer', 'order', 'right', 'notes', 'yours'} & set(q)
    assert answer(club, 'Bo', q, [2, 0, 3]).json['error'] == 'Put all of them in order.'
    r = answer(club, 'Bo', q, right).json
    assert r['mine']['correct'] and r['earned'] == trivia.worth('daily', 'medium') and r['order'] == r['yours'] == right
    assert r['right'] == 'Alien, Vertigo, Stalker, Heat' and r['notes'][1] == '1995'
    r = answer(club, 'Ana', q, [2, 3, 0, 1]).json                                # two of them in place
    assert not r['mine']['correct'] and r['earned'] == 0 and r['yours'] == [2, 3, 0, 1] and r['stats'] == {'answered': 2, 'correct': 1}
    assert page(club, 'Ana').json['history'][0]['yours'] == 'Alien, Stalker, Vertigo, Heat'
    with app.app_context():
        import kernels
        assert kernels.breakdown(club['Ana'], club['G'])['trivia'] == 0


def test_pictures_are_found_when_shown_and_all_or_none(known):
    from app import app, db, Movie, TriviaQuestion
    refs = [known['film'][t] for t in ('VERTIGO', 'HEAT', 'ALIEN', 'STALKER')]
    qid = ask(known, show={'beside': refs})
    q = today(known)['question']
    assert q['beside'] == [f'{TMDB}w500/{t}.jpg' for t in ('vertigo', 'heat', 'alien', 'stalker')]
    with app.app_context():
        assert TMDB not in db.session.get(TriviaQuestion, qid).show_json         # what they're of; TMDB's addresses aren't kept
        m = Movie.query.filter_by(title='HEAT').one()
        m.poster_url = f'{TMDB}w500/new.jpg'
        db.session.commit()
        assert today(known)['question']['beside'][1].endswith('/new.jpg')
        m = Movie.query.filter_by(title='HEAT').one()
        m.poster_url = None
        db.session.commit()
    assert 'beside' not in today(known)['question']                              # one missing would stand out


def test_a_photo_doesnt_say_whose_it_is_until_its_answered(known):
    import question_pictures
    from app import app, db, FilmFacts
    ada, bob = (f"person:{n}:{known['heat']}" for n in (1, 2))
    ask(known, kind='first', options=['Ada Reel', 'Bob Foley', 'Cy Lens', 'Di Klieg'], show={'after': [ada]})
    q = today(known)['question']
    assert 'after' not in q and 'ada' not in json.dumps({k: v for k, v in q.items() if k != 'options'}).lower()
    assert answer(known, 'Bo', q, 0).json['after'] == [{'url': f'{TMDB}h632/ada.jpg', 'alt': 'Ada Reel'}]
    with app.app_context():
        assert question_pictures.show([ada]) == [{'url': f'{TMDB}w185/ada.jpg', 'of': 'Ada Reel'}]
        assert question_pictures.show([ada, bob]) is None and question_pictures.show([f"person:7:{known['heat']}"]) is None
        FilmFacts.query.delete()                                                  # TMDB took it back
        db.session.commit()
        assert question_pictures.show([ada]) is None and question_pictures.show([]) is None


def test_a_question_from_before_shows_and_counts(club):
    """No shape, no pictures, no difficulty: as it was."""
    from app import app, db, TriviaQuestion
    import trivia
    turn_on(club)
    with app.app_context():
        db.session.add(TriviaQuestion(group_id=club['G'], day=trivia.today(), slot='daily', kind='quote', prompt='Old?',
                                      options_json='["a", "b", "c", "d"]', answer=2))
        db.session.commit()
    q = today(club)['question']
    assert (q['prompt'], q['options'], q['shape'], q['difficulty']) == ('Old?', list('abcd'), 'pick', 'medium') and not {'above', 'beside'} & set(q)
    r = answer(club, 'Bo', q, 2).json
    assert r['mine']['correct'] and r['earned'] == 2 and r['right'] == 'c' and client(club['Bo']).get(
        '/api/play/trivia', query_string={'group_id': club['G']}).json['history'][0]['answer'] == 'c'
