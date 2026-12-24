"""The quiz games (R15, quizzes.py): what a club has on, starting a round,
answering it — on the site and, through the internal API, in Discord."""
from app import Group, _as_int, answer_error, app, current_user, db, jsonify, request, require_auth, require_group_member
from routes.internal.common import require_internal, resolve_discord_user


def _group(data):
    return db.session.get(Group, _as_int(data.get('group_id')) or 0)


def _round(r, err):
    import quizzes
    if err:
        return answer_error(err)
    return jsonify(quizzes.as_dict(r))


@app.route('/api/quizzes')
@require_auth
def quiz_games():
    """{games: [...]}: the club's quiz games that are on, with your round in each."""
    import quizzes
    group_id = request.args.get('group_id', type=int)
    err = require_group_member(group_id)
    if err:
        return err
    return jsonify({'games': quizzes.summary(db.session.get(Group, group_id), current_user())})


@app.route('/api/quizzes/start', methods=['POST'])
@require_auth
def quiz_start():
    """{group_id, kind, decade?}: your round of a game (the open one, or a new
    one; Higher or lower in a decade, one of quizzes.decades)."""
    import quizzes
    data = request.json or {}
    return _round(*quizzes.start(_group(data), current_user(), data.get('kind'), decade=_as_int(data.get('decade'))))


# ─── Play's game pages (Phase 3, game_pages.py) ───────────────────────────────

@app.route('/api/play/<game>')
@require_auth
def game_page(game):
    """?group_id=&period=month|year|all: a game page's numbers: yours, your
    history, the club's board and the game's modes (trivia, higher-lower, bingo)."""
    import game_pages
    pages = {'trivia': game_pages.trivia, 'higher-lower': game_pages.higher_lower, 'bingo': game_pages.bingo}
    if game not in pages:
        return jsonify({'error': 'Not found'}), 404
    group_id = request.args.get('group_id', type=int)
    err = require_group_member(group_id)
    if err:
        return err
    return jsonify(pages[game](db.session.get(Group, group_id), current_user(), request.args.get('period', 'month')))


@app.route('/api/quizzes/answer', methods=['POST'])
@require_auth
def quiz_answer():
    """{group_id, round_id, choice, turn}: answer your round (`turn` as the round gave it)."""
    import quizzes
    data = request.json or {}
    return _round(*quizzes.answer(_group(data), current_user(), _as_int(data.get('round_id')), data.get('choice'),
                                  on_turn=data.get('turn')))


@app.route('/api/quizzes/not-this', methods=['POST'])
@require_auth
def quiz_not_this():
    """{group_id, round_id, out?}: an organizer or admin says a finished round's still gives the film away (quizzes.not_this)."""
    import quizzes
    data = request.json or {}
    return _round(*quizzes.not_this(_group(data), current_user(), _as_int(data.get('round_id')) or 0, data.get('out') is not False))


@app.route('/api/quizzes/still/<int:round_id>/<token_step>.jpg')
def quiz_still(round_id, token_step):
    """A round's still at a step, cropped (quizzes.still_image). The round's
    random token is the key: Discord fetches these too, without a session."""
    import quizzes
    from app import QuizRound
    from flask import Response
    r = db.session.get(QuizRound, round_id)
    data = quizzes.still_image(r, token_step) if r and r.kind == 'still' else None
    if data is None:
        return jsonify({'error': 'Not found'}), 404
    return Response(data, mimetype='image/jpeg', headers={'Cache-Control': 'private, max-age=86400'})


@app.route('/api/internal/quizzes', methods=['GET', 'POST'])
@require_internal
def internal_quizzes():
    """The quiz games in Discord: GET the club's games (with your rounds); POST
    {action: start, kind, decade?}, {action: answer, round_id, choice, turn} or {action: not-this, round_id, out?}."""
    import quizzes
    data = (request.json or {}) if request.method == 'POST' else request.args
    user, err = resolve_discord_user(data)
    if err:
        return err
    group = _group(data)
    if not group:
        return jsonify({'error': 'Group not found'}), 404
    if request.method == 'GET':
        return jsonify({'games': quizzes.summary(group, user)})
    if data.get('action') == 'start':
        return _round(*quizzes.start(group, user, data.get('kind'), source='discord', decade=_as_int(data.get('decade'))))
    if data.get('action') == 'not-this':
        return _round(*quizzes.not_this(group, user, _as_int(data.get('round_id')) or 0, data.get('out') is not False))
    return _round(*quizzes.answer(group, user, _as_int(data.get('round_id')), data.get('choice'), on_turn=data.get('turn')))


@app.route('/api/internal/quizzes/<int:round_id>')
@require_internal
def internal_quiz_round(round_id):
    """One of your rounds: where it stands, or how it went (quizzes.result)."""
    import quizzes
    user, err = resolve_discord_user(request.args)
    if err:
        return err
    r = quizzes.yours(_group(request.args), user, round_id)
    return jsonify(quizzes.result(r)) if r else (jsonify({'error': 'not_found'}), 404)


@app.route('/api/internal/quizzes/<int:round_id>/card')
@require_internal
def internal_quiz_card(round_id):
    """How a finished round went, as everyone sees it when its player posts it (quizzes.score_card)."""
    import quizzes
    from app import QuizRound
    r, group = db.session.get(QuizRound, round_id), _group(request.args)
    if not r or not group or r.group_id != group.id or r.status != 'done':
        return jsonify({'error': 'not_found'}), 404
    return jsonify(quizzes.score_card(r))


@app.route('/api/internal/quizzes/puzzles', methods=['GET', 'POST'])
@require_internal
def internal_emoji_plots():
    """The Emoji plot puzzles waiting for a club's yes, for its organizers and admins (emoji_plots.to_check). POST {ids, ok}."""
    import emoji_plots
    from app import require_role
    data = (request.json or {}) if request.method == 'POST' else request.args
    user, err = resolve_discord_user(data)
    if err:
        return err
    group = _group(data)
    if not group:
        return jsonify({'error': 'Group not found'}), 404
    _, err = require_role(user, group.id, 'organizer')
    if err:
        return err
    return jsonify(emoji_plots.answer(group, user, data) if request.method == 'POST' else emoji_plots.to_check(group))


@app.route('/api/internal/quizzes/decades')
@require_internal
def internal_quiz_decades():
    """?group_id=: the decades Higher or lower can play in this club."""
    import quizzes
    group = _group(request.args)
    if not group:
        return jsonify({'error': 'Group not found'}), 404
    return jsonify({'decades': [d for d in quizzes.decades(group) if d['value']]})

