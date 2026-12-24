"""What the games ask about, looked up ahead of time, so nobody waits on TMDB while they play: a film's directors and
cast with their photos, everyone credited in it (a wrong answer mustn't be right), stills, how long it runs, its
language and its series.

One TMDB call a film, and another every five months, which renews everything we keep of TMDB's about it (tmdb_terms.py):
ours first, then the pool's known ones (film_pool), best known first. The server does it in the background (start), a
few films at a time with a pause after each few. What's kept says what's left, so a restart picks up where it stopped,
and films that arrive later are found the same way. If TMDB is down it waits, longer each time. A film TMDB has nothing
on is asked about again a month later, and then once more: a new one may just be early.
"""
import json
import os
import time
from datetime import timedelta

import enrich
import film_pool
import tmdb_terms

START_AFTER = 60                    # seconds after a start: the site first
BATCH, PAUSE = 10, 5                # films looked up and saved together, and the seconds' rest after them
CHECK_EVERY = tmdb_terms.LOOK       # seconds between looks for films that arrived, or whose turn it is again
DOWN_AFTER = 3                      # this many failures in a row: it's TMDB, not the film
WAIT, LONGEST_WAIT = 300, 6 * 3600  # seconds to leave TMDB alone then, doubled each time
TOP = 12                            # of the cast, with their photos and who they play
STILLS = 5
AGAIN, TRIES = timedelta(days=30), 3
SWEEP_EVERY = 86400                 # seconds between sweeps for what's too old (tmdb_terms.let_go)

_last = set()                       # films it failed on as it went down: after the rest, in case it's them
_swept = None                       # when the last sweep was (time.monotonic)


class Unreachable(OSError):
    """TMDB didn't answer, or not in a way we understand."""


# ─── One film ─────────────────────────────────────────────────────────────────

def _ask(path, **params):
    """One TMDB call's JSON, or None when it has no such film. Unreachable if it fails."""
    try:
        r = enrich._http.get(f'{enrich.TMDB_BASE}{path}', headers=enrich._tmdb_headers(), params=params, timeout=10)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()
    except Exception as e:
        raise Unreachable(f'{path}: {type(e).__name__}') from e


def _look_up(tmdb_id):
    """A film's facts from TMDB, or None if it has no such film."""
    d = _ask(f'/movie/{tmdb_id}', append_to_response='credits,images,videos', include_image_language='null')
    if d is None:
        return None
    try:
        credits, stills = d.get('credits') or {}, (d.get('images') or {}).get('backdrops') or []
        cast = [c for c in credits.get('cast') or [] if c.get('name')]
        directors = [c for c in credits.get('crew') or [] if c.get('job') == 'Director' and c.get('name')]
        person = lambda c: [c.get('id'), c['name'], c.get('profile_path')]
        return {
            'directors': [person(c) for c in directors],
            'cast': [[*person(c), c.get('character') or ''] for c in cast[:TOP]],
            'names': list(dict.fromkeys(' '.join(c['name'].split()) for c in cast)),
            'stills': [b['file_path'] for b in sorted(stills, key=lambda b: -(b.get('vote_count') or 0)) if b.get('file_path')][:STILLS],
            'runtime': d.get('runtime') or None, 'language': d.get('original_language') or None,
            'series': (d.get('belongs_to_collection') or {}).get('id'),
            'votes': d.get('vote_count'), 'popularity': d.get('popularity'),
            'film': enrich.read_details(tmdb_id, d),
        }
    except (AttributeError, KeyError, TypeError) as e:
        raise Unreachable(f'/movie/{tmdb_id}: {type(e).__name__}') from e


def _save(tmdb_id, facts):
    """Keep a film's facts (None: TMDB hasn't got it), give its pool film the people and tagline questions use, and
    renew what else we keep about it."""
    from app import db, FilmFacts, PoolFilm, _utcnow_naive
    f = facts or {}
    row = db.session.get(FilmFacts, tmdb_id)
    if not row:
        row = FilmFacts(tmdb_id=tmdb_id, cast_names='', asked_at=_utcnow_naive(), tries=0)
        db.session.add(row)
    if facts:
        tmdb_terms.renew(tmdb_id, f['film'], row.genres)
    else:
        tmdb_terms.forget(tmdb_id, row.genres, removed=True)
    keep = lambda x: json.dumps(x, ensure_ascii=False, separators=(',', ':')) if x else None
    row.directors_json, row.cast_json, row.stills_json = keep(f.get('directors')), keep(f.get('cast')), keep(f.get('stills'))
    row.cast_names = '\n'.join(f.get('names') or [])
    row.runtime, row.language, row.series_id = f.get('runtime'), f.get('language'), f.get('series')
    row.genres, row.imdb_id = (f['film']['genres'], f['film']['imdb_id'] or None) if facts else (None, None)
    row.asked_at, row.tries = _utcnow_naive(), row.tries + 1
    p = PoolFilm.query.filter_by(tmdb_id=tmdb_id).first()
    if not p:
        return
    p.details_at = row.asked_at                              # looked up, whatever came of it: no question asks again
    if facts:
        p.director = ', '.join(dict.fromkeys(d[1] for d in f['directors'])) or None
        p.tagline = f['film']['tagline']
        p.cast_json = json.dumps([{'name': c[1], 'character': c[3]} for c in f['cast']])
        p.genres = p.genres or f['film']['genres']
        if tmdb_terms.off_the_list(p):
            p.title, p.year = (f['film']['tmdb_title'] or p.title)[:200], film_pool._year(f['film']['release_year'])
            p.genres, p.poster_url = f['film']['genres'], f['film']['poster_url']
            p.vote_count, p.popularity = f['votes'], f['popularity']


def everyone_in(f):
    """Everyone we know is in a film (film_pool's): none of them can be a wrong answer about it."""
    from app import db, FilmFacts
    row = db.session.get(FilmFacts, f.tmdb_id) if f.tmdb_id else None
    return f.cast + (row.cast_names.split('\n') if row and row.cast_names else [])


# ─── All of them ──────────────────────────────────────────────────────────────

def due():
    """The films to look up, in order: all TMDB hasn't answered about yet, as tmdb_terms.kept has them, then the few whose
    five months are up."""
    from app import db, FilmFacts, _utcnow_naive
    known = {tid: rest for tid, *rest in db.session.query(FilmFacts.tmdb_id, FilmFacts.tries, FilmFacts.asked_at, FilmFacts.cast_names != '')}
    new, again = [], {}
    for tid in tmdb_terms.kept():
        tries, asked, found = known.get(tid, (0, None, False))
        if not tries or (not found and tries < TRIES and asked < _utcnow_naive() - AGAIN):
            new.append(tid)
        else:
            again[tid] = asked
    return sorted((tid for tid in new if not tmdb_terms.waiting(tid)), key=lambda tid: tid in _last) + tmdb_terms.turn(again)


def _add_quoted_films():
    """Once, when there's a pool: the films our quotes are from that games don't know (White Heat) join it, found by title
    and year. The next look finds them due."""
    import quote_facts
    from app import db, BotSetting, PoolFilm, Quote
    if db.session.get(BotSetting, 'quoted_films_done') or not db.session.get(BotSetting, 'film_pool_at'):
        return
    titles = quote_facts.by_title(film_pool.films('both')[1])
    asked = Quote.query.filter(Quote.deleted_at.is_(None), Quote.year.isnot(None), Quote.movie.isnot(None))
    missing = {(q.movie, q.year) for q in asked if not quote_facts.film_of(q, titles)}
    db.session.commit()                                      # nothing open while TMDB is asked
    found = {}
    for title, year in sorted(missing):
        r = enrich._pick((_ask('/search/movie', query=title, year=year) or {}).get('results') or [], title, year)
        if r and enrich._norm(r.get('title')) == enrich._norm(title) and (film_pool._year(r.get('release_date')) or 0) in (year - 1, year, year + 1):
            found[r['id']] = r
    for tid, r in found.items():
        if not PoolFilm.query.filter_by(tmdb_id=tid).first():
            db.session.add(PoolFilm(tmdb_id=tid, title=r['title'][:200], year=film_pool._year(r['release_date']),
                                    popularity=r.get('popularity'), vote_count=r.get('vote_count'),
                                    poster_url=f"{enrich.TMDB_IMG_POSTER}{r['poster_path']}" if r.get('poster_path') else None))
    db.session.add(BotSetting(key='quoted_films_done', value='1'))
    db.session.commit()
    if missing:
        print(f'Film facts: {len(found)} of {len(missing)} films from quotes added to the pool', flush=True)


def fill():
    """Look up every film that's due, a few at a time. How many it did; Unreachable, with what came first kept, when
    TMDB stops answering."""
    from app import db
    todo, done, failed = due(), 0, []
    if len(todo) > BATCH:
        print(f'Film facts: {len(todo)} films to look up, about {round(len(todo) * (PAUSE / BATCH + 0.4) / 60) or 1} min', flush=True)
    for at in range(0, len(todo), BATCH):
        if at:
            time.sleep(PAUSE)
        db.session.commit()                                  # nothing open while TMDB is asked
        got, down = {}, None
        for tid in todo[at:at + BATCH]:
            try:
                got[tid] = _look_up(tid)
                tmdb_terms.put_off(failed)                   # it answers for others: those films are the trouble
                failed = []
            except Unreachable as e:
                failed.append(tid)
                if len(failed) == DOWN_AFTER:
                    down = e
                    break
        for tid, facts in got.items():
            _save(tid, facts)
        db.session.commit()
        done += len(got)
        if down:
            _last.update(failed)
            raise down
    if failed and not done:
        raise Unreachable('nothing answered')
    tmdb_terms.put_off(failed)
    if len(todo) > BATCH:
        print(f'Film facts: {done} films looked up', flush=True)
    _add_quoted_films()
    return done


def _only_one():
    """The lock that lets one server process do this, or None if another has it. It's let go when the process ends."""
    import fcntl
    from app import app
    os.makedirs(app.instance_path, exist_ok=True)
    f = open(os.path.join(app.instance_path, 'film_facts.lock'), 'w')
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        f.close()
        return None


def _look():
    """Everything there is to do now. What TMDB doesn't answer about in time goes, whether it's down or we have no token."""
    global _swept
    import poll_pictures
    trouble = None
    if enrich._tmdb_token():
        for ask in (fill, lambda: poll_pictures.renew(_ask)):
            try:
                ask()
            except Unreachable as e:
                trouble = trouble or e
    if _swept is None or time.monotonic() - _swept >= SWEEP_EVERY:
        tmdb_terms.let_go()
        _swept = time.monotonic()
    if trouble:
        raise trouble


def _run(lock=None, wait=WAIT):
    """One turn: (the lock if it's ours, how long to rest, how long to wait next time TMDB is down)."""
    from app import app
    try:
        lock = lock or _only_one()
        if not lock:
            return None, CHECK_EVERY, wait
        with app.app_context():
            _look()
        return lock, CHECK_EVERY, WAIT
    except Exception as e:                                   # the network, a busy database: later will do
        print(f'Film facts: stopped ({e}), trying again in {wait // 60} minutes', flush=True)
        return lock, wait, min(wait * 2, LONGEST_WAIT)


def start():
    """The server's own: what's missing now, then what arrives or gets old, in the background."""
    import threading

    def loop():
        lock, rest, wait = None, START_AFTER, WAIT
        while True:
            time.sleep(rest)
            lock, rest, wait = _run(lock, wait)
    threading.Thread(target=loop, name='film-facts', daemon=True).start()
