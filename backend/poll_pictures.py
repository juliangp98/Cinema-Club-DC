"""Pictures for a poll's answers: film and show posters, people's photos.

An answer is its text plus, optionally, `extra` (kept as JSON):
  kind        'film' | 'tv' | 'person'
  poster_url  a film's or show's poster      photo_url  a person's photo
  detail      the line under the name (a nominee's film, a film's nominees)
  year, movie_id (ours: links to the film's page), tmdb_id
  asked       the day TMDB was last asked for a show's or a person's picture (renew)
A poll never needs any of it: an answer with no `extra` is just its text.

find() fills them in for a draft: our own films first, then TMDB, then OMDb
for a poster TMDB doesn't have. suggest() is the poll editor's type-ahead.
"""
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime
from urllib.parse import urlparse

KINDS = ('film', 'tv', 'person')
HOSTS = ('image.tmdb.org', 'm.media-amazon.com')      # TMDB's pictures, and OMDb's
AT_ONCE = 4                    # enrich._http keeps this many connections
FIND_WITHIN = 25               # seconds for a whole draft's pictures; it's sent without the rest
OMDB_PER_DRAFT = 6


def _line(text, limit):
    return re.sub(r'\s+', ' ', str(text or '')).strip()[:limit]


def _int(value, low, high):
    return value if isinstance(value, int) and not isinstance(value, bool) and low <= value <= high else None


def clean(extra):
    """An answer's details as sent by an editor, made safe to keep and show:
    only pictures from TMDB, OMDb or one of our films. None if nothing's left."""
    from app import Movie, db
    if not isinstance(extra, dict):
        return None
    movie = db.session.get(Movie, _int(extra.get('movie_id'), 1, 10**9) or 0)

    def picture(key):
        url = extra.get(key)
        if not isinstance(url, str) or len(url) > 500:
            return None
        if movie and url == movie.poster_url:
            return url
        at = urlparse(url)
        return url if at.scheme == 'https' and at.netloc in HOSTS else None

    out = {'kind': extra.get('kind') if extra.get('kind') in KINDS else None,
           'poster_url': picture('poster_url'), 'photo_url': picture('photo_url'),
           'detail': _line(extra.get('detail'), 120), 'year': _int(extra.get('year'), 1870, 2200),
           'movie_id': movie.id if movie else None, 'tmdb_id': _int(extra.get('tmdb_id'), 1, 10**9)}
    return {k: v for k, v in out.items() if v} or None


def picture(extra, big=False):
    """An answer's picture, whichever it has. `big`: TMDB's larger copy."""
    url = (extra or {}).get('photo_url') or (extra or {}).get('poster_url')
    if url and big:
        url = re.sub(r'(//image\.tmdb\.org/t/p/)[wh]\d+/', r'\1' + ('h632/' if extra.get('photo_url') else 'w500/'), url)
    return url


def _gather(jobs, until):
    """{key: result} for {key: (fn, *args)}, a few at a time; what isn't done
    in time, or fails, is left out. The jobs only use the network, never the database."""
    if not jobs or time.monotonic() >= until:
        return {}
    pool = ThreadPoolExecutor(max_workers=AT_ONCE)
    futures = {pool.submit(fn, *args): key for key, (fn, *args) in jobs.items()}
    done, _ = wait(futures, timeout=max(0, until - time.monotonic()))
    pool.shutdown(wait=False, cancel_futures=True)
    return {futures[f]: f.result() for f in done if not f.exception() and f.result()}


def _title_year(text):
    """("The Thing", 1982) from "The Thing (1982)"."""
    m = re.search(r'\s*\(((?:18|19|20)\d\d)\)\s*$', text)
    return (text[:m.start()], int(m.group(1))) if m else (text, None)


def find(categories, years=None, within=FIND_WITHIN):
    """Fill in the pictures for a draft's answers, in place. Each answer that's
    about something says so in `about`: {kind, title?, person?} (title: the
    film's or show's, when the text isn't). `years`: when the films came out
    (awards: so a 1976 film of the same name isn't used)."""
    import enrich
    from poll_ai import library_films, _norm
    until = time.monotonic() + min(within, FIND_WITHIN)
    asked = []                                    # (answer, kind, film title, its years, person)
    for c in categories:
        for o in c['options']:
            about = o.pop('about', None)
            if not about or about.get('kind') not in KINDS:
                continue
            title, year = _title_year(about.get('title') or ('' if about['kind'] == 'person' else o['text']))
            asked.append((o, about['kind'], title, [year, year + 1, year - 1] if year else years, about.get('person')))
    ours = {}
    for m in library_films([t for _, kind, t, _, _ in asked if t and kind != 'tv']):
        ours.setdefault(_norm(m.movie.title), m)

    def mine(title, when):
        m = ours.get(_norm(title))
        return m if m and (not when or m.year in when) else None

    key = lambda title, when, kind: (_norm(title), tuple(when or ()), 'tv' if kind == 'tv' else 'film')
    wanted = {key(t, when, kind): (t, when, 'tv' if kind == 'tv' else 'film') for _, kind, t, when, _ in asked
              if t and not ((m := mine(t, when)) and m.movie.poster_url and (m.movie.tmdb_id or kind != 'person')
                            and m.movie.title != m.movie.title.upper())}         # some theatres list films in capitals
    titles = _gather({k: (enrich.tmdb_title, *v) for k, v in wanted.items()}, until)
    missing = [k for k, (t, when, kind) in wanted.items() if kind == 'film' and not (titles.get(k) or {}).get('poster_url')]
    spare = _gather({k: (enrich.omdb_poster, wanted[k][0], (wanted[k][1] or [None])[0]) for k in missing[:OMDB_PER_DRAFT]}, until)

    def film(title, when, kind):
        """{poster_url, year, movie_id, tmdb_id} of an answer's film."""
        m, t = mine(title, when) if kind != 'tv' else None, titles.get(key(title, when, kind)) or {}
        return {'title': t.get('title') or (m.movie.title if m and m.movie.title != m.movie.title.upper() else None), 'movie_id': m.movie.id if m else None, 'tmdb_id': (m.movie.tmdb_id if m else None) or t.get('tmdb_id'),
                'year': (m.year if m else None) or t.get('year'),
                'poster_url': (m.movie.poster_url if m else None) or t.get('poster_url') or spare.get(key(title, when, kind))}

    films = {id(o): film(t, when, kind) if t else {} for o, kind, t, when, _ in asked}
    people = [(o, person) for o, kind, _, _, person in asked if kind == 'person' and person]
    credits = _gather({films[id(o)]['tmdb_id']: (enrich.tmdb_credits, films[id(o)]['tmdb_id'])
                       for o, _ in people if films[id(o)].get('tmdb_id')}, until)
    photos = {}
    for o, person in people:
        got = (credits.get(films[id(o)].get('tmdb_id')) or {}).get(enrich._norm(person))
        if got:
            photos[person] = got
    photos.update(_gather({p: (enrich.tmdb_photo, p) for p in {p for _, p in people} - set(photos)}, until))
    for o, kind, _, _, person in asked:
        f = films[id(o)]
        extra = {**(o.get('extra') or {}), 'kind': kind, **{k: v for k, v in f.items() if v and k != 'title'}}
        proper = f.get('title') or ''                     # "Mr. Nobody against Putin": the way the film writes it
        proper = '' if proper in (proper.lower(), proper.upper()) else proper
        if proper and o['text'].casefold() == proper.casefold():
            o['text'] = proper
        if proper and (extra.get('detail') or '').casefold() == proper.casefold():
            extra['detail'] = proper
        if kind == 'person':
            extra.pop('year', None)
            if photos.get(person):
                extra['photo_url'] = photos[person]
        o['extra'] = extra
    return categories


def suggest(query, limit=8):
    """What the poll editor offers for a typed name: films, shows and people
    ({text, sub, extra}), ours linked to their page."""
    import enrich
    from app import Movie
    found = enrich.tmdb_anything(query, limit)
    ids = [x['tmdb_id'] for x in found if x['kind'] == 'film']
    known = {m.tmdb_id: m for m in Movie.query.filter(Movie.tmdb_id.in_(ids))} if ids else {}
    out = []
    for x in found:
        if x['kind'] == 'person':
            extra = {'kind': 'person', 'photo_url': x['photo_url'], 'tmdb_id': x['tmdb_id']}
            sub = x['known_for'] or 'Person'
        else:
            m = known.get(x['tmdb_id']) if x['kind'] == 'film' else None
            extra = {'kind': x['kind'], 'poster_url': x['poster_url'] or (m.poster_url if m else None), 'year': x['year'],
                     'tmdb_id': x['tmdb_id'], 'movie_id': m.id if m else None}
            sub = ' · '.join(str(b) for b in ('Show' if x['kind'] == 'tv' else 'Film', x['year']) if b)
        out.append({'text': x['title'], 'sub': sub, 'extra': {k: v for k, v in extra.items() if v}})
    import awards
    return sorted(out, key=lambda r: awards.plain(r['text']) != awards.plain(query))         # the very name first


# ─── TMDB's pictures, renewed in time (tmdb_terms.py) ─────────────────────────

def _theirs(url):
    import tmdb_terms
    return (url or '').startswith(tmdb_terms.PICTURES)


def _film(x):
    """TMDB's id for the film whose poster an answer has: that film's clock is the poster's too."""
    return x.get('tmdb_id') if x.get('kind') != 'tv' and _theirs(x.get('poster_url')) else None


def _shown(*more):
    """[(answer, its details, when the poll was made)] for the answers with a picture of TMDB's. A new poll's may have been
    kept a while already, in a year's nominees and a draft (tmdb_terms.COPIES each)."""
    import tmdb_terms
    from app import db, Poll, PollCategory, PollOption
    rows = db.session.query(PollOption, Poll.created_at).join(PollCategory, PollOption.category_id == PollCategory.id).join(
        Poll, PollCategory.poll_id == Poll.id).filter(PollOption.extra_data.contains(tmdb_terms.PICTURES), *more)
    return [(o, json.loads(o.extra_data), made - 2 * tmdb_terms.COPIES) for o, made in rows]


def _keep(o, x):
    o.extra_data = json.dumps({k: v for k, v in x.items() if v})


def films():
    """[(TMDB's id, since when)] for the films whose posters are in polls. The poll's date is only a guess at that."""
    import tmdb_terms
    return [(_film(x), max(since, tmdb_terms.undated())) for _, x, since in _shown() if _film(x)]


def of_film(tid, poster):
    """A film's poster in every poll, as TMDB has it now (None: it has to go). What those polls call the film."""
    from app import PollOption
    names = []
    for o, x, _ in _shown(PollOption.extra_data.contains(f'"tmdb_id": {tid}')):
        if _film(x) == tid:
            size = re.search(r'/t/p/(\w+)/', x['poster_url'])
            _keep(o, {**x, 'poster_url': poster and size and re.sub(r'/t/p/\w+/', f'/t/p/{size[1]}/', poster)})
            names.append(x.get('detail') or o.text if x.get('kind') == 'person' else o.text)
    return names


def _own():
    """{what to ask about: (since when, [(answer's id, its details)])}: shows, and people. A person's film, if we know it,
    says which of two people with one name they are."""
    out = {}
    for o, x, since in _shown():
        if _theirs(x.get('photo_url')):
            what = 'person', _film(x), None if _film(x) else x.get('tmdb_id'), re.sub(r'\s*\([^()]*\)$', '', o.text)
        elif _theirs(x.get('poster_url')) and not _film(x):
            what = 'tv' if x.get('kind') == 'tv' else 'film', None, x.get('tmdb_id'), o.text
        else:
            continue
        since = datetime.fromisoformat(x['asked']) if x.get('asked') else since
        was = out.get(what, (since, []))
        out[what] = min(since, was[0]), [*was[1], (o.id, x)]
    return out


def _now_has(ask, what, before):
    """The picture TMDB has for one of those today, or None. `before`: the one we show, which is right if it's still
    among the film's people. LookupError if it says there's no such person or show: once isn't enough to believe that."""
    import enrich
    kind, film, tid, name = what
    if kind == 'film' or (kind == 'tv' and not tid):
        return None
    if tid:
        found = ask(f'/{kind}/{tid}')
        if found is None:
            raise LookupError('TMDB says it has none')
        return enrich._tmdb_photo(found) if kind == 'person' else found.get('poster_path') and f"{enrich.TMDB_IMG_POSTER}{found['poster_path']}"
    for path, asked in ((film and f'/movie/{film}/credits', {}), ('/search/person', {'query': name, 'include_adult': 'false'})):
        d = path and ask(path, **asked) or {}
        people = [x for x in (*(d.get('cast') or []), *(d.get('crew') or []), *(d.get('results') or [])) if enrich._tmdb_photo(x)]
        same = [enrich._tmdb_photo(x) for x in people if enrich._tmdb_photo(x) == before] or [
            enrich._tmdb_photo(x) for x in people if enrich._norm(x.get('name')) == enrich._norm(name)]
        if same:
            return same[0]
    return None


def renew(ask, give_up=3):
    """Ask TMDB again for the shows and people in polls whose turn it is (`ask`: film_facts._ask). Commits after each.
    One it has trouble with keeps its picture and waits a day. Returns how many it answered about."""
    import tmdb_terms
    from app import db, PollOption
    due, done, failed = _own(), 0, []
    todo = tmdb_terms.turn({what: since for what, (since, _) in due.items()})
    for what in todo:
        key = 'poster_url' if what[0] != 'person' else 'photo_url'
        before = due[what][1][0][1][key]
        db.session.commit()                                  # nothing open while TMDB is asked
        try:
            url = _now_has(ask, what, before)
        except OSError as e:
            failed.append(what)
            if len(failed) == give_up and not done:
                raise
            print(f'Poll pictures: {e}', flush=True)
            continue
        except Exception as e:
            print(f'Poll pictures: {what[0]} "{what[3]}" ({what[2]}): {type(e).__name__}: {e}', flush=True)
            tmdb_terms.put_off([what])
            continue
        for oid, was in due[what][1]:
            o = db.session.get(PollOption, oid)
            x = json.loads(o.extra_data) if o and o.extra_data else {}
            if x.get(key) == was[key]:                       # nobody changed it meanwhile
                _keep(o, {**x, key: url, 'asked': tmdb_terms._now().date().isoformat()})
        done += 1
    db.session.commit()
    if done:
        tmdb_terms.put_off(failed)
    return done


def let_go(gone):
    """Those TMDB hasn't answered about in time go: the answer's text stays. One that never said when it was asked about
    gets its month first, like a film. Returns how many went. Caller commits."""
    import tmdb_terms
    from app import db, PollOption
    went, undated = 0, tmdb_terms.undated()
    for since, answers in _own().values():
        for oid, x in answers:
            o, key = db.session.get(PollOption, oid), 'photo_url' if _theirs(x.get('photo_url')) else 'poster_url'
            if x.get('asked') and datetime.fromisoformat(x['asked']) < gone:
                _keep(o, {k: v for k, v in x.items() if k not in (key, 'asked')})
                went += 1
            elif not x.get('asked') and since < undated:
                _keep(o, {**x, 'asked': undated.date().isoformat()})
    return went
