"""Alerts that reach somebody by DM as the thing itself: the card that got bingo (and putting it in the channel), a new
card, the question of the day, a film's showings, an invite. (Bundling, nights and never twice: test_bot_notifications.py.)"""
import asyncio
import json
from datetime import datetime, timedelta
from types import SimpleNamespace as NS

import pytest

from discord_phone import Phone, Room
from helpers import all_linked_present, client, patch_bot

ANA, BO = 9811, 9812
SQUARES = ['horror', 'film', 'long', 'matinee', 'comedy', 'late', 'documentary', 'pre1960']      # matinee · free · comedy is a line


@pytest.fixture
def club(bot, monkeypatch):
    """Ana and Bo get their alerts by DM; the club plays bingo and posts who wins. #movies is a Room. It's noon."""
    import game_posts
    import places
    from app import app, db, BingoCard, Group, GroupMembership, Movie, Theatre, User
    from features import alerts, games, posting, shared
    import bingo
    asyncio.run(posting.load_kinds())
    noon = datetime.now().replace(day=15, hour=12, minute=0, second=0, microsecond=0)
    monkeypatch.setattr(game_posts, '_local_now', lambda *_: noon)
    monkeypatch.setattr(places, 'club_now', lambda *_: noon)
    monkeypatch.setattr(alerts, 'zone_now', lambda *_: noon)
    with app.app_context():
        people = [User(name=n, discord_user_id=str(u), is_active=True, notify_prefs=json.dumps(
            {'channels': {'discord': True}, 'types': {'bingo_win': True, 'trivia_daily': True, 'trivia_result': True}}))
            for n, u in (('Ana', ANA), ('Bo', BO))]
        db.session.add_all(people)
        db.session.flush()
        db.session.add_all(GroupMembership(user_id=u.id, group_id=1, status='active') for u in people)
        g = db.session.get(Group, 1)
        g.bingo_enabled, g.bingo_wins_post, g.bingo_card_post = True, 'always', 'never'
        films = [Movie(title=t, release_year='1999', genres=k, runtime_minutes=90, poster_url=f'https://p.test/{t}.jpg') for t, k in (('GALAXY QUEST', 'comedy'), ('HEAT', 'drama'))]
        db.session.add_all([*films, BingoCard(group_id=1, month=bingo.month_of(noon), squares_json=json.dumps(SQUARES))])
        db.session.commit()
        ids = {u.name: u.id for u in people}
        movies, afi = [m.id for m in films], Theatre.query.filter_by(slug='afi').first().id
    all_linked_present()
    movies_room, dms = Room(901), {u: Phone(n, uid=u, guild_id=None) for n, u in (('ana', ANA), ('bo', BO))}
    patch_bot(movies_channel=lambda: movies_room)

    async def fetch_user(uid):
        return dms[uid].channel
    shared.client.fetch_user = fetch_user

    def went(who, film, hour, source='site', days=1):
        from app import Attendance, Showtime
        with app.app_context():
            s = Showtime(movie_id=movies[film], theatre_id=afi, start_time=(noon - timedelta(days=days)).replace(hour=hour))
            db.session.add(s)
            db.session.flush()
            db.session.add(Attendance(user_id=ids[who], showtime_id=s.id, status='went', source=source, answered_at=datetime.utcnow()))
            db.session.commit()
            game_posts.tick(noon)

    def run():
        """The bot's alerts, then what it posts in the channel."""
        async def go():
            await alerts.notify_loop.coro()
            await games.games_loop.coro()
        shared._club.set(shared._UNSET)
        asyncio.run(go())
    return NS(ids=ids, movies=movies, room=movies_room, dms=dms, went=went, run=run, noon=noon)


def dm(club, uid=ANA):
    """What they were sent, and their phone on the latest one."""
    phone = club.dms[uid]
    phone.menu = phone.channel.up[-1] if phone.channel.up else None
    return phone


def pref(club, who, **prefs):
    assert client(club.ids[who]).put('/api/discord/prefs', json=prefs).status_code == 200


# ─── Bingo ────────────────────────────────────────────────────────────────────

def test_getting_bingo_shows_your_card_and_the_club_hears(club):
    club.went('Ana', 0, 14)                                                    # a comedy, at a matinee: the middle row
    club.run()
    ana = dm(club)
    assert len(ana.channel.up) == 1 and ana.embed.title.startswith('You got bingo') and ana.embed.image.url
    assert '+5 🍿' in ana.text and 'to go for the full card.' in ana.text
    [post] = club.room.up                                                      # by itself
    assert post.said['embed'].title.startswith('Ana got bingo') and post.said['embed'].image.url != ana.embed.image.url
    assert post.labels == ['My card']
    club.run()
    assert len(ana.channel.up) == 1 and len(club.room.up) == 1                 # once


def test_a_line_and_the_full_card_at_once_are_told_apart(club, monkeypatch):
    import notify
    from app import app, Notification
    from features import play
    club.went('Ana', 0, 14)
    told = []
    real = play.dm_bingo_win

    async def seen(*a):
        told.append(a[2:])
        await real(*a)
    monkeypatch.setattr(play, 'dm_bingo_win', seen)
    club.run()
    with app.app_context():
        [n] = Notification.query.filter_by(kind='bingo_win')
        payload = json.loads(n.payload_json)
        assert notify._card(n, {**payload, 'which': 'full'}) != notify._card(n, payload)
    assert told == [(1, payload['month'], 'line')]


def test_a_never_is_kept_and_the_dm_can_change_it(club):
    pref(club, 'Ana', games='never')
    club.went('Ana', 0, 14)
    club.run()
    ana = dm(club)
    assert not club.room.up and ana.labels[:2] == ['Post it in #movies', 'Always post my wins']
    ana.press('Post it in #movies')
    [post] = club.room.up
    assert "Ana's bingo card" in post.said['embed'].title and "It's in the channel." in ana.words
    assert client(club.ids['Ana']).get('/api/discord/prefs').json['prefs']['games'] == 'never'        # only this one


def test_always_from_the_dm(club):
    pref(club, 'Ana', games='never')
    club.went('Ana', 0, 14)
    club.run()
    ana = dm(club)
    ana.press('Always post my wins')
    assert len(club.room.up) == 1 and 'by themselves' in ana.words
    assert client(club.ids['Ana']).get('/api/discord/prefs').json['prefs']['games'] == 'always'


def test_the_channel_only_sees_films_it_has_heard_about(club):
    """Which film filled a square can be something they never told anybody."""
    import poll_sheets
    from app import app
    pref(club, 'Ana', rsvp='never', milestones='never')
    club.went('Ana', 0, 14)
    club.run()
    [post] = club.room.up
    with app.app_context():
        import re
        from app import BingoCard
        shown = lambda url: (lambda kind, card, who: poll_sheets._bingo_now(kind, BingoCard.query.get(int(card)), int(who)))(*re.search(r'/([bg])(\d+)\.(\d+)-', url).groups())
        theirs, ours = shown(dm(club).embed.image.url), shown(post.said['embed'].image.url)
    titles = lambda drawn: {title for _, _, title, _ in drawn[2] if title}
    assert titles(theirs) == {'GALAXY QUEST'} and not titles(ours)
    assert [s[1] for s in theirs[2]] == [s[1] for s in ours[2]]                 # the same squares are filled


def test_an_old_film_is_counted_without_a_word(club):
    club.went('Ana', 0, 14, source='message', days=10)
    club.run()
    assert not club.room.up and dm(club).menu is None
    with __import__('app').app.app_context():
        import bingo
        from app import BingoCard
        assert bingo.progress(BingoCard.query.one(), club.ids['Ana'])['line_at']         # they do have it


def test_a_new_card_is_a_picture(club):
    from app import app, db, Group, User
    import game_posts
    with app.app_context():
        db.session.get(Group, 1).bingo_card_post = 'always'
        db.session.get(User, club.ids['Ana']).notify_prefs = json.dumps({'channels': {'discord': True}, 'types': {'bingo_card': True}})
        __import__('app').BingoCard.query.delete()
        db.session.commit()
        game_posts.tick(club.noon.replace(day=1))
    club.run()
    ana = dm(club)
    assert ana.embed.image.url and 'My card' in ana.labels
    assert any(p.said['embed'].image.url for p in club.room.up)


# ─── The question of the day ──────────────────────────────────────────────────

def test_the_question_can_be_answered_in_the_dm(club):
    from app import app, db, Group, TriviaQuestion
    import game_posts
    with app.app_context():
        db.session.get(Group, 1).trivia_enabled = True
        db.session.add(TriviaQuestion(group_id=1, slot='daily', day=club.noon.date(), kind='year', prompt='When did HEAT come out?',
                                      options_json=json.dumps(['1995', '1996', '1997', '1998']), answer=0, difficulty='easy'))
        db.session.commit()
        game_posts.tick(club.noon)
    club.run()
    ana = dm(club)
    assert 'When did HEAT come out?' in ana.text and len([x for x in ana.labels if x[:1] in 'ABCD']) >= 4
    ana.press(ana.labels[0])
    assert '1995' in ana.text


# ─── Films ────────────────────────────────────────────────────────────────────

def alert(club, *films, who='Ana'):
    from app import app, db, Movie, Notification
    with app.app_context():
        for i in films:
            m = db.session.get(Movie, club.movies[i])
            db.session.add(Notification(user_id=club.ids[who], kind='showings', movie_id=m.id, channels='discord', ready_at=datetime.utcnow(), payload_json=json.dumps(
                {'title': m.title, 'theatre': 'AFI Silver', 'theatre_slug': 'afi', 'first': (datetime.now() + timedelta(days=2)).isoformat(), 'count': 1})))
        db.session.commit()


def test_a_film_alert_has_its_poster_and_opens_the_film(club):
    alert(club, 1)
    club.run()
    ana = dm(club)
    assert ana.embed.thumbnail.url == 'https://p.test/HEAT.jpg' and ana.labels == ["When it's playing", 'Stop these DMs', 'My alerts']
    ana.press("When it's playing")
    assert 'HEAT' in ana.embed.title


def test_two_films_are_one_message_with_both_posters(club):
    alert(club, 0, 1)
    club.run()
    ana = dm(club)
    assert len(ana.channel.up) == 1 and '/api/poll-sheets/f' in ana.embed.image.url and not ana.embed.thumbnail
    ana.pick('See when one is playing', 'HEAT')
    assert 'HEAT' in ana.embed.title


def settings(club, who='Ana'):
    return client(club.ids[who]).get('/api/me/notifications').json


def watch(club, *films, who='Ana'):
    from app import app, db, Watchlist
    with app.app_context():
        db.session.add_all(Watchlist(user_id=club.ids[who], movie_id=club.movies[i]) for i in films)
        db.session.commit()


def watched(club, who='Ana'):
    from app import app, db, Watchlist
    with app.app_context():
        return [mid for mid, in db.session.query(Watchlist.movie_id).filter_by(user_id=club.ids[who])]


def test_a_film_comes_off_the_watchlist_from_the_dm(club):
    watch(club, 0, 1)
    alert(club, 1)
    club.run()
    ana = dm(club)
    assert ana.labels == ["When it's playing", 'Off my watchlist', 'Stop these DMs', 'My alerts']
    ana.press('Off my watchlist')
    assert '**HEAT** is off your watchlist.' in ana.words and watched(club) == [club.movies[0]]
    assert "When it's playing" in ana.channel.up[0].labels                          # the DM's still there


def test_somebody_in_no_club_can_press_them_too(club):
    from app import app, db, GroupMembership
    watch(club, 1)
    alert(club, 1)
    club.run()
    with app.app_context():
        GroupMembership.query.filter_by(user_id=club.ids['Ana']).delete()
        db.session.commit()
    ana = dm(club)
    ana.press('Off my watchlist')
    assert '**HEAT** is off your watchlist.' in ana.words and not watched(club)
    ana = dm(club)
    ana.press('Stop these DMs')
    assert "won't DM you" in ana.text
    ana.press('My alerts')
    assert 'My alerts' in ana.embed.title


def test_several_films_have_a_list_to_take_one_off(club):
    watch(club, 0, 1)
    alert(club, 0, 1)
    club.run()
    ana = dm(club)
    ana.pick('Take one off my watchlist', 'HEAT')
    assert watched(club) == [club.movies[0]]


def test_one_press_stops_that_kind_and_only_that(club):
    alert(club, 1)
    club.run()
    alert(club, 0)                                                                  # made already, and not sent yet
    ana = dm(club)
    ana.press('Stop these DMs')
    assert ana.at.startswith('dms') and "won't DM you" in ana.text and len(ana.channel.up) == 1
    assert [x['key'] for x in settings(club)['stopped']] == ['showings'] and settings(club)['types']['showings']
    club.run()
    assert len(ana.channel.up) == 1                                                  # what was waiting doesn't go out
    assert 'GALAXY QUEST' in client(club.ids['Ana']).get('/api/notifications').text    # the bell has it
    ana.press('Send them again')
    assert not settings(club)['stopped']
    alert(club, 0)
    club.run()
    assert len(ana.channel.up) == 2


def test_stopping_one_kind_leaves_the_others(club):
    import notify
    from app import app, db, User
    with app.app_context():
        u = db.session.get(User, club.ids['Ana'])
        notify.set_prefs(u, {'dms': {'showings': False, 'nonsense': False, 'on_sale': 'no'}})
        assert notify.stopped(u) == ['showings'] and notify.wants_dm(u, 'on_sale') and not notify.wants_dm(u, 'showings') and notify.wants(u, 'showings')
        notify.set_prefs(u, {'types': {'showings': True}})                            # on already: nothing's been asked for
        assert notify.stopped(u) == ['showings']
        notify.set_prefs(u, {'types': {'showings': False}})
        notify.set_prefs(u, {'types': {'showings': True}})                            # off, and on again
        assert not notify.stopped(u)
        notify.set_prefs(u, {'dms': {'attendance': True}})
        assert notify.prefs(u)['types']['attendance'] and notify.wants_dm(u, 'attendance')
        notify.set_prefs(u, {'dms': {'attendance': False}})
        assert not notify.wants_dm(u, 'attendance') and not notify.stopped(u)          # its own switch says it


def test_a_mixed_dm_says_which_to_stop(club):
    from app import app, db, Movie, Notification, SavedSearch
    with app.app_context():
        s = SavedSearch(user_id=club.ids['Ana'], label='Comedies', params_json='{}')
        db.session.add(s)
        db.session.flush()
        m = db.session.get(Movie, club.movies[0])
        db.session.add(Notification(user_id=club.ids['Ana'], kind='search', movie_id=m.id, channels='discord', ready_at=datetime.utcnow(),
                                    payload_json=json.dumps({'title': m.title, 'search': 'Comedies', 'search_id': s.id})))
        db.session.commit()
    alert(club, 1)
    club.run()
    ana = dm(club)
    ana.pick('Stop a saved search', 'Comedies')
    assert not settings(club)['searches']
    ana = dm(club)
    ana.pick('Stop DMs about…', 'A film fits a saved search')
    assert [x['label'] for x in settings(club)['stopped']] == ['A film fits a saved search']


def test_what_was_stopped_can_be_had_again_under_alerts(club):
    client(club.ids['Ana']).put('/api/me/notifications', json={'dms': {'bingo_win': False}})
    club.went('Ana', 0, 14)
    club.run()
    assert dm(club).menu is None
    alert(club, 1)
    club.run()
    ana = dm(club).press('My alerts')
    assert 'Your bingo line or full card' in ana.text
    ana.pick('Get DMs again', 'DM me again: Your bingo line or full card')
    assert not settings(club)['stopped']


def test_the_question_of_how_to_be_told_never_goes_stale(club):
    """It's asked once, so its buttons are a menu's: nothing about them is kept in the bot."""
    from app import app, db, User
    with app.app_context():
        db.session.get(User, club.ids['Ana']).notify_prefs = None
        db.session.commit()
    from features import alerts
    ana = Phone('ana', uid=ANA)

    async def asked(it, **_):
        await it.response.defer(ephemeral=True, thinking=True)
        await alerts.ask(it, alerts.ASK_ALERTS, 'dm', 'digest')
    ana.type(NS(name='films', callback=asked))
    ana.menu = ana.also.pop()
    assert ana.labels == ['DM me', 'Mention me in the Monday digest', 'No thanks']
    ana.press('DM me')
    assert settings(club)['channels']['discord'] and ana.labels[:2] == ['Mention me in the Monday digest', 'No thanks']
    ana.press('Mention me in the Monday digest')
    assert 'My alerts' in ana.labels and 'No thanks' not in ana.labels


@pytest.mark.parametrize('stopped', (False, True))
def test_the_owners_notes_can_be_stopped_too(club, monkeypatch, stopped):
    import embeds
    from features import shared
    monkeypatch.setitem(shared._owner, 'user', NS(id=ANA, send=club.dms[ANA].channel.send))
    if stopped:
        client(club.ids['Ana']).put('/api/me/notifications', json={'dms': {'owner': False}})
    asyncio.run(shared.dm_owner(embeds.owner_embed('A key works.')))
    assert len(club.dms[ANA].channel.up) == (not stopped)
    if not stopped:
        assert dm(club).labels == ['Stop these DMs', 'My alerts']


def test_every_dm_the_bot_sends_can_be_stopped_from_it():
    """Each kind of alert has a name to stop it by; and nothing's sent to anybody but through the frame that puts the buttons there."""
    import os
    import re
    import notify
    from features import alerts
    assert {notify.type_of(k) for k in alerts.CARDS} <= set(notify.TYPES)
    here = os.path.dirname(alerts.__file__)
    code = {f: open(os.path.join(here, f), encoding='utf-8').read() for f in os.listdir(here) if f.endswith('.py')}
    assert not [f for f, s in code.items() for call in re.findall(r'menu\.dm\((?:[^()]|\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\))*\)', s)
                if not re.search(r"'(?:%s)'|about=|kinds\b" % '|'.join(notify.TYPES), call)]
    by_hand = [f for f, s in code.items() for line in s.splitlines() if re.search(r"\b(?:user|author|_owner\['user'\])\.send\(", line) and 'my_alerts' not in line]
    assert sorted(by_hand) == ['alerts.py', 'diary_file.py', 'games.py']                  # each with its own: attendance_view, "Don't tell me again", review_view


def test_every_alert_says_where_to_turn_it_off(club):
    alert(club, 0, 1)
    club.run()
    ana = dm(club).press('My alerts')
    assert ana.at == 'alerts' and 'One on your watchlist is booked' in ana.chosen('Which')


def test_one_that_fails_doesnt_hold_up_the_rest(club, monkeypatch):
    """A card that can't be sent is tried again next time; what came with it goes out now, once."""
    from features import play
    real, broken = play.dm_bingo_win, [True]

    async def sometimes(*a):
        if broken:
            raise RuntimeError('Discord hiccuped')
        await real(*a)
    monkeypatch.setattr(play, 'dm_bingo_win', sometimes)
    club.went('Ana', 0, 14)
    alert(club, 1)
    club.run()
    ana = dm(club)
    assert len(ana.channel.up) == 1 and 'HEAT' in ana.text
    broken.clear()
    club.run()
    assert len(ana.channel.up) == 2 and dm(club).embed.title.startswith('You got bingo')
