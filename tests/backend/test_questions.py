"""What a trivia question can be besides four texts (questions.py): something to put in order, and pictures, which are kept
as what they're of and found when it's shown."""
import io
import json
import random

import pytest
from PIL import Image

from helpers import client
from test_poll_pictures import pictures      # noqa: F401 (a fixture)
from test_trivia import answer, club, page, today, turn_on      # noqa: F401 (club is a fixture)

TMDB = 'https://image.tmdb.org/t/p/'


def ask(c, **made):
    """Today's question in the club is this one."""
    import trivia
    from app import app, db, Group
    made = {'kind': 'first', 'prompt': 'Which?', 'options': ['Vertigo', 'Heat', 'Alien', 'Stalker'], 'answer': 0, 'shape': None, 'ref': 'x',
            'movie_id': None, 'tmdb_id': None, 'difficulty': 'medium', 'show': None, **made}
    turn_on(c)
    client(c['Ana']).put(f"/api/groups/{c['slug']}", json={'quizzes': {made['kind']: True}})      # (one that's a game's own comes up only with it on)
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


def sheet(url):
    """What Discord gets for a sheet's address, without a session: its size, or the status."""
    r = client().get(url)
    return Image.open(io.BytesIO(r.data)).size if r.status_code == 200 else r.status_code


def test_discords_sheet_has_every_poster_or_there_is_none(known, pictures):      # noqa: F811
    """Four in a row, in the buttons' order. One that won't load: no picture, and the question stands in words."""
    refs = [known['film'][t] for t in ('VERTIGO', 'HEAT', 'ALIEN', 'STALKER')]
    qid = ask(known, show={'beside': refs})
    url = today(known)['question']['sheet']
    assert url.startswith(f'/api/poll-sheets/t{qid}-')
    pictures['broken'].add(f'{TMDB}w500/alien.jpg')
    assert sheet(url) == 404 and len(pictures['got']) == 4 and sheet(url) == 404 and len(pictures['got']) == 4       # not on every visit
    pictures['broken'].clear()
    import poll_sheets
    was, poll_sheets.RETRY_AFTER = poll_sheets.RETRY_AFTER, 0
    try:
        assert sheet(url) == (4 * 188 - 8, 270)
    finally:
        poll_sheets.RETRY_AFTER = was
    assert sheet(url.replace(f'/t{qid}-', f'/t{qid + 1}-')) == 404 and sheet(url.replace(f'/t{qid}-', '/c1.0.0-')) == 404
    assert answer(known, 'Bo', {'id': qid}, 0).json['sheet'] == url


def test_the_two_films_a_question_names_are_one_picture(known, pictures):      # noqa: F811
    ask(known, kind='higher_lower', options=['Before', 'After'], show={'above': [known['film']['HEAT'], known['film']['ALIEN']]})
    assert sheet(today(known)['question']['sheet']) == (2 * 188 - 8, 270)


def test_a_poster_from_somewhere_else_isnt_fetched(known, pictures):      # noqa: F811
    """Only from where polls' pictures come from (poll_pictures.HOSTS)."""
    from app import app, db, Movie
    with app.app_context():
        Movie.query.filter_by(title='HEAT').one().poster_url = 'https://10.0.0.1/x.jpg'
        db.session.commit()
    ask(known, show={'beside': [known['film'][t] for t in ('VERTIGO', 'HEAT', 'ALIEN', 'STALKER')]})
    q = today(known)['question']
    assert q['sheet'] is None and pictures['got'] == []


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


# ── The quiz games, as a question of the day ──

@pytest.fixture
def stilled(known, monkeypatch):
    """Today's question is a still from Heat; loads: whether TMDB sends it."""
    import quizzes
    monkeypatch.setattr(quizzes, 'crop_still', lambda state, step: known['loads'] and f"{state['focus']}@{step}".encode())
    known['loads'] = True
    ask(known, kind='still', prompt='Which film is this from?', movie_id=int(known['film']['HEAT'].split(':')[1]), options=['Alien', 'Heat', 'Vertigo', 'Stalker'], answer=1,
        show={'still': {'focus': [0.5, 0.4]}, 'instead': 'Michael Mann directed it'})
    return known


def test_a_still_shows_whole_only_once_its_answered(stilled):
    q = today(stilled)['question']
    (close,), fetch = q['above'], lambda url: client().get(url)
    assert close['alt'] == 'A still from a film' and 'instead' not in q
    assert fetch(close['url']).data == b'[0.5, 0.4]@2'                                     # without a session, as Discord does
    name, _, signed = close['url'].rpartition('-')
    assert fetch(f"{name[:-1]}3-{signed}").status_code == 404                              # the close one's address doesn't open the whole
    assert fetch(f'{name}-{"0" * 20}.jpg').status_code == 404
    (whole,) = answer(stilled, 'Bo', q, 1).json['above']
    assert fetch(whole['url']).data == b'[0.5, 0.4]@3'
    assert today(stilled, 'Ana')['question']['above'] == [close]                           # someone who hasn't answered yet


def test_a_still_that_wont_load_says_something_to_go_by(stilled, monkeypatch):
    import map_pictures
    said = []
    real = map_pictures._Sheet.text
    monkeypatch.setattr(map_pictures._Sheet, 'text', lambda self, x, y, text, *a, **k: (said.append(text), real(self, x, y, text, *a, **k)))
    stilled['loads'] = None
    r = client().get(today(stilled)['question']['above'][0]['url'])
    assert r.status_code == 200 and Image.open(io.BytesIO(r.data)).size == (768, 432) and ' '.join(said) == 'Michael Mann directed it'


def test_only_puzzles_the_club_may_use(known, monkeypatch):
    """The ones emoji_plots.for_club says: with approval on, those somebody said yes to. With none, another kind's asked."""
    import random
    import question_kinds
    import questions
    import trivia
    from app import app, db, EmojiPlot, EmojiPlotChoice, Group
    monkeypatch.setattr(questions, 'KINDS', {'emoji': question_kinds.KINDS['emoji']})

    def told():
        g = db.session.get(Group, known['G'])
        made = [trivia.make_question(g, trivia.today(g), rng=random.Random(n), recent=set(), lately=[]) for n in range(20)]
        return {q['ref'] for q in made if q}
    heat, alien = known['film']['HEAT'], known['film']['ALIEN']
    with app.app_context():
        assert told() == set()
        db.session.add_all([EmojiPlot(key=heat, emojis='🔫💰🌃'), EmojiPlot(key=alien, emojis='👽🚀😱'), EmojiPlotChoice(group_id=known['G'], key=heat, ok=False)])
        db.session.commit()
        assert told() == set()                                                    # Emoji plot is off in this club
        db.session.get(Group, known['G']).quizzes_json = '{"emoji": true}'
        db.session.commit()
        assert told() == {alien}
        db.session.get(Group, known['G']).emoji_approval = True
        db.session.commit()
        assert told() == set()


def test_the_quiz_games_are_only_in_the_question_of_the_day():
    """Anytime and in challenges, they're games of their own."""
    import question_kinds
    import quizzes
    games = {k: kind.where for k, kind in question_kinds.KINDS.items() if k in quizzes.GAMES}
    assert games == dict.fromkeys(('still', 'emoji', 'who_said', 'higher_lower'), (question_kinds.DAILY,))


def test_a_game_thats_off_isnt_in_the_question_of_the_day(club, monkeypatch):
    """Each game's own kind, by its own switch, from the site or the bot."""
    import question_kinds
    import questions
    import trivia
    from app import app, db, Group
    turn_on(club)
    made = lambda kind: {'kind': kind, 'prompt': kind, 'options': ['a', 'b'], 'answer': 0, 'shape': None, 'ref': kind, 'movie_id': None, 'tmdb_id': None,
                         'difficulty': 'easy', 'show': None}
    monkeypatch.setattr(questions, 'KINDS', {k: question_kinds.Kind(k, lambda rng, c, k=k: made(k), where=kind.where)
                                             for k, kind in question_kinds.KINDS.items() if k in ('director', 'still', 'emoji', 'who_said', 'higher_lower')})

    def asked():
        with app.app_context():
            g = db.session.get(Group, club['G'])
            return {trivia.make_question(g, trivia.today(g), rng=random.Random(n), recent=set(), lately=[])['kind'] for n in range(60)}
    assert asked() == {'director'}
    for on in ({'still'}, {'emoji', 'higher_lower'}, {'still', 'emoji', 'who_said', 'higher_lower'}):
        client(club['Ana']).put(f"/api/groups/{club['slug']}", json={'quizzes': {k: k in on for k in ('still', 'emoji', 'who_said', 'higher_lower')}})
        assert asked() == {'director', *on}


def test_turning_a_game_off_changes_todays_question(known):
    """To another kind, unless it's been answered or it's up in the channel."""
    from app import app, db, TriviaAnswer, TriviaQuestion
    switch = lambda on: client(known['Ana']).put(f"/api/groups/{known['slug']}", json={'quizzes': {'emoji': on}})
    qid = ask(known, kind='emoji', prompt='Which film is this?')
    assert today(known)['question']['prompt'] == 'Which film is this?'
    switch(False)
    now = today(known)['question']
    with app.app_context():
        assert now['prompt'] != 'Which film is this?' and db.session.get(TriviaQuestion, now['id']).kind != 'emoji'
        TriviaQuestion.query.delete()
        db.session.commit()

    qid = ask(known, kind='emoji', prompt='Which film is this?')
    answer(known, 'Bo', {'id': qid}, 0)
    switch(False)
    assert today(known, 'Ana')['question']['prompt'] == 'Which film is this?'
    with app.app_context():
        db.session.query(TriviaAnswer).delete()
        db.session.get(TriviaQuestion, qid).discord_message_id = '5'
        db.session.commit()
    assert today(known, 'Ana')['question']['prompt'] == 'Which film is this?'
    with app.app_context():
        db.session.get(TriviaQuestion, qid).discord_message_id = None
        db.session.commit()
    assert today(known, 'Ana')['question']['prompt'] != 'Which film is this?'


def test_the_question_is_made_before_anyones_up(club, monkeypatch):
    import game_posts
    import places
    from app import app, TriviaQuestion
    turn_on(club, post='always')
    monkeypatch.setattr(places, 'posting', lambda now: False)
    with app.app_context():
        game_posts.tick()
        assert TriviaQuestion.query.filter_by(group_id=club['G'], slot='daily').count() == 1
        from app import GamePost
        assert GamePost.query.filter_by(group_id=club['G'], kind='trivia').count() == 0                # and goes up at its own time


# ── Once it's answered ──

def test_the_reveal_says_something_the_question_hasnt(known):
    from app import app, db, FilmFacts, Movie, TriviaAnswer, TriviaQuestion
    with app.app_context():
        m = Movie.query.filter_by(title='HEAT').one()
        m.release_year = '1995'
        f = db.session.get(FilmFacts, m.tmdb_id)
        f.directors_json, f.runtime = json.dumps([[9, 'Dee Rector', None]]), 170
        db.session.commit()
        mid = m.id

    def said(choice=0, **q):
        with app.app_context():
            TriviaAnswer.query.delete()
            TriviaQuestion.query.delete()
            db.session.commit()
        ask(known, **{'movie_id': mid, 'options': ['Alien', 'Heat', 'Vertigo', 'Stalker'], 'answer': 1, **q})
        out = answer(known, 'Bo', today(known)['question'], choice).json
        return out['more'], out['missed']
    assert said(prompt='Which film is this line from?') == ('Dee Rector directed HEAT. It came out in 1995.', 'It was Heat.')
    assert said(prompt='Which of these did Dee Rector direct?') == ('HEAT came out in 1995. It runs 2h 50m.', 'It was Heat.')
    assert said(prompt='Heat (1995): two of these are true.', kind='lie', options=['Dee Rector directed it', 'It runs 1h 9m', 'Al is in it'],
                show={'notes': [None, 'The lie. It runs 2h 50m.', None]}) == (None, 'That one’s true.')
    assert said(prompt='Who’s this?', show={'more': 'Ada Reel is in HEAT.'})[0] == 'Ada Reel is in HEAT.'
    assert said(prompt='Put these in order.', shape='order', movie_id=None, choice=[0, 1, 2, 3], answer=5) == (None, 'Not quite.')
