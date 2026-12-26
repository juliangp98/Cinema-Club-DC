"""Every button, list, form, Back and Home in the bot, pressed by each kind of person in each kind of place (crawler.py).

A new screen, button or list is walked without being named here. What may need adding: what to type in a new box of a
form (TYPED), whatever has to be in the club for a new screen to show (club_posts.py), and, if it says something in
the channel, why that's fine (PUTS_UP). Each is asked for by a failure that says so.

    tests/run.sh bot/test_bot_crawl.py                                  # about a minute: the rounds in QUICK
    CRAWL=all tests/run.sh bot/test_bot_crawl.py                        # everybody everywhere, every choice of every list, every screen about everything
    CRAWL='read-only, a DM' tests/run.sh bot/test_bot_crawl.py          # all of that, for one of them
    CRAWL_PAGES=/some/folder tests/run.sh bot/test_bot_crawl.py         # and write down every screen as they read it, a file for each round
"""
import os
import time

import pytest

from crawler import PEOPLE, PLACES, Crawl, Stage, everything, form_page, page

# What's typed in each box of a form: something good first, then what's wrong with it. (An empty box is tried wherever it may be.)
TYPED = {
    'q': ['big evening', 'zzzz'], ('poll-make', 'q'): ['spookiest Halloween movies'], ('quote-find', 'q'): ['quotemark', 'zzzz'],
    'k': ['1', '99', 'four'], 'first': ['tomorrow', 'whenever'], 'last': ['12/31', 'whenever'], 'note': ['Meet at the door'], 'comment': ['Saving a seat'],
    'text': ['The tram is late again.'], 'movie': ['The Big Evening'], 'character': ['Lysander'], 'username': ['handle_two', 'nobody', 'not a name!'], 'u': ['handle_three', 'nobody'],
    'f': ['ALPHA', 'No such film'], 'e': ['🚂🌙👒🎻', 'words', '🚂'], ('setup-code', 'code'): ['NOTACODE'], ('code', 'code'): ['ABC234', 'NOPE99'],
    'theatre': ['Suns Cinema', 'Nowhere in particular'], 'day': ['2026-12-20', 'whenever'], 'seen_on': ['2026-12-20', 'whenever'], 'title': ['ALPHA', 'zzzz'], 'film': ['ALPHA', 'zzzz'],
    'bio': ['Sits in the third row'], 'amount': ['5', '-5', 'four'], 'name': ['Willa'],
}


# What says something in the channel without a "Post it here", and why that's all right.
PUTS_UP = {
    'new-send': 'Send it, on a challenge, with "Tell the channel: yes" above it', 'chal-do': 'a rematch: the channel heard about the first one',
    'closest-go': 'Start it, on Closest without going over, the same way', 'cup-make': 'Send it, on a tournament, the same way', 'draft-make': 'opens a poll: voting is the point of it', 'DraftCreateButton': 'the same, on a post from before',
    'hush': 'its last words before its AI goes off, so everybody knows why it went quiet: the menu says it will, and it never says who',
    '/quiet': 'the same',
    'lb-ask': 'Put a Connect button in the channel', 'poll-run': 'Finalize and post the results', 'bingo-post': "it's called Post it in #movies: in a DM there's no channel to post it here in", 'digest-post': "it's its own Post it here", 'go': 'their plan, from somebody who shares those',
    'ask': "Ask who's in", 'talk': "a comment goes in the showing's thread", 'DiscussModal': 'the same, on a post from before',
}

# Who goes where, every time the tests run: the rounds that differ most.
QUICK = [('a member', 'the server'), ('an admin', 'the server'), ('read-only', 'the server'), ('removed', 'the server'),
         ('runs the server', 'another channel'), ('a member', 'a DM'), ('new there', 'a DM'), ('runs the server', 'a server with no club')]
ONLY = {'another channel': ('runs the server',), 'the server with its games off': ('a member', 'an admin')}      # where the rest see nothing new
ALL = [(who, where) for where in PLACES for who in ONLY.get(where, PEOPLE)]

# Screens that aren't one anymore, for the buttons on old messages: nothing new leads there.
FROM_BEFORE = ('new-shows',)


def test_everywhere(monkeypatch, capsys):
    only = os.environ.get('CRAWL', '')
    rounds = ALL if only == 'all' else [tuple(only.split(', '))] if only else QUICK
    stage, found, puts_up = Stage(monkeypatch), {}, {}

    def wrong(path, what, more, who=None):
        found.setdefault((path[-1], what), ([], ' > '.join(path), more))[0].append(who)          # (the same thing in another round is the same thing)
    for who, where in rounds:
        began = time.time()
        crawl = Crawl(stage, who, where, TYPED, much='all' if only else 'little')
        crawl.start()
        crawl.go()
        for problem in crawl.wrong:
            wrong(*problem, f'{who}, {where}')
        for path, _, said in crawl.offered_and_refused() if who not in ('removed', 'left') else ():        # (they're told why, on the first press)
            if who == 'read-only' and len(path) == 2 and path[0].startswith(('in the channel: ', 'in a thread: ')):
                continue                                          # a post has the same buttons for everyone
            wrong(path, "it's offered to them, and then it isn't theirs to do", said, f'{who}, {where}')
        puts_up.update({what.partition(' ')[0]: how for what, how in crawl.put_up.items()})      # (a command, whatever was typed after it)
        with capsys.disabled():
            print(f'\n  {who}, {where}: {crawl.presses} presses, {len(crawl.screens)} screens, {time.time() - began:.0f} s', end='')
        if folder := os.environ.get('CRAWL_PAGES'):
            _write_down(crawl, folder)
    for what, (path, post) in puts_up.items():
        if what not in PUTS_UP:
            wrong((path,), 'puts this in the channel, and they never asked for that: say why in PUTS_UP, or make it a Post button', post)
    if rounds in (ALL, QUICK):
        for name in dict.fromkeys(everything()):
            if not stage.reached[name] and name not in FROM_BEFORE:
                wrong((name,), 'nothing leads there: put in the made-up club what it takes to see it (tests/club_posts.py), or take it out of the bot', '')
        for what in PUTS_UP:
            if what not in puts_up:
                wrong((what,), "is in PUTS_UP, and doesn't put anything in the channel anymore", '')
    said = ['\n    '.join([path, what + (f" ({'; '.join(dict.fromkeys(whose))})" if whose[0] else ''), more]) for (_, what), (whose, path, more) in found.items()]
    if said:
        pytest.fail(f'{len(said)} things wrong:\n\n' + '\n\n'.join(said), pytrace=False)


def _write_down(crawl, folder):
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, f"{crawl.who}, {crawl.where}.txt"), 'w') as f:
        for (at, *_) in crawl.screens.values():
            f.write(f"=== {at.how} {at.here or ''}\n    {' > '.join(at.path)}\n{form_page(at.form) if at.form is not None else page(at.said)}\n\n")
