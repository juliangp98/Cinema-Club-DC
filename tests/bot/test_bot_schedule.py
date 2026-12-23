"""The schedule in Discord on a busy week: /showtimes, /movie and the pickers
look through every showing (a week here holds about 2,000), say what they left
out, stay inside Discord's limits, and show a club's plans only in its server."""
from datetime import datetime, timedelta
from types import SimpleNamespace as NS

import pytest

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


def post(bot, uid=500, guild_id=900, **kw):
    it = FakeInteraction(uid=uid, guild_id=guild_id)
    run(bot.showtimes.callback(it, **kw))
    return it.last[2]['embed']


def heading(day):
    return day.strftime('%A %-m/%-d')


def test_every_day_is_there_and_the_post_says_what_it_left_out(busy):
    bot, ids = busy
    e = post(bot, days=9)
    assert [f.name for f in e.fields] == [heading(ids.start.date() + timedelta(days=d)) for d in range(DAYS)]
    assert '481 showings of 13 films' in e.description
    day = next(f.value for f in e.fields if f.name == heading(ids.day))
    assert '**THE RARE ONE** @ AFI · 35mm' in day                          # one showing: it's worth the room
    assert ' more film' in day and f'date={ids.day.isoformat()}' in day     # and the rest is a tap away
    assert len(e) <= 6000 and all(len(f.value) <= 1024 for f in e.fields)


def test_a_theatre_or_whos_going_is_found_however_late_in_the_week(busy):
    bot, ids = busy
    e = post(bot, days=9, theatre='afi')
    assert [f.name for f in e.fields] == [heading(ids.day)] and 'THE RARE ONE' in e.fields[0].value and 'AFI' in e.title
    it = FakeInteraction(uid=501, name='ana')
    run(bot.rsvp.callback(it, showtime=str(ids.rare), status=None))
    all_linked_present()
    e = post(bot, days=9, going=True)
    assert [f.name for f in e.fields] == [heading(ids.day)] and 'Ana' in e.fields[0].value


def test_pickers_reach_the_whole_window(busy):
    bot, ids = busy
    it = FakeInteraction()
    it.namespace = NS(date=None, end=None, theatre='afi')
    picks = run(bot.rsvp._params['showtime'].autocomplete(it, ''))
    assert [p.value for p in picks] == [str(ids.rare)]
    [pick] = run(bot.movie._params['title'].autocomplete(it, 'rare'))
    assert pick.name == 'THE RARE ONE (1950) — playing' and pick.value == f'movie:{ids.rare_film}'
    it.namespace = NS(date=None, end=None, theatre=None, title=pick.value)                  # what's picked narrows the other boxes
    assert [c.value for c in run(bot.movie._params['theatre'].autocomplete(it, ''))] == ['afi']
    assert [c.value for c in run(bot.movie._params['date'].autocomplete(it, ''))] == [ids.day.isoformat()]


def test_a_long_run_fits_and_counts_the_rest(busy):
    bot, ids = busy
    it = FakeInteraction()
    run(bot.movie.callback(it, title='MULTIPLEX FILM NUMBER 1'))            # not films 10 and 11, which hold the same words
    e = it.last[2]['embed']
    assert e.title == 'MULTIPLEX FILM NUMBER 1' and len(e.fields) == DAYS and len(e) <= 6000
    assert not any('NUMBER 1' in f.value and ('NUMBER 10' in f.value or 'NUMBER 11' in f.value) for f in e.fields)


def test_month_of_a_multiplex_stays_inside_discords_limit(busy):
    bot, _ = busy
    from app import app, db, Showtime
    with app.app_context():
        rows = Showtime.query.filter(Showtime.start_time > datetime.now()).all()
        db.session.add_all([Showtime(movie_id=s.movie_id, theatre_id=s.theatre_id, start_time=s.start_time + timedelta(days=DAYS * w))
                            for s in rows for w in (1, 2, 3)])
        db.session.commit()
    e = post(bot, days=30)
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


def seen(it):
    return ' '.join(f.value for k, c, kw in it.sent if kw.get('embed') for f in kw['embed'].fields)


@pytest.mark.parametrize('guild, named', [(900, True), (777, False), (555, False)])
def test_a_buttons_club_is_its_servers(plans, guild, named):
    """Pick a film under /find: the home club's plans show in its server, not
    in Film Friends' (777) or a server with no club (555), not even as a count."""
    from features.schedule import FindPickSelect
    it = press(FindPickSelect, 'find:pick', FakeInteraction(uid=803, guild_id=guild), values=[str(plans.film)])
    assert 'AFI' in seen(it)
    assert (plans.hal in seen(it) or 'on the site' in seen(it)) is named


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

def test_a_typed_date_is_read_or_refused_never_ignored(busy):
    bot, ids = busy
    e = post(bot, date=f'{ids.day.strftime("%A")} {ids.day.month}/{ids.day.day}', theatre='afi')
    assert [f.name for f in e.fields] == [heading(ids.day)]
    for cmd, kw in ((bot.showtimes, {}), (bot.movie, {'title': 'THE RARE ONE'})):
        it = FakeInteraction()
        run(cmd.callback(it, date='whenever', **kw))
        [(kind, content, kw)] = it.sent                                          # privately: nothing public was started
        assert kind == 'message' and kw['ephemeral'] and content.startswith("I couldn't read “whenever” as a date.")


@pytest.mark.parametrize('typed, day', [
    ('2026-12-25', (2026, 12, 25)), ('today', (2026, 12, 22)), ('Tonight', (2026, 12, 22)), ('tomorrow', (2026, 12, 23)),
    ('Friday', (2026, 12, 25)), ('tue', (2026, 12, 22)), ('12/25', (2026, 12, 25)), ('1/3', (2027, 1, 3)), ('12/25/26', (2026, 12, 25)),
    ('Dec 25th', (2026, 12, 25)), ('december 25', (2026, 12, 25)), ('Fri, Dec 25', (2026, 12, 25)), ('2/30', None), ('soon', None), ('', None)])
def test_dates_people_type(monkeypatch, typed, day):
    from datetime import date
    from features import shared
    monkeypatch.setattr(shared, 'club_now', lambda *a: datetime(2026, 12, 22, 15, 0))          # a Tuesday
    assert shared.parse_day(typed) == (date(*day) if day else None)


def test_an_end_date_starts_from_the_first_one(busy):
    bot, ids = busy
    first = (datetime.now() + timedelta(days=20)).date().isoformat()                             # nothing is playing by then
    for cmd in (bot.showtimes, bot.movie, bot.rsvp):
        it = FakeInteraction()
        it.namespace = NS(date=first, end=None, theatre=None, title=None)
        picks = [c.value for c in run(cmd._params['end'].autocomplete(it, ''))]
        assert picks and min(picks) == first, cmd.name


def test_rsvp_without_a_picked_screening_is_answered_privately(busy):
    bot, _ = busy
    for typed in (None, 'THE RARE ONE'):
        it = FakeInteraction()
        run(bot.rsvp.callback(it, showtime=typed))
        [(kind, content, kw)] = it.sent
        assert kind == 'message' and kw['ephemeral'] and 'Pick a screening' in content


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


def test_any_film_has_a_card_with_the_watchlist_on_it(dune):
    bot, mid = dune
    it = FakeInteraction(uid=501, name='ana')
    run(bot.movie.callback(it, title=f'movie:{mid}'))
    kw = it.last[2]
    assert kw['embed'].title == 'DUNE' and kw['embed'].footer.text == 'Not playing in the next 30 days'
    assert buttons(kw) == {'+ Watchlist': f'film:add:{mid}'}

    tap = press(bot.WatchlistButton, f'film:add:{mid}', FakeInteraction(uid=501, name='ana'))
    said, ask = tap.sent[1:]                                                       # then how to hear about it, once
    assert said[1] == '**DUNE** is on your watchlist.' and said[2]['ephemeral'] and ask[1] == bot.ASK_ALERTS
    again = press(bot.WatchlistButton, f'film:add:{mid}', FakeInteraction(uid=501, name='ana'))
    assert again.last[1] == '**DUNE** is already on your watchlist.'                # a second tap never takes it off
    off = buttons(again.last[2])
    assert off == {'Take it off': f'film:remove:{mid}'}
    assert press(bot.WatchlistButton, off['Take it off'], FakeInteraction(uid=501, name='ana')).last[1] == '**DUNE** is off your watchlist.'


def test_every_card_for_one_film_has_it(busy):
    bot, ids = busy
    it = FakeInteraction(uid=501, name='ana')
    run(bot.movie.callback(it, title='THE RARE ONE'))
    assert buttons(it.last[2]) == {'+ Watchlist': f'film:add:{ids.rare_film}'} and not it.last[2]['embed'].footer.text
    it = FakeInteraction(data={'values': [str(ids.rare_film)]})
    run(bot.FindPickSelect().callback(it))
    assert buttons(it.last[2])['+ Watchlist'] == f'film:add:{ids.rare_film}'
    it = FakeInteraction()
    run(bot.find.callback(it, type='surprise', when=NS(value='2weeks')))
    assert '+ Watchlist' in buttons(it.last[2])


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


def test_a_film_nobody_knows_is_said_privately(dune):
    bot, _ = dune
    for typed, says in (('movie:999999', "I don't know that film."), ('xyzzy plugh', "I don't know a film called **xyzzy plugh**.")):     # never the code
        it = FakeInteraction()
        run(bot.movie.callback(it, title=typed))
        assert it.last[1].startswith(says) and it.last[2]['ephemeral']
    assert press(bot.WatchlistButton, 'film:add:999999', FakeInteraction(uid=501, name='ana')).last[1] == "That film isn't listed anymore."


def test_not_playing_there_says_where_you_looked(busy):
    bot, ids = busy
    it = FakeInteraction()
    run(bot.movie.callback(it, title='THE RARE ONE', theatre='suns'))
    assert it.last[2]['embed'].title == 'THE RARE ONE' and it.last[2]['embed'].footer.text == 'Not playing at suns in the next 30 days'
