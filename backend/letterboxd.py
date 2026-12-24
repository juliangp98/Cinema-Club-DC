"""Letterboxd: the diary sync (R10f) and the watchlist import (below).

The diary sync is only for members who connect their diary in
their profile. Letterboxd has no sign-in we can use and blocks profile-page
fetches, but every member's diary is a public RSS feed
(https://letterboxd.com/<username>/rss/): we confirm it exists, allow one
site account per username (a club admin can clear a wrong claim), and read
it every few hours.

A diary entry matches a screening you said you were going to when it's the
same film (TMDB id, or the title tidied of "in 70mm" and the like, plus the
year) watched that day or the day after (late shows logged past midnight).
What happens then is your choice, like the Discord sharing ones:
  ask     the "Did you make it?" prompt for it says your diary has it (default)
  always  you're checked in ("Went") automatically
  never   the diary isn't used for check-ins, or to count films
The other films in it count as watched somewhere else, at home or out (stubs.py).

The feed has someone's last 50 entries as they are now, so each reading also brings what they've
changed since: the rating, the review, whether it was a rewatch, the day. Only that changes here: a new
rating doesn't ask "Did you make it?" again. What the feed says goes before anything else that tells
us about the same film (stubs.tell).
Entries that match nothing are kept so they're not new twice — and (R15)
in clubs that turn it on, the month's entries fill bingo's film squares
("home viewing"), so each recent one gets its film's genres and runtime
(fill_details: from our films, or TMDB by id).
"""
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta

import places
from refused import Refused

FEED = 'https://letterboxd.com/{}/rss/'
NS = {'lb': 'https://letterboxd.com', 'tmdb': 'https://themoviedb.org'}
USER_AGENT = 'Mozilla/5.0 (compatible; CinemaClubDC/1.0; +https://cinemaclubdc.com)'
SYNC_EVERY = timedelta(hours=3)
MATCH_WINDOW = timedelta(days=30)        # only recent diary entries are matched to screenings
DETAILS_WINDOW = timedelta(days=62)      # entries this recent get their film's details (this card and last)
DETAILS_PER_SYNC = 25                    # TMDB lookups per sync, at most
MAX_FEED_BYTES = 3_000_000
CHOICES = ('ask', 'always', 'never')
USERNAME_RE = re.compile(r'^[A-Za-z0-9_]{1,60}$')
READS_PER_HOUR = 12                      # each person's own connecting and "read it now"
SLOW_DOWN = 'Letterboxd was just read a lot of times. Try again in a while.'


def clean_username(raw):
    name = (raw or '').strip().lstrip('@')
    name = re.sub(r'^https?://(www\.)?letterboxd\.com/', '', name).strip('/').split('/')[0]
    return name if USERNAME_RE.match(name) else None


def fetch(username):
    """(diary entries, error). error: 'not_found' | 'unreachable'."""
    import requests
    try:
        r = requests.get(FEED.format(username), headers={'User-Agent': USER_AGENT}, timeout=15)
    except requests.RequestException:
        return None, 'unreachable'
    if r.status_code == 404:
        return None, 'not_found'
    if r.status_code != 200 or len(r.content) > MAX_FEED_BYTES:
        return None, 'unreachable'
    return parse(r.content), None


def parse(xml_bytes):
    """Diary entries (lists and other items are skipped): [{guid, watched_on, title, year, tmdb_id, rating, liked,
    rewatch, link, review, spoilers}]. None is what the feed doesn't say."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return []
    out = []
    for it in root.iter('item'):
        watched = it.findtext('lb:watchedDate', namespaces=NS)
        if not watched:
            continue
        try:
            watched_on = date.fromisoformat(watched.strip())
        except ValueError:
            continue
        rating = it.findtext('lb:memberRating', namespaces=NS)
        tmdb = it.findtext('tmdb:movieId', namespaces=NS)
        year = it.findtext('lb:filmYear', namespaces=NS)
        out.append({
            'guid': (it.findtext('guid') or '').strip()[:80],
            'watched_on': watched_on,
            'title': (it.findtext('lb:filmTitle', namespaces=NS) or '').strip()[:200],
            'year': int(year) if year and year.strip().isdigit() else None,
            'tmdb_id': int(tmdb) if tmdb and tmdb.strip().isdigit() else None,
            'rating': float(rating) if rating and re.fullmatch(r'\d(\.\d)?', rating.strip()) else None,
            'rewatch': _yes(it.findtext('lb:rewatch', namespaces=NS)),
            'liked': _yes(it.findtext('lb:memberLike', namespaces=NS)),
            'link': (it.findtext('link') or '').strip()[:300],
            'review': review_text(it.findtext('description')),
            'spoilers': SPOILERS in (it.findtext('description') or '').lower(),
        })
    return [e for e in out if e['guid'] and e['title']]


def _yes(said):
    return {'yes': True, 'no': False}.get((said or '').strip().lower())


SPOILERS = 'may contain spoilers'


def review_text(html):
    """A diary entry's review in plain words (R15, for quiz clues): no poster,
    no "Watched on…" line; None when there's no review or Letterboxd marks it
    as having spoilers."""
    import html as htmllib
    if not html or SPOILERS in html.lower():
        return None
    text = re.sub(r'<img[^>]*>', ' ', html)
    text = re.sub(r'</p>\s*<p>', '\n', text)
    text = htmllib.unescape(re.sub(r'<[^>]+>', ' ', text))
    lines = [re.sub(r'\s+', ' ', ln).strip() for ln in text.split('\n')]
    lines = [ln for ln in lines if ln and not re.match(r'^Watched on ', ln)]
    return '\n'.join(lines)[:4000] or None


_NOISE = re.compile(r"\b(in\s+)?(70|35|16)\s*mm\b|\b(4k|imax|digital|restoration|restored|director'?s cut|"
                    r"anniversary|double feature)\b|\(\d{4}\)|^.*\bpresents\b", re.I)


def clean_title(title):
    """'NORTH BY NORTHWEST in 70mm' → 'north by northwest', 'VERTIGO (Digital)'
    → 'vertigo', "Schindler’s List" → 'schindlers list' (to match diary and
    watchlist titles): no format notes, no punctuation."""
    import discover
    t = _NOISE.sub(' ', title or '')
    t = re.sub(r'\s+-\s+.*$', '', t)            # "BRAZIL - DIRECTOR'S CUT"
    t = re.sub(r"['’]", '', discover.normalize(t))
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\s]', ' ', t)).strip()


def _year(m):
    try:
        return int((m.release_year or '')[:4])
    except ValueError:
        return None


def same_film(movie, entry):
    if movie.tmdb_id and entry['tmdb_id']:
        return movie.tmdb_id == entry['tmdb_id']
    if clean_title(movie.title) != clean_title(entry['title']):
        return False
    y = _year(movie)
    return not y or not entry['year'] or abs(y - entry['year']) <= 1


def same_film_as(a, b):
    """Two diary films ({title, year, tmdb_id}): the same one?"""
    if a['tmdb_id'] and b['tmdb_id']:
        return a['tmdb_id'] == b['tmdb_id']
    return clean_title(a['title']) == clean_title(b['title']) and (not a['year'] or not b['year'] or abs(a['year'] - b['year']) <= 1)


# ─── Connecting one ───────────────────────────────────────────────────────────
# A member connects their own, on the site or with /profile. A club's admin can
# do it for them (member_edits.py): the same checks, but it counts in that club
# only (User.letterboxd_club_id) until they say it's theirs.

def find(raw, user, reader, limit=None):
    """(username, diary entries) for `user` to connect: a real diary nobody else
    here has. `reader` is who asked (their reads are limited). When that's the person
    themselves, an admin's unanswered guess about someone else doesn't hold it
    (member_edits.someone_elses). Raises Refused."""
    from app import db, User, too_many
    name = clean_username(raw)
    if not name:
        raise Refused('Enter a Letterboxd username (letters, numbers and _), or the link to the profile.')
    held = User.query.filter(User.id != user.id, User.letterboxd_sync.is_(True), db.func.lower(User.letterboxd_username) == name.lower())
    if (held.filter(User.letterboxd_club_id.is_(None)) if reader.id == user.id else held).first():
        raise Refused("That Letterboxd account is already connected to another member. If it's yours, "
                      "ask a club admin to clear it.", 409)
    if too_many('read letterboxd', reader.id, limit or READS_PER_HOUR):
        raise Refused(SLOW_DOWN, 429)
    entries, error = fetch(name)
    if error == 'not_found':
        raise Refused(f'There\'s no Letterboxd member called "{name}".')
    if error:
        raise Refused("Couldn't reach Letterboxd. Try again in a bit.", 502)
    return name, entries


def link(user, name, entries, club_id=None):
    """Connect a diary find() answered with, and read it. Commits."""
    import club_news
    import stubs
    from app import db
    if (user.letterboxd_username or '').lower() != name.lower():
        stubs.forget(user)
        drop_diary(user)
    user.letterboxd_username, user.letterboxd_sync, user.letterboxd_club_id = name, True, club_id
    db.session.commit()
    with club_news.quietly(user):
        sync(user, entries)
        stubs.adopt(user)


def connect(user, raw):
    """A member connects their own diary. What an admin connected before is theirs
    now if it's the same one; otherwise it goes, with what came from it."""
    if user.is_guest:
        raise Refused('Make an account to connect Letterboxd.', 403)
    import member_edits
    name, entries = find(raw, user, user)
    member_edits.someone_elses(name, user)
    if user.letterboxd_club_id and (user.letterboxd_username or '').lower() == name.lower():
        claim(user)
    elif user.letterboxd_club_id:
        unlink(user)
    link(user, name, entries)


def claim(user):
    """"It's mine": what a club's admin connected is the member's own, in every club."""
    import stubs
    from app import Attendance
    stubs.claim(user)
    user.letterboxd_club_id = None
    Attendance.query.filter_by(user_id=user.id, source='lb_admin').update({'source': 'letterboxd'})


def unlink(user):
    """Disconnect it and forget what was read. Check-ins the member made or
    confirmed stay; ones made by a diary an admin connected go. Caller commits."""
    import stubs
    from app import db, Attendance
    stubs.forget(user)
    if user.letterboxd_club_id:
        for a in Attendance.query.filter_by(user_id=user.id, source='lb_admin'):
            if a.prompted_at:
                a.status = a.source = a.answered_at = None        # keep "already asked"
            else:
                db.session.delete(a)
    user.letterboxd_sync, user.letterboxd_ratings = False, False
    user.letterboxd_username = user.letterboxd_club_id = None
    drop_diary(user)


def drop_diary(user):
    """The entries read from someone's diary go, with which bingo squares each filled and what they said about films that stay."""
    import bingo
    import stubs
    from app import LetterboxdEntry, Stub
    days = {day for day, in LetterboxdEntry.query.filter_by(user_id=user.id).with_entities(LetterboxdEntry.watched_on)}
    LetterboxdEntry.query.filter_by(user_id=user.id).delete()
    bingo.forget_diary(user.id)
    stubs.tell(Stub.query.filter(Stub.user_id == user.id, Stub.logged_on.in_(days)).all())


def counts_in(group_id):
    """A condition on User: their diary counts in this club."""
    from app import db, User
    return db.or_(User.letterboxd_club_id.is_(None), User.letterboxd_club_id == group_id)


def that_night(show, day):
    """Whether a film logged for `day` could be this screening: that day's, the night before's (people log it when they get
    home), or one that began after midnight."""
    late = (day - show.start_time.date()).days
    return late in (0, 1) or late == -1 and show.start_time.hour < places.NIGHT_ENDS


def match(user, entry):
    """The screening this diary entry is — one `user` said they were going to, that night — or None."""
    from app import RSVP, Showtime
    day = datetime.combine(entry['watched_on'], datetime.min.time())
    rows = (RSVP.query.join(Showtime, RSVP.showtime_id == Showtime.id)
            .filter(RSVP.user_id == user.id, RSVP.status == 'going', Showtime.start_time >= day - timedelta(days=1),
                    Showtime.start_time < day + timedelta(days=1, hours=places.NIGHT_ENDS), Showtime.start_time <= places.now_in(places.person_city(user)))
            .order_by(Showtime.start_time.desc()))
    if user.letterboxd_club_id:                          # connected by that club's admin: only plans made there
        rows = rows.filter(RSVP.group_id == user.letterboxd_club_id)
    those = sorted((r.showtime for r in rows), key=lambda s: s.start_time.date() != entry['watched_on'])      # (that day's first)
    return next((s for s in those if s.movie and same_film(s.movie, entry)), None)


def fill_details(user, now=None):
    """Genres, runtime and language for `user`'s recent diary entries (home bingo, R15):
    from the film when it's one of ours (same TMDB id, or same title and
    year), else TMDB by id. Entries without either keep None (only the era
    squares, from the diary's year, can use them). Caller commits."""
    import enrich
    from app import LetterboxdEntry, Movie, Stub, _utcnow_naive
    now = now or places.person_now(user)
    todo = (LetterboxdEntry.query.filter(LetterboxdEntry.user_id == user.id, LetterboxdEntry.details_at.is_(None),
                                         LetterboxdEntry.watched_on >= (now - DETAILS_WINDOW).date())
            .order_by(LetterboxdEntry.watched_on.desc()).all())
    looked_up, found, posters = 0, [], {}                              # look up first, write after: nobody waits on TMDB
    for e in todo:
        m = Movie.query.filter_by(tmdb_id=e.tmdb_id).first() if e.tmdb_id else None
        if not m and e.year:                              # no TMDB match: the same title from that year
            m = next((x for x in Movie.query.filter(Movie.release_year.like(f'{e.year}%')) if same_film(x, e.film)), None)
        if m:
            found.append((e, m.genres or '', m.minutes, m.original_language))
        elif e.tmdb_id and looked_up < DETAILS_PER_SYNC:
            looked_up += 1
            d = enrich.tmdb_details(e.tmdb_id)
            if d is None:
                continue                                  # TMDB didn't answer: try again next sync
            found.append((e, d.get('genres') or '', d.get('runtime_minutes'), d.get('original_language')))
            posters[e.tmdb_id] = d.get('poster_url')
        elif e.tmdb_id:
            continue                                      # over this sync's lookups: next time
        else:
            found.append((e, e.genres, e.runtime, e.language))
    for e, genres, runtime, language in found:
        e.genres, e.runtime, e.language, e.details_at = genres, runtime, language, _utcnow_naive()
    for s in Stub.query.filter(Stub.user_id == user.id, Stub.tmdb_id.in_(posters)) if posters else ():
        s.poster_url = s.poster_url or posters[s.tmdb_id]


def posters(entries):
    """{a diary entry's id: its film's poster}: our film's, the one their stub has (stubs.py), or the pool's."""
    import stubs
    from app import PoolFilm, Stub
    if not entries:
        return {}
    ours = stubs.ours(entries)
    of = lambda s: (s.user_id, s.title_key)
    logged = {of(s): s.poster_url for s in Stub.query.filter(Stub.user_id.in_({e.user_id for e in entries}), Stub.title_key.in_(
        {stubs.title_key(e.title) for e in entries})) if s.poster_url}
    pool = {p.tmdb_id: p.poster_url for p in PoolFilm.query.filter(PoolFilm.tmdb_id.in_({e.tmdb_id for e in entries if e.tmdb_id}))}
    return {e.id: (ours[e.id].poster_url if e.id in ours else None) or logged.get((e.user_id, stubs.title_key(e.title))) or pool.get(e.tmdb_id)
            for e in entries}


def sync(user, entries=None, now=None):
    """Read `user`'s diary (or the given entries): act on new matches by their choice, and bring up to date the ones
    we've had (_heard_again). Every film in it counts as one they watched (stubs.py), unless
    they said not to use it. Returns {'new', 'checked_in', 'suggested'} (or {'error'})."""
    import stubs
    from app import db, LetterboxdEntry, _utcnow_naive
    if entries is None:
        entries, error = fetch(user.letterboxd_username)
        if error:
            user.letterboxd_synced_at = _utcnow_naive()
            db.session.commit()
            return {'error': error}
    now = now or places.person_now(user)
    have, heard, fresh = _entries(user), set(), set()
    counts = {'new': 0, 'checked_in': 0, 'suggested': 0}
    choice = user.letterboxd_checkin if user.letterboxd_checkin in CHOICES else 'ask'
    for e in entries:
        row = have.get(_number(e['guid']))
        if row is None:
            row = have[_number(e['guid'])] = LetterboxdEntry(user_id=user.id, status='unmatched', **{
                k: e.get(k) for k in ('guid', 'watched_on', 'title', 'year', 'tmdb_id', *SAYS)})
            db.session.add(row)
            fresh.add(row.guid)
            counts['new'] += 1
            status = _at_screening(user, row, now, choice)
        else:
            status = _heard_again(user, row, e, now, choice)
            if status:
                fresh.add(row.guid)
        heard.add(row.guid)
        if status in counts:
            counts[status] += 1
    db.session.commit()                                       # before TMDB: an open write keeps everyone waiting
    if choice != 'never':
        stubs.from_diary(user, heard, fresh, sure=choice == 'always')
    fill_details(user, now)
    user.letterboxd_synced_at = _utcnow_naive()
    db.session.commit()
    return counts


SAYS = ('rating', 'liked', 'rewatch', 'review', 'spoilers', 'link')      # what an entry can say another time, besides its day


def _number(guid):
    """What stays the same about an entry: 'letterboxd-watch-12' is 'letterboxd-review-12' once they've reviewed it."""
    m = re.fullmatch(r'letterboxd-(?:watch|review)-(\d+)', guid or '')
    return m[1] if m else guid


def _entries(user):
    """{_number: the entry we have}. (One we'd read as two, before and after its review, is one from here on.)"""
    from app import db, LetterboxdEntry
    out = {}
    for row in LetterboxdEntry.query.filter_by(user_id=user.id).order_by(LetterboxdEntry.id).all():
        first = out.setdefault(_number(row.guid), row)
        if first is not row:
            if row.showtime_id and not first.showtime_id:
                first.showtime_id, first.status = row.showtime_id, row.status
            db.session.delete(row)
    return out


def _at_screening(user, row, now, choice):
    """Which screening an entry is, if it's one they were going to, and what comes of that. Returns its status. May commit."""
    import check_ins
    from app import db, set_attendance
    s = match(user, row.film) if row.watched_on >= (now - MATCH_WINDOW).date() else None
    row.showtime_id = s.id if s else None
    row.status = ('unmatched' if not s else 'already' if check_ins.answers([user.id], showtime_id=s.id) else
                  {'always': 'checked_in', 'ask': 'suggested'}.get(choice, 'ignored'))
    if row.status == 'checked_in':
        db.session.flush()
        set_attendance(user, s.id, 'went', 'lb_admin' if user.letterboxd_club_id else 'letterboxd')      # commits
    return row.status


def _heard_again(user, row, e, now, choice):
    """An entry we've had, as the feed has it now (`e`). Only what they've changed changes; its film never does. With another day it's
    the same viewing then (stubs.moved), and maybe another screening: a check-in the diary made goes along, one they made themselves
    stays, and so does "that wasn't at a theatre here". Returns its new status if it's been matched again. May commit."""
    import stubs
    gone = {c for c in SAYS if getattr(row, c) is not None and e.get(c) is None}
    back = (set((row.taken_back or '').split(',')) | gone) - {c for c in SAYS if e.get(c) is not None} - {''}
    row.taken_back, row.tmdb_id = ','.join(sorted(back)) or None, row.tmdb_id or e['tmdb_id']
    for c in SAYS:
        setattr(row, c, e.get(c))
    was, row.watched_on = row.watched_on, e['watched_on']
    if row.watched_on == was:
        return None
    from app import Attendance, db, Showtime, set_attendance
    show = db.session.get(Showtime, row.showtime_id) if row.showtime_id else None
    theirs = show and Attendance.query.filter_by(user_id=user.id, showtime_id=show.id, status='went').first()
    made = theirs if theirs and row.status == 'checked_in' and theirs.source in ('letterboxd', 'lb_admin') else None
    stays = row.status == 'elsewhere' or show and that_night(show, row.watched_on) or theirs and not made
    stubs.moved(user, row, was, leaving=show.id if made and not stays else None)
    if stays:
        return None
    if made:
        set_attendance(user, show.id, None, 'letterboxd')     # commits
    return _at_screening(user, row, now, choice)


def sync_due(now=None):
    """After a scrape run: sync every connected diary that's due."""
    import stubs
    from app import app, db, User, _utcnow_naive, each_due
    done = []

    def read(user):
        if 'error' not in sync(user, now=now):
            done.append(user.id)
        stubs.adopt(user)
    with app.app_context():
        cutoff = _utcnow_naive() - SYNC_EVERY
        each_due(User.query.filter(User.letterboxd_sync.is_(True), User.is_active.is_(True),
                                   db.or_(User.letterboxd_synced_at.is_(None), User.letterboxd_synced_at <= cutoff)), read)
    return len(done)


def suggestions(user, showtime_ids):
    """{showtime_id: {rating, link}} — diary entries waiting on "Did you make it?"."""
    from app import LetterboxdEntry
    if not showtime_ids or not user.letterboxd_sync or user.letterboxd_checkin != 'ask':
        return {}
    rows = LetterboxdEntry.query.filter(LetterboxdEntry.user_id == user.id, LetterboxdEntry.status == 'suggested',
                                        LetterboxdEntry.showtime_id.in_(list(showtime_ids))).all()
    return {r.showtime_id: {'rating': r.rating, 'link': r.link} for r in rows}


def ratings(user_ids, showtime_ids, group_id):
    """{(uid, showtime id): {rating, link}} for members of this club who chose to show their
    Letterboxd ratings with their check-ins."""
    from app import LetterboxdEntry, User
    if not user_ids:
        return {}
    sharing = {u.id for u in User.query.filter(User.id.in_(list(user_ids)), User.letterboxd_sync.is_(True),
                                               User.letterboxd_ratings.is_(True), counts_in(group_id))}
    if not sharing:
        return {}
    rows = LetterboxdEntry.query.filter(LetterboxdEntry.showtime_id.in_(list(showtime_ids)),
                                        LetterboxdEntry.user_id.in_(sharing)).all()
    return {(r.user_id, r.showtime_id): {'rating': r.rating, 'link': r.link} for r in rows if r.rating or r.link}


def status(user):
    """For the profile: connected?, the username, last sync, your choices."""
    return {'username': user.letterboxd_username or '', 'connected': bool(user.letterboxd_sync),
            'synced_at': user.letterboxd_synced_at.isoformat() + 'Z' if user.letterboxd_synced_at else None,
            'checkin': user.letterboxd_checkin if user.letterboxd_checkin in CHOICES else 'ask',
            'set_by': _set_by(user), 'at_theatre': len(theatre_guesses(user)) if user.letterboxd_sync else 0,
            'ratings': bool(user.letterboxd_ratings), 'clues': user.letterboxd_clues is not False,
            'watchlist': watch_status(user)}


def _set_by(user):
    """{club, by} when a club's admin connected it and they haven't said it's theirs."""
    if not user.letterboxd_club_id:
        return None
    from app import db, Group, MemberEdit
    e = (MemberEdit.query.filter_by(user_id=user.id, group_id=user.letterboxd_club_id, kind='letterboxd', undone_at=None)
         .order_by(MemberEdit.id.desc()).first())
    return {'club': db.session.get(Group, user.letterboxd_club_id).name,
            'by': e.actor.own_name if e and e.actor else 'CinemaBot' if e and e.via == 'filmlinkd' else 'A club admin'}


# ─── "Which of these did you see at the theatre?" ─────────────────────────────
# A diary says what and when, not where. The films in it that were playing at one
# of someone's theatres that day are put to them (only them): the ones they saw
# there become check-ins, the rest are left alone. One is ticked for them when only
# one theatre had it that day; a film on at five multiplexes isn't guessed at.

GUESSES = 25                             # at most, newest first (what one Discord menu holds)
LATE = 20                                # a show from this hour on may be in the diary under the next day
USUAL_TIME = 19.5                        # of several times that day, the one ticked


def usual(shows):
    """{theatre id: its likeliest time of these}"""
    off_by = lambda s: abs(s.start_time.hour + s.start_time.minute / 60 - USUAL_TIME)
    return {t: min((s for s in shows if s.theatre_id == t), key=off_by) for t in dict.fromkeys(s.theatre_id for s in shows)}


def _their_theatres(user):
    """The theatres of their clubs (just one club's, if its admin connected it), or of their city."""
    from app import Group, GroupMembership, Theatre
    clubs = Group.query.join(GroupMembership, GroupMembership.group_id == Group.id).filter(
        GroupMembership.user_id == user.id, GroupMembership.status == 'active')
    if user.letterboxd_club_id:
        clubs = clubs.filter(Group.id == user.letterboxd_club_id)
    slugs = set().union(*(places.club_slugs(g) for g in clubs)) or places.theatre_slugs(places.person_city(user))
    return [i for (i,) in Theatre.query.filter(Theatre.slug.in_(slugs)).with_entities(Theatre.id)]


def playing(user, entries, begun=True):
    """For each of these ({title, year, tmdb_id, watched_on}), the screenings of the film
    at one of their theatres that day (after midnight too, or late the night before), soonest first. `begun`:
    only those that have started."""
    from app import db, Movie, Showtime
    if not entries:
        return []
    ids = {e['tmdb_id'] for e in entries if e['tmdb_id']}
    titles = {clean_title(e['title']) for e in entries}    # a film one side has no TMDB id for goes by its title
    films = {m.id: m for m in Movie.query.filter(db.or_(Movie.tmdb_id.in_(ids), Movie.tmdb_id.is_(None)))
             if m.tmdb_id or clean_title(m.title) in titles}
    if any(not e['tmdb_id'] for e in entries):
        years = {str(e['year'] + d) for e in entries if not e['tmdb_id'] and e['year'] for d in (-1, 0, 1)}
        films.update({m.id: m for m in Movie.query.filter(db.func.substr(Movie.release_year, 1, 4).in_(years)) if clean_title(m.title) in titles})
    if not films:
        return [[] for _ in entries]
    days = [e['watched_on'] for e in entries]
    first, last = min(days) - timedelta(days=1), max(days) + timedelta(days=2)
    shows = {}
    for s in (places.started if begun else lambda q: q)(Showtime.query.filter(
            Showtime.movie_id.in_(films), Showtime.theatre_id.in_(_their_theatres(user)), Showtime.is_cancelled.isnot(True),
            Showtime.start_time >= datetime.combine(first, datetime.min.time()),
            Showtime.start_time < datetime.combine(last, datetime.min.time()))).order_by(Showtime.start_time):
        shows.setdefault(s.start_time.date(), []).append(s)
    after = lambda day: [s for s in shows.get(day + timedelta(days=1), []) if s.start_time.hour < places.NIGHT_ENDS]
    return [[s for s in (*shows.get(e['watched_on'], []), *after(e['watched_on'])) if same_film(films[s.movie_id], e)]
            or [s for s in shows.get(e['watched_on'] - timedelta(days=1), []) if s.start_time.hour >= LATE and same_film(films[s.movie_id], e)]
            for e in entries]


def theatre_guesses(user):
    """[{id, title, year, watched_on, rating, poster_url, pick, options: [a screening]}]"""
    import check_ins
    import stubs
    from app import LetterboxdEntry, Stub, _screening_item
    entries = (LetterboxdEntry.query.filter_by(user_id=user.id, status='unmatched')
               .order_by(LetterboxdEntry.watched_on.desc(), LetterboxdEntry.id.desc()).all())
    told = {(s.title_key, s.logged_on) for s in Stub.query.filter_by(user_id=user.id) if s.told or s.undone_at} if entries else ()
    entries = [e for e in entries if (stubs.title_key(e.title), e.watched_on) not in told]      # they've said, on Your stubs
    said = {a.showtime_id: a.status for a in check_ins.answers([user.id])} if entries else {}
    out = []
    for e, those in zip(entries, playing(user, [e.film for e in entries])):
        if not those or any(said.get(s.id) == 'went' for s in those):
            continue                                      # not playing here, or it's in their history already
        those = [s for s in those if s.id not in said]
        if not those:
            continue
        likely = [s.id for s in usual(those).values()]
        out.append({'id': e.id, 'title': those[0].movie.title, 'year': e.year, 'watched_on': e.watched_on.isoformat(),
                    'rating': e.rating, 'poster_url': those[0].movie.poster_url,
                    'pick': likely[0] if len(likely) == 1 else None,
                    # `usual`: each theatre's likeliest time, for a list with no room for all of them (Discord)
                    'options': [{**_screening_item(s), 'usual': s.id in likely} for s in those]})
        if len(out) >= GUESSES:
            break
    return out


def read_answers(data):
    """({entry id: showtime id}, {entry ids asked about}) from {seen: {…}, asked: […]}."""
    from app import _as_int
    data = data if isinstance(data, dict) else {}
    seen = data.get('seen') if isinstance(data.get('seen'), dict) else {}
    asked = data.get('asked') if isinstance(data.get('asked'), list) else []
    return {_as_int(k): _as_int(v) for k, v in seen.items()}, {_as_int(i) for i in asked}


def saw_at_theatre(user, seen, asked):
    """Their answer: `seen` {entry id: showtime id} become check-ins; the rest of
    `asked` (entry ids) weren't at a theatre here, and aren't asked again.
    Returns the screenings added."""
    import stubs
    from app import db, LetterboxdEntry, set_attendance
    added, not_here = [], []
    for g in theatre_guesses(user):
        sid = seen.get(g['id'])
        entry = db.session.get(LetterboxdEntry, g['id'])
        if sid in [o['showtime_id'] for o in g['options']]:
            _, error = set_attendance(user, sid, 'went', 'letterboxd')
            if error:
                continue
            entry.status, entry.showtime_id = 'checked_in', sid
            added.append(next(o for o in g['options'] if o['showtime_id'] == sid))
        elif g['id'] in asked:
            entry.status = 'elsewhere'
            not_here.append(entry)
    stubs.not_here(user, not_here)
    db.session.commit()
    return added


# ─── The watchlist, from Letterboxd's export ──────────────────────────────────
# Letterboxd has no watchlist feed (and its pages sit behind a bot check), so
# members upload the export it gives them (Settings → Import & Export): the
# whole zip, or the watchlist.csv inside. Each import replaces the stored
# list and mirrors it: films from Letterboxd that are gone from the file leave
# the watchlist; films added here never do. A film joins the watchlist once
# it's in our catalog — now, or when a scrape or a TMDB search adds it later
# (match_films) — so a long list costs no lookups up front.

MAX_WATCHLIST = 10_000                   # rows read from one file
MAX_CSV_BYTES = 5_000_000                # the CSV inside a zip, unpacked


def read_export(data):
    """([{title, year, uri, added_on}], error) from the export's bytes — the
    zip or the CSV. error: 'not_export' (not Letterboxd's watchlist) | 'empty'."""
    import csv
    import io
    import zipfile
    if data[:4] == b'PK\x03\x04':
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names = [n for n in z.namelist() if n.rsplit('/', 1)[-1].lower() == 'watchlist.csv']
                if not names:
                    return None, 'not_export'
                info = z.getinfo(min(names, key=lambda n: n.count('/')))    # the top one, not deleted/
                if info.file_size > MAX_CSV_BYTES:
                    return None, 'not_export'
                text = z.read(info).decode('utf-8-sig', 'replace')
        except zipfile.BadZipFile:
            return None, 'not_export'
    else:
        text = data.decode('utf-8-sig', 'replace')
    reader = csv.reader(io.StringIO(text))
    header = [h.strip().lower() for h in next(reader, [])]
    if 'name' not in header or 'letterboxd uri' not in header:
        return None, 'not_export'
    col = {h: i for i, h in enumerate(header)}
    cell = lambda row, h: row[col[h]].strip() if h in col and col[h] < len(row) else ''
    rows, seen = [], set()
    for row in reader:
        title = cell(row, 'name')[:255]
        if not title:
            continue
        year = int(cell(row, 'year')) if cell(row, 'year').isdigit() else None
        key = (clean_title(title), year)
        if not key[0] or key in seen:
            continue
        seen.add(key)
        try:
            added = date.fromisoformat(cell(row, 'date'))
        except ValueError:
            added = None
        rows.append({'title': title, 'year': year, 'uri': cell(row, 'letterboxd uri')[:200], 'added_on': added})
        if len(rows) >= MAX_WATCHLIST:
            break
    return (rows, None) if rows else (None, 'empty')


def watch_match(year, films):
    """Which of `films` (ones with the entry's clean title) the entry is: the
    year must agree within one (re-release dates) — a film whose year we don't
    know isn't guessed at; with no year, only when there's just one."""
    if year:
        hits = [m for m in films if _year(m) and abs(_year(m) - year) <= 1]
        hits.sort(key=lambda m: abs(_year(m) - year))
        return hits[0] if hits else None
    return films[0] if len(films) == 1 else None


def import_watchlist(user, rows):
    """Replace `user`'s imported list with `rows` and mirror their watchlist.
    Returns {films, matched, added, removed}. Commits."""
    from app import db, LetterboxdWatch, Movie, Watchlist, _utcnow_naive
    old = {(w.title_key, w.year): w for w in LetterboxdWatch.query.filter_by(user_id=user.id)}
    index = {}
    for m in Movie.query.all():
        index.setdefault(clean_title(m.title), []).append(m)
    now, keep = _utcnow_naive(), set()
    for r in rows:
        key = (clean_title(r['title']), r['year'])
        lw = old.get(key)
        if lw is None:
            lw = LetterboxdWatch(user_id=user.id, title_key=key[0], year=r['year'])
            db.session.add(lw)
        lw.title, lw.uri, lw.added_on, lw.imported_at = r['title'], r['uri'], r['added_on'], now
        if lw.movie_id is None:
            m = watch_match(r['year'], index.get(key[0], []))
            lw.movie_id = m.id if m else None
        keep.add(key)
    for key, lw in old.items():
        if key not in keep:                                  # gone from Letterboxd
            db.session.delete(lw)
    db.session.flush()
    wanted = {lw.movie_id for lw in LetterboxdWatch.query.filter_by(user_id=user.id)
              if lw.movie_id and not lw.dismissed}
    current = {w.movie_id: w for w in Watchlist.query.filter_by(user_id=user.id)}
    added = removed = 0
    for mid in wanted - set(current):
        # share_discord stays unset: the digest follows your "watchlist" sharing choice (never asks per film)
        db.session.add(Watchlist(user_id=user.id, movie_id=mid, source='letterboxd'))
        added += 1
    for mid, w in current.items():
        if w.source == 'letterboxd' and mid not in wanted:
            db.session.delete(w)
            removed += 1
    user.letterboxd_watch_on, user.letterboxd_watch_imported_at = True, now
    db.session.commit()
    return {'films': len(keep), 'matched': len(wanted), 'added': added, 'removed': removed}


def remove_import(user):
    """Watchlist off: the imported films leave (films added here stay). Commits."""
    from app import db, LetterboxdWatch, Watchlist
    Watchlist.query.filter_by(user_id=user.id, source='letterboxd').delete()
    LetterboxdWatch.query.filter_by(user_id=user.id).delete()
    user.letterboxd_watch_on, user.letterboxd_watch_imported_at = False, None
    db.session.commit()


def match_films(movies):
    """Films just added to the catalog (or newly identified): put them on the
    watchlist of everyone whose imported list has them. Before the caller
    commits — the scraper calls this before that run's alerts, so a film
    booked the day it's matched alerts its watchers."""
    from app import db, LetterboxdWatch, User, Watchlist
    added = 0
    for m in movies:
        key = clean_title(m.title)
        for lw in (LetterboxdWatch.query.join(User, User.id == LetterboxdWatch.user_id)
                   .filter(LetterboxdWatch.title_key == key, LetterboxdWatch.movie_id.is_(None),
                           LetterboxdWatch.dismissed.isnot(True), User.letterboxd_watch_on.is_(True))):
            if watch_match(lw.year, [m]) is None:
                continue
            lw.movie_id = m.id
            if not Watchlist.query.filter_by(user_id=lw.user_id, movie_id=m.id).first():
                db.session.add(Watchlist(user_id=lw.user_id, movie_id=m.id, source='letterboxd'))
                added += 1
    if added:
        db.session.flush()
    return added


def removed_here(user_id, movie_id):
    """A film taken off the watchlist here (the site or Discord): if it's on
    their Letterboxd list, the next import leaves it out."""
    from app import LetterboxdWatch
    LetterboxdWatch.query.filter_by(user_id=user_id, movie_id=movie_id).update({'dismissed': True})


def watch_status(user):
    from app import LetterboxdWatch
    rows = LetterboxdWatch.query.filter_by(user_id=user.id).filter(LetterboxdWatch.dismissed.isnot(True))
    return {'on': bool(user.letterboxd_watch_on),
            'imported_at': user.letterboxd_watch_imported_at.isoformat() + 'Z' if user.letterboxd_watch_imported_at else None,
            'films': rows.count(), 'matched': rows.filter(LetterboxdWatch.movie_id.isnot(None)).count(),
            'alerts': user.letterboxd_watch_alerts}
