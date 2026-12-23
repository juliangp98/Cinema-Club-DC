"""Your plans: RSVPs, "did you go?", history, watchlists.

Routes (and their own helpers) moved out of app.py in R9b; shared helpers
and the models are imported from app."""
import app as core
import places
import stubs
import your_stubs
import taste
from app import (attended_showtime_ids, Group, Movie, RSVP, Watchlist, _active_membership, _as_int, _profile_target, _screening_item,
    _with_attendance, app, apply_rsvp, can_share, current_user, db, discord_clubs, history_items, jsonify,
    next_showings, pending_attendance, public_showtimes, queue_rsvp_share, request, require_auth, require_role,
    set_attendance, set_share_pref, share_prefs, viewable_groups, watch_shared)


@app.route('/api/rsvp', methods=['POST'])
@require_auth
def rsvp():
    user = current_user()
    data = request.json or {}
    showtime_id = data.get('showtime_id')
    status = data.get('status')
    group_id = _as_int(data.get('group_id'))
    # No club: a personal RSVP (R5b) — only you ever see it.
    if group_id:
        _, err = require_role(user, group_id, 'member')
        if err:
            return err

    prev = RSVP.query.filter_by(user_id=user.id, showtime_id=showtime_id, group_id=group_id).first()
    prev_status = prev.status if prev else None

    showtime, err = apply_rsvp(user, showtime_id, status, group_id)
    if err:
        return err

    # Going / maybe (a real change) in a club with a Discord server: share it if
    # they always do, or ask. (Discord's own /rsvp posts for itself.)
    prompt = False
    if status in ('going', 'maybe') and status != prev_status and showtime and can_share(user, group_id):
        pref = share_prefs(user)['rsvp']
        if pref == 'always':
            queue_rsvp_share(user, showtime.id, group_id)
        elif pref == 'ask':
            prompt = True

    import notify
    ask_attendance = status == 'going' and bool(user.discord_user_id) and notify.ask_once(user, 'attendance')
    if ask_attendance:
        db.session.commit()
    if not group_id:
        return jsonify({**public_showtimes([showtime], user)[0], 'attendance_prompt': ask_attendance})
    d = _with_attendance(user, [showtime], [
        showtime.to_dict(user_id=user.id, group_id=group_id, user_genres=taste.genres(user))], group_id)[0]
    if prompt and d.get('discord') and not d['discord']['my_share']:
        d['discord']['prompt'] = True
    d['attendance_prompt'] = ask_attendance
    return jsonify(d)


@app.route('/api/attendance/pending')
@require_auth
def attendance_pending():
    """The signed-in member's "Did you make it?" list — each with what their
    Letterboxd diary says, when they connected it and chose "ask" (R10f)."""
    import letterboxd
    user = current_user()
    shows = pending_attendance(user)
    hints = letterboxd.suggestions(user, [s.id for s in shows])
    return jsonify([{**_screening_item(s), 'letterboxd': hints.get(s.id)} for s in shows])


@app.route('/api/attendance', methods=['POST'])
@require_auth
def attendance_set():
    data = request.json or {}
    showtime, err = set_attendance(current_user(), data.get('showtime_id'), data.get('status'), 'site')
    if err:
        return err
    return jsonify({'showtime_id': showtime.id, 'status': data.get('status')})


@app.route('/api/users/<int:user_id>/history')
@require_auth
def user_history(user_id):
    me, target, groups, err = _profile_target(user_id)
    if err:
        return err
    # Others see RSVP-based attendance only from groups you share, and films watched
    # elsewhere only if they were posted there.
    own, groups = me.id == target.id, None if me.id == target.id else groups
    items = history_items(target, own, groups)
    with_them = your_stubs.company(target, {i['showtime_id'] for i in items if i['status'] != 'missed'}, groups or viewable_groups(me, me))
    wrote = {}
    for gid in groups or [None]:
        wrote.update(stubs.said_of_screenings([target.id], {i['showtime_id'] for i in items}, gid))
    return jsonify({'own': own, 'counts': your_stubs.counts(target, own, groups),
                    'items': [{**i, 'log': wrote.get((target.id, i['showtime_id'])), 'with': with_them.get(i['showtime_id'], [])} for i in items],
                    'films': stubs.history(target, own, groups, at=attended_showtime_ids(target.id, groups))})


@app.route('/api/stubs', methods=['POST'])
@require_auth
def add_stub():
    """A film you saw, added by hand (your_stubs.add)."""
    user, data = current_user(), request.json or {}
    group_id = _as_int(data.get('group_id'))
    return jsonify(your_stubs.add(user, data, db.session.get(Group, group_id) if _active_membership(user, group_id) else None))


@app.route('/api/stubs/playing')
@require_auth
def stub_playing():
    """Our screenings of a film on a day, for the form that adds one: ?tmdb_id=&title=&year=&day="""
    user, ask = current_user(), request.args
    film = {'tmdb_id': ask.get('tmdb_id', type=int), 'title': (ask.get('title') or '')[:200], 'year': ask.get('year', type=int)}
    return jsonify(your_stubs.playing(user, film, stubs.read_day(ask.get('day'), places.person_now(user).date())))


@app.route('/api/stubs/unplaced', methods=['GET', 'PUT'])
@require_auth
def unplaced_stubs():
    """Your films that were on at one of your theatres the day you saw them. PUT {home: [ids]}: those were at home."""
    user = current_user()
    if request.method == 'PUT':
        ids = (request.json or {}).get('home')
        return jsonify({'done': your_stubs.at_home(user, {_as_int(i) for i in ids} if isinstance(ids, list) else set())})
    return jsonify(your_stubs.unplaced(user))


@app.route('/api/stubs/<int:stub_id>', methods=['GET', 'PUT'])
@require_auth
def one_stub(stub_id):
    """Where one of your films was: what it says now and our screenings of it that day
    (?day= for another), or your word on it (stubs.fix), or {title}: it was another film."""
    user = current_user()
    s = stubs.mine(user, stub_id)
    if request.method == 'PUT':
        data = request.json or {}
        if data.get('title'):
            stubs.renamed(user, s, data['title'])
            stubs.fill_posters_soon()
        else:
            stubs.fix(user, s, data)
        return jsonify({'ok': True})
    day = request.args.get('day')
    return jsonify(stubs.form(user, s, stubs.read_day(day, places.person_now(user).date()) if day else None))


# ─── Routes: Watchlist ────────────────────────────────────────────────────────

@app.route('/api/watchlist', methods=['POST'])
@require_auth
def toggle_watchlist():
    user = current_user()
    movie_id = (request.json or {}).get('movie_id')
    movie = db.session.get(Movie, movie_id) if movie_id else None
    if not movie:
        return jsonify({'error': 'Movie not found'}), 404

    existing = Watchlist.query.filter_by(user_id=user.id, movie_id=movie.id).first()
    prompt = False
    if existing:
        import letterboxd
        db.session.delete(existing)
        letterboxd.removed_here(user.id, movie.id)            # if it's on your Letterboxd list: stays off
        watching = False
    else:
        # The digest may mention it in Discord only if you say so: "always" /
        # "never" decide now; "ask" asks (members in one of their clubs' servers only).
        pref = share_prefs(user)['watchlist']
        db.session.add(Watchlist(user_id=user.id, movie_id=movie.id,
                                 share_discord={'always': True, 'never': False}.get(pref)))
        prompt = pref == 'ask' and bool(discord_clubs(user))
        watching = True
    # The first watchlist add is when to ask how (if at all) to hear about it.
    import notify
    alert_prompt = watching and not user.is_guest and notify.ask_once(user, 'alerts')
    db.session.commit()
    return jsonify({'movie_id': movie.id, 'watching': watching, 'discord_prompt': prompt,
                    'alert_prompt': alert_prompt})


@app.route('/api/watchlist/<int:movie_id>/discord', methods=['PUT'])
@require_auth
def watchlist_discord(movie_id):
    """Answer "mention you in the Discord digest when it's playing?" for one
    film: {share: bool, remember: bool} (remember makes it your choice for all)."""
    user = current_user()
    w = Watchlist.query.filter_by(user_id=user.id, movie_id=movie_id).first()
    if not w:
        return jsonify({'error': 'Not on your watchlist'}), 404
    data = request.json or {}
    w.share_discord = bool(data.get('share'))
    if data.get('remember'):
        set_share_pref(user, 'watchlist', 'always' if w.share_discord else 'never')
    db.session.commit()
    return jsonify({'movie_id': movie_id, 'discord_share': watch_shared(w), 'prefs': share_prefs(user)})


@app.route('/api/watchlist')
@require_auth
def get_watchlist():
    import places
    user = current_user()
    rows = Watchlist.query.filter_by(user_id=user.id).all()
    nexts = next_showings({w.movie_id for w in rows}, places.user_cities(user))    # in your cities
    items = []
    for w in rows:
        next_st = nexts.get(w.movie_id)
        items.append({
            'movie': w.movie.to_dict() if w.movie else None,
            'added_at': w.created_at.isoformat() if w.created_at else None,
            'discord_share': watch_shared(w),       # may the Discord digest mention you about it
            'source': w.source,                     # 'letterboxd' = imported
            # Public serializer: the old one listed every club's attendees here.
            'next_showtime': public_showtimes([next_st], user)[0] if next_st else None,
        })
    items.sort(key=lambda i: i['next_showtime']['start_time'] if i['next_showtime'] else '9999')
    return jsonify(items)
