"""No test reaches the internet: a call nobody faked fails at once, as if
offline. (Two used to ask TMDB for real, and the connection they left open
changed later tests.) conftest.py installs it."""
import requests

REAL_SEND = requests.adapters.HTTPAdapter.send            # for a test that fakes the network further down


def _offline(self, request, **_):
    raise requests.ConnectionError(f'tests stay offline: {request.method} {request.url.split("?")[0]}')


def install():
    requests.adapters.HTTPAdapter.send = _offline
