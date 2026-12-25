"""The film games for anybody, with no account (visitors.py)."""
import ipaddress
import secrets

from app import HOME_GROUP_ID, answer_error, app, current_user, jsonify, request, require_auth, require_role, session, too_many
from routes.auth import _client_ip


def _visitor(make=False):
    """Who's playing: a random number in this browser's session, made with their first round (`make`), or their account."""
    user = current_user()
    if user:
        return f'u{user.id}'
    if make and not session.get('visitor'):
        session['visitor'] = secrets.token_urlsafe(16)
    return session.get('visitor')


def _round(r, err):
    import visitors
    return answer_error(err) if err else jsonify(visitors.as_dict(r))


def _place():
    """Where they're asking from. An IPv6 line has more addresses than anybody could count, so it's the line that counts."""
    ip = _client_ip()
    try:
        return str(ipaddress.ip_network(f'{ip}/64', strict=False)) if ':' in ip else ip
    except ValueError:
        return ip


def _asked():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _too_fast():
    import visitors
    if too_many('open games', _place(), visitors.LIMIT):
        return jsonify({'error': "That's a lot of rounds from one place. Give it an hour."}), 429
    return None


@app.route('/api/open')
def open_games():
    """{games}: the games anybody may play, with the round of each you're in the middle of. None: they're closed."""
    import visitors
    visitors.tidy()
    return jsonify({'games': visitors.summary(_visitor())})


@app.route('/api/open/start', methods=['POST'])
def open_start():
    """{kind, mode?, new?}: your next round of a game (visitors.start)."""
    import visitors
    data = _asked()
    return _too_fast() or _round(*visitors.start(_visitor(make=True), data.get('kind'), str(data.get('mode') or ''), data.get('new') is True))


@app.route('/api/open/answer', methods=['POST'])
def open_answer():
    """{round_id, choice, turn}: answer your round (`turn` as the round gave it), or 'more' to see more of a still."""
    import visitors
    data = _asked()
    return _too_fast() or _round(*visitors.answer(_visitor(), data.get('round_id'), data.get('choice'), on_turn=data.get('turn')))


@app.route('/api/open/played')
@require_auth
def open_played():
    """?group_id=: {played: {started, finished, days}}, how much visitors play, for the home club's admins. None for anybody else."""
    import visitors
    group_id = request.args.get('group_id', type=int)
    told = visitors.open_() and group_id == HOME_GROUP_ID and not require_role(current_user(), group_id, 'admin')[1]
    return jsonify({'played': visitors.played() if told else None})


@app.route('/api/open/still/<int:shared_id>-<int:step>-<signed>.jpg')
def open_still(shared_id, step, signed):
    """A still at a step, cut on this server: the same picture for everybody, so it may be kept along the way."""
    import visitors
    from flask import Response
    data = visitors.still_image(shared_id, step, signed)
    if data is None:
        return jsonify({'error': 'Not found'}), 404
    return Response(data, mimetype='image/jpeg', headers={'Cache-Control': 'public, max-age=172800, immutable'})
