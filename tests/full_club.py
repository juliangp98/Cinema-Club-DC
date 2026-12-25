"""A club with something in every part of it, for the tests that go everywhere: seven people it can
be seen as, plans, watchlists, history, quotes, polls, games, challenges, a tournament and what the
bot has up. Everybody's name, and everything they wrote, is a word found nowhere else, so a test can
look for it in an answer (`WORDS`)."""
import json
from datetime import datetime, timedelta
from types import SimpleNamespace as NS

from helpers import H, all_linked_present, client, setup_db, todays_puzzle

GUILD, OTHER_GUILD = 900, 4040                # the club's server, and one that isn't connected to any
STRANGER = 999111                             # nobody: no account, in no server
RUNS_SERVER, NEWCOMER = 8010, 8011            # in the club's server with no account: one runs it, one's new
# name → (Discord id, role in the club, or how they aren't in it)
PEOPLE = {'Orsolya': (8001, 'admin'), 'Benedek': (8002, 'organizer'), 'Wilhelmina': (8003, 'member'), 'Thaddeus': (8004, 'member'),
          'Ingrith': (8005, 'viewer'), 'Remigius': (8006, 'removed'), 'Quillon': (8007, 'outside'), 'Severin': (8009, 'left')}
CLUB_NAME = 'Palimpsest Picture Society'
ASKING = 'Philippa'                      # asking to join: for whoever runs the club to know, and nobody else
INSIDE = [n for n, (_, role) in PEOPLE.items() if role not in ('removed', 'left', 'outside')]
WROTE = {'bio': 'Collects ticket biographs', 'quote': 'Never trust a quotemark at midnight', 'poll': 'Pollmark of the year', 'nominee': 'Nomineemark',
         'talk': 'Talkmark: saving four seats', 'review': 'Reviewmark, and a slow one', 'roast': 'Roastmark', 'trivia': 'Triviamark: which came first?',
         'draft': 'Draftmark', 'wish': 'WISHMARK', 'saw': 'SEENMARK', 'letterboxd': 'lboxdmark', 'handle': 'handlemark'}
# What only the club's people may read, in lower case. (Not the films it's going to: anyone may see what's playing.)
WORDS = [w.lower() for w in (*INSIDE, 'Leocadia', ASKING, CLUB_NAME, 'fullclub.test', *WROTE.values())]


def told(text):
    """Which of the club's words are in this."""
    text = str(text).lower()
    return [w for w in WORDS if w in text]


def kept():
    """Every row in the database, to see whether something changed: {(table, its columns and values)}."""
    import sqlite3
    from app import app
    with sqlite3.connect(app.config['SQLALCHEMY_DATABASE_URI'].removeprefix('sqlite:///')) as db:
        db.row_factory = sqlite3.Row
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        return {(t, tuple(zip(row.keys(), row))) for t in tables for row in db.execute(f'SELECT * FROM "{t}"')}


def changed(before, besides=None):
    """What's different since `kept()`: the rows, old and new. `besides`: not the ones that are this user's own.
    (Nor what the bot may do in a server, which it writes down whenever /setup is looked at, nor that somebody has heard enough
    about zips in channels: that's kept by the Discord id of whoever pressed, and says nothing of a club.)"""
    def own(row):
        table, values = row[0], dict(row[1])
        if table == 'bot_setting' and values['key'].startswith('zip-told:'):
            return True
        return besides is not None and (values['id'] if table == 'user' else values.get('user_id')) == besides
    return [row for row in before ^ kept() if row[0] != 'discord_server' and not own(row)]


# The day's puzzle, one of each game of it, about nobody
PUZZLES = {
    'four_reels': {'films': {str(i): {'id': i, 'title': f'Reel {i}', 'year': 1950 + i, 'poster_url': None} for i in range(1, 17)}, 'tiles': list(range(1, 17)),
                   'groups': [{'key': f'about:{n}', 'name': n, 'films': list(range(k * 4 + 1, k * 4 + 5))} for k, n in enumerate(('A heist', 'Ghosts', 'Trains', 'Boxing'))]},
    'deep_cuts': {'prompts': [{'who': str(p), 'name': f'Somebody {p}', 'photo': None, 'ask': f'Name a film with Somebody {p}', 'films': [
        {'id': p * 10 + k, 'names': ['The Big Evening' if not k else f'Deep Film {p}{k}'], 'year': 1950 + k, 'votes': v, 'poster': None}
        for k, v in enumerate((9000, 2000, 500, 100, 5))]} for p in range(1, 6)]},
    'grid': {'cols': ['Before 1990', 'Drama', 'One-word title'], 'rows': [{'who': str(p), 'name': f'Somebody {p}', 'photo': None, 'films': [
        {'id': p * 10 + k, 'names': ['The Big Evening' if not k else f'Square{p}{k}'], 'year': 1950 + k * 6, 'votes': 900, 'genres': [18], 'poster': None} for k in range(6)]} for p in (1, 2, 3)]},
    'connect': {'from': {'id': 960000, 'title': 'ALPHA', 'year': 1950, 'poster_url': None}, 'to': {'id': 960001, 'title': 'BRAVO', 'year': 1962, 'poster_url': None}, 'cast': [502],
                'way': [{'id': 960000, 'title': 'ALPHA', 'year': 1950, 'poster_url': None}, {'id': 502, 'name': 'Somebody Two', 'photo': None}, {'id': 960001, 'title': 'BRAVO', 'year': 1962, 'poster_url': None}]},
    'marquee': {'film': {'id': 969001, 'title': 'The Big Evening', 'year': 1946, 'poster_url': None}, 'genre': 'Drama'},
    'timeline': {'films': [{'id': 970 + i, 'title': f'Reel {i}', 'year': 1950 + i * 7 % 40, 'poster_url': None} for i in range(10)]},
    'run': {'mode': '', 'chain': [{'key': f'x{i}', 'title': f'Reel {i}', 'year': 1950 + i * 3, 'poster_url': None} for i in range(11)]},
}


def build():
    """Makes it, over the base data. Returns the ids: people by name (`u`), and one of everything (`film`, `show`, `poll`…)."""
    from app import (Attendance, DiscordServerMember, Group, GroupMembership, KernelGift, LetterboxdEntry, LetterboxdPast, Message, Movie, PollDraft, Quote, REMOVED, Roast,
                     RSVP, SavedSearch, Showtime, Stub, StubPost, Theatre, TriviaQuestion, User, Watchlist, _utcnow_naive, app, db, set_share_pref)
    import discord_servers
    import letterboxd
    setup_db()
    now, u, ids = datetime.now().replace(minute=0, second=0, microsecond=0), {}, NS()
    with app.app_context():
        for t in ('Leocadia',):
            db.session.get(User, 4).name = t                                          # who the base data has as its admin
        g = db.session.get(Group, 1)
        g.name = CLUB_NAME
        g.puzzle_enabled = g.trivia_enabled = g.trivia_anytime = g.bingo_enabled = g.bingo_home = g.challenges_enabled = g.count_posts = True
        g.trivia_source, g.quizzes_json = 'local', json.dumps({k: True for k in ('higher_lower', 'who_said', 'emoji')})
        other = Group(name='Somewhere Else', slug='somewhere-else', is_public=False)
        db.session.add(other)
        for name, (did, role) in PEOPLE.items():
            u[name] = User(name=name, discord_user_id=str(did), is_active=True, email=None if name == 'Thaddeus' else f'{name.lower()}@fullclub.test')
            db.session.add(u[name])
        db.session.flush()
        for name, (_, role) in PEOPLE.items():
            row = {'removed': dict(group_id=1, role='member', status=REMOVED, removed_at=_utcnow_naive()),
                   'left': dict(group_id=1, role='member', status=REMOVED, left_at=_utcnow_naive()),
                   'outside': dict(group_id=other.id, role='admin', status='active')}.get(role, dict(group_id=1, role=role, status='active'))
            db.session.add(GroupMembership(user_id=u[name].id, **row))
        w, t, b, o = u['Wilhelmina'], u['Thaddeus'], u['Benedek'], u['Orsolya']
        w.bio, w.letterboxd_username, w.letterboxd_sync, w.letterboxd_ratings = WROTE['bio'], WROTE['letterboxd'], True, True
        w.discord_username, w.taste_public = WROTE['handle'], True
        for who in (w, t, b, o):                                                      # nobody's shy: what can be seen is
            for kind in ('rsvp', 'watchlist', 'milestones', 'stat', 'challenge'):
                set_share_pref(who, kind, 'always')

        # The day's puzzle: sixteen made-up films in four groups
        import puzzles
        from app import Puzzle, PuzzlePlay
        ids.day = puzzles.today().isoformat()
        db.session.add(Puzzle(day=puzzles.today(), kind='four_reels', state_json=json.dumps(PUZZLES['four_reels'])))
        todays_puzzle('four_reels')

        db.session.add_all([Puzzle(kind=kind, state_json=json.dumps(state)) for kind, state in PUZZLES.items() for _ in range(2)])      # and two of each any time
        db.session.flush()
        for kind in ('grid', 'marquee'):                                                # Wilhelmina's in the middle of two that take a title
            db.session.add(PuzzlePlay(id=f'hers-{kind}', puzzle_id=Puzzle.query.filter_by(kind=kind, day=None).first().id, kind=kind, day=puzzles.today(), user_id=w.id, group_id=1,
                                      state_json=json.dumps(puzzles.GAMES[kind].begin(datetime.utcnow()))))
        # One wouldn't take a title of hers. She's sent one on, and could send the other
        from app import AnswerAsk
        hers = PuzzlePlay.query.filter_by(id='hers-marquee').one()
        hers.state_json = json.dumps({**json.loads(hers.state_json), 'out': 2, 'refused': [[0, 'that one', None], [0, 'the other one', None]]})
        ask = AnswerAsk(play_id=hers.id, puzzle_id=hers.puzzle_id, user_id=hers.user_id, kind='marquee', at=0, said='that one', asked='The title on the marquee')
        db.session.add(ask)
        db.session.flush()
        ids.answer = ask.id

        # Films: ten with a year for the games, one on now that they're going to, one they want, one they saw
        afi, suns = (Theatre.query.filter_by(slug=s).one() for s in ('afi', 'suns'))
        for i, (title, year) in enumerate((('ALPHA', 1950), ('BRAVO', 1962), ('CHARLIE', 1971), ('DELTA', 1984), ('ECHO', 1990), ('FOXTROT', 1999),
                                           ('GOLF', 2004), ('HOTEL', 2011), ('INDIA', 2018), ('JULIET', 1977))):
            db.session.add(Movie(title=title, release_year=str(year), tmdb_id=960000 + i, genres='drama', runtime_minutes=90 + i))
        film = Movie(title='THE BIG EVENING', release_year='1946', tmdb_id=969001, genres='drama,romance', runtime_minutes=101, director='Ada Marsh')
        wish, saw = Movie(title=WROTE['wish'], release_year='1955', tmdb_id=969002), Movie(title=WROTE['saw'], release_year='1961', tmdb_id=969003)
        over = Movie(title='THE EARLIER EVENING', release_year='1948', tmdb_id=969004)
        db.session.add_all([film, wish, saw, over])
        db.session.flush()

        def showing(movie, days, theatre=afi, hour=19, **k):
            at = (now + timedelta(days=days)).replace(hour=hour)
            s = Showtime(movie_id=movie.id, theatre_id=theatre.id, start_time=at, end_time=at + timedelta(hours=2), **k)
            db.session.add(s)
            db.session.flush()
            return s
        soon, later, past = showing(film, 1, format_label='35mm'), showing(film, 4, suns), showing(over, -2)
        for title in ('ALPHA', 'BRAVO', 'CHARLIE'):
            showing(Movie.query.filter_by(title=title).one(), 2, suns, hour=21)
        for who, s, status in ((w, soon, 'going'), (t, soon, 'going'), (b, soon, 'maybe'), (w, later, 'going'), (w, past, 'going'), (t, past, 'going')):
            db.session.add(RSVP(user_id=who.id, showtime_id=s.id, group_id=1, status=status))
        db.session.add_all([Attendance(user_id=who.id, showtime_id=past.id, status='went', source='site', answered_at=_utcnow_naive()) for who in (w, b)])
        db.session.add_all([Watchlist(user_id=who.id, movie_id=m.id, share_discord=True) for who, m in ((w, wish), (w, film), (t, film), (b, wish))])
        db.session.add_all([Message(user_id=w.id, showtime_id=s.id, group_id=1, body=WROTE['talk']) for s in (soon, past)])
        db.session.add(KernelGift(giver_id=t.id, recipient_id=w.id, group_id=1, showtime_id=past.id, week=now.date() - timedelta(days=now.weekday()), amount=2))
        for who in (o, b, w, t):                                                      # kernels to put in
            db.session.add(KernelGift(giver_id=u['Quillon'].id, recipient_id=who.id, group_id=1, showtime_id=past.id, week=datetime(2026, 1, 5).date(), amount=20))

        # What they saw elsewhere: a diary, and a post about it in the channel
        day = now.date() - timedelta(days=3)
        db.session.add(LetterboxdEntry(user_id=w.id, guid='full-1', watched_on=day, title=saw.title, year=1961, tmdb_id=969003, rating=4.5, review=WROTE['review'],
                                       link=f"https://letterboxd.com/{WROTE['letterboxd']}/film/seen/", genres='drama', runtime=99))
        stub = Stub(user_id=w.id, title=saw.title, title_key=letterboxd.clean_title(saw.title), year=1961, tmdb_id=969003, seen_on=day, place='theatre',
                    theatre_id=suns.id, source='post', rating=4.5, review=WROTE['review'], tap_club_id=1)
        db.session.add(stub)
        db.session.flush()
        db.session.add_all([StubPost(message_id='777001', group_id=1, stub_id=stub.id, username=WROTE['letterboxd'], read_json='{}'),
                            StubPost(message_id='777004', group_id=1, username='nobodys_yet', read_json=json.dumps({       # Filmlinkd's, about a Letterboxd that's nobody's here
                                'username': 'nobodys_yet', 'name': 'Nobody', 'title': 'ALPHA', 'year': None, 'watched_on': None, 'rating': None, 'liked': False,
                                'rewatch': False, 'review': '', 'link': None, 'spoilers': False})),
                            StubPost(message_id='777002', group_id=1, read_json=json.dumps({'by': str(PEOPLE['Wilhelmina'][0])}))])      # a ticket it couldn't place

        # …and the whole of her diary, from the file Letterboxd gave her
        db.session.add(LetterboxdPast(user_id=w.id, title='The Longer Diary', title_key='the longer diary', year=1950))
        w.letterboxd_past_at = _utcnow_naive()

        quote = Quote(text=WROTE['quote'], movie='Seenmark', character='The Usher', group_id=1, added_by=w.id)
        roast = Roast(id='roastroast12', viewer_id=t.id, about_id=w.id, group_id=1, words=f"{WROTE['roast']}: THEM would rather queue than YOU.", by='facts', created_at=_utcnow_naive())
        question = TriviaQuestion(group_id=1, day=now.date(), slot=f'{w.id}:1', asked_by=w.id, kind='year', prompt=WROTE['trivia'],
                                  options_json=json.dumps(['1946', '1955', '1961', '1984']), answer=0, movie_id=film.id, difficulty='easy')
        draft = PollDraft(group_id=1, user_id=b.id, prompt=WROTE['draft'], data_json=json.dumps(
            {'title': WROTE['draft'], 'poll_type': 'prediction', 'categories': [{'title': 'Best', 'options': [{'text': 'One'}, {'text': 'Two'}]}]}))
        search = SavedSearch(user_id=w.id, group_id=1, label='Musicals', params_json=json.dumps({'genres': 'musical'}))
        db.session.add_all([quote, roast, question, draft, search])
        db.session.commit()
        discord_servers.adopt_home(str(GUILD), '901', 'Club', 'movies')
        ids.u = {n: x.id for n, x in u.items()}
        ids.d = {n: did for n, (did, _) in PEOPLE.items()}
        ids.__dict__.update(film=film.id, wish=wish.id, saw=saw.id, show=soon.id, later=later.id, past=past.id, quote=quote.id, roast=roast.id,
                            question=question.id, draft=draft.id, stub=stub.id, search=search.id, other=other.id)
    all_linked_present()
    with app.app_context():
        DiscordServerMember.query.filter_by(discord_user_id=str(ids.d['Quillon'])).delete()      # (who isn't in this server)
        db.session.commit()

    def made(r, status=(200, 201)):
        assert r.status_code in status, r.get_data(as_text=True)
        return r.json
    site = {n: client(ids.u[n]) for n in INSIDE}
    nominees = [{'text': WROTE['nominee']}, {'text': 'The other one'}]
    poll = lambda title, **k: made(site['Benedek'].post('/api/groups/1/polls', json={'title': title, 'poll_type': 'prediction', 'scoring_mode': 'single',
                                                                                     'categories': [{'title': 'Best picture', 'options': nominees}], **k}))
    opened, closed = poll(WROTE['poll']), poll(f"{WROTE['poll']}, last time")
    for p in (opened, closed):
        category = p['categories'][0]
        for who, n in (('Wilhelmina', 0), ('Thaddeus', 1)):
            made(site[who].post(f"/api/polls/{p['id']}/vote", json={'votes': [{'category_id': category['id'], 'option_id': category['options'][n]['id']}]}))
    ids.poll, ids.closed, ids.category, ids.option = opened['id'], closed['id'], opened['categories'][0]['id'], opened['categories'][0]['options'][0]['id']
    challenge = lambda **k: made(site['Wilhelmina'].post('/api/challenges', json={
        'group_id': 1, 'visibility': 'club', 'kind': 'higher_lower', 'opponents': [ids.u['Thaddeus']], 'stake': 2, 'deadline': 'tonight', 'announce': 'now', **k}))['id']
    ids.challenge, ids.private = challenge(), challenge(visibility='players')
    from app import FilmFacts, PoolFilm
    with app.app_context():                                                             # two films whose takings are known, for Closest without going over
        for n in (0, 1):
            db.session.add(PoolFilm(tmdb_id=968000 + n, title=f'MONEY {n}', year=1995 + n, vote_count=9000, poster_url=f'https://image.tmdb.org/t/p/w500/money{n}.jpg'))
            db.session.add(FilmFacts(tmdb_id=968000 + n, revenue=187_400_000, budget=60_000_000, asked_at=datetime.utcnow()))
        for n in range(8):                                                             # and eight to connect, each with somebody the next one has too
            cast = [[968300 + (n + k) % 8, f'Link {(n + k) % 8}', None, 'Role'] for k in range(2)]
            db.session.add(PoolFilm(tmdb_id=968100 + n, title=f'CHAINED {n}', year=1980 + n, vote_count=9000, poster_url=f'https://image.tmdb.org/t/p/w500/chain{n}.jpg'))
            db.session.add(FilmFacts(tmdb_id=968100 + n, cast_json=json.dumps(cast), cast_names='\n'.join(c[1] for c in cast), asked_at=datetime.utcnow()))
        db.session.commit()
    ids.closest = made(site['Wilhelmina'].post('/api/closest', json={'group_id': 1, 'film': 968000, 'deadline': 'tonight', 'announce': 'now'}))['on']['id']
    ids.cup = made(site['Wilhelmina'].post('/api/tournaments', json={'group_id': 1, 'format': 'round_robin', 'kind': 'higher_lower', 'deadline': 'tonight',
                                                                     'players': [ids.u['Thaddeus'], ids.u['Benedek']], 'stake': 1, 'announce': 'now'}))['id']
    # Somebody asking to join, with Wilhelmina's link
    with app.app_context():
        asker = User(name=ASKING, email='asking@fullclub.test', is_active=True)
        db.session.add(asker)
        db.session.commit()
        ids.asker = asker.id
    ids.link = made(site['Wilhelmina'].get('/api/groups/' + made(site['Orsolya'].get('/api/groups/by-id/1'))['slug'] + '/link'))['url'].rsplit('/', 1)[1]
    made(client(ids.asker).post(f'/api/join/{ids.link}'))
    ids.request = made(site['Orsolya'].get('/api/groups/' + made(site['Orsolya'].get('/api/groups/by-id/1'))['slug'] + '/requests'))['waiting'][0]['id']
    who = {'discord_user_id': str(ids.d['Wilhelmina']), 'group_id': 1, 'create': '1', 'guild_id': str(GUILD)}
    ids.round = made(client().post('/api/internal/quizzes', headers=H, json={**who, 'kind': 'higher_lower', 'action': 'start'}))['id']
    return ids
