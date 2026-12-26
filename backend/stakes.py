"""What challenges and tournaments have in common: who's in, the kernels they
put on the line, members backing a player, the invites waiting in the bell and
the post in the club's Discord. `x` is either one. Each keeps its own games,
bracket and prizes (challenges.py, tournaments.py)."""
import json
from datetime import timedelta

import places
import sent_once

MAX_BET = 10                 # kernels on one player
RECENT_DAYS = 14             # decided ones stay listed this long
LIVE = {'challenge': ('open',), 'tournament': ('open', 'running')}         # not decided yet
IN = ('accepted', 'finished', 'forfeit')                                   # their stake is in


def now():
    from app import _utcnow_naive
    return _utcnow_naive()


def whole(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def kind(x):
    """'challenge' or 'tournament' (its table's name)."""
    return x.__table__.name


def _tables():
    """[(kind, the model, its players, its bets, how both point at it)]."""
    from app import Challenge, ChallengeBet, ChallengePlayer, Tournament, TournamentBet, TournamentPlayer
    return [('challenge', Challenge, ChallengePlayer, ChallengeBet, 'challenge_id'),
            ('tournament', Tournament, TournamentPlayer, TournamentBet, 'tournament_id')]


def _of(x):
    """(its players' model, its bets' model, {the column that points at it: its id})."""
    _, _, players, bets, col = next(t for t in _tables() if t[0] == kind(x))
    return players, bets, {col: x.id}


# ─── Who's in ─────────────────────────────────────────────────────────────────

def player(x, user_id):
    return next((p for p in x.players if p.user_id == user_id), None)


def seats_left(x):
    return max(0, x.seats - sum(1 for p in x.players if p.seat))


def can_see(x, user_id):
    import links
    from app import _active_membership, User, db
    if player(x, user_id):
        return True
    return x.visibility == 'club' and (bool(_active_membership(db.session.get(User, user_id), x.group_id)) or links.holds(user_id, x))


def still_in(x):
    """{user ids} who can go on playing: the club's members, and whoever has a pass to this one."""
    import links
    from app import member_ids
    return member_ids(x.group_id) | links.guests(x)


def recent(kind_, group_id, viewer_id, when=None):
    """The ones a member sees on Play, newest first: not decided yet, or
    decided in the last RECENT_DAYS days."""
    model = next(t[1] for t in _tables() if t[0] == kind_)
    rows = (model.query.filter(model.group_id == group_id)
            .filter(model.status.in_(LIVE[kind_]) | (model.decided_at >= (when or now()) - timedelta(days=RECENT_DAYS)))
            .order_by(model.created_at.desc()).all())
    return [x for x in rows if can_see(x, viewer_id) and (x.status != 'cancelled' or player(x, viewer_id))]


# ─── Kernels on the line ──────────────────────────────────────────────────────

def on_the_line(user_id, group_id):
    """Kernels held in ones not decided yet: stakes you're in for, bets you've made."""
    from app import db
    total = 0
    for name, model, players, bets, _ in _tables():
        live = (model.group_id == group_id, model.status.in_(LIVE[name]))
        total += (db.session.query(db.func.sum(model.stake)).join(players)
                  .filter(*live, players.user_id == user_id, players.status.in_(IN)).scalar() or 0)
        total += (db.session.query(db.func.sum(bets.amount)).join(model)
                  .filter(*live, bets.user_id == user_id).scalar() or 0)
    return int(total)


def available(user_id, group_id):
    """What you can put in: your kernels in the club, less what's on the line."""
    import kernels
    return max(0, kernels.breakdown(user_id, group_id)['kernels'] - on_the_line(user_id, group_id))


def cant_afford(user_id, group_id, amount):
    have = available(user_id, group_id) if amount else 0
    return f'You have {have} 🍿 to put in right now.{more(user_id, group_id)}' if have < amount else None


def more(user_id, group_id):
    """ What they could earn some with today, when they've too few: "" when there's nothing."""
    import kernels
    from app import Group, User, db
    left = kernels.left_today(db.session.get(User, user_id), db.session.get(Group, group_id))['parts']
    return f" {left[0]['label']} can earn you up to {left[0]['left']} more." if left else ''


def hold(user_id, group_id, amount):
    """cant_afford, asked just before it's saved, with nobody else able to save until this is (or isn't): of two
    presses at once, the second sees what the first put in."""
    from app import db
    if not amount:
        return None
    sent_once.one_at_a_time()
    err = cant_afford(user_id, group_id, amount)
    if err:
        db.session.rollback()
    return err


def kernels_for(user_ids, group_id=None, since=None):
    """{uid: net kernels from decided ones, playing and backing, and Closest without going over} (decided since `since`)."""
    import closest
    from app import db
    out = {}
    for _, model, players, bets, col in _tables():
        for who in (players, bets):
            q = (db.session.query(who.user_id, db.func.sum(who.net)).join(model, model.id == getattr(who, col))
                 .filter(who.user_id.in_(list(user_ids)), who.net.isnot(None), model.status == 'done'))
            if group_id:
                q = q.filter(model.group_id == group_id)
            if since:
                q = q.filter(model.decided_at >= places.since_utc(since, group_id))
            for uid, n in q.group_by(who.user_id):
                out[uid] = out.get(uid, 0) + int(n or 0)
    for uid, n in closest.kernels_for(user_ids, group_id, since).items():
        out[uid] = out.get(uid, 0) + n
    return out


# ─── Starting one, answering an invite, taking a seat ─────────────────────────

def may_start(group, user, again=False):
    """Why they can't, or None. In a lobby, whoever made it can; the others in it can have a rematch (`again`), with the same people."""
    import lobbies
    from app import only_looks_on
    if group.lobby and not again and not lobbies.owns(user, group):
        return 'Only whoever started this can add to it. You can start your own.'
    return only_looks_on(user, group.id) if group.challenges_enabled else 'Challenges are off in this club.'


def invited(group, user, ids, sorry):
    """(the members named, error)."""
    from app import db, User, _active_membership
    people = []
    for uid in dict.fromkeys(whole(i) for i in ids or []):
        u = db.session.get(User, uid) if uid else None
        if not u or u.id == user.id or not _active_membership(u, group.id):
            return None, sorry
        people.append(u)
    return people, None


def stake(group, user, data, what):
    """(the stake given, error): within the club's limit, and what they have."""
    n, top = whole(data.get('stake')), group.challenge_max_stake or 10
    if not 0 <= n <= top:
        return None, f'{what} from 0 to {top} 🍿 in this club.'
    return n, cant_afford(user.id, group.id, n)


def save(x, creator, people):
    """A new one, its creator in and everyone named invited. An error, and nothing's saved, if what they had has gone into another since."""
    from app import db
    err = hold(creator.id, x.group_id, x.stake)
    if err:
        return err
    db.session.add(x)
    db.session.flush()
    model, _, ref = _of(x)
    for u, status in [(creator, 'accepted')] + [(u, 'invited') for u in people]:
        db.session.add(model(user_id=u.id, status=status, **ref))
    sent_once.saving(x.id)
    db.session.commit()
    return None


def respond(x, user, accept, full=False):
    """An invitee says yes (their stake goes in) or no. Returns an error or None."""
    from app import db
    p = player(x, user.id)
    if x.status != 'open' or not p or p.status != 'invited':
        return "That invite isn't open anymore."
    if accept:
        err = "It's full." if full else hold(user.id, x.group_id, x.stake)
        if err:
            return err
    p.status = 'accepted' if accept else 'declined'
    if not accept:
        return_bets(x, {p.user_id for p in x.players if p.status in ('invited',) + IN})
    db.session.commit()
    clear_invite(x, user.id)
    posts_changed(x)
    return None


MEMBERS_ONLY = "This one has kernels on it, so it's for the club's members."


def by_link(x, user_id):
    """Whether they're here with a pass and aren't in the club: a seat that costs nothing is theirs to take."""
    import links
    from app import member_ids
    return user_id not in member_ids(x.group_id) and links.holds(user_id, x)


def join(x, user, full=False):
    """Take an open seat. Returns an error or None."""
    from app import db, only_looks_on
    if x.status != 'open' or not seats_left(x):
        return 'No seats left in that one.'
    if player(x, user.id):
        return "You're already in it."
    if (no := only_looks_on(user, x.group_id)) and not by_link(x, user.id):
        return no
    if no and x.stake:
        return MEMBERS_ONLY
    if any(b.user_id == user.id for b in x.bets):
        return "You've backed a player in this one, so you can't play in it too."
    err = "It's full." if full else hold(user.id, x.group_id, x.stake)
    if err:
        return err
    model, _, ref = _of(x)
    db.session.add(model(user_id=user.id, status='accepted', seat=True, **ref))
    db.session.commit()
    posts_changed(x)
    return None


# ─── Backing a player ─────────────────────────────────────────────────────────

def backing_on(x):
    """Members not in it can back someone: the club allows it and can see it, and it isn't decided."""
    from app import db, Group
    return (x.status in LIVE[kind(x)] and x.visibility == 'club'
            and db.session.get(Group, x.group_id).challenge_backing is not False)


def back(x, user, backing_id, amount, still_open, backable, about):
    """Back a player (one whose status is in `backable`) with 1 to MAX_BET kernels. Returns an error or None."""
    from app import db, User, _active_membership
    if not still_open:
        return 'Backing is closed for this one.'
    if player(x, user.id):
        return "You're in this one, so you can't back a player too."
    if not _active_membership(user, x.group_id):
        return 'Only club members can back a player.'
    if not any(p.user_id == backing_id and p.status in backable for p in x.players):
        return 'Back one of the players.'
    amount = whole(amount)
    if not 1 <= amount <= MAX_BET:
        return f'Back a player with 1 to {MAX_BET} 🍿.'
    if any(b.user_id == user.id for b in x.bets):
        return "You've backed a player in this one already."
    err = hold(user.id, x.group_id, amount)
    if err:
        return err
    _, model, ref = _of(x)
    db.session.add(model(user_id=user.id, backing_id=backing_id, amount=amount, **ref))
    db.session.commit()
    tell(db.session.get(User, backing_id), f'{kind(x)}_backed', 'challenge_result',
         {**about, 'backer': user, 'amount': amount}, channels=())
    db.session.commit()
    posts_changed(x)
    return None


def return_bets(x, playing):
    """Backing someone who isn't playing after all: it comes back."""
    for b in list(x.bets):
        if b.backing_id not in playing:
            x.bets.remove(b)


def pay_backers(x, winners):
    """The backing pot, to whoever backed a winner by what they put in. Nobody did: it all comes back."""
    pot = sum(b.amount for b in x.bets)
    right = [b for b in x.bets if b.backing_id in winners]
    for b in x.bets:
        b.net = -b.amount if right else 0
    total = sum(b.amount for b in right)
    paid = [pot * b.amount // total for b in right]
    for n in range(pot - sum(paid) if right else 0):            # what rounding leaves, to the earliest backers
        paid[n % len(paid)] += 1
    for b, got in zip(right, paid):
        b.net = got - b.amount


def backing(x, viewer_id, still_open):
    """The backing pot, as `viewer_id` sees it."""
    from app import db, Group
    mine = next((b for b in x.bets if b.user_id == viewer_id), None)
    return {'open': still_open, 'total': sum(b.amount for b in x.bets), 'count': len(x.bets),
            'allowed': x.visibility == 'club' and db.session.get(Group, x.group_id).challenge_backing is not False,
            'mine': {'backing_id': mine.backing_id, 'amount': mine.amount, 'net': mine.net} if mine else None,
            'max': MAX_BET}


def you(x, viewer_id, still_open):
    """What `viewer_id` can do about it, whichever it is."""
    me, bet, guest = player(x, viewer_id), any(b.user_id == viewer_id for b in x.bets), by_link(x, viewer_id)
    return {'status': me.status if me else None, 'guest': guest,
            'can_accept': bool(me and me.status == 'invited' and x.status == 'open'),
            'can_join': bool(not me and x.status == 'open' and seats_left(x) and not bet and not (guest and x.stake)),
            'can_back': bool(not me and not bet and still_open and not guest)}


# ─── Deciding ─────────────────────────────────────────────────────────────────

def take(x, status):
    """Only one request decides it: the first to move it out of `status` (the
    change is saved with the payout, or not at all)."""
    from app import db
    return bool(db.session.execute(db.text(f'UPDATE {kind(x)} SET status = :done WHERE id = :id AND status = :was'),
                                   {'done': 'done', 'id': x.id, 'was': status}).rowcount)


# ─── Telling people ───────────────────────────────────────────────────────────

def _names(user, payload):
    """What an alert says, with the people in it (User, or a list of them) by the names `user` may read: the club's for them, and for
    somebody who only came by a link, those of the ones the bot may name (links.told)."""
    import club_names
    import links
    import lobbies
    from app import User, member_ids
    gid = payload.get('group_id')
    outside = bool(gid) and not lobbies.is_one(gid) and user.id not in member_ids(gid)

    def name(v):
        if isinstance(v, list):
            return [name(x) for x in v]
        if not isinstance(v, User):
            return v
        return links.MEMBER if outside and v.id != user.id and not links.told(v, gid) else v.name
    with club_names.in_club(gid):
        return {k: name(v) for k, v in payload.items()}


def tell(user, kind_, type_, payload, channels=None):
    """`payload`: with people in it as people, not as names (_names)."""
    import lobbies
    import notify
    from app import db, Notification
    if lobbies.is_one(payload.get('group_id')):               # not a club's: the bell, and nothing the bot would have to know about
        channels = ()
    if user and notify.wants(user, type_):
        notify._make(db, Notification, user, kind_, None, None, _names(user, payload), ready=True, channels=channels)


def tell_invited(x, users, about):
    """Invites: the bell (it waits for your answer) and, if you chose them, Discord, email or push."""
    from app import db
    for u in users:
        tell(u, f'{kind(x)}_invite', 'challenge_invite', about)
    db.session.commit()


def tell_club(x, about):
    """One the club can see opened: members not in it hear about it if they asked to."""
    from app import db, User, member_ids
    for uid in member_ids(x.group_id) - {p.user_id for p in x.players}:
        tell(db.session.get(User, uid), f'{kind(x)}_open', 'challenge_open', about, channels=())
    db.session.commit()


def clear_invite(x, user_id=None):
    """Answered (or no longer open): the invite stops waiting in the bell."""
    from app import db, Notification
    for n in Notification.query.filter_by(kind=f'{kind(x)}_invite'):
        about = json.loads(n.payload_json or '{}').get(f'{kind(x)}_id')
        if about == x.id and (user_id is None or n.user_id == user_id) and n.read_at is None:
            n.read_at = now()
    db.session.commit()


def unanswered(kind_, user_id, payload):
    """An invite in the bell still waiting for a yes or no."""
    from app import db
    model = next(t[1] for t in _tables() if t[0] == kind_)
    x = db.session.get(model, payload.get(f'{kind_}_id') or 0)
    p = player(x, user_id) if x else None
    return bool(x and x.status == 'open' and p and p.status == 'invited')


# ─── Its post in the club's Discord ───────────────────────────────────────────

def posts_changed(x):
    """Its post (if any) follows. A match's is its tournament's."""
    from app import db, DiscordPost
    match_of = getattr(x, 'tournament_id', None)
    name, ref = ('tournament', match_of) if match_of else (kind(x), x.id)
    DiscordPost.query.filter(DiscordPost.kind == name, DiscordPost.ref_id == ref,
                             DiscordPost.status == 'posted').update({'dirty': True}, synchronize_session=False)
    db.session.commit()


def named(u, group_id):
    """A name for the channel: only members in its server who don't say Never."""
    from app import on_discord, share_prefs
    return u.name if u and on_discord(u, group_id) and share_prefs(u)['challenge'] != 'never' else None


def post_basics(x, still_open, theirs=True):
    """What either one's post shows. Whoever posted it chose to, so their name
    is there (everyone else's follows their own setting: named). `theirs=False`:
    somebody else is posting it, so whoever started it is named by theirs too."""
    import links
    from app import on_discord
    return {f'{kind(x)}_id': x.id, 'path': links.path(x), 'status': x.status, 'stake': x.stake, 'seats_left': seats_left(x),
            'closes_at': x.closes_at.isoformat() + '+00:00',
            'by': (x.creator.name if x.creator and on_discord(x.creator, x.group_id) else None) if theirs else named(x.creator, x.group_id),
            'backing': {'open': still_open, 'total': sum(b.amount for b in x.bets), 'count': len(x.bets)}}


def announce(x, user, choice=None, channel_id=None):
    """Post one the club can see in its Discord: the post, or None. The creator's choice on the
    spot ('now' / 'none') wins, whatever their "Challenges I start or play"
    setting; without one it posts unless the setting is Never. (Nothing pings
    an invitee, so unposted means nobody knows.) `channel_id`: where it was started (none: the club's channel)."""
    from app import DiscordPost, can_share, db, share_prefs
    from sharing import due
    if x.visibility != 'club' or not can_share(user, x.group_id):
        return None
    if choice not in ('now', 'none'):
        choice = 'none' if share_prefs(user)['challenge'] == 'never' else 'now'
    if choice == 'none':
        return None
    post = DiscordPost(group_id=x.group_id, kind=kind(x), user_id=user.id, ref_id=x.id, post_at=due(channel_id),
                       channel_id=str(channel_id) if channel_id else None)
    db.session.add(post)
    db.session.commit()
    return post


def its_post(x):
    """The post that follows it in Discord, or None (not posted, or taken down)."""
    from app import DiscordPost
    return (DiscordPost.query.filter_by(kind=kind(x), ref_id=x.id).filter(DiscordPost.status.in_(('pending', 'posted')))
            .order_by(DiscordPost.id.desc()).first())


def for_starting(group, user):
    """What somebody starting one needs to know: {enabled, max_stake, available, can_share, share}."""
    from app import can_share, share_prefs
    return {'enabled': bool(group.challenges_enabled), 'max_stake': group.challenge_max_stake or 10,
            'available': available(user.id, group.id), 'can_share': bool(can_share(user, group.id)),
            'share': share_prefs(user)['challenge']}
