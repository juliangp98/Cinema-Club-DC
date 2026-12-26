"""Polls: creating (and AI drafts), voting, scoring.

Routes (and their own helpers) moved out of app.py in R9b; shared helpers
and the models are imported from app."""
import json as _json
from flask import send_file
import places
import links
import lobbies
import poll_rules
import poster_colors
import share_lines
from app import (DiscordPost, Group, latest_results, Poll, PollCategory, PollDraft, PollVote, POLL_TYPES, REVEALS, SCORING_MODES,
                 _active_membership, _as_int, _draft_poll, _live_post, announce_new_poll, app, apply_votes,
                 LIVE_DISCORD, TooManyLocks, finalize_poll, runs_poll, set_poll_answer, set_poll_status, build_poll,
                 can_share, clear_poll_results, close_due_polls, current_user, db, edit_poll_categories, jsonify,
                 only_looks_on, parse_closes_at, poll_open, poll_posts_changed, poll_scores, poll_suggestions, poll_your_score, winners_sheet,
                 post_dict, request, require_auth, require_group_member, require_role, role_at_least, too_many)
from sharing import bingo_post


def _require_group_member(group_id):
    """(user, their membership or None)"""
    user = current_user()
    return user, _active_membership(user, group_id)


def _opens(poll):
    """(user, their membership or None, error): whoever's in the club, or came by the poll's link."""
    user, membership = _require_group_member(poll.group_id)
    return user, membership, None if links.may_open(user, poll) else (jsonify({'error': 'Not a group member', 'code': 'not_member'}), 403)


@app.route('/api/groups/<int:group_id>/polls', methods=['GET'])
@require_auth
def get_group_polls(group_id):
    user, membership = _require_group_member(group_id)
    if not membership:
        return jsonify({'error': 'Not a group member'}), 403
    close_due_polls(force=True)
    polls = Poll.query.filter_by(group_id=group_id).order_by(Poll.created_at.desc()).all()
    # For the list (R6a): how many voted, and how far you've got.
    cat_poll = {c.id: c.poll_id for c in PollCategory.query.filter(PollCategory.poll_id.in_([p.id for p in polls]))} if polls else {}
    voters, mine = {}, {}
    for cat_id, uid in (db.session.query(PollVote.category_id, PollVote.user_id)
                        .filter(PollVote.category_id.in_(cat_poll)).distinct() if cat_poll else []):
        pid = cat_poll[cat_id]
        voters.setdefault(pid, set()).add(uid)
        if uid == user.id:
            mine.setdefault(pid, set()).add(cat_id)
    latest = latest_results(group_id)
    return jsonify([{**p.to_dict(), 'voters': len(voters.get(p.id, ())), 'you_picked': len(mine.get(p.id, ())),
                     'results': winners_sheet(p) if latest and p.id == latest.id else None} for p in polls])


@app.route('/api/groups/<int:group_id>/polls', methods=['POST'])
@require_auth
def create_poll(group_id):
    user, membership = _require_group_member(group_id)
    if not role_at_least(membership, 'organizer'):
        return jsonify({'error': 'Organizer access required', 'code': 'role'}), 403
    data = request.json or {}
    if lobbies.is_one(group_id) and too_many('polls in a lobby', user.id, lobbies.POLLS_A_DAY, 86400):
        return jsonify({'error': "That's enough polls for today. Try again tomorrow."}), 429
    poll, err = build_poll(group_id, user, data)
    if err:
        return err
    draft = db.session.get(PollDraft, _as_int(data.get('draft_id')) or 0)
    if draft and draft.group_id == group_id:          # made from an AI draft (R6a)
        draft.poll_id = poll.id
        db.session.commit()
    announce_new_poll(poll, user, data)
    return jsonify(poll.to_dict(include_categories=True)), 201


@app.route('/api/groups/<int:group_id>/polls/draft', methods=['POST'])
@require_auth
def draft_poll(group_id):
    """{prompt} → an editable draft (not a poll yet). Organizers and admins."""
    user = current_user()
    _, err = require_role(user, group_id, 'organizer')
    if err:
        return err
    data = request.json or {}
    body, status = _draft_poll(user, db.session.get(Group, group_id), data.get('prompt'), data.get('scope') or 'playing')
    return jsonify(body), status


@app.route('/api/groups/<int:group_id>/polls/ready-made')
@require_auth
def ready_made_polls(group_id):
    """The awards ballots to offer beside "describe the poll you want", this
    season's: each is a prompt for the same draft (awards.py)."""
    import awards
    _, err = require_role(current_user(), group_id, 'organizer')
    if err:
        return err
    return jsonify(awards.ready_made(places.club_now(db.session.get(Group, group_id))))


@app.route('/api/groups/<int:group_id>/polls/suggest')
@require_auth
def suggest_poll_answers(group_id):
    """?q=: films, shows and people for an answer being typed, with their
    pictures: [{text, sub, extra}]."""
    user = current_user()
    _, err = require_role(user, group_id, 'organizer')
    if err:
        return err
    q = (request.args.get('q') or '').strip()[:80]
    results = poll_suggestions(q, user.id) if len(q) >= 3 else []
    if results is None:
        return jsonify({'error': 'Lots of searching. Try again in a while.', 'results': []}), 429
    return jsonify({'results': results})


@app.route('/api/poll-sheets/<string:name>.jpg')
def poll_sheet(name):
    """A question's pictures as one, a poll's, trivia's, a quiz round's, a bingo card, the day's puzzle or a post's films, for Discord (poll_sheets.py). Public, by signed link."""
    import re
    import poll_sheets
    m = re.fullmatch(r'([qpwtrm]\d{1,9}|[dr]\d{1,9}\.\d{1,3}|[bg]\d{1,9}\.\d{1,9}|c\d{1,9}\.\d\.\d{1,2}|f\d{1,9}(?:\.\d{1,9}){1,4}|l\d{1,9}|u\d{1,9}\.\d\.\d{1,2}\.c[0-9a-f.]{0,40}|y\d{1,9}\.[a-z][0-9a-fx.]{0,40})-([0-9a-f]{16})-([0-9a-f]{20})', name)
    path = poll_sheets.render(*m.groups()) if m else None
    if not path:
        return jsonify({'error': 'Not found'}), 404
    resp = send_file(path, mimetype='image/jpeg')
    resp.headers['Cache-Control'] = 'public, max-age=300' if path.endswith('.part') else 'public, max-age=31536000, immutable'
    return resp


@app.route('/api/brackets/<string:name>.png')
def bracket_picture(name):
    """A tournament's bracket, for Discord (bracket_pictures.py). Public, by signed link."""
    import re
    import bracket_pictures
    m = re.fullmatch(r'(\d{1,9})([aps])-([0-9a-f]{24})-([0-9a-f]{20})', name)
    path = bracket_pictures.render(*m.groups()) if m else None
    if not path:
        return jsonify({'error': 'Not found'}), 404
    resp = send_file(path, mimetype='image/png')
    resp.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
    return resp


@app.route('/api/poll-drafts/<int:draft_id>')
@require_auth
def get_poll_draft(draft_id):
    """A saved draft for the editor (e.g. "Open in editor" from Discord)."""
    user = current_user()
    d = db.session.get(PollDraft, draft_id)
    if not d:
        return jsonify({'error': 'Draft not found'}), 404
    _, err = require_role(user, d.group_id, 'organizer')
    if err:
        return err
    return jsonify({'id': d.id, 'group_id': d.group_id, 'prompt': d.prompt, 'poll_id': d.poll_id, **_json.loads(d.data_json)})


@app.route('/api/polls/<int:poll_id>', methods=['GET'])
@require_auth
def get_poll(poll_id):
    poll = db.session.get(Poll, poll_id)
    if not poll:
        return jsonify({'error': 'Poll not found'}), 404
    user, membership, err = _opens(poll)
    if err:
        return err
    poll_open(poll)
    links.answering(user, poll)
    runner = runs_poll(user, poll, membership)
    d = poll.to_dict(include_categories=True, user_id=user.id, runner=runner)
    d['you_run'] = runner
    d['your_score'] = poll_your_score(poll, user.id) if poll.scoring_mode != 'none' else None
    d['send'] = share_lines.poll(poll.title, d['your_score']) if poll.status == 'scored' and d['your_score'] else None
    d['has_votes'] = poll.has_votes()
    d.update(links.about(poll), guests=links.came(poll) if runner else None, member=bool(membership))
    options = [o for c in d['categories'] for o in c['options'] if o['extra'].get('poster_url')]
    colors = poster_colors.of([o['extra']['poster_url'] for o in options])
    for o in options:                                        # its film's color, behind it once it's the answer
        o['color'] = colors.get(o['extra']['poster_url'])
    if can_share(user, poll.group_id):
        live = {k: _live_post(k, poll.id, poll.group_id) for k in ('poll', 'poll_results')}
        d['discord'] = {'announce': post_dict(live['poll']) if live['poll'] else None,
                        'results': post_dict(live['poll_results']) if live['poll_results'] else None}
    return jsonify(d)


@app.route('/api/polls/<int:poll_id>', methods=['PUT'])
@require_auth
def update_poll(poll_id):
    poll = db.session.get(Poll, poll_id)
    if not poll:
        return jsonify({'error': 'Poll not found'}), 404
    user, membership = _require_group_member(poll.group_id)
    if not runs_poll(user, poll, membership):
        return jsonify({'error': "Only the club's organizers and admins, or whoever made the poll, can do that.", 'code': 'role'}), 403

    data = request.json or {}
    if 'title' in data:
        title = (data['title'] or '').strip()[:200]
        if not title:
            return jsonify({'error': 'Title required'}), 400
        poll.title = title
    if 'description' in data:
        poll.description = (data['description'] or '')[:2000]
    if data.get('live_discord') in LIVE_DISCORD:      # a live poll in Discord: its post updates, a reply per answer, or both
        poll.live_discord = data['live_discord']
    # How it's scored can't change once anyone has picked: their picks were made for it.
    changes = {k: data[k] for k, allowed in (('poll_type', POLL_TYPES), ('scoring_mode', SCORING_MODES), ('reveal', REVEALS))
               if k in data and data[k] in allowed and data[k] != getattr(poll, k)}
    mode = changes.get('scoring_mode', poll.scoring_mode)
    if 'rules' in data or 'scoring_mode' in changes:
        rules = poll_rules.clean(mode, data.get('rules'))
        if mode != poll.scoring_mode or rules != poll_rules.of(poll):
            changes['rules_json'] = _json.dumps(rules)
    if changes and poll.has_votes():
        return jsonify({'error': "Members have voted, so how it's scored can't change now.", 'code': 'has_votes'}), 409
    for k, v in changes.items():
        setattr(poll, k, v)
    if 'closes_at' in data:
        poll.closes_at, err = parse_closes_at(data['closes_at'], places.club_city(poll.group))
        if err:
            return err
    if 'categories' in data:
        err = edit_poll_categories(poll, data['categories'])
        if err:
            db.session.rollback()
            return err
    if 'status' in data:
        set_poll_status(poll, data['status'], keep_deadline='closes_at' in data)
    poll_posts_changed(poll.id)
    db.session.commit()
    return jsonify(poll.to_dict(include_categories='categories' in data, runner=True))


@app.route('/api/polls/<int:poll_id>', methods=['DELETE'])
@require_auth
def delete_poll(poll_id):
    poll = db.session.get(Poll, poll_id)
    if not poll:
        return jsonify({'error': 'Poll not found'}), 404
    user, membership = _require_group_member(poll.group_id)
    if not runs_poll(user, poll, membership):
        return jsonify({'error': "Only the club's organizers and admins, or whoever made the poll, can do that.", 'code': 'role'}), 403

    poll_posts_changed(poll.id)            # its Discord posts come down
    clear_poll_results(poll)
    DiscordPost.query.filter(DiscordPost.kind.in_(('poll', 'poll_results', 'poll_call')), DiscordPost.ref_id == poll.id,
                             DiscordPost.status == 'pending').update({'status': 'cancelled'}, synchronize_session=False)
    DiscordPost.query.filter(DiscordPost.kind == 'poll_call', DiscordPost.ref_id == poll.id,      # its answers come down too
                             DiscordPost.status == 'posted').update({'dirty': True}, synchronize_session=False)
    db.session.delete(poll)
    db.session.commit()
    return jsonify({'message': 'Poll deleted'})


@app.route('/api/polls/<int:poll_id>/vote', methods=['POST'])
@require_auth
def submit_votes(poll_id):
    poll = db.session.get(Poll, poll_id)
    if not poll:
        return jsonify({'error': 'Poll not found'}), 404
    if not poll_open(poll):
        return jsonify({'error': 'Voting has closed.', 'code': 'closed'}), 400
    user, membership, err = _opens(poll)
    err = err or (membership and require_role(user, poll.group_id, 'member')[1])
    if err:
        return err

    # { votes: [{ category_id, option_id, confidence?, rank? }], clear: [category_id] }
    data = request.json or {}
    try:
        count = apply_votes(user, poll, data.get('votes'), data.get('clear'))
    except TooManyLocks as e:
        return jsonify({'error': str(e), 'code': 'locks'}), 409
    return jsonify({'message': 'Votes submitted', 'count': count})


@app.route('/api/polls/<int:poll_id>/categories/<int:cat_id>/winner', methods=['PUT'])
@require_auth
def set_category_winner(poll_id, cat_id):
    """Set (or clear) the correct answer for a single category – used for live scoring."""
    poll = db.session.get(Poll, poll_id)
    if not poll:
        return jsonify({'error': 'Poll not found'}), 404
    user, membership = _require_group_member(poll.group_id)
    if not runs_poll(user, poll, membership):
        return jsonify({'error': "Only the club's organizers and admins, or whoever made the poll, can do that.", 'code': 'role'}), 403

    cat = db.session.get(PollCategory, cat_id)
    if not cat or cat.poll_id != poll.id:
        return jsonify({'error': 'Category not found'}), 404

    err = set_poll_answer(poll, cat, _as_int((request.json or {}).get('option_id')))
    if err:
        return jsonify({'error': err}), 400
    return jsonify({'category_id': cat_id, 'correct_option_id': cat.correct_option_id, 'saved_answer': cat.correct_option_id,
                    'locked': bool(cat.correct_option_id) and poll.live})


@app.route('/api/polls/<int:poll_id>/score', methods=['POST'])
@require_auth
def score_poll(poll_id):
    poll = db.session.get(Poll, poll_id)
    if not poll:
        return jsonify({'error': 'Poll not found'}), 404
    user, membership = _require_group_member(poll.group_id)
    if not runs_poll(user, poll, membership):
        return jsonify({'error': "Only the club's organizers and admins, or whoever made the poll, can do that.", 'code': 'role'}), 403

    data = request.json or {}  # { winners: { category_id: option_id } } — any not sent keep what's saved
    err = finalize_poll(poll, user, data.get('winners'), data.get('post_results'))
    if err:
        return jsonify({'error': err}), 400

    return jsonify(poll.to_dict(include_categories=True, user_id=user.id, runner=True))


@app.route('/api/polls/<int:poll_id>/guests/<int:user_id>', methods=['DELETE'])
@require_auth
def poll_guest_out(poll_id, user_id):
    """Whoever runs a poll takes a guest out of it: their picks go, and the link doesn't let them back."""
    poll = db.session.get(Poll, poll_id)
    if not poll:
        return jsonify({'error': 'Poll not found'}), 404
    user, membership = _require_group_member(poll.group_id)
    if not runs_poll(user, poll, membership):
        return jsonify({'error': "Only the club's organizers and admins, or whoever made the poll, can do that.", 'code': 'role'}), 403
    if not links.stop(poll, user_id):
        return jsonify({'error': "They aren't in this one."}), 404
    PollVote.query.filter(PollVote.user_id == user_id, PollVote.category_id.in_([c.id for c in poll.categories])).delete(synchronize_session=False)
    poll_posts_changed(poll.id)
    db.session.commit()
    return jsonify({'guests': links.came(poll)})


@app.route('/api/polls/<int:poll_id>/leaderboard', methods=['GET'])
@require_auth
def poll_leaderboard(poll_id):
    poll = db.session.get(Poll, poll_id)
    if not poll:
        return jsonify({'error': 'Poll not found'}), 404
    user, membership, err = _opens(poll)
    if err:
        return err
    # Members see standings over the answers they can see; organizers may
    # preview an all-at-once poll's before finalizing (?preview=1).
    preview = request.args.get('preview') and runs_poll(user, poll, membership)
    links.answering(user, poll)
    return jsonify([{**s, 'user': s['user'].public_dict()} for s in poll_scores(poll, members_view=not preview)])


@app.route('/api/users/<int:user_id>/kernels', methods=['GET'])
@require_auth
def user_kernels(user_id):
    """Someone's kernels across their clubs (R10b): the total, and where it
    came from (polls · going out · from members)."""
    import kernels
    from app import _profile_target
    _, _, _, err = _profile_target(user_id)
    if err:
        return err
    k = kernels.breakdown(user_id)
    return jsonify({'user_id': user_id, 'kernels': k['kernels'],
                    'breakdown': {part: k[part] for part in kernels.PARTS}})


@app.route('/api/groups/<int:group_id>/leaderboard')
@require_auth
def group_leaderboard(group_id):
    """?period=month | year | all (the default): {period, since, rows,
    superlatives} — kernels earned in the period and each member's stats
    (club_stats.py)."""
    import club_stats
    group = db.session.get(Group, group_id)
    if not group:
        return jsonify({'error': 'Group not found'}), 404
    err = require_group_member(group_id)
    if err:
        return err
    period = request.args.get('period', 'all')
    if period not in club_stats.PERIODS:
        return jsonify({'error': 'period must be week, month, year or all'}), 400
    return jsonify(club_stats.leaderboard(group, period))


@app.route('/api/groups/<int:group_id>/stats')
@require_auth
def group_stats(group_id):
    """The Club page's numbers (club_stats.overview): this month together, the
    most-wanted film, the busiest theatre, the top three, and each member's
    screenings this month."""
    import club_stats
    group = db.session.get(Group, group_id)
    if not group:
        return jsonify({'error': 'Group not found'}), 404
    err = require_group_member(group_id)
    if err:
        return err
    return jsonify(club_stats.overview(group))


@app.route('/api/groups/<int:group_id>/home')
@require_auth
def group_home(group_id):
    """The Club page's front (club_home.of): tonight, the map, the month so far, the latest films."""
    import club_home
    from routes.tidbits import shareable
    if err := require_group_member(group_id):
        return err
    group, me = db.session.get(Group, group_id), current_user()
    home = club_home.of(group, me)
    home['month']['tidbits'] = shareable(home['month']['tidbits'], group, me)
    return jsonify(home)


@app.route('/api/groups/<int:group_id>/map')
@require_auth
def group_map(group_id):
    """The club's map (theatre_map.of_club): who goes where in ?year=, who holds each theatre's key,
    what plays and what's on tonight."""
    import theatre_map
    err = require_group_member(group_id)
    if err:
        return err
    return jsonify(theatre_map.of_club(db.session.get(Group, group_id), places.asked_city(), request.args.get('year', type=int)))


@app.route('/api/groups/<int:group_id>/recap')
@require_auth
def group_recap(group_id):
    """A club's month (?period=2026-12) or year (?period=2026) in numbers (recaps.of); none given: this month so far. A year has
    `everyone`, too: a line for each of them (recaps.everyone)."""
    import recaps
    err = require_group_member(group_id)
    if err:
        return err
    group = db.session.get(Group, group_id)
    recap = recaps.of(group, recaps.asked(group, request.args.get('period')))
    if len(recap['period']) == 4:
        recap['everyone'] = recaps.everyone(group, recap['period'])
    return jsonify(recap)


@app.route('/api/groups/<int:group_id>/recap.png')
@require_auth
def group_recap_card(group_id):
    """The same, as a card to save or send on."""
    import map_pictures
    import recaps
    err = require_group_member(group_id)
    if err:
        return err
    group = db.session.get(Group, group_id)
    period = recaps.asked(group, request.args.get('period'))
    resp = send_file(map_pictures.kept(map_pictures.card, recaps.of(group, period)), mimetype='image/png', download_name=f'{group.slug}-{period}.png')
    resp.headers['Cache-Control'] = 'private, max-age=60'
    return resp


# ─── Daily trivia (R10d) ──────────────────────────────────────────────────────

@app.route('/api/trivia/today')
@require_auth
def trivia_today():
    """Trivia for the card: the club's question of the day (if it's on), your
    answer if you've given one, yesterday's with its answer, and your
    unanswered anytime question (if anytime is on)."""
    import trivia
    group_id = request.args.get('group_id', type=int)
    err = require_group_member(group_id)
    if err:
        return err
    return jsonify(trivia.today_for(db.session.get(Group, group_id), current_user()))


@app.route('/api/trivia/still/<int:question_id>-<int:step>-<string:signed>.jpg')
def trivia_still(question_id, step, signed):
    """The still in a question of the day, as much of it as this address is for (trivia.still_image). Public, by signed link."""
    import trivia
    from flask import Response
    data = trivia.still_image(question_id, step, signed)
    if data is None:
        return jsonify({'error': 'Not found'}), 404
    return Response(data, mimetype='image/jpeg', headers={'Cache-Control': 'private, max-age=86400'})


@app.route('/api/trivia/another', methods=['POST'])
@require_auth
def trivia_another():
    """{group_id, difficulty?}: an anytime question for you (if the club has
    them on), at that difficulty if one's found; your unanswered one if you
    have one."""
    import trivia
    data = request.json or {}
    group_id = _as_int(data.get('group_id'))
    err = require_group_member(group_id)
    if err:
        return err
    user = current_user()
    q, error = trivia.another(db.session.get(Group, group_id), user, level=data.get('difficulty'), new=data.get('new') is True)
    if error:
        return jsonify({'error': error}), 400
    return jsonify(trivia.as_dict(q, user))


@app.route('/api/trivia/answer', methods=['POST'])
@require_auth
def trivia_answer():
    """{group_id, question_id, choice}: your one answer to a question: a choice's index, or to put in order, all
    of them in yours."""
    import trivia
    data = request.json or {}
    group_id = _as_int(data.get('group_id'))
    err = require_group_member(group_id)
    if err:
        return err
    result, error = trivia.answer(db.session.get(Group, group_id), current_user(), _as_int(data.get('question_id')), data.get('choice'))
    if error:
        return jsonify({'error': error}), 400
    return jsonify(result)


# ─── Repertory bingo (R10e) ───────────────────────────────────────────────────

@app.route('/api/bingo')
@require_auth
def bingo_card():
    """This month's club card (if the club turned bingo on): your squares, the
    screenings that filled them, your lines, and how the club is doing."""
    import bingo
    group_id = request.args.get('group_id', type=int)
    err = require_group_member(group_id)
    if err:
        return err
    user, group = current_user(), db.session.get(Group, group_id)
    out = bingo.view(group, user)
    if out['enabled'] and can_share(user, group_id) and not only_looks_on(user, group_id):      # what goes up, if they put it in Discord
        up = bingo_post(user, group_id, out['month'], out['filled'])
        out['share'] = {'picture': bingo.score_card(group, user)['sheet'], 'post': up and post_dict(up)}
    return jsonify(out)


@app.route('/api/bingo/club')
@require_auth
def bingo_club():
    """Everyone's card this month at a glance (7g): the strip under yours on Play."""
    import bingo
    group_id = request.args.get('group_id', type=int)
    err = require_group_member(group_id)
    if err:
        return err
    group = db.session.get(Group, group_id)
    if not group.bingo_enabled:
        return jsonify({'enabled': False})
    return jsonify({'enabled': True, **bingo.club_cards(group)})


@app.route('/api/bingo/people/<int:user_id>')
@require_auth
def bingo_person(user_id):
    """A member's bingo (7g): this month's card square by square and their last
    six — for members of the same club."""
    import bingo
    from app import GroupMembership
    group_id = request.args.get('group_id', type=int)
    err = require_group_member(group_id)
    if err:
        return err
    group = db.session.get(Group, group_id)
    if not group.bingo_enabled:
        return jsonify({'enabled': False})
    if not GroupMembership.query.filter_by(group_id=group_id, user_id=user_id, status='active').first():
        return jsonify({'error': 'Not in this club'}), 404
    return jsonify({'enabled': True, **bingo.member_cards(group, user_id, own=user_id == current_user().id)})


# ─── Play (R10) ───────────────────────────────────────────────────────────────

@app.route('/api/play')
@require_auth
def play_summary():
    """What there is to play today: trivia, bingo, polls waiting for your vote,
    your kernels (for the feed's rail and strip, and Play)."""
    import play
    group_id = request.args.get('group_id', type=int)
    err = require_group_member(group_id)
    if err:
        return err
    return jsonify(play.summary(db.session.get(Group, group_id), current_user()))
