"""Everything the bot has to press, for the tests that go everywhere in the made-up club (full_club.py): each place in
the menus with what a press on it says, each other button and list, and each typed command; and phones to press them on
that keep all they're shown (`Watched`). A new screen, button or command goes in here (test_bot_strangers.py says so)."""
import asyncio
import inspect
import json
from types import SimpleNamespace as NS

import discord

import full_club
from discord_phone import Phone, Post, Room
from full_club import GUILD
from helpers import patch_bot_api


def open_club(monkeypatch):
    """The made-up club, the bot, and an AI that says one thing and keeps what it's told: `ids` as in full_club.build()."""
    from features import posting, shared
    ids = full_club.build()
    ids.bot, ids.asked_ai = patch_bot_api(), []

    async def chat(messages, **_):
        ids.asked_ai.append(messages)
        return 'Popcorn first.'
    monkeypatch.setattr(ids.bot.llm, 'chat', chat)
    shared._servers[900].update(channel_id=901, city='dc')
    monkeypatch.setattr(ids.bot.client._connection, 'user', NS(id=4242))
    asyncio.run(posting.load_kinds())
    return ids


def said(i):
    """{place: what a press on it says}. Only what a place needs: one that takes nothing isn't here, and
    `None` is one whose answers can all be left out. The people in it are the club's, by both their numbers."""
    w, t = str(i.d['Wilhelmina']), str(i.d['Thaddeus'])
    poll, vote = dict(p=i.poll), dict(p=i.poll, n=0)
    return {
        'poll': poll, 'ballot': vote, 'answers': vote, 'poll-run': {**vote, 'a': 'close'}, 'poll-mark': {**vote, 'o': i.option},
        'vote': {**vote, 'o': i.option}, 'vote-sure': {**vote, 'k': 2}, 'vote-rank': {**vote, 'r': 1, 'o': i.option}, 'vote-clear': vote,
        'poll-make': None, 'draft': dict(d=i.draft), 'draft-wrong': dict(d=i.draft, w='1'), 'draft-make': dict(d=i.draft),
        'setup': None, 'setup-code': None, 'connect': dict(code='NOTACODE'),
        'cup-new': dict(w=w), 'cup-more': dict(w=w), 'cup-amount': None, 'cup-times': None, 'cup-games': None, 'cup-make': dict(i='abc'),
        'cups': None, 'cup': dict(c=i.cup), 'cup-do': dict(c=i.cup, a='accept'), 'cup-back': dict(c=i.cup, u=i.u['Thaddeus']),
        'cup-bet': dict(c=i.cup, u=i.u['Thaddeus'], n=1),
        'on': dict(g='1'), 'on-dates': None, 'found': None, 'look': None, 'name': None, 'named': dict(q='the big evening'), 'alert': dict(q='noir'),
        'foryou': None, 'spin': None, 'theatres': None, 'theatre': dict(p='afi'), 'film': dict(f=i.film), 'film-dates': dict(f=i.film),
        'want': dict(f=i.film), 'show': dict(s=i.show), 'go': dict(s=i.show), 'unsay': dict(s=i.show), 'ask': dict(s=i.show), 'talk': dict(s=i.show),
        'pz': None, 'pz-go': dict(c='start'), 'pz-say': None, 'pz-over': dict(r='none-of-mine'), 'pz-ask': dict(p='hers-marquee', n='1', g='ma'), 'answer-say': dict(i=i.answer), 'pz-said': dict(a='The Big Evening'), 'pz-put': dict(a='The Big Evening', x='0'),
        'asked': dict(q=i.question), 'trivia-say': dict(q=i.question, c=0), 'trivia-more': None, 'quiz': dict(g='higher_lower'),
        'quiz-go': dict(g='higher_lower'), 'suggest': None, 'suggest-one': None, 'quiz-say': dict(r=i.round, t=1, c='a'), 'over': dict(r=i.round),
        'quiz-not': dict(r=i.round), 'bingo': dict(u=i.u['Wilhelmina']), 'bingo-post': dict(a='1'),
        'rotate': dict(k='order'), 'hush': dict(how='off'),
        'closest': dict(r=i.closest), 'closest-say': dict(r=i.closest), 'closest-off': dict(r=i.closest), 'closest-new': None, 'closest-go': dict(i='abc'),
        'new': dict(w=w), 'new-amount': None, 'new-more': None, 'new-send': dict(i='abc'), 'challenges': None, 'challenge': dict(c=i.challenge),
        'chal-asked': dict(c=i.challenge), 'chal-do': dict(c=i.challenge, a='accept'), 'chal-games': dict(c=i.challenge, n=3),
        'chal-play': dict(c=i.challenge), 'chal-say': dict(c=i.challenge, t=1, a='a'), 'chal-back': dict(c=i.challenge, u=i.u['Wilhelmina']),
        'chal-bet': dict(c=i.challenge, u=i.u['Wilhelmina'], n=1), 'roast-me': dict(u=i.u['Wilhelmina']), 'roast': dict(k=i.roast),
        'al-digest': dict(v='all'), 'al-yes': dict(k='dm', more='digest'), 'dm-stop': dict(k='showings'), 'dms': dict(k='showings'), 'priv-one': dict(k='rsvp-never'), 'priv-out': dict(on='1'), 'zip-quiet': dict(off='1'), 'lb-connect': None, 'lb-mine': dict(a='1'), 'lb-save': None, 'lb-club': None, 'lb-fill': None, 'lb-whose': dict(n='nobodys_yet'), 'lb-is': dict(n='nobodys_yet'),
        'profile': dict(u=w), 'stubs': dict(u=w), 'went': dict(s=i.past), 'stats': dict(u=w), 'my-month': dict(u=w), 'month-to-post': dict(p='2026', u=w), 'their-month': dict(p='2026', u=w), 'stat': dict(n='nights:me:2026', u=w), 'stub': dict(i=f'f{i.stub}'),
        'fix-where': dict(i=f'f{i.stub}', w='home'), 'fix-format': dict(i=f'f{i.stub}'), 'fix-day': dict(i=f'f{i.stub}'), 'fix-film': dict(i=f'f{i.stub}'),
        'watchlist': dict(u=w), 'bio': None, 'code': None, 'whose-code': dict(c='NOTACODE'), 'use-code': dict(c='NOTACODE'), 'person': dict(u=w), 'their-stubs': dict(u=w), 'their-stats': dict(u=w),
        'their-stat': dict(n='nights:me:2026', u=w), 'their-list': dict(u=w), 'compare': dict(u=w, a=t), 'edit': dict(u=w), 'give': dict(u=w, s=i.past),
        'toss': dict(u=w, s=i.past),
        'join-ask': dict(i=i.request), 'join-say': dict(i=i.request, a='in'),
        'leaderboard': None, 'film-ranks': dict(n='1'), 'month': None, 'club-stat': dict(n='nights:club:2026'), 'post-mode': dict(k='films', v='me'), 'puzzle-say': dict(p=1, ok='1'),
        'puzzle-out': dict(p=1), 'al-stop': dict(x=i.search),
        'quotes': dict(i=i.quote), 'quote': dict(i=i.quote), 'quote-find': None, 'quotes-found': dict(q='quotemark'), 'quote-add': None,
        'quote-fix': dict(i=i.quote), 'quote-off': dict(i=i.quote), 'quote-gone': dict(i=i.quote), 'ai-set': dict(slot='chat', model='x'),
    }


def buttons(i):
    """{one of the bot's other buttons and lists: the ids to press}: on posts and private messages from before there were menus."""
    u, d = i.u, i.d
    return {
        'FindPickSelect': [f'find:pick|{i.film}', f'find:pick:dc|{i.film}'], 'FindAlertButton': ['find:alert'], 'SpinButton': ['sur:tonight::', 'sur:month:afi:1:dc'],
        'WatchlistButton': [f'film:{a}:{i.film}' for a in ('add', 'remove')],
        'VoteButton': [f'vote:b:{a}:{i.poll}:0:{n}:0' for a in ('open', 'pick', 'nav', 'clear', 'page') for n in (0, i.option)],
        'VoteSelect': [f'vote:s:pick:{i.poll}:0:0:0|{i.option}', f'vote:s:rank:{i.poll}:0:1:0|{i.option}', f'vote:s:conf:{i.poll}:0:0:0|5'],
        'DraftCreateButton': [f'polldraft:create:{i.draft}'], 'AnswerSelect': [f'pollans:{i.poll}:0|{i.option}'],
        'RunButton': [f'pollrun:{a}:{i.poll}:0' for a in ('open', 'nav', 'close', 'reopen', 'finalize', 'post')],
        'TournamentButton': [f'tour:{a}:{i.cup}' for a in ('view', 'accept', 'decline', 'join', 'back', 'start', 'cancel')],
        'TournamentBackSelect': [f"tback:{i.cup}|{u['Thaddeus']}"], 'TournamentBet': [f"tbet:{i.cup}:{u['Thaddeus']}:1"],
        'DiscussButton': [f'disc:open:{i.show}'], 'ThreadRsvpButton': [f'disc:rsvp:{a}:{i.show}' for a in ('going', 'maybe')],
        'DeskButton': [f'desk:{a}' for a in ('tonight', 'foryou', 'watchlist', 'stubs', 'letterboxd', 'board', 'map', 'play', 'polls')],
        'TriviaMoreButton': ['trivia:more', 'trivia:more:easy'], 'TriviaButton': [f'trivia:{i.question}:0', f'trivia:{i.question}:1o'],
        'QuizButton': ['quiz:start:higher_lower', f'quiz:ans:{i.round}:t1:a'], 'PlayButton': [f'play:{a}' for a in ('trivia', 'bingo', 'kernels')],
        'GameReviewButton': [f'game:{a}:1' for a in ('post', 'skip', 'another', 'reshuffle', 'unskip')],
        'ChallengeButton': [f'chal:{a}:{c}' for c in (i.challenge, i.private)
                            for a in ('view', 'accept', 'decline', 'join', 'play', 'back', 'rematch', 'double', 'end', 'cancel')],
        'ChallengeAnswer': [f'chans:{i.challenge}:0:t1:a'], 'ChallengeBackSelect': [f"chback:{i.challenge}|{u['Wilhelmina']}"],
        'ChallengeBet': [f"chbet:{i.challenge}:{u['Wilhelmina']}:1"], 'ChallengeGamesSelect': [f'chgames:{i.challenge}:1|3'],
        'ScoutButton': [f"scout:{a}:{u['Wilhelmina']}" for a in ('roast', 'again')] + [f"scout:challenge:{u['Wilhelmina']}:higher_lower:1"],
        'AttendanceButton': [f'att:{a}:{i.past}' for a in ('went', 'missed')],
        'MenuPost': ['mp:', 'mp:1'], 'MenuTakeDown': ['mx::901:5', 'mx:1:901:5'], 'MenuBack': ['mb::', 'mb:1:club|members', f"mb:1:their-list?u={d['Wilhelmina']}"],
        'MenuHome': ['mh:1:club'],
        'MenuPeople': [f"mu:1:{at}|{d['Wilhelmina']}" for at in ('person', 'cup-who', 'new-who', 'compare', 'give', 'their-list')],
        'MenuPick': [f'ms:1:{at}' for at in (f'film?f=~|{i.film}', f'poll?p=~|{i.poll}', 'leaderboard?by=~|kernels', f'challenge?c=~|{i.challenge}', 'bot-posts|tonight')],
        'MenuButton': [],                                                             # each place above, one by one
    }


def places(i):
    """Every address a menu's button can hold, filled in."""
    from features import menu
    args = said(i)
    return {name: menu.to(name, **{k: v for k, v in (args.get(name) or {}).items()}) for name in menu._places}


def commands(i):
    """Every typed command, with what may be typed after it."""
    from features import shared
    tree = {c.name: c for c in shared.client.tree.get_commands(type=discord.AppCommandType.chat_input)}
    choice = lambda v: NS(value=v, name=v)
    options = {'films': [{}, {'film': 'THE BIG EVENING'}, {'theatre': 'afi'}, {'when': 'week'}], 'profile': [{}, {'member': member(i.d['Wilhelmina'], 'Wilhelmina')}],
               'play': [{}, {'game': 'higher_lower'}], 'club': [{}, {'show': choice('channel')}], 'leaderboard': [{}, {'show': choice('channel')}],
               'help': [{}], 'setup': [{}, {'code': 'NOTACODE'}], 'cinemabot': [{}], 'quiet': [{}, {'how_long': choice('off')}]}
    assert set(tree) == set(options)
    for name, takes in options.items():
        known = set(inspect.signature(tree[name].callback).parameters)
        for args in takes:
            assert set(args) <= known, (name, known)
            yield tree[name], args


def member(uid, name):
    return NS(id=uid, name=name.lower(), display_name='A name', mention=f'<@{uid}>', bot=False, display_avatar=NS(url='https://cdn.test/a.png'))


# ─── Phones ───────────────────────────────────────────────────────────────────

class Watched(Phone):
    """A phone that keeps everything it was ever shown, forms and pictures too."""
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.shown = []

    def _interaction(self, on=None):
        it = super()._interaction(on)
        modal, edit, change = it.response.send_modal, it.edit_original_response, it.response.edit_message

        async def send_modal(made):
            self.shown.append(json.dumps(made.to_dict(), ensure_ascii=False))
            await modal(made)

        async def edited(**kw):
            await edit(**kw)
            self._keep(**kw)

        async def changed_to(**kw):
            await change(**kw)
            self._keep(**kw)
        it.response.send_modal, it.edit_original_response, it.response.edit_message = send_modal, edited, changed_to
        return it

    def _keep(self, content=None, embed=None, view=None, attachments=(), files=(), **_):
        self.shown.append(json.dumps([content, embed and embed.to_dict(), view and view.to_components(), len(attachments or files)], ensure_ascii=False))

    async def _new(self, *a, **k):
        post = await super()._new(*a, **k)
        self._keep(**post.said)
        return post

    def tap(self, custom_id, on=None):
        """Press what has this id, as Discord would: `id|picked` for a list."""
        custom_id, _, picked = custom_id.partition('|')
        before = len(self.log)
        self._dispatch(on or self.old(), NS(custom_id=custom_id, label='An old one', style=discord.ButtonStyle.secondary, placeholder='An old one', options=[]),
                       [picked] if picked else None)
        assert len(self.log) > before, f'no answer to {custom_id}'
        return self

    def old(self):
        """A menu of theirs from before: where it is, and the way back, on its own buttons."""
        return Before(self.channel, True, content='Your menu')


class Before(Post):
    components = [NS(children=[NS(custom_id=i, label='An old one', style=discord.ButtonStyle.secondary) for i in ('m:1:members', 'mb:1:club', 'mh:1:members')])]


def dm(uid):
    return Watched('whoever', uid=uid, guild_id=None, channel=Room(77, guild_id=None))


def in_server(uid, manages=False, guild=GUILD):
    return Watched('whoever', uid=uid, guild_id=guild, channel=Room(901, guild_id=guild), manages=manages)
