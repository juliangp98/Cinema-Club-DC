"""The outlines the theatre map is drawn on: rivers and bays, the city's own line and, for DC, the
Beltway. They're public domain, from the Census Bureau (TIGERweb), and kept in the site's
frontend/src/maps.json, so nobody's browser asks a map service for anything.

    python map_shapes.py dc        # fetch a city's outlines again, and write them there

A new city: give it an entry in CITIES below and run this for it. Without one its map still
works: the theatres, with nothing drawn behind them.

maps.json, by city: {box: [west, south, east, north], size: [width, height], water, home, ring},
each of the last three a list of outlines [x, y, x, y, …] in units of `size`.
"""
import functools
import json
import math
import sys
from pathlib import Path

SERVICE = 'https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb'
WIDTH = 1760
SPECK = 90                       # an outline smaller than this (in square units of it) is left out
CITIES = {
    # box: what the map shows. home: the state or county outlined. water: the least area worth drawing, in
    # square metres (and what to leave out by name). ring: a ring road, by its Census names, around a point.
    'dc': {'box': (-77.262, 38.778, -76.882, 39.018), 'home': "GEOID='11001'", 'water': 800_000,
           'ring': (("NAME LIKE 'I- 495%' OR NAME LIKE 'I- 95%'"), (-77.045, 38.895))},
    'nyc': {'box': (-74.20, 40.69, -73.90, 40.87), 'home': "GEOID='36061'", 'water': 800_000},
}


@functools.lru_cache(maxsize=1)
def all_shapes():
    here = Path(__file__).resolve().parent
    for p in (here / 'maps.json', here.parent / 'frontend' / 'src' / 'maps.json'):
        if p.exists():
            return json.loads(p.read_text())
    raise FileNotFoundError('maps.json not found')


def of(city):
    """A city's map: its shapes, or None if nobody has drawn it."""
    return all_shapes().get(city)


def size_of(box):
    west, south, east, north = box
    return [WIDTH, round(WIDTH * (north - south) / ((east - west) * math.cos(math.radians((south + north) / 2))))]


def place(shape, lon, lat):
    """Where a point is on a map, in its units."""
    (west, south, east, north), (w, h) = shape['box'], shape['size']
    return (lon - west) / (east - west) * w, (north - lat) / (north - south) * h


# ─── Drawing one (python map_shapes.py) ───────────────────────────────────────

def _ask(layer, where, box):
    import requests
    r = requests.get(f'{SERVICE}/{layer}/query', timeout=90, params={
        'where': where, 'geometry': ','.join(map(str, box)), 'geometryType': 'esriGeometryEnvelope', 'inSR': 4326, 'outSR': 4326,
        'spatialRel': 'esriSpatialRelIntersects', 'outFields': 'NAME', 'returnGeometry': 'true', 'maxAllowableOffset': 0.0002,
        'geometryPrecision': 5, 'f': 'geojson'})
    r.raise_for_status()
    found = r.json().get('features')
    if not found:
        raise SystemExit(f'Nothing came back for {where}: {r.text[:200]}')
    return [f['geometry'] for f in found]


def _rings(geometries):
    for g in geometries:
        for polygon in [g['coordinates']] if g['type'] == 'Polygon' else g['coordinates']:
            yield from polygon


def _clip(points, w, h, margin=30):
    """The part of an outline on the map (and a little past its edge)."""
    for axis, limit, keep_above in ((0, -margin, True), (0, w + margin, False), (1, -margin, True), (1, h + margin, False)):
        out = []
        for i, p in enumerate(points):
            q = points[i - 1]
            inside = lambda v: v[axis] >= limit if keep_above else v[axis] <= limit
            if inside(p) != inside(q):
                t = (limit - q[axis]) / (p[axis] - q[axis])
                out.append((q[0] + (p[0] - q[0]) * t, q[1] + (p[1] - q[1]) * t))
            if inside(p):
                out.append(p)
        points = out
        if not points:
            break
    return points


def _flat(points):
    out = []
    for p in points:
        x, y = round(p[0]), round(p[1])
        if out[-2:] != [x, y]:
            out += [x, y]
    return out


def _area(flat):
    points = list(zip(flat[::2], flat[1::2]))
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:] + points[:1]))) / 2


def _ring_road(geometries, middle, shape, every=4):
    """One line around the middle from a road's many pieces: in each direction, the nearest of it
    (where another road joins from outside, that's still the ring)."""
    cx, cy = place(shape, *middle)
    nearest = {}
    for g in geometries:
        for line in [g['coordinates']] if g['type'] == 'LineString' else g['coordinates']:
            for a, b in zip(line, line[1:]):
                (ax, ay), (bx, by) = place(shape, *a), place(shape, *b)
                steps = max(1, int(math.hypot(bx - ax, by - ay) // 8))
                for i in range(steps + 1):
                    x, y = ax + (bx - ax) * i / steps, ay + (by - ay) * i / steps
                    way = int(math.degrees(math.atan2(y - cy, x - cx)) % 360 // every)
                    if way not in nearest or math.hypot(x - cx, y - cy) < math.hypot(nearest[way][0] - cx, nearest[way][1] - cy):
                        nearest[way] = (x, y)
    line = [nearest[way] for way in sorted(nearest)]
    for _ in range(3):                                     # …with its corners rounded off
        line = [tuple((line[i - 1][k] + 2 * line[i][k] + line[(i + 1) % len(line)][k]) / 4 for k in (0, 1)) for i in range(len(line))]
    return line


def draw(city):
    want = CITIES[city]
    box = want['box']
    shape = {'box': list(box), 'size': size_of(box)}
    w, h = shape['size']
    on_map = lambda ring: _clip([place(shape, *p) for p in ring], w, h)
    outlines = lambda geometries: [flat for flat in (_flat(points) for points in map(on_map, _rings(geometries))) if _area(flat) > SPECK]
    shape['water'] = outlines(_ask('Hydro/MapServer/1', f"AREAWATER>{want['water']} AND MTFCC<>'H3020'", box))       # (H3020: canals)
    shape['home'] = outlines(_ask('State_County/MapServer/1', want['home'], box))
    if want.get('ring'):
        where, middle = want['ring']
        shape['ring'] = [_flat(_ring_road(_ask('Transportation/MapServer/2', where, tuple(b + d for b, d in zip(box, (-.06, -.06, .06, .06)))), middle, shape))]
    return shape


if __name__ == '__main__':
    path = Path(__file__).resolve().parent.parent / 'frontend' / 'src' / 'maps.json'
    maps = json.loads(path.read_text()) if path.exists() else {}
    for name in sys.argv[1:] or CITIES:
        maps[name] = draw(name)
        print(name, maps[name]['size'], {k: sum(map(len, maps[name][k])) // 2 for k in ('water', 'home', 'ring') if k in maps[name]}, 'points')
    path.write_text('{\n' + ',\n'.join(f'{json.dumps(k)}: {json.dumps(v, separators=(",", ":"))}' for k, v in sorted(maps.items())) + '\n}\n')
