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
    assert e.image.url and '🟩' not in e.description                                # the picture has the squares
    assert 'Bingo. Next, the full card.' in e.description and '**On film**: NOSFERATU' in e.description
    assert 'First line +5 🍿, full card +15 🍿.' in e.footer.text


def posters(monkeypatch, address='https://p.test/nosferatu.jpg'):
    """NOSFERATU gets a poster, all one color."""
    import poll_sheets
    from PIL import Image
    from app import app, db, Movie
    asked = []
    monkeypatch.setattr(poll_sheets, '_fetch', lambda url: asked.append(url) or Image.new('RGB', poll_sheets.CELL, (30, 90, 200)))
    with app.app_context():
        Movie.query.filter_by(title='NOSFERATU').one().poster_url = address
        db.session.commit()
    return asked


def picture(bot, url):
    import io
    from PIL import Image
    r = client(None).get(url.removeprefix(bot.embeds.SITE_URL))
    return r.status_code == 200 and Image.open(io.BytesIO(r.data))


def test_your_card_has_the_posters_of_what_filled_it(bot, monkeypatch):
    import poll_sheets
    asked = posters(monkeypatch)
    bot.on()
    it = FakeInteraction(uid=9701, name='ana')
    tap(bot.PlayButton, 'play:bingo', it)
    e = it.last[2]['embed']
    assert '🟩' not in e.description and '**On film**: NOSFERATU' in e.description      # the picture has the grid
    card = picture(bot, e.image.url)
    (w, h), gap, edge = poll_sheets.SQUARE, poll_sheets.GAP, poll_sheets.EDGE
    poster = lambda n: card.getpixel((edge + (n % 3) * (w + gap) + 40, edge + (n // 3) * (h + gap) + 40))
    blue = [n for n in range(9) if poster(n)[2] > 150]
    assert blue == [0, 1, 2] and set(asked) == {'https://p.test/nosferatu.jpg'}


def test_a_square_with_no_poster_says_which_film(bot, monkeypatch):
    """So does one whose poster won't load, and it's tried again later."""
    import poll_sheets
    from PIL import Image
    said = []
    monkeypatch.setattr(poll_sheets, '_fetch', lambda url: Image.new('RGB', poll_sheets.CELL) if 'here' in url else None)
    monkeypatch.setattr(poll_sheets, '_wrap', lambda sheet, text, *a: said.append(text) or [text])
    urls, _, squares = poll_sheets._bingo([{**s, 'line': False} for s in (
        {'label': 'On film', 'done': True, 'by': {'title': 'VERTIGO', 'poster_url': 'https://p.test/gone.jpg'}},
        {'label': 'A comedy', 'done': True, 'home': {'title': 'OLD DOC', 'poster_url': None}},
        {'label': 'Horror', 'done': True, 'by': {'title': 'ALIEN', 'poster_url': 'https://p.test/here.jpg'}},
        {'label': 'A late show', 'done': False, 'by': None})])
    whole, _ = poll_sheets._card(urls, squares)
    assert not whole and said == ['On film', 'VERTIGO', 'A comedy', 'OLD DOC', 'Horror', '', 'A late show', '']


def test_no_posters_a_picture_all_the_same(bot):
    bot.on()
    it = FakeInteraction(uid=9701, name='ana')
    tap(bot.PlayButton, 'play:bingo', it)
    assert picture(bot, it.last[2]['embed'].image.url).size == (944, 530)


def test_somebody_elses_card_cant_be_guessed(bot, monkeypatch):
    import re
    posters(monkeypatch)
    bot.on()
    it = FakeInteraction(uid=9701, name='ana')
    tap(bot.PlayButton, 'play:bingo', it)
    url = it.last[2]['embed'].image.url
    theirs = re.sub(r'(/b\d+\.)(\d+)', lambda m: f'{m[1]}{int(m[2]) + 1}', url)
    assert theirs != url and not picture(bot, theirs) and picture(bot, url)


def test_kernels_explains_bingo_when_its_on(bot):
    bot.on()
    it = FakeInteraction(uid=9701, name='ana')
    tap(bot.PlayButton, 'play:kernels', it)
    e = it.last[2]['embed']
    assert 'bingo 5' in e.description
    assert 'Repertory bingo: **+5** for a line, **+15** for the full card' in {f.name: f.value for f in e.fields}['The games in /play']
