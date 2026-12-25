"""Personal alerts (R8): what they are, where each person gets them, and
sending them.

Every alert is a Notification row: the bell shows them all. Where else one
goes is decided when it's made, from the person's one notification setting:
Discord DM (the bot sends those), email (sent here) and push. All of those
are opt-in: nothing leaves the site until the person says so — they're asked
once, at the first moment it matters (`ask_once`). Alerts made
during a scrape wait for the run to finish (`release`), so a person gets one
DM / email per run listing everything new, not one per film.
"""
import json
from datetime import datetime, timedelta

# Alert types: (its name, when it comes). Both settings pages (the site's Alerts, and Alerts in /profile) say them from here.
TYPES = {
    'showings': ('One on your watchlist is booked', 'Or announced. Once for each film, not for every new time.'),
    'on_sale': ('Tickets go on sale', 'For films on your watchlist that were only announced.'),
    'favorites': ('A favorite’s film is booked', 'One of your favorite films, or anything by the people in Taste.'),
    'searches': ('A film fits a saved search', 'Save one on Browse, with Alert me.'),
    'attendance': ('Ask me “Did you make it?”', 'A Discord DM the day after something you were going to. This one comes even with DMs off above.'),
    # Your club: the Monday digest (digest.py) — only in clubs that have it on
    'digest': ('The Monday digest', 'Bell: a note when it’s up. Everywhere: it’s sent to you as well.'),
    'digest_out': ('The Monday digest, sent to you', 'Everywhere, in the one choice for the digest (DIGEST).'),
    # Games (R14, game_posts.py) — only in clubs with the game on
    'trivia_daily': ('The question of the day', 'When it’s up, around 9 AM.'),
    'trivia_result': ('Yesterday’s answer', 'Whether you got it, and how the club did.'),
    'bingo_card': ('A new bingo card', 'On the 1st, with the month’s squares.'),
    'bingo_win': ('Your bingo line or full card', 'With the kernels it paid.'),
    'challenge_invite': ('Someone challenges you', 'Or your tournament match is ready.'),
    'poll_result': ('How a poll came out', 'Your kernels and your place.'),
    'challenge_result': ('How a challenge came out', 'One you played or backed, and when somebody backs you.'),
    'challenge_open': ('New challenges to watch', 'When members start one the club can see.'),
    'reviews': ('Something is waiting for your OK', 'The question of the day or the bingo card, where the club says Ask first, or an answer somebody says a puzzle should have taken.'),
    # Running a club (R15): an email per join request (admins always get one)
    'join_requests': ('Someone asks to join', 'An email with a button to answer it, whatever you chose above. The club’s admins always get one.'),
}
# How Settings → Alerts groups them (7g), in this order. (digest_out is part of the digest's one choice.)
TYPE_GROUPS = (('films', 'Films you want', ('showings', 'on_sale', 'favorites', 'searches')),
               ('going', 'Going out', ('attendance',)),
               ('club', 'Your club', ('digest', 'trivia_daily', 'trivia_result', 'bingo_card', 'bingo_win', 'challenge_invite')),
               ('bell', 'Only ever in the bell', ('poll_result', 'challenge_result', 'challenge_open')),
               ('running', 'Running the club', ('reviews', 'join_requests')))
# Switches only for people who run a club: {type: the roles it's for}.
RUNNERS = {'reviews': ('organizer', 'admin'), 'join_requests': ('organizer',)}
# The Monday digest is one choice, kept as two switches: whether there's a note in the bell, and whether it's sent out too.
DIGEST = {'off': {'digest': False, 'digest_out': False}, 'bell': {'digest': True, 'digest_out': False}, 'all': {'digest': True, 'digest_out': True}}
CHANNELS = ('discord', 'email', 'push')
# A DM can be stopped from the DM itself ("Stop these DMs"), one kind at a time, and sent again from there or under Alerts. The bell and
# the other channels go on having it. A notification's `kind` is one of TYPES, or here:
TYPE_OF = {'announced': 'showings', 'favorite': 'favorites', 'search': 'searches', 'game_review': 'reviews', 'answer_ask': 'reviews', 'tournament_invite': 'challenge_invite',
           'tournament_match': 'challenge_invite'}
# DMs that aren't alerts, with nothing to switch on: they're only in Alerts once they've been stopped.
OTHER_DMS = {'server': 'Something I can’t do in your server', 'owner': 'Notes for the site’s owner'}
REALERT_AFTER = timedelta(days=3)         # a theatre's listing flickering doesn't re-alert
RELEASE_AFTER = timedelta(minutes=30)     # a crashed scrape run still gets its alerts out
EMAIL_RETRY_FOR = timedelta(days=3)       # an email the mail server refused is old news after this


def _now():
    return datetime.utcnow()


def _raw(user):
    try:
        raw = json.loads(user.notify_prefs or '{}')
    except ValueError:
        raw = {}
    return raw if isinstance(raw, dict) else {}


def available(user):
    """Which channels this account can use at all (push: a device turned it on)."""
    from app import PushSubscription
    push = bool(user.id) and PushSubscription.query.filter_by(user_id=user.id).first() is not None
    return {'discord': bool(user.discord_user_id), 'email': bool(user.email), 'push': push}


# Off until chosen: no DM, email or push, and no "Did you make it?" DMs.
# Watchlist alerts still land in the site's bell (it never sends anything).
DEFAULT_TYPES = {'showings': True, 'on_sale': True, 'attendance': False, 'searches': True, 'favorites': True,
                 'trivia_daily': False, 'trivia_result': False, 'bingo_card': False, 'bingo_win': True, 'reviews': True,
                 'join_requests': False, 'digest': True, 'digest_out': False, 'poll_result': True,
                 'challenge_invite': True, 'challenge_result': True, 'challenge_open': False}


def prefs(user):
    """{'channels': {discord, email, push}, 'types': {...}} — your choices;
    anything you haven't chosen is off (types: see DEFAULT_TYPES)."""
    raw, can = _raw(user), available(user)
    chosen = raw.get('channels') or {}
    channels = {c: bool(chosen.get(c, False)) and can[c] for c in CHANNELS}
    types = {t: bool((raw.get('types') or {}).get(t, DEFAULT_TYPES[t])) for t in TYPES}
    return {'channels': channels, 'types': types}


def type_of(kind):
    return TYPE_OF.get(kind, kind)


def dm_name(type_):
    return TYPES[type_][0] if type_ in TYPES else OTHER_DMS.get(type_, 'DMs like this')


def stopped(user):
    """The kinds of DM they've stopped (stop_dms)."""
    return [t for t in _raw(user).get('no_dms') or [] if t in TYPES or t in OTHER_DMS]


def dms_go_to(discord_id, type_):
    """Whether whoever this is on Discord still takes the bot's DMs about `type_`."""
    from app import User
    user = User.query.filter_by(discord_user_id=str(discord_id)).first() if discord_id else None
    return not user or type_ not in stopped(user)


def _stop_dms(user, raw, type_, stop):
    """One kind, stopped or sent again: into `raw`. What hasn't gone out yet doesn't."""
    from app import Notification
    if type_ == 'attendance':                              # only ever a DM: its switch is all there is to it
        raw.setdefault('types', {})[type_] = not stop
        return
    kept = [t for t in raw.get('no_dms') or [] if t != type_]
    raw['no_dms'] = [*kept, type_] if stop else kept
    if stop:
        for n in Notification.query.filter(Notification.user_id == user.id, Notification.discord_at.is_(None), Notification.channels.like('%discord%')):
            if type_of(n.kind) == type_:
                n.channels = ','.join(c for c in n.channels.split(',') if c != 'discord')


def ask_once(user, key):
    """True the first time something could notify this person about `key`
    ('alerts': watchlist news; 'attendance': "Did you make it?" DMs) — the
    moment to ask them. Remembered, so it's asked once; caller commits."""
    raw = _raw(user)
    if (raw.get('asked') or {}).get(key):
        return False
    raw.setdefault('asked', {})[key] = True
    user.notify_prefs = json.dumps(raw)
    return True


def types_for(roles):
    """The switches for somebody with these roles in their clubs, as the settings list them: [{key, label, hint, group, group_label}]."""
    return [{'key': k, 'label': TYPES[k][0], 'hint': TYPES[k][1], 'group': key, 'group_label': label}
            for key, label, types in TYPE_GROUPS for k in types if k not in RUNNERS or set(roles) & set(RUNNERS[k])]


def digest_choice(user):
    """'off', 'bell' or 'all' (DIGEST): the note is what it hangs on, so without it nothing's sent either."""
    on = prefs(user)['types']
    return 'off' if not on['digest'] else 'all' if on['digest_out'] else 'bell'


def set_prefs(user, data):
    """Save the parts of {'channels': {...}, 'types': {...}, 'digest': one of DIGEST, 'zips_quiet': bool, 'dms': {type: bool}} that were sent."""
    raw, was = _raw(user), prefs(user)['types']
    if isinstance((data or {}).get('zips_quiet'), bool) and user.discord_user_id:
        set_zips_quiet(user.discord_user_id, data['zips_quiet'])
    if (data or {}).get('digest') in DIGEST:
        data = {**data, 'types': {**(data.get('types') or {}), **DIGEST[data['digest']]}}
    for key, allowed in (('channels', CHANNELS), ('types', tuple(TYPES))):
        for k, v in ((data or {}).get(key) or {}).items():
            if k in allowed and isinstance(v, bool):
                raw.setdefault(key, {})[k] = v
                if key == 'types' and v and not was[k]:            # switched on again: by DM too
                    _stop_dms(user, raw, k, False)
    for k, v in ((data or {}).get('dms') or {}).items():
        if (k in TYPES or k in OTHER_DMS) and isinstance(v, bool):
            _stop_dms(user, raw, k, not v)
    user.notify_prefs = json.dumps(raw)


# Whoever puts their Letterboxd file in a channel, where everybody can download it, is told in a DM, until they've had enough.
# Kept by their Discord id (they may have no account here): "never", or when they were last told.
def zips_key(discord_id):
    return f'zip-told:{discord_id}'[:60]


def zips_quiet(discord_id):
    """Whether they've said not to be told again."""
    from app import BotSetting, db
    kept = db.session.get(BotSetting, zips_key(discord_id))
    return bool(kept) and kept.value == 'never'


def set_zips_quiet(discord_id, quiet):
    """The caller commits. (Asked to be told again, that's from the next one on, a month after the last at the soonest.)"""
    from app import BotSetting, db
    if quiet != zips_quiet(discord_id):
        db.session.merge(BotSetting(key=zips_key(discord_id), value='never' if quiet else _now().isoformat()))


def wants(user, kind):
    return prefs(user)['types'].get(kind, True)


def wants_dm(user, kind):
    """May the bot DM this person about `kind`? "Did you make it?" is its own
    yes (it's only ever a DM); alerts follow the Discord DM channel."""
    p = prefs(user)
    if kind == 'attendance':
        return p['types']['attendance'] and bool(user.discord_user_id)
    return p['types'].get(kind, True) and p['channels']['discord'] and kind not in stopped(user)


def _make(db, Notification, user, kind, movie_id, theatre_id, payload, ready=False, channels=None):
    """`ready`: send at once (games, R14) rather than with the scrape run's bundle.
    `channels`: where besides the bell, if not the person's usual places (() — the bell only)."""
    p, no_dm = prefs(user), type_of(kind) in stopped(user)
    chosen = [c for c in CHANNELS if p['channels'][c] and (channels is None or c in channels) and not (c == 'discord' and no_dm)]
    db.session.add(Notification(user_id=user.id, kind=kind, movie_id=movie_id, theatre_id=theatre_id,
                                payload_json=json.dumps(payload), ready_at=_now() if ready else None,
                                channels=','.join(chosen)))


def _near(theatre):
    """A check: is `theatre` in one of this person's cities (their clubs' and
    their own)? Nobody hears about bookings in a city they're not in."""
    import places
    city, known = places.city_of(theatre), {}

    def check(user):
        if user.id not in known:
            known[user.id] = city in places.user_cities(user)
        return known[user.id]
    return check


def alert_new_showings(theatre, new_future, had_upcoming):
    """Called by the scraper's sync (before its commit): a film on someone's
    watchlist was just booked at `theatre` — it has new upcoming showings
    there and had none before (`had_upcoming`: movie ids already upcoming at
    this theatre). Its ongoing run adding more times isn't news."""
    from app import db, Notification, Watchlist
    booked = {}
    for s in new_future:
        if s.movie_id not in had_upcoming:
            booked.setdefault(s.movie_id, []).append(s)
    if not booked:
        return 0
    recent = {(n.user_id, n.movie_id) for n in Notification.query.filter(
        Notification.kind == 'showings', Notification.theatre_id == theatre.id,
        Notification.movie_id.in_(booked), Notification.created_at > _now() - REALERT_AFTER)}
    made, near = 0, _near(theatre)
    for w in Watchlist.query.filter(Watchlist.movie_id.in_(booked)).all():
        if not w.user or (w.user_id, w.movie_id) in recent or not wants(w.user, 'showings') or not watch_alerts(w) \
                or not near(w.user):
            continue
        shows = sorted(booked[w.movie_id], key=lambda s: s.start_time)
        m = shows[0].movie
        formats = sorted({s.format_label for s in shows if s.format_label})
        _make(db, Notification, w.user, 'showings', w.movie_id, theatre.id, {
            'title': m.title, 'year': m.release_year, 'poster_url': m.poster_url,
            'theatre': theatre.name, 'theatre_slug': theatre.slug,
            'first': shows[0].start_time.isoformat(), 'count': len(shows), 'formats': formats[:3]})
        made += 1
    return made


def alert_favorites(theatre, new_future, had_upcoming):
    """R13: like alert_new_showings, for Your taste — a theatre just booked a
    favorite film of someone's, or one by a person they love. Not when the
    watchlist alert already told them (same film, same theatre)."""
    import taste
    from app import db, Notification, TasteItem
    booked = {}
    for s in new_future:
        if s.movie_id not in had_upcoming:
            booked.setdefault(s.movie_id, []).append(s)
    if not booked:
        return 0
    told = {(n.user_id, n.movie_id) for n in Notification.query.filter(
        Notification.kind.in_(('showings', 'favorite')), Notification.theatre_id == theatre.id,
        Notification.movie_id.in_(booked), Notification.created_at > _now() - REALERT_AFTER)}
    because = {}                                  # (user, movie) -> why
    for i in TasteItem.query.filter(TasteItem.kind == 'movie', TasteItem.movie_id.in_(booked)):
        because.setdefault((i.user_id, i.movie_id), 'a favorite of yours')
    credits = {}                                  # movie -> {(person, role): name} — one person can hold several roles
    for mid, shows in booked.items():
        credits[mid] = {(key, kind): label for key, label, kind in taste._people_of(shows[0].movie)}
    keys = {k for c in credits.values() for k, _ in c}
    for i in TasteItem.query.filter(TasteItem.kind.in_(taste.PEOPLE), TasteItem.key.in_(keys)) if keys else []:
        for mid, c in credits.items():
            if (i.key, i.kind) in c:
                because.setdefault((i.user_id, mid), f'{c[(i.key, i.kind)]} ({i.kind})')
    made, near = 0, _near(theatre)
    for (uid, mid), why in because.items():
        if (uid, mid) in told:
            continue
        user = db.session.get(__import__('app').User, uid)
        if not user or not user.is_active or not wants(user, 'favorites') or not near(user):
            continue
        shows = sorted(booked[mid], key=lambda s: s.start_time)
        m = shows[0].movie
        _make(db, Notification, user, 'favorite', mid, theatre.id, {
            'title': m.title, 'year': m.release_year, 'poster_url': m.poster_url, 'because': why,
            'theatre': theatre.name, 'theatre_slug': theatre.slug, 'first': shows[0].start_time.isoformat(),
            'count': len(shows), 'formats': sorted({s.format_label for s in shows if s.format_label})[:3]})
        made += 1
    return made


def watch_alerts(w):
    """Does this watchlist entry alert its owner? One imported from Letterboxd
    only if they said yes when they imported (opt-in: not asked = no)."""
    return w.source != 'letterboxd' or bool(w.user and w.user.letterboxd_watch_alerts)


def _watchers(Watchlist, movie_ids, kind, theatre):
    near = _near(theatre)
    return [w for w in (Watchlist.query.filter(Watchlist.movie_id.in_(movie_ids)).all() if movie_ids else [])
            if w.user and wants(w.user, kind) and watch_alerts(w) and near(w.user)]


def alert_announced(theatre, announcements):
    """R8b: a theatre announced films on people's watchlists (tickets later)."""
    from app import db, Notification, Watchlist
    by_movie = {a.movie_id: a for a in announcements}
    for w in _watchers(Watchlist, list(by_movie), 'showings', theatre):
        a, m = by_movie[w.movie_id], by_movie[w.movie_id].movie
        _make(db, Notification, w.user, 'announced', w.movie_id, theatre.id, {
            'title': m.title, 'year': m.release_year, 'poster_url': m.poster_url,
            'theatre': theatre.name, 'theatre_slug': theatre.slug, 'date': a.expected_on.isoformat()})


def alert_on_sale(theatre, new_future):
    """R8b: announced films at `theatre` whose showtimes just appeared — mark
    them on sale and tell watchers. Returns those movie ids (they get this
    alert instead of "is playing")."""
    from app import db, Announcement, Notification, Watchlist
    shows = {}
    for s in new_future:
        shows.setdefault(s.movie_id, []).append(s)
    if not shows:
        return set()
    opened = Announcement.query.filter(Announcement.theatre_id == theatre.id, Announcement.on_sale_at.is_(None),
                                       Announcement.movie_id.in_(list(shows))).all()
    for a in opened:
        a.on_sale_at = _now()
    ids = {a.movie_id for a in opened}
    for w in _watchers(Watchlist, list(ids), 'on_sale', theatre):
        ss = sorted(shows[w.movie_id], key=lambda s: s.start_time)
        m = ss[0].movie
        _make(db, Notification, w.user, 'on_sale', w.movie_id, theatre.id, {
            'title': m.title, 'year': m.release_year, 'poster_url': m.poster_url,
            'theatre': theatre.name, 'theatre_slug': theatre.slug,
            'first': ss[0].start_time.isoformat(), 'count': len(ss)})
    return ids


# ─── Saved searches (R10a) ────────────────────────────────────────────────────
# Any Browse search can be saved; after each scrape run every saved search is
# run over the coming months, and a film that newly fits it (at a theatre)
# makes one alert. What fits when it's saved counts as seen, so saving never
# sets off a burst of alerts.

SEARCH_KEYS = ('theatres', 'regions', 'genres', 'decade', 'format', 'time', 'rarity', 'runtime', 'mood', 'shelf',
               'q', 'person')                 # Browse's filters, minus the time window, "the club" and sort
SEARCH_LISTS = ('theatres', 'regions', 'genres', 'format')
SEARCH_AHEAD = timedelta(days=90)
MAX_SEARCHES = 10
_EXTRA_LABELS = {('format', 'big'): 'Big screen', ('time', 'matinee'): 'Matinees', ('time', 'evening'): 'Evenings',
                 ('time', 'late'): 'Late nights', ('rarity', 'rare'): 'Rare', ('rarity', 'repertory'): 'Repertory',
                 ('rarity', 'wide'): 'Wide releases', ('runtime', 'short'): 'Under 95 min',
                 ('runtime', 'long'): 'Over 2½ hours'}


def search_params(params):
    """A search's filters, tidied so the same search always looks the same
    (lists lowercased and sorted, blanks dropped, no window or sort)."""
    out = {}
    for k in SEARCH_KEYS:
        v = str((params or {}).get(k) or '').strip()
        if k in SEARCH_LISTS:
            v = ','.join(sorted({x.strip().lower() for x in v.split(',') if x.strip()}))
        if v:
            out[k] = v[:80]
    return out


def search_label(params):
    """'On film · Horror · AFI' — a saved search in words."""
    import discover
    from app import Theatre
    p = dict(params)
    if p.get('theatres'):
        names = {t.slug: t.short_name or t.name for t in Theatre.query.filter(Theatre.slug.in_(p['theatres'].split(',')))}
        p['_theatre_label'] = ', '.join(names.get(s, s) for s in p['theatres'].split(','))
    label = discover.describe(p, when=False)
    extra = [_EXTRA_LABELS[(k, p[k])] for k in ('format', 'time', 'rarity', 'runtime') if (k, p.get(k)) in _EXTRA_LABELS]
    return ' · '.join(b for b in [label, *extra] if b)[:200] or 'Everything new'


def search_dict(s):
    import discover
    params = json.loads(s.params_json)
    return {'id': s.id, 'label': s.label, 'params': params, 'group_id': s.group_id,
            'path': discover.browse_path({**params, 'when': 'month'})}


def _search_group(s):
    """Whose theatres a search covers: the club's, if the person's still in
    it — else its city's (places.CityScope)."""
    import places
    from app import db, Group, GroupMembership
    if not s.group_id or not GroupMembership.query.filter_by(user_id=s.user_id, group_id=s.group_id,
                                                              status='active').first():
        return places.CityScope(s.city or places.person_city(s.user))
    return db.session.get(Group, s.group_id)


def search_matches(s, now=None):
    """{(movie_id, theatre_id): [showtimes]} — what fits a saved search over
    the coming months."""
    import discover
    import places
    group = _search_group(s)
    now = now or places.club_now(group)
    params = {**json.loads(s.params_json), 'from': now.isoformat(), 'to': (now + SEARCH_AHEAD).date().isoformat()}
    films = discover.select(group, s.user, params, now)[0]
    out = {}
    for f in films:
        for show in f.shows:
            out.setdefault((f.movie.id, show.theatre_id), []).append(show)
    return out


def seed_search(s, now=None):
    """Mark what fits a new saved search as seen. Returns how many films."""
    from app import db, SavedSearchHit
    matches = search_matches(s, now)
    for movie_id, theatre_id in matches:
        db.session.add(SavedSearchHit(search_id=s.id, movie_id=movie_id, theatre_id=theatre_id))
    return len({m for m, _ in matches})


def save_search(user, params, group_id=None, now=None, city=None):
    """Save a search for `user` (the caller commits): a club's theatres, or
    (no club) a city's. Returns (search, films fitting it now, error) — the
    same search saved twice is one."""
    import places
    from app import db, GroupMembership, SavedSearch
    p = search_params(params)
    if not p:
        return None, 0, 'Pick at least one filter first.'
    if group_id and not GroupMembership.query.filter_by(user_id=user.id, group_id=group_id, status='active').first():
        group_id = None
    raw = json.dumps(p, sort_keys=True)
    same = SavedSearch.query.filter_by(user_id=user.id, group_id=group_id, params_json=raw).first()
    if same:
        return same, len({m for m, _ in search_matches(same, now)}), None
    if SavedSearch.query.filter_by(user_id=user.id).count() >= MAX_SEARCHES:
        return None, 0, f'You can save up to {MAX_SEARCHES} searches. Remove one first.'
    s = SavedSearch(user_id=user.id, group_id=group_id, params_json=raw, label=search_label(p),
                    city=None if group_id else places.viewer_city(user, None, city or places.asked_city()))
    db.session.add(s)
    db.session.flush()
    return s, seed_search(s, now), None


def alert_saved_searches(now=None):
    """After a scrape run: one alert per film that newly fits someone's saved
    search, per theatre (not when they've just been told about it — by their
    watchlist or another of their searches). Returns how many alerts."""
    from app import app, db, Notification, SavedSearch, SavedSearchHit
    utc = _now()
    made = 0
    with app.app_context():
        told = {(n.user_id, n.movie_id, n.theatre_id) for n in Notification.query.filter(
            Notification.kind.in_(('showings', 'on_sale', 'search')), Notification.created_at > utc - REALERT_AFTER)}
        for s in SavedSearch.query.order_by(SavedSearch.id).all():
            user = s.user
            if not user or not user.is_active or user.is_guest:
                continue
            matches = search_matches(s, now)
            hits = {(h.movie_id, h.theatre_id): h for h in s.hits}
            for key, h in hits.items():
                if key in matches:
                    h.seen_at = utc
                elif h.seen_at < utc - REALERT_AFTER:          # gone for days: a new booking is news again
                    db.session.delete(h)
            for (movie_id, theatre_id), shows in matches.items():
                if (movie_id, theatre_id) in hits:
                    continue
                db.session.add(SavedSearchHit(search_id=s.id, movie_id=movie_id, theatre_id=theatre_id, seen_at=utc))
                if (user.id, movie_id, theatre_id) in told or not wants(user, 'searches'):
                    continue
                told.add((user.id, movie_id, theatre_id))
                shows = sorted(shows, key=lambda x: x.start_time)
                m, theatre = shows[0].movie, shows[0].theatre
                _make(db, Notification, user, 'search', movie_id, theatre_id, {
                    'title': m.title, 'year': m.release_year, 'poster_url': m.poster_url,
                    'theatre': theatre.name, 'theatre_slug': theatre.slug, 'first': shows[0].start_time.isoformat(),
                    'count': len(shows), 'formats': sorted({x.format_label for x in shows if x.format_label})[:3],
                    'search': s.label, 'search_id': s.id})
                made += 1
        db.session.commit()
    return made


# ─── Showing them ─────────────────────────────────────────────────────────────

def _when(iso):
    d = datetime.fromisoformat(iso)
    return d.strftime('%a, %b %-d, %-I:%M %p').replace(':00 ', ' ')


def describe(n):
    """{headline, detail, link} for an alert, in words."""
    p = json.loads(n.payload_json or '{}')
    title = p.get('title') or (n.movie.title if n.movie else 'A film')
    link = f'/films/{n.movie_id}' if n.movie_id else '/'
    if n.kind == 'showings':
        more = p.get('count', 1) - 1
        bits = [p.get('theatre'), _when(p['first']) if p.get('first') else None,
                f'+{more} more' if more > 0 else None, ' · '.join(p.get('formats') or []) or None]
        return {'headline': f'{title} is playing', 'detail': ' · '.join(b for b in bits if b), 'link': link}
    if n.kind == 'on_sale':
        more = p.get('count', 1) - 1
        bits = [p.get('theatre'), _when(p['first']) if p.get('first') else None, f'+{more} more' if more > 0 else None]
        return {'headline': f'Tickets on sale: {title}', 'detail': ' · '.join(b for b in bits if b), 'link': link}
    if n.kind == 'announced':
        day = datetime.fromisoformat(p['date']).strftime('%a, %b %-d') if p.get('date') else None
        bits = [p.get('theatre'), day, 'tickets not on sale yet']
        return {'headline': f'{title} is coming', 'detail': ' · '.join(b for b in bits if b), 'link': link}
    if n.kind == 'search':
        more = p.get('count', 1) - 1
        bits = [f"Fits “{p['search']}”" if p.get('search') else None, p.get('theatre'),
                _when(p['first']) if p.get('first') else None, f'+{more} more' if more > 0 else None,
                ' · '.join(p.get('formats') or []) or None]
        return {'headline': f'New: {title}', 'detail': ' · '.join(b for b in bits if b), 'link': link}
    if n.kind == 'favorite':
        more = p.get('count', 1) - 1
        bits = [f"Because you love {p['because']}" if p.get('because') and p['because'] != 'a favorite of yours'
                else 'A favorite of yours', p.get('theatre'), _when(p['first']) if p.get('first') else None,
                f'+{more} more' if more > 0 else None]
        return {'headline': f'{title} is playing', 'detail': ' · '.join(b for b in bits if b), 'link': link}
    if n.kind == 'answer_ask':
        return {'headline': 'Should this answer count?', 'detail': "A puzzle wouldn't take what somebody typed, and they say it's right.", 'link': '/club?tab=settings&page=games#answers'}
    if n.kind == 'answer_said':
        won = f" +{p['earned']} 🍿" if p.get('earned') else ''
        return {'headline': f"“{p['said']}” counts" if p['ok'] else f"“{p['said']}” doesn’t count", 'link': p['link'],
                'detail': f"It’s {p['title']}, and your {p['label']} is put right.{won}" if p['ok'] else f"Somebody had another look at your {p['label']}."}
    if n.kind in GAME_KINDS:
        return _describe_game(n.kind, p)
    if n.kind in ('member_edit', 'invited_in'):              # a club admin changed something for you; somebody you invited is in
        return {'headline': p['headline'], 'detail': p['detail'], 'link': p['link']}
    if n.kind == 'digest':
        picks = p.get('picks', 0)
        return {'headline': 'This week’s digest is up',
                'detail': ' · '.join(b for b in (p.get('group'), f"{picks} pick{'' if picks == 1 else 's'} for the week" if picks else None) if b),
                'link': '/feed?type=digests'}
    return {'headline': title, 'detail': '', 'link': link}


GAME_KINDS = ('trivia_daily', 'trivia_result', 'bingo_card', 'bingo_win', 'game_review', 'poll_result',
              'challenge_invite', 'challenge_result', 'challenge_backed', 'challenge_open',
              'tournament_invite', 'tournament_open', 'tournament_match', 'tournament_backed', 'tournament_result', 'closest_result')


def _describe_game(kind, p):
    if kind == 'trivia_daily':
        return {'headline': 'The question of the day is up', 'detail': p.get('prompt', ''), 'link': '/play/trivia'}
    if kind == 'closest_result':
        won = ' and '.join(p.get('winners') or [])
        return {'headline': f"You came closest on {p['title']}" if p['you'] else f"{won} came closest on {p['title']}" if won else f"Everybody went over on {p['title']}",
                'detail': f"It made {p['made']}. You said {p['said']}." + (f" +{p['earned']} 🍿" if p['earned'] else ''), 'link': '/play/challenges'}
    if kind == 'trivia_result':
        you = {'right': 'You got it', 'wrong': 'You missed this one', None: 'You didn’t answer'}[p.get('you')]
        return {'headline': f"Yesterday’s answer: {p.get('answer', '')}",
                'detail': ' · '.join(b for b in (p.get('prompt'), you, f"{p.get('correct', 0)} of {p.get('answered', 0)} got it") if b),
                'link': '/play/trivia'}
    if kind == 'bingo_card':
        return {'headline': f"{p.get('month_label', 'This month')}’s bingo card is up",
                'detail': ' · '.join(p.get('squares') or []), 'link': '/play/bingo'}
    if kind.startswith('challenge_'):
        return _describe_challenge(kind, p)
    if kind.startswith('tournament_'):
        return _describe_tournament(kind, p)
    if kind == 'poll_result':
        place = f"{_ordinal(p['place'])} of {p['of']}" if p.get('place') else None
        right = f"{p.get('correct', 0)} of {p['total']} right" if p.get('total') else 'No picks in the scored categories'
        return {'headline': f"Results are in: {p.get('title', 'a poll')}",
                'detail': ' · '.join(b for b in (f"{p.get('kernels', 0):+d} 🍿".replace('-', '−'), right, place) if b),
                'link': f"/polls/{p.get('poll_id')}"}
    if kind == 'bingo_win':
        return {'headline': 'You filled the whole card' if p.get('which') == 'full' else 'You got bingo',
                'detail': ' · '.join(filter(None, [p.get('square') and f"“{p['square']}” did it", p.get('kernels') and f"+{p['kernels']} kernels", p.get('month_label')])),
                'link': '/play/bingo'}
    what = 'The question of the day' if p.get('post_kind') == 'trivia' else f"{p.get('month_label', 'This month')}’s bingo card"
    return {'headline': f'{what} is waiting for your OK', 'detail': 'Look it over, then post it in Discord, skip it or change it.',
            'link': '/club?tab=settings&page=posts#game-posts'}


WATCHLIST_KINDS = ('showings', 'on_sale', 'announced')


def bundle_title(ns):
    """What several alerts at once are called."""
    return (f'{len(ns)} updates on your watchlist' if all(n.kind in WATCHLIST_KINDS for n in ns)
            else f'{len(ns)} new alerts')


# The bell's icon for alerts that aren't about one film: which game it is, mostly (ui/Icon.jsx has them).
ICONS = {'digest': 'calendar', 'member_edit': 'user', 'invited_in': 'users', **{kind: kind.partition('_')[0] for kind in GAME_KINDS}, 'game_review': 'games', 'closest_result': 'pin', 'answer_ask': 'games', 'answer_said': 'games'}


def _describe_challenge(kind, p):
    link = f"/challenges/{p.get('challenge_id')}"
    stake = f"{p.get('stake')} 🍿 each" if p.get('stake') else 'for bragging rights'
    if kind == 'challenge_invite':
        return {'headline': f"{p.get('by') or 'A member'} challenges you: {p.get('game', '')}", 'detail': f'{stake} · accept or decline',
                'link': link}
    if kind == 'challenge_open':
        return {'headline': f"New challenge: {p.get('game', '')}", 'detail': f"Started by {p.get('by') or 'a member'} · {stake} · watch or back a player",
                'link': link}
    if kind == 'challenge_backed':
        return {'headline': f"{p.get('backer') or 'A member'} backed you", 'detail': f"{p.get('amount', 0)} 🍿 on you · {p.get('game', '')}",
                'link': link}
    net = f"{p.get('net', 0):+d} 🍿".replace('-', '−')
    if p.get('status') == 'cancelled':
        if p.get('declined'):
            return {'headline': f"Declined: {p.get('game', '')}", 'detail': 'Nothing changed hands.', 'link': link}
        return {'headline': f"Called off: {p.get('game', '')}", 'detail': "Not enough of you played, so nothing changed hands.", 'link': link}
    won = ', '.join(p.get('winners') or []) or 'Nobody'
    if p.get('backed') is not None:
        how = net if p.get('net') else f"nobody backed {won}, so your {p.get('amount', 0)} 🍿 came back"
        return {'headline': f"{p.get('game', '')}: {won} won", 'detail': f"You backed {p['backed']} · {how}", 'link': link}
    place = f"{_ordinal(p['place'])} of {p['of']}" if p.get('place') else None
    return {'headline': f"{p.get('game', '')}: {won} won", 'detail': ' · '.join(b for b in (net, f"{p.get('score', 0)} 🍿 scored", place) if b),
            'link': link}


def _describe_tournament(kind, p):
    link = f"/tournaments/{p.get('tournament_id')}"
    entry = f"{p.get('stake')} 🍿 entry" if p.get('stake') else 'for bragging rights'
    what = f"{p.get('format', 'Tournament')} · {p.get('game', '')}"
    if kind == 'tournament_invite':
        return {'headline': f"{p.get('by') or 'A member'} invites you to a tournament", 'detail': f'{what} · {entry} · join or decline',
                'link': link}
    if kind == 'tournament_open':
        return {'headline': f"New tournament: {p.get('format', '')}", 'detail': f"Started by {p.get('by') or 'a member'} · {p.get('game', '')} · {entry} · join or back a player",
                'link': link}
    if kind == 'tournament_match':
        return {'headline': f"Your match vs {p.get('opponent') or 'your opponent'} is ready", 'detail': f"{p.get('match', '')} · {p.get('format', '')} · play it before it closes",
                'link': f"/challenges/{p.get('challenge_id')}"}
    if kind == 'tournament_backed':
        return {'headline': f"{p.get('backer') or 'A member'} backed you to win it all", 'detail': f"{p.get('amount', 0)} 🍿 on you · {p.get('format', '')}",
                'link': link}
    net = f"{p.get('net', 0):+d} 🍿".replace('-', '−')
    if p.get('status') == 'cancelled':
        return {'headline': f"Called off: {p.get('format', 'Tournament')}", 'detail': "Not enough of you played, so nothing changed hands.", 'link': link}
    won = p.get('winner') or 'Nobody'
    if p.get('backed') is not None:
        how = net if p.get('net') else f"nobody backed {won}, so your {p.get('amount', 0)} 🍿 came back"
        return {'headline': f"{won} won the tournament", 'detail': f"You backed {p['backed']} · {how}", 'link': link}
    place = f"{_ordinal(p['place'])} of {p['of']}" if p.get('place') else f"out of {p.get('of', 0)}"
    head = 'You won the tournament!' if p.get('place') == 1 else f"{won} won the tournament"
    return {'headline': head, 'detail': ' · '.join(b for b in (net if p.get('stake') else None, place) if b), 'link': link}


def _ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def needs_answer(n):
    """An alert still asking you something, which Clear leaves in the bell: a
    game post waiting for your OK, or a question of the day you haven't answered."""
    p = json.loads(n.payload_json or '{}')
    if n.kind in ('challenge_invite', 'tournament_invite'):
        import stakes
        return stakes.unanswered(n.kind.removesuffix('_invite'), n.user_id, p)
    if n.kind == 'tournament_match':
        import tournaments
        return tournaments.needs_playing(n.user_id, p)
    if n.kind == 'member_edit':                              # "is this Letterboxd yours?"
        import member_edits
        return member_edits.asks(n)
    if n.kind == 'game_review':
        from app import db, GamePost
        post = db.session.get(GamePost, p.get('post_id') or 0)
        return bool(post and post.status == 'waiting')
    if n.kind == 'trivia_daily':
        import trivia
        from app import Group, TriviaAnswer, TriviaQuestion
        group = Group.query.filter_by(slug=p.get('group')).first()
        if not group or p.get('day') != trivia.today(group).isoformat():
            return False
        q = TriviaQuestion.query.filter_by(group_id=group.id, slot='daily', day=trivia.today(group)).first()
        return bool(q and not TriviaAnswer.query.filter_by(question_id=q.id, user_id=n.user_id).first())
    return False


def item(n):
    """An alert for the bell."""
    p = json.loads(n.payload_json or '{}')
    return {'id': n.id, 'kind': n.kind, **describe(n), 'movie_id': n.movie_id, 'icon_name': ICONS.get(n.kind),
            'needs_answer': needs_answer(n),
            'poster_url': p.get('poster_url') or (n.movie.poster_url if n.movie else None),
            'title': p.get('title'), 'theatre_slug': p.get('theatre_slug'),
            'created_at': n.created_at.isoformat() + 'Z' if n.created_at else None,
            'read': n.read_at is not None}


# ─── Sending them ─────────────────────────────────────────────────────────────

def _ready(Notification, now):
    return (Notification.ready_at.isnot(None)) | (Notification.created_at < now - RELEASE_AFTER)


def release(now=None):
    """A scrape run finished: its alerts may go out. Sends the emails now; the
    bot picks up the DMs."""
    from app import app, db, Notification
    now = now or _now()
    with app.app_context():
        Notification.query.filter(Notification.ready_at.is_(None)).update({'ready_at': now})
        db.session.commit()
        emailed = send_emails(now)
        send_pushes(now)
        return emailed


def _each_person(pending, stamp, now, send):
    """`send(user, their alerts)` for everyone in `pending`, person by person.
    Theirs are marked sent just before they go, so two scrapes finishing at once
    don't both tell them, and a crash re-sends nothing. False means it didn't go:
    they're unmarked, and tried again with the next release."""
    from app import db, Notification
    by_user, sent = {}, 0
    for n in pending:
        by_user.setdefault(n.user_id, []).append(n)

    def mark(ns, at):
        """Mark these sent, or (None) not sent after all. Only the ones that
        changed come back: another process may have got to the rest first."""
        sent_at = getattr(Notification, stamp)
        done = [n for n in ns if Notification.query.filter(Notification.id == n.id, sent_at.is_(None) if at else sent_at.isnot(None))
                .update({stamp: at}, synchronize_session=False)]
        db.session.commit()
        return done

    for uid, ns in by_user.items():
        try:
            ns = mark(ns, now)
            user = ns[0].user if ns else None
            if user is None or not user.is_active:             # already told, or nobody to tell
                continue
            try:
                went = send(user, ns) is not False
            except Exception:
                db.session.rollback()
                mark(ns, None)
                raise
            if not went:
                mark(ns, None)
            sent += went
        except Exception as e:
            db.session.rollback()
            print(f'alerts for user {uid} failed: {type(e).__name__}: {e}')
    return sent


def send_emails(now=None):
    """One email per person with everything ready for them."""
    from app import Notification, send_email, email_page, email_rows, email_small, FRONTEND_URL
    now = now or _now()
    pending = Notification.query.filter(_ready(Notification, now), Notification.email_at.is_(None),
                                        Notification.created_at > now - EMAIL_RETRY_FOR,
                                        Notification.channels.like('%email%')).order_by(Notification.created_at).all()

    def send(user, ns):
        if not user.email:
            return None
        rows = email_rows([{'headline': d['headline'], 'detail': d['detail'], 'url': FRONTEND_URL + d['link'], 'picture': _picture(n),
                            'poster_url': item(n)['poster_url']} for n, d in ((n, describe(n)) for n in ns)])
        subject = describe(ns[0])['headline'] if len(ns) == 1 else bundle_title(ns)
        return send_email(user.email, subject, email_page(rows + email_small(
            f'Change what you get, and where, in <a href="{FRONTEND_URL}/me?tab=settings&amp;page=alerts" style="color:inherit;">your settings</a>.')))
    return _each_person(pending, 'email_at', now, send)


# The services browsers hand out push addresses for. Anything else could be a
# machine on our own network that someone wants this server to call.
PUSH_SERVICES = ('fcm.googleapis.com', 'android.googleapis.com', 'push.services.mozilla.com', 'push.apple.com', 'notify.windows.com')


def push_service(endpoint):
    """Is this address one a browser would give for push?"""
    from urllib.parse import urlsplit
    try:
        url = urlsplit(str(endpoint or ''))
        host, port = (url.hostname or '').lower(), url.port
    except ValueError:
        return False
    return url.scheme == 'https' and port in (None, 443) and not url.username \
        and any(host == s or host.endswith('.' + s) for s in PUSH_SERVICES)


def push_to(user, message):
    """Send `message` ({title, body, url, tag}) to every device `user` turned
    push on for; forget devices that are gone. Returns how many got it."""
    from app import db, PushSubscription, VAPID_PRIVATE_KEY, VAPID_SUBJECT
    if not VAPID_PRIVATE_KEY:
        return 0
    from pywebpush import webpush, WebPushException
    sent = 0
    for sub in PushSubscription.query.filter_by(user_id=user.id).all():
        if not push_service(sub.endpoint):
            db.session.delete(sub)
            continue
        try:
            webpush({'endpoint': sub.endpoint, 'keys': {'p256dh': sub.p256dh, 'auth': sub.auth}},
                    json.dumps(message), vapid_private_key=VAPID_PRIVATE_KEY,
                    vapid_claims={'sub': VAPID_SUBJECT}, ttl=12 * 3600)
            sent += 1
        except WebPushException as e:
            if getattr(e.response, 'status_code', None) in (404, 410):     # unsubscribed / expired
                db.session.delete(sub)
            else:
                print(f'push to user {user.id} failed: {e}')
        except Exception as e:
            print(f'push to user {user.id} failed: {e}')
    db.session.commit()
    return sent


def send_pushes(now=None):
    """One push per person with everything ready for them."""
    from app import Notification
    now = now or _now()
    pending = Notification.query.filter(_ready(Notification, now), Notification.push_at.is_(None),
                                        Notification.channels.like('%push%')).order_by(Notification.created_at).all()

    def send(user, ns):
        first = describe(ns[0])
        message = ({'title': first['headline'], 'body': first['detail'], 'url': first['link'], 'image': _picture(ns[0])} if len(ns) == 1 else
                   {'title': bundle_title(ns),
                    'body': ' · '.join(describe(n)['headline'] for n in ns[:4]), 'url': '/?alerts=1'})
        push_to(user, {**message, 'tag': f'alerts-{ns[-1].id}'})
    return _each_person(pending, 'push_at', now, send)


def _picture(n):
    """The bingo card an alert is about, as a picture, or None."""
    import bingo
    import poll_sheets
    from app import BingoCard, FRONTEND_URL, Group
    p = json.loads(n.payload_json or '{}')
    group = n.kind in ('bingo_win', 'bingo_card') and Group.query.filter_by(slug=p.get('group')).first()
    card = group and group.bingo_enabled and BingoCard.query.filter_by(group_id=group.id, month=p.get('month')).first()
    if not card:
        return None
    return FRONTEND_URL + poll_sheets.drawn(poll_sheets.of_bingo(card.id, n.user_id, bingo.view(group, n.user, card.month)['squares']))


def _card(n, p):
    """What the bot sends for an alert that's a card of its own (alerts.CARDS), and what about: a game post to OK, an
    invite to answer, a match to play, the card that got bingo, the question itself. None: it's told in words, with
    whatever else is new."""
    from app import Group, TriviaQuestion
    if n.kind in _CARD_OF:
        return [n.kind, p.get(_CARD_OF[n.kind])]
    if n.kind == 'digest':
        return [n.kind, p.get('group_id')]
    if n.kind not in ('bingo_win', 'bingo_card', 'trivia_daily', 'trivia_result'):
        return None
    group = Group.query.filter_by(slug=p.get('group')).first()
    if not group:
        return None
    if n.kind.startswith('bingo'):
        return [n.kind, group.id, p['month'], *([p['which']] if n.kind == 'bingo_win' else [])]
    q = TriviaQuestion.query.filter_by(group_id=group.id, slot='daily', day=datetime.fromisoformat(p['day']).date()).first()
    return q and [n.kind, group.id, q.id]


_CARD_OF = {'game_review': 'post_id', 'challenge_invite': 'challenge_id', 'tournament_invite': 'tournament_id', 'tournament_match': 'challenge_id'}


def pending_dms(now=None):
    """[{discord_user_id, tz, title, sheet, items: [{id, kind, headline, detail, url, movie_id, title, poster_url, theatre_color,
    card, about, watching, search}]}] for the bot. `card`: what to send in place of the words (_card). `about`: the kind of DM it is
    (type_of), to stop it by, and `about_name`; `watching`: the film's on their watchlist; `search`: {id, label} of the saved search it fits. `title`: what several in words are called,
    and `sheet` their films' posters; `tz`: theirs — no DMs at night there."""
    import places
    import poll_sheets
    from app import Notification, FRONTEND_URL, SavedSearch, Theatre, Watchlist, db
    now = now or _now()
    pending = Notification.query.filter(_ready(Notification, now), Notification.discord_at.is_(None),
                                        Notification.channels.like('%discord%')).order_by(Notification.created_at).all()
    by_user = {}
    for n in pending:
        if n.user and n.user.discord_user_id:
            by_user.setdefault(n.user.discord_user_id, []).append(n)
    colors = dict(db.session.query(Theatre.slug, Theatre.color).tuples())
    out = []
    for uid, ns in by_user.items():
        items, theirs = [], ns[0].user_id
        watching = {mid for mid, in db.session.query(Watchlist.movie_id).filter_by(user_id=theirs)}
        searches = {s.id: s.label for s in SavedSearch.query.filter_by(user_id=theirs)}
        for n in ns:
            said, bell, about = describe(n), item(n), json.loads(n.payload_json or '{}')
            items.append({'id': n.id, 'kind': n.kind, 'headline': said['headline'], 'detail': said['detail'], 'url': FRONTEND_URL + said['link'],
                          'movie_id': n.movie_id, 'title': bell['title'] or (n.movie.title if n.movie else None), 'poster_url': bell['poster_url'],
                          'theatre_color': colors.get(bell['theatre_slug']), 'card': _card(n, about),
                          'about': type_of(n.kind), 'about_name': dm_name(type_of(n.kind)), 'watching': n.movie_id in watching,
                          'search': {'id': about['search_id'], 'label': searches[about['search_id']]} if about.get('search_id') in searches else None})
        told = [n for n, i in zip(ns, items) if not i['card']]
        out.append({'discord_user_id': uid, 'tz': places.person_zone(ns[0].user), 'title': bundle_title(told) if told else None,
                    'sheet': poll_sheets.of_films([n.movie_id for n in told])['sheet'], 'items': items})
    return out
