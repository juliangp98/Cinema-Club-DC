"""The schedule in Discord on a busy week: What's on, a film and the pickers
look through every showing (a week here holds about 2,000), say what they left
out, stay inside Discord's limits, and show a club's plans only in its server."""
import re
from datetime import datetime, timedelta
from types import SimpleNamespace as NS

import pytest

from discord_phone import Phone
from helpers import FakeInteraction, H, all_linked_present, client, items_of, press
from test_bot_servers import run, two   # noqa: F401  (the two-club setup)

DAYS = 8


@pytest.fixture
def busy(bot):
    """Eight days of a multiplex: 12 films, 60 showings a day. On day 6 AFI
    has one film, once. Returns (bot, ids)."""
    from app import app, db, Movie, Showtime, Theatre
    start = (datetime.now() + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
    with app.app_context():
        big, afi = (Theatre.query.filter_by(slug=s).first().id for s in ('regal-majestic', 'afi'))
        films = [Movie(title=f'MULTIPLEX FILM NUMBER {i}', release_year='2026', runtime_minutes=100) for i in range(12)]
        rare = Movie(title='THE RARE ONE', release_year='1950', runtime_minutes=90)
        db.session.add_all([*films, rare])
        db.session.flush()
        for d in range(DAYS):
            for n in range(60):
                db.session.add(Showtime(movie_id=films[n % 12].id, theatre_id=big, start_time=start + timedelta(days=d, minutes=12 * n)))
        s = Showtime(movie_id=rare.id, theatre_id=afi, start_time=start + timedelta(days=5, hours=9), format_label='35mm')
        db.session.add(s)
        db.session.commit()
        return bot, NS(rare=s.id, rare_film=rare.id, day=(start + timedelta(days=5)).date(), start=start)


def on(show=None, **args):
    """What's on (films.on), as someone opens it."""
    return Phone().open('on', show, **args).embed


def heading(day):
    return day.strftime('%A %-m/%-d')


def test_every_day_is_there_and_the_post_says_what_it_left_out(busy):
    bot, ids = busy
    e = on(w='2weeks')
    assert [f.name for f in e.fields] == [heading(ids.start.date() + timedelta(days=d)) for d in range(DAYS)]
    assert '481 showings of 13 films' in e.description
    day = next(f.value for f in e.fields if f.name == heading(ids.day))
    assert '**THE RARE ONE** @ AFI · 35mm' in day                          # one showing: it's worth the room
    assert ' more film' in day and f'date={ids.day.isoformat()}' in day     # and the rest is a tap away
    assert len(e) <= 6000 and all(len(f.value) <= 1024 for f in e.fields)


def test_a_theatre_or_whos_going_is_found_however_late_in_the_week(busy):
    bot, ids = busy
    e = on(w='2weeks', p='t.afi')
    assert [f.name for f in e.fields] == [heading(ids.day)] and 'THE RARE ONE' in e.fields[0].value and 'AFI' in e.title
    Phone('ana', uid=501).open('show', s=ids.rare).press('Going')
    all_linked_present()
    e = on(w='2weeks', g='1')
    assert [f.name for f in e.fields] == [heading(ids.day)] and 'Ana' in e.fields[0].value


def test_the_picker_holds_the_first_of_the_films_and_the_rest_are_found_by_name(busy):
    bot, ids = busy
    from features import films
    [pick] = run(films.films._params['film'].autocomplete(FakeInteraction(), 'rare'))
    assert pick.name == 'THE RARE ONE (1950) — playing' and pick.value == f'movie:{ids.rare_film}'
    who = Phone().open('on', w='2weeks')
    assert len(who.options('Pick a film')) == 13


def test_a_long_run_fits_and_counts_the_rest(busy):
    bot, ids = busy
    who = Phone().open('film', f='MULTIPLEX FILM NUMBER 1')                 # not films 10 and 11, which hold the same words
    e = who.embed
    assert e.title == 'MULTIPLEX FILM NUMBER 1' and len(e.fields) == DAYS and len(e) <= 6000
    assert not any('NUMBER 1' in f.value and ('NUMBER 10' in f.value or 'NUMBER 11' in f.value) for f in e.fields)
    assert len(who.options('Pick a showing')) == 25                         # what a list holds; picking a day narrows it
    assert len(who.pick('When', ids.day.isoformat()).options('Pick a showing')) == 5


def test_month_of_a_multiplex_stays_inside_discords_limit(busy):
    bot, _ = busy
    from app import app, db, Showtime
    with app.app_context():
        rows = Showtime.query.filter(Showtime.start_time > datetime.now()).all()
        db.session.add_all([Showtime(movie_id=s.movie_id, theatre_id=s.theatre_id, start_time=s.start_time + timedelta(days=DAYS * w))
                            for s in rows for w in (1, 2, 3)])
        db.session.commit()
    e = on(w='month')
    assert len(e) <= 6000 and len(e.fields) == 24 and 'more day' in e.footer.text


# ─── A club's plans stay in its own server ───────────────────────────────────

@pytest.fixture
def plans(two):   # noqa: F811
    """Hal is going to VERTIGO with the home club."""
    from app import app, db, Movie, RSVP, Showtime, Theatre, User
    with app.app_context():
        m = Movie(title='VERTIGO', release_year='1958')
        db.session.add(m)
        db.session.flush()
        s = Showtime(movie_id=m.id, theatre_id=Theatre.query.filter_by(slug='afi').first().id,
                     start_time=datetime.now() + timedelta(days=2))
        db.session.add(s)
        db.session.flush()
        hal = User.query.filter_by(discord_user_id='802').first()
        db.session.add(RSVP(user_id=hal.id, showtime_id=s.id, group_id=1, status='going'))
        db.session.commit()
        name, film = hal.name, m.id
    all_linked_present()
    return NS(bot=two.bot, hal=name, film=film)


@pytest.mark.parametrize('guild, named', [(900, True), (777, False), (555, False)])
def test_a_buttons_club_is_its_servers(plans, guild, named):
    """Pick a film on an old list: the home club's plans show in its server, not
    in Film Friends' (777) or a server with no club (555), not even as a count."""
    from features.schedule import FindPickSelect
    it = Phone('fay', uid=803, guild_id=guild)._interaction()
    it.data = {'custom_id': 'find:pick', 'values': [str(plans.film)]}

    async def picked():
        await (await FindPickSelect.from_custom_id(it, None, re.fullmatch('find:pick(?::(?P<city>[a-z]+))?', 'find:pick'))).callback(it)
    drawn = []
    it.edit_original_response = lambda **kw: _drawn(drawn, kw)
    run(picked())
    seen = ' '.join(f.value for f in drawn[-1]['embed'].fields)
    assert 'AFI' in seen
    assert (plans.hal in seen or 'on the site' in seen) is named


async def _drawn(drawn, kw):
    drawn.append(kw)


def test_every_button_sets_its_club(plans):
    from features import shared
    for item in shared._registry['items']:
        assert item.from_custom_id.__func__.__qualname__.startswith('_in_its_club'), item


# ─── Shared settings and pings ───────────────────────────────────────────────

def test_only_organizers_and_server_admins_change_announcements(plans):
    from app import app, db, Group, GroupMembership, User
    import discord

    def change(uid, manage=False):
        it = FakeInteraction(uid=uid, guild_id=900)
        it.user.guild_permissions = discord.Permissions(manage_guild=manage)
        it.channel = NS(send=lambda *a, **k: _done())
        run(plans.bot.announcements.callback(it, action=NS(value='enable'), theatre='afi'))
        with app.app_context():
            on = db.session.get(Group, 1).announce_enabled_theatres or ''
            db.session.get(Group, 1).announce_enabled_theatres = ''
            db.session.commit()
        return on, it.last[1]

    async def _done():
        return None
    assert change(802) == ('', 'Only club organizers and server admins can change this.')
    assert change(802, manage=True)[0] == 'afi'
    with app.app_context():
        hal = User.query.filter_by(discord_user_id='802').first()
        GroupMembership.query.filter_by(user_id=hal.id, group_id=1).first().role = 'organizer'
        db.session.commit()
    assert change(802)[0] == 'afi'
    r = client().post('/api/internal/alerts', headers=H, json={'group_id': 1, 'theatre_slug': 'afi', 'action': 'enable'})
    assert r.status_code == 400                                             # nobody named: no change


def test_nothing_pings_unless_the_post_says_so(bot):
    from features.shared import client as discord_client
    m = discord_client.allowed_mentions
    assert (m.everyone, m.roles, m.users, m.replied_user) == (False, False, False, False)


# ─── Typed instead of picked ─────────────────────────────────────────────────

@pytest.mark.parametrize('typed, day', [
    ('2026-12-25', (2026, 12, 25)), ('today', (2026, 12, 22)), ('Tonight', (2026, 12, 22)), ('tomorrow', (2026, 12, 23)),
    ('Friday', (2026, 12, 25)), ('tue', (2026, 12, 22)), ('12/25', (2026, 12, 25)), ('1/3', (2027, 1, 3)), ('12/25/26', (2026, 12, 25)),
    ('Dec 25th', (2026, 12, 25)), ('december 25', (2026, 12, 25)), ('Fri, Dec 25', (2026, 12, 25)), ('2/30', None), ('soon', None), ('', None)])
def test_dates_people_type(monkeypatch, typed, day):
    from datetime import date
    from features import shared
    monkeypatch.setattr(shared, 'club_now', lambda *a: datetime(2026, 12, 22, 15, 0))          # a Tuesday
    assert shared.parse_day(typed) == (date(*day) if day else None)


# ─── The watchlist: a button on every film's card ────────────────────────────

@pytest.fixture
def dune(bot):
    """In the catalog, not playing anywhere."""
    from app import app, db, Movie
    with app.app_context():
        m = Movie(title='DUNE', release_year='1984')
        db.session.add(m)
        db.session.commit()
        return bot, m.id


def buttons(kw):
    return {i.label: i.custom_id for i in items_of(kw.get('view')) if getattr(i, 'custom_id', None)}


def test_the_button_on_cards_already_in_the_channel(dune):
    bot, mid = dune
    tap = press(bot.WatchlistButton, f'film:add:{mid}', FakeInteraction(uid=501, name='ana'))
    said, ask = tap.sent[1:]                                                       # then how to hear about it, once
    assert said[1] == '**DUNE** is on your watchlist.' and said[2]['ephemeral'] and ask[1] == bot.ASK_ALERTS
    again = press(bot.WatchlistButton, f'film:add:{mid}', FakeInteraction(uid=501, name='ana'))
    assert again.last[1] == '**DUNE** is already on your watchlist.'                # a second tap never takes it off
    off = buttons(again.last[2])
    assert off == {'Take it off': f'film:remove:{mid}'}
    assert press(bot.WatchlistButton, off['Take it off'], FakeInteraction(uid=501, name='ana')).last[1] == '**DUNE** is off your watchlist.'
    assert press(bot.WatchlistButton, 'film:add:999999', FakeInteraction(uid=501, name='ana')).last[1] == "That film isn't listed anymore."


def test_your_watchlist_on_your_profile_takes_films_off(dune):
    bot, mid = dune
    me = lambda **kw: FakeInteraction(uid=501, name='ana', **kw)
    press(bot.WatchlistButton, f'film:add:{mid}', me())
    it = me()
    run(bot.send_watchlist(it))
    [pick] = items_of(it.last[2]['view'])
    assert [(o.label, o.value) for o in pick.options] == [('DUNE (1984)', str(mid))]
    assert press(bot.WatchlistOffSelect, pick.custom_id, me(), values=[str(mid)]).last[1] == '**DUNE** is off your watchlist.'
    it = me()
    run(bot.send_watchlist(it))
    assert not items_of(it.last[2]['view']) and it.last[2]['embed'].description == 'Watchlist is empty.'


def test_not_playing_there_says_where_you_looked(busy):
    e = Phone().open('film', f='THE RARE ONE', p='t.suns').embed
    assert e.title == 'THE RARE ONE' and e.footer.text == 'Not playing at SUNS in the next 30 days'
