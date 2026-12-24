"""Challenges, for the bot (/play's screens, the buttons on a challenge, invite
DMs). The rules are challenges.py's, the same as the site's."""
import challenges
import sent_once
import stakes
from app import Challenge, Group, GroupMembership, User, _active_membership, _as_int, answer_error, app, close_due_polls, db, jsonify, request, require_role, share_prefs
from routes.internal.common import club_or_channel, club_people, require_internal, resolve_discord_user
from routes.internal.plans import _to_do


def _who(data, starting=False):
    """(user, group, error) for the member acting and their club. `starting`: only somebody who may start one there."""
    user, err = resolve_discord_user(data)
    if err:
        return None, None, err
    group = db.session.get(Group, _as_int(data.get('group_id')) or 0)
    if not group or not _active_membership(user, group.id):
        return None, None, (jsonify({'error': 'not_member'}), 403)
    return user, group, require_role(user, group.id, 'member')[1] if starting else None


def _key(user, data, what=''):
    """The key a menu's Send button carries, for this person and `what` it makes (sent_once.py)."""
    said = str(data.get('key') or '')
    return f'{user.id}:{what}{said[:20]}' if said else None


def people_ids(group, said, data):
    """(user ids, error) for the people a new one names: [{discord_user_id, discord_name}] (picked in the club's
    server, which `data` says: their account is made like any first command's) or [{user_id}]."""
    out = []
    for o in said or []:
        if o.get('user_id'):
            out.append(_as_int(o['user_id']))
            continue
        u, err = resolve_discord_user({**o, 'group_id': group.id, **{k: data.get(k) for k in ('create', 'guild_id')}})
        if err:
            return None, (jsonify({'error': "Couldn't find one of those members."}), 400)
        out.append(u.id)
    db.session.commit()
    return out, None


def people_named(group, user, args):
    """(names, ids, members) for a menu's address. `users`: Discord ids, `ids`: members who aren't in Discord →
    {as the menu has them (an id, or -12): name}, the club's members only, and the Discord id of
    each -12 that has one. `members`: somebody in a DM has nobody to pick from, so the club's first 25 (anyone
    named already is in it)."""
    active = User.query.join(GroupMembership, GroupMembership.user_id == User.id).filter(
        GroupMembership.group_id == group.id, GroupMembership.status == 'active')
    said = lambda k: [x for x in (args.get(k) or '').split(',') if x.isdigit()][:20]
    key = lambda u: u.discord_user_id or f'-{u.id}'
    users, ids = said('users'), [int(x) for x in said('ids')]
    named = {u.discord_user_id: u.name for u in active.filter(User.discord_user_id.in_(users))} if users else {}
    known = active.filter(User.id.in_(ids)).all() if ids else []
    named.update({f'-{u.id}': u.name for u in known})
    also = {f'-{u.id}': u.discord_user_id for u in known if u.discord_user_id}
    if not args.get('members'):
        return named, also, None
    rest = [{'key': key(u), 'name': u.name} for u in active.filter(User.id != user.id).order_by(User.name).limit(25 + len(named))]
    first = [{'key': k, 'name': n} for k, n in named.items()]
    return named, also, (first + [m for m in rest if m['key'] not in named])[:25]


def for_setup(group, user, what=''):
    """What a screen that makes one needs (nothing about anybody's challenges): the games, the club's limit, what
    you have, when it would close, whether it can go in the channel, who's named in it, and whether its key's been used."""
    names, ids, members = people_named(group, user, request.args)
    key = _key(user, request.args, what)
    return {**stakes.for_starting(group, user), 'games': challenges.versus(group),
            'closes': {k: challenges._deadline(group, k).isoformat() + '+00:00' for k in challenges.DEADLINES},
            'names': names, 'ids': ids, 'members': members, 'used': bool(key and sent_once.used(key))}


@app.route('/api/internal/challenges/setup')
@require_internal
def internal_challenge_setup():
    """What the Challenge someone screen needs."""
    user, group, err = _who(request.args, starting=True)
    if err:
        return err
    return jsonify({**for_setup(group, user), 'max_players': challenges.MAX_PLAYERS})


@app.route('/api/internal/challenges')
@require_internal
def internal_challenges():
    """The club's challenge settings and games, and the challenges and tournaments you can see."""
    import tournaments
    user, group, err = _who(request.args)
    if err:
        return err
    close_due_polls(force=True)
    return jsonify({'enabled': bool(group.challenges_enabled), 'games': challenges.games(group),
                    'max_stake': group.challenge_max_stake or 10, 'available': stakes.available(user.id, group.id),
                    'challenges': [challenges.as_dict(c, user.id, asked=False) for c in challenges.visible(group.id, user.id)],
                    'tournaments': [tournaments.as_dict(t, user.id) for t in tournaments.visible(group.id, user.id)]})


@app.route('/api/internal/challenges/<int:challenge_id>')
@require_internal
def internal_challenge(challenge_id):
    user, err = resolve_discord_user(request.args)
    if err:
        return err
    ch = db.session.get(Challenge, challenge_id)
    if ch and (err := club_people(ch.group_id)):
        return err
    if not ch or not stakes.can_see(ch, user.id):
        return jsonify({'error': 'not_found'}), 404
    if ch.status == 'open' and ch.closes_at <= stakes.now():
        challenges.settle(ch)
    return jsonify({**challenges.as_dict(ch, user.id), **posting(ch, user)})


def posting(x, user):
    """Where one's post is, and what they've said about sharing (Always or Never)."""
    post = stakes.its_post(x)
    return {'share': share_prefs(user)['challenge'], 'post_url': post and post.jump_url, 'posted': bool(post)}


@app.route('/api/internal/challenges/<int:challenge_id>/card')
@require_internal
@club_or_channel
def internal_challenge_card(challenge_id):
    """One the club can see, as everyone sees it when somebody posts it (challenges.post_payload); with ?asked=1, what was asked too."""
    ch = db.session.get(Challenge, challenge_id)
    if not ch or ch.group_id != _as_int(request.args.get('group_id')) or ch.visibility != 'club' or ch.status == 'cancelled':
        return jsonify({'error': 'not_found'}), 404
    return jsonify(challenges.post_payload(ch, theirs=False, asked=request.args.get('asked') == '1'))


@app.route('/api/internal/challenges', methods=['POST'])
@require_internal
def internal_challenge_action():
    """{action: create | respond | join | back | cancel | end | games | rematch | play | answer, …} —
    create takes `opponents` as [{discord_user_id, discord_name}] (members of the
    server: their account is made like any first command's) or [{user_id}]
    (a scouting pick), and `key` (the button's own: pressed twice, it's one challenge, with `again` said) and
    `channel_id` (where to tell people). `posts`: what the bot does about its post now."""
    data = request.json or {}
    action = data.get('action')
    if action == 'create':
        user, group, err = _who(data)
        if err:
            return err
        opponents, err = people_ids(group, data.get('opponents'), data)
        if err:
            return err
        return made(_key(user, data), user, lambda: challenges.create(group, user, {**data, 'opponents': opponents}),
                     lambda ch: stakes.announce(ch, user, data.get('announce'), data.get('channel_id')))

    user, err = resolve_discord_user(data)
    if err:
        return err
    ch = db.session.get(Challenge, _as_int(data.get('challenge_id')) or 0)
    if not ch or not _active_membership(user, ch.group_id) or not stakes.can_see(ch, user.id):
        return jsonify({'error': 'not_found'}), 404
    if ch.status == 'open' and ch.closes_at <= stakes.now():
        challenges.settle(ch)

    if action in ('play', 'answer'):
        p = challenges.player(ch, user.id)
        if not p or p.status not in ('accepted', 'finished', 'forfeit'):
            return jsonify({'error': "You're not playing this one."}), 400
        answered = None
        if action == 'answer':
            choice = data.get('choice')
            answered, err = challenges.answer(ch, p, int(choice) if str(choice).isdigit() else choice, on_turn=data.get('turn'))
            if err:
                return answer_error(err)
            db.session.refresh(ch)
        q = challenges.current(ch, p) if ch.status == 'open' and p.status == 'accepted' else None
        return jsonify({'answered': answered, 'question': q, 'challenge': challenges.as_dict(ch, user.id)})

    if action == 'rematch':
        open_, n = challenges.rematches(ch)
        if open_:                                                    # there's one on: that one, not another
            return jsonify({**challenges.as_dict(open_, user.id), 'posted': bool(stakes.its_post(open_)), 'again': True, 'posts': []})
        old = stakes.its_post(ch)                                    # posted like the first one was, and where (not for somebody who says Never)
        return made(f'rematch:{ch.id}:{n}', user, lambda: challenges.rematch(ch, user, bool(data.get('double'))),
                     lambda new: stakes.announce(new, user, None if old else 'none', old and old.channel_id))
    err = {'respond': lambda: challenges.respond(ch, user, bool(data.get('accept'))),
           'join': lambda: stakes.join(ch, user),
           'back': lambda: challenges.back(ch, user, _as_int(data.get('user_id')), data.get('amount')),
           'cancel': lambda: challenges.cancel(ch, user),
           'end': lambda: challenges.end_now(ch, user),
           'games': lambda: challenges.set_games(ch, user, data)}.get(action, lambda: 'Unknown action')()
    if err:
        return jsonify({'error': err}), 400
    db.session.refresh(ch)
    return jsonify(challenges.as_dict(ch, user.id))


def made(key, user, make, tell, model=Challenge, as_dict=challenges.as_dict):
    """Make a challenge (or a tournament) once per `key`, tell the channel if that was chosen, and say how it stands."""
    if key:
        ref, err, again = sent_once.make_once(key, make)
        x = ref and db.session.get(model, ref)
    else:
        x, err = make()
        again = False
    if err:
        return jsonify({'error': err}), 400
    if not x:                                                        # the first press's, and it's been deleted since
        return jsonify({'error': 'not_found'}), 404
    post = stakes.its_post(x) if again else tell(x)
    return jsonify({**as_dict(x, user.id), 'posted': bool(post), 'again': again,
                    'posts': _to_do([post]) if post and not again else []}), 201


@app.route('/api/internal/challenges/scout')
@require_internal
def internal_scout():
    """Who to challenge, on /play: the stats, and everyone with why (scout.py)."""
    import scout
    user, group, err = _who(request.args)
    if err:
        return err
    if not group.challenges_enabled:
        return jsonify({'error': 'Challenges are off in this club.'}), 400
    return jsonify({'stats': scout.stats(group, user.id), 'picks': scout.picks(group, user)})


@app.route('/api/internal/challenges/scout/<int:user_id>/roast', methods=['POST'])
@require_internal
def internal_roast(user_id):
    import scout
    from app import User
    data = request.json or {}
    user, group, err = _who(data)
    if err:
        return err
    other = db.session.get(User, user_id)
    if not other or not _active_membership(other, group.id):
        return jsonify({'error': 'not_found'}), 404
    got = scout.roast(user, other, group, bool(data.get('again')))
    if not got:
        return jsonify({'error': f"{other.name} has roasts turned off."}), 400
    return jsonify(got)


@app.route('/api/internal/roasts/<rid>')
@require_internal
@club_or_channel
def internal_roast_card(rid):
    """A roast again, by its id: for whoever got it, or (`public=1`) as everyone sees it, if it can be posted."""
    import scout
    got = scout.roast_card(rid, db.session.get(Group, _as_int(request.args.get('group_id')) or 0))
    if got and request.args.get('public') != '1':
        user, err = resolve_discord_user(request.args)
        if err:
            return err
        got = got if user.id == got['viewer_id'] else None
    elif got and not got['public']:
        got = None
    return jsonify(got) if got else (jsonify({'error': 'not_found'}), 404)
