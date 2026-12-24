"""How OMDb's plots of films begin: the emoji puzzles are made from them, and trivia asks about them.

OMDb has a film under its IMDb id, which TMDB gives us (our own films' Movie.imdb_id, the pool's FilmFacts.imdb_id). It's
asked about a film once and what it said is kept, so nobody waits while a question is made and the game goes on when OMDb
doesn't answer. There's a limit of our own on a day's calls, for all the server processes together: the scraper needs
OMDb for new films. TMDB's own plots aren't used, by the AI or for questions: tmdb_terms.py says why.
"""
import enrich

A_DAY = 80                          # asked of OMDb: trivia's own, and as many as emoji_plots tries (AT_FIRST)
FOR_TRIVIA, A_TURN = 60, 20         # of those, in a day and in an hour
ENOUGH, SENT = 100, 700             # characters: less is no story to tell, and no more than this is kept


class Unanswered(Exception):
    """OMDb didn't answer, or today's plots are used up: another film would do no better now."""


def kept():
    """{a film's TMDB id: its plot} for those that have one."""
    from app import db, FilmPlot
    return dict(db.session.query(FilmPlot.tmdb_id, FilmPlot.text).filter(FilmPlot.text != ''))


def of(f):
    """A film's: '' if it has none long enough, None if it may turn up once TMDB has said what its IMDb id is. Commits.
    Raises Unanswered."""
    from sqlalchemy.dialects.sqlite import insert
    from ai_shared import spend_today
    from app import db, FilmFacts, FilmPlot
    row, facts = (db.session.get(FilmPlot, f.tmdb_id), db.session.get(FilmFacts, f.tmdb_id)) if f.tmdb_id else (None, None)
    if row:
        return row.text
    imdb_id, sure = f.imdb_id or (facts and facts.imdb_id), bool(facts and facts.tries)
    db.session.commit()                                      # nothing's held open while it's asked
    if not enrich.omdb_ready() or not spend_today('omdb_plots', A_DAY):
        raise Unanswered()
    text = enrich.omdb_plot(f.title, f.year, imdb_id)
    if text is enrich.OMDB_FAILED:
        raise Unanswered()
    text = text[:SENT] if len(text or '') >= ENOUGH else ''
    if not text and not (imdb_id or sure):
        return None
    if f.tmdb_id:
        db.session.execute(insert(FilmPlot).values(tmdb_id=f.tmdb_id, text=text).on_conflict_do_nothing())
        db.session.commit()
    return text


def wanted():
    """The films trivia would ask about that OMDb hasn't been asked about: the clubs' calendars' first, then the best known.
    Not until TMDB has said what their IMDb id is."""
    import film_pool
    from app import db, FilmFacts, FilmPlot, Group, Showtime, _utcnow_naive
    if not Group.query.filter(Group.trivia_enabled.is_(True)).first():
        return []
    done = {tid for tid, in db.session.query(FilmPlot.tmdb_id)}
    known = {tid for tid, in db.session.query(FilmFacts.tmdb_id).filter(FilmFacts.tries > 0)}
    playing = {mid for mid, in db.session.query(Showtime.movie_id).filter(Showtime.start_time >= _utcnow_naive()).distinct()}
    films = [f for f in film_pool.films()[0] if f.tmdb_id not in done and (f.movie_id or f.votes >= film_pool.KNOWN)
             and (f.imdb_id or f.tmdb_id in known)]
    return sorted(films, key=lambda f: (f.movie_id not in playing, -f.votes))


def stock():
    """This hour's few for trivia (made_ahead.py). How many it kept."""
    from ai_shared import spend_today
    n = 0
    for f in wanted()[:A_TURN]:
        if not spend_today('film_plots', FOR_TRIVIA):
            break
        try:
            n += bool(of(f))
        except Unanswered:
            break
    return n
