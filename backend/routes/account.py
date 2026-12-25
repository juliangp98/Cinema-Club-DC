"""Your account as a whole (Settings, Account): signing out everywhere, and deleting it (leaving.py)."""
import time

import app as core
import leaving
from app import (LoginToken, PushSubscription, User, _utcnow_naive, app, current_user, db, jsonify, request, require_auth, secrets, session)
from refused import Refused
from routes import auth

DELETE_LINK_OLD = "That link has run out, or it's been used. Ask for a new one."


def sure(user):
    """They've just confirmed that this is them: an emailed link, or Discord."""
    session['sure'] = {'id': user.id, 'at': int(time.time())}


def is_sure(user):
    said = session.get('sure') or {}
    return bool(user) and said.get('id') == user.id and time.time() - said.get('at', 0) < leaving.SURE_FOR.total_seconds()


@app.route('/api/me/sign-out-everywhere', methods=['POST'])
@require_auth
def sign_out_everywhere():
    """Every other browser is signed out at its next click, sign-in links that haven't been used stop working, and push stops on the
    other devices. This one stays: {endpoint: its own push address, if it has one}."""
    user = current_user()
    user.session_key = secrets.token_hex(16)
    LoginToken.query.filter(LoginToken.email.in_([e for e in (user.email, f'discord:{user.id}') if e]), LoginToken.used_at.is_(None),
                            LoginToken.purpose.in_(('login', 'discord', 'delete'))).update({'used_at': _utcnow_naive()}, synchronize_session=False)
    PushSubscription.query.filter(PushSubscription.user_id == user.id,
                                  PushSubscription.endpoint != str((request.json or {}).get('endpoint') or '')).delete(synchronize_session=False)
    db.session.commit()
    session['key'] = user.session_key
    return jsonify({'ok': True})


@app.route('/api/me/leaving')
@require_auth
def about_leaving():
    """What deleting your account would take (leaving.what_goes), and whether you've confirmed it's you."""
    user = current_user()
    if user.is_guest:
        raise Refused("There's no account here to delete.", 404)
    can = leaving.what_goes(user)
    can['confirm']['discord'] = can['confirm']['discord'] and auth._discord_oauth_enabled()
    return jsonify({**can, 'sure': is_sure(user)})


@app.route('/api/me/leaving/email', methods=['POST'])
@require_auth
def leaving_link():
    """Email you the link that confirms it. It deletes nothing by itself."""
    user = current_user()
    if user.is_guest or not user.email:
        return jsonify({'error': "There's no email on this account. Confirm with Discord instead."}), 400
    return auth._issue_signin_link(user.email, 'delete') or jsonify({'sent': True, 'email': user.email})


@app.route('/api/auth/leaving', methods=['POST'])
def leaving_confirmed():
    """{token} from that email, often opened in another browser: it signs them in, as any emailed link does, and they're sure."""
    token = str((request.json or {}).get('token') or '').strip()
    rec = LoginToken.query.filter_by(token_hash=auth._hash_token(token), purpose='delete').first() if token else None
    user = User.query.filter_by(email=rec.email, is_active=True).first() if rec and not rec.used_at and rec.expires_at >= _utcnow_naive() else None
    if not user or not LoginToken.query.filter_by(id=rec.id, used_at=None).update({'used_at': _utcnow_naive()}):
        db.session.rollback()
        return jsonify({'error': DELETE_LINK_OLD}), 400
    db.session.commit()
    if not core.signed_in(user) or session.get('user_id') != user.id:
        auth._start_session(user)
    sure(user)
    return jsonify({'user': user.own_dict()})


@app.route('/api/me', methods=['DELETE'])
@require_auth
def delete_me():
    """For good, and at once."""
    user = current_user()
    if not is_sure(user):
        return jsonify({'error': "Confirm that it's you first.", 'code': 'not_sure'}), 403
    leaving.erase(user)
    session.clear()
    return jsonify({'gone': True})
