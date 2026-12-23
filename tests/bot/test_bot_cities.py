"""The bot and cities: each club runs on its city's clock (the Monday digest
at 10 its time, DMs only in the daytime where the member is), theatre choices
put the club's first and label other cities', and `city:` asks about another."""
import asyncio
from datetime import datetime, timedelta

import pytest

from helpers import FakeInteraction, items_of, patch_bot_api, press, setup_db


def run(coro):
    return asyncio.run(coro)


def test_other_cities_theatres_are_labelled():
    patch_bot_api()
    from features import shared
    shared._cities.update(short={'dc': 'DC', 'testville': 'TV'})
    got = {'multi': True, 'theatres': [
        {'name': 'AFI Silver Theatre', 'slug': 'afi', 'city': 'dc', 'yours': True},
        {'name': 'Testville House', 'slug': 'tv-house', 'city': 'testville', 'yours': False}]}

    async def fetch():
        return got
    shared.fetch_theatres, real = fetch, shared.fetch_theatres
    try:
        names = [c.name for c in run(shared.theatre_choices(''))]
        assert names == ['AFI Silver Theatre', 'Testville House (TV)']
        got['multi'] = False                                                   # one city: no labels
        assert [c.name for c in run(shared.theatre_choices('house'))] == ['Testville House']
    finally:
        shared.fetch_theatres = real


def test_the_digest_goes_out_at_ten_on_each_clubs_clock(monkeypatch):
    patch_bot_api()
    from features import alerts
    clocks = {1: datetime(2026, 10, 19, 10, 0), 2: datetime(2026, 10, 19, 9, 0)}    # a Monday; club 2 an hour behind
    posted = []

    async def post(channel, tag_watchers=False):
        posted.append((alerts.club(), tag_watchers))
        return True
    monkeypatch.setattr(alerts, 'connected_clubs', lambda: [(1, 900), (2, 777)])
    monkeypatch.setattr(alerts, 'club_now', lambda gid: clocks[gid])
    monkeypatch.setattr(alerts, 'channel_for', lambda gid: object())
    monkeypatch.setattr(alerts, 'post_digest', post)
    run(alerts.digest_loop.coro())
    assert posted == [(1, True)]
    clocks[2] = datetime(2026, 10, 19, 10, 0)                                         # an hour later, its turn
    clocks[1] = datetime(2026, 10, 19, 11, 0)
    run(alerts.digest_loop.coro())
    assert posted == [(1, True), (2, True)]


def test_dms_wait_for_daytime_where_the_member_is(monkeypatch):
    patch_bot_api()
    from features import alerts
    hours = {'America/New_York': 9, 'America/Chicago': 12}
    monkeypatch.setattr(alerts, 'zone_now', lambda tz: datetime(2026, 10, 19, hours[tz]))
    assert not alerts.awake({'tz': 'America/New_York'}, alerts.ASK_HOURS)              # 9 AM: too early to ask
    assert alerts.awake({'tz': 'America/Chicago'}, alerts.ASK_HOURS)
    assert alerts.awake({'tz': 'America/New_York'}, alerts.ALERT_HOURS)                # alerts from 8


def test_city_asks_about_another_city():
    patch_bot_api()
    from features import shared
    shared.use_club(1)
    shared._servers[900].update(city='dc', tz='America/New_York')
    assert shared.where_args() == {'group_id': 1, 'city': 'dc'}
    assert shared.where_args('dc') == {'group_id': 1, 'city': 'dc'}                  # its own city: the club
    assert shared.where_args('testville') == {'city': 'testville'}                   # another: that city's public view
    assert shared.club_zone(1).key == 'America/New_York'


def test_a_digest_that_couldnt_be_posted_is_tried_again_that_day(monkeypatch):
    patch_bot_api()
    from features import alerts
    clock, works, posted = {1: datetime(2026, 10, 19, 10, 0)}, [False, False, True, True], []

    async def post(channel, tag_watchers=False):
        posted.append(clock[1].hour)
        return works.pop(0)
    monkeypatch.setattr(alerts, 'connected_clubs', lambda: [(1, 900)])
    monkeypatch.setattr(alerts, 'club_now', lambda gid: clock[gid])
    monkeypatch.setattr(alerts, 'channel_for', lambda gid: object())
    monkeypatch.setattr(alerts, 'post_digest', post)
    for hour in range(9, 15):
        clock[1] = datetime(2026, 10, 19, hour, 0)
        run(alerts.digest_loop.coro())
    assert posted == [10, 11, 12]                                              # failed twice, then up: once
    works[:] = [False, True]
    for day, hour in ((26, 10), (27, 11)):                                     # missed all Monday: not on Tuesday
        clock[1] = datetime(2026, 10, day, hour, 0)
        run(alerts.digest_loop.coro())
    assert posted == [10, 11, 12, 10]


@pytest.fixture
def testville(monkeypatch):
    """A second city with its own theatre and two films this week. Returns (bot, their titles)."""
    import cities
    from app import app, db, Movie, Showtime, Theatre
    tv = cities.City('testville', 'Testville', 'TV', 'America/Chicago', 'Testville-area', 41.88, -87.63, areas=())
    monkeypatch.setattr(cities, 'CITIES', cities.CITIES + [tv])
    monkeypatch.setitem(cities._BY_SLUG, 'testville', tv)
    setup_db()
    films = {'PRAIRIE NOIR', 'LAKE EFFECT'}
    with app.app_context():
        house = Theatre(slug='tv-house', name='Testville House', short_name='TV HOUSE', city='testville', is_active=True)
        db.session.add(house)
        db.session.flush()
        for i, title in enumerate(sorted(films)):
            m = Movie(title=title, release_year='1952')
            db.session.add(m)
            db.session.flush()
            db.session.add(Showtime(movie_id=m.id, theatre_id=house.id, start_time=datetime.now() + timedelta(days=1 + i)))
        db.session.commit()
    return patch_bot_api(), films


def custom_ids(it):
    return [i.custom_id or '' for i in items_of(it.last[2]['view']) if hasattr(i, 'custom_id')]


def test_find_and_surprise_stay_in_the_city_you_asked_for(testville):
    from types import SimpleNamespace as NS
    bot, films = testville
    it = FakeInteraction()
    run(bot.find.callback(it, city='testville'))                                 # used to be "group not found"
    assert all(f in it.last[2]['embed'].description for f in films)
    picker = next(i for i in items_of(it.last[2]['view']) if (i.custom_id or '').startswith('find:pick'))
    assert picker.custom_id == 'find:pick:testville'
    it = press(bot.FindPickSelect, picker.custom_id, FakeInteraction(), values=[picker.options[0].value])
    assert 'TV HOUSE' in ' '.join(f.value for f in it.last[2]['embed'].fields)

    it = FakeInteraction()
    run(bot.find.callback(it, type='surprise', when=NS(value='week'), city='testville'))
    spin = next(i for i in custom_ids(it) if i.startswith('sur:'))
    first = it.last[2]['embed'].title
    it = press(bot.SpinButton, spin, FakeInteraction())
    assert spin.endswith(':testville') and it.last[0] == 'edit'
    assert {next(f for f in films if f in t) for t in (first, it.last[2]['embed'].title)} == films


def test_find_works_where_no_club_is_connected(testville):
    from features import shared
    bot, _ = testville
    shared.use_club(None)
    it = FakeInteraction(guild_id=4040)
    run(bot.find.callback(it))
    assert it.last[2].get('embed') and it.last[2]['embed'].title.startswith('🔎')
