"""The Emoji plot game's puzzles (quizzes.py plays them): made ahead of time, kept, and whose turn they are.

A film's plot comes from OMDb (film_plots.py), never TMDB: none of TMDB's text goes to the AI from here. A puzzle is made
once and kept, and so is that a film has no story to tell.

stock() makes a few a day in the background (made_ahead.py), so nobody waits for one and the game goes on when OMDb or
the AI doesn't answer. There's a daily limit, for all the server processes together: everything else the AI does is on
the same Groq account.

The puzzles are every club's. Which of them one club may use is for_club(): a club with "Puzzles need approval" on uses
only those its own organizers and admins said yes to.

Members can write one too (suggest), for their own club. A person wrote it, so it always waits for a yes there, and its
writer is never asked it.
"""
import random
import re
import time
import unicodedata

import film_plots
from film_plots import Unanswered       # the AI too: another film would do no better now

FEW, AT_FIRST, STEADY = 60, 20, 5   # films tried a day: AT_FIRST until there are this FEW puzzles, then STEADY
AGAIN = 30 * 86400                  # seconds before a film the AI made nothing usable of is tried again
PAUSE = 8                           # seconds between them (Groq counts by the minute too)
SYSTEM = ("You turn film plots into emoji puzzles. Reply with 4 to 7 emojis and nothing else: no words, "
          "letters, numbers or flags that spell out the title. Hint at the story (its people, places and "
          "what happens), not the title itself.")


# ─── The ones there are ───────────────────────────────────────────────────────

def kept():
    """{film_pool's key: its puzzle} for every film asked about; '': it has no story to tell."""
    from app import db, EmojiPlot
    return dict(db.session.query(EmojiPlot.key, EmojiPlot.emojis).all())


def kept_for(f, puzzles):
    """A film's puzzle among `puzzles`, '' if it has no story, None if it hasn't been asked about. A film of ours may
    have been the pool's then."""
    return puzzles.get(f.key, puzzles.get(f'tmdb:{f.tmdb_id}'))


def for_club(group, players=None):
    """{film_pool's key: its puzzle} for every puzzle this club may use, in the game or anywhere else (kept_for finds a
    film's). None it turned down; and with "Puzzles need approval" on, only those an organizer or admin said yes to.
    `players`: the ids of everyone who'll be asked. Members' own are in only then, instead of the AI's of the same film,
    and never one that a player wrote: they'd be paid for knowing it."""
    said = _said(group)
    out = {key: emojis for key, emojis in kept().items() if emojis and said.get(key, not group.emoji_approval)}
    return out if players is None else {**out, **_members_own(group, players)}


def _members_own(group, players):
    """{key: puzzle}: those members wrote that got a yes here, the newest of a film's, and none by `players`."""
    from app import db, EmojiSuggestion as S
    return dict(db.session.query(S.key, S.emojis).filter(S.group_id == group.id, S.ok.is_(True), S.user_id.notin_(players)).order_by(S.id).all())


def _said(group):
    """{key: yes or no} for the puzzles this club has said something of."""
    from app import db, EmojiPlotChoice
    return dict(db.session.query(EmojiPlotChoice.key, EmojiPlotChoice.ok).filter_by(group_id=group.id).all())


def nothing_yet(group, players=None):
    """Why this club has no puzzle to play (`players`: for_club's), or None if it has one."""
    from app import db, Movie
    ours = {k for i, tid in db.session.query(Movie.id, Movie.tmdb_id).filter(Movie.tmdb_id.isnot(None)) for k in (f'film:{i}', f'tmdb:{tid}')}
    here = {'local': lambda k: k in ours, 'tmdb': lambda k: k not in ours}.get(group.trivia_source, lambda k: True)
    if any(here(k) for k in for_club(group, players)):
        return None
    said = _said(group)
    if group.emoji_approval and any(here(k) for k, emojis in kept().items() if emojis and k not in said):
        return 'No puzzles are approved yet. An organizer or admin can do that in Club settings.'
    return 'No puzzles yet. A few are made every day, so try again tomorrow.'


# ─── A club's yes or no ───────────────────────────────────────────────────────

SHOWN = 6                           # puzzles to look at together


def by_key(group):
    """{key: film} for the films this club plays with, under every key a puzzle of theirs may have."""
    import quizzes
    return {k: f for f in quizzes.subjects(group) for k in (_key(f), f.key)}


def _shown(p, films, **more):
    f = films[p.key]
    return {'id': p.id, 'emojis': p.emojis, 'film': {'title': f.title, 'year': f.year, 'poster_url': f.poster_url}, **more}


def to_check(group):
    """What an organizer or admin sees: {on, waiting: [puzzle], more, left_out: [puzzle]}, of the films this club plays
    with. A puzzle: {id, emojis, film: {title, year, poster_url}, by: the member who wrote it, if one did}. The members' come
    first, whether or not the AI's need approval. Those waiting oldest first, those left out newest first."""
    from app import EmojiPlot
    on, said, theirs = bool(group.emoji_approval), _said(group), _suggested(group)
    if not (on or theirs or False in said.values()):
        return {'on': on, 'waiting': [], 'more': 0, 'left_out': []}
    films = by_key(group)
    rows = [p for p in EmojiPlot.query.filter(EmojiPlot.emojis != '').order_by(EmojiPlot.id) if p.key in films]
    own = [(p.ok, _shown(p, films, id=_name(p), by=p.user.name)) for p in theirs if p.key in films]
    waiting = [p for ok, p in own if ok is None] + [_shown(p, films) for p in rows if on and p.key not in said]
    left_out = [p for ok, p in reversed(own) if ok is False] + [_shown(p, films) for p in reversed(rows) if said.get(p.key) is False]
    return {'on': on, 'waiting': waiting[:SHOWN], 'more': max(0, len(waiting) - SHOWN), 'left_out': left_out[:SHOWN]}


def _name(p):
    """What a member's puzzle is called among the AI's, whose ids are numbers."""
    return f'm{p.id}'


def _suggested(group):
    """The members' puzzles somebody here can say yes to: waiting or left out, oldest first. Only from people who could
    suggest one now: those of someone who's left, was taken out, is read-only or whose account is off aren't shown until they're back."""
    import quizzes
    from app import active_members, EmojiSuggestion, role_at_least
    rows = EmojiSuggestion.query.filter(EmojiSuggestion.group_id == group.id, EmojiSuggestion.ok.isnot(True)).order_by(
        EmojiSuggestion.id).all() if quizzes.on(group, 'emoji') else []
    who = {m.user_id for m in active_members(group.id) if role_at_least(m, 'member') and m.user.is_active} if rows else ()
    return [p for p in rows if p.user_id in who]


def decide(group, user, ids, ok):
    """An organizer's or admin's yes or no to some puzzles (their ids in to_check), for this club alone. A later one changes it."""
    from sqlalchemy.dialects.sqlite import insert
    from app import db, EmojiPlot, EmojiPlotChoice, EmojiSuggestion, _utcnow_naive
    what = {'ok': bool(ok), 'decided_by': user.id, 'decided_at': _utcnow_naive()}
    theirs = [p.id for p in _suggested(group) if _name(p) in ids]
    EmojiSuggestion.query.filter(EmojiSuggestion.id.in_(theirs)).update(what, synchronize_session=False)
    for (key,) in db.session.query(EmojiPlot.key).filter(EmojiPlot.id.in_([i for i in ids if isinstance(i, int)]), EmojiPlot.emojis != '').all():
        db.session.execute(insert(EmojiPlotChoice).values(group_id=group.id, key=key, **what)
                           .on_conflict_do_update(index_elements=['group_id', 'key'], set_=what))
    db.session.commit()


def answer(group, user, data):
    """{ids: [puzzle], ok: bool} from the site or Discord: the yes or no, then what's left to check."""
    ids = data.get('ids')
    if isinstance(ids, list) and isinstance(data.get('ok'), bool):
        decide(group, user, [i for i in ids if isinstance(i, (int, str))][:50], data['ok'])
    return to_check(group)


# ─── A member's own ───────────────────────────────────────────────────────────

MOST_WAITING = 3                    # of one person's, in one club
SAYS = {None: 'Waiting for a yes', True: 'In the game', False: 'Left out'}


def yours(group, user):
    """The puzzles you wrote for this club: {puzzles: [{id, emojis, film, ok, says}], left: how many more can wait}, the newest first."""
    from app import EmojiSuggestion
    films = by_key(group)
    rows = [p for p in EmojiSuggestion.query.filter_by(group_id=group.id, user_id=user.id).order_by(EmojiSuggestion.id.desc()) if p.key in films]
    return {'puzzles': [_shown(p, films, ok=p.ok, says=SAYS[p.ok]) for p in rows[:SHOWN]],
            'left': max(0, MOST_WAITING - sum(p.ok is None for p in rows))}


def look_up(group, text):
    """The films this club plays with that a typed title ("Solaris", "Solaris (1972)") may mean, the likeliest first."""
    import quizzes
    from film_pool import same_title
    from poll_pictures import _title_year
    title, year = _title_year((text or '').strip())
    asked = same_title(title)
    near = [(same_title(f.title), f) for f in quizzes.subjects(group) if year in (None, f.year)] if asked else []
    return [f for t, f in sorted((x for x in near if asked in x[0]), key=lambda x: (x[0] != asked, not x[0].startswith(asked), -(x[1].votes or 0)))][:8]


def film_named(group, text):
    """(the one film a typed title names, None), or (None, what to type instead)."""
    from film_pool import same_title
    from poll_pictures import _title_year
    found = look_up(group, text)
    same = [f for f in found if same_title(f.title) == same_title(_title_year((text or '').strip())[0])]
    names = list(dict.fromkeys(f.label for f in same or found))[:4]
    if same and len(names) == 1:
        return same[0], None
    if not names:
        return None, "That isn't one of the films this club plays with. Check the spelling, or try another."
    return None, f"Which film? Type one of these as it's written here: {', '.join(names)}."


def suggest(group, user, f, text):
    """Your own puzzle of a film, for this club's organizers and admins to say yes or no to. What's in the way, or None.
    Until they have, another of the same film takes its place: as a new one, so nobody says yes to emojis they haven't seen."""
    from sqlalchemy.exc import IntegrityError
    from app import db, EmojiSuggestion
    emojis = clean(text) if isinstance(text, str) else None
    if not emojis:
        return 'Write it with 3 to 10 emojis.'
    films, mine = by_key(group), {'group_id': group.id, 'user_id': user.id}
    EmojiSuggestion.query.filter_by(**mine, key=_key(f), ok=None).delete(synchronize_session=False)
    db.session.add(EmojiSuggestion(**mine, key=_key(f), emojis=emojis))
    try:
        db.session.flush()                               # counted with it in: two at once can't both be the last
    except IntegrityError:                               # one of theirs is there still: it's had its yes or no
        db.session.rollback()
        return f"You've already suggested one for {f.title}. Try another film."
    if sum(key in films for (key,) in db.session.query(EmojiSuggestion.key).filter_by(**mine, ok=None)) > MOST_WAITING:
        db.session.rollback()
        return f'You have {MOST_WAITING} waiting for a yes. You can suggest another when an organizer or admin has looked at one.'
    db.session.commit()
    return None


# ─── Making them ──────────────────────────────────────────────────────────────

def _is_drawn(c):
    """A character that's (part of) an emoji: not a letter in a circle or a box, nor one that hides or turns the text around it."""
    n = ord(c)
    return (n > 0x2000 and (unicodedata.category(c)[0] == 'S' or 0x1F000 <= n <= 0x1FAFF or 0xFE00 <= n < 0xFE10 or n == 0x200D)
            and not 0x2460 <= n <= 0x24FF and not 0x1F100 <= n <= 0x1F1E5)


def clean(text):
    """Only the emojis of an answer (letters, digits and punctuation dropped
    so nothing can spell the title); None unless 3–10 are left."""
    left = re.sub(r'[\w\s.,;:!?\'"()\[\]{}\-–—*#/\\|<>+=~`@$%^&]', '', text or '')
    marks = [c for c in left if _is_drawn(c)]
    joined = ''.join(marks)
    singles = [c for c in marks if ord(c) not in range(0xFE00, 0xFE10) and ord(c) != 0x200D
               and not 0x1F3FB <= ord(c) <= 0x1F3FF]
    return joined[:80] if 3 <= len(singles) <= 10 else None


def _key(f):
    """What a film's puzzle is kept under. The film's own number: ours can be folded into another, and its id used again."""
    return f'tmdb:{f.tmdb_id}' if f.tmdb_id else f.key


def _keep(f, emojis):
    from sqlalchemy.dialects.sqlite import insert
    from app import db, EmojiPlot
    db.session.execute(insert(EmojiPlot).values(key=_key(f), emojis=emojis).on_conflict_do_nothing())
    db.session.commit()


def _tried():
    """The films (their keys) the AI made nothing usable of lately: they'd use up another day's few."""
    from app import BotSetting
    rows = BotSetting.query.filter(BotSetting.key.startswith('emoji_tried:'))
    return {r.key.partition(':')[2] for r in rows if float(r.value or 0) > time.time() - AGAIN}


def make(f):
    """A film's puzzle, made and kept. None when there's no plot to tell or the AI's answer won't do. Raises Unanswered."""
    from ai_shared import _ai, claim
    plot = film_plots.of(f)
    if not plot:
        if plot == '':
            _keep(f, '')
        return None
    try:
        raw = _ai().chat([{'role': 'system', 'content': SYSTEM},
                          {'role': 'user', 'content': f'Film: {f.title} ({f.year})\nPlot: {plot}'}], max_tokens=60, spare=True)
    except Exception as e:
        print(f'  emoji plot: the AI failed for {f.key}: {e}')
        raise Unanswered() from e
    emojis = clean(raw)
    if emojis:
        _keep(f, emojis)
    else:
        claim(f'emoji_tried:{f.key}', AGAIN)
    return emojis


def wanted(rng=random):
    """The films to make puzzles of next: those of the clubs that would use them. Not until TMDB has said what a film's
    IMDb id is."""
    import made_ahead
    import quizzes
    from app import Group
    clubs = [g for g in Group.query if quizzes.on(g, 'emoji') or g.trivia_enabled]
    puzzles, tried, known = kept(), _tried(), made_ahead.looked_up()
    return made_ahead.films_for(clubs, lambda f: kept_for(f, puzzles) is None and f.key not in tried
                                and (f.imdb_id or f.tmdb_id in known), rng)


def stock():
    """Make today's few. How many it made: none once they're made, or when OMDb or the AI doesn't answer."""
    from ai_shared import spend_today
    made, have = 0, sum(1 for emojis in kept().values() if emojis)
    for f in wanted():
        if not spend_today('emoji_stock', AT_FIRST if have + made < FEW else STEADY):
            break
        try:
            made += bool(make(f))
        except Unanswered:
            break
        time.sleep(PAUSE)
    return made
