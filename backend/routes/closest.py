"""Closest without going over (closest.py), on the site and for the bot."""
import closest
import stakes
from app import Closest, Group, _active_membership, _as_int, app, current_user, db, jsonify, only_looks_on, request, require_auth, require_group_member
from routes.internal.challenges import _key, _who, made
from routes.internal.common import require_internal, resolve_discord_user


def _table(group, user):
    """What there is to see: {enabled, takes_part, on: the one that's on, last: the latest that's been decided}."""
    c, done = closest.on_now(group.id), closest.last(group.id)
    return {'enabled': bool(group.challenges_enabled), 'takes_part': not only_looks_on(user, group.id), 'on': c and closest.as_dict(c, user.id),
            'last': done and closest.as_dict(done, user.id)}


def _act(c, user, action, data):
    """guess {guess} or cancel. An error, or None."""
    if c.status == 'open' and c.closes_at <= stakes.now():
        closest.settle(c)
    return {'guess': lambda: closest.guess(c, user, data.get('guess')), 'cancel': lambda: closest.cancel(c, user)}.get(action, lambda: 'Unknown action')()


# ─── The site ─────────────────────────────────────────────────────────────────

@app.route('/api/closest')
@require_auth
def get_closest():
    """?group_id=: what there is to see, and with &deal=1 a film to start one about (&but=: not this one)."""
    gid = request.args.get('group_id', type=int)
    err = require_group_member(gid)
    if err:
        return err
    group, user = db.session.get(Group, gid), current_user()
    if request.args.get('deal'):
        return jsonify({'film': closest.deal(group, request.args.get('but', type=int))})
    return jsonify(_table(group, user))


@app.route('/api/closest', methods=['POST'])
@require_auth
def start_closest():
    """{group_id, film, deadline, announce}: start one."""
    data = request.json or {}
    gid = _as_int(data.get('group_id'))
    err = require_group_member(gid)
    if err:
        return err
    group, user = db.session.get(Group, gid), current_user()
    c, err = closest.start(group, user, data)
    if err:
        return jsonify({'error': err}), 400
    stakes.announce(c, user, data.get('announce'))
    return jsonify(_table(group, user)), 201


@app.route('/api/closest/<int:closest_id>/<action>', methods=['POST'])
@require_auth
def closest_action(closest_id, action):
    """guess {guess: what they typed, or whole dollars} or cancel."""
    c, user = db.session.get(Closest, closest_id), current_user()
    if not c or not _active_membership(user, c.group_id):
        return jsonify({'error': 'Not found'}), 404
    err = _act(c, user, action, request.get_json(silent=True) or {})
    return (jsonify({'error': err}), 400) if err else jsonify(_table(db.session.get(Group, c.group_id), user))


# ─── The bot ──────────────────────────────────────────────────────────────────

@app.route('/api/internal/closest')
@require_internal
def internal_closest():
    """What there is to see, in the club or (&round=) one of them; with &deal=1, what starting one takes: a film (&film= the one
    they were dealt, &but= not that one), when it would close, and whether it can go in the channel."""
    import challenges
    user, group, err = _who(request.args, starting=bool(request.args.get('deal')))
    if err:
        return err
    out = _table(group, user)
    if request.args.get('round'):
        c = db.session.get(Closest, request.args.get('round', type=int) or 0)
        if not c or c.group_id != group.id:
            return jsonify({'error': 'not_found'}), 404
        out['round'] = closest.as_dict(c, user.id) if c.status != 'cancelled' else None
    if request.args.get('deal'):
        film = closest.dealt(request.args.get('film', type=int)) or closest.deal(group, request.args.get('but', type=int))
        out.update(stakes.for_starting(group, user), film=film, closes={k: challenges._deadline(group, k).isoformat() + '+00:00' for k in challenges.DEADLINES})
    return jsonify(out)


@app.route('/api/internal/closest', methods=['POST'])
@require_internal
def internal_closest_action():
    """{action: start {film, deadline, announce, channel_id, key} | guess {round, guess} | cancel {round}}: how it stands now."""
    data = request.json or {}
    if data.get('action') == 'start':
        user, group, err = _who(data)
        return err or made(_key(user, data, 'closest:'), user, lambda: closest.start(group, user, data),
                           lambda c: stakes.announce(c, user, data.get('announce'), data.get('channel_id')), Closest, closest.as_dict)
    user, err = resolve_discord_user(data)
    if err:
        return err
    c = db.session.get(Closest, _as_int(data.get('round')) or 0)
    if not c or not _active_membership(user, c.group_id):
        return jsonify({'error': 'not_found'}), 404
    err = _act(c, user, data.get('action'), data)
    return (jsonify({'error': err}), 400) if err else jsonify(closest.as_dict(c, user.id))
