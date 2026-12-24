"""Polls in Discord, from /play: the list, your ballot (single picks, how sure you are, ranked, closing while
it's open), posting an open poll, marking the answers and finalizing, the poll posts in the channel, and the
buttons on messages from before the menus."""
import asyncio
import json
import types

import pytest

from discord_phone import Phone, Room
from helpers import FakeInteraction, all_linked_present, patch_bot_api, press, setup_db

VEE, WES, LONE = 9101, 9102, 9109


@pytest.fixture
def polls():
    """Vee and Wes in the server's club (Lone only elsewhere). Open polls:
    Quick picks (single, 3 categories), Oscar stakes (confidence, one category
    with 30 nominees), Top 3 of the year (ranked); Last year is scored (Vee
    picked wrong)."""
    from app import app, db, User, GroupMembership, Poll, PollCategory, PollOption, PollVote, Group
    setup_db()
    with app.app_context():
        Poll.query.filter_by(group_id=1).delete()                                    # a clean slate in the server's club
        db.session.commit()
        for did, name in (('9101', 'Vee'), ('9102', 'Wes')):
            u = User(discord_user_id=did, name=name, is_active=True)
            db.session.add(u)
            db.session.flush()
            db.session.add(GroupMembership(user_id=u.id, group_id=1, status='active'))
        lone = User(discord_user_id='9109', name='Lone', is_active=True)
        other = Group(name='Elsewhere', slug='elsewhere-9', is_public=False)
        db.session.add_all([lone, other])
        db.session.flush()
        db.session.add(GroupMembership(user_id=lone.id, group_id=other.id, status='active'))
        creator = User.query.filter_by(discord_user_id='9101').first()

        def poll(title, mode, cats, status='open'):
            p = Poll(group_id=1, created_by=creator.id, title=title, scoring_mode=mode, status=status)
            db.session.add(p)
            db.session.flush()
            for i, (ct, opts) in enumerate(cats):
                c = PollCategory(poll_id=p.id, title=ct, sort_order=i)
                db.session.add(c)
                db.session.flush()
                for j, t in enumerate(opts):
                    db.session.add(PollOption(category_id=c.id, text=t, sort_order=j))
            db.session.flush()
            return p
        poll('Quick picks', 'single', [('Best Picture', ['SIRÂT', 'HAMNET', 'SINNERS']), ('Best Score', ['A', 'B']), ('Best Short', ['X', 'Y'])])
        poll('Oscar stakes', 'confidence', [('Best Actress', ['Rose', 'Jessie']), ('Everything', [f'Nominee {n}' for n in range(1, 31)])])
        poll('Top 3 of the year', 'ranked', [('Films', ['One', 'Two', 'Three', 'Four'])])
        done = poll('Last year', 'single', [('Best Picture', ['Anora', 'Brutalist'])], status='scored')
        cat = done.categories[0]
        cat.correct_option_id = cat.options[0].id
        db.session.add(PollVote(category_id=cat.id, user_id=creator.id, option_id=cat.options[1].id))
        db.session.commit()
        pid = {p.title: p.id for p in Poll.query.filter_by(group_id=1)}
    return types.SimpleNamespace(bot=patch_bot_api(), pid=pid, state={})


@pytest.fixture
def club(polls):
    """Vee (who made them), Wes, and an organizer, in one channel."""
    from app import app, db, GroupMembership, User
    from features import posting
    asyncio.run(posting.load_kinds())
    room = Room()
    polls.room = room
    polls.vee, polls.wes, polls.org = (Phone(n, uid=u, channel=room) for n, u in (('Vee', VEE), ('Wes', WES), ('Orla', 9103)))
    polls.org.open('play')
    with app.app_context():
        GroupMembership.query.filter_by(user_id=User.query.filter_by(discord_user_id='9103').one().id).one().role = 'organizer'
        db.session.commit()
    all_linked_present()
    return polls


def ballot(phone, w, title):
    """Their ballot, the way they'd get to it."""
    return phone.open('play').press('Polls').pick('Which poll', w.pid[title])


def poll(w, title, **changes):
    from app import app, db, Poll
    with app.app_context():
        p = db.session.get(Poll, w.pid[title])
        for k, v in changes.items():
            setattr(p, k, v)
        db.session.commit()
        return {c.title: ({o.text: o.id for o in c.options}, c.correct_option_id) for c in p.categories}


def votes(w, uid, title):
    """{question: [(nominee, how sure, which choice)]}."""
    from app import app, db, Poll, PollVote, User
    with app.app_context():
        me = User.query.filter_by(discord_user_id=str(uid)).one().id
        return {c.title: [(v.option.text, v.confidence, v.rank) for v in PollVote.query.filter_by(user_id=me, category_id=c.id).order_by(PollVote.rank)]
                for c in db.session.get(Poll, w.pid[title]).categories}


# ── the list ──

def test_the_list_has_whats_open_then_what_closed(club):
    vee = club.vee.open('play')
    assert 'Vote: Quick picks' in vee.labels
    vee.press('Polls')
    assert [o[0] for o in vee.options('Which poll')][-1] == 'Last year' and len(vee.options('Which poll')) == 4
    assert "**Quick picks**: open, you haven't voted." in vee.text and '**Last year**: finalized.' in vee.text
    assert {'Vote: Quick picks', 'Vote: Oscar stakes', 'Vote: Top 3 of the year'} <= set(vee.labels) and 'New poll' not in vee.labels
    assert vee.press('Vote: Quick picks').at == f"ballot?p={club.pid['Quick picks']}"
    vee.pick('Pick a nominee', 'HAMNET').press('Back')
    assert "**Quick picks**: open, you've answered 1 of 3." in vee.text and 'Vote: Quick picks' not in vee.labels
    assert 'New poll' in club.org.open('polls').labels


def test_a_poll_closed_long_ago_is_off_it(club):
    from datetime import datetime, timedelta
    old = datetime.utcnow() - timedelta(days=61)
    poll(club, 'Last year', scored_at=old, closed_at=old, created_at=old)
    assert '**Last year**' not in club.vee.open('polls').text


# ── single picks ──

def test_a_pick_saves_and_moves_on(club):
    vee = ballot(club.vee, club, 'Quick picks')
    assert vee.menu.private and '### Best Picture' in vee.text and "1 of 3. You've answered 0." in vee.text and 'No pick yet.' in vee.text
    assert 'You see how everyone voted once you pick.' in vee.text and [o[0] for o in vee.options('Pick a nominee')] == ['SIRÂT', 'HAMNET', 'SINNERS']
    assert vee.labels[:5] == ['[Pick a nominee]', '[Go to a question]', 'Previous', 'Next', 'Next unanswered']
    vee.pick('Pick a nominee', 'HAMNET')
    assert vee.words == 'Saved: **HAMNET** for Best Picture.' and '### Best Score' in vee.text and "2 of 3. You've answered 1." in vee.text
    vee.pick('Pick a nominee', 'A').pick('Pick a nominee', 'Y')
    assert "That's all 3. You can change any of them until voting closes." in vee.words and 'Next unanswered' not in vee.labels
    assert votes(club, VEE, 'Quick picks') == {'Best Picture': [('HAMNET', 1, None)], 'Best Score': [('A', 1, None)], 'Best Short': [('Y', 1, None)]}
    vee.pick('Go to a question', '1')
    assert 'How everyone voted, 1 ballot:\nHAMNET, your pick: 100%' in vee.text
    assert vee.press('Clear pick').words == 'Pick cleared.' and 'No pick yet.' in vee.text and "You've answered 2." in vee.text
    assert votes(club, VEE, 'Quick picks')['Best Picture'] == []


def test_each_member_has_their_own_ballot(club):
    ballot(club.vee, club, 'Quick picks').pick('Pick a nominee', 'HAMNET')
    wes = ballot(club.wes, club, 'Quick picks')
    assert "You've answered 0." in wes.text and 'How everyone voted' not in wes.text and 'HAMNET' not in wes.text   # no split before they pick
    assert ballot(club.vee, club, 'Quick picks').words == 'Picking up where you left off.' and '### Best Score' in club.vee.text


def test_a_ballot_can_never_be_posted(club):
    from features import menu
    for name in ('ballot', 'answers', 'draft', 'poll-new'):
        assert not menu._places[name].kind and menu._places[name].card is None, name
    vee = ballot(club.vee, club, 'Quick picks').pick('Pick a nominee', 'HAMNET')
    assert not any('Post' in x for x in vee.labels) and not club.room.up


# ── how sure you are ──

def test_a_confidence_ballot(club):
    vee = ballot(club.vee, club, 'Oscar stakes')
    assert '[How sure are you?]' not in vee.labels                                          # the stake waits for a pick
    vee.pick('Pick a nominee', 'Rose')
    assert vee.words == 'Saved. How sure are you?' and '### Best Actress' in vee.text
    vee.pick('How sure are you?', '8')
    assert 'Your pick: **Rose**, 8 🍿' in vee.text
    assert vee.pick('Pick a nominee', 'Jessie').words == 'Changed, and as sure as you were.' and 'Your pick: **Jessie**, 8 🍿' in vee.text


def test_long_questions_have_pages(club):
    vee = ballot(club.vee, club, 'Oscar stakes').press('Next')
    assert len(vee.options('Pick a nominee (1 of 2)')) == 25
    vee.press('Nominees 26 to 30')
    assert [o[0] for o in vee.options('Pick a nominee (2 of 2)')] == [f'Nominee {n}' for n in range(26, 31)]
    vee.pick('Pick a nominee', 'Nominee 28')
    assert 'Your pick: **Nominee 28**, 1 🍿' in vee.text and '[Pick a nominee (2 of 2)]' in vee.labels        # still on that page
    assert 'Nominees 1 to 25' in vee.labels


@pytest.fixture
def tiers(club):
    """Globes: two questions with pictures (and a line under each name), one Lock each."""
    from app import app, db, Poll, PollCategory, PollOption
    with app.app_context():
        p = Poll(group_id=1, created_by=Poll.query.filter_by(group_id=1).first().created_by, title='Globes', poll_type='prediction', scoring_mode='tiers',
                 status='open', rules_json=json.dumps({'points': [1, 2, 4], 'locks': 1, 'wrong': False}))
        db.session.add(p)
        db.session.flush()
        for i, title in enumerate(('Best Actress', 'Best Director')):
            c = PollCategory(poll_id=p.id, title=title, sort_order=i)
            db.session.add(c)
            db.session.flush()
            for j, (name, film) in enumerate((('Rose Byrne', 'If I Had Legs'), ('Jessie Buckley', 'Hamnet'))):
                extra = {'kind': 'person', 'photo_url': f'https://image.tmdb.org/t/p/w185/{i}{j}.jpg', 'detail': film}
                db.session.add(PollOption(category_id=c.id, text=name, sort_order=j, extra_data=json.dumps(extra)))
        db.session.commit()
        club.pid['Globes'] = p.id
    return club


def test_a_hunch_likely_lock_ballot(tiers):
    vee = ballot(tiers.vee, tiers, 'Globes')
    assert '`2` Jessie Buckley (Hamnet)' in vee.text and '1 Lock left.' in vee.text
    assert vee.embed.image.url.startswith(f'{tiers.bot.embeds.SITE_URL}/api/poll-sheets/q') and vee.options('Pick a nominee')[1][0] == '2. Jessie Buckley'
    with pytest.raises(AssertionError, match='greyed out'):                                 # a pick first
        vee.press('Hunch, 1 🍿')
    assert vee.pick('Pick a nominee', '2. Jessie Buckley').words == 'Saved. How sure are you?'
    vee.press('Lock, 4 🍿 (1 left)')
    assert vee.words == '**Jessie Buckley** is a Lock for Best Actress.' and '### Best Director' in vee.text and '0 Locks left.' in vee.text
    vee.pick('Pick a nominee', '1. Rose Byrne')
    with pytest.raises(AssertionError, match='greyed out'):
        vee.press('Lock, 4 🍿 (0 left)')
    vee.press('Likely, 2 🍿')
    assert "That's all 2." in vee.words and 'Your pick: **Rose Byrne**, Likely (2 🍿)' in vee.text
    vee.press('Clear pick')
    assert 'No pick yet.' in vee.text and vee.press('Previous').embed and 'Your pick: **Jessie Buckley**, Lock (4 🍿)' in vee.text


def test_one_lock_too_many_says_so(tiers):
    """A Lock pressed on an old copy of the ballot: the site says no, and why."""
    ballot(tiers.vee, tiers, 'Globes').pick('Pick a nominee', '2. Jessie Buckley').press('Lock, 4 🍿 (1 left)').pick('Pick a nominee', '1. Rose Byrne')
    it = press(tiers.bot.VoteButton, f"vote:b:tier:{tiers.pid['Globes']}:1:3:0", FakeInteraction(VEE, 'Vee'))
    assert it.last[1] == "That's more than your 1 Lock. Change one to Likely first." and votes(tiers, VEE, 'Globes')['Best Director'] == [('Rose Byrne', 1, None)]


# ── ranked ──

def test_a_ranked_ballot(club):
    vee = ballot(club.vee, club, 'Top 3 of the year')
    assert vee.labels[:3] == ['[1st choice]', '[2nd choice]', '[3rd choice]'] and [o[0] for o in vee.options('1st')] == ['No one', 'One', 'Two', 'Three', 'Four']
    vee.pick('1st choice', 'One').pick('2nd choice', 'Two')
    assert 'Your picks: 1. **One**, 2. **Two**' in vee.text
    vee.pick('2nd choice', 'One')
    assert 'Your picks: 2. **One**' in vee.text and votes(club, VEE, 'Top 3 of the year') == {'Films': [('One', 1, 2)]}      # moved, not twice
    assert 'No pick yet.' in vee.pick('2nd choice', '-').text


def test_a_ranked_ballot_with_several_questions_still_moves_on(club):
    """Three choices and the questions take every row, so there's one Next beside Back."""
    from app import app, db, PollCategory, PollOption
    with app.app_context():
        c = PollCategory(poll_id=club.pid['Top 3 of the year'], title='Shorts', sort_order=1)
        db.session.add(c)
        db.session.flush()
        db.session.add_all([PollOption(category_id=c.id, text=f'Short {n}', sort_order=n) for n in range(30)])
        db.session.commit()
    vee = ballot(club.vee, club, 'Top 3 of the year')
    assert vee.labels == ['[1st choice]', '[2nd choice]', '[3rd choice]', '[Go to a question]', 'Next', 'Answers', 'About this poll', 'Back', 'Home']
    vee.press('Next')
    assert '### Shorts' in vee.text and vee.labels[4:] == ['Next', 'Nominees 25 to 30', 'Answers', 'Back', 'Home']
    assert vee.press('Nominees 25 to 30').pick('1st choice (2 of 2)', 'Short 29') and 'Your picks: 1. **Short 29**' in vee.text


# ── results, closing, access ──

def test_a_finalized_poll_shows_results(club):
    vee = ballot(club.vee, club, 'Last year')
    assert 'Finalized.' in vee.text and '**Anora**, the answer: 0%' in vee.text and 'Brutalist, your pick: 100%' in vee.text
    assert 'You earned no 🍿 here.' in vee.text and 'Your score: 0 🍿, 0 of 1 right, #1 of 1.' in vee.text and '[Pick a nominee]' not in vee.labels


def test_voting_closed_while_the_ballot_was_open(club):
    vee = ballot(club.vee, club, 'Quick picks')
    poll(club, 'Quick picks', status='closed')
    vee.pick('Pick a nominee', 'HAMNET')
    assert vee.words == 'Voting just closed. What you picked before that stands.' and '[Pick a nominee]' not in vee.labels
    assert votes(club, VEE, 'Quick picks')['Best Picture'] == []


def test_who_may_vote(club):
    lone = Phone('Lone', uid=LONE, guild_id=None).open('ballot', p=club.pid['Oscar stakes'])
    from features import shared
    assert lone.text == shared.NO_CLUB_MSG
    from app import app, User
    with app.app_context():
        User.query.filter_by(discord_user_id='5555').delete()
    assert Phone('new', uid=5555, guild_id=None).open('ballot', p=club.pid['Oscar stakes']).text == shared.NO_CLUB_MSG
    assert club.vee.open('ballot', p=99999).text == 'That poll was deleted.'


# ── #movies posts ──

def test_poll_announcements_show_the_deadline_and_live_standings(polls):
    """The #movies announcement (the shared-posts queue renders it): the
    deadline in each reader's own time, and a live poll's standings as
    answers come in — names only, never a ping."""
    from datetime import datetime, timezone
    p = {'poll_id': 7, 'title': 'Oscar stakes', 'status': 'open', 'scoring_mode': 'confidence', 'reveal': 'live',
         'categories': 24, 'creator': 'Vee', 'closes_at': '2027-03-15T00:00:00+00:00'}
    e = polls.bot.embeds.poll_post_embed(p)
    ts = int(datetime(2027, 3, 15, tzinfo=timezone.utc).timestamp())
    assert f'<t:{ts}:f>' in e.description and 'Answers show as they come in.' in e.description and not e.fields
    e = polls.bot.embeds.poll_post_embed({**p, 'decided': 8, 'live_top': [{'name': 'Ben', 'kernels': 21, 'correct': 6},
                                                                         {'name': None, 'kernels': 14, 'correct': 5}]})
    assert e.fields[0].name == 'Live standings, 8 of 24 decided'
    assert e.fields[0].value == '**Ben** 21 🍿, a member on the site 14 🍿' and '<@' not in e.fields[0].value
    closed = polls.bot.embeds.poll_post_embed({**p, 'status': 'closed', 'decided': 8, 'live_top': []})
    assert closed.description == 'Voting is closed. Answers are coming in.'


def test_an_answer_as_its_called(polls):
    """Each call: the winner with its picture, who got it, who missed. Members
    who aren't on Discord are counted, not named; standings only when sent."""
    call = polls.bot.embeds.poll_call_embed
    p = {'poll_id': 7, 'title': 'Globes', 'question': 'Best Actress', 'answer': 'Jessie Buckley', 'detail': 'Hamnet',
         'picture': 'https://image.tmdb.org/t/p/h632/j.jpg', 'changed': False, 'decided': 3, 'of': 15, 'top': [],
         'right': [{'name': 'Ben', 'kernels': 4}, {'name': 'Ana', 'kernels': 2}, {'name': None, 'kernels': 1}],
         'missed': [{'name': 'Cy', 'kernels': 0}]}
    e = call(p)
    assert e.title == 'Best Actress: Jessie Buckley' and e.image.url == p['picture'] and not e.fields
    assert e.description == 'Hamnet\n**Ben** +4, **Ana** +2 and 1 more called it.\nMissed: **Cy**'
    e = call({**p, 'changed': True, 'detail': None, 'picture': None, 'right': [], 'missed': [{'name': 'Cy', 'kernels': -4}, {'name': None, 'kernels': 0}],
              'decided': 15, 'top': [{'name': 'Ben', 'kernels': 31, 'correct': 9}, {'name': None, 'kernels': 12, 'correct': 5}]})
    assert e.title.endswith('(corrected)') and e.description == 'Nobody had that one.\nMissed: **Cy** -4 and 1 more' and not e.image.url
    assert e.fields[0].name == 'Final standings' and e.fields[0].value == '**Ben** 31 🍿, a member on the site 12 🍿'


def test_results_list_the_winners_with_their_pictures(polls):
    p = {'poll_id': 7, 'title': 'Globes', 'top': [{'name': 'Ben', 'kernels': 31, 'correct': 9}], 'voters': 3, 'categories': 2, 'group_id': 1,
         'scoring_mode': 'tiers', 'sheet': '/api/poll-sheets/w7-a-b.jpg',
         'winners': [{'question': f'Award {i}', 'answer': 'X' * 150} for i in range(30)]}
    e = polls.bot.embeds.poll_results_embed(p)
    assert e.image.url.endswith(p['sheet']) and '**Award 0:** XXX' in e.description and 'more on the site' in e.description
    assert len(e.description) <= 4096


# ── posting an open poll ──

def test_posting_one_poll_or_all_the_open_ones(club):
    from app import app, db, User, set_share_pref
    wes = ballot(club.wes, club, 'Oscar stakes').press('About this poll')
    assert wes.embed.title == 'Oscar stakes' and 'from Vee' in wes.text and 'Post it here' in wes.labels
    wes.press('Post it here')
    [post] = club.room.up
    assert post.said['embed'].title == 'Oscar stakes' and post.labels == ['Vote'] and not post.private
    assert club.vee.press('Vote', on=post).menu.private and '### Best Actress' in club.vee.text      # anyone's own ballot, only they see it
    with app.app_context():
        set_share_pref(User.query.filter_by(discord_user_id=str(VEE)).one(), 'poll', 'never')
        db.session.commit()
    wes.open('play').press('Polls').press('Post it here')
    every = club.room.up[-1]
    assert every.said['embed'].title == 'Open polls' and '3 questions' in every.text and 'Vee' not in every.text
    assert sorted(every.labels) == ['Vote: Oscar stakes', 'Vote: Quick picks', 'Vote: Top 3 of the year']
    ballot(club.wes, club, 'Quick picks').press('About this poll').press('Post it here')
    assert 'Vee' not in club.room.up[-1].text                                               # they never share theirs, so somebody else's post doesn't name them


def test_only_an_open_one_can_be_posted(club):
    for title in ('Quick picks', 'Oscar stakes', 'Top 3 of the year'):
        poll(club, title, status='closed')
    assert 'Post it here' not in club.wes.open('play').press('Polls').labels
    assert 'Post it here' not in club.wes.open('polls').pick('Which poll', club.pid['Quick picks']).labels


# ── running one ──

def test_a_live_polls_answers_show_and_lock_in_the_ballot(club):
    """As soon as Best Picture's answer is set it shows, with Vee's miss and kernels, and takes no more picks; the others stay open."""
    poll(club, 'Quick picks', reveal='live')
    ballot(club.vee, club, 'Quick picks').pick('Pick a nominee', 'HAMNET')
    ballot(club.org, club, 'Quick picks').press('Answers').pick('The answer', 'SIRÂT')
    assert club.org.words == 'Set. Members see it now, and it goes up under the poll in Discord.' and '### Best Score' in club.org.text
    vee = ballot(club.vee, club, 'Quick picks').press('Previous')
    assert 'Its answer is in, so picks are locked.' in vee.text and '**SIRÂT**, the answer: 0%' in vee.text and 'HAMNET, your pick: 100%' in vee.text
    assert 'You earned no 🍿 here.' in vee.text and 'with 1 of 3 answers in' in vee.text and '[Pick a nominee]' not in vee.labels and 'Clear pick' not in vee.labels
    assert '### Best Score' in vee.press('Next unanswered').text


def test_whoever_runs_a_poll_marks_its_answers_here(club):
    """Vee made it, so Vee runs it: the answers with how many picked each, on to the next without one, finalizing. Wes only votes."""
    ballot(club.wes, club, 'Quick picks').pick('Pick a nominee', 'SIRÂT')
    assert 'Answers' not in club.wes.labels and 'whoever made the poll' in club.wes.open('answers', p=club.pid['Quick picks']).text
    vee = ballot(club.vee, club, 'Quick picks').press('Answers')
    assert vee.embed.title == 'Answers: Quick picks' and '1 of 3. Voting is open, 0 answers set.' in vee.text and 'SIRÂT: 1 pick' in vee.text
    assert 'Close voting' in vee.labels and not any('Finalize' in x for x in vee.labels)
    vee.pick('The answer', 'SIRÂT')
    assert vee.words == 'Set. Members see it when you finalize.' and '2 of 3. Voting is open, 1 answer set.' in vee.text
    vee.press('Previous')
    assert '**SIRÂT**, the answer: 1 pick' in vee.text
    assert vee.pick('The answer', '-').words == 'Cleared.' and '0 answers set' in vee.text
    vee.pick('The answer', 'SIRÂT')
    assert vee.press('Close voting').words == 'Voting is closed.' and vee.press('Reopen voting').words == 'Voting is open again.'
    vee.press('Finalize')
    assert vee.words == "Finalized: the kernels are in everyone's totals." and 'Finalized' in vee.text and "It's finalized, so a change counts right away." in vee.text and 'Finalize again' in vee.labels and not club.room.up
    assert poll(club, 'Quick picks')['Best Picture'][1] == poll(club, 'Quick picks')['Best Picture'][0]['SIRÂT']
    kernels = lambda: ballot(club.wes, club, 'Quick picks').text.split('Your score: ')[1].split(',')[0]
    assert kernels() == '1 🍿'
    vee.press('Previous').pick('The answer', 'HAMNET')                                       # a correction afterwards
    assert vee.words == 'Set. Everyone sees it, and their kernels follow.' and kernels() == '0 🍿'


def test_finalizing_can_post_the_results_where_its_pressed(club):
    vee = ballot(club.vee, club, 'Quick picks').press('Answers').pick('The answer', 'SIRÂT').press('Finalize and post the results')
    assert vee.words == "Finalized: the kernels are in everyone's totals. The results are in the channel."
    [post] = club.room.up
    assert post.said['embed'].title == 'Results: Quick picks'
    from app import app, DiscordPost
    with app.app_context():
        assert DiscordPost.query.filter_by(kind='poll_results').one().channel_id == str(club.room.id)


# ── before the menus ──

def test_buttons_on_messages_already_up_still_work(club):
    """A post's Vote, every part of an old ballot, and the old way of marking answers."""
    from features import front_desk
    bot, q, sure, top = club.bot, *(club.pid[t] for t in ('Quick picks', 'Oscar stakes', 'Top 3 of the year'))
    said = lambda it: (it.last[1] or '', it.last[2]['embed'].description)
    me = lambda: FakeInteraction(VEE, 'Vee')
    names = {t: poll(club, t) for t in ('Quick picks', 'Oscar stakes', 'Top 3 of the year')}
    of = lambda t, question, name: str(names[t][question][0][name])
    assert '### Best Picture' in said(press(bot.VoteButton, f'vote:b:open:{q}:0:0:0', me()))[1]
    assert '**Quick picks**: open' in said(press(front_desk.DeskButton, 'desk:polls', me()))[1]                # an old Home's Polls
    assert said(press(bot.VoteSelect, f'vote:s:pick:{q}:0:0:0', me(), values=[of('Quick picks', 'Best Picture', 'HAMNET')]))[0].startswith('Saved: **HAMNET**')
    assert '### Best Short' in said(press(bot.VoteSelect, f'vote:s:jump:{q}:0:0:0', me(), values=['2']))[1]
    assert '### Best Score' in said(press(bot.VoteButton, f'vote:b:nav:{q}:1:1:0', me()))[1]
    assert said(press(bot.VoteButton, f'vote:b:clear:{q}:0:0:0', me()))[0] == 'Pick cleared.'
    press(bot.VoteSelect, f'vote:s:pick:{sure}:0:0:0', me(), values=[of('Oscar stakes', 'Best Actress', 'Rose')])
    assert '**Rose**, 9 🍿' in said(press(bot.VoteSelect, f'vote:s:conf:{sure}:0:0:0', me(), values=['9']))[1]
    assert '### Everything' in said(press(bot.VoteButton, f'vote:b:page:{sure}:1:0:1', me()))[1]
    assert '2. **Two**' in said(press(bot.VoteSelect, f'vote:s:rank:{top}:0:2:0', me(), values=[of('Top 3 of the year', 'Films', 'Two')]))[1]
    assert 'No pick yet.' in said(press(bot.VoteSelect, f'vote:s:rank:{top}:0:2:0', me(), values=['0']))[1]
    assert 'Voting is open' in said(press(bot.RunButton, f'pollrun:open:{q}:0', me()))[1] and '2 of 3' in said(press(bot.RunButton, f'pollrun:nav:{q}:1', me()))[1]
    assert said(press(bot.AnswerSelect, f'pollans:{q}:0', me(), values=[of('Quick picks', 'Best Picture', 'SIRÂT')]))[0].startswith('Set.')
    assert said(press(bot.AnswerSelect, f'pollans:{q}:0', me(), values=['0']))[0] == 'Cleared.'
    press(bot.AnswerSelect, f'pollans:{q}:0', me(), values=[of('Quick picks', 'Best Picture', 'SIRÂT')])
    for act, words in (('close', 'Voting is closed.'), ('reopen', 'Voting is open again.'), ('finalize', 'Finalized:'), ('post', 'Finalized:')):
        assert said(press(bot.RunButton, f'pollrun:{act}:{q}:0', me()))[0].startswith(words), act
