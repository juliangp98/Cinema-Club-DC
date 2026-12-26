"""Signing in: email links, Discord, guest profiles, sessions.

Routes (and their own helpers) moved out of app.py in R9b; shared helpers
and the models are imported from app."""
import hashlib
import random
import re
from urllib.parse import urlencode

from flask import redirect

import accounts
import app as core
import cities
import invites
import joining
import leaving
import links
import lobbies
import places
from app import (AVATAR_COLORS, FRONTEND_URL, LoginToken, User,
    _update_profile_fields, _utcnow_naive, app, current_user,
    datetime, db, follow_discord_avatar, guest_blocked, jsonify,
    request, require_auth, secrets, session, time, timedelta, timezone)
from refused import Refused


DISCORD_API = 'https://discord.com/api/v10'


def _start_session(user):
    """Sign `user` in. Clears any previous session first so a pre-existing
    cookie can't carry over, but for a daily puzzle played before signing in: that's theirs (puzzles.claim)."""
    import puzzles
    try:
        puzzles.claim(user, session.get('visitor'))
        db.session.commit()
    except Exception as e:                                     # a puzzle isn't worth a sign-in, whose link is used up by now
        db.session.rollback()
        print(f'Sign-in: a puzzle played before it was left behind: {type(e).__name__}', flush=True)
    session.clear()
    session.permanent = True
    session['user_id'] = user.id
    session['key'] = user.session_key
    session['guest'] = bool(user.is_guest)
    session['seen'] = int(time.time())


GUEST_IDLE_LIMIT = timedelta(days=90)    # guests: the profile is deleted after this long away


# ─── Guest profiles (R5b) ─────────────────────────────────────────────────────
# A visitor's first RSVP, watchlist add or reaction makes a guest profile and
# signs them into it in this browser. It's private to them, never in any club,
# lasts 90 days from their last visit, and becomes a full account when they add
# an email or Discord — or folds into the account they have. One who starts a
# poll with friends, or comes by a link to somebody's, gives a name (lobbies.py, links.py).

GUEST_CAP_PER_HOUR = 5
GUEST_CAP_PER_DAY = 20
LINK_CAP_PER_HOUR, LINK_CAP_PER_DAY = 40, 100      # with somebody's link (links.py): a room full of friends is one address


def _ip_hash():
    """A keyed hash of the visitor's address: enough to cap guest creation,
    useless for recovering the address."""
    return hashlib.sha256(f"{app.secret_key}|{_client_ip()}".encode()).hexdigest()


def expire_guests(now=None):
    """Delete guest profiles nobody has used for GUEST_IDLE_LIMIT."""
    now = now or places.server_now()
    stale = User.query.filter(User.is_guest.is_(True), User.last_seen_at < now - GUEST_IDLE_LIMIT).limit(200).all()
    for g in stale:
        lobbies.leave_all(g)
        if lobbies.took_part(g):
            leaving.guest_gone(g)                       # a poll they voted in, or a game they lost, stays right
        else:
            accounts.delete_account(g)
    return len(stale)


def keep_guest(guest, **fields):
    """The guest profile becomes a full account (nothing moves). Browsers signed
    into the guest are signed out: whoever asked for the link isn't always who
    opened it."""
    for k, v in fields.items():
        setattr(guest, k, v)
    guest.is_guest, guest.guest_ip_hash, guest.session_key = False, None, secrets.token_hex(16)
    return guest


def new_guest(name='Guest', by_link=False):
    """A guest profile, and this browser signed into it. Raises Refused when there've been too many from here. Commits."""
    h, now = _ip_hash(), _utcnow_naive()
    mine = User.query.filter(User.is_guest.is_(True), User.guest_ip_hash == h)
    hour, day = (LINK_CAP_PER_HOUR, LINK_CAP_PER_DAY) if by_link else (GUEST_CAP_PER_HOUR, GUEST_CAP_PER_DAY)
    if (mine.filter(User.created_at >= now - timedelta(hours=1)).count() >= hour
            or mine.filter(User.created_at >= now - timedelta(days=1)).count() >= day):
        raise Refused('Too many new profiles from here. Try again later.', 429)
    expire_guests()
    guest = User(name=name, is_guest=True, is_active=True, avatar_color=random.choice(AVATAR_COLORS),
                 last_seen_at=places.server_now(), guest_ip_hash=h, created_at=now)
    db.session.add(guest)
    db.session.commit()
    _start_session(guest)
    return guest


@app.route('/api/auth/guest', methods=['POST'])
def create_guest():
    """Make a guest profile and sign into it (or return whoever's signed in)."""
    user = current_user()
    if user:
        return jsonify({'user': user.own_dict()})
    return jsonify({'user': new_guest().own_dict()}), 201


# Emailed sign-in links: single-use, short-lived, rate-limited per address and
# per client so the form can't be used to flood someone's inbox.
SIGNIN_LINK_TTL = timedelta(minutes=15)
SIGNIN_RATE_WINDOW = timedelta(minutes=15)
SIGNIN_MAX_PER_EMAIL = 5
SIGNIN_MAX_PER_IP = 20
EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')


def _hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _client_ip():
    """The real client address. Requests arrive via Cloudflare's tunnel and
    nginx, so remote_addr is a proxy; Cloudflare supplies the original IP."""
    forwarded = (request.headers.get('X-Forwarded-For') or '').split(',')[0].strip()
    return (request.headers.get('CF-Connecting-IP') or forwarded or request.remote_addr or '')[:64]


def _issue_signin_link(email, purpose, name=None, join=None):
    """Create a one-time token and email its link. Returns an error response
    when rate-limited or the email couldn't be sent, otherwise None. `join`: a
    member's invite link they're signing in to ask with; it's kept here because
    the email is often opened in another browser."""
    now = _utcnow_naive()
    since = now - SIGNIN_RATE_WINDOW
    ip = _client_ip()
    recent = LoginToken.query.filter(LoginToken.created_at > since, LoginToken.purpose != 'invite')
    if (recent.filter(LoginToken.email == email).count() >= SIGNIN_MAX_PER_EMAIL
            or (ip and recent.filter(LoginToken.request_ip == ip).count() >= SIGNIN_MAX_PER_IP)):
        return jsonify({'error': f"Too many {'emails' if purpose == 'delete' else 'sign-in emails'} requested. Try again in 15 minutes."}), 429

    token = secrets.token_urlsafe(32)
    asker = current_user()
    join = join if isinstance(join, str) and re.fullmatch(r'[A-Za-z0-9_-]{20,64}', join) else None
    db.session.add(LoginToken(token_hash=_hash_token(token), email=email, purpose=purpose, join_token=join,
                              name=name, request_ip=ip, expires_at=now + SIGNIN_LINK_TTL,
                              guest_user_id=asker.id if asker and asker.is_guest else None))
    # Old rows only matter for rate limiting; keep the table small.
    LoginToken.query.filter(LoginToken.created_at < now - timedelta(days=1), LoginToken.expires_at < now).delete()
    db.session.commit()
    if not core.email_signin_link(email, f"{FRONTEND_URL}/{'delete-account' if purpose == 'delete' else 'auth/verify'}?token={token}{'&join=1' if join else ''}", purpose):
        other = ' or sign in with Discord' if _discord_oauth_enabled() else ''
        return jsonify({'error': f"We couldn't send the email just now. Try again in a few minutes{other}."}), 503
    return None

# ─── Routes: Auth ─────────────────────────────────────────────────────────────

@app.route('/api/auth/invite/<token>')
def look_at_invite(token):
    """The club an emailed invite link is for."""
    club = invites.look(token)
    return jsonify({'club': club}) if club else (jsonify({'error': invites.EXPIRED, 'code': 'expired'}), 404)


@app.route('/api/auth/accept-invite', methods=['POST'])
def accept_invite():
    """{token, name}: join by an emailed invite link, as whoever's signed in
    here, or by making the invited address's account ({name} is for that)."""
    data = request.json or {}
    viewer = current_user()
    joined, err = invites.accept(str(data.get('token') or ''), viewer, str(data.get('name') or ''))
    if err:
        return jsonify({'error': err[0], 'code': err[1]}), err[2]
    user, club = joined
    if user is not viewer:
        _start_session(user)
    return jsonify({'user': user.own_dict(), 'group_id': club.id})


@app.route('/api/auth/login', methods=['POST'])
def login():
    """Step 1 of sign-in: email a one-time link. There's no password — opening
    the link proves the person controls the address. Step 2 is /api/auth/verify."""
    data = request.json or {}
    email = (data.get('email') or '').strip().lower()
    if not email:
        return jsonify({'error': 'Email required'}), 400
    if not User.query.filter_by(email=email, is_active=True).first():
        return jsonify({'error': 'No active account for this email. Sign up or ask for an invite!'}), 404
    err = _issue_signin_link(email, 'login', join=data.get('join'))
    if err:
        return err
    return jsonify({'sent': True, 'email': email})


@app.route('/api/auth/signup', methods=['POST'])
def signup():
    """Email a confirmation link; the account is created when it's opened."""
    data = request.json or {}
    email = (data.get('email') or '').strip().lower()
    name = (data.get('name') or '').strip()[:100]

    if not email or not name:
        return jsonify({'error': 'Email and name are required'}), 400
    if not EMAIL_RE.match(email):
        return jsonify({'error': 'Enter a valid email address'}), 400
    if User.query.filter_by(email=email, is_active=True).first():
        return jsonify({'error': 'Account already exists. Try logging in!'}), 409

    err = _issue_signin_link(email, 'signup', name=name, join=data.get('join'))
    if err:
        return err
    return jsonify({'sent': True, 'email': email})


@app.route('/api/auth/verify', methods=['POST'])
def verify_signin():
    """Step 2: redeem an emailed link (single use) and start the session. A
    signup link creates the account, or activates one made for an invite."""
    token = ((request.json or {}).get('token') or '').strip()
    rec = LoginToken.query.filter(LoginToken.token_hash == _hash_token(token),
                                  LoginToken.purpose.in_(('login', 'signup'))).first() if token else None
    now = _utcnow_naive()
    if not rec or rec.used_at or rec.expires_at < now:
        return jsonify({'error': 'This sign-in link is invalid, already used, or expired. '
                                 'Request a new one.'}), 400
    rec.used_at = now

    # A guest who asked for this link keeps their plans: the profile becomes the
    # new account, or folds into the existing one (works on any device).
    guest = db.session.get(User, rec.guest_user_id) if rec.guest_user_id else None
    if guest and not guest.is_guest:
        guest = None
    user = User.query.filter_by(email=rec.email).first()
    if rec.purpose == 'signup':
        if not user and guest:
            user = keep_guest(guest, email=rec.email, name=rec.name or rec.email.split('@')[0])
            guest = None
        elif not user:
            user = User(email=rec.email, name=rec.name or rec.email.split('@')[0],
                        avatar_color=random.choice(AVATAR_COLORS), is_active=True)
            db.session.add(user)
            db.session.flush()
        elif not user.is_active:
            # Invited by a club before they signed up: the invites wait on their Clubs page.
            user.name = rec.name or user.name
            user.is_active = True
    elif not user or not user.is_active:
        db.session.commit()
        return jsonify({'error': 'That account no longer exists.'}), 400

    if guest and guest.id != user.id:
        accounts.absorb_guest(user, guest)
    join = rec.join_token
    db.session.commit()
    joining.come_in(user)                                     # (Discord connected, and in a club's server)
    _start_session(user)
    return jsonify({'user': user.own_dict(), **({'join': join} if join else {})})      # the page asks from here (/join/…)


DISCORD_LINK_TTL = timedelta(minutes=5)
OLD_LINK = 'That link was only good for a few minutes, and once. Open the game in Discord again for a new one.'


def discord_link(user):
    """A one-time code that signs `user` in on the site (from_discord), for a link in a menu only they see. The bot asks
    for one each time it draws such a link (routes/internal/people.py). Commits."""
    token, now = secrets.token_urlsafe(24), _utcnow_naive()
    db.session.add(LoginToken(token_hash=_hash_token(token), email=f'discord:{user.id}', purpose='discord', expires_at=now + DISCORD_LINK_TTL))
    LoginToken.query.filter(LoginToken.purpose == 'discord', LoginToken.expires_at < now - timedelta(hours=1)).delete()      # one a screen: they add up
    db.session.commit()
    return token


@app.route('/api/auth/from-discord', methods=['POST'])
def from_discord():
    """{token, go?}: a link somebody pressed in the bot's menu. First, whose account it is, so nobody's signed in as somebody
    else without seeing it: {name, handle (theirs at Discord), you: signed in as them already, plans: a guest profile here
    would move to it}. With `go`, sign in; that works once."""
    data = request.get_json(silent=True)
    data = data if isinstance(data, dict) else {}
    token, now = data.get('token'), _utcnow_naive()
    rec = LoginToken.query.filter_by(token_hash=_hash_token(token), purpose='discord', used_at=None).first() if isinstance(token, str) and token else None
    user = db.session.get(User, int(rec.email.split(':')[1])) if rec and rec.expires_at >= now else None
    if not user or not user.is_active:
        return jsonify({'error': OLD_LINK}), 400
    viewer = current_user()
    here, guest = bool(viewer and viewer.id == user.id), viewer if viewer and viewer.is_guest else None
    said = {'name': user.name, 'handle': user.discord_username, 'you': here, 'plans': bool(guest)}
    if not here and data.get('go') is not True:
        return jsonify(said)
    # The first to use it has it, whichever of the server's processes they reach
    if not LoginToken.query.filter_by(id=rec.id, used_at=None).update({'used_at': now}):
        db.session.rollback()
        return jsonify({'error': OLD_LINK}), 400
    if guest:                                                 # their plans from before come along, as with any sign-in
        accounts.absorb_guest(user, guest)
    db.session.commit()
    if not here:
        _start_session(user)
    return jsonify({**said, 'you': True, 'user': user.own_dict()})


@app.route('/api/auth/logout', methods=['POST'])
def logout():
    session.clear()
    return jsonify({'ok': True})


@app.route('/api/auth/me')
def me():
    user = current_user()
    if not user:
        return jsonify({'user': None})
    return jsonify({'user': user.own_dict()})


@app.route('/api/auth/profile', methods=['PUT'])
@require_auth
def update_profile():
    user = current_user()
    data = request.json

    if 'name' in data and data['name'].strip():
        user.name = links.a_guests(user, data['name']) if user.is_guest else data['name'].strip()[:100]
    if 'avatar_color' in data and data['avatar_color'] in AVATAR_COLORS:
        user.avatar_color = data['avatar_color']
    if 'city' in data:                                    # the top bar's city menu (None: guess again)
        user.city = cities.clean(data['city'])
    _update_profile_fields(user, data)

    db.session.commit()
    return jsonify({'user': user.own_dict()})


@app.route('/api/me/discord-link-code', methods=['POST'])
@require_auth
def discord_link_code():
    """Generate a short-lived code the user enters in Discord: /profile, Account."""
    user = current_user()
    blocked = guest_blocked(user)
    if blocked:
        return blocked
    code = ''.join(secrets.choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(6))
    user.discord_link_code = code
    user.discord_link_code_expires = datetime.now(timezone.utc) + timedelta(minutes=10)
    db.session.commit()
    return jsonify({'code': code, 'expires_in_minutes': 10})


def _discord_oauth_enabled():
    return bool(core.DISCORD_CLIENT_ID and core.DISCORD_CLIENT_SECRET)


def _discord_redirect_uri():
    # nginx (and Vite in dev) proxy /api to Flask, so the callback lives on the site's origin.
    return f"{FRONTEND_URL}/api/auth/discord/callback"


@app.route('/api/auth/providers')
def auth_providers():
    """Which sign-in options the login page should offer."""
    return jsonify({'discord': _discord_oauth_enabled()})


@app.route('/api/auth/discord/start')
def discord_oauth_start():
    """Begin "Sign in with Discord" (mode=login), or "Connect Discord" for the
    signed-in user (mode=connect), or confirm it's them (mode=sure: account.py).
    Only the `identify` scope is requested."""
    if not _discord_oauth_enabled():
        return redirect(f"{FRONTEND_URL}/?{urlencode({'discord_error': 'unavailable'})}")
    viewer = current_user()
    asked = request.args.get('mode')
    mode = asked if asked in ('connect', 'sure') and viewer and not viewer.is_guest else 'login'
    state = secrets.token_urlsafe(24)
    # Where to land afterwards: only a path on this site (never another host).
    nxt = request.args.get('next') or '/'
    nxt = nxt if nxt.startswith('/') and not nxt.startswith('//') and '\\' not in nxt else '/'
    session['discord_oauth'] = {'state': state, 'mode': mode, 'next': nxt[:300]}
    return redirect('https://discord.com/oauth2/authorize?' + urlencode({
        'client_id': core.DISCORD_CLIENT_ID, 'response_type': 'code', 'scope': 'identify',
        'redirect_uri': _discord_redirect_uri(), 'state': state, 'prompt': 'consent' if mode == 'sure' else 'none',
    }))


@app.route('/api/auth/discord/callback')
def discord_oauth_callback():
    """Discord sends the browser back here. Login: sign into the account with
    that Discord id, creating a Discord-only one if needed. Being in a club's server is being in the club
    (joining.by_server), here as when they press something there. Connect: attach Discord to the signed-in account, merging a
    Discord-only account the member made through the bot."""
    import requests
    pending = session.pop('discord_oauth', None)

    def back(**params):
        # One line per attempt in `docker logs cinemaclub-backend`, so a failed
        # sign-in is never silent (no ids or codes logged).
        print(f"Discord {pending['mode'] if pending else 'sign-in'}: {params} -> {FRONTEND_URL}"
              f" (cookie {'present' if pending else 'missing'}, host {request.host})", flush=True)
        nxt = (pending or {}).get('next') or '/'
        return redirect(f"{FRONTEND_URL}{nxt}{'&' if '?' in nxt else '?'}{urlencode(params)}")

    if not pending or not request.args.get('state') or \
            not secrets.compare_digest(request.args['state'], pending['state']):
        return back(discord_error='expired')
    if request.args.get('error') or not request.args.get('code'):
        return back(discord_error='cancelled')
    try:
        token = requests.post(f'{DISCORD_API}/oauth2/token', timeout=10,
                              auth=(core.DISCORD_CLIENT_ID, core.DISCORD_CLIENT_SECRET),
                              data={'grant_type': 'authorization_code', 'code': request.args['code'],
                                    'redirect_uri': _discord_redirect_uri()})
        token.raise_for_status()
        me = requests.get(f'{DISCORD_API}/users/@me', timeout=10,
                          headers={'Authorization': f"Bearer {token.json()['access_token']}"})
        me.raise_for_status()
        me = me.json()
    except Exception as e:
        print(f'Discord sign-in failed: {e}')
        return back(discord_error='failed')

    discord_id = str(me['id'])
    name = (me.get('global_name') or me.get('username') or 'Discord member')[:100]
    avatar = (f"https://cdn.discordapp.com/avatars/{discord_id}/{me['avatar']}.png?size=128"
              if me.get('avatar') else None)
    existing = User.query.filter_by(discord_user_id=discord_id).first()

    if pending['mode'] == 'sure':
        from routes import account
        user = current_user()
        if not user or user.discord_user_id != discord_id:
            return back(discord_error='signed_out' if not user else 'not_you')
        account.sure(user)
        return back(discord='sure')

    if pending['mode'] == 'connect':
        user = current_user()
        if not user:
            return back(discord_error='signed_out')
        if existing and existing.id != user.id:
            if existing.email is not None:
                return back(discord_error='taken')
            accounts.merge(user, existing)
        user.discord_user_id = discord_id
        user.discord_username = (me.get('username') or '')[:40] or None
        follow_discord_avatar(user, avatar)
        db.session.commit()
        joining.come_in(user)
        return back(discord='connected')

    viewer = current_user()
    guest = viewer if viewer and viewer.is_guest else None
    user = existing
    if user and not user.is_active:
        return back(discord_error='inactive')
    if not user and guest:                 # the guest profile becomes the account
        user = keep_guest(guest, discord_user_id=discord_id, name=name)   # picture: below
        guest = None
    elif not user:
        user = User(discord_user_id=discord_id, name=name, avatar_color=random.choice(AVATAR_COLORS),
                    is_active=True)
        db.session.add(user)
    if guest:                              # signing into an existing account: bring the guest's plans
        accounts.absorb_guest(user, guest)
    if user.email is None:             # Discord-only accounts track Discord's name
        user.name = name
    follow_discord_avatar(user, avatar)
    user.discord_username = (me.get('username') or '')[:40] or None
    db.session.commit()
    joining.come_in(user)
    _start_session(user)
    return back(discord='signed_in')
