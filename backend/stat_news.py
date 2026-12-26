"""New stats in a club's channel by themselves: somebody's eighth week in a row, their longest sit of the year, a film they've
now seen three times. And one short reply under a post, when they rate a film differently from the last time. Both are the club's
choice (Club settings → What the bot posts: Group.stats_post), and neither pings anyone.

The stats are tidbits.py's, told as anybody else could put them in the channel (person_cards.py): only from what it has heard,
and nothing about whoever turned off "Milestones, stats and the month's card", or their stats.

What's news: one that has just reached its next step (tidbits.STEPS), because of a film they saw in the last two days that the
channel has heard about. Without that film it wasn't there yet: that's worked out each time, so nothing that old films
add up to is ever news. What each person's stats had got to is written down with the milestones' count (club_news.py), and brought up to date
without a word whenever that is. All of it is read only when the channel has heard of a film it hadn't, since it takes a while.

How much: three stats a day in a club, the best there are (tidbits.ranked), and one of them about anybody. One that loses out may go up
the next day, if it's still news then. One somebody has shared themselves has been said (`by_hand`). What's due together, milestones
too, goes out in one message.

  lately    what everyone's just seen that the channel has heard about
  look      what's new since the last look, for club_news.look to keep: {heard, stats, due, behind} (KEPT)
  pick      the day's best, as the bot comes for them
  told      what it says by then, if it still stands
  reply     what to say under a post that has just gone up
"""
import json
from datetime import date, datetime, timedelta

import club_news
import places
import tidbits

KEPT = ('heard', 'stats', 'due', 'behind')
A_DAY, A_WEEK = timedelta(days=1), timedelta(days=7)
STATS, ABOUT_ONE = 3, 1                  # that go up in a club in a day, and about anybody
FILMS_COUNTED = ('on_film', 'genre')     # their number is of films, as a milestone's is
JUST_POSTED = timedelta(minutes=10)      # a post older than this gets no reply: the bot was away, or somebody's reading old ones
MOVED = 1                                # stars, before it's worth a word
REPLIES = 2                              # in a club in a day, and one to anybody


TROUBLE = object()                       # what came of something that went wrong, where None says something else


def alone(group, do, *args, otherwise=None):
    """do(group, …), or `otherwise` if anything goes wrong in it: the stats go without, and milestones, tonight, the games' posts and the month's
    card still go out."""
    from sqlalchemy.exc import SQLAlchemyError
    from app import db
    try:
        return do(group, *args)
    except Exception as e:
        print(f'stat_news: {do.__name__} (club {group.id}) failed: {e!r}')
        if do is pick or isinstance(e, SQLAlchemyError):     # (what it had begun; nothing else is waiting to be saved when it's asked)
            db.session.rollback()
        return otherwise


# ─── What the channel has just heard ──────────────────────────────────────────

def lately(group, at):
    """{person: {what's known of it: (is it a screening of ours, id)}} for the films they've seen since the day before yesterday that
    the channel has heard about. More being known of one (it was at a theatre, on 35mm; now it has stars) is news of it as well."""
    import club_stats
    import stubs
    from app import Showtime, Stub, User, member_ids
    since = club_news.since(at)
    seen = {uid: ss for uid, ss in club_stats.watched(group, member_ids(group.id), since, at).items() if ss}
    if not seen:
        return {}
    ours = lambda s: isinstance(s, Showtime)
    posted = {s.id for s in stubs.posted_in([s for ss in seen.values() for s in ss if not ours(s)], [group.id])}
    rated = {(s.user_id, s.seen_on, s.title_key) for s in stubs.posted_in(Stub.query.filter(
        Stub.user_id.in_(seen), Stub.seen_on >= since.date(), Stub.rating.isnot(None), Stub.undone_at.is_(None)).all(), [group.id])}
    out = {}
    for user in User.query.filter(User.id.in_(seen)):
        knows = club_news.heard(group, user, [s for s in seen[user.id] if ours(s)])
        for s in seen[user.id]:
            if (knows.get(s.id) or {}).get('at') if ours(s) else s.id in posted:
                day, title = s.start_time.date(), stubs.title_key(s.movie.title if ours(s) else s.title)
                about = ('out' if ours(s) or s.place == 'theatre' else '', tidbits._print(s) or '', 'rated' if (user.id, day, title) in rated else '')
                out.setdefault(user.id, {})['|'.join((day.isoformat(), *about, title))] = ours(s), s.id
    return out


def _film(known):
    """(its day, its title), from `lately`'s."""
    day, *_, title = known.split('|', 4)
    return date.fromisoformat(day), title


def _still(films, heard):
    """One of these `films` is still among what they've just seen: nobody took it back, and it's no older than that."""
    now = [_film(k) for k in heard]
    return any(title == t and abs((day - d).days) <= 1 for day, title in map(_film, films) for d, t in now)


# ─── What's new ───────────────────────────────────────────────────────────────

def look(group, was, films, at, now, catch_up=False):
    """{heard, stats, due, behind}, to keep, with what's new since `was`. `films`: how many everyone has seen this year (club_news's count).
    `catch_up`: what isn't written down yet is, now. (Reading a channel's old posts looks before every few of them: that can wait.)"""
    heard, year = lately(group, at), str(at.year)
    kept = settled(was, at, heard)
    old, new = kept['stats'], {}
    if was.get('year') == at.year and 'heard' in was and not was.get('hold'):
        kept['behind'] = bool(was.get('behind'))
        new = {uid: fresh for uid, ks in heard.items() if (fresh := {k: of for k, of in ks.items() if k not in was['heard'].get(str(uid), ())})}
    if not new and not (catch_up and (kept['behind'] or any(str(uid) not in old for uid in films))):
        return kept
    facts = tidbits.facts(group)
    kept.update(stats={}, behind=False)
    for uid in films:
        user, had, mine = facts.people[uid], old.get(str(uid)), new.get(uid, {})
        stands = _standing(facts, group, user, year)
        steps = _steps(stands)
        if had is None or str(uid) not in was.get('films', {}):      # nobody's kept count of theirs, or not while they were out of the club: this is where it starts
            kept['stats'][str(uid)] = _most(steps, _last_years_weeks(facts, group, user, at))
            continue
        if mine:
            before = facts.without([v for v in facts.views if v.who == uid and (bool(v.show), v.row.id) in mine.values()])
            had = _most(had, _steps(_standing(before, group, user, year)))
            history = max(films[uid] - was['films'].get(str(uid), films[uid]), len(mine)) > club_news.HISTORY
            if not history and club_news.may_name(user, group) and user.stats_shown is not False:
                found = [key for key in stands if steps[key] > had.get(key, 0) and (
                    tidbits.STEPS[key] != tidbits.RECORD or _one_to_beat(before, group, user, year, key))]
                kept['due'] = [d for d in kept['due'] if d['user_id'] != uid or d['key'] not in found] + [
                    {'user_id': uid, 'key': key, 'year': year, 'step': steps[key], 'score': round(stands[key][0], 3), 'films': sorted(mine),
                     'day': places.post_day(now).isoformat(), 'at': now.isoformat()} for key in found]
        kept['stats'][str(uid)] = _most(had, steps)
    return kept


def settled(was, at, heard):
    """What's kept once nothing seen so far is news. What it all adds up to is written down at the next look."""
    same = was.get('year') == at.year
    return {'heard': {str(uid): sorted(ks) for uid, ks in heard.items()}, 'stats': was.get('stats') or {} if same else {},
            'due': was.get('due') or [] if same else [], 'behind': True}


def _look(facts, group, user, year):
    import person_cards
    return tidbits.Look(facts, year, user.id, said=person_cards.heard_of(user, group, facts))


def _standing(facts, group, user, year):
    """{which: (how good it is, Found)}: what the channel could be told of theirs."""
    return {key: (score, found) for score, key, found in tidbits.ranked(_look(facts, group, user, year), tidbits.STEPS)}


def _steps(standing):
    return {key: tidbits.step(key, found.value) for key, (_, found) in standing.items()}


def _one_to_beat(before, group, user, year, key):
    """A record needs one before it: the first film of the year isn't one."""
    return tidbits.METRICS[key].find(_look(before, group, user, year)) is not None


def _last_years_weeks(facts, group, user, at):
    """Weeks in a row go on over the new year, before there's a film in it to count them by."""
    found = tidbits.find(_look(facts, group, user, str(at.year - 1)), 'weeks')
    return {'weeks': tidbits.step('weeks', found.value)} if found and tidbits._monday(at.date()) - tidbits._monday(found.view.at.date()) <= A_WEEK else {}


def _most(*steps):
    return {key: max(s.get(key, 0) for s in steps) for key in set().union(*steps)}


# ─── The day's best ───────────────────────────────────────────────────────────

def pick(group, now):
    """Of the ones that are due, the best go up, as many as there's still room for today. Commits."""
    import game_posts
    from app import db
    raw = club_news._raw(group)
    was = json.loads(raw or '{}')
    if not was.get('due'):
        return
    today, went = places.post_day(now), _went_up(group)
    if _full(went, today):
        return
    fits = [d for d in was['due'] if _may_wait(d, now, went)]
    gone, up = [d for d in was['due'] if d not in fits], []
    for d in sorted(fits, key=lambda d: d['score'], reverse=True):
        so_far = went + [(today, x['user_id']) for x in up]
        if _full(so_far, today):
            break
        if _full(so_far, today, d['user_id']):
            continue
        shown = told(group, d, now)
        (up if shown and _said(group, d) < d['step'] and not _said_by_a_milestone(group, d, shown) else gone).append(d)
    if (up or gone) and club_news._swap(group, raw, {**was, 'due': [x for x in was['due'] if x not in up and x not in gone]}):        # (another ask may have)
        for d in up:
            game_posts.put(group, 'news', _ref(d['year'], d['key'], d['user_id'], d['step']), {'what': 'stat', **d, 'up': today.isoformat()}, 'approved')
    db.session.commit()                                      # (whoever swaps holds the write lock from there, so none of these is made twice)


def told(group, d, now):
    """The stat as the channel would be told it now (tidbits.tidbit), or None: it isn't theirs to be told about, it doesn't stand
    anymore, the film that did it was taken back, or it's old news. (One that was picked for a day goes up that day, or not at all.)"""
    import person_cards
    from refused import Refused
    if _days(d, now) > 1 or d.get('up') not in (None, places.post_day(now).isoformat()):
        return None
    if not _still(d['films'], lately(group, now - club_news.IT_IS_OVER).get(d['user_id'], ())):
        return None
    try:
        t = person_cards.stat(group, f"{d['key']}:{d['user_id']}:{d['year']}", None)
    except Refused:
        return None
    return t if tidbits.step(d['key'], _number(t)) >= d['step'] else None


def take_down(user):
    """What the channel was told of theirs comes down: the stats, and the replies when their stars moved. 'unsaid' until the bot has done it
    (to_take_down). One that's on its way, or waiting for its turn, doesn't go up, even if they change their mind back. The caller commits."""
    from app import GamePost, Group, GroupMembership
    for group in Group.query.join(GroupMembership).filter(GroupMembership.user_id == user.id, GroupMembership.status == 'active'):
        theirs = lambda d: d['user_id'] == user.id
        if any(map(theirs, json.loads(club_news._raw(group) or '{}').get('due') or [])):
            club_news._change(group, lambda was: {**was, 'due': [d for d in was.get('due') or [] if not theirs(d)]})
    for p in GamePost.query.filter(GamePost.kind == 'news', GamePost.status.in_(('approved', 'posted')),
                                   (GamePost.ref.like('stat:%') | GamePost.ref.like('reply:%'))):
        said = json.loads(p.payload_json or '{}')
        if said.get('user_id') == user.id and not said.get('own'):
            p.status = 'expired' if p.status == 'approved' else 'unsaid' if p.message_id else p.status


def to_take_down(group):
    """[{id, kind, gone: the message, alone: nothing else is in it, at: which of its cards it is}], one from a message at a time (the
    next one's place depends on it)."""
    from app import GamePost
    out, seen = [], set()
    for p in GamePost.query.filter_by(group_id=group.id, kind='news', status='unsaid').order_by(GamePost.id):
        if p.message_id in seen:
            continue
        seen.add(p.message_id)
        there = GamePost.query.filter(GamePost.group_id == group.id, GamePost.kind == 'news', GamePost.message_id == p.message_id,
                                      GamePost.status.in_(('posted', 'unsaid'))).order_by(GamePost.id).all()
        stats = [x.id for x in there if x.ref.startswith('stat:')]             # (the milestones are one card, over them: front_desk.show_news)
        out.append({'id': p.id, 'kind': 'news', 'gone': p.message_id, 'alone': len(there) == 1,
                    'at': (len(stats) < len(there)) + stats.index(p.id) if p.id in stats else 0})
    return out


def by_hand(group, t, message_id=None, own=False):
    """Somebody has put this stat (tidbits.tidbit's) in the channel themselves, so it's been said. `message_id`: where, if the bot put it
    there for them. `own`: it's their own. The caller commits."""
    import game_posts
    from app import GamePost
    key, whose, year = t['name'].split(':')
    if key not in tidbits.STEPS or not whose.isdigit():
        return
    GamePost.query.filter(GamePost.group_id == group.id, GamePost.kind == 'news', GamePost.ref.like(_ref(year, key, whose, '%')),
                          GamePost.status == 'approved').update({'status': 'expired'}, synchronize_session=False)
    post, new = game_posts.put(group, 'news', _ref(year, key, whose, tidbits.step(key, _number(t))),
                               {'what': 'stat', 'user_id': int(whose), 'by_hand': True, **({'own': True} if own else {})}, 'posted')
    if new and message_id:
        post.message_id = str(message_id)[:30]


def _ref(year, key, uid, step):
    return f'stat:{year}:{key}:{uid}:{step}'


def _number(t):
    """A tidbit's, to know its step by. (One said once a year has a "+½" there, or the like, and needs none.)"""
    return int(t['number']) if t['number'].isdigit() else 0


def _posts(group, ref):
    from app import GamePost
    return GamePost.query.filter(GamePost.group_id == group.id, GamePost.kind == 'news', GamePost.ref.like(ref))


def _said(group, d):
    """The step this one had got to when the channel was last told, whoever told it."""
    return max((int(p.ref.rsplit(':', 1)[1]) for p in _posts(group, _ref(d['year'], d['key'], d['user_id'], '%'))), default=0)


def _went_up(group):
    """[(day, whose)] of the ones that went up by themselves. (One that was on its way and didn't make it had its turn.)"""
    said = [json.loads(p.payload_json or '{}') for p in _posts(group, 'stat:%')]
    return [(date.fromisoformat(p['up']), p['user_id']) for p in said if p.get('up')]


def _full(went, day, uid=None):
    """Whether that day has had all it can: of anybody's, or of this one's."""
    that_day = [who for on, who in went if on == day]
    return len(that_day) >= STATS if uid is None else that_day.count(uid) >= ABOUT_ONE


def _days(d, now):
    return (places.post_day(now) - date.fromisoformat(d['day'])).days


def _may_wait(d, now, went):
    """It was found today; or yesterday, and it lost out to another, or that's not a day ago."""
    day = date.fromisoformat(d['day'])
    return _days(d, now) < 1 or _days(d, now) == 1 and (_full(went, day) or _full(went, day, d['user_id']) or now - datetime.fromisoformat(d['at']) <= A_DAY)


def _said_by_a_milestone(group, d, t):
    """"Ana just saw film number 10 this year" is that Ana has seen ten films on 35mm, if they all were."""
    if d['key'] not in FILMS_COUNTED:
        return False
    return any(p.status in ('approved', 'posted') and datetime.utcnow() - p.created_at <= club_news.NEWS_KEEPS
               for p in _posts(group, f"films:{d['year']}:{d['user_id']}:{t['number']}"))


def merged(was, old, new):
    """Two accounts turned out to be one person (club_news.merged): what's kept of `old` is `new`'s."""
    mine, theirs = str(new), str(old)
    if was.get('stats'):
        both = [was['stats'].pop(k) for k in (theirs, mine) if k in was['stats']]
        was['stats'].update({mine: _most(*both)} if both else {})
    if was.get('heard'):
        ks = {k for who in (theirs, mine) for k in was['heard'].pop(who, ())}
        was['heard'].update({mine: sorted(ks)} if ks else {})
    for d in was.get('due') or ():
        d['user_id'] = new if d['user_id'] == old else d['user_id']


# ─── Their stars moved ────────────────────────────────────────────────────────

def reply(group, message_id):
    """What to say under Filmlinkd's post, now that it's been read (stubs.from_post): {up, by: "a star and a half", since: the day of the last
    ones, on: this one's, times: which time this was, from the third on, if the channel knows them all,
    post_id: to say which message it is, once it's there}. None, nearly always. Once it's
    been given it has been said, whether or not it gets there. Commits."""
    import game_posts
    import second_looks
    import sent_once
    import stubs
    from app import StubPost, User, db
    if not group.stats_post or abs(datetime.utcnow() - stubs.posted_at(message_id)) > JUST_POSTED:
        return None
    post, now = StubPost.query.filter_by(message_id=str(message_id), group_id=group.id).first(), places.club_now(group)
    s = post and post.stub
    said = json.loads(post.read_json or '{}') if s else {}
    if not said.get('rating') or not said.get('watched_on') or s.seen_on < club_news.since(now).date():       # (without its day, it may be the last time's)
        return None
    if StubPost.query.filter(StubPost.stub_id == s.id, StubPost.group_id == group.id, StubPost.username.isnot(None), StubPost.id != post.id).first():
        return None                                          # it's been posted before: they've put this one's stars right
    user = db.session.get(User, s.user_id)
    if not club_news.may_name(user, group) or user.stats_shown is False:
        return None
    change, since, times = second_looks.moved(group, s) or (0, None, None)
    if abs(change) < MOVED:
        return None
    day = places.post_day(now).isoformat()
    sent_once.one_at_a_time()
    today = [p.ref.split(':')[2] for p in _posts(group, f'reply:{day}:%')]
    kept, new = game_posts.put(group, 'news', f'reply:{day}:{user.id}:{message_id}', {'what': 'reply', 'user_id': user.id}, 'posted') \
        if len(today) < REPLIES and str(user.id) not in today else (None, False)
    on = s.seen_on.isoformat()
    db.session.commit()
    return {'post_id': kept.id, 'up': change > 0, 'by': tidbits.a_star(abs(change)), 'since': since.isoformat(), 'on': on, 'times': times if times and times > 2 else None} if new else None
