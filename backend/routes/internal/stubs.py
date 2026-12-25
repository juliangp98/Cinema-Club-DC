"""Films watched, from the club's Discord channel (stubs.py): Filmlinkd's posts, what
people type and photograph themselves, the 🎟️ and 🏠 taps on them, and "Fix this film".
"""
import json
from contextlib import nullcontext

import club_news
import filmlinkd
import leaving
import photos
import places
import stat_news
import stubs
import typed
from app import Group, GroupMembership, StubPost, User, _as_int, app, db, discord_server, jsonify, on_discord, request, too_many
from refused import Refused
from routes.internal.common import club_only, club_people, request_group, require_internal, resolve_discord_user
from sharing import out_since


def _club(data):
    """The club connected to the server this came from. Raises Refused."""
    group = db.session.get(Group, request_group() or 0)
    server = discord_server(group.id) if group else None
    if not server or server.guild_id != str(data.get('guild_id') or ''):
        raise Refused("Do that in your club's server.", 403)
    return group


@app.route('/api/internal/stubs/post', methods=['POST'])
@require_internal
def internal_stub_post():
    """Filmlinkd posted in the club's channel: {message_id, embed}. {read: was it someone
    logging a film, facts: what to react with (None: nothing), reply: what to say under it (stat_news.reply), nearly always None}."""
    data = request.json or {}
    group = _club(data)
    read = filmlinkd.read(data.get('embed'), places.club_now(group).date())
    facts = stubs.from_post(group, str(data.get('message_id') or ''), read) if read else None
    reply = None
    if facts:
        stubs.fill_posters_soon()
        try:
            reply = stat_news.reply(group, data['message_id'])
        except Exception:                                   # the film counted: that's what this was for
            db.session.rollback()
            app.logger.exception('No reply to post %s', data['message_id'])
    return jsonify({'read': bool(read), 'facts': facts, 'reply': reply})


@app.route('/api/internal/stubs/message', methods=['POST'])
@require_internal
def internal_stub_message():
    """Someone wrote in the club's channel: {message_id, text, picture (its address at Discord),
    and who}. {facts: what to react with} when they say they've just watched a film, or it's a
    photo of their ticket, the marquee or the like; {say: 'unsure'} when it doesn't say which
    film (stubs.from_photo). Nobody is looked up or added before it's about a film. The AI is
    asked only about a title we can't place, and for photos, and not often."""
    data = request.json or {}
    group, mid = _club(data), str(data.get('message_id') or '')
    if not group.count_posts or StubPost.query.filter_by(message_id=mid).first():      # (heard already)
        return jsonify({'facts': None, 'say': None})
    by, found = str(data.get('discord_user_id') or ''), []

    def whose():
        if leaving.went(by) and not User.query.filter_by(discord_user_id=by).first():
            return None                                     # they deleted their account: writing here doesn't make them another
        user, err = resolve_discord_user(data)
        found.append(err)
        return user if not err and on_discord(user, group.id) and not club_people(group.id) else None
    now, day = places.club_now(group), 24 * 3600
    now = min(places.from_utc(stubs.posted_at(mid), places.club_city(group)), now)
    read = typed.read(str(data.get('text') or '')[:1000], group, now,
                      ask=lambda: not (too_many('typed film', by, typed.AI_A_DAY, day)
                                       or too_many('typed films', group.id, typed.AI_A_DAY_CLUB, day)))
    said, user = {}, whose() if read else None
    if user:
        said = {'facts': stubs.from_message(group, user, mid, read)}
    if data.get('picture') and (not said.get('facts') or said['facts']['ask'] or said['facts']['which']) \
            and not too_many('film photo', by, photos.A_DAY, day) and not too_many('film photos', group.id, photos.A_DAY_CLUB, day):
        db.session.commit()                                 # nothing's held open while the picture is read
        seen = photos.look(data['picture'])
        more = stubs.from_photo(group, mid, seen, by, whose) if seen else {}
        said = more if more.get('facts') or not said.get('facts') else said
    if any(found):
        return found[0] or found[-1]
    if said.get('facts'):
        stubs.fill_posters_soon()
    return jsonify({'facts': said.get('facts'), 'say': said.get('say')})


@app.route('/api/internal/stubs/name', methods=['POST'])
@require_internal
@club_only
def internal_stub_name():
    """What film a ticket was for, from whoever posted it: {message_id, title, theatre, seen_on}. {facts}."""
    data = request.json or {}
    group = _club(data)
    user, err = resolve_discord_user(data)
    if err:
        return err
    facts = stubs.named(group, user, data.get('discord_user_id'), data.get('message_id'), data)
    stubs.fill_posters_soon()
    return jsonify({'facts': facts})


@app.route('/api/internal/stubs/history', methods=['POST'])
@require_internal
def internal_stub_history():
    """Filmlinkd's older posts, a batch at a time: {channel_id, posts: [{message_id, embed}], upto}.
    {after: the message to read on from}. Nothing is ever reacted to or said about these."""
    data = request.json or {}
    posts = data.get('posts') if isinstance(data.get('posts'), list) else []
    club, channel = _club(data), str(data.get('channel_id') or '')[:30]
    with club_news.quietly() if posts else nullcontext():
        return jsonify({'after': stubs.look_back(club, channel, posts[:100], data.get('upto'))})


@app.route('/api/internal/stubs/older', methods=['POST'])
@require_internal
def internal_stubs_older():
    """What people posted themselves before the bot counted it: {channel_id, what: typed | photos,
    messages: [{message_id, text, picture, and who}], upto}. stubs.read_older. The bot passes on
    only people who are still in the server, and never reacts to or says anything about these.
    Someone new gets an account, as if they'd posted it today, but that's no news for the feed;
    someone who has one and isn't in the club may have left it, and an old message is no reason
    to be back in."""
    data = request.json or {}
    group, what = _club(data), data.get('what')
    if not group.count_posts or what not in stubs.OLDER:
        return jsonify({'before': None, 'more': False, 'looked': 0})
    messages = _messages(data)
    with club_news.quietly() if messages else nullcontext():
        return jsonify(stubs.read_older(group, str(data.get('channel_id') or '')[:30], what, messages, data.get('upto'), _whose_older(data, group)))


@app.route('/api/internal/stubs/missed', methods=['POST'])
@require_internal
def internal_stubs_missed():
    """What people posted while the bot, or this site, was off: {channel_id, messages: as for stubs/older but oldest first, upto}.
    {after, stop}: stubs.read_missed. As with older ones, nothing is reacted to or said."""
    data = request.json or {}
    group, messages = _club(data), _messages(data)
    with club_news.quietly() if messages else nullcontext():
        return jsonify(stubs.read_missed(group, str(data.get('channel_id') or '')[:30], messages, data.get('upto'), _whose_older(data, group)))


def _messages(data):
    return [m for m in data.get('messages') or [] if isinstance(m, dict)][:25]


def _whose_older(data, group):
    def whose(m):
        known = User.query.filter_by(discord_user_id=str(m.get('discord_user_id') or '')).first()
        left = leaving.went(m.get('discord_user_id'))
        if left and (not known or stubs.posted_at(m.get('message_id')) < left):
            return None                                     # from before they deleted their account
        if known and not GroupMembership.query.filter_by(user_id=known.id, group_id=group.id, status='active').first():
            return None
        user, err = resolve_discord_user({**m, 'group_id': group.id, 'guild_id': data.get('guild_id'), 'create': '1'})
        if not err and not known:
            GroupMembership.query.filter_by(user_id=user.id, group_id=group.id).update({'joined_at': None})
            db.session.commit()
        return user if not err and on_discord(user, group.id) else None
    return whose


@app.route('/api/internal/stubs/tap', methods=['POST'])
@require_internal
def internal_stub_tap():
    """{message_id, what: theatre | home | which | film, on}: a tap on any message in the channel.
    Most aren't about a film; those answer {} before anybody is looked up or added. `film`: 🤷 on
    their own ticket, so they can say what it was ({film: true})."""
    data = request.json or {}
    group = _club(data)
    if data.get('what') == 'film':
        post = StubPost.query.filter_by(message_id=str(data.get('message_id') or ''), group_id=group.id, stub_id=None).first()
        theirs = post and json.loads(post.read_json or '{}').get('by') == str(data.get('discord_user_id'))
        who = User.query.filter_by(discord_user_id=str(data.get('discord_user_id'))).first() if theirs else None
        name = None if out_since(who) else str(data.get('discord_name') or '')[:100]                    # (None: they keep it out of the channel)
        return jsonify({'film': True, 'name': name} if theirs and data.get('on') and group.count_posts else {})
    if not StubPost.query.filter(StubPost.message_id == str(data.get('message_id') or ''), StubPost.stub_id.isnot(None)).first():
        return jsonify({})
    user, err = resolve_discord_user(data)
    if err:
        return err
    if not on_discord(user, group.id) or club_people(group.id):
        return jsonify({})
    done = stubs.tap(group, user, data.get('message_id'), data.get('what'), bool(data.get('on')))
    return jsonify({**done, 'name': None if out_since(user) else user.name} if done else {})


@app.route('/api/internal/stubs/fix', methods=['GET', 'POST'])
@require_internal
@club_only
def internal_stub_fix():
    """"Fix this film" on a post, by the person it's about, or one of their own stubs in /profile
    (`stub_id`): the form, or their word on it (stubs.fix; `title`: it was another film). Both answer
    {form, facts, message_id: the club's post about it, if there is one}."""
    data = request.args if request.method == 'GET' else request.json or {}
    group = db.session.get(Group, request_group() or 0) if data.get('stub_id') else _club(data)
    user, err = resolve_discord_user(data)
    if err:
        return err
    if data.get('stub_id'):
        s = stubs.mine(user, _as_int(data['stub_id']))
        post = StubPost.query.filter_by(stub_id=s.id, group_id=group.id).first()
    else:
        post, s = stubs.post_of(group, data.get('message_id'))
    if s.user_id != user.id:
        raise Refused(f"That's {s_name(s)}'s film. If you were there too, tap 🎟️ on it.", 403)
    if request.method == 'POST' and data.get('title'):
        s = stubs.renamed(user, s, data['title'])
        stubs.fill_posters_soon()
    elif request.method == 'POST':
        stubs.fix(user, s, data)
    return jsonify({'form': stubs.form(user, s), 'facts': None if s.undone_at else stubs.facts(s, group),
                    'message_id': post.message_id if post else None})


def s_name(s):
    from app import User
    return db.session.get(User, s.user_id).name


@app.route('/api/internal/stubs/gone', methods=['POST'])
@require_internal
def internal_stub_gone():
    """{message_ids}: deleted in the channel."""
    ids = (request.json or {}).get('message_ids')
    if not isinstance(ids, list):
        return jsonify({'gone': 0})
    return jsonify({'gone': stubs.messages_gone(ids)})
