"""Tournaments, for the bot (/play's screens, the buttons on a tournament, invite DMs). The rules are tournaments.py's — the same as the site's; each
match is a challenge, played with the challenge buttons."""
import bracket_pictures
import stakes
import tournaments
from app import Tournament, _active_membership, _as_int, app, close_due_polls, db, jsonify, request
from routes.internal.challenges import _key, _who, for_setup, made, people_ids, posting
from routes.internal.common import club_or_channel, club_people, require_internal, resolve_discord_user


@app.route('/api/internal/tournaments/setup')
@require_internal
def internal_tournament_setup():
    """What the Start a tournament screen needs: what a challenge's does, and the formats with how many each takes."""
    user, group, err = _who(request.args, starting=True)
    if err:
        return err
    return jsonify({**for_setup(group, user, 'cup:'), 'max_seats': tournaments.MAX_SEATS, 'formats': [
        {'value': k, 'label': v, 'min': tournaments.PLAYERS[k][0], 'max': tournaments.PLAYERS[k][1]} for k, v in tournaments.FORMATS.items()]})


@app.route('/api/internal/tournaments/<int:tournament_id>')
@require_internal
def internal_tournament(tournament_id):
    user, err = resolve_discord_user(request.args)
    if err:
        return err
    t = db.session.get(Tournament, tournament_id)
    if t and (err := club_people(t.group_id)):
        return err
    if not t or not stakes.can_see(t, user.id):
        return jsonify({'error': 'not_found'}), 404
    close_due_polls(force=True)
    db.session.refresh(t)
    return jsonify({**tournaments.as_dict(t, user.id), **posting(t, user), 'sheet': bracket_pictures.link(t)})


@app.route('/api/internal/tournaments/<int:tournament_id>/card')
@require_internal
@club_or_channel
def internal_tournament_card(tournament_id):
    """One the club can see, as everyone sees it when somebody posts it (tournaments.post_payload)."""
    t = db.session.get(Tournament, tournament_id)
    if not t or t.group_id != _as_int(request.args.get('group_id')) or t.visibility != 'club' or t.status == 'cancelled':
        return jsonify({'error': 'not_found'}), 404
    return jsonify(tournaments.post_payload(t, theirs=False))


@app.route('/api/internal/tournaments', methods=['POST'])
@require_internal
def internal_tournament_action():
    """{action: create | respond | join | back | start | cancel, …} — create
    takes `players` as a challenge takes its opponents, and `key` and `channel_id` like one."""
    data = request.json or {}
    action = data.get('action')
    if action == 'create':
        user, group, err = _who(data)
        if err:
            return err
        invited, err = people_ids(group, data.get('players'), data)
        if err:
            return err
        return made(_key(user, data, 'cup:'), user, lambda: tournaments.create(group, user, {**data, 'players': invited}),
                    lambda t: stakes.announce(t, user, data.get('announce'), data.get('channel_id')), Tournament, tournaments.as_dict)

    user, err = resolve_discord_user(data)
    if err:
        return err
    t = db.session.get(Tournament, _as_int(data.get('tournament_id')) or 0)
    if not t or not _active_membership(user, t.group_id) or not stakes.can_see(t, user.id):
        return jsonify({'error': 'not_found'}), 404
    close_due_polls(force=True)
    db.session.refresh(t)
    err = {'respond': lambda: tournaments.respond(t, user, bool(data.get('accept'))),
           'join': lambda: tournaments.join(t, user),
           'back': lambda: tournaments.back(t, user, _as_int(data.get('user_id')), data.get('amount')),
           'start': lambda: tournaments.start_now(t, user),
           'cancel': lambda: tournaments.cancel(t, user)}.get(action, lambda: 'Unknown action')()
    if err:
        return jsonify({'error': err}), 400
    db.session.refresh(t)
    return jsonify(tournaments.as_dict(t, user.id))
