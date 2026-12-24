"""Somebody's Letterboxd export, sent to the bot in a DM (letterboxd_export.py)."""
import letterboxd
import letterboxd_export
import photos
from app import DiscordServer, DiscordServerMember, GroupMembership, app, jsonify, request
from refused import Refused
from routes.internal.common import require_internal, resolve_discord_user


def _sender(data):
    """Whoever sent it. In a club's Discord server and never used the bot: this is their first use, and makes the account that
    would have (_member, in members.py, is the same for an admin). Raises Refused for somebody in no club."""
    user, err = resolve_discord_user(data)
    if err:
        there = DiscordServerMember.query.filter_by(discord_user_id=str(data.get('discord_user_id') or '')).all()
        server = DiscordServer.query.filter(DiscordServer.guild_id.in_([m.guild_id for m in there]), DiscordServer.group_id.isnot(None)).first() if there else None
        if server:
            user, err = resolve_discord_user({**data, 'create': '1', 'group_id': server.group_id, 'guild_id': server.guild_id})
    if err or not GroupMembership.query.filter_by(user_id=user.id, status='active').first():
        raise Refused("You're not in a club here.", 403, 'no_club')
    return user


@app.route('/api/internal/letterboxd/export', methods=['POST', 'DELETE'])
@require_internal
def internal_letterboxd_export():
    """POST {url: the file's address at Discord, name}: bring it in. {said: what to tell them, a line each}. The file is only
    fetched for somebody in a club, and isn't kept. DELETE: everything they brought in with one goes, the watchlist too."""
    data = request.json or {}
    user = _sender(data)
    if request.method == 'DELETE':
        letterboxd_export.take_out(user)
        letterboxd.remove_import(user)
        return jsonify(letterboxd.status(user))
    try:
        file = photos.fetch(data.get('url'))
    except photos.Away:
        raise Refused("Discord wouldn't give me that file. Try sending it again.", 502)
    if not file:
        raise Refused(f"I couldn't open that file. If it's over {photos.MAX_BYTES // 1024 ** 2} MB, bring it in on the site instead.")
    done = letterboxd_export.bring_in(user, file, str(data.get('name') or ''))
    return jsonify({'said': done['said']})
