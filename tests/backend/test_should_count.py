""""That should count" (should_count.py): an answer a puzzle wouldn't take, sent on, and put right for everybody who gave it."""
import json
from datetime import datetime, timedelta

import pytest

from helpers import H, client, todays_puzzle
from test_puzzle_games import GRID, SIGN
from test_puzzles import club, look, move  # noqa: F401 — fixtures

SEVEN = {'id': 807, 'title': 'Se7en', 'year': 1995, 'poster_url': None}
CUTS = {'prompts': [{'who': str(n), 'name': f'Actor {n}', 'photo': None, 'ask': f'Name a film with Actor {n}', 'films': [
    {'id': 807, 'names': ['Se7en'], 'year': 1995, 'votes': 9000, 'genres': [], 'poster': None}, {'id': 31, 'names': ['Quiet One'], 'year': 1990, 'votes': 10, 'genres': [], 'poster': None}]}
    for n in range(5)]}


@pytest.fixture
def today(club, monkeypatch):  # noqa: F811
    """`today('grid', state)`: that's the day's puzzle. TMDB has whatever's in `tmdb`; a search there finds `found`."""
    import enrich
    import film_facts
    import puzzles
    from app import app, db, Puzzle, PuzzlePlay
    tmdb, found = {}, []
    monkeypatch.setattr(film_facts, '_ask', lambda path, *_, **__: tmdb.get(path))
    monkeypatch.setattr(puzzles, 'titles', lambda typed, who: [dict(f) for f in found])

    def make(kind, state):
        with app.app_context():
            Puzzle.query.delete()
            db.session.add(Puzzle(day=puzzles.today(), kind=kind, state_json=json.dumps(state)))
            todays_puzzle(kind)
            db.session.commit()
        adm = client(club['Adm'])                              # (whoever answers has played it: test_it_doesnt_spoil_the_days)
        adm.post('/api/puzzle', json={'group_id': 1, 'start': True})
        with app.app_context():
            PuzzlePlay.query.filter_by(user_id=club['Adm']).update({'status': 'done', 'score': 0, 'state_json': json.dumps(puzzles.GAMES[kind].begin(datetime.utcnow()))})
            db.session.commit()
    make.club, make.tmdb, make.found = club, tmdb, found
    assert enrich
    return make


def ask(c, n=0, play=None):
    return c.post('/api/puzzle/ask', json={'group_id': 1, 'play': play or look(c).json['puzzle']['play']['id'], 'n': n})


def answers(club, **said):  # noqa: F811
    adm = client(club['Adm'])
    url = f"/api/groups/{club['slug']}/answers"
    r = adm.post(url, json=said) if said else adm.get(url)
    assert r.status_code == 200, r.json
    return r.json


def bell(uid):
    return [n for n in client(uid).get('/api/notifications').json['items']]


# ─── The grid ─────────────────────────────────────────────────────────────────

def test_a_film_tmdb_didnt_have_there_counts_for_everybody_who_said_it(today):
    """Ana and Bo both say it, and Bo's game is over on it. A yes fills both squares, gives the mistake back, and pays what's due."""
    from app import app, PuzzlePlay
    today('grid', GRID)
    today.tmdb['/movie/900'] = {'title': 'Left Out', 'release_date': '1996-02-02', 'vote_count': 40, 'genres': [{'id': 35}]}
    today.found.append({'id': 900, 'title': 'Left Out', 'year': 1996, 'poster_url': None})
    ana, bo = client(today.club['Ana']), client(today.club['Bo'])
    for c in (ana, bo):
        move(c, start=True)
        move(c, cell=0, say='shared')
        p = move(c, cell=1, say='Left Out').json['puzzle']
    assert p['refused'] == [{'n': 0, 'said': 'Left Out', 'asked': 'Somebody 1, Comedy', 'sent': False, 'ok': None}] and p['play']['left'] == 3
    for bad in ('nonsense', 'jibberish', 'gibberish'):
        p = move(bo, cell=1, say=bad).json['puzzle']
    assert p['play']['done'] and p['play']['earned'] == 1 and len(p['refused']) == 4
    r = ask(ana)
    assert r.json['puzzle']['refused'][0]['sent'] and ask(ana).status_code == 200                       # twice is once
    [w] = answers(today.club)['waiting']
    assert (w['said'], w['asked'], w['by'], w['label']) == ('Left Out', 'Somebody 1, Comedy', 'Ana', 'The grid') and (w['films'][-1]['title'], w['films'][-1]['fits']) == ('Left Out', False)
    assert answers(today.club, id=w['id'], film=900) == {'waiting': [], 'more': 0, 'held': 0}
    a, b = look(ana).json['puzzle'], look(bo).json['puzzle']
    assert a['play']['cells'][1]['film']['title'] == 'Left Out' and a['play']['left'] == 4 and a['play']['filled'] == 2 and not a['play']['done']
    assert b['play']['done'] and b['play']['filled'] == 2 and b['play']['earned'] == 1 and b['refused'][-1]['ok'] is True       # two squares are still one kernel
    assert not b['refused'][0]['sent']
    with app.app_context():
        assert PuzzlePlay.query.filter_by(user_id=today.club['Bo']).one().score == 20 - 3
    cy = client()                                                                                # somebody who plays it after that
    cy.post('/api/puzzle', json={'start': True})
    assert cy.post('/api/puzzle', json={'cell': 1, 'say': 'left out'}).json['puzzle']['play']['filled'] == 1
    n = bell(today.club['Ana'])[0]
    assert n['headline'] == '“Left Out” counts' and 'The grid' in n['detail']


def test_the_kernels_come_up_to_the_days_limit(today):
    from app import app, db, PuzzlePlay
    today('grid', GRID)
    today.found.append({'id': 13, 'title': 'Film13', 'year': 2002, 'poster_url': None})
    today.tmdb['/movie/13'] = {'title': 'Film13', 'release_date': '2002-01-01', 'vote_count': 500, 'genres': [{'id': 18}]}
    ana = client(today.club['Ana'])
    move(ana, start=True)
    for cell, say in ((0, 'film10'), (2, 'the film12'), (1, 'Film13'), (1, 'x1'), (1, 'x2'), (1, 'x3')):
        p = move(ana, cell=cell, say=say).json['puzzle']
    assert p['play']['done'] and p['play']['earned'] == 1 and p['refused'][-1]['said'] == 'Film13'
    ask(ana, p['refused'][-1]['n'])
    answers(today.club, id=answers(today.club)['waiting'][0]['id'], film=13)                         # it is a comedy, whatever TMDB says
    assert look(ana).json['puzzle']['play']['earned'] == 2 and '+1 🍿' in bell(today.club['Ana'])[0]['detail']
    with app.app_context():                                                                  # any time, the limit is the day's for them all
        import grid
        import should_count
        play = PuzzlePlay.query.filter_by(user_id=today.club['Ana']).one()
        play.daily, play.earned = False, 0
        db.session.add(PuzzlePlay(id='another', kind='marquee', day=play.day, user_id=play.user_id, group_id=1, state_json='{}', status='done', earned=4))
        db.session.commit()
        mine = {**json.loads(play.state_json), 'missed': 0}
        assert should_count._save(play, grid, GRID, mine) == 1 and play.earned == 1


# ─── Another name for a film ──────────────────────────────────────────────────

def test_another_name_is_right_from_then_on(today, monkeypatch):
    import deep_cuts
    from app import app, FilmAlias
    today('deep_cuts', CUTS)
    ana = client(today.club['Ana'])
    move(ana, start=True)
    move(ana, go=True)
    p = move(ana, say='Deadly Sins Movie').json['puzzle']
    assert p['play']['question']['not_one'] == 'Deadly Sins Movie' and p['refused'] == []           # the clock's running: not now
    p = move(ana, skip=True).json['puzzle']
    assert [(r['said'], r['asked']) for r in p['refused']] == [('Deadly Sins Movie', 'Name a film with Actor 0')] and p['play']['points'] == 0
    ask(ana)
    [w] = answers(today.club)['waiting']
    answers(today.club, id=w['id'], film=807)
    p = look(ana).json['puzzle']
    assert p['play']['log'][0]['film']['title'] == 'Se7en' and p['play']['points'] == 10
    with app.app_context():
        assert [(a.tmdb_id, a.name) for a in FilmAlias.query] == [(807, 'deadlysinsmovie')]
        mine = deep_cuts.begin(datetime.utcnow())                                            # in any game, however it's written
        deep_cuts.act(CUTS, mine, {'go': True}, datetime.utcnow())
        deep_cuts.act(CUTS, mine, {'say': 'the deadly sins movie (1995)'}, datetime.utcnow())
        assert mine['log'] == [{'film': 0, 'how': 'said'}]
        deep_cuts.act(CUTS, mine, {'go': True}, datetime.utcnow())
        deep_cuts.act(CUTS, mine, {'say': 'deadly sins movie 2010'}, datetime.utcnow())             # another year's isn't it
        assert len(mine['log']) == 1 and mine['said']


def test_a_better_answer_of_theirs_stays(today):
    import deep_cuts
    mine = {'log': [{'film': 1, 'how': 'said'}, {'film': None, 'how': 'time'}], 'asked_at': None, 'said': None, 'for': 40}
    deep_cuts.allow(CUTS, mine, 0, 0)
    deep_cuts.allow(CUTS, mine, 1, 0)
    assert [x['film'] for x in mine['log']] == [1, 0]


def test_the_marquee(today):
    today('marquee', SIGN)
    ana = client(today.club['Ana'])
    move(ana, start=True)
    for n in range(5):
        move(ana, letter='QXZKJ'[n])
    p = move(ana, solve='that spider one').json['puzzle']
    assert p['play']['done'] and not p['play']['solved'] and p['play']['earned'] == 0
    ask(ana)
    [w] = answers(today.club)['waiting']
    assert [f['id'] for f in w['films']] == [5] and w['asked'] == 'The title on the marquee'
    r = client(today.club['Adm']).post(f"/api/groups/{today.club['slug']}/answers", json={'id': w['id'], 'film': 999})
    assert r.status_code == 400
    answers(today.club, id=w['id'], film=5)
    p = look(ana).json['puzzle']
    assert p['play']['solved'] and p['play']['earned'] == 1


# ─── No, and who may ──────────────────────────────────────────────────────────

def test_no_changes_nothing(today):
    today('marquee', SIGN)
    ana = client(today.club['Ana'])
    move(ana, start=True)
    before = move(ana, solve='Batman').json['puzzle']['play']
    ask(ana)
    w = answers(today.club)['waiting'][0]
    assert answers(today.club, id=w['id'])['waiting'] == []
    p = look(ana).json['puzzle']
    assert {k: v for k, v in p['play'].items()} == before and p['refused'][0]['ok'] is False
    assert bell(today.club['Ana'])[0]['headline'] == '“Batman” doesn’t count'
    r = client(today.club['Adm']).post(f"/api/groups/{today.club['slug']}/answers", json={'id': w['id'], 'film': 5})          # answered already
    assert r.status_code == 200 and look(ana).json['puzzle']['play'] == before


def test_their_own_is_somebody_elses_to_answer(today):
    from app import app, db, GroupMembership
    today('marquee', SIGN)
    ana = client(today.club['Ana'])
    move(ana, start=True)
    for n in range(6):
        p = move(ana, solve=f'no {n}').json['puzzle']
    assert p['play']['done']
    with app.app_context():
        GroupMembership.query.filter_by(user_id=today.club['Ana'], group_id=1).one().role = 'organizer'
        db.session.commit()
    ask(ana)
    url = f"/api/groups/{today.club['slug']}/answers"
    assert ana.get(url).json == {'waiting': [], 'more': 0, 'held': 0} and len(answers(today.club)['waiting']) == 1
    i = answers(today.club)['waiting'][0]['id']
    ana.post(url, json={'id': i, 'film': 5})
    assert not look(ana).json['puzzle']['play']['solved'] and len(answers(today.club)['waiting']) == 1
    with app.app_context():
        GroupMembership.query.filter(GroupMembership.group_id == 1, GroupMembership.user_id != today.club['Ana'], GroupMembership.role.in_(('admin', 'organizer'))).update({'role': 'member'})
        db.session.commit()
    assert len(ana.get(url).json['waiting']) == 1                                            # there's nobody else


def test_a_title_is_its_own_films_first(today):
    import answers as a
    from app import app, db, FilmAlias, PoolFilm
    old, new = {'id': 653, 'names': ['Nosferatu'], 'year': 1922}, {'id': 6404, 'names': ['Nosferatu the Vampyre'], 'year': 1979}
    with app.app_context():
        db.session.add_all([FilmAlias(tmdb_id=6404, name='nosferatu'), PoolFilm(tmdb_id=348, title='Alien', year=1979, vote_count=9000)])
        db.session.commit()
        assert a.meant({'say': 'Nosferatu'}, [new, old]) is old and a.meant({'say': 'nosferatu'}, [new]) is new
        assert a.meant({'say': 'Nosferatu 1979'}, [new, old]) is new
        import should_count
        assert should_count._a_films_own('alien', 679) and not should_count._a_films_own('alien', 348) and not should_count._a_films_own('the bug one', 679)


def test_it_doesnt_spoil_the_days(today, monkeypatch):
    """Which film it was is the answer: whoever's still to play it doesn't see that until they have, or it's another day."""
    import puzzles
    from app import app, db, PuzzlePlay
    today('marquee', SIGN)
    ana = client(today.club['Ana'])
    move(ana, start=True)
    move(ana, solve='Batman')
    ask(ana)
    for status in ('open', None):
        with app.app_context():
            theirs = PuzzlePlay.query.filter_by(user_id=today.club['Adm'])
            theirs.update({'status': status}) if status else theirs.delete()
            db.session.commit()
        assert answers(today.club) == {'waiting': [], 'more': 0, 'held': 1}
    later = puzzles.today() + timedelta(days=1)
    monkeypatch.setattr(puzzles, 'today', lambda *_: later)
    assert len(answers(today.club)['waiting']) == 1


def test_who_can_send_and_who_can_answer(today, monkeypatch):
    import should_count
    from app import app, AnswerAsk
    today('marquee', SIGN)
    ana, bo, slug = client(today.club['Ana']), client(today.club['Bo']), today.club['slug']
    move(ana, start=True)
    for said in ('Batman', 'Catwoman'):
        move(ana, solve=said)
    theirs = look(ana).json['puzzle']['play']['id']
    move(bo, start=True)
    assert ask(bo, play=theirs).status_code == 404 and ask(ana, n=7).status_code == 404 and ask(ana, n='0').status_code == 404
    assert client().post('/api/puzzle/ask', json={'play': theirs, 'n': 0}).status_code == 401
    assert ana.get(f'/api/groups/{slug}/answers').status_code == 403
    monkeypatch.setattr(should_count, 'A_DAY', 1)
    assert ask(ana).status_code == 200 and ask(ana, n=1).status_code == 429
    r = client(today.club['Cy']).get('/api/groups/other/answers')                             # another club's organizers have none
    assert r.json == {'waiting': [], 'more': 0, 'held': 0}
    with app.app_context():
        i = AnswerAsk.query.one().id
    assert client(today.club['Cy']).post('/api/groups/other/answers', json={'id': i, 'film': 5}).status_code == 404
    visitor = client()
    visitor.post('/api/puzzle', json={'start': True})
    assert 'refused' not in visitor.post('/api/puzzle', json={'solve': 'Batman'}).json['puzzle']


def test_one_note_for_whoever_answers(today):
    from app import app, GroupMembership, Notification
    today('marquee', SIGN)
    ana = client(today.club['Ana'])
    move(ana, start=True)
    for said in ('Batman', 'Catwoman'):
        move(ana, solve=said)
    ask(ana), ask(ana, n=1)
    with app.app_context():
        assert sorted(n.user_id for n in Notification.query.filter_by(kind='answer_ask')) == sorted(m.user_id for m in GroupMembership.query.filter_by(group_id=1, role='admin'))
    assert bell(today.club['Adm'])[0]['headline'] == 'Should this answer count?'
    assert not [n for n in bell(today.club['Ana']) if n['kind'] == 'answer_ask']


def test_in_discord_its_the_same(today):
    from app import app
    today('marquee', SIGN)
    c = app.test_client()
    who = {'discord_user_id': '6600', 'discord_name': 'Ana', 'group_id': 1}
    post = lambda path, **d: c.post(f'/api/internal/puzzle{path}', headers=H, json={**who, **d})
    post('', start=True)
    p = post('', solve='Batman').json['puzzle']
    assert post('/ask', play=p['play']['id'], n=0).json['puzzle']['refused'][0]['sent']
    adm = {'discord_user_id': '6605', 'discord_name': 'Adm', 'group_id': '1'}
    [w] = c.get('/api/internal/puzzle/answers', headers=H, query_string=adm).json['waiting']
    assert c.get('/api/internal/puzzle/answers', headers=H, query_string=who).status_code == 403
    assert c.post('/api/internal/puzzle/answers', headers=H, json={**adm, 'id': w['id'], 'film': 5}).json['waiting'] == []


def test_what_was_waiting_goes_with_its_puzzle(today, monkeypatch):
    import places
    import puzzles
    from app import app, AnswerAsk
    today('marquee', SIGN)
    ana = client(today.club['Ana'])
    move(ana, start=True)
    for said in ('Batman', 'Catwoman'):
        move(ana, solve=said)
    ask(ana), ask(ana, n=1)
    answers(today.club, id=answers(today.club)['waiting'][0]['id'])
    with app.app_context():
        later = puzzles.today() + puzzles.KEEP + timedelta(days=2)
        monkeypatch.setattr(puzzles, 'today', lambda *_: later)
        puzzles.tidy()
        assert [(a.said, a.ok, a.puzzle_id) for a in AnswerAsk.query] == [('Batman', False, None)] and places
    assert answers(today.club)['waiting'] == []


def test_only_so_many_are_kept(today):
    import should_count
    mine = {}
    for n in range(30):
        should_count.noted(mine, 0, {'say': f'film {n % 20}'})
    assert len(mine['refused']) == should_count.KEPT and mine['refused'][-1][1] == 'film 9'
    should_count.noted(mine, 0, {'say': ' ', 'film': True})
    assert len(mine['refused']) == should_count.KEPT
