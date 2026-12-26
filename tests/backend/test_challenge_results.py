"""A decided challenge, question by question (challenge_results.py): what was asked, its picture, the right answer and what
everyone said, for its page and for the card in the club's channel."""
import json

import pytest

from helpers import client
from test_challenges import act, make, play, truth

TMDB = 'https://image.tmdb.org/t/p/'


def results(c, cid, who='Di'):
    return client(c[who]).get(f'/api/challenges/{cid}').json['results']


@pytest.fixture
def facts(club):
    """Heat with a poster and two actors, one without a photo; Alien with a poster too."""
    from app import app, db, FilmFacts, Movie, _utcnow_naive
    with app.app_context():
        films = []
        for t in ('HEAT', 'ALIEN'):
            m = Movie.query.filter_by(title=t).first() or Movie(title=t)
            m.tmdb_id, m.poster_url = m.tmdb_id or 990000 + len(films), f'{TMDB}w500/{t.lower()}.jpg'
            db.session.add(m)
            films.append(m)
        db.session.add(FilmFacts(tmdb_id=films[0].tmdb_id, cast_names='', asked_at=_utcnow_naive(), tries=1, directors_json='[]',
                                 cast_json='[[1, "Ada Reel", "/ada.jpg", "Sue"], [2, "Bob Foley", null, "Al"]]'))
        db.session.commit()
        return {'heat': films[0].id, 'alien': films[1].id, 'heat_tmdb': films[0].tmdb_id}


def asked(kind, options, answer, **more):
    return {'kind': kind, 'prompt': 'Which?', 'options': options, 'answer': answer, 'shape': None, 'ref': f'{kind}:{answer}', 'movie_id': None,
            'tmdb_id': None, 'difficulty': 'medium', 'show': None, **more}


@pytest.fixture
def trivia_of(club, monkeypatch):
    """A decided trivia challenge between Ana, who gets them all right, and Bo, who doesn't, that asked just these."""
    def of(*made):
        import trivia
        from app import app, db, Group
        with app.app_context():
            db.session.get(Group, club['G']).trivia_enabled = True
            db.session.commit()
        left = list(made)
        monkeypatch.setattr(trivia, 'make_question', lambda *a, **kw: left.pop(0) if left else None)
        cid = make(club, kind='trivia', questions=len(made), opponents=[club['Bo']]).json['id']
        act(club, 'Bo', cid, 'respond', accept=True)
        play(club, 'Ana', cid, [True] * len(made))
        play(club, 'Bo', cid, [False] * len(made))
        return cid
    return of


def test_each_kind_shows_its_own_picture(club, facts, trivia_of):
    heat, alien, ada = f"film:{facts['heat']}", f"film:{facts['alien']}", f"person:1:{facts['heat_tmdb']}"
    cid = trivia_of(
        asked('poster', ['Heat', 'Alien'], 1, movie_id=facts['heat'], show={'beside': [heat, alien]}),              # the right one's poster
        asked('order', ['Heat', 'Alien'], 1, shape='order', show={'beside': [heat, alien]}),                         # the one that comes first
        asked('face', ['Ada Reel', 'Bob Foley'], 0, movie_id=facts['heat'], show={'above': [ada]}),
        asked('role', ['Bob Foley', 'Ada Reel'], 1, movie_id=facts['heat'], show={'above': [heat], 'after': [ada]}),
        asked('director', ['Dee Rector', 'Cy Lens'], 0, movie_id=facts['heat']))
    [game] = results(club, cid)
    qs = game['questions']
    assert [q['picture']['poster_url'] for q in qs] == [f'{TMDB}w500/alien.jpg'] * 2 + [f'{TMDB}w185/ada.jpg'] * 2 + [f'{TMDB}w500/heat.jpg']
    assert [q['what'] for q in qs] == ['Pick the poster', 'Put in order', 'Who’s in the photo', 'Who plays them', 'Who directed it']
    assert [q['answer'] for q in qs] == ['Alien', 'Alien, Heat', 'Ada Reel', 'Ada Reel', 'Dee Rector']
    ana, bo = str(club['Ana']), str(club['Bo'])
    assert all(q['answers'][ana]['right'] and q['answers'][ana]['said'] is None for q in qs)
    assert [q['answers'][bo]['said'] for q in qs] == ['Heat', 'Heat, Alien', 'Bob Foley', 'Bob Foley', 'Cy Lens']


def test_what_is_missing_is_left_out(club, facts, trivia_of):
    """A film since deleted, a photo TMDB took back, and a question from before there were kinds of picture."""
    old = {k: v for k, v in asked('year', ['1994', '1995'], 1).items() if k not in ('shape', 'show', 'difficulty')}
    cid = trivia_of(asked('face', ['Bob Foley', 'Ada Reel'], 0, show={'above': [f"person:2:{facts['heat_tmdb']}"]}),
                    asked('director', ['Dee Rector', 'Cy Lens'], 0, movie_id=987654), old)
    qs = results(club, cid)[0]['questions']
    assert [q['picture'] for q in qs] == [{'title': t, 'poster_url': None} for t in ('Bob Foley', 'Dee Rector', '1995')]
    assert qs[2]['what'] is None and qs[2]['answer'] == '1995'


def test_higher_or_lower_says_against_which_film(club):
    cid = make(club, kind='higher_lower', opponents=[club['Bo']]).json['id']
    act(club, 'Bo', cid, 'respond', accept=True)
    good = truth(cid, 0, 0)
    play(club, 'Ana', cid, [True, False])
    play(club, 'Bo', cid, [False])
    first, second = results(club, cid)[0]['questions']
    from app import app, db, Challenge
    with app.app_context():
        before, film = json.loads(db.session.get(Challenge, cid).state_json)['chains']['0'][:2]
    assert first['prompt'] == f"{film['title']}: before or after {before['title']} ({before['year']})?" and first['answer'] == f"{good.title()}, {film['year']}"
    assert first['answers'][str(club['Bo'])]['said'] == {'before': 'After', 'after': 'Before'}[good] and str(club['Bo']) not in second['answers']


def test_only_its_own_page_carries_them(club, trivia_of):
    cid = trivia_of(asked('director', ['Dee Rector', 'Cy Lens'], 0))
    [listed] = [c for c in client(club['Ana']).get(f"/api/challenges?group_id={club['G']}").json['challenges'] if c['id'] == cid]
    assert listed['status'] == 'done' and 'results' not in listed and results(club, cid)
    open_ = make(club).json['id']
    assert 'results' not in client(club['Ana']).get(f'/api/challenges/{open_}').json              # nothing about an open one


def test_the_channel_gets_names_only_from_those_who_allow_it(club, facts, trivia_of, monkeypatch):
    """And nobody's wrong answers."""
    import app as site
    from app import app, db, Challenge, User, set_share_pref
    import challenges
    monkeypatch.setattr(site, 'on_discord', lambda user, group_id: True)
    cid = trivia_of(asked('director', ['Dee Rector', 'Cy Lens'], 0, movie_id=facts['heat']))

    def card(asked=True):
        with app.app_context():
            return challenges.post_payload(db.session.get(Challenge, cid), theirs=False, asked=asked)
    [game] = card()['results']
    assert game['winners'] == ['Ana'] and game['questions'][0]['right'] == ['Ana'] and 'Cy Lens' not in json.dumps(card())
    assert 'results' not in card(asked=False)
    with app.app_context():
        set_share_pref(db.session.get(User, club['Ana']), 'challenge', 'never')
        db.session.commit()
    [game] = card()['results']
    assert game['winners'] == [None] and game['questions'][0]['right'] == [None] and 'Ana' not in json.dumps(card())


def test_something_to_send_for_whoever_played(club, trivia_of):
    cid = trivia_of(asked('director', ['Dee Rector', 'Cy Lens'], 0), asked('year', ['1995', '1996'], 0))
    ana, bo, di = (client(club[who]).get(f'/api/challenges/{cid}').json.get('send') for who in ('Ana', 'Bo', 'Di'))
    assert ana['marks'] == '🎟️🎟️' and ana['said'].startswith('Won it, ') and bo['marks'] == '🍅🍅' and bo['said'].startswith('Lost it, 0 to ') and di is None
    assert not any(w in str((ana, bo)) for w in ('Dee', '1995', "'Ana", "'Bo"))
