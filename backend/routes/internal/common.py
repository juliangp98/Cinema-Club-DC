"""What every part of the bot's API uses: the internal-token check, the
account behind a Discord user (made on first use in a club's server), and who may
see what a club's people are up to.

The token says it's the bot asking, never who for. Anybody on Discord can send the bot a
message, so a route that names a club's members, or says what they've done, plan, own or wrote,
asks club_people (or @club_only, @club_or_channel) about whoever pressed.
"""
import random

import app as core
import club_names
from app import (AVATAR_COLORS, DiscordServer, DiscordServerMember, Group, GroupMembership, HOME_GROUP_ID, INTERNAL_API_TOKEN,
    IntegrityError, User, _as_int, db, follow_discord_avatar, jsonify, on_discord, request, require_role, role_at_least, secrets, wraps)
from refused import Refused


def pressed_there(data, group_id):
    """Whether they're using the bot in this club's own server right now: the bot says so (`create`), for this
    club, and the server it names (`guild_id`) is the club's. The home club's isn't known until its first use
    registers it (discord_servers.adopt_home): till then, any that isn't another club's."""
    if str(data.get('create', '')).lower() not in ('1', 'true') or not group_id or _as_int(data.get('group_id')) != group_id:
        return False
    guild, server = str(data.get('guild_id') or ''), core.discord_server(group_id)
    if server or group_id != HOME_GROUP_ID:
        return bool(server) and server.guild_id == guild
    claimed = db.session.get(DiscordServer, guild) if guild else None
    return not (claimed and claimed.group_id)


def resolve_discord_user(data):
    """The account behind a Discord user, for the bot's internal endpoints.

    Discord members don't need a site account: the first time someone uses a
    personal command in a connected club's server (pressed_there), they get a
    Discord-only account — no email, no site login unless they "Sign in with
    Discord" — and join that server's club. Discord-only accounts follow the
    member's current Discord name. Returns (user, error).
    """
    discord_id = str(data.get('discord_user_id') or '').strip()
    if not discord_id.isdigit():
        return None, (jsonify({'error': 'discord_user_id required'}), 400)
    create = pressed_there(data, _as_int(data.get('group_id')))
    name = (data.get('discord_name') or '').strip()[:100]

    user = User.query.filter_by(discord_user_id=discord_id).first()
    if user is None:
        if not create:
            return None, (jsonify({'error': 'no_account'}), 404)
        user = User(discord_user_id=discord_id, name=name or 'Discord member',
                    avatar_color=random.choice(AVATAR_COLORS), is_active=True)
        db.session.add(user)
        try:
            db.session.flush()
        except IntegrityError:        # created by a simultaneous command
            db.session.rollback()
            user = User.query.filter_by(discord_user_id=discord_id).first()
    if not user or not user.is_active:
        return None, (jsonify({'error': 'no_account'}), 404)

    if user.email is None and name:
        user.name = name
    if data.get('discord_username'):
        user.discord_username = str(data['discord_username'])[:40]
    if data.get('discord_avatar'):
        follow_discord_avatar(user, str(data['discord_avatar']))

    # Being in a club's server is membership of its club.
    group = db.session.get(Group, _as_int(data.get('group_id'))) if create else None
    if group:
        membership = GroupMembership.query.filter_by(user_id=user.id, group_id=group.id).first()
        import joining
        if membership and (membership.status in ('active', 'invited') or membership.is_out):
            membership.status = 'active' if membership.status == 'invited' else membership.status
        elif joining.taken_out(group.id, discord_id):       # (from another account than this one)
            pass
        elif membership:                                     # (asked to join)
            membership.status = 'active'
        else:
            db.session.add(GroupMembership(user_id=user.id, group_id=group.id, role='member', status='active'))
        guild = str(data.get('guild_id') or '') or None
        if guild and group.id == HOME_GROUP_ID:          # the home server's first use registers it
            import discord_servers
            db.session.flush()
            discord_servers.adopt_home(guild)
        # They're using it there, so they're in that server. (No server id: the
        # home server from before servers were per club — never another club's.)
        if (guild or group.id == HOME_GROUP_ID) and \
                not DiscordServerMember.query.filter_by(guild_id=guild, discord_user_id=discord_id).first():
            db.session.add(DiscordServerMember(guild_id=guild, discord_user_id=discord_id))
            _present_changed()
    db.session.commit()
    return user, None

def require_internal(f):
    """Auth for /api/internal/* — shared-secret header used by the Discord bot
    over the Docker network. Rejects everything when the token is unset."""
    @wraps(f)
    def decorated(*args, **kwargs):
        supplied = request.headers.get('X-Internal-Token', '')
        if not INTERNAL_API_TOKEN or not secrets.compare_digest(supplied, INTERNAL_API_TOKEN):
            return jsonify({'error': 'Forbidden'}), 403
        body = request.get_json(silent=True) if request.method != 'GET' else None
        club_names.for_club(_as_int((body if isinstance(body, dict) else {}).get('group_id')) or request.args.get('group_id', type=int))
        return f(*args, **kwargs)
    return decorated


def _asked():
    """What a request says: its body, or a GET's query."""
    body = request.get_json(silent=True) if request.method != 'GET' else None
    return body if isinstance(body, dict) else request.args


def club_people(group_id, channel=False):
    """None if whoever's asking is one of this club's people, or the error. They are when they're an active
    member, or in its Discord server (or pressing it there now: pressed_there) and haven't left the
    club or been taken out of it. A request that names nobody is refused. `channel`: except one that says `public=1`,
    where a post in the club's channel is made of the answer: that has to name a club."""
    asked = _asked()
    discord_id = str(asked.get('discord_user_id') or '')
    if not discord_id:
        if not channel or str(asked.get('public') or '') != '1':
            return jsonify({'error': 'discord_user_id required'}), 400
        return None if group_id and db.session.get(Group, group_id) else (jsonify({'error': 'Group not found'}), 404)
    user = User.query.filter_by(discord_user_id=discord_id).first()
    if user and not user.is_active:
        return jsonify({'error': 'no_account'}), 404
    row = GroupMembership.query.filter_by(user_id=user.id, group_id=group_id).first() if user and group_id else None
    if row and row.status == 'active':
        return None
    import joining
    if group_id and not (row and row.is_out) and (pressed_there(asked, group_id) or discord_id in in_server(group_id)) \
            and not joining.taken_out(group_id, discord_id):
        return None
    return (jsonify({'error': 'not_member'}), 403) if user else (jsonify({'error': 'no_account'}), 404)


def club_only(f, channel=False):
    """For a route about the club the request names: only its people get an answer (club_people)."""
    @wraps(f)
    def decorated(*args, **kwargs):
        return club_people(request_group(), channel) or f(*args, **kwargs)
    return decorated


def club_or_channel(f):
    """The same, for one the bot also makes a post in the club's channel of (`public=1`)."""
    return club_only(f, channel=True)


def _present_changed():
    from flask import g, has_request_context
    if has_request_context():
        g.discord_present = g.discord_servers = None


def is_read_only(user, group_id):
    """In the club, and only to look. (Somebody new in its server isn't: their first press makes them a member.)"""
    row = GroupMembership.query.filter_by(user_id=user.id, group_id=group_id, status='active').first() if user and group_id else None
    return row is not None and not role_at_least(row, 'member')


def _discord_member(discord_id, group_id):
    """Someone else, by Discord id: an active account in this club's server."""
    user = User.query.filter_by(discord_user_id=str(discord_id or '')).first()
    return user if user and user.is_active and on_discord(user, group_id) else None


def in_server(group_id):
    """The Discord ids of everyone in this club's server."""
    return core._present(group_id)[0]


def club_admin(data):
    """(the admin, their club, error) for editing a member from Discord. The club is
    the one connected to the server they're in, looked up here: Discord's own
    permissions, or what the bot says about someone, don't make an admin."""
    admin, err = resolve_discord_user(data)
    if err:
        return None, None, err
    group = db.session.get(Group, request_group() or 0)
    server = core.discord_server(group.id) if group else None
    if not server or server.guild_id != str(data.get('guild_id') or ''):
        return None, None, (jsonify({'error': "Do that in your club's server."}), 403)
    _, err = require_role(admin, group.id, 'admin')
    return admin, group, err


def runs_club(data, group):
    """None if they may change this club's settings from Discord, or the error: its organizers and
    admins may, and (`is_admin`) whoever the bot saw manage the Discord server."""
    return None if data.get('is_admin') in (True, '1') else organizes(data, group)


def organizes(data, group):
    """None if they're one of the club's organizers or admins, or the error."""
    user, err = resolve_discord_user(data)
    return err or require_role(user, group.id, 'organizer')[1]


def request_scope(people=False):
    """What a bot request is about: its club (?group_id), or — in a server
    that isn't connected — the city it names (?city=), as a places.CityScope.
    `people`: the answer says who's going or what members want, so somebody who
    isn't one of the club's gets its city instead, and nobody's plans."""
    import places
    group_id = request.args.get('group_id', type=int)
    group = db.session.get(Group, group_id) if group_id else None
    if group and people and (err := club_people(group.id, channel=True)):
        if err[1] == 400:
            raise Refused('discord_user_id required')
        return places.scope(None, None, places.club_city(group))
    return group if group else places.scope(None, None, request.args.get('city'))


def request_group():
    """The club a bot request is for (its group_id), or None."""
    return _as_int(_asked().get('group_id')) or request.args.get('group_id', type=int)
