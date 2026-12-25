"""What the games make ahead of time, so nobody waits while they play: a few things each hour, in the background, by one
of the server's processes (the hour is claimed in the database, so a restart in the middle just waits for the next).

What TMDB knows of each film has its own (film_facts.py).
"""
import time

START_AFTER = 180                   # seconds after a start: the site first, then the films' facts
EVERY = 3600


def jobs():
    """[(what it's called in the log, what it does)]"""
    import daily
    import emoji_plots
    import film_plots
    import film_scores
    import review_clues
    return [('daily puzzles', daily.ahead), ("films' reviews", review_clues.stock), ("critics' scores and Oscars", film_scores.stock), ('emoji puzzles', emoji_plots.stock), ('plots for trivia', film_plots.stock)]


def looked_up():
    """The films (TMDB's ids) TMDB has told us about."""
    from app import db, FilmFacts
    return {tid for (tid,) in db.session.query(FilmFacts.tmdb_id).filter(FilmFacts.tries > 0)}


def films_for(clubs, wants, rng):
    """The films these clubs play with that a game `wants`, in the order to make things of them: each club's source in its
    turn, the films people may know first."""
    import film_pool
    turns = []
    for source in sorted({g.trivia_source or 'both' for g in clubs}):
        films = [f for f in film_pool.films(source)[0] if wants(f)]
        rng.shuffle(films)
        turns.append(sorted(films, key=lambda f: f.votes < film_pool.KNOWN))
    out = {}
    for n in range(max(map(len, turns), default=0)):
        out.update((films[n].key, films[n]) for films in turns if n < len(films))
    return list(out.values())


def turn():
    """This hour's, unless another process has it."""
    from ai_shared import claim
    from app import app, db
    with app.app_context():
        if not claim('made_ahead_at', EVERY - 60):
            return
        for name, job in jobs():
            try:
                made = job()
                if made:
                    print(f'Made ahead: {made} {name}', flush=True)
            except Exception as e:                           # the others go on without it
                db.session.rollback()
                print(f'Made ahead: {name} failed: {type(e).__name__}: {e}', flush=True)


def start():
    import threading

    def run():
        time.sleep(START_AFTER)
        while True:
            try:
                turn()
            except Exception as e:
                print(f'Made ahead: {type(e).__name__}: {e}', flush=True)
            time.sleep(EVERY)
    threading.Thread(target=run, name='made-ahead', daemon=True).start()
