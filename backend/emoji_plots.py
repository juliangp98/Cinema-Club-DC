"""What the Emoji plot game (quizzes.py) tells its stories from, and the ones it has told.

A film's plot comes from OMDb, never TMDB: none of TMDB's text goes to the AI from here. OMDb has it under the film's
IMDb id, which TMDB gives us (our own films' Movie.imdb_id, the pool's FilmFacts.imdb_id). Each new puzzle is one of the
1,000 calls a day we have with OMDb, and the scraper needs those for new films, so there's a limit of our own (A_DAY),
for all the server processes together. A puzzle is made once and kept, and so is that a film has no story to tell.
"""
import time

import enrich

A_DAY = 200                         # plots asked of OMDb
ENOUGH, SENT = 100, 700             # characters: less is no story to tell, and the AI gets no more than this
REST = 300                          # seconds of kept puzzles only, once OMDb or the AI didn't answer

_rest_until = [0.0]


class Unanswered(Exception):
    """OMDb or the AI didn't answer, or today's plots are used up: another film would do no better now."""


def rest():
    """Leave OMDb and the AI alone for a while. Returns the Unanswered to raise."""
    _rest_until[0] = time.monotonic() + REST
    return Unanswered()


def kept():
    """{film_pool's key: its puzzle} for every film asked about; '': it has no story to tell."""
    from app import db, EmojiPlot
    return dict(db.session.query(EmojiPlot.key, EmojiPlot.emojis).all())


def kept_for(f, puzzles):
    """A film's puzzle among `puzzles`, '' if it has no story, None if it hasn't been asked about. A film of ours may
    have been the pool's then."""
    return puzzles.get(f.key, puzzles.get(f'tmdb:{f.tmdb_id}'))


def for_club(group):
    """{film_pool's key: its puzzle} for every puzzle this club may use, in the game or anywhere else (kept_for finds a
    film's). None it turned down; and with "Puzzles need approval" on, only those an organizer or admin said yes to."""
    from app import db, EmojiPlotChoice
    said = dict(db.session.query(EmojiPlotChoice.key, EmojiPlotChoice.ok).filter_by(group_id=group.id).all())
    return {key: emojis for key, emojis in kept().items() if emojis and said.get(key, not group.emoji_approval)}


def keep(f, emojis):
    from sqlalchemy.dialects.sqlite import insert
    from app import db, EmojiPlot
    db.session.execute(insert(EmojiPlot).values(key=f.key, emojis=emojis).on_conflict_do_nothing())   # someone else got there first
    db.session.commit()


def plot(f):
    """How OMDb's plot of a film begins, or None if it has none long enough, which is kept. Raises Unanswered."""
    from ai_shared import spend_today
    from app import db, FilmFacts
    facts = db.session.get(FilmFacts, f.tmdb_id) if f.tmdb_id else None
    imdb_id, sure = f.imdb_id or (facts and facts.imdb_id), bool(facts and facts.tries)
    db.session.commit()                                      # nothing's held open while they're asked
    if time.monotonic() < _rest_until[0] or not enrich.omdb_ready() or not spend_today('omdb_plots', A_DAY):
        raise Unanswered()
    text = enrich.omdb_plot(f.title, f.year, imdb_id)
    if text is enrich.OMDB_FAILED:
        raise rest()
    if len(text or '') >= ENOUGH:
        return text[:SENT]
    if imdb_id or sure:                                      # (else its id is still to come, and may find it)
        keep(f, '')
    return None
