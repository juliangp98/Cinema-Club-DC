"""Every film a member watched, wherever that was: at one of our screenings, at a
theatre we don't list, or at home.

Where they come from:
  post        Filmlinkd's posts in the club's Discord channel (filmlinkd.py): it says when
              someone logs a film on Letterboxd, and the bot answers with reactions
  letterboxd  the diaries members connect (letterboxd.sync), whether or not it was posted
  tap         🎟️ on someone else's post: "I was there too"

One viewing counts once. If they're down as having gone to one of our screenings of that
film that day, the check-in is what counts (check_ins.py) and the stub stands aside. That's
worked out every time it's read (`screenings_of`), so it stays true whoever changes what.

Whose it is: the member with that Letterboxd connected. If nobody has it, the one member
whose name it has gets it (member_edits.from_posts), else it's kept until someone connects it
(`adopt`) and the club's admins see the name (`strangers`).

Older posts are read too, once, and any missed while the bot was off (`look_back`): they
count the same, kernels included, and nothing is posted, reacted to or sent about them.

Where it was, best answer first: they said so themselves; a screening they were Going or
Maybe to; a theatre their review names, if it was on there that day; at home, if it wasn't on
at any of their theatres that day. Otherwise nobody knows, and the bot asks (🎟️ or 🏠) with
two reactions only the person who watched it can answer.
"""
import json
import re
from datetime import date, datetime, time, timedelta

import check_ins
import letterboxd
import places
from refused import Refused

SAME_FILM = timedelta(days=60)            # a post with no date is about the last time they watched it, this recently
FORMATS = ('70mm', '35mm', '16mm', '3D')  # what a stub's `format` can be
SHOWN = 200                               # of someone's films, in a list
MIDNIGHT = time(23, 0)
WHERE = ('home', 'theatre')
DIARY = ('post', 'letterboxd')            # sources that say what their diary says
OFF = 'A club admin took this one off your history. Ask them if that\'s wrong.'


# ─── Reading them ─────────────────────────────────────────────────────────────

def seen(user_ids, group_id=None, since=None, until=None, at=(), with_off=False):
    """The films these people watched anywhere but at a screening they're down for, as this
    club counts them (without one: all of theirs), oldest first. `since`, `until`: by the
    day they watched it. `at`: more (person, screening id)s they count as having been at (a
    plan nobody took back). `with_off`: the ones an admin took off too, for a list that says so."""
    from app import db, Stub
    q = Stub.query.filter(Stub.user_id.in_(list(user_ids)), Stub.undone_at.is_(None))
    if group_id:
        q = q.filter(db.or_(Stub.club_id.is_(None), Stub.club_id == group_id))
    rows = q.order_by(Stub.seen_on, Stub.id).all()
    if rows:
        off, ours = set() if with_off else taken_off(rows, group_id), screenings_of(rows, group_id, at)
        rows = [s for s in rows if s.id not in off and s.id not in ours]
    return [s for s in rows if (not since or s.seen_on >= since.date()) and (not until or s.seen_on <= until.date())]


def screenings_of(stubs, group_id=None, at=()):
    """{stub id: the screening it was}: one of ours, of that film, that day (or the night
    before: people log it when they get home), that they're down as having gone to. One an
    admin says they weren't at is still that screening."""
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
    for late in (timedelta(0), timedelta(days=1)):         # the same day first, then the day after
        for uid, show in pairs:
            it = None if (uid, show.id) in used else next((s for s in theirs.get((uid, show.start_time.date() + late), [])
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
    """Someone's films for their History list, newest first (the screenings are
    app.history_items; `at`: the ones it lists)."""
    rows, off = {}, set()
    for gid in ([None] if own and not admin or not group_ids else group_ids):
        those = seen([user.id], gid, at={(user.id, sid) for sid in at}, with_off=own or admin)
        off |= taken_off(those, gid) if own or admin else set()
        rows.update({s.id: s for s in those})
    rows = list(rows.values()) if own or admin else posted_in(list(rows.values()), group_ids)
    films = ours(rows)
    private = {s.id for s in rows} - {s.id for s in posted_in(rows, group_ids)} if admin else ()
    return [{**item(s, films), **(NOT_SAID if s.id in private else {}), **({'taken_off': True} if s.id in off else {})}
            for s in sorted(rows, key=lambda s: (s.seen_on, s.id), reverse=True)[:SHOWN]]


def item(s, films=None):
    """One in a list. `films`: ours(…), when there are many."""
    t, m = s.theatre, (ours([s]) if films is None else films).get(s.id)
    return {**said(s), 'poster_url': (m and m.poster_url) or s.poster_url, 'movie_id': m.id if m else None,
            'stub_id': s.id, 'title': s.title, 'year': s.year, 'seen_on': s.seen_on.isoformat(), 'place': s.place,
            'theatre': (t.short_name or t.name) if t else s.theatre_name, 'theatre_slug': t.slug if t else None,
            'theatre_color': t.color if t else None, 'format_label': s.format}


def said(s):
    """What they wrote about it on Letterboxd."""
    return {'rating': s.rating, 'liked': bool(s.liked), 'rewatch': bool(s.rewatch), 'review': (s.review or '')[:400], 'link': s.link}


NOT_SAID = {'rating': None, 'liked': False, 'rewatch': False, 'review': '', 'link': None}


def ours(stubs):
    """{stub id: the film in our listings}, for the ones that are."""
    from app import db, Movie
    ids, years = {s.tmdb_id for s in stubs if s.tmdb_id}, {str(s.year) for s in stubs if s.year and not s.tmdb_id}
    movies = Movie.query.filter(db.or_(Movie.tmdb_id.in_(ids), db.func.substr(Movie.release_year, 1, 4).in_(years))).all() if ids or years else []
    out = {s.id: next((m for m in movies if letterboxd.same_film(m, s.film)), None) for s in stubs}
    return {sid: m for sid, m in out.items() if m}


def fill_posters(limit=150):
    """TMDB's posters for films we don't list, newest first (Filmlinkd's posts give a title
    and a year, no id). '' is one TMDB hasn't got. Returns how many were found. Commits."""
    import enrich
    from app import Stub, db
    todo = Stub.query.filter(Stub.poster_url.is_(None), Stub.undone_at.is_(None)).order_by(Stub.id.desc()).all()
    known, films = ours(todo), {}
    for s in todo:
        if s.id not in known:
            films.setdefault((s.title, s.year), []).append(s.id)
    films = dict(list(films.items())[:limit])
    db.session.commit()                                       # nothing open while TMDB is asked
    found = {film: (enrich.tmdb_title(film[0], [film[1]] if film[1] else None) or {}).get('poster_url') for film in films}
    if any(found.values()):                                   # none at all: TMDB may be down, so ask again next time
        for film, ids in films.items():
            Stub.query.filter(Stub.id.in_(ids), Stub.poster_url.is_(None)).update({'poster_url': found[film] or ''}, synchronize_session=False)
        db.session.commit()
    return sum(1 for url in found.values() if url)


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
    from app import Stub
    rows = Stub.query.filter(Stub.user_id.in_(list(user_ids)), Stub.undone_at.is_(None), Stub.source != 'tap').all() if showtime_ids else []
    rows = posted_in(rows, [group_id]) if group_id and rows else rows
    at = screenings_of(rows, group_id)
    return {(s.user_id, at[s.id].id): said(s) for s in rows if s.id in at and at[s.id].id in showtime_ids}


def feed_events(group_id, since):
    """The site's feed: what each person logged in a day, one card, when Filmlinkd posted it
    in this club's channel. (At a screening of ours: on that screening's card, by the
    check-in.) The same film posted again after an edit is the first one's."""
    from app import StubPost
    rows = StubPost.query.filter(StubPost.group_id == group_id, StubPost.created_at >= since, StubPost.stub_id.isnot(None)).order_by(StubPost.created_at).all()
    first = {}
    for p in rows:
        first.setdefault(p.stub_id, p)
    rows = [p for p in rows if p.stub]
    listed = {s.id for s in seen({p.stub.user_id for p in rows}, group_id)} if rows else set()
    return [('film', f'f{p.stub.user_id}:{p.created_at.date().isoformat()}', p.created_at, p.stub.user_id, p.stub_id)
            for p in first.values() if p.stub_id in listed]


def feed_films(ids):
    from app import Stub
    rows = {s.id: s for s in Stub.query.filter(Stub.id.in_(ids))}
    films = ours(list(rows.values()))
    return [item(rows[i], films) for i in ids if i in rows]


def films_of(user):
    """The ids of the films in our listings they've watched somewhere else."""
    from app import db, Movie, Stub
    ids = {t for (t,) in db.session.query(Stub.tmdb_id).filter(Stub.user_id == user.id, Stub.undone_at.is_(None), Stub.tmdb_id.isnot(None))}
    return {i for (i,) in db.session.query(Movie.id).filter(Movie.tmdb_id.in_(ids))} if ids else set()


def watched(movie, group):
    """The members who watched this film somewhere else, that the club knows about."""
    from app import member_ids
    rows = [s for s in seen(member_ids(group.id), group.id) if letterboxd.same_film(movie, s.film)]
    return {s.user_id for s in posted_in(rows, [group.id])}


# ─── Writing them down ────────────────────────────────────────────────────────

def put(user, film, day, source, log=None, **how):
    """The person's stub for this film that day: the one there is, or a new one. `log`: what
    they wrote (`said`'s fields); a post has their latest, the diary all of the review. Not committed."""
    from app import db, Stub
    key, diary = title_key(film['title']), source in DIARY
    theirs = Stub.query.filter_by(user_id=user.id, title_key=key).order_by(Stub.id).all()
    near = lambda d: d is not None and abs(d - day) <= timedelta(days=1)
    # A diary's day is exact: the day after is another viewing. A tap's isn't (it's the poster's).
    s = next((x for x in theirs if diary and x.logged_on == day), None) or next((x for x in theirs if x.seen_on == day), None) or \
        next((x for x in theirs if (not diary or not x.logged_on) and (near(x.seen_on) or near(x.logged_on))), None)
    if s is None:
        s = Stub(user_id=user.id, title=film['title'][:200], title_key=key, seen_on=day, source=source, **how)
        db.session.add(s)
    elif diary and s.source != 'post':
        s.source = source
    if diary:
        s.logged_on = s.logged_on or day
    s.year, s.tmdb_id = s.year or film.get('year'), s.tmdb_id or film.get('tmdb_id')
    for col in ('rating', 'liked', 'rewatch', 'review', 'link') if log else ():
        old, new = getattr(s, col), log.get(col)
        cut_short = col == 'review' and old and new and old.startswith(new.rstrip('.…')[:200])
        if new is not None and (old is None or source == 'post' and not cut_short):
            setattr(s, col, new)
    db.session.flush()
    return s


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
        Showtime.start_time >= day - timedelta(days=1), Showtime.start_time < day + timedelta(days=1))))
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


def from_diary(user, new=(), sure=False):
    from app import save_twice_ok
    save_twice_ok(lambda: _from_diary(user, new, sure))    # (Filmlinkd may post the same film as it's read)


def _from_diary(user, new, sure):
    """After a diary was read: a stub for each film in it that has none, and what's known
    about the ones that do. `new`: the guids that weren't in it before. `sure`: they chose "always", so a screening that fits is a check-in without
    asking; otherwise "Did you make it?" does that."""
    from app import LetterboxdEntry, Stub
    have = {(s.title_key, s.logged_on): s for s in Stub.query.filter_by(user_id=user.id)}
    todo = []
    for e in LetterboxdEntry.query.filter_by(user_id=user.id).order_by(LetterboxdEntry.watched_on, LetterboxdEntry.id):
        s = have.get((title_key(e.title), e.watched_on))
        if s is None or (e.tmdb_id and not s.tmdb_id):     # (read from a post first: the diary knows which film it is)
            todo.append(e)
    films = [{'title': e.title, 'year': e.year, 'tmdb_id': e.tmdb_id, 'watched_on': e.watched_on} for e in todo]
    for e, film, shows in zip(todo, films, letterboxd.playing(user, films)):
        s = put(user, film, e.watched_on, 'letterboxd', club_id=user.letterboxd_club_id,
                log={'rating': e.rating, 'rewatch': e.rewatch, 'review': e.review or None, 'link': e.link})
        if sure and e.guid in new:
            settle(user, s, e.review or '', shows)
        elif not s.told and s.place != 'theatre' and e.status == 'unmatched':
            s.place = None if shows else 'home'


def not_here(user, entries):
    """They say these diary entries weren't at one of our theatres. Caller commits."""
    from app import Stub
    those = {(title_key(e.title), e.watched_on) for e in entries}
    for s in Stub.query.filter_by(user_id=user.id, told=False) if those else ():
        if (s.title_key, s.logged_on) in those:
            s.place = 'home'


def forget(user):
    """Their Letterboxd was disconnected: what only the diary said goes. Everything goes when
    an admin had connected it, since it may be someone else's. Caller commits."""
    from app import Stub
    q = Stub.query.filter_by(user_id=user.id)
    if user.letterboxd_club_id:
        drop(q.filter_by(club_id=user.letterboxd_club_id).all(), all_of_them=True)
    else:
        drop(q.filter_by(source='letterboxd').all())


def claim(user):
    """"It's mine": what an admin's guess counted in one club counts in all of theirs."""
    from app import Stub
    Stub.query.filter_by(user_id=user.id, club_id=user.letterboxd_club_id).update({'club_id': None})


def drop(rows, all_of_them=False):
    """These never happened. Posts about them stay known, about nobody's film. One an admin
    took off stays, off: reading the diary again mustn't bring it back. (`all_of_them`: that
    goes too, since it was never theirs.) Caller commits."""
    from app import _utcnow_naive, db, MemberEdit, StubPost
    edits = _edits(rows) if rows else []
    for e in edits if all_of_them else ():
        e.undone_at = _utcnow_naive()
    kept = set() if all_of_them else {e.stub_id for e in edits}
    rows = [s for s in rows if s.id not in kept]
    for model in (StubPost, MemberEdit) if rows else ():
        model.query.filter(model.stub_id.in_([s.id for s in rows])).update({'stub_id': None}, synchronize_session='fetch')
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
            day = min(read['watched_on'] or _last_time(user, film, today) or today, today)
            got['stub'] = put(user, film, day, 'post', log={**read, 'review': (not read['spoilers'] and read['review']) or None}, club_id=user.letterboxd_club_id)
            post.stub = got['stub']
    save_twice_ok(save)
    s = got['stub']
    if s is None or s.undone_at or s.id in taken_off([s], group.id):
        return None
    settle(user, s, read['review'], at=sent)
    db.session.commit()
    return facts(db.session.get(Stub, s.id), group)


def adopt(user):
    """What Filmlinkd posted about their Letterboxd before anyone knew it was theirs: when they
    connect it, when they say it's theirs, and each day (they may have joined a club since). Commits."""
    from app import Group, GroupMembership, StubPost, db
    if user.letterboxd_checkin == 'never' or not user.letterboxd_username:
        return
    clubs = {user.letterboxd_club_id} if user.letterboxd_club_id else {
        m.group_id for m in GroupMembership.query.filter_by(user_id=user.id, status='active')}
    for p in StubPost.query.filter(StubPost.stub_id.is_(None), StubPost.read_json.isnot(None), StubPost.group_id.in_(clubs),
                                   db.func.lower(StubPost.username) == user.letterboxd_username.lower()).order_by(StubPost.created_at).all():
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


def _last_time(user, film, today):
    """The day they last watched it, for a review with no date on it."""
    from app import Stub
    s = (Stub.query.filter(Stub.user_id == user.id, Stub.logged_on.isnot(None), Stub.title_key == title_key(film['title']),
                           Stub.seen_on >= today - SAME_FILM).order_by(Stub.seen_on.desc()).first())
    return s.logged_on if s else None


def facts(stub, group):
    """What the bot's reactions say (bot/stub_emoji.py): {place, theatre (its slug, if we list
    it), format, midnight, first (in the club to see it), ask (only they know where)}."""
    at = screenings_of([stub], group.id).get(stub.id)
    place = 'theatre' if at else stub.place
    theatre = at.theatre if at else stub.theatre
    return {'place': place, 'theatre': theatre.slug if theatre else None,
            'format': (format_of(at.format_label) or format_of(at.event_label)) if at else stub.format,
            'midnight': bool(at and (at.start_time.time() >= MIDNIGHT or at.start_time.hour < 4)),
            'first': place == 'theatre' and _first(stub, group), 'ask': not place}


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
    """A reaction on a post, put on or taken off. `what`: 'theatre' 🎟️ | 'home' 🏠.
    By the person whose film it is: where they watched it. By anyone else, 🎟️ on one that was
    at a theatre: they were there too. Returns {facts, which: [screenings to pick from] or
    None}, or None when it means nothing. Commits."""
    from app import db
    _, s = post_of(group, message_id)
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
            _leave(user, at)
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


def _leave(user, showtime):
    """They weren't at this one after all."""
    from app import RSVP, set_attendance
    if showtime:
        planned = RSVP.query.filter_by(user_id=user.id, showtime_id=showtime.id, status='going').first()
        set_attendance(user, showtime.id, 'missed' if planned else None, 'tap')


def options(user, stub, shows=None, day=None):
    """The screenings of ours it could have been, for the form and the bot's question."""
    from app import _screening_item
    shows = letterboxd.playing(user, [{**stub.film, 'watched_on': day or stub.seen_on}])[0] if shows is None else shows
    return [_screening_item(s) for s in shows][:20]


def messages_gone(message_ids):
    """Posts deleted in Discord. A film only a post said goes with it; one that's in their
    diary too stays. Commits."""
    from app import db, LetterboxdEntry, StubPost
    posts = StubPost.query.filter(StubPost.message_id.in_([str(m) for m in message_ids][:200])).all()
    stubs = {p.stub for p in posts if p.stub}
    for p in posts:
        db.session.delete(p)
    db.session.flush()
    drop([s for s in stubs if s.source == 'post' and not s.told and not StubPost.query.filter_by(stub_id=s.id).first()
          and s.title_key not in {title_key(e.title) for e in LetterboxdEntry.query.filter_by(user_id=s.user_id, watched_on=s.logged_on)}])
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
            'off': bool(stub.undone_at)}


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
            _leave(user, at)
        stub.undone_at = _utcnow_naive() if where == 'off' else None
        db.session.commit()
        return
    day = read_day(data['seen_on'], places.person_now(user).date()) if data.get('seen_on') else stub.seen_on
    if day != stub.seen_on and Stub.query.filter_by(user_id=user.id, title_key=stub.title_key, seen_on=day).first():
        raise Refused('That film is on your list for that day already.', 409)
    sid, show = _as_int(where), None
    if not sid and where not in WHERE:
        raise Refused('At home, or at a theatre?')
    theatre, name = _theatre(data.get('theatre')) if where == 'theatre' else (None, None)
    if sid or theatre:
        shows = letterboxd.playing(user, [{**stub.film, 'watched_on': day}])[0]
        show = next((s for s in shows if s.id == sid), None) if sid else letterboxd.usual(shows).get(theatre.id)
        if sid and not show:
            raise Refused("That screening wasn't of this film that day. Pick another.", 409)
    if at and at != show:
        _leave(user, at)
    stub.seen_on, stub.told, stub.place, stub.undone_at = day, True, 'home' if where == 'home' else 'theatre', None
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
