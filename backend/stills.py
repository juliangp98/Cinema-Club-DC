"""Name the film's pictures: stills, wordless posters and the faces of its cast. Which a film has is known ahead of time
(film_facts.py keeps five stills of each, and three posters, without words on them), so starting a round asks TMDB nothing;
only the picture itself is fetched, to be cut or blurred to what you may see.

A round keeps the film and which still it was (`name`), never TMDB's address for it: that's read from the film's facts
when it's shown, so it goes when they do (tmdb_terms.py).

Now and then one has the title in it all the same, on a marquee or a poster. An organizer or admin who sees that says
"Not this one" and it's never asked again, in any club (StillOut)."""
import hashlib
import io
import json

ZOOM = {1: 4, 2: 2, 3: 1}           # how close it is at each step: the last is all of it
WIDER = {1: 4, 2: 3.4, 3: 2.8, 4: 2.2, 5: 1.6}      # and where each step is another still
BLUR = {1: 9, 2: 18, 3: None}       # how many dots across a poster's down to at each step: the last is all of it, wordless
MOST = 5                            # stills of one film, for the way that shows them one at a time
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


def _paths(row, out=(), way=''):
    """{still: where TMDB has it}, best first, without the ones in `out`. (`way` 'poster': its posters.)"""
    paths = {name(p): p for p in json.loads((row.posters_json if way == 'poster' else row.stills_json) or '[]')} if row else {}
    return {s: p for s, p in paths.items() if (row.tmdb_id, s) not in out}


def films(way=''):
    """The films (TMDB's ids) this way can ask about: with a still that's still in, five, a wordless poster, or five of the
    cast with a photo each."""
    from app import db, FilmFacts
    if way == 'cast':
        rows = db.session.query(FilmFacts.tmdb_id, FilmFacts.cast_json).filter(FilmFacts.cast_json.isnot(None), FilmFacts.cast_names != '')
        return {tid for tid, cast in rows if len(top := json.loads(cast)[:MOST]) == MOST and all(c[2] for c in top)}
    column = FilmFacts.posters_json if way == 'poster' else FilmFacts.stills_json
    enough = MOST if way == 'stills' else 1
    out, have = _out(), {tid for tid, kept in db.session.query(FilmFacts.tmdb_id, column).filter(column.isnot(None)) if len(json.loads(kept)) >= enough}
    some = FilmFacts.query.filter(FilmFacts.tmdb_id.in_({tid for tid, _ in out} & have)).all()
    return have - {row.tmdb_id for row in some if len(_paths(row, out, way)) < enough}


def ways():
    """The ways besides the usual that there's anything to play with, without going through every film."""
    from app import db, FilmFacts
    some = {'cast': db.and_(FilmFacts.cast_names != '', FilmFacts.cast_json.isnot(None)), 'poster': FilmFacts.posters_json.like('["%'),
            'stills': FilmFacts.stills_json.like('%"' * MOST * 2 + '%')}               # (five names, a quote on each side)
    return [way for way, has in some.items() if db.session.query(FilmFacts.tmdb_id).filter(has).first()]


def cast(tmdb_id, n):
    """[{name, photo}] of its first `n`, the star last."""
    import enrich
    from app import db, FilmFacts
    return [{'name': c[1], 'photo': f'{enrich.TMDB_IMG_PROFILE}{c[2]}'} for c in json.loads(db.session.get(FilmFacts, tmdb_id).cast_json)[:n]][::-1]


def without(names):
    """A test of a film: whether we know everybody in it, and it's none of these."""
    from app import db, FilmFacts
    kept = db.func.char(10) + FilmFacts.cast_names + db.func.char(10)
    known = {tid for tid, in db.session.query(FilmFacts.tmdb_id).filter(FilmFacts.cast_names != '')}
    theirs = {tid for tid, in db.session.query(FilmFacts.tmdb_id).filter(db.or_(*(kept.contains(f'\n{n}\n', autoescape=True) for n in names)))}
    return lambda f: f.tmdb_id in known and f.tmdb_id not in theirs


def five(tmdb_id, first, rng):
    """Five of a film's stills, least looked at first; `first`, which has loaded already, starts."""
    from app import db, FilmFacts
    rest = [s for s in _paths(db.session.get(FilmFacts, tmdb_id), _out()) if s != first][:MOST - 1]
    return [first, *rest[::-1]]


def pick(tmdb_id, rng, way=''):
    """One of a film's stills (or posters) that loads, or None."""
    from app import db, FilmFacts
    paths = _paths(db.session.get(FilmFacts, tmdb_id), _out(), way)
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


def _where(state, step=1):
    """Where a question's still is: the one it was made with, then a couple of the film's others, in case it's gone."""
    from app import db, FilmFacts
    if 'still' not in state:                                 # a round from before stills had names
        return [p for p in [state.get('path'), *(state.get('spare') or [])[:TRIES]] if p]
    row, way = db.session.get(FilmFacts, state['tmdb_id']), state.get('mode') or ''
    still = state['stills'][step - 1] if way == 'stills' else state['still']
    paths, fine = _paths(row, way=way), _paths(row, _out(), way)
    others = [p for s, p in fine.items() if s != still]
    return [paths[still], *others[:TRIES]] if still in paths else others[:TRIES + 1]


def crop(state, step):
    """A question's still at a step's zoom, around its focus, as JPEG bytes; None if nothing loads. Challenges use it too,
    and check their own token and step first."""
    from PIL import Image
    raw = next((r for r in map(picture, _where(state, step)) if r), None)
    if not raw:
        return None
    img = Image.open(io.BytesIO(raw)).convert('RGB')
    if state.get('mode') == 'poster':
        return _jpeg(_blurred(img, BLUR[step]))
    (w, h), (fx, fy), zoom = img.size, state['focus'], (WIDER if state.get('mode') == 'stills' else ZOOM)[step]
    cw, ch = w / zoom, h / zoom
    left = min(max(0, fx * w - cw / 2), w - cw)
    top = min(max(0, fy * h - ch / 2), h - ch)
    img = img.crop((int(left), int(top), int(left + cw), int(top + ch))).resize((768, int(768 * h / w)))
    return _jpeg(img)


def _blurred(img, dots):
    """A poster that's down to so many dots across and smoothed over: what's lost is lost, however it's looked at."""
    from PIL import Image
    size = 500, 500 * img.height // img.width
    return (img.resize((dots, max(1, dots * img.height // img.width)), Image.BOX) if dots else img).resize(size, Image.BICUBIC)


def _jpeg(img):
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
