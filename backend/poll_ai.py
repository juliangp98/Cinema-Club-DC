"""Poll drafts from a plain-English ask (R6a): "spookiest Halloween movies",
"the 99th Oscar winners". The shared AI (ai.py) drafts a title, categories and
options; organizers edit the draft before it becomes a poll.

The organizer says what it's based on (`scope`):
  * "playing": local showings — options come from films playing at the club's
    theatres (the Discover engine puts the ones that fit the ask first).
  * "all": films in general — the AI's own knowledge, not tied to what's on.
An ask about something newer than the AI knows (awards, box office, this
year's releases) looks it up on the web first (ai.search). A whole awards show
("Oscars 2027") is a ready-made ballot (awards.py). For awards, a name that
isn't on a page it read is never used: no guessed nominees.
Answers about films, shows and people get their pictures (poll_pictures.py),
and films in our database link to their page.
"""

import json
import re
from datetime import timedelta

import cities
import places
import poll_rules

MAX_CATEGORIES = 40            # an awards show's film and television categories
MAX_OPTIONS = 15
MAX_FILMS = 80          # playing films offered to the AI (keeps the prompt small)
WINDOW_DAYS = 45

SCOPES = ('playing', 'all')

SYSTEM = """You draft polls for a film club's website ({city}). Reply with ONE JSON object and nothing else:
{"title": str, "description": str, "poll_type": "standard" | "prediction", "scoring_mode": "none" | "single" | "ranked" | "confidence" | "tiers",
 "categories": [{"title": str, "about": "films" | "shows" | "people" | "other", "options": [str or {"text": str, "film": str}, ...]}], "notes": str}

Rules:
- "standard" polls are opinions (favorites, what to watch): scoring_mode "none" for plain votes, "ranked" for top-3 style.
- "prediction" polls have right answers decided later (awards, box office): scoring_mode "single", unless the request asks
  for something else: "tiers" for confidence (hunch, likely or lock), "confidence" for staking 1 to 10, "ranked" for top 3.
- 1 to 25 categories; 2 to 12 options each (award categories: the nominees). Short titles; options are film titles or names.
- "about": what the category's options are. For people, give each as {"text": name, "film": the film it's for} when there is one.
- {scope_rule}
- {facts_rule}
- Never invent showtimes. "notes" is one short sentence for the organizer (or "").
- Plain words in titles and the description; no em dashes.
"""


KNOWN = "Never present a guess as a fact: leave out anything you aren't sure of, and say so in \"notes\"."
SEARCHED = """Search the web first: this is about something recent. Use what the pages you open say, not your memory.
- For awards: only nominees (or winners) published on a page you opened, copied exactly. Never fill in likely contenders. If
  they aren't out yet, reply with only {"not_out": "one short sentence: what isn't out, and when it's due if a page says"}."""

# Asks the AI's own knowledge is too old for. Awards are always looked up, whatever the poll's based on.
AWARDS = re.compile(r"\b(awards?|nominees?|nominat(?:ed|ions?)|oscars?|golden globes?|globes?|baftas?|emmys?|grammys?|sag|c[eé]sars?|"
                    r"palme d.or|golden (?:lion|bear)|critics.? choice|spirit awards?|razzies?)\b", re.I)
RECENT = re.compile(r"\b(box office|upcoming|coming (?:out|soon)|releas(?:es?|ing)|this (?:year|month|week|season)|next (?:year|month)|"
                    r"latest|newest|streaming now|right now|currently)\b", re.I)


class DraftError(Exception):
    """Couldn't produce a usable draft (the message is safe to show)."""


def _norm(text):
    import discover
    t = discover.normalize(text or '')
    t = re.sub(r'\s*\((19|20)\d\d\)\s*$', '', t)            # "Title (1999)"
    t = re.sub(r'^the\s+', '', t)
    return re.sub(r'[^a-z0-9]+', ' ', t).strip()


def playing_films(group, prompt, now=None):
    """[(Film, line)] for the prompt: films that fit the ask first (Discover's
    own reading of it), then the club's most wanted and rarest."""
    import discover
    now = now or places.club_now(group)
    start, end = now, now + timedelta(days=WINDOW_DAYS)
    films = discover.catalog(group, start, end)
    if not films:
        return []
    genres = {g for f in films.values() for g in f.genres}
    asked = {k: v for k, v in discover.parse_request(prompt, genres).items() if k in ('shelf', 'mood', 'genres', 'decade')}
    first = []
    if asked:
        try:
            first, *_ = discover.select(group, None, {**asked, 'from': start.date().isoformat(),
                                                      'to': end.date().isoformat()}, now)
        except Exception:
            first = []
    seen, ordered = set(), []
    rest = sorted(films.values(), key=lambda f: (-f.wanted, -f.rare_score, f.next.start_time))
    for f in [*first, *rest]:
        if f.movie.id not in seen:
            seen.add(f.movie.id)
            ordered.append(f)
    out = []
    for f in ordered[:MAX_FILMS]:
        bits = [f"{f.movie.title}" + (f" ({f.year})" if f.year else '')]
        if f.genres:
            bits.append(', '.join(sorted(f.genres)[:3]))
        if f.rare_score >= 4:
            bits.append('rare screening')
        out.append((f, ' — '.join(bits)))
    return out


def parse(raw):
    """The JSON object in an AI's reply (some wrap it in a code block, or talk around it)."""
    text = (raw or '').strip()
    text = re.sub(r'^```(?:json)?\s*|\s*```$', '', text)
    text = re.sub(r'\u3010[^\u3011]*\u3011', '', text)         # a search's footnotes
    try:
        return json.loads(text)
    except ValueError:
        m = re.search(r'\{.*\}', text, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except ValueError:
                pass
    raise DraftError("The AI's draft didn't come back in a usable shape. Try rewording it, or build the poll by hand.")


def clean(data, films=(), prompt=''):
    """A validated draft: {title, description, poll_type, scoring_mode,
    categories: [{title, options: [{text, extra?}]}], notes}."""
    if not isinstance(data, dict):
        raise DraftError("The AI's draft didn't come back in a usable shape. Try rewording it, or build the poll by hand.")
    by_title = {}
    for f in films:
        by_title.setdefault(_norm(f.movie.title), f)

    kinds = {'films': 'film', 'shows': 'tv', 'people': 'person'}

    def option(o, kind):
        film = str(o.get('film') or '').strip()[:120] if isinstance(o, dict) else ''
        text = (o.get('text') if isinstance(o, dict) else o)
        text = re.sub(r'\s+', ' ', str(text or '')).strip()[:200]
        if not text:
            return None
        out = {'text': text}
        f = by_title.get(_norm(text)) if kind != 'person' else None
        if f:
            out['extra'] = {'kind': 'film', 'movie_id': f.movie.id, 'poster_url': f.movie.poster_url, 'year': f.year}
        elif kind == 'person':
            out['about'] = {'kind': 'person', 'title': film, 'person': text}
            if film:
                out['extra'] = {'detail': film}
        elif kind:
            out['about'] = {'kind': kind, 'title': text}
        return out

    categories = []
    for c in (data.get('categories') or [])[:MAX_CATEGORIES]:
        if not isinstance(c, dict):
            continue
        title = re.sub(r'\s+', ' ', str(c.get('title') or '')).strip()[:200]
        opts, seen = [], set()
        for o in (c.get('options') or [])[:MAX_OPTIONS]:
            o = option(o, kinds.get(c.get('about')))
            if o and o['text'].casefold() not in seen:
                seen.add(o['text'].casefold())
                opts.append(o)
        if title and len(opts) >= 2:
            categories.append({'title': title, 'options': opts})
    if not categories:
        raise DraftError("The AI couldn't draft categories for that. Try being more specific, or build the poll by hand.")
    poll_type = data.get('poll_type') if data.get('poll_type') in ('standard', 'prediction') else 'standard'
    mode = data.get('scoring_mode') if data.get('scoring_mode') in poll_rules.MODES else None
    if mode is None or (poll_type == 'prediction' and mode == 'none'):
        mode = 'single' if poll_type == 'prediction' else 'none'
    return {
        'title': re.sub(r'\s+', ' ', str(data.get('title') or prompt or 'New poll')).strip()[:120],
        'description': str(data.get('description') or '').strip()[:400],
        'poll_type': poll_type, 'scoring_mode': mode, 'categories': categories,
        'notes': str(data.get('notes') or '').strip()[:300],
    }


SCOPE_RULES = {
    'playing': ("This poll is about LOCAL SHOWINGS: film options must come from the PLAYING list, written exactly as "
                "listed (categories about people, e.g. Best Actor, may name people in those films)."),
    'all': ("This poll is about FILMS IN GENERAL: use any films (your own knowledge), not only what's playing. "
            "Write titles as they're commonly known."),
}


class _Linked:
    """A database film to link an option to (same shape playing_films gives)."""
    def __init__(self, movie):
        self.movie = movie
        y = (movie.release_year or '')[:4]
        self.year = int(y) if y.isdigit() else None


def library_films(texts):
    """Films in our database whose titles match these option texts (for
    "all films" drafts): posters and years for whatever we know."""
    from app import db, Movie
    variants = set()
    for t in texts:
        base = re.sub(r'\s*\((19|20)\d\d\)\s*$', '', (t or '').strip()).lower()
        if base:
            variants.update({base, f'the {base}', base[4:] if base.startswith('the ') else base})
    if not variants:
        return []
    wanted = {_norm(t) for t in texts if t}
    best = {}
    for m in Movie.query.filter(db.func.lower(Movie.title).in_(variants)).limit(500):
        key = _norm(m.title)
        if key in wanted and (key not in best or (m.poster_url and not best[key].movie.poster_url)):
            best[key] = _Linked(m)
    return list(best.values())


def _needs_search(prompt, scope, now):
    """Is this about something newer than the AI knows? 'awards', 'recent' or None."""
    if AWARDS.search(prompt):
        return 'awards'
    years = [int(y) for y in re.findall(r'\b20\d\d\b', prompt)]
    return 'recent' if scope == 'all' and (RECENT.search(prompt) or any(y >= now.year for y in years)) else None


def _only_published(data, pages):
    """An awards draft without the names that aren't on a page the AI read."""
    from awards import _on_page, _people, plain
    text = f" {' '.join(plain(p['text']) for p in pages)} "

    def real(o):
        name = (o.get('text') if isinstance(o, dict) else o) or ''
        return _on_page(str(name), text) or (len(_people(str(name))) > 1 and all(_on_page(p, text) for p in _people(str(name))))
    cats = [{**c, 'options': [o for o in c.get('options') or [] if real(o)]} for c in data.get('categories') or [] if isinstance(c, dict)]
    cats = [c for c in cats if len(c['options']) >= 2]
    if not cats:
        raise DraftError("Couldn't confirm those nominees on the web just now. Try again in a few minutes, or build the poll by hand.")
    return {**data, 'categories': cats}


def _ask(messages, need):
    """(the AI's draft, a note for the organizer): looked up on the web when it `need`s it."""
    import ai
    if not need:
        return parse(ai.chat(messages, max_tokens=2500, json_mode=True)), None
    try:
        found = ai.search('polls', messages, max_tokens=5000, need=need == 'awards')
    except (ai.RateLimited, ai.Unavailable):
        if need == 'awards':
            raise
        messages[0]['content'] = messages[0]['content'].replace(SEARCHED, KNOWN)
        return parse(ai.chat(messages, max_tokens=2500, json_mode=True)), "The web lookup wasn't available, so check anything recent."
    data = parse(found.text)
    if isinstance(data, dict) and data.get('not_out'):
        raise DraftError(re.sub(r'\s+', ' ', str(data['not_out'])).strip()[:250])
    return (_only_published(data, found.pages) if need == 'awards' and isinstance(data, dict) else data), None


def with_pictures(data):
    """A draft with its answers' pictures filled in. They're a nicety: a draft never fails over them."""
    import poll_pictures
    try:
        poll_pictures.find(data['categories'])
    except Exception as e:
        print(f'poll pictures failed: {type(e).__name__}: {e}')
        for c in data['categories']:
            for o in c['options']:
                o.pop('about', None)
    return data


def draft(group, prompt, now=None, scope='playing'):
    """Draft a poll for `prompt`, based on local showings ("playing") or films
    in general ("all"). Raises ai.RateLimited, ai.Unavailable or DraftError."""
    import awards
    now = now or places.club_now(group)
    scope = scope if scope in SCOPES else 'playing'
    ballot = awards.asked(prompt, now)
    if ballot:
        try:
            return {**awards.ballot(group, *ballot, now), 'scope': 'all'}
        except (awards.NotOut, awards.NotFound) as e:
            raise DraftError(str(e))
    need = _needs_search(prompt, scope, now)
    today = f"Today is {now.strftime('%A, %B %-d, %Y')}. Club: {group.name}.\n"
    if scope == 'playing':
        playing = playing_films(group, prompt, now)
        listing = '\n'.join(f'- {line}' for _, line in playing) or '(nothing listed right now)'
        user = f"{today}PLAYING at the club's theatres in the next {WINDOW_DAYS} days:\n{listing}\n\nRequest: {prompt}"
    else:
        playing = []
        user = f"{today}Request: {prompt}"
    city = cities.get(places.club_city(group))
    messages = [{'role': 'system', 'content': SYSTEM.replace('{scope_rule}', SCOPE_RULES[scope]).replace('{city}', city.name)
                 .replace('{facts_rule}', SEARCHED if need else KNOWN)},
                {'role': 'user', 'content': user}]
    data, note = _ask(messages, need)
    if scope == 'all':
        texts = [o.get('text') if isinstance(o, dict) else o
                 for c in (data.get('categories') or []) if isinstance(c, dict) for o in (c.get('options') or [])]
        films = library_films([str(t) for t in texts])
    else:
        films = [f for f, _ in playing]
    out = {**clean(data, films, prompt), 'scope': scope}
    if note:
        out['notes'] = f"{out['notes']} {note}".strip()
    return with_pictures(out)
