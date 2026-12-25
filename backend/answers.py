"""Which film somebody typed, for the games where a film is named and not picked: accents, "the", & and a slip or two of
the finger don't matter."""
import re
import unicodedata

ROMAN = {'ii': '2', 'iii': '3', 'iv': '4', 'vi': '6', 'vii': '7', 'viii': '8'}
NUMBERS = {'one': '1', 'two': '2', 'three': '3', 'four': '4', 'five': '5', 'six': '6', 'seven': '7', 'eight': '8', 'nine': '9', 'ten': '10'}


def norm(text):
    text = ''.join(c for c in unicodedata.normalize('NFKD', (text or '').lower()) if not unicodedata.combining(c))
    text = re.sub(r"['’‘`´.]", '', text.replace('&', ' and '))
    words = re.sub(r'[^\w]+', ' ', text).split()
    if len(words) > 1 and words[0] in ('the', 'a', 'an'):
        words = words[1:]
    return ' '.join(NUMBERS.get(w, ROMAN.get(w, w)) for w in words)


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


def find(typed, films, names=lambda f: f['names'], year=lambda f: f.get('year')):
    """The one of `films` (best known first) somebody means by `typed`, or None. A year after it says which, of two with
    one title. `names`: every title it goes by."""
    typed = (typed or '').strip()[:200]
    m = re.search(r'^(.+?)[\s(]+((?:19|20)\d\d)\)?$', typed)
    tries = [(norm(typed), None), *([(norm(m[1]), int(m[2]))] if m else [])]
    known = [(f, [norm(n) for n in names(f) if n]) for f in films]
    for said, when in tries[::-1]:
        if said and (hit := next((f for f, ns in known if said in ns and (when is None or year(f) in (when - 1, when, when + 1))), None)):
            return hit
    said, when = tries[-1]
    if not said:
        return None
    # What comes before a colon, if only one of them starts that way: "Quantumania" isn't enough, "Knives" isn't either
    fronts = [f for f in films if any(norm(re.split(r'[:–—]| - ', n)[0]) == said for n in names(f) if n and re.search(r'[:–—]| - ', n))]
    if fronts:
        return fronts[0]
    most = _allowed(said)
    number = re.findall(r'\d+', said)                              # a slip of the finger isn't another sequel
    near = [(slips(said, n, most), i) for i, (f, ns) in enumerate(known) for n in ns
            if re.findall(r'\d+', n) == number and (when is None or year(f) in (when - 1, when, when + 1))] if most else []
    best = min(near, default=None)
    return films[best[1]] if best and best[0] <= most else None
