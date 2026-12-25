"""Last one, on Club settings → What the bot posts (bot_posts.last_ones): the last of each that went up by itself, and where it is, for
somebody who can go and look at it. Nobody else hears that there was one."""
from datetime import timedelta

import pytest

from helpers import H, client
from news_club import c, clock, saw, says, show  # noqa: F401 — fixtures
from test_club_news import due

CHANNEL, MESSAGE = '4242', '555'


@pytest.fixture
def server(c):
    from app import app, db, DiscordServer
    with app.app_context():
        db.session.add(DiscordServer(guild_id='900', group_id=1, channel_id=CHANNEL, channel_name='movies', home=True))
        db.session.commit()
    from helpers import all_linked_present
    all_linked_present()
    return c


def rows(c, who='Ana'):
    r = client(c[who]).get(f"/api/groups/{c['slug']}/bot-posts")
    assert r.status_code == 200, r.json
    return {row['key']: row['last'] for g in r.json['groups'] for row in g['rows']}


def went_up(post, message=MESSAGE, channel='77'):
    assert client().post('/api/internal/games/posted', json={'post_id': post['id'], 'message_id': message, 'shown': post.get('shown'), 'channel_id': channel}, headers=H).status_code == 200


def test_nothing_yet(server):
    assert set(rows(server).values()) == {None}


def test_each_kind_has_its_own(server, clock):
    c = server
    says(c, 'Bo', show('THE RED SHOES')), saw(c, 'Bo', 9)
    went_up(due('tonight')[0])
    saw(c, 'Bo')
    [mark] = due('news')
    went_up(mark, '556')
    last = rows(c)
    assert last['tonight_post']['url'] == 'https://discord.com/channels/900/77/555' and last['milestones_post']['url'].endswith('/77/556')
    assert last['tonight_post']['at'].endswith('Z') or '+00:00' in last['tonight_post']['at']
    assert last['stats_post'] is last['recap_post'] is last['quote_replies'] is None                     # none of those yet, and quotes aren't written down
    from app import app, db, GamePost
    with app.app_context():                                                                              # one from before the channel was kept: the club's
        GamePost.query.update({'channel_id': None})
        db.session.commit()
    assert rows(c)['milestones_post']['url'] == f'https://discord.com/channels/900/{CHANNEL}/556'


def test_new_showtimes_and_the_digest(server):
    from app import app, db, ScrapeEvent, Theatre
    c = server
    with app.app_context():
        event = ScrapeEvent(theatre_id=Theatre.query.first().id, event_type='new_showtimes', payload_json='{}')
        db.session.add(event)
        db.session.commit()
        eid = event.id
    say = lambda path, **body: client().post(path, json=body, headers=H).status_code
    assert say(f'/api/internal/scrape-events/{eid}/announced', up=[{'group_id': 1, 'channel_id': '77', 'message_id': '600'}, {'group_id': 99, 'channel_id': '1', 'message_id': '2'},
                                                                    {'group_id': 1, 'channel_id': '77', 'message_id': ''}]) == 200
    assert say('/api/internal/digest/delivered', group_id=1, watchlist_ids=[], line='x', message_id='601', channel_id='77') == 200
    last = rows(c)
    assert last['announce_theatres']['url'].endswith('/900/77/600') and last['digest_enabled']['url'].endswith('/900/77/601')


def test_the_digest_that_never_made_it_there_is_in_the_feed(server):
    from app import app, ClubDigest, db, GamePost, _utcnow_naive
    c = server
    client().post('/api/internal/digest/delivered', json={'group_id': 1, 'watchlist_ids': [], 'message_id': '601', 'channel_id': '77'}, headers=H)
    with app.app_context():
        GamePost.query.filter_by(kind='digest').update({'posted_at': _utcnow_naive() - timedelta(days=7)})
        db.session.add(ClubDigest(group_id=1, week_of=_utcnow_naive().date(), published_at=_utcnow_naive(), payload_json='{}'))
        db.session.commit()
    assert rows(c)['digest_enabled']['url'] == '/feed?type=digests'


def test_only_for_whoever_can_go_and_look(server):
    """An organizer who isn't in the Discord server sees that a digest is in the Feed, and no trace of anything else."""
    from app import app, ClubDigest, db, GroupMembership, _utcnow_naive
    c = server
    says(c, 'Bo', show('THE RED SHOES'))
    went_up(due('tonight')[0])
    with app.app_context():
        GroupMembership.query.filter_by(user_id=c['Vi'], group_id=1).update({'role': 'organizer'})
        db.session.add(ClubDigest(group_id=1, week_of=_utcnow_naive().date(), published_at=_utcnow_naive(), payload_json='{}'))
        db.session.commit()
    assert {k for k, v in rows(c, 'Vi').items() if v} == {'digest_enabled'} and rows(c, 'Vi')['digest_enabled']['url'] == '/feed?type=digests'
    assert client(c['Bo']).get(f"/api/groups/{c['slug']}/bot-posts").status_code == 403                 # (a member has no such page)


def test_not_one_thats_gone_or_was_put_there_by_somebody(server):
    from app import app, db, GamePost, Group
    import stat_news
    c = server
    says(c, 'Bo', show('THE RED SHOES'))
    went_up(due('tonight')[0], message=None)                                                             # somebody deleted it
    with app.app_context():
        stat_news.by_hand(db.session.get(Group, 1), {'name': f"nights:{c['Bo']}:2031", 'number': '4'}, '700')
        for status, ref in (('unsaid', 'stat:2031:sit:1:1'), ('removed', 'stat:2031:sit:2:1'), ('approved', 'stat:2031:sit:3:1')):
            db.session.add(GamePost(group_id=1, kind='news', ref=ref, status=status, message_id='701', posted_at=__import__('datetime').datetime.utcnow(), payload_json='{}'))
        db.session.commit()
    assert set(rows(c).values()) == {None}


def test_not_from_another_server_they_had(server, clock):
    from app import app, db, DiscordServer, _utcnow_naive
    c = server
    says(c, 'Bo', show('THE RED SHOES'))
    went_up(due('tonight')[0])
    with app.app_context():
        db.session.get(DiscordServer, '900').linked_at = _utcnow_naive() + timedelta(hours=1)
        db.session.commit()
    assert rows(c)['tonight_post'] is None
