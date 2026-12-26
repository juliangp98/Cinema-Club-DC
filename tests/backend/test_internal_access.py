"""Who each of the bot's routes answers. The bot's token says it's the bot asking, never who for, and anybody on
Discord can send it a message: so each route is one of the kinds below, with a request it answers, and a new one
that isn't listed fails here. A stranger, somebody from another club, somebody an admin removed (still in the
server) and nobody at all then ask every one of them, and nothing of the club's comes back or changes."""
import re

import pytest

import full_club
from full_club import GUILD, NEWCOMER, STRANGER, changed, kept, told
from helpers import H, client

# PEOPLE: only the club's own (common.club_people, or a role in it). Everyone else is refused.
# CITY: names people to the club's own; everyone else gets what's playing in its city, and nobody's plans.
# OWN: about whoever's asking, and nobody else.
# ANYONE: names nobody.
# BOT: the bot's own work, for a post, a DM or its records. A press never leads there with somebody's words, or only
#      after a PEOPLE route said yes.
PEOPLE, CITY, OWN, ANYONE, BOT = 'people', 'city', 'own', 'anyone', 'bot'
W = {'member_discord_id': str(full_club.PEOPLE['Wilhelmina'][0])}


def table(i):
    """{(method, route): (kind, what's asked)}. `i`: full_club.build()'s ids."""
    show, dates = {'showtime_id': i.show}, {'days': 14}
    admin = {'as': 'Orsolya'}                                   # (who asks, when a member can't)
    return {
        # The club, its people and what they've done
        ('GET', '/api/internal/club'): (PEOPLE, {}),
        ('GET', '/api/internal/clubs/mine'): (PEOPLE, {}),
        ('POST', '/api/internal/site-link'): (OWN, {}),
        ('GET', '/api/internal/leaderboard'): (PEOPLE, {}),
        ('GET', '/api/internal/recap'): (PEOPLE, {'period': i.month}),
        ('GET', '/api/internal/keys'): (PEOPLE, {}),
        ('GET', '/api/internal/pictures/<what>'): (PEOPLE, {'what': 'nothing', 'gone': True}),
        ('GET', '/api/internal/person-recap'): (PEOPLE, {'period': i.month, **W}),
        ('GET', '/api/internal/person-recap/picture'): (PEOPLE, {'period': '2001', 'gone': True, **W}),
        ('POST', '/api/internal/person-recap'): (PEOPLE, {'period': i.month, 'message_id': '5', 'channel_id': '6', **W}),
        ('GET', '/api/internal/stats'): (PEOPLE, {'of': 'club'}),
        ('GET', '/api/internal/stars'): (PEOPLE, {}),
        ('GET', '/api/internal/film-ranks'): (PEOPLE, {}),
        ('POST', '/api/internal/stats'): (PEOPLE, {'name': f'nights:club:{i.month}', 'quiet': True}),
        ('GET', '/api/internal/cards/<what>'): (PEOPLE, {'what': 'profile', **W}),
        ('GET', '/api/internal/compare'): (PEOPLE, {'member_discord_id': str(i.d['Thaddeus'])}),
        ('GET', '/api/internal/kernels/cards'): (PEOPLE, {'member_discord_id': str(i.d['Thaddeus'])}),
        ('POST', '/api/internal/kernels/toss'): (PEOPLE, {'member_discord_id': str(i.d['Benedek']), 'showtime_id': i.past, 'delta': 1}),
        ('GET', '/api/internal/profile'): (PEOPLE, W),
        ('GET', '/api/internal/history'): (PEOPLE, W),
        ('GET', '/api/internal/watchlist'): (PEOPLE, W),
        ('GET', '/api/internal/plans/showing'): (PEOPLE, show),
        ('GET', '/api/internal/chat-context'): (PEOPLE, {'prompt': 'who is going out this week?'}),
        ('GET', '/api/internal/digest'): (PEOPLE, {'days': 7}),
        ('GET', '/api/internal/members/edit'): (PEOPLE, {**W, **admin}),
        ('POST', '/api/internal/members/edit'): (PEOPLE, {**W, **admin, 'do': 'kernels', 'amount': 1, 'note': 'For the tickets'}),
        ('GET', '/api/internal/members/screenings'): (PEOPLE, {'q': '', **admin}),
        ('GET', '/api/internal/members/mine'): (PEOPLE, admin),
        ('GET', '/api/internal/members/link'): (PEOPLE, {}),
        ('POST', '/api/internal/members/link'): (PEOPLE, {}),
        ('POST', '/api/internal/members/answer'): (PEOPLE, {'id': i.request, 'say': 'ignore', **admin}),
        # Quotes and stubs
        ('GET', '/api/internal/quotes'): (PEOPLE, {}),
        ('GET', '/api/internal/quotes/<int:quote_id>'): (PEOPLE, {'quote_id': i.quote}),
        ('POST', '/api/internal/quotes'): (PEOPLE, {'text': 'A line of my own', 'movie': 'Alien'}),
        ('PUT', '/api/internal/quotes/<int:quote_id>'): (PEOPLE, {'quote_id': i.quote, 'text': 'Another line', 'movie': 'Alien'}),
        ('DELETE', '/api/internal/quotes/<int:quote_id>'): (PEOPLE, {'quote_id': i.quote}),
        ('POST', '/api/internal/stubs/name'): (PEOPLE, {'message_id': '777002', 'title': 'ALPHA'}),
        ('GET', '/api/internal/stubs/fix'): (PEOPLE, {'stub_id': i.stub}),
        ('POST', '/api/internal/stubs/fix'): (PEOPLE, {'stub_id': i.stub, 'where': 'home'}),
        ('POST', '/api/internal/stubs/tap'): (PEOPLE, {'message_id': '777001', 'what': 'there', 'on': True, 'as': 'Benedek', 'quiet': True}),
        ('POST', '/api/internal/stubs/message'): (PEOPLE, {'message_id': '777010', 'text': 'just saw the big evening at afi', 'quiet': True}),
        # Plans they make, and what they say about a showing
        ('POST', '/api/internal/rsvp'): (PEOPLE, {**show, 'status': 'maybe'}),
        ('POST', '/api/internal/whos-in'): (PEOPLE, show),
        ('POST', '/api/internal/discussion/messages'): (PEOPLE, {'thread_id': '5551', 'discord_message_id': '5552', 'body': 'Hello'}),
        # Polls
        ('GET', '/api/internal/polls'): (PEOPLE, {'include_closed': '1'}),
        ('GET', '/api/internal/polls/mine'): (PEOPLE, {}),
        ('GET', '/api/internal/polls/<int:poll_id>/about'): (PEOPLE, {'poll_id': i.poll}),
        ('GET', '/api/internal/polls/<int:poll_id>/card'): (PEOPLE, {'poll_id': i.poll}),
        ('GET', '/api/internal/polls/<int:poll_id>/ballot'): (PEOPLE, {'poll_id': i.poll}),
        ('POST', '/api/internal/polls/<int:poll_id>/vote'): (PEOPLE, {'poll_id': i.poll, 'votes': [{'category_id': i.category, 'option_id': i.option}]}),
        ('GET', '/api/internal/polls/<int:poll_id>/answers'): (PEOPLE, {'poll_id': i.poll, **admin}),
        ('POST', '/api/internal/polls/<int:poll_id>/answers'): (PEOPLE, {'poll_id': i.poll, 'category_id': i.category, 'option_id': i.option, **admin}),
        ('POST', '/api/internal/polls/<int:poll_id>/run'): (PEOPLE, {'poll_id': i.poll, 'action': 'close', **admin}),
        ('POST', '/api/internal/polls/draft'): (PEOPLE, {'prompt': 'best film about trains', 'answer': 502, **admin}),
        ('GET', '/api/internal/poll-drafts/<int:draft_id>'): (PEOPLE, {'draft_id': i.draft, 'as': 'Benedek'}),
        ('POST', '/api/internal/poll-drafts/<int:draft_id>'): (PEOPLE, {'draft_id': i.draft, 'wrong': True, 'as': 'Benedek'}),
        ('POST', '/api/internal/poll-drafts/<int:draft_id>/create'): (PEOPLE, {'draft_id': i.draft, 'as': 'Benedek'}),
        # Games
        ('GET', '/api/internal/play'): (PEOPLE, {}),
        ('GET', '/api/internal/trivia/today'): (PEOPLE, {}),
        ('GET', '/api/internal/trivia/<int:question_id>'): (PEOPLE, {'question_id': i.question}),
        ('POST', '/api/internal/trivia/answer'): (PEOPLE, {'question_id': i.question, 'choice': 0}),
        ('POST', '/api/internal/trivia/another'): (PEOPLE, {}),
        ('GET', '/api/internal/bingo'): (PEOPLE, {}),
        ('POST', '/api/internal/bingo/post'): (PEOPLE, {}),
        ('GET', '/api/internal/bingo/card'): (PEOPLE, {'member': W['member_discord_id']}),
        ('GET', '/api/internal/puzzles'): (PEOPLE, {}),
        ('GET', '/api/internal/puzzle'): (PEOPLE, {}),
        ('POST', '/api/internal/puzzle'): (PEOPLE, {'start': True}),
        ('GET', '/api/internal/puzzle/card'): (PEOPLE, {'play': 'nobodys', 'gone': True}),
        ('GET', '/api/internal/puzzle/titles'): (ANYONE, {'q': 'the big evening'}),
        ('GET', '/api/internal/quizzes'): (PEOPLE, {}),
        ('POST', '/api/internal/quizzes'): (PEOPLE, {'action': 'start', 'kind': 'higher_lower'}),
        ('GET', '/api/internal/quizzes/<int:round_id>'): (PEOPLE, {'round_id': i.round}),
        ('GET', '/api/internal/quizzes/<int:round_id>/card'): (PEOPLE, {'round_id': i.round, 'gone': True}),
        ('GET', '/api/internal/quizzes/suggested'): (PEOPLE, {}),
        ('POST', '/api/internal/quizzes/suggested'): (PEOPLE, {'title': 'ALPHA', 'emojis': '🚂🎬🌙'}),
        ('GET', '/api/internal/quizzes/puzzles'): (PEOPLE, admin),
        ('POST', '/api/internal/quizzes/puzzles'): (PEOPLE, {**admin, 'ids': [], 'ok': True}),
        ('GET', '/api/internal/puzzle/answers'): (PEOPLE, admin),
        ('POST', '/api/internal/puzzle/answers'): (PEOPLE, {**admin, 'id': i.answer}),
        ('GET', '/api/internal/games/post/<int:post_id>'): (PEOPLE, {'post_id': i.post, **admin}),
        ('POST', '/api/internal/games/post/<int:post_id>'): (PEOPLE, {'post_id': i.post, 'action': 'skip', **admin}),
        ('GET', '/api/internal/closest'): (PEOPLE, {'deal': '1'}),
        ('POST', '/api/internal/closest'): (PEOPLE, {'action': 'guess', 'round': i.closest, 'guess': '50'}),
        ('GET', '/api/internal/challenges'): (PEOPLE, {}),
        ('POST', '/api/internal/challenges'): (PEOPLE, {'action': 'respond', 'accept': True, 'challenge_id': i.challenge, 'as': 'Thaddeus'}),
        ('GET', '/api/internal/challenges/setup'): (PEOPLE, {'members': '1'}),
        ('GET', '/api/internal/challenges/<int:challenge_id>'): (PEOPLE, {'challenge_id': i.challenge}),
        ('GET', '/api/internal/challenges/<int:challenge_id>/card'): (PEOPLE, {'challenge_id': i.challenge}),
        ('GET', '/api/internal/challenges/scout'): (PEOPLE, {}),
        ('POST', '/api/internal/challenges/scout/<int:user_id>/roast'): (PEOPLE, {'user_id': i.u['Benedek']}),
        ('GET', '/api/internal/roasts/<rid>'): (PEOPLE, {'rid': i.roast, 'as': 'Thaddeus'}),
        ('POST', '/api/internal/tournaments'): (PEOPLE, {'action': 'respond', 'accept': True, 'tournament_id': i.cup, 'as': 'Thaddeus'}),
        ('GET', '/api/internal/tournaments/setup'): (PEOPLE, {'members': '1'}),
        ('GET', '/api/internal/tournaments/<int:tournament_id>'): (PEOPLE, {'tournament_id': i.cup}),
        ('GET', '/api/internal/tournaments/<int:tournament_id>/card'): (PEOPLE, {'tournament_id': i.cup}),
        # What's playing, with who's going
        ('GET', '/api/internal/showtimes'): (CITY, {'planned': '1'}),
        ('GET', '/api/internal/showtimes/by-day'): (CITY, dates),
        ('GET', '/api/internal/showtimes/titles'): (CITY, {'planned': '1'}),
        ('GET', '/api/internal/discover/find'): (CITY, {'when': 'month'}),
        ('GET', '/api/internal/discover/surprise'): (CITY, {'when': 'month'}),
        ('GET', '/api/internal/foryou'): (CITY, {'when': 'month'}),
        ('GET', '/api/internal/theatre'): (CITY, {'slug': 'afi'}),
        # Your own things
        ('POST', '/api/internal/profile'): (OWN, {'bio': 'Hello'}),
        ('GET', '/api/internal/kernels'): (OWN, {}),
        ('GET', '/api/internal/plans'): (OWN, {}),
        ('POST', '/api/internal/rsvp/unsay'): (OWN, show),
        ('POST', '/api/internal/watch'): (OWN, {'title': 'THE BIG EVENING', 'action': 'add'}),
        ('POST', '/api/internal/searches'): (OWN, {'params': {'genres': 'horror'}}),
        ('POST', '/api/internal/attendance'): (OWN, {'showtime_id': i.past, 'status': 'missed'}),
        ('GET', '/api/internal/members/letterboxds'): (PEOPLE, {**W, **admin}),
        ('GET', '/api/internal/letterboxd'): (OWN, {}),
        ('POST', '/api/internal/letterboxd'): (OWN, {'username': 'not a name'}),
        ('DELETE', '/api/internal/letterboxd'): (OWN, {}),
        ('POST', '/api/internal/letterboxd/owner'): (OWN, {'mine': True}),
        ('GET', '/api/internal/letterboxd/theatre'): (OWN, {}),
        ('POST', '/api/internal/letterboxd/theatre'): (OWN, {'answers': {}}),
        ('POST', '/api/internal/letterboxd/export'): (OWN, {'url': 'https://elsewhere.test/letterboxd.zip', 'name': 'letterboxd.zip'}),
        ('DELETE', '/api/internal/letterboxd/export'): (OWN, {}),
        ('POST', '/api/internal/letterboxd/dropped'): (OWN, {}),
        ('GET', '/api/internal/news'): (OWN, {}),
        ('POST', '/api/internal/news'): (OWN, {'ids': [1]}),
        ('POST', '/api/internal/notifications/settings'): (OWN, {}),
        ('GET', '/api/internal/privacy'): (OWN, {}),
        ('POST', '/api/internal/puzzle/ask'): (OWN, {'play': 'hers-marquee', 'n': 1}),
        ('POST', '/api/internal/privacy'): (OWN, {}),
        ('GET', '/api/internal/clubs'): (OWN, {}),
        ('POST', '/api/internal/link/verify'): (OWN, {'code': 'NOTACODE'}),
        # Films, theatres and settings: nobody in them
        ('GET', '/api/internal/bot-chat'): (ANYONE, {}),
        ('POST', '/api/internal/bot-chat'): (PEOPLE, {'how': '15m'}),
        ('GET', '/api/internal/how-it-works'): (ANYONE, {'prompt': 'how does bingo work'}),
        ('GET', '/api/internal/films/find'): (ANYONE, {'q': 'the big evening'}),
        ('POST', '/api/internal/films/card'): (ANYONE, {'title': 'THE BIG EVENING'}),
        ('GET', '/api/internal/showtime-facets'): (ANYONE, {}),
        ('GET', '/api/internal/discover/options'): (ANYONE, {}),
        ('GET', '/api/internal/theatres'): (ANYONE, {}),
        ('GET', '/api/internal/announced'): (ANYONE, {}),
        ('GET', '/api/internal/polls/ready-made'): (ANYONE, {}),
        ('GET', '/api/internal/play/games'): (ANYONE, {}),
        ('GET', '/api/internal/quizzes/modes'): (ANYONE, {'game': 'higher_lower', 'kind': 'higher_lower'}),
        ('GET', '/api/internal/club-settings'): (ANYONE, {}),
        ('POST', '/api/internal/club-settings'): (PEOPLE, {**admin, 'posts': {}}),
        ('GET', '/api/internal/showing'): (ANYONE, {}),
        ('POST', '/api/internal/showing'): (PEOPLE, {**admin, 'show': {'films': 'me'}}),
        # The bot's own work
        **{(m, f'/api/internal/{r}'): (BOT, why) for m, r, why in (
            ('GET', 'servers', 'which server is whose, as it starts'),
            ('POST', 'servers/hello', 'as it starts'),
            ('POST', 'servers/setup', 'takes a code made on the site by the club\'s admin'),
            ('GET', 'servers/<guild_id>', '/setup, for whoever runs the server'),
            ('POST', 'servers/<guild_id>/joined', 'it was added to a server'),
            ('POST', 'servers/<guild_id>/left', 'it was taken out of one'),
            ('POST', 'servers/<guild_id>/report', 'what it may do in a server'),
            ('GET', 'commands/used', 'counts, for the site\'s owner'),
            ('POST', 'commands/used', 'counts: which command, never who'),
            ('POST', 'discord/members', 'who\'s in a server'),
            ('GET', 'discord/posts/due', 'posts members asked for, for the channel'),
            ('POST', 'discord/posts/<int:post_id>/done', 'and that they went up'),
            ('GET', 'scrape-events', 'new showtimes, for the channel'),
            ('POST', 'scrape-events/<int:event_id>/announced', 'and that they went up'),
            ('GET', 'activity-events', 'what happened in the club, for the channel'),
            ('POST', 'activity-events/<int:event_id>/announced', 'and that it went up'),
            ('GET', 'alerts', 'which theatres a club hears about'),
            ('GET', 'notifications/dm', 'DMs people asked for'),
            ('POST', 'notifications/dm-sent', 'and that they were sent'),
            ('GET', 'notifications/takes', 'whether the site\'s owner still takes its notes by DM'),
            ('GET', 'attendance/prompts', 'who to ask whether they made it, by DM'),
            ('POST', 'attendance/prompted', 'and that they were asked'),
            ('POST', 'digest/delivered', 'the digest went up'),
            ('GET', 'games/posts', 'what a club posts by itself'),
            ('POST', 'games/posted', 'and that it went up'),
            ('GET', 'discussion/threads', 'which threads are a showing\'s'),
            ('GET', 'discussion/thread', 'a thread\'s card and first comments (threads.discussed asks clubs/mine first)'),
            ('POST', 'discussion/threads', 'and that it was started'),
            ('POST', 'discussion/threads/<thread_id>/unlink', 'or deleted'),
            ('GET', 'discussion/outbox', 'comments from the site, for the thread'),
            ('POST', 'discussion/mirrored', 'and that they went up'),
            ('POST', 'discussion/deletions/<int:deletion_id>/done', 'or came down'),
            ('POST', 'discussion/cards/<thread_id>/refreshed', 'a thread\'s card was drawn again'),
            ('POST', 'discussion/messages/edit', 'a message in a thread was changed in Discord'),
            ('POST', 'discussion/messages/delete', 'or deleted there'),
            ('POST', 'quotes/seed', 'the built-in quotes, as it starts'),
            ('POST', 'quotes/named', 'a line for what\'s being said in the club\'s channel'),
            ('POST', 'stubs/post', 'a post of Filmlinkd\'s in the club\'s channel'),
            ('POST', 'stubs/history', 'and older ones'),
            ('POST', 'stubs/older', 'and older messages'),
            ('POST', 'stubs/missed', 'and ones from while nobody was listening'),
            ('POST', 'stubs/gone', 'one was deleted'),
            ('POST', 'ai/chat', 'the chatbot\'s words: it knows only what it\'s sent (chat-context, above)'),
            ('GET', 'ai/status', 'which model'),
            ('POST', 'ai/refresh', 'look for a newer model: the site\'s owner'),
            ('GET', 'settings', 'the bot\'s own'),
            ('POST', 'settings', 'the bot\'s own'))}}


HOW = ('as', 'answer', 'gone', 'quiet')       # what the table says about the request, not part of it


def ask(method, rule, said, who):
    """The route's answer. `who`: what the bot sends about whoever pressed."""
    said = {k: v for k, v in said.items() if k not in HOW}
    url = re.sub(r'<(?:\w+:)?(\w+)>', lambda m: str(said.pop(m[1])), rule)
    said = {**said, **{k: v for k, v in who.items() if v is not None}}
    return client().open(url, method=method, headers=H, **({'query_string': said} if method == 'GET' else {'json': said}))


def person(uid, here=False, **k):
    """What the bot sends for somebody: in a DM, or `here`, in the club's server."""
    return {'discord_user_id': str(uid), 'discord_name': 'Whoever', 'group_id': 1, 'create': '1' if here else '0', 'guild_id': str(GUILD) if here else None, **k}


@pytest.fixture
def club():
    from app import app, db, GamePost, ShowtimeThread, _utcnow_naive
    i = full_club.build()
    with app.app_context():
        post = GamePost(group_id=1, kind='trivia', ref=_utcnow_naive().date().isoformat(), status='waiting')
        db.session.add_all([post, ShowtimeThread(showtime_id=i.show, group_id=1, guild_id=str(GUILD), channel_id='901', thread_id='5551')])
        db.session.commit()
        i.post, i.month = post.id, _utcnow_naive().strftime('%Y-%m')
    i.table = table(i)
    return i


def test_every_route_says_who_its_for(club):
    from app import app
    there = {(m, r.rule) for r in app.url_map.iter_rules() if r.rule.startswith('/api/internal/') for m in r.methods - {'HEAD', 'OPTIONS'}}
    assert there - set(club.table) == set(), 'who does each of these answer? List it above'
    assert set(club.table) - there == set()


OUTSIDERS = {'a stranger': person(STRANGER), 'somebody from another club': person(full_club.PEOPLE['Quillon'][0]),
             'somebody removed, in a DM': person(full_club.PEOPLE['Remigius'][0]), 'somebody removed, in the server': person(full_club.PEOPLE['Remigius'][0], here=True),
             'somebody who left, in the server': person(full_club.PEOPLE['Severin'][0], here=True)}


@pytest.mark.parametrize('who', OUTSIDERS)
def test_nobody_else_gets_the_clubs_things(club, who):
    wrong = []
    for (method, rule), (kind, said) in club.table.items():
        if kind == BOT:
            continue
        before = kept()
        r = ask(method, rule, said, OUTSIDERS[who])
        text = r.get_data(as_text=True)
        if told(text):
            wrong.append((method, rule, r.status_code, 'told', told(text), text[:200]))
        if kind == PEOPLE and not said.get('quiet') and r.status_code not in (403, 404):
            wrong.append((method, rule, r.status_code, 'not refused', text[:200]))
        if kind == PEOPLE and (different := changed(before)):
            wrong.append((method, rule, r.status_code, 'changed', different[:4]))
        if kind in (CITY, ANYONE) and r.status_code not in (200, 404):
            wrong.append((method, rule, r.status_code, 'refused', text[:200]))
    assert not wrong, '\n'.join(map(str, wrong))


def test_a_request_with_nobody_in_it_is_refused(club):
    """Leaving the asker out isn't a way in: the bot's own work says `public=1`."""
    wrong = []
    for (method, rule), (kind, said) in club.table.items():
        if kind in (BOT, ANYONE) or rule.endswith(('/clubs', '/news')):          # (those two are empty then)
            continue
        r = ask(method, rule, said, {'group_id': 1, 'guild_id': str(GUILD)})
        if r.status_code not in (400, 403) or told(r.get_data(as_text=True)):
            wrong.append((method, rule, r.status_code, r.get_data(as_text=True)[:200]))
    assert not wrong, '\n'.join(map(str, wrong))


def test_the_clubs_own_get_them(club):
    """The same requests, from a member: so the ones refused above were real."""
    wrong = []
    for (method, rule), (kind, said) in club.table.items():
        if kind == BOT:
            continue
        r = ask(method, rule, said, person(club.d[said.get('as', 'Wilhelmina')], here=True))
        if r.status_code not in ((404,) if said.get('gone') else (said['answer'],) if 'answer' in said else (200, 201, 400, 404, 409) if kind == OWN else (200, 201)):
            wrong.append((method, rule, r.status_code, r.get_data(as_text=True)[:200]))
    assert not wrong, '\n'.join(map(str, wrong))


GOING = ('going', 'going_more', 'attendees', 'attendees_more', 'maybe', 'maybes', 'maybes_more', 'maybe_more', 'interest', 'wanted', 'watchers', 'message_count', 'reactions')


def plans_in(answer, at=''):
    """Where an answer counts or names who's going (or wants to, or has said something)."""
    if isinstance(answer, list):
        return [x for n, a in enumerate(answer) for x in plans_in(a, f'{at}[{n}]')]
    if not isinstance(answer, dict):
        return []
    return [f'{at}.{k}={v}' for k, v in answer.items() if k in GOING and (any(v.values()) if isinstance(v, dict) else v)] + \
        [x for k, v in answer.items() if k not in GOING for x in plans_in(v, f'{at}.{k}')]


def test_whats_playing_says_nothing_of_the_clubs_plans(club):
    """Anybody may ask what's on in the club's city. Who's going, and how many, is for its own people."""
    seen, wrong = 0, []
    for (method, rule), (kind, said) in club.table.items():
        if kind not in (CITY, ANYONE, OWN) or rule.endswith('/rsvp/unsay'):
            continue
        seen += bool(plans_in(ask(method, rule, said, person(club.d['Wilhelmina'], here=True)).json))
        for who, them in OUTSIDERS.items():
            found = plans_in(ask(method, rule, said, them).json)
            wrong += [(who, method, rule, found[:3])] if found else []
    assert not wrong, '\n'.join(map(str, wrong))
    assert seen >= 4, 'the club has plans to leave out'


def test_the_bots_own_requests_say_so(club):
    """A card in the club's channel, with nobody asking: `public=1` gets it. Only where a post is made of it, never a change."""
    public = {rule for (method, rule), (kind, said) in club.table.items() if kind == PEOPLE and method == 'GET' and not said.get('gone')
              and ask(method, rule, said, {'group_id': 1, 'public': '1'}).status_code == 200}
    assert {r.removeprefix('/api/internal/') for r in public} == {
        'club', 'leaderboard', 'film-ranks', 'recap', 'keys', 'digest', 'cards/<what>', 'polls', 'polls/<int:poll_id>/card', 'bingo/card', 'quotes', 'quotes/<int:quote_id>',
        'challenges/<int:challenge_id>/card', 'tournaments/<int:tournament_id>/card', 'roasts/<rid>'}
    before = kept()
    for (method, rule), (kind, said) in club.table.items():
        if kind in (PEOPLE, OWN) and method != 'GET' and not rule.endswith('/news'):              # (nobody has none to put away)
            assert ask(method, rule, said, {'group_id': 1, 'public': '1', 'guild_id': str(GUILD)}).status_code in (400, 403, 404), rule
    assert not changed(before)


def test_somebody_new_in_the_server_is_set_up_by_their_first_press(club):
    """In the club's server with no account: as before, using the bot there makes one."""
    for rule in ('/api/internal/club', '/api/internal/leaderboard', '/api/internal/clubs/mine'):
        assert ask('GET', rule, {}, person(NEWCOMER, here=True)).status_code == 200                    # looking doesn't need one
    assert ask('GET', '/api/internal/profile', W, person(NEWCOMER, here=True)).status_code == 200
    assert ask('POST', '/api/internal/rsvp', {'showtime_id': club.show, 'status': 'going'}, person(NEWCOMER, here=True)).status_code == 200
    assert ask('GET', '/api/internal/club', {}, person(NEWCOMER)).status_code == 200                   # and by DM from then on


def test_somebody_in_the_server_may_look_from_a_dm(club):
    """The bot's list of who's there says so, whether or not they've used it."""
    r = client().post('/api/internal/discord/members', headers=H, json={'joined': [str(NEWCOMER)], 'guild_id': str(GUILD)})
    assert r.status_code == 200, r.get_data(as_text=True)
    assert ask('GET', '/api/internal/leaderboard', {}, person(NEWCOMER)).status_code == 200


def test_a_viewer_looks_and_changes_nothing(club):
    them = person(club.d['Ingrith'])
    for rule, said in (('/api/internal/club', {}), ('/api/internal/profile', W), ('/api/internal/history', W), ('/api/internal/polls', {})):
        assert ask('GET', rule, said, them).status_code == 200, rule
    before = kept()
    assert ask('POST', '/api/internal/rsvp', {'showtime_id': club.show, 'status': 'going'}, them).status_code == 403
    assert not changed(before)


# What a read-only member may change that's the club's: what the site lets them do too (kernels.toss, the roast on Challenges),
# the day's puzzle (anybody may play that, and it pays them nothing), turning the bot's AI off for a while (anybody who's tired of it), their own stubs, and what they type in a showing's thread (Discord says who may, and it's on the site as they said it).
A_VIEWER_MAY = {'puzzle', 'bot-chat', 'discussion/messages', 'kernels/toss', 'challenges/scout/<int:user_id>/roast', 'stubs/name', 'stubs/fix', 'stubs/tap', 'stubs/message'}


@pytest.mark.parametrize('here', [False, True])
def test_a_viewer_changes_only_what_the_site_lets_them(club, here):
    them, wrong = person(club.d['Ingrith'], here=here), []
    for (method, rule), (kind, said) in club.table.items():
        if kind != PEOPLE or method == 'GET':
            continue
        before = kept()
        r = ask(method, rule, said, them)
        if (different := changed(before)) and rule.removeprefix('/api/internal/') not in A_VIEWER_MAY:
            wrong.append((method, rule, r.status_code, different[:4]))
    assert not wrong, '\n'.join(map(str, wrong))


def test_a_viewer_only_looks_at_the_quotes(club):
    """They aren't offered a change either; one they added as a member they may still take off."""
    from app import app, db, Quote
    quotes, me = '/api/internal/quotes', person(club.d['Ingrith'])
    one = f'{quotes}/<int:quote_id>'
    for method, rule in (('POST', quotes), ('PUT', one)):
        r = ask(method, rule, club.table[method, rule][1], me)
        assert (r.status_code, r.json['code']) == (403, 'read_only')
    asks = {'quote_id': club.quote}
    assert {k: ask('GET', one, asks, me).json[k] for k in ('may_fix', 'may_remove')} == {'may_fix': False, 'may_remove': False}
    assert ask('GET', '/api/internal/clubs/mine', {}, me).json == {'ok': True, 'writes': False, 'unsigned': False}
    for who in (person(club.d['Thaddeus']), person(NEWCOMER, here=True)):
        assert ask('GET', one, asks, who).json['may_fix']
        assert ask('GET', '/api/internal/clubs/mine', {}, who).json['writes']
    with app.app_context():
        db.session.get(Quote, club.quote).added_by = club.u['Ingrith']
        db.session.commit()
    assert ask('GET', one, asks, me).json['may_remove'] and ask('DELETE', one, asks, me).status_code == 200


ELSEWHERE = {'a server with no club': str(full_club.OTHER_GUILD), "another club's server": '4141', 'no server': None}


@pytest.mark.parametrize('where', ELSEWHERE)
def test_only_the_clubs_own_server_counts_as_being_there(club, where):
    """`create` says they're pressing it in the club's server. The server it names has to be that one."""
    from app import app, db, DiscordServer, User
    with app.app_context():
        db.session.add(DiscordServer(guild_id='4141', group_id=club.other))
        db.session.commit()
    wrong = []
    for (method, rule), (kind, said) in club.table.items():
        if kind == BOT:
            continue
        before = kept()
        r = ask(method, rule, said, person(STRANGER, create='1', guild_id=ELSEWHERE[where]))
        if (words := told(r.get_data(as_text=True))) or (kind == PEOPLE and not said.get('quiet') and r.status_code not in (403, 404)):
            wrong.append((method, rule, r.status_code, words))
        wrong += [(method, rule, 'changed', c) for c in changed(before)[:3]]
    assert not wrong, '\n'.join(map(str, wrong))
    with app.app_context():
        assert not User.query.filter_by(discord_user_id=str(STRANGER)).count()
    assert ask('GET', '/api/internal/profile', W, person(STRANGER, here=True)).status_code == 200              # in its own, they're set up as ever


@pytest.mark.parametrize('what, whom', [('challenges', 'opponents'), ('tournaments', 'players')])
def test_naming_somebody_lets_them_in_only_from_the_clubs_server(club, what, whom):
    """Somebody new who's challenged gets their account, picked in the server. A number sent from anywhere else gets nobody in."""
    from app import app, User
    def asked(**where):
        said = {'action': 'create', 'kind': 'higher_lower', 'format': 'round_robin', 'stake': 0, 'visibility': 'club',
                'deadline': 'tonight', 'announce': 'none', whom: [{'discord_user_id': str(d), 'discord_name': 'New'} for d in (NEWCOMER, club.d['Thaddeus'], club.d['Benedek'])]}
        r = ask('POST', f'/api/internal/{what}', {}, {**person(club.d['Wilhelmina'], **where), **said})
        with app.app_context():
            return r.status_code, User.query.filter_by(discord_user_id=str(NEWCOMER)).count()
    assert asked() == asked(create='1', guild_id='4141') == (400, 0)
    status, made = asked(here=True)
    assert status in (200, 201) and made == 1


def test_the_home_clubs_server_is_known_from_its_first_use(club):
    """Before the bot has said which server is the home club's, the first press there does. Another club's server never does."""
    from app import app, db, DiscordServer
    with app.app_context():
        DiscordServer.query.delete()
        db.session.add(DiscordServer(guild_id='4141', group_id=club.other))
        db.session.commit()
    assert ask('GET', '/api/internal/profile', {}, person(STRANGER, create='1', guild_id='4141')).status_code == 404
    assert ask('GET', '/api/internal/profile', {}, person(NEWCOMER, here=True)).status_code == 200
    with app.app_context():
        assert {s.guild_id: s.group_id for s in DiscordServer.query} == {'4141': club.other, str(GUILD): 1}
    assert ask('GET', '/api/internal/profile', {}, person(STRANGER, create='1', guild_id=str(full_club.OTHER_GUILD))).status_code == 404


@pytest.mark.parametrize('club_id', [None, 0, 'x', 98765])
def test_a_post_for_no_club_is_refused(club, club_id):
    """`public=1` makes a post for a club's channel, so it says which club: never the home club for want of one."""
    wrong = []
    for (method, rule), (kind, said) in club.table.items():
        if method != 'GET' or kind == BOT:
            continue
        r = ask(method, rule, said, {'group_id': club_id, 'public': '1'})
        fine = r.status_code in (400, 403, 404) or kind in (CITY, ANYONE) or rule.endswith(('/quotes', '/clubs', '/news'))        # (the classics, and nobody's)
        if not fine or told(r.get_data(as_text=True)):
            wrong.append((rule, r.status_code, r.get_data(as_text=True)[:160]))
    assert not wrong, '\n'.join(map(str, wrong))


def test_a_site_only_member_sees_their_club_from_a_dm(club):
    """An active member who's left the server is still one of the club's people."""
    from app import app, db, DiscordServerMember
    with app.app_context():
        DiscordServerMember.query.filter_by(discord_user_id=str(club.d['Thaddeus'])).delete()
        db.session.commit()
    assert ask('GET', '/api/internal/club', {}, person(club.d['Thaddeus'])).status_code == 200


def test_no_club_named_is_no_way_in(club):
    """A server with no club sends none: films and the bot's own words still work, and nothing breaks."""
    wrong = []
    for (method, rule), (kind, said) in club.table.items():
        if kind == BOT:
            continue
        for who in (STRANGER, club.d['Quillon'], club.d['Remigius']):
            r = ask(method, rule, said, person(who, group_id=None))
            if r.status_code >= 500 or told(r.get_data(as_text=True)) or (kind == ANYONE and r.status_code not in (200, 404)):
                wrong.append((who, method, rule, r.status_code, r.get_data(as_text=True)[:160]))
    assert not wrong, '\n'.join(map(str, wrong))
