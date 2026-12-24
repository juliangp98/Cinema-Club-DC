"""Letterboxd in /profile, a club admin's Edit member, and what the bot tells someone an admin
changed for them: the real bot against the real backend."""
import asyncio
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
    assert e.fields[3].value.endswith('/club?tab=settings#settings-members')          # the list holds 25 of these 80: where the rest are
    few = embeds.edit_member_embed({**data, 'watches': [], 'films': data['films'][:25]})
    assert few.fields[3].name == 'Last seen' and 'settings-members' not in few.fields[3].value

    async def make():
        return members.EditView({'member_discord_id': '1'}, data).to_components()
    rows = run(make())
    assert len(rows) <= 5 and all(len(c.get('options', [])) <= 25 for r in rows for c in r['components'])
