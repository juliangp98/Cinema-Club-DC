"""Shared fixtures for the bot tests: the home club with challenges on."""
import json

import pytest

from helpers import patch_bot_api, setup_db


@pytest.fixture(autouse=True)
def nothing_sent_yet():
    """What the bot remembers sending or answering is per process: each test starts without it."""
    import icon_set
    from features import alerts, shared
    for memory in (shared._unmarked, shared._sending, shared._forget_at, alerts._digest_owed, alerts._digest_done, icon_set._have):
        memory.clear()


@pytest.fixture
def site_down(monkeypatch):
    """`down = site_down(bot, '/done')`: the bot's posts to paths with that in them fail, until `down.clear()`."""
    def start(bot, *paths):
        down, real = set(paths), bot.api.post

        async def post(path, *a, **k):
            if any(p in path for p in down):
                raise OSError('no answer')
            return await real(path, *a, **k)
        monkeypatch.setattr(bot.api, 'post', post)
        return down
    return start


@pytest.fixture
def bot():
    """The home club, with challenges on, Who said it and Higher or lower (and the puzzles off)."""
    from app import app, db, Group, Movie, Quote
    setup_db()
    with app.app_context():
        g = db.session.get(Group, 1)
        g.challenges_enabled, g.puzzle_enabled = True, False
        g.trivia_source = 'local'
        g.quizzes_json = json.dumps({'who_said': True, 'higher_lower': True})
        cast = [{'name': n, 'character': c} for n, c in (('Humphrey Bogart', 'Rick Blaine'), ('Ingrid Bergman', 'Ilsa Lund'),
                                                        ('Paul Henreid', 'Victor Laszlo'), ('Claude Rains', 'Captain Renault'))]
        db.session.add(Movie(title='CASABLANCA', release_year='1942', tmdb_id=979999, cast_json=json.dumps(cast)))
        db.session.add(Quote(text='Here’s looking at you, kid.', movie='Casablanca', character='Rick'))
        db.session.commit()
    return patch_bot_api()
