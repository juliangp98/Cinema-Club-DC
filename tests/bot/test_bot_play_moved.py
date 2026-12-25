"""Nothing got lost when /play became a menu: every option /play's subcommands, /challenge, /tournament
and /poll had, and where somebody finds it now (by pressing their way there from /play)."""
import asyncio
import json
import re

import pytest

from discord_phone import Phone
from helpers import all_linked_present, client

ORLA, MEM = 9851, 9852

# What each took, as it was before they went (2026-12-23).
OLD = {
    'play today': [],
    'play solo': ['game', 'level', 'decade'],
    'play challenge start': ['game', 'opponent', 'opponent2', 'opponent3', 'seats', 'stake', 'closes', 'questions', 'games', 'scores', 'club', 'post'],
    'play challenge list': ['which'],
    'play challenge scout': [],
    'play tournament start': ['game', 'format', 'player2', 'player3', 'player4', 'player5', 'player6', 'player7', 'player8', 'seats', 'entry', 'closes',
                              'match_time', 'prizes', 'questions', 'games', 'scores', 'club', 'post'],
    'play tournament list': ['which'],
    'play kernels': [],
    'poll vote': ['poll', 'post'],
    'poll make': ['request', 'based_on', 'scoring', 'wrong_picks', 'answers', 'in_discord'],
    'poll answers': ['poll'],
}


@pytest.fixture
def orla(bot):
    """Orla, an organizer, in a club with every game on, a poll that's open and one that closed lately; two others to play."""
    import ai
    from app import app, db, Group, GroupMembership, Poll, PollCategory, PollOption, User
    from fake_groq import Fake
    from features import posting
    asyncio.run(posting.load_kinds())
    with app.app_context():
        Poll.query.filter_by(group_id=1).delete()
        people = [User(name=n, email=f'{n}@moved.test', discord_user_id=str(u), is_active=True) for n, u in (('Orla', ORLA), ('Mem', MEM), ('Kit', 9853))]
        adm = User(name='Adm', email='adm@moved.test', is_active=True)
        db.session.add_all([*people, adm])
        db.session.flush()
        db.session.add_all([GroupMembership(user_id=u.id, group_id=1, status='active', role=r) for u, r in zip([*people, adm], ('organizer', 'member', 'member', 'admin'))])
        for title, status in (('Open one', 'open'), ('Old one', 'closed')):
            p = Poll(group_id=1, created_by=people[0].id, title=title, status=status)
            db.session.add(p)
            db.session.flush()
            c = PollCategory(poll_id=p.id, title='Pick')
            db.session.add(c)
            db.session.flush()
            db.session.add_all([PollOption(category_id=c.id, text=t) for t in 'xy'])
        db.session.commit()
        slug, aid = db.session.get(Group, 1).slug, adm.id
    assert client(aid).put(f'/api/groups/{slug}', json={'trivia_enabled': True, 'trivia_anytime': True, 'bingo_enabled': True}).status_code == 200
    ai._client = Fake(['qwen/qwen3-32b'])
    ai._client.reply = lambda m, msgs, kw: 'ok' if msgs[-1]['content'].endswith('weekend?') else json.dumps(
        {'title': 'Spookiest', 'poll_type': 'standard', 'scoring_mode': 'single', 'categories': [{'title': 'Scariest', 'options': ['Hausu', 'Suspiria']}], 'notes': ''})
    all_linked_present()
    return Phone('Orla', uid=ORLA)


def fields(who):
    """What the form that's open asks: {its label: the choices}."""
    out = {}
    for box in who.form.walk_children():
        inner = getattr(box, 'component', None)
        if inner is not None:
            out[box.text] = [o.label for o in getattr(inner, 'options', [])]
    return out


def go(who, *steps):
    who.open('play')
    for step in steps:
        who.press(step)
    return who


def test_everything_the_old_commands_took_is_still_there(orla):
    """One stop at a time: what's on the screen, or in the form, that does what each option did."""
    found, has = {}, lambda who, *labels: all(any(x.startswith(f'[{w}') or x == w for x in who.labels) for w in labels)

    def at(command, **options):
        for name, there in options.items():
            assert there, f'/{command} {name}: not on {orla.at}, {orla.labels}'
            found.setdefault(command, set()).add(name)

    # The day's start, and playing by yourself
    go(orla)
    at('play today', _=orla.embed.title == 'Waiting on you' or orla.embed.title)
    at('play kernels', _=has(orla, 'My kernels'))
    at('play solo', game=has(orla, 'Trivia', 'Bingo card', 'Quiz games'))
    at('play challenge scout', _=has(orla, 'Who to challenge'))
    orla.press('Trivia')
    if today := next((x for x in ('A', 'Before') if x in orla.labels), None):                # today's question comes first
        orla.press(today)
    at('play solo', level=has(orla, 'Any level', 'Easy', 'Medium', 'Hard'))
    go(orla, 'Quiz games').press('Higher or lower')
    at('play solo', decade=any(re.fullmatch(r'The \d{4}s', x) for x in [*orla.labels, *(label for label, _ in orla.options('How to play'))]))

    # Challenges
    go(orla, 'Challenge someone')
    at('play challenge start', game=has(orla, 'Which game'), opponent=has(orla, 'Who, up to 3'), opponent2=has(orla, 'Who, up to 3'),
       opponent3=has(orla, 'Who, up to 3'), stake=has(orla, 'Kernels each'), closes=has(orla, 'Closes'), post=any(x.startswith('Tell the channel') for x in orla.labels))
    asks = fields(orla.press('More options'))
    at('play challenge start', seats='Open seats' in asks, questions='Questions' in asks, games='Games in a gauntlet' in asks, scores='Scores' in asks,
       club='Who can see it' in asks)
    go(orla, 'Challenges')
    at('play challenge list', which=has(orla, 'Yours', "The club's"))

    # Tournaments
    go(orla, 'Tournaments')
    at('play tournament list', which=has(orla, 'Yours', "The club's"))
    orla.press('Start a tournament')
    who_ = has(orla, 'Who, up to 15')
    at('play tournament start', game=has(orla, 'Which game'), format=has(orla, 'Which format'), entry=has(orla, 'Entry'),
       post=any(x.startswith('Tell the channel') for x in orla.labels), **{f'player{n}': who_ for n in range(2, 9)})
    asks = fields(orla.press('More options').press('Times and prizes'))
    at('play tournament start', closes='Entries close' in asks, match_time='Each match stays open' in asks, prizes='Prizes' in asks, seats='Open seats' in asks)
    orla.form = None
    asks = fields(orla.press('The games'))
    at('play tournament start', questions='Questions' in asks, games='Games in a gauntlet' in asks, scores='Scores' in asks, club='Who can see it' in asks)
    orla.form = None

    # Polls
    go(orla, 'Polls')
    polls = [o[0] for o in orla.options('Which poll')]
    at('poll vote', poll=polls == ['Open one', 'Old one'], post=has(orla, 'Post it here'))
    orla.pick('Which poll', 'Open one').press('Answers')
    at('poll answers', poll=orla.embed.title == 'Answers: Open one')
    go(orla, 'Polls', 'New poll')
    assert orla.options('An awards ballot')                                                 # what `request` suggested
    asks = fields(orla.press('Describe it'))
    at('poll make', request="What's it about?" in asks, based_on=len(asks['Which films']) == 2, scoring=len(asks['Scoring']) == 6,
       answers=len(asks['When answers show']) == 4, in_discord=[x for x in asks['When answers show'] if x.startswith('Live')] != [])
    orla.fill(q='spooky films', s='single')
    at('poll make', wrong_picks=has(orla, 'Wrong picks: cost nothing'))

    assert {c: sorted(o - {'_'}) for c, o in found.items()} == {c: sorted(o) for c, o in OLD.items()}


@pytest.mark.parametrize('old', [*OLD, 'challenge start', 'challenge list', 'tournament start', 'tournament list', 'poll list'])
def test_and_whoever_types_the_old_one_is_told_where(orla, old):
    """Discord can go on offering it for a while."""
    from features import commands
    assert not commands.exists(old)
    said = commands.moved(old)
    assert said.startswith(f"`/{' '.join(old.split()[:2])}") or said.startswith(f"`/{old.split()[0]}`") or old in said
    assert ('`/leaderboard`' if old == 'play kernels' else '`/play`') in said and "isn't a command" not in said
