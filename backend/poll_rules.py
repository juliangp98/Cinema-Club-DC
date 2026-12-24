"""How a poll's picks become points: every scoring mode and its settings, in
one place (the site, the bot, kernels and drafts all score by this).

  none        just for fun, nothing scored
  single      one pick, worth `points[0]` when it's right
  ranked      up to three picks; a right one is worth points[its place]
  tiers       "Confidence, basic": one pick called a Hunch, Likely or a Lock, worth
              points[tier]; `locks` is how many Locks each member gets (None: no limit)
  confidence  "Confidence, advanced": one pick with 1–10 staked on it; a right one is
              worth the stake

`wrong` (every scored mode): a question you missed costs what your pick was
worth (ranked: your first choice), instead of nothing.

Poll.rules_json holds a poll's settings; one from before there were any keeps
its mode's defaults, which are the rules it was made with."""
import json

MODES = ('none', 'single', 'ranked', 'confidence', 'tiers')
TIERS = ('Hunch', 'Likely', 'Lock')
LOCK = len(TIERS)                     # a tier is kept as 1, 2 or 3 in PollVote.confidence
RANKED_PICKS = 3
MAX_POINTS = 10                       # points are kernels, so one question can't be worth a year of going out
MAX_LOCKS = 40

DEFAULTS = {
    'none': {},
    'single': {'points': [1], 'wrong': False},
    'ranked': {'points': [3, 2, 1], 'wrong': False},
    'confidence': {'wrong': True},
    'tiers': {'points': [1, 2, 4], 'locks': 5, 'wrong': False},
}


def _whole(value, low, high):
    """A whole number in range, or None ("4" counts, True and 2.5 don't)."""
    if isinstance(value, bool):
        return None
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    return n if n == float(value) and low <= n <= high else None


def clean(mode, given=None):
    """`given` settings made valid for `mode`; anything missing or odd is the default."""
    rules = json.loads(json.dumps(DEFAULTS.get(mode, {})))
    given = given if isinstance(given, dict) else {}
    if 'points' in rules and isinstance(given.get('points'), list):
        for i in range(len(rules['points'])):
            n = _whole(given['points'][i], 0, MAX_POINTS) if i < len(given['points']) else None
            if n is not None:
                rules['points'][i] = n
    if 'locks' in rules and 'locks' in given:
        rules['locks'] = None if given['locks'] in (None, '') else (_whole(given['locks'], 0, MAX_LOCKS)
                                                                    if _whole(given['locks'], 0, MAX_LOCKS) is not None
                                                                    else rules['locks'])
    if 'wrong' in rules and isinstance(given.get('wrong'), bool):
        rules['wrong'] = given['wrong']
    return rules


def of(poll):
    """A poll's settings."""
    return parse(poll.scoring_mode, poll.rules_json)


def parse(mode, rules_json):
    try:
        given = json.loads(rules_json) if rules_json else None
    except ValueError:
        given = None
    return clean(mode, given)


def worth(mode, rules, vote):
    """What one pick is worth if it's right."""
    if mode == 'confidence':
        return vote.confidence or 1
    points = rules.get('points') or [0]
    place = {'ranked': vote.rank, 'tiers': vote.confidence}.get(mode) or 1
    return points[min(max(place, 1), len(points)) - 1]


def earned(mode, rules, votes, correct_option_id):
    """Points (kernels) one member's picks in one question earned: None if it
    has no answer yet, or they didn't pick."""
    if not correct_option_id or not votes:
        return None
    if mode == 'none':
        return 0
    hit = next((v for v in votes if v.option_id == correct_option_id), None)
    if hit:
        return worth(mode, rules, hit)
    return -max(worth(mode, rules, v) for v in votes) if rules.get('wrong') else 0



def describe(mode, rules):
    """The rules in a sentence or two (the bot shows it; the site's words are in pollRules.js)."""
    if mode == 'none':
        return 'Just a vote, nothing scored.'
    p = rules.get('points') or []
    right = {'single': lambda: f'A right pick earns {p[0]} 🍿.',
             'ranked': lambda: f'A right 1st, 2nd or 3rd choice earns {p[0]}, {p[1]} or {p[2]} 🍿.',
             'confidence': lambda: 'Stake 1 to 10 🍿 on each pick; a right one earns them.',
             'tiers': lambda: f'Call each pick a Hunch ({p[0]} 🍿), Likely ({p[1]}) or a Lock ({p[2]}).' + (
                 '' if rules['locks'] is None else ' No Locks in this one.' if not rules['locks']
                 else f" {rules['locks']} Lock{'' if rules['locks'] == 1 else 's'} each.")}[mode]()
    lost = {'single': 'the same', 'ranked': 'what your 1st choice earns', 'confidence': 'what you staked', 'tiers': 'what you called it for'}[mode]
    return f"{right} A wrong pick costs {lost if rules.get('wrong') else 'nothing'}."
