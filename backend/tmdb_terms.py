"""TMDB's terms let a site keep what it says about a film for six months, no longer (themoviedb.org/api-terms-of-use,
1.C). One rule for everything we keep of it:

  · A film has one clock, FilmFacts.asked_at: when TMDB last answered about it. That one answer goes to every copy we
    keep (renew): the games' facts, the pool's film, our own film, diary entries, a stub's poster, a poll's.
  · Five months later it's asked again (film_facts.py), the oldest first and a few each time, so films that were first
    looked up in one hour aren't again. People and shows in polls the same way (poll_pictures.renew).
  · If it hasn't answered when the six months are up, all of that goes (forget). So it does when TMDB says, twice and a
    day apart, that it doesn't have the film (film_facts._save). That one is looked for again each week (_find_again).
  · What was fetched before we kept count goes six months after its date too. If it has none, a month from now.
  · What can't be renewed (a finished game, an old draft or alert) loses TMDB's pictures and texts after a month: they
    may have been five months old when it was made. Names, years, answers and scores stay (let_go).

What isn't TMDB's stays as it is: a theatre's own text and poster, OMDb's ratings and genres, and all that a person
wrote or logged. Movie.tmdb_fields says which is which. Where it can't (UNSURE), nothing goes until TMDB has answered.
"""
import json
import math
import time
from datetime import datetime, timedelta

import film_pool

OLD = timedelta(days=150)
GONE = timedelta(days=178)                  # six months are 181 days at the shortest: let_go runs once a day, and may wait for one more
COPIES = GONE - OLD                         # what can't be renewed
A_MONTH = timedelta(days=30)                # what TMDB gets to answer about something that doesn't say when it was fetched
A_DAY = timedelta(days=1)
LOOK = 600                                  # seconds between looks for what's due (film_facts.py)
A_LOOK = 4                                  # films asked again at a look: some 570 a day
OFF_THE_LIST = timedelta(days=30)           # a pool film the weekly list hasn't had for this long
A_FEW = 25                                  # films whose details go in one save (let_go): all of them would hold up the site's own
BREATH = .15                                # seconds between those: a write that waits looks every 0.1
PICTURES = 'https://image.tmdb.org/'

# A film's details only TMDB gives us, and those a theatre may have given instead.
OWN = ('imdb_id', 'backdrop_url', 'tagline', 'vote_average', 'cast_json', 'crew_json', 'trailer_key', 'original_language')
SHARED = ('director', 'release_year', 'runtime_minutes', 'starring', 'description', 'trailer_link', 'poster_url')
UNSURE = {'description', 'release_year', 'runtime_minutes'}
OMDBS = {'film-noir', 'musical', 'biography', 'sport'}          # genres TMDB has no name for (taste.py)

_off = {}                                   # what TMDB failed on while it answered for others: when


def _now():
    from app import _utcnow_naive
    return _utcnow_naive()


def put_off(what):
    """TMDB fails on these: not again until tomorrow, so they hold nothing up."""
    _off.update(dict.fromkeys(what, _now()))


def waiting(what):
    return what in _off and _off[what] > _now() - A_DAY


def undated():
    """Since when we have something that doesn't say: so that it goes a month from now, if TMDB doesn't answer first."""
    return _now() - GONE + A_MONTH


def tell_owner(message):
    """A DM to the site's owner. Caller commits."""
    from app import db, ActivityEvent
    db.session.add(ActivityEvent(kind='owner_note', payload_json=json.dumps({'message': message})))


def turn(asked):
    """Of {what: when TMDB last answered about it}, what to ask about again now: the oldest few of those that are due.
    More of them after a long outage: as many as it takes for each to have its turn before its six months are up."""
    now = _now()
    due = sorted((k for k, at in asked.items() if at < now - OLD and not waiting(k)), key=asked.get)
    looks = lambda k: max(1, (asked[k] + GONE - now).total_seconds() / LOOK - 1)
    return due[:max([A_LOOK, *(math.ceil(n / looks(k)) for n, k in enumerate(due, 1))])]


# ─── Our own films: whose words are these? ────────────────────────────────────

def _director(crew_json):
    return next((c.get('name') for c in film_pool._rows(crew_json) if c.get('job') == 'Director'), None)


def whose(m):
    """Which of a film's SHARED details are TMDB's. For a film from before we kept that: its people, trailer and poster
    show it. Its text, year and length don't, but TMDB's always went first, so they're a theatre's only where TMDB knew
    little (no poster, director or cast of its own)."""
    if m.tmdb_fields is not None:
        return {f for f in m.tmdb_fields.split(',') if f}
    if not m.tmdb_id:
        return set()
    starring = ', '.join(c.get('name') or '' for c in film_pool._rows(m.cast_json)[:4])
    theirs = {f for f, yes in (('director', m.director == _director(m.crew_json)), ('starring', m.starring == starring),
                               ('poster_url', (m.poster_url or '').startswith(PICTURES)),
                               ('trailer_link', m.trailer_key and (m.trailer_link or '').endswith(m.trailer_key))) if yes}
    knew_little = any(getattr(m, f) and f not in theirs for f in ('poster_url', 'director', 'starring'))
    return theirs if knew_little else theirs | UNSURE


def known(m):
    """Those we're sure of. For a film from before we kept that, not its text, year and length: a theatre may have written
    them, and TMDB's next answer settles it (_renew_movie)."""
    return whose(m) - (UNSURE if m.tmdb_fields is None else set())


def note(m, fields):
    m.tmdb_fields = ','.join(f for f in SHARED if f in fields)


def looked_up(m, enriched, before):
    """The scraper just put a lookup's answer on a film; `before`: (known(m), its SHARED details) until then."""
    was, had = before
    told = {f for f in SHARED if enriched.get(f)}
    if told and enriched.get('director') != _director(enriched.get('crew_json')):
        told.discard('director')                             # OMDb's
    note(m, told | {f for f in was if not enriched.get(f) and getattr(m, f) == had[f]})


def found_again(m):
    """TMDB has our film, maybe one it had dropped (forget): then it's the film it was."""
    renumber(m.tmdb_was, m.tmdb_id)
    m.year_until = m.tmdb_was = None


def renumber(was, now):
    """A film has another number at TMDB: the stubs and diary entries that say the old one are of this one. Caller commits."""
    from app import LetterboxdEntry, Stub
    if was and now and was != now:
        for model, col in ((LetterboxdEntry, 'tmdb_id'), (Stub, 'tmdb_id'), (Stub, 'poster_of')):
            model.query.filter_by(**{col: was}).update({col: now}, synchronize_session=False)


def before(m):
    return known(m), {f: getattr(m, f) for f in SHARED}


def _renew_movie(m, d, last):
    """Our film's TMDB details, as it has them now. `last`: the genres it gave the time before (None: we don't know), so
    the others are OMDb's and stay."""
    theirs = whose(m)
    if m.tmdb_fields is None:
        theirs -= {f for f in UNSURE if not d.get(f)}        # a text TMDB doesn't have
        theirs |= {f for f in SHARED if d.get(f) and getattr(m, f) == d[f]}
    nobodys = {f for f in SHARED if getattr(m, f) in (None, '')} | ({'runtime_minutes'} if m.runtime_minutes == 120 else set())
    for f in SHARED:
        if f in theirs or (f in nobodys and (d.get(f) or f == 'runtime_minutes')):      # (a 120 nobody gave isn't its length: Movie.minutes)
            setattr(m, f, d.get(f) or None)
    note(m, {f for f in SHARED if d.get(f) and (f in theirs or f in nobodys)})
    for f in OWN:
        setattr(m, f, d.get(f) or None)
    m.genres = _genres(d.get('genres') or '', m.genres, last)


def _genres(theirs, all_, last):
    split = lambda text: [g for g in (text or '').split(',') if g]
    if last is None:                                         # all of them stay, or (nothing in their place) only OMDb's
        last = '' if theirs is not None else ','.join(g for g in split(all_) if g not in OMDBS)
    return ','.join(dict.fromkeys(split(theirs) + [g for g in split(all_) if g not in split(last)]))


# ─── Every copy of a film ─────────────────────────────────────────────────────

def off_the_list(p):
    """A pool film the weekly list doesn't renew: it dropped off, or was only ever added for a quote."""
    return not p.refreshed_at or p.refreshed_at < _now() - OFF_THE_LIST


def kept():
    """{TMDB's id: since when} for the films we keep something of its about, in the order they matter: ours, the newest
    listed first, the pool's known ones, best known first (with any added for a quote, looked up for a question, or that
    dropped off the weekly list), then those only in someone's diary, stubs or a poll."""
    import poll_pictures
    from app import db, LetterboxdEntry, Movie, PoolFilm, Stub
    out = {}
    ours = db.session.query(Movie.tmdb_id, Movie.details_refreshed_at).filter(Movie.tmdb_id.isnot(None)).order_by(Movie.id.desc())
    pool = db.session.query(PoolFilm.tmdb_id, PoolFilm.refreshed_at, PoolFilm.details_at).filter(db.or_(
        PoolFilm.vote_count >= film_pool.KNOWN, PoolFilm.details_at.isnot(None),
        PoolFilm.refreshed_at.is_(None), PoolFilm.refreshed_at < _now() - OFF_THE_LIST)).order_by(PoolFilm.vote_count.desc())
    diaries = db.session.query(LetterboxdEntry.tmdb_id, LetterboxdEntry.details_at).filter(
        LetterboxdEntry.tmdb_id.isnot(None), LetterboxdEntry.details_at.isnot(None))
    of = db.func.coalesce(Stub.poster_of, Stub.tmdb_id)
    stubs = db.session.query(of, Stub.created_at).filter(of.isnot(None), Stub.poster_url != '')
    for tid, *dates in (*ours, *pool, *diaries, *stubs, *poll_pictures.films()):
        since = min((d for d in dates if d), default=undated())
        out[tid] = min(since, out.get(tid, since))
    return out


def _diaries(tid, movies):
    """The diary entries that took a film's genres, length and language, by its id or (without one) by our film's title and year."""
    import letterboxd
    from app import db, LetterboxdEntry
    has = LetterboxdEntry.query.filter(LetterboxdEntry.details_at.isnot(None))
    out = has.filter(LetterboxdEntry.tmdb_id == tid).all()
    for m in movies:
        year = letterboxd._year(m)
        some = has.filter(LetterboxdEntry.tmdb_id.is_(None), LetterboxdEntry.year.between(year - 1, year + 1)).all() if year else []
        out += [e for e in some if letterboxd.same_film(m, {'tmdb_id': None, 'title': e.title, 'year': e.year})]
    return out


def _stubs(tid):
    from app import db, Stub
    return Stub.query.filter(db.func.coalesce(Stub.poster_of, Stub.tmdb_id) == tid, Stub.poster_url != '')


def renew(tid, d, last=None):
    """TMDB answered about a film (enrich.read_details): every copy but the games' own (film_facts._save) says the same."""
    import poll_pictures
    from app import Movie
    movies = Movie.query.filter_by(tmdb_id=tid).all()
    for m in movies:
        _renew_movie(m, d, last)
    genres, runtime = (movies[0].genres, movies[0].runtime_minutes) if movies else (d.get('genres') or '', d.get('runtime_minutes') or None)
    for e in _diaries(tid, movies):
        e.genres, e.runtime, e.language, e.details_at = genres, runtime, d.get('original_language') or None, _now()
    _stubs(tid).update({'poster_url': d.get('poster_url') or ''}, synchronize_session=False)
    poll_pictures.of_film(tid, d.get('poster_url'))


def forget(tid, last=None, dropped=None):
    """What TMDB said about a film goes, everywhere. Returns the film's title, or None if there wasn't anything.
    `dropped`: TMDB doesn't have it (and when it last did), so our film isn't that one anymore, and it's looked for by its
    title again (film_facts._find_again). Only its year tells it from a later film with that title, so
    that stays until the six months are up (_unclaimed), and without it a title isn't enough (scrapers/sync.py)."""
    import poll_pictures
    from app import db, Movie, PoolFilm
    movies, stub = Movie.query.filter_by(tmdb_id=tid).all(), _stubs(tid).first()
    title, had = next((x.title for x in (*movies, stub) if x), None), bool(stub or (dropped and movies))
    for e in _diaries(tid, movies):
        title, had = title or e.title, bool(had or e.genres or e.runtime or e.language)
        e.genres = e.runtime = e.language = None
    for m in movies:
        theirs, genres = known(m), _genres(None, m.genres, last)
        year = theirs & {'release_year'} if dropped else set()
        go = {*OWN, *theirs} - year
        had = had or genres != (m.genres or '') or any(getattr(m, f) for f in go)
        for f in go:
            setattr(m, f, None)
        m.genres, m.details_refreshed_at = genres, None
        if m.tmdb_fields is not None:
            note(m, year)
        if dropped:
            m.tmdb_id = m.enrich_attempted_at = None
            m.year_until, m.tmdb_was = dropped + GONE, tid
    _stubs(tid).update({'poster_url': None, 'poster_of': None}, synchronize_session=False)      # (stubs.fill_posters asks by title)
    polls, p = poll_pictures.of_film(tid, None), PoolFilm.query.filter_by(tmdb_id=tid).first()
    had = bool(had or polls)
    if p:
        title = title or p.title
        if off_the_list(p):
            had = True
            db.session.delete(p)                             # all it has is TMDB's
        else:                                                # still on this week's list
            had = bool(had or p.director or p.tagline or p.cast_json)
            p.director = p.tagline = p.cast_json = p.details_at = None
    return (title or next(iter(polls), f'film {tid}')) if had else None


# ─── When time's up ───────────────────────────────────────────────────────────

TAGLINE = 'Which film’s tagline was it?'                     # an old question, without the tagline


def _blank(x):
    """A saved game, draft or alert without TMDB's pictures and texts. Its shape stays, for whatever reads it."""
    if isinstance(x, str):
        return None if x.startswith(PICTURES) else x
    if isinstance(x, list):
        return [_blank(i) for i in x]
    if not isinstance(x, dict):
        return x
    out = {k: _blank(v) for k, v in x.items()}
    if x.get('from') == 'tmdb':                              # a review's words (quizzes)
        out['text'] = out['from'] = ''
    if 'path' in x and 'focus' in x:                         # a still
        out.update(path=None, spare=[])
    if x.get('kind') == 'tagline' and 'prompt' in x:
        out['prompt'] = TAGLINE
    return out


def _blank_old():
    """Finished games, drafts and alerts from more than a month ago, and a still or review someone left unanswered.
    Returns how many."""
    from app import db, AwardsList, Challenge, Notification, PollDraft, QuizRound, ScrapeEvent, TriviaQuestion
    old = _now() - COPIES
    went = QuizRound.query.filter(QuizRound.status == 'open', QuizRound.kind.in_(('still', 'reviews')), QuizRound.created_at < old).update(
        {'status': 'done', 'finished_at': _now()}, synchronize_session=False)
    for model, col in ((QuizRound, 'state_json'), (Challenge, 'state_json'), (PollDraft, 'data_json'), (ScrapeEvent, 'payload_json'),
                       (Notification, 'payload_json')):
        text = getattr(model, col)
        rows = model.query.filter(model.created_at < old, db.or_(
            text.contains(PICTURES), text.contains('"from": "tmdb"'), text.contains('"path": "/'),
            db.and_(text.contains('"kind": "tagline"'), ~text.contains(json.dumps(TAGLINE)))))
        for row in rows.all():
            if model is not Challenge or row.status != 'open':
                setattr(row, col, json.dumps(_blank(json.loads(getattr(row, col)))))
                went += 1
    went += TriviaQuestion.query.filter(TriviaQuestion.kind == 'tagline', TriviaQuestion.created_at < old, TriviaQuestion.prompt != TAGLINE).update(
        {'prompt': TAGLINE}, synchronize_session=False)
    for row in AwardsList.query.filter(AwardsList.updated_at < old, AwardsList.data_json.contains(PICTURES)):
        data = json.loads(row.data_json)                     # the nominees stay; their pictures are found again for the next ballot
        for part in data.values():
            if isinstance(part, dict):
                part.pop('ready', None)
        row.data_json = json.dumps(data)
        went += 1
    return went


def _unclaimed(gone):
    """Old details no film's clock covers: a diary entry's or a stub's, from a film we no longer list, and the year of one
    TMDB dropped (forget). Returns how many."""
    import letterboxd
    from app import db, LetterboxdEntry, Movie, Stub
    left = LetterboxdEntry.query.filter(LetterboxdEntry.tmdb_id.is_(None), LetterboxdEntry.details_at < gone, db.or_(
        LetterboxdEntry.genres != '', LetterboxdEntry.runtime.isnot(None), LetterboxdEntry.language.isnot(None))).all()
    others = Movie.query.filter(Movie.tmdb_id.is_(None)).all() if left else []
    left = [e for e in left if not any(letterboxd.same_film(m, {'tmdb_id': None, 'title': e.title, 'year': e.year}) for m in others)]    # (a theatre's or OMDb's)
    for e in left:
        e.genres = e.runtime = e.language = None
    years = Movie.query.filter(Movie.tmdb_id.is_(None), Movie.year_until < _now(), Movie.tmdb_fields == 'release_year').all()
    for m in years:                                          # (one by one: bingo writes down what the year filled first)
        m.release_year, m.tmdb_fields = None, ''
    return len(left) + len(years) + Stub.query.filter(Stub.poster_url.startswith(PICTURES), Stub.poster_of.is_(None), Stub.tmdb_id.is_(None), Stub.created_at < gone).update(
        {'poster_url': None}, synchronize_session=False)     # stubs.fill_posters asks again, and keeps which film it is


def _all_at_once(over):
    """Most films out of time at once: that's a clock that was wrong sooner than six months without an answer. So nothing
    goes until a look a day later says the same, and they're asked about first. Commits."""
    from app import db, BotSetting, FilmFacts
    row, now = db.session.get(BotSetting, 'tmdb_held'), _now()
    since = now - datetime.fromisoformat(row.value) if row else None
    most = over * 2 > FilmFacts.query.count()
    if most and since and A_DAY * .8 < since < A_DAY * 3:
        return False
    if row and not most:
        db.session.delete(row)
    elif most and not (since and timedelta(0) <= since < A_DAY * 3):
        db.session.merge(BotSetting(key='tmdb_held', value=now.isoformat()))
    db.session.commit()
    return most


class NoCopy(Exception):
    """The database couldn't be copied, so nothing may go."""


def _saved(step):
    """Do one piece of the sweep and save it, so that what's done stays done. Before the first that ever takes anything
    there's a copy of the database, once, or nothing goes (NoCopy). What `step` returns: nothing went if that's empty."""
    from app import db, BotSetting
    import backup
    went = step()
    if went and not db.session.get(BotSetting, 'tmdb_first_gone'):
        db.session.rollback()                                # nothing open while the copy is made
        if backup.folder() and not backup.save('before-update'):
            raise NoCopy
        db.session.add(BotSetting(key='tmdb_first_gone', value=_now().isoformat()))
        db.session.commit()
        went = step()
    db.session.commit()
    return went


def _clocks():
    """A film TMDB hasn't answered about yet gets its clock, and one we keep nothing of anymore loses it. Caller commits."""
    from app import db, FilmFacts
    have, clocks = kept(), dict(db.session.query(FilmFacts.tmdb_id, db.and_(FilmFacts.tries == 0, FilmFacts.cast_names == '')))
    for tid in (tid for tid, blank in clocks.items() if blank and tid not in have):
        db.session.delete(db.session.get(FilmFacts, tid))
    db.session.add_all(FilmFacts(tmdb_id=tid, cast_names='', asked_at=since, tries=0) for tid, since in have.items() if tid not in clocks)


def _forget(tids):
    """Those films' time is up. ['Title (number)'] of the ones there was anything of. Caller commits."""
    from app import db, FilmFacts
    films = {}
    for tid in tids:
        row = db.session.get(FilmFacts, tid)
        if row:
            films[tid] = forget(tid, row.genres)
            db.session.delete(row)
            db.session.flush()
            db.session.add(FilmFacts(tmdb_id=tid, cast_names='', asked_at=_now(), tries=0))
    _owe([title for title in films.values() if title])
    return [f'{title} ({tid})' for tid, title in films.items() if title]


def _sweep(gone):
    """What's out of time goes, a few films at a time: the site's own writes get their turn in between, and a stop halfway
    leaves the rest for the next sweep. NoCopy if nothing may."""
    from app import db, FilmFacts
    import poll_pictures
    import poster_colors
    late = [tid for tid, in db.session.query(FilmFacts.tmdb_id).filter(FilmFacts.asked_at < gone).order_by(FilmFacts.asked_at)]
    _clocks()                                                # (those start now: TMDB is asked before any of them goes)
    db.session.commit()
    for at in range(0, len(late), A_FEW):
        if at:
            time.sleep(BREATH)
        went = _saved(lambda: _forget(late[at:at + A_FEW]))
        if went:
            print(f'TMDB: no answer in six months about {went}', flush=True)

    def polls():
        n = poll_pictures.let_go(gone)
        _owe([], n)
        return n
    for step in (polls, lambda: _unclaimed(gone), _blank_old, poster_colors.let_go):
        _saved(step)


def let_go():
    """The end of the rule: whatever wasn't renewed in time goes, and the owner hears which films. Commits."""
    from app import FilmFacts
    import poll_sheets
    gone = _now() - GONE
    if _all_at_once(FilmFacts.query.filter(FilmFacts.asked_at < gone).count()):
        print('TMDB: most films are out of time at once. Nothing goes today: is the clock right?', flush=True)
        return
    try:
        _sweep(gone)
    except NoCopy:
        print("TMDB: the database couldn't be copied, so nothing goes today", flush=True)
        return
    _tell_gone()
    poll_sheets.tidy()


def _owe(titles, pictures=0):
    """The owner is to hear that these went. It's saved with that, so a sweep that stopped halfway is told by the next.
    Finished games' pictures go every day, so not those."""
    from app import db, BotSetting
    if titles or pictures:
        row = db.session.get(BotSetting, 'tmdb_gone')
        was = json.loads(row.value) if row else {'films': 0, 'named': [], 'pictures': 0}
        db.session.merge(BotSetting(key='tmdb_gone', value=json.dumps({
            'films': was['films'] + len(titles), 'named': (was['named'] + titles)[:NAMED], 'pictures': was['pictures'] + pictures})))


NAMED = 10                                                   # films a DM names


def named(titles, n=None):
    n = n or len(titles)
    return ', '.join(titles[:NAMED]) + (f' and {n - NAMED} more' if n > NAMED else '')


def _tell_gone():
    """The owner's DM about a sweep. Commits."""
    from app import db, BotSetting
    row = db.session.get(BotSetting, 'tmdb_gone')
    if not row:
        return
    went = json.loads(row.value)
    films, pictures = went['films'], went['pictures']
    what = [f"film details and posters for {named(went['named'], films)}"] if films else []
    if pictures:
        what.append(f"{pictures} {'picture' if pictures == 1 else 'pictures'} of people and shows in polls")
    tell_owner(f"TMDB hasn't answered in time, so the site removed what it had from there: {', and '.join(what)}. Its terms let us keep that for "
               f"six months. Theatres' own details, screenings and everything members wrote are still there."
               + (" The films get theirs back when TMDB answers." if films else ''))
    db.session.delete(row)
    db.session.commit()
