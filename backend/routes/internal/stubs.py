"""Films watched, from the club's Discord channel (stubs.py): Filmlinkd's posts, the
🎟️ and 🏠 taps on them, and "Fix this film".
"""
import filmlinkd
import places
import stubs
from app import Group, StubPost, app, db, discord_server, jsonify, on_discord, request
from refused import Refused
from routes.internal.common import request_group, require_internal, resolve_discord_user


def _club(data):
    """The club connected to the server this came from. Raises Refused."""
    group = db.session.get(Group, request_group())
    server = discord_server(group.id) if group else None
    if not server or server.guild_id != str(data.get('guild_id') or ''):
        raise Refused("Do that in your club's server.", 403)
    return group


@app.route('/api/internal/stubs/post', methods=['POST'])
@require_internal
def internal_stub_post():
    """Filmlinkd posted in the club's channel: {message_id, embed}. {read: was it someone
    logging a film, facts: what to react with (None: nothing)}."""
    data = request.json or {}
    group = _club(data)
    read = filmlinkd.read(data.get('embed'), places.club_now(group).date())
    facts = stubs.from_post(group, str(data.get('message_id') or ''), read) if read else None
    if facts:
        stubs.fill_posters_soon()
    return jsonify({'read': bool(read), 'facts': facts})


@app.route('/api/internal/stubs/history', methods=['POST'])
@require_internal
def internal_stub_history():
    """Filmlinkd's older posts, a batch at a time: {channel_id, posts: [{message_id, embed}], upto}.
    {after: the message to read on from}. Nothing is ever reacted to or said about these."""
    data = request.json or {}
    posts = data.get('posts') if isinstance(data.get('posts'), list) else []
    return jsonify({'after': stubs.look_back(_club(data), str(data.get('channel_id') or '')[:30], posts[:100], data.get('upto'))})


@app.route('/api/internal/stubs/tap', methods=['POST'])
@require_internal
def internal_stub_tap():
    """{message_id, what: theatre | home, on}: a tap on any message in the channel. Most
    aren't about a film; those answer {} before anybody is looked up or added."""
    data = request.json or {}
    group = _club(data)
    if not StubPost.query.filter(StubPost.message_id == str(data.get('message_id') or ''), StubPost.stub_id.isnot(None)).first():
        return jsonify({})
    user, err = resolve_discord_user(data)
    if err:
        return err
    if not on_discord(user, group.id):
        return jsonify({})
    done = stubs.tap(group, user, data.get('message_id'), data.get('what'), bool(data.get('on')))
    return jsonify({**done, 'name': user.name} if done else {})


@app.route('/api/internal/stubs/fix', methods=['GET', 'POST'])
@require_internal
def internal_stub_fix():
    """"Fix this film" on a post, by the person it's about: the form, or their word on it
    (stubs.fix). Both answer {form, facts}."""
    data = request.args if request.method == 'GET' else request.json or {}
    group = _club(data)
    user, err = resolve_discord_user(data)
    if err:
        return err
    _, s = stubs.post_of(group, data.get('message_id'))
    if s.user_id != user.id:
        raise Refused(f"That's {s_name(s)}'s film. If you were there too, tap 🎟️ on it.", 403)
    if request.method == 'POST':
        stubs.fix(user, s, data)
    return jsonify({'form': stubs.form(user, s), 'facts': None if s.undone_at else stubs.facts(s, group)})


def s_name(s):
    from app import User
    return db.session.get(User, s.user_id).name


@app.route('/api/internal/stubs/gone', methods=['POST'])
@require_internal
def internal_stub_gone():
    """{message_ids}: deleted in the channel."""
    ids = (request.json or {}).get('message_ids')
    return jsonify({'gone': stubs.messages_gone(ids) if isinstance(ids, list) else 0})
