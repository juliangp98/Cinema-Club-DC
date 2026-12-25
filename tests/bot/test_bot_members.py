"""Letterboxd in /profile, a club admin's Edit member, and what the bot tells someone an admin
changed for them: the real bot against the real backend."""
import asyncio
import json
from datetime import timedelta
from types import SimpleNamespace

import discord
import pytest

from discord_phone import Phone
from helpers import FakeInteraction, items_of
from letterboxd_club import TODAY, attendance, club, counted  # noqa: F401 — the fixture

ADM, ANA = 11, 12


def run(coro):
    return asyncio.run(coro)


def person(uid, name, bot=False):
    return SimpleNamespace(id=uid, name=name.lower(), display_name=name, bot=bot, display_avatar=None)


@pytest.fixture
def server(club):
    """The home club's server (900): Adm, a club admin, and Ana."""
    from app import app, db, DiscordServer, DiscordServerMember, User
    from helpers import patch_bot_api
    with app.app_context():
        DiscordServer.query.filter_by(group_id=1).delete()
        db.session.add(DiscordServer(guild_id='900', group_id=1))
        for n, did in (('Adm', ADM), ('Ana', ANA)):
            db.session.get(User, club[n]).discord_user_id = str(did)
        db.session.add_all(DiscordServerMember(guild_id='900', discord_user_id=str(did)) for did in (ADM, ANA, 77))
        db.session.commit()
    from features import members
    members._looked.clear()
    return {**club, 'bot': patch_bot_api(), 'm': members}


def ana(uid=ANA, name='Ana'):
    """Their Letterboxd, in /profile."""
    return Phone(name, uid=uid).open('letterboxd')


def fill(form, **values):
    for name, value in values.items():
        getattr(form, name)._value = value
    return form


def labels(view):
    return [getattr(c, 'label', None) or getattr(c, 'placeholder', None) for c in items_of(view)]


def panel(server, member=None):
    """Adm opens Edit member for Ana (or `member`): (the interaction, its view)."""
    it = FakeInteraction(uid=ADM, name='Adm')
    run(server['m'].edit_member_menu.callback(it, member or person(ANA, 'Ana')))
    return it, it.last[2]['view']


def select(view, placeholder):
    return next(c for c in view.children if getattr(c, 'placeholder', None) == placeholder)


def pick(view, placeholder, value, who=ADM):
    s = select(view, placeholder)
    s._values = [value]
    it = FakeInteraction(uid=who, name='Adm')
    run(s.callback(it))
    return it


def button(view, label):
    return next(c for c in view.children if getattr(c, 'label', None) == label)


# ─── Your own ─────────────────────────────────────────────────────────────────

def test_connecting_your_own(server):
    who = ana()
    assert who.menu.private and 'Not connected' in who.text and who.labels[0] == 'Connect Letterboxd' and 'Post it here' not in who.labels
    assert who.press('Connect Letterboxd').fill(username='https://letterboxd.com/ana/').embed.title == 'Letterboxd: ana'
    assert who.labels[:2] == ['Change', 'Disconnect']
    assert 'no Letterboxd member called' in who.press('Change').fill(username='nobody').text and ana().embed.title == 'Letterboxd: ana'
    who = ana().press('Disconnect')
    assert 'Not connected' in who.text
    from features import front_desk
    from helpers import press
    old = press(front_desk.DeskButton, 'desk:letterboxd', FakeInteraction(uid=ANA, name='Ana'))        # a menu from before
    assert old.last[2]['embed'].title == 'Letterboxd'


def test_someone_new_can_start_with_letterboxd(server):
    assert ana(77, 'Cam').press('Connect Letterboxd').fill(username='cam_films').embed.title == 'Letterboxd: cam_films'


def playing(title, year, tmdb):
    """A film in Ana's diary, on at a theatre here the day before yesterday's diary entry."""
    from datetime import datetime
    from app import app, db, Movie, Showtime, Theatre
    with app.app_context():
        m = Movie(title=title, tmdb_id=tmdb, release_year=year)
        db.session.add(m)
        db.session.flush()
        s = Showtime(movie_id=m.id, theatre_id=Theatre.query.filter_by(slug='afi').first().id,
                     start_time=datetime.combine(TODAY - timedelta(days=1), datetime.min.time()).replace(hour=19))
        db.session.add(s)
        db.session.commit()
        return s.id


def test_films_that_were_playing_here(server):
    sid = playing('HOME ALONE', '1990', 771)
    who = ana().press('Connect Letterboxd').fill(username='ana')
    assert '1 film in your diary was playing here' in who.text
    who.press('Which were at a theatre?')
    assert who.chosen('Seen at a theatre') == ['HOME ALONE'] and attendance(server['Ana'], sid) is None                   # ticked, not saved
    who.press('Save the ticked ones')
    assert '**HOME ALONE**' in who.words and attendance(server['Ana'], sid) == ('went', 'letterboxd')
    assert 'Which were at a theatre?' not in who.labels                                                                  # answered


def test_none_of_them_were(server):
    """Said once, and it isn't asked again."""
    sid = playing('HOME ALONE', '1990', 771)
    who = ana().press('Connect Letterboxd').fill(username='ana').press('Which were at a theatre?').press('None of them')
    assert who.words == 'Saved.' and attendance(server['Ana'], sid) is None and 'Which were at a theatre?' not in who.labels
    assert 'Nothing in your diary' in Phone('Ana', uid=ANA).open('lb-seen').text


def test_picking_them_saves_what_was_picked(server):
    sid = playing('HOME ALONE', '1990', 771)
    who = ana().press('Connect Letterboxd').fill(username='ana').press('Which were at a theatre?').pick('Seen at a theatre', 'HOME ALONE')
    assert '**HOME ALONE**' in who.words and attendance(server['Ana'], sid) == ('went', 'letterboxd')


# ─── Edit member ──────────────────────────────────────────────────────────────

def test_an_admin_connects_a_member_and_they_hear_about_it(server):
    opened = FakeInteraction(uid=ADM, name='Adm')
    run(button(panel(server)[1], 'Connect Letterboxd').callback(opened))
    it = FakeInteraction(uid=ADM, name='Adm')
    run(fill(opened.last[1], username='ana').on_submit(it))
    e = it.last[2]['embed']
    assert e.title == 'Edit Ana' and 'set by an admin' in e.fields[0].value
    # The next thing Ana does, once: a private note with both buttons
    her = FakeInteraction(uid=ANA, name='Ana')
    her.type = discord.InteractionType.application_command
    her.response.type = discord.InteractionResponseType.channel_message
    run(server['m'].on_interaction(her))
    assert her.last[2]['ephemeral'] and 'Adm connected your Letterboxd: @ana' in her.last[2]['embed'].description
    assert labels(her.last[2]['view']) == ["It's mine", 'Not my account']
    server['m']._looked.clear()
    sent = len(her.sent)
    run(server['m'].on_interaction(her))
    assert len(her.sent) == sent
    who = ana()
    assert "until you say it's yours" in who.text and who.labels[:2] == ["It's mine", 'Not my account']
    assert 'Disconnected' in who.press('Not my account').words and 'isn’t theirs' in panel(server)[0].last[2]['embed'].fields[-1].value


def test_the_note_waits_for_the_answer(server, monkeypatch):
    """Discord puts the first message after "thinking…" in its place: that has to be the command's own."""
    m, seen = server['m'], []

    async def nap():
        pass
    monkeypatch.setattr(m.asyncio, 'sleep', lambda s: nap())
    it = FakeInteraction(uid=ANA, name='Ana')
    kinds = discord.InteractionResponseType

    async def original():
        seen.append(1)
        return SimpleNamespace(flags=SimpleNamespace(loading=len(seen) < 3))
    it.original_response, it.response.type = original, kinds.deferred_channel_message
    assert run(m.answered(it)) and len(seen) == 3
    it.response.type = kinds.modal
    assert run(m.answered(it)) is False                                                                # it opened a form: next time
    it.response.type = None
    monkeypatch.setattr(m, 'WAIT_FOR_ANSWER', 0)
    assert run(m.answered(it)) is False


def test_who_can_open_it(server):
    it = FakeInteraction(uid=ANA, name='Ana')
    run(server['m'].edit_member_menu.callback(it, person(ADM, 'Adm')))                                 # not an admin, whatever Discord says
    assert it.last[1] == 'Admin access required' and 'embed' not in it.last[2]
    it = FakeInteraction(uid=ADM, name='Adm')
    run(server['m'].edit_author_menu.callback(it, SimpleNamespace(author=person(1, 'CinemaBot', bot=True))))
    assert "That's a bot" in it.last[1]


def test_an_admin_who_isnt_one_anymore(server):
    """They changed their own role: what's left of the card would only be refused."""
    from app import app, db, GroupMembership
    with app.app_context():
        assert GroupMembership.query.filter_by(user_id=server['Ana'], group_id=1).update({'role': 'admin'})      # (the only one can't stop being one)
        db.session.commit()
    it = FakeInteraction(uid=ADM, name='Adm')
    run(server['m'].edit_member_menu.callback(it, person(ADM, 'Adm')))
    _, said, last = pick(it.last[2]['view'], 'Role', 'viewer').last
    assert last['view'] is None and said == "You're not an admin of this club anymore." and last['embed'].fields[1].value == 'Read-only'


def test_every_change_from_the_card(server):
    it, view = panel(server)
    assert labels(view)[:4] == ['Connect Letterboxd', 'Kernels', 'Add a watch', 'Name here'] and it.last[2]['ephemeral']

    def form(label):
        opened = FakeInteraction(uid=ADM, name='Adm')
        run(button(view, label).callback(opened))
        return opened.last[1]

    def send(f, **values):
        done = FakeInteraction(uid=ADM, name='Adm')
        run(fill(f, **values).on_submit(done))
        return done
    e = send(form('Kernels'), amount='−3', note='Too many').last[2]['embed']
    assert '−3 🍿: Too many · Adm' in e.fields[-1].value
    assert 'whole number' in send(form('Kernels'), amount='abc', note='x').last[1]
    assert send(form('Name here'), name='Nana').last[2]['embed'].title == 'Edit Nana'
    assert pick(view, 'Role', 'organizer').last[2]['embed'].fields[1].value == 'Organizer'
    # A watch: search, choose the screening
    assert 'No past screening' in send(form('Add a watch'), film='Zzzz').last[1]
    picker = send(form('Add a watch'), film='vertigo').last[2]['view']
    picker.select._values = [str(server['VERTIGO'])]
    done = FakeInteraction(uid=ADM, name='Adm')
    run(picker.select.callback(done))
    assert 'VERTIGO' in done.last[2]['embed'].fields[3].value and counted(server['Ana'], server['VERTIGO']) == 'went'
    # Take it off, then put it back as it was
    view = pick(done.last[2]['view'], 'Take a watch off, or put one back', f"watch_off:showtime_id:{server['VERTIGO']}").last[2]['view']
    assert counted(server['Ana'], server['VERTIGO']) == 'missed'
    option = next(o for o in select(view, 'Take a watch off, or put one back').options if o.label == 'VERTIGO')
    assert option.description.startswith('Taken off') and option.value.startswith('watch:showtime_id:')
    pick(view, 'Take a watch off, or put one back', option.value)
    assert counted(server['Ana'], server['VERTIGO']) == 'went' and attendance(server['Ana'], server['VERTIGO']) is None
    undo = select(panel(server)[1], 'Undo a change')
    assert any(o.label == 'Name here: Nana' for o in undo.options)
    back = pick(panel(server)[1], 'Undo a change', next(o.value for o in undo.options if o.label == 'Name here: Nana'))
    assert back.last[2]['embed'].title == 'Edit Ana'


def test_someone_who_left_the_server(server):
    """Their old messages still have the Apps menu, and an address in a menu takes any id."""
    it = FakeInteraction(uid=ADM, name='Adm')
    run(server['m'].edit_author_menu.callback(it, SimpleNamespace(author=person(55, 'Zed'))))
    assert "aren't in this server" in it.last[1] and 'embed' not in it.last[2]
    adm = Phone('Adm', uid=ADM).open('someone')
    from features import menu
    run(menu.press(adm._interaction(adm.menu), menu.to('edit', u='55')))
    assert "aren't in this server" in adm.also[-1].text


def test_not_your_own_kernels(server):
    assert 'Kernels' not in labels(panel(server, person(ADM, 'Adm'))[1])


def test_saying_yes_to_dms_shows_on_the_button(server):
    import notify
    from app import app, db, User
    from features.alerts import AskView

    async def yes():
        it = FakeInteraction(uid=ANA, name='Ana')
        view = AskView({'discord_user_id': str(ANA), 'discord_name': 'Ana'}, [('DM me', {'channels': {'discord': True}})])
        await button(view, 'DM me').callback(it)
        return it.last[2]['view']
    view = run(yes())
    assert labels(view) == ['DM me: on', 'No thanks'] and button(view, 'DM me: on').disabled
    with app.app_context():
        assert notify.prefs(db.session.get(User, server['Ana']))['channels']['discord'] is True


def test_the_card_for_someone_who_never_used_the_bot(server):
    it, view = panel(server, person(77, 'Cam'))
    e = it.last[2]['embed']
    assert e.title == 'Edit Cam' and e.fields[3].value == 'Nothing yet' and e.url is None
    f = FakeInteraction(uid=ADM, name='Adm')
    run(button(view, 'Kernels').callback(f))
    done = FakeInteraction(uid=ADM, name='Adm')
    run(fill(f.last[1], amount='5', note='Welcome').on_submit(done))
    assert done.last[2]['embed'].fields[2].value == '5'


def test_a_full_card_fits_discord():
    import embeds
    from features import members
    watch = {'title': 'T' * 200, 'start_time': '2026-12-01T19:00:00', 'theatre': 'H' * 120}
    data = {'id': 1, 'name': 'N' * 40, 'own_name': 'O' * 100, 'club_name': 'N' * 40, 'role': 'viewer', 'kernels': 9999,
            'letterboxd': {'username': 'u' * 60, 'connected': False, 'by_admin': True}, 'can_connect': False, 'can_give': True,
            'watches': [{**watch, 'showtime_id': i, 'taken_off': i % 2 == 0} for i in range(40)],
            'films': [{'stub_id': i, 'title': 'F' * 200, 'year': 1999, 'seen_on': '2026-12-01', 'place': 'home', 'theatre': 'H' * 120, 'format_label': None,
                       'taken_off': i % 2 == 0} for i in range(40)],
            'log': [{'id': i, 'kind': 'name', 'text': 'X' * 260, 'by': 'B' * 100, 'undone': None, 'can_undo': True} for i in range(30)]}
    e = embeds.edit_member_embed(data)
    assert len(e) <= 6000 and all(len(f.value) <= 1024 for f in e.fields)
    assert e.fields[3].value.endswith('/people/1?edit=1')                            # the list holds 25 of these 80: where the rest are
    few = embeds.edit_member_embed({**data, 'watches': [], 'films': data['films'][:25]})
    assert few.fields[3].name == 'Last seen' and 'edit=1' not in few.fields[3].value

    async def make():
        return members.EditView({'member_discord_id': '1'}, data).to_components()
    rows = run(make())
    assert len(rows) <= 5 and all(len(c.get('options', [])) <= 25 for r in rows for c in r['components'])


# ─── Everyone's: who hasn't got one connected ─────────────────────────────────

NEW = 77                                     # in the server, and has never used the bot


@pytest.fixture
def admin(server):
    """Adm's phone, in a server with Ana, somebody who has never used the bot, and another bot."""
    phone = Phone('Adm', uid=ADM)
    phone.channel.people = {ADM: 'Adm', ANA: 'Ana', NEW: 'Newt'}
    phone.channel.members = {5: person(5, 'Filmlinkd', bot=True)}
    return phone


def connected(did):
    from app import app, User
    with app.app_context():
        u = User.query.filter_by(discord_user_id=str(did)).first()
        return u and u.letterboxd_sync and u.letterboxd_username


def stubs_of(uid):
    from app import app, Stub
    with app.app_context():
        return [s.title for s in Stub.query.filter_by(user_id=uid)]


def test_an_admin_fills_in_a_few_at_a_time(server, admin):
    adm = admin.open('members').press('No Letterboxd yet')
    assert '0 of the 3 people in this server have theirs connected' in adm.text and '**Not yet:** **Ana**, **Newt**' in adm.text and 'Filmlinkd' not in adm.text
    assert 'One more has to do it themselves' in adm.text                                              # Adm: nobody connects their own from here
    adm.press('Fill in these')
    assert [b.text for b in adm.form.children] == ['Ana', 'Newt']                                         # a box for each, and none has to be filled in
    adm.fill(**{f'u{ANA}': 'https://letterboxd.com/ana_films/', f'u{NEW}': 'nobody'})
    assert "Connected: Ana (@ana_films). They're told, and can say it isn't theirs." in adm.words.replace('\\', '')
    assert "Newt: There's no Letterboxd member called" in adm.words
    assert connected(ANA) == 'ana_films' and not connected(NEW)
    assert '1 of the 3 people in this server has theirs connected' in adm.text and '**Not yet:** **Newt**' in adm.text
    adm.press('Fill in these').fill(**{f'u{NEW}': 'newt'})                                                  # who had no account here till now
    assert connected(NEW) == 'newt'


def test_a_box_is_somebodys_whoever_connects_meanwhile(server, admin):
    adm = admin.open('lb-club').press('Fill in these')
    from app import app, db, User
    with app.app_context():                                                                           # Adm's was connected on the site while the form was open
        u = db.session.get(User, server['Adm'])
        u.letterboxd_username, u.letterboxd_sync = 'adm', True
        db.session.commit()
    adm.fill(**{f'u{ANA}': 'ana_films'})
    assert connected(ANA) == 'ana_films' and connected(ADM) == 'adm' and not connected(NEW)


def test_somebody_who_left_isnt_asked_about(server, admin):
    from app import app, db, GroupMembership
    with app.app_context():
        GroupMembership.query.filter_by(user_id=server['Ana'], group_id=1).one().status = 'left'
        db.session.commit()
    adm = admin.open('lb-club')
    assert '0 of the 2 people' in adm.text and 'Ana' not in adm.text


def test_whose_is_this_one(server, admin):
    """Filmlinkd posts about it, and it isn't anybody's: an admin says whose."""
    from app import app, db, StubPost
    with app.app_context():
        db.session.add(StubPost(message_id='9001', group_id=1, username='zz_top_films', read_json=json.dumps(
            {'username': 'zz_top_films', 'name': 'ZZ', 'title': 'Heat', 'year': 1995, 'watched_on': '2026-10-01', 'rating': 4.0, 'liked': False, 'rewatch': False, 'review': '', 'link': None, 'spoilers': False})))
        db.session.commit()
    adm = admin.open('lb-club').pick('Whose is this one?', 'zz_top_films')
    assert adm.embed.title.replace('\\', '') == '@zz_top_films'
    adm.pick('Whose is it?', ANA)
    assert connected(ANA) == 'zz_top_films' and adm.at == 'lb-club' and 'Heat' in stubs_of(server['Ana']) and 'Whose is this one?' not in adm.labels


def test_a_button_in_the_channel_for_everybody_else(server, admin):
    adm = admin.open('lb-club').press('Put a Connect button in the channel')
    [post] = admin.channel.up
    assert post.said['embed'].title == 'Got a Letterboxd?' and post.labels == ['Connect mine', 'Mine'] and 'Posted.' in adm.words
    adm.press('Put a Connect button in the channel')
    assert len(admin.channel.up) == 1                                                                  # not twice in half an hour
    newt = Phone('Newt', uid=NEW, channel=admin.channel)
    newt.press('Connect mine', on=post).fill(username='newt')
    assert connected(NEW) == 'newt' and newt.menu.private and newt.embed.title == 'Letterboxd: newt'


def test_only_the_clubs_admins(server, admin):
    from app import app, db, GroupMembership
    with app.app_context():
        GroupMembership.query.filter_by(user_id=server['Ana'], group_id=1).one().role = 'organizer'
        db.session.commit()
    ana = Phone('Ana', uid=ANA, channel=admin.channel).open('members')
    assert 'Invite someone' in ana.labels and 'No Letterboxd yet' not in ana.labels and '[Edit someone]' not in ana.labels
    assert 'admin' in ana.open('lb-club').text.lower() and ana.labels == ['Back', 'Home']
    assert 'admin' in Phone('Ana', uid=ANA, channel=admin.channel).open('lb-club').text.lower() and not admin.channel.up
