"""The puzzles (puzzles.py): the day's, and any of them any time; for anybody, with an account or without, on the site and in
Discord. `game`: which, or nothing for the day's."""
from app import Group, _as_int, answer_error, app, current_user, db, jsonify, request, require_auth, require_group_member, require_role
from routes.internal.common import club_only, club_or_channel, require_internal, resolve_discord_user
from routes.visitors import _asked, _place, _too_fast, _visitor

OFF = {'error': 'The puzzles are off in this club.', 'code': 'off'}


def _who(group_id, make=False):
    """({user, visitor, group}, an error). A member plays in their club, if it has the puzzles on; everybody else just plays."""
    import visitors
    user, group = current_user(), None
    if user and group_id:
        err = require_group_member(group_id)
        if err:
            return None, err
        group = db.session.get(Group, group_id)
        if not group.puzzle_enabled:
            return None, (jsonify(OFF), 404)
    if not group and (err := _too_fast()):                      # (somebody signed in but in no club is as good as a visitor)
        return None, err
    if not group and not visitors.open_():
        return None, answer_error(visitors.CLOSED)
    return {'user': user, 'visitor': None if user else _visitor(make), 'group': group}, None


@app.route('/api/puzzles')
def puzzle_games():
    """?group_id=: {games: the ones there are any time (puzzles.anytime), left: the kernels they can still pay you today}."""
    import puzzles
    who, err = _who(request.args.get('group_id', type=int))
    return err or jsonify({'games': puzzles.anytime(**who), 'left': puzzles.left_today(who['user'], who['group'])[1] if who['group'] else 0})


@app.route('/api/puzzle')
def puzzle():
    """?group_id=&game=: {puzzle}: the day's or your one of a game, and where you are in it (puzzles.look). None: there isn't one."""
    import puzzles
    who, err = _who(request.args.get('group_id', type=int))
    return err or jsonify({'puzzle': puzzles.look(**who, game=request.args.get('game') or '')})


@app.route('/api/puzzle', methods=['POST'])
def puzzle_move():
    """{group_id?, game?, day?, turn, start | new | a move of the game's own} (puzzles.move): what you see now."""
    import puzzles
    data = _asked()
    who, err = _who(_as_int(data.get('group_id')), make=True)
    if err:
        return err
    now, why = puzzles.move(data, **who)
    return answer_error(why) if why else jsonify({'puzzle': now})


@app.route('/api/puzzle/ask', methods=['POST'])
@require_auth
def puzzle_ask():
    """{group_id, play, n}: an answer of yours it wouldn't take should count, you say (should_count.py): what you see now."""
    import puzzles
    data = _asked()
    who, err = _who(_as_int(data.get('group_id')))
    if err or not who['group']:
        return err or (jsonify({'error': 'Only a club’s members can send one.'}), 403)
    return jsonify({'puzzle': puzzles.ask(who['user'], who['group'], data.get('play'), data.get('n'))})


@app.route('/api/groups/<slug>/answers', methods=['GET', 'POST'])
@require_auth
def answers_to_check(slug):
    """Those, for whoever runs the home club: {waiting, more} (should_count.to_check). POST {id, film?}: yes, it was that film; without one, no."""
    import should_count
    from routes.clubs import _club_for
    group, err = _club_for(slug, 'organizer')
    if err:
        return err
    data = _asked() if request.method == 'POST' else {}
    return jsonify(should_count.decide(group, current_user(), data.get('id'), data.get('film')) if data else should_count.to_check(group, current_user()))


@app.route('/api/puzzle/titles')
def puzzle_titles():
    """?q=: {titles: TMDB's films for what's being typed} (puzzles.titles)."""
    import puzzles
    import visitors
    user = current_user()
    if not user and not visitors.open_():
        return jsonify({'titles': []})
    return jsonify({'titles': puzzles.titles(request.args.get('q'), f'u{user.id}' if user else _place())})


@app.route('/api/internal/puzzles')
@require_internal
@club_only
def internal_puzzles():
    """The games there are any time, in Discord, today's, and what a title typed by itself could be for."""
    import puzzles
    user, group, err = _in_discord(request.args)
    return err or jsonify({'games': puzzles.anytime(user), 'left': puzzles.left_today(user, group)[1], 'today': puzzles.waiting(user, group), 'typing': puzzles.typing(user, group)})


@app.route('/api/internal/puzzle', methods=['GET', 'POST'])
@require_internal
@club_only
def internal_puzzle():
    """The same as /api/puzzle, with `sheet`: the picture of where you are. ?play=: one of yours that's done."""
    import puzzles
    data = (request.json or {}) if request.method == 'POST' else request.args
    user, group, err = _in_discord(data)
    if err:
        return err
    if request.method == 'POST':
        now, why = puzzles.move(data, user, group=group, source='discord')
        if why:
            return answer_error(why)
    elif data.get('play'):
        now = puzzles.over(user, group, data['play'])
    else:
        now = puzzles.look(user, group=group, game=data.get('game') or '')
    return jsonify({'puzzle': now, 'sheet': puzzles.sheet(now['play']['id']) if now and now['play'] else None})


def _in_discord(data):
    user, err = resolve_discord_user(data)
    if err:
        return None, None, err
    group = db.session.get(Group, _as_int(data.get('group_id')) or 0)
    return (user, group, None) if group and group.puzzle_enabled else (None, None, (jsonify(OFF), 404))


@app.route('/api/internal/puzzle/ask', methods=['POST'])
@require_internal
@club_only
def internal_puzzle_ask():
    """The same as /api/puzzle/ask."""
    import puzzles
    data = request.json or {}
    user, group, err = _in_discord(data)
    return err or jsonify({'puzzle': puzzles.ask(user, group, data.get('play'), _as_int(data.get('n')))})


@app.route('/api/internal/puzzle/answers', methods=['GET', 'POST'])
@require_internal
@club_only
def internal_answers_to_check():
    """The same as a club's /answers."""
    import should_count
    data = (request.json or {}) if request.method == 'POST' else request.args
    user, err = resolve_discord_user(data)
    group = db.session.get(Group, _as_int(data.get('group_id')) or 0) if not err else None
    if not err and not group:
        err = jsonify({'error': 'Group not found'}), 404
    _, err = (None, err) if err else require_role(user, group.id, 'organizer')
    if err:
        return err
    return jsonify(should_count.decide(group, user, _as_int(data.get('id')), _as_int(data.get('film'))) if request.method == 'POST' else should_count.to_check(group, user))


@app.route('/api/internal/puzzle/titles')
@require_internal
def internal_puzzle_titles():
    """?q=&who=: TMDB's films for what's being typed, for the list Discord shows."""
    import puzzles
    return jsonify({'titles': puzzles.titles(request.args.get('q'), f"d{request.args.get('who')}")})


@app.route('/api/internal/puzzle/card')
@require_internal
@club_or_channel
def internal_puzzle_card():
    """?play=: how a member's went, as everyone sees it when they post it (puzzles.card)."""
    import puzzles
    group = db.session.get(Group, request.args.get('group_id', type=int) or 0)
    card = puzzles.card(group, request.args.get('play')) if group else None
    return jsonify(card) if card else (jsonify({'error': 'not_found'}), 404)
