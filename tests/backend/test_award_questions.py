"""One question of the day after an awards night (award_questions.py), from the club's own finished ballot."""
import json
from datetime import timedelta

import pytest

from test_trivia import answer, club, today, turn_on      # noqa: F401 (club is a fixture)

FILMS = ['Slow Harbor', 'Night Ferry', 'Two Left Feet', 'The Long Pier', 'Low Tide']


@pytest.fixture
def ballot(club):
    """ballot(title=…, days=…, …): a finalized ballot of the club's with one category, Best Picture. Night Ferry won; one of three voters
    had it, and the other two had Low Tide."""
    from app import app, db, Group, Poll, PollCategory, PollOption, PollVote, User, _utcnow_naive
    turn_on(club)

    def make(title='Golden Globes 2027', days=0, pictures=True, voters=3, **more):
        with app.app_context():
            poll = Poll(**{**dict(group_id=club['G'], created_by=club['Ana'], title=title, poll_type='prediction', scoring_mode='single', status='scored',
                                  scored_at=_utcnow_naive() - timedelta(days=days)), **more})
            cat = PollCategory(poll=poll, title='Best Picture', options=[
                PollOption(text=t, extra_data=json.dumps({'poster_url': f'https://image.tmdb.org/t/p/w342/{n}.jpg'}) if pictures else None) for n, t in enumerate(FILMS)])
            db.session.add_all([poll, cat])
            db.session.flush()
            at = {o.text: o.id for o in cat.options}
            cat.correct_option_id = at['Night Ferry']
            for n in range(voters):
                u = User(name=f'Voter {n}', email=f'voter{n}-{poll.id}@awards.test', is_active=True)
                db.session.add(u)
                db.session.flush()
                db.session.add(PollVote(category_id=cat.id, user_id=u.id, option_id=at['Low Tide' if n else 'Night Ferry']))
            db.session.commit()
            return poll.id
    return make


def asked(c, days=0):
    """The question of the day, that many days from now."""
    import trivia
    from app import app, db, Group
    with app.app_context():
        q = trivia.question_for(db.session.get(Group, c['G']), trivia.today() + timedelta(days=days))
        return q and {'id': q.id, 'kind': q.kind, 'ref': q.ref, **{k: trivia.made_of(q)[k] for k in ('prompt', 'options', 'answer', 'difficulty', 'show')}}


def test_the_day_after_and_only_once(club, ballot):
    poll = ballot()
    q = asked(club)
    assert (q['kind'], q['ref'], q['prompt']) == ('awards', f'poll:{poll}', 'Golden Globes 2027, Best Picture: which of these won?')
    assert q['options'][q['answer']] == 'Night Ferry' and len(q['options']) == 4 and 'Low Tide' in q['options']       # what most of them picked
    assert q['difficulty'] == 'medium'                                                                       # one in three
    assert [asked(club, days=n)['kind'] == 'awards' for n in (1, 2, 3)] == [False] * 3


def test_whats_said_before_and_after(club, ballot):
    ballot()
    q = today(club)['question']
    assert q['what'] == 'Awards night' and len(q['beside']) == 4 and 'ballot' not in json.dumps(q) and 'more' not in q
    r = answer(club, 'Bo', q, q['options'].index('Night Ferry')).json
    assert r['mine']['correct'] and r['more'] == '1 of the 3 of you who picked had it.'


@pytest.mark.parametrize('voters, more, level', [(0, None, 'medium'), (2, None, 'medium'), (7, '1 of the 7 of you who picked had it.', 'hard')])
def test_as_hard_as_the_club_found_it(club, ballot, voters, more, level):
    ballot(voters=voters)
    q = asked(club)
    assert (q['difficulty'], (q['show'] or {}).get('more')) == (level, more)


def test_none_of_these(club, ballot):
    """Still open, an opinion poll, about something else, or a while ago."""
    ballot(status='closed')
    ballot(scoring_mode='none')
    ballot(title='Which film next?')
    ballot(days=5)
    q = asked(club)
    assert not q or q['kind'] != 'awards'


def test_without_pictures_its_asked_in_words(club, ballot):
    from app import app, db, Poll
    poll = ballot(pictures=False)
    q = today(club)['question']
    assert q['kind'] == 'awards' and 'beside' not in q
    with app.app_context():                                                    # and it outlives its ballot
        db.session.delete(db.session.get(Poll, poll))
        db.session.commit()
    assert answer(club, 'Bo', q, 0).json['right'] == 'Night Ferry'


def test_a_ballot_thats_gone_takes_only_its_pictures(club, ballot):
    from app import app, db, Poll
    poll = ballot()
    assert 'beside' in today(club)['question']
    with app.app_context():
        db.session.delete(db.session.get(Poll, poll))
        db.session.commit()
    q = today(club)['question']
    assert 'beside' not in q and answer(club, 'Bo', q, 0).json['right'] == 'Night Ferry'
