"""How a result reads when somebody sends it (share_lines.py): the emoji for how it went, never an answer, never anybody else's name.
That each game's comes with its result is in the game's own tests (test_puzzles.py, test_visitors.py, …)."""
from datetime import date

import pytest

import share_lines
from share_lines import DARK, FREE, HIT, MISS

CUTS = {'prompts': [{'films': [{'votes': v} for v in (9000, 2000, 500, 100, 5)]}] * 5}
CHAIN = lambda n: [{'id': i} for i in range(n)]


@pytest.mark.parametrize('kind, state, mine, marks', [
    ('deep_cuts', CUTS, {'log': [{'film': 0}, {'film': 4}, {'film': None}, {'film': 2}, {'film': 3}]}, '🎟️💎🍅📽️🔦'),
    ('four_reels', {}, {'found': [2, 0, 1, 3], 'missed': 1, 'went': 'ynyyy'}, '🎞️🍅🎞️🎞️🎞️'),
    ('four_reels', {}, {'found': [2], 'missed': 4}, '🎞️🍅🍅🍅🍅'),                                    # from before the order was kept
    ('four_reels', {}, {'found': [2, 1], 'missed': 1, 'went': 'y'}, '🎞️🎞️🍅'),                       # and one begun before it was
    ('run', {}, {'right': 3, 'last': False}, HIT * 3 + MISS), ('run', {}, {'right': 10, 'last': True}, HIT * 10), ('run', {}, {'right': 0, 'last': False}, MISS),
    ('grid', {}, {'cells': [1, None, 3, None, None, 0, 2, 2, 2]}, f'{HIT}{DARK}{HIT}\n{DARK}{DARK}{HIT}\n{HIT}{HIT}{HIT}'),
    ('connect', {'cast': [2]}, {'chain': CHAIN(3)}, '🎬🔗🔗🎬'), ('connect', {'cast': [99]}, {'chain': CHAIN(2)}, '🎬🔗🌑'), ('connect', {'cast': [99]}, {'chain': []}, '🎬🌑'),
    ('marquee', {}, {'out': 2}, '💡💡💡💡🌑🌑'), ('marquee', {}, {'out': 6}, '🌑' * 6),
    ('timeline', {'films': [0] * 9}, {'missed': [2, 8]}, HIT + MISS + HIT * 5 + MISS)])
def test_a_puzzles_marks(kind, state, mine, marks):
    assert share_lines.puzzle(kind, 'Name', state, mine, 'did it')['marks'] == marks


def test_the_days_says_which_day_and_any_other_where_it_is():
    mine = {'out': 0}
    assert share_lines.puzzle('marquee', 'Marquee', {}, mine, 'solved it', date(2026, 12, 5)) == {
        'title': 'Marquee, Dec 5', 'marks': '💡' * 6, 'said': 'Solved it', 'path': '/play/puzzles'}
    other = share_lines.puzzle('marquee', 'Marquee', {}, mine, 'solved it')
    assert other['title'] == 'Marquee' and other['path'] == '/play/puzzles/marquee'


def test_every_puzzle_has_one_and_a_page():
    import re
    from pathlib import Path
    import puzzles
    assert set(share_lines.PUZZLES) == set(puzzles.GAMES)
    pages = dict(re.findall(r'"?([a-z-]+)"?: "([a-z_]+)"', re.search(r'PUZZLE_PAGES = \{(.*?)\}', (Path(__file__).parents[2] / 'frontend/src/components/Puzzles.jsx').read_text())[1]))
    assert pages == {share_lines.PAGES.get(k, k.replace('_', '-')): k for k in puzzles.GAMES}


@pytest.mark.parametrize('kind, state, score, how, steps, marks, said', [
    ('higher_lower', {'last': {'right': False}}, 4, 'By budget', 1, HIT * 4 + MISS, '4 in a row'),
    ('higher_lower', {'last': {'right': True}}, 30, None, 1, HIT * 12, '30 in a row'),
    ('higher_lower', {'last': {'right': False}}, 0, None, 1, MISS, 'Out on the first one'),
    ('who_said', {'last': {'right': True}}, 1, None, 1, HIT, 'Got it'), ('emoji', {'last': {'right': False}}, 0, None, 1, MISS, 'Missed it'),
    ('still', {'last': {'right': True}, 'step': 1}, 3, None, 3, HIT, 'Got it at the first look'),
    ('still', {'last': {'right': True}, 'step': 3}, 1, 'By the cast', 5, '🔍🔍' + HIT, 'Got it with 3 looks'),
    ('reviews', {'last': {'right': False}, 'step': 2}, 0, None, 3, '🔍' + MISS, 'Missed it')])
def test_a_round(kind, state, score, how, steps, marks, said):
    got = share_lines.quiz(kind, 'Game', state, score, how, steps)
    assert (got['marks'], got['said']) == (marks, said) and got['title'] == (f'Game, {how[0].lower()}{how[1:]}' if how else 'Game')


def test_a_question():
    assert share_lines.question(True, 'hard', date(2026, 12, 26)) == {'title': 'Question of the day, Dec 26', 'marks': HIT, 'said': 'Got it, a hard one', 'path': '/play/trivia'}
    assert share_lines.question(False)['said'] == 'Missed it' and share_lines.question(False)['title'] == 'Trivia'


def test_the_clubs_name_nobody():
    q = lambda *right: {'questions': [{'answers': {'7': {'right': r}, '8': {'right': True}}} for r in right] + [{'answers': {'8': {'right': True}}}]}
    c = share_lines.challenge('Who said it', [q(True, False), q(True)], 7, True, 2, [1])
    assert c['marks'] == f'{HIT}{MISS}\n{HIT}' and c['said'] == 'Won it, 2 to 1' and c['title'] == 'Challenge, Who said it'
    assert share_lines.challenge('Trivia', [], 7, False, 1, [3, 2])['said'] == 'Lost it against 2 others' and share_lines.challenge('Trivia', [], 7, None, 1, [1])['said'] == 'Tied it, 1 to 1'
    t = share_lines.tournament
    assert t(1, 8, [True, True])['marks'] == '🏆' + HIT * 2 and t(1, 8, [True])['said'] == 'Won the whole thing, 8 players'
    assert t(2, 8, [True, False])['said'] == 'Came 2nd of 8' and t(None, 8, [True, False, False])['said'] == 'Won 1 of 3 matches'


def test_closest_bingo_and_polls():
    c = share_lines.closest
    assert c('Heat', 100, 97, True, 6)['marks'] == '🎯' and c('Heat', 100, 97, True, 6)['said'] == '3% under, closest of 6'
    assert c('Heat', 100, 112, False, 6)['said'] == '12% over' and c('Heat', 100, 112, False, 6)['marks'] == '💥'
    assert c('Heat', 100, 100, True, 1)['said'] == 'Right on it' and c('Heat', 1000, 999, False, 2)['said'] == 'Less than 1% under' and c('Heat', 100, 50, False, 2)['marks'] == HIT
    b = share_lines.bingo('December', [True, True, True, False, None, False, False, True, False], 4, True, False)
    assert b['marks'] == f'{HIT * 3}\n{DARK}{FREE}{DARK}\n{DARK}{HIT}{DARK}' and b['said'] == 'Bingo, with 4 of 8 squares' and b['title'] == 'Repertory bingo, December'
    p = lambda **k: share_lines.poll('Oscars 2027', {'correct': 9, 'total': 12, 'place': 2, 'of': 14, **k})
    assert p()['marks'] == f'{HIT * 9}{MISS}\n{MISS * 2}' and p()['said'] == '9 of 12 right, 2nd of 14' and p(of=1)['said'] == '9 of 12 right' and p(place=11)['said'].endswith('11th of 14')
    assert p(correct=1, total=40)['marks'] == HIT + MISS * 9 and p(correct=0, total=40)['marks'] == MISS * 10                    # in proportion
