"""The name someone goes by in one club, when its admin gave them one (Members →
Edit). Everywhere a club shows people it reads User.name, which asks here: the
request knows which club it's about once it has checked the person asking is in it
(app._active_membership) or the bot said which (require_internal). Work for a club
outside a request says so itself: `with in_club(group_id):`.

Someone's account name (User.own_name) is never changed by this, and it's what
shows anywhere that isn't one club's.
"""
from contextlib import contextmanager

from flask import g, has_app_context


def for_club(group_id):
    """This request is about that club. The first club named is the one."""
    if group_id and has_app_context() and g.get('names_club') is None:
        g.names_club = group_id


def club():
    """The club this is about, or None."""
    return g.get('names_club') if has_app_context() else None


@contextmanager
def in_club(group_id):
    """Names as that club knows them, inside the block (a post, a loop over clubs)."""
    before, g.names_club = g.get('names_club'), group_id
    try:
        yield
    finally:
        g.names_club = before


def changed():
    """A name was just given or taken back: read them again."""
    if has_app_context():
        g.pop('club_names', None)


def of(user):
    """Their name here: the club's for them, or their own."""
    club = g.get('names_club') if has_app_context() else None
    if club is None or user.id is None:
        return user.own_name
    import links
    import lobbies
    from app import db
    with db.session.no_autoflush:                             # (a name can be asked for halfway through a save)
        if links.hides(user) and not links.says(user):        # asked by somebody who came by a link
            return links.MEMBER
        if not lobbies.is_one(club) and (user.is_guest or user.id in links.outsiders(club)):      # in a club, a guest's name says it is one
            return f'{user.own_name} (guest)'
    if g.get('club_names') is None:
        g.club_names = {}
    if club not in g.club_names:
        from app import db, GroupMembership
        with db.session.no_autoflush:
            g.club_names[club] = dict(db.session.query(GroupMembership.user_id, GroupMembership.club_name)
                                      .filter(GroupMembership.group_id == club, GroupMembership.status == 'active',
                                              GroupMembership.club_name.isnot(None)).tuples())
    return g.club_names[club].get(user.id) or user.own_name
