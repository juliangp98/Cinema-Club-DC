""""That should count": an answer a puzzle wouldn't take, sent on by the member who gave it.

A title is read the way people type (answers.py), and what fits comes from TMDB; either can be wrong, and a right answer refused is
the worst thing a game can do. So whoever typed it can say so, and somebody who runs the site's home club answers (the puzzles are
the same in every club), by picking which film it was. That's then right in this puzzle, for everybody who gave it: the film goes on
the list of what fits if TMDB hadn't put it there, and their points and kernels are what they'd have been, up to the day's limit. And
if it was another name for the film, that name is right in every game from then on (FilmAlias). A game that ended isn't opened again.

They hear about it in the bell. Only games where a title's typed have this: puzzles.TYPED.
"""
import json
import re

import answers
from refused import Refused

A_DAY = 5                           # one person can send
KEPT = 12                           # of the answers a game wouldn't take, the latest
GUESSES = 5                         # films to pick from, for whoever answers
WAITING = 10


def noted(mine, at, move, said='say'):
    """Keep an answer that wasn't taken, with the game. `at`: which question or square."""
    typed, film = str(move.get(said) or '').strip()[:80], move.get('film')
    row, had = [at, typed, film if type(film) is int else None], mine.get('refused') or []
    if typed and row not in [r[:3] for r in had]:
        mine['refused'] = [*had, row][-KEPT:]                  # (a fourth thing in one: it counts by now)


# ─── Sending one ──────────────────────────────────────────────────────────────

def shown(game, state, mine, play, over):
    """[{n, said, asked, sent, ok}], the latest first, for whoever gave them. Nothing while a clock runs: there's no time for it."""
    from app import AnswerAsk
    rows = mine.get('refused') or []
    if not rows or (not over and mine.get('asked_at')):
        return []
    sent = {(a.at, a.said): a.ok for a in AnswerAsk.query.filter_by(play_id=play.id)}
    return [{'n': n, 'said': said, 'asked': game.asked(state, at), 'sent': bool(now) or (at, said) in sent, 'ok': True if now else sent.get((at, said))}
            for n, (at, said, _, *now) in reversed(list(enumerate(rows)))]


def send(user, play_id, n):
    """It should have counted, says whoever gave it. Commits."""
    import puzzles
    from app import AnswerAsk, PuzzlePlay, _utcnow_naive, db
    from datetime import timedelta
    play = db.session.get(PuzzlePlay, str(play_id or ''))
    p = play and play.user_id == user.id and play.puzzle_id and puzzles._puzzle(play)
    rows = json.loads(play.state_json).get('refused') or [] if p else []
    if not p or type(n) is not int or not 0 <= n < len(rows):
        raise Refused("That answer isn't here any more.", 404)
    at, said, film, *now = rows[n]
    if now or AnswerAsk.query.filter_by(play_id=play.id, at=at, said=said).first():
        return
    if AnswerAsk.query.filter(AnswerAsk.user_id == user.id, AnswerAsk.created_at > _utcnow_naive() - timedelta(days=1)).count() >= A_DAY:
        raise Refused(f"That's {A_DAY} today. You can send more tomorrow.", 429)
    db.session.add(AnswerAsk(play_id=play.id, puzzle_id=p.id, user_id=user.id, kind=p.kind, at=at, said=said, picked=film,
                             asked=puzzles.GAMES[p.kind].asked(json.loads(p.state_json), at)[:200]))
    db.session.flush()
    _tell_who_answers()
    db.session.commit()


def _tell_who_answers():
    """One note for them, however many are waiting: a new one only once the last has been read."""
    import notify
    from app import GroupMembership, HOME_GROUP_ID, Notification, db
    waiting = {i for i, in db.session.query(Notification.user_id).filter(Notification.kind == 'answer_ask', Notification.read_at.is_(None), Notification.cleared_at.is_(None))}
    for m in GroupMembership.query.filter(GroupMembership.group_id == HOME_GROUP_ID, GroupMembership.status == 'active', GroupMembership.role.in_(('organizer', 'admin'))):
        if m.user_id not in waiting and m.user and notify.wants(m.user, 'reviews'):
            notify._make(db, Notification, m.user, 'answer_ask', None, None, {'group_id': HOME_GROUP_ID}, ready=True)


# ─── Answering ────────────────────────────────────────────────────────────────

def answers_here(group):
    from app import HOME_GROUP_ID
    return bool(group) and group.id == HOME_GROUP_ID


def _waiting(user):
    """(the ones to check, how many are held back: they'd give away the day's puzzle, which `user` hasn't finished, or one they're in)."""
    import puzzles
    from app import AnswerAsk, GroupMembership, HOME_GROUP_ID, Puzzle, PuzzlePlay, db
    others = GroupMembership.query.filter(GroupMembership.group_id == HOME_GROUP_ID, GroupMembership.status == 'active', GroupMembership.user_id != user.id,
                                          GroupMembership.role.in_(('organizer', 'admin'))).first()
    theirs = {i: status for i, status in db.session.query(PuzzlePlay.puzzle_id, PuzzlePlay.status).filter_by(user_id=user.id)}
    rows = db.session.query(AnswerAsk, Puzzle.day).outerjoin(Puzzle, Puzzle.id == AnswerAsk.puzzle_id).filter(AnswerAsk.ok.is_(None)).order_by(AnswerAsk.id).all()
    held = lambda a, day: theirs.get(a.puzzle_id) == 'open' or (day and day >= puzzles.today() and theirs.get(a.puzzle_id) != 'done')
    rows = [(a, day) for a, day in rows if not others or a.user_id != user.id]        # (their own is somebody else's to answer, if there's anybody else)
    show = [a for a, day in rows if not held(a, day)]
    return show, len(rows) - len(show)


def how_many(group, user):
    return len(_waiting(user)[0]) if answers_here(group) and user else 0


def to_check(group, user):
    """{waiting: [{id, said, asked, by, label, films: [{id, title, year, poster_url, fits}]}], more, held (_waiting)}: the oldest first."""
    import puzzles
    from app import Puzzle, db
    if not answers_here(group):
        return {'waiting': [], 'more': 0, 'held': 0}
    (rows, held), out = _waiting(user), []
    for a in rows[:WAITING]:
        p = db.session.get(Puzzle, a.puzzle_id)
        out.append({'id': a.id, 'said': a.said, 'asked': a.asked, 'by': a.user.name, 'label': puzzles.GAMES[a.kind].LABEL,
                    'films': _guesses(a, puzzles.GAMES[a.kind], json.loads(p.state_json)) if p else []})
    return {'waiting': out, 'more': max(0, len(rows) - WAITING), 'held': held}


def _guesses(a, game, state):
    """The films it could be: the one they picked from the list, the nearest of the ones that fit, then TMDB's for those words."""
    import puzzles
    fit = [f for _, f in game.fits(state, a.at)]
    said = answers.loose(a.said)
    near = sorted((min(answers.slips(said, answers.loose(n), 99) / max(len(said), len(answers.loose(n)), 1) for n in [*f['names'], *(f.get('also') or ())] if n), i)
                  for i, f in enumerate(fit))
    picked = _film(a.picked) if a.picked and all(f['id'] != a.picked for f in fit) else next((f for f in fit if f['id'] == a.picked), None)
    found = [] if a.kind == 'marquee' else puzzles.titles(re.sub(r'[\s(]+(?:19|20)\d\d\)?$', '', a.said) or a.said, 'home')
    out = {}
    for f in [*([_card(picked)] if picked else []), *(_card(fit[i]) for far, i in near[:3] if far < 0.6), *found, *(_card(f) for f in fit if a.kind == 'marquee')]:
        out.setdefault(f['id'], {'id': f['id'], 'title': f['title'], 'year': f['year'], 'poster_url': f['poster_url'], 'fits': any(x['id'] == f['id'] for x in fit)})
    return list(out.values())[:GUESSES]


def _card(f):
    return {'id': f['id'], 'title': f['names'][0], 'year': f['year'], 'poster_url': f['poster']}


def decide(group, user, ask_id, film_id=None):
    """No, or (`film_id`) yes, it was that film. Commits."""
    import notify
    import puzzles
    from app import AnswerAsk, FilmAlias, Notification, Puzzle, _utcnow_naive, db
    if not answers_here(group):
        raise Refused('These are answered in the home club.', 404)
    a = db.session.get(AnswerAsk, ask_id) if type(ask_id) is int else None
    p = a and db.session.get(Puzzle, a.puzzle_id or 0)
    if not a or not p or a not in _waiting(user)[0]:
        return to_check(group, user)                                 # gone, answered, or not theirs to answer now
    more, title = 0, None
    if film_id is not None:
        game, state = puzzles.GAMES[a.kind], json.loads(p.state_json)
        i, f = next(((i, f) for i, f in game.fits(state, a.at) if f['id'] == film_id), (None, None))
        if f is None:
            f = _film(film_id)
            i = game.also_fits(state, a.at, f) if f else None
            if i is None:
                raise Refused("It can't be that film here.", 400)
            p.state_json = json.dumps(state, ensure_ascii=False)
        title, words = f['names'][0], re.sub(r'[\s(]+(?:19|20)\d\d\)?$', '', a.said).strip() or a.said
        # (a well-known film's own title stays that film's, wherever else: "Alien" isn't Aliens from here on)
        if not answers.find(a.said, [f]) and not _a_films_own(words, film_id) and not FilmAlias.query.filter_by(tmdb_id=film_id, name=answers.loose(words)).first():
            db.session.add(FilmAlias(tmdb_id=film_id, name=answers.loose(words)))
    if not AnswerAsk.query.filter_by(id=a.id, ok=None).update({'ok': film_id is not None, 'film_id': film_id, 'decided_by': user.id, 'decided_at': _utcnow_naive()},
                                                              synchronize_session=False):
        db.session.rollback()
        return to_check(group, user)                                 # somebody else has answered it
    db.session.commit()
    if film_id is not None:
        more = _put_right(p, game, state, a, i, film_id)
    notify._make(db, Notification, a.user, 'answer_said', None, None, {'ok': film_id is not None, 'said': a.said, 'title': title, 'label': puzzles.GAMES[a.kind].LABEL,
                                                                       'earned': more, 'link': f"/play/puzzles/{a.kind.replace('_', '-')}"}, ready=True, channels=())
    db.session.commit()
    return to_check(group, user)


def _a_films_own(words, film_id):
    from app import PoolFilm, db
    said = answers.loose(words)
    return any(answers.loose(title) == said for title, in db.session.query(PoolFilm.title).filter(PoolFilm.vote_count >= answers.KNOWN, PoolFilm.tmdb_id != film_id))


def _film(tid):
    """One TMDB hadn't listed there, as deep_cuts._films has them."""
    import enrich
    import film_facts
    d = film_facts._ask(f'/movie/{tid}') if type(tid) is int else None
    if not d or not d.get('title') or not d.get('release_date'):
        return None
    return {'id': tid, 'names': list(dict.fromkeys([d['title'], d.get('original_title') or d['title']])), 'year': int(d['release_date'][:4]), 'votes': d.get('vote_count') or 0,
            'genres': [g['id'] for g in d.get('genres') or []], 'poster': f"{enrich.TMDB_IMG_POSTER}{d['poster_path']}" if d.get('poster_path') else None}


def _put_right(p, game, state, ask, i, film_id):
    """Everybody's go at this puzzle where the same was refused at the same place. The kernels that came to the one who asked."""
    from app import PuzzlePlay
    said, came = answers.loose(ask.said), 0
    for play in PuzzlePlay.query.filter(PuzzlePlay.puzzle_id == p.id, PuzzlePlay.status.in_(('open', 'done')), PuzzlePlay.state_json.contains('"refused"')).all():
        for _ in range(3):                                     # they may be playing right now
            mine = json.loads(play.state_json)
            same = [r for r in mine.get('refused') or [] if len(r) == 3 and r[0] == ask.at and (answers.loose(r[1]) == said or r[2] == film_id)]
            if not same:
                break
            for r in same:
                r.append(1)
            game.allow(state, mine, ask.at, i)
            got = _save(play, game, state, mine)
            if got is not None:
                came += got if play.id == ask.play_id else 0
                break
    return came


def _save(play, game, state, mine):
    """Their game with that answer in it. The kernels it brought, or None if they've played on in the meantime. (One that this finishes
    is finished the next time they look at it, as when a clock runs out.)"""
    import puzzles
    import sent_once
    from app import PuzzlePlay, db
    sent_once.one_at_a_time()
    was, now = play.earned, {'state_json': json.dumps(mine, ensure_ascii=False)}
    if play.status == 'done':
        now['score'] = game.score(state, mine)
        if play.group_id:                                      # it paid in a club, as far as that day's limit went
            other = 0 if play.daily else db.session.query(db.func.coalesce(db.func.sum(PuzzlePlay.earned), 0)).filter(
                PuzzlePlay.user_id == play.user_id, PuzzlePlay.group_id == play.group_id, PuzzlePlay.daily.is_(False), PuzzlePlay.day == play.day,
                PuzzlePlay.id != play.id).scalar()
            now['earned'] = max(was, min(puzzles.MOST_KERNELS - other, game.kernels(state, mine)))
    kept = PuzzlePlay.query.filter_by(id=play.id, status=play.status, state_json=play.state_json).update(now, synchronize_session=False)
    db.session.commit()
    db.session.refresh(play)
    return now.get('earned', was) - was if kept else None
