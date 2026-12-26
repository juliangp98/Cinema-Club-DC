"""What people see of somebody: Settings, Privacy on the site, and Privacy in /profile in Discord. The same page, read and
changed here, whichever end it's from.

  out      "Keep my name out": the bot counts them in the channel and never names them, whatever the choices under it say
           (sharing.keep_out). Turned off, those are as they were
  choices  what the bot may do with their name, kind by kind (sharing.share_choices)
  page     what's on their page here, for the people in their clubs
"""
import sharing

# What's on their page: (what it's called, what it does; on, when that's said differently from off). ABOUT: shorter, for a list in Discord.
PAGE = {
    'taste': ('Your taste', 'Your clubs would see the genres, films and people you picked.', 'Your clubs see the genres, films and people you picked, here and in Discord.'),
    'stars': ('Your stars', "Your clubs see your Letterboxd stars beside your check-ins, with a link to the review, and they count in the club's averages.", None),
    'stats': ('Your stats', 'A line or two about your films, like your weeks in a row, and your month or year on a card. Off: only you see them, they leave the channel too, and your stars don\'t count in the club\'s averages.', None),
    'habits': ('Your movie habits', 'Anyone looking for somebody to challenge sees yours beside theirs, and can ask for a roast.', None),
    'lines': ('Lines from your reviews', 'One can be a clue in Guess from the reviews. Never with your name.', None),
}
ABOUT = {'stats': 'A line or two about your films, and your month or year on a card'}
FROM_LETTERBOXD = ('stars', 'lines')


def _on(user, what):
    return {'taste': bool(user.taste_public), 'stars': bool(user.letterboxd_ratings), 'stats': user.stats_shown is not False, 'habits': user.roastable is not False,
            'lines': user.letterboxd_clues is not False}[what]


def not_there(user):
    """Why nothing of theirs can be in any club's channel: 'no_club' (none of theirs has a server), 'not_linked' or 'not_in_server'. None: it can."""
    from app import GroupMembership
    if not any(sharing.discord_group(m.group_id) for m in GroupMembership.query.filter_by(user_id=user.id, status='active')):
        return 'no_club'
    return 'not_linked' if not user.discord_user_id else 'not_in_server' if not sharing.discord_clubs(user) else None


def channel(user):
    """What their clubs' channel is called, if it's one name for all of them."""
    names = {(s := sharing.discord_server(g)) and s.channel_name for g in sharing.discord_clubs(user)}
    return names.pop() if len(names) == 1 else None


def of(user):
    """{available, reason, channel, out, choices, page: [{key, label, hint, about, on, needs}]}. `needs`: 'letterboxd' for one that's nothing without it."""
    why = not_there(user)
    return {'available': why is None, 'reason': why, 'channel': None if why else channel(user), 'out': bool(sharing.out_since(user)), 'prefs': sharing.share_prefs(user),
            'choices': sharing.share_choices(user),
            'page': [{'key': k, 'label': label, 'hint': (now := lit if lit and _on(user, k) else hint), 'about': ABOUT.get(k, now).rstrip('.'), 'on': _on(user, k),
                      'needs': 'letterboxd' if k in FROM_LETTERBOXD and not user.letterboxd_sync else None} for k, (label, hint, lit) in PAGE.items()]}


def change(user, data):
    """{out: bool}, {choice: [kind, value]}, {page: {what: bool}}: the caller commits. Anything else in there is left alone."""
    if isinstance(data.get('out'), bool):
        sharing.keep_out(user, data['out'])
    choice = data.get('choice')
    if isinstance(choice, (list, tuple)) and len(choice) == 2:
        sharing.set_share_pref(user, *map(str, choice))
    page = data['page'] if isinstance(data.get('page'), dict) else {}
    for what, on in page.items():
        if what not in PAGE or not isinstance(on, bool) or what in FROM_LETTERBOXD and not user.letterboxd_sync:
            continue
        if what == 'stats' and not on and user.stats_shown is not False:
            sharing.take_down_stats(user)
        setattr(user, {'taste': 'taste_public', 'stars': 'letterboxd_ratings', 'stats': 'stats_shown', 'habits': 'roastable', 'lines': 'letterboxd_clues'}[what], on)
