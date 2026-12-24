"""Guess the still's pictures. Which stills a film has is known ahead of time (film_facts.py keeps five of each, without
words on them), so starting a round asks TMDB nothing; only the picture itself is fetched, to be cut to what you may see.

A round keeps the film and which still it was (`name`), never TMDB's address for it: that's read from the film's facts
when it's shown, so it goes when they do (tmdb_terms.py).

Now and then one has the title in it all the same, on a marquee or a poster. An organizer or admin who sees that says
"Not this one" and it's never asked again, in any club (StillOut)."""
import hashlib
import io
import json

ZOOM = {1: 4, 2: 2, 3: 1}           # how close it is at each step: the last is all of it
TRIES = 2                           # stills of one film tried before going on to another
WAIT = 4                            # seconds for a picture to load
KEEP = 40                           # pictures kept in memory: the next step needs the same one

_pictures = {}


def name(path):
    """What we call a still: TMDB's address for it, hashed."""
    return hashlib.sha256(path.encode()).hexdigest()[:12]


def _out():
    from app import db, StillOut
    return set(db.session.query(StillOut.tmdb_id, StillOut.still).all())


def _paths(row, out=()):
    """{still: where TMDB has it}, best first, without the ones in `out`."""
    paths = {name(p): p for p in json.loads(row.stills_json or '[]')} if row else {}
    return {s: p for s, p in paths.items() if (row.tmdb_id, s) not in out}


def films():
    """The films (TMDB's ids) with a still to ask about."""
    from app import db, FilmFacts
    out = _out()
    have = {tid for tid, in db.session.query(FilmFacts.tmdb_id).filter(FilmFacts.stills_json.isnot(None))}
    some = FilmFacts.query.filter(FilmFacts.tmdb_id.in_({tid for tid, _ in out} & have)).all()
    return have - {row.tmdb_id for row in some if not _paths(row, out)}


def pick(tmdb_id, rng):
    """One of a film's stills that loads, or None."""
    from app import db, FilmFacts
    paths = _paths(db.session.get(FilmFacts, tmdb_id), _out())
    some = rng.sample(list(paths), min(TRIES, len(paths)))
    return next((s for s in some if picture(paths[s])), None)


def picture(path):
    """A still's bytes, or None if it won't load."""
    import enrich
    from PIL import Image
    raw = _pictures.get(path)
    if raw is None:
        try:
            r = enrich._http.get(f'{enrich.TMDB_IMG_BACKDROP}{path}', timeout=WAIT)
            r.raise_for_status()
            raw = r.content
            Image.open(io.BytesIO(raw)).load()
        except Exception as e:
            print(f'  still: {path} failed: {e}')
            return None
        _pictures[path] = raw
        while len(_pictures) > KEEP:
            _pictures.pop(next(iter(_pictures)), None)
    return raw


def _where(state):
    """Where a question's still is: the one it was made with, then a couple of the film's others, in case it's gone."""
    from app import db, FilmFacts
    if 'still' not in state:                                 # a round from before stills had names
        return [p for p in [state.get('path'), *(state.get('spare') or [])[:TRIES]] if p]
    row = db.session.get(FilmFacts, state['tmdb_id'])
    paths, fine = _paths(row), _paths(row, _out())
    others = [p for s, p in fine.items() if s != state['still']]
    return [paths[state['still']], *others[:TRIES]] if state['still'] in paths else others[:TRIES + 1]


def crop(state, step):
    """A question's still at a step's zoom, around its focus, as JPEG bytes; None if nothing loads. Challenges use it too,
    and check their own token and step first."""
    from PIL import Image
    raw = next((r for r in map(picture, _where(state)) if r), None)
    if not raw:
        return None
    img = Image.open(io.BytesIO(raw)).convert('RGB')
    (w, h), (fx, fy) = img.size, state['focus']
    cw, ch = w / ZOOM[step], h / ZOOM[step]
    left = min(max(0, fx * w - cw / 2), w - cw)
    top = min(max(0, fy * h - ch / 2), h - ch)
    img = img.crop((int(left), int(top), int(left + cw), int(top + ch))).resize((768, int(768 * h / w)))
    out = io.BytesIO()
    img.save(out, 'JPEG', quality=82)
    return out.getvalue()


# ─── Not this one ─────────────────────────────────────────────────────────────

def is_out(state):
    from app import StillOut
    return bool(StillOut.query.filter_by(tmdb_id=state['tmdb_id'], still=state['still']).first())


def say(user, state, out):
    """Never ask about a question's still again, or (`out` False) let it back."""
    from sqlalchemy.exc import IntegrityError
    from app import db, StillOut
    if out:
        db.session.add(StillOut(tmdb_id=state['tmdb_id'], still=state['still'], decided_by=user.id))
    else:
        StillOut.query.filter_by(tmdb_id=state['tmdb_id'], still=state['still']).delete()
    try:
        db.session.commit()
    except IntegrityError:                                   # said already, by them or somebody else
        db.session.rollback()
