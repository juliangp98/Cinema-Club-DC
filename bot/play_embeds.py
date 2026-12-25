"""The cards /play's menus show: the start, trivia, the quiz games, the bingo card, who to
challenge. (What the bot posts by itself, and a question in play, are in embeds.py.)

A `*_card` is what everyone sees when somebody posts theirs. It's built from its own payload,
which never has the question, the answer or what's still secret in it.
"""
import time
from datetime import datetime

import discord

import embeds
import wording
from embeds import AMBER, SITE_URL, plural
from icon_set import place
from wording import both, number, plain, start


def card(title, words, url=None):
    return discord.Embed(title=embeds._short(title), description=(words or '')[:4000] or None, colour=AMBER, url=url)


# ─── The start ────────────────────────────────────────────────────────────────

def hub_embed(p, note=None):
    """What's waiting on you, and your kernels. `note`: why there's nothing to play."""
    lines, t, ch = [], p.get('trivia') or {}, p.get('challenges') or {}
    if p.get('puzzle') and not p['puzzle']['done'] and p.get('takes_part', True):
        lines.append(f"Today's puzzle: {p['puzzle']['label']}.")
    if t.get('to_answer'):
        lines.append("The question of the day. One try.")
    elif t.get('waiting'):
        lines.append('The trivia question you asked for.')
    lines += [f"**{plain(c['by'])}** challenged you to {c['game']}." for c in ch.get('invites', [])[:3]]
    lines += [f"**{plain(c['by'])}** invited you to a tournament: {c['title']}." for c in ch.get('tournaments', [])[:2]]
    lines += [f"Your turn{' against ' + plain(c['against']) if c.get('against') else ''}: {c['game']}." for c in ch.get('your_turn', [])[:3]]
    lines += [f"Your ballot for **{plain(x['title'])}**." for x in p.get('polls', []) if not x['you_voted'] and p.get('takes_part', True)][:3]
    k = p['kernels']
    mine = f"You have {k['kernels']} 🍿, with {k['allowance']['give_left']} to give and {k['allowance']['take_left']} to take this week."
    return card('Waiting on you' if lines else 'Play', '\n'.join([*(lines or [note or "Nothing's waiting on you."]), '', mine]), f'{SITE_URL}/play')


# ─── Trivia ───────────────────────────────────────────────────────────────────

def trivia_result_embed(q):
    """A question they've answered: right or not, the answer and a fact, and for the day's how everyone's doing."""
    st, won = q.get('stats') or {}, f" +{q['earned']} 🍿" if q.get('earned') else ''
    said = f'Right.{won}' if q['mine']['correct'] else plain(q['missed'])
    got, of = st.get('correct', 0), st.get('answered', 0)
    how = "You're the first to answer." if of <= 1 else f'{start(number(got))} of {number(of)} got it so far.' if got else f'Nobody of {number(of)} has got it so far.'
    tally = [] if q.get('anytime') else [f"{how} There's a new one tomorrow."]
    return embeds.question_picture(card(embeds.question_title(q, 'Trivia' if q.get('anytime') else 'Question of the day'), '\n'.join(
        [embeds.question_words(q), '', said, *([plain(q['more'])] if q.get('more') else []), *tally]), f'{SITE_URL}/play/trivia'), q)


def trivia_yesterday_embed(q):
    """Yesterday's question, over: the answer and a fact, whether they had it, and how many did."""
    mine = q.get('mine')
    said = "You didn't answer this one." if not mine else f"You got it. +{q['earned']} 🍿" if mine['correct'] else plain(q['missed'])
    return embeds.question_picture(card(embeds.question_title(q, "Yesterday's question"), '\n'.join(filter(None, [
        embeds.question_words(q) + '\n', said, plain(q['more']) if q.get('more') else None, wording.how_many_got_it(q)])), f'{SITE_URL}/play/trivia'), q)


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


# ─── The day's puzzle ─────────────────────────────────────────────────────────

def _film(f):
    return f"**{plain(f['title'])}**{' (' + str(f['year']) + ')' if f.get('year') else ''}"


def _cut(x, floors):
    """How a question of Deep cuts went, and how deep it could have gone."""
    said = f"{_film(x['film'])}: {floors[x['film']['floor']]['name']}, {x['film']['points']} points" if x['film'] else 'Out of time.' if x['how'] == 'time' else 'Skipped.'
    deepest = f"\n-# The deepest: {both([plain(f['title']) for f in x['deepest']])}" if x['deepest'] else ''
    return f"{x['ask']}\n{said}{deepest}"


def _reel(g):
    return f"**{g['name']}**: {both([plain(f['title']) for f in g['films']])}"


REELS_SAID = {'found': "That's a group.", 'three': 'Three of those go together.', 'no': 'Not a group.'}


def daily_embed(p, sheet, picked=0):
    """Today's puzzle, before it's begun or in the middle of it. `sheet`: the picture of where they are; `picked`: how many films, in Four reels."""
    now, face = p['play'], None
    if not now:
        words = f"{p['blurb']}\n\nEveryone gets the same one, once."
    elif p['kind'] == 'deep_cuts':
        q = now['question']
        if q:
            face, sheet = q['photo'], None                        # (the lift waits: what's asked and the clock are all there is to see)
            wrong = f"“{plain(q['not_one'])}” doesn't fit. Try another.\n\n" if q['not_one'] else ''
            words = f"{wrong}**{q['ask']}**\n\nTime's up <t:{int(time.time() + q['left'])}:R>. Wrong ones only cost you time."
        elif now['log']:
            words = f"{_cut(now['log'][-1], now['floors'])}\n\n{plural(now['points'], 'point', 'points')}, {plural(now['of'] - now['n'], 'question', 'questions')} to go."
        else:
            words = f"{p['blurb']}\n\nYou get 60 seconds for each here, from when you see it."
    elif p['kind'] == 'four_reels':
        said = f"{REELS_SAID[now['last']]} " if now['last'] else ''
        words = '\n'.join([*map(_reel, now['groups']), *([''] if now['groups'] else []), f"{said}{plural(now['left'], 'mistake', 'mistakes')} left.",
                           'Press Submit, or a film to put it back.' if picked == 4 else f"Pick {'four that go together' if not picked else f'{number(4 - picked)} more'}."])
    else:
        words = embeds._run({**now, 'score': now['right']}, embeds.said_last(now['last']))
    return _puzzled(p, words, sheet, face)


def _puzzled(p, words, sheet, face=None, over=False):
    embed = embeds._sheet(card(p['label'], words, f'{SITE_URL}/play/daily'), sheet)
    if face:
        embed.set_thumbnail(url=face)
    worth = f"Up to {p['most']} 🍿, once a day. " if p['most'] else ''
    embed.set_footer(text=f"{'There’s a new one after midnight. ' if over else worth}Only you see this.")
    return embed


def daily_over_embed(p, sheet):
    """How it went, how that compares, and what the answers were."""
    now, r = p['play'], p['results']
    everyone, club = r['everyone'], [x for x in r['club'] if not x['you']]
    words = [f"You {now['said']}." + (f" +{now['earned']} 🍿" if now['earned'] else '')]
    if everyone:
        words.append(f"Better than {everyone['beat']}% of the {plural(everyone['others'], 'other person', 'other people')} who've played today's.")
    if r['streak'] and r['streak'] > 1:
        words.append(f"{start(number(r['streak']))} days in a row.")
    if p['kind'] == 'deep_cuts':
        words += ['', *(f'{_cut(x, now["floors"])}\n' for x in now['log'])]
    elif p['kind'] == 'four_reels':
        words += ['', *map(_reel, now['groups'])]
    else:
        words += ['', embeds._run({**now, 'score': now['right']}, embeds.said_last(now['last']))]
    embed = _puzzled(p, '\n'.join(words), sheet, over=True)
    if club:
        embed.add_field(name='The club', inline=False, value='\n'.join(f"**{plain(x['user']['name'])}** {x['said']}" for x in club[:8])[:1024])
    return embed


def daily_card(s):
    """How somebody's went, for everyone (daily.card): never an answer."""
    return card(s['label'], f"**{plain(s['name'])}** {s['said']}.", f'{SITE_URL}/play/daily')


# ─── Quiz games ───────────────────────────────────────────────────────────────

def _pay(g):
    if g.get('nothing'):
        return g['nothing']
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


def suggested_embed(mine):
    """The emoji puzzles you've suggested, and how to suggest one."""
    lines = ["Tell a film's story in 3 to 10 emojis. An organizer or admin says if it goes in the game here, and you'll never be asked your own.",
             *([] if mine['left'] else ['', "You have as many waiting as you can. Until one's been looked at, you can only write one of those again."])]
    for p in mine['puzzles']:
        film = p['film']
        lines += ['', f"{p['emojis']}  **{plain(film['title'])}**{' (' + str(film['year']) + ')' if film['year'] else ''}", f"-# {p['says']}"]
    return card('Suggest a puzzle', '\n'.join(lines), f'{SITE_URL}/play/games')


def over_embed(r):
    """A round that's over (quizzes.result): the answer, and how it went."""
    embed = embeds.quiz_round_embed(r)
    if r['kind'] == 'higher_lower':
        embed.description += ', your best yet.' if r['new_best'] else f". Your best is {r['best']}." if r['best'] else '.'
    if r.get('not_this'):
        embed.description += ("\n-# This one won't come up again, for anyone." if r['not_this']['out']
                              else "\n-# Is the title in the picture? Not this one keeps it from coming up again.")
    return embed


def score_card(s):
    """How a round went, for everyone (quizzes.score_card): never the question or the answer."""
    who = f"**{plain(s['name'])}**"
    if s['run']:
        words = (f"{who} got {number(s['score'])} in a row{', a new best' if s['new_best'] else ''}." if s['score']
                 else f'{who} went out on the first one.')
    else:
        words = (f'{who} missed one.' if not s['score'] else
                 f"{who} got it with {plural(s['clues'], 'clue', 'clues')}." if s['clues'] else f'{who} got one right.')
    return card(embeds.game_title(s), words, f'{SITE_URL}/play/games')


# ─── Bingo ────────────────────────────────────────────────────────────────────

def _so_far(b):
    return 'Full card.' if b['full'] else 'Bingo. Next, the full card.' if b['line'] else f"{b['filled']} of 8. A line of three is bingo, and the middle is free."


def bingo_embed(b):
    """Your card for the month: the card as a picture, what each square asks for or what filled it, and the club's."""
    lines = []
    for s in b['squares']:
        if s['key'] != 'free':
            by = plain(s['by']['title']) if s.get('by') else f"{plain(s['home']['title'])}, at home" if s.get('home') else None
            lines.append(f"**{s['label']}**: {by}" if by else f"{s['label']}: {s['hint']}")
    embed = embeds._sheet(card(f"Bingo, {b['month_label']}", '\n'.join([_so_far(b), '', *lines]), f'{SITE_URL}/play/bingo'), b.get('sheet'))
    club = [f"{plain(r['user']['name'])} {r['filled']}" + (', bingo' if r['line'] else '') for r in b.get('club', [])[:6]]
    if club:
        embed.add_field(name='The club, out of 8', value='\n'.join(club)[:1024], inline=False)
    r = b['rules']
    home = f" Your Letterboxd diary fills film squares too, for less (+{r['home_line']} and +{r['home_full']})." if r.get('home') else ''
    embed.set_footer(text=f"It fills in as you see films. First line +{r['line']} 🍿, full card +{r['full']} 🍿.{home}")
    return embed


def bingo_won_embed(b):
    """The DM when you get bingo, or fill the card: what did it, what it's worth, what's left, and the card itself."""
    won = b['win']
    did = next((s for s in b['squares'] if s['key'] == won['square']), None)
    film = did and (did.get('by') or did.get('home') or {}).get('title')
    left = 8 - b['filled']
    return embeds._sheet(card(wording.bingo_win({**won, 'name': 'You', 'month_label': b['month_label'].split()[0]}), '\n'.join(filter(None, [
        ' '.join(filter(None, [did and f"The “{did['label']}” square did it{f', with {plain(film)}' if film else ''}.", won['kernels'] and f"+{won['kernels']} 🍿"])),
        left and f"{start(number(left))} {'square' if left == 1 else 'squares'} to go for the full card."])), f'{SITE_URL}/play/bingo'), b['sheet'])


def bingo_card(b):
    """The same for everyone (bingo.score_card): the films on it are only ones the channel has heard about."""
    done = [s['label'] for s in b['squares'] if s['done'] and s['key'] != 'free']
    return embeds._sheet(card(f"{plain(b['name'])}'s bingo card, {b['month_label']}",
                              ' '.join(['Full card.' if b['full'] else 'Bingo.' if b['line'] else f"{b['filled']} of 8.",
                                        *([f'Filled: {both(done)}.'] if done and not b['full'] else [])]), f'{SITE_URL}/play/bingo'), b.get('sheet'))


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
        k, why = p['kernels'], p['why'][:2]
        gap = f"{abs(k['them'] - k['you'])} 🍿 more"                     # (when one of the reasons is that, it's been said)
        lines += ['', f"**{plain(p['user']['name'])}**: {p['tag']['label'].lower()}", *why,
                  *([] if any(gap in w for w in why) else [f"{k['them']} 🍿 to your {k['you']}."])]       # (unless a reason says so)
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
            'backing': c['backing'], 'tournament': c.get('tournament'), 'players': [{**p, 'name': p['user']['name'], 'invited': p['user']['id'] != by['id'] and not p.get('seat')}
                        for p in c['players'] if p['status'] not in ('declined', 'expired')]}


def challenge_title(c):
    p = _payload(c)
    if c['status'] == 'done':
        return wording.challenge_result(p)[0]
    if c['status'] == 'cancelled':
        return f"{'Declined' if c.get('declined') else 'Called off'}: {c['label']}"
    return wording.challenge_opens(p)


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
        lines.append(f"{t['title']}. A tie goes to the faster player.")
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
    if c['you']['can_rematch'] and not c.get('rematch') and c.get('posted') and c.get('share') != 'never':
        lines += ['', 'A rematch goes up in the channel, like this one did.']
    return card(challenge_title(c), '\n'.join(x for x in lines if x is not None), f"{SITE_URL}/challenges/{c['id']}")


def asked_embed(c, title, posted=False):
    """A decided challenge, question by question: what was asked, the right answer and who got it. `posted`: in the channel,
    where some of them may have no name."""
    names = {p['user']['id']: p['user']['name'] for p in c['players'] if p.get('user')}
    lines, several = [], len(c['results']) > 1
    for n, game in enumerate(c['results'], 1):
        won = [w if posted else names.get(w) for w in game['winners']]
        if several:
            lines += ['', f"**Game {n}, {game['label']}**: {_got(won, 'nobody')}"]
        for i, q in enumerate(game['questions'], 1):
            got = q['right'] if posted else [names.get(int(uid)) for uid, a in q['answers'].items() if a['right']]
            what = plain(q['what'] or '') or embeds._short(plain(q['prompt'] or ''), 90)
            lines.append(f"{i}. {what + ('' if what.endswith('?') else ':') + ' ' if what else ''}**{embeds._short(plain(q['answer'] or '?'), 120)}**. {_got(got, 'Nobody')}")
    embed = card(title, embeds.fit_lines(lines[1:] if several else lines, 3900), f"{SITE_URL}/challenges/{c.get('id') or c['challenge_id']}")
    pictures = [q['picture']['poster_url'] for game in c['results'] for q in game['questions'] if embeds._image_url(q['picture'].get('poster_url'))]
    if pictures:
        embed.set_thumbnail(url=pictures[0])
    return embed


def _got(who, nobody):
    """Who got one: those with a name, then how many more."""
    named = [plain(n) for n in who if n]
    more = len(who) - len(named)
    if more:
        named.append(f'{number(more)} more' if named else plural(more, 'member', 'members'))
    return both(named) if named else nobody


def _standing(c):
    """Where one is, for whoever's looking at the list."""
    mine = c['you']['status']
    if c['status'] == 'open':
        return {'invited': 'waiting for your answer', 'accepted': 'your turn', 'finished': "you've played"}.get(mine, 'open')
    if c['status'] == 'cancelled':
        return 'declined' if c.get('declined') else 'called off'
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
    lines += [f"{t['format_label']}. Each match: {t['games_line']}, open {OPEN_FOR[t['match_time']]}.",
              f"{t['stake']} 🍿 to enter, pot {t['pot']} 🍿. {_prize(t['payout_label'])}" if t['stake'] else 'For bragging rights.']
    if t['status'] == 'open':
        lines += [closes(t['closes_at'], 'Entries close'), f"It takes {t['min_players']} to {t['max_players']} players.",
                  *([wording.seats(t['seats_left'])] if t['seats_left'] else [])]
    elif t['status'] == 'cancelled':
        lines.append('Nothing changed hands.')
    people = sorted((p for p in t['players'] if p['status'] not in ('declined', 'expired')), key=lambda p: (p['place'] or 99, p['seed'] or 99))
    lines += ['', *(_entrant(t, p) for p in people)]
    played = [x for part in ('winners', 'losers', 'league', 'final') for x in t['bracket'][part] if x['status'] in ('open', 'done')]
    sheet = t.get('sheet')                                       # the bracket: with that there, the last results are enough
    shown = [x for x in played if x['status'] == 'open'] + [x for x in played if x['status'] == 'done'][-2 if sheet else -6:]
    if shown:
        lines += ['', *(_match(x) for x in shown[:10])]
    if t.get('standings'):                                       # in words too: a picture here can't be read aloud
        lines += ['', 'Won, lost and scored so far:' if t['status'] == 'running' else 'Won, lost and scored:',
                  *(f"{place(n)} {plain(r['user']['name'])}: {r['won']}, {r['lost']}, {r['score']}" for n, r in enumerate(t['standings'], 1) if r.get('user'))]
    lines += backing(t['backing'], t['players'], 'the first match is decided')
    return embeds._sheet(card(cup_title(t), '\n'.join(lines), f"{SITE_URL}/tournaments/{t['id']}"), sheet)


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
    return f"{t['created_by']['name']}'s: {t['format_label']}", t['id'], f'{start(_cup_standing(t))}, {t["games_line"]}'


def cups_embed(rows, clubs):
    lines = [f"**{plain(t['created_by']['name'])}'s {t['format_label'].lower()}**: {t['games_line']}"
             f"{', ' + each(t['stake'], 'to enter') if t['stake'] else ''}. {start(_cup_standing(t))}." for t in rows]
    none = 'The club has no tournaments on.' if clubs else "You aren't in any tournaments."
    return card("The club's tournaments" if clubs else 'Your tournaments', embeds.fit_lines(lines, 3800) or none, f'{SITE_URL}/play/challenges')


# ─── Polls ────────────────────────────────────────────────────────────────────
# A ballot, a draft and the answers are only ever for the person looking. What the channel gets is
# embeds.poll_post_embed, and open_polls_embed for several at once.

TIERS = {1: 'Hunch', 2: 'Likely', 3: 'Lock'}          # poll_rules.TIERS, as a pick's confidence is kept


def _poll_state(p):
    """Where a poll is, and how far you've got with it."""
    if p['status'] != 'open':
        return 'finalized' if p['status'] == 'scored' else 'voting is closed'
    of, n = p['questions'], p['answered']
    return 'open, ' + ("you haven't voted" if not n else "you've voted" if n >= of else f"you've answered {n} of {of}")


def poll_option(p):
    """One in a list to pick from: (what, its id, how it stands)."""
    return p['title'], p['id'], start(_poll_state(p))


def polls_embed(rows):
    lines = [f"**{plain(p['title'])}**: {_poll_state(p)}{_until(p['closes_at']) if p['status'] == 'open' else ''}." for p in rows]
    return card('Polls', embeds.fit_lines(lines, 3800) or 'No polls are open, and none closed in the last 60 days.', f'{SITE_URL}/play/polls')


def open_polls_embed(rows):
    """Several open polls, for the channel."""
    lines = [f"**[{plain(p['title'])}]({SITE_URL}/polls/{p['id']})**: {plural(p['category_count'], 'question', 'questions')}{_until(p['closes_at'])}" for p in rows]
    return card('Open polls', embeds.fit_lines(lines, 3800) + '\n\nTap **Vote** for a ballot only you see.', f'{SITE_URL}/play/polls')


def poll_embed(p):
    """A poll itself, for one member: what its post says, and how far they've got."""
    embed = embeds.poll_post_embed(p)
    if p['answered']:
        embed.description += f"\n\nYou've answered {p['answered']} of {p['categories']}."
    return embed


def locks_left(poll):
    """How many more picks this member can call a Lock (None: no limit, or not that kind of poll)."""
    limit = (poll.get('rules') or {}).get('locks')
    return None if poll.get('scoring_mode') != 'tiers' or limit is None else max(0, limit - (poll.get('locks_used') or 0))


def _your_pick(cat, mode, rules):
    names, picks = {o['id']: plain(o['text']) for o in cat['options']}, cat['picks']
    if not picks:
        return 'No pick yet.'
    if mode == 'ranked':
        return 'Your picks: ' + ', '.join(f"{p['rank']}. **{names.get(p['option_id'], '?')}**" for p in picks)
    p = picks[0]
    tier = min(max(p.get('confidence') or 1, 1), 3)
    sure = f", {p['confidence']} 🍿" if mode == 'confidence' else f", {TIERS[tier]} ({rules['points'][tier - 1]} 🍿)" if mode == 'tiers' else ''
    return f"Your pick: **{names.get(p['option_id'], '?')}**{sure}"


def _nominee(cat, n, o):
    """A nominee, numbered when there's a picture that numbers them, with the line under it."""
    return f"{f'`{n}` ' if cat.get('sheet') else ''}{plain(embeds.answer_text(o))}"


def _split(cat):
    """How everyone voted: the most picked first, the answer in bold once there is one, and which is yours."""
    picked, win, rows = {p['option_id'] for p in cat['picks']}, cat.get('correct_option_id'), []
    count = lambda o: cat['split'].get(str(o['id']), 0)
    for n, o in sorted(enumerate(cat['options'], 1), key=lambda x: -count(x[1])):
        won, yours = o['id'] == win, o['id'] in picked
        said = f'**{_nominee(cat, n, o)}**, the answer' if won else _nominee(cat, n, o)
        rows.append(f"{said}{' and your pick' if won and yours else ', your pick' if yours else ''}: {round(100 * count(o) / (cat['voters'] or 1))}%")
    return [f"How everyone voted, {plural(cat['voters'], 'ballot', 'ballots')}:", *rows[:15]]


def ballot_embed(ballot, i):
    """One question of your ballot. Open: your pick, and once you've picked, how everyone voted. Closed: how everyone
    voted. An answer members can see (all at the end, or one by one in a live poll) is in bold, with what yours earned."""
    poll, cats = ballot['poll'], ballot['categories']
    cat, mode, is_open = cats[i], poll['scoring_mode'], poll['status'] == 'open'
    votes = poll.get('you_vote', True)                       # (read-only: it's the poll to look at, not a ballot)
    where, locks = f'{i + 1} of {len(cats)}. ' if len(cats) > 1 else '', locks_left(poll) if votes else None
    lines = [f"### {plain(cat['title'])}"]
    if is_open:
        so_far = f"You've answered {ballot['answered']}." if where and votes else ''
        lines += [' '.join(x for x in (where.strip(), so_far, locks is not None and f"{plural(locks, 'Lock', 'Locks')} left.") if x),
                  "Its answer is in, so picks are locked." if cat.get('locked') else '', _your_pick(cat, mode, poll.get('rules') or {}) if votes or cat['picks'] else '']
    else:
        lines += [f"{where}{'Finalized.' if poll['status'] == 'scored' else 'Voting is closed.'}"]
    lines = [x for x in lines if x]
    if 'split' in cat:
        lines += ['', *_split(cat)]
    elif is_open:
        lines += ['', *([_nominee(cat, n, o) for n, o in list(enumerate(cat['options'], 1))[:25]] + [''] if cat.get('sheet') else []),
                  'You see how everyone voted once you pick.']
    if cat.get('kernels') is not None:
        lines += ['', f"You {'lost' if cat['kernels'] < 0 else 'earned'} {abs(cat['kernels']) or 'no'} 🍿 here."]
    if ballot.get('score'):
        s = ballot['score']
        partly = '' if poll['status'] == 'scored' else f", with {ballot['decided']} of {len(cats)} answers in"
        lines += ['', f"Your score: {s['kernels']} 🍿, {s['correct']} of {s['total']} right, #{s['place']} of {s['of']}{partly}."]
    if is_open and poll.get('closes_at'):
        lines += ['', embeds.closes_line(poll['closes_at'])]
    embed = card(plain(poll['title']), '\n'.join(lines), f"{SITE_URL}/polls/{poll['id']}")
    live = poll.get('reveal') == 'live' and mode != 'none'
    if is_open:
        embed.set_footer(text=f"{poll.get('how') or ''}{' Picks save as you go.' if votes else ''}{' Answers show as they come in.' if live else ''}".strip())
    elif poll['status'] == 'closed' and mode != 'none':
        embed.set_footer(text='Answers show as they come in.' if live else "Results come once it's finalized.")
    embeds._sheet(embed, cat.get('sheet'))
    return embed


def new_poll_embed(ballots):
    return card('New poll', f"{'Pick an awards ballot, or describe' if ballots else 'Describe'} any poll and the AI drafts it. You see the draft first.")


LIVE_IN_DISCORD = {'post': "the poll's post updates", 'feed': 'each is posted under it', 'both': "the poll's post updates and each is posted under it"}


def draft_embed(d):
    """A poll that isn't made yet: its questions, how it's scored, when answers show and when it closes."""
    mode, live = d.get('scoring_mode') or 'none', d.get('reveal') == 'live'
    lines = [f"Check this first: {d['notes']}" if d.get('notes') else None, d.get('description'), d.get('how'),
             None if mode == 'none' else f"Answers show as you set them, and {LIVE_IN_DISCORD.get(d.get('live_discord') or 'both')}." if live
             else "Answers show when it's finalized.",
             f"Voting closes {datetime.fromisoformat(d['closes_at']).strftime('%a, %b %-d at %-I:%M %p')}." if d.get('closes_at') else None,
             'From all films.' if d.get('scope') == 'all' else "From what's showing locally."]
    embed = card(f"Draft: {plain(d['title'])}", '\n'.join(x for x in lines if x))
    for c in d['categories'][:8]:
        names = [embeds.answer_text({'text': o['text'], 'detail': (o.get('extra') or {}).get('detail')}) for o in c['options']]
        embed.add_field(name=c['title'][:256], inline=False,
                        value=plain(', '.join(names[:8]))[:480] + (f' and {len(names) - 8} more' if len(names) > 8 else '') or 'Nobody yet')
    if len(d['categories']) > 8:
        embed.add_field(name='And', value=f"{len(d['categories']) - 8} more questions", inline=False)
    embeds._sheet(embed, d.get('sheet'))
    return embed


def answers_embed(a, i, here):
    """Marking a poll's answers: one question's nominees (`here`: this page of them, numbered), with how many picked each."""
    poll, cat = a['poll'], a['categories'][i]
    rows = [f"{f'**{_nominee(cat, n, o)}**, the answer' if cat['answer'] == o['id'] else _nominee(cat, n, o)}: {plural(o['picks'], 'pick', 'picks')}" for n, o in here]
    when = ('Members see each answer as you set it, and that question locks.' if poll['live'] else
            'A plain vote, so nothing is scored.' if poll['scoring_mode'] == 'none' else
            "It's finalized, so a change counts right away." if poll['status'] == 'scored' else 'Members see the answers when you finalize.')
    state = {'open': 'Voting is open', 'closed': 'Voting is closed', 'scored': 'Finalized'}[poll['status']]
    embed = card(f"Answers: {plain(poll['title'])}", '\n'.join([
        f"### {plain(cat['title'])}", f"{i + 1} of {len(a['categories'])}. {state}, {plural(a['decided'], 'answer', 'answers')} set.", '', *rows, '', when]),
        f"{SITE_URL}/polls/{poll['id']}")
    embeds._sheet(embed, cat.get('sheet'))
    return embed
