"""Someone deletes their account (Settings, Account).

What's theirs goes: who they are, their films, ratings, comments, plans, watchlist, alerts, kernels, and what the bot has up about
them. What other people were part of stays, with nobody's name on it: a poll or a tournament they started, a game they finished
against somebody. A finished game, a bracket and a poll's answers all point at the person by number, in columns and in what's kept
as JSON, so the row of theirs in `user` stays too, emptied, and called "A former member". (accounts.delete_account is for a guest
profile nobody came back to: it takes everything that points at it along.)

They confirm it's them first, with a link by email or with Discord (sure), and it's done at once.

A backup from before has them in it still. Who's gone is written down beside the backups, as numbers, and putting one back deletes
them again (again: at every start).
"""
import hashlib
import json
import secrets
from datetime import datetime, timedelta

import accounts
from refused import Refused

NAME, GUEST = 'A former member', 'A former guest'
SURE_FOR = timedelta(minutes=15)                 # after they've confirmed it's them
# Whose rows stay, with the emptied person on them. Everything else that points at them goes; where that can be nobody, it's nobody.
KEPT = {('Challenge', 'created_by'), ('ChallengePlayer', 'user_id'), ('ChallengeBet', 'user_id'), ('ChallengeBet', 'backing_id'),
        ('Tournament', 'created_by'), ('TournamentPlayer', 'user_id'), ('TournamentBet', 'user_id'), ('TournamentBet', 'backing_id'),
        ('Closest', 'created_by'), ('ClosestGuess', 'user_id'), ('Poll', 'created_by'),
        ('PollVote', 'user_id'),                 # in a poll that's closed: its results stand (_open_votes)
        ('KernelGift', 'giver_id'),              # whoever they gave them to keeps them
        ('DiscordPost', 'user_id'),              # so the bot can take theirs down, and a poll's stays up
        ('MemberEdit', 'actor_id'), ('MemberEdit', 'undone_by')}
ALSO_GOES = {('PuzzlePlay', 'user_id')}          # could be nobody's, but it's only ever theirs
OWN_POSTS = ('rsvp', 'invite', 'stat', 'recap', 'bingo')
NOT_NAMES = ('title', 'prompt', 'answer', 'theatre', 'group', 'search')      # and a film can be called what they are


def clubs_without_them(user):
    """The clubs they're the only admin of: those need another one first."""
    from app import GroupMembership
    from routes.clubs import _is_last_admin
    return [m.group for m in GroupMembership.query.filter_by(user_id=user.id, status='active', role='admin') if _is_last_admin(m)]


def what_goes(user):
    """For the page that asks: how much there is."""
    from app import Message, Poll, Stub
    import check_ins
    return {'films': len(check_ins.went([user.id])) + Stub.query.filter(Stub.user_id == user.id, Stub.undone_at.is_(None)).count(),
            'comments': Message.query.filter_by(user_id=user.id).count(), 'polls': Poll.query.filter_by(created_by=user.id).count(),
            'clubs': [{'name': g.name, 'slug': g.slug} for g in clubs_without_them(user)],
            'confirm': {'email': user.email, 'discord': bool(user.discord_user_id)}}


# ─── Going ────────────────────────────────────────────────────────────────────

def erase(user):
    """Commits."""
    import app as core
    import backup
    import joining
    import lobbies
    import media
    import sharing
    from app import BotSetting, GroupMembership, db
    if user.is_guest or user.gone_at:
        raise Refused("There's no account here to delete.", 404)
    if need := clubs_without_them(user):
        raise Refused(f"You're the only admin of {' and '.join(g.name for g in need)}. Make somebody else an admin first, or delete the club.", 409, 'last_admin')
    uid, email, discord_id, picture = user.id, user.email, user.discord_user_id, user.avatar_url
    names = {user.own_name, *(m.club_name for m in GroupMembership.query.filter_by(user_id=uid) if m.club_name)}
    sharing.keep_out(user, True)                          # the stats about them come down, and what's still changing is drawn again without them
    _posts_down(uid)
    _comments(uid)
    db.session.commit()
    for m in GroupMembership.query.filter_by(user_id=uid, status='active').all():
        joining.leave(m)                                  # what they were playing is forfeited, as for anybody who leaves
    lobbies.leave_all(user)
    _rows(user, email, discord_id)
    _named(uid, names)
    _empty(user)
    if discord_id:
        db.session.merge(BotSetting(key=_was_on_discord(discord_id), value=user.gone_at.isoformat()))
    db.session.commit()
    backup.note_gone(uid, user.created_at)                 # (if it all stops right here, the next start does this: again)
    try:
        media.delete(core.app.instance_path, picture)
        backup.forget_picture(picture)
    except OSError as e:
        print(f'The picture of a deleted account is still there: {e}', flush=True)


def guest_gone(user):
    """A guest who never came back, and was in something of somebody else's: that stays right, with nobody's name on it. Commits."""
    names = {user.own_name, f'{user.own_name} (guest)'}      # (club_names.of: how a club's alerts have it)
    _rows(user, None, None)
    _named(user.id, names, GUEST)
    _empty(user, GUEST)
    from app import db
    db.session.commit()


def _was_on_discord(discord_id):
    """Where it's kept that whoever this is on Discord deleted their account: not who, only something nobody can read back."""
    from app import app
    return 'gone:' + hashlib.sha256(f'{app.secret_key}|gone|{discord_id}'.encode()).hexdigest()[:40]


def went(discord_id):
    """When whoever this is on Discord deleted their account (naive UTC), or None. What they wrote in a channel before that isn't read
    again, and nothing they write there makes them a new one: only using the bot does."""
    from app import BotSetting, db
    row = db.session.get(BotSetting, _was_on_discord(discord_id)) if discord_id else None
    return datetime.fromisoformat(row.value) if row else None


def _posts_down(uid):
    """What they put in a club's channel about themselves. A poll's announcement is the club's."""
    from app import DiscordPost
    DiscordPost.query.filter(DiscordPost.user_id == uid, DiscordPost.kind.in_(('rsvp', 'invite'))).update({'note': None}, synchronize_session='fetch')
    for p in DiscordPost.query.filter(DiscordPost.user_id == uid, DiscordPost.kind.in_(OWN_POSTS), DiscordPost.status.in_(('pending', 'posted'))):
        p.status, p.dirty = ('cancelled', False) if p.status == 'pending' else ('removing', True)


def _comments(uid):
    """The bot takes away its copies in the screenings' threads. What they typed in Discord themselves is theirs to delete there."""
    from app import DiscordDeletion, Message, ShowtimeThread, db
    for msg in Message.query.filter(Message.user_id == uid, Message.discord_message_id.isnot(None)):
        thread = msg.deletable_on_site and ShowtimeThread.query.filter_by(showtime_id=msg.showtime_id, group_id=msg.group_id).first()
        if thread:
            db.session.add(DiscordDeletion(thread_id=thread.thread_id, discord_message_id=msg.discord_message_id))


def _rows(user, email, discord_id):
    import notify
    import stubs
    from app import BotSetting, GamePost, GroupMembership, LoginToken, Poll, PollCategory, PollVote, Stub, StubPost, db
    import bot_talk
    uid = user.id
    bot_talk.forget(discord_id)
    stubs.forget_photos(user)
    stubs.drop(Stub.query.filter_by(user_id=uid).all(), all_of_them=True)
    if user.letterboxd_username:
        StubPost.query.filter(db.func.lower(StubPost.username) == user.letterboxd_username.lower()).delete(synchronize_session=False)
    still_open = db.session.query(PollCategory.id).join(Poll, Poll.id == PollCategory.poll_id).filter(Poll.status == 'open')
    PollVote.query.filter(PollVote.user_id == uid, PollVote.category_id.in_(still_open)).delete(synchronize_session=False)
    # An admin took them out of a club: their number at Discord stays with it, or a new account would be the way back in.
    out = GroupMembership.query.filter(GroupMembership.user_id == uid, GroupMembership.removed_discord_id.isnot(None))
    kept = {i for (i,) in out.with_entities(GroupMembership.id)}
    out.update({'club_name': None, 'join_token': None, 'calendar_token': None, 'invited_by': None}, synchronize_session=False)
    for model, col, _ in accounts.owned_columns():
        at = (model.__name__, col)
        mine = model.query.filter(getattr(model, col) == uid)
        if at in KEPT:
            continue
        if model.__table__.columns[col].nullable and at not in ALSO_GOES:
            mine.update({col: None}, synchronize_session=False)
        elif model is GroupMembership:
            mine.filter(GroupMembership.id.notin_(kept)).delete(synchronize_session=False)
        elif any(r.cascade.delete for r in model.__mapper__.relationships):
            for row in mine.all():
                db.session.delete(row)
            db.session.flush()
        else:
            mine.delete(synchronize_session=False)
    LoginToken.query.filter_by(guest_user_id=uid).update({'guest_user_id': None}, synchronize_session=False)
    LoginToken.query.filter(LoginToken.email.in_([e for e in (email, f'discord:{uid}') if e])).delete(synchronize_session=False)
    if discord_id:
        BotSetting.query.filter_by(key=notify.zips_key(discord_id)).delete(synchronize_session=False)
    for p in GamePost.query.filter(GamePost.payload_json.contains('"user_id"'), GamePost.status.in_(('waiting', 'approved'))):
        if json.loads(p.payload_json).get('user_id') == uid:
            p.status = 'expired'


def _named(uid, names, called=NAME):
    """Their name, where it was written down in other people's alerts and a club's posts: as a name by itself, "Ana's in" (joining.py) or
    "By Ana" (member_edits.py). A name somebody else goes by too is left: there's no telling whose it was."""
    from app import GamePost, GroupMembership, Notification, User, db
    others = {n for n, in db.session.query(User.own_name).filter(User.id != uid, User.is_active.is_(True))} | {
        n for n, in db.session.query(GroupMembership.club_name).filter(GroupMembership.user_id != uid, GroupMembership.club_name.isnot(None))}
    now = {w: s for n in names - others for w, s in ((n, called), (f"{n}'s in", f"{called}'s in"), (f'By {n}', f'By {called}'))}
    page = f'/people/{uid}'

    def without(x, key=None):
        if isinstance(x, dict):
            return {k: without(v, k) for k, v in x.items()}
        if isinstance(x, list):
            return [without(v, key) for v in x]
        return '/club' if key == 'link' and x == page else now.get(x, x) if isinstance(x, str) and key not in NOT_NAMES else x
    for model in (Notification, GamePost):
        for row in model.query.filter(model.payload_json.isnot(None)):
            was = json.loads(row.payload_json)
            if (said := without(was)) != was:
                row.payload_json = json.dumps(said)


def _empty(user, name=NAME):
    """Nothing's left of who they were but that there was somebody. No browser is signed in as them, and nobody can sign in."""
    for c in type(user).__table__.columns:
        if c.name not in ('id', 'created_at', 'name', 'avatar_color'):
            setattr(user, c.name, False if type(c.type).__name__ == 'Boolean' else None)
    user.own_name, user.avatar_color, user.session_key, user.gone_at = name, '#8d7f7a', secrets.token_hex(16), datetime.utcnow()


def again():
    """Whoever deleted their account and is here all the same, since a backup from before was put back. How many. (And it writes down
    anybody who's gone and isn't in that list: it stopped halfway.)"""
    import backup
    from app import User, app, db
    n = 0
    with app.app_context():
        try:
            known = backup.gone()
            for user in User.query.filter(User.gone_at.isnot(None)):
                if (user.id, str(user.created_at)) not in known:
                    backup.note_gone(user.id, user.created_at)
        except OSError as e:                              # the site starts all the same
            print(f"Can't read or write who deleted their account: {e}", flush=True)
            return 0
        for uid, made in known:
            user = db.session.get(User, uid)
            if user and not user.gone_at and not user.is_guest and str(user.created_at) == made:
                try:
                    _hand_over(user)
                    erase(user)
                    n += 1
                except Exception as e:                    # …and it's tried again the next time
                    db.session.rollback()
                    print(f'Deleting account {uid} again failed: {e!r}', flush=True)
    if n:
        print(f'{n} deleted account{"" if n == 1 else "s"} in the backup that was put back: deleted again', flush=True)
    return n


def _hand_over(user):
    """They'd made somebody else an admin before they went, or deleted the club, and the backup doesn't know: whoever's been in it
    longest is its admin; and with nobody else in it, it goes."""
    import references
    from app import GroupMembership, HOME_GROUP_ID, db
    for g in clubs_without_them(user):
        other = GroupMembership.query.filter(GroupMembership.group_id == g.id, GroupMembership.status == 'active', GroupMembership.user_id != user.id).order_by(
            GroupMembership.role != 'organizer', GroupMembership.joined_at).first()
        if other:
            other.role = 'admin'
        elif g.id != HOME_GROUP_ID:
            references.delete_club(g)
    db.session.commit()
