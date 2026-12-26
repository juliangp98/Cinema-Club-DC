"""What the games ask about, looked up ahead of time, so nobody waits on TMDB while they play: a film's directors and
cast with their photos, everyone credited in it (a wrong answer mustn't be right), stills, how long it runs, its
language and its series, what else it's called in English, what it made and cost, its users' score, what it's about, and posters with no words on them.

One TMDB call a film, and another every five months, which renews everything we keep of TMDB's about it (tmdb_terms.py):
ours first, then the pool's known ones (film_pool), best known first. When there's something new to keep (WANTS), every film's
asked again once for it. The server does it in the background (start), a
few films at a time with a pause after each few. What's kept says what's left, so a restart picks up where it stopped,
and films that arrive later are found the same way. If TMDB is down it waits, longer each time, and after a day the
owner hears of it.

One answer that TMDB has no such film changes nothing: it's asked again a day later, along with a film it does have, and
only then is ours unlinked from it (tmdb_terms.forget). A few of those at once is trouble at TMDB, not that many films
gone. One it has nothing on is asked about again a month later, and then once more: a new one may just be early.

A film of ours it dropped may be there under another number, so it's looked for by title and year about once a week, even
when no theatre lists it, for as long as we have its year (_find_again).
"""
import json
import os
import time
from datetime import datetime, timedelta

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
POSTERS, KEYWORDS, ALSO = 3, 40, 15
ENGLISH = ('US', 'GB', 'AU')
WANTS = 3                           # one more whenever _look_up keeps something it didn't: then each film's asked again, once
AGAIN, TRIES = timedelta(days=30), 3
NO_SUCH_FILM = 34                   # TMDB's own code for it: a 404 without that is something else's
TOO_MANY = 3                        # films it says it hasn't got, in one batch: that's not the films
SURE_AFTER = timedelta(days=1)      # between the two times it has to say so
DOUBTED = 2                         # films asked that second time at a look
LOST = 3                            # films it dropped, looked for again at a look
LOOK_AGAIN = timedelta(days=7)      # after the last time
SWEEP_EVERY = 86400                 # seconds between sweeps for what's too old (tmdb_terms.let_go)

_last = set()                       # films it failed on as it went down: after the rest, in case it's them
_odd = set()                        # films it said it hasn't got, too many at once: a couple at a time from then on
_swept = None                       # when the last sweep was (time.monotonic)


class Unreachable(OSError):
    """TMDB didn't answer, or not in a way we understand."""


# ─── One film ─────────────────────────────────────────────────────────────────

def _ask(path, **params):
    """One TMDB call's JSON, or None when it has no such film. Unreachable if it fails."""
    try:
        r = enrich._http.get(f'{enrich.TMDB_BASE}{path}', headers=enrich._tmdb_headers(), params=params, timeout=10)
        if r.status_code == 404 and r.json().get('status_code') == NO_SUCH_FILM:
            return None
        r.raise_for_status()
        return r.json()
    except Exception as e:
        raise Unreachable(f'{path}: {type(e).__name__}') from e


def _look_up(tmdb_id):
    """A film's facts from TMDB, or None if it has no such film."""
    d = _ask(f'/movie/{tmdb_id}', append_to_response='credits,images,videos,keywords,alternative_titles', include_image_language='null')
    if d is None:
        return None
    try:
        credits, stills = d.get('credits') or {}, (d.get('images') or {}).get('backdrops') or []
        best = lambda pictures, n: [b['file_path'] for b in sorted(pictures or [], key=lambda b: -(b.get('vote_count') or 0)) if b.get('file_path')][:n]
        cast = [c for c in credits.get('cast') or [] if c.get('name')]
        directors = [c for c in credits.get('crew') or [] if c.get('job') == 'Director' and c.get('name')]
        person = lambda c: [c.get('id'), c['name'], c.get('profile_path')]
        return {
            'directors': [person(c) for c in directors],
            'cast': [[*person(c), c.get('character') or ''] for c in cast[:TOP]],
            'names': list(dict.fromkeys(' '.join(c['name'].split()) for c in cast)),
            'stills': best(stills, STILLS), 'posters': best((d.get('images') or {}).get('posters'), POSTERS),
            'keywords': [k['name'] for k in (d.get('keywords') or {}).get('keywords') or [] if k.get('name')][:KEYWORDS],
            'revenue': d.get('revenue') or None, 'budget': d.get('budget') or None, 'audience': d.get('vote_average') or None,
            'runtime': d.get('runtime') or None, 'language': d.get('original_language') or None,
            'series': (d.get('belongs_to_collection') or {}).get('id'), 'also': _also(d),
            'votes': d.get('vote_count'), 'popularity': d.get('popularity'),
            'film': enrich.read_details(tmdb_id, d),
        }
    except (AttributeError, KeyError, TypeError) as e:
        raise Unreachable(f'/movie/{tmdb_id}: {type(e).__name__}') from e


def _also(d):
    """What else a film's called in English, for whoever types it (answers.py): "Seven", "Fast 8". What it was called while
    they made it only if it's a number of the same thing, or the start of its title: nobody calls Tenet "Merry-Go-Round"."""
    from answers import loose
    title, out = d.get('title') or '', {}
    for t in (d.get('alternative_titles') or {}).get('titles') or []:
        name = ' '.join((t.get('title') or '').split())[:120]
        if t.get('iso_3166_1') not in ENGLISH or not loose(name) or loose(name) == loose(title):
            continue
        if 'working' in (t.get('type') or '').lower() and not any(c.isdigit() for c in loose(name)) and not loose(title).startswith(loose(name)):
            continue
        out.setdefault(loose(name), name)
    return list(out.values())[:ALSO]


def _save(tmdb_id, facts):
    """Keep a film's facts (None: TMDB says it hasn't got it, which counts the second time), give its pool film the people
    and tagline questions use, and renew what else we keep about it."""
    from app import db, FilmFacts, PoolFilm, _utcnow_naive
    f, now = facts or {}, _utcnow_naive()
    row = db.session.get(FilmFacts, tmdb_id)
    if not row:
        row = FilmFacts(tmdb_id=tmdb_id, cast_names='', asked_at=now if facts else tmdb_terms.kept().get(tmdb_id, now), tries=0)
        db.session.add(row)
    if facts:
        tmdb_terms.renew(tmdb_id, f['film'], row.genres)
    elif not row.missing_at or row.missing_at > now - SURE_AFTER:
        row.missing_at = row.missing_at or now
        return
    else:
        title = tmdb_terms.forget(tmdb_id, row.genres, dropped=row.asked_at)
        if title:
            print(f'Film facts: TMDB no longer has "{title}" ({tmdb_id}): what it told us about it is gone', flush=True)
    keep = lambda x: json.dumps(x, ensure_ascii=False, separators=(',', ':')) if x else None
    row.directors_json, row.cast_json, row.stills_json = keep(f.get('directors')), keep(f.get('cast')), keep(f.get('stills'))
    row.cast_names = '\n'.join(f.get('names') or [])
    row.runtime, row.language, row.series_id = f.get('runtime'), f.get('language'), f.get('series')
    row.revenue, row.budget, row.audience, row.votes = f.get('revenue'), f.get('budget'), f.get('audience'), f.get('votes')
    row.keywords_json, row.posters_json, row.also_json, row.asked_for = keep(f.get('keywords')), keep(f.get('posters')), keep(f.get('also')), WANTS
    row.genres, row.imdb_id = (f['film']['genres'], f['film']['imdb_id'] or None) if facts else (None, None)
    row.asked_at, row.missing_at, row.tries = now, None, row.tries + 1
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
    """The films to look up, in order: a couple it said it hasn't got, with one it does have to compare (if we know of
    any), then all TMDB hasn't answered about yet, as tmdb_terms.kept has them, then the few whose five months are up, then
    those it was asked about before there was more to keep."""
    from app import db, FilmFacts, _utcnow_naive
    known = {tid: rest for tid, *rest in db.session.query(FilmFacts.tmdb_id, FilmFacts.tries, FilmFacts.asked_at, FilmFacts.cast_names != '',
                                                         FilmFacts.missing_at)}
    before = {tid for tid, in db.session.query(FilmFacts.tmdb_id).filter(FilmFacts.asked_for < WANTS, FilmFacts.cast_names != '')}      # from before we kept all we keep now
    now, new, again, doubted, have = _utcnow_naive(), [], {}, [], {}
    for tid in tmdb_terms.kept():
        tries, asked, found, missing = known.get(tid, (0, None, False, None))
        if missing or tid in _odd:
            if not missing or missing <= now - SURE_AFTER:
                doubted.append(tid)
        elif not tries or (not found and tries < TRIES and asked < now - AGAIN):
            new.append(tid)
        else:
            again[tid] = asked
            if found:
                have[tid] = asked
    first = [tid for tid in doubted if not tmdb_terms.waiting(tid)][:DOUBTED]
    if first and have:
        first.append(min(have, key=have.get))
    rest = sorted((tid for tid in new if not tmdb_terms.waiting(tid)), key=lambda tid: tid in _last) + tmdb_terms.turn(again)
    rest += [tid for tid in again if tid in before and tid not in rest and not tmdb_terms.waiting(tid)]
    return first + [tid for tid in rest if tid not in first]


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


def _not_the_films(got):
    """The films TMDB says it hasn't got, if that can't be right: too many at once, or it had none of the others either
    when it was asked the second time."""
    from app import FilmFacts
    gone = [tid for tid, facts in got.items() if facts is None]
    if len(gone) >= TOO_MANY:
        return gone
    if gone and len(gone) == len(got) and FilmFacts.query.filter(FilmFacts.tmdb_id.in_(gone), FilmFacts.missing_at.isnot(None)).count():
        return gone
    return []


def _skip(tid, e):
    """Something went wrong with this one film: the rest go on, and it's tried again tomorrow."""
    print(f'Film facts: film {tid} skipped for now: {type(e).__name__}: {e}', flush=True)
    tmdb_terms.put_off([tid])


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
            except Exception as e:
                _skip(tid, e)
        wrong = _not_the_films(got)
        if wrong:
            _odd.update(wrong)
            down = down or Unreachable(f'TMDB says it has none of {len(wrong)} films')
        broken = 0
        for tid in [tid for tid in got if tid not in wrong]:
            try:
                _save(tid, got[tid])
                db.session.commit()
                if tid in _odd and got[tid]:                 # it has it after all: so it was TMDB, and the others are asked as usual
                    _odd.clear()
                _odd.discard(tid)
                done, broken = done + 1, 0
            except Exception as e:
                db.session.rollback()
                broken += 1
                if broken == DOWN_AFTER:                     # it's the database, not the film
                    raise
                _skip(tid, e)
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


# ─── Films it dropped ─────────────────────────────────────────────────────────

def _lost():
    """Our films TMDB dropped (tmdb_terms.forget)."""
    from app import Movie
    return Movie.query.filter(Movie.year_until.isnot(None), Movie.tmdb_id.is_(None))


def _told(**now):
    """What the owner knows of them: {told: films, at: when, twins: films with a second page}. `now`: that's changed.
    Caller commits."""
    from app import db, BotSetting
    row = db.session.get(BotSetting, 'tmdb_dropped')
    out = {'told': [], 'at': None, 'twins': [], **(json.loads(row.value) if row else {}), **now}
    if now:
        db.session.merge(BotSetting(key='tmdb_dropped', value=json.dumps(out)))
    return out


def _numbers(names, year):
    """TMDB's numbers for the films with one of these titles, word for word, from that year. The likeliest first."""
    out = []
    for name in names:
        for r in (_ask('/search/movie', query=name, year=year) or {}).get('results') or []:
            if enrich._norm(name) in (enrich._norm(r.get('title')), enrich._norm(r.get('original_title'))) and (r.get('release_date') or '')[:4] == year:
                out.append(r['id'])
    return list(dict.fromkeys(out))[:3]


def _could_be(names, year, was):
    """The films at TMDB that could be one it dropped, {number: facts}: the old number's if it has that again, else all
    those with the title and the year."""
    def same(numbers):
        found = {tid: _look_up(tid) for tid in numbers}
        return {tid: f for tid, f in found.items() if f and f['film'].get('release_year') == year}
    return (same([was]) if was else {}) or same(_numbers(names, year))


def _find_again():
    """Look for a few of the films TMDB dropped, while we have the year that tells one from a later film with its title.
    One it has under another number is the page it was, with its details back. If that film has a page here already, or two
    films there have the title and the year, nothing changes and the owner hears of it once."""
    from app import db, Movie, MovieAlias, _utcnow_naive
    from scrapers.base import title_search_variants
    now = _utcnow_naive()
    due = _lost().filter(Movie.release_year != '', db.or_(Movie.enrich_attempted_at.is_(None), Movie.enrich_attempted_at <= now - LOOK_AGAIN))
    for m in due.order_by(Movie.enrich_attempted_at, Movie.id).limit(LOST).all():
        mid, title, year, was = m.id, m.title, str(m.release_year)[:4], m.tmdb_was
        labels = [title, *(a.title for a in MovieAlias.query.filter_by(movie_id=mid))]
        db.session.commit()                                  # nothing open while TMDB is asked
        try:
            found = _could_be(list(dict.fromkeys(v for label in labels for v in title_search_variants(label)))[:5], year, was)
            m = db.session.get(Movie, mid)
            if not m or m.tmdb_id:                           # the owner was first (link)
                continue
            m.enrich_attempted_at = now
            twin = Movie.query.filter(Movie.tmdb_id.in_(found)).first()
            if len(found) > 1 or twin:
                _ask_owner(m, list(found), twin)
            elif found:
                (tid, facts), = found.items()
                _is(m, tid, facts)
            db.session.commit()
            if m.tmdb_id:
                print(f'Film facts: TMDB has "{title}" as {m.tmdb_id} now: its details are back', flush=True)
        except Unreachable:
            raise
        except Exception as e:                               # the others go on, and this one waits its week
            db.session.rollback()
            print(f'Film facts: looking for "{title}" again: {type(e).__name__}: {e}', flush=True)
            Movie.query.filter_by(id=mid).update({'enrich_attempted_at': now}, synchronize_session=False)
            db.session.commit()


def _is(m, tid, facts):
    """That film at TMDB is this one of ours. Caller commits."""
    m.tmdb_id = tid
    tmdb_terms.found_again(m)
    _save(tid, facts)


def _ask_owner(m, numbers, twin):
    """Which film a dropped one is now is the owner's to say when it isn't plain, as nothing takes it back. Caller commits."""
    from app import FRONTEND_URL
    twins = _told()['twins']
    if m.id in twins:
        return
    still = {mid for mid, in _lost().with_entities(type(m).id)}
    _told(twins=[mid for mid in twins if mid in still] + [m.id])
    page, run = f'{FRONTEND_URL}/films/{m.id}', f'`sudo docker exec cinemaclub-backend python backfill_enrichment.py --film {m.id} --tmdb %s`'
    if len(numbers) > 1:
        tmdb_terms.tell_owner(
            f'TMDB dropped "{m.title}" ({m.release_year}), and now has {len(numbers)} films with that title and year: '
            f"{', '.join(f'https://www.themoviedb.org/movie/{n}' for n in numbers)}. Nothing was changed on {page}. If one of them is that film, this "
            f"puts its details back, with that one's number at the end: {run % 'NUMBER'}")
    else:
        tmdb_terms.tell_owner(
            f'"{m.title}" ({m.release_year}) has two pages on the site: {page} lost its details when TMDB dropped the film, and '
            f"{FRONTEND_URL}/films/{twin.id} has the ones TMDB gives under its new number. Nothing was merged. If they're the same film, this makes them "
            f"one page, with the screenings and everything members did on either, and can't be undone: {run % numbers[0]}")


def link(movie_id, tid):
    """The owner says which film at TMDB one that it dropped is (backfill_enrichment.py --film --tmdb). If another page has
    that number, the two become one. Returns what happened, in words."""
    from app import db, Movie
    from references import merge_same_films
    m = db.session.get(Movie, movie_id)
    if not m or m.tmdb_id or not m.year_until:
        return f"Nothing changed: page {movie_id} isn't of a film TMDB dropped."
    facts, title = _look_up(tid), m.title
    if not facts:
        return f'Nothing changed: TMDB has no film {tid}.'
    year = facts['film'].get('release_year')
    if m.release_year and year != str(m.release_year)[:4]:
        return f"Nothing changed: film {tid} is from {year or 'no year TMDB knows'}, and {title} is from {m.release_year}."
    _is(m, tid, facts)
    db.session.commit()
    return f'{title} is film {tid} at TMDB now, with its details back' + (', and its two pages are one.' if merge_same_films() else '.')


def _tell_dropped():
    """The owner hears which of our films TMDB dropped, once and no more than one DM a day. Commits."""
    from app import db, _utcnow_naive
    now, lost, was = _utcnow_naive(), _lost().all(), _told()
    new = [m.title for m in lost if m.id not in was['told']]
    if not new or (was['at'] and datetime.fromisoformat(was['at']) > now - tmdb_terms.A_DAY):
        return
    one = len(new) == 1
    tmdb_terms.tell_owner(
        f"TMDB doesn't have {tmdb_terms.named(new)} anymore, so the details and {'poster' if one else 'posters'} from there are gone. Screenings, theatres' "
        f"own details and everything members wrote are still there. The site looks for {'it' if one else 'them'} at TMDB by title and year every week, "
        f"for as long as it may keep the year, and {'the page gets its' if one else 'the pages get their'} details back if that finds {'it' if one else 'them'}.")
    _told(told=[m.id for m in lost], at=now.isoformat())
    db.session.commit()


# ─── In the background ────────────────────────────────────────────────────────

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


def _mind_silence(silent, no_key=False):
    """The owner hears it once when TMDB hasn't answered for a day (`silent`: it didn't just now). `no_key`: it couldn't be
    asked, which only matters if there's something of its to lose. Commits."""
    from app import db, BotSetting, FilmFacts, _utcnow_naive
    row, now = db.session.get(BotSetting, 'tmdb_silent'), _utcnow_naive()          # since when, and 'told'
    if row and not silent:
        db.session.delete(row)
    elif silent and not row:
        db.session.add(BotSetting(key='tmdb_silent', value=now.isoformat()))
    elif silent and 'told' not in row.value and datetime.fromisoformat(row.value) <= now - timedelta(days=1):
        row.value += ' told'
        oldest = db.session.query(db.func.min(FilmFacts.asked_at)).scalar()
        goes = max(now, oldest + tmdb_terms.GONE) if oldest else None
        if goes or not no_key:
            tmdb_terms.tell_owner(
                ("The site's key for TMDB, where film details and posters come from, is missing, so TMDB can't be asked for anything." if no_key else
                 "TMDB, where film details and posters come from, hasn't answered for a day.")
                + " The site keeps showing what it has. TMDB's terms let us keep that for six months"
                + (f", so if it stays like this, the first of it goes around {goes:%B} {goes.day}" if goes else '')
                + (". TMDB_API_TOKEN on the server is empty: it needs the key." if no_key else
                   ". If its key was changed, TMDB_API_TOKEN on the server needs the new one."))
    db.session.commit()


def _look():
    """Everything there is to do now. What TMDB doesn't answer about in time goes, whether it's down or we have no token,
    and whatever else went wrong."""
    global _swept
    import poll_pictures
    from app import db
    silent = trouble = None
    key = enrich._tmdb_token()
    if key:
        for ask in (fill, _find_again, lambda: poll_pictures.renew(_ask)):
            try:
                ask()
            except Unreachable as e:
                silent = silent or e
            except Exception as e:
                db.session.rollback()
                trouble = trouble or e
    _mind_silence(silent or not key, no_key=not key)
    if _swept is None or time.monotonic() - _swept >= SWEEP_EVERY:
        _tell_dropped()
        tmdb_terms.let_go()
        _swept = time.monotonic()
    if silent or trouble:
        raise silent or trouble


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
