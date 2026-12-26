"""Somebody's stars next to the rest of the club's, and next to audiences' (star_gaps.py; its lines are in tidbits.py)."""
import json
from datetime import timedelta

import pytest

from helpers import H, client
from news_club import NOON, c, clock  # noqa: F401 — fixtures
from test_second_looks import rated, shares_ratings
from test_tidbits import member, out, told

FILMS = ('Heat', 'Ran', 'Ikiru', 'Alien', 'Tampopo', 'Playtime')


def scores(**films):
    """What TMDB's users give these: {title: score of ten, or (score, votes)}. {title: its id there}, to rate them with."""
    from app import app, db, FilmFacts, _utcnow_naive
    ids = {}
    with app.app_context():
        for i, (title, score) in enumerate(films.items(), 900):
            score, votes = score if isinstance(score, tuple) else (score, 4000)
            db.session.add(FilmFacts(tmdb_id=i, audience=score, votes=votes, asked_at=_utcnow_naive()))
            ids[title] = i
        db.session.commit()
    return ids


def everyone(c, stars, films=FILMS, posted=True, tmdb=None):
    """{who: the stars they gave each of these}, one a day."""
    for who, given in stars.items():
        for i, title in enumerate(films):
            rated(c, who, title, -2 - 3 * i, given[i] if isinstance(given, (list, tuple)) else given, posted=posted, tmdb=(tmdb or {}).get(title))


def without_stars(c, who):
    """Their posts in the channel say the films, and not what they gave them: that's only in their diary."""
    from app import app, db, Stub, StubPost
    with app.app_context():
        for p in StubPost.query.join(Stub).filter(Stub.user_id == c[who]):
            p.read_json = '{}'
        db.session.commit()


def panel(c, whose, to=None, films=True):
    r = client(c[to or whose]).get(f"/api/users/{c[whose]}/stars?group_id=1{'&films=1' if films else ''}")
    assert r.status_code == 200, r.get_data(as_text=True)
    return r.json


def side(d, key):
    return next((s for s in d['sides'] if s['key'] == key), None)


# ─── Next to the club ─────────────────────────────────────────────────────────

def test_lower_than_the_rest_of_the_club(c, clock):
    everyone(c, {'Ana': [3, 3, 3, 3, 4, 4.5], 'Bo': 4, 'Cy': 4})
    d = panel(c, 'Ana')
    it = side(d, 'club')
    assert (it['films'], it['lower'], it['same'], it['higher'], it['way'], it['by']) == (6, 4, 1, 1, 'lower', '−½')
    assert it['text'] == 'You rate films about half a star lower than the rest of the club.'
    assert it['counted'] == 'Lower on 4 of 6 films, higher on 1, about the same on 1.'
    assert d['own'] and [f['title'] for f in d['films']] == list(FILMS)                                       # the latest first
    assert {k: d['films'][0][k] for k in ('stars', 'club', 'of', 'audience', 'gaps')} == {
        'stars': 3, 'club': 4, 'of': 2, 'audience': None, 'gaps': {'club': -1, 'audience': None}}


def test_the_average_is_everybody_elses(c, clock):
    """Your own stars don't pull it your way."""
    everyone(c, {'Ana': 1, 'Bo': 4, 'Cy': 5})
    assert {f['club'] for f in panel(c, 'Ana')['films']} == {4.5}
    assert {f['club'] for f in panel(c, 'Bo')['films']} == {3}


def test_one_other_isnt_the_rest_of_the_club(c, clock):
    everyone(c, {'Ana': 2, 'Bo': 4})
    assert panel(c, 'Ana')['sides'] == [] == panel(c, 'Ana')['films']
    assert told(c, 'next_to_club', 'Ana') is None is told(c, 'apart', 'Ana')


def test_a_few_films_dont_add_up_to_anything(c, clock):
    everyone(c, {'Ana': 2, 'Bo': 4, 'Cy': 4}, FILMS[:4])
    assert panel(c, 'Ana')['sides'] == []
    everyone(c, {'Ana': 2, 'Bo': 4, 'Cy': 4}, FILMS[4:5])
    assert side(panel(c, 'Ana'), 'club')['films'] == 5


def test_about_the_same(c, clock):
    everyone(c, {'Ana': [4, 4, 4, 4, 4.5, 3.5], 'Bo': 4, 'Cy': 4})
    it = side(panel(c, 'Ana'), 'club')
    assert (it['way'], it['by'], it['text']) == ('same', '0', 'You rate films about the same as the rest of the club.')
    assert it['counted'] == 'Lower on 1 of 6 films, higher on 1, about the same on 4.'
    assert told(c, 'next_to_club', 'Ana') is None


def test_the_last_stars_count(c, clock):
    everyone(c, {'Ana': 1, 'Bo': 4, 'Cy': 4})
    rated(c, 'Ana', 'Heat', -1, 5)                                                                            # the day after: the same viewing, put right
    clock(day=9)
    rated(c, 'Ana', 'Heat', 8, 4.5), rated(c, 'Bo', 'Heat', 8, 5)
    heat = panel(c, 'Ana')['films'][0]
    assert (heat['title'], heat['stars'], heat['club']) == ('Heat', 4.5, 4.5)


# ─── Whose stars count, and who sees them ─────────────────────────────────────

def test_private_stars_are_never_in_the_clubs_average(c, clock):
    """With two that everybody knows and one they don't, a subtraction would say what it was."""
    everyone(c, {'Ana': 3, 'Bo': 4, 'Cy': 4})
    member(c, 'Dee')
    everyone(c, {'Dee': 1}), without_stars(c, 'Dee')
    assert {(f['club'], f['of']) for f in panel(c, 'Ana')['films']} == {(4, 2)}
    shares_ratings(c, 'Dee')
    assert {(f['club'], f['of']) for f in panel(c, 'Ana')['films']} == {(3, 3)}


def test_whoever_turned_their_stats_off_isnt_counted(c, clock):
    from app import app, db, User
    everyone(c, {'Ana': 3, 'Bo': 4, 'Cy': 4})
    with app.app_context():
        db.session.get(User, c['Cy']).stats_shown = False
        db.session.commit()
    assert panel(c, 'Ana')['sides'] == []
    assert panel(c, 'Cy', to='Ana') == {'own': False, 'sides': [], 'films': []}
    assert side(panel(c, 'Cy'), 'club')['by'] == '+½'                                                         # their own, they see


def test_yours_has_all_of_yours_and_theirs_what_the_club_sees(c, clock):
    everyone(c, {'Bo': 4, 'Cy': 4})
    everyone(c, {'Ana': 2}, FILMS[:5]), everyone(c, {'Ana': 5}, FILMS[5:], posted=False)
    mine, theirs = panel(c, 'Ana'), panel(c, 'Ana', to='Bo')
    assert side(mine, 'club')['films'] == 6 and side(theirs, 'club')['films'] == 5
    assert side(theirs, 'club')['text'] == 'Ana rates films two stars lower than the rest of the club.'
    assert 'Playtime' not in json.dumps(theirs) and not theirs['own']


def test_only_for_people_in_the_club(c, clock):
    from app import app, db, User
    everyone(c, {'Ana': 2, 'Bo': 4, 'Cy': 4})
    with app.app_context():
        u = User(name='Out', email='out@news.test', is_active=True)
        db.session.add(u)
        db.session.commit()
        out_id = u.id
    assert client(out_id).get(f"/api/users/{c['Ana']}/stars?group_id=1").status_code == 403
    assert client().get(f"/api/users/{c['Ana']}/stars?group_id=1").status_code == 401
    assert client(c['Bo']).get(f"/api/users/{c['Ana']}/stars").json == {'own': False, 'sides': [], 'films': []}


# ─── Next to audiences ────────────────────────────────────────────────────────

def test_next_to_audiences(c, clock):
    ids = scores(Heat=8, Ran=8, Ikiru=8, Alien=8, Tampopo=7.2, Playtime=(10, 12))
    everyone(c, {'Ana': 5}, tmdb=ids)
    d = panel(c, 'Ana')
    it = side(d, 'audience')
    assert side(d, 'club') is None and it['films'] == 5 == it['higher']                                       # (Playtime's ten is from twelve people)
    assert it['text'] == 'You rate films about a star higher than audiences.'
    assert {f['title']: f['audience'] for f in d['films']} == {'Heat': 4, 'Ran': 4, 'Ikiru': 4, 'Alien': 4, 'Tampopo': 3.6}


def test_a_score_without_its_votes_isnt_used(c, clock):
    from app import app, db, FilmFacts
    ids = scores(**{t: 8 for t in FILMS})
    with app.app_context():
        FilmFacts.query.update({'votes': None})
        db.session.commit()
    everyone(c, {'Ana': 5}, tmdb=ids)
    assert panel(c, 'Ana')['sides'] == []


def test_films_brought_in_with_no_day_are_only_in_yours(c, clock):
    from app import app, db, LetterboxdPast, Movie
    ids = scores(**{t: 8 for t in FILMS})
    with app.app_context():
        for title, tid in ids.items():
            m = Movie(title=title, tmdb_id=tid, release_year='1995')
            db.session.add(m)
            db.session.flush()
            db.session.add(LetterboxdPast(user_id=c['Ana'], title=title, title_key=title.lower(), rating=2, movie_id=m.id))
        db.session.commit()
    assert side(panel(c, 'Ana'), 'audience')['by'] == '−2' and len(panel(c, 'Ana')['films']) == 6
    assert panel(c, 'Ana', to='Bo')['sides'] == []


# ─── The lines ────────────────────────────────────────────────────────────────

def test_the_lines(c, clock):
    everyone(c, {'Ana': [3, 3, 3, 3, 4, 1.5], 'Bo': 4, 'Cy': [4, 4, 4, 4, 4, 4.5]})
    assert told(c, 'next_to_club', 'Ana', to='Ana') == 'You rate films lower than the rest of the club this year: 5 of 6, by about a star on average.'
    assert told(c, 'next_to_club', 'Ana', to='Bo') == 'Ana rates films lower than the rest of the club this year: 5 of 6, by about a star on average.'
    assert told(c, 'apart', 'Ana') == 'Ana gave Playtime one and a half stars. The rest of the club gave it 4.2 on average.'
    assert told(c, 'apart', 'Bo') is None
    clock(day=250)
    assert told(c, 'next_to_club', 'Ana', to='Ana') == 'You rated films lower than the rest of the club in 2031: 5 of 6, by about a star on average.'


def test_the_channel_only_hears_of_stars_it_has_seen(c, clock):
    """Ana's posted ones say lower, all that the club can see says higher: then it isn't so."""
    from app import app, db, Stub, StubPost
    from test_years import told_all
    everyone(c, {'Ana': 2, 'Bo': 4, 'Cy': 4}), told_all(c, 'Ana', 'Bo', 'Cy')

    def said():
        import person_cards
        from app import app, db, Group
        from refused import Refused
        with app.test_request_context():
            try:
                return person_cards.stat(db.session.get(Group, 1), f"next_to_club:{c['Ana']}:2031", None)['text']
            except Refused:
                return None
    assert said() == 'Ana rates films lower than the rest of the club this year, by two stars on average.'    # out of how many is for the site
    more = [f'more{i}' for i in range(20)]
    with app.app_context():
        had = {p.id for p in StubPost.query}
    everyone(c, {'Bo': .5, 'Cy': .5}, more), everyone(c, {'Ana': 5}, more)
    with app.app_context():                                                                                   # …of which the posts didn't say
        for p in StubPost.query.join(Stub).filter(Stub.user_id == c['Ana'], StubPost.id.notin_(had)):
            p.read_json = '{}'
        db.session.commit()
    assert said() == 'Ana rates films lower than the rest of the club this year, by two stars on average.'
    shares_ratings(c, 'Ana')
    assert told(c, 'next_to_club', 'Ana', to='Bo').startswith('Ana rates films higher')
    assert said() is None


def by_themselves(c, key, by='Ana'):
    """What goes in the channel when `by` posts Ana's (None: refused)."""
    import person_cards
    from app import app, db, Group, User
    from refused import Refused
    with app.test_request_context():
        try:
            return person_cards.stat(db.session.get(Group, 1), f"{key}:{c['Ana']}:2031", by and db.session.get(User, c[by]))['text']
        except Refused:
            return None


def test_posting_your_own_gives_nobody_elses_away(c, clock):
    """Cy shows ratings on the site, and the channel has never seen them: with Bo's there, Ana's post would say what they were."""
    import person_cards
    from app import app, db, Group, User
    from test_years import told_all
    everyone(c, {'Ana': 2, 'Bo': 4, 'Cy': 5}), told_all(c, 'Ana', 'Bo', 'Cy'), without_stars(c, 'Cy'), shares_ratings(c, 'Cy')
    assert told(c, 'apart', 'Ana', to='Ana') == 'You gave Heat two stars. The rest of the club gave it 4.5 on average.'      # here, they're there to see
    assert by_themselves(c, 'apart') is None is by_themselves(c, 'next_to_club')

    def card():
        with app.test_request_context():
            return json.dumps(person_cards.recap(db.session.get(Group, 1), db.session.get(User, c['Ana']), '2031')['lines'])
    assert 'the club' not in card()
    member(c, 'Dee')
    everyone(c, {'Dee': 3})
    assert by_themselves(c, 'apart') == 'Ana gave Heat two stars. The rest of the club gave it 3.5 on average.'
    assert by_themselves(c, 'next_to_club') == 'Ana rates films lower than the rest of the club this year: 6 of 6, by a star and a half on average.'
    assert "Heat, 2 to the club's 3.5" in card()


def test_being_alone_on_a_film_is_theirs_to_bring_up(c, clock):
    """Nobody else posts it, and it isn't their line on the card the bot puts up by itself."""
    import club_news
    import recaps
    from app import app, db, Group
    from test_years import told_all
    everyone(c, {'Ana': [.5, 4, 4, 4, 4, 4], 'Bo': 4.5, 'Cy': 4.5}), told_all(c, 'Ana', 'Bo', 'Cy')
    assert by_themselves(c, 'apart', by='Ana').startswith('Ana gave Heat half a star.')
    assert by_themselves(c, 'apart', by='Bo') is None is by_themselves(c, 'apart', by=None)
    page = client(c['Bo']).get(f"/api/users/{c['Ana']}/tidbits?group_id=1").json
    assert [t['share'] for t in page if t['name'].startswith('apart')] == [None]                               # …and there's no button that would
    with app.test_request_context():
        g = db.session.get(Group, 1)
        lines = [p['line'] for named in (club_news.nameable(g), g and [c[n] for n in ('Ana', 'Bo', 'Cy')]) for p in recaps.everyone(g, '2031', named)]
    assert lines and 'Heat' not in ' '.join(lines)


def test_on_a_page_the_panel_says_it(c, clock):
    """So the lines over somebody's stubs don't, unless there's nothing else."""
    everyone(c, {'Ana': [3, 3, 3, 3, 4, 1.5], 'Bo': 4, 'Cy': 4})
    lines = client(c['Ana']).get(f"/api/users/{c['Ana']}/tidbits?group_id=1").json
    assert [t['name'].split(':')[0] for t in lines if not t.get('more')] == ['apart']
    assert 'next_to_club' in [t['name'].split(':')[0] for t in lines if t.get('more')]


# ─── One film, on its page ────────────────────────────────────────────────────

def test_on_a_films_page(c, clock):
    from app import app, db, FilmFacts, Movie, _utcnow_naive
    sid = out(c, 'Heat', 'Ana', day=-9, tmdb_id=949)
    with app.app_context():
        mid = Movie.query.filter_by(tmdb_id=949).one().id
        db.session.add(FilmFacts(tmdb_id=949, audience=7.9, votes=7000, asked_at=_utcnow_naive()))
        db.session.commit()
    page = lambda who: client(c[who]).get(f'/api/films/{mid}/stars?group_id=1').json
    for who, stars in (('Bo', 4), ('Cy', 3)):
        rated(c, who, 'Heat', -5, stars, tmdb=949)
    assert page('Ana')['next_to'] == [] and sid                                                                # no stars of theirs
    rated(c, 'Ana', 'Heat', -9, 4.5, year=2031, tmdb=949)
    assert page('Ana')['next_to'] == [{'key': 'club', 'text': 'A star higher than the rest of the club', 'theirs': 3.5, 'of': 2},
                                      {'key': 'audience', 'text': 'About half a star higher than audiences', 'theirs': 4.0, 'of': None}]
    assert page('Bo')['next_to'][0]['text'] == 'About the same as the rest of the club' and page('Bo')['next_to'][0]['theirs'] == 3.8


# ─── In Discord ───────────────────────────────────────────────────────────────

def test_the_bot_has_them_too(c, clock):
    everyone(c, {'Ana': 3, 'Bo': 4, 'Cy': 4})
    get = lambda path, **q: client().get(path, query_string={'group_id': 1, 'discord_user_id': '71', **q}, headers=H)
    d = get('/api/internal/stars').json
    assert side(d, 'club')['by'] == '−1' and len(d['films']) == 6
    assert client().get('/api/internal/stars').status_code == 404 or client().get('/api/internal/stars').status_code == 403
    said = '\n'.join(get('/api/internal/chat-context', prompt='am I a harsher critic than the rest of the club', dm='1').json['seen'])
    assert 'Ana rates films a star lower than the rest of the club. Lower on 6 of 6 films.' in said


# ─── The votes ────────────────────────────────────────────────────────────────

def test_the_pools_films_arent_asked_about_again_for_their_votes(c):
    from app import app, db, BotSetting, FilmFacts, PoolFilm, _utcnow_naive
    from migrations import migrate
    import film_facts
    with app.app_context():
        BotSetting.query.filter_by(key='votes_from_pool').delete()
        db.session.add_all([PoolFilm(tmdb_id=1, title='A', vote_count=9000), *(
            FilmFacts(tmdb_id=i, cast_names='x', audience=8, asked_for=2, tries=1, asked_at=_utcnow_naive()) for i in (1, 2))])
        db.session.commit()
        migrate()
        assert [(f.tmdb_id, f.votes, f.asked_for) for f in FilmFacts.query.order_by(FilmFacts.tmdb_id)] == [(1, 9000, 3), (2, None, 2)]
        assert film_facts.WANTS == 3
