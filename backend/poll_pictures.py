"""Pictures for a poll's answers: film and show posters, people's photos.

An answer is its text plus, optionally, `extra` (kept as JSON):
  kind        'film' | 'tv' | 'person'
  poster_url  a film's or show's poster      photo_url  a person's photo
  detail      the line under the name (a nominee's film, a film's nominees)
  year, movie_id (ours: links to the film's page), tmdb_id
A poll never needs any of it: an answer with no `extra` is just its text.

find() fills them in for a draft: our own films first, then TMDB, then OMDb
for a poster TMDB doesn't have. suggest() is the poll editor's type-ahead.
"""
import re
import time
from concurrent.futures import ThreadPoolExecutor, wait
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
