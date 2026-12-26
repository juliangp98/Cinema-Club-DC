"""/profile, as people in Discord meet it: your card, stubs, watchlist, taste, Letterboxd,
alerts and site account, and the same of somebody else, with what may go in the channel.
The real bot on the real backend, one press at a time. (What two people have in common is
tested in backend/test_compare.py, and who may post what in backend/test_person_cards.py.)"""
import asyncio
import json
from datetime import datetime, timedelta
from types import SimpleNamespace as NS

import pytest

from discord_phone import Phone, Room
from helpers import client, patch_bot, patch_bot_api, seed_compare_pair

ANA, BO = 7701, 7702


@pytest.fixture
def pair():
    """Ana (7701) and Bo (7702), as in backend/test_compare.py: both were going to SIRÂT three days ago
    and Ana to HAMNET the day before that, and nobody has checked in. Ana's an admin."""
    from app import app, db, GroupMembership
    from features import posting
    ids = seed_compare_pair()
    with app.app_context():
        GroupMembership.query.filter_by(user_id=ids['ana'], group_id=1).one().role = 'admin'
        db.session.commit()
    bot = patch_bot_api()
    asyncio.run(posting.load_kinds())
    return NS(bot=bot, **ids)


def phone(uid=BO, **kw):
    return Phone({ANA: 'ana', BO: 'bo'}.get(uid, 'zed'), uid=uid, **kw)


def profile(who, **options):
    from features import profile as p
    return who.type(p.profile, **options)


def person(uid, name='someone'):
    return NS(id=uid, display_name=name, name=name)


def shares(uid, **prefs):
    from app import app, db, User, set_share_pref
    with app.app_context():
        for kind, choice in prefs.items():
            set_share_pref(User.query.filter_by(discord_user_id=str(uid)).one(), kind, choice)
        db.session.commit()


def went(uid, showtime_id, status='went'):
    from app import app, db, Attendance, User
    with app.app_context():
        db.session.add(Attendance(user_id=User.query.filter_by(discord_user_id=str(uid)).one().id, showtime_id=showtime_id, status=status,
                                  source='discord', answered_at=datetime.utcnow()))
        db.session.commit()


def film(uid, title='Paddington', post=None, **kw):
    """One of their stubs; `post`: and the club's message about it."""
    import stubs
    from app import app, db, Stub, StubPost, User
    with app.app_context():
        s = Stub(user_id=User.query.filter_by(discord_user_id=str(uid)).one().id, title=title, title_key=stubs.title_key(title), seen_on=datetime.now().date() - timedelta(days=1), **kw)
        db.session.add(s)
        db.session.flush()
        if post:
            db.session.add(StubPost(message_id=str(post), group_id=1, stub_id=s.id))
        db.session.commit()
        return s.id


# ─── You ──────────────────────────────────────────────────────────────────────

def test_yours_has_a_way_to_everything(pair):
    bo = profile(phone())
    assert bo.menu.private and bo.channel.up == [] and bo.embed.title == 'Bo'
    assert bo.labels == ['Stubs', 'Watchlist', 'Stats', 'My month', 'Someone else', 'Taste', 'Letterboxd', 'Alerts', 'Privacy', 'Account', 'Back', 'Home', 'Post it here', 'Your page']
    assert {f.name: f.value for f in bo.embed.fields}['Watchlist'] == '2 films'
    assert profile(phone(), member=person(BO)).labels == bo.labels                      # yourself, typed out
    dm = profile(phone(guild_id=None, channel=Room(guild_id=None)))
    assert 'Someone else' not in dm.labels and 'Post it here' not in dm.labels


def test_someone_new_gets_an_account_from_it(pair):
    """In a connected server. In a DM there has to be one already, and the bot says how to get it."""
    from features import shared
    dm = lambda: profile(phone(7777, guild_id=None, channel=Room(guild_id=None)))
    assert dm().text == shared.NO_CLUB_MSG and 'open /profile there once' in shared.NO_CLUB_MSG
    zed = profile(phone(7777))
    assert zed.embed.title == 'Zed' and 'Nothing picked yet' in zed.text
    assert dm().embed.title == 'Zed'                                                    # at once: "no club" isn't remembered


def test_the_name_follows_the_server_nickname(pair):
    who = Phone('Zoe K.', uid=7777)
    assert profile(who).embed.title == 'Zoe K.'
    who.name = 'Zoe'
    assert profile(who).embed.title == 'Zoe'


def test_posting_yours(pair):
    """Posted, it has less on it than your own screen, and its buttons open a menu for whoever presses."""
    shares(BO, milestones='never', watchlist='never')                                   # (posting it yourself is a yes to this one)
    bo = profile(phone())
    [card] = bo.press('Post it here').channel.up
    assert card.said['embed'].title == 'Bo' and 'Watchlist\n2 films' in card.text and card.labels == ['Stubs', 'Watchlist', 'Stats', 'Their month', 'Compare']
    kernels = lambda post: next(f.value for f in post.said['embed'].fields if f.name == 'Kernels')
    assert 'polls' in kernels(bo.menu) and 'polls' not in kernels(card)                  # what they were for isn't said in the channel
    ana = phone(ANA, channel=bo.channel).press('Compare', on=card)
    assert ana.menu.private and ana.embed.title == 'You and Bo' and len(bo.channel.up) == 1
    assert 'Take it down' in bo.labels


def test_only_you_can_post_what_your_own_screen_shows(pair):
    """An address with somebody else's id in it opens the screen about them, with their rules."""
    shares(ANA, milestones='never', watchlist='never')
    for screen, title in (('profile', 'Ana'), ('stubs', "Ana's stubs"), ('watchlist', "Ana's watchlist")):
        bo = phone().open(screen, u=str(ANA))
        assert bo.embed.title == title and 'Post it here' not in bo.labels and "Only for you. This one doesn't go in the channel." in bo.text


# ─── Stubs ────────────────────────────────────────────────────────────────────

def test_checking_in_from_your_stubs(pair):
    ana = phone(ANA).open('stubs')
    assert ana.embed.title == 'My stubs' and ana.text.count('did you make it?') == 2
    assert ana.labels[:4] == ['Went: SIRÂT', "Didn't go: SIRÂT", 'Went: HAMNET', "Didn't go: HAMNET"]
    ana.press('Went: SIRÂT')
    assert '**SIRÂT** is on your stubs.' in ana.words and ana.labels[0] == 'Went: HAMNET'
    ana.press("Didn't go: HAMNET")
    assert "(didn't go)" in ana.text and ana.labels[0] == '[Fix one]'
    assert '**1 film in' in ana.text                                                    # the year's number first
    ana.pick('Fix one', f's{pair.ana_only}')
    assert ana.embed.title == 'HAMNET' and "doesn't count" in ana.text
    ana.press('Went')                                                                   # a change of mind: the same screen, as it is now
    assert 'You went.' in ana.text and ana.embed.title == 'HAMNET'


def test_putting_a_film_right(pair, monkeypatch):
    """Where it was, the format, another day, another film, off and back: all from Fix one. The bot's reactions
    on the club's post about it follow."""
    from app import app, Stub
    from features import stubs
    room, faces = Room(), []
    asyncio.run(room.send('saw paddington at home'))
    sid = film(BO, post=room.up[0].id, place='home', source='message')

    async def react(message, facts):
        faces.append((message.id, facts and facts['place']))
    monkeypatch.setattr(stubs, 'react', react)
    patch_bot(channel_for=lambda gid: room)
    bo = phone(channel=room).open('stubs').pick('Fix one', f'f{sid}')
    assert bo.embed.title.startswith('Paddington') and bo.chosen('Where was it?') == ['At home']
    day = (datetime.now() - timedelta(days=2)).date().isoformat()
    bo.press('Another theatre or day').fill(theatre='The Biograph', day=day)
    assert 'Saved.' in bo.words and 'The Biograph' in bo.text and bo.chosen('Where was it?') == ['The Biograph']
    fmt = bo.options('Format')[1][0]
    assert fmt in bo.pick('Format', fmt).text and bo.chosen('Format') == [fmt]
    bo.press('Another film').fill(title='Vertigo')
    assert 'vertigo' in bo.embed.title.lower() and 'Saved.' in bo.words
    bo.press('Take it off my stubs')
    assert 'Put it back' in bo.labels and 'Another film' not in bo.labels
    bo.press('Put it back').pick('Where was it?', 'home')
    assert bo.chosen('Where was it?') == ['At home']
    assert [x[1] for x in faces] == ['theatre', 'theatre', 'theatre', None, 'theatre', 'home'] and {x[0] for x in faces} == {room.up[0].id}
    with app.app_context():
        assert [s.title[:7].lower() for s in Stub.query.filter_by(undone_at=None)] == ['vertigo']


def test_nobody_puts_somebody_elses_right(pair):
    sid = film(ANA, place='home', source='site')
    assert "isn't on your list" in phone().open('stub', i=f'f{sid}').text
    assert "isn't on your stubs" in phone().open('stub', i=f's{pair.ana_only}').text


def test_stubs_someone_can_post(pair):
    """Theirs in the channel: only what it's heard about, and never what they missed."""
    went(ANA, pair.ana_only, 'missed'), went(ANA, pair.together)
    bo = phone().open('their-stubs', u=str(ANA))
    assert bo.embed.title == "Ana's stubs" and 'SIRÂT' in bo.text and 'HAMNET' not in bo.text
    assert bo.press('Post it here').channel.up == [] and "Nothing on it has been in the channel yet" in bo.text
    film(ANA, post=555, place='home', source='post')
    bo = phone().open('their-stubs', u=str(ANA))
    [card] = bo.press('Post it here').channel.up
    assert 'Paddington' in card.text and 'SIRÂT' not in card.text and 'SIRÂT' in bo.text
    assert card.said['embed'].title == "Ana's stubs" and 'HAMNET' not in card.text and card.labels == ['Their profile']


# ─── Stats ────────────────────────────────────────────────────────────────────

def long(pair, sid, minutes=200):
    from app import app, db, Showtime
    with app.app_context():
        db.session.get(Showtime, sid).movie.runtime_minutes = minutes
        db.session.commit()


def longest(who):
    return next(label for label, _ in who.options('Show one') if label == 'Longest sit')


def test_one_of_your_stats_in_the_channel(pair):
    assert 'Nothing to say yet' in phone(ANA).open('stats').text
    long(pair, pair.together), went(ANA, pair.together)
    ana = profile(phone(ANA)).press('Stats')
    assert ana.embed.title == 'My stats' and '- Your longest sit' in ana.text and 'SIRÂT, 3h 20m.' in ana.text and 'Post it here' not in ana.labels
    ana.pick('Show one', longest(ana))
    assert ana.embed.title == '200 minutes' and ana.text.startswith("200 minutes\nAna's longest sit") and ana.channel.up == []         # as it would go up
    [card] = ana.press('Post it here').channel.up
    assert card.said['embed'].title == '200 minutes' and card.text.endswith('SIRÂT, 3h\u00a020m.\nFrom Ana') and card.labels == ['Their stats']
    bo = phone(channel=ana.channel).press('Their stats', on=card)
    assert bo.menu.private and bo.embed.title == "Ana's stats" and len(ana.channel.up) == 1


def test_a_stat_posted_in_the_clubs_channel_has_been_said(pair):
    """So the bot doesn't put it up by itself (backend/stat_news.py). In another channel or a thread it hasn't."""
    from app import app, GamePost
    patch_bot(channel_for=lambda gid: NS(id=77) if gid == 1 else None)

    def said():
        with app.app_context():
            return [(p.ref, p.status) for p in GamePost.query.filter(GamePost.ref.like('stat:%'))]
    long(pair, pair.together), went(ANA, pair.together)
    for room, has in ((Room(78), []), (Room(77), [(f'stat:{(datetime.now() - timedelta(days=3)).year}:longest_sit:{pair.ana}:200', 'posted')])):
        ana = phone(ANA, channel=room).open('stats')
        ana.pick('Show one', longest(ana)).press('Post it here')
        assert len(room.up) == 1 and said() == has


def test_a_stat_only_you_know_about(pair):
    for title, stars, days in (('Ran', 1, 30), ('Ran', 5, 2)):
        film(ANA, title, place='home', source='letterboxd', rating=stars, year=1985)
        from app import app, db, Stub
        with app.app_context():
            s = Stub.query.order_by(Stub.id.desc()).first()
            s.seen_on = s.logged_on = datetime.now().date() - timedelta(days=days)
            db.session.commit()
    ana = phone(ANA).open('stats')
    ana.pick('Show one', 'Second look')
    assert 'Ran went from one star to five for you' in ana.text and "a film the club doesn't know you saw" in ana.text and 'Post it here' not in ana.labels


def test_somebody_elses_stat_waits_for_the_channel(pair):
    """Bo can see on the site that Ana went. The channel hears it from Ana first."""
    long(pair, pair.together), went(ANA, pair.together)
    bo = phone().open('stats', u=str(ANA))                                              # (hers: an old button, or somebody else's id)
    assert bo.embed.title == "Ana's stats"
    bo.pick('Show one', longest(bo))
    assert 'SIRÂT' in bo.text and "the channel hasn't heard" in bo.text and 'Post it here' not in bo.labels
    from app import app, db, DiscordPost, SharedRsvp
    with app.app_context():
        db.session.add(DiscordPost(group_id=1, kind='rsvp', user_id=pair.ana, status='posted', post_at=datetime.now(),
                                   rsvps=[SharedRsvp(user_id=pair.ana, showtime_id=pair.together)]))
        db.session.commit()
    bo = phone().open('their-stats', u=str(ANA))
    bo.pick('Show one', longest(bo))
    shares(ANA, milestones='never')
    assert bo.press('Post it here').channel.up == [] and 'would rather not' in bo.text
    assert 'Post it here' not in bo.labels
    shares(ANA, milestones='always')
    bo = phone().open('their-stats', u=str(ANA))
    [card] = bo.pick('Show one', longest(bo)).press('Post it here').channel.up
    assert "Ana's longest sit" in card.text and card.text.endswith('From Bo')
    assert phone().open('their-stat', n='longest_sit:0:2026', u=str(ANA)).text.startswith("That one doesn't stand anymore.")


# ─── Watchlist ────────────────────────────────────────────────────────────────

def test_taking_a_film_off_your_watchlist(pair):
    bo = phone().open('watchlist')
    assert bo.embed.title == 'My watchlist' and '**SINNERS**' in bo.text and '**HAMNET**' in bo.text
    name = next(label for label, _ in bo.options('Take one off') if label.startswith('SINNERS'))
    bo.pick('Take one off', name)
    assert 'is off your watchlist' in bo.words and '**SINNERS**' not in bo.embed.description and len(bo.options('Take one off')) == 1
    bo.pick('Take one off', bo.options('Take one off')[0][0])
    assert 'Nothing on it yet' in bo.text and bo.labels[0] == 'Find a film'


def test_picking_a_film_from_a_watchlist(pair):
    ana = phone(ANA).open('their-list', u=str(BO))
    assert ana.embed.title == "Bo's watchlist"
    title = ana.options('Pick a film')[0][0]
    assert ana.pick('Pick a film', title).at.startswith('film?')


def test_what_came_from_letterboxd_is_said_once():
    import people_embeds
    films = [{'title': 'STALKER', 'year': '1979', 'source': 'letterboxd', 'next_showtime': None}, {'title': 'VERTIGO', 'year': '1958', 'source': None, 'next_showtime': None}]
    e = people_embeds.watchlist_embed(films)
    assert e.description == '**STALKER** (1979)\n**VERTIGO** (1958)' and e.footer.text == '1 film came from your Letterboxd watchlist'
    assert not people_embeds.watchlist_embed(films, 'Ana').footer.text


# ─── Taste, alerts, site account ──────────────────────────────────────────────

def test_genres_and_a_bio(pair):
    bo = profile(phone()).press('Taste')
    assert len(bo.options('Genres you like')) == 22 and 'Post it here' not in bo.labels
    bo.pick('Genres you like', 'horror', 'science fiction')
    assert bo.words == 'Saved.' and 'Horror, Sci-fi' in bo.text and bo.chosen('Genres you like') == ['Horror', 'Sci-fi']
    bo.pick('Genres you like')
    assert bo.chosen('Genres you like') == [] and 'None picked yet' in bo.text
    bo.press('Edit your bio').fill(bio='midnight movie goblin')
    assert 'midnight movie goblin' in bo.text
    assert profile(phone()).embed.description == 'midnight movie goblin'


def test_alerts_are_off_until_you_say(pair):
    bo = profile(phone()).press('Alerts')
    assert 'Only the bell on the site.' in bo.text and bo.chosen('Where') == [] and 'Post it here' not in bo.labels
    bo.pick('Where', 'discord')
    assert bo.words == 'Saved.' and bo.chosen('Where') == ['Discord DMs'] and '\nDiscord DMs' in bo.text
    was = bo.chosen('Which')
    bo.pick('Which', 'showings')
    assert was != ['showings'] and bo.chosen('Which') == ['One on your watchlist is booked']
    bo.pick('Where')
    assert bo.chosen('Where') == []


def test_the_digest_and_two_that_are_kept_elsewhere(pair):
    """Off, Bell or Everywhere, as on the site; a Letterboxd watchlist's films; and the DM about a file in a channel."""
    from app import app, db, LetterboxdWatch, User
    there = lambda: client(pair.bo).get('/api/me/notifications').json
    with app.app_context():
        db.session.add(LetterboxdWatch(user_id=pair.bo, title='Heat', title_key='heat', year=1995))
        User.query.filter_by(id=pair.bo).update({'letterboxd_watch_on': True, 'letterboxd_watch_alerts': True})
        db.session.commit()
    bo = phone().open('alerts')
    assert bo.chosen('The Monday digest') == ['The Monday digest: Bell'] and 'The Monday digest' not in [label for label, _ in bo.options('Which')]
    bo.pick('The Monday digest', 'The Monday digest: Everywhere')
    assert bo.words == 'Saved.' and there()['digest'] == 'all' and "Everywhere. The note, and it's sent to you as well." in bo.text
    assert {'Your Letterboxd watchlist too', 'Your Letterboxd file in a channel'} <= set(bo.chosen('Which'))
    bo.pick('Which', 'One on your watchlist is booked')
    now = there()
    assert now['letterboxd_watchlist']['alerts'] is False and now['zips_quiet'] is True and now['digest'] == 'all' and now['types']['showings'] is True
    bo.pick('Which', 'Your Letterboxd watchlist too', 'Your Letterboxd file in a channel')
    now = there()
    assert now['letterboxd_watchlist']['alerts'] is True and now['zips_quiet'] is False and now['types']['showings'] is False


def test_privacy_is_the_sites_page(pair):
    """The same names, choices and state as Settings, Privacy; and a change here is a change there."""
    from app import app, User, share_prefs
    there = lambda: client(pair.bo).get('/api/me/privacy').json
    bo = profile(phone()).press('Privacy')
    assert bo.embed.title == 'Privacy' and 'Post it here' not in bo.labels
    [channel, page] = bo.embed.fields
    assert channel.value.splitlines() == ["Your plans: **Ask me.** I only count you, unless you've posted it.", "Milestones, stats and the month's card: **On**",
                                          'Your bingo wins: **On**', 'Your watchlist: **Ask me**', 'Your comments: **Ask me**', 'Challenges and tournaments: **Ask me**']
    assert page.value == 'Your stats and movie habits. Not your taste.'                         # (no Letterboxd: nothing to say of the other two)
    ways = [label for label, _ in bo.options('Change one in')]
    assert ways[:4] == ['Your plans: Always', 'Your plans: Never', "Milestones, stats and the month's card: Off", 'Your bingo wins: Off'] and 'Your plans: Ask me' not in ways
    bo.pick('Change one in', "Milestones, stats and the month's card: Off")
    assert bo.words == 'Saved.' and "card: **Off**" in bo.text
    bo.pick('Change one in', 'Your plans: Always')
    assert {c['kind']: c['value'] for c in there()['choices']}['rsvp'] == 'always' and 'only count you' not in bo.text
    bo.pick('On your page', 'taste', 'stats')
    assert {x['key'] for x in there()['page'] if x['on'] and not x['needs']} == {'taste', 'stats'} and 'Your taste and stats. Not your movie habits.' in bo.text
    bo.pick('On your page')
    assert bo.embed.fields[1].value == 'Nothing.'
    with app.app_context():
        assert share_prefs(User.query.filter_by(discord_user_id=str(BO)).one())['milestones'] == 'never'


def test_one_press_keeps_your_name_out(pair):
    there = lambda: client(pair.bo).get('/api/me/privacy').json
    bo = phone().open('privacy').pick('Change one in', 'Your comments: Always')
    was = there()['choices']
    keep = next(label for label in bo.labels if label.startswith('Keep my name out of '))
    bo.press(keep)
    assert bo.words == 'Saved.' and bo.embed.fields[0].value == 'I count you there, and never name you. What you post yourself still goes up.'
    assert there()['out'] is True and not [x for x in bo.labels if x.startswith('[Change one')] and '[On your page: tick any]' in bo.labels
    bo.press('Use my name again')
    assert there()['out'] is False and there()['choices'] == was and 'Your comments: **Always**' in bo.text


def test_stopping_a_saved_search(pair):
    for params in ({'format': 'film'}, {'genres': 'horror'}):
        assert client(pair.bo).post('/api/searches', json={'params': params}).status_code < 300
    bo = phone().open('alerts')
    assert 'Saved searches (2)' in bo.text and '/browse?' in bo.text
    bo.pick('Stop a saved search', 'On film')
    assert 'Saved searches (1)' in bo.text and [x['label'] for x in client(pair.bo).get('/api/searches').json] == ['Horror']


def test_joining_a_site_account_with_its_code(pair):
    """A Discord-only member enters the code from the site, and it's one account."""
    from app import app, db, User
    with app.app_context():
        site = User(name='Zed From The Site', email='zed@x.test', is_active=True)
        db.session.add(site)
        db.session.commit()
        site_id = site.id
    zed = profile(phone(7777)).press('Account')
    assert "You don't need one" in zed.text and 'Post it here' not in zed.labels
    assert "isn't right" in zed.press('Enter a code').fill(code='NOPE12').text
    code = client(site_id).post('/api/me/discord-link-code').json['code']
    zed = phone(7777).open('account').press('Enter a code').fill(code=f' {code.lower()} ')
    assert "The code is from **Zed From The Site**'s account" in zed.text and "can't be undone" in zed.text and 'somebody else gave you the code' in zed.text
    with app.app_context():                                               # nothing's joined by looking
        assert User.query.filter_by(discord_user_id='7777').one().id != site_id
    zed = zed.press("Yes, that's me")
    assert 'Zed From The Site' in zed.words and "You're **Zed From The Site**" in zed.text
    with app.app_context():
        assert User.query.filter_by(discord_user_id='7777').one().id == site_id


# ─── Someone else ─────────────────────────────────────────────────────────────

def test_anyone_elses_profile(pair):
    bo = profile(phone(), member=person(ANA))
    assert bo.menu.private and bo.embed.title == 'Ana'
    assert bo.labels == ['Stubs', 'Watchlist', 'Stats', 'Their month', 'Compare', 'Give kernels', 'Back', 'Home', 'Post it here', 'On the site']      # nothing of theirs to change
    [card] = bo.press('Post it here').channel.up
    assert card.said['embed'].title == 'Ana' and card.labels == ['Stubs', 'Watchlist', 'Stats', 'Their month', 'Compare']
    who = profile(phone()).press('Someone else').pick('Who?', ANA)
    assert who.embed.title == 'Ana' and who.press('Watchlist').embed.title == "Ana's watchlist"


def test_an_admin_can_edit_from_there(pair):
    ana = profile(phone(ANA), member=person(BO))
    assert 'Edit member' in ana.labels
    before = ana.embed.title
    ana.press('Edit member')
    assert ana.embed.title == before and [p.said['embed'].title for p in ana.also] == ['Edit Bo']
    # …and the backend is who says so, not the missing button
    bo = phone().open('someone')
    from features import menu
    it = bo._interaction(bo.menu)
    asyncio.run(menu.press(it, menu.to('edit', u=str(ANA))))
    assert 'Admin access required' in ' '.join(p.text for p in bo.also)


def test_someone_who_hasnt_used_it(pair):
    from app import app, db, DiscordServerMember
    with app.app_context():
        db.session.add(DiscordServerMember(guild_id='900', discord_user_id='9999'))
        db.session.commit()
    room = Room()
    room.members[9999] = person(9999, 'Zed')
    bo = profile(phone(channel=room), member=person(9999, 'Zed'))
    assert bo.embed.title == 'Zed' and "Zed isn't in this club." in bo.text and 'Edit member' not in bo.labels and 'Post it here' not in bo.labels
    assert 'Edit member' in profile(phone(ANA), member=person(9999, 'Zed')).labels       # an admin can still set them up


def test_never_means_nobody_else_can_post_it(pair):
    """The screen is still there for whoever looks, says why, and has no Post button. An old one's Post says no too."""
    screens = {'person': 'milestones', 'their-stubs': 'milestones', 'their-list': 'watchlist'}
    film(ANA, 'Paddington', place='home', source='site')
    for screen, kind in screens.items():
        open_before = phone().open(screen, u=str(ANA))
        assert 'Post it here' in open_before.labels, screen
        shares(ANA, **{kind: 'never'})
        assert open_before.press('Post it here').channel.up == [] and 'would rather not' in open_before.text, screen
        bo = phone().open(screen, u=str(ANA))
        assert 'Post it here' not in bo.labels and "Only for you. This one doesn't go in the channel." in bo.text, screen
        typed = phone().open(screen, show='channel', u=str(ANA))
        assert typed.channel.up == [], screen
        shares(ANA, **{kind: 'always'})


def test_compare(pair):
    from app import app, db, Attendance
    with app.app_context():
        db.session.add(Attendance(user_id=pair.bo, showtime_id=pair.together, status='missed', source='site'))
        db.session.commit()
    bo = profile(phone(), member=person(ANA)).press('Compare')
    fields = {f.name: f.value for f in bo.embed.fields}
    assert bo.embed.title == 'You and Ana'
    assert 'SINNERS' in fields['Both want to see'] and ' at ' in fields['Both want to see'] and 'SIRÂT' in fields['Both going']
    assert 'HAMNET' in fields["Ana's going, and it's on your watchlist"] and 'VERTIGO' in fields["You're going, and it's on Ana's watchlist"]
    assert 'KHARTOUM' not in bo.text and 'Seen together' not in fields                   # her private club's; and Bo missed SIRÂT
    [card] = bo.press('Post it here').channel.up
    assert card.said['embed'].title == 'Bo and Ana' and 'You' not in card.text and 'KHARTOUM' not in card.text
    assert "Ana's going, and it's on Bo's watchlist" in card.text and card.labels == ['Compare with me']
    ana = phone(ANA, channel=bo.channel).press('Compare with me', on=card)
    assert "That's you" in ana.words and ana.embed.title == 'Someone else'


def test_compare_leaves_out_what_they_keep_to_themselves(pair):
    shares(ANA, rsvp='never')
    bo = phone().open('compare', u=str(ANA))
    assert 'Both going' in bo.text and "Ana's going" in bo.text                          # yours to see
    [card] = bo.press('Post it here').channel.up
    assert 'SINNERS' in card.text and 'Both going' not in card.text and "Ana's going" not in card.text
    shares(ANA, watchlist='never', milestones='never')
    assert 'Post it here' not in phone().open('compare', u=str(ANA)).labels


def test_comparing_with_nobody(pair):
    assert "aren't in this club's server anymore" in phone().open('compare', u='9999').text
    assert 'Nothing lines up yet' in phone(7777).open('compare', u=str(ANA)).text
    from features import shared
    dm = phone(5555, guild_id=None, channel=Room(guild_id=None)).open('compare', u=str(ANA))
    assert dm.text == shared.NO_CLUB_MSG


def test_the_taste_match(pair):
    import taste
    from app import app, User
    with app.app_context():
        for uid, genres, public in ((ANA, ['horror'], True), (BO, ['horror', 'comedy'], False)):
            taste.update(User.query.filter_by(discord_user_id=str(uid)).first(), {'genres': genres, 'public': public})
    bo = phone().open('compare', u=str(ANA))
    assert 'Taste match: 50%\nBoth love Horror.' in bo.text
    [card] = bo.press('Post it here').channel.up
    assert 'Taste match' not in card.text                                                # Bo keeps theirs to themselves, so it isn't said


def test_giving_kernels(pair):
    """Pick a showing, give up to 3, take one back. It's never posted."""
    went(ANA, pair.together)
    bo = profile(phone(), member=person(ANA)).press('Give kernels')
    assert bo.embed.title == 'Give Ana kernels' and 'Post it here' not in bo.labels and 'Give 1 🍿' not in bo.labels
    label = next(x for x, v in bo.options('Pick a showing') if v == str(pair.together))
    bo.pick('Pick a showing', label)
    for n in (1, 2, 3):
        assert f'you gave {n} 🍿' in bo.press('Give 1 🍿').text
    assert 'Up to 3 kernels per person per screening.' in bo.press('Give 1 🍿').text
    bo = phone().open('give', u=str(ANA), s=str(pair.together))
    assert 'you gave 2 🍿' in bo.press('Take 1 back').text
    me = phone().open('give', u=str(BO))
    assert "That's you" in me.words
    assert "aren't in this club's server anymore" in phone().open('give', u='9999').text


def test_the_site_never_sends_the_bot_an_email(pair):
    for who in ({'discord_user_id': str(BO), 'group_id': 1, 'member_discord_id': str(ANA)}, {'discord_user_id': str(ANA)}):
        got = asyncio.run(pair.bot.api.get('/api/internal/profile', **who))
        assert got['user']['name'] == 'Ana' and 'email' not in got['user']


# ─── Nothing lost ─────────────────────────────────────────────────────────────

def test_everything_the_old_commands_did_is_still_here(pair):
    """/letterboxd (username, member), /link (code), /notifications, and /profile's own buttons: where each one is now."""
    from features import commands, profile as p
    names = {c.name for c in pair.bot.client.tree.get_commands()}
    for old in ('letterboxd', 'link', 'notifications'):
        assert old not in names and commands.MOVED[old][0] == '/profile', old
    assert [x.name for x in p.profile.parameters] == ['member', 'show']
    bo = profile(phone())
    ways = {'Letterboxd': ['Connect Letterboxd'], 'Alerts': ['[Where: tick any]', '[Which: tick any]', '[The Monday digest]'], 'Account': ['Enter a code'],
            'Taste': ['[Genres you like: tick any]', 'Edit your bio'], 'Watchlist': ['[Pick a film]', '[Take one off]'], 'Stubs': ['Went: SIRÂT', '[Fix one]']}
    for button, there in ways.items():
        bo = profile(phone()).press(button)
        for what in there:
            assert any(x.startswith(what.rstrip(']')) for x in bo.labels), (button, what, bo.labels)
    from features import menu
    assert menu._places['lb-connect'].fields[0].key == 'username'                         # /letterboxd username:
    assert {'lb-off', 'lb-mine', 'lb-seen', 'al-stop', 'code'} <= set(menu._places)
    assert 'Edit member' in profile(phone(ANA), member=person(BO)).labels                 # /letterboxd member:, whose Letterboxd is on that card


def test_my_stars_next_to_everyones(pair):
    from app import app, db, Stub, StubPost
    ana = phone(ANA).open('stats').press("My stars next to everyone's")
    assert ana.embed.title == 'My stars' and 'five films with your stars' in ana.text
    with app.app_context():
        from app import GroupMembership, User
        db.session.add(cy := User(name='Cyprian', email='cy@stars.test', is_active=True))
        db.session.flush()
        db.session.add(GroupMembership(user_id=cy.id, group_id=1, status='active', role='member'))
        for i, title in enumerate(('Heat', 'Ran', 'Ikiru', 'Alien', 'Tampopo')):
            for uid, stars in ((pair.ana, 4.5 if title == 'Heat' else 2), (pair.bo, 4), (cy.id, 3)):
                db.session.add(s := Stub(user_id=uid, title=title, title_key=title.lower(), year=1985, seen_on=datetime.now().date() - timedelta(days=2 + i), place='home', source='post', rating=stars))
                db.session.flush()
                db.session.add(StubPost(message_id=f's{s.id}', group_id=1, stub_id=s.id, username='x', read_json=json.dumps({'rating': stars})))
        db.session.commit()
    ana = phone(ANA).open('stars')
    assert '**You rate films a star lower than the rest of the club.**\nLower on 4 of 5 films, higher on 1.' in ana.text
    assert "**Heat** 4.5 to the club's 3.5" in ana.text and "**Alien** 2.0 to the club's 3.5" in ana.text and 'Post it here' not in ana.labels
