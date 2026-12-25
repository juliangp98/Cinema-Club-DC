"""Which film somebody typed, for the games where a film is named and not picked (deep_cuts.py, grid.py, marquee.py). A right
answer refused costs trust, so it's read the way people type: accents, "the", "&", "part" and "vol." don't matter, nor whether
a number's a word, a figure or Roman; what's before or after a colon will do; and so will a slip or two of the finger, and any
other name TMDB has for it in English (FilmFacts.also_json: "Seven", "Fast 8", "Harry Potter and the Sorcerer's Stone").

A wrong one mustn't be taken either: a title that's really another well-known film's is never read as half of one, or a slip."""
import re
import unicodedata
from functools import lru_cache

ROMAN = {'ii': '2', 'iii': '3', 'iv': '4', 'vi': '6', 'vii': '7', 'viii': '8', 'ix': '9', 'xi': '11', 'xii': '12', 'xiii': '13'}
AT_THE_END = {'i': '1', 'v': '5', 'x': '10'}                       # Roman there, and a letter anywhere else
NUMBERS = {word: str(n) for n, word in enumerate(('zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen '
                                                  'seventeen eighteen nineteen twenty').split())}
NUMBERS.update({'thirty': '30', 'forty': '40', 'fifty': '50', 'sixty': '60', 'seventy': '70', 'eighty': '80', 'ninety': '90', 'first': '1st', 'second': '2nd', 'third': '3rd',
                'fourth': '4th', 'fifth': '5th', 'sixth': '6th', 'seventh': '7th', 'eighth': '8th', 'ninth': '9th', 'tenth': '10th', 'eleventh': '11th', 'twelfth': '12th', 'thirteenth': '13th'})
SAME = {'versus': 'v', 'vs': 'v', 'dr': 'doctor', 'mr': 'mister', 'mrs': 'missus', 'st': 'saint'}
LETTERS = str.maketrans({'æ': 'ae', 'œ': 'oe', 'ø': 'o', 'ß': 'ss', 'ł': 'l', 'đ': 'd', '&': ' and ', '+': ' and '})
SKIP = {'the', 'a', 'an', 'and', 'part', 'chapter', 'vol', 'volume', 'episode'}
KNOWN = 1500                        # ratings at TMDB, for a film to be one people mean by its title


@lru_cache(20000)
def norm(text):
    """A title's words, as they're compared: 'the' at the start, accents, signs and how a number's written left out."""
    text = ''.join(c for c in unicodedata.normalize('NFKD', (text or '').lower().translate(LETTERS)) if not unicodedata.combining(c))
    words = re.sub(r'[^\w]+', ' ', re.sub(r"['’‘`´.]", '', text)).split()
    if len(words) > 1 and words[0] in ('the', 'a', 'an'):
        words = words[1:]
    words = [SAME.get(w) or NUMBERS.get(w) or ROMAN.get(w, w) for w in words]
    text = ' '.join([*words[:-1], AT_THE_END.get(words[-1], words[-1])] if len(words) > 1 else words)
    return re.sub(r'\b([2-9])0 ([1-9])\b', r'\1\2', text)            # twenty one


@lru_cache(20000)
def loose(text):
    """The same with the small words and the spaces gone: "The Godfather Part II" and "godfather 2", "Spider-Man" and "spiderman"."""
    words = norm(text).split()
    return ''.join([w for w in words if w not in SKIP] or words)


@lru_cache(20000)
def halves(title):
    """({what may stand for a film from the front}, {from the back}), of one with a colon, a dash, an "or" or a bracket in it:
    "Avengers", "Infinity War"; and "Harry Potter", "Goblet of Fire"."""
    parts = [p for p in re.split(r'[:–—()]| - | or (?=[A-Z])', title) if loose(p)]
    front, back = ({loose(' '.join(some(n))) for n in range(1, len(parts))} for some in (lambda n: parts[:n], lambda n: parts[n:]))
    for i, part in enumerate(parts):
        a, joint, b = part.partition(' and the ') if ' and the ' in part else part.partition(' in the ')
        if joint and all(len([w for w in norm(x).split() if w not in SKIP]) > 1 for x in (a, b)):
            front.add(loose(a))
            back |= {loose(b), loose(' '.join([b, *parts[i + 1:]]))}
    enough = lambda some: {x for x in some if len(x) > 2 or any(c.isdigit() for c in x) and not x.isdigit()}
    return enough(front), {x for x in enough(back) if not x.isdigit()}     # ("2001" is; "Part 1" and "(2012)" are no film's name)


@lru_cache(20000)
def starts(title):
    """How a title begins, as far as it says something: "Fear and Loathing", "Django"."""
    words = norm(title).split()
    return {k for n in range(1, len(words)) if len(k := loose(' '.join(words[:n]))) > 5}


def slips(a, b, most):
    """How many letters apart two texts are (one added, missing, changed, or two swapped), or more than `most`."""
    if abs(len(a) - len(b)) > most:
        return most + 1
    before, last = None, list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        now = [i]
        for j, y in enumerate(b, 1):
            n = min(last[j] + 1, now[-1] + 1, last[j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                n = min(n, before[j - 2] + 1)
            now.append(n)
        if min(now) > most:
            return most + 1
        before, last = last, now
    return last[-1]


def _allowed(text):
    return 0 if len(text) < 5 else 1 if len(text) < 10 else 2


def _another(said, when=None):
    """Whether it's a well-known film's own title (of that year, if one was said)."""
    from app import db, PoolFilm
    q = db.session.query(PoolFilm.title).filter(PoolFilm.vote_count >= KNOWN)
    return any(loose(title) == said for title, in (q.filter(PoolFilm.year.between(when - 1, when + 1)) if when else q))


def _says_enough(said):
    """Whether the start of a title is enough of it: two words that mean something, or one no other well-known film starts with:
    "Django", and not "Little"."""
    from app import db, PoolFilm
    if len([w for w in norm(said).split() if w not in SKIP]) > 1:
        return True
    return sum(loose(said) in starts(title) for title, in db.session.query(PoolFilm.title).filter(PoolFilm.vote_count >= KNOWN)) <= 1


def find(typed, films, fronts=True):
    """The one of `films` (the best known first, or whichever's to be preferred) somebody means by `typed`, or None: each
    {names, year, also: its other names}. A year after the title says which. `fronts`: what's before a colon will do."""
    typed = (typed or '').strip()[:200]
    m = re.search(r'^(.+?)[\s(]+((?:19|20)\d\d)\)?$', typed)
    ways = [*([(m[1], int(m[2]))] if m else []), (typed, None)]        # with a year said, and as if it were in the title: Blade Runner 2049
    fits = lambda when: [f for f in films if when is None or f.get('year') in (when - 1, when, when + 1)]
    for key in (norm, loose):
        for said, when in ways:
            if (k := key(said)) and (hit := next((f for f in fits(when) if any(key(n) == k for n in f['names'] if n)), None)):
                return hit
    for said, when in ways:
        k = loose(said)
        if not k:
            continue
        some = fits(when)
        if hit := next((f for f in some if any(loose(n) == k for n in f.get('also') or ())), None):
            return hit
        every = [(f, [halves(n) for n in (*f['names'], *(f.get('also') or ())) if n]) for f in some]
        back = [f for f, hs in every if any(k in b for _, b in hs)]
        if len(back) == 1 or len([f for f in back if f.get('votes', 0) >= KNOWN]) == 1:
            return back[0]                                            # "The Last Stand", whatever else is called that: it's one of theirs
        if _another(k, when):                                         # "Alien" is Alien, and not the start of Alien: Covenant
            continue
        if back:                                                      # "Deathly Hallows": either half
            return back[0]
        if fronts and (hit := next((f for f, hs in every if any(k in a for a, _ in hs)), None)):
            return hit
        if fronts and len(begun := [f for f in some if any(k in starts(n) for n in f['names'] if n)]) == 1 and _says_enough(said):
            return begun[0]
        number, most = re.findall(r'\d+', k), _allowed(k)             # (a slip of the finger isn't another sequel)
        near = [(slips(k, n, most), i) for i, (f, hs) in enumerate(every) if most
                for n in {*(loose(x) for x in (*f['names'], *(f.get('also') or ())) if x), *(a for h, _ in hs if fronts for a in h)} if len(n) > 4 and re.findall(r'\d+', n) == number]
        if (best := min(near, default=None)) and best[0] <= most:
            return every[best[1]][0]
    return None


def meant(move, films, fronts=True, said='say'):
    """The same for a move: `film`, TMDB's number for it, if they picked it from the list under the box (puzzles.titles), and what's
    in the box (`said`: what a move calls that)."""
    picked, typed = move.get('film'), str(move.get(said) or '')
    return next((f for f in films if type(picked) is int and f.get('id') == picked), None) or _by_its_title(typed, films) or _said_to_be(typed, films) or find(
        typed, films, fronts)


def _by_its_title(typed, films):
    """One whose own title it is, before any that somebody else calls that."""
    m = re.search(r'^(.+?)[\s(]+((?:19|20)\d\d)\)?$', typed.strip())
    is_it = lambda f, said, year: said and any(loose(n) == said for n in f['names'] if n) and (year is None or abs((f.get('year') or 0) - year) < 2)
    return next((f for said, year in ((loose(typed), None), *([(loose(m[1]), int(m[2]))] if m else [])) for f in films if is_it(f, said, year)), None)


def _said_to_be(typed, films):
    """One of them that's known by this name since somebody said so (should_count.py)."""
    from app import db, FilmAlias
    m = re.search(r'^(.+?)[\s(]+((?:19|20)\d\d)\)?$', typed.strip())
    names = {loose(typed): None, **({loose(m[1]): int(m[2])} if m else {})}      # (a year said after it has to be that film's)
    known = db.session.query(FilmAlias.name, FilmAlias.tmdb_id).filter(FilmAlias.name.in_([n for n in names if n])).all()
    return next((f for name, i in known for f in films if f.get('id') == i and (names[name] is None or abs((f.get('year') or 0) - names[name]) < 2)), None)
