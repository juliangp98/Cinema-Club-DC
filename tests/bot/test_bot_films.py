"""/films, as someone in Discord meets it: what's on, finding a film, theatres, a film,
a showing, and your plans. The real bot on the real backend, one press at a time."""
import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace as NS

import discord
import pytest

from discord_phone import Phone, Room
from helpers import H, all_linked_present, client

ANA, BO = 7101, 7102
SAME_TIME = (datetime.now() + timedelta(days=2)).replace(hour=21, minute=30, second=0, microsecond=0)


@pytest.fixture
def town(bot):
    """PSYCHO at AFI in two days (Bo's going) and at Alamo in three; HEAT (sold out) and DUNE tomorrow;
    STALKER isn't playing; TOKYO STORY only in New York. Ana and Bo are in the server."""
    from app import app, db, Group, GroupMembership, Movie, RSVP, Showtime, Theatre, User
    from features import posting
    asyncio.run(posting.load_kinds())
    ids = {}
    with app.app_context():
        for title, year, genres in (('PSYCHO', '1960', 'horror,thriller'), ('HEAT', '1995', 'crime'), ('DUNE', '2021', 'science fiction'),
                                    ('STALKER', '1979', 'science fiction'), ('TOKYO STORY', '1953', 'drama')):
            film = Movie(title=title, release_year=year, director='Somebody', runtime_minutes=100, genres=genres, description='A film.', tmdb_id=9000 + len(ids))
            db.session.add(film)
            db.session.flush()
            ids[title] = film.id

        def show(key, title, theatre, at, **kw):
            s = Showtime(movie_id=ids[title], theatre_id=Theatre.query.filter_by(slug=theatre).first().id, start_time=at, end_time=at + timedelta(hours=2), **kw)
            db.session.add(s)
            db.session.flush()
            ids[key] = s.id
        show('psycho', 'PSYCHO', 'afi', SAME_TIME, format_label='35mm')
        show('later', 'PSYCHO', 'alamo-dc', SAME_TIME + timedelta(days=1))
        show('heat', 'HEAT', 'alamo-dc', SAME_TIME - timedelta(days=1), is_sold_out=True)
        show('dune', 'DUNE', 'afi', SAME_TIME - timedelta(days=1, hours=2))
        show('past', 'STALKER', 'afi', SAME_TIME - timedelta(days=4))
        people = [User(name=n, email=f'{n}@x.test', is_active=True, discord_user_id=str(u)) for n, u in (('Ana', ANA), ('Bo', BO))]
        db.session.add_all(people)
        db.session.flush()
        db.session.add_all([GroupMembership(user_id=u.id, group_id=1, role='member', status='active') for u in people])
        db.session.add(RSVP(user_id=people[1].id, showtime_id=ids['psycho'], group_id=1, status='going'))
        ids['club'] = db.session.get(Group, 1).name
        db.session.commit()
    all_linked_present()
    return NS(bot=bot, **ids)


def phone(name='ana', uid=ANA, **kw):
    return Phone(name, uid=uid, **kw)


def films(who, **options):
    from features import films as f
    return who.type(f.films, **options)


def share(uid, choice):
    """Their own Always or Never for plans, as they'd set it on the site."""
    from app import app, db, User
    from sharing import set_share_pref
    with app.app_context():
        set_share_pref(User.query.filter_by(discord_user_id=str(uid)).first(), 'rsvp', choice)
        db.session.commit()


def club_says(**kinds):
    """The club's Where answers start."""
    from features import shared
    shared._servers[900]['show'] = kinds


def status(uid, showtime_id):
    from app import app, RSVP, User
    with app.app_context():
        r = RSVP.query.join(User).filter(User.discord_user_id == str(uid), RSVP.showtime_id == showtime_id).first()
        return r and r.status


def test_the_start_has_the_four_ways_in(town):
    ana = films(phone())
    assert ana.menu.private and ana.channel.up == []
    assert ana.labels == ["What's on", 'Find', 'Theatres', 'My plans', 'Back', 'Home', 'Calendar']


def test_whats_on_and_everything_that_narrows_it(town):
    ana = films(phone()).press("What's on")
    assert ana.embed.title == "What's on in the next 7 days"
    assert all(t in ana.text for t in ('PSYCHO', 'HEAT', 'DUNE')) and 'TOKYO' not in ana.text
    ana.pick('Where', 'AFI Silver Theatre')
    assert 'AFI' in ana.embed.title and 'HEAT' not in ana.text and 'DUNE' in ana.text
    ana.pick('Where', 'All our theatres').press('Tickets: all')
    assert 'tickets available' in ana.embed.title and 'HEAT' not in ana.text and 'DUNE' in ana.text
    ana.press('Tickets: available')
    assert 'sold out' in ana.embed.title and 'HEAT' in ana.text and 'DUNE' not in ana.text
    ana.press('Tickets: sold out').press("Someone's going: off")
    assert ana.embed.title == "Who's going in the next 7 days" and 'PSYCHO' in ana.text and 'Bo' in ana.text and 'DUNE' not in ana.text
    ana.press("Someone's going: on").press('Pick dates').fill(first=SAME_TIME.strftime('%-m/%-d'))
    assert ana.embed.title == f"What's on {SAME_TIME.strftime('%a %-m/%-d')}" and 'PSYCHO' in ana.text and 'DUNE' not in ana.text
    ana.press('Pick dates').fill(first=SAME_TIME.strftime('%-m/%-d'), last=(SAME_TIME + timedelta(days=1)).strftime('%-m/%-d'))
    assert ' to ' in ana.embed.title and 'ALAMO' in ana.text
    ana.press('Pick dates').fill(first='sometime')
    assert "couldn't read “sometime”" in ana.words and ' to ' in ana.embed.title                    # and it's still where it was
    ana.press('Coming soon')
    assert ana.embed.title.startswith('Coming soon') and "Someone's going: off" not in ana.labels
    assert ana.press("What's playing").embed.title.startswith("What's on")


def test_a_film_from_a_list_to_a_showing_and_back(town):
    ana = films(phone()).press("What's on").pick('Pick a film', 'PSYCHO')
    assert ana.embed.title == 'PSYCHO' and '35mm' in ana.text and 'Bo' in ana.text
    said = dict(ana.options('Pick a showing'))
    assert list(said.values()) == [str(town.psycho), str(town.later)] and SAME_TIME.strftime('%a %-m/%-d, 9:30 PM') in next(iter(said))
    ana.pick('Pick a showing', str(town.psycho))
    assert ana.embed.title == 'PSYCHO' and 'Going (1)' in ana.text and 'Bo' in ana.text
    assert ana.labels[:3] == ['Going', 'Maybe', "Can't go"] and {'Discuss', "Ask who's in", 'About the film', 'Add to calendar'} <= set(ana.labels)
    ana.press('Back')
    assert 'Film page' in ana.labels
    assert ana.press('Back').embed.title.startswith("What's on")


@pytest.mark.parametrize('said', ['psycho', 'PSYCHO', 'psy'])
def test_a_film_by_its_name(town, said):
    ana = films(phone(), film=said)
    assert ana.embed.title == 'PSYCHO' and ana.at == f'film?f={town.PSYCHO}'                          # found once: its buttons hold the film itself


def test_a_film_that_isnt_playing_has_its_card_too(town):
    ana = films(phone(), film=f'movie:{town.STALKER}')
    assert ana.embed.title == 'STALKER' and ana.embed.footer.text == 'Not playing in the next 30 days'
    assert '[Pick a showing]' not in ana.labels and '+ Watchlist' in ana.labels
    ana.press('+ Watchlist')
    assert ana.words == '**STALKER** is on your watchlist.' and 'Take it off my watchlist' in ana.labels
    assert any('watchlist' in p.text and 'DM me' in p.labels for p in ana.also)                       # asked once how to hear, after the screen's drawn
    ana.press('Take it off my watchlist')
    assert 'is off your watchlist' in ana.words and '+ Watchlist' in ana.labels and len(ana.also) == 1
    assert "don't know a film called **zzqx**" in films(phone(), film='zzqx').text
    assert 'Pick one from the list' in films(phone(), film='movie:999999').text


def test_a_film_on_some_dates_at_one_theatre(town):
    ana = films(phone(), film='psycho', when=SAME_TIME.strftime('%-m/%-d'), theatre='afi')
    assert [v for _, v in ana.options('Pick a showing')] == [str(town.psycho)]
    assert {str(SAME_TIME.date()), str((SAME_TIME + timedelta(days=1)).date())} & {v for _, v in ana.options('When')}      # the days it's on
    said = [label for label, _ in ana.options('When')]
    assert len(set(said)) == len(said)                                                       # tomorrow by its date: "Tomorrow" is in the list already
    assert {v for _, v in ana.options('Where')} >= {'-', 't.afi'} and 't.suns' not in {v for _, v in ana.options('Where')}   # and where
    assert ana.press('Pick dates').fill(first='tonight').embed.footer.text.startswith('Not playing')


# ─── What you type goes to the right screen ───────────────────────────────────

@pytest.mark.parametrize('typed, title', [
    ({}, 'Films'), ({'when': 'this weekend'}, "What's on this weekend"), ({'when': 'tonight', 'theatre': 'afi'}, "What's on tonight · AFI"),
    ({'theatre': 'afi'}, 'AFI Silver'), ({'theatre': 'silver'}, 'AFI Silver'), ({'film': 'dune'}, 'DUNE')])
def test_what_you_fill_in_picks_the_screen(town, typed, title):
    assert title in films(phone(), **typed).embed.title


def test_what_it_cant_read_is_said_privately_and_nothing_is_guessed(town):
    ana = films(phone(), when='whenever')
    assert ana.menu is None and "couldn't read “whenever”" in ana.also[0].text and ana.channel.up == []
    assert "don't know that theatre" in films(phone(), theatre='the moon').also[0].text


@pytest.mark.parametrize('typed, w', [
    ('Tonight', 'tonight'), ('this weekend', 'weekend'), ('Next 7 days', 'week'), ('2weeks', '2weeks'), ('2027-03-05', '2027-03-05'), ('3/5/2027', '2027-03-05'),
    ('3/5/2027 to 3/8/2027', '2027-03-05.2027-03-08'), ('3/5/2027-3/8/2027', '2027-03-05.2027-03-08'), ('2027-03-05.2027-03-08', '2027-03-05.2027-03-08'),
    ('3/5/2027 – 3/5/2027', '2027-03-05'), ('soon', None), ('3/5/2027 to whenever', None), ('to', None)])
def test_when_as_people_type_it(bot, typed, w):
    from features import films as f
    assert f.read_when(typed) == w


@pytest.mark.parametrize('now, w, start, end', [
    ('2026-12-23T18:00', 'tonight', '2026-12-23T18:00:00', '2026-12-24T05:00:00'),
    ('2026-12-24T01:00', 'tonight', '2026-12-24T01:00:00', '2026-12-24T05:00:00'),                    # past midnight it's still tonight
    ('2026-12-23T18:00', 'weekend', '2026-12-25T17:00:00', '2026-12-27T23:59:59'),
    ('2026-12-25T18:00', 'weekend', '2026-12-25T18:00:00', '2026-12-27T23:59:59'),
    ('2026-12-27T12:00', 'weekend', '2026-12-27T12:00:00', '2026-12-27T23:59:59'),
    ('2026-12-23T18:00', 'tomorrow', '2026-12-24T00:00:00', '2026-12-24T23:59:59'),
    ('2026-12-23T18:00', '2026-12-30.2026-12-31', '2026-12-30T00:00:00', '2026-12-31T23:59:59')])
def test_what_each_window_covers(bot, monkeypatch, now, w, start, end):
    from features import films as f, shared
    monkeypatch.setattr(f, 'club_now', lambda: datetime.fromisoformat(now))
    monkeypatch.setattr(shared, 'club_now', lambda: datetime.fromisoformat(now))
    assert f.window(w)[:2] == (start, end)


def test_the_suggestions_follow_what_is_filled_in(town):
    from features import films as f

    def suggest(option, said='', **filled):
        it = NS(namespace=NS(**{'film': None, 'theatre': None, 'when': None, **filled}))
        return {c.value: c.name for c in asyncio.run(f.films._params[option].autocomplete(it, said))}
    assert f'movie:{town.PSYCHO}' in suggest('film', 'psyc') and 'PSYCHO' in suggest('film')
    assert set(suggest('theatre', film=f'movie:{town.DUNE}')) == {'afi'}
    assert 'afi' in suggest('theatre', 'silver') and 'suns' not in suggest('theatre', 'silver')
    days = suggest('when', film=f'movie:{town.DUNE}')
    assert [v for v in days if v[0] == '2'] == ['2weeks', str((SAME_TIME - timedelta(days=1)).date())] and 'tonight' in days
    assert list(suggest('when', 'weekend')) == ['weekend']
    assert list(suggest('when', '3/5/2027 to 3/8/2027')) == ['2027-03-05.2027-03-08'] and suggest('when', 'blah') == {}


# ─── Find ─────────────────────────────────────────────────────────────────────

def test_find_by_kind_mood_genre_or_words(town):
    ana = films(phone()).press('Find')
    assert ana.labels[:5] == ['For you', 'My watchlist', 'Surprise me', 'Search', 'By name']
    ana.pick('A genre', 'Horror').pick('Where', 't.afi').pick('When', 'month')
    assert 'PSYCHO' in ana.text and 'DUNE' not in ana.text and '1 film match' in ana.text
    assert ana.press('Search in these').fill(q='nobody').embed.description.startswith('Nothing matches')
    assert 'PSYCHO' in ana.press('Search in these').fill(q='psycho').text
    ana.pick('Pick a film', 'PSYCHO (1960)')
    assert ana.embed.title == 'PSYCHO'
    ana.press('Home').press('Films').press('Find').press('Search').fill(q='dune')
    assert 'DUNE' in ana.text and 'PSYCHO' not in ana.text
    for kind in ('A kind of film', 'A mood'):
        for label, value in films(phone()).press('Find').options(kind):
            assert films(phone()).press('Find').pick(kind, value).embed.title, label


def test_words_too_long_for_a_button_are_cut_not_refused(town):
    ana = films(phone()).press('Find').pick('A genre', 'Science Fiction').press('Search in these').fill(q='%&=?|~' * 9)
    for says, longest in (('When', 'weekend'), ('Where', max((v for _, v in ana.options('Where')), key=len))):
        ana.pick(says, longest)
        assert 'Try again' not in ana.labels, ana.text
    assert films(phone(), film='x' * 200).embed.description.startswith("I don't know a film called")


def test_a_film_by_name_playing_or_not(town):
    from app import app, db, Movie, Showtime
    with app.app_context():
        things = [Movie(title=f'THE THING {n}', release_year='1982', tmdb_id=9100 + n) for n in range(3)]
        db.session.add_all(things)
        db.session.flush()
        db.session.add_all([Showtime(movie_id=m.id, theatre_id=1, start_time=SAME_TIME - timedelta(days=9)) for m in things])
        db.session.commit()
    ana = films(phone()).press('Find').press('By name').fill(q='stalker')
    assert ana.embed.title == 'STALKER'                                                                # only one: straight to it
    ana.press('Home').press('Films').press('Find').press('By name').fill(q='the thing')
    assert ana.embed.title == 'Films called “the thing”' and len(ana.options('Pick a film')) == 3
    assert "don't know a film" in ana.press('Another name').fill(q='zzqx').text


def test_alert_me_saves_the_search(town):
    ana = films(phone()).press('Find').pick('A genre', 'Horror').press('Alert me')
    assert 'Saved **' in ana.words and 'already; those won\'t alert' in ana.words and 'Horror' in ana.embed.title
    assert any('DM me' in p.labels for p in ana.also)
    from app import app, SavedSearch
    with app.app_context():
        assert SavedSearch.query.one().params_json.count('horror') == 1


def test_your_picks_and_your_watchlist_are_only_for_you(town):
    from features import films as f, menu, posting
    films(phone(), film='psycho').press('+ Watchlist')
    ana = films(phone()).press('Find').press('My watchlist')
    assert 'PSYCHO' in ana.text and 'Post it here' not in ana.labels
    assert 'Post it here' not in films(phone()).press('Find').press('For you').labels
    assert menu._places['foryou'].kind is None and menu._places['plans'].kind is None
    with pytest.raises(menu.Sorry):
        asyncio.run(f.found_card(menu.Public('found?k=mine'), k='mine'))
    club_says(lists='channel')
    assert posting.start(NS(guild_id=900, channel=None, channel_id=1), 'lists') == 'channel'
    from features.menu import open as open_menu
    it = phone()._interaction()
    asyncio.run(open_menu(it, 'found', NS(value='channel'), k='mine'))
    assert it.channel.up == []                                                                        # even asked for


def taste(uid, genres):
    import taste as t
    from app import app, User
    with app.app_context():
        t.update(User.query.filter_by(discord_user_id=str(uid)).first(), {'genres': genres})


def test_for_you_says_why(town):
    ana = films(phone()).press('Find').press('For you')
    assert 'in Settings on the site' in ana.text and '/me?tab=settings&page=taste' in ana.text                   # nothing to go on yet: how to say
    assert 'genres under Taste' in ana.text and ana.press('Taste').at == 'taste' and ana.press('Back').at == 'foryou'
    taste(ANA, ['horror'])
    ana = films(phone()).press('Find').press('For you')
    assert 'Taste' not in ana.labels
    assert 'PSYCHO' in ana.text and '*Horror*' in ana.text and '1 for you in the next two weeks' in ana.text
    ana.pick('When', 'week').pick('Where', 't.afi')
    assert 'PSYCHO' in ana.text and 'this week' in ana.text
    ana.pick('Where', 't.suns')
    assert 'Nothing for you' in ana.text


def test_your_picks_at_a_theatre_stay_off_its_card(town):
    taste(ANA, ['horror'])
    ana = films(phone(), theatre='afi')
    assert 'For you here' in ana.text
    ana.press('Post it here')
    assert 'For you here' not in ana.channel.up[0].text and 'PSYCHO' in ana.channel.up[0].text and 'For you here' in ana.text


def test_coming_soon(town):
    from app import app, db, Announcement, Movie, Theatre
    with app.app_context():
        m = Movie(title='COMING THING', release_year='2026')
        db.session.add(m)
        db.session.flush()
        db.session.add(Announcement(movie_id=m.id, theatre_id=Theatre.query.filter_by(slug='afi').first().id, expected_on=SAME_TIME.date(),
                                    last_seen_at=datetime.utcnow(), url='https://afi.test/coming'))
        db.session.commit()
    ana = films(phone()).press("What's on").press('Coming soon')
    assert 'COMING THING (2026)' in ana.text and 'PSYCHO' not in ana.text and 'watchlist' in ana.text
    ana.pick('Pick a film', 'COMING THING (2026)')
    assert ana.embed.title == 'COMING THING' and '+ Watchlist' in ana.labels


def test_when_the_backend_is_down_only_you_hear_it(town, monkeypatch):
    """A film's card starts in the channel; a failure never does."""
    from features import shared

    async def down(*a, **k):
        raise OSError('down')
    monkeypatch.setattr(shared.api, 'get', down)
    ana = films(phone(), film='psycho')
    assert ana.channel.up == [] and 'Try again' in ana.labels + [label for p in ana.also for label in p.labels]


def test_one_at_random_until_there_are_none(town):
    from app import app, db, Showtime
    with app.app_context():                                       # only our three
        ours = [town.PSYCHO, town.HEAT, town.DUNE]
        Showtime.query.filter(Showtime.movie_id.notin_(ours)).update({'is_cancelled': True}, synchronize_session=False)
        db.session.commit()
    ana = films(phone()).press('Find').press('Surprise me').pick('When', 'week')
    had = {ana.embed.title, ana.press('Spin again').embed.title}
    assert had == {'PSYCHO (1960)', 'DUNE (2021)'} and ana.words == ''                           # never one already shown (HEAT's sold out)
    title = ana.embed.title
    ana.press('Spin again')
    assert 'No more' in ana.words and ana.embed.title == title and 'Spin again' in ana.labels
    ana.press('Post it here')
    assert ana.channel.up[0].embeds[0].title == title and 'From Ana' in ana.channel.up[0].text         # the one they had, not another


def test_nothing_to_spin(town):
    from app import app, db, Showtime
    with app.app_context():
        Showtime.query.update({'is_cancelled': True})
        db.session.commit()
    ana = films(phone()).press('Find').press('Surprise me')
    assert "Nothing's playing tonight" in ana.text and '[When]' in ana.labels and 'Post it here' not in ana.labels


# ─── Theatres ─────────────────────────────────────────────────────────────────

def test_a_theatre_and_whats_on_there(town):
    ana = films(phone()).press('Theatres')
    assert 'AFI Silver' in ana.text
    ana.pick('Pick a theatre', 'afi')
    assert 'AFI' in ana.embed.title and {'Map', 'Theatre page', "What's on here"} <= set(ana.labels)
    assert 'PSYCHO' in ana.press("What's on here").text and 'HEAT' not in ana.text


def test_another_city(town):
    from app import app, db, Showtime, Theatre
    from features import shared
    with app.app_context():
        nyc = Theatre.query.filter_by(city='nyc').first()
        if not nyc:
            pytest.skip('one city in this snapshot')
        db.session.add(Showtime(movie_id=town.STALKER, theatre_id=nyc.id, start_time=SAME_TIME))
        db.session.commit()
        slug, name = nyc.slug, nyc.name
    asyncio.run(shared.refresh_servers())
    shared._servers[900] = {'group_id': 1, 'channel_id': None, 'home': True, 'city': 'dc'}
    ana = films(phone()).press("What's on").pick('Where', 'c.nyc')
    assert 'New York' in ana.embed.title and 'STALKER' in ana.text and 'PSYCHO' not in ana.text and "Someone's going: off" not in ana.labels
    ana.pick('Where', f't.{slug}').pick('Pick a film', 'STALKER')
    assert ana.embed.title == 'STALKER' and ana.options('Pick a showing')
    assert name in films(phone()).press('Theatres').pick('City', 'New York').text
    ana.press('Home').press('Films').press('Find').pick('A genre', 'Science Fiction').pick('Where', 'c.nyc')
    assert 'STALKER' in ana.text and 'DUNE' not in ana.text


# ─── A showing ────────────────────────────────────────────────────────────────

def to_showing(who, town, key='psycho'):
    return who.open('show', s=getattr(town, key))


def test_going_is_yours_until_you_post_it(town):
    room = Room(cid=55)
    ana = to_showing(phone(channel=room), town)
    assert not any('Tell' in label for label in ana.labels) and 'Post it here' not in ana.labels       # nothing to switch off, nothing to post
    ana.press('Going')
    assert status(ANA, town.psycho) == 'going' and "**You're going.**" in ana.text and "It's in the channel" not in ana.text
    assert room.up == [] and 'Post it here' in ana.labels
    ana.press('Post it here')
    assert "**You're going.** It's in the channel." in ana.text
    [line] = room.up
    assert 'Ana' in line.text and 'PSYCHO' in line.text and 'going' in line.text
    assert "I'm in too" in line.labels and 'See it' in ana.labels and 'Take it down' in ana.labels
    ana.press('Maybe')
    assert len(room.up) == 1 and 'might' in room.up[0].text                                            # one line, changed
    ana.press("Can't go")
    assert room.up == [] and status(ANA, town.psycho) == 'not_going' and "You can't make it." in ana.text
    ana.press('Going')
    assert room.up == []                                                                               # asked again each time
    ana.press('Post it here')
    assert len(room.up) == 1
    ana.press('Take it down')
    assert room.up == [] and ana.words == 'Taken down.' and status(ANA, town.psycho) == 'going'        # still going
    ana.press('Post it here')
    assert len(room.up) == 1 and 'See it' in ana.labels


def test_im_in_too_and_the_digest_are_private_too(town):
    from features import threads
    ana = to_showing(phone(), town).press('Going').press('Post it here')
    line = ana.channel.up[0]
    bo = phone('bo', BO, channel=ana.channel).press("I'm in too", on=line)
    assert len(ana.channel.up) == 1 and bo.menu.private and "You're going." in bo.text
    bo.press('Post it here')
    assert len(ana.channel.up) == 2 and 'Bo' in ana.channel.up[1].text
    digest = old(ana, threads.im_in(town.later, 'Going · PSYCHO'))
    ana.press('Going · PSYCHO', on=digest)
    assert len(ana.channel.up) == 2 and status(ANA, town.later) == 'going' and 'Post it here' in ana.labels


def test_cant_go_is_never_said(town):
    share(ANA, 'always')
    ana = to_showing(phone(), town).press("Can't go")
    assert ana.channel.up == [] and status(ANA, town.psycho) == 'not_going'


@pytest.mark.parametrize('own, club, says, told', [
    ('ask', None, None, 0), ('ask', 'me', None, 0), ('ask', 'channel', 'yes', 1),
    ('never', None, None, 0), ('never', 'channel', None, 0), ('always', None, 'yes', 1), ('always', 'me', 'yes', 1)])
def test_whose_choice_wins(town, own, club, says, told):
    share(ANA, own)
    if club:
        club_says(rsvp=club)
    ana = to_showing(phone(), town)
    assert [x for x in ana.labels if 'Tell' in x] == ([f'Tell the channel: {says}'] if says else [])    # it says so first
    assert len(ana.press('Going').channel.up) == told
    ana = to_showing(phone(), town, 'later')                                                           # and this time's pick beats them all
    if says:
        ana.press('Tell the channel: yes')
        assert 'Tell the channel: no' in ana.labels and ana.press('Going').channel.up == []
    else:
        assert len(ana.press('Going').press('Post it here').channel.up) == 1


def test_someone_who_never_shares_presses_im_in_too(town):
    share(BO, 'never')
    club_says(rsvp='channel')
    ana = to_showing(phone(), town).press('Going')
    line = ana.channel.up[0]
    bo = phone('bo', BO, channel=ana.channel).press("I'm in too", on=line)
    assert len(ana.channel.up) == 1 and bo.menu.private and "You're going." in bo.text and 'Post it here' in bo.labels
    share(BO, 'ask')
    phone('bo', BO, channel=ana.channel).press("I'm in too", on=line)
    assert len(ana.channel.up) == 2 and 'Bo' in ana.channel.up[1].text


def test_in_a_dm_nothing_is_said_anywhere(town):
    share(ANA, 'always')
    ana = to_showing(phone(guild_id=None), town)
    assert not any('Tell' in label or 'Ask' in label for label in ana.labels)
    ana.press('Going')
    assert ana.channel.up == [] and status(ANA, town.psycho) == 'going' and 'Post it here' not in ana.labels


def test_a_channel_the_bot_cant_post_in(town):
    ana = to_showing(phone(), town).press('Going')
    ana.channel.closed = True
    ana.press('Post it here')
    assert "can't post in this channel" in ana.words and status(ANA, town.psycho) == 'going' and 'See it' not in ana.labels
    from app import app, DiscordPost
    with app.app_context():
        assert not [p for p in DiscordPost.query.filter_by(kind='rsvp') if p.status in ('pending', 'posted')]       # and it isn't tried again
    ana.channel.closed = False
    ana.press('Post it here')
    assert len(ana.channel.up) == 1


def test_a_thread_is_named_for_what_it_is(town, monkeypatch):
    from features import posting
    monkeypatch.setattr(posting, 'in_thread', lambda it: True)
    assert 'Post in this thread' in to_showing(phone(), town).press('Going').labels
    club_says(rsvp='channel')
    assert 'Tell this thread: yes' in to_showing(phone(), town, 'later').labels


def test_what_the_bot_missed_the_queue_does(town, monkeypatch):
    """The press saved it but the bot stopped before posting: share_loop has it, for the channel it was said in."""
    from features import threads
    from app import app, db, DiscordPost
    r = client().post('/api/internal/rsvp', headers=H, json={'discord_user_id': str(ANA), 'group_id': 1, 'showtime_id': town.psycho,
                                                             'status': 'going', 'say': True, 'channel_id': '55'}).get_json()
    assert [(p['action'], p['channel_id']) for p in r['posts']] == [('post', '55')]
    due = lambda: client().get('/api/internal/discord/posts/due?group_id=1', headers=H).get_json()
    assert due() == []                                                                                 # the press has 30 seconds
    with app.app_context():
        DiscordPost.query.filter_by(kind='rsvp').update({'post_at': datetime.now() - timedelta(seconds=1)})
        db.session.commit()
    there, clubs = Room(cid=55), Room(cid=1)
    monkeypatch.setattr(threads.client, 'get_channel', {55: there}.get)
    from helpers import patch_bot
    patch_bot(channel_for=lambda gid: clubs, connected_clubs=lambda: [(1, 900)])
    asyncio.run(threads.share_loop.coro())
    assert len(there.up) == 1 and clubs.up == [] and due() == []
    client().post('/api/internal/rsvp', headers=H, json={'discord_user_id': str(ANA), 'group_id': 1, 'showtime_id': town.psycho, 'status': 'maybe'})
    asyncio.run(threads.share_loop.coro())
    assert 'might' in there.up[0].text
    there.closed = True
    client().post('/api/internal/rsvp', headers=H, json={'discord_user_id': str(ANA), 'group_id': 1, 'showtime_id': town.psycho, 'status': 'not_going'})
    asyncio.run(threads.share_loop.coro())
    assert due() == [] and len(there.up) == 1                                                          # it can't be taken down there: not tried forever


def test_shared_from_the_site_first(town):
    """Said from the site, it's in the club's channel: Discord changes that line, and doesn't say it twice."""
    from app import app, db, User
    from sharing import queue_rsvp_share, rsvp_posts
    with app.app_context():
        from app import RSVP
        ana_ = User.query.filter_by(discord_user_id=str(ANA)).first()
        db.session.add(RSVP(user_id=ana_.id, showtime_id=town.psycho, group_id=1, status='going'))
        queue_rsvp_share(ana_, town.psycho, 1)
        db.session.commit()
        [p] = rsvp_posts(ana_.id, town.psycho, 1)
        assert p.channel_id is None
    ana = to_showing(phone(), town)
    assert 'Take it down' in ana.labels and 'Tell the channel: yes' not in ana.labels
    ana.press('Maybe')
    with app.app_context():
        assert len(rsvp_posts(User.query.filter_by(discord_user_id=str(ANA)).first().id, town.psycho, 1)) == 1


def test_ask_whos_in(town):
    ana = to_showing(phone(), town).press("Ask who's in").fill(note='Dinner before?')
    [asked] = ana.channel.up
    assert 'Dinner before?' in asked.text and 'PSYCHO' in asked.text and ana.words == 'Asked.' and "Who's in?" in ana.labels
    bo = to_showing(phone('bo', BO), town)
    assert "Ask who's in" not in bo.labels and "Who's in?" in bo.labels                                 # one at a time, and here it is
    bo.press('Going', on=asked)
    said = next(p for p in bo.also if 'Change it' in p.labels)
    assert "You're going to **PSYCHO**" in said.text and '/rsvp' not in said.text


def test_discuss(town, monkeypatch):
    from features import threads
    said = []

    async def ensure(sid, gid=None):
        return NS(jump_url='https://discord.com/t/1', archived=False, id=5), {'card': {'title': 'PSYCHO'}}, True

    async def comment(thread, author, words):
        said.append((author['name'], words))
        return NS(id=9)
    monkeypatch.setattr(threads, 'ensure_thread', ensure)
    monkeypatch.setattr(threads, 'post_comment', comment)
    real = threads.api._send

    async def send(method, path, payload=None, **kw):
        return {} if path.endswith('/discussion/messages') else await real(method, path, payload, **kw)
    threads.api._send = send
    ana = to_showing(phone(), town).press('Discuss').fill()
    assert 'Started the **PSYCHO** thread: https://discord.com/t/1' in ana.words and said == []
    ana.press('Discuss').fill(comment='That shower scene.')
    assert 'Posted in the **PSYCHO** thread' in ana.words and said == [('Ana', 'That shower scene.')]


def test_one_that_started_or_is_gone(town):
    from app import app, db, Showtime
    ana = to_showing(phone(), town, 'past')
    assert 'This one has started.' in ana.text and 'Going' not in ana.labels and 'Discuss' in ana.labels and "Ask who's in" not in ana.labels
    with app.app_context():
        db.session.get(Showtime, town.psycho).is_cancelled = True
        db.session.commit()
    ana = to_showing(phone(), town)
    assert 'cancelled' in ana.text and 'Going' not in ana.labels
    town.nothing = 999999
    assert "isn't on the calendar anymore" in to_showing(phone(), town, 'nothing').text


def test_looking_makes_nobody_an_account_and_going_does(town):
    from app import app, User
    zoe = to_showing(phone('zoe', 7199), town)
    with app.app_context():
        assert not User.query.filter_by(discord_user_id='7199').first()
    zoe.press('Going')
    assert status(7199, town.psycho) == 'going' and "You're going." in zoe.text


def test_your_plans(town):
    ana = films(phone()).press('My plans')
    assert 'Nothing yet' in ana.text and "What's on" in ana.labels and 'Post it here' not in ana.labels
    to_showing(phone(), town).press('Going')
    to_showing(phone(), town, 'dune').press('Maybe')
    ana = films(phone()).press('My plans')
    assert ana.text.index('DUNE') < ana.text.index('PSYCHO') and '(maybe)' in ana.text
    ana.pick('Pick one', 'DUNE').press("Can't go").press('Back')
    assert 'DUNE' not in ana.text and 'PSYCHO' in ana.text


# ─── In the channel ───────────────────────────────────────────────────────────

def test_nobody_who_never_shares_is_named_in_the_channel(town):
    ana = films(phone(), film='psycho', show=NS(value='me'))
    assert 'Bo' in ana.text                                                                             # on your own screen, as on the site
    share(BO, 'never')
    ana.press('Post it here')
    assert 'PSYCHO' in ana.channel.up[0].text and 'Bo' not in ana.channel.up[0].text and 'going: 1 person' in ana.channel.up[0].text
    ana = films(phone()).press("What's on").press('Post it here')
    assert 'Bo' not in ana.channel.up[0].text and 'PSYCHO' in ana.channel.up[0].text


def test_your_own_facts_stay_off_the_card(town):
    to_showing(phone(), town).press('Going')
    ana = films(phone()).press('Find').pick('A genre', 'Horror')
    assert "you're going" in ana.text
    ana.press('Post it here')
    assert "you're going" not in ana.channel.up[0].text and 'PSYCHO' in ana.channel.up[0].text
    ana = films(phone(), film='psycho', show=NS(value='me')).press('+ Watchlist').press('Post it here')
    assert 'Take it off my watchlist' in ana.labels
    assert '+ Watchlist' in ana.channel.up[0].labels                                                    # not "Take it off"


def test_typed_answers_start_where_the_club_says(town):
    assert len(films(phone(), film='psycho').channel.up) == 1                                           # a film's card: everyone sees it
    assert films(phone(), when='week').channel.up == []                       # a list of showtimes: only you
    assert films(phone(), theatre='afi').channel.up == []
    club_says(films='me', lists='channel')
    assert films(phone(), film='psycho').channel.up == [] and len(films(phone(), when='week').channel.up) == 1
    assert len(films(phone(), film='psycho', show=NS(value='channel')).channel.up) == 1
    assert films(phone(), when='week', show=NS(value='me')).channel.up == []
    assert films(phone()).press("What's on").channel.up == []                                           # from a menu, only the button posts


def test_buttons_on_a_card_in_the_channel(town):
    ana = films(phone(), film='psycho')
    card = ana.channel.up[0]
    bo = phone('bo', BO, channel=ana.channel).press('Showtimes', on=card)
    assert bo.menu.private and bo.embed.title == 'PSYCHO' and '[Pick a showing]' in bo.labels and ana.menu is not bo.menu
    bo = phone('bo', BO, channel=ana.channel).press('+ Watchlist', on=card)
    assert bo.words == '**PSYCHO** is on your watchlist.' and bo.embed.title == 'PSYCHO' and len(ana.channel.up) == 1


def test_a_server_with_no_club_still_has_films(town):
    """What's on, Find, theatres and films work anywhere; whatever is about people says how to connect."""
    eve = films(phone('eve', 7300, guild_id=555))
    assert 'My plans' not in eve.labels
    assert 'PSYCHO' in eve.press("What's on").text and 'Bo' not in eve.text and "Someone's going: off" not in eve.labels
    eve.pick('Pick a film', 'PSYCHO')
    assert '[Pick a showing]' not in eve.labels and '+ Watchlist' not in eve.labels and 'Bo' not in eve.text
    find = eve.press('Home').press('Films').press('Find')
    assert find.labels[0] == 'Surprise me' and 'My watchlist' not in find.labels
    assert "I'm in" not in find.press('Surprise me').pick('When', 'month').labels
    for name, args in (('show', {'s': town.psycho}), ('plans', {}), ('foryou', {})):
        assert "isn't connected to a club yet" in phone('eve', 7300, guild_id=555).open(name, **args).text


# ─── Buttons on older messages ────────────────────────────────────────────────

def old(who, item):
    from discord_phone import Post

    async def make():
        view = discord.ui.View(timeout=None)
        view.add_item(item)
        return Post(who.channel, False, content='before', view=view)
    return asyncio.run(make())
    import embeds
    assert '`/films`' in embeds.joined_server_embed().description           # and the hello says so


def test_buttons_from_before_films_open_its_screens(town):
    from features import front_desk, schedule
    ana = phone()
    option = [discord.SelectOption(label='PSYCHO', value=str(town.PSYCHO))]
    ana.pick('Pick a film', str(town.PSYCHO), on=old(ana, schedule.FindPickSelect(option)))
    assert ana.menu.private and ana.embed.title == 'PSYCHO' and ana.channel.up == []
    had = [town.PSYCHO, town.HEAT]
    ana.press('Spin again', on=old(ana, schedule.SpinButton('week', 't.afi', had)))
    assert ana.at.startswith('spin?w=week&p=t.afi') and not ana.embed.title.startswith(('PSYCHO', 'HEAT'))
    listed = old(ana, schedule.FindAlertButton())
    listed.said['embed'] = discord.Embed(title='Horror', url='https://cinemaclubdc.com/browse?genres=horror&theatres=afi')
    ana.press('Alert me', on=listed)
    assert ana.also[0].text.startswith('Saved **') and any('DM me' in p.labels for p in ana.also)
    ana.press('…', on=old(ana, front_desk.DeskButton('tonight')))
    assert "What's on tonight" in ana.text
    ana.press('…', on=old(ana, front_desk.DeskButton('foryou')))
    assert ana.at == 'foryou'


# ─── Nothing lost ─────────────────────────────────────────────────────────────

WERE = {   # every command and option there was → the screen that does it, and what's on it
    'showtimes': ('on', {'w': 'week'}, ['[When]', '[Where]', "Someone's going: off", 'Tickets: all', 'Coming soon', 'Pick dates']),       # days, date, end, theatre + city, going, tickets
    'movie': ('film', {}, ['[When]', '[Where]', 'Pick dates', '+ Watchlist']),                                                            # title, date, end, theatre
    'find': ('found', {'k': 'g.horror'}, ['[When]', '[Where]', 'Search in these', 'Alert me']),                                           # type, when, where + city, search
    'find for you': ('foryou', {}, ['[When]', '[Where]']),
    'find surprise me': ('spin', {'w': 'month'}, ['[When]', '[Where]', 'Spin again']),
    'theatre': ('theatre', {'p': 'afi'}, ['Map', 'Theatre page']),
    'rsvp': ('show', {}, ['Going', 'Maybe', "Can't go"]),                                                                                # showtime, status
    'discuss': ('show', {}, ['Discuss'])}


@pytest.mark.parametrize('was', WERE)
def test_everything_the_old_commands_did(town, was):
    from features import commands
    name, args, has = WERE[was]
    args = {**args, **({'f': town.PSYCHO} if name == 'film' else {'s': town.psycho} if name == 'show' else {})}
    ana = phone().open(name, **args)
    assert set(has) <= set(ana.labels), ana.labels
    old_name = was.split(' ')[0]
    assert not commands.exists(old_name) and '`/films`' in commands.moved(old_name)


def test_every_films_screen_can_be_reached_from_home(town):
    """Press everything, from Home, and see where it goes."""
    from features import front_desk, menu
    ours = {n for n, p in menu._places.items() if p.fn.__module__ == 'features.films' and isinstance(p, menu.Screen)}
    seen = set()
    ana = phone().type(front_desk.cinemabot)
    pages = [ana]
    while pages:
        page = pages.pop()
        at = menu._name(page.at)
        if at in seen:
            continue
        seen.add(at)
        for item in page.menu.items:
            inner = getattr(item, 'item', item)
            to = getattr(item, 'at', None)
            if not isinstance(item, (menu.MenuButton, menu.MenuPick)) or inner.disabled:
                continue
            there = menu._places[menu._name(to)]
            next_ = phone()
            next_.menu = page.menu.__class__(next_.channel, True, **page.menu.said)
            if isinstance(there, menu.Form):
                seen.add(there.name)
                next_.press(inner.label)
                next_.fill(**{'q': {'q': 'film'}, 'look': {'q': 'psycho'}, 'name': {'q': 'e'}}.get(there.name, {}))
            elif isinstance(item, menu.MenuPick):
                next_.pick(inner.placeholder, inner.options[0].value)
            else:
                next_.press(inner.label)
            pages.append(next_)
    assert ours <= seen, ours - seen


def test_how_many_want_it_is_said_once():
    """A kind of film that goes by the club has the count as its reason, and the club's counts come after the reasons."""
    import embeds

    def card(why):
        return {'movie': {'id': 1, 'title': 'ALPHA', 'year': 1950}, 'next': {'start_time': '2026-12-26T21:00:00', 'theatre': 'AFI'},
                'reasons': why, 'club': {'wanted': 2, 'going': 3}, 'when': 'week'}

    def found(why):
        return embeds.find_embed({'films': [card(why)], 'total': 1, 'label': 'A kind', 'browse_path': '/browse'}).description.split('\n')[-1]
    assert found(['2 want to see it']) == '*2 want to see it* · 3 going'
    assert found(['3 going']) == '*3 going* · 2 want it' and found(['35mm']) == '*35mm* · 3 going · 2 want it'
    assert embeds.surprise_embed(card(['35mm', '2 in the club want it'])).description.endswith('**Why:** 35mm · 2 in the club want it · 3 going')


def test_nothing_sold_out_says_so():
    """There are films on: none of them is sold out."""
    import embeds
    from features import films
    assert embeds.schedule_embed({'days': []}, "What's on", empty_text=films.TICKETS['soldout'][2]).description == 'Nothing is sold out for that window.'
    assert embeds.schedule_embed({'days': []}, "What's on").description == 'Nothing on the calendar for that window.' == films.TICKETS[''][2]


def test_a_film_card_does_without_the_clubs_stars(bot, monkeypatch):
    """Whoever isn't in the club can look films up, and has no place in its ranking to see."""
    import asyncio
    from features import films

    class Refuses:
        async def get(self, *a, **k):
            raise type('ApiError', (Exception,), {'status': 403})()
    monkeypatch.setattr(films, 'api', Refuses())
    monkeypatch.setattr(films, 'club', lambda: 1)
    assert asyncio.run(films._ranked({'id': 5}, {'discord_user_id': '1'})) is None
