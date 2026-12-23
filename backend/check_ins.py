"""Who went to what, as a club counts it: the one place that reads check-ins.
(Films watched anywhere else, at home or at a theatre we don't list: stubs.py.)

A check-in (Attendance) is the person's own and counts in every club they're in.
Two things count in one club only:
  what its admins said      a watch they added to someone's history, or took off it
                            (MemberEdit; the person's own check-in isn't touched)
  an unanswered diary       check-ins from a Letterboxd its admin connected, until
                            the person says it's theirs (source 'lb_admin')

An admin's "they weren't there" stands whatever the person says since; their "they
were" stands until the person says they didn't go.
"""
from datetime import datetime

from once import once

WATCHES = ('watch', 'watch_off')           # MemberEdit kinds about a check-in


def by_admins(user_ids, group_id=None, showtime_id=None):
    """{(club, person, screening): the MemberEdit that stands} (the last not undone);
    without a club, in the ones each person is in."""
    return once(('by_admins', frozenset(user_ids), group_id, showtime_id), lambda: _by_admins(user_ids, group_id, showtime_id))


def _by_admins(user_ids, group_id, showtime_id):
    from app import db, GroupMembership, MemberEdit
    q = MemberEdit.query.filter(MemberEdit.kind.in_(WATCHES), MemberEdit.undone_at.is_(None), MemberEdit.stub_id.is_(None),      # (stubs.py has those)
                                MemberEdit.user_id.in_(list(user_ids)))
    if group_id:
        q = q.filter(MemberEdit.group_id == group_id)
    else:
        q = q.join(GroupMembership, db.and_(GroupMembership.group_id == MemberEdit.group_id, GroupMembership.status == 'active',
                                            GroupMembership.user_id == MemberEdit.user_id))
    if showtime_id:
        q = q.filter(MemberEdit.showtime_id == showtime_id)
    return {(e.group_id, e.user_id, e.showtime_id): e for e in q.order_by(MemberEdit.id)}


def answers(user_ids, group_id=None, showtime_id=None, since=None, films=False):
    """Everyone's answers, went or missed, as this club counts them: rows with
    user_id, showtime_id, status, answered_at and showtime (an Attendance, or the
    MemberEdit that stands over it). `since`: only ones given since (UTC). `films`:
    the screening and film will be read too.

    Without a club, all of theirs together: what an admin added in one counts, and
    what one took off is gone only when no club of theirs counts it."""
    user_ids = list(user_ids)
    return list(once(('answers', frozenset(user_ids), group_id, showtime_id, since, films),
                     lambda: _answers(user_ids, group_id, showtime_id, since, films))) if user_ids else []


def _answers(user_ids, group_id, showtime_id, since, films):
    from app import db, Attendance, Showtime, User
    q = Attendance.query.filter(Attendance.user_id.in_(user_ids), Attendance.status.isnot(None))
    if showtime_id:
        q = q.filter(Attendance.showtime_id == showtime_id)
    if since:
        q = q.filter(Attendance.answered_at >= since)
    if films:
        q = q.options(db.joinedload(Attendance.showtime).options(db.joinedload(Showtime.movie), db.joinedload(Showtime.theatre)))
    rows = {(a.user_id, a.showtime_id): a for a in q}
    if group_id and any(a.source == 'lb_admin' for a in rows.values()):
        elsewhere = {uid for (uid,) in db.session.query(User.id).filter(
            User.id.in_(user_ids), User.letterboxd_club_id.isnot(None), User.letterboxd_club_id != group_id)}
        rows = {k: a for k, a in rows.items() if not (a.source == 'lb_admin' and a.user_id in elsewhere)}

    said = {}                                             # (person, screening) -> what each club's admins say
    for (_, uid, sid), e in by_admins(user_ids, group_id, showtime_id).items():
        said.setdefault((uid, sid), []).append(e)
    clubs = _how_many_clubs({uid for uid, _ in said}) if said and not group_id else {}
    for key, edits in said.items():
        own, added = rows.get(key), next((e for e in edits if e.status == 'went'), None)
        if not added and len(edits) >= clubs.get(key[0], 1):
            rows[key] = edits[-1]                         # off everywhere
        elif added and (not own or (own.status == 'missed' and not _since(own, added))):
            rows[key] = added
    return [r for r in rows.values() if not since or (r.answered_at and r.answered_at >= since)]


def went(user_ids, group_id=None, **how):
    """`answers`, only the ones who went."""
    return [r for r in answers(user_ids, group_id, **how) if r.status == 'went']


def shown_in(group_id, rows):
    """Of these, the ones a club may see. A check-in for a plan made in another club
    never gives that plan away: it shows if the plan was made here too, or there
    was none (logged directly). What this club's own admins said always does."""
    from app import RSVP
    if not rows:
        return []
    said = by_admins({r.user_id for r in rows}, group_id)
    clubs = {}
    for r in RSVP.query.filter(RSVP.user_id.in_({r.user_id for r in rows}), RSVP.showtime_id.in_({r.showtime_id for r in rows})):
        clubs.setdefault((r.user_id, r.showtime_id), set()).add(r.group_id)
    return [r for r in rows if (group_id, r.user_id, r.showtime_id) in said
            or group_id in clubs.get((r.user_id, r.showtime_id), {group_id})]


def at(group_id, showtime_id):
    """The members of a club who went to a screening, as that club may see it."""
    def everyone():
        from app import member_ids
        out = {}
        for r in shown_in(group_id, went(member_ids(group_id), group_id)):
            out.setdefault(r.showtime_id, []).append(r)
        return out
    return once(('at', group_id), everyone).get(showtime_id, [])


def off(user_ids, group_id=None, showtime_id=None):
    """{(person, screening)} an admin took off (in the club, or in every one they're in)."""
    from app import MemberEdit
    return {(r.user_id, r.showtime_id) for r in answers(user_ids, group_id, showtime_id) if isinstance(r, MemberEdit) and r.status == 'missed'}


def in_order(rows):
    """In the order they said so."""
    return sorted(rows, key=lambda r: (r.answered_at or datetime.min, r.id))


def _since(own, edit):
    return bool(own.answered_at and own.answered_at > edit.created_at)


def _how_many_clubs(user_ids):
    from app import db, GroupMembership
    return dict(db.session.query(GroupMembership.user_id, db.func.count(GroupMembership.id)).filter(
        GroupMembership.user_id.in_(user_ids), GroupMembership.status == 'active').group_by(GroupMembership.user_id).all())
