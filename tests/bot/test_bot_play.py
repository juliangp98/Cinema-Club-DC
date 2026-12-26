"""/play, as someone in Discord meets it: what's waiting on you, a way to every part of it,
the bingo card, and who to challenge. (The quiz games: test_bot_quizzes.py. Trivia: test_bot_trivia.py.)"""
import asyncio
from types import SimpleNamespace as NS

import pytest

from discord_phone import Phone
from helpers import FakeInteraction, all_linked_present, client, in_club, press

ANA, BO = 9801, 9802


@pytest.fixture
def club(bot):
    """Ana, Bo and Cy in the home club (Cy isn't in Discord), Adm its admin; an open poll. Every game's off but
    challenges, the puzzles and the two quiz games."""
    from app import app, db, Group, GroupMembership, Poll, PollCategory, PollOption, User
    from features import posting
    asyncio.run(posting.load_kinds())
    with app.app_context():
        Poll.query.filter_by(group_id=1).delete()
        db.session.get(Group, 1).puzzle_enabled = True
        people = {n: User(name=n, email=f'{n}@play.test', discord_user_id=u, is_active=True)
                  for n, u in (('Ana', str(ANA)), ('Bo', str(BO)), ('Cy', None), ('Adm', None))}
        db.session.add_all(people.values())
        db.session.flush()
        db.session.add_all([GroupMembership(user_id=u.id, group_id=1, status='active', role='admin' if n == 'Adm' else 'member')
                            for n, u in people.items()])
        p = Poll(group_id=1, created_by=people['Adm'].id, title='Best of fall', status='open')
        db.session.add(p)
        db.session.flush()
        c = PollCategory(poll_id=p.id, title='Pick')
        db.session.add(c)
        db.session.flush()
        db.session.add_all([PollOption(category_id=c.id, text='x'), PollOption(category_id=c.id, text='y')])
        db.session.commit()
        ids, slug, pid = {n: u.id for n, u in people.items()}, db.session.get(Group, 1).slug, p.id
    all_linked_present()

    def switch(**on):
        assert client(ids['Adm']).put(f'/api/groups/{slug}', json=on).status_code == 200
    return NS(bot=bot, ids=ids, poll=pid, switch=switch)


def phone(name='ana', uid=ANA, **kw):
    return Phone(name, uid=uid, **kw)


def typed(who, **options):
    from features import play
    return who.type(play.play, **options)


# ─── The start ────────────────────────────────────────────────────────────────

def test_the_start_says_whats_waiting_and_leads_everywhere(club):
    ana = typed(phone())
    assert ana.menu.private and ana.embed.title == 'Waiting on you'
    assert ana.embed.description.splitlines()[0] == 'Your ballot for **Best of fall**.' and 'You have 10 🍿' in ana.text
    assert ana.labels == ['Vote: Best of fall', 'Quiz games', 'Puzzles', 'Challenge someone', 'Challenges', 'Tournaments', 'Who to challenge', 'Closest', 'Polls', 'My kernels',
                          'Back', 'Home', 'Play on the site']
    club.switch(trivia_enabled=True, bingo_enabled=True)
    ana = typed(phone())
    assert "The question of the day. One try." in ana.text
    assert ana.labels[:5] == ["Today's question", 'Vote: Best of fall', 'Trivia', 'Bingo card', 'Quiz games']
    assert ana.press("Today's question").embed.title.startswith('Question of the day')
    assert ana.press('Back').press('Bingo card').embed.title.startswith('Bingo, ')


def test_read_only_people_can_look_and_nothing_waits_on_them(club):
    """No question to answer, no ballot to fill in, nobody to challenge: the ways to those aren't there, and it says why."""
    from app import app, db, GroupMembership
    from features import menu
    club.switch(trivia_enabled=True, trivia_anytime=True, quizzes={'emoji': True})
    typed(phone())                                                                    # (a member first: the question's made)
    with app.app_context():
        GroupMembership.query.filter_by(user_id=club.ids['Bo'], group_id=1).one().role = 'viewer'
        db.session.commit()
    bo = typed(phone('bo', BO))
    assert bo.embed.title == 'Play' and bo.embed.description.startswith("Nothing's waiting on you.")
    assert bo.words == menu.LOOK_ON and not any(says.startswith(('Vote', "Today's", 'Challenge ')) for says in bo.labels)
    assert bo.press('Trivia').embed.title.startswith('Question of the day') and bo.labels == ['Back', 'Home', 'Trivia on the site']
    bo.press('Back').press('Polls').pick('Which poll', str(club.poll))
    assert bo.at == f'ballot?p={club.poll}' and bo.press('About this poll').labels[0] == 'The questions'
    ballot = bo.press('The questions').embed.description
    assert 'How everyone voted, 0 ballots:' in ballot and 'x: 0%' in ballot and 'y: 0%' in ballot       # as on the site: it can't sway a vote
    assert 'pick' not in ballot and not {'Vote', 'Clear pick'} & set(bo.labels)
    summary = client(club.ids['Bo']).get('/api/play?group_id=1').json
    assert (summary['takes_part'], summary['todo'], summary['trivia']['to_answer'], len(summary['polls'])) == (False, 0, False, 1)
    with app.app_context():                                                           # a member again: it's all back, once that's been asked again
        GroupMembership.query.filter_by(user_id=club.ids['Bo'], group_id=1).one().role = 'member'
        db.session.commit()
    from features import shared
    shared._takes_part.clear()
    assert typed(phone('bo', BO)).labels[:2] == ["Today's question", 'Vote: Best of fall']


def test_a_challenge_and_a_tournament_waiting(club):
    from app import app, db, Group, User
    import challenges
    import tournaments
    with app.app_context():
        g, bo = db.session.get(Group, 1), db.session.get(User, club.ids['Bo'])
        ch, err = challenges.create(g, bo, {'kind': 'higher_lower', 'opponents': [club.ids['Ana']], 'deadline': 'tonight'})
        assert not err, err
        t, err = tournaments.create(g, bo, {'format': 'round_robin', 'kind': 'higher_lower', 'players': [club.ids['Ana'], club.ids['Cy']], 'deadline': 'tonight'})
        assert not err, err
        title = tournaments.as_dict(t, bo.id)['title']
    ana = typed(phone())
    assert '**Bo** challenged you to Higher or lower.' in ana.text and f'**Bo** invited you to a tournament: {title}.' in ana.text
    assert ana.labels[:3] == ["Bo's challenge", "Bo's tournament", 'Vote: Best of fall']


def test_nothing_waiting(club):
    from app import app, db, Poll
    with app.app_context():
        db.session.get(Poll, club.poll).status = 'closed'
        db.session.commit()
    club.switch(challenges_enabled=False, puzzle_enabled=False, quizzes={'who_said': False, 'higher_lower': False})
    ana = typed(phone())
    assert ana.embed.title == 'Play' and "There's no game on in this club to play. An organizer can turn some on: `/club`" in ana.text
    assert ana.labels == ['Polls', 'My kernels', 'Back', 'Home', 'Play on the site']               # nothing the club has off
    club.switch(quizzes={'who_said': True})
    ana = typed(phone())
    assert ana.embed.description.startswith("Nothing's waiting on you.") and 'Quiz games' in ana.labels


def test_home_opens_it(club):
    ana = phone().open('home').press('Games')
    assert ana.at == 'play' and 'Back' in ana.labels


def test_typing_a_game_goes_right_to_it(club):
    from features import play
    club.switch(trivia_enabled=True, bingo_enabled=True)
    in_club()
    on = asyncio.run(play.game_autocomplete(FakeInteraction(uid=ANA), ''))
    assert [c.value for c in on] == ['puzzle', 'deep_cuts', 'four_reels', 'run', 'grid', 'connect', 'marquee', 'timeline', 'trivia', 'bingo', 'higher_lower', 'who_said', 'closest']
    assert [c.name for c in asyncio.run(play.game_autocomplete(FakeInteraction(uid=ANA), 'low'))] == ['Higher or lower']
    assert typed(phone(), game='trivia').embed.title.startswith('Question of the day')
    assert typed(phone(), game='bingo').at.startswith('bingo?')
    assert typed(phone(), game='higher_lower').at == 'quiz?g=higher_lower'
    assert typed(phone(), game='grid').at == 'pz?g=gr' and typed(phone(), game="Today's puzzle").at.startswith('pz')
    assert 'said' in typed(phone(), game='who said').at                                    # typed, not picked
    ana = typed(phone(), game='still')
    assert ana.also[0].text == "That game isn't on in this club. There's Today's puzzle, Deep cuts, Four reels, Ten in a row, The grid, Connect two films, Marquee, Timeline, Trivia, Bingo card, Higher or lower, Who said it and Closest without going over."


def test_buttons_from_before_the_menus_still_work(club):
    """On messages already up: they open the menu on the right screen."""
    club.switch(trivia_enabled=True, bingo_enabled=True)
    for cid, title in (('play:trivia', 'Question of the day'), ('play:bingo', 'Bingo, '), ('play:kernels', 'Your kernels')):
        it = FakeInteraction(uid=ANA, name='ana')
        press(club.bot.PlayButton, cid, it)
        assert it.last[2]['embed'].title.startswith(title), cid


# ─── Bingo ────────────────────────────────────────────────────────────────────

def test_a_bingo_card_is_posted_without_whats_on_it(club):
    club.switch(bingo_enabled=True)
    ana = typed(phone(), game='bingo')
    assert ana.embed.footer.text.startswith('It fills in as you see films.') and not ana.channel.up       # only yours, at first
    ana.press('Post it here')
    [post] = ana.channel.up
    assert post.said['embed'].title.startswith("Ana's bingo card, ") and '0 of 8.' in post.text
    assert post.labels[0] == 'My card'
    bo = Phone('bo', uid=BO, channel=ana.channel)
    bo.press('My card', on=post)
    assert bo.menu.private and bo.at != ana.at and bo.embed.title.startswith('Bingo, ')     # Bo's own


def test_somebody_elses_card_is_never_shown_privately(club):
    from features import menu
    club.switch(bingo_enabled=True)
    ana = phone().open('bingo', u=str(BO))
    assert menu.read(ana.at)[1]['u'] == str(ANA)


# ─── Who to challenge ─────────────────────────────────────────────────────────

def test_who_to_challenge_and_a_roast_to_post(club):
    ana = typed(phone()).press('Who to challenge')
    assert ana.embed.title == 'Who to challenge' and any(x.startswith('Challenge Bo: ') for x in ana.labels)
    ana.press('Roast Bo')
    assert ana.embed.title == 'A roast of Bo' and not ana.channel.up and 'Another one' in ana.labels
    words = ana.embed.description
    ana.press('Post it here')
    [post] = ana.channel.up
    assert post.said['embed'].title == 'A roast of Bo, for Ana' and words in post.text and post.labels[0] == 'Who to challenge'
    for _ in range(2):
        ana.press('Another one')
    assert 'Another one' not in ana.labels                                                  # three a day


def test_a_roast_of_someone_who_isnt_named_here_stays_private(club):
    """Not in Discord, or Never to challenges: the channel can't be told. Someone who's turned roasts off has no button."""
    from app import app, db, User
    from sharing import set_share_pref
    ana = typed(phone()).press('Who to challenge').press('Roast Cy')
    assert ana.embed.title == 'A roast of Cy' and not any('Post' in x for x in ana.labels)
    with app.app_context():
        set_share_pref(db.session.get(User, club.ids['Bo']), 'challenge', 'never')
        db.session.commit()
    ana = typed(phone()).press('Who to challenge').press('Roast Bo')
    assert not any('Post' in x for x in ana.labels)
    at = ana.at
    for kind in ('rsvp', 'watchlist', 'milestones'):                  # a roast is made from these: one Never keeps it private
        with app.app_context():
            bo = db.session.get(User, club.ids['Bo'])
            bo.share_prefs = None
            db.session.commit()
            assert any('Post' in x for x in phone().open('roast', k=at.partition('=')[2]).labels)
            set_share_pref(bo, kind, 'never')
            db.session.commit()
        assert not any('Post' in x for x in phone().open('roast', k=at.partition('=')[2]).labels)
    with app.app_context():
        db.session.get(User, club.ids['Bo']).roastable = False
        db.session.commit()
    ana = typed(phone()).press('Who to challenge')
    assert 'Roast Bo' not in ana.labels
    assert 'That roast is gone' in phone().open('roast', k=at.partition('=')[2]).text         # nor the one from before


def test_a_roast_is_only_for_whoever_asked(club):
    ana = typed(phone()).press('Who to challenge').press('Roast Bo')
    bo = phone('bo', BO).open('roast', k=ana.at.partition('=')[2])
    assert 'That roast is gone' in bo.text


def test_the_old_roast_buttons(club):
    it = FakeInteraction(uid=ANA, name='ana')
    press(club.bot.ScoutButton, f"scout:roast:{club.ids['Bo']}", it)
    assert it.last[2]['embed'].title == 'A roast of Bo'


def test_challenging_from_there_fills_it_in_and_waits(club):
    """From a tap that used to send one: it says what it costs first now."""
    from app import app, Challenge
    ana = typed(phone()).press('Who to challenge')
    label = next(x for x in ana.labels if x.startswith('Challenge Bo: '))
    assert ana.press(label).embed.title == 'Challenge someone' and 'Against Bo.' in ana.text and label.split(': ')[1].split(',')[0] in ana.text
    it = FakeInteraction(uid=ANA, name='ana')
    press(club.bot.ScoutButton, f"scout:challenge:{club.ids['Bo']}:higher_lower:0", it)
    assert it.last[2]['embed'].title == 'Challenge someone' and 'Against Bo.' in it.last[2]['embed'].description
    with app.app_context():
        assert Challenge.query.count() == 0


# ─── The cards ────────────────────────────────────────────────────────────────

def test_a_finished_round_for_everyone():
    import play_embeds
    base = {'name': 'Ana', 'label': 'Higher or lower', 'kind': 'higher_lower', 'score': 9, 'new_best': True, 'run': True, 'mode_label': None, 'clues': None}
    said = lambda **kw: play_embeds.score_card({**base, **kw}).description
    assert said() == '**Ana** got nine in a row, a new best.'
    assert play_embeds.score_card({**base, 'mode_label': 'the 1980s'}).title == 'Higher or lower, the 1980s'
    assert said(score=0, new_best=False) == '**Ana** went out on the first one.'
    assert said(run=False, score=3, clues=1, label='Name the film') == '**Ana** got it with 1 clue.'
    assert said(run=False, score=1) == '**Ana** got one right.' and said(run=False, score=0) == '**Ana** missed one.'


def test_a_bingo_square_filled_at_home_says_so():
    import play_embeds
    sq = [{'key': k, 'label': k.title(), 'hint': 'any', 'done': False, 'by': None, 'home': None} for k in 'abcdefgh']
    sq.insert(4, {'key': 'free', 'label': 'Free', 'hint': '', 'done': True})
    sq[1].update(done=True, home={'title': 'OLD DOC', 'watched_on': '2026-10-05', 'link': ''})
    sq[2].update(done=True, by={'title': 'VERTIGO'})
    b = {'squares': sq, 'month_label': 'October 2026', 'full': False, 'line': False, 'filled': 2, 'kernels': 0, 'club': [],
         'rules': {'line': 5, 'full': 15, 'home': True, 'home_line': 3, 'home_full': 10}, 'sheet': '/api/poll-sheets/b1.jpg'}
    e = play_embeds.bingo_embed(b)
    assert e.image.url and '**B**: OLD DOC, at home' in e.description
    assert '**C**: VERTIGO' in e.description and 'A: any' in e.description and '(+3 and +10)' in e.footer.text
    post = play_embeds.bingo_card({'name': 'Ana', **b})
    assert 'Filled: B and C.' in post.description and 'VERTIGO' not in post.description
