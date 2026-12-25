"""What goes to Discord. Nothing done on the site posts to #movies unless the member chooses to: per
kind, "ask" (a prompt after acting), "always" or "never" (a Share button is
still there). Each post is a DiscordPost the bot works through; it stays in
step with the site (edited when an RSVP or poll changes, deleted when what it
shows is gone) and never @-pings anyone. Only clubs with a Discord server
(connected with /setup; the home club always) have any of this.

And only members who've linked Discord AND are in that club's server
(on_discord) ever appear there: their own shares, comments, names in lists,
pings. Anyone else is at most a count ("and 2 more"), whatever their
settings say; and so is whoever keeps their name out (keep_out). Every question here is about one club: in server A doesn't
mean seen in club B's."""
from datetime import datetime, timedelta

import app as core
import club_names
import places
import sent_once
from once import once
from app import (Challenge, ChallengePlayer, Closest, db, DiscordPost, DiscordServer, DiscordServerMember, GamePost, Group, GroupMembership, Poll, PollCategory, PollVote, RSVP,
                 SharedRsvp, Showtime, ShowtimeThread, Tournament, TournamentPlayer, User)

SHARE_KINDS = ('rsvp', 'poll', 'comment', 'watchlist', 'games', 'challenge', 'milestones')
SHARE_CHOICES = ('ask', 'always', 'never')
# Kinds where Ask makes no sense (it happens on its own) — and what they start as.
SHARE_ONLY = {'games': ('always', 'never'),        # R14: your bingo, posted in #movies
              'milestones': ('always', 'never')}   # your 25th film of the year, the most visits to a theatre (club_news.py)
SHARE_DEFAULT = {'games': 'always', 'milestones': 'always'}
# What each is called and what choosing it does, in the order Privacy lists them, on the site and in /profile. ({name}: theirs.)
SHARE_WORDS = {
    'rsvp': ('Your plans', "Ask me: you get a button to post each one. The bot names you for the ones you've posted, and only counts you for the rest. "
                           "A screening's own thread and “who's in?” still say you're going, unless it's Never."),
    'milestones': ("Milestones, stats and the month's card", "“{name}'s 25th film of the year.” It also puts your name on the leaderboard and the keys, when somebody posts them. "
                                                             "Off: you're only counted, and the stats about you that are up come down."),
    'games': ('Your bingo wins', '“{name} got bingo”, with a picture of your card.'),
    'watchlist': ('Your watchlist', "Always: the Monday digest names you, with a ping, when a film you want is playing, and What's on tonight can too. "
                                    "Ask me: you say for each film. Never: nobody else can post your list, either."),
    'comment': ('Your comments', 'Always: what you say about a screening goes in its Discord thread too.'),
    'challenge': ('Challenges and tournaments', "Ask me: one you start goes up unless you untick it. Never also keeps your name out of other people's."),
    'poll': ('Your polls', 'Always: one you make is announced, and so are its results. Ask me: you say as you make it.'),      # (for whoever runs a club)
}
CHOICE_NAMES = {'ask': 'Ask me', 'always': 'Always', 'never': 'Never'}
RSVP_BATCH_WAIT = timedelta(seconds=60)    # quick RSVPs in a row become one post...
RSVP_BATCH_MAX = timedelta(minutes=5)      # ...but none waits longer than this
SAID_WAIT = timedelta(seconds=30)          # said from Discord: the bot posts it there and then; after this, the queue does
LIVE_POSTS = ('pending', 'posted')
SAME_STAT = timedelta(days=1)              # the same stat again within a day: here's the first
MAX_SCHEDULE = timedelta(days=60)


def _chosen(user):
    import json
    try:
        return json.loads(user.share_prefs or '{}')
    except ValueError:
        return {}


def out_since(user):
    """When they turned "Keep my name out" on (naive UTC), or None: it's off. It sits on top of the seven choices, which stay as they were underneath."""
    at = _chosen(user).get('out') if user else None
    return datetime.fromisoformat(at) if at else None


def share_prefs(user, under=False):
    """{kind: 'ask', 'always' or 'never'}: all Never while their name's kept out. `under`: what they've chosen underneath that, for a page
    of the site: the switch is about the channel."""
    raw = _chosen(user)
    if raw.get('out') and not under:
        return dict.fromkeys(SHARE_KINDS, 'never')
    return {k: raw[k] if raw.get(k) in SHARE_ONLY.get(k, SHARE_CHOICES) else SHARE_DEFAULT.get(k, 'ask')
            for k in SHARE_KINDS}


def runs_a_club(user):
    """Whether they run a club that has a Discord server: only they make polls."""
    return any(m.role in ('organizer', 'admin') and discord_group(m.group_id) for m in GroupMembership.query.filter_by(user_id=user.id, status='active'))


def share_choices(user):
    """Their choices as Privacy lists them: [{kind, label, hint, value, modes: [[value, its name]]}]. Two modes is a switch, its first one off."""
    now, runs = share_prefs(user), runs_a_club(user)
    return [{'kind': k, 'label': label, 'hint': hint.replace('{name}', user.name), 'value': now[k],
             'modes': [['never', 'Off'], ['always', 'On']] if k in SHARE_ONLY else [[v, CHOICE_NAMES[v]] for v in SHARE_CHOICES]}
            for k, (label, hint) in SHARE_WORDS.items() if k != 'poll' or runs]


def set_share_pref(user, kind, value):
    import json
    if kind in SHARE_KINDS and value in SHARE_ONLY.get(kind, SHARE_CHOICES):
        user.share_prefs = json.dumps({**_chosen(user), kind: value})       # only what they've picked: the rest is whatever it starts as
        if (kind, value) == ('milestones', 'never'):
            take_down_stats(user)


def keep_out(user, on):
    """"Keep my name out" on, or off again. On: the stats about them come down, as with Never, whatever was about to go up by itself doesn't, and what's
    still being kept up to date is drawn again without them. The rest stays up, and has no name of theirs once it's changed. Off: it's all as they had it,
    and nothing they did meanwhile is news. The caller commits."""
    import json
    if on == bool(out_since(user)):
        return
    chosen = {k: v for k, v in _chosen(user).items() if k != 'out'}
    user.share_prefs = json.dumps({**chosen, 'out': core._utcnow_naive().isoformat()} if on else chosen)
    if not on:
        return
    take_down_stats(user)
    for p in GamePost.query.filter(GamePost.kind.in_(('news', 'bingo_win')), GamePost.status == 'approved'):
        if json.loads(p.payload_json or '{}').get('user_id') == user.id:
            p.status = 'expired'
    DiscordPost.query.filter_by(user_id=user.id, kind='rsvp', status='pending').update({'status': 'cancelled'}, synchronize_session=False)
    for gid in discord_clubs(user):
        plans_changed([user.id], gid)
    polls = {pid for pid, in db.session.query(PollCategory.poll_id).join(PollVote).filter(PollVote.user_id == user.id)}
    in_it = {'poll': Poll.query.filter(db.or_(Poll.id.in_(polls), Poll.created_by == user.id), Poll.status != 'scored'),
             'challenge': Challenge.query.join(ChallengePlayer).filter(ChallengePlayer.user_id == user.id, Challenge.status == 'open'),
             'closest': Closest.query.filter(Closest.created_by == user.id, Closest.status == 'open'),
             'tournament': Tournament.query.join(TournamentPlayer).filter(TournamentPlayer.user_id == user.id, Tournament.status.in_(('open', 'running')))}
    for kind, theirs in in_it.items():
        DiscordPost.query.filter(DiscordPost.kind == kind, DiscordPost.ref_id.in_([x.id for x in theirs]), DiscordPost.status == 'posted').update(
            {'dirty': True}, synchronize_session=False)


def plans_changed(user_ids, group_id):
    """The cards that list who's going (a thread's, "who's in?") to what these people have plans for: brought up to date."""
    upcoming = {r.showtime_id for r in RSVP.query.join(Showtime, RSVP.showtime_id == Showtime.id).filter(
        RSVP.user_id.in_(user_ids), RSVP.group_id == group_id, Showtime.start_time >= places.club_now(db.session.get(Group, group_id)))} if user_ids else set()
    if upcoming:
        ShowtimeThread.query.filter(ShowtimeThread.group_id == group_id, ShowtimeThread.showtime_id.in_(upcoming)).update({'card_dirty': True}, synchronize_session=False)
        DiscordPost.query.filter(DiscordPost.group_id == group_id, DiscordPost.kind == 'invite', DiscordPost.ref_id.in_(upcoming),
                                 DiscordPost.status == 'posted').update({'dirty': True}, synchronize_session=False)


def take_down_stats(user):
    """They'd rather their stats weren't in the channel: the ones that are there come down, whoever put them up, but for what they posted
    themselves (that one has its own button). Somebody else's month that names them is drawn again without them. The caller commits."""
    import person_cards
    import stat_news
    for p in DiscordPost.query.filter(DiscordPost.kind == 'stat', DiscordPost.user_id != user.id, DiscordPost.note.like(f'%:{user.id}:%'),
                                      DiscordPost.status.in_(LIVE_POSTS)):
        p.status, p.dirty = ('cancelled', False) if p.status == 'pending' else ('removing', True)
    DiscordPost.query.filter(DiscordPost.kind == 'recap', DiscordPost.user_id != user.id, DiscordPost.note.like(f'%:{user.id}:'),
                             DiscordPost.status == 'posted').update({'dirty': True}, synchronize_session=False)
    for p in DiscordPost.query.filter(DiscordPost.kind == 'stat', DiscordPost.note.like('%:club:%'), DiscordPost.group_id.in_(discord_clubs(user)),
                                      DiscordPost.status == 'posted'):
        if person_cards.club_stat_names(db.session.get(Group, p.group_id), p.note, user):
            p.status, p.dirty = 'removing', True
    stat_news.take_down(user)


def _request_cache(name):
    from flask import g, has_request_context
    if not has_request_context():
        return {}
    if getattr(g, name, None) is None:
        setattr(g, name, {})
    return getattr(g, name)


def discord_server(group_id):
    """The Discord server connected to this club, or None (once per request)."""
    cache = _request_cache('discord_servers')
    if group_id not in cache:
        cache[group_id] = DiscordServer.query.filter_by(group_id=group_id).first() if group_id else None
    return cache[group_id]


def discord_group(group_id):
    """Does this club have a Discord server? (The home club always has.)"""
    return bool(group_id) and (group_id == core.HOME_GROUP_ID or discord_server(group_id) is not None)


def _present(group_id):
    """(discord ids in this club's server, site user ids among them, the user ids of
    whoever has left the club or been taken out of it), once per request. Those
    aren't among the second, wherever they are on Discord. The home server's members
    from before it reported its id have no guild (None) and count for the home club."""
    cache = _request_cache('discord_present')
    if group_id in cache:
        return cache[group_id]
    server = discord_server(group_id)
    conds = [DiscordServerMember.guild_id == server.guild_id] if server else []
    if group_id == core.HOME_GROUP_ID:
        conds.append(DiscordServerMember.guild_id.is_(None))
    ids = {r[0] for r in db.session.query(DiscordServerMember.discord_user_id).filter(db.or_(*conds))} if conds else set()
    out = {m.user_id for m in GroupMembership.query.filter(GroupMembership.group_id == group_id, GroupMembership.status != 'active') if m.is_out}
    users = {r[0] for r in db.session.query(User.id).filter(User.discord_user_id.in_(ids))} - out if ids else set()
    cache[group_id] = (ids, users, out)
    return cache[group_id]


def on_discord(user, group_id):
    """Linked to Discord, in this club's server, and not out of the club: the
    only people its Discord sees."""
    if not user or not user.discord_user_id or not discord_group(group_id):
        return False
    ids, _, out = _present(group_id)
    return user.discord_user_id in ids and user.id not in out


def sayable(user, group_id):
    """May the bot say their name in this club's Discord, where there's no choice of its own for it (a poll's scores, a card they put up)?"""
    return on_discord(user, group_id) and not out_since(user)


def present_user_ids(group_id):
    return _present(group_id)[1]


def kept_out(group_id):
    """{user id: since when} of the people this club's Discord sees who keep their name out. (Read once a request.)"""
    return once(('kept out', group_id), lambda: {u.id: at for u in User.query.filter(
        User.id.in_(present_user_ids(group_id)), User.share_prefs.like('%"out"%')) if (at := out_since(u))})


def discord_clubs(user):
    """The clubs whose Discord server this member is in (active members only)."""
    if not user or not user.discord_user_id:
        return []
    ids = [m.group_id for m in GroupMembership.query.filter_by(user_id=user.id, status='active')]
    return [g for g in ids if on_discord(user, g)]


def can_share(user, group_id):
    """May this member's own actions go to that club's server at all?"""
    return discord_group(group_id) and on_discord(user, group_id)


def split_present(users, group_id):
    """(people this club's Discord may see, how many others) — for name lists."""
    shown = [u for u in users if u and u.id in present_user_ids(group_id)]
    return shown, len(users) - len(shown)


def quiet_ids(user_ids):
    """Who of these never shares their plans: counted in a post everyone sees, not named."""
    ids = set(user_ids)
    return {u.id for u in User.query.filter(User.id.in_(ids))
            if share_prefs(u)['rsvp'] == 'never'} if ids else set()


def told_plans(group_id, showtime_ids):
    """{(person, screening)}: the plans people put in the club's own channel themselves, and that are still up. One said in
    another channel or a thread isn't among them."""
    server = discord_server(group_id)
    here = [DiscordPost.channel_id.is_(None), *([DiscordPost.channel_id == server.channel_id] if server and server.channel_id else [])]
    return set(SharedRsvp.query.join(DiscordPost).filter(SharedRsvp.showtime_id.in_(set(showtime_ids)), DiscordPost.group_id == group_id, DiscordPost.kind == 'rsvp',
                                                         DiscordPost.status == 'posted', db.or_(*here)).with_entities(SharedRsvp.user_id, SharedRsvp.showtime_id).tuples())


def may_name_plan(group_id, showtime_ids):
    """(somebody, one of these screenings) → whether a post everybody reads may name them for a plan to go: they put that one in the club's
    channel themselves, or have "Your plans" on Always. Everybody else is counted. (A screening's own card is more: screenings.screening_card.)"""
    told = told_plans(group_id, showtime_ids) if showtime_ids else set()

    def may(user, showtime_id):
        choice = share_prefs(user)['rsvp']
        return choice == 'always' or choice == 'ask' and (user.id, showtime_id) in told
    return may


def watch_shared(w, group_id=None):
    """May the digest name or ping this watchlist entry's owner — in this
    club's server (or, with no club, any of theirs)? Only if they're there,
    and their "watchlist" choice (or their answer for this film) says so."""
    there = on_discord(w.user, group_id) if group_id else bool(discord_clubs(w.user))
    if not there:
        return False
    pref = share_prefs(w.user)['watchlist']
    if pref == 'never':
        return False
    return w.share_discord if w.share_discord is not None else pref == 'always'


def post_dict(p):
    return {'id': p.id, 'kind': p.kind, 'status': p.status, 'post_at': p.post_at.isoformat(),
            'posted_at': p.posted_at.isoformat() if p.posted_at else None, 'jump_url': p.jump_url,
            'note': p.note, 'by': {'id': p.user.id, 'name': p.user.name}}


def queue_rsvp_share(user, showtime_id, group_id, now=None):
    """Share an RSVP. Several in quick succession go out as one post."""
    now = now or places.server_now()                 # the post queue's clock
    if up := rsvp_posts(user.id, showtime_id, group_id):
        return up[0]
    post = (DiscordPost.query.filter(DiscordPost.group_id == group_id, DiscordPost.kind == 'rsvp',
                                     DiscordPost.user_id == user.id, DiscordPost.status == 'pending',
                                     DiscordPost.channel_id.is_(None),
                                     DiscordPost.created_at >= now - RSVP_BATCH_MAX)
            .order_by(DiscordPost.id.desc()).first())
    if post:
        post.post_at = min(now + RSVP_BATCH_WAIT, post.created_at + RSVP_BATCH_MAX)
    else:
        post = DiscordPost(group_id=group_id, kind='rsvp', user_id=user.id, post_at=now + RSVP_BATCH_WAIT,
                           created_at=now)
        db.session.add(post)
    post.rsvps.append(SharedRsvp(user_id=user.id, showtime_id=showtime_id))
    db.session.commit()
    return post


def rsvp_posts(user_id, showtime_id, group_id):
    """The post that says someone's going to a screening, if there is one: [it]."""
    return (DiscordPost.query.join(SharedRsvp)
            .filter(SharedRsvp.user_id == user_id, SharedRsvp.showtime_id == showtime_id,
                    DiscordPost.group_id == group_id, DiscordPost.status.in_(LIVE_POSTS)).order_by(DiscordPost.id).all())


def say_rsvp(user, showtime_id, group_id, channel_id=None, now=None):
    """Share an RSVP from Discord: a line of its own, in the channel it was pressed in. One per
    person per screening: said already (from the site, too), that one is brought up to date."""
    if up := rsvp_posts(user.id, showtime_id, group_id):
        up[0].dirty = up[0].status == 'posted'
        return up[0]
    now = now or places.server_now()
    post = DiscordPost(group_id=group_id, kind='rsvp', user_id=user.id, post_at=now + SAID_WAIT, created_at=now,
                       channel_id=str(channel_id) if channel_id else None)
    post.rsvps.append(SharedRsvp(user_id=user.id, showtime_id=showtime_id))
    db.session.add(post)
    return post


def due(channel_id):
    """When the queue may post something that goes up now. Said in a Discord channel, the press posts it, so the queue waits."""
    return places.server_now() + (SAID_WAIT if channel_id else timedelta(0))


def ask_whos_in(user, showtime, group_id, post_at, note=None, channel_id=None):
    """A "who's in?" for a screening: (post, whether it's new). A club has one at a time for each."""
    if up := _live_post('invite', showtime.id, group_id):
        return up, False
    post = DiscordPost(group_id=group_id, kind='invite', user_id=user.id, ref_id=showtime.id, post_at=post_at,
                       note=(note or '').strip()[:200] or None, channel_id=str(channel_id) if channel_id else None)
    db.session.add(post)
    return post, True


def stat_posts(group_id, names):
    """{a stat's name (tidbits.tidbit): its post}, of these that went up from the site in the last day."""
    since = places.server_now() - SAME_STAT
    return {p.note: p for p in DiscordPost.query.filter(
        DiscordPost.group_id == group_id, DiscordPost.kind == 'stat', DiscordPost.note.in_(list(names)), DiscordPost.status.in_(LIVE_POSTS),
        DiscordPost.post_at >= since).order_by(DiscordPost.id)}


def post_stat(user, group, name):
    """Put a stat in the club's channel: (post, whether it's new). Refused when it can't go there (person_cards.stat)."""
    import person_cards
    import stat_news
    stat = person_cards.stat(group, name, user)
    name = stat['name']                                      # as we write it: the same one can't go up twice by its spelling
    sent_once.one_at_a_time()
    if up := stat_posts(group.id, [name]).get(name):
        return up, False
    stat_news.by_hand(group, stat)                           # …nor go up again by itself
    post = DiscordPost(group_id=group.id, kind='stat', user_id=user.id, note=name, post_at=places.server_now())
    db.session.add(post)
    return post, True


def _as_it_stands(month, filled):
    """What a posted bingo card is known by: the same card can go up again once there's more on it."""
    return f'{month}:{filled}'


def bingo_post(user, group_id, month, filled):
    """The post with somebody's bingo card for a month, as it stands, if they've put it up."""
    return (DiscordPost.query.filter(DiscordPost.group_id == group_id, DiscordPost.kind == 'bingo', DiscordPost.user_id == user.id,
                                     DiscordPost.note == _as_it_stands(month, filled), DiscordPost.status.in_(LIVE_POSTS)).first())


def post_bingo(user, group, month=None, wait=timedelta(0)):
    """Put their own bingo card in the club's channel (this month's, if they don't say): (post, whether it's new). `wait`: the
    press posts it there and then, and the queue after this."""
    import bingo
    from refused import Refused
    card = bingo.score_card(group, user, month)
    if not card:
        raise Refused('There’s no card to post.', 404)
    sent_once.one_at_a_time()
    if up := bingo_post(user, group.id, card['month'], card['filled']):
        return up, False
    post = DiscordPost(group_id=group.id, kind='bingo', user_id=user.id, note=_as_it_stands(card['month'], card['filled']), post_at=places.server_now() + wait)
    db.session.add(post)
    return post, True


def recap_posts(user_id, group_id, period):
    """The posts with somebody's month or year on them (person_recaps.py), put up from the site, the latest last."""
    return DiscordPost.query.filter(DiscordPost.group_id == group_id, DiscordPost.kind == 'recap', DiscordPost.user_id == user_id,
                                    DiscordPost.note.like(f'{period}:%'), DiscordPost.channel_id.is_(None),
                                    DiscordPost.status.in_(LIVE_POSTS)).order_by(DiscordPost.id).all()


def post_recap(user, group, period):
    """Put their own month or year in the club's channel, as their club sees it: (post, whether it's new). The same one can go up again once
    there's something else on it."""
    import person_cards
    import person_recaps
    note = person_recaps.as_it_stands(person_cards.recap(group, user, period))
    sent_once.one_at_a_time()
    if up := next((p for p in recap_posts(user.id, group.id, period) if p.note == note), None):
        return up, False
    post = DiscordPost(group_id=group.id, kind='recap', user_id=user.id, note=note, post_at=places.server_now())
    db.session.add(post)
    return post, True


def recap_said(user, group, period, message_id, channel_id):
    """They've put theirs up from Discord, where it's a message and nothing more. If somebody else is named on it, it's kept, so that it can be drawn
    again without them (take_down_stats). The caller commits."""
    import person_cards
    import person_recaps
    card = person_cards.recap(group, user, period)
    if card['names']:
        db.session.add(DiscordPost(group_id=group.id, kind='recap', user_id=user.id, note=person_recaps.as_it_stands(card), status='posted',
                                   post_at=places.server_now(), posted_at=places.server_now(), message_id=message_id, channel_id=channel_id))


def unshare_rsvp(user_id, showtime_id, group_id):
    """Take one screening out of someone's RSVP posts: dropped before it goes
    out, or edited out of the Discord post (deleted if it was the last)."""
    items = (SharedRsvp.query.join(DiscordPost)
             .filter(SharedRsvp.user_id == user_id, SharedRsvp.showtime_id == showtime_id,
                     DiscordPost.group_id == group_id, DiscordPost.status.in_(LIVE_POSTS)).all())
    for it in items:
        post = it.post
        post.rsvps.remove(it)
        if post.status == 'pending':
            if not post.rsvps:
                post.status = 'cancelled'
        else:
            post.dirty = True
    return bool(items)


def take_plans_along(user_id, group_id):
    """Someone's no longer in a club: their upcoming plans there become their
    own, off the club's lists and posts. Caller commits."""
    for r in places.upcoming(RSVP.query.join(Showtime, RSVP.showtime_id == Showtime.id)
                             .filter(RSVP.user_id == user_id, RSVP.group_id == group_id)).all():
        rsvp_changed(user_id, r.showtime_id, group_id, None)
        ShowtimeThread.query.filter_by(showtime_id=r.showtime_id, group_id=group_id).update({'card_dirty': True})
        if RSVP.query.filter_by(user_id=user_id, showtime_id=r.showtime_id, group_id=None).first():
            db.session.delete(r)
        else:
            r.group_id = None


def rsvp_changed(user_id, showtime_id, group_id, status):
    """Keep posts in step with an RSVP change (from the site or Discord)."""
    if status not in ('going', 'maybe'):
        unshare_rsvp(user_id, showtime_id, group_id)
    else:
        for it in (SharedRsvp.query.join(DiscordPost)
                   .filter(SharedRsvp.user_id == user_id, SharedRsvp.showtime_id == showtime_id,
                           DiscordPost.group_id == group_id, DiscordPost.status == 'posted')):
            it.post.dirty = True
    if status != 'going':                                 # "That makes four." on someone else's counted them (_makes)
        for it in (SharedRsvp.query.join(DiscordPost)
                   .filter(SharedRsvp.user_id != user_id, SharedRsvp.showtime_id == showtime_id,
                           DiscordPost.group_id == group_id, DiscordPost.status == 'posted')):
            it.post.dirty = True
    DiscordPost.query.filter(DiscordPost.group_id == group_id, DiscordPost.kind == 'invite',
                             DiscordPost.ref_id == showtime_id, DiscordPost.status == 'posted') \
        .update({'dirty': True}, synchronize_session=False)


def _brief_screening(s):
    return {'showtime_id': s.id, 'title': s.movie.title, 'start_time': s.start_time.isoformat(),
            'starts_at': places.starts_at(s),
            'theatre': s.theatre.short_name or s.theatre.name, 'theatre_color': s.theatre.color, 'format_label': s.format_label}


def render_post(p, now=None):
    """What a post shows right now, or None when there's nothing left to show
    (the bot then deletes it, or never posts it). `now`: tests fix the clock;
    otherwise each screening is "started" by its own city's."""
    with club_names.in_club(p.group_id):                  # one request renders posts for every club
        return _render_post(p, now)


def _render_post(p, now=None):
    from polls import poll_call_payload, poll_payload
    from screenings import screening_card
    if p.status == 'removing':
        return None
    if p.kind == 'rsvp':
        items, said = [], {}
        for it in p.rsvps:
            r = RSVP.query.filter_by(user_id=it.user_id, showtime_id=it.showtime_id, group_id=p.group_id).first()
            s = db.session.get(Showtime, it.showtime_id)
            if r and s and r.status in ('going', 'maybe') and not s.is_cancelled:
                items.append({**_brief_screening(s), 'status': r.status})
                said[s.id] = r
        items.sort(key=lambda x: x['start_time'])
        if len(items) == 1 and items[0]['status'] == 'going':
            items[0]['makes'] = _makes(said[items[0]['showtime_id']])
        import poll_sheets
        films = {sid: r.showtime.movie_id for sid, r in said.items()}
        return {'user': p.user.name, 'items': items, 'posters': poll_sheets.of_films([films[i['showtime_id']] for i in items])} if items and on_discord(p.user, p.group_id) else None
    if p.kind in ('invite', 'thread'):
        s = db.session.get(Showtime, p.ref_id or 0)
        if not s or s.is_cancelled:
            return None
        if p.kind == 'thread':
            return {'showtime_id': s.id}
        card = screening_card(s, p.group_id)
        for who in ('going', 'maybe'):
            card[who] = [{'name': x['name']} for x in card[who]]      # names only: no pings
        return {'by': p.user.name if on_discord(p.user, p.group_id) else None, 'note': p.note, 'card': card,
                'started': s.start_time <= (now or places.now_at(s.theatre)),
                'going': _is_going(p.user, s.id, p.group_id)}
    if p.kind == 'stat':
        import person_cards
        from refused import Refused
        try:
            told = person_cards.stat(db.session.get(Group, p.group_id), p.note, p.user) if on_discord(p.user, p.group_id) else None
            about_them = (p.note.split(':') + [''])[1] == str(p.user_id)              # (one about the club, or somebody else, needn't say who shared it)
            return told and {**told, 'by': p.user.name if about_them or sayable(p.user, p.group_id) else None}
        except Refused:
            return None
    if p.kind == 'recap':
        import person_cards
        import person_recaps
        from refused import Refused
        try:
            card = person_cards.recap(db.session.get(Group, p.group_id), p.user, (p.note or '').partition(':')[0])
        except Refused:
            return None
        return {**person_recaps.words(card), 'by': p.user.name, 'whose': p.user.discord_user_id}
    if p.kind == 'bingo':
        import bingo
        card = bingo.score_card(db.session.get(Group, p.group_id), p.user, (p.note or '').partition(':')[0]) if on_discord(p.user, p.group_id) else None
        return card and {**card, 'by': p.user.name}
    if p.kind == 'challenge':
        import challenges
        ch = db.session.get(Challenge, p.ref_id or 0)
        return challenges.post_payload(ch) if ch and ch.status != 'cancelled' else None
    if p.kind == 'tournament':
        import tournaments
        t = db.session.get(Tournament, p.ref_id or 0)
        return tournaments.post_payload(t) if t and t.status != 'cancelled' else None
    if p.kind == 'closest':
        import closest
        c = db.session.get(Closest, p.ref_id or 0)
        return closest.post_payload(c) if c and c.status != 'cancelled' else None
    poll = db.session.get(Poll, p.ref_id or 0)
    if not poll:
        return None
    if p.kind == 'poll_call':
        return poll_call_payload(poll, p)
    theirs = p.user_id == poll.created_by                    # (they put it up themselves)
    if p.kind == 'poll':
        return poll_payload(poll, theirs=theirs)
    if p.kind == 'poll_results':
        return poll_payload(poll, results=True, theirs=theirs) if poll.status == 'scored' else None
    return None


def _makes(rsvp):
    """How many were going once this person was ("That makes four."), counting only who still is. None if nobody was before them."""
    at = lambda r: (r.updated_at or r.created_at or datetime.min).replace(tzinfo=None)
    others = RSVP.query.filter(RSVP.showtime_id == rsvp.showtime_id, RSVP.group_id == rsvp.group_id, RSVP.status == 'going', RSVP.id != rsvp.id)
    before = sum(1 for r in others if at(r) <= at(rsvp))
    return before + 1 if before else None


def _is_going(user, showtime_id, group_id):
    """Whether whoever asked "who's in?" is going, if the channel may hear it."""
    if share_prefs(user)['rsvp'] == 'never':
        return False
    return RSVP.query.filter_by(user_id=user.id, showtime_id=showtime_id, group_id=group_id, status='going').first() is not None


def _parse_post_at(value, now, city=None):
    """'Now' (None) or a date-time from the site's picker, on the post queue's
    clock (`now`, the server's): a time without a zone is the club's city's."""
    if not value:
        return now
    try:
        at = datetime.fromisoformat(str(value).replace('Z', ''))
    except ValueError:
        return None
    if at.tzinfo:
        at = at.astimezone().replace(tzinfo=None)
    else:
        at = places.to_server(at, city)
    if at < now - timedelta(minutes=5) or at > now + MAX_SCHEDULE:
        return None
    return max(at, now)


def _live_post(kind, ref_id, group_id):
    return (DiscordPost.query.filter(DiscordPost.kind == kind, DiscordPost.ref_id == ref_id,
                                     DiscordPost.group_id == group_id, DiscordPost.status.in_(LIVE_POSTS))
            .order_by(DiscordPost.id.desc()).first())


def discord_states(user, showtime_ids, group_id):
    """{showtime_id: discord block} for the viewer: their shared RSVP post, any
    "who's in?" invite, and whether a thread is being started. Nothing for
    members who aren't in the club's Discord server: they can't share there."""
    if not can_share(user, group_id) or not showtime_ids:
        return {}
    mine = {it.showtime_id: it.post for it in SharedRsvp.query.join(DiscordPost).filter(
        SharedRsvp.user_id == user.id, SharedRsvp.showtime_id.in_(showtime_ids),
        DiscordPost.group_id == group_id, DiscordPost.status.in_(LIVE_POSTS))}
    invites, threads = {}, set()
    for p in DiscordPost.query.filter(DiscordPost.group_id == group_id, DiscordPost.kind.in_(('invite', 'thread')),
                                      DiscordPost.ref_id.in_(showtime_ids), DiscordPost.status.in_(LIVE_POSTS)) \
            .order_by(DiscordPost.id):
        if p.kind == 'invite':
            invites[p.ref_id] = p
        elif p.status == 'pending':
            threads.add(p.ref_id)
    return {sid: {'my_share': post_dict(mine[sid]) if sid in mine else None,
                  'invite': post_dict(invites[sid]) if sid in invites else None,
                  'thread_pending': sid in threads}
            for sid in showtime_ids}
