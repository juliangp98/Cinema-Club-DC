"""Somebody's Letterboxd export, sent to the bot in a DM (letterboxd_export.py)."""
from datetime import datetime, timedelta

import letterboxd
import letterboxd_export
import photos
from app import BotSetting, DiscordServer, DiscordServerMember, GroupMembership, _utcnow_naive, app, db, jsonify, request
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


TELL_AGAIN = timedelta(days=30)


@app.route('/api/internal/letterboxd/dropped', methods=['POST'])
@require_internal
def internal_letterboxd_dropped():
    """Somebody dropped their export in a channel, where everybody can download it: {tell: whether to say so in a DM}, once a month at
    most, and never to somebody who's pressed "Don't tell me again" there. With `quiet` (true or false): that button, and taking it back.
    Kept by their Discord id (they may have no account here): "never", or when they were last told."""
    data = request.json or {}
    who = str(data.get('discord_user_id') or '')
    if not who.isdigit():
        return jsonify({'error': 'discord_user_id required'}), 400
    key, now = f'zip-told:{who}'[:60], _utcnow_naive()
    kept = db.session.get(BotSetting, key)
    if isinstance(data.get('quiet'), bool):
        tell, value = not data['quiet'], 'never' if data['quiet'] else now.isoformat()
    else:
        tell = not kept or kept.value != 'never' and now - datetime.fromisoformat(kept.value) >= TELL_AGAIN
        value = now.isoformat() if tell else kept.value
    db.session.merge(BotSetting(key=key, value=value))
    db.session.commit()
    return jsonify({'tell': tell})
