"""Ready-made awards ballots: "Golden Globes 2027", "Oscars 2028".

A ballot is a poll draft like any other (poll_ai.draft makes it when the ask
is an awards show and a year), with that year's real categories and nominees.
The shared AI looks them up on the web (ai.search), and nothing is used that
isn't on a page it read: a name that isn't there is dropped and looked for
again. If the nominations aren't out, that's what the organizer is told.

A list is looked up once and kept (AwardsList) for every club. A new year needs
no code: SHOWS says how each show counts its ceremonies and when it's on.
"""
import json
import re
import time
from datetime import date, datetime
from typing import NamedTuple
from zoneinfo import ZoneInfo

import places

NOMINEES_MOST = 15
LOOKUPS = 4                    # searches for one ballot (a long page takes a few)
LOOK_WITHIN = 70               # seconds of looking for one request; what's found by then is kept
READY_WITHIN = 90              # …and with the pictures: Cloudflare gives up on a page at 100
WORTH_A_TRY = 15               # seconds left that a search can still finish in


class Show(NamedTuple):
    key: str
    name: str                  # "Golden Globes"
    official: str
    before_first: int          # the year before the 1st ceremony: the 84th Globes are 2027's
    words: str                 # how people write it
    month: int                 # the ceremony's month: after it, "the Oscars" means next year's
    starts: str                # when the show starts, New York time (the ballot's deadline)
    out: str                   # when nominations usually come out
    film: str                  # the film categories, for the search
    fewest: int                # film categories there have been at least
    tv: str = ''               # its television categories, if it has them


SHOWS = {s.key: s for s in (
    Show('globes', 'Golden Globes', 'Golden Globe Awards', 1943, r'golden globes?', 1, '20:00', 'early December',
         'the FILM categories (every "motion picture" category: pictures, acting, directing, screenplay, score, song, '
         'box office achievement)', 13,
         'the TELEVISION categories (series, television acting, stand-up comedy) and best podcast'),
    Show('oscars', 'Oscars', 'Academy Awards', 1928, r'oscars?|academy awards?', 3, '19:00', 'late January',
         'every category, including the shorts, documentaries and technical awards', 22),
)}

# What else an ask for a ballot says ("the 99th Oscar nominees please"); any other word means a different poll.
_FILLER = set('''a an the for of our my club s please make me us create draft poll ballot ballots prediction predictions predict pick picks
    nominee nominees nomination nominations nominated award awards ceremony annual year this next upcoming official
    winner winners who will win wins contest pool film films movie movies tv television and with all every category categories full
    complete list'''.split())


class NotOut(Exception):
    """That year's nominations aren't out (the message says when they're due)."""


class NotFound(Exception):
    """Couldn't look them up (the message is safe to show)."""


def asked(prompt, now):
    """(show, year, with TV) when `prompt` asks for a whole awards ballot, else None."""
    text = (prompt or '').lower().replace('’', "'")
    for show in SHOWS.values():
        if not re.search(rf'\b(?:{show.words})\b', text):
            continue
        rest = re.sub(rf'\b(?:{show.words})\b', ' ', text)
        year = nth = None
        if m := re.search(r'\b(\d{1,3})(?:st|nd|rd|th)\b', rest):
            nth, rest = int(m.group(1)), rest.replace(m.group(0), ' ', 1)
        if m := re.search(r'\b((?:19|20)\d\d)\b', rest):
            year, rest = int(m.group(1)), rest.replace(m.group(0), ' ', 1)
        words = set(re.findall(r'[a-z0-9]+', rest))
        if words - _FILLER:
            return None
        year = (show.before_first + nth) if nth else year or next_year(show, now)
        if show.before_first < year <= now.year + 20:
            return show, year, bool(show.tv and words & {'tv', 'television', 'all', 'every', 'full', 'complete'})
        return None
    return None


def next_year(show, now):
    """The year of its next ceremony."""
    year = now.year if now.month <= show.month else now.year + 1
    kept = _kept(show, year)
    held = _day((kept or {}).get('ceremony'))
    return year + 1 if held and held < now.date() else year


def nth(show, year):
    n = year - show.before_first
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def ready_made(now):
    """The ballots to offer: [{key, label, prompt, tv, state, note}] — state
    'ready' (looked up), 'waiting' (not out yet, as last checked) or 'unknown'."""
    out = []
    for show in SHOWS.values():
        year = next_year(show, now)
        kept = _kept(show, year) or {}
        due = _day(kept.get('due'))
        if kept.get('announced'):
            state, note = 'ready', 'Nominees are in'
        elif kept and due and due > now.date():
            state, note = 'waiting', f"Nominations are due {_long(due)}"
        else:
            state, note = 'unknown', f'Nominations usually come out in {show.out}'
        out.append({'key': show.key, 'label': f'{show.name} {year}', 'prompt': f'{show.name} {year}', 'tv': bool(show.tv),
                    'state': state, 'note': note})
    return out


# ─── The list, kept ───────────────────────────────────────────────────────────

def _row(show, year):
    from app import AwardsList
    return AwardsList.query.filter_by(show=show.key, year=year).first()


def _kept(show, year):
    row = _row(show, year)
    return json.loads(row.data_json) if row else None


def _keep(show, year, data):
    from app import AwardsList, db
    from sqlalchemy.exc import IntegrityError
    row = _row(show, year)
    if row:
        row.data_json = json.dumps(data)
    else:
        db.session.add(AwardsList(show=show.key, year=year, data_json=json.dumps(data)))
    try:
        db.session.commit()
    except IntegrityError:                       # someone else's lookup got there first
        db.session.rollback()


def _day(text):
    try:
        return date.fromisoformat(str(text or '')[:10])
    except ValueError:
        return None


def _long(day):
    return day.strftime('%A, %B %-d')


# ─── Looking it up ────────────────────────────────────────────────────────────

SYSTEM = """You look up published award nominations with browser search and copy them exactly. Never guess, and never fill
anything in from memory. Search, open the official nominations announcement or a newspaper's full list of nominees, and
scroll on through that page until you have copied every category you were asked for.
Reply with ONE JSON object and nothing else:
{"announced": bool, "nominations_date": "YYYY-MM-DD" or "", "ceremony_date": "YYYY-MM-DD" or "",
 "all_categories": [str, ...],
 "categories": [{"title": str, "nominees": [{"film": str, "who": str, "song": str}, ...]}]}
- "announced": false if this year's nominations aren't out. Then "nominations_date" is when they're due, and the lists are empty.
- "all_categories": the title of every category you were asked for, including any you couldn't copy.
- "film": the film or show, never a country or a song. "who": the nominated people's names, comma-separated, without their jobs (leave
  out if the page names none; for an international film, its country). "song": the song's title, only for a song.
"""


def plain(text):
    """Letters and digits only, for finding a name on a page however it's punctuated."""
    import enrich
    return ' '.join(enrich._norm(re.sub(r"['’‘`]", '', text or '')).split())


def _on_page(name, page):
    return bool(name) and f' {plain(name)} ' in page


_JOB = re.compile(r'^(?:(?:executive|co)[ -])?(?:producer|director|writer|composer|editor)s?$', re.I)


def _people(who):
    """The names in "Ed Guiney and Emma Stone, Producers" or "Jack Fisk; Set Decoration: Adam Willis"."""
    names = (re.sub(r'^[^:]{1,30}:\s*', '', re.sub(r'\s+', ' ', x).strip(' .')) for x in re.split(r',|;|\band\b|&', who or ''))
    return [p for p in names if p and not _JOB.match(p)]


def _checked(nominee, page):
    """A nominee as found on the page, or None if any of it isn't there."""
    if not isinstance(nominee, dict):
        return None
    film, who, song = (_sentence(_line(nominee.get(k)))[:300] for k in ('film', 'who', 'song'))
    if m := re.match(r'from ([^;]+)(?:;\s*(.*))?$', song):         # the Academy's "Golden, from KPop Demon Hunters; Music and Lyric by …"
        film, song, who = m.group(1).strip(), film, re.sub(r'\b(?:music|lyrics?)\b(?: and \w+)? by\b', ',', m.group(2) or who, flags=re.I)
    film, song = film[:150], song[:150]
    if not (film or who) or (film and not _on_page(film, page)) or (song and not _on_page(song, page)):
        return None
    people = [p for p in _people(who) if _on_page(p, page)]       # a page that names no one is no reason to drop the film
    if who and not people and not film:
        return None
    return {k: v for k, v in (('film', film), ('who', ', '.join(people)), ('song', song)) if v}


def _line(text):
    """One tidy line: ordinary spaces and hyphens (pages use ones that don't break), no quotes around it."""
    text = re.sub(r'\s+', ' ', re.sub('[\u2010\u2011]', '-', str(text or ''))).strip()
    quoted = re.fullmatch(r'["“]([^"“”]*)["”]', text)
    return quoted.group(1).strip() if quoted else text


# Some pages list an international film's country like a nominee of its own.
_COUNTRIES = set(re.split(r',\s+', """albania, algeria, argentina, armenia, australia, austria, bangladesh, belgium, bolivia,
bosnia and herzegovina, brazil, bulgaria, cambodia, cameroon, canada, chile, china, colombia, costa rica, croatia, cuba, czech republic,
czechia, denmark, dominican republic, ecuador, egypt, estonia, finland, france, georgia, germany, greece, greenland, guatemala, haiti,
honduras, hong kong, hungary, iceland, india, indonesia, iran, iraq, ireland, israel, italy, ivory coast, japan, jordan, kazakhstan, kenya,
kosovo, kyrgyzstan, latvia, lebanon, lithuania, luxembourg, malaysia, malta, mexico, moldova, mongolia, montenegro, morocco, nepal,
netherlands, new zealand, nigeria, north macedonia, norway, pakistan, palestine, panama, paraguay, peru, philippines, poland, portugal,
romania, russia, saudi arabia, senegal, serbia, singapore, slovakia, slovenia, south africa, south korea, spain, sweden, switzerland,
taiwan, thailand, tunisia, turkey, türkiye, uganda, ukraine, united kingdom, uruguay, venezuela, vietnam"""))
_INTERNATIONAL = re.compile(r'\binternational\b|\bnon-english\b|\bforeign\b', re.I)


def _with_countries(title, nominees):
    """A category's nominees with countries where they belong: under their film, not beside it."""
    if not _INTERNATIONAL.search(_line(title)):
        return nominees
    out, country = [], ''
    for n in nominees:
        film = _line(n.get('film')) if isinstance(n, dict) else ''
        if film.lower() in _COUNTRIES and not n.get('who'):
            country = film
            continue
        out.append({**n, 'who': n.get('who') or country} if isinstance(n, dict) else n)
        country = ''
    return out


SMALL = {'a', 'an', 'and', 'at', 'by', 'for', 'in', 'of', 'on', 'or', 'the', 'to', 'with'}


def _sentence(text):
    """ALL CAPS as a title; anything else as it is."""
    if text != text.upper() or len(text) < 5:              # a title that short may really be capitals
        return text
    words = text.lower().split()
    return ' '.join(w if i and w in SMALL else re.sub(r'(^[^a-z]*|-)([a-z])', lambda m: m.group(1) + m.group(2).upper(), w) for i, w in enumerate(words))


def tidy(title):
    """A category's title without the ceremony's long form: "BEST PERFORMANCE BY A
    FEMALE ACTOR IN A MOTION PICTURE – DRAMA" is "Best Female Actor, Drama"."""
    t = _sentence(_line(title).strip(' .:*#'))[:200]
    t = re.sub(r'\bPerformance by an? ', '', t, flags=re.I)
    t = re.sub(r'\b((?:Fe)?male Actor|Actor|Actress) in a (Leading|Supporting) Role\b', r'\2 \1', t, flags=re.I)
    t = re.sub(r' in (?:a|any) (Motion Picture|Television)\b', lambda m: '' if m.group(1).lower() == 'motion picture' else ' on Television',
               t, flags=re.I)
    t = re.sub(r'\s*[-–—]\s*Motion Picture$', '', t, flags=re.I)
    t = re.sub(r'\s+[-–—]\s+', ', ', t)
    return t.strip()


def _found(data, pages, show, year):
    """What a search's answer adds, checked against its pages:
    (categories, every title, ceremony day, due day)."""
    text = f" {' '.join(plain(p['text']) for p in pages)} "
    right_year = f' {nth(show, year)} ' in text or f' {year} ' in text
    ceremony, due = _day(data.get('ceremony_date')), _day(data.get('nominations_date'))
    said = lambda d: d and f" {d.strftime('%B').lower()} {d.day} " in text
    ceremony = ceremony if said(ceremony) and ceremony.year == year else None
    due = due if said(due) and abs(due.year - year) <= 1 else None
    if not right_year:
        return [], [], ceremony, due
    cats = []
    for c in data.get('categories') or []:
        if not isinstance(c, dict) or not tidy(c.get('title')):
            continue
        given = _with_countries(c['title'], c.get('nominees') or [])[:NOMINEES_MOST]
        nominees = [n for n in (_checked(x, text) for x in given) if n]
        if len(nominees) >= 2 and len(nominees) == len(given):         # one that isn't on the page: look again
            cats.append({'title': tidy(c['title']), 'nominees': nominees})
    titles = [tidy(t) for t in data.get('all_categories') or [] if isinstance(t, str) and tidy(t)]
    return cats, titles, ceremony, due


def look_up(show, year, part, now, until=None):
    """That year's list with `part` ('film' or 'tv') filled in, looking for what's
    missing, until then (monotonic). Raises NotOut, NotFound, or ai's RateLimited / Unavailable."""
    import ai
    from poll_ai import DraftError, parse
    data = _kept(show, year) or {}
    have = data.get(part) or {'categories': [], 'missing': None}
    due = _day(data.get('due'))
    if year > next_year(show, now):
        raise NotOut(f"The {year} {show.name} nominations aren't out yet. They usually come out in {show.out}.")
    if have['missing'] == [] and have['categories']:
        return data
    if not data.get('announced') and due and due > now.date():
        raise NotOut(_not_out(show, year, due))
    until, tries = until or time.monotonic() + LOOK_WITHIN, 0
    while tries < LOOKUPS and time.monotonic() + WORTH_A_TRY < until:
        got = [c['title'] for c in have['categories']]
        ask = (f"Today is {now.strftime('%B %-d, %Y')}. The {year} {show.name} (the {nth(show, year)} {show.official}): "
               f"{show.tv if part == 'tv' else show.film}. Every nominee in each.")
        if got:
            ask += (f" I already have these, so leave them out of \"categories\": {'; '.join(got)}."
                    + (f" Still missing: {'; '.join(have['missing'])}." if have['missing'] else ''))
        tries += 1
        try:
            found = ai.search('polls', [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': ask}],
                              max_tokens=5500, need=True, within=until - time.monotonic())
        except ai.Unavailable:
            if have['categories']:
                break
            raise
        except ai.RateLimited as e:
            pause = (e.retry_after_sec or 999) + 1
            if time.monotonic() + pause + WORTH_A_TRY > until:
                if have['categories']:
                    break
                raise
            tries -= 1
            time.sleep(pause)
            continue
        try:
            answer = parse(found.text)
        except DraftError:
            continue
        if not isinstance(answer, dict) or not found.pages:
            continue
        cats, titles, ceremony, day = _found(answer, found.pages, show, year)
        if ceremony:
            data['ceremony'] = ceremony.isoformat()
        if answer.get('announced') is False and not cats and not have['categories']:
            if day and day > now.date():
                data.update(announced=False, due=day.isoformat())
                _keep(show, year, data)
                raise NotOut(_not_out(show, year, day))
            if not day:
                raise NotOut(_not_out(show, year, None))
            continue
        known = {plain(t) for t in got}
        new = [c for c in cats if plain(c['title']) not in known]
        have['categories'] += new
        known |= {plain(c['title']) for c in new}
        have['missing'] = [t for t in dict.fromkeys(titles) if plain(t) not in known] if titles else (have['missing'] or [])
        if have['categories']:
            data.update({'announced': True, part: have})
            _keep(show, year, data)
        if not have['missing'] and len(have['categories']) >= (show.fewest if part == 'film' else 5):
            break
        if got and not new:                      # looked again and found no more
            break
    if not have['categories']:
        raise NotFound(f"Couldn't find the {year} {show.name} nominees just now. Try again in a few minutes, or build the poll by hand.")
    return data


def _not_out(show, year, due):
    when = f" They're due {_long(due)}." if due else f' They usually come out in {show.out}.'
    return f"The {year} {show.name} nominations aren't out yet.{when}"


# ─── The ballot ───────────────────────────────────────────────────────────────

_BEST_PICTURE = re.compile(r'\bbest (?:motion )?picture\b', re.I)              # who produced it is no help picking
_PEOPLE_FIRST = re.compile(r'\bact(or|ress)\b|\bdirect(or|ing)\b|\bperformance\b|stand-?up', re.I)


def _answer(category, n, kind):
    """A nominee as a poll's answer: the person first for acting and directing,
    the song for a song, otherwise the film (with who's nominated under it)."""
    film, who, song = n.get('film', ''), n.get('who', ''), n.get('song', '')
    if song:
        return {'text': song, 'about': {'kind': kind, 'title': film}, 'extra': {'detail': film}}
    if who and _PEOPLE_FIRST.search(category) and len(who) <= 200:
        one = len(_people(who)) == 1
        about = {'kind': 'person' if one else kind, 'title': film, 'person': who if one else None}
        return {'text': who, 'about': about, 'extra': {'detail': film} if film else {}}
    return {'text': film or who, 'about': {'kind': kind if film else 'person', 'title': film, 'person': None if film else who},
            'extra': {'detail': _short(who)} if who and film and (_INTERNATIONAL.search(category) or not _BEST_PICTURE.search(category)) else {}}


def _short(who, limit=60):
    """As many of the names as fit on a line or two, and how many more."""
    people, out = who.split(', '), ''
    for i, p in enumerate(people):
        longer = f'{out}, {p}' if out else p
        if out and len(longer) > limit:
            return f'{out} +{len(people) - i}'
        out = longer
    return out[:120]


def _categories(found, kind, year, within):
    """A part's categories as a draft's, with pictures (kept with the list)."""
    import poll_pictures
    out = []
    for c in found['categories']:
        answers, seen = [], set()
        for n in c['nominees']:
            a = _answer(c['title'], n, kind)
            if a['text'].casefold() in seen:                     # one person, two films
                a['text'] = f"{a['text']} ({n.get('film')})"
            seen.add(a['text'].casefold())
            a['text'] = a['text'][:200]
            answers.append(a)
        out.append({'title': c['title'], 'options': answers})
    return poll_pictures.find(out, years=[year - 1, year, year - 2] if kind == 'film' else None, within=within)


def _mostly_pictured(categories):
    import poll_pictures
    answers = [o for c in categories for o in c['options']]
    return sum(1 for o in answers if poll_pictures.picture(o.get('extra'))) >= 0.75 * len(answers)


def ballot(group, show, year, tv, now):
    """The draft for a show's ballot, in the shape poll_ai.clean gives. Raises
    NotOut or NotFound (safe to show), or ai's errors."""
    began = time.monotonic()
    data = look_up(show, year, 'film', now, began + LOOK_WITHIN)
    if tv:
        try:
            data = look_up(show, year, 'tv', now, began + LOOK_WITHIN)
        except NotFound:                               # the films are in: a ballot all the same
            data['tv'] = {'categories': [], 'missing': ['the TV categories']}
    categories, short = [], []
    for part in ('film', 'tv') if tv else ('film',):
        have = data[part]
        made = have.get('ready')
        if not made or len(made) != len(have['categories']):
            made = _categories(have, part, year, max(5, READY_WITHIN - (time.monotonic() - began)))
            if _mostly_pictured(made):                 # TMDB was slow or down: look for them again next time
                have['ready'] = made
                _keep(show, year, data)
        categories += made
        short += have.get('missing') or []
    day = _day(data.get('ceremony'))
    past = bool(day and day < now.date()) or year < now.year
    notes = f"Couldn't confirm the nominees for {', '.join(short[:6])}. Add {'it' if len(short) == 1 else 'them'} by hand." if short else ''
    draft = {'title': f'{show.name} {year}', 'description': f'The {nth(show, year)} {show.official}' + (f', {_long(day)}.' if day else '.'),
             'poll_type': 'standard' if past else 'prediction', 'scoring_mode': 'none' if past else 'tiers', 'categories': categories,
             'notes': notes}
    if not past:
        draft['reveal'] = 'live'
        if day:
            starts = datetime.combine(day, datetime.strptime(show.starts, '%H:%M').time(), ZoneInfo('America/New_York'))
            utc = starts.astimezone(ZoneInfo('UTC')).replace(tzinfo=None)
            draft['closes_at'] = places.from_utc(utc, places.club_city(group)).isoformat(timespec='minutes')
    return draft
