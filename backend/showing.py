"""Where the bot's answers start: just for whoever asked, or in the channel.

A club chooses for eight kinds of answer (Club settings → Who sees answers, or the bot's
own menu); Group.show_json holds only what it changed. What wins, in order:
what the person picks this time, their own Always or Never for that kind
(share_prefs, where the kind has one), the club's choice, the one here.

Some things are never posted whatever this says (ballots, For you, alerts,
Letterboxd, the account, settings and help): the bot has no Post button there,
so they aren't in this list. The list is the only copy: the site's rows and the
bot's menu both read it.
"""
import json

ME, CHANNEL = 'me', 'channel'
PLACES = (ME, CHANNEL)
# key: (its name, what it covers, where it starts, the person's own sharing choice for it)
KINDS = {
    'films': ('Film cards', 'One film and when it plays.', CHANNEL, None),
    'lists': ('Lists', "What's on, what a search finds, a theatre, Surprise me.", ME, None),
    'rsvp': ('Going and Maybe', "Private, with a button to post it. Can't go is never posted.", ME, 'rsvp'),
    'board': ('Leaderboard, the month, keys', 'Who has seen the most, the month so far, and who holds which theatre.', CHANNEL, None),
    'games': ('Game scores', 'How a solo game went, your bingo card and roasts. Never an answer.', ME, None),
    'challenges': ('Challenges and tournaments', 'Being challenged, and how it ended.', CHANNEL, 'challenge'),
    'polls': ('Polls', 'Opening one, and its results. Never anyone\'s ballot.', CHANNEL, 'poll'),
    'quotes': ('Quotes', 'A line from a film.', CHANNEL, None),
}


def _changed(group):
    try:
        raw = json.loads(group.show_json or '{}') if group else {}
    except ValueError:
        raw = {}
    return {k: v for k, v in raw.items() if k in KINDS and v in PLACES} if isinstance(raw, dict) else {}


def places_for(group):
    """{kind: 'me' | 'channel'} for a club, every kind."""
    changed = _changed(group)
    return {k: changed.get(k, start) for k, (_, _, start, _) in KINDS.items()}


def choose(group, values):
    """Change some of them: {kind: place}. An error in words, or None. Caller commits."""
    if not isinstance(values, dict) or any(k not in KINDS or v not in PLACES for k, v in values.items()):
        return 'Each kind of answer starts with only you, or in the channel.'
    now = {**places_for(group), **values}
    group.show_json = json.dumps({k: v for k, v in now.items() if v != KINDS[k][2]})
    return None


def kinds():
    """The eight, for the site's rows and the bot's menu."""
    return [{'key': k, 'label': label, 'about': about, 'start': start, 'own': own}
            for k, (label, about, start, own) in KINDS.items()]
