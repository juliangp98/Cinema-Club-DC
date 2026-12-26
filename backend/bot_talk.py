"""Whether CinemaBot talks back in a club: what its AI writes when somebody tags it, DMs it or names a film. Whoever runs the club
turns it off, for a while or until they turn it on again (/quiet, or Club settings on the site), and it's off from that second:
the bot asks here before it answers, and again before it sends what the AI wrote. Its menus, games, posts and the lines it knows
by heart aren't the AI's, and carry on. Off, it still says how something works, in the Help guide's own words.
"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

FOREVER = datetime(9999, 1, 1)                  # Group.chat_off_until: until somebody turns it on again
MORNING = 9                                     # when the bot's own posts start, too
CHOICES = (('15m', '15 minutes'), ('1h', 'An hour'), ('morning', 'Until 9 in the morning'), ('off', "Until it's turned back on"))


def _until(group, how, now):
    if how == 'morning':
        import cities
        import places
        zone = ZoneInfo(cities.get(places.club_city(group)).tz)
        here = now.replace(tzinfo=timezone.utc).astimezone(zone)
        nine = here.replace(hour=MORNING, minute=0, second=0, microsecond=0)
        if nine <= here:
            nine = (nine.replace(tzinfo=None) + timedelta(days=1)).replace(tzinfo=zone)       # (9 by the clock, whatever the clock does that night)
        return nine.astimezone(timezone.utc).replace(tzinfo=None)
    return {'15m': now + timedelta(minutes=15), '1h': now + timedelta(hours=1), 'off': FOREVER, 'on': None}[how]


def off(group, now=None):
    """It's off in this club now."""
    return bool(group and group.chat_off_until and group.chat_off_until > (now or datetime.utcnow()))


def state(group):
    """{on, until: when it's back by itself, or None}."""
    from app import utc_iso
    quiet = off(group)
    return {'on': not quiet, 'until': utc_iso(group.chat_off_until) if quiet and group.chat_off_until != FOREVER else None}


def choose(group, how, now=None):
    """Off for one of CHOICES from now, or 'on'. Anything else changes nothing. The caller commits."""
    if how == 'on' or how in dict(CHOICES):
        group.chat_off_until = _until(group, how, now or datetime.utcnow())
