"""Closest without going over: one well-known film goes up for the whole club, everybody says what they think it made
worldwide, and when it closes, whoever came closest without going over takes it.

  * Somebody starts one, on the site or in Discord (Challenges on, stakes.may_start), about a film they're dealt: another
    one if they don't care for it. One at a time in a club. It closes like a challenge does (challenges.DEADLINES), and its
    one post in the channel, if they want one, is brought up to date as it goes: there's never a second.
  * What you said can be changed until it closes, and nobody sees it until then, only how many have said something.
  * The closest gets a kernel for everybody who took part, up to MOST, and no more than MOST a day; two who said the same
    both do. With nobody to beat, or everybody over, nobody's paid. They're in the "challenges" part of everyone's total.

What a film made is TMDB's figure, as Higher or lower has it (compare.money)."""
import random
import re
from datetime import datetime

import places
import share_lines
import stakes

LABEL = 'Closest without going over'
KNOWN = 3000                        # ratings at TMDB, for a film to be one of these
LATELY = 150                        # a club's last ones, which aren't dealt again
MOST = 5                            # kernels for one, and in a day
HIGHEST = 10**10
SAID = re.compile(r'\$? ?(\d[\d,]*(?:\.\d+)?|\.\d+) ?(k|thousand|mm?|mil|mill|millions?|bn?|bil|billions?)?( ?(?:dollars?|usd|bucks?))?\.?', re.I)
SCALE = {'k': 10**3, 't': 10**3, 'm': 10**6, 'b': 10**9}
UNCLEAR = 'Say it like $250 million, 1.2 billion or 250,000,000. A number by itself is millions.'


# ─── Money ────────────────────────────────────────────────────────────────────

def read(said):
    """What somebody said, in whole dollars, or None: "$250 million", "1.2b", "250,000,000". By itself, a number under ten
    thousand is millions."""
    if type(said) is not int:
        m = SAID.fullmatch(' '.join(str(said or '').split())[:40])
        if not m:
            return None
        n = float(m[1].replace(',', ''))
        said = round(n * (SCALE[m[2][0].lower()] if m[2] else 1 if m[3] or n >= 10_000 else 10**6))
    return said if 0 < said <= HIGHEST else None


def says(n):
    """An amount in words, close enough to tell two of them apart: "$187.4M"."""
    for size, letter, places_ in ((10**9, 'B', 3), (10**6, 'M', 1), (10**3, 'K', 0)):
        if n >= size:
            text = f'{n / size:.{places_}f}'
            return f"${text.rstrip('0').rstrip('.') if '.' in text else text}{letter}"
    return f'${n}'


# ─── A film to guess about ────────────────────────────────────────────────────

def _films(**one):
    """(a row of PoolFilm, what it made) for the well-known films whose takings mean something."""
    import compare
    from app import db, FilmFacts, PoolFilm
    rows = db.session.query(PoolFilm, FilmFacts.revenue, FilmFacts.budget).join(FilmFacts, FilmFacts.tmdb_id == PoolFilm.tmdb_id).filter(
        PoolFilm.vote_count >= KNOWN, PoolFilm.poster_url.isnot(None), PoolFilm.year.isnot(None), FilmFacts.revenue.isnot(None)).filter_by(**one)
    return [(f, made) for f, revenue, cost in rows if (made := compare.money(revenue, cost))]


_film = lambda f: {'id': f.tmdb_id, 'title': f.title, 'year': f.year, 'poster_url': f.poster_url}


def deal(group, but=None, rng=random):
    """A film for a new one, not `but` nor one the club had lately: {id, title, year, poster_url}, or None."""
    from app import Closest
    had = {i for i, in Closest.query.filter_by(group_id=group.id).order_by(Closest.id.desc()).limit(LATELY).with_entities(Closest.tmdb_id)} | {but}
    films = sorted((f for f, _ in _films() if f.tmdb_id not in had), key=lambda f: f.tmdb_id)
    return _film(rng.choice(films)) if films else None


def dealt(tmdb_id):
    """A film somebody was dealt, by its number."""
    found = _films(tmdb_id=tmdb_id) if type(tmdb_id) is int else []
    return _film(found[0][0]) if found else None


# ─── Starting one, and saying something ───────────────────────────────────────

def on_now(group_id):
    """The one that's on in a club, or None."""
    from app import Closest
    c = Closest.query.filter_by(group_id=group_id, status='open').order_by(Closest.id.desc()).first()
    if c and c.closes_at <= stakes.now():
        settle(c)
        return None
    return c


def last(group_id):
    """The latest one that's been decided."""
    from app import Closest
    return Closest.query.filter_by(group_id=group_id, status='done').order_by(Closest.decided_at.desc(), Closest.id.desc()).first()


def start(group, user, data, now=None):
    """A new one about the film they were dealt ({film: its number, deadline}). Returns (it, error)."""
    import challenges
    import sent_once
    from app import Closest, db
    err = stakes.may_start(group, user)
    if err:
        return None, err
    found = _films(tmdb_id=data.get('film')) if type(data.get('film')) is int else []
    if not found:
        return None, "That film can't be guessed about. Take another one."
    on_now(group.id)                                             # (one that's just run out is decided first)
    sent_once.one_at_a_time()
    if Closest.query.filter_by(group_id=group.id, status='open').first():
        db.session.rollback()
        return None, "There's one on already. Guess that first."
    (film, made), key = found[0], data.get('deadline')
    c = Closest(group_id=group.id, created_by=user.id, tmdb_id=film.tmdb_id, title=film.title, year=film.year, poster_url=film.poster_url, made=made,
                closes_at=challenges._deadline(group, key if key in challenges.DEADLINES else 'tonight', now))
    db.session.add(c)
    db.session.flush()
    sent_once.saving(c.id)
    db.session.commit()
    return c, None


def guess(c, user, said):
    """What somebody thinks it made, in place of whatever they said before. An error, or None."""
    from sqlalchemy.dialects.sqlite import insert
    import sent_once
    from app import ClosestGuess, db, only_looks_on
    err = only_looks_on(user, c.group_id)
    if err:
        return err
    if c.status != 'open' or c.closes_at <= stakes.now():
        return "That one's closed."
    amount = read(said)
    if amount is None:
        return UNCLEAR
    sent_once.one_at_a_time()                                    # (it could be decided between looking and saying)
    db.session.refresh(c)
    if c.status != 'open':
        db.session.rollback()
        return "That one's closed."
    db.session.execute(insert(ClosestGuess).values(closest_id=c.id, user_id=user.id, amount=amount, created_at=stakes.now()).on_conflict_do_update(
        index_elements=['closest_id', 'user_id'], set_={'amount': amount}))
    db.session.commit()
    db.session.expire(c, ['guesses'])
    stakes.posts_changed(c)
    return None


def cancel(c, user):
    """Whoever started it calls it off, while nobody else has said anything."""
    from app import db
    if c.created_by != user.id or c.status != 'open':
        return 'Only whoever started it can call it off.'
    if any(g.user_id != user.id for g in c.guesses):
        return 'Somebody has guessed, so it runs to the end.'
    if stakes.take(c, 'open'):
        c.status, c.decided_at = 'cancelled', stakes.now()
        db.session.commit()
        stakes.posts_changed(c)
    return None


# ─── Deciding it ──────────────────────────────────────────────────────────────

def closest(c):
    """[the guesses that came closest without going over]."""
    under = [g for g in c.guesses if g.amount <= c.made]
    best = max((g.amount for g in under), default=None)
    return [g for g in under if g.amount == best]


def settle(c, now=None):
    from app import db
    now = now or stakes.now()
    if c.status != 'open' or not stakes.take(c, 'open'):
        return
    db.session.expire(c, ['guesses'])                            # a last one may have landed since we looked
    pay = min(MOST, len(c.guesses)) if len(c.guesses) > 1 else 0
    c.status, c.decided_at = 'done', now
    for g in closest(c):
        g.earned = max(0, min(pay, MOST - _today(g.user_id, c.group_id, now)))
    db.session.commit()
    stakes.posts_changed(c)
    _tell(c)


def settle_due(now=None):
    """Those past their time are decided (the API's sweep runs this)."""
    from app import Closest, each_due
    now = now or stakes.now()
    each_due(Closest.query.filter(Closest.status == 'open', Closest.closes_at <= now), lambda c: settle(c, now))


def _today(user_id, group_id, now):
    """What somebody's had for these since midnight where the club is."""
    from app import db, Group
    city = places.club_city(db.session.get(Group, group_id))
    midnight = datetime.combine(places.from_utc(now, city).date(), datetime.min.time())
    return _earned([user_id], group_id, places.to_utc(midnight, city)).get(user_id, 0)


def _earned(user_ids, group_id=None, since=None):
    """{user id: kernels} from the ones decided since `since` (naive UTC)."""
    from app import Closest, ClosestGuess, db
    q = db.session.query(ClosestGuess.user_id, db.func.sum(ClosestGuess.earned)).join(Closest, Closest.id == ClosestGuess.closest_id).filter(
        ClosestGuess.user_id.in_(list(user_ids)), ClosestGuess.earned > 0, Closest.status == 'done')
    if group_id:
        q = q.filter(Closest.group_id == group_id)
    if since:
        q = q.filter(Closest.decided_at >= since)
    return {uid: int(n) for uid, n in q.group_by(ClosestGuess.user_id)}


def kernels_for(user_ids, group_id=None, since=None):
    """{user id: kernels}, since a local time (stakes.kernels_for adds them to what challenges won)."""
    return _earned(user_ids, group_id, places.since_utc(since, group_id) if since else None)


def _tell(c):
    """Everybody who took part, in the bell: how it came out."""
    from app import db
    won = closest(c)
    for g in c.guesses:
        stakes.tell(g.user, 'closest_result', 'challenge_result', {
            'closest_id': c.id, 'group_id': c.group_id, 'title': c.title, 'poster_url': c.poster_url, 'made': says(c.made), 'said': says(g.amount), 'you': g in won, 'earned': g.earned or 0,
            'over': g.amount > c.made, 'winners': [w.user.name for w in won if w.user]}, channels=())
    db.session.commit()


# ─── Showing it ───────────────────────────────────────────────────────────────

def _about(c):
    return {'id': c.id, 'group_id': c.group_id, 'status': c.status, 'film': {'id': c.tmdb_id, 'title': c.title, 'year': c.year, 'poster_url': c.poster_url},
            'closes_at': c.closes_at.isoformat() + '+00:00', 'guesses': len(c.guesses)}


def _how(c, named):
    """What it made, and everybody's guess, highest first: `named(guess)` is who, in the shape it's wanted."""
    won = closest(c)
    return {'made': c.made, 'made_says': says(c.made), 'said': [
        {**named(g), 'amount': g.amount, 'says': says(g.amount), 'over': g.amount > c.made, 'winner': g in won, 'earned': g.earned or 0}
        for g in sorted(c.guesses, key=lambda g: (-g.amount, g.id))]}


def _sheet(c):
    """Its picture in Discord, once there's something to show."""
    import poll_sheets
    return poll_sheets.of_closest(c) if c.status == 'done' and c.guesses else None


def as_dict(c, viewer_id):
    """One as a member sees it: everybody's guesses only once it's decided."""
    mine = next((g for g in c.guesses if g.user_id == viewer_id), None)
    return {**_about(c), 'by': c.creator.name if c.creator else None, 'mine': {'amount': mine.amount, 'says': says(mine.amount)} if mine else None,
            'can_cancel': c.status == 'open' and c.created_by == viewer_id and not any(g.user_id != viewer_id for g in c.guesses),
            **({**_how(c, lambda g: {'user': g.user.public_dict()}), 'sheet': _sheet(c)} if c.status == 'done' else {}),
            **({'send': share_lines.closest(c.title, c.made, mine.amount, mine in closest(c), len(c.guesses))} if c.status == 'done' and mine else {})}


def post_payload(c):
    """What its post in the channel shows: names only as far as people want (stakes.named), and never a ping."""
    from app import on_discord
    by = c.creator.name if c.creator and on_discord(c.creator, c.group_id) else None
    done = _how(c, lambda g: {'name': stakes.named(g.user, c.group_id)}) if c.status == 'done' else {}
    return {**_about(c), 'by': by, **done, 'sheet': _sheet(c)}


def pins(c):
    """What the picture of how it came out shows: (what it made, and in words, ((amount, in words, who or '', whether they won), …))."""
    won = closest(c)
    return c.made, says(c.made), tuple((g.amount, says(g.amount), stakes.named(g.user, c.group_id) or '', g in won) for g in sorted(c.guesses, key=lambda g: (g.amount, g.id)))


def waiting(group, user):
    """The one that's on, for Play's summary: {id, title, year, guessed}, or None."""
    c = on_now(group.id)
    return {'id': c.id, 'title': c.title, 'year': c.year, 'guessed': any(g.user_id == user.id for g in c.guesses)} if c else None
