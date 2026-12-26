"""The puzzles as the bot shows them (features/puzzles.py): each game in the middle of it, and how it went. The picture of
where somebody is comes from the site (backend/poll_sheets.py). A `puzzle_card` is what everyone sees when somebody posts theirs."""
import time

import embeds
from embeds import SITE_URL, plural
from play_embeds import card
from wording import both, number, plain, start


def _film(f):
    return f"**{plain(f['title'])}**{' (' + str(f['year']) + ')' if f.get('year') else ''}"


titles = lambda films: both([plain(f['title']) for f in films])


# ─── In the middle of it: (its words, a face beside them or None) ─────────────

def _cut(x, floors):
    """How a question of Deep cuts went, and how deep it could have gone."""
    said = f"{_film(x['film'])}: {floors[x['film']['floor']]['name']}, {x['film']['points']} points" if x['film'] else 'Out of time.' if x['how'] == 'time' else 'Skipped.'
    return f"{x['ask']}\n{said}" + (f"\n-# Some of the deepest: {titles(x['deepest'])}" if x['deepest'] else '')


def _deep_cuts(p, now, picked):
    q = now['question']
    if q:
        wrong = f"“{plain(q['not_one'])}” doesn't fit. Try another.\n\n" if q['not_one'] else ''
        return f"{wrong}**{q['ask']}**\n\nTime's up <t:{int(time.time() + q['left'])}:R>. Wrong ones only cost you time.", q['photo']
    if now['log']:
        return f"{_cut(now['log'][-1], now['floors'])}\n\n{plural(now['points'], 'point', 'points')}, {plural(now['of'] - now['n'], 'question', 'questions')} to go.", None
    return f"{p['blurb']}\n\nYou get 60 seconds for each here, from when you see it.", None


REELS_SAID = {'found': "That's a group.", 'three': 'Three of those go together.', 'no': 'Not a group.'}


def _reel(g):
    return f"**{g['name']}**: {titles(g['films'])}"


def _four_reels(p, now, picked):
    said = f"{REELS_SAID[now['last']]} " if now['last'] else ''
    return '\n'.join([*map(_reel, now['groups']), *([''] if now['groups'] else []), f"{said}{plural(now['left'], 'mistake', 'mistakes')} left.",
                      'Press Submit, or a film to put it back.' if picked == 4 else f"Pick {'four that go together' if not picked else f'{number(4 - picked)} more'}."]), None


def _run(p, now, picked):
    return embeds._run({**now, 'score': now['right']}, embeds.said_last(now['last'])), None


def _grid(p, now, picked):
    last = now['last']
    said = [] if not last else [plain(last['why'])] if not last['right'] else [f"**{plain(last['title'])}** fits."]
    return '\n'.join([*said, f"{plural(now['left'], 'mistake', 'mistakes')} left. Press a square to name a film for it."]), None


def _chain(items):
    return ' → '.join(plain(x.get('name') or f"{x['title']} ({x['year']})") for x in items)


def connecting(now):
    left = now['most'] - now['tried']
    return f"{_chain([now['from'], *now['chain']])} → … → {_chain([now['to']])}\n\n{plural(left, 'more person', 'more people')} to try."


def _connect(p, now, picked):
    return connecting(now), None


def _marquee(p, now, picked):
    last = now['last']
    said = '' if not last else f"It isn't “{plain(last['said'])}”." if 'said' in last else (
        f"{last['letter']}: {number(last['times'])} of them." if last['right'] else f"No {last['letter']}.")
    missed = [u['letter'] for u in now['used'] if not u['right']]
    return '\n'.join(filter(None, [said, *now['hints'], f"Not in it: {' '.join(missed)}" if missed else '', f"{plural(now['bulbs'] - now['out'], 'bulb', 'bulbs')} still lit."])), None


def _placed(now):
    last = now['last']
    return f"{'Right.' if last['right'] else 'Not there.'} {plain(last['title'])} came out in {last['year']}." if last else ''


def _timeline(p, now, picked):
    return '\n'.join(filter(None, [_placed(now), f"Next, **{plain(now['next']['title'])}**. Where does it go?", f"-# Film {now['n'] + 1} of {now['of']}, {now['right']} right so far"])), now['next']['poster_url']


WORDS = {'deep_cuts': _deep_cuts, 'four_reels': _four_reels, 'run': _run, 'grid': _grid, 'connect': _connect, 'marquee': _marquee, 'timeline': _timeline}


def puzzles_embed(got):
    """Today's, and the games there are any time."""
    today, left = got['today'], got['left']
    lines = [f"**Today's puzzle**: {today['label']}{', done' if today['done'] else ''}. The same for everybody, once.", ''] if today else []
    lines += ['**Any time**, as many as you like:', *(f"**{g['label']}**: {g['blurb']}" for g in got['games'])]
    embed = card('Puzzles', '\n'.join(lines), f'{SITE_URL}/play/puzzles')
    embed.set_footer(text=f"{f'{left} 🍿 left to earn today from the ones you play any time. ' if left else ''}Only you see this.")
    return embed


def which_embed(title, squares):
    """A title typed by itself, and more than one place it could go."""
    return card(title[:200], 'Which square is it for?' if squares else 'Which puzzle is it for?')


def puzzle_embed(p, sheet, picked=0):
    """A puzzle, the day's or any time's, before it's begun or in the middle of it. `sheet`: the picture of where they are; `picked`: how many films, in Four reels."""
    now = p['play']
    words, face = WORDS[p['kind']](p, now, picked) if now else (f"{p['blurb']}\n\n{'Everyone gets the same one, once.' if p['day'] else 'As many as you like.'}", None)
    if p['kind'] == 'deep_cuts' and face:
        sheet = None                                             # (the lift waits: what's asked and the clock are all there is to see)
    return _puzzled(p, words, sheet, face, f"Up to {p['most']} 🍿{', once a day' if p['day'] else ' left today'}. " if p['most'] else '')


def _puzzled(p, words, sheet, face, foot):
    embed = embeds._sheet(card(p['label'], words, f'{SITE_URL}/play/puzzles'), sheet)
    if url := embeds._image_url(face):
        embed.set_thumbnail(url=url)
    embed.set_footer(text=f'{foot}Only you see this.')
    return embed


# ─── How it went ──────────────────────────────────────────────────────────────

def _answers(p, now):
    """[lines]: what the answers were, game by game."""
    kind = p['kind']
    if kind == 'deep_cuts':
        return [f'{_cut(x, now["floors"])}\n' for x in now['log']]
    if kind == 'four_reels':
        return [*map(_reel, now['groups'])]
    if kind == 'run':
        return [_run(p, now, 0)[0]]
    if kind == 'grid':
        could = [f"**{plain(now['rows'][c['n'] // 3]['name'])}, {now['cols'][c['n'] % 3]}**: {titles(c['could'])}" for c in now['cells'] if not c['film']]
        return ['What would have fit:', *could] if could else []
    if kind == 'connect':
        return [_chain([now['from'], *now['chain'], now['to']])] if now['connected'] and now['tried'] <= now['par'] else ['One way there:', _chain(now['way'])]
    if kind == 'marquee':
        return [f"It's {_film(now['film'])}."]
    return [_placed(now), *(f"{f['year']} {plain(f['title'])}{' (missed)' if f['missed'] else ''}" for f in now['strip'])]


def over_embed(p, sheet):
    """How it went, how that compares, and what the answers were."""
    now, r = p['play'], p['results']
    everyone, club = r['everyone'], [x for x in r['club'] if not x['you']]
    words = [f"You {now['said']}." + (f" +{now['earned']} 🍿" if now['earned'] else '')]
    if everyone:
        words.append(f"Better than {everyone['beat']}% of the {plural(everyone['others'], 'other person', 'other people')} who've played today's.")
    if r['streak'] and r['streak'] > 1:
        words.append(f"{start(number(r['streak']))} days in a row.")
    embed = _puzzled(p, '\n'.join([*words, '', *_answers(p, now)]), sheet, (now.get('film') or {}).get('poster_url'), "There's a new one after midnight. " if p['day'] else '')
    if club:
        embed.add_field(name='The club', inline=False, value='\n'.join(f"**{plain(x['user']['name'])}** {x['said']}" for x in club[:8])[:1024])
    return embed


def puzzle_card(s):
    """How somebody's went, for everyone (puzzles.card): never an answer."""
    return card(s['label'], f"**{plain(s['name'])}** {s['said']}.\n{s['marks']}", f'{SITE_URL}/play/puzzles')
