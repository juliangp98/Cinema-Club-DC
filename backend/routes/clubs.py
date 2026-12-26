"""Clubs: creating, joining, members and roles, settings, site admin.

Routes (and their own helpers) moved out of app.py in R9b; shared helpers
and the models are imported from app."""
import re
import secrets
from html import escape as esc

import app as core
import invites
import joining
import member_edits
from app import (FRONTEND_URL, Group, GroupMembership, REFUSED, REMOVED, RSVP, SITE_NAME,
    ShowtimeThread, Theatre, _active_membership, _as_int, _screening_item, _upload, app, current_user, datetime,
    db, email_button, email_page, email_small, guest_blocked, jsonify, request, require_auth, require_role, role_at_least,
    rsvp_changed, timezone, upcoming_rsvps)
from routes import auth


def email_invite(to_email, group_name, invite_url):
    """False if it couldn't be sent."""
    return core.send_email(to_email, f"You're invited to {group_name} on {SITE_NAME}", email_page(
        f"""<p>You've been invited to join <strong>{esc(group_name)}</strong> on {esc(SITE_NAME)}. You're only in
        if you say yes.</p>
        {email_button(invite_url, 'See the invite')}
        {email_small(f"Or copy this link: {invite_url}<br>Don't know this club? Ignore this email.")}"""))


def email_join_request(admin_email, requester_name, group_name, how, path):
    """`how`: how they came to ask, in words. `path`: where the request is, with its answers."""
    core.send_email(admin_email, f"{requester_name} wants to join {group_name}", email_page(
        f"""<p><strong>{esc(requester_name)}</strong> wants to join <strong>{esc(group_name)}</strong>. {esc(how)}.</p>
        <p>Let them in, say no, or ignore it: whoever answers first settles it.</p>
        {email_button(FRONTEND_URL + path, 'Answer it')}"""))


def email_approved(to_email, group_name):
    core.send_email(to_email, f"Welcome to {group_name}!", email_page(
        f"""<p>Your request to join <strong>{esc(group_name)}</strong> has been approved.</p>
        {email_button(FRONTEND_URL, f'Open {esc(SITE_NAME)}')}"""))


def slugify(text):
    slug = re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')
    return slug[:50].rstrip('-')


TAKEN_ADDRESSES = {'discover', 'by-id'}          # /api/groups/… of our own
CLUB_DELETES_PER_DAY = 3


def _membership(user, group):
    """Their membership as they know it: one that's ended is none."""
    m = GroupMembership.query.filter_by(user_id=user.id, group_id=group.id).first()
    return None if m and m.status in (REMOVED, REFUSED) else m


def _visible_club(user, group):
    """(their membership, error): an invite-only club shows itself to the people in it, and to
    those it invited. Somebody who asked with a member's link has seen its name and picture, and
    that's all there is for them until somebody says yes."""
    m = _membership(user, group) if group else None
    if not group or group.lobby or not (group.is_public or m and m.status != 'pending'):      # (a lobby isn't a club: routes/friends.py)
        return None, (jsonify({'error': 'Group not found'}), 404)
    return m, None


def _club(slug):
    """The club at this address; None if there isn't one, or if it's an invite-only
    club the person asking isn't in (they get the same "not found")."""
    group = Group.query.filter_by(slug=slug).first()
    return None if _visible_club(current_user(), group)[1] else group


# ─── Routes: Admin ────────────────────────────────────────────────────────────

@app.route('/api/admin/invite', methods=['POST'])
@require_auth
def create_invite():
    data = request.json or {}
    email = (data.get('email') or '').strip().lower()
    group_id = _as_int(data.get('group_id'))

    if not email:
        return jsonify({'error': 'Email required'}), 400

    # Only a group's admins may invite to it — otherwise anyone could add
    # themselves (or others) straight into any group, skipping approval.
    group = db.session.get(Group, group_id) if group_id else None
    if not group:
        return jsonify({'error': 'Group not found'}), 404
    membership = _active_membership(current_user(), group.id)
    if not membership or membership.role != 'admin':
        return jsonify({'error': 'Admin access required'}), 403
    if not auth.EMAIL_RE.match(email):
        return jsonify({'error': 'Enter a valid email address'}), 400
    done, err = invites.send(group, current_user(), email, auth._client_ip())
    return (jsonify({'error': err[0]}), err[1]) if err else jsonify(done)


@app.route('/api/me/invites')
@require_auth
def my_invites():
    """The clubs that invited you and are waiting for an answer (the Clubs page)."""
    return jsonify(invites.waiting(current_user()))


@app.route('/api/groups/<slug>/invite', methods=['POST'])
@require_auth
def answer_invite(slug):
    """{accept: true | false}: join a club that invited you, or say no."""
    group = _club(slug)
    status = invites.answer(current_user(), group, (request.json or {}).get('accept') is True) if group else None
    if not status:
        return jsonify({'error': 'That invite is gone. Ask the club for a new one.'}), 404
    return jsonify({'status': status, 'group_id': group.id})


# ─── Routes: Groups ──────────────────────────────────────────────────────────

@app.route('/api/groups', methods=['GET'])
@require_auth
def list_groups():
    user = current_user()
    memberships = GroupMembership.query.filter_by(user_id=user.id, status='active').all()
    groups = []
    for m in memberships:
        g = m.group.to_dict()
        g['role'] = m.role
        groups.append(g)
    return jsonify(groups)


@app.route('/api/groups', methods=['POST'])
@require_auth
def create_group():
    user = current_user()
    blocked = guest_blocked(user)
    if blocked:
        return blocked
    data = request.json or {}
    name = str(data.get('name') or '').strip()[:100]
    if not name:
        return jsonify({'error': 'Group name required'}), 400

    slug = slugify(name)
    if slug in TAKEN_ADDRESSES:
        slug += '-club'
    if slug and Group.query.filter_by(slug=slug).first():
        return jsonify({'error': 'A group with this name already exists'}), 409

    # Its home city (yours unless it says), and its theatres — any city's;
    # none picked: every theatre in its city.
    import places
    city = places.viewer_city(user, None, data.get('city'))
    valid_slugs = {t.slug for t in places.theatres_in()}
    requested_theatres = [s for s in data.get('theatres') or [] if s in valid_slugs]
    theatres_str = ','.join(requested_theatres or sorted(places.theatre_slugs(city)))

    group = Group(
        name=name,
        slug=slug or f'new-{secrets.token_hex(8)}',
        description=str(data.get('description') or '').strip()[:500],
        created_by=user.id,
        is_public=data.get('is_public') is not False,
        theatres=theatres_str,
        city=city,
    )
    db.session.add(group)
    db.session.flush()
    if not slug:                                  # a name with no letters or digits an address can use
        plain = f'club-{group.id}'
        group.slug = group.slug if Group.query.filter_by(slug=plain).first() else plain

    membership = GroupMembership(user_id=user.id, group_id=group.id, role='admin', status='active')
    db.session.add(membership)
    db.session.commit()

    return jsonify(group.to_dict()), 201


@app.route('/api/groups/discover')
@require_auth
def discover_groups():
    q = request.args.get('q', '').strip()
    page = request.args.get('page', 1, type=int)
    per_page = min(request.args.get('per_page', 10, type=int), 50)

    import places
    user = current_user()
    query = Group.query.filter_by(is_public=True)
    if q:
        query = query.filter(Group.name.ilike(f'%{q}%'))

    city = places.viewer_city(user, None, request.args.get('city'))      # your city's clubs first
    pagination = query.order_by(db.case((Group.city == city, 0), else_=1), Group.city, Group.id.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )

    mine = {m.group_id: m for m in GroupMembership.query.filter_by(user_id=user.id)}
    status = lambda m: m and ('refused' if joining.again_on(m) else None if m.status in (REMOVED, REFUSED) else m.status)

    result = []
    for g in pagination.items:
        d = g.to_dict()
        d['membership_status'] = status(mine.get(g.id))
        result.append(d)

    return jsonify({
        'groups': result,
        'total': pagination.total,
        'page': pagination.page,
        'per_page': pagination.per_page,
        'pages': pagination.pages,
    })


@app.route('/api/groups/by-id/<int:group_id>', methods=['GET'])
@require_auth
def get_group_by_id(group_id):
    group = db.session.get(Group, group_id)
    membership, err = _visible_club(current_user(), group)
    if err:
        return err
    d = group.to_dict()
    if membership:
        d['role'] = membership.role
    return jsonify(d)


@app.route('/api/groups/<slug>', methods=['GET'])
@require_auth
def get_group(slug):
    group = Group.query.filter_by(slug=slug).first()
    membership, err = _visible_club(current_user(), group)
    if err:
        return err
    # Someone who asked to join (or is invited) sees the group, not its member list.
    d = group.to_dict(include_members=bool(membership and membership.status == 'active'),
                      with_email=role_at_least(membership, 'admin'))
    if membership:
        d['role'] = membership.role
        d['membership_status'] = membership.status
    return jsonify(d)


# What organizers may change in a club's settings (R15): its theatres, its
# games and what the bot posts in Discord. The rest — name, picture,
# details — is admins'.
def organizer_fields():
    import game_posts
    return {'theatres', 'puzzle_enabled', 'rotation', 'trivia_enabled', 'trivia_anytime', 'trivia_source', 'quizzes', 'emoji_approval', 'bingo_enabled', 'bingo_home',
            'notes_enabled', 'digest_enabled', 'announce_theatres', 'tonight_post', 'milestones_post', 'stats_post', 'recap_post', 'quote_replies', 'bot_chat', 'show',
            'challenges_enabled', 'challenge_max_stake', 'challenge_backing',
            *game_posts.SETTINGS.values()}


@app.route('/api/groups/<slug>', methods=['PUT'])
@require_auth
def update_group(slug):
    group = _club(slug)
    if not group:
        return jsonify({'error': 'Group not found'}), 404

    data = request.json or {}
    membership, err = require_role(current_user(), group.id, 'organizer')
    if err:
        return err
    if not role_at_least(membership, 'admin') and set(data) - organizer_fields():
        return jsonify({'error': "Only admins can change the club's name, picture and details.", 'code': 'role'}), 403

    name = (data.get('name') or '').strip()
    if name:
        group.name = name[:100]

    if 'description' in data:
        desc = (data.get('description') or '').strip()
        group.description = desc[:500]
    if isinstance(data.get('is_public'), bool):             # listed on Clubs, open to join requests (admins)
        group.is_public = data['is_public']
    if isinstance(data.get('member_links'), bool):          # each member's invite link (admins; joining.py)
        group.member_links = data['member_links']
    if isinstance(data.get('guest_links'), bool):           # taking part in a poll or a challenge by its link, with just a name (links.py)
        group.guest_links = data['guest_links']

    import cities
    if data.get('city') is not None:                          # its home city (admins): its clock, its theatres
        city = cities.clean(data.get('city'))
        if not city:
            return jsonify({'error': 'Pick one of the cities.'}), 400
        group.city = city
    if 'theatres' in data:
        valid_slugs = {t.slug for t in Theatre.query.all()}
        theatres_list = data.get('theatres', [])
        group.theatres = ','.join(s for s in theatres_list if s in valid_slugs)
    import bot_posts
    import bot_talk
    bot_posts.choose(group, data)                             # what the bot posts by itself
    if isinstance(data.get('bot_chat'), str):                 # its AI's answers: off for a while, off, or on
        bot_talk.choose(group, data['bot_chat'])
    if isinstance(data.get('announce_theatres'), list):       # 7g: which theatres' new showtimes post in #movies
        bot_posts.announce(group, data['announce_theatres'])

    # Picture (R6b): an emoji replaces a photo; "photo": null removes it.
    import media
    if 'emoji' in data:
        emoji = media.clean_emoji(data.get('emoji'))
        if data.get('emoji') and not emoji:
            return jsonify({'error': 'Pick an emoji.'}), 400
        group.emoji = emoji
        if emoji:
            media.delete(app.instance_path, group.photo_url)
            group.photo_url = None
    if 'photo' in data and data['photo'] is None:
        media.delete(app.instance_path, group.photo_url)
        group.photo_url = None
    if 'short_name' in data:
        group.short_name = re.sub(r'\s+', ' ', (data.get('short_name') or '')).strip()[:12] or None
    import game_switches                                      # which games are on: the quiz games are a dict of their own
    game_switches.choose(group, {**{k: data.get(k) for k in game_switches.COLUMNS},
                                 **(data['quizzes'] if isinstance(data.get('quizzes'), dict) else {})})
    if isinstance(data.get('rotation'), dict):                # what comes up each day: {puzzles, kinds, shuffled}
        import rotation
        if err := rotation.choose(group, data['rotation']):
            return jsonify({'error': err}), 400
    if isinstance(data.get('bingo_home'), bool):              # diaries fill film squares (R15), off by default
        group.bingo_home = data['bingo_home']
    import film_pool
    if data.get('trivia_source') in film_pool.SOURCES:        # where trivia's films come from (R15)
        group.trivia_source = data['trivia_source']
    if isinstance(data.get('emoji_approval'), bool):          # Emoji plot: only the puzzles they've said yes to
        group.emoji_approval = data['emoji_approval']
    if isinstance(data.get('notes_enabled'), bool):           # screening notes (R10f), off by default
        group.notes_enabled = data['notes_enabled']
    if isinstance(data.get('count_posts'), bool):             # films typed about and photographed in its channel: an admin's choice, since photos go to the AI
        group.count_posts = data['count_posts']
    if 'show' in data:                                        # where the bot's answers start: {kind: me | channel}
        import showing
        err = showing.choose(group, data['show'])
        if err:
            return jsonify({'error': err}), 400
    if isinstance(data.get('challenge_backing'), bool):
        group.challenge_backing = data['challenge_backing']
    if 'challenge_max_stake' in data:
        stake = _as_int(data.get('challenge_max_stake'))
        if stake is None or not 0 <= stake <= 50:
            return jsonify({'error': 'The most a player can stake is 0 to 50 kernels.'}), 400
        group.challenge_max_stake = stake

    db.session.commit()
    return jsonify(group.to_dict())


# ─── Game posts waiting for an OK, and skipped ones (R14/R15, game_posts.py) ───

@app.route('/api/groups/<slug>/game-posts')
@require_auth
def club_game_posts(slug):
    import game_posts
    group = _club(slug)
    if not group:
        return jsonify({'error': 'Group not found'}), 404
    _, err = require_role(current_user(), group.id, 'organizer')
    if err:
        return err
    import emoji_plots
    check = emoji_plots.to_check(group)
    return jsonify({'waiting': game_posts.waiting(group), 'skipped': game_posts.skipped(group), 'puzzles': len(check['waiting']) + check['more']})


@app.route('/api/groups/<slug>/game-posts/<int:post_id>', methods=['POST'])
@require_auth
def decide_game_post(slug, post_id):
    """{action: post | skip | another | reshuffle}"""
    import game_posts
    from app import GamePost
    group = _club(slug)
    post = db.session.get(GamePost, post_id)
    if not group or not post or post.group_id != group.id:
        return jsonify({'error': 'Not found'}), 404
    view, err = game_posts.decide(post, current_user(), (request.json or {}).get('action'))
    if view is None:
        return jsonify({'error': err}), 403
    if err:
        return jsonify({**view, 'error': err}), 400
    return jsonify(view)


@app.route('/api/groups/<slug>/emoji-plots', methods=['GET', 'POST'])
@require_auth
def club_emoji_plots(slug):
    """The Emoji plot puzzles waiting for this club's yes, and the members' in the game (emoji_plots.to_check). POST {ids, ok}: yes or no to some."""
    import emoji_plots
    group, err = _club_for(slug, 'organizer')
    if err:
        return err
    return jsonify(emoji_plots.answer(group, current_user(), request.json or {}) if request.method == 'POST' else emoji_plots.to_check(group))


# ─── The club's Discord server ────────────────────────────────────────────────
# Admins connect one (the bot's invite, a one-time code, /setup in the
# channel) or disconnect it; organizers see where things stand.

def _club_for(slug, role):
    group = _club(slug)
    if not group:
        return None, (jsonify({'error': 'Group not found'}), 404)
    _, err = require_role(current_user(), group.id, role)
    return (None, err) if err else (group, None)


@app.route('/api/groups/<slug>/discord')
@require_auth
def club_discord(slug):
    """{connected, home, invite_url, server?: {name, channel, missing, members, linked}}."""
    import discord_servers
    group, err = _club_for(slug, 'organizer')
    if err:
        return err
    return jsonify(discord_servers.status(group))


@app.route('/api/groups/<slug>/bot-posts')
@require_auth
def club_bot_posts(slug):
    """What the bot posts by itself, for that page of Club settings (bot_posts.page). They're changed with the rest: PUT the club."""
    import bot_posts
    group, err = _club_for(slug, 'organizer')
    return err or jsonify(bot_posts.page(group, current_user()))


@app.route('/api/groups/<slug>/rotation')
@require_auth
def club_rotation(slug):
    """What comes up each day, for Club settings → Games (rotation.choices). Changed with the rest: PUT the club."""
    import rotation
    group, err = _club_for(slug, 'organizer')
    return err or jsonify(rotation.choices(group))


@app.route('/api/groups/<slug>/discord/code', methods=['POST'])
@require_auth
def club_discord_code(slug):
    """A fresh one-time code to run as /setup code:… in the server (admins; 30 minutes)."""
    import discord_servers
    group, err = _club_for(slug, 'admin')
    if err:
        return err
    code = discord_servers.new_code(group, current_user())
    return jsonify({'code': code, 'minutes': int(discord_servers.CODE_TTL.total_seconds() // 60)})


@app.route('/api/groups/<slug>/discord', methods=['DELETE'])
@require_auth
def club_discord_disconnect(slug):
    """Disconnect the club's server (the bot stays there, unconnected; settings are kept)."""
    import discord_servers
    group, err = _club_for(slug, 'admin')
    if err:
        return err
    discord_servers.disconnect(group.id)
    return jsonify(discord_servers.status(group))


@app.route('/api/groups/<slug>/picture', methods=['POST'])
@require_auth
def upload_group_picture(slug):
    """An admin uploads the club's photo (multipart 'file'); it replaces any emoji."""
    import media
    group = _club(slug)
    if not group:
        return jsonify({'error': 'Group not found'}), 404
    _, err = require_role(current_user(), group.id, 'admin')
    if err:
        return err
    url, err = _upload('club')
    if err:
        return err
    media.delete(app.instance_path, group.photo_url)
    group.photo_url, group.emoji = url, None
    db.session.commit()
    return jsonify(group.to_dict())


@app.route('/api/groups/<slug>', methods=['DELETE'])
@require_auth
def delete_group(slug):
    """Everything the club has goes with it (references.py), after a copy of the
    database is kept."""
    import backup
    import references
    group = _club(slug)
    if not group:
        return jsonify({'error': 'Group not found'}), 404

    user = current_user()
    admin_membership = GroupMembership.query.filter_by(
        user_id=user.id, group_id=group.id, role='admin', status='active'
    ).first()
    if not admin_membership:
        return jsonify({'error': 'Admin access required'}), 403

    if group.id == core.HOME_GROUP_ID:
        return jsonify({'error': "This is the site's home club, so it stays."}), 400
    if core.too_many('delete a club', user.id, CLUB_DELETES_PER_DAY, 86400):      # each one keeps a copy of the whole site
        return jsonify({'error': "That's enough clubs deleted for today. Try again tomorrow."}), 429
    if backup.folder() and not backup.save('before-delete'):
        return jsonify({'error': "Couldn't back up the site first, so nothing was deleted. Try again in a minute."}), 503

    references.delete_club(group)
    db.session.commit()

    return jsonify({'message': 'Group deleted'})


@app.route('/api/groups/<slug>/join', methods=['POST'])
@require_auth
def join_group(slug):
    user = current_user()
    blocked = guest_blocked(user)
    if blocked:
        return blocked
    group = _club(slug)
    if not group:
        return jsonify({'error': 'Group not found'}), 404

    before = _membership(user, group)
    if before and before.status in ('active', 'pending'):
        return jsonify({'error': 'Already a member or request pending', 'status': before.status}), 409
    m = joining.ask(user, group)
    if m.status == 'active':                                 # the club asked first: that's both sides
        return jsonify({'message': "You're in", 'status': 'active'}), 200
    return jsonify({'message': 'Join request sent', 'status': 'pending'}), 202


# ─── Asking to join with a member's link, and answering (joining.py) ──────────

@app.route('/api/join/<token>')
def look_at_link(token):
    """What a member's invite link opens: the club's name and picture, and who sent it. Anyone can look."""
    return jsonify(joining.look(token, current_user()))


@app.route('/api/join/<token>', methods=['POST'])
@require_auth
def ask_with_link(token):
    user = current_user()
    blocked = guest_blocked(user)
    if blocked:
        return blocked
    joining.ask_with(token, user)
    return jsonify(joining.look(token, user))


@app.route('/api/me/asks')
@require_auth
def my_asks():
    """The clubs you've asked to join, and the ones that said no lately (the Clubs page)."""
    return jsonify(joining.asked_by(current_user()))


@app.route('/api/me/asks/<int:ask_id>', methods=['DELETE'])
@require_auth
def take_back_ask(ask_id):
    """Take back a request to join, whatever kind of club it's to."""
    joining.take_back(current_user(), ask_id)
    return jsonify({'ok': True})


@app.route('/api/groups/<slug>/link', methods=['GET', 'POST'])
@require_auth
def my_link(slug):
    """Invite someone: your own link, and who's used it. POST: a new one (the old one stops)."""
    group = _club(slug)
    if not group:
        return jsonify({'error': 'Group not found'}), 404
    membership, err = require_role(current_user(), group.id, 'member')
    return err or jsonify(joining.mine(group, membership, new=request.method == 'POST'))


@app.route('/api/groups/<slug>/requests')
@require_auth
def join_requests(slug):
    """{waiting, ignored}: who's asking to join, for its organizers and admins."""
    group, membership, err = _runs(slug)
    return err or jsonify(joining.requests(group, membership))


@app.route('/api/groups/<slug>/requests/<int:request_id>', methods=['POST'])
@require_auth
def answer_request(slug, request_id):
    """{say: in | no | ignore}. Answers with what's said about it, and who's still asking."""
    group, membership, err = _runs(slug)
    if err:
        return err
    done = joining.answer(group, membership, request_id, (request.json or {}).get('say'))
    return jsonify({**done, **joining.requests(group, membership)})


def _runs(slug):
    """(the club, the membership of whoever's asking, error) for what its organizers and admins do."""
    group = _club(slug)
    if not group:
        return None, None, (jsonify({'error': 'Group not found'}), 404)
    return group, *require_role(current_user(), group.id, 'organizer')


@app.route('/api/groups/<slug>/members')
@require_auth
def group_members(slug):
    user = current_user()
    group = _club(slug)
    if not group:
        return jsonify({'error': 'Group not found'}), 404

    membership = _active_membership(user, group.id)
    if not membership:
        return jsonify({'error': 'Not a member'}), 403

    result = []
    for m in GroupMembership.query.filter(GroupMembership.group_id == group.id, GroupMembership.status != REFUSED):
        # Join requests: whoever answers them. Invites, and people who left or were removed: admins.
        if m.user.gone_at:                                # kept for `removed_discord_id` alone (leaving.py)
            continue
        if m.status != 'active' and not role_at_least(membership, 'organizer' if m.status == 'pending' else 'admin'):
            continue
        result.append(m.to_dict(with_email=membership.role == 'admin'))   # emails: admins only

    return jsonify(result)


@app.route('/api/groups/<slug>/members/<int:uid>/approve', methods=['POST'])
@require_auth
def approve_member(slug, uid):
    """Say yes to someone who asked to join. An admin can also let back someone an
    admin removed, whether or not they've asked (in an invite-only club they can't)."""
    user = current_user()
    group = _club(slug)
    if not group:
        return jsonify({'error': 'Group not found'}), 404

    membership, err = require_role(user, group.id, 'organizer')       # organizers answer join requests too (R15)
    if err:
        return err

    target = GroupMembership.query.filter(GroupMembership.user_id == uid, GroupMembership.group_id == group.id,
                                          GroupMembership.status.in_(('pending', REMOVED))).first()
    if not target or target.user.gone_at:
        return jsonify({'error': 'No pending request found'}), 404
    if target.status == 'pending':
        joining.answer(group, membership, target.id, 'in')
        return jsonify({'message': 'Member approved'})
    if not role_at_least(membership, 'admin'):
        return jsonify({'error': 'An admin removed them before, so an admin has to let them back in.' if target.removed_at
                        else "They left and haven't asked to come back, so only an admin can let them in.", 'code': 'role'}), 403
    target.status = 'active'
    db.session.commit()
    return jsonify({'message': 'Member approved'})


@app.route('/api/groups/<slug>/members/<int:uid>/deny', methods=['POST'])
@require_auth
def deny_member(slug, uid):
    user = current_user()
    group = _club(slug)
    if not group:
        return jsonify({'error': 'Group not found'}), 404

    membership, err = require_role(user, group.id, 'organizer')       # organizers answer join requests too (R15)
    if err:
        return err

    target = GroupMembership.query.filter_by(user_id=uid, group_id=group.id, status='pending').first()
    if not target:
        return jsonify({'error': 'No pending request found'}), 404
    joining.answer(group, membership, target.id, 'no')
    return jsonify({'message': 'Request denied'})


@app.route('/api/groups/<slug>/members/<int:uid>', methods=['DELETE'])
@require_auth
def remove_member(slug, uid):
    user = current_user()
    group = _club(slug)
    if not group:
        return jsonify({'error': 'Group not found'}), 404

    # User can remove themselves, or admin can remove others
    if uid == user.id:
        target = _membership(user, group)
    else:
        admin_membership = GroupMembership.query.filter_by(
            user_id=user.id, group_id=group.id, role='admin', status='active'
        ).first()
        if not admin_membership:
            return jsonify({'error': 'Admin access required'}), 403
        target = GroupMembership.query.filter(GroupMembership.user_id == uid, GroupMembership.group_id == group.id,
                                              GroupMembership.status.in_(('active', 'pending'))).first()   # invites: withdraw_invite

    target = joining.hold(target) if target else None        # (somebody may be answering them this very moment)
    if not target or target.status not in ('active', 'pending', 'invited'):
        db.session.rollback()
        return jsonify({'error': 'Member not found'}), 404
    if _is_last_admin(target):
        return jsonify({'error': "The club's only admin can't leave. Make someone else an admin first.", 'code': 'last_admin'}), 400

    if target.status == 'active':
        joining.leave(target, taken_out=uid != user.id)
    else:
        target.end()
        db.session.commit()
    return jsonify({'message': 'Member removed'})


@app.route('/api/groups/<slug>/invites/<int:invite_id>', methods=['DELETE'])
@require_auth
def withdraw_invite(slug, invite_id):
    """An admin takes back an invite nobody answered (the membership's own id:
    whose account it is isn't theirs to know yet)."""
    group = _club(slug)
    if not group:
        return jsonify({'error': 'Group not found'}), 404
    _, err = require_role(current_user(), group.id, 'admin')
    if err:
        return err
    m = GroupMembership.query.filter_by(id=invite_id, group_id=group.id, status='invited').first()
    if not m:
        return jsonify({'error': 'That invite was already answered.'}), 404
    m.end()
    db.session.commit()
    return jsonify({'ok': True})


def _is_last_admin(m):
    return (m.role == 'admin' and m.status == 'active'
            and GroupMembership.query.filter_by(group_id=m.group_id, role='admin', status='active').count() <= 1)


@app.route('/api/groups/<int:group_id>/personal-plans')
@require_auth
def personal_plans(group_id):
    """Your upcoming personal plans (made as a guest or without a club) that
    you could share with this club — asked once when you're in it (R5c)."""
    user = current_user()
    _, err = require_role(user, group_id, 'member')
    if err:
        return err
    return jsonify({'items': [_screening_item(s, st) for s, st in upcoming_rsvps(user, [], personal=True)]})


@app.route('/api/groups/<int:group_id>/personal-plans', methods=['POST'])
@require_auth
def bring_plans(group_id):
    """Share the chosen personal plans with the club: each moves into it (one
    RSVP, now visible to the club). {showtime_ids: [...]}"""
    user = current_user()
    _, err = require_role(user, group_id, 'member')
    if err:
        return err
    ids = {_as_int(x) for x in (request.json or {}).get('showtime_ids', []) if _as_int(x)}
    moved = 0
    for r in RSVP.query.filter(RSVP.user_id == user.id, RSVP.group_id.is_(None), RSVP.showtime_id.in_(ids)).all():
        if RSVP.query.filter_by(user_id=user.id, showtime_id=r.showtime_id, group_id=group_id).first():
            db.session.delete(r)          # already planned with the club: the club's RSVP stands
        else:
            r.group_id = group_id
            r.updated_at = datetime.now(timezone.utc)
            thread = ShowtimeThread.query.filter_by(showtime_id=r.showtime_id, group_id=group_id).first()
            if thread:
                thread.card_dirty = True
            rsvp_changed(user.id, r.showtime_id, group_id, r.status)
            moved += 1
    db.session.commit()
    return jsonify({'moved': moved})


def _editing(slug):
    """(the admin asking, the club, error) for what only a club's admin may do to a member."""
    group = _club(slug)
    if not group:
        return None, None, (jsonify({'error': 'Group not found'}), 404)
    user = current_user()
    _, err = require_role(user, group.id, 'admin')
    return user, group, err


@app.route('/api/groups/<slug>/members/<int:uid>/edit', methods=['GET', 'POST'])
@require_auth
def edit_member(slug, uid):
    """Members → Edit: what a club admin can change for a member, and what's been
    changed (member_edits.py). POST {do, …} makes one change; both answer with the
    member as they are now. Discord's Edit member does the same."""
    admin, group, err = _editing(slug)
    if err:
        return err
    if request.method == 'POST':
        member_edits.apply(admin, group, uid, request.json or {}, 'site')
    return jsonify(member_edits.view(group, *member_edits.member_of(group, uid), admin))


@app.route('/api/groups/<slug>/screenings')
@require_auth
def past_screenings(slug):
    """?q=: past screenings at the club's theatres, to add one to a member's history."""
    _, group, err = _editing(slug)
    return err or jsonify(member_edits.screenings(group, request.args.get('q')))


@app.route('/api/groups/<slug>/letterboxd-names')
@require_auth
def unknown_letterboxds(slug):
    """The Letterboxds Filmlinkd posts about in the club's channel that no member has
    connected, so an admin can say whose they are (their films don't count until then)."""
    import stubs
    _, group, err = _editing(slug)
    return err or jsonify(stubs.strangers(group))


@app.route('/api/groups/<slug>/members/<int:uid>/role', methods=['PUT'])
@require_auth
def set_member_role(slug, uid):
    """Admins grant or revoke roles; a club always keeps at least one admin."""
    admin, group, err = _editing(slug)
    if err:
        return err
    role = (request.json or {}).get('role')
    if member_edits.member_of(group, uid)[1].role != role:
        member_edits.apply(admin, group, uid, {'do': 'role', 'role': role}, 'site')
    return jsonify(member_edits.member_of(group, uid)[1].to_dict(with_email=True))       # admins only
