"""The links from the bot's private menus to the site's games, which sign in whoever pressed: the bot knows who that is, and
asks the site for a code that's theirs alone (backend/routes/auth.py, discord_link). Only ever on a message only they see.
It's good for a few minutes and once, and it comes after the #, so no server, log or preview ever gets it."""
import re
from urllib.parse import quote

GAMES = re.compile(r'/(play|challenges|tournaments|polls)([/?]|$)')


async def signed_in(api, url, site, who, first=None):
    """`url`, as a link that signs them in on the way, if it's one of the site's games; else as it is. `who`: what every
    personal call to the backend sends. If the site can't say, it's the plain page: anybody may open that. `first`: called with
    what they start with, if pressing this is what made their account."""
    path = url[len(site):] if url.startswith(site) else ''
    if not GAMES.match(path):
        return url
    try:
        got = await api.post('/api/internal/site-link', who)
        code = got['code']
    except Exception as e:
        if getattr(e, 'status', None) != 404:                  # (404: they've no account, or no club)
            print(f'site link: {e!r}')
        return url
    if first and got.get('first'):
        first(got['first'])
    return f'{site}/auth/discord?next={quote(path, safe="/")}#{code}'
