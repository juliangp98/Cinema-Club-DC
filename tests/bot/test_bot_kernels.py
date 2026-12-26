"""Kernels in Discord (R10b): My kernels on /play (your total, where it
came from, this week's allowance, how to earn), the breakdown under /leaderboard
and on /profile. (Giving them to someone: test_bot_profile.py.)"""
import asyncio
from datetime import datetime, timedelta

import pytest

from helpers import press as tap, FakeInteraction, all_linked_present, client, patch_bot_api, setup_db


@pytest.fixture
def bot():
    """Ana (9401) said she was going to a screening yesterday and checked in;
    Bo (9402) gave her 2 kernels for it."""
    from app import app, db, Attendance, GroupMembership, Movie, RSVP, Showtime, Theatre, User
    setup_db()
    with app.app_context():
        ana = User(name='Ana', discord_user_id='9401', is_active=True)
        bo = User(name='Bo', discord_user_id='9402', email='bo@k.test', is_active=True)
        m = Movie(title='KERNEL NIGHT')
        db.session.add_all([ana, bo, m])
        db.session.flush()
        for u in (ana, bo):
            db.session.add(GroupMembership(user_id=u.id, group_id=1, status='active'))
        s = Showtime(movie_id=m.id, theatre_id=Theatre.query.filter_by(slug='afi').first().id,
                     start_time=datetime.now() - timedelta(days=1))
        db.session.add(s)
        db.session.flush()
        db.session.add(RSVP(user_id=ana.id, showtime_id=s.id, group_id=1, status='going'))
        db.session.add(Attendance(user_id=ana.id, showtime_id=s.id, status='went', source='discord',
                                  answered_at=datetime.utcnow()))
        db.session.commit()
        ids = (ana.id, bo.id, s.id)
    for _ in range(2):
        assert client(ids[1]).post('/api/kernels/toss', json={'group_id': 1, 'showtime_id': ids[2], 'user_id': ids[0],
                                                              'delta': 1}).status_code == 200
    all_linked_present()
    return patch_bot_api()


def test_kernels_shows_the_total_and_how_to_earn(bot):
    it = FakeInteraction(uid=9401, name='ana')
    tap(bot.PlayButton, 'play:kernels', it)
    _, _, kw = it.last
    e = kw['embed']
    assert it.sent[0] == ('defer', None, {'ephemeral': True, 'thinking': True}) and e.title == 'Your kernels: 19'
    assert e.description == 'polls 0 · going out 7 · from members 2 · to start with 10'
    fields = {f.name: f.value for f in e.fields}
    assert fields['Going out'].startswith('Checked in +5 · at home +0 · planned it +2')
    assert fields['This week'].startswith('10 to give, 3 to take')
    assert '**+5**' in fields['How to earn'] and 'up to 10 a week' in fields['How to earn']


def test_kernels_without_an_account(bot):
    from features import shared
    it = FakeInteraction(uid=5555, name='nobody', guild_id=None)        # a DM: they're in no club the bot knows of
    tap(bot.PlayButton, 'play:kernels', it)
    assert it.last[2]['embed'].description == shared.NO_CLUB_MSG


def choice(value):
    from types import SimpleNamespace
    return SimpleNamespace(value=value)


def test_a_leaderboard_is_names_and_numbers(bot):
    """Films this month unless you say otherwise; My kernels under it says where yours came from."""
    from discord_phone import Phone
    from features import posting
    asyncio.run(posting.load_kinds())
    bo = Phone('bo', uid=9402).type(bot.leaderboard, by=choice('kernels'), period=choice('all'))
    [post] = bo.channel.up                                                                  # it starts in the channel
    assert post.said['embed'].title == 'Kernels · All time' and post.said['embed'].description == '1\\. **Ana** 19' and post.labels == ['My kernels']
    ana = Phone('ana', uid=9401, channel=bo.channel).press('My kernels', on=post)
    assert ana.embed.title == 'Your kernels: 19' and ana.menu.private and len(bo.channel.up) == 1
    alone = Phone('bo', uid=9402).type(bot.leaderboard, show=choice('me'))                  # or not
    assert alone.channel.up == [] and alone.at == 'leaderboard' and alone.chosen('What to count') == ['Films watched']


def test_two_in_first_are_both_first():
    """Discord numbers a list again as it draws it ("1. 1. 3." comes out 1, 2, 3), so none of these may be one."""
    import re

    import embeds
    rows = [{'user': {'name': n}, 'place': place, 'kernels': k} for n, place, k in (('Ana', 1, 9), ('Bo', 1, 9), ('Cy', 3, 4))]
    lines = embeds.leaderboard_embed({'rows': rows}, 'kernels', 'all', datetime(2026, 12, 23)).description.split('\n')
    assert lines == ['1\\. **Ana** 9', '1\\. **Bo** 9', '3\\. **Cy** 4'] and not [x for x in lines if re.match(r'\s*\d+[.)] ', x)]


def test_the_first_three_are_in_gold():
    """All three or none of them, and two in first both have the 1."""
    import embeds
    import icon_set
    rows = [{'user': {'name': n}, 'place': place, 'kernels': 9 - place} for n, place in (('Ana', 1), ('Bo', 1), ('Cy', 3), ('Di', 4))]
    board = lambda: embeds.leaderboard_embed({'rows': rows}, 'kernels', 'all', datetime(2026, 12, 23)).description.split('\n')
    icon_set._have.update(place_1='<:cc_place_1_0000:1>', place_3='<:cc_place_3_0000:3>')
    assert board() == ['1\\. **Ana** 8', '1\\. **Bo** 8', '3\\. **Cy** 6', '4\\. **Di** 5']
    icon_set._have.update(place_2='<:cc_place_2_0000:2>')
    assert board() == ['<:cc_place_1_0000:1> **Ana** 8', '<:cc_place_1_0000:1> **Bo** 8', '<:cc_place_3_0000:3> **Cy** 6', '4\\. **Di** 5']


def test_the_film_leaderboard():
    import embeds
    from datetime import datetime
    now = datetime(2026, 12, 23)
    board = {'rows': [{'user': {'name': 'Ben'}, 'place': 1, 'films': 12, 'theatre': 7}, {'user': {'name': 'Ana'}, 'place': 2, 'films': 3, 'theatre': 3}],
             'hidden': 2}
    e = embeds.leaderboard_embed(board, 'films', 'month', now)
    assert (e.title, e.description) == ('December', '1\\. **Ben** 12 (7 at the theatre)\n2\\. **Ana** 3 (3 at the theatre)')
    assert e.footer.text == 'And 2 more'
    out = embeds.leaderboard_embed({'rows': board['rows'][1:]}, 'films', 'year', now)
    assert (out.title, out.description) == ('2026', '2\\. **Ana** 3')                       # all at a theatre: just the number
    assert 'Post a ticket' in embeds.leaderboard_embed({}, 'films', 'all', now).description


def test_the_profile_says_where_kernels_came_from(bot):
    from discord_phone import Phone
    fields = {f.name: f.value for f in Phone('ana', uid=9401).open('profile').embed.fields}
    assert fields['Kernels'] == '19 🍿\npolls 0 · going out 7 · from members 2 · to start with 10'
