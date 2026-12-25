"""Closest without going over in Discord (features/closest.py): starting one from /play, guessing in a pop-up, its one post
in the channel, and how it came out."""
import asyncio
import types
from datetime import datetime, timedelta

import pytest

from discord_phone import Phone, Room
from helpers import all_linked_present, items_of, known_films


@pytest.fixture
def club(bot):
    """Ana (501) and Bea in one channel, and films with money to guess about: Known 10 made $120M."""
    from features import posting
    asyncio.run(posting.load_kinds())
    known_films()
    room = Room()
    people = {n: Phone(n, uid=u, channel=room) for n, u in (('ana', 501), ('bea', 502))}
    for p in people.values():
        p.open('play')
    all_linked_present()
    return types.SimpleNamespace(bot=bot, room=room, **people)


def on():
    from app import app, Closest
    with app.app_context():
        c = Closest.query.filter_by(status='open').first()
        return c and (c.id, c.title)


def about(film):
    """As if that's the film they'd been dealt."""
    from app import app, db, Closest
    with app.app_context():
        c = Closest.query.filter_by(status='open').one()
        c.tmdb_id, c.title, c.year, c.made = 860000 + film, f'Known {film}', 1980 + film, 10**7 * (film + 2)
        db.session.commit()
        return c.id


labels = lambda view: [getattr(getattr(i, 'item', i), 'label', None) for i in items_of(view)]


def over(cid):
    from app import app, db, Closest
    import closest
    with app.app_context():
        db.session.get(Closest, cid).closes_at = datetime.utcnow() - timedelta(minutes=1)
        db.session.commit()
        closest.settle_due()


def test_starting_one(club):
    ana = club.ana.open('play').press('Closest')
    assert 'None is on.' in ana.text and ana.labels[0] == 'Start one'
    ana.press('Start one')
    first = ana.embed.description.split('\n')[0]
    assert ana.embed.title == 'Closest without going over' and first.startswith('What did **Known ') and 'Closes <t:' in ana.text and ana.embed.thumbnail.url
    assert ana.labels == ['[Closes]', 'Start it', 'Another film', 'Tell the channel: yes', 'Back', 'Home']
    ana.press('Another film')
    assert ana.embed.description.split('\n')[0] != first
    now = ana.embed.description.split('\n')[0]
    ana.pick('Closes', 'Closes in an hour').press('Tell the channel: yes')
    assert ana.embed.description.split('\n')[0] == now and 'Tell the channel: no' in ana.labels                            # the same film, whatever else is pressed
    at = ana.menu, next(i for i in ana.menu.items if getattr(getattr(i, 'item', i), 'label', None) == 'Start it')
    ana.press('Start it')
    assert ana.words == 'Started.' and ana.labels[:2] == ['Guess', 'Call it off'] and 'No guesses yet.' in ana.text and on()[1] in now
    ana._dispatch(*at)                                                                                                     # pressed twice
    assert ana.words == "There's one on already." and on()
    assert club.bea.open('closest-new').words == "There's one on already."
    ana.open('closest').press('Call it off')
    assert ana.words == 'Called off.' and on() is None and 'Start one' in ana.labels


def test_guessing_and_how_it_came_out(club):
    club.ana.open('closest-new').press('Tell the channel: yes').press('Start it')
    cid = about(10)
    bea = club.bea.open('play')
    assert 'What did **Known 10** make?' in bea.text
    bea.press('Closest: Known 10').press('Guess').fill(q='119 million')
    assert bea.words == 'You said $119M. Nobody sees it until it closes, and you can change it until then.' and 'You said **$119M**' in bea.text and 'One guess so far.' in bea.text
    bea.press('Change your guess').fill(q='loads')
    assert bea.words.startswith('Say it like $250 million') and '$119M' in bea.text
    assert 'Call it off' not in club.ana.open('closest').labels and '119' not in club.ana.text
    club.ana.press('Guess').fill(q='1.2 billion')
    assert 'Closest: Known 10' not in club.ana.open('play').labels
    over(cid)
    bea.open('closest')
    assert bea.embed.description.split('\n') == ['**Known 10** (1990) made **$120M** worldwide.', '**Bea** came closest, with $119M. +2 🍿', '', 'Ana, $1.2B, over']
    assert '/api/poll-sheets/l' in bea.embed.image.url and bea.labels[0] == 'Start another'


def test_its_post_in_the_channel(club):
    """One post: how many have guessed while it's on, and how it came out in the same place."""
    from app import app, db, Closest, DiscordPost
    import closest as rules
    from features import threads
    club.ana.open('closest-new').press('Start it')
    assert club.ana.words == 'Started, and the channel knows.'
    cid = about(10)
    club.bea.open('closest', r=str(cid)).press('Guess').fill(q='119')

    def post():
        with app.app_context():
            assert DiscordPost.query.filter_by(kind='closest', ref_id=cid).count() == 1
            now = rules.post_payload(db.session.get(Closest, cid))

        async def made():
            return threads.share_content('closest', now)
        return asyncio.run(made())
    words, embed, view = post()
    assert words is None and embed.description.startswith('Ana asks: What did **Known 10** (1990) make worldwide?') and 'One guess so far.' in embed.description and '119' not in embed.description
    assert labels(view) == ['Guess', 'Open it', 'On the site']
    over(cid)
    _, embed, view = post()
    assert '**Bea** came closest, with $119M.' in embed.description and labels(view) == ['Open it', 'On the site']


def test_switched_off_it_can_still_be_finished(club):
    club.ana.open('closest-new').press('Tell the channel: yes').press('Start it')
    from app import app, db, Group
    with app.app_context():
        db.session.get(Group, 1).challenges_enabled = False
        db.session.commit()
    bea = club.bea.open('closest').press('Guess')
    bea.fill(q='50')
    assert bea.words.startswith('You said $50M.')
    over(on()[0])
    assert 'Start another' not in bea.open('closest').labels
    assert 'Challenges are off' in bea.open('closest-new').text


def test_read_only_people_are_told_before_they_type(club):
    """The post's Guess is there for everybody to press. Somebody who only looks on is told so, and gets no box to type in."""
    from app import app, db, GroupMembership, User
    from features import closest, menu, shared
    club.ana.open('closest-new').press('Tell the channel: yes').press('Start it')
    with app.app_context():
        bea = User.query.filter_by(discord_user_id='502').one()
        GroupMembership.query.filter_by(user_id=bea.id, group_id=1).update({'role': 'viewer'})
        db.session.commit()
    shared._takes_part.clear()
    it = club.bea.open('closest')
    assert 'Guess' not in it.labels
    from helpers import FakeInteraction, in_club
    pressed = FakeInteraction(502, 'bea')
    in_club()
    asyncio.run(menu.press(pressed, menu.to('closest-say', r=on()[0])))
    assert [(kind, said) for kind, said, _ in pressed.sent] == [('message', menu.LOOK_ON)]
