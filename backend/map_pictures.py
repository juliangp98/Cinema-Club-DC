"""The theatre map as pictures, for where the site's own can't go: in Discord (a key changing hands, the
whole map, the month's card, the year's line for everyone, somebody's own month), and the cards on the site, to save or send on. Everything
on them comes from theatre_map.py, recaps.py and person_recaps.py; this only draws, at twice the size and scaled down, so edges are smooth.
A tournament's bracket is drawn with the same pen (bracket_pictures.py).

A picture is made the first time it's asked for and kept with the uploaded ones, under what's on
it: when that changes, it's a new picture. Lettering is the site's (backend/fonts); without those
files it's Pillow's own plain one.
"""
import hashlib
import json
import math
import os
import re
import time
from functools import lru_cache
from pathlib import Path

import map_shapes
import theatre_map

VERSION = 4                      # what a picture looks like: a change here makes them all again
TWICE = 2
# The site's colors (index.css)
BG, RAY, HOME, WATER, PANEL = '#270910', '#2f0e17', '#4a1723', '#28535c', '#1f070c'
GOLD, LINE, CREAM, PARCHMENT, MUTED, INK = '#dcb15c', '#8f6a36', '#f5ecd7', '#ead6b0', '#d3b8ad', '#22090f'
NOBODY = '#8d6a60'               # a theatre whose key nobody has
FONTS = {'deco': ('Limelight-Regular.ttf', None), 'body': ('DMSans.ttf', 500), 'bold': ('DMSans.ttf', 700)}


@lru_cache(maxsize=64)
def _font(kind, size):
    from PIL import ImageFont
    name, weight = FONTS[kind]
    path = Path(__file__).resolve().parent / 'fonts' / name
    if not path.exists():
        return ImageFont.load_default(size=size)
    font = ImageFont.truetype(str(path), size)
    if weight:
        font.set_variation_by_axes([min(max(size / TWICE, 9), 40), weight])       # (optical size, weight)
    return font


def _plain(text):
    """Without what the lettering hasn't got: emojis would be empty boxes."""
    return re.sub(r'\s+', ' ', re.sub('[\u2190-\u2bff\ufe00-\ufe0f\u200d\U0001f000-\U0010ffff]', '', text or '')).strip()


# ─── Colors for initials, as ui/Avatar.jsx picks them ─────────────────────────

def _light(rgb):
    lin = [v / 12.92 if v <= .03928 else ((v + .055) / 1.055) ** 2.4 for v in (c / 255 for c in rgb)]
    return .2126 * lin[0] + .7152 * lin[1] + .0722 * lin[2]


def face(user):
    """(a person's color, the color their initials read on it, their initials)."""
    found = re.fullmatch(r'#?([0-9a-fA-F]{6})', user.get('avatar_color') or GOLD)
    rgb = tuple(int((found[1] if found else GOLD[1:])[i:i + 2], 16) for i in (0, 2, 4))
    ink = INK
    if (_light(rgb) + .05) / .0549 < 4.5:
        ink = CREAM
        while .885 / (_light(rgb) + .05) < 4.5:
            rgb = tuple(round(c * .9) for c in rgb)
    return '#%02x%02x%02x' % rgb, ink, (_plain(user['name']) or '?')[:2].upper()


# ─── The map ──────────────────────────────────────────────────────────────────

class _Sheet:
    """A picture being drawn: everything is given at its final size."""
    def __init__(self, w, h, color=BG):
        from PIL import Image, ImageDraw
        self.w, self.h = w, h
        self.im = Image.new('RGB', (w * TWICE, h * TWICE), color)
        self.pen = ImageDraw.Draw(self.im)

    def text(self, x, y, text, size, color=CREAM, kind='body', anchor='la', halo=0):
        self.pen.text((x * TWICE, y * TWICE), text, fill=color, font=_font(kind, round(size * TWICE)), anchor=anchor,
                      stroke_width=round(halo * TWICE), stroke_fill=BG if halo else None)

    def wide(self, text, size, kind='body'):
        return _font(kind, round(size * TWICE)).getlength(text) / TWICE

    def dot(self, x, y, r, color, edge=BG, edge_wide=2.5):
        for radius, c in ((r + edge_wide, edge), (r, color)):
            self.pen.ellipse([(v + d * radius) * TWICE for d in (-1, 1) for v in (x, y)], fill=c)

    def done(self):
        from PIL import Image
        return self.im.resize((self.w, self.h), Image.LANCZOS)


def _outlines(sheet, city, view, top=0):
    """The city's outlines on a sheet: `view` is (x, y, width) in the map's units, filling the sheet's
    width. Returns what turns a place on the map into one on the sheet."""
    k = sheet.w / view[2]
    at = lambda x, y: ((x - view[0]) * k, top + (y - view[1]) * k)
    big = lambda flat: [tuple(v * TWICE for v in at(*p)) for p in zip(flat[::2], flat[1::2])]
    shape = map_shapes.of(city) or {}
    _sunburst(sheet, sheet.h * .56)
    for flat in shape.get('home', ()):
        points = big(flat)
        sheet.pen.polygon(points, fill=HOME)
        sheet.pen.line(points + points[:1], fill=LINE, width=TWICE * 2)
    for flat in shape.get('water', ()):
        sheet.pen.polygon(big(flat), fill=WATER)
    for flat in shape.get('ring', ()):
        _dotted(sheet, [at(*p) for p in zip(flat[::2], flat[1::2])])
    return at, k


def _sunburst(sheet, cy):
    """The site's, from the middle of the sheet, that far down."""
    cx, far = sheet.w / 2, sheet.w + sheet.h
    for i in range(0, 72, 2):
        a, b = (math.radians(5 * j) for j in (i, i + 1))
        sheet.pen.polygon([(cx * TWICE, cy * TWICE), *((TWICE * (cx + far * math.cos(t)), TWICE * (cy + far * math.sin(t))) for t in (a, b))], fill=RAY)


def _dotted(sheet, points, gap=9, r=1.1):
    left = 0
    for (ax, ay), (bx, by) in zip(points, points[1:] + points[:1]):
        long = math.hypot(bx - ax, by - ay)
        while left < long:
            x, y = ax + (bx - ax) * left / long, ay + (by - ay) * left / long
            sheet.pen.ellipse([v * TWICE for v in (x - r, y - r, x + r, y + r)], fill=LINE)
            left += gap
        left -= long


def _bubbles(sheet, m, view, at, k, people, size, chosen=None, bottom=None, one=None):
    """Each theatre, in the color of whoever holds its key (or how many visits it's had). The ones somebody's
    been to have their names, big enough to read in a chat, on whichever side of them is free. In a crowd the
    bubbles, then the names, are smaller, until no name's covered. `bottom`: where the map stops on the sheet.
    `one`: it's this person's own map, all in their color, with how many times they went."""
    tries, high = [], ((bottom or sheet.h) - at(0, view[1])[1]) / k
    for name, small in ((size, 1), (size, .85), (size, .7), (size * .9, .7), (size * .9, .55), (size * .8, .55)):
        on = [{**t, 'r': {'who': t['r']['who'] * small}, 'x': t['x'] - view[0], 'y': t['y'] - view[1]} for t in m['theatres'] if not t['off']]
        covered = theatre_map.name_sides(on, sheet.w / k, high, name * 1.25 / k, [t for t in on if t.get('visits')],
                                         lambda label: (sheet.wide(_plain(label), name) + 8) / k)
        tries.append((covered, len(tries), name, on))
        if not covered:
            break
    _, _, size, on = min(tries)
    names = []
    for t in sorted(on, key=lambda t: -t['r']['who']):
        x, y = at(t['x'] + view[0], t['y'] + view[1])
        r, picked = t['r']['who'] * k, t['slug'] == chosen
        color, ink, letters = (face(people[t['key']]) if t['key'] in people else
                               (*(face(one)[:2] if one else (NOBODY, INK)), str(t['visits']) if t.get('visits') else ''))
        if picked:
            sheet.dot(x, y, r + 11, '#6b4148', edge_wide=0)
        sheet.dot(x, y, r, color, *((CREAM, 4) if picked else ()))
        if letters:
            sheet.text(x, y, letters, r * .8, ink, 'bold', 'mm')
        if t.get('visits'):
            gap = r + 9 + (9 if picked else 0)
            dx, dy, anchor = {'right': (gap, 0, 'lm'), 'left': (-gap, 0, 'rm'), 'under': (0, gap, 'ma'), 'over': (0, -gap, 'md')}[t['side']]
            names.append((x + dx, y + dy, _plain(t['label']), size, CREAM, 'bold' if picked else 'body', anchor, 4))
    for name in names:                                       # (over every bubble)
        sheet.text(*name)


def only(m):
    """Just what's drawn of theatre_map.of_club, so the picture is a new one only when that changes."""
    return {'city': m['city'], 'size': m['size'], 'people': m['people'],
            'theatres': [{**{k: t[k] for k in ('slug', 'label', 'x', 'y', 'off', 'visits', 'key')}, 'r': {'who': t['r']['who']}} for t in m['theatres']]}


def whole(m):
    """The club's map, theatre by theatre (theatre_map.of_club)."""
    w, h = m['size']
    sheet = _Sheet(1100, round(1100 * h / w))
    view = (0, 0, w)
    at, k = _outlines(sheet, m['city'], view)
    _bubbles(sheet, m, view, at, k, m['people'], 27)
    _off_the_map(sheet, m)
    return sheet.done()


def _off_the_map(sheet, m, size=24):
    """Theatres it doesn't reach, at its edge: "← Udvar-Hazy, 2 visits"."""
    y = {}
    for t in m['theatres']:
        if t['off'] and t.get('visits'):
            text = f"{_plain(t['label'])}, {t['visits']} visit{'' if t['visits'] == 1 else 's'}"
            long, right = sheet.wide(text, size) + 58, t['off'] == 'right'
            top = min(max(t['y'] / m['size'][1] * sheet.h - 23, y.get(right, 14)), sheet.h - 60)
            y[right] = top + 56
            x = sheet.w - 14 - long if right else 14
            sheet.pen.rounded_rectangle([v * TWICE for v in (x, top, x + long, top + 46)], 23 * TWICE, fill=PANEL, outline=LINE, width=TWICE)
            tip, mid = (x + long - 16, top + 23) if right else (x + 16, top + 23), -1 if right else 1
            sheet.pen.polygon([(tip[0] * TWICE, tip[1] * TWICE), ((tip[0] + 10 * mid) * TWICE, (tip[1] - 8) * TWICE), ((tip[0] + 10 * mid) * TWICE, (tip[1] + 8) * TWICE)], fill=GOLD)
            sheet.text(x + (20 if right else 36), top + 23, text, size, CREAM, 'body', 'lm')


def _around(m, theatres, wide, shape, least=900, pad=170):
    """The part of the map with these theatres in it: (x, y, width), `shape` its width to its height. Wider than
    the map if it's too low a strip for all of them."""
    w, h = m['size']
    top, bottom = _rows(theatres) or (h / 2, h / 2)
    xs, ys = [t['x'] for t in theatres] or [w / 2], [t['y'] for t in theatres] or [h / 2]
    across = min(max(max(xs) - min(xs) + 2 * pad, (max(ys) - min(ys) + 2 * pad) * shape, least), max(w * 1.05, (bottom - top) * shape), wide or w * 2)
    x, y = (max(xs) + min(xs)) / 2 - across / 2, (top + bottom) / 2 - across / shape / 2
    return min(max(x, 0), max(w - across, 0)), min(max(y, 0), max(h - across / shape, 0)), across


def _rows(theatres):
    """How far up and down the map they go, bubbles and all."""
    return theatres and (min(t['y'] - t['r']['who'] for t in theatres) - 20, max(t['y'] + t['r']['who'] for t in theatres) + 20)


def key(m, slug):
    """One theatre on the club's map: its key has just changed hands (None: nobody we can show has it)."""
    t = next((t for t in m['theatres'] if t['slug'] == slug), None)
    if not t or t['off'] or not t['key']:
        return None
    sheet = _Sheet(1000, 520)
    view = _around(m, [t], 1100, 1000 / 520, 1100)
    at, k = _outlines(sheet, m['city'], view)
    _bubbles(sheet, m, view, at, k, m['people'], 30, chosen=slug)
    return sheet.done()


# ─── The month's card, and the year's ─────────────────────────────────────────

BESIDE = 6                       # lines that go beside how many films there were
SIZES = ((33, 40, 24), (30, 36, 15))      # (the lettering, a line to the next, one thing to the next): the smaller, where there's a lot to say


def _double(sheet, y):
    for at in (y, y + 6):
        sheet.pen.line([v * TWICE for v in (0, at, 1080, at)], fill=LINE, width=TWICE)


def _map_between(sheet, m, seen, top, bottom, one=None):
    """The map with these theatres in it, across the sheet from under the title (it fades in) down to a double line. Whatever goes above or
    below it is drawn after."""
    view = _around(m, seen, None, 1080 / (bottom - top))
    at, k = _outlines(sheet, m['city'], view, top=top)
    _between(sheet, top, bottom, lambda: _bubbles(sheet, m, view, at, k, m.get('people') or {}, 28, bottom=bottom, one=one))


def _between(sheet, top, bottom, on_it=None):
    """What's drawn so far is only from `top`, where it fades in, down to a double line. `on_it`: draws what the fade doesn't cover."""
    from PIL import Image
    shade = Image.linear_gradient('L').resize((1080 * TWICE, 150 * TWICE)).point(lambda v: 255 - v)
    sheet.im.paste(PANEL, (0, 0, 1080 * TWICE, top * TWICE))
    sheet.im.paste(PANEL, (0, top * TWICE), shade)
    if on_it:
        on_it()
    sheet.im.paste(PANEL, (0, bottom * TWICE, 1080 * TWICE, sheet.h * TWICE))
    _double(sheet, bottom)


def _as_rows(sheet, lines, wide, size):
    """([(what, which in two lines at most)], how high they are), at one of SIZES."""
    lettering, step, gap = size
    rows = [(what, _wrap(sheet, _plain(which), wide, lettering)) for what, which in lines]
    return rows, sum(gap + step * len(which) for _, which in rows)


def _list(sheet, rows, x, y, labels, size):
    lettering, step, gap = size
    for what, which in rows:
        sheet.text(x, y, what, lettering - 3, MUTED)
        for i, line in enumerate(which):
            sheet.text(x + labels, y + step * i - 2, line, lettering, CREAM, 'bold')
        y += gap + step * len(which)


def _number_beside(sheet, x, wide, middle, number, under):
    """How many, big, to the left of the lines, with a short line or two under it."""
    big = 180 if len(number) < 3 else 130
    middle -= 24 if len(under) > 1 else 0
    sheet.text(x, middle - 26, number, big, CREAM, 'deco', 'lm')
    small = min(_fits(sheet, line, wide, 33) for line in under)
    for i, line in enumerate(under):
        sheet.text(x, middle + big * .42 + 40 * i, line, small, PARCHMENT)


def _number_on_top(sheet, x, number, under):
    """…or up beside the title, where the lines have the whole width."""
    sheet.text(x, 40, number, 110, CREAM, 'deco', 'ra')
    for i, line in enumerate(under):
        sheet.text(x, 156 + 38 * i, line, 31, PARCHMENT, anchor='ra')


def card(c):
    """recaps.of, as a picture."""
    edge, col, labels = 64, 300, 190
    full = len(c['lines']) > BESIDE                                       # a year's: the number goes up beside the title, and they have the whole width
    if full:
        col, labels = 0, 250
    sheet = _Sheet(1080, 1350, PANEL)
    m, seen = c['map'], [t for t in c['map']['theatres'] if not t['off']]
    top, bottom = _rows(seen) or (0, 0)
    for size in SIZES:                                                    # smaller, if the map would be too low for everywhere they went
        rows, long = _as_rows(sheet, c['lines'], 1080 - 2 * edge - col - labels, size)
        tall = max(long, 0 if full else 260) + 100
        if not m['size'] or (bottom - top) * 1080 / (m['size'][0] * 1.05) <= 1350 - tall - 230:
            break
    if m['size']:
        _map_between(sheet, m, seen, 230, 1350 - tall)
    club = _wrap(sheet, _plain(c['club']), 1080 - 2 * edge, 34)[0]
    sheet.text(edge, 56, club, 34, PARCHMENT)
    sheet.text(edge, 104, c['title'], 140, GOLD, 'deco')
    top = 1350 - tall + 50
    number = str(c['films'])
    films = f"film{'' if c['films'] == 1 else 's'}" + (f" since {c['since']}" if c.get('since') else '')
    together = f"{c['together']} together" if c['together'] else ''
    if full:
        _number_on_top(sheet, 1080 - edge, number, (films, together))
    else:
        _number_beside(sheet, edge, col - 34, top + (tall - 100) / 2, number, [films, together] if c.get('since') else [', '.join(t for t in (films, together) if t)])
    _list(sheet, rows, edge + col, top + max(0, (tall - 100 - long) / 2) + 6, labels, size)
    return sheet.done()


POSTERS = 6                      # seconds the posters have, all of them together: the bot is waiting


# ─── Somebody's own ───────────────────────────────────────────────────────────

HEAD, FACE, NAMED_AT = 262, 38, 162        # where the title ends; how big their face is, and where their name starts
STRIP, LEAST_MAP, IN_A_ROW = (120, 180, 18), 420, 5      # a poster under the map (wide, high, the gap), the lowest a map may be, and the posters in a row without one


def person(c):
    """person_recaps.of, as a picture: the club's card, with their name and face on it, their own visits on the map, and a few of the posters
    under it. Films they only saw at home have no map: then the posters are where it would be."""
    import poll_pictures
    import poll_sheets
    edge, m = 64, c['map']
    few = c['listed'] if m else []                                        # (each has its own poster by it: no strip of them)
    lines, full = c['lines'][len(few):], len(c['lines']) > BESIDE
    col, labels = (0, 250) if full else (300, 190)
    across = min(len(c['posters']), IN_A_ROW)
    wide = STRIP[0] if m else (1080 - 2 * edge - 24 * (across - 1)) // across if across > 3 else 260
    high = wide * 3 // 2
    face_at = c['user'].get('avatar_url')
    jobs = {('poster', u): (poll_sheets._fetch, u) if wide <= poll_sheets.CELL[0] else (poll_sheets._fetch, u, (wide, high)) for u in c['posters']}
    got = poll_pictures._gather({**jobs, **({'face': (_photo, face_at)} if face_at else {})}, time.monotonic() + POSTERS)
    posters = [got['poster', u] for u in c['posters'] if ('poster', u) in got]

    paper = _Sheet(9, 9)                                                  # to measure on
    strip = STRIP[1] + 48 if m and posters and not few else 0
    each = 0 if not few else 225 if len(few) == 1 else 150
    needs = 0
    if m:
        top, bottom = _rows(m['theatres'])
        needs = (bottom - top) * 1080 / (m['size'][0] * 1.05)
    for size in SIZES:
        rows, long = _as_rows(paper, lines, 1080 - 2 * edge - col - labels, size)
        long += len(few) * (each + 24)
        tall = max(long, 0 if full else 260) + 100
        if needs <= 1350 - tall - strip - HEAD:
            break
    if m:
        middle = max(1350 - tall - strip - HEAD, LEAST_MAP, min(round(needs), LEAST_MAP + 200))      # (a taller picture, before a map nobody can read)
    else:
        middle = -(-len(posters) // IN_A_ROW) * (high + 24) + 64 if posters else 0
    sheet = _Sheet(1080, HEAD + middle + strip + tall, PANEL)
    foot = HEAD + middle
    if m:
        _map_between(sheet, m, m['theatres'], HEAD, foot, one=c['user'])
    elif posters:
        _rays(sheet, HEAD, foot)
    if strip:
        _in_a_row(sheet, posters, edge, foot + 42, *STRIP)
    for i in range(0, 0 if m else len(posters), IN_A_ROW):                # (a row each, in the middle)
        some = posters[i:i + IN_A_ROW]
        _in_a_row(sheet, some, (1080 - len(some) * (wide + 24) + 24) / 2, HEAD + 44 + (i // IN_A_ROW) * (high + 24), wide, high, 24)

    _face(sheet, c['user'], got.get('face'), edge + FACE, 84, FACE)
    number, under = str(c['films']), [f"film{'' if c['films'] == 1 else 's'}" + (f" since {c['since']}" if c['since'] else ''), *([c['where']] if c['where'] else [])]
    room = 1080 - edge - NAMED_AT - (sheet.wide(number, 110, 'deco') + 40 if full else 0)
    sheet.text(NAMED_AT, 84, *_short(sheet, _plain(c['user']['name']) or '?', room, 40), CREAM, 'bold', 'lm')
    sheet.text(edge, 128, c['title'], 140, GOLD, 'deco')
    top = sheet.h - tall + 50
    if full:
        _number_on_top(sheet, 1080 - edge, number, under)
    else:
        _number_beside(sheet, edge, col - 34, top + (tall - 100) / 2, number, under)
    y = top + max(0, (tall - 100 - long) / 2) + 6
    for f in few:
        _one_film(sheet, f, got.get(('poster', f['poster'])), edge + col, y, each)
        y += each + 24
    _list(sheet, rows, edge + col, y, labels, size)
    out = sheet.done()
    out.info['missing'] = len(got) < len(jobs) + bool(face_at)
    return out


def _one_film(sheet, f, poster, x, y, high):
    """Its poster, what it was, and when and where."""
    if poster:
        _poster(sheet, poster, x, y, high * 2 // 3, high)
        x += high * 2 // 3 + 28
    title = _wrap(sheet, _plain(f['title']), 1080 - 64 - x, 36)
    above = y + (high - 44 * len(title) - 40) / 2
    for i, line in enumerate(title):
        sheet.text(x, above + 44 * i - 4, line, 36, CREAM, 'bold')
    sheet.text(x, above + 44 * len(title) + 2, ', '.join(t for t in (f['day'], _plain(f['where'])) if t), 30, MUTED)


def _short(sheet, text, wide, size, least=30):
    """(it on one line, how big): smaller first, and then cut."""
    size = max(least, min(size, int(size * wide / max(sheet.wide(text, size, 'bold'), 1))))
    if sheet.wide(text, size, 'bold') > wide:
        while len(text) > 1 and sheet.wide(f'{text}…', size, 'bold') > wide:
            text = text[:-1].rstrip()
        text += '…'
    return text, size


def _photo(url):
    """Their picture, square: one they uploaded is a file of ours, one from Discord is on the web. None if it can't be had: then it's their initials."""
    import media
    import poll_sheets
    from app import app
    from PIL import Image
    if not url.startswith(media.URL_PREFIX):
        return poll_sheets._fetch(url, (4 * FACE, 4 * FACE)) if url.startswith('https://') else None
    name = url[len(media.URL_PREFIX):]
    path = os.path.join(app.instance_path, 'media', name)
    if not media.NAME_RE.match(name) or not os.path.exists(path):
        return None
    with Image.open(path) as im:
        return im.convert('RGB')


def _face(sheet, user, photo, x, y, r):
    from PIL import Image, ImageDraw
    color, ink, letters = face(user)
    sheet.dot(x, y, r, color, edge_wide=0)
    if not photo:
        sheet.text(x, y, letters, r * .82, ink, 'bold', 'mm')
        return
    side = 2 * r * TWICE
    round_ = Image.new('L', (side, side))
    ImageDraw.Draw(round_).ellipse((0, 0, side - 1, side - 1), fill=255)
    sheet.im.paste(photo.resize((side, side), Image.LANCZOS), (round((x - r) * TWICE), round((y - r) * TWICE)), round_)


def _rays(sheet, top, bottom):
    """The map's sunburst with nothing on it, for what goes there instead."""
    sheet.im.paste(BG, (0, 0, 1080 * TWICE, sheet.h * TWICE))
    _sunburst(sheet, (top + bottom) / 2)
    _between(sheet, top, bottom)


def _in_a_row(sheet, posters, x, y, wide, high, gap):
    for i, im in enumerate(posters):
        _poster(sheet, im, x + i * (wide + gap), y, wide, high)


def _poster(sheet, im, x, y, wide, high):
    """With its corners round."""
    from PIL import Image, ImageDraw
    corners = Image.new('L', (wide * TWICE, high * TWICE))
    ImageDraw.Draw(corners).rounded_rectangle((0, 0, wide * TWICE - 1, high * TWICE - 1), 8 * TWICE, fill=255)
    sheet.im.paste(im.resize((wide * TWICE, high * TWICE), Image.LANCZOS), (round(x * TWICE), round(y * TWICE)), corners)


# ─── A line for everyone ──────────────────────────────────────────────────────

ON_A_PAGE = 10                   # people: more, and there's a second picture


def pages(rows):
    """Everyone's lines (recaps.everyone) as they go on pictures: about as many on each."""
    n = math.ceil(len(rows) / ON_A_PAGE)
    ends = [round(len(rows) * i / n) for i in range(n + 1)] if n else []
    return [rows[a:b] for a, b in zip(ends, ends[1:])]


def one_page(club, title, rows):
    """Just what's drawn of one of those, for `everyone`."""
    return {'club': club, 'title': title, 'rows': [{'user': {k: r['user'].get(k) for k in ('name', 'avatar_color')}, 'line': r['line'],
                                                    'poster': r['film'] and r['film']['poster']} for r in rows]}


def everyone(p):
    """A line for each of them (one_page), as tall as it takes: their name over what it says, in the size of the card's lines. The
    film's poster is beside it when it's about one."""
    import poll_pictures
    import poll_sheets
    edge, left, (wide, high) = 64, 156, (66, 99)
    urls = {r['poster'] for r in p['rows']} - {None}
    found = poll_pictures._gather({u: (poll_sheets._fetch, u) for u in urls}, time.monotonic() + POSTERS)
    paper = _Sheet(1080, 9)                                               # to measure on
    rows = [(r, found.get(r['poster']), _wrap(paper, _plain(r['line']), 1080 - edge - left - (wide + 26 if r['poster'] in found else 0), 33, 3)) for r in p['rows']]
    tall = [max(38 + 40 * len(lines), high if poster else 66) for _, poster, lines in rows]
    top = 288
    sheet = _Sheet(1080, top + sum(tall) + 30 * (len(rows) - 1) + 60, PANEL)
    sheet.text(edge, 56, _wrap(sheet, _plain(p['club']), 1080 - 2 * edge, 34)[0], 34, PARCHMENT)
    sheet.text(edge, 104, p['title'], 140, GOLD, 'deco')
    sheet.text(1080 - edge, 146, 'A line for', 38, CREAM, anchor='ra')
    sheet.text(1080 - edge, 190, 'everyone', 38, CREAM, anchor='ra')
    _double(sheet, top - 34)
    y = top
    for (r, poster, lines), long in zip(rows, tall):
        mid, above = y + long / 2, y + (long - 38 - 40 * len(lines)) / 2
        _face(sheet, r['user'], None, edge + 33, mid, 33)
        sheet.text(left, above - 2, _wrap(sheet, _plain(r['user']['name']), 760, 28)[0], 28, PARCHMENT)
        for i, line in enumerate(lines):
            sheet.text(left, above + 36 + 40 * i, line, 33, CREAM, 'bold')
        if poster:
            _poster(sheet, poster, 1080 - edge - wide, mid - high / 2, wide, high)
        y += long + 30
    out = sheet.done()
    out.info['missing'] = len(found) < len(urls)
    return out


def _fits(sheet, text, wide, size):
    """`size`, or as much smaller as it takes to go on one line."""
    return min(size, max(1, int(size * wide / max(sheet.wide(text, size), 1))))


def _wrap(sheet, text, wide, size, most=2):
    """In two lines at `most`."""
    lines = ['']
    for word in text.split(' '):
        longer = f'{lines[-1]} {word}'.strip()
        if sheet.wide(longer, size, 'bold') <= wide or not lines[-1]:
            lines[-1] = longer
        elif len(lines) < most:
            lines.append(word)
        else:
            lines[-1] += '…'
            break
    while sheet.wide(lines[-1], size, 'bold') > wide and len(lines[-1]) > 2:
        lines[-1] = lines[-1].rstrip('…')[:-1] + '…'
    return lines


# ─── Kept ─────────────────────────────────────────────────────────────────────

def folder():
    import media
    from app import app
    return os.path.join(media.media_dir(app.instance_path), 'pictures')


def where(draw, *what):
    """The path of a picture's file, drawn already or not: its name is what's on it."""
    lettering = sorted(name for name, _ in FONTS.values() if (Path(__file__).resolve().parent / 'fonts' / name).exists())
    name = hashlib.sha256(json.dumps([VERSION, lettering, draw.__name__, what], sort_keys=True, default=str).encode()).hexdigest()[:24]
    return os.path.join(folder(), f'{name}.png')


def kept(draw, *what):
    """The path of a picture's file, drawn if need be (None: there's nothing to draw). One with a poster `missing` does for a while,
    then it's drawn again."""
    import poll_sheets
    path = where(draw, *what)
    part = f'{path}.part'
    if os.path.exists(path):
        return path
    if os.path.exists(part) and time.time() - os.path.getmtime(part) < poll_sheets.RETRY_AFTER:
        return part
    picture = draw(*what)
    if picture is None:
        return None
    os.makedirs(folder(), exist_ok=True)
    poll_sheets._tidy(folder())
    tmp, at = f'{path}.{os.getpid()}.tmp', part if picture.info.get('missing') else path
    picture.save(tmp, 'PNG', optimize=True)
    os.replace(tmp, at)
    return at
