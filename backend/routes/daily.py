"""The day's puzzle (daily.py): for anybody, with an account or without, on the site and in Discord."""
from app import Group, User, _active_membership, _as_int, answer_error, app, current_user, db, jsonify, request, require_group_member
from routes.internal.common import club_only, club_or_channel, require_internal, resolve_discord_user
from routes.visitors import _asked, _too_fast, _visitor


def _who(group_id, make=False):
    """({user, visitor, group}, an error). A member plays in their club, if it has the puzzle on; everybody else just plays."""
    user, group = current_user(), None
    if user and group_id:
        err = require_group_member(group_id)
        if err:
            return None, err
        group = db.session.get(Group, group_id)
        if not group.puzzle_enabled:
            return None, (jsonify({'error': "The day's puzzle is off in this club.", 'code': 'off'}), 404)
    return {'user': user, 'visitor': None if user else _visitor(make), 'group': group}, None


def _closed(who):
    import visitors
    return not who['group'] and not visitors.open_()


@app.route('/api/daily')
def daily_puzzle():
    """?group_id=: {puzzle}: today's, and where you are in it (daily.look). None: there isn't one."""
    import daily
    who, err = _who(request.args.get('group_id', type=int))
    if err or (err := None if who['user'] else _too_fast()):
        return err
    return jsonify({'puzzle': None if _closed(who) else daily.look(**who)})


@app.route('/api/daily', methods=['POST'])
def daily_move():
    """{group_id?, day, turn, start} or a move of the game's own (daily.GAMES): what you see now."""
    import daily
    import visitors
    data = _asked()
    who, err = _who(_as_int(data.get('group_id')), make=True)
    if err or (err := None if who['user'] else _too_fast()):
        return err
    if _closed(who):
        return answer_error(visitors.CLOSED)
    now, why = daily.move(data, **who)
    return answer_error(why) if why else jsonify({'puzzle': now})


@app.route('/api/internal/daily', methods=['GET', 'POST'])
@require_internal
@club_only
def internal_daily():
    """The same in Discord: GET where you are, POST a move."""
    import daily
    data = (request.json or {}) if request.method == 'POST' else request.args
    user, err = resolve_discord_user(data)
    if err:
        return err
    group = db.session.get(Group, _as_int(data.get('group_id')) or 0)
    if not group or not group.puzzle_enabled:
        return jsonify({'error': "The day's puzzle is off in this club.", 'code': 'off'}), 404
    now, why = (daily.look(user, group=group), None) if request.method == 'GET' else daily.move(data, user, group=group, source='discord')
    return answer_error(why) if why else jsonify({'puzzle': now, **daily.sheet(user, group)})


@app.route('/api/internal/daily/card')
@require_internal
@club_or_channel
def internal_daily_card():
    """?member=&day=: how a member's puzzle went, as everyone sees it when they post it (daily.card)."""
    from datetime import date
    import daily
    group = db.session.get(Group, request.args.get('group_id', type=int) or 0)
    user = User.query.filter_by(discord_user_id=request.args.get('member') or '').first()
    try:
        day = date.fromisoformat(request.args.get('day') or '')
    except ValueError:
        day = None
    card = daily.card(user, group, day) if day and user and group and _active_membership(user, group.id) else None
    return jsonify(card) if card else (jsonify({'error': 'not_found'}), 404)
