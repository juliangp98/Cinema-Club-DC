"""The club's own ranking of the films it has rated (film_ranks.py): the order, whose stars count, and what's shared."""
import json

import pytest

from helpers import H, client
from news_club import NOON, c, clock  # noqa: F401 — fixtures
from test_second_looks import rated, shares_ratings
from test_star_gaps import without_stars
from test_tidbits import member, out, told


def board(c, who='Ana', path='/api/groups/1/ranking'):
    r = client(c[who]).get(path)
    assert r.status_code == 200, r.get_data(as_text=True)
    return r.json


def order(d):
    return [(f['place'], f['title'], f['average'], f['of']) for f in d['films']]


def give(c, title, day=-5, tmdb=None, **stars):
    for who, n in stars.items():
        rated(c, who, title, day, n, tmdb=tmdb)


def test_best_first_and_every_film_has_a_place(c, clock):
    give(c, 'Heat', Ana=4.5, Bo=4.5, Cy=4.5), give(c, 'Ran', Ana=3, Bo=4), give(c, 'Alien', Bo=5), give(c, 'Cats', Ana=1, Bo=.5)
    d = board(c)
    assert order(d) == [(1, 'Heat', 4.5, 3), (2, 'Alien', 5, 1), (3, 'Ran', 3.5, 2), (4, 'Cats', .8, 2)]       # one person's five isn't over three four and a halfs
    assert d['total'] == 4 and [f['yours'] for f in d['films']] == [4.5, None, 3, 1]


def test_level_films_share_a_place(c, clock):
    for title in ('Ran', 'Heat', 'Ikiru'):
        give(c, title, Ana=4, Bo=4)
    give(c, 'Cats', Ana=1)
    assert [(p, t) for p, t, *_ in order(board(c))] == [(1, 'Heat'), (1, 'Ikiru'), (1, 'Ran'), (4, 'Cats')]


def test_the_last_stars_somebody_gave_it(c, clock):
    give(c, 'Heat', day=-40, Ana=1), give(c, 'Heat', Ana=5)
    assert order(board(c)) == [(1, 'Heat', 5, 1)]


def test_only_what_the_club_can_see(c, clock):
    from app import app, db, User
    give(c, 'Heat', Ana=4, Bo=4), give(c, 'Ran', Cy=1), without_stars(c, 'Cy')
    rated(c, 'Cy', 'Secret', -3, 5, posted=False)
    assert order(board(c)) == [(1, 'Heat', 4, 2)] and 'Secret' not in json.dumps(board(c, 'Cy'))
    shares_ratings(c, 'Cy')
    assert [t for _, t, *_ in order(board(c))] == ['Heat', 'Ran']                                              # the film they posted, whose stars they show
    with app.app_context():
        db.session.get(User, c['Cy']).stats_shown = False
        db.session.commit()
    assert [t for _, t, *_ in order(board(c))] == ['Heat']


def test_only_for_the_club(c, clock):
    from app import app, db, User
    with app.app_context():
        db.session.add(u := User(name='Out', email='out@news.test', is_active=True))
        db.session.commit()
        uid = u.id
    assert client(uid).get('/api/groups/1/ranking').status_code == 403 == client(uid).get('/api/films/1/stars?group_id=1').status_code
    assert client().get('/api/groups/1/ranking').status_code == 401 == client().get('/api/films/1/stars?group_id=1').status_code


def test_a_films_place_on_its_page(c, clock):
    from app import app, Movie
    out(c, 'Heat', 'Ana', day=-9, tmdb_id=949), out(c, 'Unrated', 'Ana', day=-8)
    with app.app_context():
        ids = {m.title: m.id for m in Movie.query}
    page = lambda title: board(c, path=f"/api/films/{ids[title]}/stars?group_id=1")
    assert page('Heat') == {'rank': None, 'stat': None, 'next_to': []}
    give(c, 'Heat', day=-5, tmdb=949, Bo=4, Cy=3), give(c, 'Ran', Bo=5, Cy=5)
    d = page('Heat')
    assert d['rank'] == {'place': 2, 'total': 2, 'average': 3.5, 'of': 2}
    assert d['stat']['text'] == 'Heat is number 2 of the 2 films the club has rated, with 3.5 stars from two of you.'
    assert (d['stat']['name'], d['stat']['number'], d['stat']['unit']) == ('film_rank:club:t949', '#2', 'of 2')
    assert page('Unrated')['rank'] is None


# ─── To share ─────────────────────────────────────────────────────────────────

def test_what_goes_in_the_channel_is_from_what_it_has_seen(c, clock):
    give(c, 'Heat', tmdb=949, Ana=2, Bo=3), give(c, 'Ran', Bo=2.5, Cy=2.5)
    rated(c, 'Cy', 'Heat', -5, 5, tmdb=949), shares_ratings(c, 'Cy')
    from app import app, db, Stub, StubPost
    with app.app_context():                                                                                    # Cy's post didn't say how many
        db.session.query(StubPost).filter(StubPost.stub_id == Stub.query.filter_by(user_id=c['Cy'], title='Heat').one().id).update({'read_json': '{}'})
        db.session.commit()
    import person_cards
    from app import Group
    import film_ranks
    import tidbits
    with app.test_request_context():
        g = db.session.get(Group, 1)
        assert film_ranks.stat(tidbits.facts(g), 'film_rank', 't949')['text'] == 'Heat is the top one of the 2 films the club has rated, with 3.3 stars from three of you.'
        assert person_cards.stat(g, 'film_rank:club:t949', None)['text'] == 'Heat is the top one of the 2 films the club has rated, with 2.5 stars from two of you.'


def test_the_top_five(c, clock):
    for i, title in enumerate(('Heat', 'Ran', 'Ikiru', 'Alien')):
        give(c, title, Ana=5 - i / 2, Bo=5 - i / 2)
    assert board(c)['top'] is None
    give(c, 'Cats', Ana=1)
    top = board(c)['top']
    assert top['text'] == "The club's top five of the 5 films it has rated: Heat, Ran, Ikiru, Alien and Cats."
    assert top['name'] == 'top_films:club:all' and top['share']['text'] == top['text']
    r = client(c['Bo']).post('/api/discord/shares', json={'kind': 'stat', 'group_id': 1, 'stat': 'top_films:club:all'})
    assert r.status_code == 201, r.json


def test_the_months_favorite(c, clock):
    give(c, 'Heat', Ana=4.5, Bo=4.5), give(c, 'Old', day=-60, Ana=5, Bo=5, Cy=5)
    assert told(c, 'top_film') is None                                                                         # two isn't enough to call it the club's
    rated(c, 'Cy', 'Heat', -5, 4)
    assert told(c, 'top_film') == "The club's favorite this month: Heat, 4.3 stars from three of you."
    assert told(c, 'top_film', period='2031-04') == "The club's favorite in April: Old, 5 stars from three of you."


@pytest.mark.parametrize('name', ('film_rank:club:t1', 'film_rank:club:2031', 'film_rank:club:', 'top_films:club:2031', 'film_rank:1:t949', 'top_films'))
def test_a_name_thats_nothing(c, clock, name):
    import tidbits
    from app import app, db, Group
    give(c, 'Heat', tmdb=949, Ana=4)
    with app.test_request_context():
        assert tidbits.one(db.session.get(Group, 1), name) is None


# ─── In Discord ───────────────────────────────────────────────────────────────

def test_the_bots_has_the_askers_stars_and_the_channels_nobodys(c, clock):
    give(c, 'Heat', tmdb=949, Ana=4, Bo=3)
    get = lambda **q: client().get('/api/internal/film-ranks', query_string={'group_id': 1, **q}, headers=H)
    assert get(discord_user_id='71').json['films'][0]['yours'] == 4
    assert get(public='1').json['films'][0]['yours'] is None and get().status_code in (400, 403, 404)
    sid = out(c, 'Heat', 'Ana', day=-20, tmdb_id=949)
    from app import app, db, Showtime
    with app.app_context():
        mid = db.session.get(Showtime, sid).movie_id
    assert get(discord_user_id='71', film=mid).json == {'rank': {'place': 1, 'average': 3.5, 'of': 2}, 'total': 1}


def test_asking_the_bot_what_the_club_thought(c, clock):
    give(c, 'Heat', Ana=4, Bo=5), give(c, 'Ran', Bo=3), give(c, 'Ikiru', Bo=2)
    ask = lambda text: '\n'.join(client().get('/api/internal/chat-context', query_string={'group_id': 1, 'discord_user_id': '71', 'prompt': text}, headers=H).json['seen'])
    assert 'Heat is the top one of the 3 films the club has rated, with 4.5 stars from two of you.' in ask('what did we think of Heat')
    assert "The club's highest rated films: Heat (4.5 stars from two of you), Ran (3 stars from one of you)" in ask("what's our highest rated film")
    assert 'highest rated' not in ask('what have we seen this month')
