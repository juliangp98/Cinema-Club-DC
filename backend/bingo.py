"""Repertory bingo (R10e), off until a club admin turns it on: a 3×3 card a
month, the same for every member, with a free middle. It fills in by itself
from check-ins ("went") during the month — one screening can tick every
square it fits. A first line is worth LINE_KERNELS, the full card
FULL_KERNELS more.

A square goes on the card only if this month's calendar at the club's
theatres makes it possible (at least MIN_CHANCES showings fit), and the card
is kept once made, so it doesn't change as the calendar does. Every card has a
square about you and one about the club, and none has a square that was on
both of the last two.

Home viewing (R15, the club's own switch, off by default): Letterboxd diary
entries from the month (the feed's, or an export's: letterboxd_export.py) fill the squares the film alone decides — its era,
genre, length, language — and "Off your watchlist", once nothing seen in person has.
A line that needs one is worth HOME_LINE_KERNELS, a full card that does
HOME_FULL_KERNELS. Entries that matched a screening count as that screening.

All of it is worked out as it's asked for, so a watch taken back takes its square
along. But a film's genres, year, length, language and director are mostly TMDB's:
asked again every few months, corrected, and gone if it drops the film (tmdb_terms.py).
So just before they change, what each watch of that film fills is written down (keep,
BingoKept), and that's what counts from then on. This month's card can still
gain from the new details; one that's over can't.
"""
import hashlib
import json
import random
import re
from collections import Counter
from datetime import date, datetime, timedelta
from functools import cached_property
from typing import NamedTuple

from sqlalchemy import event, inspect
from sqlalchemy.orm import Session

import places
import share_lines

LINE_KERNELS, FULL_KERNELS = 5, 15
HOME_LINE_KERNELS, HOME_FULL_KERNELS = 3, 10              # when a home-viewing square was needed (R15)
MIN_CHANCES = 2
FREE = 4                                                    # the middle of the 3×3 grid
LINES = ((0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6))
PER_CATEGORY = 2                                            # squares of a kind on a card…
ONE_OF = ('club',)                                          # …but one of these: there are only two, and never the same one a third month running

# key: (label, category, how it's checked)
SQUARES = {
    'film': ('On film', 'format', 'A 35mm, 16mm or 70mm print'),
    'big': ('Big screen', 'format', '70mm, IMAX or Dolby'),
    'pre1960': ('Made before 1960', 'era', 'Released before 1960'),
    'seventies': ("From the '70s or '80s", 'era', 'Released 1970–1989'),
    'new': ('A new release', 'era', 'Released this year or last'),
    'documentary': ('A documentary', 'genre', 'Listed as a documentary'),
    'horror': ('A horror film', 'genre', 'Listed as horror'),
    'comedy': ('A comedy', 'genre', 'Listed as a comedy'),
    'long': ('Over 2½ hours', 'length', 'Runs more than 150 minutes'),
    'subtitled': ('A subtitled film', 'language', "One that isn't in English"),
    'matinee': ('A matinee', 'time', 'Starts before 5 PM'),
    'late': ('A late show', 'time', 'Starts 9:30 PM or later'),
    'event': ('A Q&A or special event', 'event', 'An intro, Q&A, premiere, anniversary…'),
    'new_theatre': ("A theatre you'd never been to", 'you', 'Your first check-in there'),
    'double': ('Two in one day', 'you', 'Two check-ins on the same day'),
    'watchlist': ('Off your watchlist', 'you', 'A film on your watchlist'),
    'director': ("A director's second film", 'you', 'Two films by one director this month'),
    'crew': ('Crew night', 'club', '3+ members checked in'),
    'trailblazer': ('Trailblazer', 'club', 'You said you were going first'),
}
SHOW_SQUARES = [k for k, v in SQUARES.items() if v[1] not in ('you', 'club')]   # decided by the showing alone
FILM_SQUARES = [k for k, v in SQUARES.items() if v[1] in ('era', 'genre', 'length', 'language')]   # by the film alone
HOME_SQUARES = FILM_SQUARES + ['watchlist']                 # what a diary entry can fill (R15)


def month_of(d=None):
    return (d or places.now_in()).strftime('%Y-%m')


def month_bounds(month):
    y, m = map(int, month.split('-'))
    start = datetime(y, m, 1)
    return start, datetime(y + (m == 12), m % 12 + 1, 1)


def _year(m):
    try:
        return int((m.release_year or '')[:4])
    except ValueError:
        return None


def _language(m):
    """What language a showing's film is in (`m`: a Movie, or its title and original_language). Theatres list a dubbed one
    as a film of its own, "Spirited Away (Dubbed)": nobody reads subtitles at that."""
    return None if re.search(r'\bdubbed\b', m.title or '', re.I) else m.original_language


def film_fits(key, year, genres, runtime, language, this_year=None):
    """Does a film (its year, genres text, runtime, language) fit square `key` — for
    the squares the film alone decides (a showing's, or a diary entry's)."""
    import discover
    g = {x.strip() for x in (genres or '').lower().split(',')}
    this_year = this_year or places.today_in().year
    return {
        'pre1960': lambda: bool(year and year < 1960),
        'seventies': lambda: bool(year and 1970 <= year < 1990),
        'new': lambda: bool(year and year >= this_year - 1),
        'documentary': lambda: 'documentary' in g,
        'horror': lambda: 'horror' in g,
        'comedy': lambda: 'comedy' in g,
        'long': lambda: (runtime or 0) > 150,
        'subtitled': lambda: discover.foreign(language),
    }.get(key, lambda: False)()


def show_fits(key, s, this_year=None):
    """Does showing `s` fit square `key` (for the squares the showing decides)?"""
    import discover
    from app import EVENT_WORDS
    if key in FILM_SQUARES:
        return film_fits(key, _year(s.movie), s.movie.genres, s.movie.runtime_minutes, _language(s.movie), this_year)
    return {
        'film': lambda: discover._show_ok(s, None, {'film'}, None),
        'big': lambda: discover._show_ok(s, None, {'big'}, None),
        'matinee': lambda: discover._show_ok(s, None, None, 'matinee'),
        'late': lambda: discover._show_ok(s, None, None, 'late'),
        'event': lambda: any(re.search(p, s.event_label or '', re.I) for p, _ in EVENT_WORDS),
    }.get(key, lambda: False)()


def card_for(group, month=None):
    """The club's card for `month` (this one): made on first ask, then kept."""
    from sqlalchemy.exc import IntegrityError
    from app import db, BingoCard
    month = month or month_of(places.club_now(group))
    card = BingoCard.query.filter_by(group_id=group.id, month=month).first()
    if card:
        return card
    squares = _pick(group, month, random.Random(f'{group.id}:{month}'))
    card = BingoCard(group_id=group.id, month=month, squares_json=json.dumps(squares))
    db.session.add(card)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        card = BingoCard.query.filter_by(group_id=group.id, month=month).first()
    return card


def reshuffle(card):
    """New squares for a card (R14: an admin's "Reshuffle" before it's posted);
    everyone's progress follows the new squares, worked out afresh."""
    from app import db, BingoKept, Group
    group = db.session.get(Group, card.group_id)
    old = json.loads(card.squares_json)
    for _ in range(10):
        picked = _pick(group, card.month, random.Random())
        if picked != old:
            break
    card.squares_json = json.dumps(picked)
    BingoKept.query.filter_by(card_id=card.id).delete()
    db.session.commit()


# ─── What a watch filled stays filled ─────────────────────────────────────────

def _showing(showtime_id):
    return f'showtime:{showtime_id}'


def _diary(guid):
    return f'diary:{guid}'


PAST = 'past-'                                              # what a guid starts with that isn't their feed's, but in an export they brought in (models.LetterboxdPast)


@event.listens_for(Session, 'before_flush')
def _details_change(session, *_):
    """Whoever changes a film's details (TMDB's renewals, the scraper, a script): what they filled is written down first,
    and saved with the change. (Not seen: a change made in SQL or with query.update(). Those call `keep` themselves.)"""
    from app import LetterboxdEntry, Movie
    new = lambda x, *cols: any(inspect(x).attrs[c].history.has_changes() for c in cols)
    ids = lambda model, *cols: [inspect(x).identity[0] for x in session.dirty if isinstance(x, model) and new(x, *cols)]
    films = ids(Movie, 'title', 'genres', 'release_year', 'runtime_minutes', 'original_language', 'director', 'crew_json')
    entries = ids(LetterboxdEntry, 'genres', 'runtime', 'language')
    if films or entries:
        keep(films, entries)


def _by(director, crew_json):
    """Who directed a film, as marks of our own: they tell that another film is by the same person, without TMDB's names."""
    import film_pool
    return {'@' + hashlib.sha256(film_pool.same_title(name).encode()).hexdigest()[:8] for name in film_pool._directors(director, crew_json)}


def keep(films=(), entries=()):
    """Write down what each watch of these films (ids), and each of these diary entries (ids), fills on its month's cards,
    by the details still saved. An entry whose film was never looked up waits for that. The caller commits.
    With "A director's second film" on the card, a watch's row also says which film it was (#<id>, in case two become one) and
    who directed it (_by): whether it fills that one depends on the month's other watches."""
    import check_ins
    import letterboxd
    from app import db, Attendance, BingoCard, BingoKept, Group, GroupMembership, LetterboxdEntry, LetterboxdPast, MemberEdit, Movie, Showtime, Watchlist
    read = db.session.query                                 # columns, not objects: an object has the new details already
    shows = read(Showtime.id, Showtime.movie_id, Showtime.start_time, Movie.title, Movie.genres, Movie.release_year, Movie.runtime_minutes,
                 Movie.original_language, Movie.director, Movie.crew_json).join(Movie, Movie.id == Showtime.movie_id).filter(Showtime.movie_id.in_(films), db.or_(
            Showtime.id.in_(db.select(Attendance.showtime_id).where(Attendance.status == 'went')),
            Showtime.id.in_(db.select(MemberEdit.showtime_id).where(MemberEdit.kind == 'watch')))).all() if films else []
    E = LetterboxdEntry
    logged = read(E.user_id, E.guid, E.watched_on, E.title, E.year, E.tmdb_id, E.genres, E.runtime, E.language).filter(
        E.id.in_(entries), E.showtime_id.is_(None), E.details_at.isnot(None)).all() if entries else []
    P = LetterboxdPast                                      # (what a film they brought in is, only our listings say)
    logged += read(P.user_id, (db.literal(PAST) + db.cast(P.id, db.String)).label('guid'), P.watched_on, P.title, P.year, Movie.tmdb_id, Movie.genres,
                   Movie.runtime_minutes.label('runtime'), Movie.original_language.label('language')).join(Movie, Movie.id == P.movie_id).filter(
        P.movie_id.in_(films), P.stub_id.isnot(None)).all() if films else []
    months = {month_of(s.start_time) for s in shows} | {month_of(e.watched_on) for e in logged}
    fills = []                                              # (card, person, watch, its film, squares)
    for card in BingoCard.query.filter(BingoCard.month.in_(months)) if months else ():
        year, keys = int(card.month[:4]), json.loads(card.squares_json)
        fit = lambda *film: [k for k in keys if film_fits(k, *film, year)]
        members = {uid for (uid,) in read(GroupMembership.user_id).filter_by(group_id=card.group_id)}
        for s in shows:
            if month_of(s.start_time) == card.month:
                squares = fit(_year(s), s.genres, s.runtime_minutes, _language(s))
                if 'director' in keys:
                    squares += [f'#{s.movie_id}', *_by(s.director, s.crew_json)]
                fills += [(card, a.user_id, _showing(s.id), s.movie_id, squares) for a in check_ins.went(members, card.group_id, showtime_id=s.id)]
        for e in logged:
            if month_of(e.watched_on) == card.month and e.user_id in members:
                squares = fit(e.year, e.genres, e.runtime, e.language)
                if 'watchlist' in keys:                      # (it goes by TMDB's id, which goes with a dropped film)
                    wanted = read(Movie.title, Movie.release_year, Movie.tmdb_id).join(Watchlist).filter(Watchlist.user_id == e.user_id)
                    squares += ['watchlist'] * any(letterboxd.same_film(m, {'tmdb_id': e.tmdb_id, 'title': e.title, 'year': e.year}) for m in wanted)
                fills.append((card, e.user_id, _diary(e.guid), None, squares))
    if not fills:
        return
    have = _kept(BingoKept.card_id.in_({card.id for card, *_ in fills}))
    for card, uid, watch, film, squares in fills:
        before, was_over = _has(have, card.id, uid, watch, film)
        over = card.month < month_of(places.club_now(db.session.get(Group, card.group_id)))
        now = before if was_over else before | set(squares), over
        if now != have.get((card.id, uid, watch), (frozenset(), False)):
            db.session.execute(BingoKept.__table__.insert().prefix_with('OR REPLACE').values(
                card_id=card.id, user_id=uid, watch=watch, squares=','.join(sorted(now[0])), over=over))


def forget_diary(user_id, past=False):
    """What their diary's entries filled goes with the entries (letterboxd.drop_diary). `past`: with the ones they'd brought in (letterboxd_export.take_out)."""
    from app import BingoKept
    brought = BingoKept.watch.startswith(_diary(PAST))
    BingoKept.query.filter(BingoKept.user_id == user_id, BingoKept.watch.startswith(_diary('')), brought if past else ~brought).delete(synchronize_session=False)


def _kept(*where):
    """{(card, person, watch): (its squares, was the month over)}, and the same by film, (card, person, the film's id)"""
    from app import db, BingoCard, BingoKept as K, Showtime
    showing = db.and_(K.watch.startswith(_showing('')), Showtime.id == db.cast(db.func.substr(K.watch, len(_showing('')) + 1), db.Integer))
    out = {}
    for card, uid, watch, squares, over, film in db.session.query(K.card_id, K.user_id, K.watch, K.squares, K.over, Showtime.movie_id).join(
            BingoCard, BingoCard.id == K.card_id).outerjoin(Showtime, showing).filter(*where):
        out[card, uid, watch] = frozenset(squares.split(',')) - {''}, over
        if film:
            others, ended = out.get((card, uid, film), (frozenset(), False))
            out[card, uid, film] = others | out[card, uid, watch][0], ended or over
    return out


def _has(kept, card_id, user_id, watch, film):
    """What a watch was written down with. One moved to another showing of its film ("it was the Friday one") keeps what the
    film filled."""
    return kept.get((card_id, user_id, watch)) or kept.get((card_id, user_id, film)) or (frozenset(), False)


def _possible(group, month):
    """The squares somebody can still fill this month: enough showings for it are on the club's calendar, and enough people in the club."""
    import kernels
    from app import Showtime, _group_showtime_query, member_ids
    start, end = month_bounds(month)
    shows = _group_showtime_query(group).filter(Showtime.start_time >= max(start, places.club_now(group)),
                                                Showtime.start_time < end).all()
    films = {s.movie_id: s.movie for s in shows}.values()
    directed = Counter(who for m in films for who in _by(m.director, m.crew_json))
    people = len(member_ids(group.id))
    there = {'director': any(n > 1 for n in directed.values()), 'crew': people >= kernels.CREW_MIN, 'trailblazer': people > 1}
    return [k for k in SQUARES if (sum(1 for s in shows if show_fits(k, s, start.year)) >= MIN_CHANCES if k in SHOW_SQUARES else there.get(k, True))]


def _twice_running(group, month):
    """The squares on both of the club's last two cards."""
    from app import BingoCard
    last = month_of(month_bounds(month)[0] - timedelta(days=1))
    before = month_of(month_bounds(last)[0] - timedelta(days=1))
    cards = [set(json.loads(c.squares_json)) for c in BingoCard.query.filter(BingoCard.group_id == group.id, BingoCard.month.in_((last, before)))]
    return cards[0] & cards[1] if len(cards) == 2 else set()


def _pick(group, month, rng):
    """8 squares this month can fill: one about you and one about the club, then a few from each kind. None a third month
    running. When the calendar's too thin for that, more of a kind, then one a third time, then any."""
    possible, tired = _possible(group, month), _twice_running(group, month)
    pool = rng.sample(possible, len(possible))
    fresh = [k for k in pool if k not in tired]
    kind = lambda k: SQUARES[k][1]
    picked = [k for k in (next((k for k in fresh if kind(k) == about), None) for about in ('you', 'club')) if k]
    for keys, a_few in ((fresh, True), (fresh, False), (pool, False), (rng.sample(SHOW_SQUARES, len(SHOW_SQUARES)), False)):
        for k in keys:
            room = not a_few or sum(kind(p) == kind(k) for p in picked) < (1 if kind(k) in ONE_OF else PER_CATEGORY)
            if len(picked) < 8 and k not in picked and room:
                picked.append(k)
    rng.shuffle(picked)
    return picked


def _grid(card):
    keys = json.loads(card.squares_json)
    return keys[:FREE] + [None] + keys[FREE:]


class Brought(NamedTuple):
    """A film from an export somebody brought in, as an entry of their feed reads here. What kind of film it is, our listings say."""
    id: int
    user_id: int
    title: str
    title_key: str
    year: int | None
    watched_on: date
    link: str | None
    seen_on: date
    logged_on: date
    tmdb_id: int | None
    genres: str | None
    runtime: int | None
    language: str | None

    guid = property(lambda self: f'{PAST}{self.id}')
    film = property(lambda self: {'title': self.title, 'year': self.year, 'tmdb_id': None, 'watched_on': self.seen_on})
    created_at = property(lambda self: datetime.combine(self.watched_on, datetime.max.time().replace(microsecond=0)))      # (that day: the file coming in is no news)


class Reads:
    """What progress() needs to know about a club's members, read once for
    several of them and every card (a leaderboard works out cards × members)."""

    def __init__(self, group_id, user_ids):
        self.group_id, self.user_ids, self._directors = group_id, list(user_ids), {}

    def _by_user(self, rows):
        out = {}
        for r in rows:
            out.setdefault(r.user_id, []).append(r)
        return out

    @cached_property
    def went(self):                                          # in the order they checked in
        import check_ins
        return self._by_user(check_ins.in_order(check_ins.went(self.user_ids, self.group_id, films=True)))

    @cached_property
    def watchlist(self):
        from app import db, Watchlist
        return self._by_user(Watchlist.query.filter(Watchlist.user_id.in_(self.user_ids)).options(db.joinedload(Watchlist.movie)))

    @cached_property
    def diary(self):                                         # entries that matched no screening, earliest first
        import letterboxd
        from app import LetterboxdEntry, User
        entries = LetterboxdEntry.query.join(User, User.id == LetterboxdEntry.user_id).filter(
            LetterboxdEntry.user_id.in_(self.user_ids), letterboxd.counts_in(self.group_id)).order_by(LetterboxdEntry.watched_on, LetterboxdEntry.id).all()
        return self._by_user(sorted([e for e in entries if not e.showtime_id] + self._brought_in(entries), key=lambda e: e.watched_on))

    def _brought_in(self, entries):
        """The same from an export (letterboxd_export.py), since the first card's month, but for what their feed has or a screening of ours was."""
        import stubs
        from app import db, BingoCard, LetterboxdPast as P, Movie, Stub
        first = db.session.query(db.func.min(BingoCard.month)).filter_by(group_id=self.group_id).scalar()
        if not first:
            return []
        rows = [Brought(*r) for r in db.session.query(P.id, P.user_id, P.title, P.title_key, P.year, P.watched_on, P.link, Stub.seen_on, Stub.logged_on,
                                                      Movie.tmdb_id, Movie.genres, Movie.runtime_minutes, Movie.original_language)
                .join(Stub, Stub.id == P.stub_id).outerjoin(Movie, Movie.id == P.movie_id)
                .filter(P.user_id.in_(self.user_ids), P.watched_on >= month_bounds(first)[0].date(), Stub.undone_at.is_(None)).order_by(P.watched_on, P.id)]
        fed = {(e.user_id, stubs.title_key(e.title or ''), e.watched_on) for e in entries} if rows else ()
        rows = [r for r in rows if not {(r.user_id, r.title_key, day) for day in (r.watched_on, r.logged_on)} & fed] if fed else rows
        ours = stubs.screenings_of(rows, self.group_id)
        return [r for r in rows if r.id not in ours]

    @cached_property
    def wanted(self):                                        # {user: {a film's TMDB id, and its title: [the ones on their watchlist]}}
        import letterboxd
        out = {}
        for uid, rows in self.watchlist.items():
            mine = out.setdefault(uid, {})
            for m in (w.movie for w in rows if w.movie):
                for by in (m.tmdb_id, letterboxd.clean_title(m.title)):
                    mine.setdefault(by, []).append(m)
        return out

    @cached_property
    def kept(self):                                          # what was written down before a film's details changed
        from app import BingoCard, BingoKept
        return _kept(BingoCard.group_id == self.group_id, BingoKept.user_id.in_(self.user_ids))

    def fills(self, card, user_id, watch, key, now, film=None):
        """Does a watch fill a square the film decides (or, at home, their watchlist)? `now()`: is it so today?"""
        squares, over = _has(self.kept, card.id, user_id, watch, film)
        return key in squares or ((not over or key == 'watchlist') and now())

    def directed(self, card, user_id, s):
        """(which film a screening was of, who directed it: _by). Two films that turned out to be one stay two for whoever saw both."""
        m = s.movie
        if m.id not in self._directors:
            self._directors[m.id] = _by(m.director, m.crew_json)
        kept, over = _has(self.kept, card.id, user_id, _showing(s.id), m.id)
        return {k for k in kept if k[0] == '#'} or {f'#{m.id}'}, {k for k in kept if k[0] == '@'} | (set() if over else self._directors[m.id])

    @cached_property
    def members(self):
        from app import member_ids
        return member_ids(self.group_id)

    @cached_property
    def crew(self):                                          # {showtime id: members who checked in}
        import check_ins
        return Counter(a.showtime_id for a in check_ins.went(self.members, self.group_id))

    @cached_property
    def going(self):
        import kernels
        return kernels.going_order(self.group_id, self.members)


def progress(card, user_id, home=None, reads=None):
    """Where a member is on a card: {squares: [(key, showtime, when, diary
    entry) or None for the free middle], filled, home, line_at, full_at,
    kernels, worth: {'line', 'full'}} (what each of the two is worth: less if it took a film at home).
    A square is filled by the first check-in (in the order they were made) that fits; then, if the club counts home viewing (`home`, the
    club's switch when not given), by the month's diary entries. Pass `reads`
    when working out more than one."""
    import kernels
    from app import db, Group
    reads = reads or Reads(card.group_id, [user_id])
    start, end = month_bounds(card.month)
    went = reads.went.get(user_id, [])
    rows = [a for a in went if start <= a.showtime.start_time < end]
    grid = _grid(card)
    keys = [k for k in grid if k]
    done = {}
    if rows:
        days = {}
        for a in rows:
            days.setdefault(a.showtime.start_time.date(), []).append(a)
        wanted = {w.movie_id for w in reads.watchlist.get(user_id, [])} if 'watchlist' in keys else set()
        seen_theatres = {a.showtime.theatre_id for a in went if a.showtime.start_time < start}
        so_far = []                                         # (film, who directed it), of the ones before
        for a in rows:
            s = a.showtime
            film, by = reads.directed(card, user_id, s) if 'director' in keys else (None, set())

            def fits(k):
                if k in FILM_SQUARES:
                    return reads.fills(card, user_id, _showing(s.id), k, lambda: show_fits(k, s, start.year), s.movie_id)
                if k in SHOW_SQUARES:
                    return show_fits(k, s, start.year)
                if k == 'new_theatre':
                    return s.theatre_id not in seen_theatres
                if k == 'double':
                    return len(days[s.start_time.date()]) >= 2
                if k == 'watchlist':
                    return s.movie_id in wanted
                if k == 'director':
                    return any(film != other and by & theirs for other, theirs in so_far)
                if k == 'crew':
                    return reads.crew.get(s.id, 0) >= kernels.CREW_MIN
                if k == 'trailblazer':
                    going = reads.going.get(s.id, [])
                    return len(going) >= 2 and going[0] == user_id
                return False
            for k in keys:
                if k not in done and fits(k):
                    done[k] = (s, a.answered_at)
            seen_theatres.add(s.theatre_id)
            so_far.append((film, by))
    if home is None:
        home = bool(getattr(db.session.get(Group, card.group_id), 'bingo_home', False))
    at_home = _home_fill(card, reads, user_id, [k for k in keys if k in HOME_SQUARES and k not in done], start, end) if home else {}
    squares = [None if k is None else (k, *done.get(k, (None, None)), None) if k in done
               else (k, None, *at_home.get(k, (None, None))) for k in grid]
    when = {i: (squares[i][2] if squares[i] and (squares[i][1] or squares[i][3]) else None) for i in range(9)}
    filled = {i for i in range(9) if i == FREE or when[i]}
    homes = {i for i in range(9) if squares[i] and squares[i][3] is not None}

    def finished(cells):
        times = [when[i] for i in cells if i != FREE]
        return max(times) if all(i in filled for i in cells) and times else None
    done_lines = [(t, line) for t, line in ((finished(line), line) for line in LINES) if t]
    line_at = min(t for t, _ in done_lines) if done_lines else None
    full_at = finished(range(9))
    in_person_line = any(not homes & set(line) for _, line in done_lines)
    worth = {'line': (LINE_KERNELS if in_person_line else HOME_LINE_KERNELS) if line_at else 0,
             'full': (HOME_FULL_KERNELS if homes else FULL_KERNELS) if full_at else 0}
    return {'squares': squares, 'filled': len(filled) - 1, 'home': len(homes), 'lines': len(done_lines), 'on_a_line': {i for _, line in done_lines for i in line},
            'line_at': line_at, 'full_at': full_at, 'kernels': sum(worth.values()), 'worth': worth}


def _finishing(p, which):
    """The squares (their places on the card) that finished someone's first line, or the whole card (`p`: progress)."""
    filled, at = lambda i: i == FREE or p['squares'][i][2], p[f'{which}_at']
    done = [line for line in LINES if all(map(filled, line)) and max(p['squares'][i][2] for i in line if i != FREE) == at] if which == 'line' else [range(9)]
    return {i for cells in done for i in cells if i != FREE and p['squares'][i][2] == at}


def last_square(p):
    """The square that finished someone's first line, or None if one film filled more than one there."""
    last = _finishing(p, 'line')
    return p['squares'][last.pop()][0] if len(last) == 1 else None


def just_now(p, which, since, said=()):
    """Whether a line or the whole card is news, however late it came in: one of the films that finished it was seen
    since `since` (the club's clock), or they've only now said they were there themselves (`said`: those screenings).
    A diary that's just been connected and old posts being read are neither, and nothing that came in with an export ever is."""
    last = [p['squares'][i] for i in _finishing(p, which)]
    if any(e and e.guid.startswith(PAST) for _, _, _, e in last):
        return False
    return any(s.start_time >= since or s.id in said if s else e.watched_on >= since.date() for _, s, _, e in last)


def _home_fill(card, reads, user_id, keys, start, end):
    """{key: (when, diary entry)}: the squares the month's diary entries fill
    (R15) — entries that matched no screening, earliest first."""
    import letterboxd
    if not keys:
        return {}
    entries = [e for e in reads.diary.get(user_id, []) if start.date() <= e.watched_on < end.date()]
    wanted = reads.wanted.get(user_id, {}) if 'watchlist' in keys else {}
    on_it = lambda e: any(letterboxd.same_film(m, e.film) for by in (e.tmdb_id, letterboxd.clean_title(e.title)) if by for m in wanted.get(by, ()))
    out = {}
    for e in entries:
        for k in keys:
            if k in out:
                continue
            if reads.fills(card, user_id, _diary(e.guid), k, lambda: on_it(e) if k == 'watchlist'
                           else film_fits(k, e.year, e.genres, e.runtime, e.language, start.year)):
                out[k] = (e.created_at or datetime.combine(e.watched_on, datetime.min.time()), e)      # when we heard
    return out


def kernels_for(user_ids, group_id=None, since=None):
    """{uid: bingo kernels} across the clubs' cards (one club's, or all;
    with `since`, cards from that month on)."""
    from app import BingoCard, GroupMembership
    out = {}
    first = month_of(since) if since else None
    if group_id:
        clubs = {group_id: list(user_ids)}
    else:
        clubs = {}
        for m in GroupMembership.query.filter(GroupMembership.user_id.in_(list(user_ids)), GroupMembership.status == 'active'):
            clubs.setdefault(m.group_id, []).append(m.user_id)
    reads = {gid: Reads(gid, uids) for gid, uids in clubs.items()}
    for card in BingoCard.query.filter(BingoCard.group_id.in_(list(clubs))):
        if first and card.month < first:
            continue
        for uid in clubs[card.group_id]:
            k = progress(card, uid, reads=reads[card.group_id])['kernels']
            if k:
                out[uid] = out.get(uid, 0) + k
    return out


def feed_events(group_id, member_ids, since):
    """('bingo', 'b<month>', when, uid, 'line' | 'full') for the club feed."""
    from app import BingoCard
    since_month = month_of(since)
    ev, reads = [], Reads(group_id, member_ids)
    for card in BingoCard.query.filter(BingoCard.group_id == group_id, BingoCard.month >= since_month):
        for uid in member_ids:
            p = progress(card, uid, reads=reads)
            for kind in ('line', 'full'):
                at = p[f'{kind}_at']
                if at and at >= since and not any(p['squares'][i][3] and p['squares'][i][3].guid.startswith(PAST) for i in _finishing(p, kind)):
                    ev.append(('bingo', f'b{card.month}', at, uid, kind))
    return ev


def squares_of(p, posters=False):
    """A card's nine squares as the site shows them, for one member's
    progress `p`: what each asks for, and the screening — or (R15) the diary
    entry — that filled it, and whether it's on a finished line. `posters`: look up the diary films' too (a screening always has its film's)."""
    import letterboxd
    from app import _screening_item
    squares, pictures = [], letterboxd.posters([cell[3] for cell in p['squares'] if cell and cell[3]]) if posters else {}
    for i, cell in enumerate(p['squares']):
        if cell is None:
            squares.append({'key': 'free', 'label': 'Free', 'hint': 'On the house', 'done': True, 'line': i in p['on_a_line']})
            continue
        key, s, _, entry = cell
        label, _, hint = SQUARES[key]
        squares.append({'key': key, 'label': label, 'hint': hint, 'done': bool(s or entry), 'line': i in p['on_a_line'],
                        'by': _screening_item(s) if s else None,
                        'home': {'title': entry.title, 'watched_on': entry.watched_on.isoformat(), 'link': entry.link,
                                 'poster_url': pictures.get(entry.guid)} if entry else None})
    return squares


def mini(p):
    """A member's card at a glance (7g): {filled, line, full, cells} — the
    nine cells filled or not, for the small cards."""
    return {'filled': p['filled'], 'line': bool(p['line_at']), 'full': bool(p['full_at']),
            'cells': [i == FREE or bool(cell and (cell[1] or cell[3])) for i, cell in enumerate(p['squares'])]}


HISTORY_MONTHS = 6


def club_cards(group, month=None):
    """Everyone's card this month at a glance (7g, the strip on Play): the
    club's active members, most filled first."""
    from app import active_members
    card = card_for(group, month)
    people = active_members(group.id)
    reads = Reads(group.id, [m.user_id for m in people])
    rows = [{'user': m.user.public_dict(), **mini(progress(card, m.user_id, reads=reads))} for m in people]
    rows.sort(key=lambda r: (-r['filled'], r['user']['name'].lower()))
    start, _ = month_bounds(card.month)
    return {'month': card.month, 'month_label': start.strftime('%B'), 'cards': rows}


def member_cards(group, user_id, month=None, own=False):
    """One member's bingo (7g, their page and a tap on the strip): this
    month's card square by square (diary squares with their titles), and
    their last HISTORY_MONTHS cards at a glance. `own`: they're looking at it themselves, so it says which film from their export
    filled a square; for anybody else that one's only filled."""
    from app import BingoCard
    card = card_for(group, month)
    reads = Reads(group.id, [user_id])
    p = progress(card, user_id, reads=reads)
    start, _ = month_bounds(card.month)
    history = []
    for past in (BingoCard.query.filter(BingoCard.group_id == group.id, BingoCard.month < card.month)
                 .order_by(BingoCard.month.desc()).limit(HISTORY_MONTHS)):
        history.append({'month': past.month, 'month_label': month_bounds(past.month)[0].strftime('%b'), **mini(progress(past, user_id, reads=reads))})
    theirs = lambda cell: cell and cell[3] and cell[3].guid.startswith(PAST) and not own
    squares = [{**s, 'home': None} if theirs(cell) else s for s, cell in zip(squares_of(p, posters=True), p['squares'])]
    return {'month': card.month, 'month_label': start.strftime('%B %Y'), 'squares': squares, **mini(p), 'history': history}


def blank(card):
    """A card's nine squares before anybody has filled any."""
    return [{'key': k or 'free', 'label': SQUARES[k][0] if k else 'Free', 'done': not k, 'line': False} for k in _grid(card)]


def for_channel(group, user, p):
    """squares_of(p) as the club's channel gets them: a square says which film filled it if the channel has heard
    they saw that one (they shared it, or it was posted there). The rest are only filled: a check-in is theirs."""
    import club_news
    import stubs
    from app import Stub
    shows = club_news.heard(group, user, [c[1] for c in p['squares'] if c and c[1]])
    entries = [c[3] for c in p['squares'] if c and c[3]]
    logged = {(x.title_key, x.logged_on) for x in stubs.posted_in(Stub.query.filter(
        Stub.user_id == user.id, Stub.undone_at.is_(None), Stub.logged_on.in_({e.watched_on for e in entries})).all(), [group.id])} if entries else set()
    known = lambda cell: cell and (cell[1].id in shows if cell[1] else cell[3] and (stubs.title_key(cell[3].title), cell[3].watched_on) in logged)
    return [s if known(cell) else {**s, 'by': None, 'home': None} for s, cell in zip(squares_of(p, posters=True), p['squares'])]


def score_card(group, user, month=None):
    """How somebody's card stands, for everyone: which squares are filled, and a picture of it (for_channel). None:
    bingo's off, or the club had no card that `month`."""
    import poll_sheets
    from app import BingoCard
    if not group or not group.bingo_enabled:
        return None
    card = BingoCard.query.filter_by(group_id=group.id, month=month).first() if month else card_for(group)
    if not card:
        return None
    mine = progress(card, user.id)
    squares = for_channel(group, user, mine)
    return {'name': user.name, 'month': card.month, 'month_label': month_bounds(card.month)[0].strftime('%B %Y'), 'filled': mine['filled'],
            'line': bool(mine['line_at']), 'full': bool(mine['full_at']), 'sheet': poll_sheets.of_bingo(card.id, user.id, squares, 'g'),
            'squares': [{k: s[k] for k in ('key', 'label', 'done')} for s in squares]}


def view(group, user, month=None):
    """The card as the site and /play (My bingo card) show it: every square (and the
    screening — or, R15, the diary entry — that filled it), your lines, and
    how the club is doing."""
    from app import active_members
    if not group or not group.bingo_enabled:
        return {'enabled': False}
    card = card_for(group, month)
    people = active_members(group.id)
    reads = Reads(group.id, {user.id, *(m.user_id for m in people)})
    mine = progress(card, user.id, reads=reads)
    squares = squares_of(mine, posters=True)
    club = []
    for m in people:
        if m.user_id == user.id:
            continue
        p = progress(card, m.user_id, reads=reads)
        if p['filled']:
            club.append({'user': {'id': m.user.id, 'name': m.user.name}, 'filled': p['filled'],
                         'line': bool(p['line_at']), 'full': bool(p['full_at'])})
    club.sort(key=lambda r: (-r['filled'], r['user']['name']))
    start, _ = month_bounds(card.month)
    return {'enabled': True, 'id': card.id, 'month': card.month, 'month_label': start.strftime('%B %Y'), 'squares': squares,
            'filled': mine['filled'], 'lines': mine['lines'], 'line': bool(mine['line_at']), 'full': bool(mine['full_at']),
            'kernels': mine['kernels'], 'club': club,
            'send': share_lines.bingo(f'{start:%B}', [None if s['key'] == 'free' else bool(s['done']) for s in squares], mine['filled'], bool(mine['line_at']), bool(mine['full_at']))
            if mine['filled'] else None,
            'rules': {'line': LINE_KERNELS, 'full': FULL_KERNELS, 'home': bool(group.bingo_home),
                      'home_line': HOME_LINE_KERNELS, 'home_full': HOME_FULL_KERNELS}}

