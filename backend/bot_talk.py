"""Whether CinemaBot talks back in a club: what its AI writes when somebody tags it, DMs it or names a film. Anybody in the club
turns it off for a while with /quiet, if they've had enough of it, and whoever runs the club until they turn it on again (there, or in Club settings on
the site). It's off from that second: the bot asks here before it answers, and again before it sends what the AI wrote. Its menus, games, posts and the lines it knows
by heart aren't the AI's, and carry on. Off, it still says how something works, in the Help guide's own words.
"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

FOREVER = datetime(9999, 1, 1)                  # Group.chat_off_until: until somebody turns it on again
MORNING = 9                                     # when the bot's own posts start, too
CHOICES = (('15m', '15 minutes'), ('1h', 'An hour'), ('morning', 'Until 9 in the morning'), ('off', "Until it's turned back on"))
ANYBODY = ('15m', '1h', 'morning')              # …the ones that are anybody's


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
    """Off for one of CHOICES from now, or 'on', by whoever runs the club. Anything else changes nothing. The caller commits."""
    if how == 'on' or how in dict(CHOICES):
        group.chat_off_until, group.chat_off_by = _until(group, how, now or datetime.utcnow()), None


def may_wake(group, discord_id):
    """Whoever turned it off can turn it on early. (So can whoever runs the club, whoever that was: anybody else would only overrule them.)"""
    return off(group) and bool(discord_id) and group.chat_off_by == str(discord_id)


def ask(group, how, discord_id, now=None):
    """The same, by anybody in the club: None, or what's in the way. It can be off for longer, whoever did it, and never for less."""
    now = now or datetime.utcnow()
    was = off(group, now)
    if how == 'on':
        if was and group.chat_off_by != str(discord_id):
            return "Only whoever turned it off, or whoever runs the club, can turn it back on early."
    elif how not in ANYBODY:
        return 'Only whoever runs the club can turn it off for good. Pick how long.' if how in dict(CHOICES) else 'Pick how long.'
    elif was and group.chat_off_by != str(discord_id):
        if group.chat_off_until >= _until(group, how, now):
            return "It's off for at least that long already."
        by = group.chat_off_by and str(discord_id)                 # (turned off by whoever runs the club, it stays theirs to turn on)
        choose(group, how, now)
        group.chat_off_by = by
        return None
    choose(group, how, now)
    group.chat_off_by = None if how == 'on' else str(discord_id)
    return None


def forget(discord_id):
    """Somebody deleted their account: it stays off for as long as they'd said, and nothing says it was them."""
    from app import Group
    if discord_id:
        Group.query.filter_by(chat_off_by=str(discord_id)).update({'chat_off_by': None}, synchronize_session='fetch')
