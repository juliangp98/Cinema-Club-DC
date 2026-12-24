"""Files the site and the backend share: the site's is the one copy (frontend/src), and the backend's image has its own of
each, beside the code (Dockerfile.backend; a test checks every one of these is copied there).

  help.json       the Help guide (help_ai.py answers from it)
  maps.json       the theatre map's outlines (map_shapes.py)
  reactions.json  what a screening can be reacted to with
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAMES = ('help.json', 'maps.json', 'reactions.json')


def path(name):
    for p in (HERE / name, HERE.parent / 'frontend' / 'src' / name):
        if p.exists():
            return p
    raise FileNotFoundError(f'{name} not found')


def read(name):
    return json.loads(path(name).read_text(encoding='utf-8'))
