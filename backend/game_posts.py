"""What the club games post in Discord, and who hears about them (R14).

Club posts in #movies — each its own choice in Club settings, off until an organizer or admin
picks otherwise (Group.trivia_post / bingo_card_post / bingo_wins_post; wins are on from the start in the site's own club):
  · the question of the day (9 AM to 2 AM, places.POST_HOURS) and the month's bingo card (any time):
    never | ask (an organizer or admin OKs it first — on the site, or with the
    buttons in the DM the bot sends those who take DMs) | always
  · bingo wins, with a picture of the card (bingo.for_channel): never | always, like milestones:
    not for whoever turned "Your bingo wins" off. (They can still post their own, here or from the
    DM about it: sharing.post_bingo.) Only a win that's just happened (bingo.just_now): not one that
    turned up in old posts or a diary. Whether it goes up is settled when it's first seen, so switching wins
    on later, for the club or for yourself, never brings up an old one
Unapproved posts lapse: the question at 2 AM, when its day ends, the card when its month does.
A skipped one can still be posted after all until then (R15).
Before saying yes, they can swap the question (until someone answers it)
or reshuffle the card.

Personal notices (notify.TYPES, each person's own switch): the question of
the day, yesterday's answer, a new card, your bingo, and — for organizers and admins — a
post waiting for their OK.

tick() does all of it, and what's on tonight, milestones and new stats (club_news.py), and is
safe to run any number of times: after each scrape run, and (at most every few
minutes) when the bot asks what to post.
"""
import json
from datetime import datetime, timedelta

SETTINGS = {'trivia': 'trivia_post', 'bingo_card': 'bingo_card_post', 'bingo_win': 'bingo_wins_post'}
MODES = {'trivia': ('never', 'ask', 'always'), 'bingo_card': ('never', 'ask', 'always'), 'bingo_win': ('never', 'always')}
WIN_FRESH = timedelta(hours=24)         # a win older than this when first seen isn't news
WIN_LAPSES = timedelta(days=2)          # one that couldn't go up in this long (they'd said Never since, or the bot was off) doesn't
TICK_EVERY = timedelta(minutes=5)       # how often the bot's checks run tick()
NEWS = ('tonight', 'news', 'recap')     # the club's own posts, which go out the same way (club_news.py)


def _club(post):
    from app import db, Group
    return db.session.get(Group, post.group_id)


def _local_now(group=None):
    """The club's clock — its city's (tests set it)."""
    import places
    return places.club_now(group)


def mode(group, kind):
    """A club's choice for one post — 'never' when the game itself is off."""
    on = group.trivia_enabled if kind == 'trivia' else group.bingo_enabled
    value = getattr(group, SETTINGS[kind]) or 'never'
    return value if on and value in MODES[kind] else 'never'


def _reviewers(group):
    """Who can OK a game post (and hears it's waiting): organizers and admins (R15)."""
    from app import GroupMembership
    return [m.user for m in GroupMembership.query.filter(GroupMembership.group_id == group.id,
                                                         GroupMembership.status == 'active',
                                                         GroupMembership.role.in_(('organizer', 'admin'))) if m.user]


def _players(group):
    """Active members who can play (read-only members can't)."""
    from app import GroupMembership
    return [m.user for m in GroupMembership.query.filter_by(group_id=group.id, status='active')
            if m.user and m.user.is_active and m.role != 'viewer']


def _told(kind, since, key=None):
    """{user_id} already sent `kind` since `since` (matching payload `key` if given)."""
    from app import Notification
    out = set()
    for n in Notification.query.filter(Notification.kind == kind, Notification.created_at >= since):
        if key is None or all(json.loads(n.payload_json or '{}').get(k) == v for k, v in key.items()):
            out.add(n.user_id)
    return out


def _notify(users, kind, payload, type_=None):
    import notify
    from app import db, Notification
    for u in users:
        if notify.wants(u, type_ or kind):
            notify._make(db, Notification, u, kind, None, None, payload, ready=True)


def put(group, kind, ref, payload, status):
    """(the GamePost for (group, kind, ref), was it made just now)."""
    from sqlalchemy.exc import IntegrityError
    from app import db, GamePost
    find = GamePost.query.filter_by(group_id=group.id, kind=kind, ref=ref)
    post = find.first()
    if post:
        return post, False
    post = GamePost(group_id=group.id, kind=kind, ref=ref, status=status, payload_json=json.dumps(payload) if payload else None)
    db.session.add(post)
    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        return find.first(), False
    return post, True


def _post(group, kind, ref, payload=None):
    """A game's post, made on first sight: approved when the club says Always;
    waiting (and its organizers and admins told) when it says Ask."""
    post, new = put(group, kind, ref, payload, 'approved' if mode(group, kind) == 'always' else 'waiting')
    if new and post.status == 'waiting':
        import bingo
        label = bingo.month_bounds(ref)[0].strftime('%B') if kind == 'bingo_card' else None
        _notify(_reviewers(group), 'game_review', {'post_id': post.id, 'post_kind': kind, 'month_label': label,
                                                'group': group.slug}, type_='reviews')
    return post


def _trivia(group, now):
    import places
    import trivia
    from app import TriviaAnswer, TriviaQuestion
    if not group.trivia_enabled:
        return
    q = trivia.question_for(group)              # made before anyone's up, so nobody waits for it
    if not q or not places.posting(now):
        return
    if mode(group, 'trivia') != 'never':
        _post(group, 'trivia', q.day.isoformat())
    day = q.day.isoformat()
    since = datetime.utcnow() - timedelta(days=2)
    players = _players(group)
    told = _told('trivia_daily', since, {'day': day, 'group': group.slug})
    _notify([u for u in players if u.id not in told], 'trivia_daily', {'day': day, 'group': group.slug, 'prompt': q.prompt})
    prev = TriviaQuestion.query.filter_by(group_id=group.id, slot='daily', day=q.day - timedelta(days=1)).first()
    if prev:
        answers = {a.user_id: a for a in TriviaAnswer.query.filter_by(question_id=prev.id)}
        told = _told('trivia_result', since, {'day': prev.day.isoformat(), 'group': group.slug})
        for u in players:
            if u.id in told:
                continue
            a = answers.get(u.id)
            _notify([u], 'trivia_result', {'day': prev.day.isoformat(), 'group': group.slug, 'prompt': prev.prompt,
                                           'answer': trivia.in_words(prev, prev.answer),
                                           'you': None if not a else 'right' if a.correct else 'wrong',
                                           'answered': len(answers), 'correct': sum(x.correct for x in answers.values())})


LAST_CARD_DAYS = 7                      # check-ins for the end of a month are often made in the next


def _bingo(group, now):
    import bingo
    from app import BingoCard
    if not group.bingo_enabled:
        return
    card = bingo.card_for(group, bingo.month_of(now))
    start = bingo.month_bounds(card.month)[0]
    if mode(group, 'bingo_card') != 'never':
        _post(group, 'bingo_card', card.month)
    told = _told('bingo_card', _bingo_since(), {'month': card.month, 'group': group.slug})
    names = [bingo.SQUARES[k][0] for k in json.loads(card.squares_json)]
    players = _players(group)
    _notify([u for u in players if u.id not in told], 'bingo_card',
            {'month': card.month, 'group': group.slug, 'month_label': start.strftime('%B %Y'), 'squares': names})
    _bingo_wins(group, card, players, now)
    if now.day <= LAST_CARD_DAYS:
        last = BingoCard.query.filter_by(group_id=group.id, month=bingo.month_of(start - timedelta(days=1))).first()
        if last:
            _bingo_wins(group, last, players, now)


def _bingo_since():
    return datetime.utcnow() - timedelta(days=40)


def _bingo_wins(group, card, players, now):
    """Tell people about new lines and full cards on one card (and the club, if it posts them)."""
    import bingo
    import club_news
    from sharing import bingo_post
    label = bingo.month_bounds(card.month)[0].strftime('%B %Y')
    reads = bingo.Reads(group.id, [u.id for u in players])
    on_it = {u.id: bingo.progress(card, u.id, reads=reads) for u in players}
    since = (now - club_news.JUST_SEEN).replace(hour=0, minute=0, second=0, microsecond=0)
    for u in players:
        p = on_it[u.id]
        said = {a.showtime_id for a in reads.went.get(u.id, []) if getattr(a, 'source', None) in ('site', 'discord')}      # pressed Went themselves
        for which in ('line', 'full'):
            at = p[f'{which}_at']
            if not at or at < datetime.utcnow() - WIN_FRESH or not bingo.just_now(p, which, since, said):
                continue
            key = {'month': card.month, 'group': group.slug, 'which': which}
            won = _won(group, card, u, which, on_it)
            told = u.id in _told('bingo_win', _bingo_since(), key)
            if not told:
                _notify([u], 'bingo_win', {**key, 'month_label': label, 'kernels': won['kernels'],
                                             'square': won['square'] and bingo.SQUARES[won['square']][0]})
            news = (mode(group, 'bingo_win') == 'always' and may_name(u, group) and not told and at >= _news_since(group)
                    and not bingo_post(u, group.id, card.month, p['filled']))              # (they've put it up themselves)
            put(group, 'bingo_win', _win_ref(card.month, u, which), won, 'approved' if news else 'expired')


def _news_since(group):
    """When the site's own club had its wins switched on for it (migrations): the ones before that aren't news."""
    from app import db, BotSetting, HOME_GROUP_ID
    row = db.session.get(BotSetting, 'game_posts_home_done') if group.id == HOME_GROUP_ID else None
    return datetime.fromisoformat(row.value) if row and row.value != '1' else datetime.min


def _win_ref(month, user, which):
    return f'{month}:{user.id}:{which}'


def _won(group, card, user, which, on_it):
    """What's said about a win. `on_it`: {user id: progress} of everyone on that card."""
    import bingo
    p, lines = on_it[user.id], [x['line_at'] for x in on_it.values() if x['line_at']]
    at = p[f'{which}_at']
    return {'user_id': user.id, 'which': which, 'kernels': p['worth'][which],
            'first': which == 'line' and at == min(lines) and lines.count(at) == 1,
            'square': bingo.last_square(p) if which == 'line' else None,
            'days_left': _days_left(group, card, at) if which == 'full' else None}


def may_name(user, group):
    """Whether the club's channel may hear about this member's game wins."""
    from app import member_ids, on_discord, share_prefs
    return bool(user) and user.id in member_ids(group.id) and on_discord(user, group.id) and share_prefs(user)['games'] == 'always'


def my_win(group, user, month, which):
    """A member's line or full card, for the DM about it: {which, kernels, square, first, days_left, up: the club's own
    post about it is in the channel or on its way}. None: they don't have it (any more)."""
    import bingo
    from app import BingoCard, GamePost, active_members
    card = group.bingo_enabled and BingoCard.query.filter_by(group_id=group.id, month=month).first()
    if not card:
        return None
    people = {user.id, *(m.user_id for m in active_members(group.id))}
    reads = bingo.Reads(group.id, people)
    on_it = {uid: bingo.progress(card, uid, reads=reads) for uid in people}
    if not on_it[user.id][f'{which}_at']:
        return None
    post = GamePost.query.filter_by(group_id=group.id, kind='bingo_win', ref=_win_ref(month, user, which)).first()
    return {**_won(group, card, user, which, on_it),
            'up': bool(post and post.status in ('approved', 'posted'))}


def _days_left(group, card, at):
    """How many days of the card's month were left (`at`: UTC); None once it was over."""
    import bingo
    import places
    last_day = bingo.month_bounds(card.month)[1].date() - timedelta(days=1)
    left = (last_day - places.from_utc(at, places.club_city(group)).date()).days
    return left if left >= 0 else None


def _late(post, now):
    """Too late to still post this: the question after its day; the card once
    its month is over; a win on it a week after that, or when it couldn't go up for days."""
    import bingo
    import club_news
    import places
    if post.kind in NEWS:
        return club_news.late(post, now)
    if post.kind == 'trivia':
        return post.ref < places.post_day(now).isoformat()
    if post.kind == 'bingo_win':
        return post.ref[:7] < bingo.month_of(now - timedelta(days=LAST_CARD_DAYS)) or (
            post.status == 'approved' and post.created_at < datetime.utcnow() - WIN_LAPSES)
    return post.kind == 'bingo_card' and post.ref < bingo.month_of(now)


def _expire(group, now):
    """Waiting, approved and skipped posts that can't go up any more lapse (R15:
    a skipped one can be posted after all until then)."""
    from app import GamePost
    for post in GamePost.query.filter(GamePost.group_id == group.id,
                                      GamePost.status.in_(('waiting', 'approved', 'skipped'))):
        if _late(post, now):
            post.status = 'expired'


def tick(now=None):
    """Everything due for every club with a game or its own news on. Returns how many clubs.
    Works from a request (the bot's check) or on its own (the scraper)."""
    from flask import has_app_context
    import club_news
    from app import app, db, Group
    if not has_app_context():
        with app.app_context():
            return tick(now)
    groups = Group.query.filter(db.or_(Group.trivia_enabled.is_(True), Group.bingo_enabled.is_(True),
                                       Group.tonight_post.is_(True), Group.milestones_post.is_(True), Group.stats_post.is_(True),
                                       Group.recap_post.is_(True))).all()
    for g in groups:
        at = now or _local_now(g)               # each club on its own city's clock
        _trivia(g, at)
        _bingo(g, at)
        _expire(g, at)
        db.session.commit()
        try:
            club_news.tick(g, at)
            db.session.commit()
        except Exception as e:                  # the games go on without it
            db.session.rollback()
            print(f'club news (club {g.id}): {e!r}')
    return len(groups)


def tick_if_due(now=None):
    """tick(), unless it ran in the last few minutes (the bot asks every minute)."""
    from app import db, BotSetting
    row = db.session.get(BotSetting, 'games_tick_at')
    last = datetime.fromisoformat(row.value) if row and row.value else None
    utc = datetime.utcnow()
    if last and utc - last < TICK_EVERY:
        return False
    if not row:
        row = BotSetting(key='games_tick_at')
        db.session.add(row)
    row.value = utc.isoformat()
    db.session.commit()
    tick(now)
    return True


# ─── What a post shows ────────────────────────────────────────────────────────

def preview(post):
    """A post as it'll look (for the bot to post, and for admins to check):
    {id, kind, status, ...}. Trivia carries its question, and for admins
    the same `checked`, with the right answer, and the day's puzzle if the club has it on (one post for both); the card its squares; a win who (None: not one to name) and which, and a picture of the card."""
    import bingo
    import poll_sheets
    import trivia
    from app import db, Group, TriviaAnswer, TriviaQuestion, User
    group = db.session.get(Group, post.group_id)
    out = {'id': post.id, 'kind': post.kind, 'status': post.status, 'ref': post.ref}
    if post.kind in NEWS:                       # nobody's asked about these (club_news.to_post)
        return out
    if post.status == 'skipped' and not _late(post, _local_now(_club(post))):        # it can still go up, until…
        out['until'] = '2 AM' if post.kind == 'trivia' else f"the end of {bingo.month_bounds(post.ref)[0].strftime('%B')}"
    if post.kind == 'trivia':
        import puzzles
        q = TriviaQuestion.query.filter_by(group_id=group.id, slot='daily', day=datetime.fromisoformat(post.ref).date()).first()
        if q:
            prev = TriviaQuestion.query.filter_by(group_id=group.id, slot='daily', day=q.day - timedelta(days=1)).first()
            out.update(question=trivia.as_dict(q), checked=trivia.as_dict(q, reveal=True),
                       yesterday=trivia.as_dict(prev, reveal=True) if prev else None,
                       can_swap=not TriviaAnswer.query.filter_by(question_id=q.id).first(), puzzle=puzzles.of_day(group, q.day))
    elif post.kind == 'bingo_card':
        card = bingo.card_for(group, post.ref)
        out.update(month_label=bingo.month_bounds(card.month)[0].strftime('%B %Y'), sheet=poll_sheets.of_new_card(card),
                   squares=[{'key': k, 'label': bingo.SQUARES[k][0], 'hint': bingo.SQUARES[k][2]}
                            for k in json.loads(card.squares_json)],
                   rules={'line': bingo.LINE_KERNELS, 'full': bingo.FULL_KERNELS})
    else:
        p, month = json.loads(post.payload_json or '{}'), post.ref.split(':')[0]
        who = db.session.get(User, p.get('user_id') or 0)
        if not may_name(who, group):                                             # (they may have said Never since)
            return {**out, 'name': None}
        out.update(which=p.get('which'), kernels=p.get('kernels'), name=who.name, first=p.get('first'), days_left=p.get('days_left'),
                   square=bingo.SQUARES[p['square']][0] if p.get('square') in bingo.SQUARES else None,
                   month_label=bingo.month_bounds(month)[0].strftime('%B'), sheet=(bingo.score_card(group, who, month) or {}).get('sheet'))
    return out


def _preview(group, post):
    return preview(post)


def ready_to_post(group, own=True):
    """Approved posts the bot should put in #movies now (the question only in its hours), and the club's own news
    (`own`: not for a bot from before it knew what those are)."""
    import club_news
    import places
    import stat_news
    from app import GamePost
    now = _local_now(group)
    out = (stat_news.alone(group, club_news.to_post, now) or []) if own else []
    for post in GamePost.query.filter(GamePost.group_id == group.id, GamePost.status == 'approved', GamePost.kind.notin_(NEWS)).order_by(GamePost.id):
        if post.kind == 'trivia' and (post.ref != places.post_day(now).isoformat() or not places.posting(now)):
            continue
        shown = stat_news.alone(group, _preview, post)       # (one that can't be shown doesn't hold up the rest)
        if shown and (post.kind != 'bingo_win' or (shown['name'] and mode(group, 'bingo_win') == 'always')):
            out.append(shown)
    return out


def posted(post, message_id, shown=None, channel_id=None, gone=False):
    """It's up (no message: someone has deleted it). `shown`: what a Tonight post says now (club_news), and where. `gone`: it's been
    taken down (stat_news.take_down)."""
    from app import db, TriviaQuestion
    if gone:
        post.status = 'removed'
        db.session.commit()
        return
    late = post.ref.startswith('stat:') and post.status in ('expired', 'unsaid')      # they said Never while it was on its way: it comes down again
    post.status, post.posted_at, post.message_id = 'unsaid' if late and message_id else 'posted', post.posted_at or datetime.utcnow(), str(message_id or '')[:30] or None
    post.channel_id = str(channel_id)[:30] if channel_id else post.channel_id
    if post.kind == 'tonight' and isinstance(shown, dict):
        post.payload_json = json.dumps({**shown, 'channel_id': channel_id and str(channel_id)})
    if post.kind == 'trivia':
        q = TriviaQuestion.query.filter_by(group_id=post.group_id, slot='daily',
                                           day=datetime.fromisoformat(post.ref).date()).first()
        if q:
            q.discord_message_id = post.message_id
    db.session.commit()


def waiting(group):
    """Posts waiting for an organizer's or admin's OK, as they'll look."""
    from app import GamePost
    return [preview(p) for p in GamePost.query.filter_by(group_id=group.id, status='waiting').order_by(GamePost.id)]


def skipped(group):
    """Skipped posts that could still go up ("Post it after all", R15)."""
    from app import GamePost
    now = _local_now(group)
    return [preview(p) for p in GamePost.query.filter_by(group_id=group.id, status='skipped').order_by(GamePost.id)
            if not _late(p, now)]


def decide(post, user, action):
    """An organizer's or admin's answer to a waiting post: 'post' | 'skip' |
    'another' (trivia) | 'reshuffle' (the card) — or 'post' for a skipped one
    that can still go up (posted after all). Returns (preview, error)."""
    import bingo
    import trivia
    from app import db, Group, TriviaQuestion, role_at_least, _active_membership
    group = db.session.get(Group, post.group_id)
    if not role_at_least(_active_membership(user, group.id), 'organizer'):
        return None, 'Only club organizers and admins can do that.'
    if post.status == 'skipped' and action == 'post' and not _late(post, _local_now(_club(post))):
        post.status, post.decided_by, post.decided_at = 'approved', user.id, datetime.utcnow()
        db.session.commit()
        return preview(post), None
    if post.status != 'waiting':
        late = post.status == 'expired' or (post.status == 'skipped' and action == 'post')
        return preview(post), ('It’s too late for that one.' if late else
                               {'posted': 'It’s already posted.', 'approved': 'It’s already on its way.',
                                'skipped': 'It was skipped.'}.get(post.status))
    if action in ('post', 'skip'):
        post.status = 'approved' if action == 'post' else 'skipped'
        post.decided_by, post.decided_at = user.id, datetime.utcnow()
        db.session.commit()
        return preview(post), None
    if action == 'another' and post.kind == 'trivia':
        q = TriviaQuestion.query.filter_by(group_id=group.id, slot='daily', day=datetime.fromisoformat(post.ref).date()).first()
        err = trivia.swap(q) if q else 'That question is gone.'
        return preview(post), err
    if action == 'reshuffle' and post.kind == 'bingo_card':
        bingo.reshuffle(bingo.card_for(group, post.ref))
        return preview(post), None
    return preview(post), 'Pick Post, Skip or a change that fits this post.'
