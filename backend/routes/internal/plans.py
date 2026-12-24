"""Plans, for the bot's menus: one showing and who's in, going to it (and saying so in
the channel it was pressed in), asking who's in, and what you've got coming up.
"""
import notify
import places
from app import (Showtime, ShowtimeThread, User, _as_int, _live_post, app, apply_rsvp, can_share, db, jsonify, post_dict, request,
                 require_role, screening_card, share_prefs, unshare_rsvp)
from attendance import _screening_item, upcoming_rsvps
from models import RSVP
from routes.internal.common import club_only, require_internal, resolve_discord_user
from routes.internal.posts import members_synced, queue_item
from routes.internal.schedule import for_discord
from sharing import SAID_WAIT, ask_whos_in, rsvp_posts, say_rsvp


def _up(posts):
    """What a screen says about a post: where it is, once it's up."""
    return post_dict(posts[0]) if posts else None


@app.route('/api/internal/plans/showing')
@require_internal
@club_only
def internal_plans_showing():
    """One showing as the club's server may show it (screening_card), and for whoever's asking (`me`): what
    they said, their own Always or Never, whether they can post there, and the line that says so. Looking
    doesn't make anyone an account."""
    s = db.session.get(Showtime, request.args.get('showtime_id', type=int) or 0)
    if not s:
        return jsonify({'error': 'Showtime not found'}), 404
    user = User.query.filter_by(discord_user_id=request.args.get('discord_user_id') or '-', is_active=True).first()
    group_id = request.args.get('group_id', type=int)
    r = user and RSVP.query.filter_by(user_id=user.id, showtime_id=s.id, group_id=group_id).first()
    invite = _live_post('invite', s.id, group_id)
    thread = ShowtimeThread.query.filter_by(showtime_id=s.id, group_id=group_id).first()
    return jsonify({**screening_card(s, group_id, private=True), 'movie_id': s.movie_id, 'started': places.has_started(s),
                    'cancelled': bool(s.is_cancelled), 'sold_out': bool(s.is_sold_out), 'off_sale': bool(s.off_sale_at),
                    'invite': _up([invite] if invite else []), 'thread_url': thread.url if thread else None,
                    'me': {'status': r.status if r else None, 'share': share_prefs(user)['rsvp'] if user else 'ask',
                           'can_share': bool(members_synced(group_id) and (not user or can_share(user, group_id))),
                           'said': _up(rsvp_posts(user.id, s.id, group_id) if user else [])}})


@app.route('/api/internal/plans')
@require_internal
def internal_plans():
    """What you're going to, or might, in this club (and your own private plans), soonest first."""
    user, err = resolve_discord_user(request.args)
    if err:
        return err
    group_id = request.args.get('group_id', type=int)
    return jsonify([_screening_item(s, status) for s, status in upcoming_rsvps(user, [group_id] if group_id else [], personal=True)][:60])


def _to_do(posts):
    """Those posts' next steps, for the bot to take right away (its queue has them too)."""
    now = places.server_now()
    return [item for p in posts if p.status == 'pending' or p.dirty if (item := queue_item(p, now))]


@app.route('/api/internal/rsvp', methods=['POST'])
@require_internal
def internal_rsvp():
    """Going, maybe or not_going, from Discord. `say`: tell the channel (`channel_id`; none: the club's). Can't
    go never says anything, and takes back a line that said they were. `posts`: what the bot does about it now."""
    data = request.json or {}
    user, err = resolve_discord_user(data)
    if err:
        return err

    group_id = _as_int(data.get('group_id'))
    _, err = require_role(user, group_id, 'member')
    if err:
        return err
    posts = rsvp_posts(user.id, _as_int(data.get('showtime_id')) or 0, group_id)
    showtime, err = apply_rsvp(user, data.get('showtime_id'), data.get('status'), group_id)
    if err:
        return err
    if data.get('say') and data.get('status') in ('going', 'maybe') and can_share(user, group_id) and members_synced(group_id):
        posts = [say_rsvp(user, showtime.id, group_id, data.get('channel_id'))]
        db.session.flush()
    result = for_discord(showtime.to_dict(user_id=user.id, group_id=group_id), group_id)
    result['attendance_prompt'] = data.get('status') == 'going' and notify.ask_once(user, 'attendance')
    result['posts'] = _to_do(posts)
    db.session.commit()
    return jsonify(result)


@app.route('/api/internal/rsvp/unsay', methods=['POST'])
@require_internal
def internal_rsvp_unsay():
    """Take down the line that says you're going. You still are."""
    data = request.json or {}
    user, err = resolve_discord_user(data)
    if err:
        return err
    group_id, showtime_id = _as_int(data.get('group_id')), _as_int(data.get('showtime_id')) or 0
    posts = rsvp_posts(user.id, showtime_id, group_id)
    unshare_rsvp(user.id, showtime_id, group_id)
    db.session.flush()
    out = _to_do(posts)
    db.session.commit()
    return jsonify({'posts': out})


@app.route('/api/internal/whos-in', methods=['POST'])
@require_internal
def internal_whos_in():
    """Ask who's in for a showing, in the channel it was asked in. `new` False: somebody has already, and `post` is it."""
    data = request.json or {}
    user, err = resolve_discord_user(data)
    if err:
        return err
    group_id = _as_int(data.get('group_id'))
    _, err = require_role(user, group_id, 'member')
    if err:
        return err
    s = db.session.get(Showtime, _as_int(data.get('showtime_id')) or 0)
    if not s or s.is_cancelled:
        return jsonify({'error': 'Showtime not found'}), 404
    if not can_share(user, group_id):
        return jsonify({'error': "Only members in the club's Discord server can ask there"}), 403
    post, new = ask_whos_in(user, s, group_id, places.server_now() + SAID_WAIT, data.get('note'), data.get('channel_id'))
    db.session.commit()
    return jsonify({'new': new, 'post': post_dict(post), 'posts': _to_do([post]) if new else []})
