"""How picks become points in every scoring mode, with every setting; Locks."""
import threading
import types

import pytest

import test_polls_voting as voting
from helpers import client
from test_polls_voting import FEST, ballot, discord_vote

club = voting.club


def pick(option, confidence=1, rank=1):
    return types.SimpleNamespace(option_id=option, confidence=confidence, rank=rank)


@pytest.mark.parametrize('mode, given, votes, points', [
    ('none', {}, [pick(7)], 0),
    ('single', {}, [pick(7)], 1), ('single', {'points': [5]}, [pick(7)], 5),
    ('single', {}, [pick(8)], 0), ('single', {'points': [5], 'wrong': True}, [pick(8)], -5),
    ('ranked', {}, [pick(8), pick(7, rank=2)], 2), ('ranked', {'points': [6, 4, 1]}, [pick(7, rank=3)], 1),
    ('ranked', {'wrong': True}, [pick(8), pick(9, rank=2)], -3),
    ('confidence', {}, [pick(7, 9)], 9), ('confidence', {}, [pick(8, 9)], -9), ('confidence', {'wrong': False}, [pick(8, 9)], 0),
    ('tiers', {}, [pick(7, 1)], 1), ('tiers', {}, [pick(7, 2)], 2), ('tiers', {}, [pick(7, 3)], 4),
    ('tiers', {}, [pick(8, 3)], 0), ('tiers', {'wrong': True}, [pick(8, 3)], -4)])
def test_what_a_pick_earns(mode, given, votes, points):
    import poll_rules
    assert poll_rules.earned(mode, poll_rules.clean(mode, given), votes, 7) == points


def test_odd_settings_fall_back_to_the_defaults():
    import poll_rules
    clean = poll_rules.clean
    assert clean('tiers', {'points': [2, 'x', 99], 'locks': -1, 'wrong': 'yes', 'junk': 1}) == {'points': [2, 2, 4], 'locks': 5, 'wrong': False}
    assert clean('tiers', {'locks': None})['locks'] is None and clean('tiers', {'locks': 0})['locks'] == 0
    assert clean('confidence') == {'wrong': True} and clean('none', {'wrong': True}) == {}
    assert poll_rules.parse('single', 'not json') == {'points': [1], 'wrong': False}


@pytest.mark.parametrize('mode, given, words', [
    ('none', {}, 'Just a vote, nothing scored.'), ('single', {}, 'A right pick earns 1 \U0001f37f. A wrong pick costs nothing.'),
    ('tiers', {'locks': 1, 'wrong': True}, 'Call each pick a Hunch (1 \U0001f37f), Likely (2) or a Lock (4). 1 Lock each. A wrong pick costs what you called it for.'),
    ('confidence', {}, 'Stake 1 to 10 \U0001f37f on each pick; a right one earns them. A wrong pick costs what you staked.')])
def test_the_rules_in_a_sentence(mode, given, words):
    import poll_rules
    assert poll_rules.describe(mode, poll_rules.clean(mode, given)) == words


@pytest.fixture
def night(club):
    """A Hunch / Likely / Lock ballot with one Lock each."""
    r = client(club['ana']).post(f"/api/groups/{club['group']}/polls", json={**FEST, 'scoring_mode': 'tiers', 'rules': {'locks': 1}}).json
    bp, bd = r['categories']
    return {**club, 'poll': r['id'], 'made': r, 'bp': bp['id'], 'bd': bd['id'], 'bps': [o['id'] for o in bp['options']], 'bds': [o['id'] for o in bd['options']]}


def vote(c, cat, opt, conf):
    return client(c['cy']).post(f"/api/polls/{c['poll']}/vote", json={'votes': [{'category_id': cat, 'option_id': opt, 'confidence': conf}]})


def test_locks_run_out_on_the_site_and_in_discord(night):
    assert night['made']['rules'] == {'points': [1, 2, 4], 'locks': 1, 'wrong': False}
    assert vote(night, night['bp'], night['bps'][0], 3).status_code == 200
    r = vote(night, night['bd'], night['bds'][0], 3)
    assert r.status_code == 409 and r.json == {'error': "That's more than your 1 Lock. Change one to Likely first.", 'code': 'locks'}
    assert vote(night, night['bp'], night['bps'][1], 3).status_code == 200      # the same Lock, on another nominee
    assert vote(night, night['bp'], night['bps'][1], 2).status_code == 200 and vote(night, night['bd'], night['bds'][0], 3).status_code == 200
    for cat, opt, status in ((night['bp'], night['bps'][0], 200), (night['bd'], night['bds'][0], 409)):
        r = discord_vote(night, night['poll'], votes=[{'category_id': cat, 'option_id': opt, 'confidence': 3}])
        assert r.status_code == status
    assert r.json['error'] == 'too_many_locks' and r.json['message'].startswith("That's more") and r.json['poll']['locks_used'] == 1
    assert ballot(night, night['poll']).json['poll']['how'].startswith('Call each pick a Hunch')


def test_a_refused_lock_changes_nothing_and_two_saves_at_once_cant_beat_the_limit(night):
    assert vote(night, night['bp'], night['bps'][0], 3).status_code == 200 and vote(night, night['bd'], night['bds'][1], 2).status_code == 200
    mine = lambda: {c['id']: (c['user_vote']['option_id'], c['user_vote']['confidence'])
                    for c in client(night['cy']).get(f"/api/polls/{night['poll']}").json['categories'] if c['user_vote']}
    before = mine()
    assert vote(night, night['bd'], night['bds'][0], 3).status_code == 409 and mine() == before
    assert vote(night, night['bp'], night['bps'][0], 1).status_code == 200                  # the Lock is free: two tabs go for it
    at_once = [threading.Thread(target=vote, args=(night, *pick)) for pick in ((night['bp'], night['bps'][1], 3), (night['bd'], night['bds'][0], 3))]
    [t.start() for t in at_once]
    [t.join() for t in at_once]
    assert sum(conf == 3 for _, conf in mine().values()) <= 1 and len(mine()) == 2


def test_the_rules_can_change_until_someone_picks(night):
    c, url = client(night['ana']), f"/api/polls/{night['poll']}"
    assert c.put(url, json={'rules': {'points': [1, 3, 6], 'locks': None, 'wrong': True}}).status_code == 200
    vote(night, night['bp'], night['bps'][0], 3)
    assert c.get(url).json['rules'] == {'points': [1, 3, 6], 'locks': None, 'wrong': True}
    assert c.put(url, json={'rules': {'wrong': False}}).json['code'] == 'has_votes'
    assert c.put(url, json={'title': 'Still editable', 'rules': {'points': [1, 3, 6], 'locks': None, 'wrong': True}}).status_code == 200
    c.post(f"/api/polls/{night['poll']}/score", json={'winners': {str(night['bp']): night['bps'][1]}})
    assert client(night['cy']).get('/api/kernels').json['polls'] == -6
