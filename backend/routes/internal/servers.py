"""The bot's servers: which club each connected server belongs to (the bot's
map), /setup, the bot joining or leaving a server, what it reports about
each, the clubs a member can pick from in DMs (discord_servers.py), where
answers start (showing.py), what it posts by itself (bot_posts.py), which games are
on (game_switches.py), and how often each command is used."""
from datetime import timedelta

from app import BotSetting, CommandUse, DiscordServer, GroupMembership, User, app, db, discord_group, jsonify, request, Group
from routes.internal.common import club_admin, club_only, club_people, is_read_only, organizes, require_internal, runs_club, resolve_discord_user
import bot_posts
import bot_talk
import discord_servers
import emoji_plots
import game_switches
import places
import rotation
import should_count
import showing
from sharing import out_since


@app.route('/api/internal/servers')
@require_internal
def internal_servers():
    """[{guild_id, group_id, channel_id, home}] — every connected server."""
    return jsonify(discord_servers.servers())


@app.route('/api/internal/servers/hello', methods=['POST'])
@require_internal
def internal_servers_hello():
    """The bot started: {application_id, home: {guild_id, channel_id, name,
    channel_name}} — remember its id (for the invite link) and register its
    own server as the home club's."""
    data = request.json or {}
    app_id = str(data.get('application_id') or '')
    if app_id.isdigit():
        row = db.session.get(BotSetting, 'discord_application_id') or BotSetting(key='discord_application_id')
        row.value = app_id
        db.session.add(row)
        db.session.commit()
    home = data.get('home') or {}
    if str(home.get('guild_id') or '').isdigit():
        discord_servers.adopt_home(home['guild_id'], home.get('channel_id'), home.get('name'), home.get('channel_name'))
    return jsonify(discord_servers.servers())


@app.route('/api/internal/servers/setup', methods=['POST'])
@require_internal
def internal_servers_setup():
    """/setup: {guild_id, guild_name, channel_id, channel_name, can_manage,
    code?} — connect the server with a code, or (no code, already connected)
    move it to this channel. {server: {group_id, group_name, …}} or {error}."""
    d = request.json or {}
    if not str(d.get('guild_id') or '').isdigit() or not str(d.get('channel_id') or '').isdigit():
        return jsonify({'error': 'Run /setup in a channel of the server.'}), 400
    can = bool(d.get('can_manage'))
    if d.get('code'):
        server, err = discord_servers.connect(d['code'], d['guild_id'], d.get('guild_name'), d['channel_id'],
                                              d.get('channel_name'), can)
    else:
        server, err = discord_servers.move_channel(d['guild_id'], d['channel_id'], d.get('channel_name'), can)
    if err:
        return jsonify({'error': err}), 400
    group = db.session.get(Group, server.group_id)
    return jsonify({'server': {'guild_id': server.guild_id, 'group_id': group.id, 'group_name': group.name,
                               'group_slug': group.slug, 'channel_id': server.channel_id}})


@app.route('/api/internal/servers/<guild_id>')
@require_internal
def internal_server(guild_id):
    """One server, for /setup's screen: {club: its club's name (None: not connected), channel_id, home}."""
    server = db.session.get(DiscordServer, guild_id)
    group = db.session.get(Group, server.group_id) if server and server.group_id else None
    return jsonify({'club': group.name if group else None, 'channel_id': server.channel_id if group else None,
                    'home': bool(server and server.home)})


@app.route('/api/internal/servers/<guild_id>/joined', methods=['POST'])
@require_internal
def internal_server_joined(guild_id):
    discord_servers.joined(guild_id, (request.json or {}).get('name'))
    return jsonify({'ok': True})


@app.route('/api/internal/servers/<guild_id>/left', methods=['POST'])
@require_internal
def internal_server_left(guild_id):
    discord_servers.left(guild_id)
    return jsonify({'ok': True})


@app.route('/api/internal/servers/<guild_id>/report', methods=['POST'])
@require_internal
def internal_server_report(guild_id):
    """What the bot sees: {name, channel_name, missing: [permission names], member_count}."""
    d = request.json or {}
    missing = d.get('missing')
    server = discord_servers.report(guild_id, d.get('name'), d.get('channel_name'),
                                    [str(m) for m in missing] if isinstance(missing, list) else None,
                                    d.get('member_count') if isinstance(d.get('member_count'), int) else None)
    if not server:
        return jsonify({'error': 'Unknown server'}), 404
    # Something new the bot can't do: tell whoever connected the server (once per change).
    admin = db.session.get(User, server.linked_by) if server.linked_by and server.missing_changed else None
    import notify
    told = admin and admin.discord_user_id and 'server' not in notify.stopped(admin)
    return jsonify({'ok': True, 'notify_discord_user_id': admin.discord_user_id if told else None})


@app.route('/api/internal/clubs')
@require_internal
def internal_clubs():
    """The clubs somebody's in: the ones a DM to the bot can be about. `server`: whether it has a Discord server (what
    they type is about one of those; a button the bot sent them can be about any)."""
    user = User.query.filter_by(discord_user_id=str(request.args.get('discord_user_id') or '')).first()
    if not user or not user.is_active:
        return jsonify([])
    rows = GroupMembership.query.filter_by(user_id=user.id, status='active').order_by(GroupMembership.id)
    return jsonify([{'id': m.group.id, 'name': m.group.name, 'server': discord_group(m.group_id)} for m in rows])


@app.route('/api/internal/clubs/mine')
@require_internal
@club_only
def internal_club_is_mine():
    """Whether whoever's asking is one of this club's people (common.club_people): asked before a card they were
    looking at goes in its channel. `writes`: and not a read-only one. `unsigned`: they keep their name out of it, so what they put up doesn't say who did."""
    user = User.query.filter_by(discord_user_id=str(request.args.get('discord_user_id') or '')).first()
    return jsonify({'ok': True, 'writes': not is_read_only(user, request.args.get('group_id', type=int)), 'unsigned': bool(out_since(user))})


@app.route('/api/internal/showing', methods=['GET', 'POST'])
@require_internal
def internal_showing():
    """Where answers start: {kinds: [{key, label, about, start, own}]}, and with a
    group_id, what that club chose (`show`) and whether whoever's asking may change
    it (`may`). POST {group_id, show: {kind: place}, …who}: change it. Organizers and
    admins may; `is_admin`: the bot saw they manage the Discord server."""
    data = (request.json or {}) if request.method == 'POST' else request.args
    group = db.session.get(Group, data.get('group_id')) if data.get('group_id') else None
    if not group:
        return (jsonify({'error': 'Group not found'}), 404) if request.method == 'POST' else jsonify({'kinds': showing.kinds()})
    err = runs_club(data, group)
    if request.method == 'GET':
        return jsonify({'kinds': showing.kinds(), 'show': showing.places_for(group), 'may': err is None})
    if err:
        return err
    problem = showing.choose(group, data.get('show'))
    if problem:
        return jsonify({'error': problem}), 400
    db.session.commit()
    return jsonify({'show': showing.places_for(group)})


@app.route('/api/internal/club-settings', methods=['GET', 'POST'])
@require_internal
def internal_club_settings():
    """A club's settings, for the bot's menu: {may, posts (bot_posts.py's rows), whens: what they're listed under, games (game_switches.py's), rotation: what comes up each day (rotation.choices), puzzles: whether
    there are emoji puzzles for this person to look after, admin: whether they can edit members, theatres: [{slug, name, short_name, on}]: the ones it follows, and any others
    whose new showtimes go up, bot_chat: whether its AI answers (bot_talk.state), chat_choices: how long it can be off}. POST {posts: {key: value}}, {games: {key: bool}},
    {rotation: {puzzles, kinds, shuffled}}, {theatres: [slugs]} or {bot_chat: 'on' or how long it's off}, …who: change them, as Club settings on the site does. `may`, and who can: common.runs_club."""
    data = (request.json or {}) if request.method == 'POST' else request.args
    group = db.session.get(Group, data.get('group_id')) if data.get('group_id') else None
    if not group:
        return jsonify({'error': 'Group not found'}), 404
    err = runs_club(data, group)
    if request.method == 'POST':
        if err:
            return err
        if isinstance(data.get('posts'), dict):
            bot_posts.choose(group, data['posts'])
        if isinstance(data.get('games'), dict):
            game_switches.choose(group, data['games'])
        if isinstance(data.get('rotation'), dict) and (wrong := rotation.choose(group, data['rotation'])):
            return jsonify({'error': wrong}), 400
        if isinstance(data.get('theatres'), list):
            bot_posts.announce(group, data['theatres'])
        if isinstance(data.get('bot_chat'), str):
            bot_talk.choose(group, data['bot_chat'])
        db.session.commit()
    on, theirs = bot_posts.announced(group), places.club_slugs(group)
    check = emoji_plots.to_check(group)
    puzzles = bool(group.emoji_approval or check['waiting'] or check['in_game']) and organizes(data, group) is None      # (whoever runs the server, by itself, isn't)
    admin, asked = club_admin(data)[2] is None, should_count.how_many(group, resolve_discord_user(data)[0]) if organizes(data, group) is None else 0
    return jsonify({'may': err is None, 'admin': admin, 'posts': bot_posts.rows(group), 'games': game_switches.rows(group), 'rotation': rotation.choices(group), 'puzzles': puzzles, 'answers': asked, 'bot_chat': bot_talk.state(group), 'chat_choices': [list(c) for c in bot_talk.CHOICES], 'whens': [list(w) for w in bot_posts.WHENS], 'theatres': [
        {'slug': t.slug, 'name': t.name, 'short_name': t.short_name or t.name, 'on': t.slug in on} for t in places.theatres_in() if t.slug in theirs or t.slug in on]})


@app.route('/api/internal/bot-chat', methods=['GET', 'POST'])
@require_internal
def internal_bot_chat():
    """Whether the bot's AI answers in this club (bot_talk.state). Asked before every answer, and again before what it wrote is sent.
    With a discord_user_id: and what they can do about it, {choices: how long it can be off, wake: they can turn it on, runs: they run the club}. POST
    {how: 'on' or how long it's off, …who}: anybody in the club, by bot_talk.ask; `stopped`: it answered until now."""
    data = (request.json or {}) if request.method == 'POST' else request.args
    asked = str(data.get('group_id') or '')
    group = db.session.get(Group, int(asked)) if asked.isdigit() else None
    if not group:
        return jsonify({'on': False, 'until': None}), 404 if request.method == 'POST' else 200
    who = str(data.get('discord_user_id') or '')
    runs = bool(who) and runs_club(data, group) is None
    was = bot_talk.off(group)
    if request.method == 'POST':
        if not runs and (err := club_people(group.id)):
            return err
        if runs:
            bot_talk.choose(group, str(data.get('how') or ''))
        elif said := bot_talk.ask(group, str(data.get('how') or ''), who):
            return jsonify({'error': said}), 409
        db.session.commit()
    now = bot_talk.state(group)
    if not who:
        return jsonify(now)
    return jsonify({**now, 'choices': [list(c) for c in bot_talk.CHOICES if runs or c[0] in bot_talk.ANYBODY], 'runs': runs,
                    'wake': not now['on'] and (runs or bot_talk.may_wake(group, who)), 'stopped': not was and not now['on']})


@app.route('/api/internal/commands/used', methods=['GET', 'POST'])
@require_internal
def internal_commands_used():
    """How often each command is used, a number a week. POST {used: {name: times}}
    adds to this week's; GET: [{week_of, name, uses}], newest week first."""
    if request.method == 'POST':
        today = places.server_now().date()
        monday = today - timedelta(days=today.weekday())
        for name, times in ((request.json or {}).get('used') or {}).items():
            if not isinstance(times, int) or times < 1:
                continue
            row = CommandUse.query.filter_by(week_of=monday, name=str(name)[:60]).first()
            if row is None:
                row = CommandUse(week_of=monday, name=str(name)[:60], uses=0)
                db.session.add(row)
            row.uses += times
        db.session.commit()
    rows = CommandUse.query.order_by(CommandUse.week_of.desc(), CommandUse.uses.desc(), CommandUse.name)
    return jsonify([{'week_of': r.week_of.isoformat(), 'name': r.name, 'uses': r.uses} for r in rows.limit(500)])
