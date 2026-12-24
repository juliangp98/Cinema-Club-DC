"""Guess from the reviews' clues (quizzes.py plays them): a line from a review that hints at a film and doesn't name it.

TMDB's reviews are read ahead of time (stock, a few films an hour, from made_ahead.py) and only their best lines kept, so
a round never asks TMDB anything. Its six months hold for these too (tmdb_terms.py): they're read again after five, and
gone after six if it hasn't answered by then.

The club's own are in the diaries of the members who allow it (User.letterboxd_clues), and are read there when a round
starts: whoever turns that off, or leaves, isn't in the next one. A clue says it's from a member's Letterboxd diary, never whose.
"""
import html
import json
import random
import re
import time

import film_pool

NEEDED = 3                          # lines a round shows
EACH, KEPT = 2, 8                   # of one review, and of one film
SHORT, LONG = 25, 220               # characters
A_TURN, PAUSE = 120, 0.5            # films asked about in an hour, and the seconds between two
DOWN_AFTER = 3                      # this many failures in a row: it's TMDB, not the film


# ─── A review's lines ─────────────────────────────────────────────────────────

def telling(f):
    """The check a line has to pass: nothing from the title, not the year, nobody's name."""
    return film_pool.giveaway(f.title, f.year, [*f.directors, *f.cast[:6], *f.characters[:6]])


def plain(text):
    """A review without its markdown: TMDB's have **bold**, _italics_, [links](…), # headings and > quotes."""
    text = re.sub(r'</?[a-zA-Z][^<>]{0,200}>', '', html.unescape(text or ''))
    text = re.sub(r'!?\[([^\]]*)\]\([^)]*\)', r'\1', text)
    text = re.sub(r'(?m)^\s*(?:#{1,6}\s+|>+\s*|[-*+]\s+|(?:[-*_]\s*){3,}$)', '', text)
    for _ in range(2):                                          # ***both*** and **one inside *another***
        text = re.sub(r'(?<![\w\\])(\*{1,3}|_{1,3}|~~|`{1,3})(?=\S)(.+?)(?<=[^\s\\])\1(?!\w)', r'\2', text)
    text = re.sub(r'(?<!\w)(?:\*{2,}|_{2,}|`+)|(?:\*{2,}|_{2,}|`+)(?!\w)', '', text)       # one that never closed
    return re.sub(r'\\([\\`*_{}\[\]()#+.!>~-])', r'\1', text)


def lines(review, tells):
    """The best lines of a review, the longest first: they hint, and don't give the film away (`tells`: telling). None of
    one that's mostly names and plot, or that says it has spoilers."""
    all_ = [x.strip() for x in re.split(r'(?<=[.!?])\s+|\n+', plain(review)) if x.strip()]
    fine = [x for x in all_ if not tells(x)]
    if len(fine) < len(all_) * 0.4 or re.search(r'\bspoilers?\b', review or '', re.I):
        return []
    return sorted((x for x in fine if SHORT <= len(x) <= LONG and 'http' not in x and 'www.' not in x), key=len, reverse=True)[:EACH]


# ─── What there is ────────────────────────────────────────────────────────────

def counts():
    """{TMDB's id: how many lines of its reviews we keep}, for the films with any."""
    from app import db, ReviewClues
    return dict(db.session.query(ReviewClues.tmdb_id, ReviewClues.count).filter(ReviewClues.count > 0))


def diaries(group, but=()):
    """{TMDB's id: [review]} from the diaries of this club's members who allow it, without `but`'s (who's playing)."""
    import letterboxd
    from app import LetterboxdEntry, User, member_ids
    out = {}
    for e in (LetterboxdEntry.query.join(User, User.id == LetterboxdEntry.user_id)
              .filter(LetterboxdEntry.user_id.in_(member_ids(group.id) - set(but)), LetterboxdEntry.review.isnot(None),
                      LetterboxdEntry.tmdb_id.isnot(None), User.is_active.isnot(False), User.letterboxd_clues.isnot(False), letterboxd.counts_in(group.id))):
        out.setdefault(e.tmdb_id, []).append(e.review)
    return out


def three(f, reviews, rng):
    """A round's clues about a film, [{text, from}], in the order they're shown: the club's own `reviews`, then TMDB's.
    None if there aren't enough."""
    from app import db, ReviewClues
    if not (f.directors or f.cast):                          # we don't know whose names would give it away
        return None
    tells, row = telling(f), db.session.get(ReviewClues, f.tmdb_id)
    club = [x for review in reviews for x in lines(review, tells)]
    tmdb = [x for x in json.loads(row.lines_json) if not tells(x)] if row else []
    found = {}
    for some, whose in ((club, 'club'), (tmdb, 'tmdb')):
        for x in rng.sample(some, len(some)):
            found.setdefault(x.lower(), {'text': x, 'from': whose})
    return list(found.values())[:NEEDED] if len(found) >= NEEDED else None


def nothing_yet(group):
    """Why this club has no reviews to play with, or None if it has some."""
    import quizzes
    from app import db, Movie
    have = {tid for tid, n in counts().items() if n >= NEEDED}
    if have and group.trivia_source in ('local', 'tmdb'):
        ours = {tid for (tid,) in db.session.query(Movie.tmdb_id).filter(Movie.tmdb_id.isnot(None))}
        have = have & ours if group.trivia_source == 'local' else have - ours
    if have or quizzes.RULES['reviews'][0](group, random.Random()):
        return None
    return 'No reviews to go by yet. More are read every hour, so try again later.'


# ─── Reading TMDB's ───────────────────────────────────────────────────────────

def wanted(rng=random):
    """The films whose reviews to read next, for the clubs that play: those read five months ago, then those never read.
    Not until TMDB has said who's in it, or a name could slip through."""
    import made_ahead
    import quizzes
    import tmdb_terms
    from app import db, Group, ReviewClues
    clubs = [g for g in Group.query if quizzes.on(g, 'reviews')]
    if not clubs:
        return []
    read, known = dict(db.session.query(ReviewClues.tmdb_id, ReviewClues.asked_at)), made_ahead.looked_up()
    old = tmdb_terms._now() - tmdb_terms.OLD
    films = made_ahead.films_for(clubs, lambda f: f.tmdb_id in known and not tmdb_terms.waiting(('reviews', f.tmdb_id))
                                 and (f.tmdb_id not in read or read[f.tmdb_id] < old), rng)
    return sorted(films, key=lambda f: f.tmdb_id not in read)


def keep(f, reviews):
    """A film's reviews were read: its best lines, from as many of them as there are. Commits."""
    import tmdb_terms
    from app import db, ReviewClues
    tells = telling(f)
    each = [lines(r, tells) for r in reviews]
    best = list(dict.fromkeys(x[n] for n in range(EACH) for x in each if n < len(x)))[:KEPT]
    db.session.merge(ReviewClues(tmdb_id=f.tmdb_id, lines_json=json.dumps(best, ensure_ascii=False), count=len(best), asked_at=tmdb_terms._now()))
    db.session.commit()


def let_go():
    """What TMDB hasn't answered about in six months goes, whether anyone plays or not. Commits."""
    import tmdb_terms
    from app import db, ReviewClues
    ReviewClues.query.filter(ReviewClues.asked_at < tmdb_terms._now() - tmdb_terms.GONE).delete()
    db.session.commit()


def stock():
    """This hour's films. How many it read."""
    import enrich
    import film_facts
    import tmdb_terms
    from app import db
    let_go()
    if not enrich._tmdb_token():
        return 0
    films, done, failed = wanted()[:A_TURN], 0, 0
    db.session.commit()                                      # nothing's open while TMDB is asked
    for f in films:
        try:
            got = film_facts._ask(f'/movie/{f.tmdb_id}/reviews') or {}
            reviews = [r.get('content') or '' for r in got.get('results') or []]
        except (film_facts.Unreachable, AttributeError):
            tmdb_terms.put_off([('reviews', f.tmdb_id)])     # the others first
            failed += 1
            if failed == DOWN_AFTER:
                break
            continue
        keep(f, reviews)
        done, failed = done + 1, 0
        time.sleep(PAUSE)
    return done
