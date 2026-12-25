"""What a club's admin can change for a member, on the site (Edit, on Members or on
their own page) and in Discord (Edit member on a profile, or the Apps menu):

  letterboxd      connect their Letterboxd diary. It counts in this club only,
                  until they say it's theirs; they can say it isn't at any time.
                  One they connected themselves can't be replaced, even by
                  disconnecting it first.
  letterboxd_off  disconnect it (someone else's diary, or a mistake)
  watch           add a screening to their stubs here
  watch_off       take one off here. It stays off: neither they nor their diary
                  can put it back (Undo does). Neither touches their own check-in
                  or what another club counts (check_ins.py). A film from anywhere
                  else (stubs.py) is taken off the same way.
  kernels         give some or take some back, with a reason (not to yourself)
  role, name      their role, and what they go by in this club

Nothing else of theirs is an admin's to change: email, sign-in, notifications,
privacy, ratings and watchlist stay their own.

One is made without an admin: when Filmlinkd posts about a Letterboxd nobody has connected
and it has exactly one member's name, it's connected for them (`from_posts`), on the same
terms: this club only, and "Not my account" undoes it for good.

Every change is a MemberEdit row, listed for the admin (on the member) and for the
member (in their settings), and can be undone. The member hears about it the next
time they're here: in the bell, or in a private reply when they next use the bot.
It's never emailed, pushed or sent as a DM.
"""
import json
import re
import types
import unicodedata
from contextlib import nullcontext
from datetime import date, timedelta

import check_ins
import club_names
import club_news
import letterboxd
import places
import stubs
from refused import Refused

KINDS = ('letterboxd', 'letterboxd_off', 'watch', 'watch_off', 'kernels', 'role', 'name')
THEIRS = ('letterboxd', 'name')          # what the member can undo themselves
KERNELS_MAX = 100                        # in one go
PER_DAY = 200                            # changes one admin can make
READS_PER_HOUR = 40                      # diaries one admin can look up (an evening of connecting the whole club)
SHOWN = 30                               # changes listed
WATCH_BACK = timedelta(days=120)         # how far back "add a watch" looks
ONLY_THEY = "Only they can connect one now: in Settings, or with /profile in Discord."      # and not why: another club may have
NOT_THERE = "That one isn't in their stubs here."


# ─── Who ──────────────────────────────────────────────────────────────────────

def member_of(group, user_id):
    """(the member, their membership) — an active one with an account. Raises Refused."""
    from app import GroupMembership
    m = GroupMembership.query.filter_by(user_id=user_id, group_id=group.id, status='active').first()
    if not m or not m.user or not m.user.is_active or m.user.is_guest:
        raise Refused('Member not found', 404)
    return m.user, m


def apply(admin, group, user_id, data, via):
    """One change, from either place: {do: a kind (or 'undo'), …}. `admin` has been
    checked. Returns the MemberEdit. A film an admin adds or puts back is never news in the channel."""
    from app import _as_int, too_many
    user, membership = member_of(group, user_id)
    do = data.get('do')
    if do not in (*KINDS, 'undo'):
        raise Refused('Unknown change')
    if too_many('edit members', admin.id, PER_DAY, 86400):
        raise Refused("That's a lot of changes for one day. Try again tomorrow.", 429)
    with club_news.quietly(user) if do in ('undo', *check_ins.WATCHES) else nullcontext():
        return _apply(admin, group, user, membership, do, data, via)


def _apply(admin, group, user, membership, do, data, via):
    from app import _as_int
    if do == 'undo':
        return undo(admin, edit_in(group, user, _as_int(data.get('edit_id'))))
    stub = _as_int(data.get('stub_id')) if do in check_ins.WATCHES else None
    if do == 'watch' and (off := _stub_off(group, user, stub) if stub else _took_off(group, user, _as_int(data.get('showtime_id')))):
        return undo(admin, off)                          # putting back one an admin took off: as it was
    how = {'letterboxd': lambda: connect(admin, group, user, data.get('username')),
           'letterboxd_off': lambda: disconnect(group, user),
           'watch': lambda: add_watch(group, user, _as_int(data.get('showtime_id'))),
           'watch_off': lambda: take_film(group, user, stub) if stub else take_watch(group, user, _as_int(data.get('showtime_id'))),
           'kernels': lambda: give(admin, user, data.get('amount'), data.get('note')),
           'role': lambda: set_role(membership, data.get('role')),
           'name': lambda: set_name(membership, data.get('name'))}[do]
    return _log(admin, group, user, do, via, how())


def _log(admin, group, user, kind, via, change):
    """Write it down and tell them. Commits."""
    from app import db, MemberEdit
    e = MemberEdit(group_id=group.id, user_id=user.id, actor_id=admin.id if admin else None, kind=kind, via=via, **change)
    db.session.add(e)
    db.session.flush()
    _tell(e, admin)
    db.session.commit()
    return e


def edit_in(group, user, edit_id):
    from app import MemberEdit
    e = MemberEdit.query.filter_by(id=edit_id, group_id=group.id, user_id=user.id).first() if edit_id else None
    if not e:
        raise Refused("That change isn't there anymore.", 404)
    return e


# ─── The changes: each returns what the log keeps ─────────────────────────────

def _theirs_was_taken_off(user):
    """An admin disconnected the one they'd connected themselves, and they haven't
    connected one since: an admin doesn't get to pick the next."""
    from app import MemberEdit
    e = MemberEdit.query.filter_by(user_id=user.id, kind='letterboxd_off', new='own').order_by(MemberEdit.id.desc()).first()
    return bool(e and not user.letterboxd_username and not (user.letterboxd_synced_at and user.letterboxd_synced_at > e.created_at))


def connect(admin, group, user, raw):
    from app import MemberEdit, db
    if admin.id == user.id:
        raise Refused("That's you. Connect your own in Settings, or with /profile in Discord.")
    name = letterboxd.clean_username(raw)
    has = user.letterboxd_username or ''
    same = name and has.lower() == name.lower()
    if user.letterboxd_club_id not in (None, group.id) or _theirs_was_taken_off(user):
        raise Refused(ONLY_THEY, 409)
    if has and not user.letterboxd_club_id and not same:
        raise Refused(f'They put in @{has} themselves, so only they can change it.', 409)
    if same and user.letterboxd_sync:
        raise Refused(f"They're already connected to @{has}.", 409)
    if name and MemberEdit.query.filter(MemberEdit.user_id == user.id, MemberEdit.kind == 'letterboxd',
                                        db.func.lower(MemberEdit.new) == name.lower(), MemberEdit.undone_by == user.id).first():
        raise Refused(f"They said @{name} isn't theirs.", 409)
    name, entries = letterboxd.find(raw, user, admin, READS_PER_HOUR)
    if user.letterboxd_club_id:                          # this club's admin had connected another
        letterboxd.unlink(user)
        _drop_question(user, group)
    letterboxd.link(user, name, entries, club_id=group.id)
    return {'old': has or None, 'new': name}


def whose_letterboxd(group, admin):
    """Who has one connected in this club, for its admins to do the rest: {connected: {Discord id: username}, only_they: the Discord
    ids of those `admin` can't do it for, out: of those in the server who aren't in the club (they left, or were taken out), names: the Letterboxds in Filmlinkd's posts that are nobody's yet (stubs.strangers)}.
    By Discord id: most of a server has never used the bot, so the bot says who the others are."""
    from app import GroupMembership, User, active_members, db
    on, only_they = {}, []
    for user in (m.user for m in active_members(group.id) if m.user.discord_user_id and not m.user.is_guest):
        if user.letterboxd_sync and user.letterboxd_username and user.letterboxd_club_id in (None, group.id):
            on[user.discord_user_id] = user.letterboxd_username
        elif user.id == admin.id or user.letterboxd_club_id not in (None, group.id) or _theirs_was_taken_off(user):
            only_they.append(user.discord_user_id)
    out = [d for (d,) in db.session.query(User.discord_user_id).join(GroupMembership, GroupMembership.user_id == User.id).filter(
        GroupMembership.group_id == group.id, GroupMembership.status != 'active', User.discord_user_id.isnot(None))]
    return {'connected': on, 'only_they': only_they, 'out': out, 'names': stubs.strangers(group)}


def from_posts(group, username, shown):
    """Filmlinkd posted about a Letterboxd nobody here has connected. If it has the name of
    one member, and only one, it's theirs: connected, and they're told (in their bell, or the
    next time they use the bot). Returns the member, or None."""
    from app import db, User
    user = _namesake(group, username, shown)
    if not user:
        return None
    try:
        name, entries = letterboxd.find(username, user, types.SimpleNamespace(id=f'club {group.id}'), READS_PER_HOUR)
    except Refused:                                      # someone has it, or Letterboxd isn't answering: another time
        return None
    # Letterboxd took a moment, and the next post may be here already: only one of them connects it.
    won = User.query.filter(User.id == user.id, db.or_(User.letterboxd_username.is_(None), User.letterboxd_username == '')).update(
        {'letterboxd_username': name, 'letterboxd_sync': True, 'letterboxd_club_id': group.id}, synchronize_session=False)
    db.session.commit()
    db.session.refresh(user)
    if won:
        _log(None, group, user, 'letterboxd', 'filmlinkd', {'new': name})
        letterboxd.link(user, name, entries, club_id=group.id)
    return stubs.member_with(group, username)


def _namesake(group, username, shown):
    """The member this Letterboxd is named after: by its username, else by the name shown on
    it. Only someone who's never had one here: who disconnected theirs, or said "not mine",
    isn't given another."""
    from app import MemberEdit, active_members
    plain = lambda s: re.sub(r'[^a-z0-9]', '', unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode().lower())
    members = [m for m in active_members(group.id) if m.user.is_active and not m.user.is_guest]
    names = {m.user: {plain(n) for n in (m.user.discord_username, m.user.own_name, m.club_name)} for m in members}
    for wanted in (plain(username), plain(shown)):
        those = [u for u, theirs in names.items() if len(wanted) > 1 and wanted in theirs]
        if those:
            u = those[0]
            had = u.letterboxd_username or u.letterboxd_synced_at or MemberEdit.query.filter(
                MemberEdit.user_id == u.id, MemberEdit.kind.in_(('letterboxd', 'letterboxd_off'))).first()
            return u if len(those) == 1 and not had else None
    return None


def disconnect(group, user):
    """Someone connected a diary that isn't theirs, or an admin got it wrong."""
    name = user.letterboxd_username
    if not name or user.letterboxd_club_id not in (None, group.id):
        raise Refused('They have no Letterboxd connected.', 404)
    theirs = not user.letterboxd_club_id
    letterboxd.unlink(user)
    _drop_question(user, group)
    return {'old': name, 'new': 'own' if theirs else None}


def _in_history(group, user, showtime_id):
    """Is it in the history this club sees (`watches`)?"""
    from app import attended_by
    if showtime_id not in attended_by([user.id], {group.id})[user.id]:
        return False
    said = check_ins.answers([user.id], group.id, showtime_id)          # none: a plan they made here
    return not said or bool(check_ins.shown_in(group.id, said))


def _took_off(group, user, showtime_id):
    e = check_ins.by_admins([user.id], group.id, showtime_id).get((group.id, user.id, showtime_id)) if showtime_id else None
    return e if e and e.kind == 'watch_off' else None


def add_watch(group, user, showtime_id):
    from app import Showtime
    if not showtime_id or not _past(group).filter(Showtime.id == showtime_id).first():
        raise Refused("That isn't a past screening at one of the club's theatres.", 404)
    if check_ins.shown_in(group.id, check_ins.went([user.id], group.id, showtime_id=showtime_id)):
        raise Refused("That one's in their stubs already.", 409)          # (a plan isn't: this says they went)
    return {'showtime_id': showtime_id}


def take_watch(group, user, showtime_id):
    if not showtime_id or not _in_history(group, user, showtime_id):
        raise Refused(NOT_THERE, 404)                    # the same for one they only have in another club
    return {'showtime_id': showtime_id}


def _stub_off(group, user, stub_id):
    from app import MemberEdit
    return (MemberEdit.query.filter_by(group_id=group.id, user_id=user.id, stub_id=stub_id, kind='watch_off', undone_at=None)
            .order_by(MemberEdit.id.desc()).first())


def take_film(group, user, stub_id):
    s = next((s for s in stubs.seen([user.id], group.id) if s.id == stub_id and s.source != 'export'), None)
    if not s:
        raise Refused(NOT_THERE, 404)
    return {'stub_id': s.id, 'old': s.title, 'new': s.seen_on.isoformat()}      # in words too: the film can go


def give(admin, user, amount, note):
    if admin.id == user.id:
        raise Refused("You can't give yourself kernels. Another admin can.")
    try:
        amount = int(amount)
    except (TypeError, ValueError):
        raise Refused('How many kernels? A whole number, like 5 or -5.')
    if not amount or abs(amount) > KERNELS_MAX:
        raise Refused(f'Between 1 and {KERNELS_MAX} kernels at a time, to give or take back.')
    note = ' '.join(str(note or '').split())[:140]
    if not note:
        raise Refused('Say what it’s for. They see it too.')
    return {'amount': amount, 'note': note}


def set_role(membership, role):
    from app import ROLES
    from routes.clubs import _is_last_admin
    if role not in ROLES:
        raise Refused('Unknown role')
    if role != 'admin' and _is_last_admin(membership):
        raise Refused('A club needs at least one admin. Make someone else an admin first.', code='last_admin')
    if role == membership.role:
        raise Refused("That's their role already.", 409)
    old, membership.role = membership.role, role
    return {'old': old, 'new': role}


def set_name(membership, name):
    from app import GroupMembership
    name = ' '.join(str(name or '').split())[:40] or None
    if name == membership.user.own_name:
        name = None
    if name == membership.club_name:
        raise Refused("That's what they go by already.", 409)
    if name and any((m.club_name or m.user.own_name or '').casefold() == name.casefold() for m in GroupMembership.query.filter_by(
            group_id=membership.group_id, status='active') if m.id != membership.id and m.user):
        raise Refused(f'Someone else in the club goes by {name}.', 409)
    old, membership.club_name = membership.club_name, name
    club_names.changed()
    return {'old': old, 'new': name}


# ─── Undo ─────────────────────────────────────────────────────────────────────

CHANGED_SINCE = "That's been changed again since, so there's nothing to undo."


def undo(who, e):
    """Put back what it was. An admin can undo any change; the member can undo their
    name and a diary that isn't theirs (`theirs_to_undo`). Commits."""
    from app import db, GroupMembership, _utcnow_naive
    if e.undone_at:
        raise Refused('That was undone already.', 409)
    if not can_undo(e):
        raise Refused(CHANGED_SINCE, 409)
    user = e.user
    if e.kind == 'letterboxd':
        letterboxd.unlink(user)
    elif e.kind in ('role', 'name'):
        m = GroupMembership.query.filter_by(user_id=user.id, group_id=e.group_id).first()
        if e.kind == 'role':
            from routes.clubs import _is_last_admin
            if _is_last_admin(m):
                raise Refused('A club needs at least one admin. Make someone else an admin first.', code='last_admin')
            m.role = e.old
        else:
            m.club_name = e.old
            club_names.changed()
    e.undone_at, e.undone_by = _utcnow_naive(), who.id
    _untell(e, who)
    db.session.commit()
    return e


def can_undo(e):
    """Is it the last change of its kind, and what it did still so? (Disconnecting
    isn't undone: connect it again.)"""
    from app import GroupMembership
    if e.undone_at or e.kind == 'letterboxd_off':
        return False
    if e.kind == 'kernels':
        return True
    if e.kind == 'watch_off' and not e.showtime_id:
        return bool(e.stub_id) and _stub_off(e.group, e.user, e.stub_id) is e
    if e.kind in check_ins.WATCHES:
        return check_ins.by_admins([e.user_id], e.group_id, e.showtime_id).get((e.group_id, e.user_id, e.showtime_id)) is e
    if _again_since(e):
        return False
    if e.kind == 'letterboxd':
        return e.user.letterboxd_club_id == e.group_id and (e.user.letterboxd_username or '').lower() == (e.new or '').lower()
    m = GroupMembership.query.filter_by(user_id=e.user_id, group_id=e.group_id, status='active').first()
    return bool(m) and (m.role if e.kind == 'role' else m.club_name) == e.new


def _again_since(e):
    from app import MemberEdit
    return MemberEdit.query.filter(MemberEdit.group_id == e.group_id, MemberEdit.user_id == e.user_id, MemberEdit.kind == e.kind,
                                   MemberEdit.id > e.id, MemberEdit.undone_at.is_(None)).first() is not None


def theirs_to_undo(e):
    return e.kind in THEIRS and can_undo(e)


def answer_letterboxd(user, mine):
    """"It's mine" / "Not my account", from the bell, their settings or Discord."""
    from app import db
    if not user.letterboxd_club_id:
        raise Refused('That was answered already.', 409)
    e = _guess(user)
    if mine:
        with club_news.quietly(user):
            letterboxd.claim(user)
            _read(e)
            db.session.commit()
            stubs.adopt(user)                            # what was posted about it in their other clubs
    elif e:
        undo(user, e)
    else:
        letterboxd.unlink(user)
        db.session.commit()


def _guess(user):
    """The change that connected the diary they haven't answered about."""
    from app import MemberEdit
    return (MemberEdit.query.filter_by(user_id=user.id, group_id=user.letterboxd_club_id, kind='letterboxd', undone_at=None)
            .order_by(MemberEdit.id.desc()).first())


def someone_elses(name, owner):
    """`owner` is connecting a diary an admin had put on another member: that guess
    was wrong, so it goes. Caller commits."""
    from app import db, User, _utcnow_naive
    for user in User.query.filter(User.id != owner.id, User.letterboxd_club_id.isnot(None),
                                  db.func.lower(User.letterboxd_username) == name.lower()).all():
        e = _guess(user)
        letterboxd.unlink(user)
        if e:
            e.undone_at = _utcnow_naive()
            _untell(e, None)


def undo_own(user, edit_id):
    """The member undoes one an admin made: their name, or a diary that isn't theirs."""
    from app import MemberEdit
    e = MemberEdit.query.filter_by(id=edit_id, user_id=user.id).first()
    if not e:
        raise Refused("That change isn't there anymore.", 404)
    if e.kind not in THEIRS:
        raise Refused(f'Ask an admin of {e.group.name} to undo that one.', 403)
    return undo(user, e)


def disconnect_own(user):
    """The member disconnects their Letterboxd. One an admin connected: "not my account"."""
    from app import db
    if user.letterboxd_club_id:
        return answer_letterboxd(user, False)
    letterboxd.unlink(user)
    db.session.commit()


def left_club(membership):
    """They're out of the club: the name they had there goes, and a diary its admin
    connected. Caller commits."""
    membership.club_name = None
    if membership.user and membership.user.letterboxd_club_id == membership.group_id:
        letterboxd.unlink(membership.user)


# ─── In words ─────────────────────────────────────────────────────────────────

def _film(e, day=True):
    s = e.showtime
    if not s and e.new:
        return e.old, date.fromisoformat(e.new).strftime('%a, %b %-d')
    if not s or not s.movie:
        return 'a screening', ''
    return s.movie.title, f"{s.start_time.strftime('%a, %b %-d')} · {s.theatre.short_name or s.theatre.name}"


def _by(e):
    with club_names.in_club(e.group_id):
        return e.actor.name if e.actor else 'CinemaBot' if e.via == 'filmlinkd' else 'A club admin'


def to_member(e):
    """{headline, detail} for the member it happened to."""
    from app import ROLE_LABELS
    by, club = _by(e), e.group.name
    film, when = _film(e) if e.kind in ('watch', 'watch_off') else ('', '')
    n = abs(e.amount or 0)
    said = {
        'letterboxd': (f'{by} connected your Letterboxd: @{e.new}', f'It counts in {club} only, until you say it’s yours.'),
        'letterboxd_off': (f'{by} disconnected your Letterboxd (@{e.old})', 'You can connect it again in Settings, or with /profile in Discord.'),
        'watch': (f'{by} added {film} to your stubs', f'{when} · counts in {club}'),
        'watch_off': (f'{by} took {film} off your stubs', f'{when} · doesn’t count in {club}'),
        'kernels': (f"{by} {'gave you' if (e.amount or 0) > 0 else 'took back'} {n} 🍿", e.note),
        'role': (f'Your role in {club} is now {ROLE_LABELS.get(e.new, e.new)}', f'Changed by {by}'),
        'name': (f'You go by {e.new} in {club} now' if e.new else f'You go by your own name in {club} again', f'Changed by {by}'),
    }[e.kind]
    return {'headline': said[0], 'detail': said[1] or ''}


def to_admin(e):
    """The same change in the admin's list."""
    from app import ROLE_LABELS
    film, when = _film(e) if e.kind in ('watch', 'watch_off') else ('', '')
    return {
        'letterboxd': f'Connected @{e.new}', 'letterboxd_off': f'Disconnected @{e.old}',
        'watch': f'Added {film} ({when})', 'watch_off': f'Took off {film} ({when})',
        'kernels': f"{e.amount or 0:+d} 🍿".replace('-', '−') + f': {e.note}',
        'role': f'Role: {ROLE_LABELS.get(e.old, e.old)} → {ROLE_LABELS.get(e.new, e.new)}',
        'name': f'Name here: {e.new}' if e.new else 'Name here: their own again',
    }[e.kind]


def _undone(e):
    if not e.undone_at:
        return None
    if not e.undone_by:
        return 'It was someone else’s'                   # they connected it themselves (someone_elses)
    if e.undone_by == e.user_id:
        return 'They said it isn’t theirs' if e.kind == 'letterboxd' else 'They undid it'
    return 'Undone'


def log(group, user):
    """An admin's list of what's been changed for this member, newest first."""
    from app import MemberEdit, utc_iso
    rows = (MemberEdit.query.filter_by(group_id=group.id, user_id=user.id).order_by(MemberEdit.id.desc()).limit(SHOWN).all())
    return [{'id': e.id, 'kind': e.kind, 'text': to_admin(e), 'by': _by(e), 'at': utc_iso(e.created_at),
             'undone': _undone(e), 'can_undo': can_undo(e)} for e in rows]


def mine(user):
    """The member's own list, from every club."""
    from app import MemberEdit, utc_iso
    rows = MemberEdit.query.filter_by(user_id=user.id).order_by(MemberEdit.id.desc()).limit(SHOWN).all()
    return [{'id': e.id, 'kind': e.kind, **to_member(e), 'club': e.group.name, 'at': utc_iso(e.created_at),
             'undone': 'You undid it' if e.undone_at and e.undone_by == user.id else 'Undone' if e.undone_at else None,
             'can_undo': theirs_to_undo(e)} for e in rows]


# ─── Telling them ─────────────────────────────────────────────────────────────

LINK = '/me?tab=settings&page=account#settings-changes'


def _tell(e, who, undone=False):
    """In their bell only, and (unread) the next time they use the bot."""
    import notify
    from app import db, Notification
    if who and who.id == e.user_id:
        return                                           # they did it themselves
    said = to_member(e)
    if undone:
        said = {'headline': f'Undone: {said["headline"]}', 'detail': f'By {_name_of(who, e.group_id)}' if who else 'It was someone else’s.'}
    notify._make(db, Notification, e.user, 'member_edit', None, None,
                 {'edit_id': e.id, 'group_id': e.group_id, 'undone': undone, 'link': LINK, **said}, ready=True, channels=())


def _name_of(user, group_id):
    with club_names.in_club(group_id):
        return user.name


def _notes(e):
    from app import Notification
    return [n for n in Notification.query.filter_by(user_id=e.user_id, kind='member_edit')
            if json.loads(n.payload_json or '{}').get('edit_id') == e.id]


def _untell(e, who):
    """Undone before they heard: nothing to tell. After: say so. (`who`: None when it
    turned out to be someone else's diary.)"""
    from app import db
    notes = _notes(e)
    if notes and all(n.read_at is None for n in notes):
        for n in notes:
            db.session.delete(n)
    elif who and who.id == e.user_id:
        _read(e)
    else:
        _tell(e, who, undone=True)


def _read(e):
    from app import _utcnow_naive
    for n in _notes(e) if e else []:
        n.read_at = n.read_at or _utcnow_naive()


def _drop_question(user, group):
    """"Is it yours?" about a diary that's gone."""
    from app import MemberEdit
    for e in MemberEdit.query.filter_by(user_id=user.id, group_id=group.id, kind='letterboxd', undone_at=None):
        for n in _notes(e):
            if n.read_at is None:
                from app import db
                db.session.delete(n)


def asks(n):
    """Is this alert still asking whether a diary is theirs?"""
    from app import db, MemberEdit
    p = json.loads(n.payload_json or '{}')
    e = db.session.get(MemberEdit, p.get('edit_id') or 0) if not p.get('undone') else None
    return bool(e and e.kind == 'letterboxd' and can_undo(e))


def news(user):
    """What the bot tells them privately, next time they use it: their unread ones."""
    from app import Notification
    rows = Notification.query.filter_by(user_id=user.id, kind='member_edit', read_at=None, cleared_at=None).order_by(Notification.id).limit(10)
    return [{'id': n.id, **{k: json.loads(n.payload_json).get(k) for k in ('headline', 'detail')}, 'asks': asks(n)} for n in rows]


# ─── The page (or the private message) an admin edits from ────────────────────

def view(group, user, membership, admin):
    """Everything Edit shows about a member: only what this club already sees."""
    import kernels
    from app import attended_by, history_items
    limited = user.letterboxd_club_id not in (None, group.id)
    return {
        'id': user.id, 'name': membership.club_name or user.own_name, 'own_name': user.own_name, 'club_name': membership.club_name,
        'role': membership.role, 'kernels': kernels.breakdown(user.id, group.id)['kernels'],
        'letterboxd': None if limited or not user.letterboxd_username else {
            'username': user.letterboxd_username, 'connected': bool(user.letterboxd_sync), 'by_admin': bool(user.letterboxd_club_id)},
        'can_connect': not limited and not (user.letterboxd_username and user.letterboxd_sync) and not _theirs_was_taken_off(user),
        'can_give': admin.id != user.id,
        'watches': watches(group, user, history_items(user, True, {group.id})),
        'films': stubs.history(user, True, {group.id}, at=attended_by([user.id], {group.id})[user.id], admin=True)[:25],
        'log': log(group, user), 'kernels_max': KERNELS_MAX,
    }


def blank_view(name):
    """Someone in the Discord server who has never used the bot: nothing to show yet.
    The first change makes their account."""
    return {'id': None, 'name': name, 'own_name': name, 'club_name': None, 'role': 'member', 'kernels': 0, 'letterboxd': None,
            'can_connect': True, 'can_give': True, 'watches': [], 'films': [], 'log': [], 'kernels_max': KERNELS_MAX}


def watches(group, user, items):
    """Their latest screenings this club can see, each on or off."""
    from app import RSVP
    ids = [i['showtime_id'] for i in items]
    here = {r.showtime_id for r in check_ins.shown_in(group.id, check_ins.answers([user.id], group.id))} if ids else set()
    here |= {r.showtime_id for r in RSVP.query.filter(RSVP.user_id == user.id, RSVP.group_id == group.id, RSVP.showtime_id.in_(ids))} if ids else set()
    return [i for i in items if i['showtime_id'] in here and (i['status'] != 'missed' or i.get('taken_off'))][:25]


def _past(group):
    """The screenings an admin can add: the last months' at the club's theatres."""
    from app import Showtime, Theatre
    return places.started(Showtime.query.join(Theatre, Showtime.theatre_id == Theatre.id).filter(
        Showtime.is_cancelled.isnot(True), Showtime.start_time >= places.club_now(group) - WATCH_BACK,
        Theatre.slug.in_(places.club_slugs(group))))


def screenings(group, q, limit=25):
    """Past screenings at the club's theatres of films called something like `q`,
    newest first: what "add a watch" offers."""
    from app import Movie, Showtime, _screening_item
    words = letterboxd.clean_title(q or '')
    if len(words) < 2:
        return []
    films = [m.id for m in Movie.query.filter(Movie.id.in_(_past(group).with_entities(Showtime.movie_id)))
             if words in letterboxd.clean_title(m.title)]
    return [_screening_item(s) for s in _past(group).filter(Showtime.movie_id.in_(films)).order_by(Showtime.start_time.desc()).limit(limit)]
