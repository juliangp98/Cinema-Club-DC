"""No test reaches the internet: a call nobody faked fails at once, as if
offline. (Two used to ask TMDB for real, and the connection they left open
changed later tests.) conftest.py installs it. Groq's client doesn't use requests,
so its way out (httpx) is shut too, and so is the bot's (aiohttp), but for this machine: tests/fake_discord.py is here."""
import aiohttp
import httpx
import requests

REAL_SEND = requests.adapters.HTTPAdapter.send            # for a test that fakes the network further down


def _offline(self, request, **_):
    raise requests.ConnectionError(f'tests stay offline: {request.method} {request.url.split("?")[0]}')


def _offline_httpx(self, request):
    raise httpx.ConnectError(f'tests stay offline: {request.method} {request.url.host}{request.url.path}', request=request)


_real_connection = aiohttp.TCPConnector._create_connection


async def _offline_aiohttp(self, req, *a, **k):
    if req.url.host != '127.0.0.1':
        raise aiohttp.ClientConnectionError(f'tests stay offline: {req.method} {req.url.host}{req.url.path}')
    return await _real_connection(self, req, *a, **k)


def install():
    aiohttp.TCPConnector._create_connection = _offline_aiohttp
    requests.adapters.HTTPAdapter.send = _offline
    httpx.HTTPTransport.handle_request = _offline_httpx
