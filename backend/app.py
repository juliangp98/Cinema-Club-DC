from flask import Flask, jsonify, request, session
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.exc import IntegrityError
from datetime import datetime, timedelta, timezone
import os
import secrets
import time
from functools import wraps
from dotenv import load_dotenv
import sys as _sys
import club_names
import lobbies
import net_retry
import site_files
from once import once
from refused import Refused
net_retry.install()          # a name lookup that fails for a moment (it happens on the NAS) is tried again

import places

# Run directly (`python app.py`) this module is __main__; let `import app`
# (discover.py, the scrapers) find it instead of loading a second copy with
# its own database connection. Under gunicorn (`app:app`) it's already `app`.
_sys.modules.setdefault('app', _sys.modules[__name__])

# Load .env.development if it exists (local dev), otherwise .env (production/Docker)
env_file = os.path.join(os.path.dirname(__file__), '.env.development')
if os.path.exists(env_file):
    load_dotenv(env_file)
else:
    load_dotenv()

app = Flask(__name__)
# Without SECRET_KEY each process signs sessions with its own random key:
# gunicorn workers disagree (random sign-outs) and every restart signs
# everyone out. config_check names it (and anything else unset) at start.
app.secret_key = os.environ.get('SECRET_KEY') or secrets.token_hex(32)
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', 'sqlite:///cinemaclub.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
if app.config['SQLALCHEMY_DATABASE_URI'].startswith('sqlite'):
    # A write waits up to 15 s for another's lock (a scrape's, the other
    # worker's) instead of failing with "database is locked" — on every
    # connection, and short of the bot's 20 s for a call.
    app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {'connect_args': {'timeout': 15}, 'hide_parameters': True}      # (a failed save's error has nobody's words in it)
# Sign-ins last 30 days (sessions are marked permanent at sign-in).
# The cookie lasts 90 days (guest profiles live in it); members' sessions
# still end after MEMBER_IDLE_LIMIT without a visit (see _session_upkeep).
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=90)
app.config['MAX_CONTENT_LENGTH'] = 6 * 1024 * 1024     # picture uploads are capped at 5 MB (media.py)
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = os.environ.get('FRONTEND_URL', '').startswith('https://')

CORS(app, supports_credentials=True, origins=["http://localhost:5173", os.environ.get('FRONTEND_URL', '')])

db = SQLAlchemy(app)

# ─── Constants ────────────────────────────────────────────────────────────────

AVATAR_COLORS = ['#e8a838', '#c45c3a', '#4a7c6f', '#7b5ea7', '#3a6bb5', '#b5503a']

CINEMA_EMOJIS = site_files.read('reactions.json')      # what a screening can be reacted to with

FRONTEND_URL = os.environ.get('FRONTEND_URL', 'http://localhost:5173')
# The site's name, everywhere it's said (pages, emails, calendars, the bot).
SITE_NAME = os.environ.get('SITE_NAME', 'Cinema Club DC')


def site_pitch():
    """One line about the site — naming the city while there's only one."""
    import places
    active = places.active_cities()
    where = f"{active[0].short}'s" if len(active) == 1 else 'Your city\'s'
    return f"{where} repertory and new-release screenings, together."
# Web push (R8d): a key pair made once with `python vapid_keys.py`. Without
# it, push simply isn't offered.
VAPID_PUBLIC_KEY = os.environ.get('VAPID_PUBLIC_KEY', '')
VAPID_PRIVATE_KEY = os.environ.get('VAPID_PRIVATE_KEY', '')
VAPID_SUBJECT = os.environ.get('VAPID_SUBJECT', 'mailto:alerts@cinemaclubdc.com')
SMTP_EMAIL = os.environ.get('SMTP_EMAIL', '')
SMTP_PASSWORD = os.environ.get('SMTP_PASSWORD', '')
TMDB_API_TOKEN = os.environ.get('TMDB_API_TOKEN', '')
OMDB_API_KEY = os.environ.get('OMDB_API_KEY', '')
INTERNAL_API_TOKEN = os.environ.get('INTERNAL_API_TOKEN', '')
# "Sign in with Discord" — the bot's own application (OAuth2 tab in the portal).
DISCORD_CLIENT_ID = os.environ.get('DISCORD_CLIENT_ID', '')
DISCORD_CLIENT_SECRET = os.environ.get('DISCORD_CLIENT_SECRET', '')


from models import (  # noqa: E402 — the tables (models.py), re-exported
    ActivityEvent, Announcement, Attendance, BingoCard, BingoKept, BotSetting, Challenge, ChallengeBet, ChallengePlayer, ClubDigest, CommandUse,
    AnswerAsk, Closest, ClosestGuess, FilmAlias, Puzzle, PuzzlePlay,
    DiscordDeletion, DiscordPost,
    DiscordServer, DiscordServerMember, DiscordSetupCode, EmojiPlot, EmojiPlotChoice, EmojiSuggestion, FilmFacts, FilmPlot, GamePost, Group,
    GroupMembership,
    GuestPass, KernelGift, LetterboxdEntry, LetterboxdPast, LetterboxdWatch, LoginToken, MemberEdit, Message, Movie, MovieAlias, Notification, Poll,
    PollCategory, AwardsList, PollDraft, PollOption, PollVote, PoolFilm, PosterColor, PushSubscription, QuizRound, Quote, RSVP,
    Reaction, ReviewClues, Roast, SavedSearch, SavedSearchHit, ScrapeEvent, ScrapeRun, ScreeningNote, SentOnce, SharedRound, SharedRsvp, Showtime,
    ShowtimeThread, StillOut, Stub, StubPost, TasteItem, Theatre, Tournament, TournamentBet, TournamentMatch, TournamentPlayer, TriviaAnswer,
    TriviaQuestion, User, VisitorCount, VisitorRound, Watchlist)
import bingo  # noqa: E402,F401 — it listens for a film's details changing, whoever changes them


def face(u):
    """What an avatar needs: color for initials, and the picture if any."""
    if __import__('links').hides(u):
        return {'avatar_color': u.avatar_color, 'avatar_url': None, 'avatar_emoji': None}
    return {'avatar_color': u.avatar_color, 'avatar_url': u.avatar_url, 'avatar_emoji': u.avatar_emoji}


def follow_discord_avatar(user, url):
    """Remember a member's Discord picture, and show it unless they chose
    something else (a photo, an emoji or initials)."""
    if not url:
        return
    user.discord_avatar_url = url[:500]
    if user.avatar_kind in (None, 'discord'):
        user.avatar_url = url[:500]


# ─── Auth ─────────────────────────────────────────────────────────────────────

def require_auth(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return jsonify({'error': 'Not authenticated'}), 401
        return f(*args, **kwargs)
    return decorated

def current_user():
    return db.session.get(User, session['user_id']) if 'user_id' in session else None


def signed_in(user):
    """Whether this browser's session is `user`'s. The id alone isn't enough: a
    deleted account's id goes to the next one made, and a guest profile that
    became an account (its key changed) isn't the asker's any more unless they
    opened the link."""
    return bool(user and user.is_active and session.get('key') == user.session_key
                and bool(session.get('guest')) == bool(user.is_guest))


MEMBER_IDLE_LIMIT = timedelta(days=30)   # members: signed out after this long away


@app.before_request
def _session_upkeep():
    """A session that isn't its account's is signed out (signed_in). Members'
    end after MEMBER_IDLE_LIMIT away (the cookie itself lasts 90 days, for
    guests); guests' last visit is recorded, daily, for expiry."""
    if 'user_id' not in session:
        return
    if not signed_in(current_user()):
        session.clear()
        return
    now = int(time.time())
    if not session.get('guest') and now - session.get('seen', now) > MEMBER_IDLE_LIMIT.total_seconds():
        session.clear()
        return
    if now - session.get('seen', 0) > 3600:
        session['seen'] = now
    if session.get('guest') and now - session.get('touched', 0) > 86400:
        session['touched'] = now
        User.query.filter_by(id=session['user_id'], is_guest=True).update({'last_seen_at': places.server_now()})
        db.session.commit()


def guest_blocked(user):
    """Clubs see names, so joining or starting one needs a kept profile."""
    if user and user.is_guest:
        return jsonify({'error': 'Keep your profile first (add an email or Discord) to join a club.', 'code': 'guest'}), 403
    return None


def ai_blocked(user):
    """The AI features (Ask, in search and in Help) are for club members (SEO,
    Oct 2026): they spend the allowance the Discord chatbot uses too, and
    anyone can sign up once the site is in search results."""
    if not user or user.is_guest or not GroupMembership.query.filter_by(user_id=user.id, status='active').first():
        return jsonify({'error': 'Ask is for club members. The regular search works for everyone.', 'code': 'members'}), 403
    return None


IN_IT = ('active', lobbies.STATUS)        # in a club, or in a lobby. (Everything else asks for 'active': a lobby isn't a club)


def _active_membership(user, group_id):
    if not user or not group_id:
        return None
    m = once(('membership', user.id, group_id), lambda: GroupMembership.query.filter(
        GroupMembership.user_id == user.id, GroupMembership.group_id == group_id, GroupMembership.status.in_(IN_IT)).first())
    if m and m.status == lobbies.STATUS and not lobbies.here():       # somebody in a lobby can ask for what a lobby has, and no more
        return None
    if m:
        club_names.for_club(group_id)              # so this request is about that club: its names for people
    return m


def member_ids(group_id):
    """The user ids of a club's active members (or of a lobby's people)."""
    return set(once(('member_ids', group_id), lambda: [uid for (uid,) in db.session.query(GroupMembership.user_id).filter(
        GroupMembership.group_id == group_id, GroupMembership.status.in_(IN_IT))]))


def active_members(group_id):
    """A club's active memberships, each with its person."""
    return [m for m in GroupMembership.query.options(db.joinedload(GroupMembership.user)).filter(
        GroupMembership.group_id == group_id, GroupMembership.status.in_(IN_IT)).order_by(GroupMembership.id) if m.user]


def answer_error(err):
    """A refused answer: 409 `stale` when it was for a question already answered."""
    import quizzes
    return (jsonify({'error': err, 'code': 'stale'}), 409) if err == quizzes.STALE else (jsonify({'error': err}), 400)


_tries = {}


def too_many(what, who, limit, seconds=3600):
    """True when `who` has already done `what` `limit` times in the last
    `seconds`; otherwise it counts this one. (Each server process counts for itself.)"""
    now = time.monotonic()
    if len(_tries) > 5000:                                    # those who've been quiet go first; nobody's limit starts over for it
        for k in [k for k, times in _tries.items() if now - times[-1] > seconds]:
            del _tries[k]
        while len(_tries) > 20000:
            _tries.pop(next(iter(_tries)))
    recent = [t for t in _tries.get((what, who), []) if now - t < seconds]
    if len(recent) >= limit:
        return True
    _tries[what, who] = recent + [now]
    return False


def _as_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def utc_iso(dt):
    """Activity timestamps are stored as naive UTC; mark them as UTC so browsers
    don't read them as local time. (Showtimes are naive local and stay as-is.)"""
    if dt is None:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).isoformat()


# ─── Club roles (R5c) ─────────────────────────────────────────────────────────
# Each role includes the ones below it. Admins grant and revoke them.
#   viewer     read-only: sees the club (who's going, feed, polls, comments)
#   member     + RSVP, vote, comment, react, "who's in?" and thread starts
#   organizer  + create / run / score / delete polls and post them to Discord
#   admin      + members, invites, roles, club settings, deleting the club
REMOVED = 'removed'                # a membership they or an admin ended: kept, so using the bot in the server doesn't undo it
REFUSED = 'refused'                # a request to join that was a no, from somebody who was never in: kept, so they can't ask again at once
ROLES = ('viewer', 'member', 'organizer', 'admin')
ROLE_RANK = {r: i for i, r in enumerate(ROLES)}
ROLE_LABELS = {'viewer': 'Read-only', 'member': 'Member', 'organizer': 'Organizer', 'admin': 'Admin'}


def role_at_least(membership, role):
    return bool(membership and membership.status in IN_IT
                and ROLE_RANK.get(membership.role, ROLE_RANK['member']) >= ROLE_RANK[role])


def require_role(user, group_id, role):
    """(membership, error): `user` must hold at least `role` in the club."""
    m = _active_membership(user, group_id)
    if not m:
        return None, (jsonify({'error': 'Not a member of this group', 'code': 'not_member'}), 403)
    if not role_at_least(m, role):
        if role == 'member':
            return m, (jsonify({'error': "You're read-only in this club. Ask an admin to change that.",
                                'code': 'read_only'}), 403)
        return m, (jsonify({'error': f'{ROLE_LABELS[role]} access required', 'code': 'role'}), 403)
    return m, None


def only_looks_on(user, group_id):
    """Why they can't play, answer or start things in this club (they're read-only, or not in it), in words. None: they can."""
    _, err = require_role(user, group_id, 'member')
    return err and err[0].get_json()['error']


def require_group_member(group_id):
    """Group-scoped web routes (showtimes, RSVPs, reactions, discussion) must
    name a group the signed-in user actively belongs to — the client-supplied
    group_id is never trusted on its own. Returns an error response, or None."""
    if not group_id:
        return jsonify({'error': 'group_id required'}), 400
    if not _active_membership(current_user(), group_id):
        return jsonify({'error': 'Not a member of this group'}), 403
    return None


# ─── Pictures (R6b) ───────────────────────────────────────────────────────────
# Members and clubs pick a photo, an emoji, or initials. Photos are processed
# and stored by media.py; uploads are limited per person.

UPLOADS_PER_HOUR = 20
_uploads = {}              # user id -> recent upload times (per server process)


def _upload_allowed(user):
    now = time.monotonic()
    recent = [t for t in _uploads.get(user.id, []) if now - t < 3600]
    _uploads[user.id] = recent
    if len(recent) >= UPLOADS_PER_HOUR:
        return False
    recent.append(now)
    return True


def _upload(kind):
    """(url, error response) for the request's uploaded file."""
    import media
    f = request.files.get('file')
    if not f:
        return None, (jsonify({'error': 'Choose a picture to upload.'}), 400)
    if not _upload_allowed(current_user()):
        return None, (jsonify({'error': "That's a lot of uploads. Try again in a while."}), 429)
    try:
        return media.save(app.instance_path, f.read(media.MAX_BYTES + 1), kind), None
    except media.BadImage as e:
        return None, (jsonify({'error': str(e)}), 400)


@app.errorhandler(Refused)
def refused(e):
    db.session.rollback()
    return jsonify({'error': e.message, **({'code': e.code} if e.code else {})}), e.status


@app.errorhandler(413)
def too_large(_):
    if request.path in ('/api/me/letterboxd/export', '/api/me/letterboxd/watchlist'):
        return jsonify({'error': "That export is too big to upload whole. Unzip it and upload diary.csv, ratings.csv "
                                 "and watchlist.csv from inside, one at a time."}), 413
    return jsonify({'error': 'That file is over 5 MB. Try a smaller one.'}), 413


def _update_profile_fields(user, data):
    """Bio and favorite genres — shared by the site's profile menu and Discord's
    /profile. Genres (a list or comma string) go to taste.py. (Letterboxd is
    connected, and checked, on its own: letterboxd.connect.)"""
    import taste
    if 'bio' in data:
        user.bio = (data['bio'] or '').strip()[:500]
    if 'roastable' in data:                               # challenge scouting may roast your movie habits
        user.roastable = bool(data['roastable'])
    if 'stats_shown' in data:                             # their page may say what their films add up to
        user.stats_shown = bool(data['stats_shown'])
        if not user.stats_shown:
            take_down_stats(user)
    if 'genres' in data:
        taste.set_genres(user, data['genres'])


def _brief_user(u):
    return {'id': u.id, 'name': u.name, **face(u)}


# ─── Public mode (R5a) ────────────────────────────────────────────────────────
# What's playing is public; what members do is not. Every schedule route reads
# its scope here: with ?group_id it's club mode (active membership required,
# exactly as before); without it, public mode — all tracked theatres, and
# screenings serialized by screenings.public_showtimes(), which never carries
# names, ids, RSVPs, reactions, comments or Discord links.

PUBLIC_CACHE_SECONDS = 300
_public_cache = {}


def public_cached(key, build):
    """Anonymous public responses, cached briefly per worker (the warm-up
    loop below rebuilds the common ones before they expire)."""
    hit = _public_cache.get(key)
    now = time.monotonic()
    rewarm = request.headers.get('X-Warm') == '1' and bool(INTERNAL_API_TOKEN) \
        and secrets.compare_digest(request.headers.get('X-Internal-Token', ''), INTERNAL_API_TOKEN)
    if hit and now - hit[0] < PUBLIC_CACHE_SECONDS and not rewarm:
        return hit[1]
    value = build()
    if len(_public_cache) > 500:
        _public_cache.clear()
    _public_cache[key] = (now, value)
    return value


# ─── Any film on TMDB (R8c) ───────────────────────────────────────────────────
# Watchlist films no DC theatre has listed (yet): search TMDB, and open one
# (it's added to the catalog then; when a theatre books it, the scraper finds
# it by its TMDB id and its watchers hear).

TMDB_SEARCHES_PER_HOUR = 120
TMDB_CACHE_SECONDS = 3600
_tmdb_cache = {}


def tmdb_matches(q, who, what='tmdb search', most=None):
    """TMDB's films for `q` (cached an hour), each with our movie_id if we
    have it. None if `who` searched too much this hour (`most` times, or TMDB_SEARCHES_PER_HOUR, for `what`)."""
    import discover
    from enrich import tmdb_search_list
    key = discover.normalize(q)
    now = time.monotonic()
    hit = _tmdb_cache.get(key)
    if not hit or now - hit[0] > TMDB_CACHE_SECONDS:
        if too_many(what, who, most or TMDB_SEARCHES_PER_HOUR):
            return None
        if len(_tmdb_cache) > 2000:
            _tmdb_cache.clear()
        hit = _tmdb_cache[key] = (now, tmdb_search_list(q))
    results = hit[1]
    ids = [r['tmdb_id'] for r in results]
    known = {m.tmdb_id: m.id for m in Movie.query.filter(Movie.tmdb_id.in_(ids))} if ids else {}
    return [{**r, 'movie_id': known.get(r['tmdb_id'])} for r in results]


POLL_SUGGESTS_PER_HOUR = 400               # typing in a poll's answers, per person


def poll_suggestions(q, who):
    """Films, shows and people for an answer being typed (cached an hour), or
    None if `who` searched too much this hour."""
    import discover
    import poll_pictures
    key = ('poll', discover.normalize(q))
    hit = _tmdb_cache.get(key)
    if not hit or time.monotonic() - hit[0] > TMDB_CACHE_SECONDS:
        if too_many('poll suggest', who, POLL_SUGGESTS_PER_HOUR):
            return None
        if len(_tmdb_cache) > 2000:
            _tmdb_cache.clear()
        hit = _tmdb_cache[key] = (time.monotonic(), poll_pictures.suggest(q))
    return hit[1]


def movie_for_tmdb(tmdb_id):
    """Our Movie for a TMDB film, added (with TMDB's details) if we don't have it."""
    from enrich import enrich_by_tmdb_id
    from scrapers.sync import _apply_movie_fields
    movie = Movie.query.filter_by(tmdb_id=tmdb_id).first()
    if movie:
        return movie
    details = enrich_by_tmdb_id(tmdb_id)
    if not details:
        return None
    movie = Movie(title=(details.get('tmdb_title') or '')[:200] or 'Untitled')
    _apply_movie_fields(movie, {}, details)
    db.session.add(movie)
    db.session.commit()
    first = Movie.query.filter_by(tmdb_id=tmdb_id).order_by(Movie.id).first()
    if first is not movie:                       # added by a simultaneous request
        db.session.delete(movie)
        db.session.commit()
        return first
    import letterboxd
    if letterboxd.match_films([movie]):          # on someone's imported Letterboxd list
        db.session.commit()
    return movie


_ai_searches = {}            # user id -> recent search times (per server process)


# ─── Routes: RSVP ─────────────────────────────────────────────────────────────

def save_twice_ok(change):
    """Make a change and commit it. If the same tap arrived twice and the other
    request added the row first, look again: this time it's there to change."""
    try:
        change()                                          # (a query in it can be what saves the row)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        change()
        db.session.commit()


def apply_rsvp(user, showtime_id, status, group_id):
    """Shared RSVP logic for the web route and the Discord bot's internal route.
    Returns (showtime, error_response)."""
    if not showtime_id:
        return None, (jsonify({'error': 'showtime_id required'}), 400)

    showtime = db.session.get(Showtime, showtime_id)
    if not showtime:
        return None, (jsonify({'error': 'Showtime not found'}), 404)

    if status not in ('going', 'maybe', 'not_going', None):
        return None, (jsonify({'error': 'Invalid status'}), 400)

    def save():
        existing = RSVP.query.filter_by(user_id=user.id, showtime_id=showtime_id, group_id=group_id).first()
        if status is None:
            if existing:
                db.session.delete(existing)
        elif existing:
            if existing.status != status:
                existing.updated_at = datetime.now(timezone.utc)   # bumps it in the Feed
            existing.status = status
        else:
            db.session.add(RSVP(user_id=user.id, showtime_id=showtime_id, group_id=group_id, status=status))
    save_twice_ok(save)

    # The screening's thread card in Discord lists who's going: refresh it,
    # and any shared RSVP post or "who's in?" invite showing this screening.
    thread = ShowtimeThread.query.filter_by(showtime_id=showtime_id, group_id=group_id).first()
    if thread and not thread.card_dirty:
        thread.card_dirty = True
    rsvp_changed(user.id, showtime_id, group_id, status)
    db.session.commit()
    return db.session.get(Showtime, showtime_id), None


# The home club: the bot's first server (DEFAULT_GROUP_ID, shared with the
# bot). It counts as connected even before the bot reports its server's id.
HOME_GROUP_ID = int(os.environ.get('DEFAULT_GROUP_ID', '1') or 1)


# ─── Alerts (R8) ──────────────────────────────────────────────────────────────
# Your alerts (the bell's "For you") and your one notification setting.

def _letterboxd_watchlist(user):
    """{films, alerts} of the watchlist somebody brought in from Letterboxd: whether it counts like their own (None: they haven't said). None: there isn't one."""
    import letterboxd
    w = letterboxd.watch_status(user)
    return {'films': w['films'], 'alerts': w['alerts']} if w['on'] else None


def _notify_settings(user):
    import notify
    roles = {m.role for m in GroupMembership.query.filter_by(user_id=user.id, status='active')}
    return {**notify.prefs(user), 'available': notify.available(user), 'push_ready': bool(VAPID_PUBLIC_KEY),
            'types_info': notify.types_for(roles), 'digest': notify.digest_choice(user),
            'stopped': [{'key': t, 'label': notify.dm_name(t)} for t in notify.stopped(user)],                       # (from the DM itself)
            'zips_quiet': notify.zips_quiet(user.discord_user_id) if user.discord_user_id else None,          # (it's only ever a DM)
            'letterboxd_watchlist': _letterboxd_watchlist(user),
            'searches': [notify.search_dict(s) for s in
                         SavedSearch.query.filter_by(user_id=user.id).order_by(SavedSearch.created_at)]}


def _profile_target(user_id):
    """(viewer, target, viewable group ids) for the /api/users/<id>/… lists, or an error."""
    me, target = current_user(), db.session.get(User, user_id)
    if not target or not target.is_active:
        return None, None, None, (jsonify({'error': 'User not found'}), 404)
    groups = viewable_groups(me, target)
    if groups is None:
        return None, None, None, (jsonify({'error': 'You do not share a group with this user'}), 403)
    return me, target, groups, None


FEED_PAGE = 20


# ─── What's due ───────────────────────────────────────────────────────────────

POLL_SWEEP_EVERY = 20             # seconds between checks for polls past their deadline
_poll_sweep = {'at': 0.0}


def each_due(due, act):
    """Run `act` on each row of a query, one at a time: one that fails is logged
    and doesn't hold up the rest."""
    for row in due.all():
        what = f'{type(row).__name__} {row.id}'
        try:
            act(row)
        except Exception as e:
            db.session.rollback()
            print(f'{what} failed, the rest go on: {type(e).__name__}: {e}')


def close_due_polls(force=False):
    """Polls past their deadline close, challenges past theirs are decided,
    and tournaments whose entries have closed start (their Discord posts
    follow). Every API request may run it, so it checks at most every
    POLL_SWEEP_EVERY s."""
    import challenges
    import closest
    import tournaments
    if not force and time.time() - _poll_sweep['at'] < POLL_SWEEP_EVERY:
        return
    _poll_sweep['at'] = time.time()
    due = Poll.query.filter(Poll.status == 'open', Poll.closes_at.isnot(None),
                            Poll.closes_at <= _utcnow_naive()).all()
    for poll in due:
        close_poll(poll, poll.closes_at)
    if due:
        db.session.commit()
    challenges.settle_due()
    closest.settle_due()
    tournaments.start_due()


@app.before_request
def _close_due_polls():
    if request.path.startswith('/api/'):
        try:
            close_due_polls()
        except Exception as e:            # never in the way of the request itself
            db.session.rollback()
            print(f'deadline check (polls, challenges, tournaments) failed: {e}')


def build_leaderboard(group, period='all'):
    """The club's standings for a period (club_stats.PERIODS; all time by
    default): one kernel total each, with where it came from; ties by correct
    picks, then screenings attended."""
    import club_stats
    return club_stats.leaderboard(group, period if period in club_stats.PERIODS else 'all')['rows']


def _utcnow_naive():
    return datetime.now(timezone.utc).replace(tzinfo=None)


RARE_MIN_SCORE = 4                       # a screening needs this rarity score to be called rare
PLAN_MIN_WATCHERS = 2                    # "make plans": members wanting a film nobody's going to yet


# ─── WAL mode for better concurrency ─────────────────────────────────────────

@app.before_request
def enable_wal():
    if not getattr(app, '_wal_enabled', False):
        try:
            db.session.execute(db.text("PRAGMA journal_mode=WAL"))    # kept in the file: readers never wait on a writer
            app._wal_enabled = True
        except Exception:
            pass


# ─── The rest, by area ────────────────────────────────────────────────────────
# What the routes and the bot's API use, re-exported, so `from app import build_poll` works.
from emails import email_button, email_failure, email_page, email_rows, email_signin_link, email_small, send_email  # noqa: E402,F401
from ai_shared import _ai, _ai_claim_check, _ai_spend_search, start_ai_check  # noqa: E402,F401
from sharing import (_live_post, _parse_post_at, _present, can_share, discord_clubs, discord_group, discord_server, keep_out,  # noqa: E402,F401
                     on_discord, out_since, plans_changed, post_dict, present_user_ids, queue_rsvp_share, render_post, rsvp_changed, sayable,
                     set_share_pref, share_prefs, split_present, take_plans_along, stat_posts, take_down_stats, unshare_rsvp, watch_shared)
from screenings import (_group_showtime_query, club_showings, EVENT_WORDS, interest_counts, is_last_chance,  # noqa: E402,F401
                        next_showings, public_reactions, public_showtimes, rarity, schedule_horizons, screening_card)
from attendance import (_screening_item, ATTENDANCE_LOOKBACK, attended_by, attended_showtime_ids, compare_members,  # noqa: E402,F401
                        history_items, pending_attendance, set_attendance, upcoming_rsvps, viewable_groups)
from polls import (_draft_poll, announce_new_poll, apply_votes, build_poll, clear_poll_results, close_poll,  # noqa: E402,F401
                   edit_poll_categories, finalize_poll, latest_results, LIVE_DISCORD, locks_used, notify_poll_results, open_polls,
                   parse_closes_at, poll_kernels, poll_open, poll_posts_changed, poll_scores, POLL_TYPES,
                   poll_your_score, queue_poll_call, queue_poll_post, RANKED_PICKS, REVEALS, runs_poll, SCORING_MODES,
                   set_poll_answer, set_poll_status, TooManyLocks, winners_sheet)
from warming import _warm_urls, start_warming  # noqa: E402,F401
from migrations import migrate, prepare_db, seed_theatres  # noqa: E402,F401 — re-exported

# ─── Routes ───────────────────────────────────────────────────────────────────
# Each area registers its routes on `app` when imported (routes/*.py).
from routes import (account, alerts, auth, challenges, closest, clubs, discord, friends, help, internal, links as _links, people, plans, polls,  # noqa: E402,F401
                    puzzles, quizzes, schedule, social, tidbits, tournaments, visitors)


if os.environ.get('WARM_PUBLIC_CACHE') == '1':      # the real server (not tests or scripts)
    start_warming()
    start_ai_check()
    import backup
    backup.start_nightly()
    import film_facts
    film_facts.start()
    import made_ahead
    made_ahead.start()


if __name__ == '__main__':
    prepare_db()
    import config_check
    config_check.report()
    app.run(debug=True, port=5001)
