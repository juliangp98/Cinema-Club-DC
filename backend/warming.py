"""Keeping the public pages warm. Building Discover from scratch takes seconds on the NAS, so the
first visitor after a quiet spell waited (and the app could give up). Each server process rebuilds
the common public responses every few minutes instead, in the background. Turned on by
WARM_PUBLIC_CACHE=1 (the Docker entrypoint)."""
import time
from datetime import timedelta

import places
from app import app, INTERNAL_API_TOKEN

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
