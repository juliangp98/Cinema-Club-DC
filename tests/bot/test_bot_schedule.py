"""The schedule in Discord on a busy week: /showtimes, /movie and the pickers
look through every showing (a week here holds about 2,000), say what they left
out, stay inside Discord's limits, and show a club's plans only in its server."""
from datetime import datetime, timedelta
from types import SimpleNamespace as NS

import pytest

from helpers import FakeInteraction, H, all_linked_present, client, press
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
    assert 'THE RARE ONE' in [c.value for c in run(bot.movie._params['title'].autocomplete(it, 'rare'))]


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
    for cmd, kw in ((bot.showtimes, {}), (bot.movie, {'title': 'THE RARE ONE'}), (bot.watch, {'action': NS(value='show')})):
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
    for cmd in (bot.showtimes, bot.movie, bot.rsvp, bot.watch):
        it = FakeInteraction()
        it.namespace = NS(date=first, end=None, theatre=None, title=None, action='show')
        picks = [c.value for c in run(cmd._params['end'].autocomplete(it, ''))]
        assert picks and min(picks) == first, cmd.name


def test_rsvp_without_a_picked_screening_is_answered_privately(busy):
    bot, _ = busy
    for typed in (None, 'THE RARE ONE'):
        it = FakeInteraction()
        run(bot.rsvp.callback(it, showtime=typed))
        [(kind, content, kw)] = it.sent
        assert kind == 'message' and kw['ephemeral'] and 'Pick a screening' in content


# ─── /watch ──────────────────────────────────────────────────────────────────

def watch(bot, action, uid=501, **kw):
    it = FakeInteraction(uid=uid, name='ana')
    run(bot.watch.callback(it, action=NS(value=action), **kw))
    return it


@pytest.fixture
def dunes(bot):
    """Two Dunes in the catalog; Ana (501) is watching for the second."""
    from app import app, db, Movie
    with app.app_context():
        db.session.add_all([Movie(title='DUNE', release_year='1984'), Movie(title='DUNE: PART TWO', release_year='2024')])
        db.session.commit()
    watch(bot, 'add', title='DUNE: PART TWO')
    return bot


def test_remove_means_the_one_on_your_list(dunes):
    assert watch(dunes, 'remove', title='dune').last[1] == 'Removed **DUNE: PART TWO** from your watchlist.'
    it = watch(dunes, 'remove', title='dune')
    assert it.last[1] == "**DUNE** wasn't on your watchlist." and it.last[2]['ephemeral']


def test_remove_suggests_your_watchlist(dunes):
    it = FakeInteraction(uid=501, name='ana')
    it.namespace = NS(action='remove')
    assert [c.value for c in run(dunes.watch._params['title'].autocomplete(it, ''))] == ['DUNE: PART TWO']


def test_watch_says_what_it_couldnt_find(dunes):
    it = watch(dunes, 'add', title='movie:999999')                                # the list's code for a film, never shown
    assert it.last[1].startswith("Couldn't find that film.")
    it = watch(dunes, 'show', member='Bobb')                                      # typed, not picked: used to show your own list
    [(kind, content, kw)] = it.sent
    assert kind == 'message' and kw['ephemeral'] and content.startswith("I don't know who “Bobb” is.")
