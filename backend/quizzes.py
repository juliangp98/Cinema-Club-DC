"""Quiz games (R15), each its own switch in Club settings, all off to start
(Group.quizzes_json). One frame for all of them: a member starts a round, it
shows something, they answer, it pays kernels (within the game's daily cap)
and it's done — or, for a streak game, it goes on until a miss.

  higher_lower  a film and its year; the next film: before or after? Or what
                each made, or cost, how long it runs, its scores… (compare.py),
                a bit of everything, or one series. +1 for each right call, a
                miss ends the run
  who_said      a line from a film, and four of its characters: who says it?
                Or finish the line (quote_endings.py). +1 for a right answer
  still         a still from a film (stills.py), close up, then wider, then
                whole: 3 / 2 / 1 kernels by how much you needed to see
  reviews       three lines from its reviews (club members' diaries first,
                never named, then TMDB's: review_clues.py), one at a time: 3 / 2 / 1
  emoji         a film's plot told in emojis (the AI's, from OMDb's plot, a few
                made ahead each day and kept: emoji_plots.py): which film? +1

Rounds are private to the member playing (site or Discord). Films come from
the club's trivia source (film_pool: ours, TMDB's best known, or both).
"""
import json
import random
import re
import time
from collections import Counter
from datetime import datetime

import compare
import emoji_plots
import enrich
import film_pool
import poll_sheets
import share_lines
import quote_endings
import quote_facts
import review_clues
import sent_once
import stills
from once import once

# key: (label, what it is, kernels per right answer)
GAMES = {
    'higher_lower': ('Higher or lower', 'Two films: did the second come out before or after the first? '
                     'Or did it make more, cost more, run longer, win more Oscars? Keep the streak going.', 1),
    'who_said': ('Who said it', 'A line from a film and four of its characters: who says it? '
                 'Or finish the line: the end is missing.', 1),
    'still': ('Name the film', 'From a still, close up. Or from its cast, a blurred poster, or a corner of five stills. '
              'The less you see, the more it pays.', 3),
    'reviews': ('Guess from the reviews', 'A line from a review, and another if you need it. '
                'The fewer it takes, the more it pays.', 3),
    'emoji': ('Emoji plot', "A film's story told in emojis: which film is it?", 1),
}
STEP_PAY = {1: 3, 2: 2, 3: 1}       # still / reviews: kernels for a right answer at each reveal
FIVE_PAY = {1: 3, 2: 3, 3: 2, 4: 2, 5: 1}      # and where there are five of them: the cast, and five stills
BY_STEP = ('still', 'reviews')      # the games that pay by how much you needed to see
BY_MEMBERS = ('reviews', 'emoji')   # the games made of what members wrote too: `players` is who's asked, and never about their own
STILL_SECONDS = 8                   # no more films tried after this long: TMDB's pictures are having a bad day
DAILY_CAP = 5                       # kernels a day from each game
RECENT_ROUNDS = 30                  # a new round skips the films (and quotes) of your last this-many of that game


def today(group=None):
    """The club's day (its city's clock)."""
    import places
    return places.club_now(group).date()


def switches(group):
    """{game: on} for a club (all off until someone turns one on). In a lobby, the ones that don't need a club's own words."""
    if group.lobby:
        return {k: k not in BY_MEMBERS for k in GAMES}
    try:
        raw = json.loads(group.quizzes_json or '{}')
    except ValueError:
        raw = {}
    return {k: bool(raw.get(k)) for k in GAMES}


def set_switches(group, data):
    """Turn games on or off from {game: bool} (unknown games are ignored)."""
    now = switches(group)
    for k, v in (data or {}).items():
        if k in GAMES and isinstance(v, bool):
            now[k] = v
    group.quizzes_json = json.dumps(now)


def on(group, kind):
    return bool(group) and switches(group).get(kind, False)


# ─── Ways to play a game ──────────────────────────────────────────────────────

# A round's mode, by its name; any other is a decade ('1980').
WAYS = {'line': 'Finish the line', 'cast': 'The cast', 'poster': 'Blurred poster', 'stills': 'Five stills', 'mixed': 'A bit of everything', 'series': 'One series', **{k: way.label for k, way in compare.WAYS.items()}}
USUAL = {'higher_lower': 'Years', 'who_said': 'Who said it', 'still': 'Close-up'}


def mode_of(state):
    """How a round is played: one of modes(), '' for the usual way. (A run from before Dec 2026 kept its decade.)"""
    return state.get('mode') or str(state.get('decade') or '')


def mode_label(kind, mode):
    return WAYS.get(mode) or f'The {mode}s' if mode else USUAL[kind]


def said_mode(kind, state):
    """A round's mode inside a sentence, "the 1980s"; None for the usual way."""
    if mode_of(state) in compare.WAYS:
        return compare.WAYS[mode_of(state)].said
    label = mode_of(state) and mode_label(kind, mode_of(state))
    return label[0].lower() + label[1:] if label else None


def modes(group, kind):
    """[{value, label}]: the ways a club can play a game, the usual one first ('' is its value); none when there's only that."""
    others = (_hl_modes(group) if kind == 'higher_lower' else ['line'] if kind == 'who_said' and _lines(group)
              else stills.ways() if kind == 'still' else [])
    return [{'value': m, 'label': mode_label(kind, m)} for m in ('', *others)] if others else []


def earned_today(user_id, group_id, kind, day=None):
    """What a game's paid them today, or on `day`."""
    from app import db, Group, QuizRound
    day = day or today(db.session.get(Group, group_id))
    return once(('earned_today', user_id, group_id, day), lambda: dict(
        db.session.query(QuizRound.kind, db.func.sum(QuizRound.earned)).filter_by(user_id=user_id, group_id=group_id, day=day)
        .group_by(QuizRound.kind).all())).get(kind) or 0


def left_today(r):
    """What round `r`'s game can still pay. A round carried past midnight counts for the day it
    began, so it's that day's cap it's held to."""
    return max(0, DAILY_CAP - max(earned_today(r.user_id, r.group_id, r.kind, r.day), r.earned or 0))


def kernels_for(user_ids, group_id=None, since=None):
    """{uid: kernels from the quiz games and the puzzles} (one club's, or all; since a date)."""
    import puzzles
    from app import db, QuizRound
    if not user_ids:
        return {}
    solved = puzzles.kernels_for(user_ids, group_id, since)
    q = db.session.query(QuizRound.user_id, db.func.sum(QuizRound.earned)).filter(QuizRound.user_id.in_(list(user_ids)))
    if group_id:
        q = q.filter(QuizRound.group_id == group_id)
    if since:
        q = q.filter(QuizRound.day >= since.date())
    games = dict(q.group_by(QuizRound.user_id).all())
    return {uid: int(games.get(uid) or 0) + solved.get(uid, 0) for uid in {*games, *solved}}


def _fresh(items, avoid, key=lambda f: f.key):
    """The items you haven't had lately — or all of them, once you've had every one."""
    fresh = [x for x in items if key(x) not in avoid]
    return fresh or list(items)


def recent(user_id, group_id, kind):
    """The films (and who-said-it quotes) of your last RECENT_ROUNDS rounds of `kind`."""
    from app import QuizRound
    out = set()
    for (raw,) in (QuizRound.query.with_entities(QuizRound.state_json)
                   .filter_by(group_id=group_id, user_id=user_id, kind=kind)
                   .order_by(QuizRound.id.desc()).limit(RECENT_ROUNDS)):
        state = json.loads(raw or '{}')
        for f in [state.get('film'), *(state.get('chain') or [])[:1]]:
            if isinstance(f, dict) and f.get('key'):
                out.add(f['key'])
        if state.get('quote'):
            out.add(state['quote'])
    return out


def _films(group):
    source = group.trivia_source if group.trivia_source in film_pool.SOURCES else 'both'
    subjects, everyone = film_pool.films(source)
    return (subjects or film_pool.films('local')[0]), everyone


def subjects(group):
    """The films this club's games are about."""
    return _films(group)[0]


def _brief(f, year=True):
    """What a round shows of a film."""
    return {'key': f.key, 'title': f.title, 'year': f.year if year else None, 'poster_url': f.poster_url,
            'movie_id': f.movie_id}


# ─── Higher or lower ──────────────────────────────────────────────────────────

MODE_FILMS = 12                     # a decade, or another thing to go by, is a mode once there are this many films for it
YEARS = (1, 30)                     # how far apart two films in a row are, by year; by anything else, compare.py says
AHEAD = 10                          # films of a run made at once: an answer needn't go through the catalog again
IN_A_SERIES, SERIES_APART = 4, 1.15  # films a series needs for a run, and how far apart what they made has to be
FOR_A_MIX = 3                       # numbers we have to know of a film, its year aside, for a bit of everything


def _goes_by(mode):
    return 'gross' if mode == 'series' else mode if mode in compare.WAYS else 'year'


def _values(by, group=None):
    """f -> its year, or its number by one of compare.WAYS. None if we don't know."""
    return compare.WAYS[by].films(group) if by in compare.WAYS else lambda f: f.year


def _ways_for(group):
    """What this club's runs may go by, the year aside: what members did is only theirs."""
    return [k for k, way in compare.WAYS.items() if not way.members or getattr(group, 'id', None)]


def _hl_films(group, *modes):
    """The films a run draws from: any whose year (gross, running time…) we know, or one decade's ('1980'), or those in a
    series. None whose title another film shares: nobody could tell which it is. For more than one mode, a list for each."""
    subjects, everyone = _films(group)
    twice = film_pool.shared_titles(everyone)
    clear = [f for f in subjects if film_pool.same_title(f.title) not in twice]
    found = []
    for mode in modes or ('',):
        value, decade = _values(_goes_by(mode), group), mode.isdigit()
        films = [f for f in clear if value(f) is not None and (not decade or f.year // 10 * 10 == int(mode))]
        if mode == 'mixed':
            numbers = [_values(way, group) for way in _ways_for(group)]
            films = [f for f in films if sum(n(f) is not None for n in numbers) >= FOR_A_MIX]
        found.append([f for one in _series(films).values() for f in one] if mode == 'series' else films)
    return found if len(found) > 1 else found[0]


def _series(films):
    """{a series: its films}, of those with enough for a run."""
    of, out = compare._facts('series_id'), {}
    for f in films:
        if of.get(f.tmdb_id):
            out.setdefault(of[f.tmdb_id], []).append(f)
    return {k: v for k, v in out.items() if len(v) >= IN_A_SERIES}


def _hl_modes(group):
    """The other ways to play a run, each with enough films for one: by another number, a bit of everything, one series, a decade."""
    ways = _ways_for(group)
    dated, series, mixed, *by = _hl_films(group, '', 'series', 'mixed', *ways)
    enough = [k for k, films in zip(ways, by) if len(films) >= MODE_FILMS]
    decades = Counter(f.year // 10 * 10 for f in dated)
    return [*enough, *(['mixed'] if len(enough) > 1 and len(mixed) >= MODE_FILMS else []), *(['series'] if len(series) >= MODE_FILMS else []),
            *(str(d) for d in sorted(decades, reverse=True) if decades[d] >= MODE_FILMS)]


def _of(film):
    """What a run compares of a film in it."""
    return film.get('value', film['year'])


def _than(chain):
    """What the last film of a run is held against: the one before's, by the same thing."""
    return chain[-1].get('than', _of(chain[-2]))


def _asked_by(state, chain):
    return chain[-1].get('by') or _goes_by(mode_of(state))


def _far(by, a, b, mode):
    """compare.far, for years and a series too."""
    if mode == 'series':
        return True if max(a, b) >= SERIES_APART * min(a, b) else None
    if by != 'year':
        return compare.far(by, a, b)
    return None if abs(a - b) < YEARS[0] else abs(a - b) <= YEARS[1]


def _next_film(rng, films, current, seen, by='year', group=None, now=None, mode=''):
    """The one after `current` (`now`: its number, if it isn't the one it was asked by): never one it ties with, or one
    that's too close to call. If there's none near it, any."""
    value, now = _values(by, group), _of(current) if now is None else now
    left = [(f, _far(by, now, value(f), mode)) for f in films if f.key not in seen and value(f) is not None]
    near = [f for f, lies in left if lies] or [f for f, lies in left if lies is not None]
    return rng.choice(near) if near else None


def _hl_film(f, by, group=None):
    return _brief(f) if by == 'year' else {**_brief(f), 'value': _values(by, group)(f)}


def _further(group, rng, mode, films, chain, n):
    """The next `n` films of a run that has `chain` so far (fewer, when there are no more to ask about)."""
    seen, last, out, by_key = {c['key'] for c in chain}, chain[-1], [], {}
    ways = ['year', *_ways_for(group)] if mode == 'mixed' else [_goes_by(mode)]
    if mode == 'mixed':
        by_key = {f.key: f for f in films}
    while len(out) < n:
        for by in rng.sample(ways, len(ways)):
            if mode != 'mixed':
                f, more = _next_film(rng, films, last, seen, by, group, mode=mode), {}
            else:                                              # each question goes by something else, so it says what the one before's is
                now = _values(by, group)(by_key[last['key']]) if last['key'] in by_key and by != last.get('by') else None
                f = _next_film(rng, films, last, seen, by, group, now) if now is not None else None
                more = {'by': by, 'than': now}
            if f:
                last = {**_brief(f), **({} if by == 'year' and mode != 'mixed' else {'value': _values(by, group)(f)}), **more}
                break
        else:
            break
        seen.add(last['key'])
        out.append(last)
    return out


def hl_run(group, rng, mode='', avoid=frozenset(), n=AHEAD):
    """The first `n` films of a run, or None: there aren't two to compare."""
    films = _hl_films(group, mode)
    if mode == 'series':
        many = _series(films)
        fresh = [k for k in sorted(many) if not avoid & {f.key for f in many[k]}] or sorted(many)
        films = many[rng.choice(fresh)] if fresh else []
    if len(films) < 2:
        return None
    first = _hl_film(rng.choice(_fresh(films, avoid)), 'year' if mode == 'mixed' else _goes_by(mode), group)
    chain = [first, *_further(group, rng, mode, films, [first], n - 1)]
    return chain if len(chain) > 1 else None


def _hl_start(group, rng, avoid=frozenset(), mode=''):
    chain = hl_run(group, rng, mode, avoid)
    return chain and {'chain': chain[:2], 'ahead': chain[2:], **({'mode': mode} if mode else {})}


def _hl_right(chain, choice):
    """choice: 'before' (shorter, less) | 'after' (longer, more)."""
    return (choice == 'before') == (_of(chain[-1]) < _than(chain))


def _hl_answer(group, state, choice, rng):
    """Returns (right, done)."""
    if not _hl_right(state['chain'], choice):
        return False, True
    if not state.get('ahead'):                             # more of them: from the same series, if it's one
        mode, chain = mode_of(state), state['chain']
        films = _hl_films(group, mode)
        if mode == 'series':
            of = compare._facts('series_id')
            films = [f for one in _series(films).values() if any(f.key == chain[0]['key'] for f in one) for f in one] if of else []
        state['ahead'] = _further(group, rng, mode, films, chain, AHEAD)
    if not state['ahead']:
        return True, True                                  # out of films: a perfect run
    state['chain'].append(state['ahead'].pop(0))
    return True, False


def _hl_view(state, done):
    """What a run shows: the film before, with what it's asked by, and the next, whose own is hidden until it's over. By
    anything but the year, what to say about them is with them (`words`: compare.words)."""
    chain = state['chain']
    by, now, nxt = _asked_by(state, chain), chain[-2], chain[-1]
    hide = lambda f: {k: v for k, v in f.items() if k not in ('by', 'than')}
    if by == 'year':
        bare = lambda f: {k: v for k, v in hide(f).items() if k != 'value'}
        return {'by': by, 'current': bare(now), 'next': bare(nxt) if done else {**bare(nxt), 'year': None}, 'history': [hide(f) for f in chain[:-2]]}
    than, own = _than(chain), nxt['value']
    current = {**hide(now), 'value': than, 'says': compare.says(by, than)}
    following = {**hide(nxt), 'value': own if done else None, 'says': compare.says(by, own) if done else None}
    if done:
        current['size'], following['size'] = compare.size(by, than, own), compare.size(by, own, than)
    return {'by': by, 'current': current, 'next': following, 'history': [hide(f) for f in chain[:-2]],
            'words': compare.words(by, current, {**nxt, 'value': own if done else None}, done)}


# ─── Who said it ──────────────────────────────────────────────────────────────

TITLES = {'mr', 'mrs', 'ms', 'miss', 'dr', 'doctor', 'sir', 'don', 'captain', 'capt', 'colonel', 'col', 'lieutenant', 'lt',
          'major', 'general', 'gen', 'sergeant', 'sgt', 'gunnery', 'professor', 'prof', 'president', 'king', 'queen', 'prince',
          'princess', 'lord', 'lady', 'father', 'fr', 'sister', 'agent', 'detective', 'det', 'inspector', 'officer', 'judge',
          'uncle', 'aunt', 'jr', 'sr', 'voice', 'the', 'a', 'an', 'of', 'and'}


def _name(who):
    """The words of a character's name that say who they are: "Don Vito Corleone (voice)" is vito corleone."""
    ws = film_pool.words(re.sub(r'\(.*?\)', '', who or ''))
    return [w for w in ws if w not in TITLES] or [w for w in ws if w not in ('the', 'a', 'an')]


def _one_person(a, b):
    """'Rick' and 'Rick Blaine' may be the same character, and so may Dave and David Bowman;
    Vito and Michael Corleone aren't."""
    x, y = sorted((set(_name(a)), set(_name(b))), key=len)
    return x <= y or (bool(x & y) and all(any(w[:3] == v[:3] for v in y - x) for w in x - y))


def _speaker(characters, said_by):
    """Which of a film's characters our note on a quote means, by the film's own name for them (so the answer
    doesn't stand out): the one it matches best. None when it could be two of them, or names two people."""
    said_by = (said_by or '').split(',')[0]                     # "Daniel Plainview, last line"
    if re.search(r'[/&]|\band\b', said_by):
        return None
    who = _name(said_by)
    exact = [ch for ch in characters if _name(ch) == who]
    if exact:
        return exact[0] if len(exact) == 1 else None
    alike = {ch: len(set(_name(ch)) & set(who)) for ch in characters}
    alike = {ch: n for ch, n in alike.items() if n > 1 or (n and _one_person(ch, said_by))}
    best = [ch for ch, n in alike.items() if n == max(alike.values())]
    return best[0] if len(best) == 1 else None


def _quotes(group):
    from app import Quote
    return [q for q in Quote.seen_by(group.id) if q.movie and q.character and quote_facts.for_games(q)]


def _lines(group):
    """The quotes whose end can be left out (quote_endings.py)."""
    return [q for q in _quotes(group) if quote_endings.of(q)]


def _ws_start(group, rng, avoid=frozenset(), mode=''):
    quotes = _lines(group) if mode == 'line' else _quotes(group)
    quotes = [q for q in quotes if not {q.text, f'quote:{q.id}'} & avoid] or quotes      # had them all: a repeat
    if not quotes:
        return None
    _, everyone = _films(group)
    titles = quote_facts.by_title(everyone)
    if mode == 'line':
        q = rng.choice(quotes)
        before, end, wrong = quote_endings.of(q)
        f, options = quote_facts.film_of(q, titles), rng.sample([end, *wrong], 4)
        return {'mode': mode, 'quote': q.text, 'ref': f'quote:{q.id}', 'line': before, 'by': q.character, 'options': options,
                'film': _brief(f) if f else {'title': q.movie, 'year': None, 'poster_url': None}, 'answer': options.index(end)}
    for q in rng.sample(quotes, len(quotes)):
        f = quote_facts.film_of(q, titles)
        if not f:
            continue
        right = _speaker(f.characters, q.character)
        named = right and [' '.join(_name(n)) for n in (right, q.character)]
        if not right or film_pool.giveaway('', names=named)(q.text):                       # "My name is Inigo Montoya"
            continue
        others = []
        for ch in f.characters:
            if ch != right and not any(_one_person(ch, o) for o in [right, *others]):
                others.append(ch)
        if len(others) < 3:
            continue
        options = [right, *rng.sample(others[:8], 3)]
        rng.shuffle(options)
        return {'quote': q.text, 'ref': f'quote:{q.id}', 'film': _brief(f), 'tmdb_id': f.tmdb_id, 'options': options,
                'answer': options.index(right)}
    return None


def _ws_answer(group, state, choice, rng):
    return choice == state['answer'], True


def _players(state):
    """Who plays each of a round's characters, [{name, photo}], as film_facts.py has them now. All or none: None when
    there's one it doesn't know, and no photos when one of them has none."""
    from app import db, FilmFacts
    facts = db.session.get(FilmFacts, state['tmdb_id']) if state.get('tmdb_id') else None
    played = {}
    for _, name, photo, character in json.loads(facts.cast_json or '[]') if facts else []:
        played.setdefault((character or '').split(' / ')[0].strip(), (name, photo))
    found = [played.get(o) for o in state['options']]
    if not all(found):
        return None
    photos = all(photo for _, photo in found)
    return [{'name': name, 'photo': f'{enrich.TMDB_IMG_PROFILE}{photo}' if photos else None} for name, photo in found]


def _ws_view(state, done):
    line = mode_of(state) == 'line'
    out = {'film': state['film'], 'options': state['options'], **({'line': state['line']} if line else {'quote': state['quote']})}
    if done:
        out.update(answer=state['answer'], **({'quote': state['quote'], 'by': state['by']} if line else {'players': _players(state)}))
    return out


# ─── Name the film ────────────────────────────────────────────────────────────
# From a still, close up; or its cast, a blurred poster, or five stills, a mode each (the game's called 'still' in what's kept).

def _options(rng, f, everyone, fits=lambda o: True):
    others = film_pool.lookalikes(f, everyone, rng, ok=fits)
    if not others:
        return None
    options = [f.label, *[o.label for o in others]]
    rng.shuffle(options)
    return options


CAST = 5                            # of a film's cast, fifth billed first
# Each way to be asked: what's asked, and what the button for more of it says. '' is the usual, a still close up.
STILL_WAYS = {
    '': ('Which film is this still from?', 'Zoom out'),
    'cast': ("Which film are they all in?", 'One higher up the bill'),
    'poster': ('Which film is this the poster of?', 'Sharpen it'),
    'stills': ('Which film is this still from?', 'Another still'),
}


def steps(state):
    """How many times there's more to see in a round, and so how it pays."""
    return 5 if state.get('mode') in ('cast', 'stills') else 3


def worth(state, step=None):
    return (FIVE_PAY if steps(state) == 5 else STEP_PAY)[step or state['step']]


def _still_films(group, way):
    """The films this way can ask about."""
    have = stills.films(way)
    return [f for f in subjects(group) if f.tmdb_id in have]


def _still_start(group, rng, avoid=frozenset(), tries=4, mode=''):
    import secrets
    everyone = _films(group)[1]
    films = _fresh(_still_films(group, mode), avoid)
    until = time.monotonic() + STILL_SECONDS
    for f in rng.sample(films, min(tries, len(films))):
        if time.monotonic() > until:
            break
        about = {'tmdb_id': f.tmdb_id, 'token': secrets.token_hex(8), 'step': 1, 'film': _brief(f), **({'mode': mode} if mode else {})}
        fits = lambda o: True
        if mode == 'cast':
            about['faces'] = stills.cast(f.tmdb_id, CAST)
            fits = stills.without({x['name'] for x in about['faces']})            # nobody shown is in a wrong answer, however far down
        options = _options(rng, f, everyone, fits)
        if not options:
            continue
        if mode != 'cast':
            about['still'] = stills.pick(f.tmdb_id, rng, mode)
            if not about['still']:
                continue
        if mode == 'stills':
            about['stills'] = stills.five(f.tmdb_id, about['still'], rng)
        if mode in ('', 'stills'):
            about['focus'] = [rng.uniform(0.3, 0.7), rng.uniform(0.3, 0.7)]
        return {**about, 'options': options, 'answer': options.index(f.label)}
    return None


def _pick_answer(group, state, choice, rng):
    return choice == state['answer'], True


def _still_view(state, done, round_id=None):
    way, last = state.get('mode') or '', steps(state)
    step = last if done else state['step']
    ask, more = STILL_WAYS[way]
    out = {'step': step, 'steps': last, 'worth': worth(state, step), 'worth_next': worth(state, step + 1) if step < last else None, 'ask': ask, 'more': more,
           'options': state['options']}
    if way == 'cast':
        out['faces'] = state['faces'][:step]
    else:
        out['image'] = f"/api/quizzes/still/{round_id}/{state['token']}-{step}.jpg"
    if done:
        out.update(answer=state['answer'], film=state['film'])
    return out


def still_image(r, token_step):
    """The picture for a round at a step: the still cropped around its focus, the poster blurred on this server, or that
    one of the five. What's still to come never reaches the browser before it's asked for. JPEG bytes, or None for a wrong token."""
    state = json.loads(r.state_json)
    token, _, step = token_step.rpartition('-')
    if token != state.get('token') or not step.isdigit() or not 1 <= int(step) <= steps(state):
        return None
    step = int(step)
    if r.status != 'done' and step > state['step']:            # no peeking ahead
        return None
    return crop_still(state, step)


crop_still = stills.crop            # what challenges call


def _not_this(r, state):
    """Whether its player can say "Not this one" of a finished round's still: {out: they or someone has}, or None."""
    from app import db, require_role, User
    if 'still' not in state or state.get('mode') == 'stills' or require_role(db.session.get(User, r.user_id), r.group_id, 'organizer')[1]:
        return None
    return {'out': stills.is_out(state)}


def not_this(group, user, round_id, out=True):
    """An organizer or admin, once a round's over: its still gives the film away, so it's never asked about again
    (`out` False: after all, it may be). Returns (round, error)."""
    from app import require_role
    r = yours(group, user, round_id)
    if not r or r.kind != 'still' or r.status != 'done':
        return None, "That round isn't yours."
    if require_role(user, group.id, 'organizer')[1]:
        return None, 'Only organizers and admins can do that.'
    state = json.loads(r.state_json)
    if 'still' not in state or state.get('mode') == 'stills':
        return None, 'That one can’t be left out.'
    stills.say(user, state, out)
    return r, None


# ─── Guess from the reviews ───────────────────────────────────────────────────

def _reviews_start(group, rng, avoid=frozenset(), players=()):
    """Three lines from one film's reviews (review_clues.py). The films this club's members wrote about come first, each
    once in a while; `players`' own words aren't a clue to them."""
    subjects, everyone = _films(group)
    ours, kept = review_clues.diaries(group, but=players), review_clues.counts()
    enough = lambda f: kept.get(f.tmdb_id, 0) + review_clues.EACH * len(ours.get(f.tmdb_id, ())) >= review_clues.NEEDED
    first = [f for f in everyone if f.tmdb_id in ours and f.key not in avoid and enough(f)]
    rest = _fresh([f for f in subjects if f.tmdb_id not in ours and enough(f)], avoid)
    for f in [*rng.sample(first, len(first)), *rng.sample(rest, len(rest))]:
        found = review_clues.three(f, ours.get(f.tmdb_id, ()), rng)
        options = found and _options(rng, f, everyone)
        if options:
            return {'clues': found, 'step': 1, 'film': _brief(f), 'options': options, 'answer': options.index(f.label)}
    return None


def _reviews_view(state, done, round_id=None):
    step = 3 if done else state['step']
    out = {'clues': state['clues'][:step], 'step': step, 'steps': 3, 'worth': STEP_PAY[step], 'worth_next': STEP_PAY.get(step + 1), 'ask': 'Which film?', 'more': 'Another line',
           'options': state['options']}
    if done:
        out.update(answer=state['answer'], film=state['film'])
    return out


# ─── Emoji plot ───────────────────────────────────────────────────────────────

def _emoji_start(group, rng, avoid=frozenset(), players=None):
    """One of the puzzles made ahead (emoji_plots.stock) that this club may use, or a member's own. `players`: emoji_plots.for_club's."""
    films, everyone = _films(group)
    puzzles = emoji_plots.for_club(group, players)
    have = {f.key: emoji_plots.kept_for(f, puzzles) for f in films}
    films = _fresh([f for f in films if have[f.key]], avoid)
    for f in rng.sample(films, len(films)):
        options = _options(rng, f, everyone)
        if options:
            return {'emojis': have[f.key], 'film': _brief(f), 'options': options, 'answer': options.index(f.label)}
    return None


def _emoji_view(state, done):
    out = {'emojis': state['emojis'], 'options': state['options']}
    if done:
        out.update(answer=state['answer'], film=state['film'])
    return out


RULES = {
    'higher_lower': (_hl_start, _hl_answer, _hl_view),
    'who_said': (_ws_start, _ws_answer, _ws_view),
    'still': (_still_start, _pick_answer, _still_view),
    'reviews': (_reviews_start, _pick_answer, _reviews_view),
    'emoji': (_emoji_start, _pick_answer, _emoji_view),
}


# ─── Playing ──────────────────────────────────────────────────────────────────

STALE = "That one's already answered."          # an answer to a question you've moved on from (routes send it as a 409)


def turn(state):
    """Which question a round is on: it changes with every answer and every "show more".
    An answer that names another turn (a double tap, an old screen) is refused."""
    return str(len(state.get('chain', [])) or state.get('step', 1))


def refuse(kind, choice, options=()):
    """Why `choice` isn't an answer to the question (so nothing's lost by it), or None. Challenges ask too."""
    if kind == 'higher_lower':
        return None if choice in ('before', 'after') else 'Before or after?'
    fits = isinstance(choice, int) and not isinstance(choice, bool) and 0 <= choice < len(options)
    return None if fits else 'Pick one of the answers.'


def as_dict(r):
    """A round as its player sees it — answers only once it's over."""
    label, _, each = GAMES[r.kind]
    state = json.loads(r.state_json)
    done = r.status == 'done'
    view = _view(r.kind, state, done, r.id)
    return {'id': r.id, 'turn': turn(state), 'kind': r.kind, 'label': label, 'done': done, 'score': r.score,
            'earned': r.earned, 'each': each, 'by_step': r.kind in BY_STEP, 'left_today': left_today(r),
            'last': state.get('last'), 'picked': state.get('picked') if done else None,
            'mode': mode_of(state), 'mode_label': said_mode(r.kind, state), **view, 'sheet': poll_sheets.of_round(r, view),
            **({'send': _to_send(r, state)} if done else {}),
            **({'not_this': _not_this(r, state)} if r.kind == 'still' and done else {})}


def _to_send(r, state):
    return share_lines.quiz(r.kind, GAMES[r.kind][0], state, r.score, said_mode(r.kind, state), steps(state) if r.kind in BY_STEP else 1)


def yours(group, user, round_id):
    """A round of `user`'s in this club, or None."""
    from app import db, QuizRound
    r = db.session.get(QuizRound, round_id)
    return r if r and group and r.group_id == group.id and r.user_id == user.id else None


def _best_before(r):
    """Their best at this game before this round. None: it was the first."""
    from app import QuizRound
    return max((x.score for x in QuizRound.query.filter_by(group_id=r.group_id, user_id=r.user_id, kind=r.kind, status='done')
                if x.id < r.id), default=None)


def result(r):
    """A round as its player sees it, and once it's over their best before it, and whether this is the new one."""
    before = _best_before(r)
    return {**as_dict(r), 'best': before, 'new_best': bool(r.status == 'done' and before is not None and r.score > before)}


def score_card(r):
    """How a finished round went, for everyone: never the question, the film or the answer."""
    from app import User, db
    state = json.loads(r.state_json)
    return {'kind': r.kind, 'label': GAMES[r.kind][0], 'name': db.session.get(User, r.user_id).name, 'score': r.score,
            'new_best': result(r)['new_best'], 'run': r.kind == 'higher_lower',
            'mode_label': said_mode(r.kind, state),
            'clues': state['step'] if r.kind in BY_STEP else None, 'marks': _to_send(r, state)['marks']}


def _view(kind, state, done, round_id):
    view = RULES[kind][2]
    return view(state, done, round_id) if kind in BY_STEP else view(state, done)


def _check(group, user, kind):
    from app import only_looks_on
    if kind not in GAMES:
        return "There's no such game."
    if not on(group, kind):
        return f'{GAMES[kind][0]} is off in this club.'
    return only_looks_on(user, group.id)


def nothing_yet(group, kind, user=None):
    """Why a game that's on has nothing to play with (for `user`, or for anyone), for its card to say; None if it has."""
    if kind == 'emoji':
        return emoji_plots.nothing_yet(group, user and {user.id})
    return review_clues.nothing_yet(group) if kind == 'reviews' else None


def leave(r):
    """They'd rather have another: a run that's got somewhere ends there, and anything else never was."""
    r.status, r.finished_at = 'done' if r.kind == 'higher_lower' and r.score else 'left', datetime.utcnow()


def start(group, user, kind, source='site', rng=None, mode='', new=False):
    """Your round of `kind`: the one you're in the middle of (unless you want a `new` one), or a new one
    (`mode`: one of its modes(), the usual way if it isn't). Returns (round, error)."""
    from app import db, QuizRound
    err = _check(group, user, kind)
    if err:
        return None, err
    was = QuizRound.query.filter_by(group_id=group.id, user_id=user.id, kind=kind, status='open').first()
    if was and not new:
        return was, None
    rng = rng or random.Random()
    avoid = recent(user.id, group.id, kind)
    how = {'mode': mode} if mode and mode in {m['value'] for m in modes(group, kind)} else {'players': {user.id}} if kind in BY_MEMBERS else {}
    state = (RULES[kind][0](group, rng, avoid=avoid, **how)
             or (avoid and RULES[kind][0](group, rng, **how)))          # a repeat beats nothing
    if not state:
        return None, nothing_yet(group, kind, user) or "There's nothing to play with yet. Try again later."
    sent_once.one_at_a_time()
    r = QuizRound.query.filter_by(group_id=group.id, user_id=user.id, kind=kind, status='open').first()
    if r and (not was or r.id != was.id):                      # pressed twice, and the other one was first
        db.session.commit()
        return r, None
    if r:
        leave(r)
    r = QuizRound(group_id=group.id, user_id=user.id, kind=kind, day=today(group), state_json=json.dumps(state), source=source)
    db.session.add(r)
    db.session.commit()
    return r, None


def answer(group, user, round_id, choice, rng=None, on_turn=None):
    """Answer your open round (`on_turn`: the turn you were looking at). Returns (round, error); the round says whether
    it was right ('last'), what it paid, and whether it's over."""
    from app import db, QuizRound
    r = db.session.get(QuizRound, round_id) if isinstance(round_id, int) else None
    if not r or r.group_id != getattr(group, 'id', None) or r.user_id != user.id:
        return None, "That round isn't yours."
    err = _check(group, user, r.kind)
    if err:
        return None, err
    if r.status != 'open':
        return None, "That round is over. Start another."
    state = json.loads(r.state_json)
    if on_turn is not None and str(on_turn) != turn(state):
        return None, STALE
    if choice == 'more':                                       # still / reviews: show more instead of answering
        if r.kind not in BY_STEP or state['step'] >= steps(state):
            return None, "That's everything there is to see."
        state['step'] += 1
        r.state_json = json.dumps(state)
        db.session.commit()
        return r, None
    err = refuse(r.kind, choice, state.get('options', ()))
    if err:
        return None, err
    right, done = RULES[r.kind][1](group, state, choice, rng or random.Random())
    pay = 0
    if right:
        r.score += 1
        pay = min(worth(state) if r.kind in BY_STEP else GAMES[r.kind][2], left_today(r))
        r.earned += pay
    state['last'], state['picked'] = {'right': right, 'paid': pay}, choice
    r.state_json = json.dumps(state)
    if done:
        r.status, r.finished_at = 'done', datetime.utcnow()
    db.session.commit()
    return r, None


def summary(group, user):
    """Play's "More games": each game the club has on, what you've earned from
    it today, and the round you're in the middle of."""
    from app import QuizRound
    out = []
    for kind, (label, blurb, each) in GAMES.items():
        if not on(group, kind):
            continue
        r = QuizRound.query.filter_by(group_id=group.id, user_id=user.id, kind=kind, status='open').first()
        best = max((x.score for x in QuizRound.query.filter_by(group_id=group.id, user_id=user.id, kind=kind)), default=0)
        out.append({'kind': kind, 'label': label, 'blurb': blurb, 'each': each, 'cap': DAILY_CAP,
                    'by_step': kind in BY_STEP, 'modes': modes(group, kind) if kind in ('who_said', 'still') else [],
                    'nothing': None if r else nothing_yet(group, kind, user),
                    **({'suggest': _check(group, user, kind) is None} if kind == 'emoji' else {}),      # may you write one for it
                    'earned_today': earned_today(user.id, group.id, kind), 'best': best,
                    'round': as_dict(r) if r else None})
    return out
