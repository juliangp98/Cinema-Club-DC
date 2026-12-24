"""Make the demo's database: a fresh copy of the test database, a club of five made-up people
(settings.py) with every game on, and two months of history: past screenings with check-ins (bingo,
crew nights, kernels), Letterboxd diaries with ratings and reviews, the built-in quotes, and a
fortnight of showings to come. Offline.

    tests/.venv/bin/python tests/demo/build.py               # starts over each time
    tests/.venv/bin/python tests/demo/build.py --scrape      # today's real showtimes too: asks the theatres' sites, takes minutes

What's in it is picked at random but the same every time (a fixed seed)."""
import json
import os
import random
import shutil
import subprocess
import sys
from datetime import date, datetime, timedelta

import settings
from settings import DB, GROUP as G, GUILD, MEMBERS, ROOT, U

for leftover in (f'{DB}-wal', f'{DB}-shm'):
    if os.path.exists(leftover):
        os.remove(leftover)
shutil.copy(f'{ROOT}/tests/fixtures/base.db', DB)

from app import app, db, prepare_db  # noqa: E402
from app import Attendance, DiscordServerMember, Group, GroupMembership, LetterboxdEntry, Movie, RSVP, Showtime, Theatre, User  # noqa: E402

rng = random.Random(1104)

# Short reviews in members' own voices (written for the demo); none names a film, year or person.
REVIEWS = [
    "The last twenty minutes made me forget to breathe.", "Gorgeous to look at, hollow in the middle.",
    "I laughed harder than anyone else in the room and I'm not sorry.", "Every shot could hang in a museum.",
    "Too long by a reel, but that ending earns it.", "The score is doing all the heavy lifting here.",
    "A slow burn that never quite catches fire.", "Watched it on film and the grain alone was worth the ticket.",
    "I don't think I've ever been this tense in a theatre.", "Charming, odd, and much sadder than it lets on.",
    "The kind of movie they forgot how to make.", "Perfectly fine. Forgot it by the parking lot.",
    "A masterclass in saying everything with a glance.", "Messy, loud, and exactly what I wanted on a Friday.",
    "The crowd cheered at the twist and honestly so did I.", "Beautiful and cruel in equal measure.",
]


def members():
    import discord_servers
    for uid, name, email, role, did, color in MEMBERS.values():
        u = db.session.get(User, uid) or User(id=uid, name=name)
        u.name, u.email, u.discord_user_id, u.avatar_color, u.is_active, u.is_guest = name, email, str(did), color, True, False
        db.session.add(u)
        db.session.flush()
        m = GroupMembership.query.filter_by(user_id=uid, group_id=G).first() or GroupMembership(user_id=uid, group_id=G)
        m.role, m.status = role, 'active'
        db.session.add_all([m, DiscordServerMember(guild_id=GUILD, discord_user_id=str(did))])
    db.session.commit()
    discord_servers.adopt_home(GUILD, '901', 'Demo server', 'movies')
    print('members:', GroupMembership.query.filter_by(group_id=G, status='active').count())


def seed_quotes():
    import quotes
    r = app.test_client().post('/api/internal/quotes/seed', json={'quotes': quotes.seed_entries()},
                               headers={'X-Internal-Token': settings.TOKEN})
    print('quotes:', r.json)


# Emoji plots by hand, since the AI's off here: The Godfather, Psycho, The Third Man, The Big Lebowski, Ponyo, The Birds, Sneakers, The Natural
PUZZLES = {238: '👴🌹🐴🛏️🔫', 539: '💵🚗🌧️🏨🚿🔪', 1092: '✍️🏙️⚰️👣🎡', 115: '🛁🧳🎳🥛😎', 12429: '🐟👧🌊👦🍜', 571: '👩💚🐦🏫🏃',
           2322: '👓🔌📦🕵️📞', 11393: '⚾🌳⚡🏏🎆'}


# And what TMDB's reviews would have given, for the same films.
LINES = ["I sat through all the credits because I wasn't ready to go outside yet.", 'It takes its time, and every minute of that time is well spent.',
         "Nobody I've shown it to has ever talked during the last scene.", 'I remember the rooms in it better than some I have lived in.']


def switch_everything_on():
    g = db.session.get(Group, G)
    g.trivia_enabled = g.trivia_anytime = g.bingo_enabled = g.bingo_home = g.challenges_enabled = True
    g.trivia_source = 'both'
    g.quizzes_json = json.dumps({k: True for k in ('higher_lower', 'who_said', 'still', 'reviews', 'emoji')})
    from app import EmojiPlot, EmojiSuggestion, ReviewClues, _utcnow_naive
    db.session.add_all([EmojiPlot(key=f'tmdb:{tid}', emojis=e) for tid, e in PUZZLES.items()])
    db.session.add(EmojiSuggestion(group_id=G, user_id=U['ana'], key='tmdb:571', emojis='🎁🦜🚤🏡🐦🐦🐦'))        # The Birds, waiting for a yes
    db.session.add_all([ReviewClues(tmdb_id=tid, lines_json=json.dumps(LINES), count=len(LINES), asked_at=_utcnow_naive()) for tid in PUZZLES])
    db.session.commit()
    print('games: all on; trivia from our films and the TMDB pool')


def screenings(start, end, n):
    """`n` past screenings between `start` and `end` (dates), at the club's
    repertory venues, of films we have with a year: matinees, evenings, late
    shows, some on film."""
    films = [m for m in Movie.query.filter(Movie.release_year.isnot(None)) if (m.release_year or '').isdigit()]
    old = [m for m in films if int(m.release_year) < 1960]
    venues = Theatre.query.filter(Theatre.slug.in_(('suns', 'afi', 'avalon', 'nga', 'angelika-popup', 'alamo-dc'))).all()
    out, days = [], (end - start).days + 1
    for i in range(n):
        m = rng.choice(old if old and i % 4 == 0 else films)
        day = start + timedelta(days=rng.randrange(days))
        hour, minute = rng.choice([(13, 0), (15, 30), (19, 0), (19, 30), (21, 45), (22, 15)])
        s = Showtime(movie_id=m.id, theatre_id=rng.choice(venues).id,
                     start_time=datetime(day.year, day.month, day.day, hour, minute),
                     format_label=rng.choice([None, None, '35mm', '70mm', 'DCP']))
        db.session.add(s)
        out.append(s)
    db.session.flush()
    return out


def check_ins(shows):
    """Each member went to a handful (said Going first for most); every
    third screening is a crew night (three or more of them)."""
    count = 0
    for i, s in enumerate(shows):
        who = list(U.values()) if i % 3 == 0 else rng.sample(list(U.values()), rng.randint(1, 2))
        for uid in who:
            if rng.random() < 0.8:
                db.session.add(RSVP(user_id=uid, showtime_id=s.id, group_id=G, status='going',
                                    created_at=s.start_time - timedelta(days=2), updated_at=s.start_time - timedelta(days=2)))
            db.session.add(Attendance(user_id=uid, showtime_id=s.id, status='went', source='site',
                                      answered_at=s.start_time + timedelta(hours=3)))
            count += 1
    return count


def diaries():
    """Ana, Ben and Dee connected Letterboxd: films from our list and TMDB's,
    rated, a few with a short review, some this month (home bingo)."""
    from app import PoolFilm
    pool = PoolFilm.query.filter(PoolFilm.year.isnot(None)).order_by(PoolFilm.vote_count.desc()).limit(400).all()
    ours = [m for m in Movie.query.filter(Movie.tmdb_id.isnot(None))]
    today, made = date.today(), 0
    for name in ('ana', 'ben', 'dee'):
        u = db.session.get(User, U[name])
        u.letterboxd_username, u.letterboxd_sync, u.letterboxd_ratings = f'{name}_demo', True, name != 'dee'
        for k in range(18):
            pick = rng.choice(pool) if pool and k % 3 else rng.choice(ours)
            title, year = pick.title, (pick.year if hasattr(pick, 'year') else int(pick.release_year or 0) or None)
            watched = today - timedelta(days=rng.randrange(0, 75))
            db.session.add(LetterboxdEntry(
                user_id=u.id, guid=f'demo-{name}-{k}', watched_on=watched, title=title, year=year, tmdb_id=pick.tmdb_id,
                rating=rng.choice([2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0]), rewatch=rng.random() < 0.15,
                link=f'https://letterboxd.com/{name}_demo/film/demo-{k}/', status='unmatched',
                review=rng.choice(REVIEWS) if rng.random() < 0.4 else None,
                genres=getattr(pick, 'genres', None), runtime=getattr(pick, 'runtime_minutes', None),
                language=getattr(pick, 'original_language', None)))
            made += 1
    return made


prepare_db()
if '--scrape' in sys.argv:
    subprocess.run([sys.executable, 'scraper.py', '--city', 'dc'], check=True)
with app.app_context():
    members()
    seed_quotes()
    switch_everything_on()
    today = date.today()
    first = today.replace(day=1)
    last_month = (first - timedelta(days=1)).replace(day=1)
    before = screenings(last_month, first - timedelta(days=1), 18)
    this = screenings(first, today - timedelta(days=1), 9) if today > first else []
    coming = [] if '--scrape' in sys.argv else screenings(today, today + timedelta(days=13), 60)
    print('screenings:', len(before), 'last month,', len(this), 'this month,', len(coming), 'to come; check-ins:', check_ins(this + before))
    print('diary entries:', diaries())
    import bingo                                  # last month's card (the site makes it when it's first shown)
    bingo.card_for(db.session.get(Group, G), bingo.month_of(last_month))
    db.session.commit()
    print('films:', Movie.query.count(), '| in', DB)
