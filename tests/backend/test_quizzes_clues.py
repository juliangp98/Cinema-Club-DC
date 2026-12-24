"""Guess the still and Guess from the reviews (R15): the less you needed to
see, the more it pays (3 / 2 / 1); a still never reaches the browser whole
before the round's over; review clues never name the film or its people,
come from members' diaries unnamed (unless they opt out) and from TMDB."""
import io
import json

import pytest

from helpers import client, keep_stills, setup_db

REVIEWS = [
    "A gorgeous, haunting fever dream. The score alone will follow you home. Stewart has never been better.",
    "Obsession has rarely looked this beautiful on screen. Every frame is a painting you want to step into.",
    "I walked out dizzy and in love with San Francisco all over again, which is surely the point.",
    "Scottie follows Madeleine everywhere and then Judy appears and it all spirals from there in the tower.",
]


@pytest.fixture
def club():
    """Clue Club: Bo plays; Cy (Letterboxd, allows clues) and Di (opted out)
    reviewed VERTIGO in their diaries; look-alikes to choose from."""
    from app import app, db, Group, GroupMembership, LetterboxdEntry, Movie, User
    setup_db()
    with app.app_context():
        g = Group(name='Clue Club', slug='clue-club', is_public=False, trivia_source='local',
                  quizzes_json=json.dumps({'still': True, 'reviews': True}))
        us = {n: User(name=n, email=f'{n.lower()}@clue.test', is_active=True) for n in ('Bo', 'Cy', 'Di')}
        us['Di'].letterboxd_clues = False
        db.session.add_all([g, *us.values()])
        db.session.flush()
        for u in us.values():
            db.session.add(GroupMembership(user_id=u.id, group_id=g.id, status='active', role='member'))
        cast = [{'name': 'James Stewart', 'character': 'Scottie Ferguson'}, {'name': 'Kim Novak', 'character': 'Madeleine'},
                {'name': 'Barbara Bel Geddes', 'character': 'Midge'}]
        db.session.add(Movie(title='Vertigo', release_year='1958', tmdb_id=426, director='Alfred Hitchcock', genres='mystery,thriller',
                             cast_json=json.dumps(cast)))
        for i, (t, y) in enumerate((('REAR WINDOW', 1954), ('NORTH BY NORTHWEST', 1959), ('Psycho', 1960), ('The Birds', 1963))):
            db.session.add(Movie(title=t, release_year=str(y), tmdb_id=980000 + i, genres='mystery,thriller'))
        db.session.flush()
        for i, (n, text) in enumerate((('Cy', REVIEWS[0]), ('Cy', REVIEWS[1]), ('Di', REVIEWS[2]))):
            db.session.add(LetterboxdEntry(user_id=us[n].id, guid=f'g{i}', watched_on=__import__('datetime').date.today(),
                                           title='Vertigo', year=1958, tmdb_id=426, review=text))
        db.session.commit()
        return {'G': g.id, **{n: u.id for n, u in us.items()}}


def play(c, kind):
    return client(c['Bo']).post('/api/quizzes/start', json={'group_id': c['G'], 'kind': kind})


def answer(c, rid, choice):
    return client(c['Bo']).post('/api/quizzes/answer', json={'group_id': c['G'], 'round_id': rid, 'choice': choice})


def test_a_diary_review_in_plain_words():
    import letterboxd
    html = ('<p><img src="https://a.ltrbxd.com/poster.jpg"/></p> <p>Gorgeous &amp; haunting.</p> <p>Stewart is great.</p>'
            '<p>Watched on Sunday October 5, 2025.</p>')
    assert letterboxd.review_text(html) == 'Gorgeous & haunting.\nStewart is great.'
    assert letterboxd.review_text('<p>This review may contain spoilers.</p><p>The twist!</p>') is None
    assert letterboxd.review_text('<p><img src="x"/></p><p>Watched on Monday.</p>') is None


def test_clues_never_name_the_film_or_its_people(club):
    import film_pool
    import quizzes
    from app import app, Movie
    with app.app_context():
        f = film_pool.from_movie(Movie.query.filter_by(tmdb_id=426).first())
        tells = quizzes._telling(f)
        assert all(tells(f'I came for {w}, mostly') for w in ('Vertigo', 'Stewart', 'Scottie', 'Madeleine', 'Hitchcock', '1958'))
        assert quizzes.clue(REVIEWS[0], tells) == 'The score alone will follow you home.'   # not the "Stewart" one
        assert quizzes.clue(REVIEWS[3], tells) is None                                   # all plot and names: skipped
        assert quizzes.clue('Nobody does haunted obsession better than Novak.', tells) is None   # a name before a full stop
    # "The Dude", "Mrs. Bates": a name's filler words aren't giveaways — or no sentence with "the" could be a clue.
    import types
    dude = types.SimpleNamespace(title='The Big Lebowski', directors=['Joel Coen'], cast=['Jeff Bridges'], year=1998,
                                 characters=['The Dude', 'Mrs. Bates'])
    tells = quizzes._telling(dude)
    assert all(tells(f'all about {w} here') for w in ('Lebowski', 'the dude', 'Bates', 'Bridges', '1998')) and not tells('the end, Mrs')
    assert quizzes.clue('The ending lands like a punch to the chest.', tells) == 'The ending lands like a punch to the chest.'


def test_reviews_pay_by_how_many_it_took(club, monkeypatch):
    import quizzes
    monkeypatch.setattr(quizzes, '_tmdb_reviews', lambda tid: ['Hitchcock at the peak of his powers, I think, and the best of them.',
                                                               'Dreamy, sad and perfectly made from the first shot to the last one.'])
    r = play(club, 'reviews').json
    assert r['step'] == 1 and len(r['clues']) == 1 and r['worth'] == 3 and 'answer' not in r and 'film' not in r
    r = answer(club, r['id'], 'more').json
    assert r['step'] == 2 and len(r['clues']) == 2 and r['worth'] == 2
    from app import app, db, QuizRound
    with app.app_context():
        state = json.loads(db.session.get(QuizRound, r['id']).state_json)
        right = state['answer']
        clues = state['clues']
    assert all(c['text'] != REVIEWS[2].split('.')[0] for c in clues)                     # Di opted out
    assert {c['from'] for c in clues} <= {'club', 'tmdb'} and not any('Cy' in c['text'] for c in clues)
    r = answer(club, r['id'], right).json
    assert r['done'] and r['last'] == {'right': True, 'paid': 2} and r['options'][r['answer']] == 'Vertigo (1958)'


def make_jpeg():
    from PIL import Image
    img = Image.new('RGB', (1280, 720), (200, 40, 40))
    out = io.BytesIO()
    img.save(out, 'JPEG')
    return out.getvalue()


def at_tmdb(monkeypatch, loads=lambda path: True, each=2):
    """Each film's stills, `each` of them ("/426-0.jpg"), of whose pictures only the ones `loads` says yes to come back.
    Returns what TMDB was asked for: nothing but those."""
    import enrich
    import stills
    asked = []

    class R:
        content = make_jpeg()

        def raise_for_status(self):
            pass

    def get(url, **_):
        asked.append(url)
        if not loads('/' + url.rsplit('/', 1)[1]):
            raise OSError('timed out')
        return R()
    keep_stills(monkeypatch, stills.picture, each)
    monkeypatch.setattr(stills, '_pictures', {})
    monkeypatch.setattr(enrich._http, 'get', get)
    return asked


def finish(c, right=True, who='Bo'):
    """A still round, answered at once."""
    from app import app, db, QuizRound
    r = client(c[who]).post('/api/quizzes/start', json={'group_id': c['G'], 'kind': 'still'}).json
    with app.app_context():
        at = json.loads(db.session.get(QuizRound, r['id']).state_json)['answer']
    return client(c[who]).post('/api/quizzes/answer', json={'group_id': c['G'], 'round_id': r['id'], 'choice': at if right else (at + 1) % 4}).json


def test_a_still_close_up_then_wider(club, monkeypatch):
    asked = at_tmdb(monkeypatch)
    r = play(club, 'still').json
    assert r['step'] == 1 and r['worth'] == 3 and r['image'].endswith('-1.jpg') and 'film' not in r and 'not_this' not in r
    img = client().get(r['image'])
    assert img.status_code == 200 and img.mimetype == 'image/jpeg'
    from PIL import Image
    assert Image.open(io.BytesIO(img.data)).size[0] == 768
    assert client().get(r['image'].replace('-1.jpg', '-3.jpg')).status_code == 404       # no peeking ahead
    assert client().get(r['image'].rsplit('/', 1)[0] + '/wrong-1.jpg').status_code == 404                # the token's the key
    r = answer(club, r['id'], 'more').json
    r = answer(club, r['id'], 'more').json
    assert r['step'] == 3 and r['worth'] == 1
    assert "everything" in answer(club, r['id'], 'more').json['error']
    from app import app, db, QuizRound
    with app.app_context():
        raw = db.session.get(QuizRound, r['id']).state_json
        wrong = (json.loads(raw)['answer'] + 1) % 4
    r = answer(club, r['id'], wrong).json
    assert r['done'] and r['last']['right'] is False and r['film']['title'] and r['image'].endswith('-3.jpg')
    assert client().get(r['image']).status_code == 200                                    # all of it, once it's over
    assert len(asked) == 1 and asked[0].startswith('https://image.tmdb.org/')              # the picture, and no lookup
    assert asked[0].rsplit('/', 1)[1] not in raw                                           # a round never keeps TMDB's address


def test_no_stills_kept_no_round(club):
    r = play(club, 'still')
    assert r.status_code == 400 and 'Try again later' in r.json['error']


def test_not_this_one(club, monkeypatch):
    """The title's in the still: an organizer says so once the round's over, and it's never asked about again, anywhere."""
    import stills
    from app import app, db, GroupMembership, StillOut
    keep_stills(monkeypatch, each=2)
    say = lambda rid, who='Bo', **more: client(club[who]).post('/api/quizzes/not-this', json={'group_id': club['G'], 'round_id': rid, **more})
    r = finish(club)
    assert r['not_this'] is None and say(r['id']).status_code == 400                      # a member can't
    with app.app_context():
        GroupMembership.query.filter_by(user_id=club['Bo']).update({'role': 'organizer'})
        db.session.commit()
    going = play(club, 'still').json
    assert say(going['id']).status_code == 400 and say(r['id'], who='Cy').status_code == 400          # over, and yours
    r = finish(club)
    assert r['not_this'] == {'out': False}
    assert say(r['id']).json['not_this'] == {'out': True} == say(r['id']).json['not_this']              # twice is once
    with app.app_context():
        from app import QuizRound
        state = json.loads(db.session.get(QuizRound, r['id']).state_json)
        rng = __import__('random').Random(3)
        assert state['still'] not in {stills.pick(state['tmdb_id'], rng) for _ in range(20)}
        assert state['tmdb_id'] in stills.films()
        db.session.add(StillOut(tmdb_id=state['tmdb_id'], still=stills.pick(state['tmdb_id'], rng)))
        db.session.commit()
        assert state['tmdb_id'] not in stills.films()                                     # none of the film's are left
    assert say(r['id'], out=False).json['not_this'] == {'out': False}
    with app.app_context():
        assert stills.pick(state['tmdb_id'], rng) == state['still']


def test_a_round_from_before_stills_had_names(club, monkeypatch):
    import stills
    seen = []
    monkeypatch.setattr(stills, 'picture', lambda path: seen.append(path) or make_jpeg())
    from app import app
    with app.app_context():
        assert stills.crop({'path': '/old.jpg', 'spare': ['/b.jpg'], 'focus': [.5, .5]}, 2) and seen[0] == '/old.jpg'
        monkeypatch.setattr(stills, 'picture', lambda path: None)
        assert stills.crop({'path': None, 'spare': [], 'focus': [.5, .5]}, 2) is None      # cleared since (tmdb_terms.py)


def test_an_emoji_round(club):
    from app import app, db, EmojiPlot, Group, Movie
    with app.app_context():
        db.session.get(Group, club['G']).quizzes_json = json.dumps({'emoji': True})
        db.session.add_all([EmojiPlot(key=f'tmdb:{m.tmdb_id}', emojis='🕵️🗼😵‍💫') for m in Movie.query if m.tmdb_id])
        db.session.commit()
    r = play(club, 'emoji').json
    assert r['emojis'] == '🕵️🗼😵‍💫' and len(r['options']) == 4 and 'answer' not in r and 'film' not in r
    from app import QuizRound
    with app.app_context():
        right = json.loads(db.session.get(QuizRound, r['id']).state_json)['answer']
    r = answer(club, r['id'], right).json
    assert r['done'] and r['last'] == {'right': True, 'paid': 1} and r['film']['title']


def test_reviews_from_tmdb_alone_two_lines_a_review(club, monkeypatch):
    """No club reviews needed: two good lines from each of two TMDB reviews
    make a round; a film whose reviews give too little is passed over (and
    remembered, so it isn't looked up again); critic-reviewed films come first."""
    import quizzes
    from app import app, db, LetterboxdEntry, Movie
    with app.app_context():
        LetterboxdEntry.query.delete()
        Movie.query.filter_by(tmdb_id=426).one().ratings_json = json.dumps([{'source': 'Metacritic', 'value': '100/100'}])
        db.session.commit()
    good = ['A slow burn that rewards patience every single minute of the way. The ending lands like a punch to the chest.',
            'Gorgeous photography from start to finish, honestly a feast. I could not look away for a second of it.']
    asked = []

    def reviews(tid):
        asked.append(tid)
        return [] if len(asked) == 1 else good                                      # the first film has none
    monkeypatch.setattr(quizzes, '_tmdb_reviews', reviews)
    monkeypatch.setattr(quizzes, '_too_few', set())
    r = play(club, 'reviews').json
    assert r.get('step') == 1 and len(asked) == 2, r
    assert quizzes._too_few == {asked[0]}                                                # the dead end, remembered


def test_the_static_rule_never_swallows_the_api():
    """nginx: a regex location beats the /api/ prefix, so the static-files rule
    must not match /api/ — or the backend's images (Guess the still) 404."""
    import re
    from pathlib import Path
    conf = (Path(__file__).resolve().parents[2] / 'frontend' / 'nginx.conf').read_text()
    pattern = re.search(r'location ~\*\s+(\S+)\s*\{\s*expires 30d;', conf).group(1)
    static = re.compile(pattern, re.I)
    assert static.search('/assets/index-abc123.js') and static.search('/icon-192.png')
    assert not static.search('/api/quizzes/still/12/abcdef0123456789-1.jpg')


def test_play_again_brings_a_different_film(club, monkeypatch):
    """The club's reviewed film (VERTIGO) comes first — once. Play again and
    it's another film each time; only when every film's been had lately does one repeat."""
    import quizzes
    good = ['A slow burn that rewards patience every single minute of the way. The ending lands like a punch to the chest.',
            'Gorgeous photography from start to finish, honestly a feast. I could not look away for a second of it.']
    monkeypatch.setattr(quizzes, '_tmdb_reviews', lambda tid: good)
    monkeypatch.setattr(quizzes, '_too_few', set())
    seen = []
    for _ in range(6):
        r = play(club, 'reviews').json
        r = answer(club, r['id'], 0).json                                            # any answer ends the round
        seen.append(r['film']['title'])
    assert seen[0] == 'Vertigo' and len(set(seen)) == 6                       # six rounds, six films
    films = [type('F', (), {'key': k})() for k in 'ab']
    assert [f.key for f in quizzes._fresh(films, {'a'})] == ['b']
    assert [f.key for f in quizzes._fresh(films, {'a', 'b'})] == ['a', 'b']          # had them all: a repeat beats nothing


def test_a_still_that_wont_load_makes_way_for_another(club, monkeypatch):
    """E18: another still of the film, then another film; and none of it is ever a server error."""
    import stills
    at_tmdb(monkeypatch, lambda path: path.endswith('-1.jpg'))
    r = play(club, 'still').json
    assert client().get(r['image']).status_code == 200                          # whichever came first, that one's up
    stills._pictures.clear()                                                    # a restart, and that one's gone too by now
    with monkeypatch.context() as m:
        m.setattr(stills, 'picture', lambda path: None)
        assert client().get(r['image']).status_code == 404

    from app import app, db, QuizRound
    odd = lambda path: int(path[1:].split('-')[0]) % 2
    asked = at_tmdb(monkeypatch, lambda path: not odd(path))                    # one film in two has none that load
    made = []
    for _ in range(12):
        with app.app_context():
            QuizRound.query.delete()
            db.session.commit()
        r = play(club, 'still')
        assert r.status_code in (200, 400)                                      # (four films tried, all of them without: rare)
        made += [client().get(r.json['image']).status_code] if r.status_code == 200 else []
    assert set(made) == {200} and len(made) > 5
    assert any(odd('/' + url.rsplit('/', 1)[1]) for url in asked)               # some were tried, and passed over


def test_a_still_that_stops_loading_partway_is_another_of_the_same_film(club, monkeypatch):
    first = at_tmdb(monkeypatch, each=3)
    r = play(club, 'still').json
    asked = at_tmdb(monkeypatch, lambda path: not first[0].endswith(path), each=3)
    assert client().get(r['image']).status_code == 200
    assert asked[0] == first[0] and asked[1] != first[0] and asked[1].rsplit('-', 1)[0] == first[0].rsplit('-', 1)[0]


def test_a_clue_has_no_markdown_left(club):
    import quizzes
    plain = quizzes._plain
    assert plain('# Verdict\n**A _quiet_ marvel**, [as they say](https://x.test/a)') == 'Verdict\nA quiet marvel, as they say'
    assert plain('> It is ***so*** good &amp; <em>long</em>') == 'It is so good & long'
    assert plain('5 * 3 stars, snake_case_word and a lone * star') == '5 * 3 stars, snake_case_word and a lone * star'
    text = '**Nothing prepares you** for how *gentle* the last half hour is.'
    assert quizzes.clue(text, lambda s: False) == 'Nothing prepares you for how gentle the last half hour is.'
