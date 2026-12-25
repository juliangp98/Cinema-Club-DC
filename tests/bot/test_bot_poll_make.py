"""New poll, in /play: an AI draft only its organizer sees, what's picked in the form, Create now (once),
telling the channel, organizers only."""
import asyncio
import json

import pytest

from discord_phone import Phone, Room
from helpers import FakeInteraction, all_linked_present, patch_bot_api, press, setup_db

DRAFT = {'title': 'Spookiest picks', 'poll_type': 'standard', 'scoring_mode': 'ranked',
         'categories': [{'title': 'Scariest', 'options': ['Hausu', 'Suspiria', 'The Thing']}], 'notes': ''}
ORGA, MEMB = 6201, 6202


@pytest.fixture
def bot():
    """An organizer (Discord 6201) and a member (6202); the AI drafts DRAFT."""
    import ai
    from app import app, db, User, GroupMembership
    from fake_groq import Fake
    from features import posting
    setup_db()
    with app.app_context():
        for did, name, role in ((ORGA, 'Orga', 'organizer'), (MEMB, 'Memb', 'member')):
            u = User(discord_user_id=str(did), name=name, is_active=True)
            db.session.add(u)
            db.session.flush()
            db.session.add(GroupMembership(user_id=u.id, group_id=1, status='active', role=role))
        db.session.commit()
    ai._client = Fake(['qwen/qwen3-32b'])
    ai._client.reply = lambda m, msgs, kw: 'ok' if msgs[-1]['content'].endswith('weekend?') else json.dumps(DRAFT)
    b = patch_bot_api()
    asyncio.run(posting.load_kinds())
    all_linked_present()
    return b


@pytest.fixture
def orga(bot):
    return Phone('Orga', uid=ORGA, channel=Room())


def drafted(who, **typed):
    return who.open('play').press('Polls').press('New poll').press('Describe it').fill(**{'q': 'spookiest Halloween movies', **typed})


def made():
    from app import app, Poll
    with app.app_context():
        return [(p.id, p.status, p.scoring_mode, p.poll_type, p.reveal, p.live_discord, json.loads(p.rules_json or '{}')) for p in
                Poll.query.filter_by(title='Spookiest picks')]


def poll_posts():
    from app import app, DiscordPost
    with app.app_context():
        return [(p.status, p.channel_id) for p in DiscordPost.query.filter_by(kind='poll')]


def test_the_draft_is_only_yours_until_you_create_it(orga):
    drafted(orga)
    assert orga.menu.private and orga.embed.title == 'Draft: Spookiest picks' and not orga.channel.up and not made()
    assert orga.embed.fields[0].name == 'Scariest' and 'Hausu' in orga.embed.fields[0].value
    assert orga.labels[:3] == ['Create now', 'Wrong picks: cost nothing', 'Tell the channel: yes'] and 'Open in editor' in orga.labels and not any('Post' in x for x in orga.labels)
    editor = next(i for i in orga.menu.items if getattr(i, 'label', None) == 'Open in editor')
    assert f"next=/polls/new%3Fdraft%3D{orga.at.split('d=')[1].split('&')[0]}#" in editor.url                 # (and it signs them in on the way)


def test_create_now_opens_it_once_and_tells_this_channel(bot, orga):
    drafted(orga)
    draft = orga.at
    orga.press('Create now')
    assert orga.words == "It's open, and the channel knows." and orga.embed.title == 'Spookiest picks' and orga.at.startswith('poll?')
    [post] = orga.channel.up
    assert post.labels == ['Vote'] and post.said['embed'].title == 'Spookiest picks'
    assert [p[1:4] for p in made()] == [('open', 'ranked', 'standard')] and poll_posts() == [('posted', str(orga.channel.id))]
    assert 'See the post' in orga.labels and 'Post it here' not in orga.labels                              # it's up already
    assert orga.press('Back').at == 'poll-new'                                                               # not the draft: that's this poll now
    again = Phone('Orga', uid=ORGA, channel=orga.channel).open('draft', d=draft.split('d=')[1].split('&')[0])      # Back to the draft
    assert again.words == "That one's made." and again.at.startswith('poll?')
    it = press(bot.DraftCreateButton, f"polldraft:create:{draft.split('d=')[1].split('&')[0]}", FakeInteraction(ORGA, 'Orga'))
    assert it.last[1] == "That one's made already, so here it is." and len(made()) == 1 and len(orga.channel.up) == 1


def test_create_now_pressed_twice_at_once_makes_one(bot, orga):
    from concurrent.futures import ThreadPoolExecutor
    from app import app
    from helpers import H
    drafted(orga)
    did = orga.at.split('d=')[1].split('&')[0]
    go = lambda _: app.test_client().post(f'/api/internal/poll-drafts/{did}/create', headers=H,
                                          json={'discord_user_id': str(ORGA), 'discord_username': 'Orga', 'group_id': 1, 'announce': 'none'}).status_code
    with ThreadPoolExecutor(4) as pool:
        assert sorted(pool.map(go, range(4))) == [201, 409, 409, 409]
    assert len(made()) == 1


def test_the_channel_isnt_told_when_its_switched_off(orga):
    drafted(orga).press('Tell the channel: yes')
    orga.press('Create now')
    assert orga.words == "It's open. It isn't in the channel yet." and not orga.channel.up and not poll_posts() and len(made()) == 1
    assert 'Post it here' in orga.labels                                                    # they can still put it there


def test_the_form_wins_over_the_ai(orga):
    """Confidence (basic), live answers, wrong picks losing points: the draft says so, and the poll keeps it."""
    drafted(orga, s='tiers', a='feed')
    assert 'Hunch (1 🍿), Likely (2) or a Lock (4)' in orga.text and 'Answers show as you set them, and each is posted under it.' in orga.text
    assert 'A wrong pick costs nothing.' in orga.text
    orga.press('Wrong picks: cost nothing')
    assert 'A wrong pick costs what you called it for' in orga.text and 'Wrong picks: cost kernels' in orga.labels
    orga.press('Create now')
    assert made()[0][1:] == ('open', 'tiers', 'prediction', 'live', 'feed', {'points': [1, 2, 4], 'locks': 5, 'wrong': True})


def test_answers_wait_for_the_end_unless_its_live(orga):
    drafted(orga, s='single').press('Create now')
    assert made()[0][4] == 'final'


def test_live_answers_can_do_both_or_just_the_post(orga):
    for a in ('post', 'both'):
        drafted(orga, s='single', a=a).press('Create now')
        assert made()[-1][4:6] == ('live', a)


def test_awards_ballots_fill_the_form_in(orga):
    orga.open('polls').press('New poll')
    names = [o[0] for o in orga.options('An awards ballot')]
    assert names[0].startswith('Golden Globes 20') and names[1] == f'{names[0]} with TV'
    orga.pick('An awards ballot', names[1])
    box = next(b for b in (getattr(x, 'component', x) for x in orga.form.walk_children()) if getattr(b, 'custom_id', None) == 'q')
    assert box.default.startswith('Golden Globes 20') and box.default.endswith(' with TV')
    assert f'You asked for: {names[1]}' in orga.fill(s='tiers').words                       # (what fills in the nominees is switched off here)


def test_members_dont_make_polls(bot):
    memb = Phone('Memb', uid=MEMB).open('polls')
    assert 'New poll' not in memb.labels and 'organizers and admins' in memb.open('poll-new').text
    assert 'organizers and admins' in memb.open('draft', d=1).text.lower() or 'draft is gone' in memb.text


def test_somebody_elses_draft_stays_theirs(bot, orga):
    """A member with its number gets nothing of it."""
    drafted(orga)
    memb = Phone('Memb', uid=MEMB).open('draft', d=orga.at.split('d=')[1].split('&')[0])
    assert 'Spookiest' not in memb.text and 'Hausu' not in memb.text
    it = press(bot.DraftCreateButton, f"polldraft:create:{orga.at.split('d=')[1].split('&')[0]}", FakeInteraction(MEMB, 'Memb'))
    assert 'Spookiest' not in str(it.sent) and not made()


def test_when_it_cant_be_drafted_you_keep_what_you_asked_for(bot, orga):
    import ai
    ai._client.reply = lambda m, msgs, kw: 'ok' if msgs[-1]['content'].endswith('weekend?') else 'not a poll'
    drafted(orga)
    assert orga.at == 'poll-new' and 'You asked for: spookiest Halloween movies' in orga.words and not made()


def test_create_now_when_the_site_is_down(bot, orga, site_down):
    drafted(orga)
    site_down(bot, '/poll-drafts/')
    assert orga.press('Create now').words == bot.UNREACHABLE_MSG and not made()


def test_a_draft_gets_as_long_as_the_ai_can_take(bot, orga, monkeypatch):
    """The site gives a slow model 40 seconds, then tries another: the bot waits for that."""
    waits, real = [], bot.api.post

    async def post(path, payload=None, timeout=20):
        waits.append((path, timeout))
        return await real(path, payload)
    monkeypatch.setattr(bot.api, 'post', post)
    drafted(orga)
    assert dict(waits)['/api/internal/polls/draft'] >= 80


def test_a_live_polls_answers_go_where_the_poll_did(orga):
    """Made in a channel that isn't the club's: each answer is queued for that one, under the poll."""
    from app import app, DiscordPost
    orga.channel.id = 4321
    drafted(orga, s='single', a='both').press('Create now')
    orga.press('Answers').pick('The answer', 'Suspiria')
    with app.app_context():
        [call] = DiscordPost.query.filter_by(kind='poll_call').all()
        [post] = DiscordPost.query.filter_by(kind='poll').all()
        assert call.channel_id == post.channel_id == '4321' and post.message_id
