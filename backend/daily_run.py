"""Higher or lower as a daily puzzle (daily.py): one run, the same films for everybody, each question by something else. A
miss ends it, and ten in a row is all of it."""
import quizzes

LABEL = 'Higher or lower, the daily run'
BLURB = 'Each question goes by something else, and a miss ends it. How far do you get?'
LENGTH = 11                         # films, so ten questions


def make(day, rng, avoid):
    import visitors
    for mode in ('mixed', ''):                                 # (years alone, until the films' numbers are in)
        chain = quizzes.hl_run(visitors.Everyone, rng, mode, frozenset(avoid), n=LENGTH)
        if chain and len(chain) == LENGTH:
            return {'mode': mode, 'chain': chain}
    return None


def about(state):
    return [state['chain'][0]['key']]


def begin(now):
    return {'at': 2, 'right': 0, 'over': False}


def catch_up(state, mine, now):
    return mine['over']


def act(state, mine, move, now):
    """{choice: 'before' | 'after'}."""
    choice = move.get('choice')
    if err := quizzes.refuse('higher_lower', choice):
        return err, False
    right = quizzes._hl_right(state['chain'][:mine['at']], choice)
    mine['right'] += right
    mine['last'] = right
    mine['over'] = not right or mine['at'] == len(state['chain'])
    mine['at'] += not mine['over']
    return None, mine['over']


def view(state, mine, over, now):
    return {**quizzes._hl_view({'mode': state['mode'], 'chain': state['chain'][:mine['at']]}, over), 'right': mine['right'], 'of': LENGTH - 1,
            'last': {'right': mine['last'], 'paid': 0} if 'last' in mine else None}


def picture(state, mine):
    """The two films it's on: 'a' and how far."""
    return f"a{mine['at']}"


def drawn(state, code):
    two = state['chain'][:int(code[1:])][-2:]
    return [f['poster_url'] for f in two], False, [f['title'] for f in two]


def kernels(state, mine):
    return (mine['right'] + 1) // 2


def score(state, mine):
    return mine['right']


def said(state, mine):
    n = mine['right']
    return 'got all ten in a row' if n == LENGTH - 1 else f'got {n} in a row' if n else 'missed the first one'
