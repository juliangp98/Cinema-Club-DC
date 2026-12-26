"""Polls: making and editing one, drafts from a plain-English ask, voting (the site's and Discord's
alike), scoring, closing and finalizing, and what their Discord posts show. The rules are poll_rules.py's."""
import json as _json
import re
from datetime import datetime, timedelta, timezone

from flask import jsonify

import links
import places
import poll_rules
import sent_once
from app import (_active_membership, _as_int, _utcnow_naive, db, DiscordPost, Group, Notification, Poll, PollCategory,
                 PollDraft, PollOption, PollVote, role_at_least, User, utc_iso)
from ai_shared import _ai
from sharing import _live_post, _parse_post_at, can_share, due, on_discord, sayable, share_prefs


def poll_payload(poll, results=False, theirs=False):
    """What a poll announcement / results post shows (plain names: no pings;
    members who aren't on Discord, or keep their name out, stay unnamed). `theirs`: whoever made it
    is posting it, so their name's there; somebody else posting it goes by their choice for polls."""
    payload = {'poll_id': poll.id, 'path': links.path(poll), 'group_id': poll.group_id, 'title': poll.title, 'status': poll.status,
               'poll_type': poll.poll_type, 'scoring_mode': poll.scoring_mode, 'reveal': poll.reveal or 'final',
               'how': poll_rules.describe(poll.scoring_mode, poll_rules.of(poll)),
               'categories': len(poll.categories), 'closes_at': utc_iso(poll.closes_at),
               'creator': poll.creator.name if on_discord(poll.creator, poll.group_id) and (theirs or share_prefs(poll.creator)['poll'] != 'never') else None}
    top = lambda board: _poll_top(poll, board)
    import poll_sheets
    if results:
        board = poll_scores(poll)
        payload['voters'] = poll_voter_count(poll)
        payload['top'] = top(board)
        payload['tied'] = sum(1 for s in board if (s['kernels'], s['correct']) == (board[0]['kernels'], board[0]['correct']))    # sharing first
        payload['winners'] = [{'question': c.title, 'answer': o.text} for c in poll.categories for o in c.options
                              if o.id == c.correct_option_id]
        payload['sheet'] = poll_sheets.of_winners(poll)
        return payload
    payload['sheet'] = poll_sheets.of_poll(poll)
    if poll.live and poll.status != 'scored' and poll.live_discord != 'feed':
        # A live poll's announcement keeps the standings as answers come in (unless it's the feed alone).
        payload['decided'] = sum(1 for c in poll.categories if c.correct_option_id)
        payload['live_top'] = top(poll_scores(poll, members_view=True)) if payload['decided'] else []
    return payload


def _poll_top(poll, board):
    """The top three for a Discord post: plain names (members not on Discord, or who keep their name out, stay unnamed)."""
    return [{'name': s['user'].name if sayable(s['user'], poll.group_id) else None,
             'kernels': s['kernels'], 'correct': s['correct']} for s in board[:3]]


def poll_call_payload(poll, post):
    """A live poll's answer as it was set (the post's note says which): the
    question and answer (with its picture), who got it and for how much, who
    missed, and the poll's own post to reply under. `top`, the standings, only
    when this answer changed who's in front, or was the last one."""
    import json
    import poll_pictures
    info = json.loads(post.note or '{}')
    cat = db.session.get(PollCategory, info.get('category_id') or 0)
    opt = db.session.get(PollOption, info.get('option_id') or 0)
    if not cat or not opt or cat.poll_id != poll.id or opt.category_id != cat.id:
        return None
    picks, rules = {}, poll_rules.of(poll)
    for v in cat.votes:
        picks.setdefault(v.user_id, []).append(v)
    people = {u.id: u for u in User.query.filter(User.id.in_(picks))} if picks else {}
    right, missed = [], []
    for uid, votes in picks.items():
        if uid in people:
            got = any(v.option_id == opt.id for v in votes)
            (right if got else missed).append({'name': people[uid].name if sayable(people[uid], poll.group_id) else None,
                                               'kernels': poll_rules.earned(poll.scoring_mode, rules, votes, opt.id)})
    right.sort(key=lambda p: (-p['kernels'], p['name'] is None, p['name'] or ''))
    missed.sort(key=lambda p: (p['name'] is None, p['name'] or ''))
    decided = sum(1 for c in poll.categories if c.correct_option_id)
    board = poll_scores(poll, members_view=True)
    front = lambda rows: {s['user'].id for s in rows if s['kernels'] == rows[0]['kernels']}
    before = poll_scores(poll, members_view=True, but=cat.id)
    standings = decided == len(poll.categories) or (before and board and front(before) != front(board))
    extra = poll_pictures.clean(opt.to_dict()['extra']) or {}
    announcement = _live_post('poll', poll.id, poll.group_id)
    return {'poll_id': poll.id, 'path': links.path(poll), 'title': poll.title, 'question': cat.title, 'answer': opt.text,
            'detail': extra.get('detail'), 'picture': poll_pictures.picture(extra, big=True),
            'changed': bool(info.get('changed')), 'right': right, 'missed': missed,
            'decided': decided, 'of': len(poll.categories), 'top': _poll_top(poll, board) if standings else [],
            'reply_to': announcement.message_id if announcement and announcement.status == 'posted' else None}


def runs_poll(user, poll, membership=None):
    """Who runs a poll: marks its answers, closes and reopens it, finalizes
    and edits it. The club's organizers and admins, and whoever made it."""
    m = membership if membership is not None else (_active_membership(user, poll.group_id) if user else None)
    return bool(m) and (role_at_least(m, 'organizer') or poll.created_by == user.id)


def set_poll_answer(poll, cat, opt_id):
    """Set (or clear, with None) a question's answer: posted results and a
    live poll's standings follow, a live poll's feed gets a reply, a
    correction after finalizing updates everyone's result. Returns an error or None."""
    if opt_id:
        if opt_id not in {o.id for o in cat.options}:
            return 'Pick one of its answers.'
    before = cat.correct_option_id
    cat.correct_option_id = opt_id or None
    poll_posts_changed(poll.id)
    if opt_id and opt_id != before:
        queue_poll_call(poll, cat, changed=bool(before))
    if poll.status == 'scored':
        notify_poll_results(poll)
    db.session.commit()
    return None


def finalize_poll(poll, user, winners=None, post_results=None, channel_id=None):
    """Finalize (score) a poll: any answers given in `winners` ({category id:
    option id}) are set first; kernels reach everyone's totals and results go
    to the bell — and to Discord when asked (in `channel_id`; none: the club's channel), or right
    away for "always" sharers the first time. Returns an error or None."""
    cats = {c.id: c for c in poll.categories}
    for cat_id, opt_id in (winners or {}).items():
        cat = cats.get(_as_int(cat_id))
        if cat and _as_int(opt_id) in {o.id for o in cat.options}:
            cat.correct_option_id = _as_int(opt_id)
    if not any(c.correct_option_id for c in poll.categories):
        return 'Mark at least one answer first.'
    first_scoring = poll.status != 'scored'
    poll.status = 'scored'
    poll.closed_at = poll.closed_at or datetime.now(timezone.utc)
    if first_scoring or not poll.scored_at:                            # a correction keeps its month
        poll.scored_at = datetime.now(timezone.utc)
    poll_posts_changed(poll.id)
    notify_poll_results(poll)
    db.session.commit()
    if can_share(user, poll.group_id) and (post_results is True or (
            first_scoring and post_results is None and share_prefs(user)['poll'] == 'always')):
        queue_poll_post(poll, user, 'poll_results', due(channel_id), channel_id)
    return None


def set_poll_status(poll, status, keep_deadline=False):
    """Close voting, or open it again (from finalized too: its results come
    off until it's finalized again). Reopened past its deadline, it stays
    open until closed, unless `keep_deadline` (a new one is coming). Caller commits."""
    if status not in ('open', 'closed') or status == poll.status:
        return
    if poll.status == 'scored':
        clear_poll_results(poll)
    if status == 'closed':
        if poll.status == 'open':
            close_poll(poll)
        poll.status = 'closed'
    else:
        poll.status = 'open'
        if poll.closes_at and not keep_deadline and poll.closes_at <= datetime.now(timezone.utc).replace(tzinfo=None):
            poll.closes_at = None
    poll_posts_changed(poll.id)


LIVE_DISCORD = ('post', 'feed', 'both')     # a live poll in Discord: its post updates, a reply per answer, or both


def queue_poll_call(poll, cat, changed=False):
    """A live poll's answer, posted as a reply under the poll's Discord post —
    when the poll is up there and its creator chose the feed (or both). Posted
    for whoever shared the poll (they chose to have it in the channel). Caller commits."""
    import json
    announcement = _live_post('poll', poll.id, poll.group_id)
    if not (poll.live and (poll.live_discord or 'both') in ('feed', 'both') and announcement and announcement.status == 'posted'):
        return None
    post = DiscordPost(group_id=poll.group_id, kind='poll_call', user_id=announcement.user_id, ref_id=poll.id,
                       note=json.dumps({'category_id': cat.id, 'option_id': cat.correct_option_id, 'changed': changed}),
                       post_at=places.server_now(), channel_id=announcement.channel_id)
    db.session.add(post)
    return post


def queue_poll_post(poll, user, kind, post_at, channel_id=None):
    existing = _live_post(kind, poll.id, poll.group_id)
    if existing:
        return existing
    post = DiscordPost(group_id=poll.group_id, kind=kind, user_id=user.id, ref_id=poll.id, post_at=post_at,
                       channel_id=str(channel_id) if channel_id else None)
    db.session.add(post)
    db.session.commit()
    return post


def announce_new_poll(poll, user, data, channel_id=None):
    """A new poll's announcement: now, later, or not yet, as the creator chose
    on the form ("announce": now | later | none, "announce_at"). Without a
    choice, their poll preference decides ("ask" means not yet). `channel_id`: where it was made in Discord
    (none: the club's channel)."""
    if not can_share(user, poll.group_id):
        return
    choice = data.get('announce')
    if choice not in ('now', 'later', 'none'):
        choice = 'now' if share_prefs(user)['poll'] == 'always' else 'none'
    if choice == 'none':
        return
    now = places.server_now()                        # the post queue's clock
    at = _parse_post_at(data.get('announce_at'), now, places.club_city(poll.group)) if choice == 'later' else now
    queue_poll_post(poll, user, 'poll', at if at and at > now else due(channel_id), channel_id)


def build_poll(group_id, user, data):
    """Create a poll from {title, description, poll_type, scoring_mode,
    categories: [{title, options: [{text, extra?}]}]} — the site's form, a
    Discord "Create now", or an AI draft. Returns (poll, error)."""
    title = (data.get('title') or '').strip()[:200]
    if not title:
        return None, (jsonify({'error': 'Title required'}), 400)
    group = db.session.get(Group, group_id)
    closes_at, err = parse_closes_at(data.get('closes_at'), places.club_city(group))
    if err:
        return None, err
    poll = Poll(group_id=group_id, created_by=user.id, title=title,
                description=(data.get('description') or '')[:2000],
                poll_type=data.get('poll_type') if data.get('poll_type') in POLL_TYPES else 'standard',
                scoring_mode=data.get('scoring_mode') if data.get('scoring_mode') in SCORING_MODES else 'none',
                reveal=data.get('reveal') if data.get('reveal') in REVEALS else 'final', closes_at=closes_at,
                live_discord=data.get('live_discord') if data.get('live_discord') in LIVE_DISCORD else 'both')
    poll.rules_json = _json.dumps(poll_rules.clean(poll.scoring_mode, data.get('rules')))
    db.session.add(poll)
    db.session.flush()
    order = 0
    for cat_data in data.get('categories', []):
        cat_title = (cat_data.get('title') or '').strip()[:200]
        options = [o for o in cat_data.get('options', []) if (o.get('text') or '').strip()]
        if not cat_title or not options:
            continue
        cat = PollCategory(poll_id=poll.id, title=cat_title, sort_order=order)
        order += 1
        db.session.add(cat)
        db.session.flush()
        for j, opt_data in enumerate(options):
            db.session.add(PollOption(category_id=cat.id, text=opt_data['text'].strip()[:200], sort_order=j,
                                      extra_data=_option_extra(opt_data)))
    sent_once.saving(poll.id)
    db.session.commit()
    return poll, None


POLL_TYPES = ('standard', 'prediction')
SCORING_MODES = poll_rules.MODES
REVEALS = ('final', 'live')
MAX_DEADLINE = timedelta(days=366)


def _option_extra(opt_data):
    import poll_pictures
    extra = poll_pictures.clean(opt_data.get('extra'))
    return _json.dumps(extra) if extra else None


def parse_closes_at(value, city):
    """A voting deadline from the form ("2027-03-14T20:00", the club's city's
    wall clock) as naive UTC: (when or None, error)."""
    if not value:
        return None, None
    try:
        local = datetime.fromisoformat(str(value).replace('Z', ''))
    except ValueError:
        return None, (jsonify({'error': "That deadline isn't a date and time."}), 400)
    at = places.to_utc(local.replace(tzinfo=None), city)
    if at <= _utcnow_naive() + timedelta(minutes=1) or at > _utcnow_naive() + MAX_DEADLINE:
        return None, (jsonify({'error': 'Pick a deadline in the future (within a year).'}), 400)
    return at, None


def edit_poll_categories(poll, categories):
    """Organizers fix a poll after it's made: rename categories and nominees,
    add them, reorder, and remove ones nobody has picked (a pick, or the
    answer, keeps it). `categories`: [{id?, title, options: [{id?, text, extra?}]}]
    in their new order. Returns an error response or None (nothing is saved on error)."""
    cats = {c.id: c for c in poll.categories}
    kept_cats = set()
    plan = []
    for cd in categories or []:
        if not isinstance(cd, dict):
            continue
        title = (cd.get('title') or '').strip()[:200]
        opts = [o for o in cd.get('options') or [] if isinstance(o, dict) and (o.get('text') or '').strip()]
        cat = cats.get(_as_int(cd.get('id')))
        if not title or len(opts) < 2:
            return jsonify({'error': 'Every category needs a title and at least two options.'}), 400
        if cat:
            kept_cats.add(cat.id)
        plan.append((cat, title, opts))
    if not plan:
        return jsonify({'error': 'A poll needs at least one category.'}), 400
    for c in poll.categories:
        if c.id not in kept_cats and c.votes:
            return jsonify({'error': f"“{c.title}” has picks, so it can't be removed."}), 409
    for cat, _, opts in plan:
        if not cat:
            continue
        kept = {_as_int(o.get('id')) for o in opts}
        for o in cat.options:
            if o.id not in kept and (o.id == cat.correct_option_id or any(v.option_id == o.id for v in cat.votes)):
                return jsonify({'error': f"“{o.text}” has picks in {cat.title}, so it can't be removed."}), 409
    for c in poll.categories:
        if c.id not in kept_cats:
            db.session.delete(c)
    for i, (cat, title, opts) in enumerate(plan):
        if not cat:
            cat = PollCategory(poll_id=poll.id, title=title, sort_order=i)
            db.session.add(cat)
            db.session.flush()
        cat.title, cat.sort_order = title, i
        options = {o.id: o for o in cat.options}
        kept = set()
        for j, od in enumerate(opts):
            opt = options.get(_as_int(od.get('id')))
            if opt:
                kept.add(opt.id)
                opt.text, opt.sort_order = od['text'].strip()[:200], j
                if 'extra' in od and od['extra'] != opt.to_dict()['extra']:       # sent back as it was: leave it be
                    opt.extra_data = _option_extra(od)
            else:
                db.session.add(PollOption(category_id=cat.id, text=od['text'].strip()[:200], sort_order=j,
                                          extra_data=_option_extra(od)))
        for oid, opt in options.items():
            if oid not in kept:
                db.session.delete(opt)
    return None


DRAFTS_PER_HOUR = 12        # per person: drafts use the shared AI's daily budget


def _draft_poll(user, group, prompt, scope='playing'):
    """(response, status) — shared by the site and the bot. `scope`:
    "playing" (local showings) or "all" (films in general)."""
    import poll_ai
    ai = _ai()
    prompt = re.sub(r'\s+', ' ', prompt or '').strip()[:300]
    if len(prompt) < 3:
        return {'error': 'Describe the poll you want (e.g. "spookiest Halloween movies").'}, 400
    recent = PollDraft.query.filter(PollDraft.user_id == user.id,
                                    PollDraft.created_at >= places.server_now() - timedelta(hours=1)).count()
    if recent >= DRAFTS_PER_HOUR:
        return {'error': "That's a lot of drafts this hour. Try again in a bit, or build the poll by hand."}, 429
    try:
        data = poll_ai.draft(group, prompt, scope=scope)
    except ai.RateLimited as e:
        mins = max(1, round((e.retry_after_sec or 600) / 60))
        return {'error': f"The AI is out of juice for now (back in ~{mins} min). You can still build the poll by hand.",
                'code': 'rate_limited'}, 429
    except (ai.Unavailable, poll_ai.DraftError) as e:
        msg = str(e) if isinstance(e, poll_ai.DraftError) else "The AI isn't available right now. You can still build the poll by hand."
        return {'error': msg, 'code': 'unavailable'}, 502
    except Exception as e:
        print(f'poll draft failed: {e}')
        return {'error': "Couldn't draft that. Try rewording it, or build the poll by hand.", 'code': 'failed'}, 502
    d = PollDraft(group_id=group.id, user_id=user.id, prompt=prompt, data_json=_json.dumps(data))
    db.session.add(d)
    db.session.commit()
    return {'id': d.id, 'group_id': group.id, 'prompt': prompt, **data}, 201


RANKED_PICKS = poll_rules.RANKED_PICKS


class TooManyLocks(Exception):
    """More Locks than this poll gives each member (the message is safe to show)."""


def apply_votes(user, poll, votes_data, clear=()):
    """Save a member's picks for an open poll. Each category mentioned (in
    votes, or in clear) is replaced wholesale, so an empty ranked list or a
    clear wipes it. Invalid entries are skipped. Returns how many were saved.
    Raises TooManyLocks (and saves nothing) past the poll's limit.
    - single/none: one pick per category (the last one sent wins)
    - confidence: one pick, confidence clamped to 1–10
    - tiers: one pick, confidence 1 (Hunch), 2 (Likely) or 3 (Lock)
    - ranked: up to RANKED_PICKS distinct nominees, distinct ranks 1..RANKED_PICKS"""
    cats = {c.id: c for c in poll.categories if not (poll.live and c.correct_option_id)}   # live: decided ones are locked
    picks = {}
    for v in votes_data or []:
        if not isinstance(v, dict):
            continue
        cat = cats.get(_as_int(v.get('category_id')))
        opt_id = _as_int(v.get('option_id'))
        if cat and opt_id in {o.id for o in cat.options}:
            picks.setdefault(cat.id, []).append((opt_id, v))

    rows = []
    for cat_id, entries in picks.items():
        if poll.scoring_mode == 'ranked':
            used_opts, used_ranks = set(), set()
            for opt_id, v in entries:
                rank = _as_int(v.get('rank'))
                if not rank or not 1 <= rank <= RANKED_PICKS or rank in used_ranks or opt_id in used_opts:
                    continue
                used_opts.add(opt_id)
                used_ranks.add(rank)
                rows.append(PollVote(category_id=cat_id, user_id=user.id, option_id=opt_id, rank=rank))
        else:
            opt_id, v = entries[-1]
            confidence = 1
            if poll.scoring_mode in ('confidence', 'tiers'):
                top = 10 if poll.scoring_mode == 'confidence' else poll_rules.LOCK
                confidence = max(1, min(top, _as_int(v.get('confidence')) or 1))
            rows.append(PollVote(category_id=cat_id, user_id=user.id, option_id=opt_id, confidence=confidence))

    touched = set(picks) | {c for c in (_as_int(x) for x in (clear or [])) if c in cats}
    if touched:
        PollVote.query.filter(PollVote.user_id == user.id, PollVote.category_id.in_(touched)) \
            .delete(synchronize_session=False)
    db.session.add_all(rows)
    locks = poll_rules.of(poll).get('locks')
    if locks is not None and any(r.confidence == poll_rules.LOCK for r in rows):
        # Counted once the picks are written: from here no other save (a second tab, the bot) can slip in between.
        db.session.flush()
        if locks_used(user.id, poll) > locks:
            db.session.rollback()
            raise TooManyLocks(f"That's more than your {locks} Lock{'' if locks == 1 else 's'}. Change one to Likely first." if locks
                               else 'This poll has no Locks.')
    db.session.commit()
    return len(rows)


def locks_used(user_id, poll):
    """How many Locks a member has called in a poll."""
    if poll.scoring_mode != 'tiers':
        return 0
    return PollVote.query.join(PollCategory).filter(
        PollCategory.poll_id == poll.id, PollVote.user_id == user_id, PollVote.confidence == poll_rules.LOCK).count()


def open_polls(group_id, user_id, limit):
    """A club's open polls, newest first, and whether `user_id` has voted in
    each: [{id, title, you_voted}]."""
    open_ = Poll.query.filter_by(group_id=group_id, status='open').order_by(Poll.created_at.desc()).limit(limit).all()
    cats = {}
    for c in PollCategory.query.filter(PollCategory.poll_id.in_([p.id for p in open_])) if open_ else []:
        cats[c.id] = c.poll_id
    voted = {cats[v.category_id] for v in PollVote.query.filter(PollVote.category_id.in_(list(cats)),
                                                                PollVote.user_id == user_id)} if cats else set()
    return [{'id': p.id, 'title': p.title, 'you_voted': p.id in voted} for p in open_]


FRESH = timedelta(days=30)                       # how long a poll's winners stay up on Play


def latest_results(group_id, since=FRESH):
    """The last poll finalized, if that was this past month (`since`), or None."""
    return (Poll.query.filter(Poll.group_id == group_id, Poll.status == 'scored', Poll.scored_at >= _utcnow_naive() - since)
            .order_by(Poll.scored_at.desc()).first())


def winners_sheet(poll, most=6):
    """A finalized poll's winners for Play, as Discord's results post has them: the first few questions' answers with
    their pictures, how many there are, and who did best. None if nothing won."""
    won = [{'question': c.title, **o.to_dict()} for c in poll.categories for o in c.options if o.id == c.correct_option_id]
    board = poll_scores(poll)
    best = [s for s in board if (s['kernels'], s['correct']) == (board[0]['kernels'], board[0]['correct']) and s['correct']]
    return {'winners': won[:most], 'total': len(won), 'best': [s['user'].name for s in best[:3]], 'tied': len(best),
            'correct': best[0]['correct'] if best else 0} if won else None


def poll_scores(poll, members_view=False, but=None):
    """One poll's standings: [{user, correct, total, kernels}], best first —
    over the categories with an answer (`total`: those you picked in).
    `members_view`: only answers members may see yet (an all-at-once poll
    shows nothing until it's finalized). `but`: leave this category out."""
    scores, rules = {}, poll_rules.of(poll)
    for cat in poll.categories:
        if not cat.correct_option_id or cat.id == but or (members_view and not poll.answer_shown(cat)):
            continue
        mine = {}
        for vote in cat.votes:
            mine.setdefault(vote.user_id, []).append(vote)
        for uid, votes in mine.items():
            s = scores.setdefault(uid, {'correct': 0, 'kernels': 0, 'total': 0})
            s['total'] += 1
            s['kernels'] += poll_rules.earned(poll.scoring_mode, rules, votes, cat.correct_option_id)
            s['correct'] += any(v.option_id == cat.correct_option_id for v in votes)
    users = {u.id: u for u in User.query.filter(User.id.in_(scores))} if scores else {}
    board = [{'user': users[uid], **s} for uid, s in scores.items() if uid in users]
    board.sort(key=lambda x: (-x['kernels'], -x['correct']))
    return board


def poll_voter_count(poll):
    return (db.session.query(PollVote.user_id).join(PollCategory).filter(PollCategory.poll_id == poll.id)
            .distinct().count())


def poll_your_score(poll, user_id):
    """{kernels, correct, total, place, of} for one member, over the answers
    members can see — or None (no answers shown yet, or no picks in them)."""
    board = poll_scores(poll, members_view=True)
    place = next((i for i, s in enumerate(board) if s['user'].id == user_id), None)
    if place is None:
        return None
    s = board[place]
    return {'kernels': s['kernels'], 'correct': s['correct'], 'total': s['total'], 'place': place + 1, 'of': len(board)}


def poll_posts_changed(poll_id):
    """A poll was edited, closed, scored, un-scored or deleted (or a live
    answer came in): refresh (or remove) its announcement and results posts."""
    DiscordPost.query.filter(DiscordPost.kind.in_(('poll', 'poll_results')), DiscordPost.ref_id == poll_id,
                             DiscordPost.status == 'posted').update({'dirty': True}, synchronize_session=False)


def close_poll(poll, at=None):
    poll.status = 'closed'
    poll.closed_at = at or datetime.now(timezone.utc)
    poll_posts_changed(poll.id)


def poll_open(poll):
    """Is voting open — closing it now if its deadline has passed?"""
    if poll.status == 'open' and poll.closes_at and poll.closes_at <= _utcnow_naive():
        close_poll(poll, poll.closes_at)
        db.session.commit()
    return poll.status == 'open'


def notify_poll_results(poll):
    """Finalized: each voter's result in their bell's For You ("+5 🍿 · 3rd of 4").
    The bell only — never a DM, email or push. Finalizing again (after a
    correction) updates the note rather than adding one."""
    import notify
    board = poll_scores(poll)
    voters = {uid for (uid,) in db.session.query(PollVote.user_id).join(PollCategory)
              .filter(PollCategory.poll_id == poll.id).distinct()}
    place = {s['user'].id: (i + 1, s) for i, s in enumerate(board)}
    old = {n.user_id: n for n in Notification.query.filter_by(kind='poll_result')
           if _json.loads(n.payload_json or '{}').get('poll_id') == poll.id}
    for uid in voters:
        user = db.session.get(User, uid)
        if not user or not notify.wants(user, 'poll_result'):
            continue
        rank, s = place.get(uid, (None, None))
        payload = {'poll_id': poll.id, 'title': poll.title, 'group_id': poll.group_id,
                   'kernels': s['kernels'] if s else 0, 'correct': s['correct'] if s else 0,
                   'total': s['total'] if s else 0, 'place': rank, 'of': len(board)}
        if uid in old:
            if _json.loads(old[uid].payload_json or '{}') != payload:
                old[uid].payload_json, old[uid].read_at, old[uid].cleared_at = _json.dumps(payload), None, None
        else:
            notify._make(db, Notification, user, 'poll_result', None, None, payload, ready=True, channels=())


def clear_poll_results(poll):
    """Its result notes leave the bells (scoring undone, or the poll deleted)."""
    for n in Notification.query.filter_by(kind='poll_result'):
        if _json.loads(n.payload_json or '{}').get('poll_id') == poll.id:
            db.session.delete(n)


def poll_kernels(user_ids, group_id=None, since=None):
    """{uid: (kernels, correct picks)} across scored polls (optionally one
    group's; with `since`, only polls scored since then)."""
    import places
    out = {uid: (0, 0) for uid in user_ids}
    q = (db.session.query(PollVote, PollCategory.correct_option_id, Poll.scoring_mode, Poll.rules_json)
         .join(PollCategory, PollVote.category_id == PollCategory.id).join(Poll, PollCategory.poll_id == Poll.id)
         .filter(PollVote.user_id.in_(list(out)), PollCategory.correct_option_id.isnot(None), Poll.status == 'scored'))
    if group_id:
        q = q.filter(Poll.group_id == group_id)
    if since:
        q = q.filter(db.func.coalesce(Poll.scored_at, Poll.closed_at, Poll.created_at) >= places.since_utc(since, group_id))
    picks = {}                                  # each member's picks in each question
    for vote, right, mode, rules in q:
        picks.setdefault((vote.user_id, vote.category_id), (mode, rules, right, []))[3].append(vote)
    for (uid, _), (mode, rules, right, votes) in picks.items():
        total, correct = out[uid]
        out[uid] = (total + poll_rules.earned(mode, poll_rules.parse(mode, rules), votes, right),
                    correct + any(v.option_id == right for v in votes))
    return out
