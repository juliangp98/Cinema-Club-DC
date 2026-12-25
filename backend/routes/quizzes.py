"""The quiz games (R15, quizzes.py): what a club has on, starting a round,
answering it — on the site and, through the internal API, in Discord."""
from app import Group, _as_int, answer_error, app, current_user, db, jsonify, request, require_auth, require_group_member
from routes.internal.common import club_only, club_or_channel, require_internal, resolve_discord_user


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
    """{group_id, kind, mode?, new?}: your round of a game (the open one, unless you want
    a `new` one, or a new one, played the way `mode` says: quizzes.modes)."""
    import quizzes
    data = request.json or {}
    return _round(*quizzes.start(_group(data), current_user(), data.get('kind'), mode=str(data.get('mode') or ''), new=data.get('new') is True))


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
@club_only
def internal_quizzes():
    """The quiz games in Discord: GET the club's games (with your rounds); POST
    {action: start, kind, mode?, new?}, {action: answer, round_id, choice, turn} or {action: not-this, round_id, out?}."""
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
        return _round(*quizzes.start(group, user, data.get('kind'), source='discord', mode=str(data.get('mode') or ''), new=data.get('new') is True))
    if data.get('action') == 'not-this':
        return _round(*quizzes.not_this(group, user, _as_int(data.get('round_id')) or 0, data.get('out') is not False))
    return _round(*quizzes.answer(group, user, _as_int(data.get('round_id')), data.get('choice'), on_turn=data.get('turn')))


@app.route('/api/internal/quizzes/<int:round_id>')
@require_internal
@club_only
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
@club_or_channel
def internal_quiz_card(round_id):
    """How a finished round went, as everyone sees it when its player posts it (quizzes.score_card)."""
    import quizzes
    from app import QuizRound
    r, group = db.session.get(QuizRound, round_id), _group(request.args)
    if not r or not group or r.group_id != group.id or r.status != 'done':
        return jsonify({'error': 'not_found'}), 404
    return jsonify(quizzes.score_card(r))


# ─── A member's own emoji puzzle (emoji_plots.suggest) ───────────────────────

def _suggested(user, group, film, why, emojis):
    """Suggest it, then yours as they stand. `why`: what's wrong with the film, if anything is."""
    import emoji_plots
    why = why or emoji_plots.suggest(group, user, film, emojis)
    return (jsonify({'error': why}), 400) if why else jsonify(emoji_plots.yours(group, user))


def _may_suggest(user, group):
    """An error response unless they play here and Emoji plot is on."""
    import quizzes
    from app import require_role
    _, err = require_role(user, group.id if group else None, 'member')
    return err or (None if quizzes.on(group, 'emoji') else (jsonify({'error': 'Emoji plot is off in this club.'}), 400))


@app.route('/api/quizzes/suggested', methods=['GET', 'POST'])
@require_auth
def suggested_puzzles():
    """?group_id=: the emoji puzzles you wrote for the club (emoji_plots.yours). POST {group_id, film: a key from suggested/films, emojis}: one more."""
    import emoji_plots
    data = (request.json or {}) if request.method == 'POST' else request.args
    group, user = _group(data), current_user()
    err = _may_suggest(user, group)
    if err:
        return err
    if request.method == 'GET':
        return jsonify(emoji_plots.yours(group, user))
    film = emoji_plots.by_key(group).get(str(data.get('film')))
    return _suggested(user, group, film, None if film else 'Pick a film first.', data.get('emojis'))


@app.route('/api/quizzes/suggested/films')
@require_auth
def suggested_puzzle_films():
    """?group_id=&q=: {films: [{key, title, year, poster_url}]}, of the ones the club plays with, for a puzzle to be of."""
    import emoji_plots
    group = _group(request.args)
    err = _may_suggest(current_user(), group)
    if err:
        return err
    return jsonify({'films': [{'key': f.key, 'title': f.title, 'year': f.year, 'poster_url': f.poster_url}
                              for f in emoji_plots.look_up(group, request.args.get('q', '')[:100])]})


@app.route('/api/internal/quizzes/suggested', methods=['GET', 'POST'])
@require_internal
def internal_suggested_puzzles():
    """The same in Discord. POST {title, emojis}: the film is typed there."""
    import emoji_plots
    data = (request.json or {}) if request.method == 'POST' else request.args
    user, err = resolve_discord_user(data)
    if err:
        return err
    group = _group(data)
    err = _may_suggest(user, group)
    if err:
        return err
    if request.method == 'GET':
        return jsonify(emoji_plots.yours(group, user))
    return _suggested(user, group, *emoji_plots.film_named(group, str(data.get('title') or '')[:200]), data.get('emojis'))


@app.route('/api/internal/quizzes/puzzles', methods=['GET', 'POST'])
@require_internal
def internal_emoji_plots():
    """The Emoji plot puzzles waiting for a club's yes, and the members' in the game, for its organizers and admins (emoji_plots.to_check). POST {ids, ok}."""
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


@app.route('/api/internal/quizzes/modes')
@require_internal
def internal_quiz_modes():
    """?group_id=&kind=: the ways a club can play a game (quizzes.modes)."""
    import quizzes
    group = _group(request.args)
    if not group:
        return jsonify({'error': 'Group not found'}), 404
    return jsonify({'modes': quizzes.modes(group, request.args.get('kind'))})

