"""How a result reads when somebody sends it to a friend, or the bot posts it: which game, a line of emoji for how it went, a few
words, and where to play. One for every puzzle, quiz game, question, challenge, tournament, bingo card and scored poll.

It's their own to send, so it's only about them: never an answer (the friend may be playing the same one), and never anybody
else's name. The site puts it together with the link and shares or copies it (frontend/src/ui/ShareResult.jsx); the bot has the
emoji on the card "Post it" puts up. The marks are here and nowhere else.
"""
HIT, MISS, DARK, FREE = '🎟️', '🍅', '🌑', '⭐'
FLOORS = ('🎟️', '🪑', '📽️', '🔦', '💎')           # Deep cuts: the Lobby, the Balcony, the Projection booth, the Basement, the vault
REEL, LINK, FILM, BULB, LOOK, WON, NEAREST, OVER = '🎞️', '🔗', '🎬', '💡', '🔍', '🏆', '🎯', '💥'
MOST = 12                        # of a run
PICKS = 30                       # of a poll's, in rows of ten: more than an awards night has


def _send(title, marks, said, path):
    return {'title': title, 'marks': marks, 'said': said[:1].upper() + said[1:], 'path': path}


def _day(day):
    return f'{day:%b} {day.day}'


def _rows(cells, n=3):
    return '\n'.join(''.join(cells[at:at + n]) for at in range(0, len(cells), n))


def _of(right, total):
    """So many right of so many; in proportion, when that's too many to show."""
    if total > PICKS:
        right, total = max(round(10 * right / total), 1 if right else 0), 10
    return _rows([HIT] * right + [MISS] * (total - right), 10)


# ─── The puzzles ──────────────────────────────────────────────────────────────

def _deep_cuts(state, mine):
    import deep_cuts
    return ''.join(MISS if x['film'] is None else FLOORS[deep_cuts.floor(state['prompts'][n]['films'][x['film']]['votes'])] for n, x in enumerate(mine['log']))


def _four_reels(state, mine):
    went, found, missed = mine.get('went') or '', len(mine['found']), mine['missed']
    if len(went) != found + missed:                          # begun before the order was kept
        went = 'y' * found + 'n' * missed
    return ''.join(REEL if c == 'y' else MISS for c in went)


def _run(state, mine):
    return HIT * mine['right'] + MISS * (not mine['last'])


def _grid(state, mine):
    return _rows([DARK if c is None else HIT for c in mine['cells']])


def _connect(state, mine):
    import connect
    there = connect._done(state, mine)
    return FILM + LINK * min((len(mine['chain']) + 1) // 2, MOST) + (FILM if there else DARK)


def _marquee(state, mine):
    import marquee
    out = min(mine['out'], marquee.BULBS)
    return BULB * (marquee.BULBS - out) + DARK * out


def _timeline(state, mine):
    return ''.join(MISS if n in mine['missed'] else HIT for n in range(1, len(state['films'])))


PUZZLES = {'deep_cuts': _deep_cuts, 'four_reels': _four_reels, 'run': _run, 'grid': _grid, 'connect': _connect, 'marquee': _marquee, 'timeline': _timeline}


PAGES = {'run': 'ten-in-a-row'}     # where one's page isn't called what it is (Puzzles.jsx, PUZZLE_PAGES)


def puzzle(kind, label, state, mine, said, day=None):
    """`day`: the day's, the same for everybody. Any other is by itself."""
    return _send(f'{label}, {_day(day)}' if day else label, PUZZLES[kind](state, mine), said,
                 '/play/puzzles' if day else f"/play/puzzles/{PAGES.get(kind, kind.replace('_', '-'))}")


# ─── The quiz games and trivia ────────────────────────────────────────────────

def quiz(kind, label, state, score, how=None, steps=1):
    """A finished round (quizzes.as_dict, visitors.as_dict). `how`: which way it was played, in words."""
    right, title = bool((state.get('last') or {}).get('right')), f'{label}, {how[:1].lower()}{how[1:]}' if how else label
    if kind == 'higher_lower':
        return _send(title, HIT * min(score, MOST) + MISS * (not right), f'{score} in a row' if score else 'out on the first one', '/play/games/higher-lower')
    looks = state.get('step', 1) if steps > 1 else 1
    said = 'missed it' if not right else 'got it' if steps == 1 else 'got it at the first look' if looks == 1 else f'got it with {looks} looks'
    return _send(title, LOOK * (looks - 1) + (HIT if right else MISS), said, '/play/games')


def question(correct, level=None, day=None):
    """A question of trivia, or the question of the day."""
    hard = {'easy': 'an easy one', 'medium': 'a medium one', 'hard': 'a hard one'}.get(level)
    return _send(f'Question of the day, {_day(day)}' if day else 'Trivia', HIT if correct else MISS,
                 ('got it' if correct else 'missed it') + (f', {hard}' if hard else ''), '/play/trivia')


# ─── The club's: challenges, tournaments, Closest, bingo, polls ───────────────

def challenge(game, rounds, uid, won, score, others):
    """`rounds`: challenge_results.of's. `won`: True, False or None (a tie). `score`, `others`: theirs and everybody else's."""
    lines = [''.join(HIT if q['answers'][str(uid)]['right'] else MISS for q in rd['questions'] if str(uid) in q['answers']) for rd in rounds]
    end = f', {score} to {others[0]}' if len(others) == 1 else f' against {len(others)} others' if others else ''
    return _send(f'Challenge, {game}', '\n'.join(filter(None, lines)), ('tied it' if won is None else 'won it' if won else 'lost it') + end, '/play/challenges')


NTH = {1: '1st', 2: '2nd', 3: '3rd'}


def tournament(place, players, matches):
    """`matches`: whether they won each of theirs, in order."""
    said = f'won the whole thing, {players} players' if place == 1 else f'came {NTH[place]} of {players}' if place in NTH else f'won {sum(matches)} of {len(matches)} matches'
    return _send('Tournament', WON * (place == 1) + ''.join(HIT if m else MISS for m in matches), said, '/play/challenges')


def closest(film, made, guess, won, players):
    off = round(100 * abs(guess - made) / made) if made else 0
    how = 'right on it' if guess == made else f"{off or 'less than 1'}% {'over' if guess > made else 'under'}"
    said = f"{how}, closest of {players}" if won and players > 1 else how
    return _send(f'Closest without going over, {film}', NEAREST if won else OVER if guess > made else HIT, said, '/play/challenges')


def bingo(month, squares, filled, line, full):
    """`squares`: whether each of the nine is filled (None: the free middle)."""
    said = 'filled the whole card' if full else f'bingo, with {filled} of 8 squares' if line else f'{filled} of 8 squares so far'
    return _send(f'Repertory bingo, {month}', _rows([FREE if s is None else HIT if s else DARK for s in squares]), said, '/play/bingo')


def poll(title, score):
    """`score`: polls.poll_your_score's."""
    n = score['place']
    place = f"{n}{'th' if 10 < n % 100 < 14 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"
    return _send(title, _of(score['correct'], score['total']), f"{score['correct']} of {score['total']} right" + (f", {place} of {score['of']}" if score['of'] > 1 else ''), '/play/polls')
