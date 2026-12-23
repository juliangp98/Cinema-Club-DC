from flask import Flask, jsonify, request, session, make_response, redirect, send_from_directory
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.exc import IntegrityError
from urllib.parse import urlencode
from datetime import datetime, timedelta, timezone
import hashlib
import os
import secrets
import time
import re
import random
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.utils import formatdate, make_msgid
from functools import wraps
from dotenv import load_dotenv
import sys as _sys
import check_ins
import club_names
import net_retry
import poll_rules
import stubs
import taste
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
    app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {'connect_args': {'timeout': 15}}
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

CINEMA_EMOJIS = [
    '\U0001F37F', '\U0001F3AC', '\U0001F44F', '\U0001F602', '\U0001F622',
    '\U0001F631', '\U0001F525', '\U0001F480', '\u2764\uFE0F', '\U0001F44E',
    '\U0001F44D', '\U0001F60D', '\U0001F914', '\U0001F634',
    '\U0001F1FA\U0001F1F8', '\U0001F1F2\U0001F1FD', '\U0001F1EF\U0001F1F5',
    '\U0001F1F0\U0001F1F7', '\U0001F1EB\U0001F1F7', '\U0001F1EE\U0001F1F9',
    '\U0001F1EC\U0001F1E7',
    '\U0001FAC3', '\U0001FAC4', '\U0001F930',
]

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


# ─── Email Helper ─────────────────────────────────────────────────────────────

def email_text(html_body):
    """An email's plain-text copy: links written out, tags gone. Mail
    providers trust a message more when it has one."""
    import html
    text = re.sub(r'<a [^>]*href="([^"]+)"[^>]*>(.*?)</a>', lambda m: f"{m.group(2)}: {m.group(1)}", html_body, flags=re.S)
    text = re.sub(r'<br\s*/?>|</p>|</h\d>|</li>', '\n', text)
    text = re.sub(r'<[^>]+>', '', text)
    return '\n'.join(line.strip() for line in html.unescape(text).splitlines() if line.strip())


EMAIL_RETRY_WAITS = (1, 3)       # seconds before trying again after a network failure


def email_failure(e):
    """What went wrong sending an email: 'password' (Gmail refused the login:
    a changed or revoked app password), 'lookup' (smtp.gmail.com's address
    couldn't be looked up: the server's DNS), or 'network' (anything else on
    the way: worth another try)."""
    import socket
    if isinstance(e, smtplib.SMTPAuthenticationError):
        return 'password'
    if isinstance(e, socket.gaierror):
        return 'lookup'
    return 'network'


def send_email(to, subject, html_body):
    """Send an email via Gmail SMTP (HTML, with a plain-text copy). Without
    SMTP settings it's printed to the console instead. Returns False if the
    mail server refused it (the reason goes to the log), True otherwise."""
    if not to:
        return False  # Discord-only accounts have no email address
    subject = ' '.join(str(subject).split())        # one line: a name can't add headers
    if not SMTP_EMAIL or not SMTP_PASSWORD:
        print("\n📧 EMAIL (console fallback — set SMTP_EMAIL & SMTP_PASSWORD to send for real)")
        print(f"   To: {to}")
        print(f"   Subject: {subject}")
        print(f"   Body: {html_body[:200]}...")
        # Print links in full — locally this is how you open sign-in links.
        for link in re.findall(r'href="([^"]+)"', html_body):
            print(f"   Link: {link}")
        print(flush=True)  # don't let stdout buffering hide the link
        return True

    msg = MIMEMultipart('alternative')
    msg['From'] = f"{SITE_NAME} <{SMTP_EMAIL}>"
    msg['To'] = to
    msg['Subject'] = subject
    msg['Date'] = formatdate()
    msg['Message-ID'] = make_msgid(domain=SMTP_EMAIL.rpartition('@')[2] or None)
    msg.attach(MIMEText(email_text(html_body), 'plain'))
    msg.attach(MIMEText(html_body, 'html'))          # the last part is the one mail apps show
    for attempt, wait in enumerate(EMAIL_RETRY_WAITS + (None,), 1):
        try:
            with smtplib.SMTP_SSL('smtp.gmail.com', 465, timeout=20) as server:
                server.login(SMTP_EMAIL, SMTP_PASSWORD)
                server.sendmail(SMTP_EMAIL, to, msg.as_string())
            print(f"📧 Email sent to {to}: {subject}" + (f" (try {attempt})" if attempt > 1 else ''), flush=True)
            return True
        except Exception as e:
            kind = email_failure(e)
            print(f"⚠️  Email failed to {to} ({kind}): {e}", flush=True)
            if kind == 'password' or wait is None:
                return False
            time.sleep(wait)                         # a name lookup or the network hiccuped: try again
    return False


def email_page(body):
    """Every email's HTML: the site's name at the top, then `body` (HTML)."""
    import html
    return (f'<div style="font-family:sans-serif;max-width:480px;margin:auto;padding:24px;">'
            f'<h2 style="color:#e8a838;">🎬 {html.escape(SITE_NAME)}</h2>{body}</div>')


def email_button(href, label):
    """The gold button emails link with."""
    return (f'<p><a href="{href}" style="display:inline-block;padding:12px 24px;background:#e8a838;color:#0d0c09;'
            f'text-decoration:none;border-radius:6px;font-weight:bold;">{label}</a></p>')


def email_signin_link(to_email, link_url, purpose):
    """The sign-in (or confirm-your-account) email. False if it couldn't be sent."""
    if purpose == 'signup':
        subject, intro, button = (f'Confirm your {SITE_NAME} account',
                                  'Confirm your email to finish creating your account.',
                                  'Confirm &amp; Sign In')
    else:
        subject, intro, button = (f'Your {SITE_NAME} sign-in link',
                                  'Use this link to sign in.', 'Sign In')
    return send_email(to_email, subject, email_page(
        f"""<p>{intro} It works once and expires in 15 minutes.</p>{email_button(link_url, button)}
        <p style="color:#888;font-size:13px;">If you didn't ask for this, you can ignore this email.
        Nobody can sign in without this link.</p>"""))

from models import (  # noqa: E402 — the tables (models.py), re-exported
    ActivityEvent, Announcement, Attendance, BingoCard, BotSetting, Challenge, ChallengeBet, ChallengePlayer, ClubDigest,
    DiscordDeletion, DiscordPost,
    DiscordServer, DiscordServerMember, DiscordSetupCode, EmojiPlot, GamePost, Group, GroupMembership,
    KernelGift, LetterboxdEntry, LetterboxdWatch, LoginToken, MemberEdit, Message, Movie, MovieAlias, Notification, Poll,
    PollCategory, AwardsList, PollDraft, PollOption, PollVote, PoolFilm, PosterColor, PushSubscription, QuizRound, Quote, RSVP,
    Reaction, SavedSearch, SavedSearchHit, ScrapeEvent, ScrapeRun, ScreeningNote, SharedRsvp, Showtime,
    ShowtimeThread, Stub, StubPost, TasteItem, Theatre, Tournament, TournamentBet, TournamentMatch, TournamentPlayer, TriviaAnswer,
    TriviaQuestion, User, Watchlist)



def face(u):
    """What an avatar needs: color for initials, and the picture if any."""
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
    """The AI features (✨ search, Help's ✨ Ask) are for club members (SEO,
    Oct 2026): they spend the allowance the Discord chatbot uses too, and
    anyone can sign up once the site is in search results."""
    if not user or user.is_guest or not GroupMembership.query.filter_by(user_id=user.id, status='active').first():
        return jsonify({'error': '✨ is for club members. The regular search works for everyone.', 'code': 'members'}), 403
    return None


def _active_membership(user, group_id):
    if not user or not group_id:
        return None
    m = once(('membership', user.id, group_id),
             lambda: GroupMembership.query.filter_by(user_id=user.id, group_id=group_id, status='active').first())
    if m:
        club_names.for_club(group_id)              # so this request is about that club: its names for people
    return m


def member_ids(group_id):
    """The user ids of a club's active members."""
    return set(once(('member_ids', group_id), lambda: [uid for (uid,) in db.session.query(GroupMembership.user_id).filter_by(
        group_id=group_id, status='active')]))


def active_members(group_id):
    """A club's active memberships, each with its person."""
    return [m for m in GroupMembership.query.options(db.joinedload(GroupMembership.user)).filter_by(
        group_id=group_id, status='active').order_by(GroupMembership.id) if m.user]


def answer_error(err):
    """A refused answer: 409 `stale` when it was for a question already answered."""
    import quizzes
    return (jsonify({'error': err, 'code': 'stale'}), 409) if err == quizzes.STALE else (jsonify({'error': err}), 400)


_tries = {}


def too_many(what, who, limit, seconds=3600):
    """True when `who` has already done `what` `limit` times in the last
    `seconds`; otherwise it counts this one. (Each server process counts for itself.)"""
    now = time.monotonic()
    if len(_tries) > 5000:
        _tries.clear()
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
REMOVED = 'removed'                # a membership an admin ended: kept, so using the bot in the server doesn't undo it
ROLES = ('viewer', 'member', 'organizer', 'admin')
ROLE_RANK = {r: i for i, r in enumerate(ROLES)}
ROLE_LABELS = {'viewer': 'Read-only', 'member': 'Member', 'organizer': 'Organizer', 'admin': 'Admin'}


def role_at_least(membership, role):
    return bool(membership and membership.status == 'active'
                and ROLE_RANK.get(membership.role, ROLE_RANK['member']) >= ROLE_RANK[role])


def require_role(user, group_id, role):
    """(membership, error): `user` must hold at least `role` in the club."""
    m = _active_membership(user, group_id)
    if not m:
        return None, (jsonify({'error': 'Not a member of this group'}), 403)
    if not role_at_least(m, role):
        if role == 'member':
            return m, (jsonify({'error': "You're read-only in this club. Ask an admin to change that.",
                                'code': 'read_only'}), 403)
        return m, (jsonify({'error': f'{ROLE_LABELS[role]} access required', 'code': 'role'}), 403)
    return m, None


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
    if request.path == '/api/me/letterboxd/watchlist':
        return jsonify({'error': "That export is too big to upload whole. Unzip it and upload just "
                                 "watchlist.csv from inside."}), 413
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
    if 'genres' in data:
        taste.set_genres(user, data['genres'])


def club_showings(user, showtimes, group_id=None, film=True):
    """These screenings as a member sees them in a club: who's going, reactions, how much
    was said, their own answer and what's in Discord. However many there are, it asks the
    database the same few times. `film=False`: without each one's film and theatre."""
    if not showtimes:
        return []
    genres, ids = taste.genres(user), [s.id for s in showtimes]
    Showtime.query.filter(Showtime.id.in_(ids)).options(             # (fills in these same showtimes)
        db.selectinload(Showtime.rsvps).joinedload(RSVP.user), db.selectinload(Showtime.reactions).joinedload(Reaction.user)).all()
    said = dict(db.session.query(Message.showtime_id, db.func.count(Message.id)).filter(
        Message.showtime_id.in_(ids), *([Message.group_id == group_id] if group_id else [])).group_by(Message.showtime_id).all())
    dicts = [s.to_dict(user_id=user.id, group_id=group_id, user_genres=genres, comments=said.get(s.id, 0), film=film) for s in showtimes]
    answers = {a.showtime_id: a.status for a in check_ins.answers([user.id], group_id)}
    threads = {t.showtime_id: t.url for t in ShowtimeThread.query.filter(
        ShowtimeThread.group_id == group_id, ShowtimeThread.showtime_id.in_(ids))} if group_id else {}
    shares = discord_states(user, ids, group_id)
    for d in dicts:
        d['user_attendance'] = answers.get(d['id'])
        d['discord_thread_url'] = threads.get(d['id'])
        d['discord'] = shares.get(d['id'])       # None outside the Discord server's group
    return dicts


def _brief_user(u):
    return {'id': u.id, 'name': u.name, **face(u)}


# ─── Discover (shelves, browse, surprise) ─────────────────────────────────────
# The engine lives in discover.py; the bot's internal routes use it too.

# ─── Public mode (R5a) ────────────────────────────────────────────────────────
# What's playing is public; what members do is not. Every schedule route reads
# its scope here: with ?group_id it's club mode (active membership required,
# exactly as before); without it, public mode — all tracked theatres, and
# screenings serialized by public_showtimes(), which never carries names, ids,
# RSVPs, reactions, comments or Discord links. Only anonymous counts, and only
# from PUBLIC_MIN_COUNT up, so "1 going" can't point at someone.

PUBLIC_MIN_COUNT = 3
PUBLIC_CACHE_SECONDS = 300
_public_cache = {}


def _public_count(n):
    return n if n and n >= PUBLIC_MIN_COUNT else None


def interest_counts(movie_ids=(), showtime_ids=()):
    """Anonymous interest: ({movie_id: want}, {showtime_id: going}), counted
    across every account (all clubs and personal plans — not guests, so
    throwaway profiles can't inflate them), small numbers withheld."""
    want, going = {}, {}
    accounts = db.session.query(User.id).filter(User.is_guest.isnot(True))
    if movie_ids:
        want = {mid: _public_count(n) for mid, n in db.session.query(Watchlist.movie_id, db.func.count(db.distinct(Watchlist.user_id)))
                .filter(Watchlist.movie_id.in_(set(movie_ids)), Watchlist.user_id.in_(accounts)).group_by(Watchlist.movie_id)}
    if showtime_ids:
        going = {sid: _public_count(n) for sid, n in db.session.query(RSVP.showtime_id, db.func.count(db.distinct(RSVP.user_id)))
                 .filter(RSVP.showtime_id.in_(set(showtime_ids)), RSVP.status == 'going', RSVP.user_id.in_(accounts))
                 .group_by(RSVP.showtime_id)}
    return want, going


def public_reactions(showtime_ids, viewer=None):
    """{showtime_id: {emoji: {count, users: [], user_reacted}}}: anonymous
    totals across every account (from PUBLIC_MIN_COUNT up), plus the viewer's
    own personal reactions."""
    out = {sid: {} for sid in showtime_ids}
    if not showtime_ids:
        return out
    accounts = db.session.query(User.id).filter(User.is_guest.isnot(True))
    for sid, emoji, n in (db.session.query(Reaction.showtime_id, Reaction.emoji, db.func.count(db.distinct(Reaction.user_id)))
                          .filter(Reaction.showtime_id.in_(showtime_ids), Reaction.user_id.in_(accounts))
                          .group_by(Reaction.showtime_id, Reaction.emoji)):
        if _public_count(n):
            out[sid][emoji] = {'count': n, 'users': [], 'user_reacted': False}
    if viewer:
        for r in Reaction.query.filter(Reaction.user_id == viewer.id, Reaction.group_id.is_(None),
                                       Reaction.showtime_id.in_(showtime_ids)):
            out[r.showtime_id].setdefault(r.emoji, {'count': None, 'users': [], 'user_reacted': False})['user_reacted'] = True
    return out


def public_showtimes(showtimes, viewer=None, film=True):
    """Screenings for public mode. Same shape as club_showings (so the
    site renders either), with every member field empty."""
    ids = [s.id for s in showtimes]
    want, going = interest_counts({s.movie_id for s in showtimes}, ids)
    genres = set(taste.genres(viewer)) if viewer else set()
    # The viewer's own personal plans (R5b) — never anyone else's.
    mine = {r.showtime_id: r.status for r in RSVP.query.filter(
        RSVP.user_id == viewer.id, RSVP.group_id.is_(None), RSVP.showtime_id.in_(ids))} if viewer and ids else {}
    went = {a.showtime_id: a.status for a in check_ins.answers([viewer.id])} if viewer and ids else {}
    reactions = public_reactions(ids, viewer)
    out = []
    for s in showtimes:
        movie_genres = {g.strip().lower() for g in (s.movie.genres or '').split(',') if g.strip()}
        out.append({
            'id': s.id, **({'movie': s.movie.to_dict(), 'theatre': s.theatre.to_dict()} if film else {}),
            'start_time': s.start_time.isoformat(), 'starts_at': places.starts_at(s),
            'end_time': s.end_time.isoformat() if s.end_time else None,
            'purchase_link': s.purchase_link, 'is_sold_out': s.is_sold_out, 'off_sale': bool(s.off_sale_at),
            'format_label': s.format_label, 'event_label': s.event_label,
            'attendees': [], 'maybes': [], 'user_rsvp': mine.get(s.id), 'reactions': reactions.get(s.id, {}),
            'message_count': 0, 'user_attendance': went.get(s.id), 'discord_thread_url': None, 'discord': None,
            'recommended': bool(genres & movie_genres),          # the viewer's own genres only
            'interest': {'going': going.get(s.id), 'want': want.get(s.movie_id)},
            'public': True,
        })
    return out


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


# ─── Search (R6c) ─────────────────────────────────────────────────────────────
# Suggestions as you type (everyone), and ✨ AI search (kept accounts only: it
# spends the club's shared AI allowance, which the chatbot and poll drafts use too).

# ─── Any film on TMDB (R8c) ───────────────────────────────────────────────────
# Watchlist films no DC theatre has listed (yet): search TMDB, and open one
# (it's added to the catalog then; when a theatre books it, the scraper finds
# it by its TMDB id and its watchers hear).

TMDB_SEARCHES_PER_HOUR = 120
TMDB_CACHE_SECONDS = 3600
_tmdb_cache = {}


def tmdb_matches(q, who):
    """TMDB's films for `q` (cached an hour), each with our movie_id if we
    have it. None if `who` searched too much this hour."""
    import discover
    from enrich import tmdb_search_list
    key = discover.normalize(q)
    now = time.monotonic()
    hit = _tmdb_cache.get(key)
    if not hit or now - hit[0] > TMDB_CACHE_SECONDS:
        if too_many('tmdb search', who, TMDB_SEARCHES_PER_HOUR):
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


# ─── Choose what goes to Discord (R3d) ────────────────────────────────────────
# Nothing done on the site posts to #movies unless the member chooses to: per
# kind, "ask" (a prompt after acting), "always" or "never" (a Share button is
# still there). Each post is a DiscordPost the bot works through; it stays in
# step with the site (edited when an RSVP or poll changes, deleted when what it
# shows is gone) and never @-pings anyone. Only clubs with a Discord server
# (connected with /setup; the home club always) have any of this.
#
# And only members who've linked Discord AND are in that club's server
# (on_discord) ever appear there: their own shares, comments, names in lists,
# pings. Anyone else is at most a count ("+2 on the site"), whatever their
# settings say. Every question here is about one club: in server A doesn't
# mean seen in club B's.

# The home club: the bot's first server (DEFAULT_GROUP_ID, shared with the
# bot). It counts as connected even before the bot reports its server's id.
HOME_GROUP_ID = int(os.environ.get('DEFAULT_GROUP_ID', '1') or 1)
SHARE_KINDS = ('rsvp', 'poll', 'comment', 'watchlist', 'games', 'challenge', 'milestones')
SHARE_CHOICES = ('ask', 'always', 'never')
# Kinds where Ask makes no sense (it happens on its own) — and what they start as.
SHARE_ONLY = {'games': ('always', 'never'),        # R14: a game win posted in #movies naming you
              'milestones': ('always', 'never')}   # your 25th film of the year, the most visits to a theatre (club_news.py)
SHARE_DEFAULT = {'games': 'never', 'milestones': 'always'}
RSVP_BATCH_WAIT = timedelta(seconds=60)    # quick RSVPs in a row become one post...
RSVP_BATCH_MAX = timedelta(minutes=5)      # ...but none waits longer than this
LIVE_POSTS = ('pending', 'posted')
MAX_SCHEDULE = timedelta(days=60)


def share_prefs(user):
    import json
    try:
        raw = json.loads(user.share_prefs or '{}')
    except ValueError:
        raw = {}
    return {k: raw[k] if raw.get(k) in SHARE_ONLY.get(k, SHARE_CHOICES) else SHARE_DEFAULT.get(k, 'ask')
            for k in SHARE_KINDS}


def set_share_pref(user, kind, value):
    import json
    if kind in SHARE_KINDS and value in SHARE_ONLY.get(kind, SHARE_CHOICES):
        prefs = share_prefs(user)
        prefs[kind] = value
        user.share_prefs = json.dumps(prefs)


def _request_cache(name):
    from flask import g, has_request_context
    if not has_request_context():
        return {}
    if getattr(g, name, None) is None:
        setattr(g, name, {})
    return getattr(g, name)


def discord_server(group_id):
    """The Discord server connected to this club, or None (once per request)."""
    cache = _request_cache('discord_servers')
    if group_id not in cache:
        cache[group_id] = DiscordServer.query.filter_by(group_id=group_id).first() if group_id else None
    return cache[group_id]


def discord_group(group_id):
    """Does this club have a Discord server? (The home club always has.)"""
    return bool(group_id) and (group_id == HOME_GROUP_ID or discord_server(group_id) is not None)


def _present(group_id):
    """(discord ids in this club's server, site user ids among them), once per
    request. The home server's members from before it reported its id have
    no guild (None) and count for the home club."""
    cache = _request_cache('discord_present')
    if group_id in cache:
        return cache[group_id]
    server = discord_server(group_id)
    conds = [DiscordServerMember.guild_id == server.guild_id] if server else []
    if group_id == HOME_GROUP_ID:
        conds.append(DiscordServerMember.guild_id.is_(None))
    ids = {r[0] for r in db.session.query(DiscordServerMember.discord_user_id).filter(db.or_(*conds))} if conds else set()
    users = {r[0] for r in db.session.query(User.id).filter(User.discord_user_id.in_(ids))} if ids else set()
    cache[group_id] = (ids, users)
    return ids, users


def on_discord(user, group_id):
    """Linked to Discord and in this club's server: the only people its
    Discord sees."""
    return bool(user and user.discord_user_id and discord_group(group_id)
                and user.discord_user_id in _present(group_id)[0])


def present_user_ids(group_id):
    return _present(group_id)[1]


def discord_clubs(user):
    """The clubs whose Discord server this member is in (active members only)."""
    if not user or not user.discord_user_id:
        return []
    ids = [m.group_id for m in GroupMembership.query.filter_by(user_id=user.id, status='active')]
    return [g for g in ids if on_discord(user, g)]


def can_share(user, group_id):
    """May this member's own actions go to that club's server at all?"""
    return discord_group(group_id) and on_discord(user, group_id)


def split_present(users, group_id):
    """(people this club's Discord may see, how many others) — for name lists."""
    shown = [u for u in users if u and u.id in present_user_ids(group_id)]
    return shown, len(users) - len(shown)


def watch_shared(w, group_id=None):
    """May the digest name or ping this watchlist entry's owner — in this
    club's server (or, with no club, any of theirs)? Only if they're there,
    and their "watchlist" choice (or their answer for this film) says so."""
    there = on_discord(w.user, group_id) if group_id else bool(discord_clubs(w.user))
    if not there:
        return False
    pref = share_prefs(w.user)['watchlist']
    if pref == 'never':
        return False
    return w.share_discord if w.share_discord is not None else pref == 'always'


def post_dict(p):
    return {'id': p.id, 'kind': p.kind, 'status': p.status, 'post_at': p.post_at.isoformat(),
            'posted_at': p.posted_at.isoformat() if p.posted_at else None, 'jump_url': p.jump_url,
            'note': p.note, 'by': {'id': p.user.id, 'name': p.user.name}}


def queue_rsvp_share(user, showtime_id, group_id, now=None):
    """Share an RSVP. Several in quick succession go out as one post."""
    now = now or places.server_now()                 # the post queue's clock
    item = (SharedRsvp.query.join(DiscordPost)
            .filter(SharedRsvp.user_id == user.id, SharedRsvp.showtime_id == showtime_id,
                    DiscordPost.group_id == group_id, DiscordPost.status.in_(LIVE_POSTS)).first())
    if item:
        return item.post
    post = (DiscordPost.query.filter(DiscordPost.group_id == group_id, DiscordPost.kind == 'rsvp',
                                     DiscordPost.user_id == user.id, DiscordPost.status == 'pending',
                                     DiscordPost.created_at >= now - RSVP_BATCH_MAX)
            .order_by(DiscordPost.id.desc()).first())
    if post:
        post.post_at = min(now + RSVP_BATCH_WAIT, post.created_at + RSVP_BATCH_MAX)
    else:
        post = DiscordPost(group_id=group_id, kind='rsvp', user_id=user.id, post_at=now + RSVP_BATCH_WAIT,
                           created_at=now)
        db.session.add(post)
    post.rsvps.append(SharedRsvp(user_id=user.id, showtime_id=showtime_id))
    db.session.commit()
    return post


def unshare_rsvp(user_id, showtime_id, group_id):
    """Take one screening out of someone's RSVP posts: dropped before it goes
    out, or edited out of the Discord post (deleted if it was the last)."""
    items = (SharedRsvp.query.join(DiscordPost)
             .filter(SharedRsvp.user_id == user_id, SharedRsvp.showtime_id == showtime_id,
                     DiscordPost.group_id == group_id, DiscordPost.status.in_(LIVE_POSTS)).all())
    for it in items:
        post = it.post
        post.rsvps.remove(it)
        if post.status == 'pending':
            if not post.rsvps:
                post.status = 'cancelled'
        else:
            post.dirty = True
    return bool(items)


def take_plans_along(user_id, group_id):
    """Someone's no longer in a club: their upcoming plans there become their
    own, off the club's lists and posts. Caller commits."""
    for r in places.upcoming(RSVP.query.join(Showtime, RSVP.showtime_id == Showtime.id)
                             .filter(RSVP.user_id == user_id, RSVP.group_id == group_id)).all():
        rsvp_changed(user_id, r.showtime_id, group_id, None)
        ShowtimeThread.query.filter_by(showtime_id=r.showtime_id, group_id=group_id).update({'card_dirty': True})
        if RSVP.query.filter_by(user_id=user_id, showtime_id=r.showtime_id, group_id=None).first():
            db.session.delete(r)
        else:
            r.group_id = None


def rsvp_changed(user_id, showtime_id, group_id, status):
    """Keep posts in step with an RSVP change (from the site or Discord)."""
    if status not in ('going', 'maybe'):
        unshare_rsvp(user_id, showtime_id, group_id)
    else:
        for it in (SharedRsvp.query.join(DiscordPost)
                   .filter(SharedRsvp.user_id == user_id, SharedRsvp.showtime_id == showtime_id,
                           DiscordPost.group_id == group_id, DiscordPost.status == 'posted')):
            it.post.dirty = True
    DiscordPost.query.filter(DiscordPost.group_id == group_id, DiscordPost.kind == 'invite',
                             DiscordPost.ref_id == showtime_id, DiscordPost.status == 'posted') \
        .update({'dirty': True}, synchronize_session=False)


def poll_payload(poll, results=False):
    """What a poll announcement / results post shows (plain names: no pings;
    members who aren't on Discord stay unnamed)."""
    payload = {'poll_id': poll.id, 'group_id': poll.group_id, 'title': poll.title, 'status': poll.status,
               'poll_type': poll.poll_type, 'scoring_mode': poll.scoring_mode, 'reveal': poll.reveal or 'final',
               'how': poll_rules.describe(poll.scoring_mode, poll_rules.of(poll)),
               'categories': len(poll.categories), 'closes_at': utc_iso(poll.closes_at),
               'creator': poll.creator.name if on_discord(poll.creator, poll.group_id) else None}
    top = lambda board: _poll_top(poll, board)
    import poll_sheets
    if results:
        payload['voters'] = poll_voter_count(poll)
        payload['top'] = top(poll_scores(poll))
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
    """The top three for a Discord post: plain names (members not on Discord stay unnamed)."""
    return [{'name': s['user'].name if on_discord(s['user'], poll.group_id) else None,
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
            (right if got else missed).append({'name': people[uid].name if on_discord(people[uid], poll.group_id) else None,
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
    return {'poll_id': poll.id, 'title': poll.title, 'question': cat.title, 'answer': opt.text,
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


def finalize_poll(poll, user, winners=None, post_results=None):
    """Finalize (score) a poll: any answers given in `winners` ({category id:
    option id}) are set first; kernels reach everyone's totals and results go
    to the bell — and to Discord when asked, or right away for "always"
    sharers the first time. Returns an error or None."""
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
        queue_poll_post(poll, user, 'poll_results', places.server_now())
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
                       post_at=places.server_now())
    db.session.add(post)
    return post


def _brief_screening(s):
    return {'showtime_id': s.id, 'title': s.movie.title, 'start_time': s.start_time.isoformat(),
            'starts_at': places.starts_at(s),
            'theatre': s.theatre.short_name or s.theatre.name, 'format_label': s.format_label}


def render_post(p, now=None):
    """What a post shows right now, or None when there's nothing left to show
    (the bot then deletes it, or never posts it). `now`: tests fix the clock;
    otherwise each screening is "started" by its own city's."""
    with club_names.in_club(p.group_id):                  # one request renders posts for every club
        return _render_post(p, now)


def _render_post(p, now=None):
    if p.status == 'removing':
        return None
    if p.kind == 'rsvp':
        items = []
        for it in p.rsvps:
            r = RSVP.query.filter_by(user_id=it.user_id, showtime_id=it.showtime_id, group_id=p.group_id).first()
            s = db.session.get(Showtime, it.showtime_id)
            if r and s and r.status in ('going', 'maybe') and not s.is_cancelled:
                items.append({**_brief_screening(s), 'status': r.status})
        items.sort(key=lambda x: x['start_time'])
        return {'user': p.user.name, 'items': items} if items and on_discord(p.user, p.group_id) else None
    if p.kind in ('invite', 'thread'):
        s = db.session.get(Showtime, p.ref_id or 0)
        if not s or s.is_cancelled:
            return None
        if p.kind == 'thread':
            return {'showtime_id': s.id}
        card = screening_card(s, p.group_id)
        for who in ('going', 'maybe'):
            card[who] = [{'name': x['name']} for x in card[who]]      # names only: no pings
        return {'by': p.user.name if on_discord(p.user, p.group_id) else None, 'note': p.note, 'card': card,
                'started': s.start_time <= (now or places.now_at(s.theatre))}
    if p.kind == 'challenge':
        import challenges
        ch = db.session.get(Challenge, p.ref_id or 0)
        return challenges.post_payload(ch) if ch and ch.status != 'cancelled' else None
    if p.kind == 'tournament':
        import tournaments
        t = db.session.get(Tournament, p.ref_id or 0)
        return tournaments.post_payload(t) if t and t.status != 'cancelled' else None
    poll = db.session.get(Poll, p.ref_id or 0)
    if not poll:
        return None
    if p.kind == 'poll_call':
        return poll_call_payload(poll, p)
    if p.kind == 'poll':
        return poll_payload(poll)
    if p.kind == 'poll_results':
        return poll_payload(poll, results=True) if poll.status == 'scored' else None
    return None


def _parse_post_at(value, now, city=None):
    """'Now' (None) or a date-time from the site's picker, on the post queue's
    clock (`now`, the server's): a time without a zone is the club's city's."""
    if not value:
        return now
    try:
        at = datetime.fromisoformat(str(value).replace('Z', ''))
    except ValueError:
        return None
    if at.tzinfo:
        at = at.astimezone().replace(tzinfo=None)
    else:
        at = places.to_server(at, city)
    if at < now - timedelta(minutes=5) or at > now + MAX_SCHEDULE:
        return None
    return max(at, now)


def _live_post(kind, ref_id, group_id):
    return (DiscordPost.query.filter(DiscordPost.kind == kind, DiscordPost.ref_id == ref_id,
                                     DiscordPost.group_id == group_id, DiscordPost.status.in_(LIVE_POSTS))
            .order_by(DiscordPost.id.desc()).first())


def queue_poll_post(poll, user, kind, post_at):
    existing = _live_post(kind, poll.id, poll.group_id)
    if existing:
        return existing
    post = DiscordPost(group_id=poll.group_id, kind=kind, user_id=user.id, ref_id=poll.id, post_at=post_at)
    db.session.add(post)
    db.session.commit()
    return post


def announce_new_poll(poll, user, data):
    """A new poll's announcement: now, later, or not yet, as the creator chose
    on the form ("announce": now | later | none, "announce_at"). Without a
    choice, their poll preference decides ("ask" means not yet)."""
    if not can_share(user, poll.group_id):
        return
    choice = data.get('announce')
    if choice not in ('now', 'later', 'none'):
        choice = 'now' if share_prefs(user)['poll'] == 'always' else 'none'
    if choice == 'none':
        return
    now = places.server_now()                        # the post queue's clock
    at = _parse_post_at(data.get('announce_at'), now, places.club_city(poll.group)) if choice == 'later' else now
    queue_poll_post(poll, user, 'poll', at or now)


def discord_states(user, showtime_ids, group_id):
    """{showtime_id: discord block} for the viewer: their shared RSVP post, any
    "who's in?" invite, and whether a thread is being started. Nothing for
    members who aren't in the club's Discord server: they can't share there."""
    if not can_share(user, group_id) or not showtime_ids:
        return {}
    mine = {it.showtime_id: it.post for it in SharedRsvp.query.join(DiscordPost).filter(
        SharedRsvp.user_id == user.id, SharedRsvp.showtime_id.in_(showtime_ids),
        DiscordPost.group_id == group_id, DiscordPost.status.in_(LIVE_POSTS))}
    invites, threads = {}, set()
    for p in DiscordPost.query.filter(DiscordPost.group_id == group_id, DiscordPost.kind.in_(('invite', 'thread')),
                                      DiscordPost.ref_id.in_(showtime_ids), DiscordPost.status.in_(LIVE_POSTS)) \
            .order_by(DiscordPost.id):
        if p.kind == 'invite':
            invites[p.ref_id] = p
        elif p.status == 'pending':
            threads.add(p.ref_id)
    return {sid: {'my_share': post_dict(mine[sid]) if sid in mine else None,
                  'invite': post_dict(invites[sid]) if sid in invites else None,
                  'thread_pending': sid in threads}
            for sid in showtime_ids}


# ─── Attendance ("did you go?") + watch history ──────────────────────────────

ATTENDANCE_ASK_AFTER = timedelta(hours=2)   # ask once a screening has been over this long
ATTENDANCE_LOOKBACK = timedelta(days=7)     # ...but never about anything older


def _screening_end(s):
    return s.end_time or s.start_time + timedelta(minutes=(s.movie.runtime_minutes or 120) + 20)


def pending_attendance(user, include_prompted=True):
    """Screenings `user` RSVP'd going to that ended 2h+ ago, within the past
    week, and they haven't said whether they made it — oldest first.
    include_prompted=False leaves out ones the bot already asked about."""
    now = places.person_now(user)
    rsvps = places.started(RSVP.query.join(Showtime, RSVP.showtime_id == Showtime.id)
                           .filter(RSVP.user_id == user.id, RSVP.status == 'going',
                                   Showtime.is_cancelled.isnot(True),
                                   Showtime.start_time >= now - ATTENDANCE_LOOKBACK)).order_by(Showtime.start_time).all()
    answered = {a.showtime_id for a in check_ins.answers([user.id])} if rsvps else set()
    asked = {a.showtime_id for a in Attendance.query.filter(
        Attendance.user_id == user.id, Attendance.prompted_at.isnot(None))} if rsvps and not include_prompted else set()
    out, seen = [], set()
    for r in rsvps:
        s = r.showtime
        if s.id in seen or _screening_end(s) + ATTENDANCE_ASK_AFTER > places.now_at(s.theatre):
            continue
        seen.add(s.id)
        if s.id in answered or s.id in asked:
            continue
        out.append(s)
    return out


def attended_showtime_ids(user_id, group_ids=None):
    """Screenings someone saw: confirmed 'went', plus past 'going' RSVPs they
    haven't answered about, minus any they said they missed. group_ids limits
    which groups' RSVPs count (confirmed answers are personal and always do)."""
    return attended_by([user_id], group_ids)[user_id]


def attended_by(user_ids, group_ids=None):
    """{uid: showtime ids}: attended_showtime_ids for several people at once. Several
    groups: what any of them counts."""
    out = {uid: set() for uid in user_ids}
    for gid in group_ids or [None]:
        ids = {uid: set() for uid in out}
        q = places.started(db.session.query(RSVP.user_id, RSVP.showtime_id).join(Showtime, RSVP.showtime_id == Showtime.id)
                           .filter(RSVP.user_id.in_(list(ids)), RSVP.status == 'going', Showtime.is_cancelled.isnot(True)))
        if group_ids is not None:
            q = q.filter(RSVP.group_id.in_([gid] if gid else []))
        for uid, sid in q:
            ids[uid].add(sid)
        for a in check_ins.answers(ids, gid):
            (ids[a.user_id].add if a.status == 'went' else ids[a.user_id].discard)(a.showtime_id)
        for uid in out:
            out[uid] |= ids[uid]
    return out


def _screening_item(s, status=None):
    return {'showtime_id': s.id, 'title': s.movie.title, 'start_time': s.start_time.isoformat(),
            'starts_at': places.starts_at(s),
            'theatre': s.theatre.short_name or s.theatre.name, 'theatre_slug': s.theatre.slug,
            'theatre_color': s.theatre.color, 'format_label': s.format_label,
            'poster_url': s.movie.poster_url, 'status': status}


def set_attendance(user, showtime_id, status, source, at=None):
    """Record 'went' / 'missed', or None to clear. `at`: when they said so, if not now.
    Returns (showtime, error)."""
    showtime = db.session.get(Showtime, _as_int(showtime_id))
    if not showtime:
        return None, (jsonify({'error': 'Screening not found'}), 404)
    if not places.has_started(showtime):
        return None, (jsonify({'error': "That screening hasn't happened yet"}), 400)
    if status not in ('went', 'missed', None):
        return None, (jsonify({'error': 'status must be went, missed, or null'}), 400)
    if check_ins.off([user.id], showtime_id=showtime.id) or (status == 'went' and stubs.refused(user, showtime)):
        return None, (jsonify({'error': 'A club admin took this one off your stubs. Ask them if that\'s wrong.',
                               'code': 'taken_off'}), 403)

    if status is None and any(e.status == 'went' for e in check_ins.by_admins([user.id], showtime_id=showtime.id).values()):
        status = 'missed'                                 # an admin added it: "not that one" is an answer

    def save():
        row = Attendance.query.filter_by(user_id=user.id, showtime_id=showtime.id).first()
        if status is None:
            if row and row.prompted_at:
                row.status = row.answered_at = None   # keep the "already asked" marker
            elif row:
                db.session.delete(row)
        else:
            row = row or Attendance(user_id=user.id, showtime_id=showtime.id)
            if row.status != status or not row.answered_at:        # saying it again doesn't move when you checked in
                row.source, row.answered_at = source, at or _utcnow_naive()
            elif row.source == 'lb_admin':                          # …but it's their word now, not a diary's
                row.source = source
            row.status = status
            db.session.add(row)
    save_twice_ok(save)
    return showtime, None


def history_items(target, viewer_is_target, group_ids=None):
    """A member's watch history, newest first. Your own also lists screenings
    you marked as missed, so you can correct them."""
    seen = attended_showtime_ids(target.id, group_ids)
    clubs = group_ids or [None]
    answers = {a.showtime_id: a.status for g in clubs for a in check_ins.answers([target.id], g)}
    answers.update({sid: 'went' for sid in seen & answers.keys()})        # one club's no isn't another's
    ids = seen | ({sid for sid, st in answers.items() if st == 'missed'} if viewer_is_target else set())
    showtimes = (Showtime.query.filter(Showtime.id.in_(ids)).order_by(Showtime.start_time.desc()).limit(200).all()
                 if ids else [])
    # 'went' = confirmed; 'going' = RSVP'd and never said otherwise
    off = {sid for g in clubs for _, sid in check_ins.off([target.id], g)} - seen if viewer_is_target else ()
    return [{**_screening_item(s, answers.get(s.id) or 'going'), **({'taken_off': True} if s.id in off else {})} for s in showtimes]


def viewable_groups(viewer, target):
    """Groups whose RSVPs `viewer` may see for `target`: all their own when it's
    themselves, otherwise the active groups they share. None = no access."""
    mine = {m.group_id for m in GroupMembership.query.filter_by(user_id=viewer.id, status='active')}
    if viewer.id == target.id:
        return mine
    shared = mine & {m.group_id for m in GroupMembership.query.filter_by(user_id=target.id, status='active')}
    return shared or None


def upcoming_rsvps(user, group_ids, personal=False):
    """[(showtime, 'going'|'maybe')] for upcoming RSVPs in these groups (and,
    for your own list, your personal ones), soonest first; one per screening,
    'going' winning if they disagree."""
    if not group_ids and not personal:
        return []
    in_scope = RSVP.group_id.in_(list(group_ids or []))
    if personal:
        in_scope = db.or_(in_scope, RSVP.group_id.is_(None))
    rows = places.upcoming(RSVP.query.join(Showtime, RSVP.showtime_id == Showtime.id)
                           .filter(RSVP.user_id == user.id, RSVP.status.in_(('going', 'maybe')),
                                   in_scope, Showtime.is_cancelled.isnot(True))).order_by(Showtime.start_time).all()
    best = {}
    for r in rows:
        if best.get(r.showtime_id, (None, None))[1] != 'going':
            best[r.showtime_id] = (r.showtime, r.status)
    return sorted(best.values(), key=lambda pair: pair[0].start_time)


def next_showings(movie_ids, cities=None):
    """{movie_id: its soonest upcoming screening} in one query — in these
    cities only, if given (a person's: places.user_cities)."""
    first = {}
    if movie_ids:
        q = places.upcoming(Showtime.query.filter(Showtime.movie_id.in_(list(movie_ids)),
                                                  Showtime.is_cancelled.isnot(True)))
        if cities:
            q = q.join(Theatre, Showtime.theatre_id == Theatre.id).filter(Theatre.city.in_(list(cities)))
        for s in q.order_by(Showtime.start_time):
            first.setdefault(s.movie_id, s)
    return first


# ─── Alerts (R8) ──────────────────────────────────────────────────────────────
# Your alerts (the bell's "For you") and your one notification setting.

def _notify_settings(user):
    import notify
    roles = {m.role for m in GroupMembership.query.filter_by(user_id=user.id, status='active')}
    return {**notify.prefs(user), 'available': notify.available(user), 'push_ready': bool(VAPID_PUBLIC_KEY),
            'milestones': share_prefs(user)['milestones'] == 'always',
            'types_info': [{'key': k, 'label': label, 'hint': hint, 'group': notify.GROUP_OF[k][0], 'group_label': notify.GROUP_OF[k][1],
                            'needs': notify.NEEDS.get(k)}
                           for k, (label, hint) in notify.TYPES.items()
                           if k not in notify.RUNNERS or roles & set(notify.RUNNERS[k])],
            'searches': [notify.search_dict(s) for s in
                         SavedSearch.query.filter_by(user_id=user.id).order_by(SavedSearch.created_at)]}


def compare_members(me, other, group_ids):
    """Where two members line up — to coordinate outings:
      both_want   — films on both watchlists (with the next showing),
      both_going  — upcoming screenings both RSVP'd to,
      they_go_you_want — screenings they're going to that are on your watchlist,
      you_go_they_want — screenings you're going to that are on theirs,
      seen_together — screenings you both saw."""
    my_wl = {w.movie_id for w in Watchlist.query.filter_by(user_id=me.id)}
    their_wl = {w.movie_id for w in Watchlist.query.filter_by(user_id=other.id)}
    mine = {s.id: (s, st) for s, st in upcoming_rsvps(me, group_ids)}
    theirs = {s.id: (s, st) for s, st in upcoming_rsvps(other, group_ids)}

    both_movies = my_wl & their_wl
    nxt = next_showings(both_movies)
    movies = {m.id: m for m in Movie.query.filter(Movie.id.in_(list(both_movies)))} if both_movies else {}
    both_want = sorted(({'movie': {'id': mid, 'title': movies[mid].title, 'release_year': movies[mid].release_year},
                         'next': _screening_item(nxt[mid]) if mid in nxt else None}
                        for mid in both_movies if mid in movies),
                       key=lambda i: (i['next'] is None, i['next']['start_time'] if i['next'] else i['movie']['title']))

    def items(pairs):
        return [_screening_item(s, st) for s, st in sorted(pairs, key=lambda p: p[0].start_time)]

    seen = attended_showtime_ids(me.id, group_ids) & attended_showtime_ids(other.id, group_ids)
    seen_rows = (Showtime.query.filter(Showtime.id.in_(seen)).order_by(Showtime.start_time.desc()).limit(50).all()
                 if seen else [])
    return {
        'name': other.name,
        'both_want': both_want,
        'both_going': items(theirs[sid] for sid in theirs if sid in mine),
        'they_go_you_want': items(p for sid, p in theirs.items() if sid not in mine and p[0].movie_id in my_wl),
        'you_go_they_want': items(p for sid, p in mine.items() if sid not in theirs and p[0].movie_id in their_wl),
        'seen_together': [_screening_item(s, 'went') for s in seen_rows],
        'taste': __import__('taste').match(me, other),           # R13, only if they show their taste
    }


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


# ─── Routes: Polls ────────────────────────────────────────────────────────────

import json as _json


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


# ─── Poll drafts from a plain-English ask (R6a) ───────────────────────────────

DRAFTS_PER_HOUR = 12        # per person: drafts use the shared AI's daily budget


def _draft_poll(user, group, prompt, scope='playing'):
    """(response, status) — shared by the site and the bot's /poll. `scope`:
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


# ─── Poll voting + scoring rules (shared by the site and Discord's /poll vote) ─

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
    tournaments.start_due()


@app.before_request
def _close_due_polls():
    if request.path.startswith('/api/'):
        try:
            close_due_polls()
        except Exception as e:            # never in the way of the request itself
            db.session.rollback()
            print(f'deadline check (polls, challenges, tournaments) failed: {e}')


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


def calc_user_kernels(user_id, group_id=None, since=None):
    """One member's (kernels, correct picks) from scored polls."""
    return poll_kernels([user_id], group_id, since)[user_id]


def build_leaderboard(group, period='all'):
    """The club's standings for a period (club_stats.PERIODS; all time by
    default): one kernel total each, with where it came from; ties by correct
    picks, then screenings attended."""
    import club_stats
    return club_stats.leaderboard(group, period if period in club_stats.PERIODS else 'all')['rows']


# ─── Routes: Internal API (Discord bot) ───────────────────────────────────────
# Consumed by the bot container over the Docker network, authed by
# X-Internal-Token (see require_internal). No session/cookies involved.

def _utcnow_naive():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _group_showtime_query(group, city=None):
    """Showtimes at a club's theatres (none chosen: its city's), or a city's
    without a club (places.showtime_query)."""
    import places
    return places.showtime_query(group, city)
RARE_MIN_SCORE = 4                       # a screening needs this rarity score to be called rare
PLAN_MIN_WATCHERS = 2                    # "make plans": members wanting a film nobody's going to yet
LAST_CHANCE_MARGIN = timedelta(days=3)   # the theatre's schedule must run this far past the last showing
SCHEDULE_GAP_DAYS = 2                    # a published schedule can skip this many days (closed days) in a row
DIGEST_CAPS = {'plans': 2, 'rare': 5, 'last_chance': 3, 'opening': 4}   # keep it short enough to read
EVENT_WORDS = [                          # special-event billing -> (pattern, how the digest says it)
    (r'q\s*&\s*a', 'Q&A'), (r'in[- ]person', 'in person'), (r'\bintro', 'intro'), (r'premiere', 'premiere'),
    (r'anniversary', 'anniversary'), (r'double[- ]feature', 'double feature'), (r'marathon', 'marathon'),
    (r'\bguest', 'guest'), (r'conversation with', 'conversation'),
]


def rarity(s, showings, venues, this_year):
    """(score, reasons) for one screening of a film shown `showings` times at
    `venues` theatres in the digest window. Rewards what makes a screening hard
    to catch again: few showings, film prints, age, one venue, special events —
    and marks down wide releases, so an anniversary re-release in 30
    multiplex slots doesn't count."""
    score, why = 0, []
    if showings == 1:
        score += 3; why.append('one night only')
    elif showings <= 3:
        score += 2; why.append(f'{showings} showings')
    elif showings <= 6:
        score += 1
    else:
        score -= 2
    fmt = (s.format_label or '').lower()
    if '70mm' in fmt:
        score += 4; why.append('70mm')
    elif '35mm' in fmt or '16mm' in fmt:
        score += 3; why.append('35mm' if '35mm' in fmt else '16mm')
    year = _as_int((s.movie.release_year or '')[:4])
    if year:
        age = this_year - year
        score += 3 if age >= 40 else 2 if age >= 20 else 1 if age >= 5 else 0
        if age >= 5:
            why.append(str(year))
    if venues == 1:
        score += 1
    billing = s.event_label or ''
    for pattern, label in EVENT_WORDS:
        if re.search(pattern, billing, re.I):
            score += 2; why.append(label)
            break
    return score, why


def is_last_chance(final_start, theatre_ids, horizon):
    """A film's last listed showing is really its last only if every theatre
    showing it has published its full schedule well past that date — otherwise
    the run may just extend beyond a theatre's one-week listing horizon."""
    return all(horizon.get(tid, final_start) >= final_start + LAST_CHANCE_MARGIN for tid in theatre_ids)


def schedule_horizons(group, now):
    """{theatre_id: the date through which it has published its full schedule}.
    Theatres list regular films only a week or so out but special events months
    ahead, so a theatre's latest showtime says nothing about whether a film's
    run continues. Instead: a full day has at least half the theatre's typical
    daily showtimes (the median of the coming week's days that have any), and
    the schedule runs from today through the last full day before more than
    SCHEDULE_GAP_DAYS days in a row that aren't — so a lone event later on, or
    an empty day lowering the typical count, never stretches it."""
    rows = (_group_showtime_query(group)
            .with_entities(Showtime.theatre_id, db.func.date(Showtime.start_time), db.func.count(Showtime.id))
            .filter(Showtime.start_time >= now, Showtime.start_time < now + timedelta(days=90))
            .group_by(Showtime.theatre_id, db.func.date(Showtime.start_time)).all())
    per_day = {}
    for tid, day, n in rows:
        per_day.setdefault(tid, {})[(datetime.fromisoformat(str(day)).date() - now.date()).days] = n
    horizons = {}
    for tid, days in per_day.items():
        week = sorted(n for d, n in days.items() if d < 7)
        threshold = max(1, week[len(week) // 2] / 2) if week else 1
        last, gap = 0, 0
        for d in range(max(days) + 1):
            if days.get(d, 0) >= threshold:
                last, gap = d, 0
            else:
                gap += 1
                if gap > SCHEDULE_GAP_DAYS:
                    break
        horizons[tid] = datetime.combine(now.date() + timedelta(days=last), datetime.max.time())
    return horizons


def screening_card(showtime, group_id):
    """A screening as that club's Discord shows it: going / maybe name only
    members in its server; going_more / maybe_more count everyone else."""
    rsvps = (RSVP.query.filter(RSVP.showtime_id == showtime.id, RSVP.group_id == group_id,
                               RSVP.status.in_(('going', 'maybe'))).order_by(RSVP.created_at).all())
    card = {'showtime_id': showtime.id, 'title': showtime.movie.title,
            'start_time': showtime.start_time.isoformat(),
            'theatre': showtime.theatre.name, 'theatre_short': showtime.theatre.short_name or showtime.theatre.name,
            'theatre_color': showtime.theatre.color,
            'format_label': showtime.format_label, 'poster_url': showtime.movie.poster_url,
            'site_path': f'/calendar?showtime={showtime.id}'}
    for status in ('going', 'maybe'):
        shown, more = split_present([r.user for r in rsvps if r.status == status], group_id)
        card[status] = [{'name': u.name, 'discord_user_id': u.discord_user_id} for u in shown]
        card[f'{status}_more'] = more
    return card


# ─── Shared AI (R6a) ──────────────────────────────────────────────────────────
# backend/ai.py owns the model choice for everything AI: the site's poll
# drafts and the bot's chatbot (which calls /api/internal/ai/chat). /llm
# overrides are the llm_* settings above; model changes reach the owner by DM
# (an ActivityEvent the bot turns into one).

def _ai_overrides():
    rows = {r.key: r.value for r in BotSetting.query.filter(BotSetting.key.in_(('llm_primary', 'llm_fallback')))}
    return {'primary': rows.get('llm_primary', ''), 'fallback': rows.get('llm_fallback', '')}


def _ai_switched(choice, message):
    """Each server process refreshes on its own; tell the owner once per change."""
    import json
    key = '|'.join(str(x) for x in choice) + '|' + hashlib.sha256(
        '\n'.join(l for l in message.split('\n') if l.startswith('• Note')).encode()).hexdigest()[:12]
    row = db.session.get(BotSetting, 'ai_choice')
    if row and row.value == key:
        return
    row = row or BotSetting(key='ai_choice')
    row.value = key
    db.session.add(row)
    db.session.add(ActivityEvent(kind='llm_switch', payload_json=json.dumps({'message': message})))
    db.session.commit()


# The model choice is shared by the server processes (ai.py): a setting each
# re-reads, and a lease so only one checks Groq at a time. Their own
# connections, so they never commit (or wait on) a request's work.
AI_CHECK_LEASE = 10 * 60


def _ai_load_shared():
    with db.engine.connect() as conn:
        value = conn.execute(db.text("SELECT value FROM bot_setting WHERE key = 'ai_models'")).scalar()
    return _json.loads(value) if value else None


def _ai_save_shared(state):
    with db.engine.begin() as conn:
        conn.execute(db.text("INSERT OR REPLACE INTO bot_setting (key, value) VALUES ('ai_models', :v)"),
                     {'v': _json.dumps(state)})


def _ai_claim_check():
    now = time.time()
    with db.engine.begin() as conn:
        conn.execute(db.text("INSERT OR IGNORE INTO bot_setting (key, value) VALUES ('ai_check_at', '0')"))
        took = conn.execute(db.text("UPDATE bot_setting SET value = :now WHERE key = 'ai_check_at' "
                                    "AND CAST(value AS REAL) < :cut"), {'now': str(now), 'cut': now - AI_CHECK_LEASE})
    return took.rowcount == 1


def _ai_spend_search(feature, limit):
    """Count one of a feature's web searches for today (UTC), or False when they're used up."""
    today = _utcnow_naive().date().isoformat()
    key = f'ai_searches_{feature}'
    with db.engine.begin() as conn:
        conn.execute(db.text("INSERT OR IGNORE INTO bot_setting (key, value) VALUES (:k, '')"), {'k': key})
        day, _, used = (conn.execute(db.text("SELECT value FROM bot_setting WHERE key = :k"), {'k': key}).scalar() or '').partition(' ')
        used = int(used) if day == today and used.isdigit() else 0
        if used >= limit:
            return False
        conn.execute(db.text("UPDATE bot_setting SET value = :v WHERE key = :k"), {'k': key, 'v': f'{today} {used + 1}'})
    return True


def _ai_in_context(fn):
    def run():
        with app.app_context():
            fn()
    return run


def _ai():
    import ai
    ai.configure(on_switch=_ai_switched, load_overrides=_ai_overrides, load_shared=_ai_load_shared,
                 save_shared=_ai_save_shared, claim_check=_ai_claim_check, in_context=_ai_in_context,
                 spend_search=_ai_spend_search)
    return ai


def start_ai_check():
    """A server process starting: adopt the shared model choice, or check
    Groq in the background, so the first chat never waits on it."""
    import threading

    def run():
        time.sleep(5)
        try:
            with app.app_context():
                if os.environ.get('GROQ_API_KEY'):
                    _ai().prepare()
        except Exception as e:
            print(f'ai: start-up check failed: {e}')
    threading.Thread(target=run, name='ai-prepare', daemon=True).start()


# ─── Init ─────────────────────────────────────────────────────────────────────
# Migrations, backfills and seeding live in migrations.py (imported below, with the routes).

# ─── WAL mode for better concurrency ─────────────────────────────────────────

@app.before_request
def enable_wal():
    if not getattr(app, '_wal_enabled', False):
        try:
            db.session.execute(db.text("PRAGMA journal_mode=WAL"))    # kept in the file: readers never wait on a writer
            app._wal_enabled = True
        except Exception:
            pass


# ─── Keeping the public pages warm (R7b) ─────────────────────────────────────
# Building Discover from scratch takes seconds on the NAS, so the first visitor
# after a quiet spell waited (and the app could give up). Each server process
# rebuilds the common public responses every few minutes instead, in the
# background. Turned on by WARM_PUBLIC_CACHE=1 (the Docker entrypoint).

WARM_EVERY_SECONDS = 240


def _warm_urls(city, today):
    """The public views most visits open first, for one city (the same URLs
    the site asks for: it adds ?city= to every call)."""
    days = lambda n: (today + timedelta(days=n)).isoformat()
    urls = ['/api/discover', '/api/discover/browse?when=week', '/api/theatres-overview', '/api/theatres-map',
            '/api/discover/doubles', '/api/discover/spotlights',
            f'/api/discover/calendar?from={today.isoformat()}&to={days(6)}',      # Week
            f'/api/discover/calendar?from={today.isoformat()}&to={days(13)}']     # Agenda
    return [u + ('&' if '?' in u else '?') + f'city={city}' for u in urls]


def start_warming():
    import threading

    def loop():
        time.sleep(3)
        while True:
            client = app.test_client()
            with app.app_context():
                urls = [u for c in places.active_cities() for u in _warm_urls(c.slug, places.today_in(c.slug))]
            for url in urls:
                try:
                    client.get(url, headers={'X-Internal-Token': INTERNAL_API_TOKEN, 'X-Warm': '1'})
                except Exception as e:            # never let warming take a worker down
                    print(f'warm-up of {url} failed: {e}')
            time.sleep(WARM_EVERY_SECONDS)
    threading.Thread(target=loop, name='warm-public-pages', daemon=True).start()


if os.environ.get('WARM_PUBLIC_CACHE') == '1':      # the real server (not tests or scripts)
    start_warming()
    start_ai_check()
    import backup
    backup.start_nightly()


from migrations import migrate, prepare_db, seed_theatres  # noqa: E402,F401 — re-exported

# ─── Routes ───────────────────────────────────────────────────────────────────
# Each area registers its routes on `app` when imported (routes/*.py).
from routes import (alerts, auth, challenges, clubs, discord, help, internal, people, plans, polls,  # noqa: E402,F401
                    quizzes, schedule, social, tournaments)



if __name__ == '__main__':
    prepare_db()
    import config_check
    config_check.report()
    app.run(debug=True, port=5001)
