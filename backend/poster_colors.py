"""A film's color, read from its poster: the hue that covers most of it, made
dark enough for the site's cream text. The site's rule: a theatre's color says
where, a poster's color says which film.

Read after each scrape (fill, called by scraper.py), kept by the picture's
address, and only looked up while a page loads (of). A new poster is a new
address, so it's read again. A poster with no strong color has none (''), and
its page keeps the site's burgundy.
"""
import colorsys
import io
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import urlparse

SIZE = (48, 72)
HUES = 24                      # slices of the color wheel
LEAST = 0.03                   # of the poster, or it isn't the poster's color
DARK, STRONG = 0.24, 0.55      # the tint: this light, at most this saturated
PER_RUN = 400                  # posters read after one scrape
AT_ONCE = 4                    # enrich._http keeps this many connections
MOST_BYTES = 3_000_000


def address(url):
    """Where a poster's color is kept, and the small copy that's read: one
    address however large the page shows it. None: not a picture we fetch
    (only TMDB's and OMDb's, never whatever address a theatre's page gave)."""
    from poll_pictures import HOSTS
    at = urlparse(url or '')
    if at.scheme != 'https' or at.netloc not in HOSTS:
        return None
    return re.sub(r'(//image\.tmdb\.org/t/p/)(?:[wh]\d+|original)/', r'\1w92/', url)[:500]


def tint(image):
    """'#rrggbb' for a PIL image, or '' when no color stands out."""
    slices = {}
    for r, g, b in image.convert('RGB').resize(SIZE).getdata():
        h, l, s = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
        if not .08 <= l <= .94 or s < .15:                     # black, white and gray have no hue
            continue
        weight = s * (1 - abs(2 * l - 1)) ** .5
        total = slices.setdefault(int(h * HUES) % HUES, [0, 0, 0, 0])
        for i, x in enumerate((1, r, g, b)):
            total[i] += weight * x
    near = lambda k: [slices.get((k + d) % HUES, [0] * 4) for d in (-1, 0, 1)]
    score = lambda k: sum(s[0] * share for s, share in zip(near(k), (.6, 1, .6)))
    best = max(slices, key=score, default=None)
    if best is None or score(best) < SIZE[0] * SIZE[1] * LEAST:
        return ''
    weight, r, g, b = (sum(s[i] for s in near(best)) for i in range(4))
    h, _, s = colorsys.rgb_to_hls(*(x / weight / 255 for x in (r, g, b)))
    return '#%02x%02x%02x' % tuple(round(x * 255) for x in colorsys.hls_to_rgb(h, DARK, min(s, STRONG)))


def of(urls):
    """{poster address as given: its color} for those that have one."""
    from app import PosterColor
    at = {u: address(u) for u in set(urls) if u}
    keys = {a for a in at.values() if a}
    known = {p.url: p.color for p in PosterColor.query.filter(PosterColor.url.in_(keys))} if keys else {}
    return {u: known[a] for u, a in at.items() if known.get(a)}


def _read(url):
    """The color of the poster at `url`; '' for none (or no picture there),
    None when it couldn't be fetched this time."""
    import enrich
    from PIL import Image
    try:
        got = enrich._http.get(url, timeout=(5, 15))
        if got.status_code in (404, 410):
            return ''
        got.raise_for_status()
        if len(got.content) > MOST_BYTES:
            return ''
        picture = Image.open(io.BytesIO(got.content))
    except (OSError, ValueError, Image.DecompressionBombError) as e:      # requests' errors are OSErrors
        return '' if isinstance(e, (ValueError, Image.UnidentifiedImageError, Image.DecompressionBombError)) else None
    try:
        return tint(picture)
    except (OSError, ValueError):                                         # a damaged file
        return ''


def _in_use():
    """Every poster address: films with showings ahead first, then poll
    answers, then the rest, newest first."""
    from app import Movie, PollOption, Showtime, db
    import places
    ahead = {i for i, in db.session.query(Showtime.movie_id).filter(Showtime.start_time >= places.server_now()).distinct()}
    films = db.session.query(Movie.id, Movie.poster_url).filter(Movie.poster_url.isnot(None)).order_by(Movie.id.desc()).all()
    answers = [o.to_dict()['extra'].get('poster_url') for o in
               PollOption.query.filter(PollOption.extra_data.like('%poster_url%')).order_by(PollOption.id.desc())]
    order = [u for i, u in films if i in ahead] + answers + [u for i, u in films if i not in ahead]
    return [a for a in dict.fromkeys(address(u) for u in order) if a]


def _wanted():
    """Those without a color yet, or with one from five months ago (tmdb_terms.py)."""
    from app import PosterColor, db, _utcnow_naive
    import tmdb_terms
    known = {u for u, in db.session.query(PosterColor.url).filter(PosterColor.read_at >= _utcnow_naive() - tmdb_terms.OLD)}
    return [a for a in _in_use() if a not in known]


def let_go():
    """TMDB's posters nothing shows anymore, and any that couldn't be read again in time. How many. Caller commits."""
    from app import PosterColor, db, _utcnow_naive
    import tmdb_terms
    now, shown, went = _utcnow_naive(), set(_in_use()), 0
    for p in PosterColor.query.filter(PosterColor.url.startswith(tmdb_terms.PICTURES), PosterColor.read_at < now - tmdb_terms.COPIES):
        if p.url not in shown or p.read_at < now - tmdb_terms.GONE:
            db.session.delete(p)
            went += 1
    return went


def fill(limit=PER_RUN):
    """Read the colors of posters that don't have one yet. Returns how many."""
    from app import PosterColor, db
    todo = _wanted()[:limit]
    db.session.rollback()                                     # nothing held while the pictures download
    with ThreadPoolExecutor(max_workers=AT_ONCE) as pool:
        read = dict(zip(todo, pool.map(_read, todo)))
    now = datetime.now(timezone.utc)
    new = {u: c for u, c in read.items() if c is not None}
    for u, c in new.items():                                  # (another run may have read some meanwhile)
        db.session.merge(PosterColor(url=u, color=c, read_at=now))
    db.session.commit()
    return len(new)
