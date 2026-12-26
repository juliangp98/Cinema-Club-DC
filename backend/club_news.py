"""What the bot says in a club's channel on its own, and nothing else: what's on tonight,
milestones, somebody's new stats (stat_news.py), and the month's card on the 1st (recaps.py). Each is the club's choice
(Club settings → What the bot posts: Group.tonight_post, Group.milestones_post, Group.stats_post, Group.recap_post; on from the start
only in the site's own club). They go out with the games' posts (game_posts.py: a GamePost each, kinds 'tonight',
'news' and 'recap'), never ping anyone, and name only people in the club's server.

All go out between 9 AM and 2 AM on the club's clock (places.POST_HOURS).

Tonight: once a day, at 9, or as soon after as there's something to say: someone's Going or Maybe, or
a film on someone's watchlist has just a few showings left (a new release plays all day for
weeks: that's not news). Later answers change the same post.

Milestones: someone's 10th, 25th, 50th… film of the year (as the leaderboard counts them), and
who holds the "key" to a theatre: the most visits this year, three or more; a tie leaves
it where it is. Nobody's named who said Never to "Milestones, stats and the month's card" (Settings → Privacy).

Only what's just happened is news: the film (or the visit) that got someone there was in the last
two days, however it came in. What each club has counted so far is kept (a BotSetting, `news:<club>`),
and it's brought up to date without a word when the switch goes on, someone joins, a year starts, the
server isn't connected, or history arrives: whatever reads old posts or a diary, or an admin changing
someone's stubs, does it inside quietly(), and more than a few films at once is history whoever added them.

New stats go by the same count, kept in the same place, and by all of that. When there's one of each to say, they share a message.
"""
import hashlib
import json
from contextlib import contextmanager
from datetime import date, datetime, timedelta

from uuid import uuid4

import club_stats
import places
import recaps

FEW_LEFT = 4                             # a watchlisted film with more showings to come isn't news
MOST_SHOWS = 6                           # in one post, the ones people are going to first
NEWS_KEEPS = timedelta(hours=24)         # …and one that couldn't go up in a day isn't news
MARKS = (10, 25, 50, 100)                # films in a year; then every 50
IT_IS_OVER = timedelta(hours=3)          # a screening counts here once it's over, not as it starts
JUST_SEEN = timedelta(days=2)            # …and it's news if it was seen since the day before yesterday
HISTORY = 3                              # more films than this since the last look were read, not watched
HOLD = timedelta(minutes=10)             # how long quietly() keeps everyone else from looking
COUNTS = ('milestones_post', 'stats_post')      # the choices that go by what everyone's seen: it's counted while either is on


def tick(group, now):
    """Whatever's due for one club. The caller commits."""
    from app import discord_group
    from routes.internal.posts import members_synced
    if not discord_group(group.id) or not members_synced(group.id):
        if group.milestones_post or group.stats_post:
            settle(group)                    # nobody to tell: what's seen meanwhile is no news later
        return
    if group.tonight_post:
        _tonight_due(group, now)
    if group.milestones_post or group.stats_post:
        look(group, now, catch_up=True)
    if group.recap_post:
        recaps.due(group, now)


def late(post, now):
    """Too late for one that hasn't gone up."""
    if post.kind == 'recap':
        return recaps.late(post.ref, now)
    if post.kind == 'news':
        return datetime.utcnow() - post.created_at > NEWS_KEEPS
    return now >= datetime.combine(date.fromisoformat(post.ref), datetime.min.time()) + timedelta(days=1, hours=places.POST_HOURS[1])


def to_post(group, now):
    """What the bot should put in the channel, or change there: [{id, kind, …}]. One that's up is kept
    right for its day, even if the club has turned these off since."""
    import stat_news
    from app import GamePost, db
    out, on = [], {'tonight': group.tonight_post, 'news': group.milestones_post, 'recap': group.recap_post, 'stat': group.stats_post}
    if group.stats_post and places.posting(now):
        stat_news.alone(group, stat_news.pick, now)          # (now, so that it's in one message with a milestone that's due)
    q = GamePost.query.filter(GamePost.group_id == group.id, GamePost.kind.in_(tuple(on))).order_by(GamePost.id)
    for post in q.filter(GamePost.status == 'approved'):
        stat = post.ref.startswith('stat:')
        if not on['stat' if stat else post.kind] or not places.posting(now):
            continue
        shown = stat_news.alone(group, _shown, post, now, otherwise=stat_news.TROUBLE)      # (one that can't be shown doesn't hold up the rest)
        if shown is stat_news.TROUBLE or shown is LATE:
            continue
        if shown:
            out.append({'id': post.id, 'kind': post.kind, **shown})
        elif stat:
            post.status = 'expired'                          # it doesn't stand anymore: no need to work that out every minute
            db.session.commit()
    out += stat_news.alone(group, stat_news.to_take_down) or []          # (whatever the hour, and whether or not they're still on)
    for post in q.filter(GamePost.status == 'posted', GamePost.kind == 'tonight', GamePost.message_id.isnot(None),
                         GamePost.ref >= (now - timedelta(days=1)).date().isoformat()):
        shown = stat_news.alone(group, _shown, post, now, True)
        if shown:
            out.append({'id': post.id, 'kind': 'tonight', 'edit': post.message_id,
                        'channel_id': json.loads(post.payload_json or '{}').get('channel_id'), **shown})      # (the bot may have moved since)
    return out


LATE = object()


def _shown(group, post, now, up=False):
    """What it says now, LATE if it's had its day (one that's `up` already can't be), or None: there's nothing to say."""
    return LATE if not up and late(post, now) else {'news': news, 'recap': _recap}.get(post.kind, _to_show)(post, group, now)


# ─── Tonight ──────────────────────────────────────────────────────────────────

def _tonight_due(group, now):
    """The day's one post, once there's something to say. (After midnight it's still last night's.)"""
    import game_posts
    from app import GamePost
    if not places.posting(now):
        return
    day = places.post_day(now)
    if not GamePost.query.filter_by(group_id=group.id, kind='tonight', ref=day.isoformat()).first() and tonight(group, now, day):
        game_posts.put(group, 'tonight', day.isoformat(), None, 'approved')


def tonight(group, now, day, posted=()):
    """That day's screenings worth a line, by time: [{showtime_id, title, start_time, theatre,
    format_label, note, open, going, going_more, maybe, maybe_more, watch, watch_more, minutes (how
    long it is, if that's known), last (it's the film's last showing)}]. Going and Maybe name only who said so in the club's
    channel themselves, or has "Your plans" on Always; everybody else is counted. `posted`: the ones already on the post, which stay on it."""
    import digest
    import notify
    from app import RSVP, Showtime, Watchlist, db, member_ids, split_present, watch_shared
    from sharing import may_name_plan
    until, members, posted = datetime.combine(day, datetime.min.time()) + timedelta(days=1, hours=places.NIGHT_ENDS), member_ids(group.id), set(posted)
    said = {}
    for r in (RSVP.query.join(Showtime, RSVP.showtime_id == Showtime.id)
              .filter(RSVP.group_id == group.id, RSVP.user_id.in_(members), Showtime.start_time < until,
                      db.or_(Showtime.id.in_(posted), db.and_(Showtime.start_time > now, Showtime.is_cancelled.isnot(True))))
              .order_by(RSVP.created_at, RSVP.id)):
        said.setdefault(r.showtime_id, {}).setdefault(r.status, []).append(r.user)
    on_it = posted | {sid for sid, by in said.items() if by.get('going') or by.get('maybe')}

    here = places.showtime_query(group).filter(Showtime.start_time > now)
    about = on_it if posted else on_it | {sid for (sid,) in here.filter(Showtime.start_time < until).with_entities(Showtime.id)}
    films = {m for (m,) in db.session.query(Showtime.movie_id).filter(Showtime.id.in_(about)).distinct()}
    wanted = {}
    for w in Watchlist.query.filter(Watchlist.user_id.in_(members), Watchlist.movie_id.in_(films)).order_by(Watchlist.created_at, Watchlist.id):
        if w.user and w.user.is_active and notify.watch_alerts(w):
            wanted.setdefault(w.movie_id, []).append(w)
    if wanted and not posted:
        left = {}
        for s in here.filter(Showtime.movie_id.in_(list(wanted))).order_by(Showtime.start_time, Showtime.id):
            left.setdefault(s.movie_id, []).append(s)
        for shows in left.values():
            today = [s for s in shows if s.start_time < until]
            if today and len(shows) <= FEW_LEFT and not any(s.id in on_it for s in today):       # one line a film: this evening's
                on_it.add(next((s for s in today if s.start_time.hour >= 17), today[-1]).id)

    def named(users, may):
        there, more = split_present(users, group.id)
        yes = [u.name for u in there if may(u)]
        return yes, more + len(there) - len(yes)
    says_so = may_name_plan(group.id, on_it)
    out = []
    for s in Showtime.query.filter(Showtime.id.in_(on_it)):
        by, row = said.get(s.id, {}), {**digest.showtime_brief(s), 'open': s.start_time > now and not s.is_cancelled,
                                       'note': 'cancelled' if s.is_cancelled else 'sold out' if s.is_sold_out else None}
        for key in ('going', 'maybe'):
            row[key], row[f'{key}_more'] = named(by.get(key, []), lambda u: says_so(u, s.id))
        answered = {u.id for users in by.values() for u in users}
        want = {w.user_id: w for w in wanted.get(s.movie_id, []) if w.user_id not in answered}
        row['watch'], row['watch_more'] = named([w.user for w in want.values()], lambda u: watch_shared(want[u.id], group.id))
        row['minutes'] = s.movie.minutes
        out.append(row)
    said_so = lambda r, key: bool(r[key] or r[f'{key}_more'])
    out.sort(key=lambda r: (r['showtime_id'] not in posted, not said_so(r, 'going'), not said_so(r, 'maybe'), r['start_time'], r['showtime_id']))
    out = sorted(out[:MOST_SHOWS], key=lambda r: (r['start_time'], r['title'], r['showtime_id']))
    final = _last_showings(group, now, until, {r['movie_id'] for r in out if r['open']})
    return [{**r, 'last': r['open'] and r['showtime_id'] in final} for r in out]


def _last_showings(group, now, until, films):
    """The showings (ids) that are the last of one of these `films`, by the digest's rule (discover.context): it's had
    a few, and its theatres have the rest of their schedules out without another."""
    from app import Showtime, is_last_chance, schedule_horizons
    shows = {}
    for s in places.showtime_query(group).filter(Showtime.movie_id.in_(films)).order_by(Showtime.start_time, Showtime.id) if films else ():
        shows.setdefault(s.movie_id, []).append(s)
    shows = {mid: ss for mid, ss in shows.items() if len(ss) >= 3 and ss[-2].start_time < ss[-1].start_time < until}
    horizon = schedule_horizons(group, now) if shows else {}
    return {ss[-1].id for ss in shows.values() if is_last_chance(ss[-1].start_time, {s.theatre_id for s in ss if s.start_time > now}, horizon)}


def _to_show(post, group, now):
    """{shows, posters, shown, said} for a Tonight post that isn't up, or isn't right any more; None: leave it.
    The bot sends `shown` back with its answer, so we know what's up there. `said`: which line the one
    before had (the bot's wording.py), so this one has another."""
    import poll_sheets
    day, was = date.fromisoformat(post.ref), json.loads(post.payload_json or '{}')
    up = post.status == 'posted'
    if now >= datetime.combine(day, datetime.min.time()) + timedelta(days=1, hours=places.NIGHT_ENDS):
        return None
    shows = tonight(group, now, day, was.get('ids', ()) if up else ())
    stamp = hashlib.sha1(json.dumps(shows, sort_keys=True).encode()).hexdigest()[:16]
    if not shows or (up and stamp == was.get('stamp')):
        return None
    return {'shows': shows, 'posters': poll_sheets.of_films([s['movie_id'] for s in shows]), 'shown': {'ids': [s['showtime_id'] for s in shows], 'stamp': stamp}, 'said': _said_before(post)}


def _said_before(post):
    from app import GamePost
    before = (GamePost.query.filter(GamePost.group_id == post.group_id, GamePost.kind == 'tonight', GamePost.status == 'posted', GamePost.ref < post.ref)
              .order_by(GamePost.ref.desc()).first())
    return json.loads(before.payload_json or '{}').get('line') if before else None


# ─── Milestones ───────────────────────────────────────────────────────────────

def since(at):
    """What was seen from here on is just now."""
    return (at - JUST_SEEN).replace(hour=0, minute=0, second=0, microsecond=0)


def look(group, now=None, catch_up=False):
    """Compare what everyone has seen this year with the last look, and say what's new. `catch_up`: stat_news.look's. The caller commits."""
    import stat_news
    raw = _raw(group)
    was = json.loads(raw or '{}')
    if _holds(was):
        return
    now = now or places.club_now(group)
    at = now - IT_IS_OVER
    films, visits = _counts(group, at)
    same_year = was.get('year') == at.year
    keys = club_stats.keys(visits, was.get('keys') if same_year else None)
    stats = group.stats_post and stat_news.alone(group, stat_news.look, was, films, at, now, catch_up) or {}      # ({}: what stands is written down again, without a word)
    if not _swap(group, raw, {**_state(at, films, keys, was), **stats}):      # another check got there first
        return
    if not same_year or was.get('hold') or not group.milestones_post:
        return
    before = {int(uid): n for uid, n in was['films'].items()}
    rose = {uid for uid, n in films.items() if uid in before and 0 < n - before[uid] <= HISTORY}
    if not rose:
        return
    lately, _ = _counts(group, at, since(at))
    may = set(nameable(group))                              # (whoever may not be named is no news later either, when they may)
    for uid in sorted(rose & may):
        marks = [m for m in _marks(films[uid]) if m > max(before[uid], films[uid] - lately[uid])]       # their m-th, by when they saw them, was just now
        if marks:
            _say(group, f'films:{at.year}:{uid}:{marks[-1]}', {'what': 'films', 'year': at.year, 'user_id': uid, 'n': marks[-1]})
    first = len(keys) == 1 and not was['keys'] and not _any_key_yet(group, at.year)
    for tid, uid in keys.items():
        if uid in rose & may and was['keys'].get(str(tid)) != uid and visits[tid][uid][1][0] >= since(at):
            by = sorted(visits[tid], key=lambda u: (u != uid, -visits[tid][u][0], u))
            _say(group, f'key:{at.year}:{tid}:{uid}:{visits[tid][uid][0]}',
                 {'what': 'key', 'theatre_id': tid, 'user_id': uid, 'visits': [[u, visits[tid][u][0]] for u in by], 'first': first})


def _any_key_yet(group, year):
    from app import GamePost
    return GamePost.query.filter(GamePost.group_id == group.id, GamePost.kind == 'news', GamePost.ref.like(f'key:{year}:%')).first() is not None


def settle(group):
    """What's been seen so far is no news: start counting from here (unless history's still being read:
    whoever reads it does this at the end). The caller commits."""
    import stat_news
    at, was = places.club_now(group) - IT_IS_OVER, json.loads(_raw(group) or '{}')
    if _holds(was):
        return
    films, visits = _counts(group, at)
    heard = stat_news.alone(group, stat_news.lately, at) if group.stats_post else None
    _change(group, lambda now: now if _holds(now) else {**_state(at, films, club_stats.keys(visits, was.get('keys') if was.get('year') == at.year else None), now),
                                                        **(stat_news.settled(now, at, heard) if heard is not None else {})})


@contextmanager
def quietly(user=None):
    """History is about to arrive (old posts, a diary), for everyone or for `user`: none of it is news,
    in any club. What was already due is said first. Several can be at it at once: the counting starts again
    when the last of them is done. Commits, before and after."""
    from app import Group, GroupMembership, db
    me, mine, clubs = uuid4().hex[:8], [], Group.query.filter(db.or_(Group.milestones_post.is_(True), Group.stats_post.is_(True)))
    if user:
        clubs = clubs.join(GroupMembership, GroupMembership.group_id == Group.id).filter(GroupMembership.user_id == user.id, GroupMembership.status == 'active')
    for g in clubs.all():
        look(g)
        _change(g, lambda was: {**was, 'hold': {**_holds(was), me: datetime.utcnow().isoformat()}})
        mine.append(g.id)
    db.session.commit()
    try:
        yield
    except BaseException:
        db.session.rollback()
        raise
    finally:
        for g in Group.query.filter(Group.id.in_(mine)) if mine else ():
            _change(g, lambda was: {**was, 'hold': {k: at for k, at in _holds(was).items() if k != me}})
            settle(g)
        db.session.commit()


def news(post, group, now):
    """A milestone as the bot says it: {what: films, name, n, year (if it isn't this one), film, at and poster_url
    (which it was, and its theatre: _which_film)}, or {what: key, theatre, slug, people: [[name, visits]], first (of the
    year)}. Or a new stat: {what: stat, …tidbits.tidbit's}. None: the person isn't one to name, or the stat doesn't stand anymore."""
    import stat_news
    from app import Theatre, User, db
    p = json.loads(post.payload_json or '{}')
    if p['what'] == 'stat':
        told = stat_news.told(group, p, now)
        return told and {'what': 'stat', **told}
    who = db.session.get(User, p.get('user_id') or 0)
    if not may_name(who, group):
        return None
    if p['what'] == 'films':
        return {'what': 'films', 'name': who.name, 'n': p['n'], 'year': None if p['year'] == now.year else p['year'], **_which_film(group, who, p, now)}
    theatre = db.session.get(Theatre, p['theatre_id'])
    people = {u.id: u for u in User.query.filter(User.id.in_([uid for uid, _ in p['visits']]))}
    return theatre and {'what': 'key', 'theatre': places.map_name(theatre), 'slug': theatre.slug,
                        'people': [[people[uid].name, n] for uid, n in p['visits'] if may_name(people.get(uid), group)][:3], 'first': bool(p.get('first'))}


def _which_film(group, who, p, now):
    """{film, at, poster_url}: which was somebody's 25th film of the year. {} unless that's certain (two diary entries on one day
    are in no order) and the channel has heard of it already (heard, stubs.posted_in)."""
    import stubs
    from app import Showtime
    at = now - IT_IS_OVER
    seen = club_stats.watched(group, {who.id}, club_stats.since_of('year', at), at).get(who.id, []) if p['year'] == at.year else []
    if len(seen) < p['n']:
        return {}
    it = seen[p['n'] - 1]
    ours, that_day = isinstance(it, Showtime), [s for s in seen if s.start_time.date() == it.start_time.date()]
    if len(that_day) > 1 and not all(isinstance(s, Showtime) for s in that_day):
        return {}
    if ours:
        said = heard(group, who, [it]).get(it.id)
        return {**said, 'poster_url': it.movie.poster_url} if said else {}
    if not stubs.posted_in([it], [group.id]):
        return {}
    listed = stubs.ours([it]).get(it.id)                     # (a stub has no poster of its own when the film's in our listings)
    return {'film': it.title, 'at': places.map_name(it.theatre) if it.theatre else None, 'poster_url': it.poster_url or (listed.poster_url if listed else None)}


def heard(group, who, shows):
    """{screening id: {film, at}} of the ones of these they were at that the channel knows about: they shared they were
    going, or it has a post there about that film that day (and `at` only if that says where). A check-in by itself is theirs."""
    import letterboxd
    import stubs
    from app import DiscordPost, SharedRsvp, Stub, share_prefs
    if not shows:
        return {}
    shared = set() if share_prefs(who)['rsvp'] == 'never' else {sid for sid, in SharedRsvp.query.join(DiscordPost).filter(
        SharedRsvp.user_id == who.id, DiscordPost.group_id == group.id, DiscordPost.status == 'posted').with_entities(SharedRsvp.showtime_id)}
    posted = {}
    for x in stubs.posted_in(Stub.query.filter(Stub.user_id == who.id, Stub.undone_at.is_(None),
                                               Stub.seen_on.in_({s.start_time.date() for s in shows})).all(), [group.id]):
        posted.setdefault((x.seen_on, x.title_key), set()).add(x.theatre_id)
    out = {}
    for s in shows:
        there = posted.get((s.start_time.date(), letterboxd.clean_title(s.movie.title)))
        if s.id in shared or there:
            out[s.id] = {'film': s.movie.title, 'at': places.map_name(s.theatre) if s.id in shared or s.theatre_id in there else None}
    return out


def _recap(post, group, now):
    """The month's card (and the year's, in January) in words, for the pictures' descriptions."""
    return recaps.in_words(group, post.ref)


def knows(group):
    """(person, screening) → whether the channel has heard they were at it."""
    from app import db, User
    return lambda uid, show: heard(group, db.session.get(User, uid), [show])


def may_name(user, group):
    """Whether the bot may say this about them by name."""
    from app import member_ids, on_discord, share_prefs
    return bool(user) and user.id in member_ids(group.id) and on_discord(user, group.id) and share_prefs(user)['milestones'] == 'always'


def nameable(group):
    """The ids of everyone the bot may name in the club's channel."""
    from app import User, member_ids
    return [u.id for u in User.query.filter(User.id.in_(member_ids(group.id))) if may_name(u, group)]


def _say(group, ref, payload):
    import game_posts
    game_posts.put(group, 'news', ref, payload, 'approved')


def _marks(n):
    return [m for m in (*MARKS, *range(MARKS[-1] + 50, n + 1, 50)) if m <= n]


def _counts(group, at, since=None):
    """({person: films this year}, club_stats.visits this year), or only those from `since` on."""
    from app import member_ids
    year = club_stats.since_of('year', at)
    seen = club_stats.watched(group, member_ids(group.id), max(since, year) if since else year, at)
    return {uid: len(shows) for uid, shows in seen.items()}, club_stats.visits(club_stats.out_of(seen))


def held(group, year):
    """{'theatre id': person}: who held each key when we last counted, so a tie is settled the same way everywhere."""
    was = json.loads(_raw(group) or '{}')
    return (was.get('keys') if was.get('year') == year else None) or {}


def held_at(group, end):
    """The same as the month before `end` closed (or the last one that year anybody was counting in). {}: not kept."""
    ends, month = json.loads(_raw(group) or '{}').get('ends') or {}, (end - timedelta(days=1)).strftime('%Y-%m')
    return ends.get(max((m for m in ends if month[:4] <= m <= month), default=None)) or {}


# What's been counted: {year, month, films: {person: n}, keys: {theatre: person}, ends: {finished month: its keys}
# (this year's and last year's), hold: {who's reading history in: since when}}, and what stat_news.py keeps

def _state(at, films, keys, was):
    month, ends = at.strftime('%Y-%m'), was.get('ends') or {}
    if was.get('month') and was['month'] < month:
        ends = {**ends, was['month']: was.get('keys') or {}}
    return {'year': at.year, 'month': month, 'films': films, 'keys': keys, 'ends': {m: k for m, k in ends.items() if int(m[:4]) >= at.year - 1}}


def _holds(was):
    """Who's reading history in right now. (One that never came back is forgotten after a while.)"""
    return {who: at for who, at in (was.get('hold') or {}).items() if datetime.utcnow() - datetime.fromisoformat(at) < HOLD}


def _raw(group):
    from app import BotSetting, db
    return db.session.query(BotSetting.value).filter_by(key=f'news:{group.id}').scalar()


def _change(group, how):
    """Replace what's kept with how(it), whoever else is changing it."""
    while True:
        raw = _raw(group)
        if _swap(group, raw, how(json.loads(raw or '{}'))):
            return


def _swap(group, raw, what):
    """Write it, if nobody has since we read `raw`: of two checks at once, one tells the news."""
    from app import db
    values = {'k': f'news:{group.id}', 'v': json.dumps(what), 'was': raw}
    return db.session.execute(db.text(
        'INSERT INTO bot_setting (key, value) VALUES (:k, :v) ON CONFLICT (key) DO NOTHING' if raw is None else
        'UPDATE bot_setting SET value = :v WHERE key = :k AND value = :was'), values).rowcount == 1


def forget(group, column):
    """One of COUNTS went off: what's seen meanwhile is no news when it's back on. The caller commits."""
    import stat_news
    from app import BotSetting, GamePost
    stats = column == 'stats_post'
    if not (group.milestones_post if stats else group.stats_post):
        BotSetting.query.filter_by(key=f'news:{group.id}').delete()
    elif stats:
        _change(group, lambda was: {k: v for k, v in was.items() if k not in stat_news.KEPT})
    ours = GamePost.ref.like('stat:%')
    GamePost.query.filter(GamePost.group_id == group.id, GamePost.kind == 'news', GamePost.status == 'approved', ours if stats else ~ours).update(
        {'status': 'expired'}, synchronize_session=False)


def merged(old, new):
    """Two accounts turned out to be one person: what's counted, and said, about `old` is about `new`. The caller commits."""
    import stat_news
    from app import BotSetting, DiscordPost, GamePost
    swap = lambda uid: new if uid == old else uid
    for p in DiscordPost.query.filter(DiscordPost.kind == 'stat', DiscordPost.note.like(f'%:{old}:%')):
        p.note = p.note.replace(f':{old}:', f':{new}:', 1)
    for row in BotSetting.query.filter(BotSetting.key.like('news:%')):
        was = json.loads(row.value or '{}')
        if str(old) in was.get('films', {}):
            theirs = was['films'].pop(str(old))
            was['films'][str(new)] = max(theirs, was['films'].get(str(new), 0))
            theirs_now = lambda keys: {tid: swap(uid) for tid, uid in keys.items()}
            was['keys'], was['ends'] = theirs_now(was['keys']), {month: theirs_now(keys) for month, keys in (was.get('ends') or {}).items()}
            stat_news.merged(was, old, new)
            row.value = json.dumps(was)
    for post in GamePost.query.filter_by(kind='news'):
        p = json.loads(post.payload_json or '{}')
        if p.get('user_id') == old:
            parts = post.ref.split(':')                          # films:year:person:n, key:year:theatre:person:n, stat:year:which:person:step, reply:day:person:message
            parts[-2] = str(new)
            if not GamePost.query.filter_by(group_id=post.group_id, kind='news', ref=':'.join(parts)).first():
                post.ref = ':'.join(parts)
            p['user_id'] = new
        if any(uid == old for uid, _ in p.get('visits', ())):
            p['visits'] = [[uid, n] for uid, n in p['visits'] if uid != new]
            p['visits'] = [[swap(uid), n] for uid, n in p['visits']]
        post.payload_json = json.dumps(p)
