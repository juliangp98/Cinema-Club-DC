"""Nothing of TMDB's is kept for more than six months (tmdb_terms.py): it's asked again at five, a few films at a time, and
what it doesn't answer about in time goes. A theatre's words, OMDb's, and people's own stay. TMDB is faked throughout."""
import json
from collections import Counter
from datetime import date, datetime, timedelta

import pytest

from helpers import setup_db

IMG = 'https://image.tmdb.org/t/p/'
MINE = ('title', 'awards', 'ratings_json', 'content_rating')


class Tmdb:
    """Answers with this round's version of everything ('v1', then what `round` says), and remembers what it was asked."""
    def __init__(self):
        self.asked, self.gone, self.bad, self.down, self.round = [], set(), set(), False, 'v1'

    def get(self, url, headers=None, params=None, timeout=None):
        import requests
        path = url.split('/3', 1)[1]
        self.asked.append(path)
        if self.down or path in self.bad:
            raise requests.ConnectionError('no answer')
        r, v = requests.Response(), self.round
        r.status_code = 404 if path in self.gone else 200
        kind, tid = path.strip('/').split('/')[:2]
        person = lambda name, **k: {'id': 5, 'name': name, 'profile_path': f'/{name[:3]}-{v}.jpg', **k}
        r._content = json.dumps({
            'movie': {'id': tid, 'title': f'Film {tid}', 'imdb_id': f'tt{tid}', 'overview': f'Plot {v}', 'runtime': 90 + int(v[1:]), 'release_date': '1990-02-03',
                      'poster_path': f'/{tid}-{v}.jpg', 'backdrop_path': f'/b-{v}.jpg', 'tagline': f'Tagline {v}', 'vote_average': 7.5, 'vote_count': 10,
                      'popularity': 3, 'original_language': 'fr', 'genres': [{'id': 18, 'name': 'Drama' if v == 'v1' else 'Comedy'}],
                      'credits': {'cast': [person('Ann Actor', character='Ann')], 'crew': [person('Dee Director', job='Director')]},
                      'videos': {'results': [{'site': 'YouTube', 'type': 'Trailer', 'name': 'Official', 'key': f'key-{v}'}]},
                      'images': {'backdrops': [{'file_path': f'/s-{v}.jpg'}]}, 'cast': [person('Ann Actor')]},
            'tv': {'id': tid, 'poster_path': f'/tv-{v}.jpg'}, 'person': person('Pat Person'),
            'search': {'results': [person('Someone Else'), person('Sam Solo')]}}[kind]).encode()
        return r


@pytest.fixture
def world(monkeypatch):
    """Four of our films, two of the pool's, and a clock to move."""
    import app as core
    import enrich
    import film_facts
    import tmdb_terms
    setup_db()
    fake, start = Tmdb(), datetime(2027, 1, 1, 12)
    fake.now = start
    fake.later = lambda **k: setattr(fake, 'now', fake.now + timedelta(**k))
    monkeypatch.setattr(core, '_utcnow_naive', lambda: fake.now)
    monkeypatch.setattr(enrich._http, 'get', fake.get)
    monkeypatch.setattr(enrich, 'enrich_from_omdb', lambda *a, **k: pytest.fail('OMDb was asked'))
    monkeypatch.setattr(film_facts.time, 'sleep', lambda s: None)
    monkeypatch.setattr(film_facts, '_last', set())
    monkeypatch.setattr(tmdb_terms, '_off', {})
    monkeypatch.setenv('TMDB_API_TOKEN', 'x')
    with core.app.app_context():
        db = core.db
        for model in (core.PoolFilm, core.FilmFacts, core.LetterboxdEntry, core.Stub, core.PollOption, core.PosterColor):
            model.query.delete()
        core.Movie.query.update({'tmdb_id': None})
        old = {'tmdb_id': 1, 'director': 'Dee Director', 'starring': 'Ann Actor', 'description': 'Plot v0', 'release_year': '1990', 'runtime_minutes': 88,
               'poster_url': f'{IMG}w500/1-v0.jpg', 'crew_json': json.dumps([{'name': 'Dee Director', 'job': 'Director'}]),
               'cast_json': json.dumps([{'name': 'Ann Actor', 'character': 'Ann'}]), 'genres': 'drama,musical', 'awards': 'Won 2 Oscars',
               'ratings_json': '[]', 'content_rating': 'PG', 'details_refreshed_at': start}
        db.session.add_all([
            core.Movie(title='All theirs', **old),
            core.Movie(title='Venue poster', **{**old, 'tmdb_id': 2, 'poster_url': 'https://afisilver.test/p.jpg', 'description': 'The theatre wrote this.'}),
            core.PoolFilm(tmdb_id=3, title='Known', year=1990, vote_count=9000, refreshed_at=start),
            core.PoolFilm(tmdb_id=4, title='Deep cut', year=1990, vote_count=90, refreshed_at=start)])
        db.session.commit()
    yield fake


def look(sweep=True):
    """One of the server's looks (every ten minutes), with the daily sweep unless told otherwise."""
    import film_facts
    from app import app
    with app.app_context():
        film_facts._swept = None if sweep else film_facts.time.monotonic()
        try:
            film_facts._look()
        except film_facts.Unreachable:
            return False
        return True


def weekly():
    """The weekly list is in, with both the pool's films on it."""
    from app import app, db, PoolFilm, _utcnow_naive
    with app.app_context():
        PoolFilm.query.update({'refreshed_at': _utcnow_naive()})
        db.session.commit()


def film(title):
    from app import app, Movie
    with app.app_context():
        m = Movie.query.filter_by(title=title).one()
        return {c.name: getattr(m, c.name) for c in Movie.__table__.columns}


def rows(model, **by):
    import app as core
    with core.app.app_context():
        m = getattr(core, model)
        return [{c.name: getattr(x, c.name) for c in m.__table__.columns} for x in m.query.filter_by(**by)]


def add(*things):
    from app import app, db
    with app.app_context():
        db.session.add_all(things)
        db.session.commit()
        return [t.id for t in things]


# ─── When ─────────────────────────────────────────────────────────────────────

def play(monkeypatch, asked, start, days, down=lambda day: False):
    """Look every ten minutes for that many days. {day: films asked}, and how old each was then."""
    import app as core
    import tmdb_terms
    now = [start]
    monkeypatch.setattr(core, '_utcnow_naive', lambda: now[0])
    monkeypatch.setattr(tmdb_terms, '_off', {})
    by_day, ages = Counter(), []
    for n in range(days * 144):
        now[0] = start + timedelta(minutes=10 * n)
        day = (now[0] - start).days
        if n % 6 == 0 or any(at < now[0] - tmdb_terms.OLD for at in asked.values()):
            for tid in tmdb_terms.turn(asked):
                if not down(day):
                    ages.append(now[0] - asked[tid])
                    asked[tid] = now[0]
                    by_day[day] += 1
    return by_day, ages


def test_a_first_hours_films_come_round_spread_over_days(monkeypatch):
    start = datetime(2027, 1, 1)
    asked = {n: start - timedelta(days=149) + timedelta(seconds=n) for n in range(1200)}      # all within twenty minutes
    by_day, ages = play(monkeypatch, asked, start, 6)
    assert sum(by_day.values()) == 1200 and max(by_day.values()) == 576 and len(by_day) == 3
    assert max(ages) < timedelta(days=153)
    spread = sorted(asked.values())
    assert spread[-1] - spread[0] > timedelta(days=2)                              # so the round after that one is spread too


def test_after_a_long_outage_they_still_make_it_a_day_at_a_time(monkeypatch):
    start = datetime(2027, 1, 1)
    asked = {n: start - timedelta(days=174) + timedelta(seconds=n) for n in range(4550)}
    by_day, ages = play(monkeypatch, asked, start, 7, down=lambda day: day < 1)
    assert len(ages) == 4550 and max(ages) < timedelta(days=180) and max(by_day.values()) < 1300


def test_one_it_fails_on_waits_a_day_and_holds_nothing_up(world):
    import tmdb_terms
    from app import app
    look()
    world.later(days=151)
    world.bad = {'/movie/1'}
    world.asked.clear()
    assert look() and '/movie/3' in world.asked and world.asked.count('/movie/1') == 1
    look()
    assert world.asked.count('/movie/1') == 1
    world.later(days=1, minutes=1)
    world.bad = set()
    with app.app_context():
        assert not tmdb_terms.waiting(1)
    look()
    assert world.asked.count('/movie/1') == 2 and film('All theirs')['description'] == 'Plot v1'


# ─── Our own films ────────────────────────────────────────────────────────────

def test_every_copy_is_renewed_and_nobody_elses_words_are(world):
    was = film('Venue poster')
    look()
    m, v = film('All theirs'), film('Venue poster')
    assert (m['description'], m['runtime_minutes'], m['poster_url'], m['trailer_key']) == ('Plot v1', 91, f'{IMG}w500/1-v1.jpg', 'key-v1')
    assert set(m['genres'].split(',')) == {'drama', 'musical'} and m['trailer_link'].endswith('key-v1')
    assert (v['poster_url'], v['description']) == ('https://afisilver.test/p.jpg', 'The theatre wrote this.')
    assert v['tagline'] == 'Tagline v1' and [v[k] for k in MINE] == [was[k] for k in MINE]
    world.asked.clear()
    look()
    assert not world.asked                                                          # once in five months
    world.round = 'v2'
    world.later(days=151)
    weekly()
    look()
    m, v = film('All theirs'), film('Venue poster')
    assert sorted(world.asked) == ['/movie/1', '/movie/2', '/movie/3']
    assert (m['description'], m['poster_url'], m['genres']) == ('Plot v2', f'{IMG}w500/1-v2.jpg', 'comedy,musical')     # OMDb's genre stays
    assert (v['poster_url'], v['description'], v['awards']) == ('https://afisilver.test/p.jpg', 'The theatre wrote this.', 'Won 2 Oscars')
    p, = rows('PoolFilm', tmdb_id=3)
    assert (p['tagline'], p['overview'], p['title']) == ('Tagline v2', 'Plot v2', 'Known')
    f, = rows('FilmFacts', tmdb_id=3)
    assert json.loads(f['stills_json']) == ['/s-v2.jpg'] and f['asked_at'] == world.now and f['genres'] == 'comedy'


def test_the_scraper_says_what_is_tmdbs(world):
    from app import app, db, Movie
    from scrapers.sync import _apply_movie_fields
    venue = {'title': 'New', 'description': 'From the venue.', 'poster_url': 'https://v.test/p.jpg', 'runtime_minutes': 100, 'director': 'V. Enue'}
    crew = json.dumps([{'name': 'Dee Director', 'job': 'Director'}])
    with app.app_context():
        m = Movie(title='New')
        db.session.add(m)
        _apply_movie_fields(m, venue, None)
        assert not m.tmdb_fields
        _apply_movie_fields(m, venue, {'tmdb_id': 9, 'poster_url': f'{IMG}w500/9.jpg', 'release_year': '1990', 'director': 'From OMDb', 'crew_json': '[]'})
        assert set(m.tmdb_fields.split(',')) == {'poster_url', 'release_year'} and m.description == 'From the venue.'
        _apply_movie_fields(m, venue, {'tmdb_id': 9, 'director': 'Dee Director', 'crew_json': crew})      # TMDB has no poster now: the venue's
        assert m.poster_url == venue['poster_url'] and set(m.tmdb_fields.split(',')) == {'release_year', 'director'}
        db.session.rollback()


def test_two_films_made_one_remember_whose_is_whose(world):
    from app import app, Movie
    from references import fill_gaps
    with app.app_context():
        keep, dup = Movie(title='A', description='Ours.', tmdb_fields=''), Movie(title='A', tmdb_id=9, description='T', tagline='T', runtime_minutes=90,
                                                                                tmdb_fields='description,runtime_minutes')
        fill_gaps(keep, dup)
        assert keep.description == 'Ours.' and keep.runtime_minutes == 90 and keep.tmdb_fields == 'runtime_minutes'


# ─── What goes ────────────────────────────────────────────────────────────────

def theirs(user=1):
    """Someone's diary entry and two stubs, with TMDB's details beside their own words."""
    from app import LetterboxdEntry, Stub
    day = date(2026, 12, 1)
    return add(LetterboxdEntry(user_id=user, guid='g1', title='Film 7', year=1990, tmdb_id=7, watched_on=day, rating=4.5, review='Loved it.',
                               genres='drama', runtime=80, details_at=datetime(2027, 1, 1)),
               Stub(user_id=user, title='Film 7', title_key='film 7', year=1990, tmdb_id=7, seen_on=day, source='letterboxd', rating=4.5, review='Loved it.',
                    poster_url=f'{IMG}w342/7-v0.jpg', created_at=datetime(2027, 1, 1)),
               Stub(user_id=user, title='Film 8', title_key='film 8', year=1990, poster_of=8, seen_on=day, source='post', rating=3,
                    poster_url=f'{IMG}w342/8-v0.jpg', created_at=datetime(2027, 1, 1)))


OWN_WORDS = ('title', 'year', 'rating', 'review', 'source', 'seen_on', 'watched_on')
own_words = lambda: [{k: r.get(k) for k in OWN_WORDS} for m in ('LetterboxdEntry', 'Stub') for r in rows(m)]


def test_six_months_without_an_answer_and_it_all_goes_then_comes_back(world):
    theirs()
    words = own_words()
    assert look()
    assert rows('LetterboxdEntry')[0]['runtime'] == 91 and [s['poster_url'][-6:] for s in rows('Stub')] == ['v1.jpg', 'v1.jpg']
    mine = {k: film('All theirs')[k] for k in MINE}
    world.down = True
    world.later(days=179)
    assert not look() and film('All theirs')['description'] == 'Plot v1' and rows('PoolFilm', tmdb_id=3)[0]['tagline']
    world.later(days=2)
    assert not look()
    m, v = film('All theirs'), film('Venue poster')
    assert not any(m[k] for k in ('description', 'poster_url', 'tagline', 'cast_json', 'director', 'release_year', 'runtime_minutes', 'trailer_link', 'imdb_id'))
    assert m['genres'] == 'musical' and m['tmdb_id'] == 1 and {k: m[k] for k in MINE} == mine
    assert (v['poster_url'], v['description'], v['tagline']) == ('https://afisilver.test/p.jpg', 'The theatre wrote this.', None)
    assert own_words() == words and not rows('LetterboxdEntry')[0]['runtime'] and not any(s['poster_url'] for s in rows('Stub'))
    assert not any(f['cast_names'] or f['stills_json'] for f in rows('FilmFacts'))
    world.down, world.round = False, 'v3'
    assert look()
    m = film('All theirs')
    assert (m['description'], m['runtime_minutes'], m['poster_url']) == ('Plot v3', 93, f'{IMG}w500/1-v3.jpg') and m['genres'] == 'comedy,musical'


def test_without_a_token_the_time_still_runs_out(world, monkeypatch):
    look()
    monkeypatch.delenv('TMDB_API_TOKEN')
    monkeypatch.setattr('enrich._tmdb_token', lambda: '')
    world.asked.clear()
    world.later(days=181)
    assert look() and not world.asked and not film('All theirs')['description']


def test_a_film_tmdb_dropped_goes_at_once(world):
    theirs()
    look()
    words = own_words()
    world.later(days=151)
    weekly()
    world.gone = {'/movie/1', '/movie/3', '/movie/7'}
    look()
    m, p = film('All theirs'), rows('PoolFilm', tmdb_id=3)[0]
    assert (m['tmdb_id'], m['enrich_attempted_at'], m['description'], m['poster_url']) == (None, None, None, None) and m['awards'] == 'Won 2 Oscars'
    assert (p['title'], p['tagline'], p['overview'], p['cast_json']) == ('Known', None, None, None)
    assert own_words() == words and rows('LetterboxdEntry')[0]['genres'] is None and film('Venue poster')['tagline'] == 'Tagline v1'


def test_a_film_that_drops_off_the_weekly_list_is_kept_up_then_goes(world):
    from app import app, db, PoolFilm
    look()
    assert '/movie/4' not in world.asked                                            # a deep cut: the weekly list renews it
    world.later(days=31)
    with app.app_context():
        PoolFilm.query.filter_by(tmdb_id=3).update({'refreshed_at': world.now})
        db.session.commit()
    look()
    p, = rows('PoolFilm', tmdb_id=4)
    assert '/movie/4' in world.asked and (p['title'], p['poster_url'], p['genres']) == ('Film 4', f'{IMG}w500/4-v1.jpg', 'drama')
    world.gone = {'/movie/4'}
    world.later(days=151)
    look()
    assert not rows('PoolFilm', tmdb_id=4)


def test_one_with_no_clock_starts_from_when_it_was_last_asked(world):
    import tmdb_terms
    world.down = True
    world.later(days=100)
    look()
    started = {f['tmdb_id']: f['asked_at'] for f in rows('FilmFacts')}
    assert started[1] == datetime(2027, 1, 1, 12)                                   # not from today
    world.later(days=300)
    assert not look()
    assert min(f['asked_at'] for f in rows('FilmFacts')) >= world.now - tmdb_terms.GONE      # and one far too old has a few days to answer


# ─── Polls ────────────────────────────────────────────────────────────────────

def poll(*answers):
    from app import Poll, PollCategory, PollOption
    p, = add(Poll(title='Best', group_id=1, created_by=1, created_at=datetime(2027, 1, 1)))
    c, = add(PollCategory(poll_id=p, title='Best'))
    return add(*[PollOption(category_id=c, text=t, extra_data=json.dumps(x)) for t, x in answers])


def test_a_polls_pictures_are_renewed_too(world):
    omdb = 'https://m.media-amazon.com/p.jpg'
    poll(('Film 1', {'kind': 'film', 'tmdb_id': 1, 'poster_url': f'{IMG}w342/1-v0.jpg', 'year': 1990}),
         ('Ann Actor (Film 1)', {'kind': 'person', 'tmdb_id': 1, 'poster_url': f'{IMG}w342/1-v0.jpg', 'photo_url': f'{IMG}w185/Ann-v0.jpg', 'detail': 'Film 1'}),
         ('Sam Solo', {'kind': 'person', 'photo_url': f'{IMG}w185/Sam-v0.jpg'}), ('Pat', {'kind': 'person', 'tmdb_id': 5, 'photo_url': f'{IMG}w185/Pat-v0.jpg'}),
         ('A show', {'kind': 'tv', 'tmdb_id': 1, 'poster_url': f'{IMG}w342/tv-v0.jpg'}), ('OMDb had it', {'kind': 'film', 'poster_url': omdb}))
    extras = lambda: {o['text']: json.loads(o['extra_data']) for o in rows('PollOption')}
    look()
    x = extras()
    assert x['Film 1'] == {'kind': 'film', 'tmdb_id': 1, 'poster_url': f'{IMG}w342/1-v1.jpg', 'year': 1990}      # with its film, at the size it had
    assert x['A show']['poster_url'].endswith('tv-v0.jpg') and not {p for p in world.asked if '/movie' not in p}
    world.later(days=91)                                                            # the pictures may have waited in a draft
    look(), look()
    x = extras()
    assert x['Ann Actor (Film 1)']['photo_url'].endswith('Ann-v1.jpg') and x['Sam Solo']['photo_url'].endswith('Sam-v1.jpg')
    assert x['Pat']['photo_url'].endswith('Pat-v1.jpg') and x['A show']['poster_url'].endswith('tv-v1.jpg') and x['OMDb had it']['poster_url'] == omdb
    world.asked.clear()
    look()
    assert not world.asked
    world.down = True
    world.later(days=181)
    look()
    assert not any('image.tmdb.org' in json.dumps(x) for x in extras().values())
    assert extras()['Ann Actor (Film 1)']['detail'] == 'Film 1' and extras()['OMDb had it']['poster_url'] == omdb


# ─── What can't be renewed ────────────────────────────────────────────────────

def test_old_games_drafts_and_alerts_lose_the_pictures_and_keep_the_rest(world):
    from app import Challenge, Notification, PollDraft, QuizRound, ScrapeEvent, TriviaQuestion
    then, pic = world.now - timedelta(days=31), f'{IMG}w342/1.jpg'
    brief = {'key': 'film:1', 'title': 'Film 1', 'year': 1990, 'poster_url': pic}
    clues = [{'text': 'A critic wrote this.', 'from': 'tmdb'}, {'text': 'A member did.', 'from': 'club'}]
    tagline = {'kind': 'tagline', 'prompt': 'Which film’s tagline is “See it.”?', 'options': ['Film 1', 'Film 2'], 'answer': 0}
    q = {'group_id': 1, 'user_id': 1, 'day': then.date()}
    add(QuizRound(kind='still', status='done', score=1, earned=3, created_at=then, state_json=json.dumps({'path': '/a.jpg', 'spare': ['/b.jpg'], 'focus': [.5, .5], 'film': brief}), **q),
        QuizRound(kind='reviews', status='open', created_at=then, state_json=json.dumps({'clues': clues, 'film': brief}), **q),
        QuizRound(kind='higher_lower', status='open', created_at=then, state_json=json.dumps({'chain': [brief]}), **q),
        QuizRound(kind='higher_lower', status='open', created_at=world.now, state_json=json.dumps({'chain': [brief]}), **q),
        Challenge(group_id=1, created_by=1, kind='trivia', status='done', closes_at=then, created_at=then, state_json=json.dumps({'sets': {'0': [tagline]}, 'winners': [1]})),
        Challenge(group_id=1, created_by=1, kind='trivia', status='open', closes_at=world.now, created_at=then, state_json=json.dumps({'sets': {'0': [tagline]}})),
        PollDraft(group_id=1, user_id=1, prompt='p', created_at=then, data_json=json.dumps({'categories': [{'options': [{'text': 'Film 1', 'extra': {'poster_url': pic}}]}]})),
        ScrapeEvent(theatre_id=1, event_type='new_drop', created_at=then, payload_json=json.dumps({'new_showtime_count': 4, 'movie_summaries': [brief]})),
        Notification(user_id=1, kind='showings', created_at=then, payload_json=json.dumps({'title': 'Film 1', 'poster_url': pic})),
        TriviaQuestion(group_id=1, day=then.date(), slot='daily', kind='tagline', prompt=tagline['prompt'], options_json='["Film 1"]', answer=0, created_at=then))
    look()
    still, reviews, left, fresh = [(r['status'], r['score'], r['earned'], json.loads(r['state_json'])) for r in rows('QuizRound')[-4:]]
    assert still == ('done', 1, 3, {'path': None, 'spare': [], 'focus': [.5, .5], 'film': {**brief, 'poster_url': None}})
    assert reviews[0] == 'done' and [c['text'] for c in reviews[3]['clues']] == ['', 'A member did.']
    assert left[0] == 'open' and left[3]['chain'][0]['title'] == 'Film 1' and not left[3]['chain'][0]['poster_url']
    assert fresh[3]['chain'][0]['poster_url'] == pic
    done, still_on = [json.loads(c['state_json']) for c in rows('Challenge')[-2:]]
    assert 'See it.' not in json.dumps(done) and done['winners'] == [1] and done['sets']['0'][0]['options'] == ['Film 1', 'Film 2']
    assert still_on['sets']['0'][0]['prompt'] == tagline['prompt']
    assert 'image.tmdb.org' not in ''.join([rows('PollDraft')[-1]['data_json'], rows('ScrapeEvent')[-1]['payload_json'], rows('Notification')[-1]['payload_json']])
    assert json.loads(rows('ScrapeEvent')[-1]['payload_json'])['new_showtime_count'] == 4
    assert rows('TriviaQuestion')[-1]['prompt'] == 'Which film’s tagline was it?' and rows('TriviaQuestion')[-1]['options_json'] == '["Film 1"]'


def test_a_years_nominees_stay_and_their_pictures_are_found_again(world):
    from app import AwardsList
    data = {'announced': True, 'film': {'categories': [{'title': 'Best Picture', 'nominees': [{'film': 'Film 1'}]}], 'ready': [{'poster_url': f'{IMG}w342/1.jpg'}]}}
    add(AwardsList(show='oscars', year=2027, data_json=json.dumps(data), updated_at=world.now - timedelta(days=31)))
    look()
    kept = json.loads(rows('AwardsList')[-1]['data_json'])
    assert kept == {'announced': True, 'film': {'categories': data['film']['categories']}}


def test_a_poster_nothing_shows_loses_its_color(world):
    from app import app, db, PosterColor
    shown, not_shown, omdb = f'{IMG}w92/1-v1.jpg', f'{IMG}w92/old.jpg', 'https://m.media-amazon.com/x.jpg'
    with app.app_context():
        db.session.add_all(PosterColor(url=u, color='#123456', read_at=world.now - timedelta(days=31)) for u in (shown, not_shown, omdb))
        db.session.commit()
    look()
    assert {p['url'] for p in rows('PosterColor')} == {shown, omdb}
