"""The Emoji plot game's puzzles (quizzes.py plays them): made ahead of time, kept, and whose turn they are.

A film's plot comes from OMDb, never TMDB: none of TMDB's text goes to the AI from here. OMDb has it under the film's
IMDb id, which TMDB gives us (our own films' Movie.imdb_id, the pool's FilmFacts.imdb_id). A puzzle is made once and
kept, and so is that a film has no story to tell.

stock() makes a few a day in the background (made_ahead.py), so nobody waits for one and the game goes on when OMDb or
the AI doesn't answer. Both have a daily limit, for all the server processes together: the scraper needs OMDb for new
films, and everything else the AI does is on the same Groq account.

The puzzles are every club's. Which of them one club may use is for_club(): a club with "Puzzles need approval" on uses
only those its own organizers and admins said yes to.
"""
import random
import re
import time

import enrich

A_DAY = 60                          # plots asked of OMDb
FEW, AT_FIRST, STEADY = 60, 20, 5   # films tried a day: AT_FIRST until there are this FEW puzzles, then STEADY
AGAIN = 30 * 86400                  # seconds before a film the AI made nothing usable of is tried again
PAUSE = 8                           # seconds between them (Groq counts by the minute too)
ENOUGH, SENT = 100, 700             # characters: less is no story to tell, and the AI gets no more than this
SYSTEM = ("You turn film plots into emoji puzzles. Reply with 4 to 7 emojis and nothing else: no words, "
          "letters, numbers or flags that spell out the title. Hint at the story (its people, places and "
          "what happens), not the title itself.")


class Unanswered(Exception):
    """OMDb or the AI didn't answer, or today's plots are used up: another film would do no better now."""


# ─── The ones there are ───────────────────────────────────────────────────────

def kept():
    """{film_pool's key: its puzzle} for every film asked about; '': it has no story to tell."""
    from app import db, EmojiPlot
    return dict(db.session.query(EmojiPlot.key, EmojiPlot.emojis).all())


def kept_for(f, puzzles):
    """A film's puzzle among `puzzles`, '' if it has no story, None if it hasn't been asked about. A film of ours may
    have been the pool's then."""
    return puzzles.get(f.key, puzzles.get(f'tmdb:{f.tmdb_id}'))


def for_club(group):
    """{film_pool's key: its puzzle} for every puzzle this club may use, in the game or anywhere else (kept_for finds a
    film's). None it turned down; and with "Puzzles need approval" on, only those an organizer or admin said yes to."""
    said = _said(group)
    return {key: emojis for key, emojis in kept().items() if emojis and said.get(key, not group.emoji_approval)}


def _said(group):
    """{key: yes or no} for the puzzles this club has said something of."""
    from app import db, EmojiPlotChoice
    return dict(db.session.query(EmojiPlotChoice.key, EmojiPlotChoice.ok).filter_by(group_id=group.id).all())


def nothing_yet(group):
    """Why this club has no puzzle to play, or None if it has one."""
    from app import db, Movie
    ours = {k for i, tid in db.session.query(Movie.id, Movie.tmdb_id).filter(Movie.tmdb_id.isnot(None)) for k in (f'film:{i}', f'tmdb:{tid}')}
    here = {'local': lambda k: k in ours, 'tmdb': lambda k: k not in ours}.get(group.trivia_source, lambda k: True)
    if any(here(k) for k in for_club(group)):
        return None
    said = _said(group)
    if group.emoji_approval and any(here(k) for k, emojis in kept().items() if emojis and k not in said):
        return 'No puzzles are approved yet. An organizer or admin can do that in Club settings.'
    return 'No puzzles yet. A few are made every day, so try again tomorrow.'


# ─── A club's yes or no ───────────────────────────────────────────────────────

SHOWN = 6                           # puzzles to look at together


def to_check(group):
    """What an organizer or admin sees: {on, waiting: [puzzle], more, left_out: [puzzle]}, of the films this club plays
    with. A puzzle: {id, emojis, film: {title, year, poster_url}}. Those waiting oldest first, those left out newest first."""
    import quizzes
    from app import EmojiPlot
    said = _said(group)
    films = {k: f for f in quizzes.subjects(group) for k in (f'tmdb:{f.tmdb_id}', f.key)}
    rows = [p for p in EmojiPlot.query.filter(EmojiPlot.emojis != '').order_by(EmojiPlot.id) if p.key in films]
    show = lambda p: {'id': p.id, 'emojis': p.emojis,
                      'film': {'title': films[p.key].title, 'year': films[p.key].year, 'poster_url': films[p.key].poster_url}}
    waiting = [p for p in rows if p.key not in said] if group.emoji_approval else []
    return {'on': bool(group.emoji_approval), 'waiting': [show(p) for p in waiting[:SHOWN]], 'more': max(0, len(waiting) - SHOWN),
            'left_out': [show(p) for p in reversed(rows) if said.get(p.key) is False][:SHOWN]}


def decide(group, user, plot_ids, ok):
    """An organizer's or admin's yes or no to some puzzles, for this club alone. A later one changes it."""
    from sqlalchemy.dialects.sqlite import insert
    from app import db, EmojiPlot, EmojiPlotChoice, _utcnow_naive
    what = {'ok': bool(ok), 'decided_by': user.id, 'decided_at': _utcnow_naive()}
    for (key,) in db.session.query(EmojiPlot.key).filter(EmojiPlot.id.in_(plot_ids), EmojiPlot.emojis != '').all():
        db.session.execute(insert(EmojiPlotChoice).values(group_id=group.id, key=key, **what)
                           .on_conflict_do_update(index_elements=['group_id', 'key'], set_=what))
    db.session.commit()


def answer(group, user, data):
    """{ids: [puzzle], ok: bool} from the site or Discord: the yes or no, then what's left to check."""
    ids = data.get('ids')
    if isinstance(ids, list) and isinstance(data.get('ok'), bool):
        decide(group, user, [i for i in ids if isinstance(i, int)][:50], data['ok'])
    return to_check(group)


# ─── Making them ──────────────────────────────────────────────────────────────

def clean(text):
    """Only the emojis of an answer (letters, digits and punctuation dropped
    so nothing can spell the title); None unless 3–10 are left."""
    left = re.sub(r'[\w\s.,;:!?\'"()\[\]{}\-–—*#/\\|<>+=~`@$%^&]', '', text or '')
    marks = [c for c in left if ord(c) > 0x2000]
    joined = ''.join(marks)
    singles = [c for c in marks if ord(c) not in range(0xFE00, 0xFE10) and ord(c) != 0x200D
               and not 0x1F3FB <= ord(c) <= 0x1F3FF]
    return joined[:80] if 3 <= len(singles) <= 10 else None


def _keep(f, emojis):
    from sqlalchemy.dialects.sqlite import insert
    from app import db, EmojiPlot
    key = f'tmdb:{f.tmdb_id}' if f.tmdb_id else f.key        # the film's own: ours can be folded into another, and its id used again
    db.session.execute(insert(EmojiPlot).values(key=key, emojis=emojis).on_conflict_do_nothing())
    db.session.commit()


def _plot(f):
    """How OMDb's plot of a film begins, or None if it has none long enough, which is kept. Raises Unanswered."""
    from ai_shared import spend_today
    from app import db, FilmFacts
    facts = db.session.get(FilmFacts, f.tmdb_id) if f.tmdb_id else None
    imdb_id, sure = f.imdb_id or (facts and facts.imdb_id), bool(facts and facts.tries)
    db.session.commit()                                      # nothing's held open while they're asked
    if not enrich.omdb_ready() or not spend_today('omdb_plots', A_DAY):
        raise Unanswered()
    text = enrich.omdb_plot(f.title, f.year, imdb_id)
    if text is enrich.OMDB_FAILED:
        raise Unanswered()
    if len(text or '') >= ENOUGH:
        return text[:SENT]
    if imdb_id or sure:                                      # (else its id is still to come, and may find it)
        _keep(f, '')
    return None


def _tried():
    """The films (their keys) the AI made nothing usable of lately: they'd use up another day's few."""
    from app import BotSetting
    rows = BotSetting.query.filter(BotSetting.key.startswith('emoji_tried:'))
    return {r.key.partition(':')[2] for r in rows if float(r.value or 0) > time.time() - AGAIN}


def make(f):
    """A film's puzzle, made and kept. None when there's no plot to tell or the AI's answer won't do. Raises Unanswered."""
    from ai_shared import _ai, claim
    plot = _plot(f)
    if not plot:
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
    """The films to make puzzles of next: those the clubs that would use them play with (each source in its turn), the
    ones people may know first. Not until TMDB has said what their IMDb id is."""
    import film_pool
    import quizzes
    from app import db, FilmFacts, Group
    clubs = [g for g in Group.query if quizzes.on(g, 'emoji') or g.trivia_enabled]
    if not clubs:
        return []
    puzzles, tried, looked_up = kept(), _tried(), {tid for (tid,) in db.session.query(FilmFacts.tmdb_id).filter(FilmFacts.tries > 0)}
    turns = []
    for source in sorted({g.trivia_source or 'both' for g in clubs}):
        films = [f for f in film_pool.films(source)[0] if kept_for(f, puzzles) is None and f.key not in tried
                 and (f.imdb_id or f.tmdb_id in looked_up)]
        rng.shuffle(films)
        turns.append(sorted(films, key=lambda f: f.votes < film_pool.KNOWN))
    out = {}
    for n in range(max(map(len, turns))):
        out.update((films[n].key, films[n]) for films in turns if n < len(films))
    return list(out.values())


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
