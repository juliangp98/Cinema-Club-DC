"""A sign-in link for someone in the demo club, good for an hour.

    tests/.venv/bin/python tests/demo/signin.py [morgan | ana | ben]     # Morgan runs the club"""
import hashlib
import secrets
import sys
from datetime import timedelta

from settings import MEMBERS, SITE

from app import LoginToken, _utcnow_naive, app, db

who = sys.argv[1] if len(sys.argv) > 1 else 'morgan'
email = MEMBERS[who][2]
if not email:
    sys.exit(f'{who.title()} has only ever used the bot, so there is no email to sign in with.')
token = secrets.token_urlsafe(24)
with app.app_context():
    db.session.add(LoginToken(email=email, token_hash=hashlib.sha256(token.encode()).hexdigest(), purpose='login',
                              expires_at=_utcnow_naive() + timedelta(hours=1)))
    db.session.commit()
print(f'{SITE}/auth/verify?token={token}')
