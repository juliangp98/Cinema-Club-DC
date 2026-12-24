"""What the games make ahead of time, so nobody waits while they play: a few things each hour, in the background, by one
of the server's processes (the hour is claimed in the database, so a restart in the middle just waits for the next).

What TMDB knows of each film has its own (film_facts.py).
"""
import time

START_AFTER = 180                   # seconds after a start: the site first, then the films' facts
EVERY = 3600


def jobs():
    """[(what it's called in the log, what it does)]"""
    import emoji_plots
    import film_plots
    return [('emoji puzzles', emoji_plots.stock), ('plots for trivia', film_plots.stock)]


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
