""""Did you go?" and watch history: what's waiting for an answer, what you saw, who may see it, and
how two members compare. Check-ins themselves are check_ins.py's."""
from datetime import timedelta

from flask import jsonify

import check_ins
import places
import stubs
from app import (_as_int, _utcnow_naive, Attendance, db, GroupMembership, Movie, RSVP, save_twice_ok, Showtime,
                 Watchlist)
from screenings import next_showings

ATTENDANCE_ASK_AFTER = timedelta(hours=2)   # ask once a screening has been over this long
ATTENDANCE_LOOKBACK = timedelta(days=7)     # ...but never about anything older


def _screening_end(s):
    return s.end_time or s.start_time + timedelta(minutes=(s.movie.runtime_minutes or 120) + 20)


def pending_attendance(user, include_prompted=True):
    """Screenings `user` RSVP'd going to that ended 2h+ ago, within the past
    week, and they haven't said whether they made it — oldest first.
    include_prompted=False leaves out ones the bot already asked about."""
    now = places.person_now(user)
    rsvps = places.started(RSVP.query.join(Showtime, RSVP.showtime_id == Showtime.id)
                           .filter(RSVP.user_id == user.id, RSVP.status == 'going',
                                   Showtime.is_cancelled.isnot(True),
                                   Showtime.start_time >= now - ATTENDANCE_LOOKBACK)).order_by(Showtime.start_time).all()
    answered = {a.showtime_id for a in check_ins.answers([user.id])} if rsvps else set()
    asked = {a.showtime_id for a in Attendance.query.filter(
        Attendance.user_id == user.id, Attendance.prompted_at.isnot(None))} if rsvps and not include_prompted else set()
    out, seen = [], set()
    for r in rsvps:
        s = r.showtime
        if s.id in seen or _screening_end(s) + ATTENDANCE_ASK_AFTER > places.now_at(s.theatre):
            continue
        seen.add(s.id)
        if s.id in answered or s.id in asked:
            continue
        out.append(s)
    return out


def attended_showtime_ids(user_id, group_ids=None):
    """Screenings someone saw: confirmed 'went', plus past 'going' RSVPs they
    haven't answered about, minus any they said they missed. group_ids limits
    which groups' RSVPs count (confirmed answers are personal and always do)."""
    return attended_by([user_id], group_ids)[user_id]


def attended_by(user_ids, group_ids=None):
    """{uid: showtime ids}: attended_showtime_ids for several people at once. Several
    groups: what any of them counts."""
    out = {uid: set() for uid in user_ids}
    for gid in group_ids or [None]:
        ids = {uid: set() for uid in out}
        q = places.started(db.session.query(RSVP.user_id, RSVP.showtime_id).join(Showtime, RSVP.showtime_id == Showtime.id)
                           .filter(RSVP.user_id.in_(list(ids)), RSVP.status == 'going', Showtime.is_cancelled.isnot(True)))
        if group_ids is not None:
            q = q.filter(RSVP.group_id.in_([gid] if gid else []))
        for uid, sid in q:
            ids[uid].add(sid)
        for a in check_ins.answers(ids, gid):
            (ids[a.user_id].add if a.status == 'went' else ids[a.user_id].discard)(a.showtime_id)
        for uid in out:
            out[uid] |= ids[uid]
    return out


def _screening_item(s, status=None):
    return {'showtime_id': s.id, 'title': s.movie.title, 'start_time': s.start_time.isoformat(),
            'starts_at': places.starts_at(s),
            'theatre': s.theatre.short_name or s.theatre.name, 'theatre_slug': s.theatre.slug,
            'theatre_color': s.theatre.color, 'format_label': s.format_label,
            'poster_url': s.movie.poster_url, 'status': status}


def set_attendance(user, showtime_id, status, source, at=None):
    """Record 'went' / 'missed', or None to clear. `at`: when they said so, if not now.
    Returns (showtime, error)."""
    showtime = db.session.get(Showtime, _as_int(showtime_id))
    if not showtime:
        return None, (jsonify({'error': 'Screening not found'}), 404)
    if not places.has_started(showtime):
        return None, (jsonify({'error': "That screening hasn't happened yet"}), 400)
    if status not in ('went', 'missed', None):
        return None, (jsonify({'error': 'status must be went, missed, or null'}), 400)
    if check_ins.off([user.id], showtime_id=showtime.id) or (status == 'went' and stubs.refused(user, showtime)):
        return None, (jsonify({'error': 'A club admin took this one off your stubs. Ask them if that\'s wrong.',
                               'code': 'taken_off'}), 403)

    if status is None and any(e.status == 'went' for e in check_ins.by_admins([user.id], showtime_id=showtime.id).values()):
        status = 'missed'                                 # an admin added it: "not that one" is an answer

    def save():
        row = Attendance.query.filter_by(user_id=user.id, showtime_id=showtime.id).first()
        if status is None:
            if row and row.prompted_at:
                row.status = row.answered_at = None   # keep the "already asked" marker
            elif row:
                db.session.delete(row)
        else:
            row = row or Attendance(user_id=user.id, showtime_id=showtime.id)
            if row.status != status or not row.answered_at:        # saying it again doesn't move when you checked in
                row.source, row.answered_at = source, at or _utcnow_naive()
            elif row.source == 'lb_admin':                          # …but it's their word now, not a diary's
                row.source = source
            row.status = status
            db.session.add(row)
    save_twice_ok(save)
    return showtime, None


def history_items(target, viewer_is_target, group_ids=None):
    """A member's watch history, newest first. Your own also lists screenings
    you marked as missed, so you can correct them."""
    seen = attended_showtime_ids(target.id, group_ids)
    clubs = group_ids or [None]
    answers = {a.showtime_id: a.status for g in clubs for a in check_ins.answers([target.id], g)}
    answers.update({sid: 'went' for sid in seen & answers.keys()})        # one club's no isn't another's
    ids = seen | ({sid for sid, st in answers.items() if st == 'missed'} if viewer_is_target else set())
    showtimes = (Showtime.query.filter(Showtime.id.in_(ids)).order_by(Showtime.start_time.desc()).limit(200).all()
                 if ids else [])
    # 'went' = confirmed; 'going' = RSVP'd and never said otherwise
    off = {sid for g in clubs for _, sid in check_ins.off([target.id], g)} - seen if viewer_is_target else ()
    return [{**_screening_item(s, answers.get(s.id) or 'going'), **({'taken_off': True} if s.id in off else {})} for s in showtimes]


def viewable_groups(viewer, target):
    """Groups whose RSVPs `viewer` may see for `target`: all their own when it's
    themselves, otherwise the active groups they share. None = no access."""
    mine = {m.group_id for m in GroupMembership.query.filter_by(user_id=viewer.id, status='active')}
    if viewer.id == target.id:
        return mine
    shared = mine & {m.group_id for m in GroupMembership.query.filter_by(user_id=target.id, status='active')}
    return shared or None


def upcoming_rsvps(user, group_ids, personal=False):
    """[(showtime, 'going'|'maybe')] for upcoming RSVPs in these groups (and,
    for your own list, your personal ones), soonest first; one per screening,
    'going' winning if they disagree."""
    if not group_ids and not personal:
        return []
    in_scope = RSVP.group_id.in_(list(group_ids or []))
    if personal:
        in_scope = db.or_(in_scope, RSVP.group_id.is_(None))
    rows = places.upcoming(RSVP.query.join(Showtime, RSVP.showtime_id == Showtime.id)
                           .filter(RSVP.user_id == user.id, RSVP.status.in_(('going', 'maybe')),
                                   in_scope, Showtime.is_cancelled.isnot(True))).order_by(Showtime.start_time).all()
    best = {}
    for r in rows:
        if best.get(r.showtime_id, (None, None))[1] != 'going':
            best[r.showtime_id] = (r.showtime, r.status)
    return sorted(best.values(), key=lambda pair: pair[0].start_time)


def compare_members(me, other, group_ids):
    """Where two members line up — to coordinate outings:
      both_want   — films on both watchlists (with the next showing),
      both_going  — upcoming screenings both RSVP'd to,
      they_go_you_want — screenings they're going to that are on your watchlist,
      you_go_they_want — screenings you're going to that are on theirs,
      seen_together — screenings you both saw."""
    my_wl = {w.movie_id for w in Watchlist.query.filter_by(user_id=me.id)}
    their_wl = {w.movie_id for w in Watchlist.query.filter_by(user_id=other.id)}
    mine = {s.id: (s, st) for s, st in upcoming_rsvps(me, group_ids)}
    theirs = {s.id: (s, st) for s, st in upcoming_rsvps(other, group_ids)}

    both_movies = my_wl & their_wl
    nxt = next_showings(both_movies)
    movies = {m.id: m for m in Movie.query.filter(Movie.id.in_(list(both_movies)))} if both_movies else {}
    both_want = sorted(({'movie': {'id': mid, 'title': movies[mid].title, 'release_year': movies[mid].release_year},
                         'next': _screening_item(nxt[mid]) if mid in nxt else None}
                        for mid in both_movies if mid in movies),
                       key=lambda i: (i['next'] is None, i['next']['start_time'] if i['next'] else i['movie']['title']))

    def items(pairs):
        return [_screening_item(s, st) for s, st in sorted(pairs, key=lambda p: p[0].start_time)]

    seen = attended_showtime_ids(me.id, group_ids) & attended_showtime_ids(other.id, group_ids)
    seen_rows = (Showtime.query.filter(Showtime.id.in_(seen)).order_by(Showtime.start_time.desc()).limit(50).all()
                 if seen else [])
    return {
        'name': other.name,
        'both_want': both_want,
        'both_going': items(theirs[sid] for sid in theirs if sid in mine),
        'they_go_you_want': items(p for sid, p in theirs.items() if sid not in mine and p[0].movie_id in my_wl),
        'you_go_they_want': items(p for sid, p in mine.items() if sid not in theirs and p[0].movie_id in their_wl),
        'seen_together': [_screening_item(s, 'went') for s in seen_rows],
        'taste': __import__('taste').match(me, other),           # R13, only if they show their taste
    }
