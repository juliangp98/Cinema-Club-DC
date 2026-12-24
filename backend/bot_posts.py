"""What the bot puts up in a club's channel by itself: each one the club's choice. All of them are on in the site's own
club (migrations.py), and off to start with in any other, but for the quotes it's always dropped into the talk. The site
(Club settings) and the bot's own menu show and save the same ones, from here.
"""

SWITCHES = {                                    # Group's column: (its name, what it is)
    'tonight_post': ("What's on tonight", "Once a day, if someone's going or a film on a watchlist has a few showings left."),
    'milestones_post': ('Milestones', "Someone's 10th, 25th or 50th film of the year, and anyone taking a theatre's keys."),
    'stats_post': ('New stats', "When someone's films add up to something new, three a day at most, and a word when a rating moves."),
    'recap_post': ("The month's card", 'On the 1st: how many films, who saw the most, whose keys are new.'),
    'digest_enabled': ('Monday digest', "The week's picks, Mondays at 10 AM. In the Feed on the site, too."),
    'quote_replies': ('Quotes in the talk', "In any channel: now and then, a line when someone names a film or who's in it, or talks movies."),
}
GAMES = {                                       # game_posts.py's kinds, while the club has that game on
    'trivia': ('trivia_enabled', 'Question of the day', 'Around 9 AM. Answers stay private.'),
    'bingo_card': ('bingo_enabled', "The month's bingo card", 'On the 1st: a picture of the new card.'),
    'bingo_win': ('bingo_enabled', 'Bingo wins', "Who got a line or the full card, with a picture of it. Not for members who said Never to it."),
}
ON_OFF = [[False, 'Off'], [True, 'On']]
SAID = {'never': 'Never', 'ask': 'Ask first', 'always': 'Always'}


def rows(group):
    """[{key, label, about, value, modes: [[value, its name]]}]: two modes is a switch, its first one off."""
    import game_posts
    out = [{'key': k, 'label': label, 'about': about, 'value': bool(getattr(group, k)), 'modes': ON_OFF} for k, (label, about) in SWITCHES.items()]
    for kind, (game, label, about) in GAMES.items():
        if getattr(group, game):
            column = game_posts.SETTINGS[kind]
            out.append({'key': column, 'label': label, 'about': about, 'value': getattr(group, column) or 'never',
                        'modes': [[m, SAID[m]] for m in game_posts.MODES[kind]]})
    return out


def choose(group, values):
    """Change some of them ({column: value}); anything else in there is left alone. The caller commits."""
    import club_news
    import game_posts
    import recaps
    for column in SWITCHES:
        value = values.get(column)
        if not isinstance(value, bool):
            continue
        if column in club_news.COUNTS and getattr(group, column) and not value:
            club_news.forget(group, column)
        if column == 'recap_post' and value and not group.recap_post:
            recaps.start(group)
        setattr(group, column, value)
    for kind, column in game_posts.SETTINGS.items():
        if values.get(column) in game_posts.MODES[kind]:
            setattr(group, column, values[column])


def announced(group):
    """The theatres whose new showtimes go up as they're booked, by slug."""
    return [s.strip() for s in (group.announce_enabled_theatres or '').split(',') if s.strip()] if group else []


def announce(group, slugs):
    """Which theatres those are, from now on. The caller commits."""
    from app import Theatre
    known = {t.slug for t in Theatre.query.all()}
    group.announce_enabled_theatres = ','.join(dict.fromkeys(s for s in slugs if s in known))
