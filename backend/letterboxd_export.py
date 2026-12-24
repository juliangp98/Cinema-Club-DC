"""Someone's whole Letterboxd history, from the file they can download there (Letterboxd → Settings → Import &
Export → Export your data): a zip of CSVs. They upload it on the site, or send it to the bot in a DM.

  watchlist.csv              their watchlist (letterboxd.import_watchlist)
  diary.csv, reviews.csv     what they logged and when: a row each here (LetterboxdPast), and the viewing it is in
                             their stubs, the one that's there or a new one ('export', stubs.py)
  ratings.csv, watched.csv   films they've rated or seen. One with no day in the diary has none here either: it's
                             seen, some time, and never in a month, a year or anything that's counted by those
  likes/films.csv            which of all those they like

What it's for: their own stubs, stats and rewatches, what's picked for them (taste.py), their stars on a film's page,
and the Monday digest's counts. Only they see any of it, and nothing is posted, asked or sent about it. What a club's
boards count of it begins with the club's first calendar year (stubs.counts_from).

Whose it is isn't in the file, so it's taken as whoever sent it. Sending it again brings it up to date and never doubles
anything. `take_out` removes what only the file said: check-ins, films posted in Discord and what the diary feed has stay.

The file is somebody's upload. It's read in memory and never kept, and nothing in it is logged; only the names above are
looked for, so a path in it leads nowhere. How big it may be, unpacked, and how many rows: MAX_… below.
"""
import csv
import io
import re
import zipfile
import zlib
from collections import Counter
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from typing import NamedTuple

import bingo
import club_news
import letterboxd
import places
import stubs
from refused import Refused

MAX_CSV_BYTES = 6_000_000                # one of its CSVs, unpacked (ten years of diary is under 1 MB; long reviews are most of it)
MAX_FILES = 2_000                        # files in the zip (every list is one)
MAX_ROWS = 20_000                        # of each CSV
BATCH = 250                              # rows saved at a time: nobody waits longer than that for the database
AN_HOUR = 10                             # files one person can send
TAKES = timedelta(minutes=10)            # after this long, one that's still being read never finished
LINK = re.compile(r'^https?://(?:www\.)?(?:boxd\.it|letterboxd\.com)/[\w/:.-]+$')

PARTS = {'watchlist.csv': 'watchlist', 'diary.csv': 'diary', 'reviews.csv': 'reviews', 'ratings.csv': 'ratings', 'watched.csv': 'watched',
         'likes/films.csv': 'likes'}
LEFT_OUT = {'deleted', 'orphaned', 'lists'}      # folders of it that aren't their history anymore, or never were (a list can be called "Diary")
# Which of the parts say each thing: one that's sent without the others leaves what they said.
SAY = {'rating': {'diary', 'reviews', 'ratings'}, 'rewatch': {'diary', 'reviews'}, 'review': {'reviews'}, 'liked': {'likes'}, 'link': set()}
HOW = 'On Letterboxd: Settings → Import & Export → Export your data.'
NOT_IT = f"That isn't Letterboxd's export. {HOW} Then send the zip it gives you, just as it is."

csv.field_size_limit(1_000_000)          # (a long review; the usual limit is 131,072)


class Film(NamedTuple):
    """One line of their history: a film, and the day they logged it (None: they've seen it, some time)."""
    title: str
    year: int | None
    day: date | None
    rating: float | None = None
    liked: bool | None = None            # None: it doesn't say
    rewatch: bool | None = None
    review: str | None = None
    link: str | None = None

    @property
    def key(self):
        return stubs.title_key(self.title), self.year, self.day


class Export(NamedTuple):
    found: tuple                         # which of PARTS it had
    watchlist: list | None               # letterboxd.import_watchlist's rows
    films: list                          # [Film]
    entries: set                         # the links that are one diary entry's own, not its film's
    cut: str | None                      # why it isn't all of it, if it isn't


# ─── Reading the file ─────────────────────────────────────────────────────────

def read(data, name=''):
    """The Export in a file's bytes: the zip, or one of its CSVs by itself (`name`: the file's). Raises Refused, saying why."""
    parts, cut = {}, None
    for part, text in _unzipped(data) if data[:4] == b'PK\x03\x04' else _alone(data, name).items():      # (one at a time: only one's in memory)
        rows, wrong = _rows(text)
        if rows is not None:
            parts[part], cut = rows, cut or wrong
    if not parts:
        raise Refused(NOT_IT)
    films = _films(parts)
    export = Export(tuple(p for p in PARTS.values() if p in parts), _watchlist(parts['watchlist']) if 'watchlist' in parts else None, films, _entries(parts, films), cut)
    if not export.watchlist and not export.films:
        raise Refused('That watchlist has no films in it.' if export.found == ('watchlist',) else "There aren't any films in that file.")
    return export


def _unzipped(data):
    """(part, its text), one after the other: only the files we know, wherever the zip has its top folder."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            infos, found = z.infolist(), set()
            if len(infos) > MAX_FILES:
                raise Refused(NOT_IT)
            for info in sorted(infos, key=lambda i: i.filename.count('/')):       # (the one nearest the top)
                path = info.filename.replace('\\', '/').lower().split('/')
                part = PARTS.get('/'.join(path[-2:])) or PARTS.get(path[-1])
                if not part or part in found or set(path[:-1]) & LEFT_OUT or (part != 'likes' and 'likes' in path[:-1]):
                    continue
                with z.open(info) as f:
                    raw = f.read(MAX_CSV_BYTES + 1)                               # (not what the zip says it is)
                if len(raw) > MAX_CSV_BYTES:
                    raise Refused(f"{path[-1]} in that zip is too big to read.")
                found.add(part)
                yield part, _text(raw)
    except (zipfile.BadZipFile, zlib.error, EOFError, OSError, RuntimeError, NotImplementedError, ValueError):      # broken, or with a password
        raise Refused(NOT_IT)


def _alone(data, name):
    """One CSV, sent without the rest: which it is, by its name, or else by what's in it."""
    if len(data) > MAX_CSV_BYTES or b'\0' in data[:4096]:
        raise Refused(NOT_IT)
    text = _text(data)
    named = re.match(r'(watchlist|diary|reviews|ratings|watched|films)\b', (name or '').lower())        # (films.csv is what they liked)
    head = _header(text)
    part = {'films': 'likes'}.get(named[1], named[1]) if named else 'reviews' if 'review' in head else 'diary' if 'watched date' in head else 'ratings' if 'rating' in head else 'watchlist'
    return {part: text}


def _text(raw):
    return raw.decode('utf-8-sig', 'replace').replace('\0', '')


def _header(text):
    try:
        return [h.strip().lower() for h in next(csv.reader(io.StringIO(text, newline='')), [])]
    except csv.Error:
        return []


def _rows(text):
    """([{column: what it says}], why that isn't all of them or None), whatever order the columns are in. (None, None) if it isn't
    one of Letterboxd's lists."""
    head = _header(text)
    if 'name' not in head or 'letterboxd uri' not in head:
        return None, None
    out, reader = [], csv.reader(io.StringIO(text, newline=''))
    next(reader)
    try:
        for row in reader:
            it = {h: cell.strip() for h, cell in zip(head, row)}
            if it.get('name') and len(out) == MAX_ROWS:
                return out, f'It was too long to read all of: only the first {MAX_ROWS:,} films of each list are in.'
            if it.get('name'):
                out.append(it)
    except csv.Error:                                       # it goes wrong halfway: what came before is fine
        return out, "Part of the file couldn't be read, so some of it may be missing."
    return out, None


def _year(row):
    return int(row['year']) if re.fullmatch(r'\d{4}', row.get('year', '')) else None


def _day(text):
    """A day in their diary, or None: not one, or it can't be right."""
    try:
        day = date.fromisoformat((text or '')[:10])
    except ValueError:
        return None
    return day if date(1900, 1, 1) <= day <= places.server_now().date() + timedelta(days=1) else None


def _stars(text):
    n = float(text) if re.fullmatch(r'\d(\.\d+)?', text or '') else 0
    return n if .5 <= n <= 5 and n * 2 == int(n * 2) else None


def _film(row, day=None, **more):
    link = row.get('letterboxd uri', '')[:200]
    return Film(row['name'][:200], _year(row), day, _stars(row.get('rating')), link=link if LINK.match(link) else None, **more)


def _watchlist(rows):
    """As letterboxd.import_watchlist takes it, each film once."""
    out = {}
    for row in rows[:letterboxd.MAX_WATCHLIST]:
        key = letterboxd.clean_title(row['name'][:255]), _year(row)
        if key[0]:
            out.setdefault(key, {'title': row['name'][:255], 'year': key[1], 'uri': row.get('letterboxd uri', '')[:200], 'added_on': _day(row.get('date'))})
    return list(out.values())


def _films(parts):
    """[Film] of everything but the watchlist: one for each day they logged a film, and one with no day for each they've seen
    or rated besides."""
    dated, some_time = {}, {}
    of = lambda f: f.key[:2]
    for part in ('diary', 'reviews'):
        for row in parts.get(part, ()):
            f = _film(row, _day(row.get('watched date')), rewatch=row['rewatch'].lower() == 'yes' if 'rewatch' in row else None,
                      review=(row.get('review') or '')[:4000] or None)
            into = dated if f.day else some_time            # (a review of a film they gave no day)
            into[f.key] = _both(into[f.key], f) if f.key in into else f
    logged = {}
    for f in dated.values():
        logged.setdefault(of(f), []).append(f)
    for part in ('ratings', 'watched'):
        for row in parts.get(part, ()):
            f = _film(row)
            if of(f) not in logged:
                some_time[f.key] = _both(some_time[f.key], f) if f.key in some_time else f
            elif f.rating and not any(x.rating for x in logged[of(f)]):     # they rated the film, and no one viewing: that's the last one's
                last = max(logged[of(f)], key=lambda x: x.day)
                dated[last.key] = last._replace(rating=f.rating)
                logged[of(f)] = [dated[last.key]]
    some_time = {k: f for k, f in some_time.items() if k[:2] not in logged}
    if 'likes' in parts:
        liked = {_film(row).key[:2] for row in parts['likes']}
        dated, some_time = ({k: f._replace(liked=True) if k[:2] in liked else f for k, f in some.items()} for some in (dated, some_time))
    return [*dated.values(), *some_time.values()]


def _entries(parts, films):
    """The links in the diary that are an entry's own: only one line has each, and it isn't what the other lists have for a film.
    By those, an entry is known on another day than the last time. (Without another list there's no telling: none, then.)"""
    of_films = {row.get('letterboxd uri') for part in ('watchlist', 'watched', 'ratings', 'likes') for row in parts.get(part, ())}
    times = Counter(f.link for f in films if f.day)
    return {link for link, n in times.items() if link and n == 1 and link not in of_films} if of_films else set()


def _both(a, b):
    """The same film on the same day, twice in the file: what the later one says goes first."""
    return a._replace(**{c: v for c in ('rating', 'liked', 'review', 'link') if (v := getattr(b, c)) is not None},
                      rewatch=a.rewatch or b.rewatch if None not in (a.rewatch, b.rewatch) else a.rewatch if b.rewatch is None else b.rewatch)


# ─── Bringing it in ───────────────────────────────────────────────────────────

def bring_in(user, data, name=''):
    """Read somebody's file and keep what it says. Returns {watchlist: letterboxd.import_watchlist's counts or None, `status`'s
    history, said: what to tell them, a line each}. Somebody in no club only has a watchlist to bring in: the rest is for what a
    club counts. Raises Refused. Commits, a bit at a time."""
    from app import GroupMembership, too_many
    if user.is_guest:
        raise Refused('Make an account to bring in your Letterboxd history.', 403)
    if too_many('letterboxd export', user.id, AN_HOUR):
        raise Refused("That's a lot of files in an hour. Try again in a while.", 429)
    member = GroupMembership.query.filter_by(user_id=user.id, status='active').first() is not None
    with _one_at_a_time(), club_news.quietly(user):
        export = read(data, name)
        if not member:
            if not export.watchlist:
                raise Refused("Your history can come in once you're in a club. Your watchlist can come in now, if it's in the file.", 403)
            export = export._replace(found=('watchlist',), films=[], cut=None)
        watchlist = letterboxd.import_watchlist(user, export.watchlist) if export.watchlist else None
        if set(export.found) - {'watchlist'}:
            _keep(user, export)
    return {'watchlist': watchlist, 'history': status(user), 'said': _said(user, export)}


@contextmanager
def _one_at_a_time():
    """Two files of one person's at once would each add what the other has, and several people's at once is a lot of memory for a small
    computer: one waits. Commits, before and after."""
    from app import db
    key, now = 'letterboxd_export', datetime.utcnow()
    won = db.session.execute(db.text('INSERT INTO bot_setting (key, value) VALUES (:k, :now) ON CONFLICT (key) DO UPDATE SET value = :now WHERE value < :old'),
                             {'k': key, 'now': now.isoformat(), 'old': (now - TAKES).isoformat()}).rowcount
    db.session.commit()
    if not won:
        raise Refused("There's another file being read right now. Give it a minute, then try again.", 409)
    try:
        yield
    except BaseException:
        db.session.rollback()
        raise
    finally:
        db.session.execute(db.text('DELETE FROM bot_setting WHERE key = :k'), {'k': key})
        db.session.commit()


def _keep(user, export):
    """Everything is worked out before anything is written, and it's written a batch at a time: this can be thousands of films, and
    everybody else's saves wait while one of ours is going on."""
    from app import db, LetterboxdPast, _utcnow_naive
    old = {(r.title_key, r.year, r.watched_on): r.id for r in db.session.query(
        LetterboxdPast.id, LetterboxdPast.title_key, LetterboxdPast.year, LetterboxdPast.watched_on).filter_by(user_id=user.id)}
    new = {f.key: f for f in export.films}
    moves = _moves(user, old, new, export.entries)
    # A part that's in the file is all of it, so what it hasn't got anymore goes. One that isn't, or that was cut short, says
    # nothing. (One CSV can come by itself.)
    whole = lambda day: ('diary' if day else 'watched') in export.found and not export.cut
    logged = {k[:2] for k in new if k[2]} | ({k[:2] for k in old if k[2]} if not whole(True) else set())
    gone = [i for k, i in old.items() if k not in new and i not in moves.values() and (whole(k[2]) or not k[2] and k[:2] in logged)]
    new = {k: f for k, f in new.items() if k[2] or k[:2] not in logged}
    work = _Work(user.id, old, moves, _listings(), _where(user, [f for k, f in new.items() if f.day and k not in old]), set(new), set(export.found), export.entries)
    user.letterboxd_past_at = _utcnow_naive()
    db.session.commit()
    _in_batches(gone, lambda ids: _drop(work.user_id, ids))
    _in_batches(sorted(new.values(), key=lambda f: (f.key[0], f.day or date.min)), lambda some: _save(work, some), of=lambda f: f.key[0])


class _Work(NamedTuple):
    """What _save needs, worked out beforehand."""
    user_id: int
    old: dict                            # {Film.key: its row's id}, from the last file
    moves: dict                          # {Film.key: the id of the row it was, on another day}
    listed: dict                         # {a title as we compare them: [our films called that]}
    where: dict                          # {Film.key: 'home' or None}
    days: set                            # every Film.key in the file
    found: set
    entries: set


def _in_batches(rows, save, of=lambda row: None):
    """`save` them, some at a time, and commit. Rows next to each other that are `of` the same thing go together."""
    from app import save_twice_ok
    some = []
    for n, row in enumerate(rows, 1):
        some.append(row)
        if n == len(rows) or len(some) >= BATCH and (of(row) is None or of(row) != of(rows[n])):
            save_twice_ok(lambda: save(some))               # (the feed or a post may bring in the same film meanwhile)
            some = []


def _moves(user, old, new, entries):
    """{a Film's key: the id of the row it was}: entries on another day than the last time, by their own link."""
    from app import LetterboxdPast
    links = {f.link: k for k, f in new.items() if f.day and k not in old and f.link in entries}
    rows = LetterboxdPast.query.filter(LetterboxdPast.user_id == user.id, LetterboxdPast.watched_on.isnot(None), LetterboxdPast.link.isnot(None)).with_entities(
        LetterboxdPast.id, LetterboxdPast.link, LetterboxdPast.title_key, LetterboxdPast.year, LetterboxdPast.watched_on) if links else ()
    return {links[r.link]: r.id for r in rows if r.link in links and (r.title_key, r.year, r.watched_on) not in new and links[r.link][0] == r.title_key}


def _listings():
    """{a title as we compare them: [our films called that]}, to see which of theirs we list."""
    from app import db, Movie
    out = {}
    for m in db.session.query(Movie.id, Movie.title, Movie.release_year):
        out.setdefault(letterboxd.clean_title(m.title), []).append(m)
    return out


def _where(user, films):
    """{Film.key: 'home', or None: nobody knows} for new ones, like the feed's (stubs._from_diary). Only since the club's been
    counting: before that we have no listings to go by, and nobody's asked."""
    since = stubs.counts_from_for([user.id])[user.id]
    films = [f for f in films if f.day >= since]
    on = letterboxd.playing(user, [{'title': f.title, 'year': f.year, 'tmdb_id': None, 'watched_on': f.day} for f in films])
    return {f.key: None if shows else 'home' for f, shows in zip(films, on)}


def _save(work, films):
    """These films, as the file has them. Not committed."""
    from app import db, LetterboxdPast, Stub, User
    user, row_of = db.session.get(User, work.user_id), lambda f: work.old.get(f.key) or work.moves.get(f.key)
    rows, theirs = {r.id: r for r in LetterboxdPast.query.filter(LetterboxdPast.id.in_([i for i in map(row_of, films) if i]))}, {}
    stubs_of = lambda *keys: Stub.query.filter(Stub.user_id == user.id, Stub.title_key.in_(keys)).order_by(Stub.id).all()
    for s in stubs_of(*{f.key[0] for f in films}):
        theirs.setdefault(s.title_key, []).append(s)
    changed, kept = [], []                                  # stubs that something else says things about too; and the rows with a day
    with db.session.no_autoflush:
        for f in films:
            key, year, day = f.key
            r = rows.get(row_of(f))
            if r is None:
                r = LetterboxdPast(user_id=user.id, title=f.title, title_key=key, year=year, watched_on=day)
                db.session.add(r)
            for col, parts in SAY.items():
                if getattr(f, col) is not None or parts & work.found:
                    setattr(r, col, getattr(f, col))
            if r.movie_id is None:
                m = letterboxd.watch_match(year, work.listed.get(key, []))
                r.movie_id = m.id if m else None
            if r.watched_on != day:                         # they've changed the day since
                was, r.watched_on = r.watched_on, day
                if r.stub:
                    stubs.moved(user, r, was)
                    theirs[key] = stubs_of(key)
            if day and r.stub is None:
                had = theirs.setdefault(key, [])
                film = {'title': f.title, 'year': year, 'tmdb_id': None, 'rewatch': f.rewatch, 'entry': f.link if f.link in work.entries else None}
                r.stub = stubs.put(user, film, day, 'export', had, lambda d: (key, year, d) in work.days, place=work.where.get(f.key),
                                   **{col: getattr(f, col) for col in stubs.WORDS})
            if r.stub and (r.stub.id or r.id):              # (a new one has been told everything already)
                changed.append(r.stub)
            if r.stub:
                kept.append(r)
        for r in kept:                                      # (one they'd moved here themselves onto another day the file has: stubs.put gave each its own)
            its = next((s for s in theirs.get(r.title_key, ()) if s.logged_on == r.watched_on and letterboxd.same_film_as(s.film, r.film)), r.stub)
            if its is not r.stub:
                r.stub = its
                changed.append(its)
        db.session.flush()
        stubs.tell(changed)


def _drop(user_id, ids):
    """These rows go, and a viewing only the file had goes with its row. Not committed."""
    from app import LetterboxdPast, Stub
    of = [i for i, in LetterboxdPast.query.filter(LetterboxdPast.id.in_(ids), LetterboxdPast.stub_id.isnot(None)).with_entities(LetterboxdPast.stub_id)]
    LetterboxdPast.query.filter(LetterboxdPast.id.in_(ids)).delete(synchronize_session=False)
    rows = Stub.query.filter(Stub.user_id == user_id, Stub.id.in_(of)).all()
    stubs.drop([s for s in rows if s.source == 'export' and not s.told])
    stay = [s for s in rows if s.source != 'export' or s.told]
    for s in stay:
        s.source = 'site' if s.source == 'export' else s.source      # they've said where they saw it themselves: that's theirs
    stubs.tell(stay)


def forget(user):
    """All of it at once, when their account is becoming part of one that has an export of its own (accounts.py). Not committed."""
    from app import LetterboxdPast
    ids = [i for i, in LetterboxdPast.query.filter_by(user_id=user.id).with_entities(LetterboxdPast.id)]
    for at in range(0, len(ids), BATCH):
        _drop(user.id, ids[at:at + BATCH])


def take_out(user):
    """"Remove what I brought in": what only the file said goes. A film they said something about here themselves stays, and so
    does everything the club's channel, their feed or a check-in has. Commits, a bit at a time."""
    from app import db, LetterboxdPast
    with _one_at_a_time(), club_news.quietly(user):
        ids, user_id = [i for i, in db.session.query(LetterboxdPast.id).filter_by(user_id=user.id)], user.id
        _in_batches(ids, lambda some: _drop(user_id, some))
        bingo.forget_diary(user_id, past=True)
        user.letterboxd_past_at = None
        db.session.commit()


# ─── Saying so ────────────────────────────────────────────────────────────────

def status(user):
    """{on, imported_at, diary: films with a day, since: the year of the first, films: the rest}"""
    from app import db, LetterboxdPast as P
    dated, first, every = db.session.query(db.func.count(P.watched_on), db.func.min(P.watched_on), db.func.count(P.id)).filter(P.user_id == user.id).one()
    at = user.letterboxd_past_at
    return {'on': bool(every), 'imported_at': at.isoformat() + 'Z' if at and every else None, 'diary': dated,
            'since': first.year if first else None, 'films': every - dated}


NAMES = {'watchlist': 'your watchlist', 'diary': 'your diary', 'reviews': 'your reviews', 'ratings': 'your ratings', 'watched': 'the films you marked as watched',
         'likes': 'your likes'}


def _said(user, export):
    """What came in, what didn't, what it's for and what it earns."""
    import tidbits
    dated = [f for f in export.films if f.day]
    some = [f"{_films_(len(dated))} in your diary since {min(f.day for f in dated).year}"] if dated else []
    some += [f"{_films_(len(export.films) - len(dated), 'more ' if dated else '')} you've seen or rated"] if len(export.films) > len(dated) else []
    some += [f"{_films_(len(export.watchlist)) if not some else format(len(export.watchlist), ',')} on your watchlist"] if export.watchlist else []
    out = [f'{tidbits.start(tidbits.both(some))}.']
    missing = [NAMES[p] for p in PARTS.values() if p not in export.found]
    if missing and len(export.found) > 1:
        out.append(f"Not in the file: {tidbits.both(missing)}.")
    if export.cut:
        out.append(export.cut)
    if not export.films:
        return out
    out.append("It's for your stubs, stats and picks, and it counts in the Monday digest without your name. Only you can see it, and nothing gets posted.")
    club, since = stubs.first_club(user)
    if club:
        out.append(f"Kernels and the leaderboards go back to January 1, {since.year}, the year {club.name} started. Older films don't earn any.")
    return out


def _films_(n, more=''):
    return f"{n:,} {more}film{'' if n == 1 else 's'}"
