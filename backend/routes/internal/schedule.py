"""What's playing, for the bot: showtimes, Discover, theatres, films,
watchlists, saved searches, account linking and the weekly digest.
"""
import app as core
import accounts
import cities
import listings
import person_cards
import places
import taste
from app import (FRONTEND_URL, Group, Message, Movie, Poll, Showtime, ShowtimeThread,
    Theatre, User, Watchlist, _as_int, _group_showtime_query, _utcnow_naive, app,
    attended_showtime_ids, datetime, db, jsonify, on_discord, poll_scores,
    present_user_ids, public_showtimes, request, share_prefs, split_present, timedelta,
    tmdb_matches, too_many, watch_shared)
from routes.schedule import open_film
from routes.internal.common import _discord_member, club_or_channel, club_people, request_group, request_scope, require_internal, resolve_discord_user
from sharing import kept_out, may_name_plan, sayable


@app.route('/api/internal/films/find')
@require_internal
def internal_films_find():
    """The film picker of `/films film:`: films we list (playing first), then TMDB's —
    [{name, value}] with value 'movie:<id>' or 'tmdb:<id>'."""
    import discover
    q = (request.args.get('q') or '').strip()[:80]
    if len(q) < 2:
        return jsonify([])
    ours = discover.suggest(None, None, q)['films']
    year = lambda x: f" ({x['year']})" if x.get('year') else ''
    out = [{'name': f"{x['title']}{year(x)}{' — playing' if x.get('playing') else ''}", 'value': f"movie:{x['id']}"}
           for x in ours]
    if len(q) >= 3:
        listed = {x['id'] for x in ours}
        for r in tmdb_matches(q, 'bot') or []:
            if r['movie_id'] in listed:
                continue
            out.append({'name': f"{r['title']}{year(r)}", 'value': f"movie:{r['movie_id']}" if r['movie_id'] else f"tmdb:{r['tmdb_id']}"})
    return jsonify([{**o, 'name': o['name'][:100]} for o in out[:25]])


def _film_named(title, who, mine=None):
    """The film a picker's code ('movie:<id>', 'tmdb:<id>') or a typed title means: one of
    `mine` first (a query), then ours, then any film (TMDB's best match, added to ours for `who`)."""
    title = (title or '').strip()
    kind, _, ref = title.partition(':')
    if kind == 'movie' and ref.isdigit():
        return db.session.get(Movie, int(ref))
    if kind == 'tmdb' and ref.isdigit():
        return open_film(int(ref), who)
    if not title:
        return None
    for q in ([mine] if mine is not None else []) + [Movie.query]:
        for words in (title, f'%{title}%'):
            if movie := q.filter(Movie.title.ilike(words)).first():
                return movie
    if mine is None and len(title) >= 3:
        from enrich import search_tmdb
        best = search_tmdb(title)
        return open_film(best['id'], who) if best else None
    return None


@app.route('/api/internal/films/card', methods=['POST'])
@require_internal
def internal_film_card():
    """The film itself, playing or not ({title}: a picker's code, or typed). With {discord_user_id}: `watching`,
    whether it's on their watchlist. Without: nothing about anyone."""
    data = request.json or {}
    who = str(data.get('discord_user_id') or '')
    movie = _film_named(data.get('title'), f'discord {who}')
    if not movie:
        return jsonify({'error': 'Movie not found'}), 404
    me = User.query.filter_by(discord_user_id=who, is_active=True).first() if who.isdigit() else None
    return jsonify({**movie.to_dict(), **({'watching': bool(me and Watchlist.query.filter_by(user_id=me.id, movie_id=movie.id).first())}
                                          if who else {})})


def _listed(group):
    """The showtimes a bot request asks for (listings.matching's filters, as query args)."""
    a = request.args
    return listings.matching(group, start=a.get('start'), end=a.get('end'), search=(a.get('q') or '').strip(),
                             movie_id=a.get('movie_id', type=int), theatre=(a.get('theatre') or '').strip(),
                             tickets=a.get('tickets'), planned=a.get('planned') == '1')


@app.route('/api/internal/showtimes')
@require_internal
def internal_showtimes():
    group = request_scope(people=True)
    limit = min(request.args.get('limit', 200, type=int), 500)
    showtimes = _listed(group).order_by(Showtime.start_time).limit(limit).all()
    public = may_name_plan(group.id, [s.id for s in showtimes]) if request.args.get('public') == '1' else None
    return jsonify([for_discord(s.to_dict(group_id=group.id), group.id, public) for s in showtimes])


@app.route('/api/internal/showtimes/by-day')
@require_internal
def internal_showtimes_by_day():
    """What's on: every day in the window, counted in full, with the rows worth showing."""
    group = request_scope(people=True)
    theatre = (request.args.get('theatre') or '').strip()
    out = listings.by_day(_listed(group), group, public=request.args.get('public') == '1')
    if theatre:
        t = Theatre.query.filter_by(slug=theatre).first()
        found = {(t.name, t.color)} if t else set(_listed(group).with_entities(Theatre.name, Theatre.color).distinct().tuples())
        out['theatre'], out['theatre_color'] = found.pop() if len(found) == 1 else (theatre, None)
    return jsonify(out)


@app.route('/api/internal/showtimes/titles')
@require_internal
def internal_showtime_titles():
    """The films in a window, for the title pickers: all of them count, not only the first day's."""
    return jsonify(listings.titles(_listed(request_scope(people=request.args.get('planned') == '1'))))


def for_discord(d, group_id, public=None):
    """A showtime dict as that club's server may show it: attendees / maybes
    name only members in its server (attendees_more / maybes_more count the
    rest), and reactions are counts only. No club (a server that isn't
    connected, another city's listings): nobody's plans, not even a count.
    `public`: for a card in a channel, who may be named for it there (sharing.may_name_plan's answer)."""
    if not group_id:
        return {**d, 'attendees': [], 'maybes': [], 'attendees_more': 0, 'maybes_more': 0, 'reactions': {}, 'message_count': 0}
    shown, out = present_user_ids(group_id), kept_out(group_id) if public else {}
    if public:
        going = {p['id'] for key in ('attendees', 'maybes') for p in d.get(key) or []}
        shown = shown - (going - {u.id for u in User.query.filter(User.id.in_(going)) if public(u, d['id'])})
    for key in ('attendees', 'maybes'):
        people = d.get(key) or []
        d[key] = [p for p in people if p['id'] in shown]
        d[f'{key}_more'] = len(people) - len(d[key])
    for r in (d.get('reactions') or {}).values():
        r['users'] = [u for u in r.get('users', []) if u['id'] in shown and u['id'] not in out]
    return d


# ─── Discover in Discord (R3b) ───────────────────────────────────────────────
# /films: Find, For you and Surprise me. Anyone can use them; an existing account (never created
# here) personalizes "For you", "Your list" and the you-are-going marks.

def _internal_discover_args():
    discord_id = str(request.args.get('discord_user_id') or '').strip()
    viewer = User.query.filter_by(discord_user_id=discord_id, is_active=True).first() if discord_id.isdigit() else None
    return viewer, request_scope(people=True)


@app.route('/api/internal/discover/options')
@require_internal
def internal_discover_options():
    import discover
    group = request_scope()
    return jsonify({'types': discover.find_types(group),
                    'regions': [{'value': f'region:{k}', 'label': v}
                                for k, v in cities.area_keys(places.club_city(group)).items()]})


@app.route('/api/internal/discover/find')
@require_internal
def internal_discover_find():
    import discover
    viewer, group = _internal_discover_args()          # no club: the city's films (a CityScope)
    a = request.args
    params = discover.find_params(a.get('type'), a.get('where'), a.get('when'), a.get('q'))
    limit = max(1, min(a.get('limit', 8, type=int), 25))
    result = discover.browse(group, viewer, params, limit=limit)
    names = {t.slug: t.short_name or t.name for t in Theatre.query.filter(
        Theatre.slug.in_([x for x in params.get('theatres', '').split(',') if x]))}
    if params.get('theatres'):
        params['_theatre_label'] = ', '.join(names.get(x, x) for x in params['theatres'].split(','))
    result.pop('facets', None)
    result.pop('regions', None)
    return jsonify({**result, 'params': {k: v for k, v in params.items() if not k.startswith('_')},
                    'label': discover.describe(params, result.get('title')),
                    'browse_path': discover.browse_path(params)})


@app.route('/api/internal/foryou')
@require_internal
def internal_foryou():
    """For you: the caller's picks (R13) in the club, with reasons."""
    import discover
    user, err = resolve_discord_user(request.args)
    if err:
        return err
    group = request_scope(people=True)
    params = {**discover.find_params(where=request.args.get('where')), 'shelf': 'for-you',
              'when': request.args.get('when') if request.args.get('when') in discover.WHEN else '2weeks'}
    result = discover.browse(group, user, params, limit=max(1, min(request.args.get('limit', 6, type=int), 10)))
    return jsonify({'films': result['films'], 'total': result['total'], 'taste_set': taste.is_set(user),
                    'when': params['when'], 'browse_path': discover.browse_path(params)})


@app.route('/api/internal/discover/surprise')
@require_internal
def internal_discover_surprise():
    """One film at random (never one of `exclude`); with `movie_id`, that one again, as it was picked."""
    import discover
    viewer, group = _internal_discover_args()
    a = request.args
    params = discover.find_params(where=a.get('where'))
    theatres = {x for x in params.get('theatres', '').split(',') if x} | \
        places.area_slugs(params.get('regions', '').split(','))
    exclude = [_as_int(x) for x in (a.get('exclude') or '').split(',') if _as_int(x)]
    when = a.get('when') if a.get('when') in discover.WHEN else 'tonight'
    pick = discover.surprise(group, viewer, when, exclude, theatres=theatres or None, only=a.get('movie_id', type=int))
    return jsonify(pick or {'error': 'nothing_playing'}), (200 if pick else 404)


@app.route('/api/internal/theatres')
@require_internal
def internal_theatres():
    """Active theatres for the bot's lists and autocomplete: the club's (or, no
    club, the city's) first, then every other active theatre — each says its
    city, so the bot can label other cities' when there's more than one."""
    group = request_scope()
    mine = places.club_slugs(group)
    theatres = places.theatres_in()
    ordered = [t for t in theatres if t.slug in mine] + [t for t in theatres if t.slug not in mine]
    city = places.club_city(group)
    return jsonify({'theatres': [{**t.to_dict(), 'yours': t.slug in mine} for t in ordered],
                    'multi': places.multi_city(), 'city': city,
                    'areas': [{'key': k, 'label': v, 'city': c.slug} for c in cities.CITIES for k, v in cities.area_keys(c.slug).items()]})


@app.route('/api/internal/announced')
@require_internal
def internal_announced():
    """What's on, coming soon: films announced with a date whose
    tickets aren't on sale yet, in a window (start/end, YYYY-MM-DD), at the
    club's theatres or one (`theatre`, a slug)."""
    import discover
    group = request_scope()
    a = request.args
    params = {'tickets': 'soon', 'theatres': a.get('theatre'), 'from': a.get('start'), 'to': a.get('end')}
    return jsonify(discover.announced_matching(group, params))


@app.route('/api/internal/theatre')
@require_internal
def internal_theatre():
    """A theatre's card: where it is, what's on this week, the
    caller's For you picks there (if they've set a taste) and what members
    noted about its screenings lately (when the club has notes on)."""
    import discover
    import notes
    t = Theatre.query.filter_by(slug=request.args.get('slug') or '').first()
    if not t or t.is_active is False:
        return jsonify({'error': 'Theatre not found'}), 404
    viewer, group = _internal_discover_args()
    week = discover.browse(group, viewer, {'theatres': t.slug, 'when': 'week', 'sort': 'soonest'}, limit=8)
    mine = (discover.browse(group, viewer, {'theatres': t.slug, 'when': '2weeks', 'shelf': 'for-you'}, limit=3)['films']
            if viewer and taste.is_set(viewer) else [])
    now = places.now_at(t)
    month = Showtime.query.filter(Showtime.theatre_id == t.id, Showtime.start_time >= now,
                                  Showtime.start_time <= now + timedelta(days=30),
                                  Showtime.is_cancelled.isnot(True))
    return jsonify({**t.to_dict(),
                    'films_month': month.with_entities(db.func.count(db.distinct(Showtime.movie_id))).scalar() or 0,
                    'week': week['films'], 'week_total': week['total'], 'announced': week.get('announced') or [],
                    'for_you': mine, 'notes': notes.theatre(group, t.id),
                    'week_path': discover.browse_path({'theatres': t.slug, 'when': 'week'})})


@app.route('/api/internal/showtime-facets')
@require_internal
def internal_showtime_facets():
    """Distinct dates + theatres available for the current filter selection,
    for the lists on a film's screen and `/films`'s suggestions (a film's dates and theatres).
    Computed with DISTINCT so it's complete and cheap regardless of volume.
    Optional filters: q (movie title), theatre (slug), start/end (ISO)."""
    group = request_scope()
    now = places.club_now(group)
    q = _group_showtime_query(group)

    start = request.args.get('start')
    end = request.args.get('end')
    q = q.filter(Showtime.start_time >= (datetime.fromisoformat(start) if start else now))
    q = q.filter(Showtime.start_time <= (datetime.fromisoformat(end) if end
                                         else now + timedelta(days=60)))
    title = (request.args.get('q') or '').strip()
    kind, _, ref = title.partition(':')
    if kind == 'movie' and ref.isdigit():                # picked from the list
        q = q.filter(Showtime.movie_id == int(ref))
    elif title:
        q = q.filter(Movie.title.ilike(f'%{title}%'))
    theatre = (request.args.get('theatre') or '').strip()
    if theatre:
        q = q.filter(Theatre.slug == theatre)

    date_rows = q.with_entities(db.func.date(Showtime.start_time)).distinct().all()
    dates = sorted({r[0] for r in date_rows if r[0]})

    th_rows = q.with_entities(Theatre.slug, Theatre.short_name, Theatre.name).distinct().all()
    theatres, seen = [], set()
    for slug, short, name in th_rows:
        if slug in seen:
            continue
        seen.add(slug)
        theatres.append({'slug': slug, 'name': name, 'short_name': short or name})
    theatres.sort(key=lambda t: (t['name'] or '').lower())

    return jsonify({'dates': dates, 'theatres': theatres})


DIGEST_RETAG_AFTER = timedelta(days=14)  # tag someone about a watchlisted film at most fortnightly


def digest_recap(group, members, now):
    """Last week in a line or two: check-ins, the most-discussed screening,
    and any poll that was scored."""
    week_ago = now - timedelta(days=7)
    recent = {s.id: s for s in _group_showtime_query(group)
              .filter(Showtime.start_time >= week_ago, Showtime.start_time < now)}
    per_film, checkins = {}, 0
    for uid in members or []:
        for sid in attended_showtime_ids(uid, {group.id}) & recent.keys():
            checkins += 1
            per_film.setdefault(recent[sid].movie.title, set()).add(uid)
    top = max(per_film.items(), key=lambda kv: len(kv[1])) if per_film else None
    talk = (db.session.query(Message.showtime_id, db.func.count(Message.id))
            .filter(Message.group_id == group.id, Message.created_at >= _utcnow_naive() - timedelta(days=7))
            .group_by(Message.showtime_id).order_by(db.func.count(Message.id).desc()).first())
    discussed = None
    if talk and talk[1] >= 3:
        st = db.session.get(Showtime, talk[0])
        thread = ShowtimeThread.query.filter_by(showtime_id=talk[0], group_id=group.id).first()
        discussed = {'title': st.movie.title, 'comments': talk[1], 'url': thread.url if thread else None}
    poll = (Poll.query.filter(Poll.group_id == group.id, Poll.status == 'scored',
                              Poll.scored_at >= _utcnow_naive() - timedelta(days=7))
            .order_by(Poll.scored_at.desc()).first())
    board = poll_scores(poll) if poll else []
    return {'checkins': checkins, 'films': len(per_film),
            'top_film': {'title': top[0], 'count': len(top[1])} if top and len(top[1]) > 1 else None,      # (count: people)
            'discussed': discussed,
            'poll': {'title': poll.title, 'kernels': board[0]['kernels'],
                     'winner': board[0]['user'].name if sayable(board[0]['user'], group.id) else None}
            if board else None}


@app.route('/api/internal/digest')
@require_internal
@club_or_channel
def internal_digest():
    """The weekly digest's sections, computed here so the bot gets a small,
    already-trimmed payload. Each film appears in plans or in at most one of the sections:
      whos_going      — screenings in the window with group RSVPs
      plans           — films PLAN_MIN_WATCHERS+ members want, nobody's going to yet (`once`: it only plays once)
      sections        — [{key, title, rows, more, path, see, here}] (digest_sections.py: what's rare, opening or on its last showing, and
                        ones that take turns; `path`: its place on the site, `see`: what a link there says,
                        `here`: whether all of its films are there), in `layout` 'kinds' or 'days'; `kinds`: which ones they are
      last_chance     — every film's final showing, when its theatre's schedule clearly runs on
      watchlist       — watchlisted films playing, with their watchers (`fresh`: taggable)
      open_polls, recap (last week), new_on_calendar (schedule-drop counts per theatre)
      repertory       — how many screenings of older films there are, and where (None: a film's year isn't known)
      said            — which line the last one opened with (the bot's wording.py), so this one has another."""
    import digest
    import discover
    import poll_sheets
    days = request.args.get('days', 7, type=int)
    group = request_scope()
    now = places.club_now(group)
    digest.publish_due()                 # the site's copy (Feed, bell) goes out with the bot's
    _showtime_brief = digest.showtime_brief

    # The films come from the Discover engine (R9a): the same rules as its shelves.
    films, picks, said = digest.week(group, now, days)
    by_movie = {mid: f.shows for mid, f in films.items()}
    showtimes = sorted((s for f in films.values() for s in f.shows), key=lambda s: s.start_time)
    members = ({m.user_id for m in group.memberships if m.status == 'active'} if group else None)

    # Names are only members in the club's server (and, for watchlists, only
    # if they let the digest mention them); everyone else is a *_more count.
    whos_going, may = [], may_name_plan(group.id, [s.id for s in showtimes])
    for s in showtimes:
        going = [r.user for r in s.rsvps
                 if r.status == 'going' and r.user and r.group_id == group.id]
        if going:
            shown, more = split_present(going, group.id)
            told = [u for u in shown if may(u, s.id)]            # (the rest haven't said so there themselves: they're counted)
            shown, more = told, more + len(shown) - len(told)
            whos_going.append({**_showtime_brief(s), 'going': [u.name for u in shown], 'going_more': more})

    import notify
    retag_before = _utcnow_naive() - DIGEST_RETAG_AFTER
    watchers_by_movie = {}
    for w in (Watchlist.query.filter(Watchlist.movie_id.in_(by_movie)).all() if by_movie else []):
        if w.user and w.user.is_active and (members is None or w.user_id in members):
            alerts = notify.watch_alerts(w)      # an imported film they didn't want alerts for: counted only
            watchers_by_movie.setdefault(w.movie_id, []).append({
                'watchlist_id': w.id, 'name': w.user.name,
                'discord_user_id': w.user.discord_user_id,
                'fresh': alerts and (not w.last_notified_at or w.last_notified_at < retag_before),
                'shown': alerts and watch_shared(w, group.id),
            })

    def watchers_out(ws):
        """Watchers the digest may name; the rest are counted, and fresh ones
        are still marked (and emailed) when the digest goes out."""
        shown = [{k: w[k] for k in ('watchlist_id', 'name', 'discord_user_id', 'fresh')} for w in ws if w['shown']]
        return shown, len(ws) - len(shown), [w['watchlist_id'] for w in ws if not w['shown'] and w['fresh']]

    # Everything on, whether or not it's on sale: what's said about a film's only showing, or a quiet week, is about these.
    listed = _group_showtime_query(group).filter(Showtime.start_time > now, Showtime.start_time < now + timedelta(days=days)).all()
    came_out = lambda s: (s.movie.release_year or '').strip()
    old = [s for s in listed if came_out(s).isdigit() and int(came_out(s)) <= now.year - discover.REPERTORY_AGE]
    repertory = None if not all(came_out(s).isdigit() for s in listed) else {
        'count': len(old), 'theatres': sorted({s.theatre.short_name or s.theatre.name for s in old})}

    plans = []
    for f, s, _ in picks['plans']:
        shown, more, _ = watchers_out(watchers_by_movie.get(f.movie.id, []))
        plans.append({**_showtime_brief(s), 'wanters': [w['name'] for w in shown], 'wanters_more': more,
                      'once': sum(1 for x in listed if x.movie_id == s.movie_id) == 1})

    planned = {p['showtime_id'] for p in plans}
    watchlist = []
    for mid, ws in watchers_by_movie.items():
        shown, more, quiet = watchers_out(ws)
        watchlist.append({**_showtime_brief(by_movie[mid][0]), 'watchers': shown, 'more': more,
                          'quiet_ids': quiet, 'planned': by_movie[mid][0].id in planned})
    watchlist.sort(key=lambda item: item['start_time'])

    import links
    open_polls = ([{**p.to_dict(), 'path': links.path(p)} for p in Poll.query.filter_by(group_id=group.id, status='open')]
                  if group else [])

    return jsonify({
        'group_name': group.name if group else None,
        'enabled': bool(group and group.digest_enabled),   # off: the bot only previews it
        'posted': digest.went_up(group, now),              # this week's is in the channel already
        'days': days,
        'whos_going': whos_going,
        'plans': plans,
        **said,
        'last_chance': [_showtime_brief(s) for _, s, _ in picks['last_chance']],
        'watchlist': watchlist,
        'open_polls': open_polls,
        'recap': digest_recap(group, members, now) if group else None,
        'new_on_calendar': digest.new_on_calendar(days, group),
        'repertory': repertory,
        'said': digest.last_line(group) if group else None,
        'posters': poll_sheets.of_films([x['movie_id'] for x in (*plans, *(film for s in said['sections'] for row in s['rows'] for film in (row, row.get('then')) if film), *whos_going)]),
    })


@app.route('/api/internal/digest/delivered', methods=['POST'])
@require_internal
def internal_digest_delivered():
    """Called once the weekly digest has been posted with these watchlist
    entries tagged: marks them notified (no re-tag for two weeks) and emails
    watchers the digest didn't name (not on Discord, or not shared) the same news.
    `line`: which one it opened with (digest.last_line). `message_id`, `channel_id`: where Monday's own is (bot_posts.last_ones)."""
    import bot_posts
    import digest
    import notify
    if 'line' in (request.json or {}):
        digest.keep_line(request_group(), request.json['line'])
    if (request.json or {}).get('message_id'):
        club_ = db.session.get(Group, request_group() or 0)
        bot_posts.went_up(request_group(), 'digest', digest.week_of(places.club_now(club_)).isoformat(), request.json['message_id'], request.json.get('channel_id'))
    ids = [i for i in (request.json or {}).get('watchlist_ids') or [] if isinstance(i, int)]
    now, group = _utcnow_naive(), db.session.get(Group, request_group() or 0)
    by_user = {}
    for w in (Watchlist.query.filter(Watchlist.id.in_(ids)).all() if ids else []):
        w.last_notified_at = now
        if w.user and w.user.email and not watch_shared(w, request_group()) and w.movie \
                and notify.prefs(w.user)['channels']['email']:
            by_user.setdefault(w.user.id, (w.user, []))[1].append(w.movie)
    db.session.commit()

    for user, movies in by_user.values():
        soonest = {}
        for s in _group_showtime_query(group).filter(Showtime.movie_id.in_([m.id for m in movies]), Showtime.start_time > places.club_now(group)).order_by(Showtime.start_time):
            soonest.setdefault(s.movie_id, f"{notify._when(s.start_time.isoformat())} at {s.theatre.short_name or s.theatre.name}")
        core.send_email(user.email, 'Your watchlist is playing this week', core.email_page(core.email_rows([
            {'headline': m.title, 'detail': soonest.get(m.id), 'url': f'{FRONTEND_URL}/films/{m.id}', 'poster_url': m.poster_url} for m in movies])
            + core.email_button(FRONTEND_URL, 'See showtimes')))
    return jsonify({'marked': len(ids), 'emailed': len(by_user)})


LINK_TRIES = 30            # codes one Discord account may try in an hour (each is looked at twice, then used)


@app.route('/api/internal/link/verify', methods=['POST'])
@require_internal
def internal_link_verify():
    """{code, discord_user_id, discord_username}: that Discord account is the site account's the code is from. With `look`, only whose it is:
    {user, from: the site account it's linked to now, or None}. A code somebody else gave you would hand them what you did here."""
    data = request.json or {}
    code = (data.get('code') or '').strip().upper()
    discord_user_id = str(data.get('discord_user_id') or '').strip()
    if not code or not discord_user_id:
        return jsonify({'error': 'code and discord_user_id required'}), 400
    if too_many('link code', discord_user_id, LINK_TRIES):            # a code opens an account: no guessing
        return jsonify({'error': 'Too many tries. Wait an hour, then make a new code on the site.'}), 429

    user = User.query.filter_by(discord_link_code=code).first()
    if not user:
        return jsonify({'error': 'Invalid code'}), 404
    if not user.discord_link_code_expires or user.discord_link_code_expires < _utcnow_naive():
        return jsonify({'error': 'Code expired. Make a new one on the site'}), 410

    # One site account per Discord account. A Discord-only account (made by
    # using the bot first) merges into this one; another site account just
    # loses the link.
    other = User.query.filter_by(discord_user_id=discord_user_id).first()
    if data.get('look'):
        linked = other if other and other.id != user.id and other.email else None
        return jsonify({'user': {'id': user.id, 'name': user.name, 'since': user.created_at.isoformat() if user.created_at else None},
                        'from': linked and linked.name})
    if other and other.id != user.id:
        if other.email is None:
            accounts.merge(user, other)
        else:
            other.discord_user_id = None
            db.session.flush()

    user.discord_user_id = discord_user_id
    user.discord_username = (data.get('discord_username') or user.discord_username or '')[:40] or None
    user.discord_link_code = None
    user.discord_link_code_expires = None
    db.session.commit()
    __import__('joining').come_in(user)
    return jsonify({'user': {'id': user.id, 'name': user.name}})


@app.route('/api/internal/watch', methods=['POST'])
@require_internal
def internal_watch():
    """The watchlist from Discord: + Watchlist on a film's card (`action` 'toggle', the
    default), or 'add' / 'remove'. `title` as _film_named reads it; to remove, one on their
    list if one fits. `was_on` says whether it was there at all."""
    data = request.json or {}
    user, err = resolve_discord_user(data)
    if err:
        return err
    action = (data.get('action') or 'toggle').lower()
    mine = Movie.query.join(Watchlist, Watchlist.movie_id == Movie.id).filter(Watchlist.user_id == user.id)
    movie = _film_named(data.get('title'), user.id, mine if action == 'remove' else None)
    if not movie:
        return jsonify({'error': 'Movie not found'}), 404

    # Digest pings are opt-in too: your "watchlist" choice decides (asked below).
    # A film from Letterboxd that's added here becomes yours (re-imports leave
    # it); one removed here stays off (letterboxd.removed_here).
    import letterboxd
    existing = Watchlist.query.filter_by(user_id=user.id, movie_id=movie.id).first()
    if action == 'add':
        if not existing:
            db.session.add(Watchlist(user_id=user.id, movie_id=movie.id))
        elif existing.source == 'letterboxd':
            existing.source = None
        watching = True
    elif action == 'remove':
        if existing:
            db.session.delete(existing)
        letterboxd.removed_here(user.id, movie.id)
        watching = False
    else:  # toggle
        if existing:
            db.session.delete(existing)
            letterboxd.removed_here(user.id, movie.id)
            watching = False
        else:
            db.session.add(Watchlist(user_id=user.id, movie_id=movie.id))
            watching = True
    import notify
    alert_prompt = watching and notify.ask_once(user, 'alerts')
    db.session.commit()
    return jsonify({'movie_title': movie.title, 'watching': watching, 'was_on': existing is not None, 'user_name': user.name,
                    'alert_prompt': alert_prompt, 'digest_choice': share_prefs(user)['watchlist']})


@app.route('/api/internal/watchlist')
@require_internal
def internal_watchlist():
    """A member's watchlist (+ each movie's next upcoming showtime), for
    Watchlist on /profile. Defaults to the caller; any active
    member is viewable (member_id, or member_discord_id).
    Optional start/end (ISO) keep only movies with a showtime in that window."""
    member_id = request.args.get('member_id', type=int)
    if (member_id or request.args.get('member_discord_id')) and (err := club_people(request_group())):
        return err
    if member_id:
        target = db.session.get(User, member_id)
        if not on_discord(target, request_group()):     # someone else's: only members in this club's server
            target = None
    elif request.args.get('member_discord_id'):   # Watchlist on someone's /profile
        target = _discord_member(request.args['member_discord_id'], request_group())
    else:
        target, err = resolve_discord_user(request.args)
        if err:
            return err
    if not target or not target.is_active:
        return jsonify({'error': 'Member not found'}), 404

    start = request.args.get('start')
    end = request.args.get('end')
    start_dt = datetime.fromisoformat(start) if start else None
    end_dt = datetime.fromisoformat(end) if end else None
    group = db.session.get(Group, request_group() or 0)
    return jsonify({'owner': target.name, 'items': watchlist_items(target, Watchlist.query.filter_by(user_id=target.id).all(), start_dt, end_dt),
                    'may_post': person_cards.may_post(target, group, 'watchlist')})


def watchlist_items(target, rows, start_dt=None, end_dt=None):
    """These of someone's watchlist, each with its next showing, soonest first."""
    in_cities = places.user_cities(target)          # their cities' showings only
    items = []
    for w in rows:
        if not w.movie:
            continue
        q = (Showtime.query.join(Theatre, Showtime.theatre_id == Theatre.id)
             .filter(Showtime.movie_id == w.movie_id, Theatre.city.in_(in_cities),
                     Showtime.is_cancelled.isnot(True)))
        q = q.filter(Showtime.start_time > start_dt) if start_dt else places.upcoming(q)
        if end_dt:
            q = q.filter(Showtime.start_time <= end_dt)
        next_st = q.order_by(Showtime.start_time).first()
        if (start_dt or end_dt) and not next_st:
            continue  # a window was requested and this movie has nothing in it
        items.append({
            'title': w.movie.title,
            'year': w.movie.release_year,
            'movie_id': w.movie_id,
            'source': w.source,                       # 'letterboxd' = imported (marked 📓)
            'next_showtime': public_showtimes([next_st])[0] if next_st else None,   # no names needed
        })
    return sorted(items, key=lambda i: i['next_showtime']['start_time'] if i['next_showtime'] else '9999')


@app.route('/api/internal/searches', methods=['POST'])
@require_internal
def internal_save_search():
    """Alert me, under what Find found: save that search (the site's saved searches,
    R10a) — alerts come when a theatre books a film that fits, by the ways
    you've chosen (nothing unless you have)."""
    import notify
    data = request.json or {}
    user, err = resolve_discord_user(data)
    if err:
        return err
    s, now_fitting, error = notify.save_search(user, data.get('params') or {}, _as_int(data.get('group_id')))
    if error:
        return jsonify({'error': error}), 400
    alert_prompt = notify.ask_once(user, 'alerts')
    db.session.commit()
    p = notify.prefs(user)
    return jsonify({'search': notify.search_dict(s), 'fitting_now': now_fitting, 'alert_prompt': alert_prompt,
                    'dm': p['channels']['discord'] and p['types']['searches']})
