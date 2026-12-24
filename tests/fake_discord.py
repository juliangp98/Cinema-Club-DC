"""A stand-in for Discord's API, on this machine: enough of it to log a bot in, keep its own emoji, and take messages
and answers. The real discord.py talks to it over HTTP (Route.BASE), so its retries, its errors and what it makes of an
answer are the real thing. Nothing here reaches Discord, and the token is made up.

    async with FakeDiscord() as there:
        there.trouble = 503                 # every emoji request fails like this ('drop': the line goes dead)
        client = await there.log_in(discord.Client(intents=discord.Intents.none()))
"""
import asyncio
import base64
import itertools
import json
import re
import struct

import discord
from aiohttp import web

ME = {'id': '4242', 'username': 'CinemaBot', 'discriminator': '0', 'avatar': None, 'bot': True}
API = '/api/v10'


def said(data, status=200):
    """As Discord sends it: discord.py only reads JSON under exactly this header."""
    return web.Response(body=json.dumps(data).encode(), status=status, headers={'Content-Type': 'application/json'})


def no(status, code, message, **errors):
    return said({'code': code, 'message': message, **({'errors': errors} if errors else {})}, status)


class FakeDiscord:
    def __init__(self):
        self.emojis, self.ids = [], itertools.count(1320000000000000001)              # what the bot owns, oldest first
        self.sent = []                                                  # every upload tried, by name
        self.messages, self.answers = [], []                            # what it was given to show
        self.slow = 0                                                   # seconds before an emoji request is answered
        self.trouble = None                                             # a status, or 'drop'
        self.lasts = None                                               # uploads before the trouble starts
        self.limited = 0                                                # uploads it asks to wait a moment with
        self.lost = 0                                                   # uploads that work, though the answer is a 500
        self.refuses = set()                                            # drawings it won't take, by their name here
        self.once = True                                                # a name can only be there once
        self.together = 1                                               # lists asked for before the first is answered
        self._asked, self._all_asked = 0, asyncio.Event()

    @property
    def names(self):
        return [e['name'] for e in self.emojis]

    async def __aenter__(self):
        app = web.Application()
        app.add_routes([web.get(f'{API}/users/@me', self._me), web.get(f'{API}/oauth2/applications/@me', self._application),
                        web.get(f'{API}/users/@me/guilds', self._nothing), web.put(f'{API}/applications/4242/commands', self._nothing),
                        web.get(f'{API}/applications/4242/emojis', self._list), web.post(f'{API}/applications/4242/emojis', self._create),
                        web.post(f'{API}/channels/{{channel}}/messages', self._message),
                        web.post(f'{API}/interactions/{{id}}/{{token}}/callback', self._answer)])
        self.runner = web.AppRunner(app, shutdown_timeout=0.1)
        await self.runner.setup()
        site = web.TCPSite(self.runner, '127.0.0.1', 0)
        await site.start()
        self.real, discord.http.Route.BASE = discord.http.Route.BASE, f'http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}{API}'
        self.clients = []
        return self

    async def __aexit__(self, *_):
        for client in self.clients:
            await client.close()
        await self.runner.cleanup()
        discord.http.Route.BASE = self.real

    async def log_in(self, client):
        self.clients.append(client)
        await client.login('not-a-real-token')
        return client

    async def _me(self, request):
        return said(ME)

    async def _application(self, request):
        return said({'id': '4242', 'name': 'CinemaBot', 'description': '', 'icon': None, 'bot_public': True, 'bot_require_code_grant': False,
                                  'owner': {'id': '1', 'username': 'owner', 'discriminator': '0', 'avatar': None}, 'verify_key': ''})

    async def _nothing(self, request):
        return said([])

    async def _wrong(self, request):
        """Slow, in trouble, or neither."""
        if self.slow:
            await asyncio.sleep(self.slow)
        if self.trouble == 'drop':
            request.transport.close()
            return web.Response()
        return self.trouble and no(self.trouble, 0, 'Trouble')

    async def _list(self, request):
        self._asked += 1
        if self._asked >= self.together:
            self._all_asked.set()
        listed = [dict(e) for e in self.emojis]
        await self._all_asked.wait()
        return await self._wrong(request) or said({'items': listed})

    async def _create(self, request):
        new = await request.json()
        self.sent.append(new['name'])
        if self.lasts is not None and len(self.sent) > self.lasts:
            self.trouble = self.trouble or 503
        if self.limited:
            self.limited -= 1
            wait = said({'message': 'You are being rate limited.', 'retry_after': 0.5, 'global': False}, 429)
            wait.headers['Via'] = '1.1 google'                          # (without it discord.py takes it for a ban, and gives up)
            return wait
        if wrong := await self._wrong(request):
            return wrong
        picture = base64.b64decode(new['image'].partition('base64,')[2])
        assert re.fullmatch(r'\w{2,32}', new['name']) and new['image'].startswith('data:image/png;base64,') and len(picture) < 256 * 1024
        assert struct.unpack('>II', picture[16:24]) == (128, 128)
        if any(new['name'].startswith(f'cc_{name}_') for name in self.refuses):
            return no(400, 50035, 'Invalid Form Body', image={'_errors': [{'code': 'IMAGE_INVALID', 'message': 'No'}]})
        if self.once and new['name'] in self.names:
            return no(400, 50035, 'Invalid Form Body', name={'_errors': [{'code': 'APPLICATION_EMOJI_NAME_ALREADY_TAKEN', 'message': 'Taken'}]})
        made = {'id': str(next(self.ids)), 'name': new['name'], 'user': ME, 'roles': [], 'require_colons': True, 'managed': False,
                'animated': False, 'available': True}
        self.emojis.append(made)
        if self.lost:
            self.lost -= 1
            return no(500, 0, 'Internal Server Error')
        return said(made, 201)

    def _unknown(self, message):
        """Discord refuses a whole message for a button or an option with an emoji it doesn't know. Text it takes as it is."""
        known = {e['id'] for e in self.emojis}
        for part in (p for row in message.get('components') or [] for p in row['components']):
            for on in (part, *part.get('options', [])):
                if (on.get('emoji') or {}).get('id') and str(on['emoji']['id']) not in known:
                    return no(400, 50035, 'Invalid Form Body', components={'_errors': [{'code': 'BUTTON_COMPONENT_INVALID_EMOJI', 'message': 'Invalid emoji'}]})

    async def _message(self, request):
        message = await request.json()
        if wrong := self._unknown(message):
            return wrong
        self.messages.append(message)
        return said({'id': str(next(self.ids)), 'channel_id': request.match_info['channel'], 'author': ME, 'content': message.get('content') or '',
                                  'timestamp': '2026-12-24T12:00:00+00:00', 'edited_timestamp': None, 'tts': False, 'mention_everyone': False, 'mentions': [],
                                  'mention_roles': [], 'attachments': [], 'embeds': message.get('embeds') or [], 'components': [], 'pinned': False, 'type': 0})

    async def _answer(self, request):
        answer = await request.json()
        if wrong := self._unknown(answer.get('data') or {}):
            return wrong
        self.answers.append(answer)
        return said({'interaction': {'id': request.match_info['id'], 'type': 2, 'response_message_loading': False, 'response_message_ephemeral': True}})
