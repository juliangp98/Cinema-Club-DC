"""The cards /play's menus show: the start, trivia, the quiz games, the bingo card, who to
challenge. (What the bot posts by itself, and a question in play, are in embeds.py.)

A `*_card` is what everyone sees when somebody posts theirs. It's built from its own payload,
which never has the question, the answer or what's still secret in it.
"""
import discord

import embeds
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
