"""Closest without going over (closest.py): one film for the whole club, guesses nobody sees until it closes, and who's paid."""
import json
from datetime import datetime, timedelta

import pytest

from helpers import client, known_films


@pytest.fixture
def films(club):
    """Known 0 made $20M, Known 1 $30M, and so on."""
    known_films()
    return club


def start(c, who='Ana', film=860010, **more):
    return client(c[who]).post('/api/closest', json={'group_id': c['G'], 'film': film, 'deadline': 'hour', **more})


def say(c, who, cid, guess):
    return client(c[who]).post(f'/api/closest/{cid}/guess', json={'guess': guess})


def over(cid):
    """Its time is up."""
    import closest
    from app import app, db, Closest
    with app.app_context():
        db.session.get(Closest, cid).closes_at = datetime.utcnow() - timedelta(minutes=1)
        db.session.commit()
        closest.settle_due()


def table(c, who='Ana'):
    return client(c[who]).get(f"/api/closest?group_id={c['G']}").json


def kernels(c, who):
    return client(c[who]).get(f"/api/kernels?group_id={c['G']}").json['challenges']


def played(c, **guesses):
    """One from start to end; {who: what they said}."""
    cid = start(c).json['on']['id']
    for who, guess in guesses.items():
        r = say(c, who, cid, guess)
        assert r.status_code == 200, r.json
    over(cid)
    return cid


# ─── Money ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('said, dollars', [
    ('$250 million', 250_000_000), ('250m', 250_000_000), ('250', 250_000_000), ('250 mil', 250_000_000), ('$1.2 billion', 1_200_000_000), ('1.2B', 1_200_000_000), ('1.2bn', 1_200_000_000),
    ('250,000,000', 250_000_000), ('$250,000,000 dollars', 250_000_000), ('  90  Million dollars ', 90_000_000), ('.5 billion', 500_000_000), ('750k', 750_000), ('900 thousand', 900_000),
    ('1500', 1_500_000_000), ('1 dollar', 1), (42_000_000, 42_000_000), ('$87.5M', 87_500_000), ('1,200', 1_200_000_000), ('123456', 123_456),
    ('', None), ('lots', None), ('0', None), ('-5', None), ('99 billion', None), ('1.2.3', None), (None, None), ('1e9', None), ('$', None), (True, None), ([5], None), ('5 6', None), (10**11, None), ('nan', None), ('9' * 60, None)])
def test_what_people_type(said, dollars):
    import closest
    assert closest.read(said) == dollars


def test_amounts_in_words():
    import closest
    assert [closest.says(n) for n in (187_400_000, 250_000_000, 1_245_000_000, 2_000_000_000, 999_000, 1_000_000, 100_000, 1)] == ['$187.4M', '$250M', '$1.245B', '$2B', '$999K', '$1M', '$100K', '$1']


# ─── Playing ──────────────────────────────────────────────────────────────────

def test_the_closest_without_going_over(films):
    c = films
    r = start(c)
    on = r.json['on']
    assert r.status_code == 201 and on['film'] | {'poster_url': None} == {'id': 860010, 'title': 'Known 10', 'year': 1990, 'poster_url': None} and 'made' not in json.dumps(r.json)       # it made $120M
    assert say(c, 'Ana', on['id'], '$90 million').json['on']['mine'] == {'amount': 90_000_000, 'says': '$90M'}
    say(c, 'Bo', on['id'], '119')
    say(c, 'Cy', on['id'], '$121 million')
    assert say(c, 'Ana', on['id'], '100 million').json['on']['mine']['says'] == '$100M'                               # changed their mind
    now = table(c, 'Di')['on']
    assert now['guesses'] == 3 and now['mine'] is None and not {'made', 'said'} & set(now) and '119' not in json.dumps(now)
    over(on['id'])
    done = table(c, 'Di')
    assert done['on'] is None and done['last']['made_says'] == '$120M'
    assert [(g['user']['name'], g['says'], g['over'], g['winner'], g['earned']) for g in done['last']['said']] == [('Cy', '$121M', True, False, 0), ('Bo', '$119M', False, True, 3), ('Ana', '$100M', False, False, 0)]
    assert (kernels(c, 'Bo'), kernels(c, 'Ana'), kernels(c, 'Cy')) == (3, 0, 0)
    assert say(c, 'Di', on['id'], '5').json['error'] == "That one's closed."
    bells = [client(c[w]).get('/api/notifications').json for w in ('Bo', 'Cy', 'Di')]
    said = [[(n['headline'], n['detail']) for n in b['items'] if 'Known 10' in n['headline']] for b in bells]
    assert said == [[('You came closest on Known 10', 'It made $120M. You said $119M. +3 🍿')], [('Bo came closest on Known 10', 'It made $120M. You said $121M.')], []]


@pytest.mark.parametrize('guesses, paid', [
    ({'Ana': '120', 'Bo': '120', 'Cy': '1'}, {'Ana': 3, 'Bo': 3, 'Cy': 0}),                  # two said the same, and it's right on it
    ({'Ana': '121', 'Bo': '500'}, {'Ana': 0, 'Bo': 0}),                                      # everybody over
    ({'Ana': '120'}, {'Ana': 0}),                                                            # nobody to beat
])
def test_who_is_paid(films, guesses, paid):
    played(films, **guesses)
    assert {who: kernels(films, who) for who in paid} == paid
    told = [n['headline'] for n in client(films['Ana']).get('/api/notifications').json['items'] if 'Known 10' in n['headline']]
    assert told == ['Everybody went over on Known 10' if not any(paid.values()) and len(paid) > 1 else 'You came closest on Known 10']


def test_five_a_day_at_most(films):
    for _ in range(3):
        played(films, Ana='119', Bo='1', Cy='2')
    assert kernels(films, 'Ana') == 5


def test_nobody_guessed(films):
    cid = played(films)
    last = table(films)['last']
    assert last['id'] == cid and last['said'] == [] and last['made_says'] == '$120M'


def test_one_at_a_time_and_calling_it_off(films):
    c = films
    cid = start(c).json['on']['id']
    assert start(c, 'Bo').json['error'] == "There's one on already. Guess that first."
    assert client(c['Bo']).post(f'/api/closest/{cid}/cancel').json['error'] == 'Only whoever started it can call it off.'
    say(c, 'Bo', cid, '50')
    assert client(c['Ana']).post(f'/api/closest/{cid}/cancel').json['error'] == 'Somebody has guessed, so it runs to the end.'
    over(cid)
    cid = start(c, 'Bo', film=860011).json['on']['id']
    say(c, 'Bo', cid, '50')
    assert client(c['Bo']).post(f'/api/closest/{cid}/cancel').json['on'] is None                                       # only their own guess
    assert start(c).status_code == 201


def test_the_film_youre_dealt(films):
    from app import app, db, Closest
    c = films
    deal = lambda **k: client(c['Ana']).get('/api/closest', query_string={'group_id': c['G'], 'deal': 1, **k}).json
    first = deal()['film']
    assert first['id'] and first['poster_url'] and set(first) == {'id', 'title', 'year', 'poster_url'}
    assert all(deal(but=first['id'])['film']['id'] != first['id'] for _ in range(30))
    with app.app_context():
        db.session.add_all([Closest(group_id=c['G'], created_by=c['Ana'], tmdb_id=860000 + i, title='x', made=1, closes_at=datetime.utcnow(), status='done', decided_at=datetime.utcnow()) for i in range(47)])
        db.session.commit()
    assert {deal()['film']['id'] for _ in range(5)} == {860047}                                                        # not one they had lately
    assert deal(but=860047)['film'] is None
    for bad in (None, 5, '860010', 'x'):
        assert start(c, film=bad).status_code == 400, bad


def test_who_may(films):
    from app import app, db, Group, GroupMembership
    c = films
    cid = start(c).json['on']['id']
    assert client(c['Eve']).get(f"/api/closest?group_id={c['G']}").status_code == 403 and say(c, 'Eve', cid, '5').status_code == 404
    assert client().get(f"/api/closest?group_id={c['G']}").status_code == 401
    with app.app_context():
        GroupMembership.query.filter_by(user_id=c['Di'], group_id=c['G']).update({'role': 'viewer'})
        db.session.commit()
    assert say(c, 'Di', cid, '5').status_code == 400 and table(c, 'Di')['takes_part'] is False
    with app.app_context():
        db.session.get(Group, c['G']).challenges_enabled = False
        db.session.commit()
    assert say(c, 'Bo', cid, '5').status_code == 200                                                                   # what had begun goes on
    over(cid)
    assert start(c, 'Bo').json['error'] == 'Challenges are off in this club.'


def test_play_says_its_waiting(films):
    c = films
    summary = lambda who: client(c[who]).get(f"/api/play?group_id={c['G']}").json
    before = summary('Bo')['todo']
    cid = start(c).json['on']['id']
    assert summary('Bo')['closest'] == {'id': cid, 'title': 'Known 10', 'year': 1990, 'guessed': False} and summary('Bo')['todo'] == before + 1
    say(c, 'Bo', cid, '50')
    assert summary('Bo')['closest']['guessed'] and summary('Bo')['todo'] == before


# ─── In the channel ───────────────────────────────────────────────────────────

@pytest.fixture
def server(films):
    """The club has a Discord server, with Ana and Bo in it."""
    from app import app, db, DiscordServer, DiscordServerMember, User
    with app.app_context():
        db.session.get(User, films['Ana']).discord_user_id = '9910'
        db.session.add(DiscordServer(guild_id='777', group_id=films['G'], channel_id='778', channel_name='films'))
        db.session.add_all([DiscordServerMember(guild_id='777', discord_user_id=u) for u in ('9910', '9911')])
        db.session.commit()
    return films


def test_its_post_never_gives_anything_away_and_names_who_can_be_named(server):
    import closest
    import poll_sheets
    from app import app, db, Closest, DiscordPost, User
    c = server
    cid = start(c, announce='now').json['on']['id']
    with app.app_context():
        post = DiscordPost.query.filter_by(kind='closest', ref_id=cid).one()
        post.status, post.dirty = 'posted', False
        db.session.commit()
    for who, guess in (('Ana', '77'), ('Bo', '119'), ('Cy', '133')):
        say(c, who, cid, guess)
    with app.app_context():
        now = closest.post_payload(db.session.get(Closest, cid))
        assert DiscordPost.query.filter_by(kind='closest').one().dirty
        assert now['by'] == 'Ana' and now['guesses'] == 3 and now['sheet'] is None and not {'made', 'said'} & set(now)
    over(cid)
    with app.app_context():
        it = db.session.get(Closest, cid)
        now = closest.post_payload(it)
        assert [(g['name'], g['says'], g['winner']) for g in now['said']] == [(None, '$133M', False), ('Bo', '$119M', True), ('Ana', '$77M', False)]       # Cy isn't in the server
        path = now['sheet'].split('/api/poll-sheets/')[1]
        assert path.startswith(f'l{cid}-') and client().get(f'/api/poll-sheets/{path}').status_code == 200
        db.session.get(User, c['Bo']).share_prefs = json.dumps({'challenge': 'never'})
        db.session.commit()
        assert closest.post_payload(it)['said'][1]['name'] is None and poll_sheets.of_closest(it) != now['sheet']      # and the picture with their name is gone


def test_the_picture_holds_a_crowd():
    """Pins on top of each other, long names, and amounts miles apart."""
    import poll_sheets
    for said in ([(1, '$1', '', False), (120_000_000, '$120M', 'Wolfeschlegelsteinhausenbergerdorff', True), (10**10, '$10B', 'Max', False)],
                 [(119_000_000 + i, '$119M', f'Member {i}', i == 24) for i in range(25)], [(120_000_000, '$120M', 'Ana', True)]):
        whole, img = poll_sheets._line([], 120_000_000, '$120M', tuple(said))
        assert whole and img.size == (820, 300)


def test_a_deleted_club_and_a_merged_account(films):
    import accounts
    import references
    from app import app, db, Closest, ClosestGuess, Group, User
    c = films
    cid = start(c).json['on']['id']
    say(c, 'Bo', cid, '50')
    say(c, 'Cy', cid, '60')
    with app.app_context():
        accounts.merge(db.session.get(User, c['Bo']), db.session.get(User, c['Cy']))
        db.session.commit()
        assert [(g.user_id, g.amount) for g in ClosestGuess.query] == [(c['Bo'], 50_000_000)]
        references.delete_club(db.session.get(Group, c['G']))
        db.session.commit()
        assert Closest.query.count() == ClosestGuess.query.count() == 0


def test_a_guess_that_lands_as_its_decided(films, monkeypatch):
    """Between looking whether it's open and saying it, somebody else's request decides it."""
    import closest
    from app import db, Closest
    c, real = films, closest.read
    cid = start(c).json['on']['id']
    say(c, 'Ana', cid, '100')
    say(c, 'Bo', cid, '90')

    def read(said):
        it = db.session.get(Closest, cid)
        it.closes_at = datetime.utcnow() - timedelta(seconds=1)
        db.session.commit()
        closest.settle(it)
        return real(said)
    monkeypatch.setattr(closest, 'read', read)
    assert say(c, 'Cy', cid, '119').json['error'] == "That one's closed."
    assert [(g['user']['name'], g['winner'], g['earned']) for g in table(c)['last']['said']] == [('Ana', True, 2), ('Bo', False, 0)]


def test_merged_after_its_decided_the_win_stays(films):
    import accounts
    from app import app, db, ClosestGuess, User
    c = films
    played(c, Bo='50', Cy='100', Di='60')
    with app.app_context():
        accounts.merge(db.session.get(User, c['Bo']), db.session.get(User, c['Cy']))
        db.session.commit()
        assert (c['Bo'], 100_000_000, 3) in [(g.user_id, g.amount, g.earned) for g in ClosestGuess.query]
    assert kernels(c, 'Bo') == 3


def test_something_to_send(films):
    c = films
    played(c, Ana='114', Bo='150')                                 # it made $120M
    ana, bo = (table(c, who)['last']['send'] for who in ('Ana', 'Bo'))
    assert ana['marks'] == '🎯' and ana['said'] == '5% under, closest of 2' and bo['marks'] == '💥' and bo['said'] == '25% over'
    assert 'send' not in table(c, 'Cy')['last'] and 'Bo' not in str(ana)
