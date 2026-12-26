"""Turning CinemaBot's answers off for a club (backend/bot_talk.py), from Discord or from Club settings."""
from datetime import datetime, timedelta

import pytest

import full_club
from helpers import H, client


@pytest.fixture
def i():
    return full_club.build()


def test_how_long_each_lasts(i):
    from app import app, db, Group
    import bot_talk
    with app.app_context():
        g = db.session.get(Group, 1)
        now = datetime(2026, 12, 26, 20, 0)                                                     # 3 PM in DC
        for how, till in (('15m', now + timedelta(minutes=15)), ('1h', now + timedelta(hours=1)), ('morning', datetime(2026, 12, 27, 14, 0)), ('off', bot_talk.FOREVER), ('on', None)):
            bot_talk.choose(g, how, now)
            assert g.chat_off_until == till and bot_talk.off(g, now) is (till is not None), how
        bot_talk.choose(g, 'morning', datetime(2026, 12, 27, 6, 0))                              # 1 AM: this morning's 9
        assert g.chat_off_until == datetime(2026, 12, 27, 14, 0) and not bot_talk.off(g, datetime(2026, 12, 27, 14, 0))
        bot_talk.choose(g, 'morning', datetime(2027, 3, 14, 5, 0))                               # midnight, the night the clocks go forward: 9 is 9
        assert g.chat_off_until == datetime(2027, 3, 14, 13, 0)
        bot_talk.choose(g, 'a while')
        assert g.chat_off_until == datetime(2027, 3, 14, 13, 0)


def test_who_may_and_what_the_bot_hears(i):
    from app import app, db, Group
    bot, who = client(), lambda name: {'group_id': 1, 'discord_user_id': str(full_club.PEOPLE[name][0])}
    on = lambda: bot.get('/api/internal/bot-chat?group_id=1', headers=H).json
    assert on() == {'on': True, 'until': None}
    assert bot.post('/api/internal/club-settings', json={**who('Wilhelmina'), 'bot_chat': 'off'}, headers=H).status_code == 403 and on()['on']
    assert bot.post('/api/internal/bot-chat', json={**who('Wilhelmina'), 'how': 'off'}, headers=H).status_code == 409 and on()['on']
    said = bot.post('/api/internal/club-settings', json={**who('Orsolya'), 'bot_chat': '1h'}, headers=H).json
    assert said['bot_chat'] == on() and not on()['on'] and on()['until'] and [k for k, _ in said['chat_choices']] == ['15m', '1h', 'morning', 'off']
    assert bot.post('/api/internal/club-settings', json={**who('Wilhelmina'), 'is_admin': True, 'bot_chat': 'on'}, headers=H).status_code == 200 and on()['on']
    assert bot.get('/api/internal/bot-chat?group_id=999', headers=H).json['on'] is False
    with app.app_context():
        assert db.session.get(Group, 1).to_dict()['bot_chat'] == {'on': True, 'until': None}


def test_off_the_ai_writes_no_quotes_either(i, monkeypatch):
    from app import app, db, Group
    import quote_replies
    import bot_talk
    allowed = []
    monkeypatch.setattr(quote_replies, 'reply', lambda group, text, earlier, may_write: (allowed.append(may_write), (None, True))[1])
    say = lambda: client().post('/api/internal/quotes/named', json={'group_id': 1, 'text': 'heat', 'write': True}, headers=H)
    say()
    with app.app_context():
        bot_talk.choose(db.session.get(Group, 1), 'off')
        db.session.commit()
    say()
    assert allowed == [True, False]


def test_anybodys_is_for_longer_and_never_for_less(i):
    from app import app, db, Group
    import bot_talk
    now = datetime(2026, 12, 26, 20, 0)
    with app.app_context():
        g = db.session.get(Group, 1)
        assert bot_talk.ask(g, '1h', '71', now) is None and g.chat_off_by == '71'
        assert 'already' in bot_talk.ask(g, '15m', '72', now) and g.chat_off_until == now + timedelta(hours=1)
        assert bot_talk.ask(g, 'morning', '72', now) is None and g.chat_off_by == '72'                       # longer, and theirs now
        assert 'turned it off' in bot_talk.ask(g, 'on', '71', now) and bot_talk.off(g, now)
        assert bot_talk.ask(g, '15m', '72', now) is None and g.chat_off_until == now + timedelta(minutes=15)    # whoever did it can change their mind
        bot_talk.choose(g, '15m', now)                                                                     # by whoever runs the club
        assert bot_talk.ask(g, '1h', '71', now) is None and g.chat_off_by is None and bot_talk.ask(g, 'on', '71', now)
        assert bot_talk.ask(g, 'off', '71', now) and bot_talk.ask(g, 'a while', '71', now)
        assert bot_talk.ask(g, 'on', '71', now + timedelta(hours=2)) is None                                   # it's back by itself: nothing in the way


def test_a_deleted_account_isnt_who_did_it(i):
    from app import app, db, Group
    import bot_talk
    with app.app_context():
        g = db.session.get(Group, 1)
        bot_talk.ask(g, '1h', '71')
        db.session.commit()
        bot_talk.forget('71')
        db.session.commit()
        assert g.chat_off_by is None and bot_talk.off(g)
