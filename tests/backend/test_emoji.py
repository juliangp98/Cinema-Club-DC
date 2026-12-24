"""Fewer emoji, never more. The site and the bot have their own icons (frontend/brand/ui, the style guide's Icons section),
and most places need neither: the words already say it. emoji_limits.json holds how many each file still has. A file over
its limit fails here; one under it fails too, until the limit comes down with it:

    tests/.venv/bin/python tests/backend/test_emoji.py        (lowers them, never raises one)

🍿 next to a number is the club's currency and doesn't count. Nor do the files under "stays": reactions, and the
notes and pictures members pick."""
import ast
import json
import re
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LIMITS = ROOT / 'tests' / 'emoji_limits.json'
SKIP = {'venv', 'instance', '__pycache__'}
# What a phone draws in color: everything from the emoji blocks, and the older signs that are colored by default or by the mark (FE0F) after them.
EMOJI = re.compile('[\U0001F000-\U0001FAFF]|[\u2190-\u2BFF\u3030\u303D]\uFE0F|[\u231A\u231B\u23E9-\u23EC\u23F0\u23F3\u25FD\u25FE\u2614\u2615'
                   '\u2648-\u2653\u267F\u2693\u26A1\u26AA\u26AB\u26BD\u26BE\u26C4\u26C5\u26CE\u26D4\u26EA\u26F2\u26F3\u26F5\u26FA\u26FD\u2705'
                   '\u270A\u270B\u2728\u274C\u274E\u2753-\u2755\u2757\u2795-\u2797\u27B0\u27BF\u2B1B\u2B1C\u2B50\u2B55](?!\uFE0F)')
AMOUNT = re.compile(r'(?:(?<=[\d}])|(?<=</RollUp>))( ?)🍿')        # "5 🍿", "{n} 🍿", "<RollUp>{n}</RollUp> 🍿"


def count(text):
    return len(EMOJI.findall(AMOUNT.sub(r'\1', text)))


def python_text(path):
    """The strings in a Python file, docstrings aside. What an f-string fills in shows as }."""
    tree = ast.parse(path.read_text())
    skip = set()
    for node in ast.walk(tree):
        body = getattr(node, 'body', None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
            skip.add(id(body[0].value))
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            skip.update(id(v) for v in node.values)
            out.append(''.join(v.value if isinstance(v, ast.Constant) else '}' for v in node.values))
    out += [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip]
    return '\n'.join(out)


def site_text(path):
    """A site file without its comments."""
    text = re.sub(r'/\*.*?\*/', '', path.read_text(), flags=re.S)
    return text if path.suffix in ('.json', '.css') else re.sub(r'(^|\s)// .*$', '', text, flags=re.M)


def counts(stays):
    files = [(p, python_text) for top in ('backend', 'bot') for p in (ROOT / top).rglob('*.py')]
    files += [(p, site_text) for p in (ROOT / 'frontend' / 'src').rglob('*') if p.suffix in ('.js', '.jsx', '.css', '.json')]
    found = {}
    for path, text in files:
        name = str(path.relative_to(ROOT))
        if not SKIP & set(path.relative_to(ROOT).parts) and name not in stays and (n := count(text(path))):
            found[name] = n
    return found


def test_no_file_gains_an_emoji():
    book = json.loads(LIMITS.read_text())
    now, limits = counts(book['stays']), book['limits']
    more = {f: f'{now[f]}, was {limits.get(f, 0)}' for f in now if now[f] > limits.get(f, 0)}
    assert not more, f"More emoji than before. Use an icon (frontend/src/ui/Icon.jsx), or drop it: the words already say it. {more}"
    fewer = {f: f'{now.get(f, 0)}, was {n}' for f, n in limits.items() if now.get(f, 0) < n}
    assert not fewer, f"Fewer emoji: good. Lower the limits with: tests/.venv/bin/python tests/backend/test_emoji.py. {fewer}"


def test_what_counts():
    assert [count(t) for t in ('5 🍿 each', '}🍿', 'pot 10 🍿', '{n}</RollUp> 🍿', '🍿 This week', '✅ Saved', '✓ → ▶ ×', '⚔️ and 🎟️', '⬜⬜')] == [0, 0, 0, 0, 1, 1, 0, 2, 2]


def test_discords_icons_are_the_ones_named_for_it():
    names = json.loads((ROOT / 'frontend/brand/ui/names.json').read_text())
    drawn = {p.stem for p in (ROOT / 'frontend/brand/ui').glob('*.svg')}
    pictures = {p.stem: p.read_bytes() for p in (ROOT / 'bot/icons').glob('*.png')}
    assert set(names) == drawn and set(pictures) == {n for n, about in names.items() if about['discord']}
    for data in pictures.values():                                   # what Discord takes: 128 square, under 256 KB
        assert struct.unpack('>II', data[16:24]) == (128, 128) and len(data) < 256 * 1024


def test_the_bells_icons_are_ones_the_site_has():
    import notify
    names = json.loads((ROOT / 'frontend/brand/ui/names.json').read_text())
    assert all(names[name]['site'] for name in notify.ICONS.values()) and set(notify.GAME_KINDS) <= set(notify.ICONS)


if __name__ == '__main__':
    book = json.loads(LIMITS.read_text())
    now = counts(book['stays'])
    book['limits'] = {f: min(n, now[f]) for f, n in book['limits'].items() if f in now}
    LIMITS.write_text(json.dumps(book, ensure_ascii=False, indent=1) + '\n')
    print(sum(book['limits'].values()), 'left in', len(book['limits']), 'files')
