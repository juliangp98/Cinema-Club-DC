"""Members, in /club: your own invite link, who's asking to join and the three answers, and the way to an
admin's tools. Who may do what is the backend's (joining.py; test_joining.py has its rules)."""
import asyncio
from datetime import datetime, timedelta

import pytest

from all_buttons import in_server
from discord_phone import Phone
from helpers import H, client, patch_bot_api, setup_db

PEOPLE = {'Ana': (9301, 'admin'), 'Ben': (9302, 'organizer'), 'Dee': (9303, 'member'), 'Otis': (9304, 'viewer')}


@pytest.fixture
def ids():
    """Ana admin, Ben organizer, Dee member and Otis read-only, all in the server. Lou and Pia are only on the site, and in no club."""
    from app import app, db, Group, GroupMembership, User
    setup_db()
    with app.app_context():
        us = {n: User(name=n, email=f'{n.lower()}@ask.test', discord_user_id=str(uid), is_active=True) for n, (uid, _) in PEOPLE.items()}
        us.update({n: User(name=n, email=f'{n.lower()}@ask.test', is_active=True) for n in ('Lou', 'Pia')})
        db.session.add_all(us.values())
        db.session.flush()
        db.session.add_all(GroupMembership(user_id=us[n].id, group_id=1, status='active', role=role) for n, (_, role) in PEOPLE.items())
        db.session.get(Group, 1).name = 'Matinee Club'
        db.session.commit()
        ids = {n: u.id for n, u in us.items()}
    assert client().post('/api/internal/servers/hello', headers=H, json={'home': {'guild_id': '900', 'channel_id': '1'}}).status_code == 200
    assert client().post('/api/internal/discord/members', json={'full': True, 'ids': [str(uid) for uid, _ in PEOPLE.values()]}, headers=H).status_code == 200
    return ids


@pytest.fixture
def bot(ids):
    from features import posting
    b = patch_bot_api()
    asyncio.run(posting.load_kinds())
    return b


def phone(name, **k):
    return Phone(name, uid=PEOPLE[name][0], **k)


def link(ids, name='Dee'):
    from app import app, GroupMembership
    with app.app_context():
        return GroupMembership.query.filter_by(user_id=ids[name], group_id=1).one().join_token


def asks(ids, name='Lou', by='Dee'):
    from app import app, db, Group
    with app.app_context():
        slug = db.session.get(Group, 1).slug
    url = client(ids[by]).get(f'/api/groups/{slug}/link').json['url']
    assert client(ids[name]).post(f"/api/join/{url.rsplit('/', 1)[1]}").status_code == 200


def status(ids, name='Lou'):
    from app import app, GroupMembership
    with app.app_context():
        m = GroupMembership.query.filter_by(user_id=ids[name], group_id=1).first()
        return m and m.status


def test_a_members_own_link(bot, ids):
    dee = phone('Dee').open('members')
    assert dee.labels == ["[Someone's profile]", 'Invite someone', 'Back', 'Home', 'Post it here', 'On the site']
    dee.press('Invite someone')
    assert dee.embed.title == 'Your link for Matinee Club' and f"/join/{link(ids)}\n\nSend it to a friend. They can ask to join with it, and an organizer says yes" in dee.embed.description
    assert dee.labels == ['Get a new link', 'Back', 'Home'] and dee.menu.private                    # it can't be posted from here
    was = link(ids)
    dee.press('Get a new link')
    assert link(ids) != was and link(ids) in dee.text and was not in dee.text and "The old link doesn't work anymore." in dee.words
    assert dee.press('Back').embed.title.endswith('members')


def test_read_only_and_switched_off(bot, ids):
    from app import app, db, Group
    otis = phone('Otis').open('members')
    assert 'Invite someone' not in otis.labels and 'read-only' in otis.open('invite').text.lower() and link(ids, 'Otis') is None
    dee = phone('Dee').open('members')
    with app.app_context():
        db.session.get(Group, 1).member_links = False
        db.session.commit()
    dee.press('Invite someone')                                                                       # (a screen from just before)
    assert "switched off members' links" in dee.text and '/join/' not in dee.text
    assert 'Invite someone' not in dee.open('members').labels


def test_one_person_asking(bot, ids):
    asks(ids)
    for name in ('Dee', 'Otis'):
        assert 'Asking to join' not in phone(name).open('members').text and 'Lou' not in phone(name).open('members').text
    ben = phone('Ben').open('members')
    assert {f.name: f.value for f in ben.embed.fields} == {'Asking to join': '**Lou.** Dee asked them along.'} and 'Answer Lou' in ben.labels
    assert '[Edit someone]' not in ben.labels and 'No Letterboxd yet' not in ben.labels                      # those are admins'
    ben.press('Answer Lou')
    assert ben.embed.title == 'Lou is asking to join' and ben.embed.description.startswith('Dee asked them along today.\n\nIgnore puts it out of the way and tells nobody.')
    assert ben.labels == ['Let them in', 'Say no', 'Ignore', 'Back', 'Home', 'On the site'] and ben.menu.private
    ben.press('Let them in')
    assert status(ids) == 'active' and "Lou's in." in ben.words and 'Answer Lou' not in ben.labels and 'Asking to join' not in ben.text


def test_saying_no_and_ignoring(bot, ids):
    asks(ids)
    asks(ids, 'Pia')
    ben = phone('Ben').open('members').pick('Answer somebody', 'Lou').press('Say no')
    assert status(ids) == 'refused' and 'You said no to Lou. Nobody tells them.' in ben.words
    ben.press('Answer Pia').press('Ignore')
    assert status(ids, 'Pia') == 'pending' and 'Ignored. Nobody tells Pia.' in ben.words and 'Asking to join' not in ben.text


def test_two_people_answering(bot, ids):
    asks(ids)
    ana, ben = phone('Ana').open('members').press('Answer Lou'), phone('Ben').open('members').press('Answer Lou')
    ana.press('Let them in')
    ben.press('Say no')
    assert "Lou's in already." in ben.words and status(ids) == 'active' and ben.embed.title.endswith('members')
    asks(ids, 'Pia')
    late = phone('Ben').open('members')
    phone('Ana').open('members').press('Answer Pia').press('Say no')
    late.press('Answer Pia')
    assert "Somebody's answered that one already." in late.words and late.embed.title.endswith('members')


def test_running_the_server_isnt_enough(bot, ids):
    asks(ids)
    dee = phone('Dee', manages=True).open('members')
    assert 'Answer Lou' not in dee.labels and 'Lou' not in dee.text
    from app import app, GroupMembership
    with app.app_context():
        i = GroupMembership.query.filter_by(user_id=ids['Lou'], group_id=1).one().id
    old = in_server(PEOPLE['Dee'][0], manages=True).tap(f'm:1:join-say?i={i}&a=in')                       # an organizer's button from before
    assert 'Organizer access required' in ''.join(old.shown) and status(ids) == 'pending'


def test_somebody_an_admin_removed(bot, ids):
    from app import app, db, GroupMembership, REMOVED, _utcnow_naive
    with app.app_context():
        db.session.add(GroupMembership(user_id=ids['Lou'], group_id=1, status=REMOVED, removed_at=_utcnow_naive()))
        db.session.commit()
    asks(ids)
    ben = phone('Ben').open('members')
    assert '**Lou.** Dee asked them along. An admin removed them before, so an admin answers this one.' in ben.text and 'Answer Lou' not in ben.labels
    ana = phone('Ana').open('members').press('Answer Lou')
    assert 'An admin removed them before.' in ana.text and ana.press('Let them in') and status(ids) == 'active'


def test_an_admins_tools(bot, ids):
    ana = phone('Ana').open('members')
    assert ana.labels[:4] == ["[Someone's profile]", '[Edit someone]', 'Invite someone', 'No Letterboxd yet']
    ana.press('No Letterboxd yet')
    assert ana.embed.title == 'No Letterboxd yet' and ana.press('Back').embed.title.endswith('members')


def test_a_post_says_only_whos_in(bot, ids):
    asks(ids)
    ben = phone('Ben').open('members').press('Post it here')
    [post] = ben.channel.up
    assert 'Lou' not in post.text and 'Asking' not in post.text and post.labels == []


def test_a_lot_of_people_asking_fits():
    import club_embeds
    r = {'id': 1, 'user': {'name': 'N' * 100}, 'how': 'M' * 40 + ' asked them along', 'before': 'An admin removed them before', 'can_answer': False, 'at': '2026-12-24T01:00:00+00:00'}
    e = club_embeds.members_embed({'members': 400, 'on_site': 100, 'named': ['A' * 60] * 300}, [r] * 30)
    assert len(e) <= 6000 and len(e.fields[0].value) <= 1024
    assert len(club_embeds.request_embed(r, 'yesterday').title) <= 256


def test_when_they_asked():
    import wording
    now = datetime(2026, 12, 24, 1)
    assert [wording.day_it_was(now - timedelta(hours=h), now) for h in (0, 2, 26, 24 * 3, 24 * 9)] == ['today', 'yesterday', 'on Tuesday', 'on Monday', 'on December 15']
