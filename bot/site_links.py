"""The links from the bot's private menus to the site's games, which sign in whoever pressed: the bot knows who that is, and
the site takes its word (backend/routes/auth.py, from_discord). Only ever on a message only they see. A link's good for a
few minutes and once, and its secret comes after the #, so no server, log or preview ever gets it."""
import base64
import hashlib
import hmac
import re
import secrets
import time
from urllib.parse import quote

from api import INTERNAL_API_TOKEN

GAMES = re.compile(r'/(play|challenges|tournaments|polls)([/?]|$)')
MINUTES = 5


def token(discord_id, now=None):
    """'<who>.<until when>.<once>.<the proof>'."""
    said = f'{int(discord_id)}.{int(now or time.time()) + MINUTES * 60}.{secrets.token_urlsafe(9)}'
    key = hmac.new(INTERNAL_API_TOKEN.encode(), b'site-link', hashlib.sha256).digest()
    return f"{said}.{base64.urlsafe_b64encode(hmac.new(key, said.encode(), hashlib.sha256).digest()).decode().rstrip('=')}"


def signed_in(url, site, discord_id):
    """`url`, as a link that signs them in on the way, if it's one of the site's games; else as it is."""
    path = url[len(site):] if url.startswith(site) else ''
    if not INTERNAL_API_TOKEN or not GAMES.match(path):
        return url
    return f'{site}/auth/discord?next={quote(path, safe="/")}#{token(discord_id)}'
