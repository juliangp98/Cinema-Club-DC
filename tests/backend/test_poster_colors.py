"""A film's color, read from its poster (poster_colors.py): what counts as one,
where it's kept, and the pages that show it."""
import colorsys
import io

import pytest
import requests
from PIL import Image

import test_film_pages
import test_polls_voting as voting
from helpers import client

film = test_film_pages.film
club, fest = voting.club, voting.fest
TMDB = 'https://image.tmdb.org/t/p/'


def poster(ground, figure=None):
    """A poster: one ground color, and a figure over the middle third."""
    im = Image.new('RGB', (92, 138), ground)
    if figure:
        im.paste(figure, (30, 0, 61, 138))
    return im


def jpeg(im):
    buf = io.BytesIO()
    im.save(buf, 'JPEG', quality=95)
    return buf.getvalue()


@pytest.fixture
def pictures(monkeypatch):
    """What TMDB answers for each address: a picture, a status, or an error."""
    import enrich
    shelf, asked = {}, []

    def get(url, **kw):
        asked.append(url)
        it = shelf.get(url, 404)
        if isinstance(it, Exception):
            raise it
        r = requests.Response()
        r.status_code, r._content = (it, b'') if isinstance(it, int) else (200, it)
        return r
    monkeypatch.setattr(enrich._http, 'get', get)
    return shelf, asked


def test_the_color_is_the_poster_s_main_hue_made_dark():
    import poster_colors
    hls = lambda c: colorsys.rgb_to_hls(*(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)))
    for ground, hue in (((30, 120, 160), .55), ((200, 60, 40), .02), ((60, 150, 70), .35)):
        h, l, s = hls(poster_colors.tint(poster(ground)))
        assert abs(h - hue) < .03 and abs(l - .24) < .01 and s <= .56, ground
    assert abs(hls(poster_colors.tint(poster((30, 120, 160), (225, 120, 30))))[0] - .55) < .03      # the ground, not the figure
    assert abs(hls(poster_colors.tint(poster((8, 8, 8), (225, 120, 30))))[0] - .08) < .03           # black isn't a color


def test_black_and_white_posters_have_none():
    import poster_colors
    for ground, figure in (((5, 5, 5), (240, 240, 240)), ((128, 128, 128), None), ((250, 250, 250), (30, 30, 30))):
        assert poster_colors.tint(poster(ground, figure)) == ''


def test_only_the_picture_services_are_fetched():
    import poster_colors
    assert poster_colors.address(f'{TMDB}w500/a.jpg') == poster_colors.address(f'{TMDB}original/a.jpg') == f'{TMDB}w92/a.jpg'
    assert poster_colors.address('https://m.media-amazon.com/images/x.jpg')
    for no in (None, '', 'http://image.tmdb.org/t/p/w92/a.jpg', 'https://afi.com/poster.jpg', 'https://127.0.0.1/a.jpg',
               'https://image.tmdb.org.evil.test/a.jpg'):
        assert poster_colors.address(no) is None, no


def test_read_once_after_a_scrape_and_shown_on_the_film_page(film, pictures):
    from app import app, db, Movie, PosterColor
    import poster_colors
    shelf, asked = pictures
    shelf[f'{TMDB}w92/p.jpg'] = jpeg(poster((30, 120, 160)))
    page = lambda: client().get(f"/api/films/{film['movie']}").json['movie']['poster_color']
    assert page() is None and not asked                                        # looking at a page never fetches one
    with app.app_context():
        assert poster_colors.fill() >= 1 and poster_colors.fill() == 0
        assert asked.count(f'{TMDB}w92/p.jpg') == 1
    assert page().startswith('#')
    assert client(film['ana']).get(f"/api/films/{film['movie']}", query_string={'group_id': film['group']}).json['movie']['poster_color'] == page()
    with app.app_context():
        db.session.get(Movie, film['movie']).poster_url = f'{TMDB}w500/new.jpg'     # a new poster: its own color, when it's read
        db.session.commit()
        assert db.session.get(PosterColor, f'{TMDB}w92/p.jpg')
    assert page() is None


def test_a_picture_that_isn_t_there_is_settled_and_a_bad_connection_isn_t(film, pictures):
    from app import app, db, PosterColor
    import poster_colors
    shelf, asked = pictures
    url = f'{TMDB}w92/p.jpg'
    with app.app_context():
        for trouble in (requests.ConnectionError('down'), 503):
            shelf[url] = trouble
            poster_colors.fill()
            assert db.session.get(PosterColor, url) is None                     # tried again next time
        shelf[url] = b'not a picture'
        poster_colors.fill()
        assert db.session.get(PosterColor, url).color == ''
        before = len(asked)
        poster_colors.fill()
        assert len(asked) == before


def test_a_poll_s_answers_carry_their_films_colors(fest, pictures):
    from app import app
    import poster_colors
    shelf, _ = pictures
    shelf[f'{TMDB}w92/a.jpg'] = jpeg(poster((200, 60, 40)))
    p = fest['poll']
    c = client(fest['ana'])
    poll = c.get(f'/api/polls/{p}').json
    cat = poll['categories'][0]
    cat['options'][0]['extra'] = {'kind': 'film', 'poster_url': f'{TMDB}w342/a.jpg'}
    r = c.put(f'/api/polls/{p}', json={'categories': poll['categories']})
    assert r.status_code == 200, r.json
    with app.app_context():
        poster_colors.fill()
    first, *rest = c.get(f'/api/polls/{p}').json['categories'][0]['options']
    assert first['color'].startswith('#') and not any(o.get('color') for o in rest)
