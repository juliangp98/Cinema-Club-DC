"""Polls, challenges and tournaments with no club: somebody makes one with just a name and sends its link to friends, who take part with
a name of their own.

They're kept in a **lobby**: a row in the clubs' table that isn't a club (Group.lobby). That way everything a poll or a challenge does
works as it does in one, and what keeps one club's things from another's keeps these apart from every club's. Its people have the
status 'lobby' and not 'active', so whatever asks who's active in a club (its lists, the digest, stats, kernels in all, the AI, what
the bot posts) leaves lobbies out without having to know about them. Being in one opens the routes in ROUTES and no other
(app._active_membership): a new route is closed until it's put there, and tests/backend/test_lobbies.py goes through them all.

One person has one lobby, made when they start something. Only they start things in it; whoever comes by a link (links.py) is in it from
then on, so they can be asked along the next time. Everybody has kernels.STARTER to begin with, that count only in there.

It's kept as long as whoever made it is: a guest's for 90 days after their last visit (routes/auth.expire_guests), somebody's
with an account for good. A guest who adds an email or Discord takes it along (accounts.py).
OPEN_GAMES=off closes these with the open games (visitors.py)."""
import secrets

from flask import g, has_app_context, has_request_context, request

from refused import Refused

STATUS = 'lobby'
MOST_PEOPLE = 60
POLLS_A_DAY = 20                        # made by one person in their lobby…
GAMES_A_DAY = 40                        # …and challenges and tournaments
FULL = "That's all the people this one takes."
# What somebody in a lobby can ask for: the names of the routes' functions
ROUTES = {'get_group_polls', 'create_poll', 'suggest_poll_answers', 'get_poll', 'update_poll', 'delete_poll', 'submit_votes', 'set_category_winner',
          'score_poll', 'poll_leaderboard', 'poll_guest_out',
          'list_challenges', 'create_challenge', 'get_challenge', 'challenge_action', 'play_challenge',
          'list_tournaments', 'create_tournament', 'get_tournament', 'tournament_action',
          'way_in', 'come_by_link', 'og_sent', 'friends', 'start_with_friends', 'friend_out'}


def open_():
    import visitors
    return visitors.open_()


def here():
    """Whether what's being asked for is something a lobby has. (Work outside a request is the server's own.)"""
    return not has_request_context() or request.endpoint in ROUTES


def is_one(group_id):
    """Asked for every name on a page, so it's looked up once a request: a club never turns into one."""
    from app import Group, db
    if not group_id:
        return False
    known = g.setdefault('_lobbies', {}) if has_app_context() else {}
    if group_id not in known:
        known[group_id] = bool(db.session.query(Group.lobby).filter_by(id=group_id).scalar())
    return known[group_id]


def of(user):
    """The lobby they made, or None. (Two, once a guest's went to an account that had one: the latest.)"""
    from app import Group, GroupMembership
    return user and Group.query.join(GroupMembership, GroupMembership.group_id == Group.id).filter(
        GroupMembership.user_id == user.id, GroupMembership.status == STATUS, GroupMembership.role == 'admin').order_by(Group.id.desc()).first()


def enough(user, group_id):
    """Raises Refused once they've started GAMES_A_DAY in a lobby today: each draws its questions afresh."""
    from app import too_many
    if is_one(group_id) and too_many('games in a lobby', user.id, GAMES_A_DAY, 86400):
        raise Refused("That's enough for today. Try again tomorrow.", 429, 'full')


def owns(user, group):
    from app import GroupMembership
    return GroupMembership.query.filter_by(user_id=user.id, group_id=group.id, status=STATUS, role='admin').first() is not None


def make(user, city):
    """Their lobby, made if they've none. Commits."""
    from app import Group, GroupMembership, db
    if not open_():
        raise Refused('The games are only open to club members right now.', 403, 'closed')
    group = of(user)
    if group:
        return group
    group = Group(name=f"{user.own_name}'s friends", slug=f'lobby-{secrets.token_hex(12)}', created_by=user.id, is_public=False, theatres='', city=city,
                  lobby=True, challenges_enabled=True, member_links=False, quote_replies=False, digest_enabled=False)
    db.session.add(group)
    db.session.flush()
    db.session.add(GroupMembership(user_id=user.id, group_id=group.id, role='admin', status=STATUS))
    db.session.commit()
    return group


def enter(user, group):
    """`user` comes in by a link. The caller commits."""
    from app import GroupMembership, db
    row = GroupMembership.query.filter_by(user_id=user.id, group_id=group.id).first()
    if row and row.status == STATUS:
        return
    if row:
        raise Refused("Whoever started this took you out of it.", 403, 'stopped')
    if GroupMembership.query.filter_by(group_id=group.id, status=STATUS).count() >= MOST_PEOPLE:
        raise Refused(FULL, 429, 'full')
    db.session.add(GroupMembership(user_id=user.id, group_id=group.id, role='member', status=STATUS))


def take_out(group, user_id):
    """Whoever made it takes somebody out: what they were playing is forfeited, and the link doesn't let them back. Commits."""
    import challenges
    from app import GroupMembership, REMOVED, User, db
    m = GroupMembership.query.filter_by(user_id=user_id, group_id=group.id, status=STATUS).first()
    if not m or m.role == 'admin':
        raise Refused("They aren't in it.", 404)
    m.status = REMOVED
    db.session.commit()
    challenges.left_club(db.session.get(User, user_id), group.id)


def all_of(user):
    """[(lobby, their membership)] for each they're in, their own first."""
    from app import GroupMembership
    rows = GroupMembership.query.filter_by(user_id=user.id, status=STATUS).all() if user else []
    return sorted(((m.group, m) for m in rows if m.group), key=lambda x: (x[1].role != 'admin', -x[0].id))


# ─── Whoever's in one goes ────────────────────────────────────────────────────

def leave_all(user):
    """An account's being deleted, or a guest never came back: their own lobbies go, and in anybody else's what they were
    playing is forfeited. Commits."""
    import challenges
    import references
    from app import db
    for group, m in all_of(user):
        if m.role == 'admin':
            references.delete_club(group)
            db.session.commit()
        else:
            challenges.left_club(user, group.id)


def took_part(user):
    """Whether something of somebody else's has them in it (a poll's votes, a game's result): it stays right without them."""
    from app import GroupMembership, GuestPass
    return bool(GuestPass.query.filter_by(user_id=user.id).first() or GroupMembership.query.filter(
        GroupMembership.user_id == user.id, GroupMembership.role != 'admin').first())
