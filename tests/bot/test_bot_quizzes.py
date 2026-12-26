"""The quiz games in Discord: a button for each one the club has on, a round played out in one private
message, and how it went, posted if you like."""
import asyncio
import json
import re

import discord
import pytest

from discord_phone import Phone
from helpers import FakeInteraction, all_linked_present, client, press

ANA, BO = 9611, 9612


@pytest.fixture
def bot(bot):
    """Ana and Bo in the home club, Adm its admin; Higher or lower and Who said it are on."""
    from app import app, db, Group, GroupMembership, User
    from features import posting
    asyncio.run(posting.load_kinds())
    with app.app_context():
        people = [User(name=n, email=f'{n}@qz.test', discord_user_id=u, is_active=True)
                  for n, u in (('Ana', str(ANA)), ('Bo', str(BO)), ('Adm', None))]
        db.session.add_all(people)
        db.session.flush()
        db.session.add_all([GroupMembership(user_id=u.id, group_id=1, status='active', role='admin' if u.name == 'Adm' else 'member') for u in people])
        db.session.commit()
        adm, slug = people[2].id, db.session.get(Group, 1).slug
    all_linked_present()
    bot.switch = lambda **on: client(adm).put(f'/api/groups/{slug}', json=on)
    return bot


def games(who=None, **options):
    from features import play
    return (who or Phone('ana', uid=ANA)).type(play.play, **options)


def answer(good=True):
    """The button for the right year (or the wrong one) of the round that's open."""
    from app import app, QuizRound
    with app.app_context():
        chain = json.loads(QuizRound.query.filter_by(status='open').one().state_json)['chain']
    now, nxt = chain[-2]['year'], chain[-1]['year']
    return f"{'Before' if (nxt < now) == good else 'After'} {now}"


def test_a_button_for_each_one_thats_on(bot):
    ana = games().press('Quiz games')
    assert ana.labels[:2] == ['Higher or lower', 'Who said it'] and 'left to earn today' in ana.text
    bot.switch(quizzes={'who_said': False})
    assert 'Who said it' not in games().press('Quiz games').labels
    bot.switch(quizzes={'higher_lower': False})
    assert 'Quiz games' not in games().labels


def test_a_run_of_higher_or_lower_then_posting_it(bot):
    """Its first screen says how it works; the run ends on a miss, with how it went and nothing else to press but that."""
    ana = games().press('Quiz games').press('Higher or lower')
    assert ana.at == 'quiz?g=higher_lower' and 'a right call' in ana.text and '[How to play]' in ana.labels
    ana.press('Play')
    assert ana.at == 'quiz?g=higher_lower' and 'come out before or after' in ana.text and not any('Post' in x for x in ana.labels)
    ana.press(answer())
    assert ana.text.splitlines()[1].startswith('Right. +1 🍿') and '1 in a row' in ana.text
    ana.press(answer(good=False))
    assert ana.at.startswith('over?') and 'Not quite.' in ana.text and 'Your run ends at **1**' in ana.text
    assert ana.labels[:2] == ['Play again', 'Another game'] and not ana.channel.up          # a score starts with only you
    film = re.search(r'\*\*(.+?)\*\*', ana.embed.description).group(1)
    ana.press('Post it here')
    [post] = ana.channel.up
    assert post.said['embed'].description == '**Ana** got one in a row.\n🎟️🍅' and film not in post.text
    bo = Phone('bo', uid=BO, channel=ana.channel)
    bo.press('Play it', on=post)
    assert bo.menu.private and bo.at == 'quiz?g=higher_lower' and '[How to play]' in bo.labels        # Bo's own, from the start
    ana.press('Play again')
    assert ana.at == 'quiz?g=higher_lower' and 'come out before or after' in ana.text
    ana.press(answer()).press(answer()).press(answer(good=False))
    assert 'Your run ends at **2**, your best yet.' in ana.text
    ana.press('Post it here')
    assert ana.channel.up[-1].said['embed'].description == '**Ana** got two in a row, a new best.\n🎟️🎟️🍅'


def test_show_me_and_a_typed_game(bot):
    """/play game: goes to it; `show` can't put a question in the channel."""
    ana = games(game='who_said').press('Play')
    assert ana.at == 'quiz?g=who_said' and ana.labels[:4] == ['A', 'B', 'C', 'D']
    ana = games(game='who_said', show='channel')
    assert not ana.channel.up and ana.labels[:4] == ['A', 'B', 'C', 'D']                     # the same round, still private


def test_one_guess_then_its_over(bot):
    from app import app, QuizRound
    ana = games(game='who_said').press('Play')
    with app.app_context():
        right = json.loads(QuizRound.query.one().state_json)['answer']
    ana.press('ABCD'[(right + 1) % 4])
    assert '(yours)' in ana.text and ana.at.startswith('over?') and 'Play again' in ana.labels
    ana.press('Post it here')
    assert ana.channel.up[0].said['embed'].description == '**Ana** missed one.\n🍅'
    assert 'Casablanca' not in ana.channel.up[0].text and 'Rick' not in ana.channel.up[0].text


def test_a_double_press_answers_once(bot):
    """The second press of the same button, or one from an old message, shows where the round is now."""
    from app import app, QuizRound
    ana = games(game='higher_lower').press('Play')
    before = ana.menu.said['view']
    right = answer()
    ana.press(right)
    now = ana.text
    ana.menu.said['view'] = before                                                          # both presses were on the first screen
    ana.press(right)
    assert ana.text.replace('Right. +1 🍿\n', '') == now.replace('Right. +1 🍿\n', '')
    with app.app_context():
        assert QuizRound.query.one().score == 1
    miss = ana.menu.said['view']
    ana.press(answer(good=False))
    over = ana.text
    ana.menu.said['view'] = miss
    ana.press(next(x for x in ana.labels if x.startswith(('Before', 'After'))))
    assert ana.text == over


def test_someone_elses_round_isnt_yours(bot):
    ana = games(game='who_said').press('Play').press('A')
    bo = Phone('bo', uid=BO).open('over', r=ana.at.partition('=')[2])
    assert "I can't find that round" in bo.text


def test_a_round_still_going_isnt_posted(bot):
    """`over` of a round that isn't done shows the question, which can't be posted; nor does its card exist."""
    from app import app, QuizRound
    ana = games(game='who_said').press('Play')
    with app.app_context():
        rid = QuizRound.query.one().id
    ana.open('over', show='channel', r=str(rid))
    assert ana.at == 'quiz?g=who_said' and not ana.channel.up
    assert client().get(f'/api/internal/quizzes/{rid}/card?group_id=1&public=1', headers=__import__('helpers').H).status_code == 404


def test_a_decade_of_higher_or_lower(bot, monkeypatch):
    """The years on its first screen; the run stays in them and Play again keeps them. Ones it can't play say so."""
    import quizzes
    from app import app, QuizRound
    monkeypatch.setattr(quizzes, 'MODE_FILMS', 2)
    ana = games(game='higher_lower')
    options = ana.options('How to play')
    decades = [value for label, value in options if re.fullmatch(r'The \d{4}s', label)]
    assert options[0][0] == 'Years' and decades and {v for _, v in options[1:]} <= {*quizzes.WAYS, *decades}
    decade = int(decades[0])
    ana.pick('How to play', decade).press('Play')
    assert ana.embed.title == f'Higher or lower, the {decade}s'
    with app.app_context():
        chain = json.loads(QuizRound.query.filter_by(status='open').one().state_json)['chain']
    assert all(decade <= f['year'] < decade + 10 for f in chain)
    ana.press(answer(good=False)).press('Play again')
    assert ana.embed.title == f'Higher or lower, the {decade}s'
    ana.press(answer(good=False)).open('quiz-go', g='higher_lower', d='1890')
    assert "That isn't the one you picked" in ana.words and ana.embed.title == 'Higher or lower'


def test_other_ways_to_play_higher_or_lower():
    """What's asked, and the buttons, for running times and critics' scores; both posters on one picture."""
    import compare
    import embeds
    from features import play
    r = {'kind': 'higher_lower', 'label': 'Higher or lower', 'each': 1, 'left_today': 5, 'done': False, 'last': None, 'score': 0, 'by': 'runtime',
         'mode_label': 'running times', 'sheet': '/api/poll-sheets/r5.2-a-b.jpg',
         'current': {'title': 'Vertigo', 'year': 1958}, 'next': {'title': 'Alien', 'year': 1979}}

    def by(way, own, then=None):
        """The round, as the backend words it (compare.py): `then`, once it's over."""
        cur, nxt = ({**f, 'value': v, 'says': compare.says(way, v)} for f, v in ((r['current'], own), (r['next'], then)))
        return {**r, 'by': way, 'current': cur, 'next': nxt, 'words': compare.words(way, cur, nxt, then is not None),
                **({'done': True, 'last': {'right': False, 'paid': 0}} if then is not None else {})}
    labels = lambda r: [b.item.label for row in play.answers(r, lambda c: f'x?c={c}') for b in row]
    asked = embeds.quiz_round_embed(by('runtime', 128))
    assert asked.title == 'Higher or lower, running times' and asked.image.url.endswith('/api/poll-sheets/r5.2-a-b.jpg')
    assert '**Vertigo** (1958) runs **128 min**.\n\nIs **Alien** (1979) shorter or longer than 128 min?' in asked.description
    assert labels(by('runtime', 128)) == ['Shorter', 'Longer']
    assert '**Alien** (1979) runs **117 min**. **Vertigo** (1958) runs **128 min**.' in embeds.quiz_round_embed(by('runtime', 128, 117)).description
    r['sheet'] = None
    asked = embeds.quiz_round_embed(by('critics', 92))
    assert '**Vertigo** (1958) has **92%** from critics.\n\nDid critics score **Alien** (1979) lower or higher than 92%?' in asked.description
    assert 'when we last checked' in asked.description and not asked.image.url and labels(by('critics', 92)) == ['Lower', 'Higher']
    for way in compare.WAYS:
        for words in (by(way, 3_000_000 if 'by' and compare.WAYS[way].says is compare.dollars else 5), by(way, 5_000_000, 90_000_000)):
            said = embeds.quiz_round_embed(words).description
            assert '**Vertigo**' in said and '**Alien**' in said and '{' not in said and 'None' not in said, said


def test_finish_the_line(bot, monkeypatch):
    """Who said it's other way to play, a button of its own once the club has a line with an end to guess."""
    import quizzes
    from app import app, db, Quote, QuizRound
    monkeypatch.setattr(quizzes, '_quotes', lambda group: [])
    assert games(game='who_said').labels[0] == 'Play'
    with app.app_context():
        q = Quote(text="We'll always have Paris.", movie='Casablanca', character='Rick Blaine')
        db.session.add(q)
        db.session.commit()
        paris = q.id
    monkeypatch.setattr(quizzes, '_quotes', lambda group: [db.session.get(Quote, paris)])
    ana = games(game='who_said')
    assert ana.labels[:2] == ['Who said it', 'Finish the line']
    ana.press('Finish the line')
    assert ana.embed.title == 'Who said it, finish the line' and "“We'll always have …”" in ana.text and 'How does it end, in **CASABLANCA** (1942)?' in ana.text
    assert 'Rick' not in ana.text and ana.labels[:4] == ['A', 'B', 'C', 'D']
    with app.app_context():
        right = json.loads(QuizRound.query.one().state_json)['answer']
    ana.press('ABCD'[right])
    assert "“We'll always have Paris.”\nRick Blaine, in **CASABLANCA** (1942)" in ana.text and '**Paris** (yours)' in ana.text
    assert ana.press('Play again').embed.title == 'Who said it, finish the line' and "We'll always have …" in ana.text


def test_who_plays_them_once_its_over(bot):
    """Their names in the answers, and their photos on one picture, lettered like them."""
    import embeds
    r = {'kind': 'who_said', 'label': 'Who said it', 'each': 1, 'left_today': 4, 'done': True, 'last': {'right': True, 'paid': 1},
         'quote': 'Here’s looking at you, kid.', 'film': {'title': 'Casablanca', 'year': 1942}, 'options': ['Ilsa', 'Rick', 'Sam', 'Ugarte'],
         'answer': 1, 'picked': 1, 'players': [{'name': n, 'photo': 'x'} for n in ('Bea', 'Ann', 'Cy', 'Di')], 'sheet': '/api/poll-sheets/r5-a-b.jpg'}
    over = embeds.quiz_round_embed(r)
    assert '**B.** **Rick**, played by Ann (yours)' in over.description and '**A.** Ilsa, played by Bea' in over.description
    assert over.image.url.endswith('/api/poll-sheets/r5-a-b.jpg')
    plain = embeds.quiz_round_embed({**r, 'players': None, 'sheet': None})
    assert 'played by' not in plain.description and not plain.image.url


def test_a_game_the_club_turned_off(bot):
    ana = games().press('Quiz games')
    bot.switch(quizzes={'who_said': False})
    ana.press('Who said it')
    assert "isn't on" in ana.text and 'Who said it' not in ana.labels                             # the server says so


def test_any_kind_of_question_fits(bot):
    """A picture, four answers, and one more clue: the screen has no rules of its own about the game."""
    import embeds
    from features import menu, play
    r = {'id': 7, 'turn': '1', 'kind': 'still', 'label': 'Name the film', 'done': False, 'score': 0, 'earned': 0, 'each': 3,
         'by_step': True, 'left_today': 5, 'last': None, 'image': '/api/quizzes/still/7/abc-1.jpg', 'step': 1, 'steps': 3,
         'worth': 3, 'options': ['Vertigo (1958)', 'Psycho (1960)', 'The Birds (1963)', 'Rear Window (1954)']}
    e = embeds.quiz_round_embed(r)
    assert e.image.url.endswith('/api/quizzes/still/7/abc-1.jpg') and e.footer.text.startswith('Worth 3 🍿 now')
    labels = lambda x: [b.item.label for row in play.answers(x, lambda c: menu.to('quiz-say', c=c)) for b in row]
    assert labels(r) == ['A', 'B', 'C', 'D', 'Zoom out'] and labels({**r, 'step': 3}) == ['A', 'B', 'C', 'D']
    assert labels({**r, 'image': None})[-1] == 'Another line'
    assert menu.known('quiz-say')


def test_a_finished_round_marks_your_pick_and_the_answer(bot):
    import embeds
    r = {'kind': 'who_said', 'label': 'Who said it', 'each': 1, 'left_today': 4, 'done': False, 'last': None,
         'quote': 'Here’s looking at you, kid.', 'film': {'title': 'Casablanca', 'year': 1942}, 'options': ['Ilsa', 'Rick', 'Sam', 'Ugarte']}
    asked = embeds.quiz_round_embed({**r, 'picked': None}).description
    assert '**Rick**' not in asked and 'yours' not in asked                              # nothing's given away before
    body = embeds.quiz_round_embed({**r, 'done': True, 'answer': 1, 'picked': 3, 'last': {'right': False}}).description
    assert '**B.** **Rick**' in body and '**D.** Ugarte (yours)' in body and body.startswith('Not quite.')
    right = embeds.quiz_round_embed({**r, 'done': True, 'answer': 1, 'picked': 1, 'last': {'right': True, 'paid': 1}}).description
    assert '**B.** **Rick** (yours)' in right and right.startswith('Right. +1 🍿')


def test_buttons_from_before_the_menus(bot):
    """quiz:start and quiz:ans on a message already up open the menu on that round."""
    from app import app, QuizRound
    ana = lambda: FakeInteraction(uid=ANA, name='ana')
    old = lambda cid: press(bot.QuizButton, cid, ana(), item=discord.ui.Button(label='x')).last[2]['embed']
    assert old('quiz:start:who_said').title == 'Who said it'
    with app.app_context():
        r = QuizRound.query.one()
        rid, turn = r.id, __import__('quizzes').as_dict(r)['turn']
    assert '(yours)' in old(f'quiz:ans:{rid}:t{turn}:0').description
    assert '(yours)' in old(f'quiz:ans:{rid}:1').description                                 # over, and from before turns: how it went


def test_a_bingo_post_says_what_it_paid(bot):
    import embeds
    win = {'name': 'Ana', 'which': 'line', 'month_label': 'June'}
    assert embeds.bingo_win_embed({**win, 'kernels': 3}).description == '+3 🍿'
    assert embeds.bingo_win_embed(win).description is None                                       # one saved before it was kept


# ─── Emoji plot's puzzles ─────────────────────────────────────────────────────

@pytest.fixture
def puzzles(bot):
    """Emoji plot is on, and two puzzles are made: of the bot's first two films."""
    from app import app, db, EmojiPlot, Movie
    bot.switch(quizzes={'emoji': True})
    with app.app_context():
        films = Movie.query.filter(Movie.tmdb_id.isnot(None)).order_by(Movie.id).limit(2).all()
        db.session.add_all([EmojiPlot(key=f'tmdb:{m.tmdb_id}', emojis=e) for m, e in zip(films, ('🎩🐇🪄', '🚿🔪😱'))])
        db.session.commit()
    return bot


def make_organizer(uid):
    from app import app, db, GroupMembership, User
    with app.app_context():
        GroupMembership.query.filter_by(user_id=User.query.filter_by(discord_user_id=str(uid)).one().id).update({'role': 'organizer'})
        db.session.commit()


def test_an_organizer_checks_the_puzzles_one_at_a_time(puzzles):
    make_organizer(ANA)
    ana = Phone('ana', uid=ANA).open('club-settings').press('Games')
    assert 'Emoji puzzles' not in ana.labels                                               # not until the club asks for it
    puzzles.switch(emoji_approval=True)
    ana = Phone('ana', uid=ANA).open('club-settings').press('Games').press('Emoji puzzles')
    assert '🎩🐇🪄' in ana.text and '1 more to check' in ana.text and ana.labels[:2] == ['Use it', 'Leave it out'] and ana.menu.private
    ana.press('Leave it out')
    assert '🚿🔪😱' in ana.text and "the last one" in ana.text
    ana.press('Use it')
    assert 'Nothing to check' in ana.text and 'Use it' not in ana.labels
    assert '🚿🔪😱' in games(game='emoji').text


def test_only_the_clubs_own_organizers_check_them(puzzles):
    puzzles.switch(emoji_approval=True)
    bo = Phone('bo', uid=BO, manages=True).open('club-games')                              # runs the server, but the club's puzzles aren't theirs
    assert '[Games: tick any]' in bo.labels and 'Emoji puzzles' not in bo.labels
    bo.open('puzzles')
    assert 'Organizer access required' in bo.text and '🎩🐇🪄' not in bo.text


def test_a_member_suggests_one_and_an_organizer_says_yes(puzzles):
    """From Quiz games to Club settings, with who wrote it. Nothing's posted, and nobody's sent anything."""
    make_organizer(BO)
    ana = games().press('Quiz games').press('Suggest a puzzle')
    assert ana.menu.private and ana.labels[0] == 'Write one'
    ana.press('Write one').fill(f=first_film(), e='👽🚀 & 😱?')
    assert 'An organizer or admin will have a look.' in ana.text and '👽🚀😱' in ana.text and 'Waiting for a yes' in ana.text
    bo = Phone('bo', uid=BO).open('club-settings').press('Games').press('Emoji puzzles')                  # there with approval off, since one waits
    assert '👽🚀😱' in bo.text and 'Suggested by Ana' in bo.text and "the last one" in bo.text and bo.menu.private
    bo.press('Use it')
    assert "The AI's don't need approval" in bo.text and 'Use it' not in bo.labels
    assert not ana.channel.up and not bo.channel.up
    assert 'In the game' in Phone('ana', uid=ANA).open('suggest').text
    puzzles.switch(quizzes={'emoji': False})
    assert 'Suggest a puzzle' not in games().press('Quiz games').labels


def suggested(n=1, ok=True):
    """So many of Ana's, of the first films there are, the oldest first: their ids in the list."""
    from app import app, db, EmojiSuggestion, Movie, User
    with app.app_context():
        uid = User.query.filter_by(discord_user_id=str(ANA)).one().id
        rows = [EmojiSuggestion(group_id=1, user_id=uid, key=f'tmdb:{m.tmdb_id}', emojis='👽🚀😱', ok=ok)
                for m in Movie.query.filter(Movie.tmdb_id.isnot(None)).order_by(Movie.id).limit(n)]
        db.session.add_all(rows)
        db.session.commit()
        return [f'm{p.id}' for p in rows]


def test_an_organizer_takes_a_yes_back(puzzles):
    """It's there with nothing else to check, whoever wrote it, and even once they've left."""
    from app import app, db, GroupMembership, User
    make_organizer(BO)
    [one] = suggested()
    with app.app_context():
        GroupMembership.query.filter_by(user_id=User.query.filter_by(discord_user_id=str(ANA)).one().id).update({'status': 'removed'})
        db.session.commit()
    bo = Phone('bo', uid=BO).open('club-settings').press('Games').press('Emoji puzzles')
    assert 'Nothing to check' in bo.text and "Members' puzzles in the game: 1." in bo.text and bo.menu.private
    [option] = bo._list('Leave out one in the game')
    assert option.label.startswith('👽🚀😱 ') and (option.value, option.description) == (one, 'Suggested by Ana')
    bo.pick('Leave out one in the game', one)
    assert "It won't come up in new rounds." in bo.text and 'in the game' not in bo.text and not bo.channel.up
    assert 'Emoji puzzles' not in Phone('bo', uid=BO).open('club-games').labels                       # nothing left to do there
    assert '👽🚀😱' not in games(Phone('bo', uid=BO), game='emoji').text


def test_one_waits_while_others_are_in_the_game(puzzles):
    make_organizer(BO)
    ids = suggested(27)
    from app import app, db, EmojiSuggestion
    with app.app_context():
        EmojiSuggestion.query.filter_by(id=int(ids[0][1:])).update({'ok': None})
        db.session.commit()
    bo = Phone('bo', uid=BO).open('puzzles')
    assert bo.labels[:2] == ['Use it', 'Leave it out'] and "Members' puzzles in the game: 26." in bo.text and 'The rest are on the site.' in bo.text
    assert [value for _, value in bo.options('Leave out one in the game')] == ids[:1:-1]                 # the 25 newest, a list's most
    bo.press('Leave it out')
    assert 'Nothing to check' in bo.text and "Members' puzzles in the game: 26." in bo.text


def first_film():
    from app import app, Movie
    with app.app_context():
        m = Movie.query.filter(Movie.tmdb_id.isnot(None)).order_by(Movie.id).first()
        return f'{m.title} ({m.release_year})' if m.release_year else m.title


def test_with_three_waiting_you_can_still_change_one(puzzles):
    from app import app, Movie
    with app.app_context():
        films = [f'{m.title} ({m.release_year})' for m in Movie.query.filter(Movie.tmdb_id.isnot(None), Movie.release_year.isnot(None)).order_by(Movie.id).limit(4)]
    ana = Phone('ana', uid=ANA).open('suggest')
    for f in films[:3]:
        ana.press('Write one').fill(f=f, e='👽🚀😱')
    assert 'as many waiting as you can' in ana.text
    ana.press('Write one').fill(f=films[3], e='🎩🐇🪄')
    assert 'You have 3 waiting for a yes.' in ana.text and '🎩🐇🪄' not in ana.text
    ana.press('Write it again').fill(f=films[0])
    assert '🎩🐇🪄' in ana.text and ana.text.count('Waiting for a yes') == 3


def test_what_you_typed_is_still_there_when_it_cant_go_in(puzzles):
    ana = Phone('ana', uid=ANA).open('suggest').press('Write one').fill(f='No Such Film', e='👽🚀😱')
    assert "isn't one of the films" in ana.text and ana.labels[0] == 'Write it again'
    ana.press('Write it again').fill(f=first_film())
    assert '👽🚀😱' in ana.text and 'Waiting for a yes' in ana.text
    ana = Phone('ana', uid=ANA).open('suggest').press('Write one').fill(f='x' * 200, e='&' * 60)          # too long for a button
    assert "isn't one of the films" in ana.text and ana.labels[0] == 'Write it again'


def test_with_none_approved_the_game_says_so(puzzles):
    puzzles.switch(emoji_approval=True)
    ana = games().press('Quiz games')
    assert 'No puzzles are approved yet.' in ana.text and 'Emoji plot' not in ana.labels
    assert 'No puzzles are approved yet.' in games(game='emoji').text


# ─── Name the film ──────────────────────────────────────────────────────────

def test_an_organizer_says_not_this_one(bot, monkeypatch):
    """After a still with the title in it. Members don't see it."""
    from app import app, db, Movie, PoolFilm
    from helpers import keep_stills
    keep_stills(monkeypatch)
    with app.app_context():                                                                  # whichever film it draws has a poster to show at the end
        for films in (Movie, PoolFilm):
            films.query.filter(films.poster_url.is_(None) | (films.poster_url == '')).update({'poster_url': 'https://image.tmdb.org/t/p/w500/any.jpg'}, synchronize_session=False)
        db.session.commit()
    bot.switch(quizzes={'still': True})
    ana = games(game='still').press('Play')
    assert 'Which film is this still from?' in ana.text and ana.menu.embeds[0].image.url.endswith('-1.jpg') and not ana.menu.embeds[0].thumbnail.url
    assert 'Not this one' not in ana.press('A').labels
    make_organizer(ANA)
    ana = games(game='still').press('Play').press('A')
    assert ana.menu.embeds[0].image.url.endswith('-3.jpg') and ana.menu.embeds[0].thumbnail.url and "It's **" in ana.text     # all of it, and the poster
    ana.press('Not this one')
    assert "won't come up again" in ana.text and ana.labels[:3] == ['Play again', 'Another game', 'Let it back in']
    ana.press('Let it back in')
    assert 'Not this one' in ana.labels


def test_name_the_film_from_its_cast(bot):
    """A button for each way there is; the faces as one picture, their names, and one more of them at a press."""
    import json as j
    from app import app, db, FilmFacts, _utcnow_naive
    import film_pool
    bot.switch(quizzes={'still': True})
    with app.app_context():
        for n, f in enumerate(f for f in film_pool.films('both')[1] if f.tmdb_id):
            cast = [[n * 5 + k, f'Player {n * 5 + k}', f'/p{n * 5 + k}.jpg', 'Role'] for k in range(5)]
            db.session.merge(FilmFacts(tmdb_id=f.tmdb_id, cast_json=j.dumps(cast), cast_names='\n'.join(c[1] for c in cast), stills_json='["/a.jpg"]', asked_at=_utcnow_naive()))
        db.session.commit()
    ana = games(game='still')
    assert ana.labels[:2] == ['Close-up', 'The cast']
    ana.press('The cast')
    assert 'Name the film, the cast' in ana.text and 'Which film are they all in?' in ana.text and ana.text.count('Player') == 1 and '/api/poll-sheets/r' in ana.embed.image.url
    ana.press('One higher up the bill')
    assert ana.text.count('Player') == 2 and 'Worth 3 🍿 now' in ana.text
    ana.press('A')
    assert ana.text.count('Player') == 5 and "It's **" in ana.text and 'Play again' in ana.labels and 'Not this one' not in ana.labels
