"""The cards /play's menus show: the start, trivia, the quiz games, the bingo card, who to
challenge. (What the bot posts by itself, and a question in play, are in embeds.py.)

A `*_card` is what everyone sees when somebody posts theirs. It's built from its own payload,
which never has the question, the answer or what's still secret in it.
"""
from datetime import datetime

import discord

import embeds
import wording
from embeds import AMBER, LETTERS, SITE_URL, plural
from wording import both, no_icon, number, plain, start


def card(title, words, url=None):
    return discord.Embed(title=embeds._short(title), description=(words or '')[:4000] or None, colour=AMBER, url=url)


# ─── The start ────────────────────────────────────────────────────────────────

def hub_embed(p):
    """What's waiting on you, and your kernels."""
    lines, t, ch = [], p.get('trivia') or {}, p.get('challenges') or {}
    if t.get('to_answer'):
        lines.append("Today's trivia question. One try.")
    elif t.get('waiting'):
        lines.append('The trivia question you asked for.')
    lines += [f"**{plain(c['by'])}** challenged you to {no_icon(c['game'])}." for c in ch.get('invites', [])[:3]]
    lines += [f"**{plain(c['by'])}** invited you to a tournament: {no_icon(c['title'])}." for c in ch.get('tournaments', [])[:2]]
    lines += [f"Your turn{' against ' + plain(c['against']) if c.get('against') else ''}: {no_icon(c['game'])}." for c in ch.get('your_turn', [])[:3]]
    lines += [f"Your ballot for **{plain(x['title'])}**." for x in p.get('polls', []) if not x['you_voted']][:3]
    k = p['kernels']
    mine = f"You have {k['kernels']} 🍿, with {k['allowance']['give_left']} to give and {k['allowance']['take_left']} to take this week."
    return card('Waiting on you' if lines else 'Play', '\n'.join([*(lines or ["Nothing's waiting on you."]), '', mine]), f'{SITE_URL}/play')


# ─── Trivia ───────────────────────────────────────────────────────────────────

def _options(options, right=None, yours=None):
    """The answers, lettered. Once it's over, the right one is in bold, and yours says so."""
    out = []
    for i, o in enumerate(options):
        words = f'**{plain(o)}**' if i == right else plain(o)
        out.append(f'**{LETTERS[i]}.** {words}' + (' (yours)' if i == yours else ''))
    return out


def trivia_result_embed(q):
    """A question they've answered: right or not, the answer, and for the day's how everyone's doing."""
    right, st = q['options'][q['answer']], q.get('stats') or {}
    if q['mine']['correct']:
        said = f"Right, it's **{plain(right)}**." + (f" +{q['earned']} 🍿" if q.get('earned') else '')
    else:
        said = f'Not quite. It was **{plain(right)}**.'
    got, of = st.get('correct', 0), st.get('answered', 0)
    how = "You're the first to answer." if of <= 1 else f'{start(number(got))} of {number(of)} got it so far.' if got else f'Nobody of {number(of)} has got it so far.'
    tally = [] if q.get('anytime') else [f"{how} There's a new one tomorrow."]
    embed = card('Trivia' if q.get('anytime') else 'Question of the day',
                 '\n'.join([plain(q['prompt']), '', *_options(q['options'], q['answer'], q['mine']['choice']), '', said, *tally]), f'{SITE_URL}/play/trivia')
    poster = embeds._image_url((q.get('movie') or {}).get('poster_url'))
    if poster:
        embed.set_thumbnail(url=poster)
    return embed


def trivia_more_embed(t):
    """Nothing to answer: how today's went, and another whenever they like."""
    daily, lines = t.get('question'), []
    if daily:
        lines.append(f"You {'got' if daily['mine']['correct'] else 'missed'} today's question. There's a new one tomorrow.")
    if t['anytime']:
        lines.append('Another? Any level, or pick one.')
    elif not daily:
        lines.append('No question today. Check back tomorrow.')
    return card('Trivia', '\n'.join(lines), f'{SITE_URL}/play/trivia')


# ─── Quiz games ───────────────────────────────────────────────────────────────

def _pay(g):
    left = max(0, g['cap'] - g['earned_today'])
    if not left:
        return "You've earned all of today's from it."
    return (f"3, 2 or 1 🍿 by how much you needed to see, {left} left to earn today." if g['by_step']
            else f"{g['each']} 🍿 a right call, {left} left to earn today.")


def games_embed(games):
    return card('Quiz games', '\n\n'.join(f"**{g['label']}**\n{g['blurb']}\n{_pay(g)}" for g in games) or 'None are on in this club.', f'{SITE_URL}/play/games')


def game_embed(g):
    """A game, before a round of it."""
    best = [f"Your best is {g['best']} in a row."] if g['best'] and g['kind'] == 'higher_lower' else []
    return card(g['label'], '\n'.join([g['blurb'], '', *best, _pay(g)]), f'{SITE_URL}/play/games')


def over_embed(r):
    """A round that's over (quizzes.result): the answer, and how it went."""
    embed = embeds.quiz_round_embed(r)
    if r['kind'] == 'higher_lower':
        embed.description += ', your best yet.' if r['new_best'] else f". Your best is {r['best']}." if r['best'] else '.'
    return embed


def score_card(s):
    """How a round went, for everyone (quizzes.score_card): never the question or the answer."""
    who, game = f"**{plain(s['name'])}**", s['label']
    if s['run']:
        where = f"{game}{', the ' + s['decade'] if s['decade'] else ''}"
        words = (f"{who} got {number(s['score'])} in a row{', a new best' if s['new_best'] else ''}." if s['score']
                 else f'{who} went out on the first one.')
    else:
        where = game
        words = (f'{who} missed one.' if not s['score'] else
                 f"{who} got it with {plural(s['clues'], 'clue', 'clues')}." if s['clues'] else f'{who} got one right.')
    return card(where, words, f'{SITE_URL}/play/games')


# ─── Bingo ────────────────────────────────────────────────────────────────────

def _grid(squares):
    mark = lambda s: '■' if s['done'] else '□'
    return '\n'.join(' '.join(mark(s) for s in squares[r * 3:r * 3 + 3]) for r in range(3))


def _so_far(b):
    return 'Full card.' if b['full'] else 'Bingo. Next, the full card.' if b['line'] else f"{b['filled']} of 8. A line of three is bingo, and the middle is free."


def bingo_embed(b):
    """Your card for the month: the grid, what each square asks for or what filled it, and the club's."""
    lines = []
    for s in b['squares']:
        if s['key'] != 'free':
            by = plain(s['by']['title']) if s.get('by') else f"{plain(s['home']['title'])}, at home" if s.get('home') else None
            lines.append(f"**{s['label']}**: {by}" if by else f"{s['label']}: {s['hint']}")
    embed = card(f"Bingo, {b['month_label']}", '\n'.join([_grid(b['squares']), '', _so_far(b), '', *lines]), f'{SITE_URL}/play/bingo')
    club = [f"{plain(r['user']['name'])} {r['filled']}" + (', bingo' if r['line'] else '') for r in b.get('club', [])[:6]]
    if club:
        embed.add_field(name='The club, out of 8', value='\n'.join(club)[:1024], inline=False)
    r = b['rules']
    home = f" Your Letterboxd diary fills film squares too, for less (+{r['home_line']} and +{r['home_full']})." if r.get('home') else ''
    embed.set_footer(text=f"It fills in as you see films. First line +{r['line']} 🍿, full card +{r['full']} 🍿.{home}")
    return embed


def bingo_card(b):
    """The same for everyone (bingo.score_card): which squares are filled, not what with."""
    done = [s['label'] for s in b['squares'] if s['done'] and s['key'] != 'free']
    return card(f"{plain(b['name'])}'s bingo card, {b['month_label']}",
                '\n'.join([_grid(b['squares']), '', 'Full card.' if b['full'] else 'Bingo.' if b['line'] else f"{b['filled']} of 8.",
                           *([f'Filled: {both(done)}.'] if done else [])]), f'{SITE_URL}/play/bingo')


# ─── Who to challenge ─────────────────────────────────────────────────────────

def scout_embed(got):
    """Your record, the club's best, and the three best people to challenge, each with why (scout.py)."""
    s, lines, you = got['stats'], [], got['stats'].get('you')
    if you and you['played']:
        lines.append(f"You've won {you['won']} and lost {you['lost']}."
                     + (f" {plain(you['nemesis']['user']['name'])} beats you most." if you.get('nemesis') else '')
                     + (f" You're best at {you['best_game']['label']}." if you.get('best_game') else ''))
    for row in s['club'][:4]:
        who = [plain(row[k]['name']) for k in ('user', 'other') if row.get(k)]
        lines.append(f"{row['label']}: {' and '.join(who) + ', ' if who else ''}{row['value']}")
    if not got['picks']:
        lines += ['', 'Nobody else in the club can play yet.']
    for p in got['picks'][:3]:
        k, v = p['kernels'], p['versus']
        lines += ['', f"**{plain(p['user']['name'])}**: {p['tag']['label'].lower()}", *p['why'][:2],
                  f"{k['them']} 🍿 to your {k['you']}." + (f" You're {v['won']} and {v['lost']} against each other." if v['played'] else '')]
    return card('Who to challenge', '\n'.join(lines).strip(), f'{SITE_URL}/play/challenges')


def roast_embed(r):
    return card(f"A roast of {plain(r['about'])}", plain(r['roast']))


def roast_card(r):
    """The same for everyone. It says "you" to whoever asked for it, so it says who that was."""
    return card(f"A roast of {plain(r['about'])}, for {plain(r['to'])}", plain(r['roast']))


# ─── Challenges ───────────────────────────────────────────────────────────────

def each(n, what='each'):
    """What everyone puts in, as one of the choices."""
    return f"{plural(n, 'kernel', 'kernels')} {what}" if n else 'No kernels, for bragging rights'


def closes(at, what='Closes'):
    return embeds.closes_line(at).replace('Voting closes', what) + '.'


def length(kind, label, questions, games):
    """What will be played: 'Trivia, 5 questions'."""
    ask = plural(questions, 'question', 'questions')
    if kind == 'gauntlet':
        return f'A gauntlet: {number(games)} random games, {ask} in each'
    return f"{label}, {'one run, longest streak wins' if kind == 'higher_lower' else ask}"


def costs(stake, available, what='Sending it'):
    """What making one does to your kernels, before you do."""
    return f'{what} puts {stake} of your {available} 🍿 on the line.' if stake else None


def new_embed(b, s, names, wrong=None):
    """A challenge being set up: who, what, how much and until when, and what's wrong with it."""
    seats = f"{number(b['seats'])} open seat{'s' if b['seats'] != 1 else ''}" if b['seats'] else ''
    who = both(names + ([seats] if seats else [])) if names else seats and start(seats)
    lines = [f'Against {who}.' if names else f'{who}, for anyone in the club.' if who else 'Nobody yet. Pick who, or leave a seat open under More options.', '',
             f"{length(b['kind'], b['label'], b['questions'], b['games'])}. {each(b['stake'])}.", closes(s['closes'][b['closes']])]
    if b['reveal'] == 'live':
        lines.append('Scores show as each player finishes.')
    if b['visibility'] == 'players':
        lines.append('Only the players can see it.')
    said = wrong or costs(b['stake'], s['available'])
    return card('Challenge someone', '\n'.join([*lines, *(['', said] if said else [])]))


def _payload(c):
    """A challenge as one member sees it, in the shape its titles are made from (wording.challenge_opens, challenge_result)."""
    by = c['created_by']
    return {'game': c['games_line'], 'games': len(c['rounds']), 'kind': c['kind'], 'status': c['status'], 'by': by['name'], 'stake': c['stake'], 'pot': c['pot'],
            'players': [{**p, 'name': p['user']['name'], 'invited': p['user']['id'] != by['id'] and not p.get('seat')}
                        for p in c['players'] if p['status'] not in ('declined', 'expired')]}


def challenge_title(c):
    p, t = _payload(c), c.get('tournament')
    if c['status'] == 'done':
        return wording.challenge_result(p)[0]
    if c['status'] == 'cancelled':
        return f"Called off: {no_icon(c['label'])}"
    return f"{t['match']}: {no_icon(c['label'])}" if t else wording.challenge_opens(p)


def net(n, stake):
    return f' ({embeds._signed(n)} 🍿)' if n is not None and stake else ''


def _player(c, p):
    score = ''
    if p.get('score') is not None:
        score = f": {p['score']}"
        if c.get('gauntlet') and p.get('rounds_won') is not None:
            score = f": {plural(p['rounds_won'], 'game', 'games')}, {p['score']} scored"
    how = '' if score and p['status'] == 'finished' else f", {embeds.STATUS_WORDS.get(p['status'], p['status'])}"
    return f"**{plain(p['user']['name'])}**{how}{score}{net(p.get('net'), c['stake'])}"


def backing(b, people, until):
    """What's been put on the players, and yours."""
    if not (b['allowed'] and (b['count'] or b['open'])):
        return []
    lines = ['', '. '.join(([f"{b['total']} 🍿 backing from {b['count']}"] if b['count'] else [])
                           + ([f'You can back a player until {until}'] if b['open'] else [])) + '.']
    if b.get('mine'):
        on = next((p['user']['name'] for p in people if p['user']['id'] == b['mine']['backing_id']), 'somebody')
        lines.append(f"You put {b['mine']['amount']} 🍿 on {plain(on)}{net(b['mine'].get('net'), True)}.")
    return lines


def challenge_embed(c, note=None):
    """A challenge as one member sees it (challenges.as_dict): what's played and for how much, until when, and everyone in it."""
    t, on = c.get('tournament'), c['status'] == 'open'
    lines = [note, ''] if note else []
    if t:
        lines.append(f"{no_icon(t['title'])}. One winner goes on.")
    if c.get('gauntlet'):
        what = f"{start(plural(len(c['rounds']), 'game', 'games'))}: {', '.join(r['label'] for r in c['rounds'])}. Most games won takes it."
    else:
        what = f"{length(c['kind'], c['label'], c.get('questions') or 0, 1)}."
    lines += [what, f"{c['stake']} 🍿 each, pot {c['pot']} 🍿." if c['stake'] else None if t else 'For bragging rights.']
    if on:
        lines += [closes(c['closes_at']), 'Scores show as each player finishes.' if c['reveal'] == 'live' else 'Scores stay sealed until everyone has played.',
                  wording.seats(c['seats_left'])]
    elif c['status'] == 'cancelled':
        lines.append('Nothing changed hands.')
    who = sorted(c['players'], key=lambda p: -(p['score'] if p.get('score') is not None else -1)) if c['status'] == 'done' else c['players']
    lines += ['', *(_player(c, p) for p in who), *backing(c['backing'], c['players'], 'the first one finishes')]
    return card(challenge_title(c), '\n'.join(x for x in lines if x is not None), f"{SITE_URL}/challenges/{c['id']}")


def _standing(c):
    """Where one is, for whoever's looking at the list."""
    mine = c['you']['status']
    if c['status'] == 'open':
        return {'invited': 'waiting for your answer', 'accepted': 'your turn', 'finished': "you've played"}.get(mine, 'open')
    if c['status'] == 'cancelled':
        return 'called off'
    won = [plain(p['user']['name']) for p in c['players'] if p.get('winner')]
    return f'{both(won)} won' if won else 'nobody played'


def _in(c):
    return [p['user']['name'] for p in c['players'] if p['status'] not in ('declined', 'expired')]


def _for(c):
    return f", {each(c['stake'])}" if c['stake'] else ''


def challenge_option(c):
    """One in a list to pick from: (what, its id, how it stands)."""
    what = c['tournament']['match'] if c.get('tournament') else c['label']
    return f"{what}: {both(_in(c))}", c['id'], start(_standing(c)) + _for(c)


def challenges_embed(rows, available, clubs):
    lines = [f"**{c['tournament']['match'] if c.get('tournament') else c['label']}**: {both([plain(n) for n in _in(c)])}"
             f"{_for(c)}. {start(_standing(c))}." for c in rows]
    none = 'The club has no open challenges.' if clubs else "You aren't in any challenges."
    return card("The club's challenges" if clubs else 'Your challenges',
                f'{embeds.fit_lines(lines, 3600) or none}\n\nYou have {available} 🍿 to put in.', f'{SITE_URL}/play/challenges')


def back_embed(c, on=None, what='challenges'):
    """Backing: who, then how much."""
    top = c['backing']['max']
    said = f"How much on **{plain(on)}**? It's {top} 🍿 at most." if on else f'Up to {top} 🍿 on one player. It comes back with more if they win.'
    return card('Back a player', said, f"{SITE_URL}/{what}/{c['id']}")


# ─── Tournaments ──────────────────────────────────────────────────────────────

OPEN_FOR = {'hour': 'an hour', 'tonight': 'till tonight', 'day': 'a day'}
PLACES = {1: 'Won', 2: 'Second', 3: 'Third'}


def _prize(label):
    return 'Winner takes all.' if 'all' in label else f'Split {label} between the top three.'


def new_cup_embed(b, s, names, wrong=None):
    """A tournament being set up: the format, what's played, who, and what it takes to enter, and what's wrong with it."""
    fmt, seats = b['format'], f"{number(b['seats'])} open seat{'s' if b['seats'] != 1 else ''}" if b['seats'] else ''
    who = both(names + ([seats] if seats else [])) if names else seats and start(seats)
    what, fresh = length(b['kind'], b['label'], b['questions'], b['games']), ''
    if b['kind'] in ('random', 'gauntlet'):
        what, fresh = what[0].lower() + what[1:], ', drawn again for each match'
    lines = [f'With {who}.' if names else f'{who}, for anyone in the club.' if who else 'Nobody yet.', '',
             f"{fmt['label']}, for {fmt['min']} to {fmt['max']} players.",
             f"Each match: {what}{fresh}. It stays open {OPEN_FOR[b['match_time']]}.",
             f"{each(b['stake'], 'to enter')}.{' ' + _prize('60 / 30 / 10' if b['payout'] == 'top3' else 'all') if b['stake'] else ''}",
             closes(s['closes'][b['closes']], 'Entries close')]
    if b['reveal'] == 'live':
        lines.append('Scores show as each player finishes.')
    if b['visibility'] == 'players':
        lines.append('Only the players can see it.')
    said = wrong or costs(b['stake'], s['available'], 'Setting it up')
    return card('Start a tournament', '\n'.join([*lines, *(['', said] if said else [])]))


def _side(x):
    return plain(x['user']['name']) if x and x.get('user') else None


def _until(at):
    return f', closes <t:{int(datetime.fromisoformat(at).timestamp())}:R>' if at else ''


def _match(x):
    """A match in the bracket: who won it and by how much (level, the faster one did), or until when it's open."""
    a, b, scores = x['a'], x['b'], x.get('scores') or {}
    if x['status'] == 'open':
        return f"{x['label']}: {_side(a)} and {_side(b)}{_until(x.get('closes_at'))}"
    if x['winner_id'] == ((b or {}).get('user') or {}).get('id'):
        a, b = b, a
    said = [scores.get(str(p['user']['id'])) for p in (a, b)]
    by = '' if None in said else f' by being faster, {said[0]} each' if said[0] == said[1] else f', {said[0]} to {said[1]}'
    return f"{x['label']}: **{_side(a)}** beat {_side(b)}{by}"


def cup_title(t):
    if t['status'] == 'cancelled':
        return f"Called off: {t['format_label']}"
    first = next((p['user']['name'] for p in t['players'] if p.get('place') == 1), None)
    return wording.cup_title({'by': t['created_by']['name'], 'status': t['status'], 'places': [first]})


def _entrant(t, p):
    out, seed = '', f"#{p['seed']} " if p['seed'] else ''
    if t['status'] == 'open':
        out = f", {embeds.STATUS_WORDS.get(p['status'], p['status'])}"
    elif t['status'] == 'running' and not p['alive']:
        out = ', out'
    place = f"{PLACES[p['place']]}: " if p.get('place') in PLACES else ''
    return f"{place}{seed}**{plain(p['user']['name'])}**{out}{net(p.get('net'), t['stake'])}"


def cup_embed(t, note=None):
    """A tournament as one member sees it (tournaments.as_dict): how it works, everyone in it, and the matches so far."""
    lines = [note, ''] if note else ['Your match is ready. 30 seconds a question.', ''] if t['you'].get('match') else []
    lines += [f"{t['format_label']}. Each match: {no_icon(t['games_line'])}, open {OPEN_FOR[t['match_time']]}.",
              f"{t['stake']} 🍿 to enter, pot {t['pot']} 🍿. {_prize(t['payout_label'])}" if t['stake'] else 'For bragging rights.']
    if t['status'] == 'open':
        lines += [closes(t['closes_at'], 'Entries close'), f"It takes {t['min_players']} to {t['max_players']} players.",
                  *([wording.seats(t['seats_left'])] if t['seats_left'] else [])]
    elif t['status'] == 'cancelled':
        lines.append('Nothing changed hands.')
    people = sorted((p for p in t['players'] if p['status'] not in ('declined', 'expired')), key=lambda p: (p['place'] or 99, p['seed'] or 99))
    lines += ['', *(_entrant(t, p) for p in people)]
    played = [x for part in ('winners', 'losers', 'league', 'final') for x in t['bracket'][part] if x['status'] in ('open', 'done')]
    shown = [x for x in played if x['status'] == 'open'] + [x for x in played if x['status'] == 'done'][-6:]
    if shown:
        lines += ['', *(_match(x) for x in shown[:10])]
    if t.get('standings'):
        lines += ['', 'Won, lost and scored so far:' if t['status'] == 'running' else 'Won, lost and scored:',
                  *(f"{n}. {plain(r['user']['name'])}: {r['won']}, {r['lost']}, {r['score']}" for n, r in enumerate(t['standings'], 1) if r.get('user'))]
    lines += backing(t['backing'], t['players'], 'the first match is decided')
    return card(cup_title(t), '\n'.join(lines), f"{SITE_URL}/tournaments/{t['id']}")


def _cup_standing(t):
    """Where one is, for whoever's looking at the list."""
    if t['status'] == 'open':
        return {'invited': 'waiting for your answer', 'accepted': "you're in"}.get(t['you']['status'], 'taking entries')
    if t['status'] == 'running':
        return 'your match is ready' if t['you'].get('match') else 'under way'
    first = next((p['user']['name'] for p in t['players'] if p.get('place') == 1), None)
    return f'{plain(first)} won' if first else 'called off'


def cup_option(t):
    """One in a list to pick from: (what, its id, how it stands)."""
    return f"{t['created_by']['name']}'s: {t['format_label']}", t['id'], f'{start(_cup_standing(t))}, {no_icon(t["games_line"])}'


def cups_embed(rows, clubs):
    lines = [f"**{plain(t['created_by']['name'])}'s {t['format_label'].lower()}**: {no_icon(t['games_line'])}"
             f"{', ' + each(t['stake'], 'to enter') if t['stake'] else ''}. {start(_cup_standing(t))}." for t in rows]
    none = 'The club has no tournaments on.' if clubs else "You aren't in any tournaments."
    return card("The club's tournaments" if clubs else 'Your tournaments', embeds.fit_lines(lines, 3800) or none, f'{SITE_URL}/play/challenges')
