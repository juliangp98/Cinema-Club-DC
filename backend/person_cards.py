"""Cards about somebody, for their club's channel: their profile, stubs, watchlist, and how they
line up with someone. Whoever is looking at one in Discord can post it, so what's on it is decided
here, and never by who's looking.

At most it's what any member already sees of them in Discord: not what they missed, a taste they
keep to themselves, or where their kernels came from. And when it's anybody else who posts it
(`own` False), only what they've let the channel have (Me → Settings → Privacy):

    Milestones…: off         no profile or stubs with their name on
    Your watchlist: Never    no watchlist
    Your plans: Never        no plans: not which, and not how many
    a film they checked in to that the channel never heard about isn't listed
    any of those three: Never      no roast, which is made from all of them at once

Posting your own is a yes to that one card. A film they said not to share isn't named on either.

A stat goes up by itself, too (stat: one of tidbits.py's), by the rules of their stubs: your own as your club
sees it, someone else's from what the channel has heard, and never when they've turned theirs off. The ones the bot puts
up by itself (stat_news.py) are somebody else's to everyone.

Their month or year (recap: person_recaps.py's) is only theirs to post, as their club sees it.
"""
import re

import club_names
import club_news
import person_recaps
import stubs
import tidbits
import your_stubs
from app import Showtime, User, Watchlist, attended_showtime_ids, compare_members, db, history_items, member_ids, on_discord, share_prefs
from once import once
from refused import Refused

ASKS = {'profile': ('milestones',), 'stubs': ('milestones',), 'watchlist': ('watchlist',),
        'compare': ('milestones', 'watchlist', 'rsvp')}      # any one of these is enough for something to compare


def says_never(user, kind):
    return share_prefs(user)[kind] == 'never'


def may_post(user, group, what, own=False):
    """Whether a card about them can go in the club's channel."""
    if not user or not group or not user.is_active or user.id not in member_ids(group.id) or not on_discord(user, group.id):
        return False
    return own or not all(says_never(user, kind) for kind in ASKS[what])


def may_roast(user, group):
    return may_post(user, group, 'compare', own=True) and not any(says_never(user, kind) for kind in ASKS['compare'])


def _allowed(user, group, what, own=False):
    if not may_post(user, group, what, own=True):
        raise Refused("They aren't in this club's server anymore.", 404)
    if not may_post(user, group, what, own):
        raise Refused(f'{user.name} would rather not have that in the channel.', 403)


def profile(user, group, payload, own=False):
    """Their /profile card. `payload`: the one any member sees."""
    _allowed(user, group, 'profile', own)
    return {**payload, 'kernels': {'kernels': payload['kernels']['kernels']},
            'watchlist_count': payload['watchlist_count'] if own or not says_never(user, 'watchlist') else None,
            'upcoming_rsvps': payload['upcoming_rsvps'] if own or not says_never(user, 'rsvp') else None}


def history(user, group, own=False):
    """Their stubs, newest first."""
    _allowed(user, group, 'stubs', own)
    clubs = {group.id}
    items, counts = history_items(user, False, clubs), your_stubs.counts(user, False, clubs)
    films = stubs.history(user, False, clubs, at=attended_showtime_ids(user.id, clubs))       # (only ones the channel has had)
    if not own:
        items = heard_items(user, group, items)
        counts = {**counts, 'top': None}
    if not items and not films:
        raise Refused("There's nothing on it to post yet." if own else "Nothing on it has been in the channel yet, so it can't be posted.")
    return {'name': user.name, 'user_id': user.id, 'own': False, 'items': items, 'films': films, 'counts': counts}


def stat(group, name, by):
    """One true thing about somebody or about the club (`name`: tidbits.tidbit's), as `by` can put it in the channel."""
    whose = (name.split(':') + [''])[1]
    about = db.session.get(User, int(whose)) if whose.isdigit() else None
    if about:
        own = by is not None and by.id == about.id
        _allowed(about, group, 'stubs', own)
        if not own and (about.stats_shown is False or name.split(':')[0] in tidbits.THEIRS_TO_BRING_UP):
            raise Refused(f'{about.name} would rather not have that in the channel.' if about.stats_shown is False else f"That one's for {about.name} to post.", 403)
        told = tidbits.one(group, name, said=None if own else heard_of(about, group), own=own)
    else:
        told = tidbits.one(group, name, named=set(club_news.nameable(group)), heard=club_news.knows(group))
    if not told:
        raise Refused("It doesn't stand anymore, or it counts films the channel hasn't heard about.", 404)
    return told


def recap(group, user, period):
    """Somebody's month or year (person_recaps.of) as it goes in the channel, and only they put it there: whoever asks has made sure it's them."""
    _allowed(user, group, 'stubs', own=True)
    card = person_recaps.of(group, user, period)
    if not card['films']:
        raise Refused("There's nothing on it to post yet.")
    return card


def heard_of(user, group, facts=None):
    """Which screenings of ours the channel knows they were at, theatre and all (once a request). `facts`: tidbits.facts, if they're at hand."""
    def read():
        ids = {v.show for v in (facts or tidbits.facts(group)).views if v.show and v.who == user.id}
        shows = Showtime.query.options(db.joinedload(Showtime.movie), db.joinedload(Showtime.theatre)).filter(Showtime.id.in_(ids)).all()
        return {sid for sid, it in club_news.heard(group, user, shows).items() if it['at']}
    return once(('heard of', group.id, user.id), read)


def club_stat_names(group, name, user):
    """Whether one of the club's has them in it ("Ana and Bo went together the most"), if they could be named."""
    with club_names.in_club(group.id):
        told = tidbits.one(group, name, named={*club_news.nameable(group), user.id}, heard=club_news.knows(group))
        return bool(told) and re.search(rf'(?<!\w){re.escape(user.name)}(?!\w)', told['text']) is not None


def with_share(group, stats, by):
    """These (tidbits.tidbit) with `share`, what the channel would be told if `by` posted it (None: it can't go there)."""
    def told(t):
        try:
            return stat(group, t['name'], by)
        except Refused:
            return None
    here = on_discord(by, group.id)
    return [{**t, 'share': told(t) if here else None} for t in stats]


def heard_items(user, group, items):
    """Of the screenings they were at, the ones the channel has heard about, and where only if it's heard that."""
    shows = Showtime.query.options(db.joinedload(Showtime.movie)).filter(Showtime.id.in_([i['showtime_id'] for i in items])).all()
    heard = club_news.heard(group, user, shows)
    return [i if heard[i['showtime_id']]['at'] else {**i, 'theatre': None, 'format_label': None}
            for i in items if i['showtime_id'] in heard]


def watchlist(user, group, rows, own=False):
    """What of their watchlist (`rows`) goes on the card."""
    _allowed(user, group, 'watchlist', own)
    shown = [w for w in rows if w.share_discord is not False]
    if not shown:
        raise Refused("There's nothing on it to post yet." if own else "There's nothing on it that can be posted.")
    return shown


def compare(me, other, group):
    """How the two of them line up. `me` is posting it, so it's `other` who has to have allowed what's on it."""
    _allowed(me, group, 'compare', own=True)
    _allowed(other, group, 'compare')
    d = compare_members(me, other, {group.id})
    quiet = {(w.user_id, w.movie_id) for w in Watchlist.query.filter(Watchlist.user_id.in_([me.id, other.id]), Watchlist.share_discord.is_(False))}
    film = dict(Showtime.query.filter(Showtime.id.in_([i['showtime_id'] for i in d['you_go_they_want'] + d['they_go_you_want']])).with_entities(
        Showtime.id, Showtime.movie_id))
    d['both_want'] = [i for i in d['both_want'] if not quiet & {(me.id, i['movie']['id']), (other.id, i['movie']['id'])}]
    d['you_go_they_want'] = [i for i in d['you_go_they_want'] if (other.id, film[i['showtime_id']]) not in quiet]
    d['they_go_you_want'] = [i for i in d['they_go_you_want'] if (me.id, film[i['showtime_id']]) not in quiet]
    if says_never(other, 'watchlist'):
        d.update(both_want=[], you_go_they_want=[])
    if says_never(other, 'rsvp'):
        d.update(both_going=[], they_go_you_want=[])
    d['seen_together'] = [] if says_never(other, 'milestones') else heard_items(other, group, d['seen_together'])
    if not me.taste_public:                              # what they both love says what `me` loves
        d['taste'] = None
    return {**d, 'by': me.name, 'user_id': other.id}
