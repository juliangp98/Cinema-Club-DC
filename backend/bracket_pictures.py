"""A tournament's bracket as a picture, for Discord: who beat whom and by how much, what's being played, and who's
still to come. A round robin is a table of everyone against everyone, over its final.

Nobody's drawn a bye: a match with an empty side isn't there, and neither is a round of nothing else. It's in the site's
colors (map_pictures.py) and goes by signed link, like a poll's pictures (poll_sheets.py). Each view has its own: `a`,
what a player or the club sees privately, with everyone's name; `p`, whoever started it posted it; `s`, somebody else did
(stakes.post_basics). In those two, members who say Never to challenges in Discord are "a member".
"""
import hmac
import os
from functools import cache
from pathlib import Path

import map_pictures
import poll_sheets
import stakes
import tournaments
from map_pictures import CREAM, GOLD, HOME, INK, LINE, MUTED, PANEL, PARCHMENT

VIEWS = ('a', 'p', 's')
EDGE, WIDE, ROW, ACROSS, PITCH = 32, 226, 36, 40, 94         # the margin; a match's width and half its height; between columns; from one down to the next
UNPLAYED = '–'                                               # they never played it


# ─── What's on it ─────────────────────────────────────────────────────────────

def _namer(t, view):
    """What a view calls someone, and their color."""
    from app import User, db

    @cache
    def said(uid):
        u = db.session.get(User, uid)
        theirs = view == 'p' and uid == t.created_by
        named = u and (u.name if view == 'a' else stakes.post_basics(t, False)['by'] if theirs else stakes.named(u, t.group_id))
        if not named:
            return {'name': 'A member', 'color': map_pictures.NOBODY, 'ink': CREAM, 'letters': ''}
        color, ink, letters = map_pictures.face(u.public_dict())
        return {'name': map_pictures._plain(named) or letters, 'color': color, 'ink': ink, 'letters': letters}
    return said


def _games(t):
    """{challenge id: (it's decided, {user id: what they scored})}."""
    from app import Challenge
    return {c.id: (c.status == 'done', {p.user_id: p.score if p.status == 'finished' else UNPLAYED for p in c.players})
            for c in Challenge.query.filter(Challenge.tournament_id == t.id)}


def _match(m, said, games):
    decided, scores = games.get(m.challenge_id, (False, {}))
    side = lambda uid: uid and {**said(uid), 'won': bool(m.decided_at) and uid == m.winner_id,
                                'score': str(scores.get(uid, '')) if decided and m.decided_at else ''}
    return {'a': side(m.a_id) or None, 'b': side(m.b_id) or None, 'done': bool(m.decided_at), 'on': bool(m.challenge_id and not m.decided_at)}


def _tree(t, section, source):
    """[(match, column, row, [(the match a side comes from, which side)])] for one half of a double elimination, and
    how many rows it takes. A match sits between the two it comes from."""
    by_key = {m.key: m for m in t.matches}
    there = {m.key: m for m in t.matches if m.section == section and source(m.a_from) and source(m.b_from)}
    if not there:
        return [], 0
    columns = {r: i for i, r in enumerate(sorted({m.round for m in there.values()}))}
    out, rows = [], [0]

    def place(m):
        before = [(by_key[ref], side) for side, src in enumerate((m.a_from, m.b_from))
                  for kind, _, ref in [source(src).partition(':')] if kind == 'winner' and ref in there]
        at = [place(x) for x, _ in before]
        if at:
            row = sum(at) / len(at)
        else:
            row, rows[0] = rows[0], rows[0] + 1
        out.append((m, columns[m.round], row, [(x.key, side) for x, side in before]))
        return row

    place(max(there.values(), key=lambda m: m.round))
    return out, rows[0]


def _source(t):
    """What a side really comes from, once byes are out of the way: the match (or seed) before them; None: nobody."""
    by_key, seeds = tournaments._by_key(t), tournaments._seeds(t)

    @cache
    def of_(src):
        kind, _, ref = src.partition(':')
        if kind == 'seed':
            return src if int(ref) in seeds else None
        if kind == 'place':
            return src
        a, b = of_(by_key[ref].a_from), of_(by_key[ref].b_from)
        return src if a and b else (a or b) if kind == 'winner' else None
    return of_


def of(t, view='a'):
    """Everything on a tournament's picture, or None before it's started or when it was called off."""
    if t.status not in ('running', 'done') or not t.matches:
        return None
    said, games = _namer(t, view), _games(t)
    final = next(m for m in t.matches if m.section == 'final')
    champion = said(tournaments.places_of(t)[0])['name'] if t.status == 'done' and tournaments.places_of(t)[0] else None
    out = {'format': t.format, 'champion': champion, 'final': {**_match(final, said, games), 'label': tournaments.match_label(t, final)}}
    if t.format == 'round_robin':
        table = tournaments.standings(t)
        met = {frozenset((m.a_id, m.b_id)): _match(m, said, games) | {'first': m.a_id} for m in t.matches if m.section == 'league' and m.a_id and m.b_id}

        def cell(uid, other):
            m = met.get(frozenset((uid, other)))
            if not m or not m['done']:
                return None
            us, them = (m['a'], m['b']) if m['first'] == uid else (m['b'], m['a'])
            both = UNPLAYED not in (us['score'], them['score']) and us['score']
            return {'said': f"{us['score']} to {them['score']}" if both else 'won' if us['won'] else 'lost', 'won': us['won']}
        ids = [r['user_id'] for r in table]
        return {**out, 'people': [{**said(r['user_id']), 'won': r['won'], 'score': r['score'],
                                   'against': [None if x == r['user_id'] else cell(r['user_id'], x) for x in ids]} for r in table]}
    source, halves = _source(t), []
    for section, label in (('winners', "Winners' bracket"), ('losers', "Losers' bracket")):
        placed, rows = _tree(t, section, source)
        halves.append({'label': label, 'rows': rows, 'columns': 1 + max((c for _, c, _, _ in placed), default=-1), 'matches': [
            {**_match(m, said, games), 'key': m.key, 'column': c, 'row': row, 'before': before} for m, c, row, before in placed]})
    return {**out, 'halves': halves}


# ─── Drawing it ───────────────────────────────────────────────────────────────

def _cut(sheet, text, wide, size, kind='body'):
    if sheet.wide(text, size, kind) <= wide:
        return text
    while text and sheet.wide(text + '…', size, kind) > wide:
        text = text[:-1].rstrip()
    return text + '…'


def _person(sheet, x, y, who, wide, bold, color, size=20):
    """Their color with their initials in it, and their name; `y` is the middle."""
    sheet.dot(x + 12, y, 12, who['color'], PANEL, 0)
    sheet.text(x + 12, y, who['letters'], 11, who['ink'], 'bold', 'mm')
    kind = 'bold' if bold else 'body'
    sheet.text(x + 32, y, _cut(sheet, who['name'], wide - 32, size, kind), size, color, kind, 'lm')


def _line(sheet, *points, color=LINE, wide=2):
    t = map_pictures.TWICE
    sheet.pen.line([v * t for p in points for v in p], fill=color, width=round(wide * t), joint='curve')


def _box(sheet, x, y, m):
    """A match: a side on each line. Gold round it: it's being played."""
    t = map_pictures.TWICE
    sheet.pen.rounded_rectangle([v * t for v in (x, y, x + WIDE, y + 2 * ROW)], 8 * t, fill=HOME if m['done'] or m['on'] else PANEL,
                                outline=GOLD if m['on'] else LINE, width=round((2.5 if m['on'] else 1.5) * t))
    _line(sheet, (x + 10, y + ROW), (x + WIDE - 10, y + ROW), wide=1)
    for i, who in enumerate((m['a'], m['b'])):
        if not who:
            continue
        mid, lost = y + ROW * (i + .5), m['done'] and not who['won']
        room = WIDE - 22 - (sheet.wide(who['score'], 20, 'bold') + 10 if who['score'] else 0)
        _person(sheet, x + 10, mid, who, room, who['won'], MUTED if lost else CREAM)
        sheet.text(x + WIDE - 12, mid, who['score'], 20, GOLD if who['won'] else MUTED, 'bold', 'rm')


def _top(d):
    """How far down it starts: under whoever won it all, if somebody has."""
    return EDGE + (72 if d['champion'] else 0)


def _title(sheet, d):
    if d['champion']:
        said = f"{_cut(sheet, d['champion'], (sheet.w - 2 * EDGE) * .55, 44, 'deco')} won it all"
        sheet.text(EDGE, EDGE - 8, said, map_pictures._fits(sheet, said, (sheet.w - 2 * EDGE) * .9, 44), GOLD, 'deco')


def _double(d):
    halves = [h for h in d['halves'] if h['matches']]
    columns = max(h['columns'] for h in halves)
    x_of = lambda c: EDGE + c * (WIDE + ACROSS)
    y, tops = _top(d), []
    for h in halves:
        tops.append(y + 36)
        y += 36 + h['rows'] * PITCH + 14
    sheet = map_pictures._Sheet(x_of(columns) + WIDE + EDGE, round(y - 14 - (PITCH - 2 * ROW) + EDGE), PANEL)
    _title(sheet, d)

    def join(x, y1, x2, y2):                                  # out of a match, and into the side of the next
        turn = x2 - ACROSS / 2
        _line(sheet, (x, y1), (turn, y1), (turn, y2), (x2, y2))
    ends = []
    for h, top in zip(halves, tops):
        at = {m['key']: (x_of(m['column']), top + m['row'] * PITCH) for m in h['matches']}
        for m in h['matches']:
            x, y = at[m['key']]
            for key, side in m['before']:
                join(at[key][0] + WIDE, at[key][1] + ROW, x, y + ROW * (side + .5))
        last = max(h['matches'], key=lambda m: m['column'])
        ends.append((at[last['key']][0] + WIDE, at[last['key']][1] + ROW))
        sheet.text(EDGE, top - 34, h['label'], 19, PARCHMENT, 'bold')
        h['at'] = at
    x, y = x_of(columns), sum(e[1] for e in ends) / len(ends) - ROW
    for side, (ex, ey) in enumerate(ends):
        join(ex, ey, x, y + ROW * (side + .5))
    for h in halves:
        for m in h['matches']:
            _box(sheet, *h['at'][m['key']], m)
    _box(sheet, x, y, d['final'])
    sheet.text(x, y - 30, d['final']['label'], 19, PARCHMENT, 'bold', halo=3)
    return sheet.done()


def _table(d):
    """Everyone against everyone: a row says how they did against each column."""
    people, name, cell, tall = d['people'], 230, 92, 46
    n = len(people)
    x_of = lambda i: EDGE + name + i * cell
    wide = max(x_of(n) + 176 + EDGE, 760)
    top = _top(d)
    sheet = map_pictures._Sheet(wide, top + 44 + n * tall + 40 + 2 * ROW + EDGE, PANEL)
    _title(sheet, d)
    for i, p in enumerate(people):
        sheet.dot(x_of(i) + cell / 2, top + 16, 13, p['color'], PANEL, 0)
        sheet.text(x_of(i) + cell / 2, top + 16, p['letters'], 12, p['ink'], 'bold', 'mm')
    for at, head in ((46, 'Won'), (128, 'Kernels')):
        sheet.text(x_of(n) + at, top + 16, head, 17, MUTED, anchor='mm')
    t = map_pictures.TWICE
    for i, p in enumerate(people):
        y, mid = top + 44 + i * tall, top + 44 + (i + .5) * tall
        _line(sheet, (EDGE, y), (x_of(n) + 176, y), wide=1)
        _person(sheet, EDGE, mid, p, name - 16, i < 2, CREAM)
        for j, m in enumerate(p['against']):
            if i == j:
                sheet.pen.rectangle([v * t for v in (x_of(j), y + 1, x_of(j) + cell, y + tall - 1)], fill=HOME)
            elif m:
                sheet.text(x_of(j) + cell / 2, mid, m['said'], 18, GOLD if m['won'] else MUTED, 'bold' if m['won'] else 'body', 'mm')
        sheet.text(x_of(n) + 46, mid, str(p['won']), 20, CREAM, 'bold', 'mm')
        sheet.text(x_of(n) + 128, mid, str(p['score']), 20, PARCHMENT, 'body', 'mm')
    y = top + 44 + n * tall + 40
    _box(sheet, EDGE, y, d['final'])
    sheet.text(EDGE + WIDE + 24, y + ROW, 'The final' if d['final']['a'] else 'The top two meet in the final.', 19, PARCHMENT, 'bold', 'lm')
    return sheet.done()


def bracket(d):
    return _table(d) if d['format'] == 'round_robin' else _double(d)


# ─── Its address ──────────────────────────────────────────────────────────────

def _sign(name):
    return poll_sheets._sign(f'bracket:{name}')


def link(t, view='a'):
    """Where a tournament's picture is, as it stands now (None: there's nothing to draw yet)."""
    d = of(t, view)
    if not d:
        return None
    name = f'{t.id}{view}-{Path(map_pictures.where(bracket, d)).stem}'
    return f'/api/brackets/{name}-{_sign(name)}.png'


def render(tournament_id, view, drawn, sig):
    """The path of a picture's file, drawn if need be; None if the link isn't one of ours, or the bracket has moved on."""
    from app import Tournament, db
    if not hmac.compare_digest(_sign(f'{tournament_id}{view}-{drawn}'), sig):
        return None
    path = os.path.join(map_pictures.folder(), f'{drawn}.png')
    if os.path.exists(path):
        return path
    t = db.session.get(Tournament, int(tournament_id))
    d = t and of(t, view)
    return map_pictures.kept(bracket, d) if d and map_pictures.where(bracket, d) == path else None
