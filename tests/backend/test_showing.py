"""Where the bot's answers start (showing.py): the eight kinds, what a club
changed, who may change it, and that the site and the bot read one copy."""
import pytest

from helpers import H, client, setup_db

PATH = '/api/groups/{}'


@pytest.fixture
def club():
    from app import app, db, Group, GroupMembership, User
    setup_db()
    with app.app_context():
        g = db.session.get(Group, 1)
        people = {}
        for name, role, discord in (('Ada', 'admin', '9101'), ('Oz', 'organizer', '9102'), ('Mo', 'member', '9103')):
            u = User(name=name, email=f'{name.lower()}@show.test', is_active=True, discord_user_id=discord)
            db.session.add(u)
            db.session.flush()
            db.session.add(GroupMembership(user_id=u.id, group_id=1, role=role, status='active'))
            people[name] = u.id
        db.session.commit()
        return {'slug': g.slug, **people}


def stored():
    from app import app, db, Group
    with app.app_context():
        return db.session.get(Group, 1).show_json


def test_what_starts_where_until_a_club_says():
    import showing
    assert showing.places_for(None) == {'films': 'channel', 'lists': 'me', 'rsvp': 'channel', 'board': 'channel', 'games': 'me',
                                        'challenges': 'channel', 'polls': 'channel', 'quotes': 'channel'}
    from sharing import SHARE_KINDS
    kinds = showing.kinds()
    assert {k['own'] for k in kinds if k['own']} == {'rsvp', 'poll', 'challenge'} <= set(SHARE_KINDS)
    assert all(k['label'] and k['about'].endswith('.') for k in kinds)


def test_organizers_and_admins_change_it_on_the_site(club):
    path = PATH.format(club['slug'])
    assert client(club['Mo']).put(path, json={'show': {'lists': 'channel'}}).status_code == 403
    r = client(club['Oz']).put(path, json={'show': {'lists': 'channel'}})
    assert r.status_code == 200 and r.json['show']['lists'] == 'channel' and r.json['show']['films'] == 'channel'
    assert client(club['Ada']).put(path, json={'show': {'films': 'me'}}).json['show']['lists'] == 'channel'     # one at a time
    assert stored() == '{"films": "me", "lists": "channel"}'                       # only what the club changed
    client(club['Oz']).put(path, json={'show': {'lists': 'me', 'films': 'channel'}})
    assert stored() == '{}'
    for bad in ({'lists': 'everyone'}, {'ballots': 'channel'}, 'channel', None):
        assert client(club['Oz']).put(path, json={'show': bad}).status_code == 400, bad
    assert stored() == '{}'


def test_the_bot_reads_and_changes_the_same_copy(club):
    c = client()
    assert [k['key'] for k in c.get('/api/internal/showing', headers=H).json['kinds']][:2] == ['films', 'lists']
    c.post('/api/internal/servers/hello', headers=H, json={'home': {'guild_id': '900', 'channel_id': '901'}})

    def say(**who):
        return c.post('/api/internal/showing', headers=H, json={'group_id': 1, 'show': {'quotes': 'me'}, **who})
    assert say(discord_user_id='9103').status_code == 403 and stored() in (None, '{}')
    assert say(discord_user_id='9102').json['show']['quotes'] == 'me'

    def may(**who):
        return c.get('/api/internal/showing', headers=H, query_string={'group_id': 1, **who}).json['may']
    assert [may(discord_user_id=d) for d in ('9101', '9102', '9103', '404')] == [True, True, False, False]
    assert may(discord_user_id='9103', is_admin='1')
    row = next(s for s in c.get('/api/internal/servers', headers=H).json if s['group_id'] == 1)
    assert row['show']['quotes'] == 'me' and len(row['show']) == 8
    assert client(club['Ada']).get(f"/api/groups/{club['slug']}").json['show']['quotes'] == 'me'
    r = c.post('/api/internal/showing', headers=H, json={'group_id': 1, 'show': {'quotes': 'channel'}, 'is_admin': True})
    assert r.json['show']['quotes'] == 'channel'                                   # Manage Server, no club role needed
    assert c.post('/api/internal/showing', headers=H, json={'group_id': 1, 'show': {'x': 'me'}, 'is_admin': True}).status_code == 400
    assert c.get('/api/internal/showing').status_code in (401, 403)
    kinds = client(club['Oz']).get(f"/api/groups/{club['slug']}/discord").json['show_kinds']
    assert [k['label'] for k in kinds][:3] == ['Film cards', 'Lists', 'Going and Maybe']


def test_something_odd_in_the_column_is_ignored(club):
    from app import app, db, Group
    import showing
    with app.app_context():
        g = db.session.get(Group, 1)
        for raw in ('not json', '[]', '{"lists": "moon", "old": "me", "games": "channel"}'):
            g.show_json = raw
            assert showing.places_for(g)['lists'] == 'me'
        assert showing.places_for(g)['games'] == 'channel'
