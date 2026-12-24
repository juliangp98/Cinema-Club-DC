"""The bingo card in Discord: yours, privately, once the club has bingo on, and what My kernels says it's
worth. (The one for everyone, and squares filled at home: test_bot_play.py.)"""
import json
from datetime import datetime, timedelta

import pytest

from helpers import press as tap, FakeInteraction, all_linked_present, client, patch_bot_api, setup_db


@pytest.fixture
def bot():
    """Ana (9701) checked in to a 35mm 1950 horror matinee this month; Adm is the club's admin."""
    import bingo
    from app import app, db, Attendance, BingoCard, GroupMembership, Movie, Showtime, Theatre, User
    setup_db()
    with app.app_context():
        ana = User(name='Ana', discord_user_id='9701', is_active=True)
        adm = User(name='Adm', email='adm@b.test', is_active=True)
        m = Movie(title='NOSFERATU', release_year='1950', genres='horror', runtime_minutes=160)
        db.session.add_all([ana, adm, m])
        db.session.flush()
        db.session.add(GroupMembership(user_id=ana.id, group_id=1, status='active'))
        db.session.add(GroupMembership(user_id=adm.id, group_id=1, status='active', role='admin'))
        s = Showtime(movie_id=m.id, theatre_id=Theatre.query.filter_by(slug='afi').first().id, format_label='35mm',
                     start_time=datetime.now().replace(day=1, hour=14, minute=0) + timedelta(days=1))
        db.session.add(s)
        db.session.flush()
        db.session.add(Attendance(user_id=ana.id, showtime_id=s.id, status='went', source='discord',
                                  answered_at=datetime.utcnow()))
        db.session.add(BingoCard(group_id=1, month=bingo.month_of(), squares_json=json.dumps(
            ['film', 'pre1960', 'horror', 'late', 'comedy', 'documentary', 'event', 'big'])))
        db.session.commit()
        slug, admin = db.session.get(__import__('app').Group, 1).slug, adm.id
    all_linked_present()
    b = patch_bot_api()
    b.on = lambda: client(admin).put(f'/api/groups/{slug}', json={'bingo_enabled': True})
    return b


def test_bingo_is_off_until_the_club_turns_it_on(bot):
    it = FakeInteraction(uid=9701, name='ana')
    tap(bot.PlayButton, 'play:bingo', it)
    assert 'Bingo is off' in it.last[2]['embed'].description


def test_your_card(bot):
    bot.on()
    it = FakeInteraction(uid=9701, name='ana')
    tap(bot.PlayButton, 'play:bingo', it)
    _, _, kw = it.last
    e = kw['embed']
    assert e.title.startswith('Bingo, ')
    assert e.description.startswith('■ ■ ■\n□ ■ □\n□ □ □')                # the top row: a line
    assert 'Bingo. Next, the full card.' in e.description and '**On film**: NOSFERATU' in e.description
    assert 'First line +5 🍿, full card +15 🍿.' in e.footer.text


def test_kernels_explains_bingo_when_its_on(bot):
    bot.on()
    it = FakeInteraction(uid=9701, name='ana')
    tap(bot.PlayButton, 'play:kernels', it)
    e = it.last[2]['embed']
    assert 'bingo 5' in e.description
    assert 'Repertory bingo: **+5** for a line, **+15** for the full card' in {f.name: f.value for f in e.fields}['How to earn']
