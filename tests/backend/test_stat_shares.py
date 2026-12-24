"""One stat by itself in the club's channel (person_cards.stat): what it may say, who can put it there, and the queue
that takes it there from the site. (What each one says is test_tidbits.py's and test_second_looks.py's.)"""
from datetime import timedelta

import pytest

from helpers import H, client
from news_club import c, clock, heard, shares  # noqa: F401 — fixtures
from test_second_looks import rated, shares_ratings
from test_tidbits import THIS_YEAR, JUNE, member, out


def stats(c, who, about=None):
    """{which: the stat} on somebody's page, as `who` sees it."""
    return {t['name'].split(':')[0]: t for t in client(c[who]).get(f"/api/users/{c[about or who]}/tidbits?group_id=1").json}


def post(c, who, key, about='Ana', period=THIS_YEAR):
    return client(c[who]).post('/api/discord/shares', json={'kind': 'stat', 'group_id': 1, 'stat': f"{key}:{c.get(about, about)}:{period}"})


def due():
    return client().get('/api/internal/discord/posts/due', query_string={'group_id': 1}, headers=H).json


def went_out(pid):
    client().post(f'/api/internal/discord/posts/{pid}/done', json={'action': 'posted', 'message_id': '9', 'jump_url': 'https://discord.test/9'}, headers=H)


def quiet(c, who):
    from app import app, db, User
    with app.app_context():
        db.session.get(User, c[who]).stats_shown = False
        db.session.commit()


# ─── What it says ─────────────────────────────────────────────────────────────

def test_yours_leaves_out_what_only_you_know(c, clock):
    """Your page counts what's in your diary; the channel is told about the films your club knows you saw."""
    rated(c, 'Ana', 'Ran', -40, .5, posted=False), rated(c, 'Ana', 'Ran', -2, 5, posted=False)
    assert stats(c, 'Ana')['changed']['share'] is None and post(c, 'Ana', 'changed').status_code == 404
    rated(c, 'Ana', 'Heat', -40, 3), rated(c, 'Ana', 'Heat', -2, 4.5)
    mine = stats(c, 'Ana')['changed']
    assert mine['text'].startswith('Ran went') and mine['number'] == '+4½' and mine['post'] is None
    assert mine['share']['text'].startswith('Heat went') and (mine['share']['number'], mine['share']['film']['title']) == ('+1½', 'Heat')
    assert post_text(c, 'Ana', 'changed', 'Ana', THIS_YEAR) == mine['share']['text']


def test_somebody_elses_is_only_what_the_channel_has_heard(c, clock):
    """Anyone in the club can see on the site that Ana went. That's not the same as the channel knowing."""
    a, b = out(c, 'Long', 'Ana', runtime_minutes=200), out(c, 'Longer', 'Ana', runtime_minutes=240, day=-3)
    bos = stats(c, 'Bo', 'Ana')['longest_sit']
    assert 'Longer' in bos['text'] and bos['share'] is None and post(c, 'Bo', 'longest_sit').status_code == 404
    heard(c, 'Ana', a)
    bos = stats(c, 'Bo', 'Ana')['longest_sit']
    assert 'Longer' in bos['text'] and bos['share'] is None                               # the channel's only heard of the other, and it isn't that one
    heard(c, 'Ana', b)
    assert 'Longer' in stats(c, 'Bo', 'Ana')['longest_sit']['share']['text']


def test_somebody_elses_stars_only_from_the_channel(c, clock):
    """Showing your ratings is for the club's pages. Only stars that were in the channel can be told there by somebody else."""
    shares_ratings(c, 'Ana')
    rated(c, 'Ana', 'Heat', -40, 2, posted=False), rated(c, 'Ana', 'Heat', -20, 3), rated(c, 'Ana', 'Heat', -2, 4.5)
    from app import app, db, LetterboxdEntry, Stub, StubPost
    with app.app_context():                                                               # the club knows about the first viewing, by a post with no stars
        s = Stub.query.filter_by(user_id=c['Ana'], rating=2).one()
        db.session.add(StubPost(message_id='bare', group_id=1, stub_id=s.id))
        db.session.commit()
        assert LetterboxdEntry.query.count() == 1
    seen = stats(c, 'Bo', 'Ana')['changed']
    assert seen['text'].startswith('Heat went from two stars') and seen['share']['text'].startswith('Heat went from three stars')
    assert stats(c, 'Ana')['changed']['share']['text'] == seen['text']                    # hers to tell


def test_the_clubs_names_only_who_the_bot_may(c, clock):
    rated(c, 'Ana', 'Heat', -40, 1), rated(c, 'Ana', 'Heat', -2, 4.5), rated(c, 'Bo', 'Heat', -40, 3), rated(c, 'Bo', 'Heat', -2, 4)
    assert 'Ana' in post_text(c, 'Cy', 'changed', 'club', JUNE)
    shares(c, 'Ana', 'milestones', 'never')
    assert post_text(c, 'Cy', 'changed', 'club', JUNE) == 'Heat went from three stars to four for Bo the second time.'


def post_text(c, who, key, about, period):
    """…and what the bot would put up for it."""
    from app import app, db, DiscordPost
    with app.app_context():
        DiscordPost.query.filter_by(kind='stat').delete()
        db.session.commit()
    r = post(c, who, key, about, period)
    assert r.status_code == 201, r.json
    [it] = due()
    assert it['kind'] == 'stat' and it['data']['by'] == who
    return it['data']['text']


# ─── Who can ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('how', ['milestones', 'stats'])
def test_somebody_who_said_no_keeps_theirs_out(c, clock, how):
    heard(c, 'Ana', out(c, 'Long', 'Ana', runtime_minutes=200))
    assert post(c, 'Bo', 'longest_sit').status_code == 201
    quiet(c, 'Ana') if how == 'stats' else shares(c, 'Ana', 'milestones', 'never')
    r = post(c, 'Bo', 'longest_sit')
    assert r.status_code == 403 and r.json['error'] == 'Ana would rather not have that in the channel.'
    assert due() == []                                                                    # nor the one Bo had just sent
    assert stats(c, 'Ana')['longest_sit']['share'] and post(c, 'Ana', 'longest_sit').status_code == 201        # her own is still hers to post


def test_only_from_and_about_people_in_the_server(c, clock):
    out(c, 'Long', 'Ana', 'Vi', runtime_minutes=200)
    assert stats(c, 'Vi')['longest_sit']['share'] is None and post(c, 'Vi', 'longest_sit', 'Vi').json['code'] == 'not_on_discord'
    assert stats(c, 'Ana', 'Vi')['longest_sit']['share'] is None and post(c, 'Ana', 'longest_sit', 'Vi').status_code == 404


@pytest.mark.parametrize('name', ['', 'x', 'longest_sit', 'longest_sit:999:2031', 'nothing:club:2031', 'nights:club:20', 'nights:club:never', 'low_point:me:2031-06', 'a:b:c:d'])
def test_a_name_that_isnt_one(c, clock, name):
    assert client(c['Ana']).post('/api/discord/shares', json={'kind': 'stat', 'group_id': 1, 'stat': name}).status_code == 404
    assert client().get('/api/internal/cards/stat', query_string={'public': 1, 'name': name, 'group_id': 1}, headers=H).status_code == 404


# ─── From the site ────────────────────────────────────────────────────────────

def test_the_same_one_spelled_differently_is_still_the_same_one(c, clock):
    out(c, 'Long', 'Ana', runtime_minutes=200)
    name = f"longest_sit:{c['Ana']}:{THIS_YEAR}"
    codes = [client(c['Ana']).post('/api/discord/shares', json={'kind': 'stat', 'group_id': 1, 'stat': n}).status_code
             for n in (name, name + ':x', f"longest_sit:0{c['Ana']}:{THIS_YEAR}")]
    assert codes == [201, 200, 200] and len(due()) == 1


@pytest.mark.parametrize('how', ['removed', 'account off'])
def test_somebody_who_is_gone_before_it_goes_out(c, clock, how):
    from app import app, db, GroupMembership, User
    heard(c, 'Ana', out(c, 'Long', 'Ana', runtime_minutes=200))
    assert post(c, 'Bo', 'longest_sit').status_code == 201
    with app.app_context():
        if how == 'removed':
            GroupMembership.query.filter_by(user_id=c['Ana'], group_id=1).update({'status': 'removed'})
        else:
            db.session.get(User, c['Ana']).is_active = False
        db.session.commit()
    assert due() == [] and post(c, 'Bo', 'longest_sit').status_code in (403, 404)


def test_somebody_an_admin_took_out_of_the_club_cant_look(c, clock):
    """They can still be in its server."""
    from app import app, db, GroupMembership
    out(c, 'Long', 'Ana', runtime_minutes=200)
    look = lambda **more: client().get('/api/internal/stats', query_string={'discord_user_id': '73', 'group_id': 1, **more}, headers=H).status_code
    hers, clubs = {'member_discord_id': '71'}, {'of': 'club'}
    assert (look(**hers), look(**clubs)) == (200, 200)
    with app.app_context():
        GroupMembership.query.filter_by(user_id=c['Cy'], group_id=1).update({'status': 'removed'})
        db.session.commit()
    assert (look(**hers), look(**clubs)) == (403, 403)


def test_it_goes_up_once_a_day_and_can_come_down(c, clock):
    out(c, 'Long', 'Ana', runtime_minutes=200)
    first = post(c, 'Ana', 'longest_sit')
    assert first.status_code == 201 and stats(c, 'Ana')['longest_sit']['post']['id'] == first.json['id']
    [it] = due()
    assert (it['action'], it['data']['text'], it['data']['number'], it['data']['unit']) == ('post', "Ana's longest sit this year: Long, 3h 20m.", '200', 'minutes')
    went_out(it['id'])
    again = post(c, 'Ana', 'longest_sit')
    assert (again.status_code, again.json['id'], again.json['jump_url']) == (200, first.json['id'], 'https://discord.test/9') and due() == []
    assert client(c['Bo']).delete(f"/api/discord/shares/{first.json['id']}").status_code == 403
    assert client(c['Ana']).delete(f"/api/discord/shares/{first.json['id']}").status_code == 200
    assert due()[0]['action'] == 'delete' and stats(c, 'Ana')['longest_sit']['post'] is None
    from app import app, db, DiscordPost
    with app.app_context():
        p = db.session.get(DiscordPost, first.json['id'])
        p.status, p.post_at = 'posted', p.post_at - timedelta(hours=25)
        db.session.commit()
    assert post(c, 'Ana', 'longest_sit').status_code == 201                               # another day, another go


def test_the_club_pages_can_go_up_too(c, clock):
    member(c, 'Di'), out(c, 'Ran', 'Ana', 'Bo', 'Cy', 'Di', runtime_minutes=162)
    [t] = client(c['Bo']).get('/api/groups/1/home').json['month']['tidbits']
    assert t['share']['text'] == t['text'] and t['post'] is None
    assert client(c['Bo']).post('/api/discord/shares', json={'kind': 'stat', 'group_id': 1, 'stat': t['name']}).status_code == 201
    [t] = client(c['Cy']).get('/api/groups/1/home').json['month']['tidbits']
    assert t['post']['by']['name'] == 'Bo'


# ─── From Discord ─────────────────────────────────────────────────────────────

def test_the_list_the_bot_asks_for(c, clock):
    heard(c, 'Ana', out(c, 'Long', 'Ana', runtime_minutes=200))
    ask = lambda who, **q: client().get('/api/internal/stats', query_string={'discord_user_id': who, 'discord_name': 'x', 'group_id': 1, **q}, headers=H)
    own, hers = ask('71').json, ask('72', member_discord_id='71').json
    assert own['own'] and own['items'][0]['text'].startswith('Your') and own['items'][0]['share']['text'] == hers['items'][0]['text']
    assert not hers['own'] and hers['name'] == 'Ana' and hers['items'][0]['share']
    assert ask('72', member_discord_id='999').status_code == 404
    assert [t['text'] for t in ask('72', of='club').json['items']] == ['The longest film this month: Long, 3h 20m.']
    card = lambda by: client().get('/api/internal/cards/stat', query_string={'public': 1, 'name': own['items'][0]['name'], 'by': by, 'group_id': 1}, headers=H).json
    assert card('71')['text'] == card('72')['text'] == "Ana's longest sit this year: Long, 3h 20m."


def test_read_only_theres_nothing_to_press(c, clock):
    """From the site it would only be refused."""
    from app import app, db, GroupMembership
    rated(c, 'Ana', 'Heat', -40, 3), rated(c, 'Ana', 'Heat', -2, 4.5)
    assert stats(c, 'Ana')['changed']['share']
    with app.app_context():
        GroupMembership.query.filter_by(user_id=c['Ana'], group_id=1).update({'role': 'viewer'})
        db.session.commit()
    assert stats(c, 'Ana')['changed']['share'] is None and post(c, 'Ana', 'changed').status_code == 403
