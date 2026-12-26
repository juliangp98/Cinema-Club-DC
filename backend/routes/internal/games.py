"""Games and polls, for the bot: trivia, bingo, /play, game posts, polls and
poll drafts, quotes.
"""
import json as _json
from flask import send_file
from app import (BingoCard, Group, HOME_GROUP_ID, Poll, PollCategory, PollDraft, PollVote, Quote, RANKED_PICKS, GamePost, discord_group,
    LIVE_DISCORD, REVEALS, SCORING_MODES, can_share, finalize_poll, runs_poll, set_poll_answer, set_poll_status,
    role_at_least, _active_membership, _as_int, _draft_poll, _utcnow_naive, announce_new_poll, app, apply_votes,
    _live_post, build_poll, close_due_polls, db, jsonify, poll_open, poll_your_score, only_looks_on, request, require_role, set_share_pref, share_prefs, timedelta,
    TooManyLocks, User, locks_used, utc_iso)
import places
import poll_rules
import poll_sheets
import quote_facts
import sent_once
from routes.internal.common import club_only, club_or_channel, club_people, is_read_only, require_internal, resolve_discord_user
from sharing import out_since
from routes.internal.plans import _to_do


@app.route('/api/internal/polls/draft', methods=['POST'])
@require_internal
def internal_draft_poll():
    """/play's New poll: organizers only, the same rules as the site."""
    data = request.json or {}
    user, err = resolve_discord_user(data)
    if err:
        return err
    group_id = _as_int(data.get('group_id'))
    _, err = require_role(user, group_id, 'organizer')
    if err:
        return err
    body, status = _draft_poll(user, db.session.get(Group, group_id), data.get('prompt'), data.get('scope') or 'playing')
    # What was picked in the form (how it's scored, answers all at once or live,
    # and a live poll in Discord) wins over the AI's.
    picked = {k: data[k] for k, allowed in (('scoring_mode', SCORING_MODES), ('reveal', REVEALS), ('live_discord', LIVE_DISCORD))
              if data.get(k) in allowed}
    if status < 300:
        d = db.session.get(PollDraft, body['id'])
        if picked.get('scoring_mode') in ('single', 'confidence', 'tiers'):
            picked['poll_type'] = 'prediction'
        mode = picked.get('scoring_mode') or body.get('scoring_mode')
        if isinstance(data.get('wrong'), bool) and mode != 'none':
            picked['rules'] = {**(body.get('rules') or {}), 'wrong': data['wrong']}
        if picked:
            d.data_json = _json.dumps({**_json.loads(d.data_json), **picked})
            db.session.commit()
        body = _draft(d, user)
    return jsonify(body), status


def _draft(d, user):
    """A draft as the bot shows it: the poll it would make, how it's scored in words, and its pictures."""
    body = _json.loads(d.data_json)
    mode = body.get('scoring_mode') or 'none'
    rules = poll_rules.clean(mode, body.get('rules'))
    return {'id': d.id, 'group_id': d.group_id, 'prompt': d.prompt, **body, 'how': poll_rules.describe(mode, rules),
            'wrong': bool(mode != 'none' and rules.get('wrong')), 'sheet': poll_sheets.of_draft(d.id, body['categories']),
            'poll_id': d.poll_id if d.poll_id and db.session.get(Poll, d.poll_id) else None,
            'can_share': bool(can_share(user, d.group_id)), 'share': share_prefs(user)['poll']}


def _draft_of(draft_id, data):
    """(user, draft, error) for an organizer of the club it's for."""
    user, err = resolve_discord_user(data)
    if err:
        return None, None, err
    d = db.session.get(PollDraft, draft_id)
    if not d:
        return None, None, (jsonify({'error': 'draft_not_found'}), 404)
    _, err = require_role(user, d.group_id, 'organizer')
    return (None, None, err) if err else (user, d, None)


@app.route('/api/internal/poll-drafts/<int:draft_id>', methods=['GET', 'POST'])
@require_internal
def internal_poll_draft(draft_id):
    """A draft again, or {wrong} (POST): whether a wrong pick loses points."""
    data = (request.json or {}) if request.method == 'POST' else request.args
    user, d, err = _draft_of(draft_id, data)
    if err:
        return err
    if request.method == 'POST' and isinstance(data.get('wrong'), bool):
        kept = _json.loads(d.data_json)
        d.data_json = _json.dumps({**kept, 'rules': {**(kept.get('rules') or {}), 'wrong': data['wrong']}})
        db.session.commit()
    return jsonify(_draft(d, user))


@app.route('/api/internal/polls/ready-made')
@require_internal
def internal_ready_made_polls():
    """New poll's suggestions: this season's awards ballots."""
    import awards
    import places
    group = db.session.get(Group, request.args.get('group_id', type=int) or 0)
    return jsonify(awards.ready_made(places.club_now(group)) if group else [])


@app.route('/api/internal/poll-drafts/<int:draft_id>/create', methods=['POST'])
@require_internal
def internal_create_from_draft(draft_id):
    """Discord's "Create now": the draft becomes an open poll, once however often it's pressed. `announce`: now | none
    (left out: unless their "Your polls" setting says Never), in `channel_id` (none: the club's channel)."""
    data = request.json or {}
    user, d, err = _draft_of(draft_id, data)
    if err:
        return err
    if d.poll_id and db.session.get(Poll, d.poll_id):
        return jsonify({'error': 'already_created', 'poll_id': d.poll_id}), 409

    def make():
        poll, err = build_poll(d.group_id, user, _json.loads(d.data_json))
        if poll:
            d.poll_id = poll.id
            db.session.commit()
        return poll, err
    poll_id, err, again = sent_once.make_once(f'poll-draft:{draft_id}', make)
    if err:
        return (jsonify({'error': err}), 409) if isinstance(err, str) else err
    if again:
        return jsonify({'error': 'already_created', 'poll_id': poll_id}), 409
    poll, choice = db.session.get(Poll, poll_id), data.get('announce')
    if choice not in ('now', 'none'):
        choice = 'none' if share_prefs(user)['poll'] == 'never' else 'now'
    announce_new_poll(poll, user, {'announce': choice}, data.get('channel_id'))
    post = _live_post('poll', poll.id, poll.group_id)
    return jsonify({**poll.to_dict(include_categories=True), 'announced': bool(post), 'posts': _to_do([post]) if post else []}), 201


def _answer(option):
    """An answer as the bot lists it: its text, and the line under it (a nominee's film)."""
    d = option.to_dict()
    return {'id': option.id, 'text': option.text, 'detail': d['extra'].get('detail')}


def poll_answers(user, poll):
    """What whoever runs a poll sees in Discord to mark its answers: each
    question's answers with how many picked each (first picks, if ranked),
    the answer set so far, and where the poll stands."""
    poll_open(poll)
    cats = []
    for c in poll.categories:
        first = [v for v in c.votes if (v.rank or 1) == 1]
        cats.append({'id': c.id, 'title': c.title, 'answer': c.correct_option_id,
                     'sheet': poll_sheets.of_question(c),
                     'options': [{**_answer(o), 'picks': sum(1 for v in first if v.option_id == o.id)} for o in c.options]})
    return {'poll': {'id': poll.id, 'title': poll.title, 'status': poll.status, 'scoring_mode': poll.scoring_mode,
                     'reveal': poll.reveal or 'final', 'live': poll.live, 'live_discord': poll.live_discord or 'both',
                     'closes_at': utc_iso(poll.closes_at)},
            'categories': cats, 'decided': sum(1 for c in cats if c['answer']), 'can_share': can_share(user, poll.group_id)}


def _poll_runner(poll_id, data):
    """(user, poll, error) for whoever runs a poll (organizers, admins, its maker)."""
    user, poll, err = _internal_poll_voter(poll_id, data)
    if err:
        return None, None, err
    if not runs_poll(user, poll):
        return None, None, (jsonify({'error': "Only the club's organizers and admins, or whoever made the poll, can do that."}), 403)
    return user, poll, None


@app.route('/api/internal/polls/<int:poll_id>/answers', methods=['GET', 'POST'])
@require_internal
def internal_poll_answers(poll_id):
    """Discord's "Mark answers": GET the questions and answers; POST
    {category_id, option_id} sets one (option_id null clears it)."""
    data = (request.json or {}) if request.method == 'POST' else request.args
    user, poll, err = _poll_runner(poll_id, data)
    if err:
        return err
    if request.method == 'POST':
        cat = next((c for c in poll.categories if c.id == _as_int(data.get('category_id'))), None)
        if not cat:
            return jsonify({'error': 'That question is gone.'}), 404
        err = set_poll_answer(poll, cat, _as_int(data.get('option_id')))
        if err:
            return jsonify({'error': err}), 400
    return jsonify(poll_answers(user, poll))


@app.route('/api/internal/polls/<int:poll_id>/run', methods=['POST'])
@require_internal
def internal_poll_run(poll_id):
    """{action: close | reopen | finalize, post_results?, channel_id?} — the rest of
    running a poll from Discord. Returns the answers view, and `posts`: what the bot posts right away."""
    data = request.json or {}
    user, poll, err = _poll_runner(poll_id, data)
    if err:
        return err
    action = data.get('action')
    if action in ('close', 'reopen'):
        set_poll_status(poll, 'closed' if action == 'close' else 'open')
        db.session.commit()
    elif action == 'finalize':
        err = finalize_poll(poll, user, None, data.get('post_results'), data.get('channel_id'))
        if err:
            return jsonify({'error': err}), 400
    else:
        return jsonify({'error': 'Unknown action'}), 400
    post = _live_post('poll_results', poll.id, poll.group_id)
    return jsonify({**poll_answers(user, poll), 'results_posted': bool(post), 'posts': _to_do([post]) if post else []})


def poll_ballot(user, poll):
    """Everything a Discord ballot shows, for one member: each category's
    nominees, their picks, the vote split (once they've picked, or voting has
    closed; from the start for whoever's read-only, as on the site), and the answers members may see — all at once when it's scored,
    or one by one in a live poll (a decided category is then locked) — with
    their kernels and their place so far."""
    poll_open(poll)
    mine, votes_here = {}, not only_looks_on(user, poll.group_id)
    for v in PollVote.query.join(PollCategory).filter(PollCategory.poll_id == poll.id,
                                                       PollVote.user_id == user.id):
        mine.setdefault(v.category_id, []).append(v)
    cats, rules = [], poll_rules.of(poll)
    for c in poll.categories:
        votes = sorted(mine.get(c.id, []), key=lambda v: v.rank or 0)
        shown = poll.answer_shown(c)
        d = {'id': c.id, 'title': c.title,
             'options': [_answer(o) for o in c.options], 'sheet': poll_sheets.of_question(c),
             'picks': [{'option_id': v.option_id, 'confidence': v.confidence, 'rank': v.rank} for v in votes],
             'correct_option_id': c.correct_option_id if shown else None,
             'locked': bool(c.correct_option_id) and poll.live}
        if votes or poll.status != 'open' or shown or not votes_here:
            # Picks per nominee (ranked: any rank), out of the members who voted here.
            d['voters'] = len({v.user_id for v in c.votes})
            d['split'] = {}
            for v in c.votes:
                d['split'][str(v.option_id)] = d['split'].get(str(v.option_id), 0) + 1
        if shown and votes:
            d['kernels'] = poll_rules.earned(poll.scoring_mode, rules, votes, c.correct_option_id)
        cats.append(d)
    out = {'poll': {'id': poll.id, 'title': poll.title, 'status': poll.status,
                    'scoring_mode': poll.scoring_mode, 'poll_type': poll.poll_type, 'reveal': poll.reveal or 'final',
                    'closes_at': utc_iso(poll.closes_at), 'ranked_picks': RANKED_PICKS, 'rules': rules,
                    'how': poll_rules.describe(poll.scoring_mode, rules),
                    'locks_used': locks_used(user.id, poll),
                    'you_run': runs_poll(user, poll), 'you_vote': votes_here},
           'categories': cats, 'answered': sum(1 for c in cats if c['picks']),
           'decided': sum(1 for c in cats if c['correct_option_id'])}
    if poll.scoring_mode != 'none' and out['decided']:
        out['score'] = poll_your_score(poll, user.id)
    return out


@app.route('/api/internal/polls')
@require_internal
@club_or_channel
def internal_polls():
    group_id = request.args.get('group_id', type=int)
    if not group_id:
        return jsonify({'error': 'group_id required'}), 400
    close_due_polls(force=True)
    q = Poll.query.filter_by(group_id=group_id)
    if request.args.get('include_closed'):
        polls = _lately(group_id)
    else:
        polls = q.filter_by(status='open').all()
    return jsonify([p.to_dict() for p in polls])


def _lately(group_id):
    """Open polls, then the ones that closed in the last 60 days (to check your picks and results)."""
    recent = _utcnow_naive() - timedelta(days=60)
    ended = db.func.coalesce(Poll.scored_at, Poll.closed_at, Poll.created_at)
    polls = Poll.query.filter_by(group_id=group_id).filter(db.or_(Poll.status == 'open', ended >= recent)).all()
    return sorted(polls, key=lambda p: (p.status != 'open', -(p.scored_at or p.closed_at or p.created_at).timestamp()))


@app.route('/api/internal/polls/mine')
@require_internal
def internal_polls_mine():
    """/play's list of polls, for one member: what's open and what closed lately, how many questions they've
    answered in each and whether they run it, and whether they can make one."""
    user, err = resolve_discord_user(request.args)
    if err:
        return err
    group_id = _as_int(request.args.get('group_id'))
    member = _active_membership(user, group_id)
    if not member:
        return jsonify({'error': 'not_member'}), 403
    close_due_polls(force=True)
    polls = _lately(group_id)
    answered = dict(db.session.query(PollCategory.poll_id, db.func.count(db.distinct(PollCategory.id)))
                    .join(PollVote, PollVote.category_id == PollCategory.id)
                    .filter(PollCategory.poll_id.in_([p.id for p in polls]), PollVote.user_id == user.id)
                    .group_by(PollCategory.poll_id).all())
    return jsonify({'can_make': role_at_least(member, 'organizer'),
                    'polls': [{'id': p.id, 'title': p.title, 'status': p.status, 'closes_at': utc_iso(p.closes_at), 'questions': len(p.categories),
                               'answered': answered.get(p.id, 0), 'you_run': runs_poll(user, p, member)} for p in polls]})


@app.route('/api/internal/polls/<int:poll_id>/about')
@require_internal
def internal_poll_about(poll_id):
    """A poll itself, for one member: what its post says, how far they've got with it, and where the post is."""
    from polls import poll_payload
    user, poll, err = _internal_poll_voter(poll_id, request.args)
    if err:
        return err
    poll_open(poll)
    post = _live_post('poll', poll.id, poll.group_id)
    return jsonify({**poll_payload(poll), 'you_run': runs_poll(user, poll), 'share': share_prefs(user)['poll'],
                    'answered': PollVote.query.join(PollCategory).filter(PollCategory.poll_id == poll.id, PollVote.user_id == user.id)
                    .with_entities(PollVote.category_id).distinct().count(), 'posted': bool(post), 'post_url': post and post.jump_url})


@app.route('/api/internal/polls/<int:poll_id>/card')
@require_internal
@club_or_channel
def internal_poll_card(poll_id):
    """An open poll as everyone sees it when somebody posts it: whoever made it isn't named if they never share theirs."""
    from polls import poll_payload
    poll = db.session.get(Poll, poll_id)
    if not poll or poll.group_id != _as_int(request.args.get('group_id')) or not poll_open(poll):
        return jsonify({'error': 'poll_not_found'}), 404
    p = poll_payload(poll)
    if poll.creator and share_prefs(poll.creator)['poll'] == 'never':
        p['creator'] = None
    return jsonify(p)


def _internal_poll_voter(poll_id, data):
    """(user, poll, error) for a Discord member acting on a poll of a group
    they belong to."""
    poll = db.session.get(Poll, poll_id)
    if not poll:
        return None, None, (jsonify({'error': 'poll_not_found'}), 404)
    user, err = resolve_discord_user(data)
    if err:
        return None, None, err
    if not _active_membership(user, poll.group_id):
        return None, None, (jsonify({'error': 'not_member'}), 403)
    return user, poll, None


@app.route('/api/internal/polls/<int:poll_id>/ballot')
@require_internal
def internal_poll_ballot(poll_id):
    user, poll, err = _internal_poll_voter(poll_id, request.args)
    if err:
        return err
    return jsonify(poll_ballot(user, poll))


@app.route('/api/internal/polls/<int:poll_id>/vote', methods=['POST'])
@require_internal
def internal_poll_vote(poll_id):
    """Save picks from a Discord ballot; returns the refreshed ballot."""
    data = request.json or {}
    user, poll, err = _internal_poll_voter(poll_id, data)
    if err:
        return err
    _, err = require_role(user, poll.group_id, 'member')
    if err:
        return err
    if not poll_open(poll):
        return jsonify({'error': 'poll_closed', **poll_ballot(user, poll)}), 409
    try:
        apply_votes(user, poll, data.get('votes'), data.get('clear'))
    except TooManyLocks as e:
        return jsonify({'error': 'too_many_locks', 'message': str(e), **poll_ballot(user, poll)}), 409
    return jsonify(poll_ballot(user, poll))


# ─── Daily trivia (R10d) ──────────────────────────────────────────────────────

@app.route('/api/internal/trivia/today')
@require_internal
@club_only
def internal_trivia_today():
    """/trivia: the club's question of the day for this member."""
    import trivia
    user, err = resolve_discord_user(request.args)
    if err:
        return err
    group = db.session.get(Group, request.args.get('group_id', type=int) or 0)
    return jsonify(trivia.today_for(group, user))


@app.route('/api/internal/trivia/answer', methods=['POST'])
@require_internal
@club_only
def internal_trivia_answer():
    """An answer in Discord: {discord ident, question_id, choice} (questions.read_choice)."""
    import trivia
    data = request.json or {}
    user, err = resolve_discord_user(data)
    if err:
        return err
    group = db.session.get(Group, _as_int(data.get('group_id')) or 0)
    result, error = trivia.answer(group, user, _as_int(data.get('question_id')),
                                  data.get('choice'), source='discord')
    if error:
        return jsonify({'error': error}), 400
    return jsonify(result)


@app.route('/api/internal/trivia/<int:question_id>')
@require_internal
@club_only
def internal_trivia_question(question_id):
    """One question of theirs: to answer, or how it went (trivia.asked)."""
    import trivia
    user, err = resolve_discord_user(request.args)
    if err:
        return err
    q = trivia.asked(db.session.get(Group, request.args.get('group_id', type=int) or 0), user, question_id)
    return jsonify(q) if q else (jsonify({'error': 'not_found'}), 404)


@app.route('/api/internal/trivia/another', methods=['POST'])
@require_internal
@club_only
def internal_trivia_another():
    """Another question in Discord: an anytime one for this member
    ({difficulty}: easy, medium or hard, or the closest found)."""
    import trivia
    data = request.json or {}
    user, err = resolve_discord_user(data)
    if err:
        return err
    q, error = trivia.another(db.session.get(Group, _as_int(data.get('group_id')) or 0), user, level=data.get('difficulty'), new=data.get('new') is True)
    if error:
        return jsonify({'error': error}), 400
    return jsonify(trivia.as_dict(q, user))


@app.route('/api/internal/play')
@require_internal
@club_only
def internal_play():
    """/play: this member's day in the club — trivia, bingo, the quiz games
    the club has on, polls, kernels."""
    import play
    import quizzes
    user, err = resolve_discord_user(request.args)
    if err:
        return err
    group = db.session.get(Group, request.args.get('group_id', type=int) or 0)
    if not group:
        return jsonify({'error': 'Group not found'}), 404
    games = [{k: g[k] for k in ('kind', 'label', 'each', 'cap', 'by_step', 'earned_today')}
             for g in quizzes.summary(group, user)]
    return jsonify({'club': group.name, **play.summary(group, user), 'games': games})


@app.route('/api/internal/play/games')
@require_internal
def internal_games_on():
    """What /play's `game:` lists: {solo, versus}, each [{value, label}], only what the club has on."""
    import challenges
    import quizzes
    group = db.session.get(Group, request.args.get('group_id', type=int) or 0)
    if not group:
        return jsonify({'solo': [], 'versus': []})
    import closest
    import puzzles
    solo = [{'value': 'puzzle', 'label': "Today's puzzle"}, *({'value': k, 'label': g.LABEL} for k, g in puzzles.GAMES.items())] if group.puzzle_enabled else []
    solo += ([{'value': 'trivia', 'label': 'Trivia'}] if group.trivia_enabled or group.trivia_anytime else [])
    solo += [{'value': 'bingo', 'label': 'Bingo card'}] if group.bingo_enabled else []
    solo += [{'value': kind, 'label': g[0]} for kind, g in quizzes.GAMES.items() if quizzes.on(group, kind)]
    solo += [{'value': 'closest', 'label': closest.LABEL}] if group.challenges_enabled else []
    return jsonify({'solo': solo, 'versus': challenges.versus(group) if group.challenges_enabled else []})


@app.route('/api/internal/bingo/card')
@require_internal
@club_or_channel
def internal_bingo_card():
    """A member's card (for the month, or an earlier `month`) as everyone sees it, when they post it (bingo.score_card)."""
    import bingo
    group = db.session.get(Group, request.args.get('group_id', type=int) or 0)
    user = User.query.filter_by(discord_user_id=request.args.get('member') or '').first()
    card = bingo.score_card(group, user, request.args.get('month')) if user and group and _active_membership(user, group.id) else None
    return jsonify(card) if card else (jsonify({'error': 'not_found'}), 404)


@app.route('/api/internal/bingo')
@require_internal
@club_only
def internal_bingo():
    """This member's card for the month, or for the `month` a DM was about, and `win`: the bingo or full card on it
    (game_posts.my_win), if there is one, or the one the DM was about (`which`: line | full). `posted`: the channel has it as it stands."""
    import bingo
    import game_posts
    from sharing import bingo_post
    user, err = resolve_discord_user(request.args)
    if err:
        return err
    group, month = db.session.get(Group, request.args.get('group_id', type=int) or 0), request.args.get('month')
    if month and not BingoCard.query.filter_by(group_id=group.id, month=month).first():
        month = None
    b = bingo.view(group, user, month)
    if b['enabled']:
        b['sheet'] = poll_sheets.of_bingo(b['id'], user.id, b['squares'])
        which = request.args.get('which')
        b['win'] = game_posts.my_win(group, user, b['month'], which if which in ('line', 'full') else 'full' if b['full'] else 'line') if b['line'] else None
        up = bingo_post(user, group.id, b['month'], b['filled'])
        b['posted'] = {'url': up and up.jump_url} if up or (b['win'] or {}).get('up') else None
        b['can_post'] = bool(can_share(user, group.id)) and not only_looks_on(user, group.id)
        b['by_itself'] = share_prefs(user)['games'] == 'always'            # their wins go up on their own, where the club posts them
        b['share'] = 'never' if out_since(user) else None                  # …and a card with their name on it doesn't start in the channel
        b['club_posts'] = game_posts.mode(group, 'bingo_win') == 'always'
    return jsonify(b)


@app.route('/api/internal/bingo/post', methods=['POST'])
@require_internal
@club_only
def internal_bingo_post():
    """Their card in the club's channel, from a DM: {group_id, month}, and with `always` their wins from now on too.
    `posts`: what the bot does about it now; `new` False: it was up."""
    from sharing import SAID_WAIT, post_bingo
    data = request.json or {}
    user, err = resolve_discord_user(data)
    if err:
        return err
    group = db.session.get(Group, _as_int(data.get('group_id')) or 0)
    if wrong := only_looks_on(user, group.id):
        return jsonify({'error': wrong}), 403
    if not can_share(user, group.id):
        return jsonify({'error': "Only members in the club's Discord server can post there"}), 403
    post, new = post_bingo(user, group, data.get('month'), SAID_WAIT)
    if data.get('always') is True:
        set_share_pref(user, 'games', 'always')
    db.session.flush()
    out = {'new': new, 'jump_url': post.jump_url, 'posts': _to_do([post]) if new else []}
    db.session.commit()
    return jsonify(out)


# ─── Game posts in #movies (R14, game_posts.py) ────────────────────────────────

@app.route('/api/internal/games/posts')
@require_internal
def internal_game_posts():
    """What the bot should post in #movies now (the question of the day, the month's card, wins, and with
    ?own=1 Tonight, milestones and new stats), after bringing everything due up to date: {posts}."""
    import digest
    import game_posts
    game_posts.tick_if_due()
    digest.publish_due()                 # Monday's digest on the site, if it's due
    group = db.session.get(Group, request.args.get('group_id', type=int) or 0)
    if not group or not discord_group(group.id):
        return jsonify({'posts': []})
    return jsonify({'posts': game_posts.ready_to_post(group, own=request.args.get('own') == '1')})


def _map_now(group):
    """The club's map for its channel: this year's, however new the year is (nothing there says which year it is)."""
    import club_news
    import theatre_map
    return theatre_map.of_club(group, year=(places.club_now(group) - club_news.IT_IS_OVER).year, people=club_news.nameable(group))


@app.route('/api/internal/keys')
@require_internal
@club_or_channel
def internal_keys():
    """Who holds which theatres' keys, for "Theatres and keys" on /club: {held: [{name, theatres}] (most first), takes,
    closest: {name, holder, theatre, behind} (whoever's a visit from a key, or level with who has it)}."""
    import club_stats
    group = db.session.get(Group, request.args.get('group_id', type=int) or 0)
    if not group:
        return jsonify({'error': 'Not found'}), 404
    m, held, closest = _map_now(group), {}, None
    for t in sorted(m['theatres'], key=lambda t: -t['visits']):
        if t['key']:
            held.setdefault(t['key'], []).append(t['label'])
            (_, most), *others = t['going']                                       # (the holder's first)
            if not closest and others and most - others[0][1] <= 1:
                closest = {'name': m['people'][others[0][0]]['name'], 'holder': m['people'][t['key']]['name'],
                           'theatre': t['label'], 'behind': most - others[0][1]}
    return jsonify({'held': [{'name': m['people'][uid]['name'], 'theatres': labels} for uid, labels in sorted(held.items(), key=lambda h: (-len(h[1]), h[0]))],
                    'takes': club_stats.KEY_MIN, 'closest': closest})


@app.route('/api/internal/pictures/<what>')
@require_internal
@club_or_channel
def internal_picture(what):
    """A picture as the club's channel gets it (map_pictures.py): map (with ?key=<theatre>, around it: its key has
    just changed hands), card (?period=) or everyone (a year's line for each of them: ?period=, and &page= from 1).
    Names only people the bot may name."""
    import club_news
    import map_pictures
    import recaps
    group = db.session.get(Group, request.args.get('group_id', type=int) or 0)
    if not group or what not in ('map', 'card', 'everyone'):
        return jsonify({'error': 'Not found'}), 404
    path, period, page = None, request.args.get('period') or '', request.args.get('page', 1, type=int)
    if what != 'map':
        try:
            if what == 'card':
                path = map_pictures.kept(map_pictures.card, recaps.of(group, period, club_news.nameable(group)))
            else:
                pages = map_pictures.pages(recaps.everyone(group, period, club_news.nameable(group)) if len(period) == 4 else [])
                path = map_pictures.kept(map_pictures.everyone, map_pictures.one_page(group.name, period, pages[page - 1])) if 0 < page <= len(pages) else None
        except ValueError:
            pass
    else:
        m, key = _map_now(group), request.args.get('key')
        path = m['size'] and map_pictures.kept(*((map_pictures.key, map_pictures.only(m), key) if key else (map_pictures.whole, map_pictures.only(m))))
    return send_file(path, mimetype='image/png') if path else (jsonify({'error': 'Not found'}), 404)


@app.route('/api/internal/games/posted', methods=['POST'])
@require_internal
def internal_game_posted():
    """{post_id, message_id (none: someone has deleted it), for Tonight: shown (what it says now), channel_id, and gone: it's been taken down}."""
    import game_posts
    data = request.json or {}
    post = db.session.get(GamePost, _as_int(data.get('post_id')) or 0)
    if not post:
        return jsonify({'error': 'Not found'}), 404
    game_posts.posted(post, data.get('message_id'), data.get('shown'), data.get('channel_id'), data.get('gone') is True)
    return jsonify({'ok': True})


@app.route('/api/internal/games/post/<int:post_id>', methods=['GET', 'POST'])
@require_internal
def internal_game_review(post_id):
    """An admin's review in their DM: GET the post as it'll look; POST
    {action: post | skip | another | reshuffle}."""
    import game_posts
    data = (request.json or {}) if request.method == 'POST' else request.args
    user, err = resolve_discord_user(data)
    if err:
        return err
    post = db.session.get(GamePost, post_id)
    if not post or post.kind in game_posts.NEWS:                 # (nobody's asked about the club's own news)
        return jsonify({'error': 'That post is gone.'}), 404
    if request.method == 'GET':
        if not role_at_least(_active_membership(user, post.group_id), 'organizer'):
            return jsonify({'error': 'Only club organizers and admins can do that.'}), 403
        return jsonify(game_posts.preview(post))
    view, err = game_posts.decide(post, user, data.get('action'))
    if view is None:
        return jsonify({'error': err}), 403
    return jsonify({**view, 'error': err})


# ─── Quotes (/club, Quotes) ───────────────────────────────────────────────────
# The classics (the bot's original list, group None) show in every server;
# quotes a club adds show only in its server. Any member (not a read-only one) adds
# to their club's and corrects them; whoever added one, or that server's admins,
# remove it. The classics change everywhere, so they're corrected and removed only
# from the home server.

def _quote_fields(data):
    """Validated text/movie/character from a request. Returns (fields, error)."""
    text = (data.get('text') or '').strip()
    if not text:
        return None, (jsonify({'error': 'The quote is empty'}), 400)
    if len(text) > 2000:   # Discord's message limit — the bot posts the line as-is
        return None, (jsonify({'error': "Quotes can't be longer than a Discord message (2,000 characters)"}), 400)
    if quote_facts.POINTS.search(text):
        return None, (jsonify({'error': "A quote can't have a link or a ping in it."}), 400)
    return {'text': text,
            'movie': (data.get('movie') or '').strip()[:200] or None,
            'character': (data.get('character') or '').strip()[:200] or None}, None


def _duplicate_quote(text, group_id, exclude_id=None):
    q = Quote.seen_by(group_id).filter(db.func.lower(Quote.text) == text.lower())
    if exclude_id:
        q = q.filter(Quote.id != exclude_id)
    return q.first()


def _quote_group():
    """The club a quote request is for (none in a server not connected to a club)."""
    body = request.get_json(silent=True) if request.method != 'GET' else None
    return _as_int((body or {}).get('group_id')) or request.args.get('group_id', type=int)


def _not_a_member(user, group_id, to_write=False):
    """The answer for somebody who isn't in the club whose quotes these are (in a message to the bot, that can be anyone).
    `to_write`: nor for somebody who's read-only in it. (They may still take off one of their own, as with a comment.)"""
    if not _active_membership(user, group_id):
        return jsonify({'error': "Only the club's members can change its quotes."}), 403
    return require_role(user, group_id, 'member')[1] if to_write else None


def _may_change(quote, group_id):
    """A club's quote from its own server; a classic only from the home server."""
    return quote.group_id == group_id if quote.group_id else group_id == HOME_GROUP_ID


@app.route('/api/internal/quotes')
@require_internal
def internal_quotes():
    """The quotes a club's server sees (group_id: the classics and its own).
    With `q`: a search over text, movie and character. Without: the whole
    list, which the bot caches per club.
    `newest=1` puts recent additions first. The whole list is what it says in the
    channel by itself, so one saved with a link or a ping isn't on it."""
    q = (request.args.get('q') or '').strip()
    limit = min(request.args.get('limit', 5000, type=int), 5000)
    if _quote_group() and (err := club_people(_quote_group(), channel=True)):
        return err
    query = Quote.seen_by(_quote_group())
    if q:
        like = f'%{q}%'
        query = query.filter(db.or_(Quote.text.ilike(like), Quote.movie.ilike(like),
                                    Quote.character.ilike(like)))
    order = Quote.id.desc() if request.args.get('newest') else Quote.id
    rows, whole = query.order_by(order).limit(limit), not (q or request.args.get('newest'))
    return jsonify([row.to_dict() for row in rows if not (whole and quote_facts.POINTS.search(row.text))])


@app.route('/api/internal/quotes/named', methods=['POST'])
@require_internal
def internal_quote_named():
    """Somebody said something in a club's server, and the bot's roll came up: the line to answer with, if
    there is one. text; earlier: the channel's last messages, the latest first; write: the roll allows a line
    of the AI's own. `random`: they named nothing, so any quote will do if they were talking movies."""
    data = request.json or {}
    group = db.session.get(Group, _quote_group() or 0)
    if not group or group.quote_replies is False:
        return jsonify({'line': None, 'random': False})
    import bot_talk
    import quote_replies
    earlier = [str(t)[:600] for t in data.get('earlier') or []][:quote_replies.EARLIER]
    line, named = quote_replies.reply(group, str(data.get('text') or ''), earlier, may_write=bool(data.get('write')) and not bot_talk.off(group))
    return jsonify({'line': line, 'random': not named})


@app.route('/api/internal/quotes/<int:quote_id>')
@require_internal
def internal_quote(quote_id):
    """One quote; with a discord_user_id (and `is_admin`), whether they may fix this one (`may_fix`)
    and take it off (`may_remove`). Each is checked again when they do."""
    quote = Quote.seen_by(_quote_group()).filter(Quote.id == quote_id).first()
    if not quote:
        return jsonify({'error': 'Quote not found'}), 404
    if quote.group_id and (err := club_people(quote.group_id, channel=True)):
        return err
    who = User.query.filter_by(discord_user_id=str(request.args.get('discord_user_id') or '')).first()
    may = _may_change(quote, _quote_group())
    mine = quote.added_by is not None and who is not None and quote.added_by == who.id
    writes = not is_read_only(who, _quote_group())
    return jsonify({**quote.to_dict(), 'may_fix': may and writes, 'may_remove': may and (mine or request.args.get('is_admin') == '1')})


@app.route('/api/internal/quotes', methods=['POST'])
@require_internal
def internal_quote_add():
    data = request.json or {}
    user, err = resolve_discord_user(data)
    if err:
        return err
    fields, err = _quote_fields(data)
    if err:
        return err
    group_id = _quote_group()
    if not group_id or not discord_group(group_id):
        return jsonify({'error': 'no_club'}), 400            # quotes are added in a club's server
    if err := _not_a_member(user, group_id, to_write=True):
        return err
    dupe = _duplicate_quote(fields['text'], group_id)
    if dupe:
        return jsonify({'error': 'duplicate', 'id': dupe.id}), 409
    quote = Quote(**fields, added_by=user.id, group_id=group_id)
    db.session.add(quote)
    db.session.commit()
    return jsonify(quote.to_dict()), 201


@app.route('/api/internal/quotes/<int:quote_id>', methods=['PUT'])
@require_internal
def internal_quote_edit(quote_id):
    """Any member can correct their club's quote or its source (a classic: in
    the home server); the last editor is kept."""
    data = request.json or {}
    user, err = resolve_discord_user(data)
    if err:
        return err
    group_id = _quote_group()
    quote = Quote.seen_by(group_id).filter(Quote.id == quote_id).first()
    if not quote:
        return jsonify({'error': 'Quote not found'}), 404
    if err := _not_a_member(user, group_id, to_write=True):
        return err
    if not _may_change(quote, group_id):
        return jsonify({'error': 'classic'}), 403
    fields, err = _quote_fields(data)
    if err:
        return err
    dupe = _duplicate_quote(fields['text'], group_id, exclude_id=quote.id)
    if dupe:
        return jsonify({'error': 'duplicate', 'id': dupe.id}), 409
    if fields['movie'] != quote.movie:
        quote.year = None                                   # the other film's
    for key, value in fields.items():
        setattr(quote, key, value)
    quote.updated_by, quote.updated_at = user.id, _utcnow_naive()
    db.session.commit()
    return jsonify(quote.to_dict())


@app.route('/api/internal/quotes/<int:quote_id>', methods=['DELETE'])
@require_internal
def internal_quote_remove(quote_id):
    """Removable by whoever added it, or that server's admins (the bot sends
    is_admin for members with Manage Server) — so nobody can wipe the list on a
    whim; a classic only by the home server's admins. Soft delete: the row
    stays, recoverable."""
    data = request.json or {}
    user, err = resolve_discord_user(data)
    if err:
        return err
    group_id = _quote_group()
    quote = Quote.seen_by(group_id).filter(Quote.id == quote_id).first()
    if not quote:
        return jsonify({'error': 'Quote not found'}), 404
    if err := _not_a_member(user, group_id):
        return err
    if not _may_change(quote, group_id):
        return jsonify({'error': 'classic'}), 403
    if quote.added_by != user.id and not data.get('is_admin'):
        owner = quote.author.name if quote.author else 'the original list'
        return jsonify({'error': 'not_yours', 'added_by': owner}), 403
    quote.deleted_at, quote.deleted_by = _utcnow_naive(), user.id
    db.session.commit()
    return jsonify({'removed': quote.id})


@app.route('/api/internal/quotes/seed', methods=['POST'])
@require_internal
def internal_quotes_seed():
    """One-time import of the bot's built-in list (bot/quotes.py), sent by the
    bot at startup. It only runs while the table is completely empty, so it can
    never resurrect removed quotes or duplicate edited ones."""
    if Quote.query.first():
        return jsonify({'seeded': 0, 'skipped': []})
    seen, skipped = set(), []
    for item in (request.json or {}).get('quotes') or []:
        fields, err = _quote_fields(item)
        if not fields or fields['text'].lower() in seen:
            skipped.append((item.get('text') or '')[:60])
            continue
        seen.add(fields['text'].lower())
        db.session.add(Quote(**fields, year=quote_facts.YEARS.get(fields['movie'])))
    db.session.commit()
    return jsonify({'seeded': len(seen), 'skipped': skipped})
