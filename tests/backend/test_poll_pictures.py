"""Pictures on a poll's answers: posters and photos filled in for a draft,
the editor's type-ahead, and the picture sheets Discord shows."""
import io
import json
import re

import pytest
from PIL import Image

import test_polls_voting as voting
from helpers import client
from test_polls_voting import ballot, posts

club, fest = voting.club, voting.fest
IMG = 'https://image.tmdb.org/t/p/w342'


def jpeg(color):
    buf = io.BytesIO()
    Image.new('RGB', (342, 513), color).save(buf, 'JPEG')
    return buf.getvalue()


@pytest.fixture
def tmdb(monkeypatch):
    """TMDB knows two films (not in our database) and who's in the first."""
    import enrich
    asked = []

    def get(path, **params):
        asked.append((path, params.get('query')))
        q = (params.get('query') or '').lower()
        films = {'harbor lights': (1, 'Harbor Lights', '2025-11-26', '/harbor.jpg'), 'ash road': (2, 'Ash Road', '2025-04-16', '/ash.jpg')}
        if path == '/search/movie' and q in films:
            i, t, d, p = films[q]
            return {'results': [{'id': i, 'title': t, 'release_date': d, 'poster_path': p}]}
        if path == '/movie/1/credits':
            return {'cast': [{'name': 'Jessie Buckley', 'profile_path': '/jessie.jpg'}]}
        if path == '/search/multi':
            return {'results': [{'media_type': 'movie', 'id': 1, 'title': 'Harbor Lights', 'release_date': '2025-11-26', 'poster_path': '/harbor.jpg'},
                                {'media_type': 'person', 'id': 9, 'name': 'Harbor Smith', 'profile_path': None, 'known_for': [{'title': 'A Play'}]}]}
        return {}
    monkeypatch.setattr(enrich, '_tmdb_get', get)
    monkeypatch.setattr(enrich, 'omdb_poster', lambda title, year=None: None)
    return asked


@pytest.fixture
def pictures(monkeypatch):
    """Picture downloads: a flat color per address; `broken` ones fail."""
    import enrich
    state = {'broken': set(), 'got': []}

    class R:
        def __init__(self, url):
            self.content = jpeg((len(url) * 7 % 255, 90, 60))

        def raise_for_status(self):
            pass

    def get(url, timeout=None, **_):
        state['got'].append(url)
        if url in state['broken']:
            raise OSError('no answer')
        return R(url)
    monkeypatch.setattr(enrich._http, 'get', get)
    return state


def test_a_drafts_answers_get_posters_and_photos(club, tmdb):
    from app import app
    import poll_pictures
    cats = [{'title': 'Actress', 'options': [{'text': 'Jessie Buckley', 'about': {'kind': 'person', 'title': 'Harbor Lights', 'person': 'Jessie Buckley'},
                                              'extra': {'detail': 'Harbor Lights'}}]},
            {'title': 'Picture', 'options': [{'text': 'ASH ROAD', 'about': {'kind': 'film'}}, {'text': 'Nobody Knows It', 'about': {'kind': 'film'}},
                                             {'text': 'None of these'}]}]
    with app.app_context():
        poll_pictures.find(cats, years=[2026, 2025])
    actress, (ash, unknown, plain) = cats[0]['options'][0], cats[1]['options']
    assert actress['extra']['photo_url'].endswith('/jessie.jpg') and actress['extra']['poster_url'] == f'{IMG}/harbor.jpg'
    assert ash['text'] == 'Ash Road' and ash['extra']['poster_url'] == f'{IMG}/ash.jpg'
    assert not poll_pictures.picture(unknown['extra']) and plain == {'text': 'None of these'} and 'about' not in unknown


def test_only_pictures_from_our_sources_are_kept(club):
    from app import app
    import poll_pictures
    with app.app_context():
        clean = poll_pictures.clean
        assert clean({'poster_url': 'https://evil.test/x.jpg', 'detail': '  a   b '}) == {'detail': 'a b'}
        assert clean({'poster_url': 'http://image.tmdb.org/t/p/w342/a.jpg', 'photo_url': 'javascript:alert(1)'}) is None
        assert clean({'poster_url': f'{IMG}/a.jpg', 'kind': 'film', 'year': 2025, 'movie_id': 999999, 'junk': 1}) == {
            'kind': 'film', 'poster_url': f'{IMG}/a.jpg', 'year': 2025}
        assert clean('text') is None and clean({'year': True}) is None


def test_the_editor_suggests_films_and_people(club, tmdb, monkeypatch):
    import app as A
    url = f"/api/groups/{club['group']}/polls/suggest"
    film, person = client(club['ana']).get(url, query_string={'q': 'harbor'}).json['results']
    assert (film['text'], film['sub'], film['extra']['poster_url']) == ('Harbor Lights', 'Film \u00b7 2025', f'{IMG}/harbor.jpg')
    assert (person['text'], person['sub']) == ('Harbor Smith', 'A Play')
    n = len(tmdb)
    client(club['ana']).get(url, query_string={'q': 'Harbor'})
    assert len(tmdb) == n                                                     # remembered for an hour
    assert client(club['ana']).get(url, query_string={'q': 'ha'}).json['results'] == []
    assert client(club['cy']).get(url, query_string={'q': 'harbor'}).status_code == 403
    monkeypatch.setattr(A, 'POLL_SUGGESTS_PER_HOUR', 0)
    assert client(club['ana']).get(url, query_string={'q': 'ash road'}).status_code == 429


def pictured(c, n=3):
    options = [{'text': f'Film {i}', 'extra': {'kind': 'film', 'poster_url': f"{IMG}/{'x' * i}.jpg", 'detail': f'Studio {i}'}} for i in range(1, n + 1)]
    p = client(c['ana']).post(f"/api/groups/{c['group']}/polls", json={
        'title': 'Pictured', 'poll_type': 'prediction', 'scoring_mode': 'tiers', 'announce': 'now',
        'categories': [{'title': 'Words', 'options': [{'text': 'Yes'}, {'text': 'No'}]}, {'title': 'Best Picture', 'options': options}]}).json
    return p


def test_a_questions_pictures_are_one_picture_in_discord(club, pictures):
    p = pictured(club)
    words, best = ballot(club, p['id']).json['categories']
    assert words['sheet'] is None and best['options'][0] == {'id': best['options'][0]['id'], 'text': 'Film 1', 'detail': 'Studio 1'}
    r = client().get(best['sheet'])                                          # no sign-in: Discord fetches it
    img = Image.open(io.BytesIO(r.data))
    assert r.mimetype == 'image/jpeg' and img.size == (3 * 188 - 8, 270) and 'immutable' in r.headers['Cache-Control']
    n = len(pictures['got'])
    assert client().get(best['sheet']).status_code == 200 and len(pictures['got']) == n        # made once
    [post] = posts('poll', p['id'])
    assert post['sheet'] and post['sheet'] != best['sheet']                   # the announcement's isn't numbered


def test_a_sheets_link_cant_be_guessed_or_reused(club, pictures):
    p = pictured(club)
    link = ballot(club, p['id']).json['categories'][1]['sheet']
    other = re.sub(r'q\d+', 'q1', link)
    assert client().get(other).status_code == 404 and client().get(link[:-6] + 'aa.jpg').status_code == 404
    best = p['categories'][1]
    changed = [{'id': o['id'], 'text': o['text'], 'extra': {**o['extra'], 'poster_url': f'{IMG}/new.jpg'}} for o in best['options']]
    client(club['ana']).put(f"/api/polls/{p['id']}", json={'categories': [p['categories'][0], {**best, 'options': changed}]})
    now = ballot(club, p['id']).json['categories'][1]['sheet']
    assert now != link and client().get(link).status_code == 404 and client().get(now).status_code == 200


def test_a_picture_that_doesnt_load_is_tried_again_later(club, pictures, monkeypatch):
    import poll_sheets
    p = pictured(club)
    link = ballot(club, p['id']).json['categories'][1]['sheet']
    pictures['broken'].add(f'{IMG}/xx.jpg')
    r = client().get(link)
    assert r.status_code == 200 and 'max-age=300' in r.headers['Cache-Control']
    n = len(pictures['got'])
    assert client().get(link).status_code == 200 and len(pictures['got']) == n              # not on every visit
    pictures['broken'].clear()
    monkeypatch.setattr(poll_sheets, 'RETRY_AFTER', 0)
    assert 'immutable' in client().get(link).headers['Cache-Control']


def test_editing_a_poll_leaves_a_picture_it_wasnt_asked_to_change(club):
    from app import app, db, PollOption
    p = pictured(club)
    best = p['categories'][1]
    old = {'poster_url': 'https://a-theatre.example/still.jpg', 'details': 'from before'}      # an older poll's own
    with app.app_context():
        db.session.get(PollOption, best['options'][0]['id']).extra_data = json.dumps(old)
        db.session.commit()
    now = client(club['ana']).get(f"/api/polls/{p['id']}").json['categories']
    now[1]['options'][0]['text'] = 'Renamed'
    assert client(club['ana']).put(f"/api/polls/{p['id']}", json={'categories': now}).status_code == 200
    first = client(club['ana']).get(f"/api/polls/{p['id']}").json['categories'][1]['options'][0]
    assert first['text'] == 'Renamed' and first['extra'] == old
    now[1]['options'][0]['extra'] = {'kind': 'film', 'poster_url': 'https://elsewhere.example/x.jpg'}
    client(club['ana']).put(f"/api/polls/{p['id']}", json={'categories': now})
    assert 'poster_url' not in client(club['ana']).get(f"/api/polls/{p['id']}").json['categories'][1]['options'][0]['extra']   # a new one is checked


def test_the_very_name_comes_first(club, monkeypatch):
    import enrich
    row = lambda kind, title: {'kind': kind, 'title': title, 'tmdb_id': len(title), 'year': 2019, 'poster_url': None, 'photo_url': None, 'known_for': None}
    monkeypatch.setattr(enrich, 'tmdb_anything', lambda q, limit: [row('film', 'Varda by Agn\u00e8s'), row('person', 'Agn\u00e8s Varda')])
    r = client(club['ana']).get(f"/api/groups/{club['group']}/polls/suggest", query_string={'q': 'agnes varda'})
    assert [x['text'] for x in r.json['results']] == ['Agn\u00e8s Varda', 'Varda by Agn\u00e8s']
