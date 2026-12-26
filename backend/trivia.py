"""Trivia (R10d), all off until a club admin turns it on:

  question of the day   one a day for the club, the same for everyone
                        (group.trivia_enabled; posting it in Discord is
                        group.trivia_discord, a second yes); right = +2
  anytime               extra questions whenever a member asks
                        (group.trivia_anytime), private to them, one
                        unanswered at a time; right = +1, at most 5 a day

Questions come from what we already know, so the answer is always right:
the films (favoring those on the club's calendar) and the bot's quote
collection. What can be asked, and how each kind looks: questions.py.
One try each.

The kinds take turns, in the club's daily question and in each member's own
run of anytime ones: the kind is picked first, then a film for it at the
level asked for. One that's a game of its own comes up only while the club has
that game on (game_switches.py). None comes back until APART others have been asked, and of
any seven daily questions in a row at least two have pictures.
"""
import json
import random
from datetime import timedelta

import film_pool
import game_switches
import places
import questions
import rotation
import share_lines
from question_kinds import ANYTIME, DAILY

# Kernels for a right answer by difficulty (R15; questions from before it count as medium).
DAILY_KERNELS = {'easy': 1, 'medium': 2, 'hard': 3}        # the question of the day
ANYTIME_KERNEL_TABLE = {'easy': 1, 'medium': 1, 'hard': 2}  # anytime questions…
ANYTIME_DAILY_CAP = 5                                       # …at most this many kernels a day


def worth(slot, difficulty):
    """Kernels a right answer earns (before the anytime cap)."""
    table = DAILY_KERNELS if slot == 'daily' else ANYTIME_KERNEL_TABLE
    return table.get(difficulty or 'medium', table['medium'])
REPEAT_AFTER = timedelta(days=90)      # the same film / quote isn't asked again for this long
CALENDAR_DAYS = 21                     # "on the calendar": playing at the club's theatres this soon


def today(group=None):
    """The club's day (its city's clock), which runs until 2 AM: the question goes up at 9 and can be answered till then."""
    import places
    return places.post_day(places.club_now(group))


APART = 6                              # other kinds between two questions of one kind
PICTURES = 2                           # of a daily question and the APART before it, this many have pictures
LEVELS = ('easy', 'medium', 'hard')
LEVEL_TRIES = 4                        # questions made of one kind, at most, looking for the level asked for


def _lately(asked):
    """[(kind, whether it had pictures)] of the latest questions, the newest first, from a query of them."""
    from app import TriviaQuestion
    rows = asked.order_by(TriviaQuestion.day.desc(), TriviaQuestion.id.desc()).limit(APART)
    return [(q.kind, questions.pictured(made_of(q))) for q in rows]


def _dailies(group, before):
    from app import TriviaQuestion
    return TriviaQuestion.query.filter(TriviaQuestion.group_id == group.id, TriviaQuestion.slot == 'daily', TriviaQuestion.day < before)


def _turns(rng, kinds, lately):
    """The kinds that may come now, in the order to try them: shuffled. After them, for a club whose films don't do for
    enough kinds, those asked lately, the longest ago first."""
    waiting = [k for k, _ in lately]
    order = rng.sample(sorted(kinds), len(kinds))
    return [k for k in order if k not in waiting], sorted((k for k in order if k in waiting), key=waiting.index, reverse=True)


def _off(q, level):
    """How far a question is from the level asked for."""
    return abs(LEVELS.index(q['difficulty']) - LEVELS.index(level)) if level else 0


def _pick(rng, c, kinds, lately, level, pictures):
    """The first kind in turn that has a question, at `level` if one of them does (else the nearest); with `pictures`,
    one that has some, if any does."""
    for k in [k for k in kinds if kinds[k].first]:
        if q := kinds[k].make(rng, c):
            return q
    fresh, again = _turns(rng, {k: kind for k, kind in kinds.items() if not kind.first}, lately)
    best = None
    miss = lambda q: (pictures and not questions.pictured(q), _off(q, level))
    for k in sorted(fresh, key=lambda k: pictures and not kinds[k].pictures):
        if best and pictures and not kinds[k].pictures and not miss(best)[1]:
            break                                             # no more kinds with pictures, and this will do
        for _ in range(LEVEL_TRIES if level or pictures else 1):
            q = kinds[k].make(rng, c)
            if not q:
                break
            if not any(miss(q)):
                return q
            best = min(best or q, q, key=miss)
    return best or next(filter(None, (kinds[k].make(rng, c) for k in again)), None)


def make_question(group, day, rng=None, recent=None, lately=None, level=None, where=DAILY):
    """A question for a club (not saved). The question of the day: the same
    club and day always give the same one, and nothing about the same film or
    quote as the club's other recent daily questions (REPEAT_AFTER). Anytime
    questions and challenges (`where`) pass their own `rng`, `recent` and
    `lately` (_lately). Its film comes from the club's source (film_pool: our
    films, TMDB's best known, or both); its wrong answers are look-alikes from
    both, and it carries a difficulty: `level`, or the nearest there is."""
    from app import Quote, Showtime, TriviaQuestion, _group_showtime_query
    rng = rng or random.Random(f'{group.id}:{day.isoformat()}')
    if recent is None:
        recent = {q.ref for q in _dailies(group, day).filter(TriviaQuestion.day >= day - REPEAT_AFTER)}
    if lately is None:
        lately = _lately(_dailies(group, day)) if where == DAILY else []
    now = places.club_now(group)
    on_calendar = {mid for (mid,) in _group_showtime_query(group).with_entities(Showtime.movie_id).filter(
        Showtime.start_time >= now, Showtime.start_time < now + timedelta(days=CALENDAR_DAYS)).distinct()}
    source = group.trivia_source if group.trivia_source in film_pool.SOURCES else 'both'
    subjects, everyone = film_pool.films(source)
    if not subjects:                                          # the pool isn't filled yet: our films for now
        source = 'local'
        subjects, everyone = film_pool.films('local')
    level = level if level in LEVELS else None
    c = {'subjects': subjects, 'everyone': everyone, 'on_calendar': on_calendar, 'recent': recent, 'source': source,
         'quotes': Quote.seen_by(group.id).order_by(Quote.id).all(), 'group': group, 'now': now, 'level': level}
    kinds = {k: kind for k, kind in questions.KINDS.items() if where in kind.where and game_switches.asked_about(group, k)}
    pictures = where == DAILY and sum(had for _, had in lately) < PICTURES
    out = rotation.left_out(group) if where == DAILY else ()
    some, others = ({k: kind for k, kind in kinds.items() if (k in out) is o} for o in (False, True))
    return _pick(rng, c, some, lately, level, pictures) or (_pick(rng, c, others, lately, level, pictures) if others else None)      # (one they've left out beats no question)


def question_for(group, day=None):
    """The club's question for `day` (today), made and saved on first ask.
    None if trivia's off, or there's nothing to ask about."""
    from sqlalchemy.exc import IntegrityError
    from app import db, TriviaQuestion
    if not group or not group.trivia_enabled:
        return None
    day = day or today(group)
    q = TriviaQuestion.query.filter_by(group_id=group.id, day=day, slot='daily').first()
    if q:
        return q if day != today(group) or game_switches.asked_about(group, q.kind) else _instead(q)
    made = make_question(group, day)
    if not made:
        return None
    q = _save(group, day, 'daily', made)
    try:
        db.session.commit()
    except IntegrityError:                     # someone else asked at the same moment
        db.session.rollback()
        q = TriviaQuestion.query.filter_by(group_id=group.id, day=day, slot='daily').first()
    return q


def _instead(q):
    """Today's question is from a game that's been turned off since: another, unless it's been posted or answered. (None:
    there isn't another.)"""
    from app import TriviaAnswer
    if q.discord_message_id or TriviaAnswer.query.filter_by(question_id=q.id).first():
        return q
    return None if swap(q) else q


def swap(q):
    """A different question of the day (R14: an admin's "Try another" before
    it's posted) — only while nobody has answered it. Returns an error or None."""
    from app import db, Group, TriviaAnswer, TriviaQuestion
    if TriviaAnswer.query.filter_by(question_id=q.id).first():
        return "Someone has answered it already, so it can't be swapped now."
    group = db.session.get(Group, q.group_id)
    recent = {x.ref for x in TriviaQuestion.query.filter(TriviaQuestion.group_id == group.id,
                                                         TriviaQuestion.day >= q.day - REPEAT_AFTER)}
    lately = [(q.kind, False), *_lately(_dailies(group, q.day))]             # and another kind than this one
    made = make_question(group, q.day, rng=random.Random(), recent=recent | {q.ref}, lately=lately)
    if not made:
        return "There isn't another question to ask today."
    _put(q, made)
    db.session.commit()
    return None


ALIKE = ('kind', 'prompt', 'answer', 'shape', 'ref', 'movie_id', 'tmdb_id', 'difficulty')      # kept as questions.py makes them


def _put(q, made):
    for k in ALIKE:
        setattr(q, k, made[k])
    q.options_json, q.show_json = json.dumps(made['options']), json.dumps(made['show']) if made['show'] else None


def made_of(q):
    """A saved question as questions.py made it. One from before a detail was kept has None for it."""
    return {**{k: getattr(q, k) for k in ALIKE}, 'options': json.loads(q.options_json), 'show': json.loads(q.show_json or 'null')}


def in_words(q, choice):
    """An answer to a saved question, in words."""
    return questions.in_words(made_of(q), choice)


def _save(group, day, slot, made, asked_by=None):
    from app import db, TriviaQuestion
    q = TriviaQuestion(group_id=group.id, day=day, slot=slot, asked_by=asked_by)
    _put(q, made)
    db.session.add(q)
    return q


def waiting_anytime(group, user):
    """The anytime question this member asked for and hasn't answered yet."""
    from app import TriviaAnswer, TriviaQuestion
    answered = TriviaAnswer.query.filter(TriviaAnswer.user_id == user.id).with_entities(TriviaAnswer.question_id)
    return (TriviaQuestion.query.filter(TriviaQuestion.group_id == group.id, TriviaQuestion.asked_by == user.id,
                                        TriviaQuestion.day == today(group), ~TriviaQuestion.skipped, ~TriviaQuestion.id.in_(answered))
            .order_by(TriviaQuestion.id.desc()).first())


def another(group, user, level=None, new=False):
    """An anytime question for `user` (R10d): their unanswered one if there is
    one (unless they'd rather have a `new` one), else a new one about something they
    haven't been asked lately; `level` (easy | medium | hard, Phase 3) asks
    for that difficulty, or the closest one found. Returns (question, error)."""
    from sqlalchemy.exc import IntegrityError
    from app import db, TriviaQuestion, only_looks_on
    if not group or not group.trivia_anytime:
        return None, "Anytime trivia is off in this club."
    if no := only_looks_on(user, group.id):
        return None, no
    waiting = waiting_anytime(group, user)
    if waiting and not new:
        return waiting, None
    day = today(group)
    mine = TriviaQuestion.query.filter(TriviaQuestion.group_id == group.id, TriviaQuestion.day >= day - REPEAT_AFTER,
                                       (TriviaQuestion.asked_by == user.id) | (TriviaQuestion.slot == 'daily')).all()
    n = sum(1 for q in mine if q.asked_by == user.id and q.day == day) + 1
    made = make_question(group, day, rng=random.Random(f'{group.id}:{user.id}:{day.isoformat()}:{n}'), recent={q.ref for q in mine},
                         lately=_lately(TriviaQuestion.query.filter_by(group_id=group.id, asked_by=user.id)), level=level,
                         where=ANYTIME)
    if not made:
        return None, "We're out of questions for now. Try again tomorrow."
    q = _save(group, day, f'{user.id}:{n}', made, asked_by=user.id)
    if waiting:
        waiting.skipped = True
    try:
        db.session.commit()
    except IntegrityError:                     # a double tap
        db.session.rollback()
        return waiting_anytime(group, user), None
    return q, None


CLOSE, WHOLE = 2, 3                     # how much of a still shows (quizzes.STILL_ZOOM) before it's answered, and after


def _still(q, step):
    """The address of a question's still, cut to what may be seen: signed, so the whole one can't be guessed from this
    one. Discord fetches them too, without a session."""
    import poll_sheets
    name = f'{q.id}-{step}'
    return f"/api/trivia/still/{name}-{poll_sheets._sign(f'still:{name}')}.jpg"


def still_image(question_id, step, signed):
    """A question's still at a step as JPEG bytes, or None if the address isn't one of ours. When TMDB's having a bad day,
    what the question says in its place is written on it: there's still something to go by."""
    import hmac
    import poll_sheets
    import question_pictures
    import quizzes
    from app import db, TriviaQuestion
    if not hmac.compare_digest(poll_sheets._sign(f'still:{question_id}-{step}'), signed):
        return None
    q = db.session.get(TriviaQuestion, question_id)
    show = (q and made_of(q)['show']) or {}
    if not show.get('still'):
        return None
    db.session.commit()                                       # nothing's held open while it's fetched
    return quizzes.crop_still(show['still'], step) or question_pictures.card(show['instead'])


def as_dict(q, user=None, reveal=False):
    """A question for showing: how hard it is and what it's worth; the right
    answer, the tally and the film only once you've answered (or it's an
    earlier day's)."""
    import poll_sheets
    from app import db, Movie, PoolFilm, TriviaAnswer
    anytime = q.slot != 'daily'
    mine = TriviaAnswer.query.filter_by(question_id=q.id, user_id=user.id).first() if user else None
    done = bool(mine or reveal)
    out = {'id': q.id, 'day': q.day.isoformat(), 'anytime': anytime, 'kernels': worth(q.slot, q.difficulty),
           **questions.view(made_of(q), done, choice=mine and mine.choice, still=lambda: _still(q, WHOLE if done else CLOSE))}
    out['sheet'] = poll_sheets.of_trivia(f't{q.id}', out)      # for Discord, where they're one picture
    if anytime and user:
        out['kernels_left_today'] = max(0, ANYTIME_DAILY_CAP - _anytime_today(user.id, q.group_id))
    if mine:
        out['mine'] = {'choice': mine.choice, 'correct': mine.correct}
        out['send'] = share_lines.question(mine.correct, q.difficulty, None if anytime else q.day)
    if done:
        answers = TriviaAnswer.query.filter_by(question_id=q.id).all()
        out['stats'] = {'answered': len(answers), 'correct': sum(a.correct for a in answers)}
        m = db.session.get(Movie, q.movie_id) if q.movie_id else None
        p = PoolFilm.query.filter_by(tmdb_id=q.tmdb_id).first() if q.tmdb_id and not m else None
        if m:
            out['movie'] = {'id': m.id, 'title': m.title, 'poster_url': m.poster_url}
        elif p:                                               # a TMDB pool film (no page of ours yet)
            out['movie'] = {'id': None, 'tmdb_id': p.tmdb_id, 'title': p.title, 'poster_url': p.poster_url}
    return out


def today_for(group, user):
    """For the trivia card / /trivia: {'enabled' (either kind is on), 'daily'
    and 'anytime' (which are), 'question' (the question of the day),
    'yesterday' (with its answer), 'waiting' (your unanswered anytime one)}."""
    from app import TriviaQuestion
    daily, anytime = bool(group and group.trivia_enabled), bool(group and group.trivia_anytime)
    if not (daily or anytime):
        return {'enabled': False}
    out = {'enabled': True, 'daily': daily, 'anytime': anytime, 'question': None, 'yesterday': None, 'waiting': None}
    if daily:
        q = question_for(group)
        prev = (TriviaQuestion.query.filter(TriviaQuestion.group_id == group.id, TriviaQuestion.slot == 'daily',
                                            TriviaQuestion.day < today(group))
                .order_by(TriviaQuestion.day.desc()).first())
        out['question'] = as_dict(q, user) if q else None
        out['yesterday'] = as_dict(prev, user, reveal=True) if prev and prev.day == today(group) - timedelta(days=1) else None
    if anytime and user:
        w = waiting_anytime(group, user)
        out['waiting'] = as_dict(w, user) if w else None
    return out


def answer(group, user, question_id, choice, source='site'):
    """Record `user`'s one answer to today's question (`choice`: questions.read_choice). Returns (result, error)."""
    from sqlalchemy.exc import IntegrityError
    from app import db, TriviaAnswer, TriviaQuestion, only_looks_on
    q = db.session.get(TriviaQuestion, question_id) if isinstance(question_id, int) else None
    if not group or not (group.trivia_anytime if q and q.slot != 'daily' else group.trivia_enabled):
        return None, "Trivia is off in this club."
    if no := only_looks_on(user, group.id):
        return None, no
    if not q or q.group_id != group.id or (q.asked_by and q.asked_by != user.id):
        return None, "That question isn't yours to answer."
    if q.day != today(group):
        return None, "That was an earlier day's question. Try today's."
    choice = questions.read_choice(made_of(q), choice)
    if choice is None:
        return None, questions.refused(made_of(q))
    if TriviaAnswer.query.filter_by(question_id=q.id, user_id=user.id).first():
        return None, 'You already answered that one.'
    if q.skipped:
        return None, 'You asked for another instead of that one.'
    right = choice == q.answer
    if not right:
        earned = 0
    elif q.slot == 'daily':
        earned = worth('daily', q.difficulty)
    else:
        earned = max(0, min(worth(q.slot, q.difficulty), ANYTIME_DAILY_CAP - _anytime_today(user.id, group.id)))
    db.session.add(TriviaAnswer(question_id=q.id, user_id=user.id, choice=choice, correct=right, source=source))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return None, 'You already answered that one.'
    return {**as_dict(q, user), 'earned': earned, 'anytime_on': bool(group.trivia_anytime)}, None


def asked(group, user, question_id):
    """One of this club's questions as `user` sees it, if it's theirs to see: with `open` (they can still
    answer it) and, once they have, what it earned. An earlier day's has its answer either way. None: it isn't."""
    from app import db, TriviaAnswer, TriviaQuestion
    q = db.session.get(TriviaQuestion, question_id)
    if not q or not group or q.group_id != group.id or (q.asked_by and q.asked_by != user.id):
        return None
    out = {**as_dict(q, user, reveal=q.slot == 'daily' and q.day < today(group)), 'anytime_on': bool(group.trivia_anytime), 'open': False}
    if not out.get('mine'):
        return {**out, 'open': q.day == today(group) and not q.skipped}
    earned = worth(q.slot, q.difficulty) if out['mine']['correct'] else 0
    if earned and q.slot != 'daily':                          # what was left under the day's cap when they answered
        me = TriviaAnswer.query.filter_by(question_id=q.id, user_id=user.id).first()
        before = (db.session.query(TriviaQuestion).join(TriviaAnswer, TriviaAnswer.question_id == TriviaQuestion.id)
                  .filter(TriviaAnswer.user_id == user.id, TriviaAnswer.correct.is_(True), TriviaAnswer.id < me.id,
                          TriviaQuestion.group_id == group.id, TriviaQuestion.day == q.day, TriviaQuestion.slot != 'daily'))
        earned = max(0, min(earned, ANYTIME_DAILY_CAP - sum(worth(x.slot, x.difficulty) for x in before)))
    return {**out, 'earned': earned}


def kernels_for(user_ids, group_id=None, since=None):
    """{uid: trivia kernels}: a right answer to a question of the day is
    worth its difficulty (DAILY_KERNELS), anytime ones too (ANYTIME_KERNEL_TABLE)
    up to ANYTIME_DAILY_CAP a day (per club); with `since`, only questions
    from that day on."""
    from app import db, TriviaAnswer, TriviaQuestion
    if not user_ids:
        return {}
    q = (db.session.query(TriviaAnswer.user_id, TriviaQuestion.group_id, TriviaQuestion.day, TriviaQuestion.slot,
                          TriviaQuestion.difficulty)
         .join(TriviaQuestion, TriviaAnswer.question_id == TriviaQuestion.id)
         .filter(TriviaAnswer.user_id.in_(list(user_ids)), TriviaAnswer.correct.is_(True)))
    if group_id:
        q = q.filter(TriviaQuestion.group_id == group_id)
    if since:
        q = q.filter(TriviaQuestion.day >= since.date())
    out, anytime = {}, {}
    for uid, gid, day, slot, level in q:
        if slot == 'daily':
            out[uid] = out.get(uid, 0) + worth('daily', level)
        else:
            anytime[(uid, gid, day)] = anytime.get((uid, gid, day), 0) + worth(slot, level)
    for (uid, _, _), k in anytime.items():
        out[uid] = out.get(uid, 0) + min(k, ANYTIME_DAILY_CAP)
    return out


def _anytime_today(user_id, group_id):
    """Kernels from anytime questions today (toward the daily cap)."""
    from app import db, Group, TriviaAnswer, TriviaQuestion
    day = today(db.session.get(Group, group_id))
    rows = (TriviaQuestion.query.join(TriviaAnswer, TriviaAnswer.question_id == TriviaQuestion.id)
            .filter(TriviaAnswer.user_id == user_id, TriviaAnswer.correct.is_(True), TriviaQuestion.group_id == group_id,
                    TriviaQuestion.slot != 'daily', TriviaQuestion.day == day).all())
    return min(sum(worth(q.slot, q.difficulty) for q in rows), ANYTIME_DAILY_CAP)
