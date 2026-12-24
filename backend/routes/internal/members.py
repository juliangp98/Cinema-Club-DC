"""Letterboxd from Discord (in /profile), a club admin's Edit member, and telling a
member privately what an admin changed for them (member_edits.py).
"""
import letterboxd
import member_edits
from app import (Notification, User, _as_int, _utcnow_naive, app, db, follow_discord_avatar, jsonify, request)
from refused import Refused
from routes.internal.common import club_admin, in_server, require_internal, resolve_discord_user


# ─── Your own ─────────────────────────────────────────────────────────────────

@app.route('/api/internal/letterboxd', methods=['GET', 'POST', 'DELETE'])
@require_internal
def internal_letterboxd():
    """Letterboxd, in /profile: yours. POST {username} connects it, DELETE disconnects it; no
    site account needed. The checks are the site's (letterboxd.connect)."""
    data = request.args if request.method == 'GET' else request.json or {}
    user, err = resolve_discord_user(data)
    if err:
        return err
    if request.method == 'POST':
        letterboxd.connect(user, data.get('username'))
    elif request.method == 'DELETE':
        member_edits.disconnect_own(user)
    return jsonify(letterboxd.status(user))


@app.route('/api/internal/letterboxd/owner', methods=['POST'])
@require_internal
def internal_letterboxd_owner():
    """{mine}: "It's mine" / "Not my account" under what an admin connected."""
    data = request.json or {}
    user, err = resolve_discord_user(data)
    if err:
        return err
    member_edits.answer_letterboxd(user, bool(data.get('mine')))
    return jsonify(letterboxd.status(user))


@app.route('/api/internal/letterboxd/theatre', methods=['GET', 'POST'])
@require_internal
def internal_theatre_guesses():
    """"Which of these did you see at the theatre?" (letterboxd.theatre_guesses)."""
    data = request.args if request.method == 'GET' else request.json or {}
    user, err = resolve_discord_user(data)
    if err:
        return err
    if request.method == 'GET':
        return jsonify({'items': letterboxd.theatre_guesses(user)})
    seen, asked = letterboxd.read_answers(data)
    return jsonify({'added': letterboxd.saw_at_theatre(user, seen, asked)})


# ─── An admin, for a member ───────────────────────────────────────────────────

def _member(data, group, create=False):
    """(user id, None) for the member picked in Discord, or (None, their name) when
    they've never used the bot. `create`: a change needs an account, so they get the
    Discord-only one they'd have got by using the bot themselves. Only someone in the
    club's server, which is what makes them a member: a Discord id alone lets nobody in."""
    from app import GroupMembership
    discord_id = str(data.get('member_discord_id') or '')
    if discord_id not in in_server(group.id):
        raise Refused("They aren't in this server. A club member who isn't can be edited on the site, under Members.", 404)
    user = User.query.filter_by(discord_user_id=discord_id).first()
    here = user and GroupMembership.query.filter_by(user_id=user.id, group_id=group.id).first()
    if here and here.status != 'active':                 # asked to join, invited, or removed: not this button's to settle
        raise Refused("They aren't in the club yet. See Members on the site.", 404)
    name = str(data.get('member_name') or 'Discord member')
    if not user or not here:
        if not create:
            return None, name
        user, err = resolve_discord_user({'discord_user_id': discord_id, 'discord_name': name, 'create': True,
                                          'group_id': group.id, 'guild_id': data.get('guild_id')})
        if err:
            raise Refused('Pick a member of the server.', 404)
        if data.get('member_avatar'):
            follow_discord_avatar(user, str(data['member_avatar']))
            db.session.commit()
    return user.id, None


@app.route('/api/internal/members/edit', methods=['GET', 'POST'])
@require_internal
def internal_edit_member():
    """Edit member: the same as Members → Edit on the site. {member_discord_id,
    member_name, member_avatar} is who; POST {do, …} makes one change."""
    data = request.args if request.method == 'GET' else request.json or {}
    admin, group, err = club_admin(data)
    if err:
        return err
    changing = request.method == 'POST'
    uid, stranger = _member(data, group, create=changing)
    if stranger:
        return jsonify(member_edits.blank_view(stranger))
    if changing:
        member_edits.apply(admin, group, uid, data, 'discord')
    return jsonify(member_edits.view(group, *member_edits.member_of(group, uid), admin))


@app.route('/api/internal/members/letterboxds')
@require_internal
def internal_letterboxds():
    """Who in the club has a Letterboxd connected, and whose are still nobody's (admins). Connecting one: Edit member, above."""
    admin, group, err = club_admin(request.args)
    return err or jsonify(member_edits.whose_letterboxd(group, admin))


@app.route('/api/internal/members/screenings')
@require_internal
def internal_past_screenings():
    """?q=: past screenings to add to someone's history (admins)."""
    _, group, err = club_admin(request.args)
    return err or jsonify(member_edits.screenings(group, request.args.get('q')))


# ─── "An admin changed this for you" ──────────────────────────────────────────

@app.route('/api/internal/news', methods=['GET', 'POST'])
@require_internal
def internal_news():
    """What club admins changed for someone since they were last told; the bot says
    it privately the next time they use it, then POSTs {ids} as told."""
    data = request.args if request.method == 'GET' else request.json or {}
    user = User.query.filter_by(discord_user_id=str(data.get('discord_user_id') or '')).first()
    if not user or not user.is_active:
        return jsonify({'items': []})
    if request.method == 'GET':
        return jsonify({'items': member_edits.news(user)})
    ids = [i for i in (_as_int(x) for x in data.get('ids') or []) if i]
    Notification.query.filter(Notification.user_id == user.id, Notification.kind == 'member_edit', Notification.id.in_(ids),
                              Notification.read_at.is_(None)).update({'read_at': _utcnow_naive()}, synchronize_session=False)
    db.session.commit()
    return jsonify({'items': []})
