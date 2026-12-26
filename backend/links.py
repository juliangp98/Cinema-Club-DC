"""A link to one poll, challenge or tournament, for anybody it's sent to: `/polls/12?k=…`.

The k is signed (key), so a number alone opens nothing and says nothing. Whoever has the link types a name and takes part: no
account, no club (routes/links.py). What it makes them depends on whose the thing is:

  * in a lobby (lobbies.py), one of its people;
  * in a club, the holder of a pass (GuestPass): that one thing is open to them, a tournament's matches too, and nothing else of
    the club's. The club can switch these links off (Group.guest_links), and then the passes stop as well.

With a pass they see what the bot's post in the club's Discord would show: the names it may say, and "A member" for
everyone else, with no pictures (club_names.of asks `hides`). What they do counts like anybody's, under the name
they gave with "(guest)" after it, and the bot never says it. Kernels on the line are for the club's members: a seat that costs some,
or backing a player, would let one person make guests to lose to themselves.

Somebody in the club, or in its Discord server, goes in as themselves instead (joining.by_server).
"""
import hashlib
import hmac
import unicodedata

from flask import g, has_request_context, session

from refused import Refused

KINDS = {'poll': 'polls', 'challenge': 'challenges', 'tournament': 'tournaments'}      # and where each one's page is
MOST = 200                              # guests one thing takes
A_NAME = 40
MEMBER = 'A member'                     # what a pass calls whoever it can't name
TAKEN = "Somebody here goes by that already. Add an initial, or pick another."


def _model(kind):
    import app
    return {'poll': app.Poll, 'challenge': app.Challenge, 'tournament': app.Tournament}[kind]


def kind_of(x):
    """'poll', 'challenge' or 'tournament' (its table's name)."""
    return x.__table__.name


# ─── The link ─────────────────────────────────────────────────────────────────

def _made(x):
    """When it was started. SQLite gives a deleted poll's number to the next one: a link, or a pass, to the first isn't one to the second."""
    return x.created_at.replace(tzinfo=None)


def key(x):
    from app import app
    secret = app.secret_key.encode() if isinstance(app.secret_key, str) else app.secret_key
    return hmac.new(secret, f'link|{kind_of(x)}|{x.id}|{_made(x).isoformat()}'.encode(), hashlib.sha256).hexdigest()[:20]


def on(x):
    """Whether there's a link to it: its club allows them, and it isn't just its players' (a match is its tournament's)."""
    import lobbies
    from app import Group, db
    group = db.session.get(Group, x.group_id)
    if not group or getattr(x, 'visibility', 'club') != 'club' or getattr(x, 'tournament_id', None):
        return False
    return lobbies.open_() if group.lobby else group.guest_links is not False


def path(x):
    """Its page, with the k if there's a link to it."""
    return f'/{KINDS[kind_of(x)]}/{x.id}' + (f'?k={key(x)}' if on(x) else '')


def url(x):
    """The whole link, or None when there isn't one to send."""
    from app import FRONTEND_URL
    return FRONTEND_URL + path(x) if on(x) else None


def about(x):
    """What its page needs: {link: to send, or None, lobby: it isn't a club's}. Somebody who came by a link has that one already."""
    import lobbies
    return {'link': None if has_request_context() and g.get('by_pass') else url(x), 'lobby': lobbies.is_one(x.group_id)}


def find(kind, ref_id, k):
    """What a link is to, or None: it's not signed, it's gone, or there are no links to it now."""
    from app import db
    x = db.session.get(_model(kind), ref_id) if isinstance(kind, str) and kind in KINDS and isinstance(ref_id, int) and isinstance(k, str) else None
    return x if x is not None and hmac.compare_digest(k.encode(), key(x).encode()) and on(x) else None


# ─── A pass ───────────────────────────────────────────────────────────────────

def _whole(x):
    """What a pass would be to: a match's is its tournament."""
    from app import Tournament, db
    return db.session.get(Tournament, x.tournament_id) if getattr(x, 'tournament_id', None) else x


def _passes(x):
    """Every pass there's been to it, the stopped ones too."""
    from app import GuestPass
    return GuestPass.query.filter(GuestPass.kind == kind_of(x), GuestPass.ref_id == x.id, GuestPass.created_at >= _made(x))


def holds(user_id, x):
    """Whether they've a pass to it that works."""
    from app import Group, GuestPass, db
    x = _whole(x)
    group = x and db.session.get(Group, x.group_id)
    if not user_id or not group or group.lobby or not on(x):
        return False
    return _passes(x).filter(GuestPass.user_id == user_id, GuestPass.stopped_at.is_(None)).first() is not None


def may_open(user, x):
    """Whether they may see it: 'member' (of its club, or its lobby), 'pass', or None."""
    import club_names
    from app import _active_membership
    if not user:
        return None
    if _active_membership(user, x.group_id):
        return 'member'
    if not holds(user.id, x):
        return None
    club_names.for_club(x.group_id)
    return 'pass'


def guests(x):
    """{user ids} with a pass to it: they're in it, though they aren't in the club. (One who's joined since is a member like any other.)"""
    from app import GuestPass, member_ids
    x = _whole(x)
    return {u for u, in _passes(x).filter(GuestPass.stopped_at.is_(None)).with_entities(GuestPass.user_id)} - member_ids(x.group_id) if x else set()


def outsiders(group_id):
    """{user ids} of whoever came to something of the club's by a link and isn't in it: their name there says they're a guest,
    account or not, so that nobody passes for a member. (Read once a request.)"""
    from app import GuestPass, member_ids
    from once import once
    return once(('outsiders', group_id), lambda: {u for u, in GuestPass.query.filter_by(group_id=group_id).with_entities(GuestPass.user_id)} - member_ids(group_id))


# ─── What a pass sees ─────────────────────────────────────────────────────────

def answering(user, x):
    """From here on, what's put together is `user`'s to read: with a pass, only what a pass may see. (The last thing a route does: an
    alert or a post written before it says everybody's name.)"""
    import club_names
    if has_request_context() and may_open(user, x) == 'pass':
        g.by_pass = x.group_id, user.id
        club_names.for_club(x.group_id)


def hides(user):
    """Whether somebody's to be shown with no picture and no profile: whoever's asking came by a link to something of a club's, or they're
    both in a lobby, where anybody with the link is. Never yourself."""
    import club_names
    import lobbies
    if not has_request_context():
        return False
    if g.get('by_pass'):
        return user.id != g.by_pass[1]
    return user.id != session.get('user_id') and lobbies.is_one(club_names.club())


def says(user):
    """And whether whoever's asking may be told the name."""
    return not g.get('by_pass') or told(user, g.by_pass[0])


def told(user, group_id):
    """Whether somebody who came by a link may be told this name: it's one the bot may say in the club's Discord, or another guest's."""
    from sharing import sayable
    return user.id in outsiders(group_id) or bool(user.gone_at) or sayable(user, group_id)


# ─── Coming in by one ─────────────────────────────────────────────────────────

def good_name(said):
    """A name to go by, tidied, or raises Refused."""
    name = ''.join(c for c in str(said or '') if unicodedata.category(c)[0] != 'C' or c in ' \t\n')
    name = ' '.join(name.split())[:A_NAME].strip()
    if not any(c.isalnum() for c in name):
        raise Refused('What should people call you?', 400, 'name')
    if name.casefold() in ('guest', 'a guest', MEMBER.casefold(), 'a former member', 'a former guest', 'cinemabot'):
        raise Refused('Pick a name people will know you by.', 400, 'name')
    return name


def named(user):
    """Whether a guest has said what they go by. (Somebody with an account has a name.)"""
    return not user.is_guest or user.own_name != 'Guest'


def free(name, x_or_group, user=None):
    """Raises Refused if somebody in there goes by it: a guest can't pass for a member."""
    from app import GroupMembership, GuestPass, User, db
    gid = x_or_group.group_id if hasattr(x_or_group, 'group_id') else x_or_group.id
    there = db.session.query(User.own_name, GroupMembership.club_name).join(GroupMembership, GroupMembership.user_id == User.id).filter(
        GroupMembership.group_id == gid, GroupMembership.status.in_(('active', 'lobby')), User.id != (user.id if user else 0))
    names = {n.casefold() for row in there for n in row if n}
    if hasattr(x_or_group, 'group_id'):
        names |= {n.casefold() for n, in db.session.query(User.own_name).filter(User.id != (user.id if user else 0), User.id.in_(
            [u for u, in _passes(_whole(x_or_group)).with_entities(GuestPass.user_id)]))}
    if name.casefold() in names:
        raise Refused(TAKEN, 409, 'name')


def a_guests(user, said):
    """A new name for a guest, or raises Refused: nobody's in any of the clubs and lobbies where they're seen."""
    import lobbies
    from app import Group, GuestPass
    name = good_name(said)
    for group in [g for g, _ in lobbies.all_of(user)] + Group.query.join(GuestPass, GuestPass.group_id == Group.id).filter(GuestPass.user_id == user.id).all():
        free(name, group, user)
    return name


def let_in(user, x):
    """`user` (named) comes in by a link to `x`: into its lobby, or with a pass. The caller commits. Raises Refused."""
    import lobbies
    from app import Group, GuestPass, _active_membership, db
    group = db.session.get(Group, x.group_id)
    if _active_membership(user, group.id):
        return
    if group.lobby:
        lobbies.enter(user, group)
        return
    x = _whole(x)
    row = _passes(x).filter(GuestPass.user_id == user.id).first()
    if row:
        if row.stopped_at:
            raise Refused("Whoever runs this one took you out of it.", 403, 'stopped')
        return
    if _passes(x).count() >= MOST:
        raise Refused("That's all the guests this one takes.", 429, 'full')
    GuestPass.query.filter_by(user_id=user.id, kind=kind_of(x), ref_id=x.id).delete()          # (to another one, that had this number)
    db.session.add(GuestPass(user_id=user.id, group_id=group.id, kind=kind_of(x), ref_id=x.id))


def title(x):
    """What it's called."""
    import challenges
    import tournaments
    return {'poll': lambda: x.title, 'challenge': lambda: challenges.games_line(x), 'tournament': lambda: f'{tournaments.title(x)} tournament'}[kind_of(x)]()


def sent(user):
    """The clubs' things they've a pass to, and aren't in the club of, newest first: [{kind, title, club, path, open}]."""
    from app import Group, GroupMembership, GuestPass, db
    ins = {g for g, in GroupMembership.query.filter_by(user_id=user.id, status='active').with_entities(GroupMembership.group_id)}
    out = []
    for p in GuestPass.query.filter_by(user_id=user.id, stopped_at=None).order_by(GuestPass.id.desc()).limit(40):
        x = db.session.get(_model(p.kind), p.ref_id) if p.group_id not in ins else None
        if x is not None and holds(user.id, x):
            out.append({'kind': p.kind, 'title': title(x), 'club': db.session.get(Group, x.group_id).name, 'path': path(x), 'open': x.status in ('open', 'running')})
    return out


def came(x):
    """Who's in it by a link, for whoever runs it: [{id, name, …}]."""
    from app import User, face
    ids = guests(x)
    return [{'id': u.id, 'name': u.name, **face(u)} for u in User.query.filter(User.id.in_(ids)).order_by(User.id)] if ids else []


def stop(x, user_id):
    """Whoever runs it takes a guest out. The caller commits. Whether there was one."""
    from app import GuestPass, _utcnow_naive
    return user_id in guests(x) and bool(_passes(_whole(x)).filter(GuestPass.user_id == user_id, GuestPass.stopped_at.is_(None)).update({'stopped_at': _utcnow_naive()}))
