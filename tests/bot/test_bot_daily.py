"""The day's puzzle in Discord: every game of it played out with the buttons, posted if you like, and its place in the
question of the day's post."""
import asyncio
import json
import re

import pytest

from discord_phone import Phone
from helpers import all_linked_present, client

ANA, BO = 9711, 9712
GROUPS = [('Directed by Ada', 0), ('With Bo', 4), ('A heist', 8), ('Ghosts', 12)]
REELS = {'films': {str(700 + i): {'id': 700 + i, 'title': f'Film {i}', 'year': 1990 + i, 'poster_url': f'https://image.tmdb.org/t/p/w500/{i}.jpg'} for i in range(1, 17)},
         'tiles': [700 + i for i in range(1, 17)],
         'groups': [{'key': f'about:{n}', 'name': n, 'films': [701 + at + k for k in range(4)]} for n, at in GROUPS]}
VOTES = (20000, 3000, 700, 100, 30)
CUTS = {'prompts': [{'who': str(p), 'name': f'Actor {p}', 'photo': f'/a{p}.jpg', 'ask': f'Name a film with Actor {p}',
                     'films': [{'id': p * 10 + k, 'names': [f'Title {p} {word}'], 'year': 1980 + k, 'votes': v, 'poster': f'https://image.tmdb.org/t/p/w500/{p}{k}.jpg'}
                               for k, (v, word) in enumerate(zip(VOTES, ('Lobby', 'Balcony', 'Booth', 'Basement', 'Vault')))]} for p in range(1, 6)]}
RUN = {'mode': '', 'chain': [{'key': str(i), 'title': f'Film {i}', 'year': 1950 + i * 5, 'poster_url': None} for i in range(11)]}


@pytest.fixture
def bot(bot):
    """Ana and Bo in the home club, with the puzzle on. `bot.puzzle(kind, state)`: today's."""
    from app import app, db, DailyPlay, DailyPuzzle, Group, GroupMembership, User
    from features import posting
    import daily
    asyncio.run(posting.load_kinds())
    with app.app_context():
        people = [User(name=n, email=f'{n}@dp.test', discord_user_id=u, is_active=True) for n, u in (('Ana', str(ANA)), ('Bo', str(BO)), ('Adm', None))]
        db.session.add_all(people)
        db.session.flush()
        db.session.add_all([GroupMembership(user_id=u.id, group_id=1, status='active', role='admin' if u.name == 'Adm' else 'member') for u in people])
        db.session.get(Group, 1).puzzle_enabled = True
        db.session.commit()
        adm, slug = people[2].id, db.session.get(Group, 1).slug
    all_linked_present()

    def puzzle(kind, state):
        with app.app_context():
            DailyPlay.query.delete()
            DailyPuzzle.query.delete()
            db.session.add(DailyPuzzle(day=daily.today(), kind=kind, state_json=json.dumps(state)))
            db.session.commit()
    bot.puzzle, bot.switch = puzzle, lambda **on: client(adm).put(f'/api/groups/{slug}', json=on)
    return bot


def play(who=None, **options):
    from features import play
    return (who or Phone('ana', uid=ANA)).type(play.play, **options)


def do(phone, *labels):
    for label in labels:
        phone.press(label)
    return phone


def named(phone, title):
    """Name a film, in the pop-up."""
    phone.press('Name a film')
    return phone.fill(q=title)


def test_four_reels(bot):
    bot.puzzle('four_reels', REELS)
    ana = play()
    assert "Today's puzzle: Four reels." in ana.text
    do(ana, "Today's puzzle", 'Play')
    assert ana.labels[:4] == ['1. Film 1', '2. Film 2', '3. Film 3', '4. Film 4'] and re.search(r'/api/poll-sheets/y\d{8}\.mffff-', ana.embed.image.url)
    films = lambda *ns: [f'{n}. Film {n}' for n in ns]
    do(ana, *films(1, 2, 3, 5), 'Submit')
    assert 'Three of those go together. 3 mistakes left.' in ana.text and 'Directed by' not in ana.text
    do(ana, *films(1, 2, 3, 4, 4, 4), 'Submit')                                                   # (the last put back, and picked again)
    assert "That's a group." in ana.text and '**Directed by Ada**: Film 1, Film 2, Film 3 and Film 4' in ana.text and '1. Film 1' not in ana.labels
    do(ana, *films(5, 6, 7, 8), 'Submit', *films(9, 10, 11, 12), 'Submit')
    assert 'You found all four groups with one mistake. +4 🍿' in ana.text and '**Ghosts**' in ana.text


def test_only_four_at_a_time(bot):
    bot.puzzle('four_reels', REELS)
    ana = do(play(), "Today's puzzle", 'Play', '1. Film 1')
    with pytest.raises(AssertionError, match='greyed out'):
        ana.press('Submit')
    do(ana, '2. Film 2', '3. Film 3', '4. Film 4')
    with pytest.raises(AssertionError, match='greyed out'):
        ana.press('5. Film 5')
    assert 'Pick four that go together.' in ana.press('Clear').text


def test_deep_cuts(bot):
    """Named in a pop-up: a wrong one costs time, and what's found goes on its floor."""
    bot.puzzle('deep_cuts', CUTS)
    ana = do(play(game="Today's puzzle"), 'Play')
    assert 'You get 60 seconds for each here' in ana.text and re.search(r'/y\d{8}\.d-', ana.embed.image.url)
    ana.press('Show the first question')
    assert '**Name a film with Actor 1**' in ana.text and re.search(r'<t:\d+:R>', ana.text) and ana.embed.thumbnail.url.endswith('/a1.jpg')
    assert '“Something Else” doesn' in named(ana, 'Something Else').text
    assert '**Title 1 Vault** (1984): The vault, 100 points' in named(ana, 'title 1 valt').text and '100 points, 4 questions to go.' in ana.text
    assert 'Skipped.' in do(ana, 'Next question', 'Skip').text and re.search(r'/y\d{8}\.d4\.x-', ana.embed.image.url)
    for n in (3, 4, 5):
        named(do(ana, 'Next question'), f'Title {n} Lobby')
    assert 'You got down to the vault, 130 points of 500. +2 🍿' in ana.text


def test_the_daily_run_then_posting_it(bot):
    """Posted by them, with nothing given away; whoever presses the button under it plays their own."""
    bot.puzzle('run', RUN)
    ana = do(play(), "Today's puzzle", 'Play', 'After 1950', 'After 1955', 'After 1960')
    assert not any(x.startswith('Post') for x in ana.labels)                                     # nothing to post before it's over
    ana.press('Before 1965')
    assert 'You got 3 in a row. +2 🍿' in ana.text
    ana.press(next(x for x in ana.labels if x.startswith('Post')))
    [post] = ana.channel.up
    assert '**Ana** got 3 in a row.' in post.text and 'Film' not in post.text
    bo = Phone('bo', uid=BO, channel=ana.channel)
    assert 'Play' in bo.press("Play today's puzzle", on=post).labels


def test_an_old_message_after_its_done(bot):
    bot.puzzle('run', RUN)
    ana, also = do(play(), "Today's puzzle", 'Play'), do(play(), "Today's puzzle")
    ana.press('Before 1950')
    assert 'You missed the first one.' in ana.text and 'You missed the first one.' in also.press('After 1950').text
    again = play()
    assert "Today's puzzle:" not in again.text and 'You missed the first one.' in again.press("Today's puzzle").text


def test_how_the_club_did_only_once_youve_played(bot):
    bot.puzzle('run', RUN)
    do(play(Phone('bo', uid=BO)), "Today's puzzle", 'Play', 'Before 1950')
    ana = do(play(), "Today's puzzle", 'Play')
    assert 'Bo' not in ana.text
    assert '**Bo** missed the first one' in ana.press('Before 1950').text


def test_off_or_not_there(bot):
    from app import app, db, DailyPuzzle
    bot.puzzle('run', RUN)
    bot.switch(puzzle_enabled=False)
    assert "Today's puzzle" not in play().labels
    bot.switch(puzzle_enabled=True)
    with app.app_context():
        DailyPuzzle.query.delete()
        db.session.commit()
    assert "Today's puzzle" not in play().labels


def test_one_post_a_day_for_both(bot):
    """The question of the day's post has a line and a button for it, under the answers."""
    from features import games
    q = {'id': 5, 'prompt': 'Which film?', 'options': ['A', 'B', 'C', 'D'], 'answer': None, 'kernels': 2, 'difficulty': 'medium'}

    async def post(**more):
        return games.game_post_message({'id': 1, 'kind': 'trivia', 'question': q, **more})
    embed, view = asyncio.run(post(puzzle={'label': 'Four reels', 'blurb': 'Sixteen films.'}))
    said = [(i.row, i.item.label) for i in view.children]
    assert sorted(said) == [(0, 'A'), (0, 'B'), (0, 'C'), (0, 'D'), (1, "Play today's puzzle")] and embed.fields[-1].name == "Today's puzzle: Four reels"
    assert next(i.item.custom_id for i in view.children if i.row == 1).startswith('mo:')          # opens a menu of your own
    alone, view = asyncio.run(post())
    assert not alone.fields and len(view.children) == 4


def test_back_from_the_end_isnt_the_end_again(bot):
    bot.puzzle('run', RUN)
    ana = do(play(), "Today's puzzle", 'Play', 'Before 1950')
    assert ana.at.startswith('daily-over?') and ana.press('Back').at == 'play'
