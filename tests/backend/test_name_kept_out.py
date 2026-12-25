"""Keep my name out (sharing.keep_out, privacy.py): one switch over the seven choices. What the bot says by itself while it's on,
what it does to what's up, and that everything's as it was once it's off. (Cards, answers and what other members put up:
tests/bot/test_bot_name_kept_out.py.)"""
import json

import pytest

from helpers import H, client
from news_club import NOON, c, clock, heard, saw, says, seen, shares, show, wants  # noqa: F401 — fixtures
from test_club_news import due, handed, lines, news, up
from test_person_recaps import due as due_posts, post as posts_month, went_out, with_bo

BO = {'discord_user_id': '72', 'discord_name': 'Bo', 'group_id': 1}


def out(c, who='Bo', on=True):
    r = client(c[who]).put('/api/me/privacy', json={'out': on})
    assert r.status_code == 200 and r.json['out'] is on, r.json
    return r.json


def prefs(c, who='Bo'):
    return client(c[who]).get('/api/discord/prefs').json['prefs']


# ─── The switch ───────────────────────────────────────────────────────────────

def test_it_sits_on_top_and_gives_them_back(c):
    shares(c, 'Bo', 'comment', 'always'), shares(c, 'Bo', 'games', 'never')
    before = prefs(c)
    assert client(c['Bo']).get('/api/me/privacy').json['out'] is False
    page = out(c)
    assert set(prefs(c).values()) == {'never'} and {row['value'] for row in page['choices']} == {'never'}
    assert page['user']['share_prefs'] == prefs(c)                        # (the page asks nothing twice)
    client(c['Bo']).put('/api/me/privacy', json={'choice': ['poll', 'always']})      # said underneath it: kept for later
    assert set(prefs(c).values()) == {'never'}
    assert out(c)['out'] is True
    out(c, on=False)
    assert prefs(c) == {**before, 'poll': 'always'}


def test_from_discord_its_the_same_switch(c):
    ask = lambda **k: client().post('/api/internal/privacy', json={**BO, **k}, headers=H).json
    assert ask()['out'] is False and ask(out=True)['out'] is True
    assert client(c['Bo']).get('/api/me/privacy').json['out'] is True and set(prefs(c).values()) == {'never'}
    assert client().get('/api/internal/privacy', query_string=BO, headers=H).json['out'] is True
    ask(out=False)
    assert client(c['Bo']).get('/api/me/privacy').json['out'] is False


def test_the_rest_of_the_page(c):
    """What's on their page here is its own: saved where it always was, whatever the switch says."""
    from app import app, db, User
    page = lambda **k: {r['key']: r['on'] for r in client(c['Bo']).put('/api/me/privacy', json={'page': k}).json['page']}
    assert page() == {'taste': False, 'stars': False, 'stats': True, 'habits': True, 'lines': True}
    out(c)
    assert page(taste=True, stats=False, habits=False, stars=True, lines=False) == {
        'taste': True, 'stars': False, 'stats': False, 'habits': False, 'lines': True}                # (the Letterboxd ones wait for a Letterboxd)
    with app.app_context():
        bo = db.session.get(User, c['Bo'])
        assert (bo.taste_public, bo.stats_shown, bo.roastable) == (True, False, False)
        bo.letterboxd_sync = True
        db.session.commit()
    assert page(stars=True, lines=False, nonsense=True, taste='yes')['stars'] is True
    assert client(c['Vi']).get('/api/me/privacy').json['reason'] == 'not_linked'


def test_two_accounts_that_become_one(c):
    """Whichever of them kept out: so does the one that's left."""
    import accounts
    from app import app, db, User, out_since, share_prefs
    out(c)
    shares(c, 'Vi', 'comment', 'always')
    with app.app_context():
        accounts.merge(db.session.get(User, c['Vi']), db.session.get(User, c['Bo']))
        db.session.commit()
        vi = db.session.get(User, c['Vi'])
        assert out_since(vi) and set(share_prefs(vi).values()) == {'never'}


def test_an_account_that_joins_one_kept_out(c):
    """A stat somebody put up about the one that goes: it comes down, now that it's about somebody who keeps out."""
    import accounts
    from app import app, db, DiscordPost, User
    out(c, 'Vi')
    with app.app_context():
        db.session.add(DiscordPost(group_id=1, kind='stat', user_id=c['Ana'], note=f"longest_sit:{c['Bo']}:2031", status='posted', post_at=NOON, message_id='66'))
        db.session.commit()
        accounts.merge(db.session.get(User, c['Vi']), db.session.get(User, c['Bo']))
        db.session.commit()
        assert DiscordPost.query.filter_by(message_id='66').one().status == 'removing'


# ─── On the site, everything's as it was ──────────────────────────────────────

def test_the_clubs_year_on_the_site_still_has_them(c):
    """The switch is about the channel. (And a gap here would say they'd turned it on.)"""
    for n in ('Ana', 'Bo'):
        for i in range(6):
            seen(c, f'{n} {i}', n, day=-2 - i, runtime_minutes=100 + i)
    names = lambda: [x['user']['name'] for x in client(c['Ana']).get('/api/groups/1/recap', query_string={'period': '2031'}).json['everyone']]
    before = names()
    assert 'Bo' in before
    out(c)
    assert names() == before
    out(c, on=False), shares(c, 'Bo', 'milestones', 'never')
    assert 'Bo' not in names()                                              # that one's theirs to say about the page, too


# ─── What the bot says by itself ──────────────────────────────────────────────

@pytest.mark.parametrize('choice', ['ask', 'always'])
def test_tonight(c, choice):
    red = show('THE RED SHOES')
    show('GILDA', hour=21)
    says(c, 'Bo', red), says(c, 'Cy', red, 'maybe'), wants(c, 'Bo', 'GILDA')
    shares(c, 'Bo', 'rsvp', choice), shares(c, 'Cy', 'rsvp', 'always'), heard(c, 'Bo', red)
    [post] = due('tonight')
    up(post)
    assert lines(post) == [('THE RED SHOES', ('going', ['Bo'], 0), ('maybe', ['Cy'], 0)), ('GILDA', ('watch', ['Bo'], 0))]
    out(c)
    [post] = due('tonight')                                             # the one that's up is put right
    up(post)
    assert post['edit'] == '555' and lines(post)[0] == ('THE RED SHOES', ('going', [], 1), ('maybe', ['Cy'], 0)) and "'Bo'" not in str(post)
    out(c, on=False)
    assert 'Bo' in str(due('tonight'))


def test_milestones_and_keys(c):
    saw(c, 'Bo', 9), saw(c, 'Cy', 9), saw(c, 'Bo', 2, theatre='afi'), saw(c, 'Ana', 3, theatre='afi')
    assert news() == []
    out(c)
    saw(c, 'Bo'), saw(c, 'Cy'), saw(c, 'Bo', 2, theatre='afi', title='MORE')
    assert news() == [('Cy', 10, None)]
    out(c, on=False)
    assert news() == []                                                 # what they did meanwhile isn't news now
    saw(c, 'Ana', 2, theatre='afi', title='THEN')
    assert news() == [('AFI Silver', ('Ana', 5), ('Bo', 4))]


def test_one_that_was_about_to_go_up(c, clock):
    """A milestone made in the night waits for the morning. Theirs doesn't go up, and not once the switch is off, either."""
    from test_club_news import tick
    saw(c, 'Bo', 9), saw(c, 'Cy', 9)
    assert news() == []
    clock(day=1, hour=4)
    saw(c, 'Bo'), saw(c, 'Cy')
    tick()
    out(c), out(c, on=False)
    clock(day=1, hour=10)
    assert news() == [('Cy', 10, None)]


def test_new_stats(c):
    for n in ('Ana', 'Bo', 'Cy'):
        seen(c, f'{n} 110', n, day=-20, runtime_minutes=110)
    assert due('news') == []
    for n in ('Bo', 'Cy'):
        seen(c, f'{n} 160', n, runtime_minutes=160)
    stats = {p['text'][:2]: p for p in due('news') if p['what'] == 'stat'}
    assert set(stats) == {'Bo', 'Cy'}
    for i, p in enumerate(stats.values()):
        up(p, str(600 + i))
    out(c)
    [gone] = [p for p in handed('news', own=1) if p.get('gone')]
    assert gone['gone'] in ('600', '601') and gone['alone']              # Bo's comes down, Cy's stays
    seen(c, 'Bo 200', 'Bo', runtime_minutes=200), seen(c, 'Cy 200', 'Cy', runtime_minutes=200)
    assert not [p for p in due('news') if 'Bo' in str(p.get('text'))]


def test_a_stat_waiting_for_its_turn(c, clock):
    """It was due when they turned it on. Off again a moment later, it's still not said."""
    for n in ('Ana', 'Bo'):
        seen(c, f'{n} 110', n, day=-20, runtime_minutes=110)
    assert due('news') == []
    clock(hour=4)
    seen(c, 'Bo 160', 'Bo', runtime_minutes=160)
    assert due('news') == []                                              # not at this hour
    out(c), out(c, on=False)
    clock(hour=12)
    assert not [p for p in due('news') if 'Bo' in str(p.get('text'))]


def test_one_of_the_clubs_that_names_them(c, clock):
    """Cy put it up, and it's about Ana: "Heat went from one star to four and a half for Ana the second time"."""
    from app import app, DiscordPost
    from test_second_looks import rated
    rated(c, 'Ana', 'Heat', -40, 1), rated(c, 'Ana', 'Heat', -2, 4.5)
    r = client(c['Cy']).post('/api/discord/shares', json={'kind': 'stat', 'group_id': 1, 'stat': 'changed:club:2031-06'})
    assert 'Ana' in str(due_posts())
    went_out(r.json['id'])
    status = lambda: [p.status for p in DiscordPost.query.filter_by(kind='stat')]
    out(c, 'Bo')
    with app.app_context():
        assert status() == ['posted']                                     # it isn't about Bo
    out(c, 'Ana')
    with app.app_context():
        assert status() == ['removing']


def test_a_bingo(c):
    """A win of theirs is in their bell, and nowhere else."""
    from app import app, db, Group, User
    import game_posts
    with app.app_context():
        g, bo = db.session.get(Group, 1), db.session.get(User, c['Bo'])
        assert game_posts.may_name(bo, g)
    out(c)
    with app.app_context():
        assert not game_posts.may_name(db.session.get(User, c['Bo']), db.session.get(Group, 1))
        game_posts.put(db.session.get(Group, 1), 'bingo_win', f"2031-06:{c['Bo']}:line", {'user_id': c['Bo'], 'which': 'line', 'kernels': 3}, 'approved')
        db.session.commit()
    assert not [p for p in handed('bingo_win', own=1) if p.get('name')]
    out(c, on=False), out(c)
    assert handed('bingo_win', own=1) == []


def test_somebody_elses_month(c, clock):
    """Ana's card said who she went with. It's drawn again without Bo, and Bo's own stays as Bo put it there."""
    with_bo(c)
    hers, his = posts_month(c, 'Ana').json['id'], posts_month(c, 'Bo').json['id']
    due_posts(), went_out(hers), went_out(his)
    out(c)
    [it] = due_posts()
    assert (it['id'], it['action']) == (hers, 'edit') and 'Bo' not in json.dumps(it['data'])


@pytest.mark.parametrize('kind, path', [('month', '/api/internal/recap?period=2031-06'), ('keys', '/api/internal/keys?'), ('club', '/api/internal/club?')])
def test_the_clubs_own_cards(c, kind, path):
    for i in range(3):
        seen(c, f'NIGHT {i}', 'Bo', 'Ana', day=-2 - i)
    read = lambda: client().get(f'{path}&group_id=1&public=1', headers=H)
    assert read().status_code == 200 and 'Bo' in json.dumps(read().json)
    out(c)
    assert 'Bo' not in json.dumps(read().json)


# ─── What it leaves alone, and what it doesn't leave behind ───────────────────

def test_a_film_added_meanwhile(c):
    """While it's on nothing of theirs is mentioned; after, it's as they have it for watchlists, not a Never nobody chose."""
    from app import app, Movie, Watchlist
    show('GILDA')
    out(c)
    with app.app_context():
        mid = Movie.query.filter_by(title='GILDA').one().id
    r = client(c['Bo']).post('/api/watchlist', json={'movie_id': mid}).json
    assert r['watching'] and r['discord_prompt'] is False
    with app.app_context():
        assert Watchlist.query.filter_by(user_id=c['Bo'], movie_id=mid).one().share_discord is None


def test_a_rematch_on_the_site(c):
    """The first one was in the channel. The next isn't put there for somebody who keeps out."""
    from app import app, db, Challenge, DiscordPost, Group, Movie
    with app.app_context():
        g = db.session.get(Group, 1)
        g.challenges_enabled, g.quizzes_json = True, json.dumps({'higher_lower': True})
        db.session.add_all(Movie(title=f'FILM {i}', release_year=str(1950 + i), tmdb_id=970000 + i, genres='drama', runtime_minutes=90 + i, director=f'Dir {i}') for i in range(12))
        db.session.commit()
    r = client(c['Bo']).post('/api/challenges', json={'group_id': 1, 'visibility': 'club', 'kind': 'higher_lower', 'opponents': [c['Cy']], 'stake': 0, 'deadline': 'tonight',
                                                      'announce': 'now'})
    assert r.status_code == 201, r.json
    with app.app_context():
        ch = db.session.get(Challenge, r.json['id'])
        ch.status = 'done'
        for p in ch.players:
            p.status = 'finished'
        db.session.commit()
    out(c)
    again = client(c['Bo']).post(f"/api/challenges/{r.json['id']}/rematch", json={})
    assert again.status_code == 201, again.json
    with app.app_context():
        assert DiscordPost.query.filter_by(kind='challenge', ref_id=again.json['id']).count() == 0


def test_a_plan_on_its_way_and_the_cards_that_list_it(c):
    from app import app, db, DiscordPost, ShowtimeThread
    red = show('THE RED SHOES', day=2)
    says(c, 'Bo', red)
    assert client(c['Bo']).post('/api/discord/shares', json={'group_id': 1, 'kind': 'rsvp', 'showtime_id': red}).status_code == 201
    with app.app_context():
        db.session.add_all([ShowtimeThread(showtime_id=red, group_id=1, guild_id='900', channel_id='1', thread_id='2', card_dirty=False),
                            DiscordPost(group_id=1, kind='invite', user_id=c['Ana'], ref_id=red, status='posted', post_at=NOON, message_id='8')])
        db.session.commit()
    out(c)
    with app.app_context():
        assert {(p.kind, p.status, bool(p.dirty)) for p in DiscordPost.query} == {('rsvp', 'cancelled', False), ('invite', 'posted', True)}
        assert ShowtimeThread.query.one().card_dirty is True
