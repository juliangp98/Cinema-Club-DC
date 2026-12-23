"""Club invites: a club's admin invites an email address, and nobody is in
until that person says yes.

  * The address has an account: they're `invited`, and answer on their Clubs
    page (the email links there).
  * It hasn't: the email carries a link that makes the account and joins the
    club. It works once, for LINK_LASTS, and only the address gets it (the
    admin is told it was sent, never the link: it signs in whoever opens it).

An invited person's name and picture stay out of the club until they join.
Emails are capped per admin and per address (LoginToken rows are the count).
"""
import random
import secrets
from datetime import timedelta

LINK_LASTS = timedelta(days=14)
PER_ADMIN, PER_ADDRESS, PER_CONNECTION = 20, 3, 40          # emails a day
EXPIRED = ('This invite has expired or was already used. Sign up with the email it was sent to, '
           'and it will be waiting on your Clubs page.')


def _limited(admin, email, ip, now):
    from app import LoginToken
    today = LoginToken.query.filter(LoginToken.purpose == 'invite', LoginToken.created_at > now - timedelta(days=1))
    return (today.filter(LoginToken.email == email).count() >= PER_ADDRESS
            or today.filter(LoginToken.created_by == admin.id).count() >= PER_ADMIN
            or (ip and today.filter(LoginToken.request_ip == ip).count() >= PER_CONNECTION))


def send(group, admin, email, ip=None):
    """Invite `email`. ({'status', 'message'}, None) or (None, (error, http status))."""
    from app import AVATAR_COLORS, FRONTEND_URL, GroupMembership, LoginToken, REMOVED, User, _utcnow_naive, db
    from routes import auth, clubs
    now = _utcnow_naive()
    user = User.query.filter_by(email=email).first()
    member = GroupMembership.query.filter_by(user_id=user.id, group_id=group.id).first() if user else None
    if member and member.status == 'active':
        return None, (f'{email} is already in the club.', 409)
    if member and member.status == 'pending':                  # they asked first: that's both sides
        member.status = 'active'
        db.session.commit()
        clubs.email_approved(email, group.name)
        return {'status': 'joined', 'message': f'{email} had asked to join, so they\'re in now.'}, None
    if _limited(admin, email, ip, now):
        return None, ('That\'s a lot of invites for one day. Try again tomorrow.', 429)

    if not user:
        user = User(email=email, name=email.split('@')[0], avatar_color=random.choice(AVATAR_COLORS), is_active=False)
        db.session.add(user)
        db.session.flush()
    if member and member.status == REMOVED:                    # asked back
        member.status, member.role = 'invited', 'member'
    if not member:
        db.session.add(GroupMembership(user_id=user.id, group_id=group.id, role='member', status='invited'))
    # One live link per club and address: an earlier one stops working.
    LoginToken.query.filter_by(purpose='invite', email=email, group_id=group.id, used_at=None).update({'used_at': now})
    token = secrets.token_urlsafe(32)
    # An account signs in its own way: its row only counts toward the limits.
    db.session.add(LoginToken(token_hash=auth._hash_token(token), email=email, purpose='invite', request_ip=ip,
                              created_at=now, expires_at=now + LINK_LASTS, used_at=now if user.is_active else None,
                              group_id=group.id, created_by=admin.id))
    db.session.commit()
    link = f'{FRONTEND_URL}/groups' if user.is_active else f'{FRONTEND_URL}/invite/{token}'
    if not clubs.email_invite(email, group.name, link):
        return {'status': 'invited', 'message': f"We couldn't email {email} just now. The invite is waiting on their "
                                                'Clubs page if they sign in or sign up with that address.'}, None
    return {'status': 'invited', 'message': f"Invited {email}. They're in once they say yes."}, None


def waiting(user):
    """The clubs that invited `user`, for their Clubs page."""
    from app import GroupMembership
    return [m.group.to_dict() for m in GroupMembership.query.filter_by(user_id=user.id, status='invited') if m.group]


def answer(user, group, yes):
    """`user` joins the club that invited them, or says no. None if it didn't."""
    from app import GroupMembership, db
    m = GroupMembership.query.filter_by(user_id=user.id, group_id=group.id, status='invited').first()
    if not m:
        return None
    if yes:
        m.status = 'active'
    else:
        m.end()
    db.session.commit()
    return 'active' if yes else 'declined'


def _open(token):
    """The invite a link carries: (its row, its club, the invited account), or None."""
    from app import Group, GroupMembership, LoginToken, User, _utcnow_naive, db
    from routes import auth
    rec = LoginToken.query.filter_by(token_hash=auth._hash_token(token), purpose='invite').first() if token else None
    if not rec or rec.used_at or rec.expires_at < _utcnow_naive():
        return None
    group = db.session.get(Group, rec.group_id or 0)
    user = User.query.filter_by(email=rec.email).first()
    if not group or not user or not GroupMembership.query.filter_by(user_id=user.id, group_id=group.id, status='invited').first():
        return None                                         # withdrawn, or answered on the Clubs page
    return rec, group, user


def look(token):
    """What the invite page shows: the club's name and picture."""
    found = _open(token)
    return {k: getattr(found[1], k) for k in ('name', 'emoji', 'photo_url')} if found else None


def accept(token, viewer, name=None):
    """Join by an emailed link. `viewer`: the account signed in where it was
    opened (the club gets that one), else the invited address's account is
    made. ((who joined, the club), None) or (None, (error, code, http status))."""
    from app import GroupMembership, _utcnow_naive, db
    import accounts
    found = _open(token)
    if not found:
        return None, (EXPIRED, 'expired', 404)
    rec, group, invited = found
    member = GroupMembership.query.filter_by(user_id=invited.id, group_id=group.id).first()
    guest = viewer if viewer and viewer.is_guest else None
    if viewer and not guest:
        mine = GroupMembership.query.filter_by(user_id=viewer.id, group_id=group.id).first()
        if mine and mine.removed_at and viewer.id != invited.id:      # someone else's invite isn't a way back in
            return None, ('This invite was sent to someone else. To come back, ask one of the club\'s admins.', 'removed', 403)
        if viewer.id == invited.id or not mine:
            member.user_id = viewer.id
            mine = member
        else:
            db.session.delete(member)
        mine.status = 'active'
        rec.used_at = _utcnow_naive()
        db.session.flush()
        if not invited.is_active and not GroupMembership.query.filter_by(user_id=invited.id).first():
            accounts.delete_account(invited)                # never used: it was only holding the invite
        db.session.commit()
        return (viewer, group), None
    if invited.is_active:                                   # signed up since: a two-week-old link isn't a sign-in
        return None, ('You already have an account. Sign in, and the invite is on your Clubs page.', 'sign_in', 409)
    if not (name or '').strip():
        return None, ('Enter your name', 'name', 400)
    invited.name, invited.is_active, member.status = name.strip()[:100], True, 'active'
    rec.used_at = _utcnow_naive()
    if guest:
        accounts.absorb_guest(invited, guest)
    db.session.commit()
    return (invited, group), None
