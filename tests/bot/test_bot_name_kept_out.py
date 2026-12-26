"""Keep my name out (Settings, Privacy; sharing.keep_out): the bot counts them in the club's channel and never names them, in
anything it puts there, whoever asked for it, and in what's up already when it's next changed. What they put up themselves
still goes up. Each kind of post here first names Wilhelmina, so there was something to leave out."""
import asyncio
import json
from datetime import datetime
from types import SimpleNamespace as NS

import pytest

from api import ApiError
from all_buttons import in_server, open_club, places
from full_club import GUILD, PEOPLE, WROTE
from helpers import H, client

HER, HIS = PEOPLE['Wilhelmina'][0], PEOPLE['Thaddeus'][0]
# Her name, her number, and what's only hers.
HERS = ['wilhelmina', str(HER), WROTE['letterboxd'], WROTE['handle'], WROTE['bio'].lower()]


@pytest.fixture
def club(monkeypatch):
    return open_club(monkeypatch)


def hers(text):
    return [w for w in HERS if w in str(text).lower()]


def out(club, on=True, who='Wilhelmina'):
    r = client(club.u[who]).put('/api/me/privacy', json={'out': on})
    assert r.status_code == 200 and r.json['out'] is on
    return r.json


def drawn(content=None, embed=None, view=None, file=None, **_):
    return json.dumps([content, embed and embed.to_dict(), view and view.to_components()], ensure_ascii=False)


# ─── Cards a menu puts there ──────────────────────────────────────────────────

def cards(club):
    """{place: its card for the channel}, built as "Post it here" does, for each that has one."""
    from features import menu, shared
    shared.use_club(1)

    async def one(at):
        name, args = menu.read(at)
        try:
            card = await menu._places[name].card(menu.Public(at, 901), **{k: v for k, v in args.items() if k in menu._places[name].takes})
        except (menu.Sorry, ApiError) as e:
            return f'(not that: {type(e).__name__})'
        return drawn(card.text, card.embed, menu.view_of(card.rows, public=True))
    return {name: asyncio.run(one(at)) for name, at in places(club).items() if getattr(menu._places[name], 'card', None)}


ABOUT_HER = {'person', 'their-stubs', 'their-list', 'their-stats', 'their-stat', 'profile', 'stubs', 'stats', 'stat', 'watchlist', 'my-month', 'month-to-post', 'compare', 'bingo',
             'challenge', 'chal-asked', 'roast', 'cup'}


def test_no_card_names_her(club):
    before = {n: hers(text) for n, text in cards(club).items() if hers(text)}
    assert {'members', 'leaderboard', 'film', 'show', 'on', 'cup', 'challenge', 'poll'} & set(before), before
    assert len(before) >= 8, before
    out(club)
    named = {n: hers(text) for n, text in cards(club).items() if hers(text)}
    # The cards about her are hers to post: nobody else can (below).
    assert not set(named) - ABOUT_HER, named
    assert 'roast' not in named and 'their-stubs' not in named and 'person' not in named and 'their-list' not in named


def put_up_by(uid, club):
    """{place: what's in the channel} once they've put there everything they can, from every screen."""
    from features import menu, posting
    up = {}
    for name, at in places(club).items():
        if not isinstance(menu._places[name], menu.Screen):
            continue
        posting._up.clear()
        phone = in_server(uid).open(menu.read(at)[0], **menu.read(at)[1])
        if phone.menu and 'Post it here' in phone.labels:
            phone.press('Post it here')
        if phone.channel.up:
            up[name] = '\n'.join(p.text for p in phone.channel.up)
    return up


def test_what_somebody_else_posts_leaves_her_out(club):
    """Thaddeus, at every place there is, in the channel."""
    before = put_up_by(HIS, club)
    named = {n for n, text in before.items() if hers(text)}
    assert {'leaderboard', 'members', 'film', 'person', 'their-stubs', 'their-list'} <= named and len(before) > 15, (named, set(before))
    out(club)
    after = put_up_by(HIS, club)
    assert {'leaderboard', 'members', 'film', 'poll'} <= set(after) and not {'person', 'their-stubs', 'their-list', 'their-stats'} & set(after), set(after)
    # Her own challenge and tournament are hers, and she put them up.
    assert {n: hers(t) for n, t in after.items() if hers(t)}.keys() <= {'challenge', 'chal-asked', 'cup'}, after


# ─── What members put up, and what's up already ───────────────────────────────

def waiting(club):
    """What the bot would put in the channel now, or change there: [(kind, who put it up, how it looks)], done as it does it."""
    from app import app, db, DiscordPost, User
    from features import shared, threads
    shared.use_club(1)
    out = []
    for p in client().get('/api/internal/discord/posts/due', query_string={'group_id': 1}, headers=H).json:
        if p['data'] is None:
            out.append((p['kind'], None, None))
            client().post(f"/api/internal/discord/posts/{p['id']}/done", json={'action': 'deleted'}, headers=H)
            continue

        async def look():
            content, embed, view = threads.share_content(p['kind'], p['data'])
            return drawn(content, embed, view) if p['kind'] != 'thread' else ''
        with app.app_context():
            by = db.session.get(User, db.session.get(DiscordPost, p['id']).user_id).name
        out.append((p['kind'], by, asyncio.run(look())))
        done = {'action': 'edited'} if p['message_id'] else {'action': 'posted', 'message_id': str(5000 + p['id']), 'jump_url': 'https://discord.test/1'}
        client().post(f"/api/internal/discord/posts/{p['id']}/done", json=done, headers=H)
    return out


def shares(club, who, **body):
    r = client(club.u[who]).post('/api/discord/shares', json={'group_id': 1, **body})
    assert r.status_code in (200, 201), r.json


def everybody_posts(club):
    """A post of each kind by somebody else, each with her in it."""
    for who, body in (('Benedek', dict(kind='poll', poll_id=club.poll)), ('Benedek', dict(kind='invite', showtime_id=club.show))):
        shares(club, who, **body)
    for path, body in (('challenges', {'visibility': 'club', 'kind': 'higher_lower', 'opponents': [club.u['Wilhelmina']]}),
                       ('tournaments', {'format': 'round_robin', 'kind': 'higher_lower', 'players': [club.u['Wilhelmina'], club.u['Orsolya']]})):
        r = client(club.u['Benedek']).post(f'/api/{path}', json={'group_id': 1, 'stake': 1, 'deadline': 'tonight', 'announce': 'now', **body})
        assert r.status_code == 201, r.json
    for who in ('Wilhelmina', 'Orsolya'):                      # (it says who's in it once it's on)
        assert client(club.u[who]).post(f"/api/tournaments/{r.json['id']}/respond", json={'accept': True}).status_code == 200
    site = client(club.u['Benedek'])
    poll = site.get(f'/api/polls/{club.closed}').json
    winner = {poll['categories'][0]['id']: poll['categories'][0]['options'][0]['id']}
    assert site.post(f'/api/polls/{club.closed}/score', json={'winners': winner, 'post_results': True}).status_code == 200


KINDS = {'poll_results', 'invite', 'challenge', 'tournament'}


def test_what_others_put_up_names_her_until_she_keeps_out(club):
    waiting(club)                                              # (her own challenge and tournament go up)
    everybody_posts(club)
    first = waiting(club)
    assert KINDS <= {kind for kind, by, look in first if by != 'Wilhelmina' and hers(look)}, first
    out(club)
    again = waiting(club)                                      # …and what's up is put right by itself
    assert {'invite', 'challenge', 'tournament'} <= {kind for kind, by, _ in again if by != 'Wilhelmina'}, again
    assert not [(kind, look) for kind, by, look in again if by != 'Wilhelmina' and hers(look)]
    assert {kind for kind, by, look in again if by == 'Wilhelmina' and hers(look)} == {'challenge', 'tournament', 'closest'}      # hers still say who started them


def test_what_goes_up_once_she_has_kept_out(club):
    waiting(club)
    out(club)
    everybody_posts(club)
    posts = waiting(club)
    assert KINDS <= {kind for kind, *_ in posts}
    assert not [(kind, look) for kind, by, look in posts if by != 'Wilhelmina' and hers(look)]
    looks = {kind: look for kind, by, look in posts if by == 'Benedek'}
    assert 'A member' in looks['poll_results'] or 'a member' in looks['poll_results'].lower()        # counted, in her place


def test_her_own_still_go_up(club):
    """Keeping out is about what others and the bot say. A plan, a poll, "who's in?" or a card she puts there herself is hers."""
    from app import app, db, DiscordPost
    waiting(club)
    out(club)
    shares(club, 'Wilhelmina', kind='rsvp', showtime_id=club.show)
    shares(club, 'Wilhelmina', kind='invite', showtime_id=club.later)
    with app.app_context():                                    # (plans wait a minute, for more of them)
        DiscordPost.query.filter_by(kind='rsvp').update({'post_at': datetime(2020, 1, 1)})
        db.session.commit()
    posts = {(kind, by): look for kind, by, look in waiting(club)}
    assert hers(posts['rsvp', 'Wilhelmina']) and hers(posts['invite', 'Wilhelmina'])
    phone = in_server(HER).open('stubs')
    phone.press('Post it here')
    assert hers(phone.channel.up[-1].text)


def test_a_card_that_isnt_about_her_doesnt_say_she_put_it_there(club):
    """…even one of a kind that starts in the channel. Somebody who asks for the same one hears that it's up, not whose it is."""
    from features import posting
    assert 'From Whoever' in in_server(HER).open('film', f=club.film).channel.up[-1].text
    out(club)
    posting._up.clear()
    phone = in_server(HER).open('film', f=club.film)
    assert phone.channel.up and 'From' not in phone.channel.up[-1].text and not hers(phone.channel.up[-1].text)
    his = in_server(HIS)
    his.channel = phone.channel
    his.open('film', f=club.film)
    assert 'Somebody posted this a little while ago' in his.words


def test_the_digest_counts_her(club):
    def digest():
        d = client().get('/api/internal/digest', query_string={'group_id': 1, 'public': 1}, headers=H).json
        return d, json.dumps(d, ensure_ascii=False)
    d, text = digest()
    assert hers(text) and any(hers(json.dumps(w)) for w in d['whos_going'])
    out(club)
    d, text = digest()
    assert not hers(text), [k for k, v in d.items() if hers(json.dumps(v))]
    assert d['whos_going'] and any(w.get('going_more') for w in d['whos_going'])


def test_her_words_from_the_site_stay_there(club):
    """What she wrote on a showing's page before: not copied into a thread somebody starts now. What she sends there after is her doing."""
    from app import app, db, ShowtimeThread
    said = lambda words, **k: client(club.u['Wilhelmina']).post('/api/messages', json={'showtime_id': club.show, 'group_id': 1, 'body': words, **k}).status_code
    assert said('Anyone else in the balcony?') == 201
    ask = lambda: client().get('/api/internal/discussion/thread', query_string={'showtime_id': club.show, 'group_id': 1}, headers=H).json
    started = ask()
    card = json.dumps([started['card'], started['backfill']])
    r = client().post('/api/internal/discussion/threads', json={'showtime_id': club.show, 'group_id': 1, 'thread_id': '7001', 'channel_id': '901', 'guild_id': str(GUILD),
                                                                'starter_message_id': '7000'}, headers=H)
    assert r.status_code in (200, 201), r.json
    outbox = lambda: client().get('/api/internal/discussion/outbox', query_string={'group_id': 1}, headers=H).json
    assert hers(card) and hers(json.dumps(outbox()['posts']))
    out(club)
    with app.app_context():                                    # (a card is drawn again every few minutes at most)
        ShowtimeThread.query.update({'card_refreshed_at': None})
        db.session.commit()
    d = outbox()
    assert not hers(json.dumps(d['posts'])) and d['cards'] and not hers(json.dumps(d['cards']))      # the thread's card is drawn again without her
    assert said('I have a spare ticket', to_discord=True) == 201
    assert ['I have a spare ticket'] == [p['body'] for p in outbox()['posts'] if hers(json.dumps(p))]
    assert said('Never mind') == 201
    assert 'Never mind' not in json.dumps(outbox())            # without a word about Discord, it's Never


# ─── What it answers, there ───────────────────────────────────────────────────

def says_it(club, uid, text, tags=()):
    from features import chat, shared
    from test_bot_strangers import message
    from discord_phone import Room
    for memory in (shared._dm_clubs, chat._recent_msg, chat._chat_times, chat._channel_times):
        memory.clear()
    m = message(Room(901, guild_id=GUILD), uid, text, NS(id=GUILD, me=NS(id=1)))
    m.mentions = [NS(id=i, display_name=n, name=n) for i, n in tags]
    shared._club.set(shared._UNSET)
    asyncio.run(chat.on_message(m))
    return m.said


def test_the_ai_is_never_told_who_she_is(club):
    from features import chat
    chat._chat_history.clear()
    ask = '@CinemaBot what has Wilhelmina seen this year? <@%d> would know' % HER
    says_it(club, HIS, ask, tags=[(HER, 'Wilhelmina')])
    assert hers(json.dumps(club.asked_ai[-1]))
    out(club)
    for uid, text, tags in ((HIS, ask, [(HER, 'Wilhelmina')]), (HIS, '@CinemaBot who has seen the most films this year?', []), (HER, '@CinemaBot what should I see?', []),
                            (HER, '@CinemaBot how many films have I seen this year?', [])):
        says_it(club, uid, text, tags)
        assert not hers(json.dumps(club.asked_ai[-1])), text                        # (what was said before she kept out, too)
    assert 'someone' in club.asked_ai[-4][-1]['content']


def test_what_was_said_before_isnt_remembered(club, monkeypatch):
    """On Discord she goes by a name the site has never heard. What the bot said about her then doesn't go back to the AI, and her name there
    is nobody's."""
    from features import chat
    chat._chat_history.clear()
    shown = 'Willa D'

    async def ai(messages, **_):
        club.asked_ai.append(messages)
        return 'Willa D has seen two, the latest was SEENMARK'
    monkeypatch.setattr(chat.llm, 'chat', ai)
    says_it(club, HIS, f'@CinemaBot what has <@{HER}> seen?', tags=[(HER, shown)])
    says_it(club, HIS, '@CinemaBot and the latest one?')
    assert shown in json.dumps(club.asked_ai[-1])
    out(club)
    says_it(club, HIS, '@CinemaBot and what was the latest one?')
    assert shown not in json.dumps(club.asked_ai[-1]) and len(club.asked_ai[-1]) == 2
    says_it(club, HIS, '@CinemaBot thanks, and since?')
    assert len(club.asked_ai[-1]) == 4                                              # what's been said since is
    member = NS(display_name=shown, global_name='willa', name='wilhelmina_d')
    kept = chat.as_shown(NS(get_member=lambda i: member if i == HER else None), [{'id': str(HER), 'names': [['Wilhelmina', False]], 'since': '2026'}])
    assert chat.leave_out('did willa d or wilhelmina_d like it? ask willa. Free will', kept) == 'did someone or someone like it? ask someone. Free will'


def test_nor_is_what_was_said_right_before(club):
    """What somebody said there just before they tagged it goes along, and she's 'someone' in it, tagged or typed."""
    from features import chat
    chat._chat_history.clear(), chat._said_there.clear()
    out(club)
    says_it(club, HIS, 'wilhelmina and <@%d> both hated it' % HER, tags=[(HER, 'Wilhelmina')])
    says_it(club, HIS, '@CinemaBot were they right?')
    assert 'both hated it' in club.asked_ai[-1][-1]['content'] and not hers(json.dumps(club.asked_ai[-1]))


def test_when_nobody_can_say_who_keeps_out_nobodys_named(club, monkeypatch):
    from features import chat
    chat._chat_history.clear()
    says_it(club, HIS, f'@CinemaBot what has <@{HER}> seen?', tags=[(HER, 'Willa D')])
    get = chat.api.get

    async def down(path, **k):
        if path == '/api/internal/chat-context':
            raise OSError('down')
        return await get(path, **k)
    monkeypatch.setattr(chat, 'api', NS(get=down, post=chat.api.post))
    says_it(club, HIS, f'@CinemaBot does <@{HER}> like it?', tags=[(HER, 'Willa D')])
    asked = club.asked_ai[-1]
    assert 'Willa' not in json.dumps(asked) and len(asked) == 2 and 'does someone like it' in asked[-1]['content']


def test_a_question_about_her_ticket_has_no_name(club):
    from features.stubs import _ask
    tap = lambda: client().post('/api/internal/stubs/tap', headers=H, json={'message_id': '777002', 'group_id': 1, 'guild_id': str(GUILD), 'what': 'film', 'on': True,
                                                                           'discord_user_id': str(HER), 'discord_name': 'Wilhelmina'}).json
    assert _ask(tap()['name'], 'what film was it?') == 'Wilhelmina, what film was it?'
    out(club)
    assert tap()['film'] and _ask(tap()['name'], 'what film was it?') == 'What film was it?'


def test_the_boards_leave_a_gap_where_she_is(club):
    """The leaderboard and the member list for the channel: her place is counted, with no name to it."""
    board = lambda: client().get('/api/internal/leaderboard', query_string={'group_id': 1, 'public': 1}, headers=H).json
    before = board()
    assert 'Wilhelmina' in [r['user']['name'] for r in before['rows']]
    out(club)
    after = board()
    assert 'Wilhelmina' not in [r['user']['name'] for r in after['rows']] and after['hidden'] == before['hidden'] + 1
    assert [r['place'] for r in after['rows']] == [r['place'] for r in before['rows'] if r['user']['name'] != 'Wilhelmina']
