"""The films trivia and the quiz games ask about (R15).

Two sources, chosen per club (Group.trivia_source):
  local   our films — what's played at the theatres we follow
  tmdb    TMDB's SIZE most-voted films (PoolFilm), refreshed weekly by the
          scraper (refresh_if_due), so questions reach films people know;
          the known ones' people are looked up ahead of time (film_facts.py)
  both    either (the default)

Wrong answers come from both, whatever the source: the films most like the
answer — the same era, a shared genre, about as well known (similarity) —
so a 1926 swashbuckler isn't up against a 2026 cartoon. A question's
difficulty (EASY / MEDIUM / HARD) follows how well known the answer is and
how close the wrong answers are.

Every film is shown by its TMDB title ("The Black Pirate", not the
theatre's "THE BLACK PIRATE").
"""
import json
import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from itertools import islice

SOURCES = ('local', 'tmdb', 'both')
SIZE = 5000                                  # TMDB's most-voted films in the pool
PER_PAGE = 20                                # TMDB's discover page size
REFRESH_EVERY = timedelta(days=7)
DETAILS_PER_QUESTION = 3                     # TMDB lookups a question may make for a pool film's people
EASY, MEDIUM, HARD = 'easy', 'medium', 'hard'
WELL_KNOWN, KNOWN = 6000, 1500               # TMDB votes: famous (pool's top ~15%), known (top ~75%); below: a deep cut
CLOSE = 0.95                                 # look-alikes this close make it harder (the median is ~0.9)


@dataclass
class Film:
    key: str                                  # 'film:<movie id>' (ours) | 'tmdb:<tmdb id>' (the pool)
    title: str
    year: int | None
    genres: frozenset
    votes: int
    movie_id: int | None = None
    tmdb_id: int | None = None
    directors: list = field(default_factory=list)            # everyone credited, the first one first
    tagline: str | None = None
    cast: list = field(default_factory=list)
    characters: list = field(default_factory=list)            # who the top billed play (who said it, R15)
    imdb_id: str | None = None                                # what OMDb has its plot under (emoji plot, R15)
    poster_url: str | None = None
    pool: object = None                       # its PoolFilm row, if it has one
    minutes: int | None = None                # how long one of ours runs (the pool's: FilmFacts.runtime)

    @property
    def director(self):
        return self.directors[0] if self.directors else None

    @property
    def label(self):
        return f'{self.title} ({self.year})' if self.year else self.title


def _genres(text):
    return frozenset(g.strip().lower() for g in (text or '').split(',') if g.strip())


def _year(text):
    m = re.match(r'\d{4}', str(text or ''))
    return int(m.group()) if m else None


def _rows(text):
    """A film's saved cast or crew, for the readers below."""
    try:
        return json.loads(text) if text else []
    except ValueError:
        return []


def _cast(rows, n=6):
    return [r['name'] if isinstance(r, dict) else r for r in rows[:n] if (r.get('name') if isinstance(r, dict) else r)]


def _characters(rows, n=10):
    return [r['character'].split(' / ')[0].strip() for r in rows[:n]
            if isinstance(r, dict) and (r.get('character') or '').strip()]


def _directors(names, crew_json=None):
    """Everyone credited with directing: the names we keep ("Joel Coen, Ethan Coen"), then the rest of the crew's."""
    named = [n.strip() for n in (names or '').split(',')]
    named += [c.get('name') or '' for c in _rows(crew_json) if isinstance(c, dict) and c.get('job') == 'Director']
    return list(dict.fromkeys(n for n in named if n))


def from_pool(p):
    cast = _rows(p.cast_json)
    return Film(key=f'tmdb:{p.tmdb_id}', title=p.title, year=p.year, genres=_genres(p.genres), votes=p.vote_count or 0,
                tmdb_id=p.tmdb_id, directors=_directors(p.director), tagline=p.tagline, cast=_cast(cast),
                characters=_characters(cast), poster_url=p.poster_url, pool=p)


def from_movie(m, pool_row=None):
    """One of our films, with the pool's title and fame when it's in the pool."""
    cast = _rows(m.cast_json)
    return Film(key=f'film:{m.id}', title=pool_row.title if pool_row else m.title,
                year=_year(m.release_year) or (pool_row and pool_row.year), genres=_genres(m.genres), votes=(pool_row.vote_count or 0) if pool_row else 0,
                movie_id=m.id, tmdb_id=m.tmdb_id, directors=_directors(m.director, m.crew_json), tagline=m.tagline,
                cast=_cast(cast), characters=_characters(cast), imdb_id=m.imdb_id, poster_url=m.poster_url, pool=pool_row,
                minutes=m.minutes)


def films(source='both'):
    """(subjects, everyone): the films a question may be about (by `source`)
    and every film a wrong answer may come from (ours and the pool, once each)."""
    from app import Movie, PoolFilm
    pool = {p.tmdb_id: p for p in PoolFilm.query.all()}
    ours = [from_movie(m, pool.get(m.tmdb_id)) for m in Movie.query.filter(Movie.tmdb_id.isnot(None)).order_by(Movie.id)]
    have = {f.tmdb_id for f in ours}
    wider = [from_pool(p) for p in sorted(pool.values(), key=lambda p: p.tmdb_id) if p.tmdb_id not in have]
    subjects = ours if source == 'local' else wider if source == 'tmdb' else ours + wider
    return subjects, ours + wider


# ─── Titles ───────────────────────────────────────────────────────────────────

STOP = {'with', 'from', 'that', 'this', 'there', 'their', 'into', 'about', 'than', 'then', 'they', 'have', 'what',
        'when', 'were', 'will', 'your', 'film', 'movie'}
NAME_FILLER = {'the', 'and', 'mrs', 'von', 'van', 'der', 'del'}   # "The Dude", "Mrs. Bates": not giveaways
LITTLE = {'a', 'an', 'the', 'of', 'and', 'or', 'in', 'on', 'at', 'to', 'for', 'by', 'with', 'from', 'vs', 's', 't', 'my', 'your',
          'his', 'her', 'our', 'their', 'it', 'its', 'is', 'as', 'no', 'not', 'i', 'me', 'you', 'he', 'she', 'we', 'us', 'they',
          'them', 'up', 'if', 'go', 'be', 'm'}
SEQUEL = {'part', 'chapter', 'episode', 'volume', 'vol', 'one', 'two', 'three', 'four', 'five', 'six', 'ii', 'iii', 'iv', 'v',
          'vi', 'vii', 'viii', 'ix', 'x'}
# Series whose films don't share a title (TMDB's collections aren't kept here).
SAGAS = (
    ('star wars', 'empire strikes back', 'return of the jedi', 'revenge of the sith', 'attack of the clones',
     'phantom menace', 'force awakens', 'last jedi', 'rise of skywalker', 'rogue one'),
    ('lord of the rings', 'hobbit', 'fellowship of the ring', 'two towers', 'return of the king'),
    ('batman', 'dark knight'), ('indiana jones', 'raiders of the lost ark'), ('rocky', 'creed'), ('rambo', 'first blood'),
    ('dirty harry', 'magnum force', 'the enforcer', 'sudden impact', 'dead pool'),
    ('silence of the lambs', 'hannibal', 'red dragon'),
    ('fistful of dollars', 'few dollars more', 'good the bad and the ugly'),
    ('dr no', 'from russia with love', 'goldfinger', 'thunderball', 'you only live twice', 'her majesty s secret service',
     'diamonds are forever', 'live and let die', 'man with the golden gun', 'spy who loved me', 'moonraker',
     'for your eyes only', 'octopussy', 'view to a kill', 'living daylights', 'licence to kill', 'goldeneye',
     'tomorrow never dies', 'world is not enough', 'die another day', 'casino royale', 'quantum of solace', 'skyfall',
     'spectre', 'no time to die'),
)


def words(text):
    """A text's words, lowercased, without accents or punctuation ("Novak." → novak, "E.T." → et)."""
    import discover
    text = re.sub(r'\b(?:[A-Za-z]\.){2,}', lambda m: m.group().replace('.', '') + ' ', text or '')
    return re.findall(r'[a-z0-9]+', discover.normalize(text))


def same_title(title):
    """What two films with one title have in common, however each is written (people's names too)."""
    return ' '.join(words(title)) or (title or '').strip().casefold()          # one in another alphabet: as it is


def shared_titles(films):
    """The titles (same_title) more than one film has: Superman, from 1978 and from 2025."""
    seen, twice = set(), set()
    for f in films:
        t = same_title(f.title)
        (twice if t in seen else seen).add(t)
    return twice


def _single(w):
    return w[:-1] if len(w) > 4 and w.endswith('s') and not w.endswith('ss') else w


def _series(title):
    """The words that say which series a film is in: no little words, no "Part II"."""
    ws = [w for w in words(title) if w not in SEQUEL and not (w.isdigit() and len(w) < 3)]
    return [_single(w) for w in ws if w not in LITTLE] or ws


def _saga(title):
    t = f' {same_title(title)} '
    return next((n for n, names in enumerate(SAGAS) if any(f' {x} ' in t for x in names)), None)


def same_series(a, b):
    """Whether two titles look like one series: a number or a "Part II" apart, the same start ("Batman Begins", "Batman
    Returns"), one inside the other, or the same end ("Dawn of the Dead", "Day of the Dead"). Titles are all we
    have to go by, so it leaves out a film too many sooner than let a sequel through."""
    if _saga(a) is not None and _saga(a) == _saga(b):
        return True
    x, y = _series(a), _series(b)
    if not x or not y:
        return same_title(a) == same_title(b)
    end = lambda t: same_title(t).rpartition(' of the ')[2] if ' of the ' in same_title(t) else None
    return (x[0] == y[0] or len(set(x) & set(y)) > 1 or set(x) <= set(y) or set(y) <= set(x)
            or (end(a) is not None and end(a) == end(b)))


def giveaway(title, year=None, names=()):
    """A check for a text that's shown before the answer (a quote, a tagline, a review): does it name the film?
    True for any word of the title that counts, the whole of a short title (Elf, Heat, Get Out), the year, or
    anyone in `names`. A title that's an everyday word (It, Up) only counts written as a name: "scared of It"."""
    ws = words(title)
    main = words(re.split(r':| [-–] ', title or '')[0])
    initials = {w for m in re.findall(r'\b(?:[A-Z]\.){2,}', title or '') for w in words(m)}
    telling = {_single(w) for w in ws if (len(w) >= 4 and w not in STOP | LITTLE) or w in initials}
    people = {w for n in names for w in words(n) if len(w) >= 3 and w not in NAME_FILLER}
    whole, everyday = [], []
    for part in (ws, main):
        part = [w for w in part if w not in SEQUEL] or part
        part = part[1:] if len(part) > 1 and part[0] in ('the', 'a', 'an') else part
        if part and not {_single(w) for w in part} & telling:
            (everyday if len(part) == 1 and part[0] in LITTLE else whole).append(' '.join(_single(w) for w in part))
    joined = ''.join(ws[1:] if len(ws) > 1 and ws[0] in ('the', 'a', 'an') else ws)          # Spider-Man, Spiderman
    named = [re.compile(rf'(?:[a-z,;]\s+|["“‘*_])(?:{w.capitalize()}|{w.upper()})\b') for w in everyday]

    def check(text):
        said = words(text)
        one = {_single(w) for w in said}
        return bool(one & telling or set(said) & people or (year and str(year) in said)
                    or any(s.startswith(w) for w in telling if len(w) >= 5 for s in one)
                    or any(f' {w} ' in f" {' '.join(_single(s) for s in said)} " for w in whole)
                    or (len(joined) >= 6 and joined in ''.join(said))
                    or any(rx.search(text or '') for rx in named))
    return check


# ─── Look-alikes and difficulty ───────────────────────────────────────────────

def similarity(a, b):
    """0–1: how easily `b` passes for `a` — a shared genre, a close year,
    about as well known."""
    genre = len(a.genres & b.genres) / len(a.genres | b.genres) if a.genres and b.genres else 0
    era = max(0.0, 1 - abs(a.year - b.year) / 25) if a.year and b.year else 0.3
    fame = 1 - min(1.0, abs(math.log10(a.votes + 10) - math.log10(b.votes + 10)) / 2)
    return (2 * genre + 2 * era + fame) / 5


def lookalikes(subject, candidates, rng, k=3, ok=lambda f: True, top=12, apart=lambda a, b: True):
    """k films most like `subject` (picked at random among the closest `top`),
    different titles, none the subject, each passing `ok` and any two of them,
    `subject` too, `apart`."""
    seen = {subject.title.lower()}
    ranked = sorted((c for c in candidates if c.key != subject.key and c.title.lower() not in seen),
                    key=lambda c: -similarity(subject, c))
    pool = list(islice((c for c in ranked if ok(c)), top))
    out = []
    for c in rng.sample(pool, len(pool)):
        if c.title.lower() not in seen and all(apart(c, x) for x in (subject, *out)):
            seen.add(c.title.lower())
            out.append(c)
            if len(out) == k:
                break
    return out if len(out) == k else None


def fame(f):
    return EASY if f.votes >= WELL_KNOWN else MEDIUM if f.votes >= KNOWN else HARD


def difficulty(subject, others, extra=0):
    """How hard: a famous answer is easy, a deep cut hard, and very close
    look-alikes make it a step harder. `extra` moves it (+1: years within eight of
    each other for "which came first"; -1: a film on the club's calendar,
    which members have seen listed)."""
    score = {EASY: 0, MEDIUM: 1, HARD: 2}[fame(subject)] + extra
    close = sum(similarity(subject, o) for o in others) / len(others) if others else 0.9
    score += 1 if close >= CLOSE else 0
    return EASY if score <= 0 else MEDIUM if score == 1 else HARD


def ensure_details(f):
    """A pool film's director, tagline and cast, looked up once (TMDB) and kept,
    for one film_facts.py hasn't got to. Our own films have them already. Returns `f` (filled in when it could be)."""
    import enrich
    from app import db, _utcnow_naive
    if not f.pool or f.movie_id or f.pool.details_at:
        return f
    d = enrich.tmdb_details(f.tmdb_id)
    if d is None:
        return f
    p = f.pool
    p.director = ', '.join(_directors(d.get('director'), d.get('crew_json'))) or None
    p.tagline = d.get('tagline')
    p.cast_json = json.dumps([{'name': c['name'], 'character': c.get('character') or ''}
                              for c in json.loads(d.get('cast_json') or '[]') if c.get('name')])
    p.details_at = _utcnow_naive()
    db.session.commit()
    f.directors, f.tagline = _directors(p.director), p.tagline
    f.cast, f.characters = _cast(_rows(p.cast_json)), _characters(_rows(p.cast_json))
    f.imdb_id = d.get('imdb_id')
    return f


# ─── Keeping the pool ─────────────────────────────────────────────────────────

def _genre_names():
    """TMDB's genre ids → names."""
    import enrich
    r = enrich._http.get(f'{enrich.TMDB_BASE}/genre/movie/list', headers=enrich._tmdb_headers(), timeout=10)
    r.raise_for_status()
    return {g['id']: g['name'] for g in r.json().get('genres', [])}


def refresh(size=SIZE, now=None):
    """Fetch TMDB's `size` most-voted films into the pool (new ones added,
    the rest updated). Returns how many it saw; stops quietly at an error."""
    import enrich
    import taste
    from app import db, PoolFilm, _utcnow_naive
    try:
        names = _genre_names()
    except Exception as e:
        print(f'  film pool: TMDB genres failed: {e}')
        return 0
    have = {p.tmdb_id: p for p in PoolFilm.query.all()}
    seen = 0
    for page in range(1, size // PER_PAGE + 1):
        try:
            r = enrich._http.get(f'{enrich.TMDB_BASE}/discover/movie', headers=enrich._tmdb_headers(), timeout=10,
                                 params={'sort_by': 'vote_count.desc', 'include_adult': 'false', 'page': page})
            r.raise_for_status()
            results = r.json().get('results', [])
        except Exception as e:
            print(f'  film pool: TMDB page {page} failed: {e}')
            break
        for row in results:
            tid = row.get('id')
            if not tid or not row.get('title'):
                continue
            p = have.get(tid)
            if not p:
                p = have[tid] = PoolFilm(tmdb_id=tid, title=row['title'][:200])
                db.session.add(p)
            p.title = row['title'][:200]
            p.year = _year(row.get('release_date'))
            p.genres = taste.merge_genres([names.get(g) for g in row.get('genre_ids', []) if names.get(g)])
            p.popularity, p.vote_count = row.get('popularity'), row.get('vote_count')
            p.poster_url = f"{enrich.TMDB_IMG_POSTER}{row['poster_path']}" if row.get('poster_path') else None
            p.refreshed_at = _utcnow_naive()
            seen += 1
        db.session.commit()
        if len(results) < PER_PAGE:
            break
    return seen


def refresh_if_due(now=None):
    """refresh() when the pool is empty or a week old (after a scrape run).
    Works on its own (the scraper calls it outside any request)."""
    from flask import has_app_context
    from app import app, db, BotSetting
    if not has_app_context():
        with app.app_context():
            return refresh_if_due(now)
    row = db.session.get(BotSetting, 'film_pool_at')
    last = datetime.fromisoformat(row.value) if row and row.value else None
    utc = datetime.utcnow()
    if last and utc - last < REFRESH_EVERY:
        return None
    n = refresh()
    if n:
        if not row:
            row = BotSetting(key='film_pool_at')
            db.session.add(row)
        row.value = utc.isoformat()
        db.session.commit()
    return n
