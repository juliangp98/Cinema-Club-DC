"""Quiz games (R15), each its own switch in Club settings, all off to start
(Group.quizzes_json). One frame for all of them: a member starts a round, it
shows something, they answer, it pays kernels (within the game's daily cap)
and it's done — or, for a streak game, it goes on until a miss.

  higher_lower  a film and its year; the next film: before or after?
                +1 for each right call, a miss ends the run
  who_said      a line from a film, and four of its characters: who says it?
                +1 for a right answer
  still         a still from a film, close up, then wider, then whole:
                3 / 2 / 1 kernels by how much you needed to see
  reviews       a line from three reviews (club members' diaries first —
                never named — then TMDB's), revealed one at a time: 3 / 2 / 1
  emoji         a film's plot told in emojis (the AI's, from OMDb's plot, made
                once per film and kept: emoji_plots.py): which film? +1

Rounds are private to the member playing (site or Discord). Films come from
the club's trivia source (film_pool: ours, TMDB's best known, or both).
"""
import json
import random
import re
import time
from datetime import datetime

import emoji_plots
import film_pool
import quote_facts
from once import once

# key: (emoji, label, what it is, kernels per right answer)
GAMES = {
    'higher_lower': ('↕️', 'Higher or lower', 'A film and its year: did the next one come out before or after? '
                     'Keep the streak going.', 1),
    'who_said': ('🗣️', 'Who said it', 'A line from a film and four of its characters: who says it?', 1),
    'still': ('🖼️', 'Guess the still', 'A still from a film, close up. Zoom out if you need to. '
              'The less you see, the more it pays.', 3),
    'reviews': ('📝', 'Guess from the reviews', 'A line from a review, and another if you need it. '
                'The fewer it takes, the more it pays.', 3),
    'emoji': ('🎭', 'Emoji plot', "A film's story told in emojis: which film is it?", 1),
}
STEP_PAY = {1: 3, 2: 2, 3: 1}       # still / reviews: kernels for a right answer at each reveal
BY_STEP = ('still', 'reviews')      # the games that pay by how much you needed to see
STILL_ZOOM = {1: 4, 2: 2, 3: 1}     # how close the still is at each step
DAILY_CAP = 5                       # kernels a day from each game
SPREAD = 30                         # higher or lower: the next film is within this many years
RECENT_ROUNDS = 30                  # a new round skips the films (and quotes) of your last this-many of that game


def today(group=None):
    """The club's day (its city's clock)."""
    import places
    return places.club_now(group).date()


def switches(group):
    """{game: on} for a club (all off until someone turns one on)."""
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


def earned_today(user_id, group_id, kind):
    from app import db, Group, QuizRound
    day = today(db.session.get(Group, group_id))
    return once(('earned_today', user_id, group_id, day), lambda: dict(
        db.session.query(QuizRound.kind, db.func.sum(QuizRound.earned)).filter_by(user_id=user_id, group_id=group_id, day=day)
        .group_by(QuizRound.kind).all())).get(kind) or 0


def left_today(r):
    """What round `r`'s game can still pay today. A round carried past midnight
    counts for the day it began, so its own kernels are held to the cap too."""
    return max(0, DAILY_CAP - max(earned_today(r.user_id, r.group_id, r.kind), r.earned or 0))


def kernels_for(user_ids, group_id=None, since=None):
    """{uid: kernels from the quiz games} (one club's, or all; since a date)."""
    from app import db, QuizRound
    if not user_ids:
        return {}
    q = db.session.query(QuizRound.user_id, db.func.sum(QuizRound.earned)).filter(QuizRound.user_id.in_(list(user_ids)))
    if group_id:
        q = q.filter(QuizRound.group_id == group_id)
    if since:
        q = q.filter(QuizRound.day >= since.date())
    return {uid: int(n or 0) for uid, n in q.group_by(QuizRound.user_id)}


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


def _brief(f, year=True):
    """What a round shows of a film."""
    return {'key': f.key, 'title': f.title, 'year': f.year if year else None, 'poster_url': f.poster_url,
            'movie_id': f.movie_id}


# ─── Higher or lower ──────────────────────────────────────────────────────────

DECADE_FILMS = 12                   # a decade is a mode once the pool has this many films from it


def _hl_films(group, decade=None):
    """The films a run draws from: any with a year, or (Phase 3) one decade's. None whose title another
    film shares: the next one is shown without its year, so nobody could tell which it is."""
    subjects, everyone = _films(group)
    twice = film_pool.shared_titles(everyone)
    return [f for f in subjects if f.year and (not decade or f.year // 10 * 10 == decade)
            and film_pool.same_title(f.title) not in twice]


def decades(group):
    """[{value, label}]: Higher or lower's modes, classic first, then each
    decade with enough films to make a run."""
    counts = {}
    for f in _hl_films(group):
        counts[f.year // 10 * 10] = counts.get(f.year // 10 * 10, 0) + 1
    return [{'value': None, 'label': 'Classic'}] + [{'value': d, 'label': f'{d}s'}
                                                    for d in sorted(counts) if counts[d] >= DECADE_FILMS]


def _next_film(rng, films, current, seen):
    near = [f for f in films if f.year and f.year != current['year'] and f.key not in seen
            and abs(f.year - current['year']) <= SPREAD]
    return rng.choice(near) if near else None


def _hl_start(group, rng, avoid=frozenset(), decade=None):
    films = _hl_films(group, decade)
    if len(films) < 2:
        return None
    first = rng.choice(_fresh(films, avoid))
    nxt = _next_film(rng, films, {'year': first.year}, {first.key})
    return nxt and {'chain': [_brief(first), _brief(nxt)], **({'decade': decade} if decade else {})}


def _hl_answer(group, state, choice, rng):
    """choice: 'before' | 'after'. Returns (right, done)."""
    cur, nxt = state['chain'][-2], state['chain'][-1]
    right = (choice == 'before') == (nxt['year'] < cur['year'])
    if not right:
        return False, True
    films = _hl_films(group, state.get('decade'))
    new = _next_film(rng, films, nxt, {c['key'] for c in state['chain']})
    if not new:
        return True, True                                  # out of films: a perfect run
    state['chain'].append(_brief(new))
    return True, False


def _hl_view(state, done):
    chain = state['chain']
    shown = [*chain[:-1], {**chain[-1], 'year': chain[-1]['year'] if done else None}]
    return {'current': shown[-2], 'next': shown[-1], 'history': shown[:-2],
            'decade': f"{state['decade']}s" if state.get('decade') else None, 'decade_from': state.get('decade')}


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


def _ws_start(group, rng, avoid=frozenset()):
    from app import Quote
    quotes = [q for q in Quote.seen_by(group.id) if q.movie and q.character and quote_facts.for_games(q)]
    quotes = [q for q in quotes if not {q.text, f'quote:{q.id}'} & avoid] or quotes      # had them all: a repeat
    if not quotes:
        return None
    _, everyone = _films(group)
    titles = quote_facts.by_title(everyone)
    for q in rng.sample(quotes, len(quotes)):
        film = quote_facts.film_of(q, titles)
        if not film:
            continue
        f = film_pool.ensure_details(film)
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
        return {'quote': q.text, 'ref': f'quote:{q.id}', 'film': _brief(f), 'options': options,
                'answer': options.index(right)}
    return None


def _ws_answer(group, state, choice, rng):
    return choice == state['answer'], True


def _ws_view(state, done):
    out = {'quote': state['quote'], 'film': state['film'], 'options': state['options']}
    if done:
        out['answer'] = state['answer']
    return out


# ─── Guess the still ──────────────────────────────────────────────────────────

def _backdrops(tmdb_id):
    """TMDB's stills for a film (no text on them first), best voted first."""
    import enrich
    try:
        r = enrich._http.get(f'{enrich.TMDB_BASE}/movie/{tmdb_id}/images', headers=enrich._tmdb_headers(), timeout=10,
                             params={'include_image_language': 'null'})
        r.raise_for_status()
        rows = r.json().get('backdrops') or []
    except Exception as e:
        print(f'  still: TMDB images for {tmdb_id} failed: {e}')
        return []
    return [b['file_path'] for b in sorted(rows, key=lambda b: -(b.get('vote_count') or 0)) if b.get('file_path')]


def _options(rng, f, everyone):
    others = film_pool.lookalikes(f, everyone, rng)
    if not others:
        return None
    options = [f.label, *[o.label for o in others]]
    rng.shuffle(options)
    return options


def _still_start(group, rng, avoid=frozenset(), tries=4):
    import secrets
    subjects, everyone = _films(group)
    films = _fresh([f for f in subjects if f.tmdb_id], avoid)
    until = time.monotonic() + STILL_SECONDS
    for f in rng.sample(films, min(tries, len(films))):
        if time.monotonic() > until:
            break
        stills = _backdrops(f.tmdb_id)[:5]
        options = stills and _options(rng, f, everyone)
        if not options:
            continue
        rng.shuffle(stills)
        good = next((p for p in stills[:STILL_TRIES] if _picture(p)), None)
        if good:
            return {'path': good, 'spare': [p for p in stills if p != good],
                    'focus': [rng.uniform(0.3, 0.7), rng.uniform(0.3, 0.7)],
                    'token': secrets.token_hex(8), 'step': 1, 'film': _brief(f), 'options': options,
                    'answer': options.index(f.label)}
    return None


def _pick_answer(group, state, choice, rng):
    return choice == state['answer'], True


def _still_view(state, done, round_id=None):
    step = 3 if done else state['step']
    out = {'image': f"/api/quizzes/still/{round_id}/{state['token']}-{step}.jpg", 'step': step, 'steps': 3,
           'worth': STEP_PAY[step], 'options': state['options']}
    if done:
        out.update(answer=state['answer'], film=state['film'])
    return out


def still_image(r, token_step):
    """The still for a round at a step, cropped around its focus — the whole
    picture never reaches the browser before the round is over. JPEG bytes,
    or None for a wrong token."""
    state = json.loads(r.state_json)
    token, _, step = token_step.rpartition('-')
    if token != state.get('token') or step not in ('1', '2', '3'):
        return None
    step = int(step)
    if r.status != 'done' and step > state['step']:            # no peeking ahead
        return None
    return crop_still(state, step)


STILL_TRIES = 2                     # stills of one film tried before going on to another film
STILL_SECONDS = 10                  # no more films after this long: TMDB is having a bad day


def _picture(path):
    """A still's bytes (kept for the process: the next step needs them too), or None if it won't load."""
    import io
    import enrich
    from PIL import Image
    raw = _image_cache.get(path)
    if raw is None:
        try:
            resp = enrich._http.get(f'https://image.tmdb.org/t/p/w1280{path}', timeout=6)
            resp.raise_for_status()
            raw = resp.content
            Image.open(io.BytesIO(raw)).load()
        except Exception as e:
            print(f'  still: {path} failed: {e}')
            return None
        _image_cache[path] = raw
        while len(_image_cache) > 40:
            _image_cache.pop(next(iter(_image_cache)))
    return raw


def crop_still(state, step):
    """A still ({path, focus}) at a step's zoom, as JPEG bytes, or None when neither it nor
    a couple of the film's others (`spare`) will load. Shared with challenges, which check their own token and step first."""
    import io
    from PIL import Image
    raw = next((r for r in map(_picture, [state['path'], *state.get('spare', [])[:STILL_TRIES]]) if r), None)
    if not raw:
        return None
    img = Image.open(io.BytesIO(raw)).convert('RGB')
    zoom = STILL_ZOOM[step]
    w, h = img.size
    cw, ch = w / zoom, h / zoom
    fx, fy = state['focus']
    left = min(max(0, fx * w - cw / 2), w - cw)
    top = min(max(0, fy * h - ch / 2), h - ch)
    img = img.crop((int(left), int(top), int(left + cw), int(top + ch))).resize((768, int(768 * h / w)))
    out = io.BytesIO()
    img.save(out, 'JPEG', quality=82)
    return out.getvalue()


_image_cache = {}


# ─── Guess from the reviews ───────────────────────────────────────────────────

def _telling(f):
    """The check a clue has to pass: nothing from the title, not the year, nobody's name."""
    return film_pool.giveaway(f.title, f.year, [*f.directors, *f.cast[:6], *f.characters[:6]])


def _plain(text):
    """A review without its markdown: TMDB's have **bold**, _italics_, [links](…), # headings and > quotes."""
    import html
    text = re.sub(r'</?[a-zA-Z][^<>]{0,200}>', '', html.unescape(text or ''))
    text = re.sub(r'!?\[([^\]]*)\]\([^)]*\)', r'\1', text)
    text = re.sub(r'(?m)^\s*(?:#{1,6}\s+|>+\s*|[-*+]\s+|(?:[-*_]\s*){3,}$)', '', text)
    for _ in range(2):                                          # ***both*** and **one inside *another***
        text = re.sub(r'(?<![\w\\])(\*{1,3}|_{1,3}|~~|`{1,3})(?=\S)(.+?)(?<=[^\s\\])\1(?!\w)', r'\2', text)
    text = re.sub(r'(?<!\w)(?:\*{2,}|_{2,}|`+)|(?:\*{2,}|_{2,}|`+)(?!\w)', '', text)       # one that never closed
    return re.sub(r'\\([\\`*_{}\[\]()#+.!>~-])', r'\1', text)


def _sentences(text):
    return [x.strip() for x in re.split(r'(?<=[.!?])\s+|\n+', text or '') if x.strip()]


def clues(text, tells, most=2):
    """Up to `most` sentences of a review that hint without giving the film
    away (`tells`: _telling), 25–220 characters, longest first — none when the
    review is mostly names and plot."""
    sentences = _sentences(_plain(text))
    if not sentences:
        return []
    ok = [x for x in sentences if not tells(x)]
    if len(ok) < len(sentences) * 0.4:                          # mostly giveaways: skip the review
        return []
    return sorted((x for x in ok if 25 <= len(x) <= 220 and 'http' not in x and 'www.' not in x),
                  key=len, reverse=True)[:most]


def clue(text, tells):
    """The best single clue in a review (clues()), or None."""
    found = clues(text, tells, most=1)
    return found[0] if found else None


def _tmdb_reviews(tmdb_id):
    """TMDB's reviews of a film (the first two pages), remembered for the
    process — a round needs several films' worth."""
    import enrich
    if tmdb_id in _review_cache:
        return _review_cache[tmdb_id]
    out = []
    try:
        for page in (1, 2):
            r = enrich._http.get(f'{enrich.TMDB_BASE}/movie/{tmdb_id}/reviews', headers=enrich._tmdb_headers(),
                                 params={'page': page}, timeout=10)
            r.raise_for_status()
            data = r.json()
            out += [x.get('content') or '' for x in data.get('results', [])]
            if page >= (data.get('total_pages') or 1):
                break
    except Exception as e:
        print(f'  reviews: TMDB reviews for {tmdb_id} failed: {e}')
        return out                                              # not remembered: try again next time
    _review_cache[tmdb_id] = out
    while len(_review_cache) > 300:
        _review_cache.pop(next(iter(_review_cache)))
    return out


_review_cache = {}
_too_few = set()               # films whose reviews gave fewer than a round's clues (skipped next time)


def _club_reviews(group):
    """{tmdb id: [review]} from the diaries of members who allow it."""
    import letterboxd
    from app import LetterboxdEntry, User, member_ids
    ids = member_ids(group.id)
    out = {}
    for e in (LetterboxdEntry.query.join(User, User.id == LetterboxdEntry.user_id)
              .filter(LetterboxdEntry.user_id.in_(list(ids)), LetterboxdEntry.review.isnot(None),
                      LetterboxdEntry.tmdb_id.isnot(None), User.letterboxd_clues.isnot(False), letterboxd.counts_in(group.id))):
        out.setdefault(e.tmdb_id, []).append(e.review)
    return out


REVIEW_TRIES = 12              # films looked up on TMDB for one round, at most


def _critic_reviewed():
    """({movie ids Metacritic rated}, {movie ids Rotten Tomatoes rated}) — from
    OMDb's ratings on our films, in one query."""
    from app import db, Movie
    meta, rt = set(), set()
    for mid, raw in db.session.query(Movie.id, Movie.ratings_json).filter(Movie.ratings_json.isnot(None)):
        try:
            sources = {r.get('source') for r in json.loads(raw) if isinstance(r, dict)}
        except (ValueError, TypeError):
            continue
        if 'Metacritic' in sources:
            meta.add(mid)
        if 'Rotten Tomatoes' in sources:
            rt.add(mid)
    return meta, rt


def _review_odds(f, critics):
    """How likely TMDB has reviews of a film, roughly: well known (TMDB
    votes), else reviewed by critics (Metacritic, then Rotten Tomatoes, for
    our films), else unknown."""
    meta, rt = critics
    return 3 if f.votes >= film_pool.KNOWN else 2 if f.movie_id in meta else 1 if f.movie_id in rt else 0


def _reviews_start(group, rng, avoid=frozenset(), tries=REVIEW_TRIES):
    """Three clues from one film's reviews: members' diaries first (the films
    they reviewed and you haven't had lately), then TMDB's reviews — well-known
    films first (the most reviewed), then any film we can look up."""
    subjects, everyone = _films(group)
    by_tmdb = {f.tmdb_id: f for f in everyone if f.tmdb_id}
    club = _club_reviews(group)
    reviewed = [by_tmdb[t] for t in club if t in by_tmdb and by_tmdb[t].key not in avoid]
    known = rng.sample(reviewed, len(reviewed))
    rest = [f for f in subjects if f.tmdb_id and f.tmdb_id not in club and f.tmdb_id not in _too_few]
    rest = _fresh(rest, avoid)
    tiers, critics = {}, _critic_reviewed()
    for f in rest:
        tiers.setdefault(_review_odds(f, critics), []).append(f)
    picks = known + [f for tier in sorted(tiers, reverse=True) for f in rng.sample(tiers[tier], len(tiers[tier]))]
    looked = 0
    for f in picks:
        if looked >= tries and f.tmdb_id not in club:
            break
        film_pool.ensure_details(f)
        tells = _telling(f)
        found = [(c, 'club') for t in club.get(f.tmdb_id, []) for c in clues(t, tells)]
        if len(found) < 3:
            looked += 1
            found += [(c, 'tmdb') for t in _tmdb_reviews(f.tmdb_id) for c in clues(t, tells)]
        seen, unique = set(), []
        for c, src in found:
            if c.lower() not in seen:
                seen.add(c.lower())
                unique.append({'text': c, 'from': src})
        if len(unique) < 3:
            _too_few.add(f.tmdb_id)
            continue
        options = _options(rng, f, everyone)
        if options:
            return {'clues': rng.sample(unique, 3), 'step': 1, 'film': _brief(f), 'options': options,
                    'answer': options.index(f.label)}
    return None


def _reviews_view(state, done, round_id=None):
    step = 3 if done else state['step']
    out = {'clues': state['clues'][:step], 'step': step, 'steps': 3, 'worth': STEP_PAY[step], 'options': state['options']}
    if done:
        out.update(answer=state['answer'], film=state['film'])
    return out


# ─── Emoji plot ───────────────────────────────────────────────────────────────

EMOJI_SYSTEM = ("You turn film plots into emoji puzzles. Reply with 4 to 7 emojis and nothing else: no words, "
                "letters, numbers or flags that spell out the title. Hint at the story (its people, places and "
                "what happens), not the title itself.")


def clean_emojis(text):
    """Only the emojis of an answer (letters, digits and punctuation dropped
    so nothing can spell the title); None unless 3–10 are left."""
    left = re.sub(r'[\w\s.,;:!?\'"()\[\]{}\-–—*#/\\|<>+=~`@$%^&]', '', text or '')
    marks = [c for c in left if ord(c) > 0x2000]
    joined = ''.join(marks)
    singles = [c for c in marks if ord(c) not in range(0xFE00, 0xFE10) and ord(c) != 0x200D
               and not 0x1F3FB <= ord(c) <= 0x1F3FF]
    return joined[:80] if 3 <= len(singles) <= 10 else None


def emoji_for(f):
    """A film's emoji plot: the saved one, or the AI's (saved). None when there's no plot to tell or the AI's answer
    won't do. Raises emoji_plots.Unanswered when there's no asking now."""
    import ai
    saved = emoji_plots.kept_for(f, emoji_plots.kept())
    if saved is not None:
        return saved or None
    plot = emoji_plots.plot(f)
    if not plot:
        return None
    try:
        raw = ai.chat([{'role': 'system', 'content': EMOJI_SYSTEM},
                       {'role': 'user', 'content': f'Film: {f.title} ({f.year})\nPlot: {plot}'}], max_tokens=60)
    except Exception as e:
        print(f'  emoji plot: the AI failed for {f.key}: {e}')
        raise emoji_plots.rest() from e
    emojis = clean_emojis(raw)
    if emojis:
        emoji_plots.keep(f, emojis)
    return emojis


def _emoji_start(group, rng, avoid=frozenset(), tries=4):
    subjects, everyone = _films(group)
    puzzles = emoji_plots.kept()
    have = {f.key: emoji_plots.kept_for(f, puzzles) for f in subjects}

    def puzzle(f, emojis):
        options = emojis and _options(rng, f, everyone)
        return options and {'emojis': emojis, 'film': _brief(f), 'options': options, 'answer': options.index(f.label)}
    films = _fresh([f for f in subjects if have[f.key] != ''], avoid)          # '': no story to tell
    famous = [f for f in films if f.votes >= film_pool.KNOWN] or films         # a story people may know
    for f in rng.sample(famous, min(tries, len(famous))):
        film_pool.ensure_details(f)
        try:
            made = puzzle(f, emoji_for(f))
        except emoji_plots.Unanswered:
            break
        if made:
            return made
    old = _fresh([f for f in subjects if have[f.key]], avoid)                  # no new one to be had: one from before
    return next(filter(None, (puzzle(f, have[f.key]) for f in rng.sample(old, len(old)))), None)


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
    emoji, label, _, each = GAMES[r.kind]
    state = json.loads(r.state_json)
    done = r.status == 'done'
    return {'id': r.id, 'turn': turn(state), 'kind': r.kind, 'label': label, 'emoji': emoji, 'done': done, 'score': r.score,
            'earned': r.earned, 'each': each, 'by_step': r.kind in BY_STEP, 'left_today': left_today(r),
            'last': state.get('last'), 'picked': state.get('picked') if done else None, **_view(r.kind, state, done, r.id)}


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
    emoji, label, _, _ = GAMES[r.kind]
    state = json.loads(r.state_json)
    return {'kind': r.kind, 'label': label, 'name': db.session.get(User, r.user_id).name, 'score': r.score,
            'new_best': result(r)['new_best'], 'run': r.kind == 'higher_lower',
            'decade': f"{state['decade']}s" if state.get('decade') else None,
            'clues': state['step'] if r.kind in BY_STEP else None}


def _view(kind, state, done, round_id):
    view = RULES[kind][2]
    return view(state, done, round_id) if kind in BY_STEP else view(state, done)


def _check(group, user, kind):
    from app import require_role
    if kind not in GAMES:
        return "There's no such game."
    if not on(group, kind):
        return f'{GAMES[kind][1]} is off for this club.'
    _, err = require_role(user, group.id, 'member')
    return "Only club members can play." if err else None


def start(group, user, kind, source='site', rng=None, decade=None):
    """Your round of `kind`: the one you're in the middle of, or a new one
    (Higher or lower: in `decade`, one of decades(), or any year). Returns
    (round, error)."""
    from app import db, QuizRound
    err = _check(group, user, kind)
    if err:
        return None, err
    r = QuizRound.query.filter_by(group_id=group.id, user_id=user.id, kind=kind, status='open').first()
    if r:
        return r, None
    rng = rng or random.Random()
    avoid = recent(user.id, group.id, kind)
    mode = {'decade': decade} if kind == 'higher_lower' and decade in {d['value'] for d in decades(group)} else {}
    state = (RULES[kind][0](group, rng, avoid=avoid, **mode)
             or (avoid and RULES[kind][0](group, rng, **mode)))         # a repeat beats nothing
    if not state:
        return None, "There's nothing to play with yet. Try again later."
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
    if r.status == 'done':
        return None, "That round is over. Start another."
    state = json.loads(r.state_json)
    if on_turn is not None and str(on_turn) != turn(state):
        return None, STALE
    if choice == 'more':                                       # still / reviews: show more instead of answering
        if r.kind not in BY_STEP or state['step'] >= 3:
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
        worth = STEP_PAY[state['step']] if r.kind in BY_STEP else GAMES[r.kind][3]
        pay = min(worth, left_today(r))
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
    for kind, (emoji, label, blurb, each) in GAMES.items():
        if not on(group, kind):
            continue
        r = QuizRound.query.filter_by(group_id=group.id, user_id=user.id, kind=kind, status='open').first()
        best = max((x.score for x in QuizRound.query.filter_by(group_id=group.id, user_id=user.id, kind=kind)), default=0)
        out.append({'kind': kind, 'emoji': emoji, 'label': label, 'blurb': blurb, 'each': each, 'cap': DAILY_CAP,
                    'by_step': kind in BY_STEP,
                    'earned_today': earned_today(user.id, group.id, kind), 'best': best,
                    'round': as_dict(r) if r else None})
    return out
