"""The strip beside a Discord message: a theatre's color when the message is
about one theatre or one of its showings, gold for anything wider."""
from datetime import datetime, timedelta

import pytest

import embeds
from helpers import H, client, setup_db

AFI, SUNS = '#c45c3a', '#e8a838'


def test_a_color_that_isn_t_one_is_gold():
    for no in (None, '', 'orange-ish', 7):
        assert embeds.at_theatre(no) == embeds.AMBER
    assert str(embeds.at_theatre(AFI)) == AFI


def show(color, **more):
    return {'id': 1, 'start_time': '2099-01-09T19:00:00', 'movie': {'id': 2, 'title': 'HEAT'}, 'theatre': {'name': 'A', 'color': color}, **more}


def test_one_theatre_s_messages_wear_its_color():
    card = {'showtime_id': 1, 'title': 'HEAT', 'start_time': '2099-01-09T19:00:00', 'theatre': 'AFI', 'theatre_color': AFI, 'site_path': '/x'}
    drop = {'theatre_color': AFI, 'payload': {'theatre_name': 'AFI', 'new_showtime_count': 3}}
    alert = {'headline': 'HEAT is on sale', 'detail': 'AFI', 'url': 'https://x.test', 'theatre_color': AFI}
    for e in (embeds.thread_card_embed(card), embeds.invite_embed({'card': card}), embeds.drop_embed(drop),
              embeds.schedule_embed({'days': [], 'theatre_color': AFI}, 'AFI'), embeds.alerts_embed([alert]),
              embeds.movie_embed([show(AFI), show(AFI)], {'title': 'HEAT'})):
        assert str(e.colour) == AFI, e.title
    for e in (embeds.movie_embed([show(AFI), show(SUNS)], {'title': 'HEAT'}), embeds.movie_embed([], {'title': 'HEAT'}),
              embeds.alerts_embed([alert, alert]), embeds.schedule_embed({'days': []}, 'This week'), embeds.drop_embed({'payload': {}})):
        assert e.colour == embeds.AMBER, e.title


@pytest.fixture
def showing():
    from app import app, db, Group, Movie, Showtime, Theatre
    setup_db()
    with app.app_context():
        afi = Theatre.query.filter_by(slug='afi').first()
        g = Group(name='Color Club', slug='color-club', is_public=False, theatres='afi,suns')
        m = Movie(title='HEAT')
        db.session.add_all([g, m])
        db.session.flush()
        s = Showtime(movie_id=m.id, theatre_id=afi.id, start_time=datetime.now() + timedelta(days=2))
        db.session.add(s)
        db.session.commit()
        yield {'group': g.id, 'showtime': s.id, 'color': afi.color}


def test_the_server_says_which_color(showing):
    from app import app, db, ScrapeEvent, Showtime, Theatre, screening_card
    with app.app_context():
        assert screening_card(db.session.get(Showtime, showing['showtime']), showing['group'])['theatre_color'] == showing['color']
        assert ScrapeEvent(theatre=Theatre.query.filter_by(slug='afi').first(), event_type='new_drop').to_dict()['theatre_color'] == showing['color']
    ask = lambda **q: client().get('/api/internal/showtimes/by-day', query_string={'group_id': showing['group'], 'public': '1', **q}, headers=H).json
    assert ask(theatre='afi')['theatre_color'] == showing['color'] and ask(theatre='silver')['theatre_color'] == showing['color']
    assert not ask().get('theatre_color')
