"""Asking to join a club, and the answers.

Somebody asks from the Clubs page (a club that's listed), or with a member's invite link (any club:
nobody's in until somebody who runs it says yes). They sign in or make an account first.

  * Every member has a link of their own, /join/<token>, kept on their membership like their calendar
    link. It stops when they get a new one, leave, are taken out or become read-only, and while the
    club has members' links off (`Group.member_links`). What it opens says the club's name and picture
    and who sent it, and once it's stopped, nothing at all.
  * An organizer or admin lets them in, says no, or ignores it, on the site or in Discord. A no sends
    nothing: it's there if they look, and they can ask again after AGAIN_AFTER. Being ignored looks
    like waiting, to them and to whoever asked them along, and can still be answered. Somebody an admin
    took out is an admin's to answer, whichever account they ask from.
  * Nothing asks for them. Opening a link, or signing in on the way (anybody could have typed their email
    in), shows the club and a button.
  * It can't be used to bother anyone: one request from each person, FROM_ONE_LINK waiting from one
    member's link, EMAILS_A_DAY emails a day about a club.

An admin's email invite is the other way round (invites.py): the club has said yes already.
"""
import secrets
from datetime import timedelta

import club_names
from refused import Refused

AGAIN_AFTER = timedelta(days=30)
FROM_ONE_LINK = 10
STILL_COUNTS = timedelta(days=7)         # how long an ignored one takes up one of those places
EMAILS_A_DAY = 5
STOPPED = "This link doesn't work anymore. Ask whoever sent it for a new one."
FULL = 'A lot of people are asking with this link. Try again in a few days.'


# ─── A member's link ──────────────────────────────────────────────────────────

def may_invite(group, membership):
    """Whether they have a link: a member who can join in, in a club that hasn't switched them off."""
    from app import role_at_least
    return group.member_links is not False and role_at_least(membership, 'member')


def link(membership, new=False):
    """Their link, made the first time it's looked at. `new`: another one, and the old one stops."""
    from app import FRONTEND_URL, GroupMembership, db
    if new or not membership.join_token:
        mine = GroupMembership.query.filter_by(id=membership.id, status='active')
        (mine if new else mine.filter(GroupMembership.join_token.is_(None))).update(      # (looked at twice at once: the first one's is it)
            {'join_token': secrets.token_urlsafe(18)}, synchronize_session=False)
        db.session.commit()
        db.session.refresh(membership)
    return f'{FRONTEND_URL}/join/{membership.join_token}' if membership.join_token else None      # (taken out this very moment)


def mine(group, membership, new=False):
    """What Invite someone shows: {on, url, name: who it says asked them, people: [{name…, said}]}."""
    on = may_invite(group, membership)
    if new and not on:
        raise Refused('Members can’t invite people in this club right now.', 403, 'links_off')
    return {'on': on, 'url': link(membership, new) if on else None, 'name': membership.user.own_name, 'people': _asked_along(group, membership)}


def _asked_along(group, membership):
    """Who used their link, newest first, and how it went. A request that's ignored is one that's waiting."""
    from app import GroupMembership
    out = []
    for m in GroupMembership.query.filter_by(group_id=group.id, invited_by=membership.user_id).order_by(GroupMembership.asked_at.desc(), GroupMembership.id.desc()):
        said = ({'pending': 'Waiting for a yes', 'active': f'In since {_month(m)}' if _month(m) else 'In the club'}.get(m.status)
                or ('Not this time' if again_on(m) else None))
        if said and m.user and m.user.is_active:
            out.append({'id': m.user_id if m.status == 'active' else None, 'said': said,
                        **{k: getattr(m.user, k) for k in ('name', 'avatar_color', 'avatar_url', 'avatar_emoji')}})
    return out


def _month(m):
    from app import _utcnow_naive
    at, now = max((d for d in (m.joined_at, m.asked_at) if d), default=None), _utcnow_naive()
    return at and at.strftime('%B' if at.year == now.year else '%B %Y')      # (somebody an admin added: nobody wrote down when)


def _opened(token):
    """The membership a link belongs to, or Refused, in the same words whatever the reason."""
    from app import GroupMembership
    m = GroupMembership.query.filter_by(join_token=token).first() if len(token or '') >= 20 else None
    if not m or not m.group or not m.user or not m.user.is_active or not may_invite(m.group, m):
        raise Refused(STOPPED, 404, 'stopped')
    return m


def look(token, viewer):
    """What a link shows: {club: its name and picture, by: who sent it, you: where you stand (None: a visitor, or a guest)}."""
    by = _opened(token)
    return {'club': {k: getattr(by.group, k) for k in ('name', 'emoji', 'photo_url')}, 'by': by.user.own_name,
            'you': where(viewer, by.group) if viewer and not viewer.is_guest else None}


def where(user, group):
    """{status: 'new' | 'asked' | 'no' | 'in', …} for somebody at a link."""
    from app import GroupMembership, on_discord, utc_iso
    m = GroupMembership.query.filter_by(user_id=user.id, group_id=group.id).first()
    if m and m.status == 'active':
        return {'status': 'in', 'group_id': group.id}
    if m and m.status == 'pending':
        return {'status': 'asked', 'email': bool(user.email)}
    if m and (again := again_on(m)):
        return {'status': 'no', 'again': utc_iso(again)}
    # (Straight in: an admin invited them, or they're in the club's Discord server, where using the bot does the same.)
    return {'status': 'new', 'straight_in': bool(m and m.status == 'invited') or on_discord(user, group.id) and not taken_out(group.id, user.discord_user_id)}


def ask_with(token, user):
    """Ask to join with a link. Returns the membership."""
    by = _opened(token)
    return ask(user, by.group, by)


# ─── Asking ───────────────────────────────────────────────────────────────────

def again_on(m):
    """When somebody who was told no can ask again. None: they can."""
    from app import _utcnow_naive
    on = m.refused_at + AGAIN_AFTER if m.refused_at and m.status != 'active' else None
    return on if on and on > _utcnow_naive() else None


def taken_out(group_id, discord_id):
    """When an admin took whoever this is on Discord out of the club, from any site account they've had. None: nobody did, or they've been let back in."""
    from app import GroupMembership
    row = discord_id and GroupMembership.query.filter(GroupMembership.group_id == group_id, GroupMembership.removed_discord_id == str(discord_id),
                                                      GroupMembership.removed_at.isnot(None)).first()
    return row.removed_at if row else None


# ─── In a club's Discord server ───────────────────────────────────────────────

def by_server(user, group):
    """Being in a club's Discord server is being in the club, from the first time they use the bot there or sign in on the
    site with that Discord account. Somebody who's out of it (they left, or an admin took them out, from whichever
    account) stays out, and read-only stays read-only. Returns their membership, or None. The caller commits."""
    from app import GroupMembership, db
    m = GroupMembership.query.filter_by(user_id=user.id, group_id=group.id).first()
    if m and m.status == 'invited':                           # (the club has said yes already, to somebody who'd been out of it too)
        m.status = 'active'
    if m and m.status == 'active':
        return m
    if m and m.is_out or taken_out(group.id, user.discord_user_id):
        return None
    if m:                                                     # (asked to join)
        m.status = 'active'
        return m
    m = GroupMembership(user_id=user.id, group_id=group.id, role='member', status='active')
    db.session.add(m)
    return m


def servers_of(user):
    """The clubs whose Discord server they're in, by the bot's own list, their membership or not. (Somebody who hasn't said
    yes to a server's rules isn't in it yet.)"""
    from app import HOME_GROUP_ID, DiscordServer, DiscordServerMember, Group
    if not user or not user.discord_user_id or user.is_guest:
        return []
    guilds = {r.guild_id for r in DiscordServerMember.query.filter_by(discord_user_id=user.discord_user_id) if not r.pending}
    ids = {s.group_id for s in DiscordServer.query.filter(DiscordServer.guild_id.in_([g for g in guilds if g])) if s.group_id}
    if None in guilds:                                        # (the home server, from before servers were a club's each)
        ids.add(HOME_GROUP_ID)
    return Group.query.filter(Group.id.in_(ids)).order_by(Group.id).all() if ids else []


def come_in(user):
    """Into every club whose server they're in: when they sign in or connect Discord, or press Come in. Returns the
    ones they weren't in before. Commits."""
    from app import GroupMembership, IntegrityError, db
    new = []
    for group in servers_of(user):
        was = GroupMembership.query.filter_by(user_id=user.id, group_id=group.id).first()
        if was and was.status == 'active':
            continue
        try:
            if by_server(user, group):
                new.append(group)
            db.session.commit()
        except IntegrityError:                                # (pressed something in Discord this very moment)
            db.session.rollback()
    return new


def hold(m):
    """The row as it is this moment, and nobody else's to change until this commits: two people can answer
    a request at once, in two processes. None: it's gone."""
    from app import GroupMembership, db
    if not GroupMembership.query.filter_by(id=m.id).update({'user_id': GroupMembership.user_id}, synchronize_session=False):
        db.session.rollback()
        return None
    db.session.refresh(m)
    return m


def ask(user, group, by=None):
    """`user` asks to join. `by`: the membership of the member whose link they used. Returns their own, 'pending', or
    'active' if they're in already or the club had said yes. Raises Refused."""
    from app import GroupMembership, IntegrityError, _utcnow_naive, db, on_discord
    now = _utcnow_naive()
    m = GroupMembership.query.filter_by(user_id=user.id, group_id=group.id).first()
    m = hold(m) if m else None
    if m and m.status in ('active', 'pending'):               # (whoever asked them along first keeps the credit)
        db.session.rollback()
        return m
    if m and again_on(m):
        raise Refused('Not this time. You can ask again in a while.', 409, 'refused')
    invited, out = bool(m and m.status == 'invited'), taken_out(group.id, user.discord_user_id)
    straight_in = invited or bool(by) and on_discord(user, group.id) and not out
    m = m or GroupMembership(user_id=user.id, group_id=group.id)
    m.role = 'viewer' if m.is_out and m.role == 'viewer' else 'member'
    m.status, m.asked_at, m.refused_at = 'pending', now, None      # (ignored before: still is)
    if out and not invited:                                   # (another account of somebody an admin took out)
        m.removed_at = m.removed_at or out
    m.invited_by = by.user_id if by else None
    db.session.add(m)
    try:
        db.session.flush()
    except IntegrityError:                                    # asked twice at once
        db.session.rollback()
        return GroupMembership.query.filter_by(user_id=user.id, group_id=group.id).first()
    if straight_in:
        let_in(m)
        return m
    if by and _waiting_from(by, now) > FROM_ONE_LINK:         # (counted with this one in, so two at once can't both be the tenth)
        db.session.rollback()
        raise Refused(FULL, 429, 'full')
    db.session.commit()
    _email(m, now)
    return m


def take_back(user, ask_id):
    """Somebody changes their mind about a request of theirs (`ask_id`: asked_by's), in any club: they may never have meant to."""
    from app import GroupMembership, db
    m = GroupMembership.query.filter_by(id=ask_id, user_id=user.id).first()
    m = hold(m) if m else None
    if not m or m.status != 'pending':
        db.session.rollback()
        raise Refused("Somebody's answered that one already.", 409, 'answered')
    m.end()
    db.session.commit()


def _waiting_from(by, now):
    from app import GroupMembership, db
    return GroupMembership.query.filter(GroupMembership.group_id == by.group_id, GroupMembership.invited_by == by.user_id, GroupMembership.status == 'pending',
                                        db.or_(GroupMembership.ignored_at.is_(None), GroupMembership.asked_at > now - STILL_COUNTS)).count()


def _email(m, now):
    """Tell the club's admins, and the organizers who asked for these emails (off until they turn it on)."""
    import notify
    from app import GroupMembership
    from routes import clubs
    if m.ignored_at or not _may_email(m, now):
        return
    who, how, path = m.user.own_name, how_they_came(m), f'/club?tab=members&club={m.group_id}#ask-{m.id}'
    for x in GroupMembership.query.filter(GroupMembership.group_id == m.group_id, GroupMembership.status == 'active',
                                          GroupMembership.role.in_(('admin', 'organizer') if not m.removed_at else ('admin',))):
        if x.user and x.user.email and (x.role == 'admin' or notify.prefs(x.user)['types']['join_requests']):
            clubs.email_join_request(x.user.email, who, m.group.name, how, path)


def _may_email(m, now):
    """Once a day for each person (asking, taking it back and asking again doesn't send another), and EMAILS_A_DAY for a
    club. In one statement: two requests at once can't both be the last."""
    from app import db
    done = db.session.execute(db.text(
        'INSERT INTO bot_setting (key, value) SELECT :key, :today WHERE '
        '(SELECT COUNT(*) FROM bot_setting WHERE key LIKE :club AND value = :today) < :most '
        'ON CONFLICT(key) DO UPDATE SET value = excluded.value WHERE value <> excluded.value'),
        {'key': f'join_email:{m.group_id}:{m.user_id}', 'club': f'join_email:{m.group_id}:%', 'today': now.date().isoformat(), 'most': EMAILS_A_DAY})
    db.session.commit()
    return bool(done.rowcount)


def asked_by(user):
    """The clubs they've asked, for their Clubs page: {id: the request's, name, emoji, photo_url, status: 'asked' | 'no', again}."""
    from app import GroupMembership, utc_iso
    out = []
    for m in GroupMembership.query.filter_by(user_id=user.id).order_by(GroupMembership.asked_at.desc()):
        again = again_on(m)
        if m.group and (m.status == 'pending' or again):
            out.append({'id': m.id, **{k: getattr(m.group, k) for k in ('name', 'emoji', 'photo_url')}, 'status': 'no' if again else 'asked', 'again': utc_iso(again)})
    return out


# ─── Answering ────────────────────────────────────────────────────────────────

def how_they_came(m):
    """"Dee asked them along", for whoever answers."""
    with club_names.in_club(m.group_id):
        return f'{m.inviter.name} asked them along' if m.inviter else 'Asked from the Clubs page'


def requests(group, membership):
    """{waiting, ignored}: who's asking to join, first come first, for `membership`, who runs the club. Each: {id,
    user, how, before: what the club knows of them, at, can_answer}."""
    from app import GroupMembership, db, role_at_least, utc_iso
    since = db.func.coalesce(GroupMembership.asked_at, GroupMembership.joined_at)
    out = {'waiting': [], 'ignored': []}
    for m in GroupMembership.query.filter_by(group_id=group.id, status='pending').order_by(since, GroupMembership.id):
        if m.user:
            out['ignored' if m.ignored_at else 'waiting'].append({
                'id': m.id, 'user': m.user.public_dict(clubs=(group.id,)), 'how': how_they_came(m), 'at': utc_iso(m.asked_at or m.joined_at),
                'before': _before(m),
                'can_answer': not m.removed_at or role_at_least(membership, 'admin')})
    return out


def _before(m):
    if m.removed_at:
        return 'An admin removed them before'
    return ('Left the club before, and comes back read-only' if m.role == 'viewer' else 'Left the club before') if m.left_at else None


ANSWERS = ('in', 'no', 'ignore')


def answer(group, membership, request_id, do):
    """One of ANSWERS to a request. `membership`: of the organizer or admin answering, already checked. The first
    answer is the one: whoever's a moment later is told. Returns {status, said}, or raises Refused."""
    from app import GroupMembership, _utcnow_naive, db, role_at_least
    if do not in ANSWERS:
        raise Refused('Let them in, say no, or ignore it.')
    m = GroupMembership.query.filter_by(id=request_id, group_id=group.id).first()
    m = hold(m) if m else None
    if not m or m.status != 'pending':
        said = f"{m.user.name}'s in already." if m and m.status == 'active' else "Somebody's answered that one already."
        raise Refused(said, 409, 'answered')
    if m.removed_at and not role_at_least(membership, 'admin'):
        raise Refused('An admin removed them before, so an admin has to answer this one.', 403, 'role')
    who = m.user.name
    if do == 'in':
        let_in(m, email=True)
        return {'status': 'in', 'said': f"{who}'s in."}
    if do == 'no':
        m.refused_at, m.ignored_at = _utcnow_naive(), None
        m.end()
        db.session.commit()
        return {'status': 'no', 'said': f'You said no to {who}. Nobody tells them.'}
    m.ignored_at = m.ignored_at or _utcnow_naive()
    db.session.commit()
    return {'status': 'ignored', 'said': f'Ignored. Nobody tells {who}.'}


def let_in(m, email=False):
    """They're in. Whoever asked them along sees it in their bell. `email`: and they get one saying so. Commits."""
    from app import GroupMembership, Notification, _utcnow_naive, db
    from routes import clubs
    import notify
    if not m.is_out:
        m.joined_at = _utcnow_naive()                         # not when they asked
    m.role, m.status = m.role or 'member', 'active'
    db.session.flush()
    by = m.invited_by and GroupMembership.query.filter_by(user_id=m.invited_by, group_id=m.group_id, status='active').first()
    if by and by.user_id != m.user_id:
        notify._make(db, Notification, by.user, 'invited_in', None, None, {
            'group_id': m.group_id, 'link': f'/people/{m.user_id}', 'headline': f"{m.user.own_name}'s in",
            'detail': f'They joined {m.group.name} with your link.'}, ready=True, channels=())
    db.session.commit()
    if email and m.user.email:
        clubs.email_approved(m.user.email, m.group.name)


# ─── Out ──────────────────────────────────────────────────────────────────────

def leave(m, taken_out=False):
    """Somebody who's in leaves, or an admin takes them out: their plans go with them, and what they were playing is forfeited. Commits."""
    import challenges
    import member_edits
    from app import User, db, take_plans_along
    uid, gid = m.user_id, m.group_id
    take_plans_along(uid, gid)
    member_edits.left_club(m)
    m.leave(taken_out=taken_out)
    db.session.commit()
    challenges.left_club(db.session.get(User, uid), gid)
