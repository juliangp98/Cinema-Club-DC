"""The bot's share loop against a fake #movies channel: batched RSVP posts
(no pings) that follow later changes, "Who's in?" invite cards, poll
announcements through to results, and starting a thread."""
import asyncio
import itertools
import types
from datetime import datetime, timedelta

import discord
import pytest

from helpers import all_linked_present, client, patch_bot_api, setup_db, patch_bot

_ids = itertools.count(91000)


class NotFoundResp:
    status, reason = 404, 'Not Found'


class Msg:
    def __init__(self, ch, content, embed, view, reference=None):
        self.id, self.channel = next(_ids), ch
        self.content, self.embed, self.view, self.deleted = content, embed, view, False
        self.reference = reference
        self.jump_url = f'https://discord.com/channels/900/{ch.id}/{self.id}'


class Partial:
    def __init__(self, ch, mid):
        self.ch, self.mid = ch, mid

    async def edit(self, content=None, embed=None, view=None, allowed_mentions=None):
        m = self.ch.msgs.get(self.mid)
        if not m or m.deleted:
            raise discord.NotFound(NotFoundResp(), 'gone')
        m.content, m.embed, m.view = content, embed, view
        self.ch.log.append(('edit', self.mid, allowed_mentions))

    async def delete(self):
        m = self.ch.msgs.get(self.mid)
        if not m or m.deleted:
            raise discord.NotFound(NotFoundResp(), 'gone')
        m.deleted = True
        self.ch.log.append(('delete', self.mid))


class Channel:
    """#movies: what was sent, edited and deleted."""
    id = 901

    def __init__(self):
        self.msgs, self.log = {}, []

    async def send(self, content=None, embed=None, view=None, allowed_mentions=None, reference=None, nonce=None):
        m = Msg(self, content, embed, view if view is not discord.utils.MISSING else None,
                reference if reference is not discord.utils.MISSING else None)
        self.msgs[m.id] = m
        self.log.append(('send', m.id, allowed_mentions))
        return m

    def get_partial_message(self, mid):
        return Partial(self, mid)

    def last(self):
        return self.msgs[max(self.msgs)]


def ids_of(view):
    return [getattr(c, 'item', c).custom_id for c in (view.children if view else [])]


@pytest.fixture
def world():
    """Ana (admin) and Bo in the club; PSYCHO (35mm) and THE BIRDS at Suns."""
    from app import app, db, User, GroupMembership, Showtime, Movie, Theatre
    setup_db()
    with app.app_context():
        th = Theatre.query.filter_by(slug='suns').first()
        us = [User(email=f'b{i}@r3d.test', name=n, is_active=True, discord_user_id=str(8800 + i)) for i, n in enumerate(['Ana', 'Bo'])]
        db.session.add_all(us)
        db.session.flush()
        for u, role in zip(us, ('admin', 'member')):
            db.session.add(GroupMembership(user_id=u.id, group_id=1, status='active', role=role))
        shows = []
        for i, t in enumerate(['PSYCHO', 'THE BIRDS']):
            m = Movie(title=t, poster_url='https://img.test/p.jpg')
            db.session.add(m)
            db.session.flush()
            s = Showtime(movie_id=m.id, theatre_id=th.id, format_label='35mm' if i == 0 else None,
                         start_time=(datetime.now() + timedelta(days=2 + i)).replace(hour=21, minute=30, second=0, microsecond=0))
            db.session.add(s)
            db.session.flush()
            shows.append(s.id)
        db.session.commit()
        ids = {'ana': us[0].id, 'bo': us[1].id, 's1': shows[0], 's2': shows[1]}
    bot = patch_bot_api()
    all_linked_present()
    ch = Channel()
    patch_bot(movies_channel=lambda: ch)
    return types.SimpleNamespace(bot=bot, ch=ch, tick=lambda: asyncio.run(bot.share_loop.coro()), **ids)


def batch_due():
    """The 60-second RSVP batch window is over."""
    from app import app, db, DiscordPost
    with app.app_context():
        DiscordPost.query.filter_by(status='pending').filter(DiscordPost.kind == 'rsvp') \
            .update({'post_at': datetime.now() - timedelta(seconds=1)})
        db.session.commit()


def rsvp(w, who, sid, status):
    return client(w[who] if isinstance(w, dict) else getattr(w, who)).post('/api/rsvp', json={'showtime_id': sid, 'status': status, 'group_id': 1})


@pytest.fixture
def posted(world):
    """Ana always shares her RSVPs: going to PSYCHO, maybe THE BIRDS — posted."""
    client(world.ana).put('/api/discord/prefs', json={'rsvp': 'always'})
    rsvp(world, 'ana', world.s1, 'going')
    rsvp(world, 'ana', world.s2, 'maybe')
    world.tick()
    world.quiet_window = list(world.ch.log)
    batch_due()
    world.tick()
    return world


def test_rsvps_are_batched_into_one_post_without_pings(posted):
    assert posted.quiet_window == []                                         # nothing during the batch window
    m = posted.ch.last()
    said = m.embed.description
    assert len(posted.ch.msgs) == 1 and not m.content and said.startswith('Ana has plans for two screenings:\n')
    assert 'PSYCHO' in said and '(maybe)' in said and '<@' not in said
    assert posted.ch.log[-1][2] is not None and posted.ch.log[-1][2].users is False
    assert ids_of(m.view) == [f'mo:1:go?s={posted.s1}&a=g', f'mo:1:go?s={posted.s2}&a=g']   # a Going button each
    st = client(posted.ana).get(f'/api/showtimes/{posted.s1}', query_string={'group_id': 1}).json
    assert st['discord']['my_share']['jump_url'] == m.jump_url                                # the site links to it


def test_the_post_follows_later_changes(posted):
    m = posted.ch.last()
    rsvp(posted, 'ana', posted.s2, 'not_going')
    posted.tick()
    assert posted.ch.log[-1][0] == 'edit' and m.embed.description.startswith("Ana's going to **PSYCHO**, ") and 'BIRDS' not in m.embed.description
    assert ids_of(m.view) == [f'mo:1:go?s={posted.s1}&a=g', f'disc:open:{posted.s1}']
    rsvp(posted, 'ana', posted.s1, None)
    posted.tick()
    assert m.deleted and posted.ch.log[-1][0] == 'delete'                                    # the last one cancelled
    posted.tick()
    assert sum(1 for x in posted.ch.log if x[0] == 'delete') == 1                            # and left alone after


def test_whos_in_invite_cards(world):
    client(world.bo).post('/api/discord/shares', json={'kind': 'invite', 'group_id': 1, 'showtime_id': world.s1, 'note': 'Drinks after?'})
    world.tick()
    m = world.ch.last()
    assert m.content.startswith("Bo's asking who's in for **PSYCHO** on ") and m.embed.title == 'PSYCHO' and '> Drinks after?' in m.embed.description
    assert ids_of(m.view)[:3] == [f'disc:rsvp:going:{world.s1}', f'disc:rsvp:maybe:{world.s1}', f'disc:open:{world.s1}']
    rsvp(world, 'ana', world.s1, 'going')
    world.tick()
    assert '**Going:** Ana' in m.embed.description and '<@' not in m.embed.description         # names, no mentions
    world.ch.msgs[m.id].deleted = True                                                          # deleted in Discord
    rsvp(world, 'bo', world.s1, 'maybe')
    world.tick()
    assert client(world.bo).get(f'/api/showtimes/{world.s1}', query_string={'group_id': 1}).json['discord']['invite'] is None


def test_a_polls_posts_from_announcement_to_results(world):
    a = client(world.ana)
    p = a.post('/api/groups/1/polls', json={'title': 'Best of fall', 'announce': 'now',
                                            'categories': [{'title': 'C', 'options': [{'text': 'x'}, {'text': 'y'}]}]}).json
    world.tick()
    m = world.ch.last()
    assert m.embed.title == 'Best of fall' and m.embed.description.startswith('Voting is open, from Ana.') and ids_of(m.view)[0].startswith('vote:b:open:')
    a.put(f"/api/polls/{p['id']}", json={'status': 'closed'})
    world.tick()
    assert m.embed.description == 'Voting is closed. The results are still to come.' and m.view is None
    cat = p['categories'][0]
    a.post(f"/api/polls/{p['id']}/score", json={'winners': {str(cat['id']): cat['options'][0]['id']}, 'post_results': True})
    world.tick()
    res = world.ch.last()
    assert res.embed.title == 'Results: Best of fall' and m.embed.description == 'Voting is closed. The results are on the site.'
    a.delete(f"/api/polls/{p['id']}")
    world.tick()
    assert m.deleted and res.deleted


def test_a_live_polls_answers_reply_under_it_as_theyre_set(world):
    """Election night in the channel: each answer to a live poll goes up as a
    reply under the poll's post (no pings), as it's set."""
    a = client(world.ana)
    p = a.post('/api/groups/1/polls', json={
        'title': 'Election night', 'announce': 'now', 'poll_type': 'prediction', 'scoring_mode': 'single', 'reveal': 'live',
        'categories': [{'title': 'Senate: PA', 'options': [{'text': 'Red'}, {'text': 'Blue'}]},
                       {'title': 'House', 'options': [{'text': 'Red'}, {'text': 'Blue'}]}]}).json
    world.tick()
    poll_msg = world.ch.last()
    pa = p['categories'][0]
    client(world.bo).post(f"/api/polls/{p['id']}/vote", json={'votes': [{'category_id': pa['id'], 'option_id': pa['options'][1]['id']}]})
    a.put(f"/api/polls/{p['id']}/categories/{pa['id']}/winner", json={'option_id': pa['options'][1]['id']})
    world.tick()
    call = world.ch.last()
    assert call is not poll_msg and call.reference.message_id == poll_msg.id and not call.reference.fail_if_not_exists
    assert call.embed.title == 'Senate: PA: Blue' and call.embed.description == '**Bo** +1 called it.'
    assert not call.embed.fields and call.embed.footer.text == 'Election night, 1 of 2'       # standings only when the lead changes
    assert world.ch.log[-1][2] == discord.AllowedMentions.none() or not world.ch.log[-1][2].replied_user
    assert 'Live standings, 1 of 2 decided' in poll_msg.embed.fields[0].name                 # the poll's own post follows too


def test_starting_a_thread(world):
    made = []

    async def fake_ensure(sid, group_id=None):
        made.append(sid)
        return types.SimpleNamespace(id=4444, jump_url='https://discord.com/channels/900/4444'), {}, True
    patch_bot(ensure_thread=fake_ensure)
    client(world.bo).post('/api/discord/shares', json={'kind': 'thread', 'group_id': 1, 'showtime_id': world.s2})
    world.tick()
    assert made == [world.s2]


def test_a_share_the_site_couldnt_mark_is_posted_once(world, site_down):
    assert client(world.bo).post('/api/discord/shares', json={'kind': 'invite', 'group_id': 1, 'showtime_id': world.s1}).status_code < 300
    down = site_down(world.bot, '/done')
    for _ in range(3):
        world.tick()
    down.clear()
    world.tick()
    assert [x[0] for x in world.ch.log] == ['send']


def test_a_stat_from_the_site(world):
    """Posted once, signed, with nothing to press; taken down when they take it back."""
    from app import app, db, Attendance, Showtime
    with app.app_context():
        s = db.session.get(Showtime, world.s1)
        s.start_time, s.movie.runtime_minutes = datetime.now() - timedelta(days=2), 200
        db.session.add(Attendance(user_id=world.ana, showtime_id=s.id, status='went', source='site'))
        db.session.commit()
    page = lambda: next(t for t in client(world.ana).get(f'/api/users/{world.ana}/tidbits?group_id=1').json if t['name'].startswith('longest_sit'))
    body = {'kind': 'stat', 'group_id': 1, 'stat': page()['name']}
    assert client(world.ana).post('/api/discord/shares', json=body).status_code == 201
    world.tick(), world.tick()
    [msg] = world.ch.msgs.values()
    assert msg.embed.title == '200 minutes' and msg.embed.description.endswith('PSYCHO, 3h\u00a020m.') and msg.embed.footer.text == 'From Ana'
    assert msg.embed.thumbnail.url == 'https://img.test/p.jpg' and not ids_of(msg.view) and page()['post']['jump_url'] == msg.jump_url
    client(world.ana).delete(f"/api/discord/shares/{page()['post']['id']}")
    world.tick()
    assert msg.deleted and page()['post'] is None
