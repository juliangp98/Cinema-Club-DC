"""The pictures a trivia question shows: posters, people's photos, a still.

A question keeps what each one is of, never its address: TMDB's pictures are theirs, and film_facts.py renews them. The
address is looked up each time the question's shown.
  film:<movie id>, tmdb:<TMDB's id>           a film's poster (film_pool's keys)
  person:<TMDB's id>:<a film's TMDB id>       someone's photo, from that film's cast or directors
  option:<a poll answer's id>                 the poster or photo on an awards ballot
  still:<a film's TMDB id>:<n>:<x>:<y>        that film's nth still, and where to look at it up close

All of a question's pictures or none: with one missing the others would stand out, so it's asked in words."""
import json

import poll_pictures

PROFILE = 'https://image.tmdb.org/t/p/'


def of_film(f):
    return f.key


def of_person(person_id, f):
    return f'person:{person_id}:{f.tmdb_id}'


def of_answers(options):
    """Of a ballot's answers, or None unless each has a picture."""
    refs = [f'option:{o.id}' for o in options]
    return refs if show(refs) else None


def people_in(facts):
    """{TMDB's id for them: (name, their photo's path or None)}: a film's directors and top cast (FilmFacts)."""
    rows = [r for text in (facts.directors_json, facts.cast_json) for r in json.loads(text or '[]')] if facts else []
    return {r[0]: (r[1], r[2]) for r in rows if r[0]}


def _of(ref, big):
    """(address, what it's of) for one, or (None, None)."""
    from app import db, FilmFacts, Movie, PollOption, PoolFilm
    what, _, rest = ref.partition(':')
    if what == 'option':
        o = db.session.get(PollOption, int(rest))
        return (poll_pictures.picture(o.to_dict()['extra'], big), o.text) if o else (None, None)
    if what == 'person':
        pid, _, film = rest.partition(':')
        name, path = people_in(db.session.get(FilmFacts, int(film))).get(int(pid), (None, None))
        return path and f"{PROFILE}{'h632' if big else 'w185'}{path}", name
    row = db.session.get(Movie, int(rest)) if what == 'film' else PoolFilm.query.filter_by(tmdb_id=int(rest)).first()
    return (row.poster_url, row.title) if row else (None, None)


def card(text):
    """A picture with a line on it, where a still that won't load would have been: JPEG bytes."""
    import io
    import textwrap
    import map_pictures
    sheet = map_pictures._Sheet(768, 432, map_pictures.PANEL)
    lines = textwrap.wrap(map_pictures._plain(text), 34)[:4]
    for n, line in enumerate(lines):
        sheet.text(384, 216 + (n - (len(lines) - 1) / 2) * 48, line, 34, map_pictures.GOLD, 'deco', 'mm')
    out = io.BytesIO()
    sheet.done().save(out, 'JPEG', quality=85)
    return out.getvalue()


def show(refs, big=False):
    """[{url, of}] for a question's pictures, in order, or None unless every one of them can be shown."""
    found = [_of(ref, big) for ref in refs or ()]
    return [{'url': url, 'of': name} for url, name in found] if found and all(url for url, _ in found) else None
