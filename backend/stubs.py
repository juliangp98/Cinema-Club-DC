"""Every film a member watched, wherever that was: at one of our screenings, at a
theatre we don't list, or at home.

Where they come from:
  post        Filmlinkd's posts in the club's Discord channel (filmlinkd.py): it says when
              someone logs a film on Letterboxd, and the bot answers with reactions
  letterboxd  the diaries members connect (letterboxd.sync), whether or not it was posted. For
              somebody who has, this comes first: what their own feed says about a film is what it
              says here, and everything else fills in what it doesn't (`tell`)
  message     what people type in the channel themselves: "saw Vertigo at AFI" (typed.py)
  photo       their photo of the ticket, the marquee or anything else that shows it (photos.py).
              It counts whenever the film is: one still to come becomes a check-in once it starts
  tap         🎟️ on someone else's post: "I was there too"
  export      the whole diary, from the file Letterboxd gives its members (letterboxd_export.py). Theirs alone:
              it's counted, and nobody else ever sees it. The club's boards don't go back further than
              the club does for these (`counts_from`)

One viewing counts once, whichever of these hears of it first (`put`); one whose day they change
in their diary is the same one on another day (`moved`). If they're down as having gone to one of our screenings of that
film that day, the check-in is what counts (check_ins.py) and the stub stands aside. That's
worked out every time it's read (`screenings_of`), so it stays true whoever changes what.

Whose it is: the member with that Letterboxd connected. If nobody has it, the one member
whose name it has gets it (member_edits.from_posts), else it's kept until someone connects it
(`adopt`) and the club's admins see the name (`strangers`).

Older posts are read too, once, and any missed while the bot was off (`look_back`): they
count the same, kernels included, and nothing is posted, reacted to or sent about them.

What people type and post photos of counts only where the club has that on (Club settings →
Discord server: Group.count_posts). What they posted before that is read too, just as silently, newest
first and a bit each day (`read_older`).

Where it was, best answer first: they said so themselves (a tap, the form, or in the message
or photo they posted); a screening they were Going or
Maybe to; a theatre their review names, if it was on there that day; at home, if it wasn't on
at any of their theatres that day. Otherwise nobody knows, and the bot asks (🎟️ or 🏠) with
two reactions only the person who watched it can answer.
"""
import json
import re
from datetime import date, datetime, time, timedelta
from types import SimpleNamespace
from typing import NamedTuple

import check_ins
import club_news
import letterboxd
import places
import typed
from once import once
from refused import Refused

SAME_FILM = timedelta(days=60)            # a post with no date is about the last time they watched it, this recently
FORMATS = ('70mm', '35mm', '16mm', '3D')  # what a stub's `format` can be
TYPED_A_DAY = 10                          # films one person can have counted from what they type and photograph, in a day
ON_THE_WAY = timedelta(hours=3)           # of several films on a marquee, theirs is the one that starts this soon…
JUST_BEEN = timedelta(hours=5)            # …or started this recently
AN_HOUR_IN = timedelta(hours=1)           # nobody's seen one yet that began later than this ago
AHEAD = timedelta(days=92)                # a ticket can be for a film this far off
SHOWN = 200                               # of someone's films, in a list
TMDB_IS_DOWN = 3                          # films in a row it doesn't answer about: the rest wait for the next time
OLDER = ('typed', 'photos')               # what people posted themselves before the bot counted it (read_older)
STILL_THAT_ONE = timedelta(days=7)        # "saw Heat", with no day: the time they saw it this recently
MIDNIGHT = time(23, 0)
WHERE = ('home', 'theatre')
THEIR_POSTS = ('message', 'photo')        # what they posted in the channel themselves: gone when they delete it
DIARY = ('post', 'letterboxd', 'export')  # sources that say what their diary says
WHY = ('post', *THEIR_POSTS, 'site', 'letterboxd', 'export', 'tap')      # of two reasons for a film to be here, the one that's kept
WORDS = ('rating', 'liked', 'rewatch', 'review', 'link')      # what someone says about a film on Letterboxd
ENTRY = re.compile(r'^https://boxd\.it/\w+$')                  # the short link to one entry in a diary, that no other has
OFF = 'A club admin took this one off your stubs. Ask them if that\'s wrong.'


# ─── Reading them ─────────────────────────────────────────────────────────────

def day_of(stub):
    """The day a film counts from: when they saw it, or (a ticket photographed before the film) when it was posted."""
    return min(stub.seen_on, places.from_utc(stub.created_at, None).date()) if stub.source == 'photo' else stub.seen_on


def counts_from(group_id):
    """The first day a club counts the films somebody brings in with their Letterboxd export: January 1 of the year it began.
    Ten years of diary would bury everybody who hasn't brought theirs. An older one earns nothing and isn't on
    the boards or the cards, "all time" included; it's in its owner's own list, stats and picks, and in what the digest counts.
    (Older films that came any other way count as they always have.)"""
    from app import db, Group
    return once(('counts from', group_id), lambda: date((db.session.query(Group.created_at).filter_by(id=group_id).scalar() or places.server_now()).year, 1, 1))


def counts_from_for(user_ids):
    """{person: the same, by the first of their clubs that did (nobody's in none: today)}."""
    from app import GroupMembership
    out = dict.fromkeys(user_ids, places.server_now().date())
    for m in GroupMembership.query.filter(GroupMembership.user_id.in_(list(out)), GroupMembership.status == 'active') if out else ():
        out[m.user_id] = min(out[m.user_id], counts_from(m.group_id))
    return out


def seen(user_ids, group_id=None, since=None, until=None, at=(), with_off=False, old=False, movie=None):
    """The films these people watched anywhere but at a screening they're down for, as this
    club counts them (without one: all of theirs), oldest first. `since`, `until`: by the
    day they watched it. `at`: more (person, screening id)s they count as having been at (a
    plan nobody took back). `with_off`: the ones an admin took off too, for a list that says so.
    `old`: from before the club counts (counts_from), too: only for what the person themselves sees. `movie`: only
    this film of ours."""
    from app import Stub
    if not user_ids:
        return []
    if since and not movie:                                 # (a few days over: which of two is the screening depends on both)
        rows = _counted(user_ids, group_id, old).filter(Stub.seen_on >= since.date() - timedelta(days=3)).order_by(Stub.seen_on, Stub.id).all()
    else:
        rows = all_of(user_ids, group_id, old, movie)
    if rows:
        off, ours = set() if with_off else taken_off(rows, group_id), screenings_of(rows, group_id, at)
        rows = [s for s in rows if s.id not in off and s.id not in ours]
    return [s for s in rows if (not since or day_of(s) >= since.date()) and (not until or day_of(s) <= until.date())]


def all_of(user_ids, group_id=None, old=False, movie=None):
    """Those stubs (`movie`: only of that film), check-ins or not, in order: read once a request, since most pages about a club
    need them more than once."""
    from app import db, Stub

    def read():
        q = _counted(user_ids, group_id, old)
        if movie:
            q = q.filter(db.or_(Stub.title_key == title_key(movie.title), db.and_(Stub.tmdb_id.isnot(None), Stub.tmdb_id == movie.tmdb_id)))
        return q.order_by(Stub.seen_on, Stub.id).all()
    return once(('stubs', frozenset(user_ids), group_id, old, movie and movie.id), read)


def _counted(user_ids, group_id=None, old=False):
    """The query for `seen`'s: the ones they haven't taken off that this club counts, by the rule for an export (counts_from)."""
    from app import db, Stub
    whose = Stub.user_id.in_(list(user_ids))
    q = Stub.query.filter(whose, Stub.undone_at.is_(None))
    if group_id:
        q = q.filter(db.or_(Stub.club_id.is_(None), Stub.club_id == group_id))
    if old:
        return q
    since = {uid: counts_from(group_id) for uid in user_ids} if group_id else counts_from_for(user_ids)
    by_day = {}
    for uid, day in since.items():
        by_day.setdefault(day, []).append(uid)
    rest = [s for s in WHY if s != 'export']                # (in these words, so that the index does it: the others are thousands)
    return q.filter(db.or_(db.and_(whose, Stub.source.in_(rest)), *(
        db.and_(Stub.user_id.in_(uids), Stub.source == 'export', Stub.seen_on >= day) for day, uids in by_day.items())))


def screenings_of(stubs, group_id=None, at=()):
    """{stub id: the screening it was}: one of ours, of that film, that day (or the night
    before: people log it when they get home; or, if it began after midnight, the evening
    before), that they're down as having gone to. One an admin says they weren't at is still that screening."""
    from app import db, MemberEdit, Showtime
    if not stubs:
        return {}
    went = {(a.user_id, a.showtime_id) for a in check_ins.answers({s.user_id for s in stubs}, group_id)
            if a.status == 'went' or isinstance(a, MemberEdit)} | set(at)
    if not went:
        return {}
    shows = {s.id: s for s in Showtime.query.options(db.joinedload(Showtime.movie)).filter(Showtime.id.in_({sid for _, sid in went}))}
    theirs, out, used = {}, {}, set()
    for s in stubs:
        theirs.setdefault((s.user_id, s.seen_on), []).append(s)
    pairs = sorted(((uid, shows[sid]) for uid, sid in went if sid in shows), key=lambda p: (p[1].start_time, p[1].id))
    for late in (0, -1, 1):                                # the same day first, then either side of midnight
        for uid, show in pairs:
            if late < 0 and show.start_time.hour >= places.NIGHT_ENDS:
                continue
            it = None if (uid, show.id) in used else next((s for s in theirs.get((uid, show.start_time.date() + timedelta(days=late)), [])
                       if s.id not in out and show.movie and letterboxd.same_film(show.movie, s.film)), None)
            if it:
                out[it.id] = show
                used.add((uid, show.id))
    return out


def taken_off(stubs, group_id=None):
    """The ids of the ones a club's admin took off (without a club: every club they're in)."""
    edits = _edits(stubs, group_id)
    clubs = {} if group_id or not edits else check_ins._how_many_clubs({e.user_id for e in edits})
    by = {}
    for e in edits:
        by.setdefault((e.stub_id, e.user_id), set()).add(e.group_id)
    return {sid for (sid, uid), gids in by.items() if group_id or len(gids) >= clubs.get(uid, 1)}


def _edits(stubs, group_id=None):
    """An admin's "that doesn't count" about these, the ones that stand."""
    from app import MemberEdit
    q = MemberEdit.query.filter(MemberEdit.kind == 'watch_off', MemberEdit.undone_at.is_(None), MemberEdit.stub_id.in_([s.id for s in stubs]))
    return (q.filter(MemberEdit.group_id == group_id) if group_id else q).all()


def posted_in(stubs, group_ids):
    """Of these, the ones a club knows about: posted in its channel, or a tap there. The rest
    of someone's diary is counted, but only they see it listed (their club's admins see the
    film, not what they wrote about it)."""
    from app import StubPost
    clubs = list(group_ids or [])
    said = {p.stub_id for p in StubPost.query.filter(StubPost.group_id.in_(clubs), StubPost.stub_id.in_([s.id for s in stubs]))}
    return [s for s in stubs if s.id in said or s.tap_club_id in clubs]


def history(user, own, group_ids=None, at=(), admin=False):
    """Someone's films for Your stubs and their page, newest first (the screenings are
    app.history_items; `at`: the ones it lists)."""
    rows, off, mine = {}, set(), own and not admin
    since = _lately_logged(user) if mine else None
    for gid in ([None] if mine or not group_ids else group_ids):
        those = seen([user.id], gid, since=since, at={(user.id, sid) for sid in at}, with_off=own or admin, old=mine)
        those = [s for s in those if s.source != 'export'] if admin else those      # (not even an admin: we said only they'd see it)
        off |= taken_off(those, gid) if own or admin else set()
        rows.update({s.id: s for s in those})
    rows = list(rows.values()) if own or admin else posted_in(list(rows.values()), group_ids)
    rows = sorted(rows, key=lambda s: (s.seen_on, s.id), reverse=True)[:SHOWN]
    films, words = ours(rows), None if own and not admin else as_posted(rows, group_ids)
    return [{**item(s, films, words), **({'taken_off': True} if s.id in off else {})} for s in rows]


def _lately_logged(user):
    """The day of the oldest of theirs a list has room for (None: it has them all), so that the rest aren't read."""
    from app import db, Stub
    at = db.session.query(Stub.seen_on).filter(Stub.user_id == user.id, Stub.undone_at.is_(None)).order_by(Stub.seen_on.desc()).offset(SHOWN * 2).limit(1).scalar()
    return at and datetime.combine(at, time.min)


def item(s, films=None, words=None):
    """One in a list. `films`: ours(…), when there are many. `words`: as_posted(…), for anybody but its owner."""
    t, m = s.theatre, (ours([s]) if films is None else films).get(s.id)
    return {**(said(s) if words is None else words.get(s.id, NOT_SAID)), 'poster_url': (m and m.poster_url) or s.poster_url, 'movie_id': m.id if m else None,
            'stub_id': s.id, 'title': s.title, 'year': s.year, 'seen_on': s.seen_on.isoformat(), 'place': s.place,
            'theatre': (t.short_name or t.name) if t else s.theatre_name, 'theatre_slug': t.slug if t else None,
            'theatre_color': t.color if t else None, 'format_label': s.format}


def said(s):
    """What they wrote about it on Letterboxd (a stub, or anything with its WORDS)."""
    return {'rating': s.rating, 'liked': bool(s.liked), 'rewatch': bool(s.rewatch), 'review': (s.review or '')[:400], 'link': s.link}


NOT_SAID = {'rating': None, 'liked': False, 'rewatch': False, 'review': '', 'link': None}


def as_posted(rows, group_ids):
    """{stub id: `said`} as these clubs' channels had it, for the ones Filmlinkd posted there: what anybody else is
    shown. What only the person's own diary says, or says since, is for them."""
    from app import StubPost
    clubs, by_id, posts = list(group_ids or []), {s.id: s for s in rows}, {}
    for p in StubPost.query.filter(StubPost.group_id.in_(clubs), StubPost.stub_id.in_(by_id), StubPost.username.isnot(None)) if rows and clubs else ():
        posts.setdefault(p.stub_id, []).append(p)
    return {i: said(SimpleNamespace(**_words([], ps, by_id[i]))) for i, ps in posts.items()}


# What they wrote, from everything that says it. Each source is a dict with some of WORDS (None: it doesn't say), and
# `spoilers`: there's a review, and it isn't for here.

def tell(rows):
    """Put together again what these stubs say of what their people wrote: their own feed's word first, then the latest
    of the rest that has one, Filmlinkd's posts and the export they brought in. Whatever changes one of those calls this,
    so the order they came in doesn't matter. Not committed."""
    from app import db, LetterboxdEntry, LetterboxdPast, StubPost, User
    if not rows:
        return
    fed, posts, past = {}, {}, {}
    for e in LetterboxdEntry.query.filter(LetterboxdEntry.user_id.in_({s.user_id for s in rows}),
                                          LetterboxdEntry.watched_on.in_({s.logged_on for s in rows} - {None})).order_by(LetterboxdEntry.id):
        fed.setdefault((e.user_id, title_key(e.title), e.watched_on), []).append(e)
    for p in StubPost.query.filter(StubPost.stub_id.in_([s.id for s in rows]), StubPost.username.isnot(None)):
        posts.setdefault(p.stub_id, []).append(p)
    for r in LetterboxdPast.query.filter(LetterboxdPast.stub_id.in_([s.id for s in rows])):
        past.setdefault(r.stub_id, []).append(r)
    came = dict(db.session.query(User.id, User.letterboxd_past_at).filter(User.id.in_({s.user_id for s in rows}))) if past else {}
    for s in rows:
        for col, value in _words(its_own(s, fed.get((s.user_id, s.title_key, s.logged_on), [])), posts.get(s.id, []), s, past.get(s.id, ()), came.get(s.user_id)).items():
            setattr(s, col, value)


def _words(feed, posts, was, past=(), came=None):
    """{each of WORDS: what's said}. `feed`: their diary's entries for it, `posts`: Filmlinkd's about it, `past`: their export's, which
    `came` then. (`was`: the stub, for what a post said before what it said was kept.)"""
    all_of = lambda x: {c: getattr(x, c) for c in WORDS}
    diary = [{**all_of(e), 'spoilers': e.spoilers} for e in reversed(feed)]
    others = [(p.created_at, p.id, json.loads(p.read_json) if p.read_json else all_of(was)) for p in posts] + [(came or datetime.min, r.id, all_of(r)) for r in past]
    others = [x for *_, x in sorted(others, key=lambda o: o[:2], reverse=True)]
    back, out = {c for e in feed for c in (e.taken_back or '').split(',')}, {}
    for col in WORDS:
        theirs, rest = ([v for x in xs if (v := _word(x, col)) is not None] for xs in (diary, others))
        value = theirs[0] if theirs else rest[0] if rest and col not in back else None
        if col == 'review' and value and not theirs:         # (Filmlinkd cuts a long one short)
            value = max((r for r in rest if r.startswith(value.rstrip('.…')[:200])), key=len)
        out[col] = None if value == '' else value
    return out


def _word(x, col):
    """What a source says of one of WORDS: None if it doesn't, '' if it's a review nobody's to see."""
    if col == 'review' and x.get('spoilers'):
        return ''
    return (x.get(col) or None) if col in ('review', 'link', 'rating') else x.get(col)


def ours(stubs, of=lambda s: s.id):
    """{stub id: the film in our listings}, for the ones that are. (`of`: what to call each by instead.)"""
    from app import db, Movie
    ids, years = {s.tmdb_id for s in stubs if s.tmdb_id}, {str(s.year) for s in stubs if s.year and not s.tmdb_id}
    movies = Movie.query.filter(db.or_(Movie.tmdb_id.in_(ids), db.func.substr(Movie.release_year, 1, 4).in_(years))).all() if ids or years else []
    by_id, by_title = {}, {}                                  # (compared with those two could be the same as, not with every film)
    for n, m in enumerate(movies):
        by_title.setdefault(letterboxd.clean_title(m.title), []).append((n, m))
        if m.tmdb_id:
            by_id.setdefault(m.tmdb_id, []).append((n, m))
    out = {}
    found = {}                                               # (somebody's whole diary has the same films again and again)
    for s in stubs:
        which = s.title, s.year, s.tmdb_id
        if which not in found:
            film = s.film
            could_be = by_id.get(s.tmdb_id, []) + by_title.get(letterboxd.clean_title(s.title), [])
            found[which] = min((n for n, m in could_be if letterboxd.same_film(m, film)), default=None)
        if found[which] is not None:
            out[of(s)] = movies[found[which]]
    return out


def fill_posters(limit=150):
    """TMDB's posters for films we don't list, or list without one, newest first (Filmlinkd's posts give a title
    and a year, no id). The year is Letterboxd's, when a film was first shown anywhere, and TMDB's can be the one after: Casablanca
    is from 1942 and from 1943. '' is one TMDB hasn't got, and isn't asked about again. Which film it's of
    is kept, so it's renewed with the rest (tmdb_terms.py). Returns how many were found. Commits."""
    import enrich
    from app import Stub, db
    wanted = db.or_(Stub.poster_url.is_(None), db.and_(Stub.poster_url != '', Stub.poster_of.is_(None), Stub.tmdb_id.is_(None)))
    # Of what somebody brought in with their export, only as many as a list of theirs shows: ten years of films is months of asking.
    row = db.func.row_number().over(partition_by=Stub.user_id, order_by=(Stub.seen_on.desc(), Stub.id.desc()))
    newest = db.session.query(Stub.id, row.label('n')).filter(Stub.user_id.in_(db.session.query(Stub.user_id).filter(Stub.source == 'export').distinct())).subquery()
    listed = db.session.query(newest.c.id).filter(newest.c.n <= SHOWN)
    todo = Stub.query.filter(wanted, Stub.undone_at.is_(None), db.or_(Stub.source != 'export', Stub.id.in_(listed))).order_by(Stub.id.desc()).all()
    known, films = ours(todo), {}
    for s in todo:
        if s.id not in known or not known[s.id].poster_url:
            films.setdefault((s.title, s.year), []).append(s.id)
    films = dict(list(films.items())[:limit])
    db.session.commit()                                       # nothing open while TMDB is asked
    found, silent = {}, 0
    for film in films:
        try:
            found[film], silent = enrich.tmdb_title(film[0], [film[1], film[1] + 1, film[1] - 1] if film[1] else None, sure=True) or {}, 0
        except ConnectionError:                               # asked again next time
            silent += 1
            if silent == TMDB_IS_DOWN:
                break
    for film, f in found.items():
        url, of = f.get('poster_url'), f.get('tmdb_id')
        Stub.query.filter(Stub.id.in_(films[film]), wanted if url or of else Stub.poster_url.is_(None)).update(
            {'poster_url': url or '', 'poster_of': of}, synchronize_session=False)
    db.session.commit()
    return sum(1 for f in found.values() if f.get('poster_url'))


def fill_posters_soon():
    """The same in the background, for a film just posted: the answer (a reaction) doesn't wait."""
    import enrich
    import threading
    from app import app

    def run():
        try:
            with app.app_context():
                fill_posters(limit=5)
        except Exception as e:
            print(f'stubs: posters failed: {e}')
    if enrich._tmdb_token():
        threading.Thread(target=run, name='stub-posters', daemon=True).start()


def said_of_screenings(user_ids, showtime_ids, group_id=None):
    """{(person, screening id): what they wrote about it} for check-ins. In a club: only
    what was posted in its channel (everyone there has seen it)."""
    from app import Showtime, Stub
    days = {at.date() + timedelta(days=n) for at, in Showtime.query.filter(Showtime.id.in_(list(showtime_ids))).with_entities(Showtime.start_time) for n in range(-2, 3)}
    rows = Stub.query.filter(Stub.user_id.in_(list(user_ids)), Stub.seen_on.in_(days), Stub.undone_at.is_(None), Stub.source != 'tap').all() if days else []
    rows = posted_in(rows, [group_id]) if group_id and rows else rows
    at = screenings_of(rows, group_id)
    rows = [s for s in rows if s.id in at and at[s.id].id in showtime_ids]
    words = as_posted(rows, [group_id]) if group_id else {s.id: said(s) for s in rows}
    return {(s.user_id, at[s.id].id): words[s.id] for s in rows if s.id in words}


def feed_events(group_id, since):
    """The site's feed: what each person logged in a day, one card, when Filmlinkd posted it
    in this club's channel. (At a screening of ours: on that screening's card, by the
    check-in.) The same film posted again after an edit is the first one's."""
    from app import db, StubPost
    rows = (StubPost.query.options(db.joinedload(StubPost.stub)).filter(
        StubPost.group_id == group_id, StubPost.created_at >= since, StubPost.stub_id.isnot(None)).order_by(StubPost.created_at).all())
    first = {}
    for p in rows:
        first.setdefault(p.stub_id, p)
    rows = [p for p in rows if p.stub]
    listed = {s.id for s in seen({p.stub.user_id for p in rows}, group_id)} if rows else set()
    return [('film', f'f{p.stub.user_id}:{p.created_at.date().isoformat()}', p.created_at, p.stub.user_id, p.stub_id)
            for p in first.values() if p.stub_id in listed]


def feed_films(ids, group_id):
    """Those, for the club's feed: what the channel had."""
    from app import Stub
    rows = {s.id: s for s in Stub.query.filter(Stub.id.in_(ids))}
    films, words = ours(list(rows.values())), as_posted(list(rows.values()), [group_id])
    return [item(rows[i], films, words) for i in ids if i in rows]


def first_club(user):
    """(the first of their clubs to begin, counts_from it), or (None, None)."""
    from app import Group, GroupMembership
    clubs = Group.query.join(GroupMembership, GroupMembership.group_id == Group.id).filter(
        GroupMembership.user_id == user.id, GroupMembership.status == 'active').all()
    club = min(clubs, key=lambda g: (counts_from(g.id), g.id), default=None)
    return (club, counts_from(club.id)) if club else (None, None)


def has_older(uid, group_id):
    """Whether they've brought in films from before this club counts."""
    from app import Stub
    return Stub.query.filter(Stub.user_id == uid, Stub.source == 'export', Stub.seen_on < counts_from(group_id)).first() is not None


def older(group_id, user_ids):
    """[(person, our film's TMDB id, its id, the stars)] for the films we list that these people brought in and this club's boards don't
    have: from before it counts, or seen with no day given. The latest of each last. For counting, never for naming anybody."""
    from app import db, LetterboxdPast as P, Movie, Stub
    return db.session.query(P.user_id, Movie.tmdb_id, Movie.id, P.rating).join(Movie, Movie.id == P.movie_id).outerjoin(Stub, Stub.id == P.stub_id).filter(
        P.user_id.in_(list(user_ids)), Stub.undone_at.is_(None),
        db.or_(P.watched_on.is_(None), P.watched_on < counts_from(group_id))).order_by(P.watched_on, P.id).all()


def films_of(user):
    """The ids of the films in our listings they've watched somewhere else."""
    from app import db, Movie, Stub
    ids = {t for (t,) in db.session.query(Stub.tmdb_id).filter(Stub.user_id == user.id, Stub.undone_at.is_(None), Stub.tmdb_id.isnot(None))}
    return {i for (i,) in db.session.query(Movie.id).filter(Movie.tmdb_id.in_(ids))} if ids else set()


def watched(movie, group):
    """The members who watched this film somewhere else, that the club knows about."""
    from app import member_ids
    rows = [s for s in seen(member_ids(group.id), group.id, movie=movie) if letterboxd.same_film(movie, s.film)]
    return {s.user_id for s in posted_in(rows, [group.id])}


# ─── Writing them down ────────────────────────────────────────────────────────

def put(user, film, day, source, theirs=None, logged=None, **how):
    """The person's stub for this film that day: the one there is, or a new one. What they wrote about it
    is `tell`'s. `film`: {title, year, tmdb_id}, and `rewatch` and `entry` (its own link on Letterboxd) if they're known.
    `theirs`: all their stubs of that title, when they're at hand: a new one joins them. `logged(day)`: whether their diary has the
    film on that day (it's the feed's that's asked, without one). Not committed."""
    from app import db, Stub
    key, diary, ask, beside = title_key(film['title']), source in DIARY, theirs is None, []
    theirs = Stub.query.filter_by(user_id=user.id, title_key=key).order_by(Stub.id).all() if ask else theirs
    logged = logged or (lambda d: _in_diary(user.id, key, d))
    same = [x for x in theirs if letterboxd.same_film_as(x.film, film)]
    s = _viewing(same, day, diary) or next((x for x in theirs if x.seen_on == day and not two_films(x, film, day, source)), None) \
        or (diary and _redated(user, same, film, day, source, logged)) or None
    if s is None:
        s = Stub(user_id=user.id, title=film['title'][:200], title_key=key, seen_on=day, twin=_free(x.twin for x in theirs if x.seen_on == day), source=source, **how)
        db.session.add(s)
        beside = [x for x in theirs if x.seen_on == day]
        theirs.append(s)
    else:
        if diary and another(s.film, film):                    # we'd taken it for another film of that title: their diary knows
            s.title, s.year, s.tmdb_id, s.poster_url, s.poster_of = film['title'][:200], film.get('year'), film.get('tmdb_id'), None, None
        s.source = min(source, s.source, key=WHY.index)
        if diary and s.logged_on not in (None, day) and logged(s.logged_on) and logged(day):       # (their diary has both days, so it's this one, and the other is its own)
            other, s.logged_on = s.logged_on, day
            put(user, film, other, source, theirs, logged, **how)
    if diary:
        s.logged_on, s.sure = s.logged_on or day, True
    s.year, s.tmdb_id = s.year or film.get('year'), s.tmdb_id or film.get('tmdb_id')
    if ask:
        db.session.flush()
    if beside:
        _takes_its_own(s, beside)
    return s


DRIFT = 4                                 # years apart that TMDB and a diary can have one film; a remake is further off, but for a very few


def another(a, b):
    """Surely not the same film, of two of one title: TMDB's numbers say so, or without them the years do. (An export and Filmlinkd's posts
    have no numbers, and a film shown at a festival in 2021 is from 2023 somewhere else. Two for one is worse than one for two.)"""
    if a.get('tmdb_id') and b.get('tmdb_id'):
        return a['tmdb_id'] != b['tmdb_id']
    return bool(a.get('year') and b.get('year') and abs(a['year'] - b['year']) > DRIFT)


def _one_a_day():
    """Whether the table still takes only one of a title a day: there was no copy to be had before changing it (migrations.py)."""
    from app import db
    if not _one_a_day.over:
        made = db.session.execute(db.text("SELECT sql FROM sqlite_master WHERE name = 'stub'")).scalar() or ''
        _one_a_day.over = bool(re.search(r'UNIQUE\s*\([^)]*\btwin\b', made))
    return not _one_a_day.over


_one_a_day.over = False


def two_films(stub, film, day, source):
    """Whether `film` is another one than `stub` is of, of the same title: an original and its remake, both seen that day. What somebody types
    can be read as the wrong one of two, so only where it's sure which film each is: this one's from their diary, and so was the one that's
    there. One they add by hand is the film they picked, whatever's there."""
    if source not in (*DIARY, 'site') or not another(stub.film, film) or _one_a_day():
        return False
    if source == 'site':
        return True
    logged = _logged_that_day(stub, day)
    if any(f['tmdb_id'] and letterboxd.same_film_as(stub.film, f) and letterboxd.same_film_as(f, film) for f in logged):
        return False                                        # (their own diary's line for the one that's there is about this one)
    apart = bool(stub.year and film.get('year') and abs(stub.year - film['year']) > DRIFT)
    if apart:
        return stub.sure or stub.source in ('site', 'letterboxd', 'export') or any(letterboxd.same_film_as(stub.film, f) for f in logged)
    return {stub.tmdb_id, film.get('tmdb_id')} <= {f['tmdb_id'] for f in logged if f['tmdb_id']}      # (two of one year: only the feed's own numbers will do)


def _logged_that_day(stub, day):
    """The films of its title their diary has on a day: by the feed, an export they brought in, or Filmlinkd's posts about it."""
    from app import LetterboxdEntry, LetterboxdPast, StubPost
    return [e.film for e in LetterboxdEntry.query.filter_by(user_id=stub.user_id, watched_on=day) if title_key(e.title or '') == stub.title_key] + [
        r.film for r in LetterboxdPast.query.filter_by(user_id=stub.user_id, watched_on=day, title_key=stub.title_key)] + [
        f for p in (StubPost.query.filter(StubPost.stub_id == stub.id, StubPost.username.isnot(None)) if stub.id else ()) if (f := _posted_film(p))]


def _posted_film(post):
    read = json.loads(post.read_json or '{}')
    return {'title': read['title'], 'year': read.get('year'), 'tmdb_id': None} if read.get('title') else None


def _takes_its_own(stub, beside):
    """A film that was down as the other one of its title gets the posts and the export's lines that are about it."""
    from app import LetterboxdPast, StubPost, db
    db.session.flush()
    ids = [x.id for x in beside if x.id]
    for p in StubPost.query.filter(StubPost.stub_id.in_(ids), StubPost.username.isnot(None)) if ids else ():
        if (f := _posted_film(p)) and letterboxd.same_film_as(stub.film, f):
            p.stub = stub
    for r in LetterboxdPast.query.filter(LetterboxdPast.stub_id.in_(ids)) if ids else ():
        if letterboxd.same_film_as(stub.film, r.film):
            r.stub = stub


def apart(a, b):
    """Two of one title, from two diaries: different films."""
    return bool(a.logged_on and b.logged_on and another(a.film, b.film)) and not _one_a_day()


def _free(taken):
    taken = set(taken)
    return next(n for n in range(len(taken) + 1) if n not in taken)


def put_on(stub, day):
    """Their viewing was on this day. Another film of the title can be on it already."""
    from app import db, Stub
    with db.session.no_autoflush:
        there = Stub.query.filter(Stub.user_id == stub.user_id, Stub.title_key == stub.title_key, Stub.seen_on == day, Stub.id != stub.id).all()
    stub.seen_on, stub.twin = day, _free(x.twin for x in there if x.seen_on == day)


def its_own(stub, entries):
    """What a diary says about a viewing, of what it has for that title and day: only that film's, if there are two of them."""
    several = any(not letterboxd.same_film_as(a.film, b.film) for a in entries[:1] for b in entries[1:])
    return [e for e in entries if letterboxd.same_film_as(stub.film, e.film)] if several else entries


def _redated(user, theirs, film, day, source, logged):
    """The one of these that's this viewing on the day it had before they changed it, or None. The feed says so itself when it
    changes there (`moved`); this is for two sources that heard of it on either side of that. It's the same entry, by its own link; or
    their feed has the film once, and their export or Filmlinkd's post has it on another day that week that the feed hasn't, and it isn't a rewatch."""
    in_feed = lambda x: _in_diary(user.id, x.title_key, x.logged_on)
    link = film.get('entry')
    s = next((x for x in theirs if link and ENTRY.match(link) and x.link == link), None)
    if s is None and source != 'post' and not film.get('rewatch'):
        near = [x for x in theirs if x.logged_on and abs(x.logged_on - day) <= STILL_THAT_ONE and not x.rewatch]
        s = next((x for x in near if x.source in ('export', 'post') and not in_feed(x)), None) if source == 'letterboxd' else \
            next((x for x in near if x.source != 'export' and in_feed(x) and not logged(x.logged_on)), None)
    if s and s.logged_on and not in_feed(s):                # (the feed's day stays)
        _onto(s, day, [x for x in theirs if x is not s])
    return s


def _onto(s, day, others, leaving=None):
    """A viewing's day in their diary is another one now. The day it's on here follows, unless they gave it that themselves, or were
    at a screening of ours then (`leaving`: but for that one)."""
    at = screenings_of([s]).get(s.id)
    if s.seen_on == s.logged_on and (not at or at.id == leaving or letterboxd.that_night(at, day)) and not any(x.seen_on == day for x in others):
        put_on(s, day)
    s.logged_on = day


def _in_diary(uid, key, *days):
    """Whether their feed has had this film on each of these days."""
    from app import LetterboxdEntry
    rows = LetterboxdEntry.query.filter(LetterboxdEntry.user_id == uid, LetterboxdEntry.watched_on.in_(days)).all()
    return {e.watched_on for e in rows if title_key(e.title) == key} == set(days)


def _viewing(theirs, day, diary):
    """Which of somebody's stubs of one film (`theirs`) is their viewing of it that day, or None. `diary`: it's their diary's
    day, which is exact: the day after is another viewing. Any other isn't: a tap's is the poster's, and people type the day after."""
    near = lambda d: d is not None and abs(d - day) <= timedelta(days=1)
    if not diary:
        return next((x for x in theirs if x.seen_on == day), None) or next((x for x in theirs if near(x.seen_on) or near(x.logged_on)), None)
    s = next((x for x in theirs if x.logged_on == day), None) or \
        next((x for x in sorted(theirs, key=lambda x: x.seen_on != day) if not x.logged_on and near(x.seen_on)), None)
    if s:
        _day_known(s, day, theirs)
    return s


def _day_known(s, day, theirs):
    """Their diary has the day of a film we only had a guess at: a tap's, or a message that didn't say. So the day
    we'd put it on is free for another viewing."""
    from app import StubPost
    if s.logged_on or s.seen_on == day or any(x.seen_on == day for x in theirs) or screenings_of([s]):
        return
    guess = lambda p: json.loads(p.read_json or '{}').get('guess') == s.seen_on.isoformat()
    if s.source == 'tap' or any(guess(p) for p in StubPost.query.filter_by(stub_id=s.id)):
        put_on(s, day)


def moved(user, entry, was, leaving=None):
    """They changed the day of a film in their diary (it was `was`): the same viewing, on another day. A day they gave it here
    themselves stays, and so does a screening they said they were at; `leaving` is one only the diary said. Not committed."""
    from app import db, Stub
    day, key = entry.watched_on, title_key(entry.title)
    theirs = Stub.query.filter_by(user_id=user.id, title_key=key).order_by(Stub.id).all()
    s = next((x for x in theirs if x.logged_on == was), None)
    if s is None or _in_diary(user.id, key, was):              # (they'd logged it twice that day, and the other's still there)
        return
    others = [x for x in theirs if x is not s]
    same = _viewing([x for x in others if letterboxd.same_film_as(x.film, entry.film)], day, True)
    if same:                                                # (Filmlinkd posted it again, or they'd told us about it)
        fold(same, s)
        db.session.delete(s)
        db.session.flush()
        same.logged_on = day
    else:
        _onto(s, day, others, leaving)
    db.session.flush()


def fold(mine, theirs):
    """Two stubs turn out to be one viewing: `mine` stays, with the posts and changes about `theirs`, and what only that
    knows. The caller deletes `theirs`."""
    from app import LetterboxdPast, MemberEdit, StubPost
    for model in (StubPost, MemberEdit, LetterboxdPast):
        model.query.filter_by(stub_id=theirs.id).update({'stub_id': mine.id}, synchronize_session='fetch')
    if theirs.told and not mine.told or not mine.place:
        for col in ('place', 'told', 'theatre_id', 'theatre_name', 'format'):
            setattr(mine, col, getattr(theirs, col))
    for col in (*WORDS, 'poster_url', 'poster_of', 'tmdb_id', 'year', 'tap_club_id', 'logged_on'):
        if getattr(mine, col) is None:
            setattr(mine, col, getattr(theirs, col))
    mine.source = min(mine.source, theirs.source, key=WHY.index)


def title_key(title):
    return letterboxd.clean_title(title)[:200] or title.lower()[:200]


def settle(user, stub, review='', shows=None, at=None):
    """Where they watched it, if that can be told (see the top). A screening of ours becomes
    a check-in, made `at` (when they posted it, so an old one isn't news). `shows`:
    letterboxd.playing for it, if it's been looked up. May commit."""
    if stub.told or stub.undone_at or screenings_of([stub]):
        return
    said = {a.showtime_id: a.status for a in check_ins.answers([user.id])}
    plan = _planned(user, stub, said)
    shows = letterboxd.playing(user, [stub.film])[0] if shows is None else shows
    shows = [s for s in shows if said.get(s.id) != 'missed']
    there = plan or _named(shows, review)
    if there and check_in(user, there, stub.source, at):
        return
    stub.place = None if shows else 'home'


def _planned(user, stub, said):
    """The screening of it they were Going or Maybe to that day, or the day before."""
    from app import RSVP, Showtime
    day = datetime.combine(stub.seen_on, time.min)
    rows = (places.started(RSVP.query.join(Showtime, RSVP.showtime_id == Showtime.id).filter(
        RSVP.user_id == user.id, RSVP.status.in_(('going', 'maybe')), Showtime.is_cancelled.isnot(True),
        Showtime.start_time >= day - timedelta(days=1), Showtime.start_time < day + timedelta(days=1, hours=places.NIGHT_ENDS))))
    if user.letterboxd_club_id:                            # connected by that club's admin: only plans made there
        rows = rows.filter(RSVP.group_id == user.letterboxd_club_id)
    those = [r for r in rows if said.get(r.showtime_id) != 'missed' and r.showtime.movie
             and letterboxd.same_film(r.showtime.movie, stub.film)]
    those.sort(key=lambda r: (r.showtime.start_time.date() == stub.seen_on, r.status == 'going', r.showtime.start_time), reverse=True)
    return those[0].showtime if those else None


def _named(shows, review):
    """The one of these their review means: it names the theatre or the print, and only one
    theatre fits. The usual evening time, when that theatre had several."""
    import discover
    if not shows or not review:
        return None
    named = {s.theatre_id for s in shows if s.theatre.slug in discover.theatres_named(review)}
    print_ = format_of(review)
    fits = [s for s in shows if (not named or s.theatre_id in named) and (not print_ or format_of(s.format_label) == print_)]
    one = letterboxd.usual(fits) if (named or print_) and fits else {}
    return next(iter(one.values())) if len(one) == 1 else None


def format_of(text):
    """'35mm' and the like, from a showing's label or what someone wrote."""
    m = re.search(r'\b(70|35|16)\s*mm\b|\b(3)-?d\b', text or '', re.I)
    return None if not m else f'{m[1]}mm' if m[1] else '3D'


def check_in(user, showtime, source, at=None):
    """They were at this screening of ours. From a diary an admin connected, it counts in
    that club only. False if an admin took it off. Commits."""
    from app import set_attendance
    _, error = set_attendance(user, showtime.id, 'went', 'lb_admin' if user.letterboxd_club_id else source, at)
    return not error


def from_diary(user, heard=(), new=(), sure=False):
    from app import save_twice_ok
    save_twice_ok(lambda: _from_diary(user, heard, new, sure))    # (Filmlinkd may post the same film as it's read)


def _from_diary(user, heard, new, sure):
    """After a diary was read: a stub for each film in it that has none, and what the feed says now on the ones that
    do. `heard`: the guids in the feed this time, `new`: the ones that weren't in it before, or were on another day.
    `sure`: they chose "always", so a screening that fits is a check-in without asking; otherwise "Did you make it?" does that."""
    from app import db, LetterboxdEntry, Stub
    rows = lambda: db.session.query(Stub.id, Stub.title, Stub.title_key, Stub.year, Stub.logged_on, Stub.seen_on, Stub.tmdb_id).filter(Stub.user_id == user.id).all()
    theirs = rows()                                         # (not the stubs themselves: with their whole history here, that's thousands)
    have, seen = {}, {(s.title_key, s.seen_on) for s in theirs}
    for s in theirs:
        have.setdefault((s.title_key, s.logged_on), []).append({'title': s.title, 'year': s.year, 'tmdb_id': s.tmdb_id})
    entries = LetterboxdEntry.query.filter_by(user_id=user.id).order_by(LetterboxdEntry.watched_on, LetterboxdEntry.id).all()
    of = lambda e: (title_key(e.title), e.watched_on)
    # (read from a post first: the diary knows which film it is; from the export: it's the feed's now)
    todo = [e for e in entries if e.guid in new or of(e) not in have or (e.tmdb_id and not any(f['tmdb_id'] for f in have[of(e)]))
            or all(another(f, e.film) for f in have[of(e)])]      # (the remake beside its original, or it isn't the one we took it for)
    todo.sort(key=lambda e: of(e) not in seen)               # one we have for that very day is that one, not the night before's
    films = [{**e.film, 'rewatch': e.rewatch} for e in todo]
    for e, film, shows in zip(todo, films, letterboxd.playing(user, films)):
        s = put(user, film, e.watched_on, 'letterboxd', club_id=user.letterboxd_club_id)
        if sure and e.guid in new:
            settle(user, s, e.review or '', shows)
        elif not s.told and s.place != 'theatre' and e.status == 'unmatched':
            s.place = None if shows else 'home'
    db.session.flush()
    said = {of(e) for e in entries if e.guid in heard} | {of(e) for e in todo}
    tell(Stub.query.filter(Stub.id.in_([s.id for s in rows() if (s.title_key, s.logged_on) in said])).all())


def not_here(user, entries):
    """They say these diary entries weren't at one of our theatres. Caller commits."""
    from app import Stub
    those = {}
    for e in entries:
        those.setdefault((title_key(e.title), e.watched_on), []).append(e)
    for s in Stub.query.filter_by(user_id=user.id, told=False) if those else ():
        said = those.get((s.title_key, s.logged_on))
        if said and (any(letterboxd.same_film_as(s.film, e.film) for e in said) or not _has_a_twin(s)):
            s.place = 'home'


def no_doubles(user):
    """After two accounts became one: the same film twice that day, each beside its remake, is once. Not committed."""
    from app import db, Stub
    days = {(s.title_key, s.seen_on) for s in Stub.query.filter(Stub.user_id == user.id, Stub.twin > 0)}
    for key, day in days:
        kept = []
        for s in Stub.query.filter_by(user_id=user.id, title_key=key, seen_on=day).order_by(Stub.twin).all():
            mine = next((x for x in kept if letterboxd.same_film_as(x.film, s.film)), None)
            if mine:
                fold(mine, s)
                db.session.delete(s)
            else:
                kept.append(s)
        db.session.flush()


def _has_a_twin(stub):
    from app import Stub
    return bool(stub.twin) or Stub.query.filter(Stub.user_id == stub.user_id, Stub.title_key == stub.title_key, Stub.seen_on == stub.seen_on, Stub.twin > 0).count() > 0


def forget_photos(user):
    """What's kept of their photos: their account is going. Caller commits."""
    from app import db, StubPost
    if user.discord_user_id:
        for p in StubPost.query.filter(StubPost.username.is_(None), StubPost.read_json.contains(f'"by": {json.dumps(user.discord_user_id)}')):
            db.session.delete(p)
    db.session.flush()


def forget(user):
    """Their Letterboxd was disconnected, and its entries are gone: what only they said goes. Everything goes when
    an admin had connected it, since it may be someone else's, but for what's in an export of their own. Caller commits."""
    from app import Stub
    q = Stub.query.filter_by(user_id=user.id)
    if user.letterboxd_club_id:
        rows = q.filter_by(club_id=user.letterboxd_club_id).all()
        theirs = still_said(rows)
        for s in rows:
            if s.id in theirs:
                s.source, s.club_id = theirs[s.id], None
        drop([s for s in rows if s.id not in theirs], all_of_them=True)
        _as_brought_in(user, q.filter_by(club_id=None, source='letterboxd').all())
    else:
        drop(q.filter_by(source='letterboxd').all())


def _as_brought_in(user, rows):
    """A diary an admin connected wasn't theirs, and it had these films too, from an export of their own: they're the export's
    again, on its day and wherever that was. Not committed."""
    from app import LetterboxdPast, Stub
    past = {r.stub_id: r for r in LetterboxdPast.query.filter(LetterboxdPast.stub_id.in_([s.id for s in rows]), LetterboxdPast.watched_on.isnot(None))} if rows else {}
    rows = [s for s in rows if s.id in past]
    for s in rows:
        s.source, day = 'export', past[s.id].watched_on
        if s.logged_on != day:
            _onto(s, day, [x for x in Stub.query.filter_by(user_id=user.id, title_key=s.title_key) if x is not s])
    since = counts_from_for([user.id])[user.id]
    for s, shows in zip(rows, letterboxd.playing(user, [past[s.id].film for s in rows])):
        if not s.told and s.place != 'theatre':
            s.place = 'home' if past[s.id].watched_on >= since and not shows else None
    tell(rows)


def still_said(rows):
    """{stub id: 'letterboxd' or 'export'}: the ones of these that are in their own diary, by their feed or by an export they brought in."""
    from app import LetterboxdEntry, LetterboxdPast
    if not rows:
        return {}
    out = {i: 'export' for i, in LetterboxdPast.query.filter(LetterboxdPast.stub_id.in_([s.id for s in rows])).with_entities(LetterboxdPast.stub_id)}
    fed = {}
    for e in LetterboxdEntry.query.filter(LetterboxdEntry.user_id.in_({s.user_id for s in rows}), LetterboxdEntry.watched_on.in_({d for s in rows for d in (s.logged_on, s.seen_on) if d})):
        fed.setdefault((e.user_id, title_key(e.title), e.watched_on), []).append(e.film)
    of = lambda s: fed.get((s.user_id, s.title_key, s.logged_on or s.seen_on), ())
    return {**out, **{s.id: 'letterboxd' for s in rows if of(s) and (any(letterboxd.same_film_as(s.film, f) for f in of(s)) or not _has_a_twin(s))}}


def claim(user):
    """"It's mine": what an admin's guess counted in one club counts in all of theirs."""
    from app import Stub
    Stub.query.filter_by(user_id=user.id, club_id=user.letterboxd_club_id).update({'club_id': None})


def drop(rows, all_of_them=False):
    """These never happened, unless their diary still says so: then that's what they're here for now. Posts about them stay
    known, about nobody's film. One an admin took off stays, off: reading the diary again mustn't bring it back. (`all_of_them`:
    those go too, since they were never theirs.) Caller commits."""
    from app import _utcnow_naive, db, LetterboxdPast, MemberEdit, StubPost
    edits = _edits(rows) if rows else []
    for e in edits if all_of_them else ():
        e.undone_at = _utcnow_naive()
    kept = set() if all_of_them else {e.stub_id for e in edits}
    rows = [s for s in rows if s.id not in kept]
    nobodys = lambda model: model.query.filter(model.stub_id.in_([s.id for s in rows])).update({'stub_id': None}, synchronize_session='fetch') if rows else 0
    nobodys(StubPost)
    said = {} if all_of_them else still_said(rows)
    for s in rows:
        s.source = said.get(s.id, s.source)
    tell([s for s in rows if s.id in said])
    rows = [s for s in rows if s.id not in said]
    for model in (MemberEdit, LetterboxdPast):
        nobodys(model)
    for s in rows:
        db.session.delete(s)
    db.session.flush()


# ─── In the club's channel ────────────────────────────────────────────────────

def member_with(group, username):
    """Whose Letterboxd this is, in this club."""
    from app import db, GroupMembership, User
    return (User.query.join(GroupMembership, GroupMembership.user_id == User.id).filter(
        GroupMembership.group_id == group.id, GroupMembership.status == 'active', User.is_active.is_(True), User.letterboxd_sync.is_(True),
        letterboxd.counts_in(group.id), db.func.lower(User.letterboxd_username) == username.lower()).first())


def posted_at(message_id):
    """When a Discord message was sent: its id says. Naive UTC."""
    try:
        return datetime(1970, 1, 1) + timedelta(milliseconds=(int(message_id) >> 22) + 1420070400000)
    except (ValueError, OverflowError):
        raise Refused('No such message', 400)


def from_post(group, message_id, read, guess=True):
    """Filmlinkd said someone logged a film (`read`: filmlinkd.read). Writes it down and
    returns what to react with (`facts`), or None: nobody here, or a diary they don't
    want used. `guess`: when nobody has that Letterboxd, see whose name it has. Commits."""
    import member_edits
    from app import db, Stub, StubPost, save_twice_ok
    sent = posted_at(message_id)
    user = member_with(group, read['username']) or (member_edits.from_posts(group, read['username'], read['name']) if guess else None)
    if user and user.letterboxd_checkin == 'never':
        return None
    today, got = min(places.from_utc(sent, places.club_city(group)), places.club_now(group)).date(), {}
    film = {'title': read['title'], 'year': read['year'], 'tmdb_id': None}

    def save():
        post = StubPost.query.filter_by(message_id=str(message_id)).first()
        if post is None:
            post = StubPost(message_id=str(message_id), group_id=group.id, username=read['username'], created_at=sent,
                            read_json=json.dumps({**read, 'watched_on': read['watched_on'] and read['watched_on'].isoformat()}))
            db.session.add(post)
        got['stub'] = None
        if user:
            day = min(read['watched_on'] or _last_time(user, film, today) or today, today + timedelta(days=1))      # (it can be tomorrow where they are)
            post.stub = got['stub'] = put(user, {**film, 'entry': read['link']}, day, 'post', club_id=user.letterboxd_club_id)
            db.session.flush()
            tell([post.stub])
    save_twice_ok(save)
    s = got['stub']
    if s is None or s.undone_at or s.id in taken_off([s], group.id):
        return None
    settle(user, s, read['review'], at=sent)
    db.session.commit()
    return facts(db.session.get(Stub, s.id), group)


def from_message(group, user, message_id, read, source='message', kept=None, older=False):
    """Someone typed that they've just watched a film (`read`: typed.read), or posted a photo of
    their ticket. Writes it down and returns what to react with (`facts`), or None: an admin took
    it off, or that's a lot of films for one day. What they said about where it was counts as
    their word. `kept`: what's kept of a photo. `older`: posted before the bot counted these, so
    it doesn't put back what they've taken off since. Commits."""
    from app import db, Stub, StubPost, save_twice_ok
    sent, got = posted_at(message_id), {}
    if Stub.query.filter(Stub.user_id == user.id, Stub.source.in_(THEIR_POSTS), Stub.created_at > sent - timedelta(days=1), Stub.created_at <= sent).count() >= TYPED_A_DAY:
        return None
    film = {k: read[k] for k in ('title', 'year', 'tmdb_id')}
    day, shows = _which_day(user, film, read)
    now = places.from_utc(sent, places.club_city(group))
    just_out = read['slugs'] and any(now - JUST_BEEN <= s.start_time <= now - AN_HOUR_IN for s in shows)      # "saw Heat at AFI", as it lets out: tonight's, whatever they saw last week
    guess = not (read['day_said'] or read.get('again') or read.get('on') or just_out or _going(user, shows))      # the day is only when they posted it
    then = _lately(user, film, day, read, older) if guess else None
    if then:                                                # they've this viewing already: it's that one
        if then.undone_at:
            return None
        day, shows = _which_day(user, film, {**read, 'day': then.day, 'day_said': True, 'around': None})
    if _refused_lately(user, film, day, read.get('printed')):
        return None
    if older and not _brought_back(user, film, day, read):
        return None
    before = StubPost.query.filter_by(message_id=str(message_id)).first()
    if before and before.stub:
        day, shows = _same_viewing(before, day, shows, read)

    def save():
        got['stub'] = put(user, film, day, source, created_at=sent)
        post = got['post'] = StubPost.query.filter_by(message_id=str(message_id)).first() or StubPost(message_id=str(message_id), group_id=group.id, created_at=sent)
        post.stub = post.stub or got['stub']
        post.read_json = json.dumps({**kept, 'time': read.get('time')}) if kept else post.read_json
        _guessed(post, day if guess else None)
        db.session.add(post)
    save_twice_ok(save)
    s = got['stub']
    if _edits([s]) or (older and s.undone_at):
        return None
    s.undone_at = None                                      # they'd taken it off: saying it again puts it back
    vague = not s.told or (s.place == 'theatre' and not s.theatre_id and not s.theatre_name and (read['slugs'] or read['theatre_name']))
    missed = _as_they_said(user, s, shows, read, sent) if vague and not screenings_of([s]) else []
    if missed:
        got['post'].read_json = json.dumps({**json.loads(got['post'].read_json or '{}'), 'missed': missed})
    db.session.commit()
    return facts(db.session.get(Stub, s.id), group)


def _refused_lately(user, film, day, printed):
    """An admin took this film off their list for about then. Two months either way, so that
    naming another day isn't a way round it; a ticket with its date on it is another viewing."""
    from app import Stub
    near = timedelta(days=1) if printed else SAME_FILM
    return bool(_edits(Stub.query.filter(Stub.user_id == user.id, Stub.title_key == title_key(film['title']),
                                         Stub.seen_on >= day - near, Stub.seen_on <= day + near).all()))


def _same_viewing(post, day, shows, read):
    """(the day, our screenings then) for a photo on a message that already said which film, but
    not where. It's one viewing: on the day the ticket says, unless their diary or another post
    has it too; any other photo goes by the words."""
    from app import Stub, StubPost, db
    was = post.stub
    if not read.get('exact') or was.source not in THEIR_POSTS or was.logged_on or StubPost.query.filter_by(stub_id=was.id).count() > 1:
        return was.seen_on, [x for x in shows if x.start_time.date() == was.seen_on]
    if was.seen_on != day and Stub.query.filter_by(user_id=was.user_id, title_key=was.title_key, seen_on=day).first():
        drop([was])
        db.session.refresh(post)
    else:
        put_on(was, day)
        was.told = False
    return day, shows


class Viewing(NamedTuple):
    day: date
    place: str
    theatre: object
    undone_at: object = None

    def fits(self, read):
        """It could be the one they mean, by where they say it was."""
        return not (read['place'] and self.place) or read['place'] == self.place and not (
            self.theatre and (read['theatre_name'] or read['slugs'] and self.theatre.slug not in read['slugs']))


def _lately(user, film, day, read, undone=False):
    """The last time they watched it, by what's down already, if that was in the week before and
    fits where they say it was: a Viewing, or None. `undone`: ones they've taken off too."""
    from app import Showtime, Stub
    first, last = day - STILL_THAT_ONE, day + timedelta(days=1)
    rows = Stub.query.filter(Stub.user_id == user.id, Stub.title_key == title_key(film['title']), Stub.seen_on >= first, Stub.seen_on <= last)
    those = [Viewing(s.seen_on, s.place, s.theatre, s.undone_at) for s in rows if undone or not s.undone_at]
    went = {a.showtime_id for a in check_ins.went([user.id])}
    those += [Viewing(s.start_time.date(), 'theatre', s.theatre) for s in Showtime.query.filter(
        Showtime.id.in_(went), Showtime.start_time >= datetime.combine(first, time.min), Showtime.start_time < datetime.combine(last, time.min))
        if s.movie and letterboxd.same_film(s.movie, {**film, 'watched_on': day})]
    return max((v for v in those if v.fits(read)), key=lambda v: (v.day, not v.undone_at), default=None)


def _going(user, shows):
    """They'd said they were going to one of these."""
    from app import RSVP
    return bool(shows) and RSVP.query.filter(RSVP.user_id == user.id, RSVP.status.in_(('going', 'maybe')), RSVP.showtime_id.in_([s.id for s in shows])).count() > 0


def _guessed(post, day):
    """Keep on a post that its film's day is a guess (they didn't say, so it's when they posted
    it), or that it isn't. It holds as long as the film is still down for that day."""
    kept = {k: v for k, v in json.loads(post.read_json or '{}').items() if k != 'guess'}
    if day:
        kept['guess'] = day.isoformat()
    post.read_json = json.dumps(kept) if kept else None


def _brought_back(user, film, day, read):
    """Older messages are read from the newest back, so what they said about this viewing in the
    week after it is down already. When that didn't say which day, it's down as another one, on
    the day they said it: make it this one. False if they've taken that one off. Commits."""
    from app import Attendance, Stub, StubPost, db
    later = Stub.query.filter(Stub.user_id == user.id, Stub.title_key == title_key(film['title']), Stub.source.in_(THEIR_POSTS), Stub.logged_on.is_(None),
                              Stub.seen_on > day, Stub.seen_on <= day + STILL_THAT_ONE).order_by(Stub.seen_on).all()
    for s in later:
        posts, at = StubPost.query.filter_by(stub_id=s.id).all(), screenings_of([s]).get(s.id)
        kept = [json.loads(p.read_json or '{}') for p in posts]
        # (a check-in stays, unless what they typed is what made it, and this names the theatre too)
        ours = at and read['slugs'] and Attendance.query.filter(Attendance.user_id == user.id, Attendance.showtime_id == at.id, Attendance.source.in_(THEIR_POSTS)).first()
        if not posts or any(k.get('guess') != s.seen_on.isoformat() for k in kept) or (at and not ours) \
                or not Viewing(s.seen_on, 'theatre' if at else s.place, at.theatre if at else s.theatre).fits(read):
            continue
        if s.undone_at:
            return False
        _take_back(s, [sid for k in kept for sid in k.pop('missed', [])])
        if at:
            s.place, s.theatre_id, s.theatre_name, s.told = None, None, None, False
        put_on(s, day)
        for p, k in zip(posts, kept):
            p.read_json = json.dumps({**k, 'guess': day.isoformat()})
        db.session.commit()
        break
    return True


def from_photo(group, message_id, seen, by, whose, older=False):
    """Someone posted a photo that shows they went to a film (`seen`: photos.look): it counts,
    whenever the film is or was. {facts: what to react with}, {say: 'unsure'} (but which film?
    🤷) or {}. `by`: their Discord id; `whose()`: the person, looked up (or added) only once
    it's about a film. `older`: as from_message; and nobody's asked, so nothing's kept of one
    that doesn't say which. Commits."""
    from app import db, StubPost
    now = min(places.from_utc(posted_at(message_id), places.club_city(group)), places.club_now(group))
    kept = {**seen, 'by': str(by)}
    if _someone_elses(group, seen, by):
        return {}
    several = seen['kind'] != 'ticket' and len(seen['titles']) > 1
    film = _on_now(group, seen, now) if several else _film_named(group, seen['titles'], now, seen['theatre'] or '')
    post = StubPost.query.filter_by(message_id=str(message_id)).first()
    if not film:
        if older:
            return {}
        if not post:
            db.session.add(StubPost(message_id=str(message_id), group_id=group.id, created_at=posted_at(message_id), read_json=json.dumps(kept)))
            db.session.commit()
        return {'say': 'unsure'}
    if post and post.stub and (post.stub.title_key != title_key(film['title']) or _edits([post.stub])):
        return {}                                           # they typed which film it was, and it isn't this one
    user = whose()
    done = from_message(group, user, message_id, _photographed(film, seen, now, _printed_day(seen['date'], now), seen['theatre']), 'photo', kept, older) if user else None
    return {'facts': done} if done else {}


def _photographed(film, seen, posted, day, where):
    """A photo as typed.read would say it. With no `day` on it, it's about the showing nearest
    to when they posted it."""
    return {**film, 'day': day or (posted - timedelta(hours=typed.SMALL_HOURS)).date(), 'day_said': bool(day), 'around': None if day else posted,
            'exact': bool(day), 'printed': bool(day and seen.get('date')),
            'small_hours': False, 'place': 'theatre', **typed.theatre(where), 'format': seen.get('format'), 'time': seen.get('time')}


def _film_named(group, titles, now, around=''):
    return next((f for f in (typed.called(t, group, now, around) for t in titles) if f), None)


def _someone_elses(group, seen, by):
    """This very picture has been counted for somebody else here."""
    from app import StubPost
    if not seen['print']:
        return False
    rows = StubPost.query.filter(StubPost.group_id == group.id, StubPost.stub_id.isnot(None), StubPost.read_json.contains(seen['print'])).all()
    return any(json.loads(p.read_json).get('by') != str(by) for p in rows)


def _printed_day(printed, now):
    """The day on a ticket. With no year on it, the one just past, or in the next few months.
    None for one that can't be right."""
    if not printed:
        return None
    if len(printed) > 5:
        day = date.fromisoformat(printed)
        return day if 1920 <= day.year and day <= now.date() + timedelta(days=366) else None
    month, day = map(int, printed.split('-'))
    for year in (now.year + 1, now.year, now.year - 1, now.year - 2, now.year - 3, now.year - 4):      # (four: February 29)
        try:
            d = date(year, month, day)
        except ValueError:
            continue
        if d <= now.date() + AHEAD:
            return d


def _on_now(group, seen, now):
    """Which of the films on a marquee they saw: the only one that's on there about now, or None."""
    from app import Showtime, Theatre
    at = typed.theatre(seen['theatre'])
    if at['theatre_name']:
        return None
    keys = {k for t in seen['titles'] for k in (letterboxd.clean_title(t), typed._bare(letterboxd.clean_title(t)))} - {''}
    rows = Showtime.query.join(Theatre, Showtime.theatre_id == Theatre.id).filter(
        Theatre.slug.in_(at['slugs'] or places.club_slugs(group)), Showtime.is_cancelled.isnot(True),
        Showtime.start_time >= now - JUST_BEEN, Showtime.start_time <= now + ON_THE_WAY).all()
    films = {s.movie_id: s.movie for s in rows if s.movie and typed._bare(letterboxd.clean_title(s.movie.title)) in keys}
    return typed._film(next(iter(films.values()))) if len(films) == 1 else None


def named(group, user, by, message_id, data):
    """What film it was, from the person who posted it: a ticket the bot couldn't place (🤷), or
    one it got wrong. {title, theatre, seen_on}: without the last two, as it was. Returns
    `facts`. Raises Refused. Commits."""
    from app import db, StubPost
    post = StubPost.query.filter_by(message_id=str(message_id), group_id=group.id).first()
    was, seen = post.stub if post else None, json.loads(post.read_json or '{}') if post else {}
    if not (was.user_id == user.id and was.source in THEIR_POSTS if was else seen.get('by') == str(by)):
        raise Refused('Only the person who posted that can say what film it was.', 403)
    if was and _edits([was]):
        raise Refused(OFF, 403, 'taken_off')
    if not was and not group.count_posts:
        raise Refused("This club doesn't count films people post. Its admins can turn that on in Club settings.", 403)
    now = places.club_now(group)
    where = str(data.get('theatre') or '').strip()[:80] or seen.get('theatre') or (was and (was.theatre.name if was.theatre else was.theatre_name)) or ''
    film = _film_named(group, [str(data.get('title') or '')[:200]], now, where)
    if not film:
        raise Refused("We can't find a film called that. Try its full title, and the year after it in brackets.", 404)
    source = was.source if was else 'photo'
    day = read_day(data['seen_on'], now.date() + (AHEAD if source == 'photo' else timedelta(0))) if data.get('seen_on') else \
        was.seen_on if was else _printed_day(seen.get('date'), now)
    read = _photographed(film, seen, min(places.from_utc(post.created_at, places.club_city(group)), now), day, where)
    if was and was.place == 'home' and not where:
        read['place'] = 'home'
    read['exact'] = read['exact'] and source == 'photo'
    another = re.search(r'\b(?:19|20)\d\d\)?\s*$', str(data.get('title') or '')) and was and not letterboxd.same_film_as(was.film, film)      # (the remake, they say, with its year)
    if was and was.title_key == title_key(film['title']) and not another:    # it was right: only the place or day is new
        fix(user, was, {'where': read['place'], 'theatre': where, 'seen_on': day.isoformat(), 'format': was.format})
        return facts(was, group)
    if was:
        _take_back(was, seen.get('missed') or [])
        drop([was])
        db.session.refresh(post)
        post.read_json = None
    seen = {k: v for k, v in seen.items() if k not in ('missed', 'in', 'guess')}
    done = from_message(group, user, message_id, read, source, seen or None)
    if not done:
        raise Refused("We can't add that one. A club admin may have taken it off, or that's a lot of films for one day.", 403)
    return done


def renamed(user, stub, title):
    """`named`, from the site or their stubs in /profile: it was another film. The stub it is now. Commits."""
    from app import db, Group, StubPost
    post = StubPost.query.filter_by(stub_id=stub.id).first()
    if stub.source not in THEIR_POSTS or not post:
        raise Refused('Only films you typed about or photographed in Discord can be changed to another one.')
    named(db.session.get(Group, post.group_id), user, None, post.message_id, {'title': title})
    return post.stub


def started():
    """Tickets people posted before the film: once it has begun, a screening of ours is a
    check-in like any other, and a plan for it somewhere else that day is off. Commits."""
    from app import db, Stub, StubPost
    today = places.server_now().date()
    rows = db.session.query(StubPost.id, Stub.id).join(Stub, StubPost.stub_id == Stub.id).filter(
        StubPost.read_json.contains('"kind"'), Stub.source.in_(THEIR_POSTS), Stub.place == 'theatre', Stub.undone_at.is_(None),
        db.or_(Stub.theatre_id.isnot(None), Stub.theatre_name.isnot(None)),
        Stub.seen_on >= today - timedelta(days=2), Stub.seen_on <= today + timedelta(days=1)).all()
    for post_id, stub_id in rows:
        try:
            _begun(db.session.get(StubPost, post_id), db.session.get(Stub, stub_id))
            db.session.commit()
        except Exception as e:                              # one that's wrong isn't in the others' way
            db.session.rollback()
            print(f'stubs: ticket {post_id}: {e!r}')


def _begun(post, s):
    from app import User, db
    if _edits([s]):
        return
    user, kept = db.session.get(User, s.user_id), json.loads(post.read_json)
    at = screenings_of([s]).get(s.id)
    there = at or next(iter(_on_ticket([x for x in letterboxd.playing(user, [s.film], begun=False)[0]
                                        if x.theatre_id == s.theatre_id and x.start_time.date() == s.seen_on], kept)), None)
    if there and not at and not kept.get('in') and places.has_started(there):       # (once: they may take the check-in back)
        check_in(user, there, s.source, s.created_at)
        kept['in'] = True
    said = {a.showtime_id: a.status for a in check_ins.answers([user.id])}
    plan = _planned(user, s, said)
    if plan and plan.id not in said and plan.start_time.date() == s.seen_on and (plan != there if kept.get('time') and there else plan.theatre_id != (there or s).theatre_id):
        kept['missed'] = [*kept.get('missed', []), *_leave(user, plan)]
    post.read_json = json.dumps(kept)


def _ticket(stub):
    """What's kept of the photo this came from, or None."""
    from app import StubPost
    post = StubPost.query.filter(StubPost.stub_id == stub.id, StubPost.read_json.contains('"kind"')).first()
    return json.loads(post.read_json) if post else None


def _on_ticket(shows, ticket):
    """Which of a day's showings a ticket is for, begun or not: the likeliest at each theatre.
    With a time on it, one within the hour of that or none."""
    shows = [x for x in shows if ticket.get('format') and format_of(x.format_label) == ticket['format']] or shows
    if ticket.get('time'):
        minutes = lambda t: t.hour * 60 + t.minute
        off = lambda x: abs(minutes(x.start_time) - minutes(time.fromisoformat(ticket['time'])))
        shows = [x for x in shows if min(off(x), 24 * 60 - off(x)) <= 60]
    return list(letterboxd.usual(shows).values())


def _which_day(user, film, read):
    """(the day they mean, our screenings of it then). With no day in what they typed, it's the
    last one it was on: this past week if they were at a theatre, else today or yesterday."""
    if read['place'] == 'home':
        return read['day'], []
    if read.get('around'):
        return _nearest(user, film, read)
    if read.get('exact'):                                   # a ticket: that showing, even if an earlier one that day has begun
        shows = [s for s in letterboxd.playing(user, [{**film, 'watched_on': read['day']}], begun=False)[0]
                 if s.start_time.date() == read['day'] and (not read['slugs'] or s.theatre.slug in read['slugs'])]
        return read['day'], [s for s in _on_ticket(shows, read) if places.has_started(s)]
    back = 0 if read['day_said'] else read.get('back') or (typed.LATELY.days if read['place'] == 'theatre' else 1)
    days = [read['day'] - timedelta(days=n) for n in range(back + 1)]
    if read['small_hours'] and read['day_said']:            # "last night", at 1 AM
        days.append(read['day'] + timedelta(days=1))
    for day, shows in zip(days, letterboxd.playing(user, [{**film, 'watched_on': d} for d in days])):
        shows = [s for s in shows if not read['slugs'] or s.theatre.slug in read['slugs']]
        if shows:
            return day, shows
    return read['day'], []


def _nearest(user, film, read):
    """`_which_day` for a photo with no date on it: the day of the showing nearest to when they
    posted it, this past week or in the coming month."""
    posted = read['around']
    days = [posted.date() + timedelta(days=n) for n in range(-typed.LATELY.days, 32)]
    shows = [] if read['theatre_name'] else [s for those in letterboxd.playing(user, [{**film, 'watched_on': d} for d in days], begun=False)
                                             for s in those if not read['slugs'] or s.theatre.slug in read['slugs']]
    if not shows:
        return read['day'], []
    show = min(shows, key=lambda s: abs(s.start_time - posted))
    read['on'] = posted - JUST_BEEN <= show.start_time <= posted + ON_THE_WAY           # they're there: that's the one, whatever they saw last week
    that_day = {s.id: s for s in shows if s.start_time.date() == show.start_time.date()}.values()
    where = {s.theatre.slug for s in that_day}
    if len(where) == 1:                                     # (so it can be the check-in later, if it hasn't begun)
        read['slugs'], that_day = where, [show]
        read['time'] = read['time'] or show.start_time.strftime('%H:%M')
    return show.start_time.date(), [s for s in that_day if places.has_started(s)]


def _as_they_said(user, s, shows, read, sent):
    """Where they watched it, from what they typed. A screening of ours becomes a check-in.
    Returns the plans that turns into "didn't make it" (screening ids)."""
    answers, missed = check_ins.answers([user.id]), []
    # Now they name the theatre: that beats a "didn't make it" we took from something else they said
    named = {x.id for x in shows} if read['slugs'] else set()
    said = {a.showtime_id: a.status for a in answers if not (a.showtime_id in named and a.status == 'missed' and getattr(a, 'source', None) == 'tap')}
    if read['place'] == 'home':
        missed = _elsewhere(user, s)
        s.place, s.told = 'home', True
        return missed
    shows = [x for x in shows if said.get(x.id) != 'missed']
    shows = [x for x in shows if read['format'] and format_of(x.format_label) == read['format']] or shows
    plan, likely = _planned(user, s, said), list(letterboxd.usual(shows).values())
    if plan and (read['theatre_name'] or read['slugs'] and plan.theatre.slug not in read['slugs']):
        missed = _elsewhere(user, s)
        plan = None
    there = plan or (likely[0] if len(likely) == 1 and read['place'] == 'theatre' and not read['theatre_name'] else None)
    if there and check_in(user, there, s.source if s.source in THEIR_POSTS else 'message', sent):
        return missed
    if read['place'] == 'theatre':
        one = next(iter(read['slugs'])) if len(read['slugs']) == 1 else None
        theatre, name = _theatre(one or read['theatre_name'])
        s.place, s.told, s.format = 'theatre', True, read['format']
        s.theatre_id, s.theatre_name = theatre.id if theatre else None, name
    else:
        s.place = None if shows else 'home'
    return missed


def adopt(user):
    """What Filmlinkd posted about their Letterboxd before anyone knew it was theirs: when they
    connect it, when they say it's theirs, and each day (they may have joined a club since). Commits."""
    from app import Group, GroupMembership, StubPost, db
    if user.letterboxd_checkin == 'never' or not user.letterboxd_username:
        return
    clubs = {user.letterboxd_club_id} if user.letterboxd_club_id else {
        m.group_id for m in GroupMembership.query.filter_by(user_id=user.id, status='active')}
    posts = StubPost.query.filter(StubPost.stub_id.is_(None), StubPost.read_json.isnot(None), StubPost.group_id.in_(clubs),
                                  db.func.lower(StubPost.username) == user.letterboxd_username.lower()).order_by(StubPost.created_at).all()
    if not posts:
        return
    with club_news.quietly(user):
        for p in posts:
            read = json.loads(p.read_json)
            from_post(db.session.get(Group, p.group_id), p.message_id, {**read, 'watched_on': read['watched_on'] and date.fromisoformat(read['watched_on'])})


def _read_up_to(group, channel):
    """How far the bot has read in this channel. A new version of filmlinkd.read starts over."""
    import filmlinkd
    from app import BotSetting, db
    key = f'stubs_read:{group.id}:{channel}:{filmlinkd.VERSION}'
    return db.session.get(BotSetting, key) or BotSetting(key=key, value='')


def look_back(group, channel, posts=None, upto=None):
    """The channel's older posts, silently: [{message_id, embed}], oldest first, and the last
    message the bot has read up to. Ones heard already are left as they are. Returns the
    message to read on from (None: the start). Commits."""
    import filmlinkd
    from app import StubPost, db
    posts, nobodys = posts or [], set()
    known = {i for (i,) in db.session.query(StubPost.message_id).filter(StubPost.message_id.in_([str(p.get('message_id')) for p in posts]))}
    for p in posts:
        mid = str(p.get('message_id') or '')
        read = filmlinkd.read(p.get('embed'), places.from_utc(posted_at(mid), places.club_city(group)).date()) if mid not in known else None
        if read:                                            # (whose name it has is worked out once, not for each of its posts)
            name = read['username'].lower()
            from_post(group, mid, read, guess=name not in nobodys)
            if not member_with(group, name):
                nobodys.add(name)
    row = _read_up_to(group, channel)
    if upto and str(upto).isdigit() and int(upto) > int(row.value or 0):
        row.value = str(upto)
        db.session.add(row)
        db.session.commit()
    return row.value or None


def read_older(group, channel, what, messages=None, upto=None, whose=None):
    """What people typed ('typed') or photographed ('photos') in the channel before the bot
    counted it, silently: [{message_id, text, picture, discord_user_id}], newest first. `upto`:
    how far back this goes ('0': to the start). `whose(message)`: the person, looked up (or
    added) only once it's about a film. It stops where today's AI runs out or something goes
    wrong, and goes on from there another day; one that goes wrong on three is left out.
    {before: the message to read back from (None: the newest), more: is there any point today,
    looked: photos that were read}. Commits."""
    from app import BotSetting, StubPost, db
    key, looked = f'stubs_older_{what}:{group.id}:{channel}', 0
    row = db.session.get(BotSetting, key) or BotSetting(key=key, value='')
    known = {i for (i,) in db.session.query(StubPost.message_id).filter(StubPost.message_id.in_([str(m.get('message_id')) for m in messages or []]))}

    def back_to(mid):
        if str(mid or '').isdigit() and (not row.value or int(mid) < int(row.value)):
            row.value = str(mid)
            db.session.add(row)
            db.session.commit()
    for m in messages or []:
        mid = str(m.get('message_id') or '')
        if mid not in known and mid.isdigit():
            try:
                go_on = (_older_text if what == 'typed' else _older_photo)(group, mid, m, whose)
            except Exception as e:
                db.session.rollback()
                print(f'stubs: older message {mid}: {e!r}')
                go_on = _third_day(f'stubs_tries_{what}:{group.id}:{channel}', mid)
            if not go_on:
                return {'before': row.value or None, 'more': False, 'looked': looked}
            looked += what == 'photos'
        back_to(mid)
    back_to(upto)
    return {'before': row.value or None, 'more': row.value != '0', 'looked': looked}


FIRST_HEARD = timedelta(days=7)          # how far back the first read_missed looks


def _id_from(when):
    """A Discord id for a moment (naive UTC): posted_at, the other way."""
    return (int((when - datetime(1970, 1, 1)).total_seconds() * 1000) - 1420070400000) << 22


def read_missed(group, channel, messages=None, upto=None, whose=None):
    """What people typed or photographed while nobody was listening (the bot was off, or this site was), silently: messages as for
    read_older, but oldest first. `upto`: everything until this one has been heard, now or as it was posted. Where today's AI runs
    out it stops, and goes on from there later. {after: the message to read on from, stop: not now}. Commits."""
    from app import BotSetting, StubPost, db
    key = f'stubs_heard:{group.id}:{channel}'
    row = db.session.get(BotSetting, key)
    if not row:                                             # a channel that's new has read_older for all of it
        back = FIRST_HEARD if db.session.get(BotSetting, f'stubs_older_typed:{group.id}:{channel}') else timedelta()
        row = BotSetting(key=key, value=str(_id_from(datetime.utcnow() - back)))
        db.session.add(row)
        db.session.commit()

    def on_to(mid):
        if str(mid or '').isdigit() and int(mid) > int(row.value):
            row.value = str(mid)
            db.session.commit()
    known = {i for (i,) in db.session.query(StubPost.message_id).filter(StubPost.message_id.in_([str(m.get('message_id')) for m in messages or []]))}
    for m in messages or [] if group.count_posts else ():
        mid = str(m.get('message_id') or '')
        if mid not in known and mid.isdigit():
            try:
                go_on = _older_text(group, mid, m, whose)
                if go_on and m.get('picture') and not StubPost.query.filter_by(message_id=mid).first():
                    go_on = _older_photo(group, mid, m, whose)
            except Exception as e:
                db.session.rollback()
                print(f'stubs: missed message {mid}: {e!r}')
                go_on = _third_day(f'stubs_tries_missed:{group.id}:{channel}', mid)
            if not go_on:
                return {'after': row.value, 'stop': True}
        on_to(mid)
    on_to(upto)
    return {'after': row.value, 'stop': False}


def reading_older(group):
    """Is what people typed before the bot counted it still being read? (Photos take weeks, and are few.)"""
    from app import BotSetting
    return any(row.value != '0' for row in BotSetting.query.filter(BotSetting.key.like(f'stubs_older_typed:{group.id}:%')))


def _third_day(key, mid):
    """It went wrong again: is this the third day it has?"""
    from app import BotSetting, db
    row, today = db.session.get(BotSetting, key) or BotSetting(key=key, value=''), places.server_now().date().isoformat()
    which, _, days = (row.value or '').partition(' ')
    days = sorted({*(days.split() if which == mid else []), today})
    row.value = ' '.join([mid, *days])
    db.session.add(row)
    db.session.commit()
    return len(days) >= 3


def _older_text(group, mid, m, whose):
    """False: the AI is needed, and today's is used up."""
    import ai
    from app import _ai_spend_search
    out = []

    def ask():
        if not _ai_spend_search('older_films', typed.OLDER_AI_A_DAY):
            out.append(mid)
        return not out
    try:
        read = typed.read(str(m.get('text') or '')[:1000], group, places.from_utc(posted_at(mid), places.club_city(group)), ask=ask, older=True)
    except ai.RateLimited:
        return False
    user = whose(m) if read else None
    if user:
        from_message(group, user, mid, read, older=True)
    return not out


def _older_photo(group, mid, m, whose):
    """False: today's photos are used up."""
    import photos
    from app import db
    db.session.commit()                                     # nothing's held open while the picture is read
    try:
        seen = photos.look(m.get('picture'), older=True)
    except photos.Busy:
        return False
    if seen:
        from_photo(group, mid, seen, str(m.get('discord_user_id') or ''), lambda: whose(m), older=True)
    return True


def _last_time(user, film, today):
    """The day they last watched it, for a review with no date on it."""
    from app import Stub
    s = (Stub.query.filter(Stub.user_id == user.id, Stub.logged_on.isnot(None), Stub.title_key == title_key(film['title']),
                           Stub.seen_on >= today - SAME_FILM).order_by(Stub.seen_on.desc()).first())
    return s.logged_on if s else None


def facts(stub, group):
    """What the bot's reactions say (bot/stub_emoji.py): {place, theatre (its slug, if we list
    it), format, midnight, first (in the club to see it), ask (only they know where), which (at
    a theatre, but which one?)}."""
    at = screenings_of([stub], group.id).get(stub.id)
    place = 'theatre' if at else stub.place
    theatre = at.theatre if at else stub.theatre
    return {'place': place, 'theatre': theatre.slug if theatre else None,
            'format': (format_of(at.format_label) or format_of(at.event_label)) if at else stub.format,
            'midnight': bool(at and (at.start_time.time() >= MIDNIGHT or at.start_time.hour < 4)),
            'first': place == 'theatre' and _first(stub, group), 'ask': not place,
            'which': place == 'theatre' and not theatre and not stub.theatre_name}


def _first(stub, group):
    from app import db, Showtime, member_ids
    others = member_ids(group.id) - {stub.user_id}
    if any(letterboxd.same_film_as(s.film, stub.film) for s in seen(others, group.id)):
        return False
    ids = {a.showtime_id for a in check_ins.went(others, group.id)}
    shows = Showtime.query.options(db.joinedload(Showtime.movie)).filter(Showtime.id.in_(ids)) if ids else []
    return not any(s.movie and letterboxd.same_film(s.movie, stub.film) for s in shows)


def post_of(group, message_id):
    """(the post, its stub) for a message in this club's channel. Raises Refused."""
    from app import StubPost
    p = StubPost.query.filter_by(message_id=str(message_id or ''), group_id=group.id).first()
    if not p or not p.stub:
        raise Refused("There's no film on that message.", 404)
    return p, p.stub


def tap(group, user, message_id, what, on):
    """A reaction on a post, put on or taken off. `what`: 'theatre' 🎟️ | 'home' 🏠 | 'which' ❓.
    By the person whose film it is: where they watched it. By anyone else, 🎟️ on one that was
    at a theatre: they were there too. Returns {facts, which: [screenings to pick from] or
    None}, or None when it means nothing. Commits."""
    from app import db
    _, s = post_of(group, message_id)
    if what == 'which' and user.id == s.user_id:            # they'd like to say which theatre
        now = facts(s, group)
        return {'facts': now, 'which': options(user, s)} if on and now['which'] and not s.undone_at else None
    if what not in WHERE:
        return None
    if user.id != s.user_id:
        return _there_too(group, user, s, on) if what == 'theatre' and not s.undone_at else None
    if _edits([s]) or (s.undone_at and not on):
        return None
    which, s.undone_at = None, None                         # they'd taken it off: a tap puts it back
    at = screenings_of([s]).get(s.id)
    if what == 'home':
        if on:
            _elsewhere(user, s, at)
        elif not (s.told and s.place == 'home'):
            return None
        s.place, s.told, s.theatre_id, s.theatre_name = 'home' if on else None, on, None, None
    elif on:
        if at or s.place == 'theatre':
            return None
        shows = letterboxd.playing(user, [s.film])[0]
        likely = list(letterboxd.usual(shows).values())
        s.told, s.place = True, 'theatre'
        if len(likely) == 1:
            _go(user, likely[0], 'tap')
        else:                                               # two theatres had it, or it was somewhere else
            which = options(user, s, shows)
    else:
        if not s.told or not (at or s.place == 'theatre'):
            return None
        _leave(user, at)
        s.told, s.place, s.theatre_id, s.theatre_name = False, None, None, None
    db.session.commit()
    return {'facts': facts(s, group), 'which': which}


def _there_too(group, user, s, on):
    from app import db, Attendance, Stub, set_attendance
    at = screenings_of([s], group.id).get(s.id)
    if at:
        own = Attendance.query.filter_by(user_id=user.id, showtime_id=at.id).first()
        if on and not (own and own.status == 'went'):
            _go(user, at, 'tap')
        elif not on and own and own.status == 'went' and own.source == 'tap':
            set_attendance(user, at.id, None, 'tap')
    elif s.place == 'theatre' and on:
        where = {'place': 'theatre', 'told': True, 'theatre_id': s.theatre_id, 'theatre_name': s.theatre_name, 'format': s.format}
        theirs = put(user, s.film, s.seen_on, 'tap', **where)
        theirs.undone_at, theirs.tap_club_id = None, theirs.tap_club_id or group.id
        if not theirs.told:
            for col, value in where.items():
                setattr(theirs, col, value)
    if not on:
        theirs = Stub.query.filter_by(user_id=user.id, title_key=s.title_key, tap_club_id=group.id).filter(
            Stub.seen_on >= s.seen_on - timedelta(days=1), Stub.seen_on <= s.seen_on + timedelta(days=1)).all()
        for t in theirs:
            t.tap_club_id = None                            # (in their diary too: that stays)
        drop([t for t in theirs if t.source == 'tap'])
    db.session.commit()
    return {'facts': None, 'which': None}


def _go(user, showtime, source):
    from app import set_attendance
    _, error = set_attendance(user, showtime.id, 'went', source)
    if error:
        raise Refused(OFF, 403, 'taken_off')


def _elsewhere(user, stub, at=None, but=None):
    """They say they saw it somewhere else: not at `at`, nor where they'd said they were going
    that day (which counts as seen until they say otherwise). `but`: where they were. Returns
    the plans that are "didn't make it" now (screening ids)."""
    plan = _planned(user, stub, {a.showtime_id: a.status for a in check_ins.answers([user.id])})
    if plan and plan.start_time.date() != stub.seen_on:
        plan = None
    return [sid for show in {s for s in (at, plan) if s and s != but} for sid in _leave(user, show)]


def _leave(user, showtime):
    """They weren't at this one after all. [its id] when that's a plan they didn't make."""
    from app import RSVP, set_attendance
    if not showtime:
        return []
    planned = RSVP.query.filter_by(user_id=user.id, showtime_id=showtime.id, status='going').first()
    set_attendance(user, showtime.id, 'missed' if planned else None, 'tap')
    return [showtime.id] if planned else []


def _take_back(stub, missed=()):
    """What a post of theirs alone did, besides the film itself: the check-in it made, and the
    plans it turned into "didn't make it"."""
    from app import Attendance, User, db, set_attendance
    user, made = db.session.get(User, stub.user_id), THEIR_POSTS if stub.logged_on else (*THEIR_POSTS, 'lb_admin')      # (connected by an admin: check_in)
    those = [(show.id, 'went', made) for show in screenings_of([stub]).values()] + [(sid, 'missed', ('tap',)) for sid in missed]
    for sid, status, sources in those:
        if Attendance.query.filter(Attendance.user_id == user.id, Attendance.showtime_id == sid, Attendance.status == status, Attendance.source.in_(sources)).first():
            set_attendance(user, sid, None, 'message')


def options(user, stub, shows=None, day=None):
    """The screenings of ours it could have been, for the form and the bot's question."""
    from app import _screening_item
    shows = letterboxd.playing(user, [{**stub.film, 'watched_on': day or stub.seen_on}])[0] if shows is None else shows
    return [_screening_item(s) for s in shows][:20]


def messages_gone(message_ids):
    """Posts deleted in Discord. A film only a post said goes with it, and so does the check-in
    it made if they'd typed it themselves; one that's in their diary too stays. Commits."""
    from app import db, StubPost
    posts = StubPost.query.filter(StubPost.message_id.in_([str(m) for m in message_ids][:200])).all()
    stubs, missed = {p.stub for p in posts if p.stub}, {p.stub_id: json.loads(p.read_json or '{}').get('missed') or [] for p in posts if p.stub}
    for p in posts:
        db.session.delete(p)
    db.session.flush()
    alone, said = [s for s in stubs if s.source in ('post', *THEIR_POSTS) and not StubPost.query.filter_by(stub_id=s.id).first()], still_said(stubs)
    gone = [s for s in alone if s.id not in said and not (s.source == 'post' and s.told)]
    for s in gone:
        if s.source in THEIR_POSTS:
            _take_back(s, missed[s.id])
    drop(gone)
    for s in alone:                                         # (the rest are there because of the diary, from here on)
        s.source = said.get(s.id, s.source)
    tell([s for s in stubs if s not in gone])
    db.session.commit()
    return len(posts)


def strangers(group):
    """[{username, posts, last}]: Letterboxds Filmlinkd posts about in the club's channel that
    no member has connected, for its admins, latest first."""
    from app import StubPost, utc_iso
    out = {}
    for p in StubPost.query.filter_by(group_id=group.id, stub_id=None).order_by(StubPost.id):
        if p.username:
            row = out.setdefault(p.username.lower(), {'posts': 0})
            row.update(username=p.username, posts=row['posts'] + 1, last=utc_iso(p.created_at))
    known = {name for name in out if member_with(group, name)}
    return sorted((r for name, r in out.items() if name not in known), key=lambda r: r['last'], reverse=True)[:20]


# ─── Putting one right ────────────────────────────────────────────────────────

def mine(user, stub_id):
    from app import Stub
    s = Stub.query.filter_by(id=stub_id, user_id=user.id).first()
    if not s:
        raise Refused("That film isn't on your list anymore.", 404)
    return s


def form(user, stub, day=None):
    """What the "where was it?" form starts from: the film as it stands, and our screenings of
    it that day (`day`: the one they've just picked)."""
    at = screenings_of([stub]).get(stub.id)
    return {**item(stub), 'showtime_id': at.id if at else None, 'options': options(user, stub, day=day), 'formats': list(FORMATS),
            'off': bool(stub.undone_at), 'can_rename': stub.source in THEIR_POSTS}      # (what they typed or photographed: maybe we took it for another film)


def read_day(text, today):
    try:
        day = date.fromisoformat(str(text).strip())
    except ValueError:
        raise Refused('Write the date like 2026-12-22.')
    if day > today or day.year < 1920:
        raise Refused("That day hasn't happened yet." if day > today else 'Check the year.')
    return day


def fix(user, stub, data):
    """Their own word on where and when: {where: 'home' | 'theatre' | a screening's id |
    'off' (it doesn't count) | 'back' (it does after all), theatre: its name, format,
    seen_on}. Commits."""
    from app import _as_int, _utcnow_naive, db, Stub
    if _edits([stub]):
        raise Refused(OFF, 403, 'taken_off')
    where, at = data.get('where'), screenings_of([stub]).get(stub.id)
    if where in ('off', 'back'):
        if where == 'off':
            _elsewhere(user, stub, at)
        stub.undone_at = _utcnow_naive() if where == 'off' else None
        db.session.commit()
        return
    today = places.person_now(user).date()
    latest = max(stub.seen_on, today + AHEAD) if stub.source == 'photo' else today       # (a ticket can be for later)
    day = read_day(data['seen_on'], latest) if data.get('seen_on') else stub.seen_on
    if day != stub.seen_on and any(
            _one_a_day() or not another(x.film, stub.film) for x in Stub.query.filter_by(user_id=user.id, title_key=stub.title_key, seen_on=day)):
        raise Refused('That film is on your list for that day already.', 409)
    sid, show = _as_int(where), None
    if not sid and where not in WHERE:
        raise Refused('At home, or at a theatre?')
    theatre, name = _theatre(data.get('theatre')) if where == 'theatre' else (None, None)
    if sid or theatre:
        ticket = _ticket(stub) if theatre and day == stub.seen_on else None
        shows = letterboxd.playing(user, [{**stub.film, 'watched_on': day}], begun=not ticket)[0]
        if ticket:                                          # that showing, which may be still to come
            shows = [s for s in _on_ticket([s for s in shows if s.theatre_id == theatre.id and s.start_time.date() == day], ticket) if places.has_started(s)]
        show = next((s for s in shows if s.id == sid), None) if sid else letterboxd.usual(shows).get(theatre.id)
        if sid and not show:
            raise Refused("That screening wasn't of this film that day. Pick another.", 409)
    _elsewhere(user, stub, at, but=show)
    if day != stub.seen_on:
        put_on(stub, day)
    stub.told, stub.place, stub.undone_at = True, 'home' if where == 'home' else 'theatre', None
    stub.theatre_id, stub.theatre_name = theatre.id if theatre else None, name
    stub.format = data['format'] if where == 'theatre' and data.get('format') in FORMATS else None
    if show:
        _go(user, show, 'tap')
    db.session.commit()


def refused(user, showtime):
    """Did an admin take this film, that day, off their list? Then checking in to the screening
    isn't a way round it."""
    from app import Stub
    day = showtime.start_time.date()
    those = [s for s in Stub.query.filter(Stub.user_id == user.id, Stub.seen_on.in_((day, day + timedelta(days=1))))
             if showtime.movie and letterboxd.same_film(showtime.movie, s.film)]
    return bool(those and _edits(those))


def _theatre(name):
    """(one we list, None) or (None, the name as they put it). Part of a name will do ("AFI
    Silver") when only one of ours has it."""
    from app import Theatre
    name = ' '.join(str(name or '').split())[:80]
    if '://' in name:
        raise Refused("Just the theatre's name, not a link.")
    said = re.sub(r'^the ', '', name.casefold())
    if not said:
        return None, None
    names = {t: [n.casefold() for n in (t.name, t.short_name, t.slug) if n] for t in Theatre.query}
    fits = [t for t, ns in names.items() if said in ns] or [t for t, ns in names.items() if len(said) > 2 and any(said in n for n in ns)]
    return (fits[0], None) if len(fits) == 1 else (None, name)
