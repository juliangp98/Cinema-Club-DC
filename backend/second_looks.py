"""What someone made of a film each time they saw it: three stars, then four and a half.

A viewing has one rating, wherever that's kept: on its stub (Filmlinkd's post, or their diary), and still there
when the stub stands aside for a check-in at one of our screenings, or only in the diary. Films are matched by
TMDB's id, else by title and year, so a remake is another film. Two ratings for one viewing are the
later one, not a change of mind.

  Viewing    one of them: who, which film, when, the stars, and who may be told
  viewings   everyone's in a club, by person and film (tidbits.Facts.viewings has it, once a request)
  looks      from those, what one reader may put side by side: [Second], a film each
  yours      your own stars for one film, for its page
  moved      a film somebody has only just logged in the channel, next to the last stars it saw from them
"""
import json
from datetime import datetime, timedelta
from typing import NamedTuple


class Viewing(NamedTuple):
    view: object                 # tidbits.View
    stars: float | None          # None: not rated, or not that we know
    posted: bool                 # those stars were in this club's channel: Filmlinkd's post had them
    open: bool                   # other members may see them here: posted, or they show their ratings
    before: bool                 # their diary says they'd seen it already


class Second(NamedTuple):
    """Someone's ratings of one film, over more than one viewing."""
    who: int
    ratings: tuple               # the Viewings with stars this reader may see, in order: two or more
    times: int | None            # how often they've seen it, None when it's been more than we know of

    first = property(lambda self: self.ratings[0].stars)
    last = property(lambda self: self.ratings[-1].stars)
    change = property(lambda self: self.last - self.first)
    view = property(lambda self: self.ratings[-1].view)

    @property
    def whole(self):
        """Every time they've seen it is here, rated."""
        return self.times == len(self.ratings)


def viewings(facts):
    """{(person, Film.same): [Viewing]}, oldest first, for the films they've seen in this club's Facts."""
    import letterboxd
    import stubs
    from app import db, LetterboxdEntry, LetterboxdPast, Stub, User
    group, people = facts.group.id, facts.members
    raters = {uid for (uid,) in db.session.query(Stub.user_id).filter(Stub.user_id.in_(people), Stub.rating.isnot(None)).union(
        db.session.query(LetterboxdEntry.user_id).filter(LetterboxdEntry.user_id.in_(people), LetterboxdEntry.rating.isnot(None)))}
    if not raters:
        return {}
    views = [v for v in facts.views if v.who in raters]
    rows = [s for s in stubs.all_of(people, group, facts.own, facts.movie) if s.user_id in raters]
    off = stubs.taken_off(rows, group) if rows else ()
    rows = [s for s in rows if s.id not in off]
    at = stubs.screenings_of(rows, group, {(v.who, v.show) for v in views if v.show})
    aside = {(s.user_id, at[s.id].id): s for s in rows if s.id in at}
    entries = LetterboxdEntry.query.filter(LetterboxdEntry.user_id.in_(raters)).order_by(LetterboxdEntry.id).all()
    at_show = {(e.user_id, e.showtime_id): e for e in entries if e.showtime_id}
    that_day = {}
    for e in entries:
        that_day.setdefault((e.user_id, stubs.title_key(e.title or ''), e.watched_on), []).append(e)
    said = _in_channel(rows, group)
    showing = {u.id for u in User.query.filter(User.id.in_(raters), User.letterboxd_sync.is_(True), User.letterboxd_ratings.is_(True), letterboxd.counts_in(group))}
    # …their diary's. Stars that only a file they brought in has are never anybody else's to see.
    brought = {i: stars for i, stars in db.session.query(LetterboxdPast.stub_id, LetterboxdPast.rating).filter(
        LetterboxdPast.rating.isnot(None), LetterboxdPast.stub_id.in_([s.id for s in rows if s.user_id in showing]))} if showing else {}

    def viewing(v):
        s = aside.get((v.who, v.show)) if v.show else v.row
        entry = v.show and at_show.get((v.who, v.show)) or s and next((e[-1] for day in (s.logged_on, s.seen_on) if (e := stubs.its_own(s, that_day.get((v.who, s.title_key, day), [])))), None)
        stars = s.rating if s and s.rating is not None else entry.rating if entry else None
        posted = bool(s) and stars is not None and stars in said.get(s.id, ())
        theirs = bool(s) and brought.get(s.id) == stars and not (entry and entry.rating == stars)
        return Viewing(v, stars, posted, v.known and (posted or stars is not None and v.who in showing and not theirs), bool(s and s.rewatch or entry and entry.rewatch))

    out = {}
    for v in views:
        if not v.show and not (v.row.tmdb_id or v.row.year):          # (a title by itself could be either film)
            continue
        it = viewing(v)
        if v.sure or it.stars is not None:                            # (a plan nobody took back isn't having been)
            seen = out.setdefault((v.who, v.film.same), [])
            if seen and not _another(seen[-1].view, v):
                seen[-1] = _one(seen[-1], it)
            else:
                seen.append(it)
    _seen_before(facts, {k: vs for k, vs in out.items() if len(vs) > 1})
    return out


def _seen_before(facts, again):
    """The first of these may not be: somebody's own export has the film with no day, or from before the club counts. Then it's
    not called the first, whoever's reading (and it isn't said why)."""
    import stubs
    from app import db, LetterboxdPast as P
    keys = {(uid, stubs.title_key(vs[0].view.film.title)): (uid, same) for (uid, same), vs in again.items()}
    if not keys:
        return
    for uid, key, year, day in db.session.query(P.user_id, P.title_key, P.year, P.watched_on).filter(P.user_id.in_({u for u, _ in keys}), P.title_key.in_({k for _, k in keys})):
        seen = again.get(keys.get((uid, key)))
        if seen and (day is None or day < seen[0].view.at.date() - timedelta(days=1)) and (not year or not seen[0].view.film.year or abs(year - seen[0].view.film.year) <= 1):
            seen[0] = seen[0]._replace(before=True)


def _another(before, now):
    """Two viewings, not one written down twice: two days apart, or the next day and both days are exact."""
    apart = (now.at.date() - before.at.date()).days
    return apart > 1 or apart == 1 and (all(v.show for v in (before, now)) or all(not v.show and v.row.logged_on for v in (before, now)))


def _one(a, b):
    """The same viewing, twice: the later stars."""
    stars = b if b.stars is not None else a
    return Viewing(a.view, stars.stars, stars.posted, stars.open, a.before or b.before)


def _in_channel(rows, group):
    """{stub id: the stars Filmlinkd's posts gave it in this club's channel}. (A post can be without any, and the diary say later.)"""
    from app import StubPost
    out, by_id = {}, {s.id: s for s in rows if s.rating is not None}
    for p in StubPost.query.filter(StubPost.group_id == group, StubPost.stub_id.in_(by_id)) if by_id else ():
        if p.username:
            out.setdefault(p.stub_id, set()).add(_stars_in(p, by_id[p.stub_id]))
    return out


def _stars_in(post, stub):
    return json.loads(post.read_json).get('rating') if post.read_json else stub.rating if stub.source == 'post' else None


def moved(group, stub):
    """(how far their stars moved, the day of the ones before, how often they've seen it: None when the channel doesn't know) for a
    viewing Filmlinkd has just posted in the club's channel, against the last stars for that film the channel had from them. None:
    there weren't any, or they aren't what that viewing stands at now, or this one isn't their latest."""
    import letterboxd
    import places
    import tidbits
    from app import db, Stub, StubPost
    others = {s.id: s for s in Stub.query.filter(Stub.user_id == stub.user_id, Stub.seen_on < stub.seen_on, Stub.undone_at.is_(None), db.or_(
        Stub.title_key == stub.title_key, db.and_(Stub.tmdb_id.isnot(None), Stub.tmdb_id == stub.tmdb_id))) if letterboxd.same_film_as(s.film, stub.film)}
    had = [others[p.stub_id].seen_on for p in StubPost.query.filter(StubPost.group_id == group.id, StubPost.stub_id.in_(others), StubPost.username.isnot(None))
           if _stars_in(p, others[p.stub_id]) is not None] if others else ()
    if stub.rating is None or not had:                                # (most posts: no need to read anything they've seen)
        return None
    same = lambda film: letterboxd.same_film_as({'title': film.title, 'year': film.year, 'tmdb_id': film.movie and film.movie.tmdb_id}, stub.film)
    on = lambda viewing, day: abs((viewing.view.at.date() - day).days) <= 1
    facts = tidbits.Facts(group, until=places.club_now(group) + timedelta(days=1))
    for s in looks(facts, stub.start_time - timedelta(days=1), datetime.max, stub.user_id, posted=True):
        before, last = s.ratings[-2:]
        if same(s.view.film) and on(last, stub.seen_on) and last.stars == stub.rating and on(before, max(had)):
            return last.stars - before.stars, before.view.at.date(), len(s.ratings) if s.whole else None
    return None


def yours(group, uid, movie):
    """The stars `uid` gave our `movie`, a viewing each, in order: [3.0, 4.5]. For them alone: it has what nobody else may see."""
    import stubs
    import tidbits
    from app import db, LetterboxdEntry, LetterboxdPast, Stub
    name, same = stubs.title_key(movie.title), ('tmdb', movie.tmdb_id) if movie.tmdb_id else movie.id
    this = lambda key, tid: key == name or (tid and tid == movie.tmdb_id)
    rated = [*db.session.query(Stub.title_key, Stub.tmdb_id).filter(Stub.user_id == uid, Stub.rating.isnot(None), db.or_(Stub.title_key == name, Stub.tmdb_id == movie.tmdb_id)), *(
        (stubs.title_key(title or ''), tid) for title, tid in db.session.query(LetterboxdEntry.title, LetterboxdEntry.tmdb_id).filter(LetterboxdEntry.user_id == uid, LetterboxdEntry.rating.isnot(None)))]
    stars = [v.stars for v in tidbits.Facts(group, only=uid, movie=movie).viewings.get((uid, same), ()) if v.stars is not None] if any(this(*r) for r in rated) else []
    if stars:                                                         # (most films' pages: no need to read anything they've seen)
        return stars
    some_time = LetterboxdPast.query.filter(LetterboxdPast.user_id == uid, LetterboxdPast.movie_id == movie.id, LetterboxdPast.rating.isnot(None), LetterboxdPast.watched_on.is_(None)).first()
    return [some_time.rating] if some_time else []                    # they rated it, and never said when they saw it


def looks(facts, start, end, who=None, mine=False, posted=False):
    """[Second] for the films someone rated again between `start` and `end`, against the first stars we have for them.
    `who`: only them. `mine`: it's them reading. `posted`: only what the channel has seen."""
    out = []
    for (uid, _), seen in facts.viewings.items():
        seen = [v for v in seen if v.view.at < end] if who in (None, uid) else ()
        rated = tuple(v for v in seen if v.stars is not None and (mine or (v.posted if posted else v.open)))
        if len(rated) > 1 and rated[-1].view.at >= start:
            out.append(Second(uid, rated, None if seen[0].before else len(seen)))
    return out
