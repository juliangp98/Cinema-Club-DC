"""Trivia in Discord: today's question and more whenever you like, privately, one try each.
(The question in #movies is test_bot_game_posts.py.)"""
import asyncio

import pytest

from discord_phone import Phone
from helpers import FakeInteraction, all_linked_present, client, press

ANA = 9601


FILMS = ['Vertigo', 'Heat', 'Alien', 'Stalker']
IMG = 'https://image.tmdb.org/t/p/w500/'


def made(**q):
    """A question as question_kinds.py makes them."""
    return {'kind': 'first', 'prompt': 'Which came out first?', 'options': FILMS, 'answer': 0, 'shape': None, 'ref': str(q), 'movie_id': None,
            'tmdb_id': None, 'difficulty': 'medium', 'show': None, **q}


@pytest.fixture
def bot(bot, monkeypatch):
    """Ana is in the home club; Adm is its admin. Its questions have four answers, until `bot.asks` says which one's next."""
    import trivia as rules
    from app import app, db, Group, GroupMembership, User
    from features import posting
    asyncio.run(posting.load_kinds())
    bot.next, numbers = None, iter(range(1, 99))
    monkeypatch.setattr(rules, 'make_question', lambda *a, level=None, **k: bot.next or made(
        prompt=f'Which came out first? Number {next(numbers)}', difficulty=level or 'medium'))

    def asks(**q):
        """Today's question is this one."""
        bot.next = made(**q)
        bot.switch(trivia_enabled=True)
    bot.asks = asks
    with app.app_context():
        ana, adm = User(name='Ana', discord_user_id=str(ANA), is_active=True), User(name='Adm', email='adm@t.test', is_active=True)
        db.session.add_all([ana, adm])
        db.session.flush()
        db.session.add_all([GroupMembership(user_id=ana.id, group_id=1, status='active'),
                            GroupMembership(user_id=adm.id, group_id=1, status='active', role='admin')])
        db.session.commit()
        admin, slug = adm.id, db.session.get(Group, 1).slug
    all_linked_present()

    def switch(**on):
        assert client(admin).put(f'/api/groups/{slug}', json=on).status_code == 200
    bot.switch = switch
    return bot


def trivia(who=None):
    from features import play
    return (who or Phone('ana', uid=ANA)).type(play.play, game='trivia')


RIGHT, WRONG = 'A', 'B'                                       # made() has the first one right


def test_off_until_the_club_turns_it_on(bot):
    ana = Phone('ana', uid=ANA).open('trivia')
    assert ana.text.endswith(bot.TRIVIA_OFF_MSG)
    assert trivia().also[0].text.startswith("That game isn't on in this club.")


def test_todays_question_privately_once(bot):
    bot.switch(trivia_enabled=True)
    ana = trivia()
    assert ana.embed.title == 'Question of the day: which came first' and ana.labels[:4] == ['A', 'B', 'C', 'D'] and '🧠' not in ana.text
    question = ana.menu.said['view']
    ana.press(WRONG)
    assert 'It was Vertigo.' in ana.text and '**B.** Heat (yours)' in ana.text and '**A.** **Vertigo**\n' in ana.text and "You're the first to answer." in ana.text
    assert not any(x in ana.labels for x in ('A', 'Any level')) and not any('Post' in x for x in ana.labels)     # no answer in the channel, ever
    ana.menu.said['view'] = question
    ana.press(RIGHT)
    assert 'already answered' in ana.words and 'It was Vertigo.' in ana.embed.description                              # one try
    ana = trivia()
    assert "You missed today's question. There's a new one tomorrow." in ana.text
    assert ana.press("Today's question").embed.title.startswith('Question of the day') and '(yours)' in ana.text


def test_a_right_answer_says_what_it_earned(bot):
    from app import app, TriviaQuestion
    bot.switch(trivia_enabled=True)
    ana = trivia()
    ana.press(RIGHT)
    with app.app_context():
        q = TriviaQuestion.query.one()
        worth = __import__('trivia').worth(q.slot, q.difficulty)
    assert f'Right. +{worth} 🍿' in ana.text and "There's a new one tomorrow." in ana.text


def test_another_whenever_you_like_at_any_level(bot):
    """Any level, Easy, Medium or Hard. One that's still to answer comes back rather than a new one."""
    from app import app, TriviaQuestion
    bot.switch(trivia_enabled=True, trivia_anytime=True)
    ana = trivia()
    ana.press('A')                                                                       # today's first
    assert ana.labels[:4] == ['Any level', 'Easy', 'Medium', 'Hard']
    ana.press('Hard')
    asked = ana.embed.description
    assert ana.embed.title == 'Trivia: which came first' and ana.labels[:4] == ['A', 'B', 'C', 'D']
    with app.app_context():
        assert TriviaQuestion.query.filter(TriviaQuestion.slot != 'daily').one().difficulty == 'hard'
    assert trivia().embed.description == asked                                           # still waiting
    ana.press(RIGHT)
    assert '+2 🍿' in ana.text and 'tomorrow' not in ana.text
    ana.press('Any level')
    assert ana.embed.description != asked and ana.labels[:4] == ['A', 'B', 'C', 'D']


def test_what_an_anytime_question_earned_stops_at_the_days_cap(bot, monkeypatch):
    import trivia as rules
    bot.switch(trivia_enabled=False, trivia_anytime=True)
    plain = rules.make_question
    monkeypatch.setattr(rules, 'make_question', lambda *a, **k: {**plain(*a, **k), 'difficulty': 'hard'})
    ana, said = trivia(), []
    for _ in range(4):
        ana.press('Any level').press(RIGHT)
        said.append(next((n for n in (2, 1) if f'+{n} 🍿' in ana.text), 0))
    assert said == [2, 2, 1, 0]                                                          # five a day


def test_yesterdays_question_cant_be_answered_today(bot):
    """The buttons under an old question in the channel: today's instead, and why."""
    from datetime import timedelta
    from app import app, db, TriviaQuestion
    bot.switch(trivia_enabled=True)
    trivia()
    with app.app_context():
        q = TriviaQuestion.query.one()
        q.day, qid = q.day - timedelta(days=1), q.id
        db.session.commit()
    it = FakeInteraction(uid=ANA, name='ana')
    press(bot.TriviaButton, f'trivia:{qid}:0', it)
    assert "That was an earlier day's question" in it.last[1] and it.last[2]['embed'].title.startswith('Question of the day')


def test_buttons_already_in_the_channel_and_in_old_messages(bot):
    bot.switch(trivia_enabled=True, trivia_anytime=True)
    from app import app, TriviaQuestion
    trivia()
    with app.app_context():
        qid = TriviaQuestion.query.one().id
    it = FakeInteraction(uid=ANA, name='ana')
    press(bot.TriviaButton, f'trivia:{qid}:0', it)
    assert it.last[2]['embed'].title.startswith('Question of the day') and '(yours)' in it.last[2]['embed'].description
    for cid in ('trivia:more', 'trivia:more:hard'):
        it = FakeInteraction(uid=ANA, name='ana')
        press(bot.TriviaMoreButton, cid, it)
        assert it.last[2]['embed'].title.startswith('Trivia'), cid


def test_my_kernels_explains_trivia_when_its_on(bot):
    def how():
        it = FakeInteraction(uid=ANA, name='ana')
        press(bot.PlayButton, 'play:kernels', it)
        return {f.name: f.value for f in it.last[2]['embed'].fields}['The games in /play']
    bot.switch(trivia_enabled=True)
    assert 'Trivia question of the day: **+1** easy · **+2** medium · **+3** hard' in how() and 'Anytime' not in how()
    bot.switch(trivia_anytime=True)
    assert 'Anytime trivia: **+1** easy · **+1** medium · **+2** hard each, up to 5 a day' in how()


def test_my_kernels_opens_with_every_game_on(bot):
    """Discord takes 1024 characters in a field, and the list of what pays is longer than that."""
    import quizzes
    bot.switch(trivia_enabled=True, trivia_anytime=True, bingo_enabled=True, quizzes=dict.fromkeys(quizzes.GAMES, True))
    ana = Phone('ana', uid=ANA).open('my-kernels')
    assert all(name in ana.text for name in ('Check in after a screening', 'Anytime trivia', *(g[0] for g in quizzes.GAMES.values())))


def test_a_question_someone_asked_for_is_only_theirs(bot):
    bot.switch(trivia_enabled=True, trivia_anytime=True)
    ana = trivia()
    ana.press('A').press('Any level')
    asked, at = ana.embed.description, ana.at
    bo = Phone('bo', uid=9602).open('asked', q=at.partition('=')[2])
    assert bo.at == 'trivia' and bo.embed.description != asked


# ─── Questions that aren't four texts ─────────────────────────────────────────

def order(*said):
    import questions
    return {'kind': 'order', 'shape': 'order', 'prompt': 'Put these in order, oldest first.', 'answer': questions.number_of(list(said)),
            'show': {'notes': ['1958', '1995', '1979', '1960']}}


def test_putting_in_order_is_pressed_in_order(bot):
    """Where they've got to is in the buttons (discord_phone.py rebuilds each from its id, as after a restart)."""
    bot.asks(**order(0, 3, 2, 1))
    ana = trivia()
    assert ana.embed.title == 'Question of the day: put in order' and ana.labels[:6] == [*'ABCD', 'Undo', 'Submit']
    off = lambda: [i.item.label for i in ana.menu.items[:6] if i.item.disabled]
    assert 'Press the letters in order, first to last.' in ana.text and '1958' not in ana.text and off() == ['Undo', 'Submit']
    ana.press('A').press('B')
    assert '**A.** Vertigo (1st)' in ana.text and '**B.** Heat (2nd)' in ana.text and 'Two placed, two to go.' in ana.text
    assert off() == ['A', 'B', 'Submit']
    ana.press('Undo')
    assert 'Heat (2nd)' not in ana.text and 'One placed, three to go.' in ana.text
    ana.press('D').press('C').press('B')
    assert 'All placed. Submit it, or undo one.' in ana.text and 'Right.' not in ana.text and off() == list('ABCD')
    ana.press('Undo').press('B').press('Submit')
    assert '**1.** Vertigo, 1958\n**2.** Stalker, 1960\n**3.** Alien, 1979\n**4.** Heat, 1995' in ana.text and 'Right. +2 🍿' in ana.text
    assert 'you had it' not in ana.text


def test_an_order_thats_wrong_says_where_you_had_each(bot):
    bot.asks(**order(0, 3, 2, 1))
    ana = trivia().press('D').press('A').press('C').press('B').press('Submit')
    assert '**1.** Vertigo, 1958 (you had it 2nd)\n**2.** Stalker, 1960 (you had it 1st)\n**3.** Alien, 1979\n' in ana.text and '\nNot quite.\n' in ana.text


def test_the_channels_first_press_opens_your_own_copy(bot):
    """To put in order takes four: the first is kept, and nobody else sees the rest."""
    from datetime import timedelta
    from app import app, db, TriviaAnswer, TriviaQuestion
    bot.asks(**order(0, 3, 2, 1))
    trivia()
    with app.app_context():
        q = TriviaQuestion.query.one()
        asked = __import__('trivia').as_dict(q)

        async def post():
            return [i.custom_id for i in bot.trivia_view(asked).children]
        ids = asyncio.run(post())
        assert ids == [f'trivia:{q.id}:{n}o' for n in range(4)]
    it = FakeInteraction(uid=ANA, name='ana')
    press(bot.TriviaButton, ids[3], it)
    assert it.sent[0][0] == 'defer' and it.sent[0][2]['ephemeral'] and '**D.** Stalker (1st)' in it.last[2]['embed'].description
    with app.app_context():
        assert not TriviaAnswer.query.count()
        TriviaQuestion.query.one().day -= timedelta(days=1)
        db.session.commit()
    it = FakeInteraction(uid=ANA, name='ana')
    press(bot.TriviaButton, ids[3], it)
    assert it.last[1] == "That was an earlier day's question. Here's today's." and '(1st)' not in it.last[2]['embed'].description


def test_a_place_that_isnt_one_is_left_out(bot):
    """An address that's been cut short, or is another question's."""
    from features import play
    four, three = {'shape': 'order', 'options': FILMS}, {'shape': 'order', 'options': FILMS[:3]}
    assert [play.placed(four, o) for o in ('', '20', '201', '2013', '22', '7', 'x')] == [[], [2, 0], [2, 0, 1], [2, 0, 1, 3], [], [], []]
    assert play.placed(three, '3') == [] and play.placed({'shape': 'pick', 'options': FILMS}, '2') == []


def test_two_truths_and_a_lie(bot):
    bot.asks(kind='lie', prompt='Heat: two of these are true. Which is the lie?', options=['It came out in 1995', 'It runs 1h 33m', 'Dee Rector directed it'],
             answer=1, show={'notes': [None, 'The lie. It runs 2h 50m.', None]})
    ana = trivia()
    assert ana.labels[:3] == ['A', 'B', 'C'] and 'D' not in ana.labels and '2h 50m' not in ana.text
    ana.press('C')
    assert '**B.** **It runs 1h 33m**\n-# The lie. It runs 2h 50m.\n**C.** Dee Rector directed it (yours)' in ana.text and '\nThat one’s true.\n' in ana.text


def test_before_or_after_says_so_on_its_buttons(bot):
    bot.asks(kind='higher_lower', prompt='Heat came out in 1995. Did Alien come out before or after it?', options=['Before', 'After'],
             show={'more': 'Alien came out in 1979.'})
    ana = trivia()
    assert ana.labels[:2] == ['Before', 'After'] and '**' not in ana.embed.description
    ana.press('After')
    assert '**Before**\nAfter (yours)\n\nNot quite.\nAlien came out in 1979.' in ana.text


@pytest.fixture
def films(bot):
    """Four films with posters, and Heat's cast; what question_pictures.py calls each."""
    from app import app, db, FilmFacts, Movie, _utcnow_naive
    with app.app_context():
        rows = [Movie(title=t, tmdb_id=970000 + n, poster_url=f'{IMG}p{n}.jpg') for n, t in enumerate(FILMS)]
        db.session.add_all([*rows, FilmFacts(tmdb_id=970001, directors_json='[]', cast_json='[[1, "Ada Reel", "/f00.jpg", "Sue"]]', cast_names='',
                                             asked_at=_utcnow_naive(), tries=1)])
        db.session.commit()
        return [f'film:{m.id}' for m in rows]


def test_posters_are_one_picture_and_the_names_are_in_the_message(bot, films):
    bot.asks(kind='poster', prompt='Which of these did Dee Rector direct?', answer=1, show={'beside': films})
    ana = trivia()
    sheet = ana.embed.image.url
    assert sheet.startswith(f'{bot.embeds.SITE_URL}/api/poll-sheets/t') and not any(f.lower() in sheet.lower() for f in FILMS)
    assert all(f'**{x}.** {f}' in ana.text for x, f in zip('ABCD', FILMS))
    ana.press('B')
    assert ana.embed.image.url == sheet and ana.embed.thumbnail.url is None


def test_a_question_whose_posters_cant_all_be_shown_is_words(bot, films):
    from app import app, db, Movie
    with app.app_context():
        Movie.query.filter_by(title='Heat').one().poster_url = None
        db.session.commit()
    bot.asks(kind='poster', prompt='Which of these did Dee Rector direct?', answer=1, show={'beside': films})
    ana = trivia()
    assert ana.embed.image.url is None and ana.embed.thumbnail.url is None and '**B.** Heat' in ana.text


def test_a_photo_and_what_it_says_without_one(bot, films):
    face = {'kind': 'face', 'prompt': 'Who’s this?', 'options': ['Ada Reel', 'Bob Foley', 'Cy Lens', 'Di Klieg']}
    bot.asks(**face, show={'above': ['person:1:970001'], 'instead': 'They’re in Heat (1995)', 'more': 'Ada Reel is in Heat.'})
    ana = trivia()
    assert ana.embed.image.url == 'https://image.tmdb.org/t/p/h632/f00.jpg' and 'Heat' not in ana.text
    ana.press('A')
    assert 'Ada Reel is in Heat.' in ana.text and ana.embed.image.url
    from app import app, db, FilmFacts, TriviaAnswer
    with app.app_context():
        TriviaAnswer.query.delete()
        FilmFacts.query.delete()
        db.session.commit()
    ana = trivia()
    assert ana.embed.image.url is None and '-# They’re in Heat (1995).' in ana.text


def test_a_film_a_question_names_is_beside_it(bot, films):
    bot.asks(kind='lie', prompt='Heat: two of these are true. Which is the lie?', options=['a', 'b', 'c'], show={'above': films[1:2]})
    assert trivia().embed.thumbnail.url == f'{IMG}p1.jpg'
