"""What the bot puts up in a club's channel by itself: each one the club's choice. All of them are on in the site's own
club (migrations.py), and off to start with in any other, but for the quotes it's always dropped into the talk. The site
(Club settings) and the bot's own menu show and save the same ones, from here.
"""
from datetime import datetime, timedelta

WHENS = (('day', 'Every day'), ('happens', 'When something happens'), ('month', 'Every week and month'))      # how both list them
SWITCHES = {                                    # Group's column: (its name, what it is in a line, and in a sentence or two, when it's up)
    'tonight_post': ("What's on tonight", "Once a day, if someone's going or a film on a watchlist has a few showings left.",
                     "If someone's going out, or a film on a watchlist is nearly gone.", 'day'),
    'milestones_post': ('Milestones', "Someone's 10th, 25th or 50th film of the year, and anyone taking a theatre's keys.",
                        "Someone's 10th, 25th or 50th film of the year, or a theatre's keys changing hands.", 'happens'),
    'stats_post': ('New stats', "When someone's films add up to something new, three a day at most, and a word when a rating moves.",
                   "When somebody's films add up to something new, like eight weeks in a row. Three a day at most, and now and then a word when somebody's stars for a film move.", 'happens'),
    'quote_replies': ('Quotes in the talk', "In any channel: now and then, a line when someone names a film or who's in it, or talks movies.",
                      "A line from a film, now and then, when people are talking movies, in any channel the bot can write in. An AI service (Groq) may read the message to pick one.", 'happens'),
    'digest_enabled': ('Monday digest', "The week's picks, Mondays at 10 AM. In the Feed on the site, too.",
                       "The week's picks, Mondays at 10 AM. It's in the Feed and members' bells too.", 'month'),
    'recap_post': ("The month's card", 'On the 1st: how many films, who saw the most, whose keys are new.',
                   "On the 1st: how many films, who saw the most, whose keys are new. In January, the year's too.", 'month'),
}
GAMES = {                                       # game_posts.py's kinds, while the club has that game on
    'trivia': ('trivia_enabled', 'Question of the day', 'Around 9 AM. Answers stay private.',
               "Around 9 AM. Ask first: an organizer OKs it, and with no OK by 2 AM it's skipped.", 'day'),
    'bingo_win': ('bingo_enabled', 'Bingo wins', "Who got a line or the full card, with a picture of it. Not for members who turned that off.",
                  "Who got a line or the whole card, with a picture of it.", 'happens'),
    'bingo_card': ('bingo_enabled', "The month's bingo card", 'On the 1st: a picture of the new card.',
                   'On the 1st, a picture of the new card. Ask first: you can reshuffle it before it goes up.', 'month'),
}
SHOWTIMES = ('New showtimes', 'When a theatre books more films. Pick which theatres; the rest wait for the Monday digest.', 'happens')      # Group.announce_enabled_theatres
ORDER = ('tonight_post', 'trivia_post', 'milestones_post', 'stats_post', 'bingo_wins_post', 'quote_replies', 'digest_enabled', 'recap_post', 'bingo_card_post')
ON_OFF = [[False, 'Off'], [True, 'On']]
SAID = {'never': 'Never', 'ask': 'Ask first', 'always': 'Always'}


def rows(group):
    """[{key, label, about, hint, when, value, modes: [[value, its name]]}]: two modes is a switch, its first one off."""
    import game_posts
    out = [{'key': k, 'label': label, 'about': about, 'hint': hint, 'when': when, 'value': bool(getattr(group, k)), 'modes': ON_OFF}
           for k, (label, about, hint, when) in SWITCHES.items()]
    for kind, (game, label, about, hint, when) in GAMES.items():
        if getattr(group, game):
            column = game_posts.SETTINGS[kind]
            out.append({'key': column, 'label': label, 'about': about, 'hint': hint, 'when': when, 'value': getattr(group, column) or 'never',
                        'modes': [[m, SAID[m]] for m in game_posts.MODES[kind]]})
    return sorted(out, key=lambda r: ORDER.index(r['key']))


def page(group, viewer):
    """What the bot posts, as the site's page lists it: {channel: its name, connected, groups: [{key, title, rows}]}, a row with the `last`
    one if there's been one for `viewer` to look at (last_ones). New showtimes
    is a row of its own kind: {…, theatres: the ones whose showtimes go up}. With no server there's only the digest, which the site has too."""
    from app import discord_group, discord_server
    on, server = discord_group(group.id), discord_server(group.id)
    label, hint, when = SHOWTIMES
    here = [r for r in rows(group) if on or r['key'] == 'digest_enabled']
    if on:
        here.insert(next(i for i, r in enumerate(here) if r['when'] == when), {'key': 'announce_theatres', 'label': label, 'hint': hint, 'when': when, 'theatres': announced(group)})
    last = last_ones(group, viewer)
    here = [{**r, 'last': last.get(r['key'])} for r in here]
    return {'connected': on, 'channel': server.channel_name if server else None,
            'groups': [{'key': key, 'title': title, 'rows': mine} for key, title in WHENS if (mine := [r for r in here if r['when'] == key])]}


# ─── The last one ─────────────────────────────────────────────────────────────

def _switch(post):
    """Which of these a post the bot put up by itself is under, or None: one somebody put there."""
    import json
    if post.kind != 'news':
        return {'tonight': 'tonight_post', 'trivia': 'trivia_post', 'bingo_win': 'bingo_wins_post', 'bingo_card': 'bingo_card_post', 'recap': 'recap_post',
                'showtimes': 'announce_theatres', 'digest': 'digest_enabled'}.get(post.kind)
    if json.loads(post.payload_json or '{}').get('by_hand'):
        return None
    return 'stats_post' if post.ref.startswith(('stat:', 'reply:')) else 'milestones_post'


def last_ones(group, viewer):
    """{key: {at, url}}: the last of each that went up by itself and is still there, for somebody to open. Only for people in the club's
    Discord server, who can go and look at any of them: nobody else hears that there was one. The digest is in the Feed too, for all of the club."""
    from app import ClubDigest, discord_server, GamePost, on_discord, utc_iso
    out, server = {}, discord_server(group.id)
    digest = ClubDigest.query.filter_by(group_id=group.id).order_by(ClubDigest.published_at.desc()).first()
    if digest:
        out['digest_enabled'] = {'at': utc_iso(digest.published_at), 'url': '/feed?type=digests'}
    if not server or not on_discord(viewer, group.id):
        return out
    seen = set()
    since = [GamePost.posted_at >= server.linked_at] if server.linked_at else []       # (not from another server they had before)
    for post in GamePost.query.filter(*since, GamePost.group_id == group.id, GamePost.status == 'posted', GamePost.message_id.isnot(None),
                                      GamePost.posted_at.isnot(None)).order_by(GamePost.posted_at.desc(), GamePost.id.desc()):
        key = _switch(post)
        if key and key not in seen:
            seen.add(key)
            if key == 'digest_enabled' and digest and post.posted_at < digest.published_at - timedelta(days=1):       # that one never made it there
                continue
            out[key] = {'at': utc_iso(post.posted_at), 'url': f'https://discord.com/channels/{server.guild_id}/{post.channel_id or server.channel_id}/{post.message_id}'}
        if len(seen) == len(ORDER):
            break
    return out


def went_up(group_id, kind, ref, message_id, channel_id):
    """The bot put up one that isn't in the queue for its posts (new showtimes, the digest): kept, for the last one of its kind."""
    from app import db, Group
    import game_posts
    if not str(message_id or '').isdigit() or not db.session.get(Group, group_id or 0):
        return
    post, _ = game_posts.put(db.session.get(Group, group_id), kind, ref, None, 'posted')
    post.message_id, post.channel_id, post.posted_at = str(message_id)[:30], str(channel_id or '')[:30] or None, datetime.utcnow()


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
