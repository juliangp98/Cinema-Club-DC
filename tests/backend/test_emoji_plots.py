"""The Emoji plot game's puzzles (emoji_plots.py): made ahead, a few a day, from OMDb's plot of the film, by its IMDb id,
and never TMDB's text; a film with no story isn't asked about again; and which of them a club may use."""
import json

import pytest
import requests

from helpers import client, setup_db

PLOT = 'A retired detective who is afraid of heights is hired to follow a woman, and falls for her on the way up. ' * 9
TMDBS = 'TMDB says a man follows a woman up a tower.'
EMOJIS = '🕵️🗼😵‍💫👩‍🦰🌉'


@pytest.fixture
def game(monkeypatch):
    """A club that plays it, four films of ours and six of the pool's (100 to 105), an OMDb and an AI that answer.
    game.omdb: what OMDb says ({id or title: its answer}, or an error's class); game.asked, game.told: what it was
    asked and what the AI was sent."""
    import ai
    import emoji_plots
    import enrich
    from app import _utcnow_naive, app, db, Group, GroupMembership, Movie, PoolFilm, User
    setup_db()
    with app.app_context():
        Movie.query.update({'tmdb_id': None})
        g = Group(name='Emoji Club', slug='emoji-club', trivia_source='local', quizzes_json=json.dumps({'emoji': True}))
        u = User(name='Bo', email='bo@emoji.test', is_active=True)
        db.session.add_all([g, u])
        db.session.flush()
        db.session.add(GroupMembership(user_id=u.id, group_id=g.id, status='active', role='member'))
        for i, (t, y) in enumerate((('Vertigo', 1958), ('Psycho', 1960), ('The Birds', 1963), ('Marnie', 1964))):
            db.session.add(Movie(id=901 + i, title=t, release_year=str(y), tmdb_id=i + 1, imdb_id=f'tt{i + 1}', genres='mystery', description=TMDBS))
        for i in range(100, 106):
            db.session.add(PoolFilm(tmdb_id=i, title=f'Adaptation {i}', year=2002, genres='mystery', vote_count=9000, tagline=TMDBS,
                                    details_at=_utcnow_naive(), refreshed_at=_utcnow_naive()))
        db.session.commit()
        G, U = g.id, u.id

    class Game:
        says = EMOJIS

        def __init__(self):
            self.omdb, self.asked, self.told = {}, [], []

        def play(self):
            return client(U).post('/api/quizzes/start', json={'group_id': G, 'kind': 'emoji'})

        def over(self):
            from app import QuizRound
            with app.app_context():
                QuizRound.query.update({'status': 'done'})
                db.session.commit()

        def puzzles(self):
            with app.app_context():
                return emoji_plots.kept()

        def film(self, key):
            """One film's, made now: its puzzle, None, or 'unanswered'."""
            import film_pool
            with app.app_context():
                try:
                    return emoji_plots.make(next(f for f in film_pool.films('both')[1] if f.key == key))
                except emoji_plots.Unanswered:
                    return 'unanswered'

        def stock(self):
            with app.app_context():
                return emoji_plots.stock()
    me = Game()

    def omdb(url, params=None, **k):
        assert 'omdbapi.com' in url, url                                         # and nothing of TMDB
        me.asked.append(params)
        if isinstance(me.omdb, type):
            raise me.omdb(f'{url}?apikey={params["apikey"]}')
        r = requests.Response()
        found = me.omdb.get(params.get('i') or params['t'], {'Title': 'Any', 'Year': '1958', 'Plot': PLOT} if 'i' in params else None)
        r.status_code = found if isinstance(found, int) else 200
        r._content = json.dumps(found if isinstance(found, dict) else {'Response': 'False', 'Error': 'Not found!'}).encode()
        return r

    def chat(messages, **k):
        me.told.append(messages)
        if isinstance(me.says, Exception):
            raise me.says
        return me.says
    monkeypatch.setattr(enrich._http, 'get', omdb)
    monkeypatch.setattr(enrich, '_omdb_key', lambda: 'secret-key')
    monkeypatch.setattr(enrich, '_omdb_refused_at', [None])
    monkeypatch.setattr(emoji_plots, 'PAUSE', 0)
    monkeypatch.setattr(ai, 'chat', chat)
    return me


def facts(tid, imdb_id=None, tries=1):
    from app import _utcnow_naive, app, db, FilmFacts
    with app.app_context():
        db.session.add(FilmFacts(tmdb_id=tid, imdb_id=imdb_id, asked_at=_utcnow_naive(), tries=tries, cast_names='x'))
        db.session.commit()


# ─── The plot ─────────────────────────────────────────────────────────────────

def test_the_ai_gets_the_title_the_year_and_omdbs_plot_and_nothing_of_tmdbs(game):
    game.says = f'Vertigo! {EMOJIS}'
    assert game.film('film:901') == EMOJIS                                         # the words dropped
    assert game.asked == [{'apikey': 'secret-key', 'i': 'tt1', 'plot': 'full'}]  # by its id
    (system, user), = game.told
    assert user == {'role': 'user', 'content': f'Film: Vertigo (1958)\nPlot: {PLOT[:700]}'}
    assert 'TMDB' not in json.dumps(game.told)
    assert game.puzzles() == {'tmdb:1': EMOJIS}                                    # kept, as the film TMDB knows


def test_a_pool_film_goes_by_the_id_tmdb_gave(game):
    facts(100, 'tt0268126')
    assert game.film('tmdb:100') == EMOJIS and game.asked[0]['i'] == 'tt0268126'


@pytest.mark.parametrize('answer, ok', [
    ({'Title': 'Adaptation 101', 'Year': '2003', 'Plot': PLOT}, True),
    ({'Title': 'Adaptation 101', 'Year': '2004', 'Plot': PLOT}, False),           # another year's
    ({'Title': 'Adaptation 101', 'Plot': PLOT}, False),
    ({'Title': 'Wings Over the Desert', 'Year': '2002', 'Plot': PLOT}, False),    # an air show
    (None, False)])
def test_without_an_id_the_title_and_year_must_match(game, answer, ok):
    facts(101)                                                                   # TMDB has no id for it
    if answer:
        game.omdb['Adaptation 101'] = answer
    assert game.film('tmdb:101') == (EMOJIS if ok else None)
    assert game.asked == [{'apikey': 'secret-key', 't': 'Adaptation 101', 'y': 2002, 'plot': 'full'}]
    assert len(game.told) == ok and game.puzzles() == {'tmdb:101': EMOJIS if ok else ''}


@pytest.mark.parametrize('plot', ['N/A', '', None, 'Too short to be a story.'])
def test_no_story_means_no_puzzle_and_no_asking_again(game, plot):
    game.omdb['tt1'] = {'Title': 'Vertigo', 'Year': '1958', 'Plot': plot}
    assert game.film('film:901') is None and not game.told and game.puzzles() == {'tmdb:1': ''}
    game.stock()
    assert [a['i'] for a in game.asked].count('tt1') == 1


def test_a_film_whose_id_is_still_to_come_gets_another_go(game):
    assert game.film('tmdb:102') is None and game.puzzles() == {}                # not found by its title
    facts(102, 'tt102')
    assert game.film('tmdb:102') == EMOJIS


def test_a_pool_films_puzzle_stays_its_own_once_we_list_it(game):
    stock(tmdb1='🎩🐇🪄', tmdb2='')
    assert game.play().json['emojis'] == '🎩🐇🪄' and 'Vertigo (1958)' in game.play().json['options']
    game.stock()
    assert {a.get('i') for a in game.asked} == {'tt3', 'tt4'}                    # neither film is asked about again


# ─── The limit, and no answer ─────────────────────────────────────────────────

def test_a_days_plots_are_counted_for_every_server_process(game, monkeypatch):
    import app as core
    import film_plots
    from datetime import timedelta
    monkeypatch.setattr(film_plots, 'A_DAY', 2)
    assert [game.film(f'film:{i}') for i in (901, 902, 903)] == [EMOJIS, EMOJIS, 'unanswered'] and len(game.asked) == 2
    with core.app.app_context():
        assert core.db.session.get(core.BotSetting, 'omdb_plots').value.endswith(' 2')     # in the database
    now = core._utcnow_naive
    monkeypatch.setattr('ai_shared._utcnow_naive', lambda: now() + timedelta(days=1))
    assert game.film('film:903') == EMOJIS


def test_a_few_a_day_and_more_at_first(game, monkeypatch):
    import emoji_plots
    monkeypatch.setattr(emoji_plots, 'AT_FIRST', 3)
    assert game.stock() == 3 and game.stock() == 0                               # today's, whoever asks
    from app import app, db, BotSetting
    with app.app_context():
        db.session.get(BotSetting, 'emoji_stock').value = '2020-01-01 3'
        db.session.commit()
    monkeypatch.setattr(emoji_plots, 'FEW', 3)
    monkeypatch.setattr(emoji_plots, 'STEADY', 1)
    assert game.stock() == 1 and len(game.puzzles()) == 4


def test_a_film_the_ai_makes_nothing_of_waits_a_month(game, monkeypatch):
    """It'd use up another day's few, and another of OMDb's plots."""
    import emoji_plots
    from app import app, db, BotSetting
    game.says = 'Sorry, no emojis'
    assert game.stock() == 0 and len(game.asked) == 4 and not game.puzzles()     # all four of ours
    game.says = EMOJIS
    assert game.stock() == 0 and len(game.asked) == 4
    with app.app_context():
        for row in BotSetting.query.filter(BotSetting.key.startswith('emoji_tried:')):
            row.value = str(float(row.value) - emoji_plots.AGAIN - 1)
        db.session.commit()
    assert game.stock() == 4 and len(game.puzzles()) == 4


def test_only_films_the_clubs_that_play_it_play_with(game):
    """Ours for a club on its own showings, the pool's for one on TMDB's, once TMDB has said what their IMDb id is; and
    nothing while no club has a use for them."""
    from app import app, db, Group
    facts(100, 'tt100')
    with app.app_context():
        g = Group.query.filter_by(slug='emoji-club').one()
        g.quizzes_json = '{}'
        Group.query.update({'trivia_enabled': False})
        db.session.commit()
        assert game.stock() == 0 and not game.asked
        g = Group.query.filter_by(slug='emoji-club').one()
        g.quizzes_json, g.trivia_source = json.dumps({'emoji': True}), 'tmdb'
        db.session.commit()
    assert game.stock() == 1 and set(game.puzzles()) == {'tmdb:100'}             # (101 to 105 aren't looked up yet)
    with app.app_context():
        Group.query.filter_by(slug='emoji-club').update({'trivia_source': 'local'})
        db.session.commit()
    game.stock()
    assert set(game.puzzles()) == {'tmdb:100', 'tmdb:1', 'tmdb:2', 'tmdb:3', 'tmdb:4'}


def test_one_server_process_makes_them(game, monkeypatch):
    import made_ahead
    turns = []
    monkeypatch.setattr(made_ahead, 'jobs', lambda: [('breaks', lambda: 1 / 0), ('counts', lambda: turns.append(1))])
    made_ahead.turn()
    made_ahead.turn()                                                            # the other process, the same hour
    assert turns == [1]                                                          # and one that breaks doesn't stop the next


def test_a_refusal_leaves_omdb_alone_and_spends_nothing_more(game):
    import app as core
    import enrich
    game.omdb['tt1'] = 401
    assert game.film('film:901') == 'unanswered' and enrich.omdb_limited()
    assert game.film('film:902') == 'unanswered' and len(game.asked) == 1 and not game.puzzles()
    with core.app.app_context():
        assert core.db.session.get(core.BotSetting, 'omdb_plots').value.endswith(' 1')


def test_errors_never_print_the_key(game, capsys):
    game.omdb = requests.ConnectionError
    assert game.film('film:901') == 'unanswered' and not game.puzzles()
    out = capsys.readouterr().out
    assert 'ConnectionError' in out and 'secret-key' not in out


def test_an_ai_that_doesnt_answer_isnt_fed_more_plots(game):
    import ai
    game.says = ai.Unavailable()
    assert game.stock() == 0 and len(game.asked) == 1 and not game.puzzles()


# ─── Which ones a club may use ────────────────────────────────────────────────

def stock(**puzzles):
    """Puzzles made before: stock(film901='…')."""
    from app import app, db, EmojiPlot
    with app.app_context():
        for k, v in puzzles.items():
            db.session.add(EmojiPlot(key=k.replace('film', 'film:').replace('tmdb', 'tmdb:'), emojis=v))
        db.session.commit()


def may_use(slug='emoji-club'):
    import emoji_plots
    from app import app, Group
    with app.app_context():
        return emoji_plots.for_club(Group.query.filter_by(slug=slug).one())


def say(ok, *keys, slug='emoji-club'):
    from app import app, db, EmojiPlotChoice, Group
    with app.app_context():
        g = Group.query.filter_by(slug=slug).one()
        db.session.add_all([EmojiPlotChoice(group_id=g.id, key=k, ok=ok) for k in keys])
        db.session.commit()


def approval(on, slug='emoji-club'):
    from app import app, db, Group
    with app.app_context():
        Group.query.filter_by(slug=slug).update({'emoji_approval': on})
        db.session.commit()


def test_a_club_may_use_every_puzzle_until_it_asks_to_approve_them(game):
    stock(film901='🎩🐇🪄', film902='🚿🔪😱', film903='')
    assert may_use() == {'film:901': '🎩🐇🪄', 'film:902': '🚿🔪😱'}                # and never "no story"
    approval(True)
    assert may_use() == {}
    say(True, 'film:901')
    say(False, 'film:902')
    assert may_use() == {'film:901': '🎩🐇🪄'}
    approval(False)
    assert may_use() == {'film:901': '🎩🐇🪄'}                                     # what it turned down stays out


def test_a_clubs_yes_and_no_are_its_own(game):
    from app import app, db, Group
    with app.app_context():
        db.session.add(Group(name='Next Door', slug='next-door', emoji_approval=True))
        db.session.commit()
    stock(film901='🎩🐇🪄', film902='🚿🔪😱')
    say(True, 'film:901')
    say(False, 'film:902')
    assert may_use('next-door') == {}
    say(True, 'film:902', slug='next-door')
    assert may_use('next-door') == {'film:902': '🚿🔪😱'} and may_use() == {'film:901': '🎩🐇🪄'}


def test_approval_is_off_by_default_and_an_organizers_to_change(game):
    from app import app, db, Group, GroupMembership
    with app.app_context():
        m = GroupMembership.query.filter_by(group_id=Group.query.filter_by(slug='emoji-club').one().id).one()
        uid, mid = m.user_id, m.id
    assert client(uid).get('/api/groups/emoji-club').json['emoji_approval'] is False
    assert client(uid).put('/api/groups/emoji-club', json={'emoji_approval': True}).status_code == 403
    with app.app_context():
        db.session.get(GroupMembership, mid).role = 'organizer'
        db.session.commit()
    r = client(uid).put('/api/groups/emoji-club', json={'emoji_approval': True})
    assert r.status_code == 200 and r.json['emoji_approval'] is True


# ─── Playing ──────────────────────────────────────────────────────────────────

def test_nobody_waits_for_a_puzzle(game):
    """A round is one made before, the ones you haven't had lately first, then one again; nothing's asked of anybody."""
    stock(film901='🎩🐇🪄', film902='🚿🔪😱', film903='')
    had = []
    for _ in range(3):
        had.append(game.play().json['emojis'])
        game.over()
    assert set(had[:2]) == {'🎩🐇🪄', '🚿🔪😱'} and had[2] in had[:2]
    assert not game.asked and not game.told


def test_with_nothing_to_play_it_says_why(game):
    who = client(member('member'))
    said = lambda: next(g for g in who.get('/api/quizzes', query_string={'group_id': gid()}).json['games'])['nothing']
    r = game.play()
    assert r.status_code == 400 and r.json['error'] == said() and said().startswith('No puzzles yet.')
    stock(tmdb100='🎩🐇🪄')
    assert said().startswith('No puzzles yet.')                                   # none of the films this club plays with
    stock(film901='🎩🐇🪄')
    assert said() is None
    approval(True)
    assert said().startswith('No puzzles are approved yet.') and game.play().json['error'] == said()
    say(True, 'film:901')
    assert said() is None and game.play().json['emojis'] == '🎩🐇🪄'


# ─── Approving them ───────────────────────────────────────────────────────────

def gid(slug='emoji-club'):
    from app import app, Group
    with app.app_context():
        return Group.query.filter_by(slug=slug).one().id


def member(role, slug='emoji-club'):
    """Somebody with this role in the club."""
    from app import app, db, GroupMembership, User
    with app.app_context():
        u = User(name=role.title(), email=f'{role}-{slug}@emoji.test', is_active=True)
        db.session.add(u)
        db.session.flush()
        db.session.add(GroupMembership(user_id=u.id, group_id=gid(slug), status='active', role=role))
        db.session.commit()
        return u.id


def test_an_organizer_says_yes_or_no(game):
    url = '/api/groups/emoji-club/emoji-plots'
    stock(film901='🎩🐇🪄', film902='🚿🔪😱', film903='', tmdb100='🦋🪴✍️')
    for role, code in (('viewer', 403), ('member', 403), ('organizer', 200), ('admin', 200)):
        who = client(member(role))
        assert who.get(url).status_code == code and who.post(url, json={'ids': [], 'ok': True}).status_code == code, role
    assert who.get(url).json == {'on': False, 'waiting': [], 'more': 0, 'in_game': [], 'left_out': []}
    approval(True)
    now = who.get(url).json                                                       # of the films this club plays with only
    assert [(p['film']['title'], p['film']['year'], p['emojis']) for p in now['waiting']] == [('Vertigo', 1958, '🎩🐇🪄'), ('Psycho', 1960, '🚿🔪😱')]
    a, b = (p['id'] for p in now['waiting'])
    assert who.get('/api/groups/emoji-club/game-posts').json['puzzles'] == 2
    assert [p['id'] for p in who.post(url, json={'ids': [a], 'ok': False}).json['waiting']] == [b]
    now = who.post(url, json={'ids': [b], 'ok': True}).json
    assert not now['waiting'] and [p['id'] for p in now['left_out']] == [a] and may_use() == {'film:902': '🚿🔪😱'}
    assert not now['in_game']                                                     # only the members' are listed there
    assert who.post(url, json={'ids': [a], 'ok': True}).json['left_out'] == []    # after all
    assert set(may_use()) == {'film:901', 'film:902'}
    assert who.post(url, json={'ids': ['x', None, 999], 'ok': True}).status_code == 200 and len(may_use()) == 2


def test_the_rest_wait_their_turn(game, monkeypatch):
    import emoji_plots
    monkeypatch.setattr(emoji_plots, 'SHOWN', 1)
    approval(True)
    stock(film901='🎩🐇🪄', film902='🚿🔪😱', film904='🐎💰🔐')
    now = client(member('admin')).get('/api/groups/emoji-club/emoji-plots').json
    assert len(now['waiting']) == 1 and now['more'] == 2


# ─── A member's own ───────────────────────────────────────────────────────────

SUGGESTED = '/api/quizzes/suggested'
CHECK = '/api/groups/emoji-club/emoji-plots'


@pytest.fixture
def ana(game):
    return member('member')


@pytest.fixture
def org(game):
    return member('organizer')


def write(uid, film='tmdb:1', emojis='🎩🐇🪄'):
    """Suggest one of ours: Vertigo is tmdb:1, then Psycho, The Birds and Marnie."""
    return client(uid).post(SUGGESTED, json={'group_id': gid(), 'film': film, 'emojis': emojis})


def waiting(uid):
    return client(uid).get(CHECK).json['waiting']


def decide(org, *ids, ok=True):
    return client(org).post(CHECK, json={'ids': list(ids), 'ok': ok}).json


def change(uid, **what):
    """Their membership (role, status) or account (is_active)."""
    from app import app, db, GroupMembership, User
    with app.app_context():
        for k, v in what.items():
            setattr(db.session.get(User, uid) if k == 'is_active' else GroupMembership.query.filter_by(user_id=uid, group_id=gid()).one(), k, v)
        db.session.commit()


def asked(uid, times=6):
    """The puzzles of so many rounds in a row, or the reason there isn't one."""
    from app import app, db, QuizRound
    out = set()
    for _ in range(times):
        r = client(uid).post('/api/quizzes/start', json={'group_id': gid(), 'kind': 'emoji'}).json
        out.add(r.get('emojis') or r['error'])
        with app.app_context():
            QuizRound.query.delete()
            db.session.commit()
    return out


def test_nobodys_sent_anything_about_one(game, ana, org):
    from app import app, DiscordPost, Notification
    write(ana)
    decide(org, waiting(org)[0]['id'])
    with app.app_context():
        assert not Notification.query.count() and not DiscordPost.query.count()


def test_a_members_puzzle_waits_for_a_yes_whatever_the_setting(game, ana, org):
    assert write(ana).json == {'left': 2, 'puzzles': [{'id': 1, 'emojis': '🎩🐇🪄', 'ok': None, 'says': 'Waiting for a yes',
                                                      'film': {'title': 'Vertigo', 'year': 1958, 'poster_url': None}}]}
    assert asked(org) == {'No puzzles yet. A few are made every day, so try again tomorrow.'}
    now = client(org).get(CHECK).json                                             # approval is off, and it's there all the same
    assert now['on'] is False and [(p['by'], p['film']['title'], p['emojis']) for p in now['waiting']] == [('Member', 'Vertigo', '🎩🐇🪄')]
    assert client(org).get('/api/groups/emoji-club/game-posts').json['puzzles'] == 1
    assert not decide(org, now['waiting'][0]['id'])['waiting']
    assert asked(org) == {'🎩🐇🪄'}
    assert client(ana).get(SUGGESTED, query_string={'group_id': gid()}).json['puzzles'][0]['says'] == 'In the game'


def test_theirs_come_before_the_ais_and_the_ais_dont_say_who(game, ana, org):
    approval(True)
    stock(tmdb2='🚿🔪😱')
    write(ana)
    now = waiting(org)
    assert [(p['emojis'], p.get('by')) for p in now] == [('🎩🐇🪄', 'Member'), ('🚿🔪😱', None)] and len({p['id'] for p in now}) == 2
    now = decide(org, *(p['id'] for p in now), ok=False)
    assert not now['waiting'] and [p['emojis'] for p in now['left_out']] == ['🎩🐇🪄', '🚿🔪😱']
    assert asked(org) == {'No puzzles yet. A few are made every day, so try again tomorrow.'}
    assert client(ana).get(SUGGESTED, query_string={'group_id': gid()}).json['puzzles'][0]['says'] == 'Left out'
    assert decide(org, now['left_out'][0]['id'])['left_out'][0]['emojis'] == '🚿🔪😱' and asked(org) == {'🎩🐇🪄'}       # after all


def test_whoever_wrote_it_is_never_asked_it(game, ana, org):
    """It pays, and they know the answer. The AI's puzzle of the same film is another matter."""
    write(ana)
    decide(org, waiting(org)[0]['id'])
    mine = lambda uid: next(g for g in client(uid).get('/api/quizzes', query_string={'group_id': gid()}).json['games'])
    assert mine(org)['nothing'] is None and mine(ana)['nothing'].startswith('No puzzles yet.')
    assert asked(ana) == {mine(ana)['nothing']}
    stock(tmdb1='🌀👩🗼')
    assert asked(ana) == {'🌀👩🗼'} and asked(org) == {'🎩🐇🪄'}


def test_trivia_never_uses_them(game, ana, org):
    """Its questions are the whole club's, whoever wrote what."""
    import emoji_plots
    from app import app, Group
    write(ana)
    decide(org, waiting(org)[0]['id'])
    assert may_use() == {}
    with app.app_context():
        assert emoji_plots.nothing_yet(Group.query.filter_by(slug='emoji-club').one())


def test_a_challenge_leaves_out_its_players_own(game, ana, org):
    """And everyone's while a seat is open: whoever takes it may have written one."""
    import challenges
    from app import app, db, Challenge, ChallengePlayer, Group
    write(ana)
    decide(org, waiting(org)[0]['id'])
    bo = member('viewer')

    def first(*players, seats=0):
        with app.app_context():
            ch = Challenge(group_id=gid(), created_by=org, kind='emoji', seats=seats, closes_at=challenges._now())
            db.session.add(ch)
            db.session.flush()
            db.session.add_all([ChallengePlayer(challenge_id=ch.id, user_id=u) for u in players])
            db.session.commit()
            q = challenges._make(ch, db.session.get(Group, gid()), 0, 0)
            return q and q['emojis']
    assert first(org, bo) == '🎩🐇🪄'
    assert first(org, ana) is None
    assert first(org, seats=1) is None


@pytest.mark.parametrize('gone', [{}, {'status': 'removed'}, {'role': 'viewer'}, {'is_active': False}])
def test_a_yes_can_be_taken_back(game, ana, org, gone):
    """Whoever wrote it, and even once they've gone: it's listed with their name, and a no reaches it."""
    write(ana)
    write(org, 'tmdb:2', '🚿🔪😱')
    a, b = (p['id'] for p in waiting(org))
    now = decide(org, a, b)
    assert not now['waiting'] and [(p['id'], p['by'], p['film']['title']) for p in now['in_game']] == [(b, 'Organizer', 'Psycho'), (a, 'Member', 'Vertigo')]
    change(ana, **gone)
    assert [p['id'] for p in client(org).get(CHECK).json['in_game']] == [b, a] and asked(member('admin'), 20) == {'🎩🐇🪄', '🚿🔪😱'}
    now = decide(org, a, ok=False)
    assert [p['id'] for p in now['in_game']] == [b] and asked(org) == {'No puzzles yet. A few are made every day, so try again tomorrow.'}
    assert [p['id'] for p in now['left_out']] == ([] if gone else [a])               # to use after all, unless they've gone
    if not gone:
        assert client(ana).get(SUGGESTED, query_string={'group_id': gid()}).json['puzzles'][0]['says'] == 'Left out'
        assert [p['id'] for p in decide(org, a)['in_game']] == [b, a] and asked(org) == {'🎩🐇🪄'}


def test_a_round_thats_begun_keeps_its_puzzle(game, ana, org):
    """One of your own and a challenge's question: they're the puzzle that was dealt, and still pay."""
    import challenges
    from app import app, db, Challenge, ChallengePlayer
    write(ana)
    one = waiting(org)[0]['id']
    decide(org, one)
    start = lambda: client(org).post('/api/quizzes/start', json={'group_id': gid(), 'kind': 'emoji'}).json
    r, bo = start(), member('viewer')
    with app.app_context():
        ch = Challenge(group_id=gid(), created_by=org, kind='emoji', state_json='{}', closes_at=challenges._now())
        db.session.add(ch)
        db.session.flush()
        db.session.add_all([ChallengePlayer(challenge_id=ch.id, user_id=u) for u in (org, bo)])
        db.session.commit()
        ch, dealt = ch.id, challenges.question(ch, 0, 0)
    decide(org, one, ok=False)
    assert (start()['id'], start()['emojis']) == (r['id'], '🎩🐇🪄') and dealt['emojis'] == '🎩🐇🪄'
    with app.app_context():
        assert challenges.question(db.session.get(Challenge, ch), 0, 0) == dealt
    r = client(org).post('/api/quizzes/answer', json={'group_id': gid(), 'round_id': r['id'], 'choice': r['options'].index('Vertigo (1958)')}).json
    assert r['done'] and r['earned'] == 1


flag = lambda word: ''.join(chr(0x1F1E6 + ord(c) - ord('A')) for c in word)


@pytest.mark.parametrize('text, left', [
    (flag('VERTIGO'), '🇻🇪'), (flag('SHIT'), '🇸🇭'), (flag('XXSHXXIT'), '🇸🇭'), ('🇸🇭 and 🇮🇹', '🇸🇭'),     # one flag at a time, and only real ones
    ('🇫🇷💣🇩🇪', '🇫🇷💣🇩🇪'), ('🇫', ''), ('ⓋⒺⓇ🄰🅰️🅱️Ⓜ️ℹ️™️🆘🈁', ''), ('㏂㏘㎇℡№㋐㋑𝐕𝐄', ''), ('⠓⠑⠇⠓\ufe0f', ''), ('∑∏√≠∑\ufe0f→', ''),
    ('1️⃣2️⃣#️⃣', ''), ('映画 🎬 VERTIGO', '🎬'), ('||🎩|| @everyone <@1>', '🎩'), ('🎩̷̛🐇̸', '🎩🐇'), ('🎩\u202e🐇\u200d \U000e0041🪄\ue000🏽', '🎩🐇🪄'),
    ('❤☠\ufe0e', '❤️☠️'), ('👩🏽‍❤️‍💋‍👨🏿👨‍👩‍👧‍👦🏴‍☠️🏳️‍🌈🧗‍♀️☝🏽', '👩🏽‍❤️‍💋‍👨🏿👨‍👩‍👧‍👦🏴‍☠️🏳️‍🌈🧗‍♀️☝🏽')])
def test_whats_an_emoji_and_what_only_spells(text, left):
    import emoji_list
    assert ''.join(emoji_list.only(text)) == left


def test_an_emoji_made_of_several_is_one(game):
    import emoji_plots
    assert emoji_plots.clean('👨‍👩‍👧‍👦🧗‍♀️') is None and emoji_plots.clean('👨‍👩‍👧‍👦🧗‍♀️🌀') == '👨‍👩‍👧‍👦🧗‍♀️🌀'
    assert emoji_plots.clean('👨‍👩‍👧‍👦' * 10) == '👨‍👩‍👧‍👦' * 10 and emoji_plots.clean('👨‍👩‍👧‍👦' * 11) is None


def test_the_ones_there_are_stay_as_they_are(game, ana, org):
    """What counts as an emoji got stricter: that's for new ones. The AI's, a member's in the game and one that waits are as they were."""
    from app import app, db, EmojiSuggestion
    old = flag('PSYCHO') + '⠓'
    stock(film902=old)
    write(ana)
    with app.app_context():
        EmojiSuggestion.query.update({'emojis': '🅰∑🪄'})
        db.session.commit()
    assert asked(org) == {old}
    assert [p['emojis'] for p in waiting(org)] == ['🅰∑🪄']
    now = decide(org, waiting(org)[0]['id'])
    assert now['in_game'][0]['emojis'] == '🅰∑🪄' and asked(org, 20) == {old, '🅰∑🪄'}


def test_only_emojis_get_through(game, ana, org):
    for text in ('', 'Vertigo', '🎩🐇', 'ⓋⒺⓇⓉⒾⒼⓄ', '🅰🅱🅾', '🎩' * 11, None, ['🎩', '🐇', '🪄']):
        r = write(ana, emojis=text)
        assert r.status_code == 400 and r.json['error'] == 'Write it with 3 to 10 emojis.', text
    write(ana, emojis='Vertigo: 🎩\u202e🐇 \U000e0041🪄 **1958** \ue000')            # what turns or hides the text by it, too
    assert [p['emojis'] for p in waiting(org)] == ['🎩🐇🪄']
    write(ana, emojis='👩🏽‍🚀❤️🇫🇷')                                                   # one emoji made of several stays whole
    assert waiting(org)[0]['emojis'] == '👩🏽‍🚀❤️🇫🇷'


def test_who_may_suggest(game, ana):
    from app import app, db, Group, User
    with app.app_context():
        out = User(name='Out', email='out@emoji.test', is_active=True)
        db.session.add(out)
        db.session.commit()
        out = out.id
    films = lambda uid: client(uid).get(f'{SUGGESTED}/films', query_string={'group_id': gid(), 'q': 'psycho'}).status_code
    look = lambda uid: client(uid).get(SUGGESTED, query_string={'group_id': gid()}).status_code
    for uid in (member('viewer'), out):
        assert (write(uid).status_code, films(uid), look(uid)) == (403, 403, 403)
    assert write(ana, film='tmdb:100').json['error'] == 'Pick a film first.'          # not one this club plays with
    assert write(ana, film=None).status_code == 400
    change(ana, status='removed')
    assert write(ana).status_code == 403
    change(ana, status='active')
    with app.app_context():
        Group.query.filter_by(slug='emoji-club').update({'quizzes_json': '{}'})
        db.session.commit()
    assert write(ana).json['error'] == 'Emoji plot is off in this club.'


@pytest.mark.parametrize('gone,back', [({'status': 'removed'}, {'status': 'active'}), ({'role': 'viewer'}, {'role': 'member'}),
                                       ({'is_active': False}, {'is_active': True})])
def test_one_from_somebody_whos_gone_waits_until_theyre_back(game, ana, org, gone, back):
    """Out of the club, read-only, or their account's off: nobody sees it or says yes to it. One that got its yes before stays."""
    write(ana, 'tmdb:2', '🚿🔪😱')
    decide(org, waiting(org)[0]['id'])
    write(ana)
    one = waiting(org)[0]['id']
    change(ana, **gone)
    assert write(ana, 'tmdb:3').status_code in (401, 403)
    assert not waiting(org) and client(org).get('/api/groups/emoji-club/game-posts').json['puzzles'] == 0
    decide(org, one)
    assert asked(org) == {'🚿🔪😱'}
    change(ana, **back)
    assert [p['id'] for p in waiting(org)] == [one]
    decide(org, one)
    assert asked(org, 20) == {'🚿🔪😱', '🎩🐇🪄'}


def test_three_can_wait_at_once(game, ana, org):
    for i, left in ((1, 2), (2, 1), (3, 0)):
        assert write(ana, f'tmdb:{i}').json['left'] == left
    assert write(ana, 'tmdb:4').json['error'].startswith('You have 3 waiting for a yes.') and len(waiting(org)) == 3
    assert write(ana, 'tmdb:1', '🌀👩🗼').json['left'] == 0                          # another for the same film takes its place
    now = waiting(org)
    assert len(now) == 3 and [p['emojis'] for p in now if p['film']['title'] == 'Vertigo'] == ['🌀👩🗼']
    decide(org, now[0]['id'], ok=False)
    assert write(ana, 'tmdb:4').json['left'] == 0
    assert write(org).json['left'] == 2                                            # each has their own three


def test_one_of_a_film_thats_gone_from_the_games_doesnt_count(game, ana, org):
    """Nobody can say yes to it, so it mustn't use up one of the three."""
    from app import app, db, Group

    def source(what):
        with app.app_context():
            Group.query.filter_by(slug='emoji-club').update({'trivia_source': what})
            db.session.commit()
    source('both')
    assert write(ana, 'tmdb:100').status_code == 200 and len(waiting(org)) == 1
    source('local')
    assert not waiting(org) and write(ana).json['left'] == 2
    assert [write(ana, f'tmdb:{i}').status_code for i in (2, 3, 4)] == [200, 200, 400]


def test_two_of_one_film(game, ana, org):
    """The newest is the one that's asked, and its writer gets the other."""
    write(ana)
    write(org, emojis='🌀👩🗼')
    decide(org, *(p['id'] for p in waiting(org)))
    assert asked(member('admin')) == asked(ana) == {'🌀👩🗼'} and asked(org) == {'🎩🐇🪄'}


def test_a_yes_is_to_what_was_on_the_screen(game, ana, org):
    """Changed since an organizer opened the page: that yes isn't to the new one."""
    write(ana)
    seen = waiting(org)[0]['id']
    write(ana, emojis='🌀👩🗼')
    now = decide(org, seen)
    assert [p['emojis'] for p in now['waiting']] == ['🌀👩🗼'] and now['waiting'][0]['id'] != seen
    decide(org, now['waiting'][0]['id'])
    r = write(ana, emojis='🚿🔪😱')                                                # and nothing takes the place of one that has it
    assert r.json['error'] == "You've already suggested one for Vertigo. Try another film." and asked(org) == {'🌀👩🗼'}


def test_a_clubs_own_puzzles_stay_in_it(game, ana, org):
    from app import app, db, Group
    with app.app_context():
        db.session.add(Group(name='Next Door', slug='next-door', trivia_source='local', quizzes_json='{"emoji": true}'))
        db.session.commit()
    next_door = member('organizer', 'next-door')
    write(ana)
    one = waiting(org)[0]['id']
    url = '/api/groups/next-door/emoji-plots'
    assert not client(next_door).get(url).json['waiting']
    client(next_door).post(url, json={'ids': [one], 'ok': True})
    assert [p['id'] for p in waiting(org)] == [one]
    decide(org, one)
    r = client(next_door).post('/api/quizzes/start', json={'group_id': gid('next-door'), 'kind': 'emoji'})
    assert r.status_code == 400 and r.json['error'].startswith('No puzzles yet.')


def test_they_go_with_the_account_and_follow_it(game, ana, org):
    """Two accounts made one: the puzzle is still theirs, so they still aren't asked it."""
    import accounts
    from app import app, db, EmojiSuggestion, User
    write(ana)
    decide(org, waiting(org)[0]['id'])
    keep = member('admin')
    with app.app_context():
        accounts.merge(db.session.get(User, keep), db.session.get(User, ana))
        db.session.commit()
        assert EmojiSuggestion.query.one().user_id == keep
    assert asked(keep) != {'🎩🐇🪄'} and asked(org) == {'🎩🐇🪄'}
    with app.app_context():
        accounts.delete_account(db.session.get(User, org))                         # whoever said yes: it's still in
        db.session.commit()
        assert EmojiSuggestion.query.one().ok
        accounts.delete_account(db.session.get(User, keep))
        db.session.commit()
        assert not EmojiSuggestion.query.count()


def test_two_accounts_with_one_each_for_a_film(game, ana, org):
    """The one that was said yes to stays in the game, whichever account goes."""
    import accounts
    from app import app, db, EmojiSuggestion, User
    write(ana)
    decide(org, waiting(org)[0]['id'])
    keep = member('admin')
    write(keep, emojis='🌀😱🔔')
    with app.app_context():
        accounts.merge(db.session.get(User, keep), db.session.get(User, ana))
        db.session.commit()
        one = EmojiSuggestion.query.one()
        assert (one.user_id, one.emojis, one.ok) == (keep, '🎩🐇🪄', True)


def test_finding_the_film(game, ana):
    import emoji_plots
    from app import app, db, Group, Movie
    with app.app_context():
        db.session.add_all([Movie(id=950, title='Psycho', release_year='1998', tmdb_id=50, genres='mystery'),
                            Movie(id=951, title='Psycho Killer', release_year='2025', tmdb_id=51, genres='mystery')])
        db.session.commit()
        g = Group.query.filter_by(slug='emoji-club').one()
        said = lambda text: (lambda f, why: f.label if f else why)(*emoji_plots.film_named(g, text))
        assert said('vertigo') == 'Vertigo (1958)' and said(' Psycho (1998) ') == 'Psycho (1998)'
        assert said('Psycho') in (f"Which film? Type one of these as it's written here: {a}, {b}." for a, b in
                                  (('Psycho (1960)', 'Psycho (1998)'), ('Psycho (1998)', 'Psycho (1960)')))
        assert said('killer') == "Which film? Type one of these as it's written here: Psycho Killer (2025)."
        for text in ('Adaptation 100', '', '???', 'Vertigo (1999)'):              # (the pool's: this club plays with its own)
            assert said(text).startswith("That isn't one of the films"), text
    found = client(ana).get(f'{SUGGESTED}/films', query_string={'group_id': gid(), 'q': 'psycho'}).json['films']
    assert [f['title'] for f in found] == ['Psycho', 'Psycho', 'Psycho Killer'] and set(found[0]) == {'key', 'title', 'year', 'poster_url'}
    assert write(ana, film=found[2]['key']).status_code == 200


def test_tmdbs_plots_are_gone_from_the_database():
    from app import app, db, migrate
    setup_db()
    with app.app_context():
        db.session.execute(db.text('ALTER TABLE pool_film ADD COLUMN overview TEXT'))
        db.session.execute(db.text("INSERT INTO pool_film (tmdb_id, title, overview) VALUES (7, 'Seven', 'A plot.')"))
        db.session.commit()
        migrate()
        migrate()
        assert 'overview' not in [r[1] for r in db.session.execute(db.text('PRAGMA table_info(pool_film)'))]
        assert db.session.execute(db.text('SELECT title FROM pool_film')).all() == [('Seven',)]
