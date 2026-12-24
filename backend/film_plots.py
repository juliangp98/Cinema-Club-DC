"""OMDb's plots of the films trivia asks about, kept ahead of time: nobody waits while a question is made.

They come out of the emoji puzzles' share of the calls we have with OMDb (emoji_plots.plot), a few after each scrape, and
never so many that the puzzles go without. TMDB's own plots aren't used for questions: tmdb_terms.py says why."""
A_DAY = 60                            # of emoji_plots.A_DAY
A_RUN = 30


def kept():
    """{a film's TMDB id: its plot, as OMDb begins it} for those that have one."""
    from app import db, FilmPlot
    return dict(db.session.query(FilmPlot.tmdb_id, FilmPlot.text).filter(FilmPlot.text != ''))


def fill(most=A_RUN):
    """Ask for the next few: the club's calendars' films first, then the best known. Returns how many it kept."""
    import emoji_plots
    import film_pool
    from ai_shared import spend_today
    from app import db, FilmPlot, Showtime, _utcnow_naive
    done = {tid for tid, in db.session.query(FilmPlot.tmdb_id)}
    playing = {mid for mid, in db.session.query(Showtime.movie_id).filter(Showtime.start_time >= _utcnow_naive()).distinct()}
    films = [f for f in film_pool.films('both')[1] if f.tmdb_id and f.tmdb_id not in done and (f.movie_id or f.votes >= film_pool.KNOWN)]
    n = 0
    for f in sorted(films, key=lambda f: (f.movie_id not in playing, -f.votes))[:most]:
        if not spend_today('film_plots', A_DAY):
            break
        try:
            text = emoji_plots.plot(f)
        except emoji_plots.Unanswered:
            break
        db.session.merge(FilmPlot(tmdb_id=f.tmdb_id, text=text or ''))
        db.session.commit()
        n += bool(text)
    return n
