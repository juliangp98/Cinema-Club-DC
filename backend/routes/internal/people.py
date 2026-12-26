"""People, for the bot: profiles, the server's members, kernels, the
leaderboard, comparing members, history, their month and "did you go?".
"""
from flask import send_file

import film_ranks
import person_cards
import person_recaps
import places
import star_gaps
import stubs
import tidbits
import your_stubs
import taste
from app import (attended_showtime_ids, ATTENDANCE_LOOKBACK, Attendance, Group, IntegrityError, Movie, RSVP, Showtime, User,
    Watchlist, _active_membership, _as_int, _screening_item, _update_profile_fields, _utcnow_naive, app, build_leaderboard,
    compare_members, db, history_items, jsonify, member_ids, on_discord, pending_attendance, present_user_ids, request, role_at_least,
    set_attendance, timedelta)
from refused import Refused
from routes.internal.common import _discord_member, club_only, club_or_channel, club_people, request_group, require_internal, resolve_discord_user, runs_club


@app.route('/api/internal/club')
@require_internal
@club_or_channel
def internal_club():
    """The club at a glance: who's in it (members in the server by name; the rest counted), its
    theatres and which ones' new showtimes go up, and the month's numbers. `public=1`: for the channel,
    where it only names who the bot may (club_news.nameable). `may`: whether whoever's asking can change its settings."""
    import bot_posts
    import club_news
    import club_stats
    group = db.session.get(Group, request.args.get('group_id', type=int) or 0)
    if not group:
        return jsonify({'error': 'Group not found'}), 404
    members = [m.user for m in group.memberships if m.status == 'active' and m.user and m.user.is_active]
    shown = set(club_news.nameable(group)) if request.args.get('public') else present_user_ids(group.id)
    named = sorted((u.name for u in members if u.id in shown), key=str.lower)
    slugs = places.club_slugs(group)
    theatres = [t for t in places.theatres_in() if t.slug in slugs]
    on = bot_posts.announced(group)
    o = club_stats.overview(group)
    o.pop('members', None)
    o['top'] = [{'name': r['user']['name'], 'kernels': r['kernels'], 'place': r['place']} for r in o['top'] if r['user']['id'] in shown]
    return jsonify({'public': bool(request.args.get('public')), 'name': group.name, 'emoji': group.emoji, 'description': group.description or '',
                    'members': len(members), 'named': named, 'on_site': len(members) - len(named),
                    'theatres': [{'slug': t.slug, 'name': t.name, 'short_name': t.short_name or t.name} for t in theatres],
                    'announced': [t.short_name or t.name for t in places.theatres_in() if t.slug in on],
                    'may': bool(request.args.get('discord_user_id')) and runs_club(request.args, group) is None,
                    **o})


@app.route('/api/internal/leaderboard')
@require_internal
@club_or_channel
def internal_leaderboard():
    """/leaderboard: members in the club's server who have any, with their real place;
    `hidden` counts the ones on the site. ?period= month, year or all (the default); ?by=
    kernels (the default) or films: how many they've watched, and `theatre` of them at one. `public=1`: for
    the channel, where whoever never wants to be named there is only counted, too."""
    import club_news
    group = db.session.get(Group, request.args.get('group_id', type=int) or 0)
    if not group:
        return jsonify({'error': 'Group not found'}), 404
    shown_ids = set(club_news.nameable(group)) if request.args.get('public') else present_user_ids(group.id)
    board = build_leaderboard(group, request.args.get('period') or 'all')
    by = 'films' if request.args.get('by') == 'films' else 'kernels'
    if by == 'films':
        films = lambda r: r['attendance'] + r['stats']['home']
        board = [{**r, 'films': films(r), 'theatre': r['attendance'], 'place': 1 + sum(films(x) > films(r) for x in board)}
                 for r in sorted(board, key=lambda r: (-films(r), -r['attendance'], r['user']['name'].lower()))]
    board = [r for r in board if r['earned' if by == 'kernels' else by] > 0]
    rows = [{'user': {'name': r['user']['name']},
             **{k: r[k] for k in ('place', 'kernels', 'correct', 'attendance', 'breakdown', 'films', 'theatre') if k in r}}
            for r in board if r['user']['id'] in shown_ids]
    return jsonify({'rows': rows, 'hidden': len(board) - len(rows)})


@app.route('/api/internal/recap')
@require_internal
@club_or_channel
def internal_recap():
    """A club's month or year in words (?period= 2026-12 or 2026), as on its picture: recaps.of without the map,
    naming only who the bot may. With a year, `everyone`: [[name, their line]]."""
    import club_news
    import recaps
    group = db.session.get(Group, request_group() or 0)
    may = club_news.nameable(group) if group else ()
    try:
        card = group and recaps.of(group, request.args.get('period') or '', may)
    except ValueError:
        card = None
    if not card:
        return jsonify({'error': 'There is no card for that.'}), 404
    everyone = [[r['user']['name'], r['line']] for r in recaps.everyone(group, card['period'], may)] if len(card['period']) == 4 else []
    return jsonify({**{k: v for k, v in card.items() if k not in ('map', 'people')}, 'everyone': everyone})


def _profile_payload(user, own=True):
    import kernels
    k = kernels.breakdown(user.id)
    upcoming = places.upcoming(RSVP.query.join(Showtime, RSVP.showtime_id == Showtime.id)
                               .filter(RSVP.user_id == user.id, RSVP.status == 'going')).count()
    return {
        'user': {k: v for k, v in (user.to_dict() if own else user.public_dict(clubs=(request_group(),))).items() if k != 'email'},      # Discord has no use for it
        # someone else's taste only if they show it (R13)
        'genres': [{'key': k, 'label': taste.GENRE_LABELS[k]} for k in taste.genres(user)] if own or user.taste_public else [],
        'taste_hidden': not own and not user.taste_public,
        'genre_options': [{'key': k, 'label': label} for k, label in taste.GENRES],
        'watchlist_count': Watchlist.query.filter_by(user_id=user.id).count(),
        'upcoming_rsvps': upcoming,
        'site_account': user.email is not None,
        'kernels': {key: k[key] for key in ('kernels', *kernels.PARTS)},
        'recap': user.stats_shown is not False,            # there's a month of theirs for others to open
    }


@app.route('/api/internal/profile')
@require_internal
def internal_profile():
    """A profile for Discord's /profile: someone else's (member_discord_id), or
    the caller's own — created on first use in the club's server."""
    other = request.args.get('member_discord_id')
    if other:
        if err := club_people(request_group()):
            return err
        user = User.query.filter_by(discord_user_id=str(other)).first()
        viewer = User.query.filter_by(discord_user_id=str(request.args.get('discord_user_id') or '')).first()
        may_edit = role_at_least(_active_membership(viewer, request_group()), 'admin')     # shows Edit member (checked again there)
        if not user or not user.is_active or not on_discord(user, request_group()):
            return jsonify({'error': 'unknown_member', 'may_edit': may_edit}), 404         # ('no_account' is the caller's own)
    else:
        user, err = resolve_discord_user(request.args)
        if err:
            return err
    return jsonify({**_profile_payload(user, own=not other), **({'may_edit': may_edit, 'may_post': _may_post(user, 'profile')} if other else {})})


def _may_post(user, what):
    """Whether whoever's looking at this about someone else can put it in the channel."""
    return person_cards.may_post(user, db.session.get(Group, request_group() or 0), what)


@app.route('/api/internal/cards/<what>')
@require_internal
@club_or_channel
def internal_person_card(what):
    """What a card about somebody says in the channel (person_cards.py): profile, stubs, watchlist,
    compare, or one stat. ?member_discord_id= who it's about; &by= who's posting it, for compare and for their own (then it's
    as they'd show it themselves). For a stat, &name= is all it takes to say who or what it's about."""
    group = db.session.get(Group, request_group() or 0)
    if what == 'stat' and group:
        return jsonify(person_cards.stat(group, request.args.get('name') or '', _discord_member(request.args.get('by'), group.id)))
    user, by = (_discord_member(request.args.get(who), request_group()) for who in ('member_discord_id', 'by'))
    if not user or not group:
        return jsonify({'error': "They aren't in this club's server anymore."}), 404
    own = by is not None and by.id == user.id
    if what == 'profile':
        return jsonify(person_cards.profile(user, group, _profile_payload(user, own=False), own))
    if what == 'stubs':
        return jsonify(person_cards.history(user, group, own))
    if what == 'watchlist':
        from routes.internal.schedule import watchlist_items
        rows = person_cards.watchlist(user, group, Watchlist.query.filter_by(user_id=user.id).all(), own)
        return jsonify({'owner': user.name, 'items': [{**i, 'source': None} for i in watchlist_items(user, rows)]})
    if what == 'compare' and by and not own:
        return jsonify(person_cards.compare(by, user, group))
    return jsonify({'error': 'There is no card like that.'}), 404


@app.route('/api/internal/stats')
@require_internal
@club_only
def internal_stats():
    """What someone's films add up to, a line each, the best first (tidbits.of_person): the caller's, or
    ?member_discord_id='s; or with ?of=club, the club's month. Each with `share`, what the channel would be told."""
    me, err = resolve_discord_user(request.args)
    if err:
        return err
    group = db.session.get(Group, request_group() or 0)
    if not group or me.id not in member_ids(group.id):           # (in its server, and not in the club yet)
        return jsonify({'error': 'unknown_member'}), 404
    if request.args.get('of') == 'club':
        stats = person_cards.with_share(group, tidbits.of_club(group, places.club_now(group).strftime('%Y-%m'), every=True), me)
        return jsonify({'name': group.name, 'items': [t for t in stats if t['share']]})        # (the rest name somebody the bot can't)
    other = request.args.get('member_discord_id')
    user = _discord_member(other, group.id) if other else me
    if not user:
        return jsonify({'error': 'unknown_member'}), 404
    stats = person_cards.with_share(group, tidbits.of_person(group, user, me, every=True), me)
    return jsonify({'name': user.name, 'user_id': user.id, 'own': user.id == me.id, 'items': stats})


@app.route('/api/internal/stars')
@require_internal
@club_only
def internal_stars():
    """The caller's stars next to the rest of the club's and audiences', all told and film by film (star_gaps.panel)."""
    me, err = resolve_discord_user(request.args)
    if err:
        return err
    group = db.session.get(Group, request_group() or 0)
    if not group or me.id not in member_ids(group.id):
        return jsonify({'error': 'unknown_member'}), 404
    return jsonify(star_gaps.panel(group, me, me, films=True))


@app.route('/api/internal/film-ranks')
@require_internal
@club_or_channel
def internal_film_ranks():
    """The club's ranking of the films it has rated (film_ranks.board), or one film's place in it (?film=): {rank, total}. `public=1`: for the
    channel, by the stars it has seen."""
    group, posted = db.session.get(Group, request_group() or 0), bool(request.args.get('public'))
    if not group:
        return jsonify({'error': 'Group not found'}), 404
    if (movie := db.session.get(Movie, request.args.get('film', type=int) or 0)):
        p, total = film_ranks.of_film(group, movie, posted)
        return jsonify({'rank': p and {'place': p.place, 'average': round(p.average, 1), 'of': p.of}, 'total': total})
    return jsonify(film_ranks.board(group, None if posted else _discord_member(request.args.get('discord_user_id'), group.id), posted, most=100))


@app.route('/api/internal/stats', methods=['POST'])
@require_internal
@club_only
def internal_stat_posted():
    """Whoever's asking has just posted one of these ({name, message_id}) in the club's channel, so it doesn't go up again by itself (stat_news.py)."""
    import stat_news
    user, err = resolve_discord_user(request.json or {})
    if err:
        return err
    try:
        told = person_cards.stat(group := db.session.get(Group, request_group()), str(request.json.get('name') or ''), user)
        stat_news.by_hand(group, told, request.json.get('message_id'), own=told['name'].split(':')[1] == str(user.id))
    except Refused:                                          # (it stood when they pressed: nothing to keep out anymore)
        pass
    db.session.commit()
    return jsonify({'ok': True})


def _person_recap():
    """(the club, whoever's asking, whose month or year it's about, which one). Nobody's asking for a post in the channel (`public=1`): then it's about whoever's
    posting it (&by=), and nobody else. Raises Refused."""
    import recaps
    group = db.session.get(Group, request_group() or 0)
    period = recaps.asked(group, request.args.get('period'))
    if not request.args.get('discord_user_id'):
        return group, None, _discord_member(request.args.get('by'), group.id), period
    me, err = resolve_discord_user(request.args)
    other = request.args.get('member_discord_id')
    user = None if err else _discord_member(other, group.id) if other else me
    if not user or not person_recaps.may_look(group, user, me):
        raise Refused('unknown_member', 404)
    return group, me, user, period


@app.route('/api/internal/person-recap')
@require_internal
@club_or_channel
def internal_person_recap():
    """Somebody's month or year in words (?period= 2026-12 or 2026; person_recaps.py): the caller's own, with `only_you` (what nobody else sees of it) and
    `goes`: 'as it is' if it can go in the channel like this, 'with less', or None; ?member_discord_id='s as the club sees it. With &goes=1 their own as it
    would go there, and for the post itself (`public=1`) &by= whoever is posting theirs."""
    group, me, user, period = _person_recap()
    if not me or request.args.get('goes') and me.id == user.id:
        return jsonify({**person_recaps.words(person_cards.recap(group, user, period)), 'own': bool(me)})
    if me.id != user.id:
        return jsonify({**person_recaps.words(person_recaps.of(group, user, period)), 'own': False, 'user_id': user.id})
    card, clubs, only_you = person_recaps.as_they_see(group, user, period)
    can = clubs['films'] and person_cards.may_post(user, group, 'stubs', own=True)
    return jsonify({**person_recaps.words(card), 'own': True, 'only_you': only_you, 'goes': ('with less' if only_you else 'as it is') if can else None})


@app.route('/api/internal/person-recap', methods=['POST'])
@require_internal
@club_only
def internal_person_recap_posted():
    """Whoever's asking has just posted theirs from Discord: {period, message_id, channel_id}."""
    import recaps
    from sharing import recap_said
    data = request.json or {}
    user, err = resolve_discord_user(data)
    if err:
        return err
    message, channel = (str(data.get(k) or '') for k in ('message_id', 'channel_id'))
    if not (message.isdigit() and channel.isdigit()):
        return jsonify({'error': 'message_id and channel_id are required'}), 400
    group = db.session.get(Group, request_group() or 0)
    try:
        recap_said(user, group, recaps.asked(group, data.get('period')), message[:30], channel[:30])
    except Refused:                                          # (there was something on it when they pressed)
        pass
    db.session.commit()
    return jsonify({'ok': True})


@app.route('/api/internal/person-recap/picture')
@require_internal
@club_or_channel
def internal_person_recap_picture():
    """The same as a picture, for the same people."""
    group, me, user, period = _person_recap()
    if not me or request.args.get('goes') and me.id == user.id:
        card = person_cards.recap(group, user, period)
    else:
        card = person_recaps.of(group, user, period, mine=me.id == user.id)
    path = person_recaps.picture(card)
    return send_file(path, mimetype='image/png') if path else (jsonify({'error': 'Not found'}), 404)


@app.route('/api/internal/kernels')
@require_internal
def internal_kernels():
    """/kernels: your kernels in the club, where they came from, and what's
    left of this week's allowance to give and take (on the site)."""
    import kernels
    user, err = resolve_discord_user(request.args)
    if err:
        return err
    group_id = request.args.get('group_id', type=int)
    k = kernels.breakdown(user.id, group_id)
    return jsonify({**k, 'allowance': kernels.allowance(user.id),
                    'rules': kernels.rules(group_id)})


@app.route('/api/internal/kernels/cards')
@require_internal
@club_only
def internal_kernel_cards():
    """Give kernels on /profile @member: the screenings they did something on
    lately (the feed's cards), what you've given each this week, and your
    allowance."""
    import kernels
    me, err = resolve_discord_user(request.args)
    if err:
        return err
    other = _discord_member(request.args.get('member_discord_id'), request_group())
    group_id = request.args.get('group_id', type=int)
    if not other:
        return jsonify({'error': 'unknown_member'}), 404
    cards = kernels.member_cards(group_id, other.id, me.id)
    return jsonify({'name': other.name, 'user_id': other.id, 'cards': cards, 'allowance': kernels.allowance(me.id)})


@app.route('/api/internal/kernels/toss', methods=['POST'])
@require_internal
@club_only
def internal_kernel_toss():
    """A +1 / −1 under Give kernels: {discord ident, member_discord_id,
    showtime_id, delta} — the same rules as the feed's buttons."""
    import kernels
    data = request.json or {}
    me, err = resolve_discord_user(data)
    if err:
        return err
    other = _discord_member(data.get('member_discord_id'), request_group())
    if not other:
        return jsonify({'error': 'unknown_member'}), 404
    group_id, showtime_id = _as_int(data.get('group_id')), _as_int(data.get('showtime_id'))
    row, error = kernels.toss(me, other.id, group_id, showtime_id, _as_int(data.get('delta')))
    if error:
        return jsonify({'error': error}), 400
    try:
        db.session.commit()
    except IntegrityError:                  # two quick taps made the week's row twice
        db.session.rollback()
        return jsonify({'error': 'Try that again.'}), 409
    return jsonify({'name': other.name, 'user_id': other.id, 'cards': kernels.member_cards(group_id, other.id, me.id),
                    'allowance': kernels.allowance(me.id), 'showtime_id': showtime_id, 'mine': row.amount})


@app.route('/api/internal/profile', methods=['POST'])
@require_internal
def internal_profile_update():
    data = request.json or {}
    user, err = resolve_discord_user(data)
    if err:
        return err
    _update_profile_fields(user, data)
    db.session.commit()
    return jsonify(_profile_payload(user))


ATTENDANCE_DM_GAP = timedelta(hours=20)   # at most one "did you go?" DM per person per day


@app.route('/api/internal/attendance/prompts')
@require_internal
def internal_attendance_prompts():
    """Who the bot should DM "did you go?" now: members on Discord with
    screenings nobody has asked them about, skipping anyone DMed in the last 20
    hours (so it's at most a daily nudge). Up to 5 screenings each — one DM's
    worth of buttons. Quiet hours are the bot's call."""
    import stubs
    stubs.started()                                         # a ticket posted before the film already says so
    since = places.now_in() - ATTENDANCE_LOOKBACK - timedelta(days=1)    # pending_attendance trims it per person
    candidates = {r.user_id for r in places.started(RSVP.query.join(Showtime, RSVP.showtime_id == Showtime.id).filter(
        RSVP.status == 'going', Showtime.start_time >= since))}
    recently_asked = {a.user_id for a in Attendance.query.filter(
        Attendance.prompted_at > _utcnow_naive() - ATTENDANCE_DM_GAP)}
    out = []
    users = (User.query.filter(User.id.in_(candidates - recently_asked), User.discord_user_id.isnot(None),
                               User.is_active.is_(True)).all() if candidates - recently_asked else [])
    import notify
    import poll_sheets
    for user in users:
        if not notify.wants_dm(user, 'attendance'):
            continue
        pending = pending_attendance(user, include_prompted=False)[:5]
        if pending:
            import letterboxd
            hints = letterboxd.suggestions(user, [s.id for s in pending])
            out.append({'discord_user_id': user.discord_user_id, 'name': user.name, 'tz': places.person_zone(user),
                        'screenings': [{**_screening_item(s), 'letterboxd': hints.get(s.id)} for s in pending],
                        'posters': poll_sheets.of_films([s.movie_id for s in pending])})
    return jsonify(out)


@app.route('/api/internal/attendance/prompted', methods=['POST'])
@require_internal
def internal_attendance_prompted():
    """The bot asked about these (DM sent, or DMs were closed): never re-ask."""
    data = request.json or {}
    user = User.query.filter_by(discord_user_id=str(data.get('discord_user_id') or '')).first()
    if not user:
        return jsonify({'error': 'no_account'}), 404
    now = _utcnow_naive()
    for sid in {i for i in data.get('showtime_ids') or [] if isinstance(i, int)}:
        row = Attendance.query.filter_by(user_id=user.id, showtime_id=sid).first() \
            or Attendance(user_id=user.id, showtime_id=sid)
        row.prompted_at = now
        db.session.add(row)
    db.session.commit()
    return jsonify({'ok': True})


@app.route('/api/internal/attendance', methods=['POST'])
@require_internal
def internal_attendance_set():
    """A Went / Didn't-go button press from Discord."""
    data = request.json or {}
    user, err = resolve_discord_user(data)
    if err:
        return err
    showtime, err = set_attendance(user, data.get('showtime_id'), data.get('status'), 'discord')
    if err:
        return err
    return jsonify(_screening_item(showtime, data.get('status')))


@app.route('/api/internal/history')
@require_internal
def internal_history():
    """Someone's stubs (on /profile, and My stubs on /cinemabot): someone else's (member_discord_id)
    or the caller's own. Only what they saw — RSVPs count from this group;
    your own also lists the ones you said you missed, to check in again."""
    group_id = request.args.get('group_id', type=int)
    other = request.args.get('member_discord_id')
    if other:
        if err := club_people(request_group()):
            return err
        user = User.query.filter_by(discord_user_id=str(other)).first()
        if not user or not user.is_active or not on_discord(user, request_group()):
            return jsonify({'error': 'unknown_member'}), 404
    else:
        user, err = resolve_discord_user(request.args)
        if err:
            return err
    own = not other                         # your own lists missed ones too, so you can fix them
    groups = {group_id} if group_id else None
    items = history_items(user, own, groups)
    return jsonify({'name': user.name, 'user_id': user.id, 'own': own, 'items': items, 'counts': your_stubs.counts(user, own, groups),
                    'films': stubs.history(user, own, groups, at=attended_showtime_ids(user.id, groups)),
                    **({} if own else {'may_post': _may_post(user, 'stubs')})})


@app.route('/api/internal/compare')
@require_internal
@club_only
def internal_compare():
    """Compare on /profile @member: where the caller and a member line up (this group's RSVPs)."""
    me, err = resolve_discord_user(request.args)
    if err:
        return err
    other = User.query.filter_by(discord_user_id=str(request.args.get('member_discord_id') or '')).first()
    if not other or not other.is_active or not on_discord(other, request_group()):
        return jsonify({'error': 'unknown_member'}), 404
    if other.id == me.id:
        return jsonify({'error': 'same_person'}), 400
    group_id = request.args.get('group_id', type=int)
    return jsonify({**compare_members(me, other, {group_id} if group_id else set()), 'user_id': other.id, 'may_post': _may_post(other, 'compare')})


@app.route('/api/internal/site-link', methods=['POST'])
@require_internal
def internal_site_link():
    """{code, first}: signs whoever's asking in on the site, once, for a few minutes (routes/auth.discord_link). For somebody in a
    club; without one, the games are there for them as they are. `first`: a press just made their account, and this is the first time
    they're shown one of these: what they start with, {kernels}, for the bot to say so (else None)."""
    from app import GroupMembership, LoginToken, _utcnow_naive
    from routes.auth import discord_link
    import kernels
    user, err = resolve_discord_user(request.json or {})
    if err:
        return err
    member = user.is_active and GroupMembership.query.filter_by(user_id=user.id, status='active').first()
    if not member:
        return jsonify({'error': 'no_club'}), 404
    first = (user.email is None and user.created_at and _utcnow_naive() - user.created_at.replace(tzinfo=None) < timedelta(minutes=30)
             and not LoginToken.query.filter_by(email=f'discord:{user.id}').first())
    return jsonify({'code': discord_link(user), 'first': {'kernels': kernels.STARTER} if first else None})
