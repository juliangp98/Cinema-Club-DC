"""Trivia in Discord: today's question and more whenever you like, privately, one try each.
(The question in #movies is test_bot_game_posts.py.)"""
import asyncio
import itertools

import pytest

from discord_phone import Phone
from helpers import FakeInteraction, all_linked_present, client, press

ANA = 9601


@pytest.fixture
def bot(bot):
    """Ana is in the home club; Adm is its admin."""
    from app import app, db, Group, GroupMembership, User
    from features import posting
    asyncio.run(posting.load_kinds())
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


def right(slot='daily'):
    """The letter of the right answer to the newest question."""
    from app import app, TriviaQuestion
    with app.app_context():
        q = TriviaQuestion.query.order_by(TriviaQuestion.id.desc()).first()
        return 'ABCD'[__import__('json').loads(q.options_json).index(q.answer) if isinstance(q.answer, str) else q.answer]


def wrong():
    return next(x for x in 'ABCD' if x != right())


def test_off_until_the_club_turns_it_on(bot):
    ana = Phone('ana', uid=ANA).open('trivia')
    assert ana.text.endswith(bot.TRIVIA_OFF_MSG)
    assert trivia().also[0].text.startswith("That game isn't on in this club.")


def test_todays_question_privately_once(bot):
    bot.switch(trivia_enabled=True)
    ana = trivia()
    assert ana.embed.title == 'Question of the day' and ana.labels[:4] == ['A', 'B', 'C', 'D'] and '🧠' not in ana.text
    question = ana.menu.said['view']
    ana.press(wrong())
    assert 'Not quite. It was **' in ana.text and '(yours)' in ana.text and "You're the first to answer." in ana.text
    assert not any(x in ana.labels for x in ('A', 'Any level')) and not any('Post' in x for x in ana.labels)     # no answer in the channel, ever
    ana.menu.said['view'] = question
    ana.press(right())
    assert 'already answered' in ana.words and 'Not quite.' in ana.embed.description                              # one try
    ana = trivia()
    assert "You missed today's question. There's a new one tomorrow." in ana.text
    assert ana.press("Today's question").embed.title == 'Question of the day' and '(yours)' in ana.text


def test_a_right_answer_says_what_it_earned(bot):
    from app import app, TriviaQuestion
    bot.switch(trivia_enabled=True)
    ana = trivia()
    ana.press(right())
    with app.app_context():
        q = TriviaQuestion.query.one()
        worth = __import__('trivia').worth(q.slot, q.difficulty)
    assert "Right, it's **" in ana.text and f'+{worth} 🍿' in ana.text and "There's a new one tomorrow." in ana.text


def test_another_whenever_you_like_at_any_level(bot, monkeypatch):
    """Any level, Easy, Medium or Hard. One that's still to answer comes back rather than a new one."""
    import trivia as rules
    from app import app, TriviaQuestion
    bot.switch(trivia_enabled=True, trivia_anytime=True)
    made, real = itertools.chain(['easy', 'medium', 'hard'], itertools.repeat('easy')), rules.make_question
    monkeypatch.setattr(rules, 'make_question', lambda *a, **k: (lambda q: q and {**q, 'difficulty': next(made)})(real(*a, **k)))
    ana = trivia()
    ana.press('A')                                                                       # today's first
    assert ana.labels[:4] == ['Any level', 'Easy', 'Medium', 'Hard']
    ana.press('Hard')
    asked = ana.embed.description
    assert ana.embed.title == 'Trivia' and ana.labels[:4] == ['A', 'B', 'C', 'D']
    with app.app_context():
        assert TriviaQuestion.query.filter(TriviaQuestion.slot != 'daily').one().difficulty == 'hard'
    assert trivia().embed.description == asked                                           # still waiting
    ana.press(right())
    assert '+2 🍿' in ana.text and 'tomorrow' not in ana.text
    ana.press('Any level')
    assert ana.embed.description != asked and ana.labels[:4] == ['A', 'B', 'C', 'D']


def test_what_an_anytime_question_earned_stops_at_the_days_cap(bot, monkeypatch):
    import trivia as rules
    bot.switch(trivia_enabled=False, trivia_anytime=True)
    real = rules.make_question
    monkeypatch.setattr(rules, 'make_question', lambda *a, **k: (lambda q: q and {**q, 'difficulty': 'hard'})(real(*a, **k)))
    ana, said = trivia(), []
    for _ in range(4):
        ana.press('Any level').press(right())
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
    assert "That was an earlier day's question" in it.last[1] and it.last[2]['embed'].title == 'Question of the day'


def test_buttons_already_in_the_channel_and_in_old_messages(bot):
    bot.switch(trivia_enabled=True, trivia_anytime=True)
    from app import app, TriviaQuestion
    trivia()
    with app.app_context():
        qid = TriviaQuestion.query.one().id
    it = FakeInteraction(uid=ANA, name='ana')
    press(bot.TriviaButton, f'trivia:{qid}:0', it)
    assert it.last[2]['embed'].title == 'Question of the day' and '(yours)' in it.last[2]['embed'].description
    for cid in ('trivia:more', 'trivia:more:hard'):
        it = FakeInteraction(uid=ANA, name='ana')
        press(bot.TriviaMoreButton, cid, it)
        assert it.last[2]['embed'].title == 'Trivia', cid


def test_my_kernels_explains_trivia_when_its_on(bot):
    def how():
        it = FakeInteraction(uid=ANA, name='ana')
        press(bot.PlayButton, 'play:kernels', it)
        return {f.name: f.value for f in it.last[2]['embed'].fields}['How to earn']
    bot.switch(trivia_enabled=True)
    assert 'Trivia question of the day: **+1** easy · **+2** medium · **+3** hard' in how() and 'Anytime' not in how()
    bot.switch(trivia_anytime=True)
    assert 'Anytime trivia: **+1** easy · **+1** medium · **+2** hard each, up to 5 a day' in how()


def test_a_question_someone_asked_for_is_only_theirs(bot):
    bot.switch(trivia_enabled=True, trivia_anytime=True)
    ana = trivia()
    ana.press('A').press('Any level')
    asked, at = ana.embed.description, ana.at
    bo = Phone('bo', uid=9602).open('asked', q=at.partition('=')[2])
    assert bo.at == 'trivia' and bo.embed.description != asked
