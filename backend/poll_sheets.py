"""Picture sheets for Discord, where a message shows one picture, not a row of
them: a poll question's posters and photos in a grid, numbered like its list of
answers, or the winners of a finished poll side by side. A trivia question's
too, lettered like its buttons, a quiz round's (the actors behind Who said
it's answers, once it's over), somebody's bingo card, with the poster of the
film that filled each square, a puzzle as somebody has it, and the posters of the films a post is about.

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
    if view.get('faces'):
        return _path(f"r{r.id}.{len(view['faces'])}", *_faces(view['faces']))
    if not films:
        return _path(f'r{r.id}', *_actors(view))
    return _path(f"r{r.id}.{len(view['history']) + 2}", *_pair(films)) if all(f['poster_url'] for f in films) else None


def _actors(view):
    """(pictures, how they're marked, names): who plays each of the characters, lettered like them, or nothing."""
    who = view.get('players') or []
    return [p['photo'] for p in who], LETTERS, [p['name'] for p in who]


def _faces(cast):
    return [p['photo'] for p in cast], False, [p['name'] for p in cast]


def _pair(films):
    return [f['poster_url'] for f in films], False, [f['title'] for f in films]


def of_bingo(card_id, user_id, squares, kind='b'):
    """Somebody's bingo card, from its squares: `b`, as they see it (bingo.squares_of), or `g`, as the channel does (bingo.for_channel)."""
    return _address(f'{kind}{card_id}.{user_id}', *_bingo(squares))


def drawn(address):
    """The same address, with its picture made now: an email is opened later, when the card may have moved on."""
    render(*address.rsplit('/', 1)[1].removesuffix('.jpg').split('-'))
    return address


def of_new_card(card):
    """A month's bingo card with nothing filled in yet."""
    import bingo
    return _address(f'm{card.id}', *_bingo(bingo.blank(card)))


def _bingo(squares):
    """(the posters, not marked, what each square says: its label, whether it's filled, with what (said where no poster
    loads), and whether it's on a finished line)"""
    film = [s.get('by') or s.get('home') or {} for s in squares]
    return ([f.get('poster_url') for f in film], False,
            [(s['label'], s['done'], f.get('title') or '', s['line']) for s, f in zip(squares, film)])


def _bingo_now(kind, card, user_id):
    """What a card's picture has on it, as things stand now."""
    import bingo
    from app import Group, User, db
    if kind == 'm':
        return _bingo(bingo.blank(card))
    p = bingo.progress(card, user_id)
    if kind == 'b':
        return _bingo(bingo.squares_of(p, posters=True))
    user = db.session.get(User, user_id)
    return _bingo(bingo.for_channel(db.session.get(Group, card.group_id), user, p)) if user else (None, None)


def of_puzzle(puzzle_id, game, state, code):
    """A puzzle as somebody has it: `code` is the game's own word for what to draw (its picture(), which drawn() reads)."""
    return _address(f'y{puzzle_id}.{code}', *game.drawn(state, code)) if code else None


def of_duel(challenge_id, r, i, state, code):
    """The same for two films to connect in a challenge: question `i` of its game `r`."""
    import connect
    return _address(f'u{challenge_id}.{r}.{i}.{code}', *connect.drawn(state, code))


def _duel(what):
    import challenges
    import connect
    from app import Challenge, db
    which, r, i, code = what[1:].split('.', 3)
    ch = db.session.get(Challenge, int(which))
    state = challenges.made(ch, int(r), int(i)) if ch else None
    return connect.drawn(state, code) if state and 'way' in state else (None, None)


def of_closest(c):
    """How one of Closest without going over came out: everybody's guess on a line."""
    return _address(f'l{c.id}', *_closest(c))


def _closest(c):
    import closest
    return ([], ('line', *closest.pins(c))) if c and c.status == 'done' else (None, None)


def _puzzle(what):
    import json
    import puzzles
    from app import Puzzle, db
    which, _, code = what[1:].partition('.')
    row = db.session.get(Puzzle, int(which))
    return puzzles.GAMES[row.kind].drawn(json.loads(row.state_json), code) if row else (None, None)


FILMS = 5                        # posters in a row under a post about several films


def of_films(ids):
    """The posters of the films (their ids, in order) a post is about, for beside its words or under them: {sheet: a row
    of them, poster_url: the one, if only one has one}."""
    from app import Movie
    rows = {m.id: m for m in Movie.query.filter(Movie.id.in_({i for i in ids if i}))}
    movies = [rows[i] for i in dict.fromkeys(ids) if i in rows and rows[i].poster_url][:FILMS]
    many = len(movies) > 1
    return {'sheet': _address('f' + '.'.join(str(m.id) for m in movies), *_films(movies)) if many else None,
            'poster_url': movies[0].poster_url if movies and not many else None}


def _films(movies):
    return [m.poster_url for m in movies], False, [m.title for m in movies]


def _asked(what):
    """(pictures, how they're marked, and the names to write where one doesn't load) for a sheet's name, as things stand now."""
    import json
    from app import BingoCard, Closest, Movie, Poll, PollCategory, PollDraft, QuizRound, db
    if what[0] in 'tc':
        return _trivia(what)
    if what[0] == 'y':
        return _puzzle(what)
    if what[0] == 'u':
        return _duel(what)
    if what[0] == 'l':
        return _closest(db.session.get(Closest, int(what[1:])))
    if what[0] == 'f':
        found = [db.session.get(Movie, int(i)) for i in what[1:].split('.')]
        return _films(found) if all(found) else (None, None)
    kind, _, index = what[1:].partition('.')
    row = db.session.get({'q': PollCategory, 'p': PollCategory, 'd': PollDraft, 'w': Poll, 'r': QuizRound}.get(what[0], BingoCard), int(kind))
    if not row:
        return None, None
    if what[0] in 'bgm':
        return _bingo_now(what[0], row, int(index or 0))
    if what[0] in 'qp':
        return _question(row, what[0]), what[0] == 'q'
    if what[0] == 'r':
        import quizzes
        if index:
            state = json.loads(row.state_json)
            return _faces(state['faces'][:int(index)]) if state.get('faces') else _pair((state.get('chain') or [])[:int(index)][-2:])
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
        return whole_only(part) if os.path.exists(part) else None                      # as it was, if a poster didn't load then
    os.makedirs(folder, exist_ok=True)
    _tidy(folder)
    whole, img = (_card(urls, *names) if what[0] in 'bgm' else DRAWN[numbered[0]](urls, *numbered[1:], *names) if isinstance(numbered, tuple)
                  else _draw(urls, numbered, *names, across=len(urls) if what[0] == 'f' else 4 if isinstance(numbered, list) else None))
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


def _fetch(url, size=CELL):
    """A picture from the web, cropped to a cell (or another `size`); None if it doesn't load."""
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
        return ImageOps.fit(img.convert('RGB'), size, Image.LANCZOS, centering=(0.5, 0.3))
    except Exception as e:
        print(f'poll sheet: a picture did not load ({type(e).__name__})')
        return None


def _fetched(urls):
    return poll_pictures._gather({u: (_fetch, u) for u in set(urls) if u}, time.monotonic() + 20)


SQUARE, EDGE = (300, 162), 14                                  # a bingo card's


def _card(urls, squares):
    """(every poster loaded, a bingo card), as the site draws it (.bingo-cell): a filled square has a dashed gold edge and its
    film's poster beside what it asks for, and one on a finished line a solid edge and a soft gold tint."""
    import map_pictures as m
    from PIL import Image, ImageDraw
    found, (w, h), t = _fetched(urls), SQUARE, m.TWICE
    sheet = m._Sheet(3 * (w + GAP) - GAP + 2 * EDGE, 3 * (h + GAP) - GAP + 2 * EDGE, m.PANEL)
    for i, (url, (label, done, title, line)) in enumerate(zip(urls, squares)):
        x, y, wide = EDGE + (i % 3) * (w + GAP), EDGE + (i // 3) * (h + GAP), h * CELL[0] // CELL[1]
        box = [v * t for v in (x, y, x + w, y + h)]
        sheet.pen.rounded_rectangle(box, CORNER * t, fill=_tint(LINE_TINT if line else DONE_TINT if done else 0))
        if found.get(url):
            corners = Image.new('L', (wide * t, h * t))
            ImageDraw.Draw(corners).rounded_rectangle((0, 0, wide * t - 1, h * t), CORNER * t, fill=255, corners=(True, False, False, True))
            sheet.im.paste(found[url].resize((wide * t, h * t), Image.LANCZOS), (x * t, y * t), corners)
        if done and not line:
            _dashed(sheet.pen, box, CORNER * t, _tint(.75), 2 * t)
        else:
            sheet.pen.rounded_rectangle(box, CORNER * t, outline=m.GOLD if line else _tint(.25), width=(3 if line else 1) * t)
        left, title = (wide, '') if found.get(url) else (0, title)
        lines = [(words, m.CREAM if done else m.MUTED, 'bold') for words in _wrap(sheet, label, w - left - 24, 25, 'bold')[:4]]
        lines += [(words, m.GOLD, 'body') for words in _wrap(sheet, m._plain(title), w - 24, 25, 'body')[:4 - len(lines)]]
        for n, (words, color, kind) in enumerate(lines):
            sheet.text(x + left + (w - left) / 2, y + h / 2 + (n - (len(lines) - 1) / 2) * 32, words, 25, color, kind, 'mm')
    return all(found.get(u) for u in urls if u), sheet.done()


DONE_TINT, LINE_TINT = .05, .18           # how much gold is in a filled square, and in one on a finished line
CORNER = 20                               # a square's rounded corners, like the little cards' on the site


def _tint(gold):
    """The card's own color with some gold in it (0 to 1)."""
    import map_pictures as m
    from PIL import ImageColor
    return tuple(round(a + (b - a) * gold) for a, b in zip(ImageColor.getrgb(m.PANEL), ImageColor.getrgb(m.GOLD)))


def _dashed(pen, box, r, color, width, dash=20, gap=12):
    """A rounded rectangle's edge in dashes: solid round the corners, whole dashes between them."""
    x0, y0, x1, y1 = box
    for cx, cy, turn in ((x0 + r, y0 + r, 180), (x1 - r, y0 + r, 270), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90)):
        pen.arc((cx - r, cy - r, cx + r, cy + r), turn, turn + 90, fill=color, width=width)
    for start, end, bar in ((x0 + r, x1 - r, lambda a, b: [(a, y0, b, y0 + width - 1), (a, y1 - width + 1, b, y1)]),
                            (y0 + r, y1 - r, lambda a, b: [(x0, a, x0 + width - 1, b), (x1 - width + 1, a, x1, b)])):
        n = max(1, round((end - start - gap) / (dash + gap)))
        long = (end - start - gap * (n + 1)) / n                          # n dashes with a gap at each end
        for i in range(n):
            a = start + gap + i * (long + gap)
            for part in bar(a, a + long):
                pen.rectangle(part, fill=color)


def _wrap(sheet, text, wide, size, kind):
    lines = []
    for word in text.split():
        if lines and sheet.wide(f'{lines[-1]} {word}', size, kind) <= wide:
            lines[-1] += f' {word}'
        else:
            lines.append(word)
    return lines


# (DRAWN, under _draw, says which of the day's puzzles draws what)
SHAFT, FLOOR = 74, 104                    # the lift's shaft, and how high a floor is


def _lift(urls, at, spots):
    """(every poster loaded, the old cinema's floors under the street), as the site draws it: the lift on floor `at` (None:
    the street), and each film's poster on its floor. `spots`: a (floor, title) for each poster."""
    import deep_cuts
    import map_pictures as m
    from PIL import Image
    found, floors, t = _fetched(urls), deep_cuts.FLOORS, m.TWICE
    at, wide = 0 if at is None else at + 1, (FLOOR - 16) * CELL[0] // CELL[1]
    sheet = m._Sheet(760, (len(floors) + 1) * FLOOR, m.PANEL)
    box = lambda x0, y0, x1, y1: [v * t for v in (x0, y0, x1, y1)]
    for i, name, pay in [(0, 'Street', ''), *((n, f[0], str(f[2])) for n, f in enumerate(floors, 1))]:
        y, here = i * FLOOR, i == at
        sheet.pen.rectangle(box(SHAFT, y, 760, y + FLOOR), fill=_dark(i))
        sheet.pen.line(box(SHAFT, y + FLOOR, 760, y + FLOOR), fill=_tint(.2), width=t)
        sheet.text(SHAFT + 22, y + FLOOR / 2, name, 30, m.GOLD if here else m.CREAM if i else m.MUTED, 'bold' if here else 'body', 'lm')
        sheet.text(738, y + FLOOR / 2, pay, 28, m.GOLD if here else m.MUTED, 'bold' if here else 'body', 'rm')
        x = 738 - 70
        for url, (floor, _) in reversed(list(zip(urls, spots))):
            if floor + 1 == i and found.get(url):
                x -= wide + 6
                sheet.im.paste(found[url].resize((wide * t, (FLOOR - 16) * t), Image.LANCZOS), (x * t, (y + 8) * t))
    sheet.pen.rounded_rectangle(box(6, 6, SHAFT - 10, sheet.h - 6), 10 * t, fill=INK, outline=_tint(.4), width=t)
    sheet.pen.rounded_rectangle(box(12, at * FLOOR + 12, SHAFT - 16, (at + 1) * FLOOR - 12), 8 * t, fill=m.GOLD)
    sheet.pen.line(box((SHAFT - 4) / 2, at * FLOOR + 20, (SHAFT - 4) / 2, (at + 1) * FLOOR - 20), fill=INK, width=2 * t)
    return all(found.get(u) for u in urls if u), sheet.done()


def _strip(urls, spots):
    """(every poster loaded, a strip of film with these on it, first to last), five to a row. `spots`: each one's (year,
    whether it was put in the wrong place)."""
    import map_pictures as m
    from PIL import Image
    found, t, (w, h), rows = _fetched(urls), m.TWICE, (140, 210), -(-len(urls) // 5)
    high, box = h + 92, lambda *v: [x * t for x in v]
    sheet = m._Sheet(5 * (w + 10) + 10, rows * (high + 10), m.PANEL)
    for r in range(rows):
        y = r * (high + 10)
        sheet.pen.rectangle(box(0, y, sheet.w, y + high), fill=INK)
        for x in range(8, sheet.w, 26):                                                # its holes
            for edge in (y + 7, y + high - 17):
                sheet.pen.rounded_rectangle(box(x, edge, x + 13, edge + 10), 2 * t, fill=m.PANEL)
    for i, (url, (year, missed)) in enumerate(zip(urls, spots)):
        x, y = 10 + (i % 5) * (w + 10), (i // 5) * (high + 10) + 24
        if found.get(url):
            sheet.im.paste(found[url].resize((w * t, h * t), Image.LANCZOS), (x * t, y * t))
        else:
            sheet.pen.rectangle(box(x, y, x + w, y + h), fill=SHADE)
        sheet.text(x + w / 2, y + h + 22, str(year), 30, m.MUTED if missed else m.GOLD, 'bold', 'mm')
    return all(found.get(u) for u in urls if u), sheet.done()


def _board(urls, out, bulbs, words):
    """(True, a marquee): a title in letters, '_' for one that's dark, and a row of bulbs with `out` of them out."""
    import map_pictures as m
    t, cell, gap = m.TWICE, 58, 7
    lines = [[]]                                                                       # words to a line, twelve letters at most
    for word in words:
        if lines[-1] and sum(len(x) + 1 for x in lines[-1]) + len(word) > 12:
            lines.append([])
        lines[-1].append(word)
    sheet, box = m._Sheet(820, 96 + len(lines) * 98, INK), lambda *v: [x * t for x in v]
    sheet.pen.rounded_rectangle(box(8, 8, 812, sheet.h - 8), 14 * t, fill=m.PANEL, outline=m.GOLD, width=3 * t)
    for i in range(bulbs):
        lit = i < bulbs - out
        x = 820 / 2 + (i - (bulbs - 1) / 2) * 52
        sheet.pen.ellipse(box(x - 13, 32, x + 13, 58), fill=m.GOLD if lit else INK, outline=m.GOLD if lit else _tint(.3), width=2 * t)
    for n, line in enumerate(lines):
        letters = list(' '.join(line))
        wide = [cell * .5 if c == ' ' else cell * .45 if not (c == '_' or c.isalnum()) else cell for c in letters]
        shrink = min(1, 780 / (sum(wide) + gap * len(wide)))
        x, y = 410 - (sum(wide) + gap * (len(wide) - 1)) * shrink / 2, 82 + n * 98
        for c, w in zip(letters, wide):
            w *= shrink
            if c == '_' or c.isalnum():
                sheet.pen.rounded_rectangle(box(x, y, x + w, y + 78), 6 * t, fill=m.CREAM if c != '_' else INK, outline=_tint(.4), width=t)
            if c not in '_ ':
                sheet.text(x + w / 2, y + 39, c, 46 * shrink, INK if c.isalnum() else m.CREAM, 'bold', 'mm')
            x += w + gap * shrink
    return True, sheet.done()


def _grid(urls, said):
    """(every picture loaded, the grid): three people's photos down the side, what's asked along the top, and a poster in each
    square that's filled, or its number. `urls`: nine posters and three photos; `said`: three things, three names, nine titles."""
    import map_pictures as m
    from PIL import Image
    found, t, (w, h), side, top = _fetched(urls), m.TWICE, (180, 200), 170, 70
    sheet, box = m._Sheet(side + 3 * (w + GAP), top + 3 * (h + GAP), m.PANEL), lambda *v: [x * t for x in v]
    cols, names, titles = said[:3], said[3:6], said[6:]

    def words(text, x, y, wide, size, color, most=3):
        lines = _wrap(sheet, m._plain(text), wide, size, 'bold')[:most]
        for n, line in enumerate(lines):
            sheet.text(x, y + (n - (len(lines) - 1) / 2) * size * 1.2, line, size, color, 'bold', 'mm')

    def put(url, x, y, wide, high):
        from PIL import ImageOps
        sheet.im.paste(ImageOps.fit(found[url], (wide * t, high * t), Image.LANCZOS, centering=(.5, .2)), (x * t, y * t))
    for n, thing in enumerate(cols):
        words(thing, side + n * (w + GAP) + w / 2, top / 2, w - 6, 23, m.GOLD, 2)
    for n, name in enumerate(names):
        y, face = top + n * (h + GAP), urls[9 + n]
        if found.get(face):
            put(face, 26, y + 4, 112, 140)
        words(name, side / 2 - 3, y + (172 if found.get(face) else h / 2), side - 14, 20, m.CREAM, 2)
    for n in range(9):
        x, y = side + (n % 3) * (w + GAP), top + (n // 3) * (h + GAP)
        sheet.pen.rounded_rectangle(box(x, y, x + w, y + h), 10 * t, fill=INK, outline=_tint(.3), width=t)
        if found.get(urls[n]):
            put(urls[n], x, y, w, h)
        elif titles[n]:
            words(titles[n], x + w / 2, y + h / 2, w - 16, 22, m.CREAM)
        else:
            sheet.text(x + w / 2, y + h / 2, str(n + 1), 60, _tint(.45), 'bold', 'mm')
    return all(found.get(u) for u in urls if u), sheet.done()


def _dark(i):
    """A floor's color: the further down, the darker."""
    import map_pictures as m
    from PIL import ImageColor
    return tuple(round(a + (b - a) * max(0, i - 1) / 5) for a, b in zip(ImageColor.getrgb(m.PANEL), INK))


def _draw(urls, numbered, names=(), across=None):
    """(every picture loaded, the sheet). `across`: how many side by side, where it isn't by how many there are. `numbered`:
    False, True (1, 2, 3…), or what each is marked with; a list of them is a little larger, for a sheet of many on a phone."""
    from PIL import Image, ImageDraw, ImageFont
    found = _fetched(urls)
    n = len(urls)
    across = across or (n if n <= 4 else min(n, 3 if n <= 6 else 4 if n <= 8 else 5 if n <= 15 else 6))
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
            r = 28 if isinstance(numbered, list) else 24
            cx, cy = x + r + 6, y + r + 6
            pen.ellipse((cx - r, cy - r, cx + r, cy + r), fill=GOLD, outline=INK, width=3)
            pen.text((cx, cy), str(i + 1) if numbered is True else str(numbered[i]), fill=INK, font=ImageFont.load_default(size=r * 5 // 4), anchor='mm')
    return all(found.get(u) for u in urls if u), sheet


def _line(urls, made, made_says, said):
    """(True, a line with a pin for every guess, and where the film really came in): `said` is closest.pins(). A name or an
    amount with no room for it is left off, never the pin."""
    import math
    import map_pictures as m
    t, sheet, axis = m.TWICE, m._Sheet(820, 300, m.PANEL), 208
    lows, highs = min(made, *(s[0] for s in said)), max(made, *(s[0] for s in said))
    lo, hi = math.log(lows / 1.25), math.log(highs * 1.25)                             # (money has no other scale)
    at = lambda n: 60 + 700 * (math.log(n) - lo) / (hi - lo)
    box = lambda *v: [round(x * t) for x in v]
    sheet.pen.rectangle(box(at(made), 0, 820, axis), fill=INK)
    sheet.pen.line(box(40, axis, 780, axis), fill=_tint(.5), width=3 * t)
    sheet.pen.line(box(at(made), 0, at(made), axis + 26), fill=m.GOLD, width=3 * t)
    placed, rows, end = [], {y: [] for y in (162, 122, 82, 42)}, at(made)                          # (each row of names: what's taken along it)
    for amount, words, who, won in sorted(said, key=lambda s: (not s[3], abs(math.log(s[0] / made)))):       # whoever won first, then the ones nearest
        x, text, color = at(amount), f'{who} {words}' if who else words, m.GOLD if won else m.MUTED if amount > made else m.CREAM
        half = sheet.wide(text, 25, 'bold' if won else 'body') / 2
        mid = min(max(x, end + 12 + half), 810 - half) if amount > made else max(min(x, end - 12 - half), 10 + half)        # on its own side of the line
        row = next((y for y, taken in rows.items() if (won or abs(mid - x) <= half + 16) and all(mid + half + 12 < lo_ or mid - half - 12 > hi_ for lo_, hi_ in taken)), None)
        if row:
            rows[row].append((mid - half, mid + half))
            placed.append((mid, half, row, text, color, won))
            sheet.pen.line(box(x, row, x, axis), fill=m.GOLD if won else _tint(.3), width=t)
    for mid, half, row, text, color, won in placed:                                    # (over the pins' stems, which may pass behind)
        sheet.pen.rectangle(box(mid - half - 5, row - 17, mid + half + 5, row + 17), fill=INK if mid > end else m.PANEL)
        sheet.text(mid, row, text, 25, color, 'bold' if won else 'body', 'mm')
    for amount, words, who, won in said:
        sheet.dot(at(amount), axis, 9 if won else 7, m.GOLD if won else m.MUTED if amount > made else m.CREAM)
    wide = sheet.wide(f'It made {made_says}', 30, 'bold') / 2
    sheet.text(min(max(at(made), wide + 12), 808 - wide), axis + 54, f'It made {made_says}', 30, m.GOLD, 'bold', 'mm')
    return True, sheet.done()


DRAWN = {'line': _line, 'lift': _lift, 'strip': _strip, 'board': _board, 'grid': _grid, 'row': lambda urls, names: _draw(urls, False, names, across=len(urls))}
