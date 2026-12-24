"""Picture sheets for Discord, where a message shows one picture, not a row of
them: a poll question's posters and photos in a grid, numbered like its list of
answers, or the winners of a finished poll side by side. A trivia question's
too, lettered like its buttons, a quiz round's (the actors behind Who said
it's answers, once it's over), and somebody's bingo card, with the poster of the
film that filled each square.

Discord fetches a sheet from the site's public address, so its link is signed
(nobody can walk through other clubs' polls) and names what's in it: change a
nominee's picture and the link changes too. A sheet is made the first time
it's asked for and kept with the uploaded pictures."""
import hashlib
import hmac
import os
import time
from io import BytesIO

import poll_pictures

CELL, GAP = (180, 270), 8
MOST = {'q': 15, 'd': 15, 'p': 6, 'w': 24, 't': 4, 'c': 4}     # pictures on a sheet: a question's, a draft's, a poll's, its winners'; trivia's, a challenge's
LETTERS = 'ABCD'                 # what a trivia question's are marked with, instead of numbers
MAX_BYTES = 6 * 1024 * 1024
KEEP_DAYS = 45
RETRY_AFTER = 600                # seconds before a sheet with a picture missing is tried again
INK, GOLD, SHADE = (16, 14, 12), (232, 178, 72), (38, 34, 30)      # the site's dark, amber and card colors


def _sign(text):
    from app import app
    return hmac.new(app.secret_key.encode(), f'poll-sheet:{text}'.encode(), hashlib.sha256).hexdigest()[:20]


def _digest(urls, numbered, names=()):
    return hashlib.sha256('\n'.join([str(numbered), *(u or '' for u in urls), *map(str, names)]).encode()).hexdigest()[:16]


def _pictures(kind, options):
    """Each answer's picture (None where it has none)."""
    return [poll_pictures.picture(poll_pictures.clean(o.get('extra'))) for o in options[:MOST[kind]]]


def _path(what, urls, numbered, names=()):
    """A sheet's address, or None when there's too little to show: fewer than half have pictures."""
    return _address(what, urls, numbered, names) if urls and sum(1 for u in urls if u) * 2 >= len(urls) else None


def _address(what, *shown):
    name = f'{what}-{_digest(*shown)}'
    return f'/api/poll-sheets/{name}-{_sign(name)}.jpg'


def of_question(cat):
    """A question's answers, numbered like its list."""
    return _path(f'q{cat.id}', _question(cat, 'q'), True)


def _question(cat, kind):
    return _pictures(kind, [o.to_dict() for o in cat.options])


def of_poll(poll):
    """A new poll's picture: the answers of its first question that has any."""
    return next((path for c in poll.categories if (path := _path(f'p{c.id}', _question(c, 'p'), False))), None)


def of_draft(draft_id, categories):
    """The same, before it's a poll."""
    return next((path for i, c in enumerate(categories) if (path := _path(f'd{draft_id}.{i}', _pictures('d', c['options']), False))), None)


def _winners(poll):
    return [o.to_dict() for c in poll.categories for o in c.options if o.id == c.correct_option_id]


def of_winners(poll):
    return _path(f'w{poll.id}', _pictures('w', _winners(poll)), False)


def of_trivia(what, seen):
    """A trivia question's posters in a row, from how it's shown (questions.view): its answers', or the two films it's
    about. `what`: t<question>, or c<challenge>.<game>.<which question>. None for one with fewer."""
    return _path(what, *_side_by_side(what[0], seen))


def _side_by_side(kind, seen):
    """(pictures, how they're marked) for of_trivia: every one, or none and it's asked in words."""
    beside, above = seen.get('beside') or [], [p['url'] for p in seen.get('above') or ()]
    urls = _pictures(kind, [{'extra': {'poster_url': u}} for u in beside or above])
    return urls if len(urls) > 1 and all(urls) else [], LETTERS if beside else False


def _trivia(what):
    """What a trivia question's sheet has on it, as things stand now."""
    import challenges
    import questions
    import trivia
    from app import Challenge, TriviaQuestion, db
    which, *at = (int(n) for n in what[1:].split('.'))
    row = db.session.get(Challenge if at else TriviaQuestion, which)
    q = row and (challenges.made(row, *at) if at else trivia.made_of(row))
    return _side_by_side(what[0], questions.view(q)) if q else (None, None)


def of_round(r, view):
    """A quiz round's pictures, from what its player sees of it (quizzes.as_dict). Higher or lower's two films keep
    theirs once the run has gone on (r12.3: up to the third)."""
    films = [view['current'], view['next']] if view.get('next') else []
    if not films:
        return _path(f'r{r.id}', *_actors(view))
    return _path(f"r{r.id}.{len(view['history']) + 2}", *_pair(films)) if all(f['poster_url'] for f in films) else None


def _actors(view):
    """(pictures, how they're marked, names): who plays each of the characters, lettered like them, or nothing."""
    who = view.get('players') or []
    return [p['photo'] for p in who], LETTERS, [p['name'] for p in who]


def _pair(films):
    return [f['poster_url'] for f in films], False, [f['title'] for f in films]


def of_bingo(card_id, user_id, squares):
    """Somebody's bingo card, from its squares (bingo.squares_of). None until there's a poster on it: the words do."""
    shown = _bingo(squares)
    return _address(f'b{card_id}.{user_id}', *shown) if any(shown[0]) else None


def _bingo(squares):
    """(the posters, not marked, what each square says: its label, whether it's filled, and with what: said where no poster loads)"""
    film = [s.get('by') or s.get('home') or {} for s in squares]
    return ([f.get('poster_url') for f in film], False,
            [(s['label'], s['done'], f.get('title') or '') for s, f in zip(squares, film)])


def _asked(what):
    """(pictures, how they're marked, and the names to write where one doesn't load) for a sheet's name, as things stand now."""
    import json
    from app import BingoCard, Poll, PollCategory, PollDraft, QuizRound, db
    if what[0] in 'tc':
        return _trivia(what)
    kind, _, index = what[1:].partition('.')
    row = db.session.get({'q': PollCategory, 'p': PollCategory, 'd': PollDraft, 'w': Poll, 'r': QuizRound, 'b': BingoCard}[what[0]], int(kind))
    if not row:
        return None, None
    if what[0] == 'b':
        import bingo
        return _bingo(bingo.squares_of(bingo.progress(row, int(index)), posters=True))
    if what[0] in 'qp':
        return _question(row, what[0]), what[0] == 'q'
    if what[0] == 'r':
        import quizzes
        if index:
            return _pair((json.loads(row.state_json).get('chain') or [])[:int(index)][-2:])
        return _actors(quizzes.as_dict(row))
    if what[0] == 'w':
        return _pictures('w', _winners(row)), False
    cats = json.loads(row.data_json).get('categories') or []
    return (_pictures('d', cats[int(index)]['options']), False) if index and int(index) < len(cats) else (None, None)


def render(what, digest, sig):
    """The path of a sheet's file, made if need be; None if the link isn't one
    of ours, or what it showed has changed."""
    from app import app
    import media
    if not hmac.compare_digest(_sign(f'{what}-{digest}'), sig):
        return None
    folder = os.path.join(media.media_dir(app.instance_path), 'sheets')
    path = os.path.join(folder, f'{digest}.jpg')
    whole_only = lambda half: None if what[0] in 'tc' else half        # one poster missing among four would stand out
    if os.path.exists(path):
        return path
    part = f'{path}.part'
    if os.path.exists(part) and time.time() - os.path.getmtime(part) < RETRY_AFTER:
        return whole_only(part)
    urls, numbered, *names = _asked(what)
    if urls is None or _digest(urls, numbered, *names) != digest:
        return None
    os.makedirs(folder, exist_ok=True)
    _tidy(folder)
    whole, img = _card(urls, *names) if what[0] == 'b' else _draw(urls, numbered, *names)
    tmp = f'{path}.{os.getpid()}.tmp'
    img.save(tmp, 'JPEG', quality=86, optimize=True)
    if not whole:                    # a picture didn't load: good enough for a while, then tried again
        os.replace(tmp, part)
        return whole_only(part)
    os.replace(tmp, path)
    return path


def tidy():
    """Every sheet and drawing kept too long, even when nobody asks for a new one (tmdb_terms.py)."""
    from app import app
    import media
    for kind in ('sheets', 'pictures'):
        folder = os.path.join(media.media_dir(app.instance_path), kind)
        if os.path.isdir(folder):
            _tidy(folder)


def _tidy(folder):
    """Drop sheets nobody has needed made for a while (they're made again if asked for)."""
    old = time.time() - KEEP_DAYS * 86400
    for name in os.listdir(folder):
        at = os.path.join(folder, name)
        try:
            if os.path.getmtime(at) < old:
                os.remove(at)
        except OSError:
            pass


def _fetch(url):
    """A picture from the web, cropped to a cell; None if it doesn't load."""
    import enrich
    from PIL import Image, ImageOps
    try:
        r = enrich._http.get(url, timeout=8)
        r.raise_for_status()
        if len(r.content) > MAX_BYTES:
            return None
        img = Image.open(BytesIO(r.content))
        if img.width * img.height > 30_000_000:
            return None
        return ImageOps.fit(img.convert('RGB'), CELL, Image.LANCZOS, centering=(0.5, 0.3))
    except Exception as e:
        print(f'poll sheet: a picture did not load ({type(e).__name__})')
        return None


def _fetched(urls):
    return poll_pictures._gather({u: (_fetch, u) for u in set(urls) if u}, time.monotonic() + 20)


SQUARE, EDGE = (300, 162), 14                                  # a bingo card's


def _card(urls, squares):
    """(every poster loaded, a bingo card): a filled square has a gold edge and its film's poster beside what it asks for."""
    import map_pictures as m
    from PIL import Image
    found, (w, h), t = _fetched(urls), SQUARE, m.TWICE
    sheet = m._Sheet(3 * (w + GAP) - GAP + 2 * EDGE, 3 * (h + GAP) - GAP + 2 * EDGE, m.PANEL)
    for i, (url, (label, done, title)) in enumerate(zip(urls, squares)):
        x, y, wide = EDGE + (i % 3) * (w + GAP), EDGE + (i // 3) * (h + GAP), h * CELL[0] // CELL[1]
        sheet.pen.rectangle([v * t for v in (x, y, x + w, y + h)], fill=m.HOME if done else m.PANEL)
        if found.get(url):
            sheet.im.paste(found[url].resize((wide * t, h * t), Image.LANCZOS), (x * t, y * t))
        sheet.pen.rectangle([v * t for v in (x, y, x + w, y + h)], outline=m.GOLD if done else m.LINE, width=(3 if done else 1) * t)
        left, title = (wide, '') if found.get(url) else (0, title)
        lines = [(line, m.CREAM if done else m.MUTED, 'bold') for line in _wrap(sheet, label, w - left - 24, 25, 'bold')[:4]]
        lines += [(line, m.GOLD, 'body') for line in _wrap(sheet, m._plain(title), w - 24, 25, 'body')[:4 - len(lines)]]
        for n, (line, color, kind) in enumerate(lines):
            sheet.text(x + left + (w - left) / 2, y + h / 2 + (n - (len(lines) - 1) / 2) * 32, line, 25, color, kind, 'mm')
    return all(found.get(u) for u in urls if u), sheet.done()


def _wrap(sheet, text, wide, size, kind):
    lines = []
    for word in text.split():
        if lines and sheet.wide(f'{lines[-1]} {word}', size, kind) <= wide:
            lines[-1] += f' {word}'
        else:
            lines.append(word)
    return lines


def _draw(urls, numbered, names=()):
    """(every picture loaded, the sheet)."""
    from PIL import Image, ImageDraw, ImageFont
    found = _fetched(urls)
    n = len(urls)
    across = n if n <= 4 else min(n, 3 if n <= 6 else 4 if n <= 8 else 5 if n <= 15 else 6)
    down = -(-n // across)
    w, h = CELL
    sheet = Image.new('RGB', (across * (w + GAP) - GAP, down * (h + GAP) - GAP), INK)
    pen = ImageDraw.Draw(sheet)
    for i, url in enumerate(urls):
        x, y = (i % across) * (w + GAP), (i // across) * (h + GAP)
        img = found.get(url)
        if img:
            sheet.paste(img, (x, y))
        else:
            pen.rectangle((x, y, x + w - 1, y + h - 1), fill=SHADE)
            if names:
                pen.multiline_text((x + w / 2, y + h / 2), names[i].replace(' ', '\n'), fill=GOLD, font=ImageFont.load_default(size=24),
                                   anchor='mm', align='center')
        if numbered:
            r = 24
            cx, cy = x + r + 6, y + r + 6
            pen.ellipse((cx - r, cy - r, cx + r, cy + r), fill=GOLD, outline=INK, width=3)
            pen.text((cx, cy), numbered[i] if isinstance(numbered, str) else str(i + 1), fill=INK, font=ImageFont.load_default(size=30), anchor='mm')
    return all(found.get(u) for u in urls if u), sheet
