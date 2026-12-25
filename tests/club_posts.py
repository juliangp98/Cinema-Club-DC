"""Everything the bot says without being asked, put up in the made-up club's channel (and in people's DMs) by the bot's
own loops: what's on tonight, new showtimes, the digest, plans people shared, polls, challenges, tournaments, a showing's
thread, "did you make it?", an admin's posts to OK. For crawler.py, which presses all of it."""
import asyncio
import contextlib
import io
import json
from datetime import datetime, timedelta
from types import SimpleNamespace as NS

from all_buttons import member
from discord_phone import Post
from full_club import GUILD, INSIDE
from helpers import H, client, keep_reviews, keep_stills
from wording import both

# Emoji plots, which the bot shows as they are
PLOTS = ('👴🌹🐴🛏️🔫', '💵🚗🌧️🏨🚿🔪', '✍️🏙️⚰️👣🎡', '🛁🧳🎳🥛😎', '🐟👧🌊👦🍜')
# What TMDB's people say about every film, for "Guess from the reviews"
REVIEWS = ['A director at the peak of their powers, I think, and the best of them.', 'The camera never stops moving, and neither does the dread of it.',
           'I have seen it four times and I still hold my breath at the end.', 'Nobody in it is who they say they are, which is the fun of it.']
# The month's bingo card: a comedy at a matinee is its middle row
SQUARES = ['horror', 'film', 'long', 'matinee', 'comedy', 'late', 'documentary', 'pre1960']
# Who said yes to DMs, about everything. (The others are still to be asked: that's a screen too.)
DMS = ('Orsolya', 'Wilhelmina', 'Thaddeus')


def put_everything_up(stage):
    """Prints nothing, unless something went wrong: then it fails here, with what the bot printed."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        _two_months_of_going_out(stage)
        _turn_it_all_on(stage)
        _something_for_every_dm(stage)
        keep_stills(stage.monkeypatch)
        keep_reviews(lambda film: REVIEWS)
        _connect_a_diary(stage)
        _say_it_on_the_site(stage)
        _posts_about_films(stage)
        _run_the_loops(stage)
        _ask_about_tickets(stage)
        _drop_a_zip(stage)
    wrong = [line for line in out.getvalue().splitlines() if ('fail' in line.lower() or 'error' in line.lower() or 'games_loop' in line) and 'tests stay offline' not in line]
    assert not wrong, wrong


def _two_months_of_going_out(stage):
    """Enough films seen, together and alone, for the stats, the board, the map and the bingo card to say something
    (Thaddeus told the channel about theirs, so others can post a stat of theirs); one that only Wilhelmina knows about, so the month
    they'd post isn't quite the one they see; and an emoji plot of a member's, waiting for a yes."""
    import quotes
    from app import Attendance, DiscordPost, EmojiPlot, EmojiSuggestion, Movie, Quote, RSVP, SharedRsvp, Showtime, Stub, Theatre, app, db
    i = stage.ids
    today = datetime.now().replace(hour=19, minute=0, second=0, microsecond=0)
    with app.app_context():
        films = Movie.query.filter(Movie.tmdb_id.between(960000, 960009)).order_by(Movie.tmdb_id).all()
        theatres = [Theatre.query.filter_by(slug=s).one().id for s in ('afi', 'suns', 'avalon')]
        told = DiscordPost(group_id=1, kind='rsvp', user_id=i.u['Thaddeus'], status='posted', post_at=today - timedelta(days=60))
        db.session.add(told)
        for n in range(16):
            at = today - timedelta(days=5 + 3 * n, hours=n % 3)
            s = Showtime(movie_id=films[n % 10].id, theatre_id=theatres[n % 3], start_time=at, end_time=at + timedelta(hours=2), format_label=(None, '35mm', '70mm')[n % 3])
            db.session.add(s)
            db.session.flush()
            for who in ('Wilhelmina', 'Thaddeus', 'Benedek', 'Orsolya')[:4 if n % 4 == 0 else 1 + n % 3]:
                db.session.add_all([RSVP(user_id=i.u[who], showtime_id=s.id, group_id=1, status='going'),
                                    Attendance(user_id=i.u[who], showtime_id=s.id, status='went', source='site', answered_at=at + timedelta(hours=3))])
                if who == 'Thaddeus':
                    told.rsvps.append(SharedRsvp(user_id=i.u[who], showtime_id=s.id))
        db.session.add(Stub(user_id=i.u['Wilhelmina'], title='A film kept quiet', title_key='a film kept quiet', year=1950, seen_on=today.date().replace(day=1), place='home', source='letterboxd'))
        db.session.add_all([EmojiPlot(key=f'tmdb:{f.tmdb_id}', emojis=e) for f, e in zip(films, PLOTS)])
        big = db.session.get(Movie, i.film)                                                                    # one to ask "who said it?" about
        big.cast_json = json.dumps([{'name': f'{who} Player', 'character': who} for who in ('Marguerite', 'Lysander', 'Old Tobias', 'Ferdinand', 'Celestine')])
        db.session.add(Quote(text='The tram leaves without us tonight.', movie='The Big Evening', character='Marguerite', group_id=1, added_by=i.u['Orsolya']))
        waiting = EmojiSuggestion(group_id=1, user_id=i.u['Wilhelmina'], key=f'tmdb:{films[8].tmdb_id}', emojis=PLOTS[0])
        db.session.add(waiting)
        db.session.commit()
        i.puzzle = waiting.id
    r = client().post('/api/internal/quotes/seed', json={'quotes': quotes.seed_entries()}, headers=H)          # the built-in ones, as the server has
    assert r.status_code == 200, r.get_data(as_text=True)


def _turn_it_all_on(stage):
    from app import Group, Movie, RSVP, ScrapeEvent, Showtime, Theatre, User, app, db
    import bot_posts as site_posts
    import game_switches
    import notify
    i = stage.ids
    with app.app_context():
        g = db.session.get(Group, 1)
        g.digest_enabled = g.tonight_post = g.milestones_post = g.stats_post = g.recap_post = True
        game_switches.choose(g, {row['key']: True for row in game_switches.rows(g)})
        assert all(row['on'] for row in game_switches.rows(g))
        g.trivia_post, g.bingo_card_post, g.bingo_wins_post = 'always', 'ask', 'always'
        site_posts.announce(g, ['afi'])
        afi = Theatre.query.filter_by(slug='afi').one()
        db.session.add(ScrapeEvent(theatre_id=afi.id, event_type='new_drop', payload_json=json.dumps(
            {'theatre_slug': 'afi', 'theatre_name': afi.name, 'new_showtime_count': 12})))
        for name in DMS:
            notify.set_prefs(db.session.get(User, i.u[name]), {'channels': {'discord': True}, 'types': dict.fromkeys(notify.TYPES, True)})
        # Tonight: one showing with two going. And one that's over, for "did you make it?"
        tonight = datetime.now().replace(hour=23, minute=30, second=0, microsecond=0)
        on = Showtime(movie_id=Movie.query.filter_by(title='ALPHA').one().id, theatre_id=afi.id, start_time=tonight, end_time=tonight + timedelta(hours=2))
        gone = tonight - timedelta(days=1, hours=4)
        over = Showtime(movie_id=Movie.query.filter_by(title='BRAVO').one().id, theatre_id=afi.id, start_time=gone, end_time=gone + timedelta(hours=2))
        db.session.add_all([on, over])
        db.session.flush()
        for name in ('Wilhelmina', 'Thaddeus'):
            db.session.add_all([RSVP(user_id=i.u[name], showtime_id=s.id, group_id=1, status='going') for s in (on, over)])
        db.session.commit()
        i.tonight, i.over = on.id, over.id


def _something_for_every_dm(stage):
    """What there is to tell somebody by DM: a line on the month's card this morning (Wilhelmina's, who keeps those out of
    the channel, and Thaddeus's, who doesn't), yesterday's question, and a Monday digest with
    plans to make."""
    import bingo
    import digest
    from app import Attendance, BingoCard, Group, Movie, Showtime, Theatre, TriviaAnswer, TriviaQuestion, User, Watchlist, app, db, set_share_pref
    i, today = stage.ids, datetime.now().replace(minute=0, second=0, microsecond=0)
    with app.app_context():
        db.session.add(BingoCard(group_id=1, month=bingo.month_of(today), squares_json=json.dumps(SQUARES)))
        film = Movie(title='KILO', release_year='1999', tmdb_id=969005, genres='comedy', runtime_minutes=80)
        db.session.add(film)
        db.session.flush()
        this_morning = Showtime(movie_id=film.id, theatre_id=Theatre.query.filter_by(slug='afi').one().id, start_time=today.replace(hour=10), end_time=today.replace(hour=11))
        db.session.add_all([Watchlist(user_id=i.u[who], movie_id=Movie.query.filter_by(title='CHARLIE').one().id) for who in ('Wilhelmina', 'Orsolya')])     # something to make plans about
        before = TriviaQuestion(group_id=1, slot='daily', day=today.date() - timedelta(days=1), kind='year', prompt='When did THE BIG EVENING come out?',
                                options_json=json.dumps(['1946', '1955', '1961', '1984']), answer=0, movie_id=i.film, difficulty='easy')
        db.session.add_all([this_morning, before])
        db.session.flush()
        db.session.add_all([Attendance(user_id=i.u[who], showtime_id=this_morning.id, status='went', source='site', answered_at=datetime.utcnow())
                            for who in ('Wilhelmina', 'Thaddeus')])
        db.session.add_all([TriviaAnswer(question_id=before.id, user_id=i.u[who], choice=n, correct=not n) for n, who in enumerate(('Wilhelmina', 'Thaddeus'))])
        set_share_pref(db.session.get(User, i.u['Wilhelmina']), 'games', 'never')
        db.session.commit()
        assert digest.publish(db.session.get(Group, 1), today)


def _booked(stage, *titles):
    """Films on Wilhelmina's watchlist are booked. (One is a card of its own, more are a list.)"""
    from app import Movie, Notification, app, db
    with app.app_context():
        for title in titles:
            film = Movie.query.filter_by(title=title).one()
            db.session.add(Notification(user_id=stage.ids.u['Wilhelmina'], kind='showings', movie_id=film.id, channels='discord', ready_at=datetime.utcnow(), payload_json=json.dumps(
                {'title': title, 'theatre': 'AFI Silver', 'theatre_slug': 'afi', 'first': (datetime.now() + timedelta(days=2)).isoformat(), 'count': 1})))
        db.session.commit()


def _connect_a_diary(stage):
    """An admin connected somebody's Letterboxd, who's still to say it's theirs. There's a film in it that was on here that night."""
    from app import Group, app, db
    i = stage.ids
    with app.app_context():
        slug = db.session.get(Group, 1).slug
    r = client(i.u['Orsolya']).post(f"/api/groups/{slug}/members/{i.u['Ingrith']}/edit", json={'do': 'letterboxd', 'username': 'diarymark'})
    assert r.status_code == 200, r.get_data(as_text=True)


def _say_it_on_the_site(stage):
    """What people do on the site that the bot then says: plans, a stat, polls, challenges and tournaments."""
    i = stage.ids
    site = {n: client(i.u[n]) for n in INSIDE}

    def made(r):
        assert r.status_code in (200, 201), r.get_data(as_text=True)
        return r.json
    share = lambda who, kind, **k: made(site[who].post('/api/discord/shares', json={'group_id': 1, 'kind': kind, **k}))
    share('Wilhelmina', 'rsvp', showtime_id=i.show)
    share('Thaddeus', 'invite', showtime_id=i.show, note='Meet at the door')
    share('Benedek', 'thread', showtime_id=i.show)
    stats = made(site['Wilhelmina'].get(f"/api/users/{i.u['Wilhelmina']}/tidbits?group_id=1"))
    share('Wilhelmina', 'stat', stat=next(t['name'] for t in stats if t['share']))
    share('Wilhelmina', 'recap', period=f'{datetime.now():%Y}')
    share('Benedek', 'poll', poll_id=i.poll)

    against = lambda who, *whom, **k: made(site[who].post('/api/challenges', json={
        'group_id': 1, 'visibility': 'club', 'kind': 'higher_lower', 'opponents': [i.u[n] for n in whom], 'stake': 1, 'deadline': 'tonight', 'announce': 'now', **k}))['id']
    i.asked = against('Benedek', 'Wilhelmina')                                         # she's been asked: an invite in her DMs
    i.gauntlet = against('Wilhelmina', 'Thaddeus', kind='gauntlet')
    i.on = against('Thaddeus', 'Wilhelmina')                                           # one she's in the middle of
    made(site['Wilhelmina'].post(f'/api/challenges/{i.on}/respond', json={'accept': True}))
    i.duel = against('Benedek', 'Wilhelmina', kind='connect', announce='none')         # two films to connect
    made(site['Wilhelmina'].post(f'/api/challenges/{i.duel}/respond', json={'accept': True}))
    i.done = against('Thaddeus', 'Wilhelmina')                                         # and one that's over
    made(site['Wilhelmina'].post(f'/api/challenges/{i.done}/respond', json={'accept': True}))
    for who in ('Thaddeus', 'Wilhelmina'):
        _play(site[who], i.done)

    cup = lambda who, *whom, **k: made(site[who].post('/api/tournaments', json={
        'group_id': 1, 'format': 'round_robin', 'kind': 'higher_lower', 'deadline': 'tonight', 'players': [i.u[n] for n in whom], 'stake': 1, 'announce': 'now', **k}))['id']
    i.cup_asked = cup('Benedek', 'Wilhelmina', 'Orsolya')
    i.cup_quiet = cup('Wilhelmina', 'Thaddeus', 'Orsolya', announce='none')            # the channel wasn't told
    i.cup_on = cup('Benedek', 'Wilhelmina', 'Thaddeus')
    for who in ('Wilhelmina', 'Thaddeus'):
        made(site[who].post(f'/api/tournaments/{i.cup_on}/respond', json={'accept': True}))
    from app import Tournament, app, db
    with app.app_context():
        assert db.session.get(Tournament, i.cup_on).status != 'open', 'a tournament with everybody in it starts'


def _play(them, challenge):
    """Play it to the end, whatever the answers."""
    for _ in range(60):
        q = them.get(f'/api/challenges/{challenge}/play').json.get('question')
        if not q:
            return
        r = them.post(f'/api/challenges/{challenge}/play', json={'choice': 'after', 'turn': q.get('turn')})
        assert r.status_code == 200, r.get_data(as_text=True)
    raise AssertionError('it never ended')


def _posts_about_films(stage):
    """The posts that say what somebody watched, a ticket it couldn't read, and one that doesn't say which theatre: what
    "Fix this film" and the reactions are on."""
    import letterboxd
    from app import Movie, Stub, StubPost, app, db
    i = stage.ids
    with app.app_context():
        big = db.session.get(Movie, i.film)
        s = Stub(user_id=i.u['Wilhelmina'], title=big.title, title_key=letterboxd.clean_title(big.title), year=1946, tmdb_id=big.tmdb_id,
                 seen_on=datetime.now().date(), place='theatre', source='photo', told=True, tap_club_id=1)
        db.session.add(s)
        db.session.flush()
        db.session.add(StubPost(message_id='777003', group_id=1, stub_id=s.id, read_json='{}'))
        db.session.commit()
    for mid, words in ((777001, 'A film they posted'), (777002, 'A ticket'), (777003, 'A film, and no word of where')):
        post = Post(stage.movies, False, content=words)
        post.id, post.author = mid, member(i.d['Wilhelmina'], 'Wilhelmina')
        stage.movies.up.append(post)


def _run_the_loops(stage):
    from features import alerts, games, shared, threads
    from app import DiscordPost, app, db
    with app.app_context():
        DiscordPost.query.filter_by(status='pending').update({'post_at': datetime.now() - timedelta(minutes=5)})      # (the minute somebody has to change their mind is over)
        db.session.commit()

    async def digest():
        shared.use_club(1)
        assert await alerts.post_digest(stage.movies, tag_watchers=True) is True

    sent = set()                                                                       # which of the cards somebody got

    def noted(what, send):
        async def _(user, uid, *about):
            before = len(stage.dm(int(uid)).up)
            await send(user, uid, *about)
            sent.update([what] if len(stage.dm(int(uid)).up) > before else [])
        return _
    cards = dict(alerts.CARDS)
    alerts.CARDS.update({what: noted(what, send) for what, send in cards.items()})
    _booked(stage, 'ALPHA')
    for loop in (*[threads.share_loop.coro] * 3, threads.discussion_loop.coro, games.games_loop.coro, alerts.announce_loop.coro, alerts.attendance_loop.coro,
                 alerts.notify_loop.coro, digest, alerts.notify_loop.coro):
        shared._club.set(shared._UNSET)
        if loop is digest:
            _booked(stage, 'BRAVO', 'CHARLIE')
        asyncio.run(loop())
    alerts.CARDS.update(cards)
    assert not (missing := set(cards) - sent), f'nobody was sent {both(sorted(missing))} by DM: put what it takes in the made-up club (_something_for_every_dm)'


def _ask_about_tickets(stage):
    """Tapping the reactions that need an answer: what film it was, and which theatre."""
    from features import stubs
    import stub_emoji
    i, room = stage.ids, stage.movies
    for emoji, mid in ((stub_emoji.UNSURE, 777002), (stub_emoji.WHICH, 777003)):
        before = len(room.up)
        asyncio.run(stubs.tapped(NS(emoji=emoji, guild_id=GUILD, channel_id=room.id, message_id=mid, user_id=i.d['Wilhelmina'],
                                    member=member(i.d['Wilhelmina'], 'Wilhelmina')), True))
        assert len(room.up) == before + 1, f'no question about {mid}'


def _drop_a_zip(stage):
    """Letterboxd's file, in a channel where everybody can download it: whoever put it there is told so by DM. (Everybody does, for the walk.)"""
    from features import diary_file, shared
    for name, uid in stage.ids.d.items():
        room = stage.dm(int(uid))
        before = len(room.up)
        shared._club.set(shared._UNSET)
        asyncio.run(diary_file.dropped(NS(guild=NS(id=GUILD), channel=NS(mention='#movies'), author=NS(id=int(uid), send=room.send),
                                          attachments=[NS(filename='letterboxd-export.zip')])))
        assert len(room.up) == before + 1, f'{name} was never told'
