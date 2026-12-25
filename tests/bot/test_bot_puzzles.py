"""The day's puzzle in Discord: every game of it played out with the buttons, posted if you like, and its place in the
question of the day's post."""
import asyncio
import json
import re

import pytest

from discord_phone import Phone
from helpers import all_linked_present, client, todays_puzzle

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
    from app import app, db, PuzzlePlay, Puzzle, Group, GroupMembership, User
    from features import posting
    import puzzles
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
            PuzzlePlay.query.delete()
            Puzzle.query.delete()
            db.session.add(Puzzle(day=puzzles.today(), kind=kind, state_json=json.dumps(state)))
            todays_puzzle(kind)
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
    assert ana.labels[:4] == ['1. Film 1', '2. Film 2', '3. Film 3', '4. Film 4'] and re.search(r'/api/poll-sheets/y\d+\.mffff-', ana.embed.image.url)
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
    assert 'You get 60 seconds for each here' in ana.text and re.search(r'/y\d+\.d-', ana.embed.image.url)
    ana.press('Show the first question')
    assert '**Name a film with Actor 1**' in ana.text and re.search(r'<t:\d+:R>', ana.text) and ana.embed.thumbnail.url.endswith('/a1.jpg')
    assert '“Something Else” doesn' in named(ana, 'Something Else').text
    assert '**Title 1 Vault** (1984): The vault, 100 points' in named(ana, 'title 1 valt').text and '100 points, 4 questions to go.' in ana.text
    assert 'Skipped.' in do(ana, 'Next question', 'Skip').text and re.search(r'/y\d+\.d4\.x-', ana.embed.image.url)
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
    assert "Today's puzzle:" not in again.text and 'You missed the first one.' in do(again, 'Puzzles', "Today's puzzle").text


def test_how_the_club_did_only_once_youve_played(bot):
    bot.puzzle('run', RUN)
    do(play(Phone('bo', uid=BO)), "Today's puzzle", 'Play', 'Before 1950')
    ana = do(play(), "Today's puzzle", 'Play')
    assert 'Bo' not in ana.text
    assert '**Bo** missed the first one' in ana.press('Before 1950').text


def test_off_or_not_there(bot):
    from app import app, db, Puzzle
    bot.puzzle('run', RUN)
    bot.switch(puzzle_enabled=False)
    assert "Today's puzzle" not in play().labels
    bot.switch(puzzle_enabled=True)
    with app.app_context():
        Puzzle.query.delete()
        db.session.commit()
    assert "Today's puzzle" not in play().labels


def test_one_post_a_day_for_both(bot):
    """The question of the day's post has a line and a button for it, under the answers."""
    from features import games
    q = {'id': 5, 'prompt': 'Which film?', 'options': ['A', 'B', 'C', 'D'], 'answer': None, 'kernels': 2, 'difficulty': 'medium'}

    async def post(**more):
        return games.game_post_message({'id': 1, 'kind': 'trivia', 'question': q, **more})
    embed, view = asyncio.run(post(puzzle={'label': 'Four reels', 'blurb': 'Sixteen films.'}))
    rows = [[b['label'] for b in row['components']] for row in view.to_components()]               # (as Discord gets it)
    assert rows == [['A', 'B', 'C', 'D'], ["Play today's puzzle"]] and embed.fields[-1].name == "Today's puzzle: Four reels"
    assert view.to_components()[1]['components'][0]['custom_id'].startswith('mo:')                 # opens a menu of your own
    alone, view = asyncio.run(post())
    assert not alone.fields and len(view.children) == 4


def test_back_from_the_end_isnt_the_end_again(bot):
    bot.puzzle('run', RUN)
    ana = do(play(), "Today's puzzle", 'Play', 'Before 1950')
    assert ana.at.startswith('pz-over?') and ana.press('Back').at == 'play'


# ─── The other four ───────────────────────────────────────────────────────────

GRID = {'cols': ['1990s', 'Comedy', 'One-word title'], 'rows': [{'who': str(p), 'name': f'Somebody {p}', 'photo': '/p.jpg', 'films': [
    {'id': p * 10 + k, 'names': [f'{word}{"abc"[p - 1]}'], 'year': 1990 + k, 'votes': 900, 'genres': [35], 'poster': '/f.jpg'} for k, word in enumerate(('Lantern', 'Harbor', 'Meadow', 'Quarry'))]} for p in (1, 2, 3)]}


def test_the_grid(bot):
    """A button for each square, which opens the pop-up; and why one doesn't fit."""
    bot.puzzle('grid', GRID)
    ana = do(play(), "Today's puzzle", 'Play')
    assert ana.labels[:4] == ['1. Somebody 1, 1990s', '2. Somebody 1, Comedy', '3. Somebody 1, One-word title', '4. Somebody 2, 1990s'] and re.search(r'/y\d+\.gx\.x', ana.embed.image.url)
    ana.press('1. Somebody 1, 1990s').fill(q='lanterna')
    assert '**Lanterna** fits.' in ana.text and '1. Lanterna' in ana.labels
    with pytest.raises(AssertionError, match='greyed out'):
        ana.press('1. Lanterna')
    ana.press('2. Somebody 1, Comedy').fill(q='Lanternb')
    assert "used that film already" in ana.words and '4 mistakes left.' in ana.text                # (a letter out is still theirs, and that one's in)
    for n, name in ((2, 'Somebody 1, Comedy'), (3, 'Somebody 1, One-word title'), (4, 'Somebody 2, 1990s'), (5, 'Somebody 2, Comedy')):
        ana.press(f'{n}. {name}').fill(q='Nothing Like It')
    assert 'You filled 1 of the nine squares. +1 🍿' in ana.text and '**Somebody 1, Comedy**: Lanterna, Harbora and Meadowa' in ana.text


def test_connect_two_films(bot):
    from app import app, db, FilmFacts, PoolFilm, _utcnow_naive
    who = {n: [500 + n, f'Actor {n}', f'/w{n}.jpg', 'Role'] for n in range(4)}
    with app.app_context():
        for i, cast in enumerate(((0, 1), (1, 2), (2, 3))):
            db.session.merge(PoolFilm(tmdb_id=870000 + i, title=f'Station {i}', year=1970 + i, vote_count=9000 - i, poster_url='/s.jpg'))
            db.session.merge(FilmFacts(tmdb_id=870000 + i, cast_json=json.dumps([who[n] for n in cast]), cast_names='x', asked_at=_utcnow_naive()))
        db.session.commit()
    film = lambda i: {'id': 870000 + i, 'title': f'Station {i}', 'year': 1970 + i, 'poster_url': '/s.jpg'}
    face = lambda n: {'id': 500 + n, 'name': f'Actor {n}', 'photo': None}
    bot.puzzle('connect', {'from': film(0), 'to': film(2), 'cast': [502, 503], 'way': [film(0), face(1), film(1), face(2), film(2)]})
    ana = do(play(), "Today's puzzle", 'Play')
    assert 'Station 0 (1970) → … → Station 2 (1972)' in ana.text and [label for label, _ in ana.options('Who from Station 0?')] == ['Actor 1']      # (Actor 0 leads nowhere)
    ana.pick('Who from Station 0?', 'Actor 1')
    assert 'Station 0 (1970) → Actor 1 → … → Station 2 (1972)' in ana.text and '9 more people to try.' in ana.text and re.search(r'\.c0\.1f5-', ana.embed.image.url)
    ana.press('Go back one').pick('Who from Station 0?', 'Actor 1').pick("Which of Actor 1's films?", 'Station 1 (1971)').pick('Who from Station 1?', 'Actor 2')
    assert 'You connected them through 2 people after trying 3. +4 🍿' in ana.text and 'One way there:' in ana.text
    bot.puzzle('connect', {'from': film(0), 'to': film(2), 'cast': [502, 503], 'way': [film(0), face(1), film(1), face(2), film(2)]})
    assert 'You didn’t get there.' in do(play(), "Today's puzzle", 'Play', 'Give up').text


def test_marquee(bot):
    bot.puzzle('marquee', {'film': {'id': 5, 'title': 'The Big Evening', 'year': 1946, 'poster_url': 'https://image.tmdb.org/t/p/w500/e.jpg'}, 'genre': 'Drama'})
    ana = do(play(), "Today's puzzle", 'Play')
    assert '6 bulbs still lit.' in ana.text and 'Evening' not in ana.text and len(ana.options('A letter, A to M')) == 13
    ana.pick('A letter, A to M', 'E')
    assert 'E: three of them.' in ana.text and len(ana.options('A letter, A to M')) == 12
    ana.pick('A letter, N to Z', 'Z').pick('A letter, N to Z', 'X')
    assert 'No X.' in ana.text and 'Not in it: Z X' in ana.text and 'It came out in 1946.' in ana.text
    assert 'It isn\'t “The Small Hours”.' in ana.press('Solve it').fill(q='The Small Hours').text and not ana.embed.thumbnail.url
    ana.press('Solve it').fill(q='big evening')
    assert "It's **The Big Evening** (1946)." in ana.text and ana.embed.thumbnail.url and '+2 🍿' in ana.text


def test_timeline(bot):
    films = [{'id': n, 'title': f'Reel {n}', 'year': y, 'poster_url': f'https://image.tmdb.org/t/p/w500/{n}.jpg'} for n, y in enumerate((1980, 1990, 1970))]
    bot.puzzle('timeline', {'films': films})
    ana = do(play(), "Today's puzzle", 'Play')
    says = 'Where does Reel 1 go?'
    assert '**Reel 1**. Where does it go?' in ana.text and [label for label, _ in ana.options(says)] == ['Before 1980', 'After 1980'] and ana.embed.thumbnail.url.endswith('/1.jpg')
    ana.pick(says, 'Before 1980')
    assert 'Not there. Reel 1 came out in 1990.' in ana.text and [label for label, _ in ana.options('Where does Reel 2 go?')] == ['Before 1980', 'Between 1980 and 1990', 'After 1990']
    ana.pick('Where does Reel 2 go?', 'Before 1980')
    assert 'You put 1 of 2 in the right place. +1 🍿' in ana.text and '1990 Reel 1 (missed)' in ana.text


@pytest.mark.parametrize('kind', ['deep_cuts', 'four_reels', 'run', 'grid', 'connect', 'marquee', 'timeline'])
def test_every_one_of_them_before_its_begun(bot, kind):
    import full_club
    bot.puzzle(kind, full_club.PUZZLES[kind])
    ana = play().press("Today's puzzle")
    assert ana.labels[0] == 'Play' and 'Everyone gets the same one, once.' in ana.text and ana.press('Play').at == 'pz'


# ─── Any time, and a new one ──────────────────────────────────────────────────

@pytest.fixture
def ready(bot):
    """`ready(kind, *states)`: these are in stock, and nothing else can be made."""
    import puzzles
    from app import app, db, Puzzle

    def put(kind, *states):
        with app.app_context():
            db.session.add_all([Puzzle(kind=kind, state_json=json.dumps(s)) for s in states])
            db.session.commit()
    puzzles._failed.clear()
    return put


def test_every_game_any_time(bot, ready, monkeypatch):
    import puzzles
    monkeypatch.setattr(puzzles.daily_run, 'make', lambda *a: None)
    bot.puzzle('four_reels', REELS)
    ready('run', RUN, RUN)
    ana = play().press('Puzzles')
    assert ana.labels[:8] == ["Today's puzzle", 'Deep cuts', 'Four reels', 'Ten in a row', 'The grid', 'Connect two films', 'Marquee', 'Timeline'] and '5 🍿 left to earn today' in ana.text
    do(ana, 'Ten in a row', 'Play', 'After 1950')
    assert '1 in a row' in ana.text and 'New one' in ana.labels and 'Up to 5 🍿 left today.' in ana.text
    ana.press('New one')
    assert '0 in a row' in ana.text                                                               # another, from the start
    do(ana, 'After 1950', 'Before 1955')
    assert 'You got 1 in a row. +1 🍿' in ana.text and ana.labels[:2] == ['Another one', 'More puzzles']
    ana.press('Post it here')
    [post] = ana.channel.up
    assert '**Ana** got 1 in a row.' in post.text
    bo = Phone('bo', uid=BO, channel=ana.channel)
    assert bo.press('Play one', on=post).at == 'pz?g=tr' and bo.press('Play').labels[:2] == ['Before 1950', 'After 1950']
    assert "every one of these there is" in ana.press('Another one').words                         # she's had both


def test_four_reels_has_room_for_a_new_one(bot, ready):
    ready('four_reels', REELS, REELS)
    ana = do(play(game='Four reels'), 'Play')
    assert ana.labels[16:] == ['Submit', 'Clear', 'New one', 'Back', 'Home']
    do(ana, '1. Film 1', '2. Film 2')
    assert ana.at == 'pz?g=fr&o=ab'
    assert ana.press('New one').at == 'pz?g=fr' and 'Pick four that go together.' in ana.text


def test_a_title_with_tmdbs_list(bot, ready, monkeypatch):
    """/play answer: lists films as they're typed; one picked, or typed close enough, goes to the puzzle they're in."""
    import enrich
    from features import play as playing
    __import__('app')._tmdb_cache.clear()
    monkeypatch.setattr(enrich, 'tmdb_search_list', lambda q, limit=8: [{'tmdb_id': 14, 'title': 'Title 1 Vault', 'year': 1984, 'poster_url': None}])
    ana = Phone('ana', uid=ANA)
    assert ana.suggest(playing.play, 'answer', 'title 1') == [('Title 1 Vault (1984)', '#14 Title 1 Vault (1984)')] and ana.suggest(playing.play, 'answer', 't') == []
    assert "not in the middle of a puzzle" in ana.type(playing.play, answer='Heat').text
    ready('deep_cuts', CUTS)
    do(play(ana, game='Deep cuts'), 'Play')
    assert "not in the middle of a puzzle" in ana.type(playing.play, answer='Heat').text              # (nothing's asked yet)
    do(play(ana, game='Deep cuts'), 'Show the first question')
    assert 'The vault, 100 points' in ana.type(playing.play, answer='#14 Title 1 Vault (1984)').text
    ana.press('Next question')
    assert 'The vault, 100 points' in ana.type(playing.play, answer='title 2 valt').text


def test_a_title_for_a_square_or_for_one_of_two(bot, ready):
    from features import play as playing
    ready('grid', GRID)
    ana = do(play(game='The grid'), 'Play')
    ana.type(playing.play, answer='Lanterna')
    assert 'Which square is it for?' in ana.text and ana.labels[0] == '1. Somebody 1, 1990s'
    ana.press('2. Somebody 1, Comedy')
    assert '**Lanterna** fits.' in ana.text and '2. Lanterna' in ana.labels
    bot.puzzle('marquee', {'film': {'id': 5, 'title': 'The Big Evening', 'year': 1946, 'poster_url': None}, 'genre': 'Drama'})
    ready('grid', GRID)
    do(play(ana, game='The grid'), 'Play'), do(play(ana), "Today's puzzle", 'Play')
    ana.type(playing.play, answer='The Big Evening')
    assert ana.labels[0] == 'Marquee, today' and '1. Somebody 1, 1990s' in ana.labels
    assert "It's **The Big Evening** (1946)." in ana.press('Marquee, today').text


def test_a_new_round_or_question_instead(bot):
    """In the quiz games and trivia too."""
    from app import app, db, Movie, QuizRound
    with app.app_context():
        for i in range(12):
            db.session.add(Movie(title=f'NEW ONE {i}', release_year=str(1950 + i * 5), tmdb_id=985000 + i, genres='drama', runtime_minutes=90 + i))
        db.session.commit()
    bot.switch(quizzes={'higher_lower': True}, trivia_anytime=True, trivia_enabled=True, trivia_source='local')
    ana = do(play(game='higher_lower'), 'Play')
    assert ana.labels[2:4] == ['New one', 'Another game']
    before = ana.text
    ana.press('New one')
    with app.app_context():
        assert [r.status for r in QuizRound.query.order_by(QuizRound.id)] == ['left', 'open']
    ana = play(ana, game='trivia')
    assert ana.embed.title.startswith('Question of the day') and 'More trivia' in ana.labels        # without having to answer the day's first
    ana.press('More trivia')
    first = ana.at
    assert first.startswith('asked?') and 'New question' in ana.labels
    assert ana.press('New question').at != first and 'New question' in ana.labels and before


# ─── "That should count" ──────────────────────────────────────────────────────

SIGN = {'film': {'id': 5, 'title': 'Paper Moon', 'year': 1973, 'poster_url': None}, 'genre': 'Comedy'}


def test_one_it_wouldnt_take_is_sent_and_answered_in_discord(bot):
    """Ana sends it from the puzzle; whoever runs the home club gets a DM with a way to it, and picks the film."""
    from app import app, db, User
    import notify
    bot.puzzle('marquee', SIGN)
    with app.app_context():
        adm = User.query.filter_by(email='Adm@dp.test').one()
        adm.discord_user_id, adm.notify_prefs = '9713', json.dumps({'channels': {'discord': True}})
        db.session.commit()
    all_linked_present()
    ana, boss = do(play(), "Today's puzzle", 'Play'), Phone('adm', uid=9713)
    ana.press('Solve it')
    ana.fill(q='that moon film')
    assert '“that moon film” should count' in ana.labels and 'New one' not in ana.labels
    ana.press('“that moon film” should count')
    assert 'Sent.' in ana.words and not [x for x in ana.labels if 'should count' in x]
    with app.app_context():
        [d] = [x for x in notify.pending_dms() if x['discord_user_id'] == '9713']
        assert d['items'][0]['kind'] == 'answer_ask' and d['items'][0]['about'] == 'reviews'
    from features import alerts
    row = alerts.film_rows(d['items'])[0]
    assert row[0].item.label == 'Have a look' and row[0].custom_id == 'm:1:to-check'
    boss.open('club-games')
    assert not [x for x in boss.labels if 'Answers' in x]                         # they've still to play it themselves
    boss.open('to-check')
    assert "One is about a puzzle you haven't finished" in boss.text
    do(boss.type(__import__('features.play', fromlist=['play']).play), "Today's puzzle", 'Play')
    for n in range(6):
        boss.press('Solve it')
        boss.fill(q=f'no {n}')
    boss.open('club-games')
    boss.press('Answers to check (1)')
    assert '“that moon film”' in boss.embed.title and 'Marquee: The title on the marquee' in boss.text and 'Ana says it should count.' in boss.text
    boss.pick('Yes, it was…', 'Paper Moon (1973)')
    assert 'It counts now' in boss.words and 'Nothing to check.' in boss.text
    boss.open('club-games')
    assert not [x for x in boss.labels if 'Answers' in x]
    assert 'solved it' in do(play(), "Today's puzzle").text


def test_several_at_the_end_are_a_list(bot):
    bot.puzzle('marquee', SIGN)
    ana = do(play(), "Today's puzzle", 'Play')
    for n in range(6):
        ana.press('Solve it')
        ana.fill(q=f'wrong {n}')
    assert ana.at.startswith('pz-over')
    ana.pick('One of these should have counted', '“wrong 2”')
    assert 'Sent.' in ana.words and len(ana.options('One of these')) == 5


def test_only_whoever_runs_the_club_sees_what_was_sent(bot):
    bot.puzzle('marquee', SIGN)
    ana = do(play(), "Today's puzzle", 'Play')
    ana.press('Solve it')
    ana.fill(q='that moon film')
    ana.press('“that moon film” should count')
    bo = Phone('bo', uid=BO)
    bo.open('club-games')
    assert not [x for x in bo.labels if 'Answers' in x]
    bo.open('to-check')
    assert 'moon' not in bo.text
