"""Polls, under /play: what's open, your ballot, making one, marking its answers.

Whoever runs a poll (the club's organizers and admins, and whoever made it) marks its answers,
closes and reopens voting and finalizes it here too: the backend's rules, the same as the
site's. A ballot is only ever its owner's: nothing here can post one.

In an address: `p` which poll, `n` which question (from 1), `g` which page of its nominees,
`o` a nominee, `k` how sure you are, `r` which choice (1st, 2nd, 3rd), `a` what to do, `d` which
draft, `w` wrong picks lose kernels, `t` telling the channel. In the New poll form: `q` what it's
about, `b` which films, `s` the scoring, `a` when answers show.
"""
import json

import discord

import embeds
import play_embeds
from api import ApiError
from wording import nth, plain
from . import challenges, films, menu, threads      # used at call time, so the order they load in doesn't matter
from .shared import AI_WAIT, PUBLIC, SITE_URL, api, club, no_account, register, server_words

ONLY_ORGANIZERS = 'Only organizers and admins can make polls. Ask an admin for the Organizer role.'
GONE = 'That poll was deleted.'
LOCK = max(play_embeds.TIERS)
SCORING = [("Whatever suits it (the AI's pick)", ''), ('Plain vote (no right answers)', 'none'), ('Predictions: 1 🍿 per right pick', 'single'),
           ('Confidence, basic: Hunch, Likely or Lock', 'tiers'), ('Confidence, advanced: 1 to 10 🍿 on each pick', 'confidence'), ('Ranked top 3', 'ranked')]
ANSWERS = [("All at the end, when it's finalized", ''), ("Live: the poll's post updates", 'post'), ('Live: each answer is posted', 'feed'),
           ('Live: both', 'both')]


def _site(pid):
    return 'On the site', f'{SITE_URL}/polls/{pid}'


async def _get(m, path, **more):
    """A poll's thing from the backend, or why not."""
    try:
        return await api.get(f'/api/internal/{path}', **m.who, **more)
    except ApiError as e:
        raise _why(e) or e


def _why(e):
    said = e.body or ''
    if 'draft_not_found' in said:
        return menu.Sorry('That draft is gone.')
    if e.status == 404 and not no_account(e):
        return menu.Sorry(GONE)
    return None


# ─── What there is ────────────────────────────────────────────────────────────

@menu.screen('polls', parent='play', kind='polls')
async def listed(m):
    """What's open, then what closed in the last 60 days. Posted, it's the open ones, with a way to vote in each."""
    got = await _get(m, 'polls/mine')
    rows = got['polls']
    return menu.Card(play_embeds.polls_embed(rows), films.rows_of(
        rows and menu.pick('Which poll', [play_embeds.poll_option(p) for p in rows[:25]], menu.to('ballot', p=menu.PICK)),
        [menu.button(f"Vote: {p['title']}"[:80], menu.to('ballot', p=p['id']), 'main', members=True) for p in rows if p['status'] == 'open' and not p['answered']][:5],
        got['can_make'] and [menu.button('New poll', menu.to('poll-new'))]),
        site=('Polls on the site', f'{SITE_URL}/play/polls'), post=any(p['status'] == 'open' for p in rows))


@listed.public
async def listed_card(p):
    open_ = await api.get('/api/internal/polls', **PUBLIC, group_id=club())
    if not open_:
        raise menu.Sorry('No polls are open, so there was nothing to post.')
    if len(open_) == 1:
        return await about_card(p, p=open_[0]['id'])
    return menu.Card(play_embeds.open_polls_embed(open_), [
        [VoteButton('open', x['id'], label=f"Vote: {x['title']}", style=discord.ButtonStyle.primary) for x in open_[:5]]])


@menu.screen('poll', parent='polls', kind='polls')
async def about(m, p=''):
    """A poll itself, not your ballot: what it is, how it's scored, when it closes. This one can be posted."""
    x = await _get(m, f'polls/{int(p)}/about')
    is_open, votes = x['status'] == 'open', await m.takes_part()
    return menu.Card(play_embeds.poll_embed(x), films.rows_of([
        menu.button('The questions' if not votes else 'Vote' if is_open else 'Your ballot', menu.to('ballot', p=p), 'main' if is_open and votes else None),
        x['you_run'] and menu.button('Answers', menu.to('answers', p=p)),
        x['post_url'] and not m.dm and menu.link('See the post', x['post_url'])]),
        site=_site(p), own=x['share'], post=is_open and not x['posted'])


@about.public
async def about_card(_, p=''):
    try:
        x = await api.get(f'/api/internal/polls/{int(p)}/card', **PUBLIC, group_id=club())
    except ApiError as e:
        raise menu.Sorry("Voting is closed in that one, so it wasn't posted.") if e.status == 404 else e
    return menu.Card(embeds.poll_post_embed(x), [[VoteButton('open', p, style=discord.ButtonStyle.primary)]])


# ─── Your ballot ──────────────────────────────────────────────────────────────
# One question at a time. Every pick saves straight to the backend (the same vote rules as the
# site), so people can stop and finish later, here or there.

def next_unanswered(ballot, after):
    """The next question (from 0) without a pick that still takes one, after `after` (and round again), or None."""
    cats = ballot['categories']
    return next((i for i in ((after + step) % len(cats) for step in range(1, len(cats) + 1))
                 if not cats[i]['picks'] and not cats[i].get('locked')), None)


def page_of(cat, g, size):
    """(its nominees on this page, numbered from 1, the page, how many there are)."""
    pages = max(1, -(-len(cat['options']) // size))
    g = min(max(int(g or 0), 0), pages - 1)
    return list(enumerate(cat['options'], 1))[g * size:(g + 1) * size], g, pages


def nominee(cat, i, o, about=None):
    """One in a list: numbered as on its picture, with the line under it."""
    return f"{f'{i}. ' if cat.get('sheet') else ''}{o['text']}", o['id'], about or o.get('detail')


def _more(cat, at, g, pages, size):
    if pages < 2:
        return None
    then = (g + 1) % pages
    return menu.button(f"Nominees {then * size + 1} to {min((then + 1) * size, len(cat['options']))}", at(g=then))


def _question(n, cats, default=0):
    return min(max(int(n) - 1, 0), len(cats) - 1) if n else default


@menu.screen('ballot', parent='polls')
async def ballot(m, p='', n='', g=''):
    """A question, your pick and how sure you are; then how everyone voted, and the answer once there is one."""
    b = await _get(m, f'polls/{int(p)}/ballot')
    poll, cats = b['poll'], b['categories']
    if not cats:
        raise menu.Sorry('That poll has no questions yet.')
    is_open, mode = poll['status'] == 'open', poll['scoring_mode']
    first = next_unanswered(b, -1) if is_open else None
    if not n and first is not None and b['answered']:
        m.say('Picking up where you left off.')
    i = _question(n, cats, first or 0)
    cat, picks = cats[i], cats[i]['picks']
    ranked, takes = mode == 'ranked', is_open and not cat.get('locked')
    size = 24 if ranked else 25                                  # a ranked list also has "No one"
    here, g, pages = page_of(cat, g, size)
    to = lambda name, **kw: menu.to(name, p=p, n=i + 1, g=g, **kw)
    of_pages = f' ({g + 1} of {pages})' if pages > 1 else ''

    rows, options = [], [nominee(cat, x, o) for x, o in here]
    if takes and options and ranked:
        by_rank = {x['rank']: x['option_id'] for x in picks}
        rows += [menu.pick(f'{nth(r)} choice{of_pages}', [('No one', ''), *options], to('vote-rank', r=r, o=menu.PICK), chosen=by_rank.get(r))
                 for r in range(1, poll.get('ranked_picks', 3) + 1)]
    elif takes and options:
        mine = picks[0] if picks else None
        rows.append(menu.pick(f'Pick a nominee{of_pages}', options, to('vote', o=menu.PICK), chosen=mine and mine['option_id']))
        if mode == 'confidence' and mine:
            hints = {1: ' (total guess)', 10: ' (sure thing)'}
            rows.append(menu.pick('How sure are you?', [(f"{k} 🍿{hints.get(k, '')}", k) for k in range(1, 11)], to('vote-sure', k=menu.PICK),
                                  chosen=mine['confidence']))
        elif mode == 'tiers':
            left, points = play_embeds.locks_left(poll), poll['rules']['points']
            rows.append([menu.button(f"{name}, {points[k - 1]} 🍿{f' ({left} left)' if k == LOCK and left is not None else ''}", to('vote-sure', k=k),
                                     'yes' if mine and (mine['confidence'] or 1) == k else None,
                                     disabled=not mine or (k == LOCK and left == 0 and mine['confidence'] != LOCK))
                         for k, name in play_embeds.TIERS.items()])
    if len(cats) > 1:
        start = max(0, min(i - 12, len(cats) - 25))              # the 25 around this one
        rows.append(menu.pick('Go to a question', [(f"{x + 1}. {c['title']}", x + 1, 'Answered' if c['picks'] else None)
                                                   for x, c in enumerate(cats[start:start + 25], start)], menu.to('ballot', p=p, n=menu.PICK), chosen=i + 1))
    todo = next_unanswered(b, i) if is_open else None
    todo = None if todo == i else todo
    go = lambda label, x, style=None, **kw: menu.button(label, menu.to('ballot', p=p, n=x % len(cats) + 1), style, **kw)
    more = _more(cat, lambda g: menu.to('ballot', p=p, n=i + 1, g=g), g, pages, size) if takes else None
    ways = [poll.get('you_run') and menu.button('Answers', menu.to('answers', p=p, n=i + 1)), is_open and menu.button('About this poll', menu.to('poll', p=p))]
    if len(rows) < 4:
        rows.append([*([go('Previous', i - 1), go('Next', i + 1), todo is not None and go('Next unanswered', todo, 'main', members=True)] if len(cats) > 1 else []),
                     takes and picks and not ranked and menu.button('Clear pick', to('vote-clear')), more])
    else:                                                        # three choices and the questions take every row: one Next, beside Back
        ways = [b_ for b_ in (go('Next', i + 1 if todo is None else todo, 'main'), more, *ways) if b_][:3]
    ways = [w for w in ways if w]
    return menu.Card(play_embeds.ballot_embed(b, i), films.rows_of(*rows), last=ways, site=_site(p) if len(ways) < 3 else None)


async def _vote(m, p, n, change):
    """Save what `change(the question, its picks)` says, [(votes, clear)] in one: (the ballot after, the question's place,
    the question before) or None when it couldn't (they're told why)."""
    path = f'polls/{int(p)}'
    b = await _get(m, f'{path}/ballot')
    i = _question(n, b['categories'])
    cat = b['categories'][i]
    if cat.get('locked'):                                        # its answer came in while the ballot was open
        m.say("This one's answer just came in, so picks are locked.")
        return None
    votes, clear = change(cat, cat['picks'])
    if not votes and not clear:
        return None
    try:
        return await api.post(f'/api/internal/{path}/vote', {**m.who, 'votes': [{'category_id': cat['id'], **v} for v in votes],
                                                             'clear': [cat['id']] if clear else []}), i, cat
    except ApiError as e:
        if e.status != 409:                                      # out of Locks, or voting closed while it was open
            raise _why(e) or e
        try:
            m.say(json.loads(e.body).get('message') or 'Voting just closed. What you picked before that stands.')
        except ValueError:
            m.say('Voting just closed. What you picked before that stands.')
        return None


def _onward(m, p, n, g, done, said=None, move=False):
    """Back to the ballot: on to the next question without a pick (`move`), or the same one again."""
    if done is None:
        return menu.to('ballot', p=p, n=n, g=g)
    b, i, _ = done
    then = next_unanswered(b, i)
    if said:
        m.say(said)
    if b['answered'] == len(b['categories']) and len(b['categories']) > 1:
        m.say(f"That's all {len(b['categories'])}. You can change any of them until voting closes.")
    return menu.to('ballot', p=p, n=then + 1) if move and then is not None else menu.to('ballot', p=p, n=i + 1, g=g)


@menu.action('vote', members=True)
async def vote(m, p='', n='', g='', o=''):
    """Pick a nominee. Where there's nothing more to say about it, on to the next question."""
    done = await _vote(m, p, n, lambda cat, mine: ([{'option_id': int(o), 'confidence': mine[0]['confidence'] if mine else 1}], False))
    if done is None:
        return _onward(m, p, n, g, None)
    b, i, cat = done
    if b['poll']['scoring_mode'] in ('confidence', 'tiers'):
        return _onward(m, p, n, g, done, 'Changed, and as sure as you were.' if cat['picks'] else 'Saved. How sure are you?')
    name = next((plain(x['text']) for x in cat['options'] if str(x['id']) == str(o)), 'Your pick')
    return _onward(m, p, n, g, done, f"Saved: **{name}** for {plain(cat['title'])}.", move=True)


@menu.action('vote-sure', members=True)
async def vote_sure(m, p='', n='', g='', k=''):
    """How sure: kernels on it, or a Hunch, Likely or a Lock (and then on to the next question)."""
    done = await _vote(m, p, n, lambda cat, mine: ([{'option_id': mine[0]['option_id'], 'confidence': int(k)}] if mine else [], False))
    if done is None:
        return _onward(m, p, n, g, None)
    b, _, cat = done
    if b['poll']['scoring_mode'] != 'tiers':
        return _onward(m, p, n, g, done)
    name = next((plain(x['text']) for x in cat['options'] if x['id'] == cat['picks'][0]['option_id']), 'Your pick')
    return _onward(m, p, n, g, done, f"**{name}** is a {play_embeds.TIERS[int(k)]} for {plain(cat['title'])}.", move=True)


@menu.action('vote-rank', members=True)
async def vote_rank(m, p='', n='', g='', r='', o=''):
    """Your 1st, 2nd or 3rd choice (nobody: none of them). One that was in another place moves here."""
    def change(cat, mine):
        ranks = {x['rank']: x['option_id'] for x in mine if x['rank'] != int(r) and str(x['option_id']) != str(o)}
        if o:
            ranks[int(r)] = int(o)
        return [{'option_id': x, 'rank': at} for at, x in sorted(ranks.items())], not ranks
    return _onward(m, p, n, g, await _vote(m, p, n, change))


@menu.action('vote-clear', members=True)
async def vote_clear(m, p='', n='', g=''):
    return _onward(m, p, n, g, await _vote(m, p, n, lambda cat, mine: ([], True)), 'Pick cleared.')


# ─── A new one ────────────────────────────────────────────────────────────────
# Organizers pick an awards ballot or describe a poll, and the site's AI drafts it. The draft is
# only theirs: Create now makes the poll, or Open in editor carries on with it on the site.

@menu.screen('poll-new', parent='polls')
async def new(m):
    if not (await _get(m, 'polls/mine'))['can_make']:
        raise menu.Sorry(ONLY_ORGANIZERS)
    ready = await api.get('/api/internal/polls/ready-made', group_id=club())
    ballots = [(f"{x['label']}{tv}", f"{x['prompt']}{tv}", x['note'])
               for x in ready for tv in (['', ' with TV'] if x['tv'] and x['state'] != 'waiting' else [''])]
    return menu.Card(play_embeds.new_poll_embed(bool(ballots)), films.rows_of(
        ballots and menu.pick('An awards ballot', ballots[:25], menu.to('poll-make', q=menu.PICK)),
        [menu.button('Describe it', menu.to('poll-make'), 'main')]), site=('Build it on the site', f'{SITE_URL}/polls/new'))


FORM = [menu.Field('q', "What's it about?", 'An awards show, or anything: spookiest Halloween movies', long=True, max=300),
        menu.Field('b', 'Which films', None, options=[("Local showings, at the club's theatres", ''), ('All films', 'all')]),
        menu.Field('s', 'Scoring', None, options=SCORING),
        menu.Field('a', 'When answers show', 'Live answers go up in Discord as you set them', options=ANSWERS)]


@menu.form('poll-make', 'New poll', FORM, slow=True)
async def make(m, q='', b='', s='', a=''):
    """The AI drafts it. What was picked here wins over what the AI would have."""
    picked = {**({'scoring_mode': s} if s else {}), **({'reveal': 'live', 'live_discord': a} if a else {'reveal': 'final'})}
    try:
        d = await api.post('/api/internal/polls/draft', {**m.who, 'prompt': q, 'scope': b or 'playing', **picked}, timeout=AI_WAIT)
    except ApiError as e:
        if no_account(e):
            raise
        m.say(ONLY_ORGANIZERS if e.status == 403 else server_words(e) or f"Couldn't draft that ({e.status}).")
        m.say(f'You asked for: {plain(q)}')                      # so nobody has to think of it twice
        return menu.to('poll-new')
    return menu.to('draft', d=d['id'])


@menu.screen('draft', parent='poll-new')
async def draft(m, d='', t=''):
    """The poll it would make. Nobody else has seen it."""
    x = await _get(m, f'poll-drafts/{int(d)}')
    if x['poll_id']:
        m.say("That one's made.")
        return menu.to('poll', p=x['poll_id'])
    tell_ = challenges.telling(m, 'polls', x, t)
    return menu.Card(play_embeds.draft_embed(x), films.rows_of(
        [menu.button('Create now', menu.to('draft-make', d=d, t='1' if tell_ else '0'), 'yes'),
         (x.get('scoring_mode') or 'none') != 'none' and menu.button(f"Wrong picks: {'cost kernels' if x['wrong'] else 'cost nothing'}",
                                                                      menu.to('draft-wrong', d=d, w='0' if x['wrong'] else '1')),
         challenges.switch(m, tell_)]), site=('Open in editor', f'{SITE_URL}/polls/new?draft={int(d)}'))


@menu.action('draft-wrong')
async def draft_wrong(m, d='', w=''):
    """Whether a wrong pick costs what it would have earned."""
    try:
        await api.post(f'/api/internal/poll-drafts/{int(d)}', {**m.who, 'wrong': w == '1'})
    except ApiError as e:
        raise _why(e) or e


@menu.action('draft-make')
async def draft_make(m, d='', t=''):
    """The draft becomes an open poll. Pressed twice, it's still one. (`t` left out, on a draft from before the
    menus: the channel's told unless they never share theirs.)"""
    try:
        x = await api.post(f'/api/internal/poll-drafts/{int(d)}/create', {
            **m.who, **({'announce': 'now' if t == '1' else 'none'} if t else {}), **({} if m.dm else {'channel_id': str(m.interaction.channel_id)})})
    except ApiError as e:
        if 'already_created' in (e.body or ''):
            m.say("That one's made already, so here it is.")
            return menu.to('poll', p=json.loads(e.body)['poll_id'])
        raise menu.Sorry(ONLY_ORGANIZERS) if e.status == 403 and not server_words(e) else _why(e) or e
    wrong = await threads.do_now(m.interaction, x['posts'])
    m.say("It's open, and the channel knows." if x['announced'] and not wrong else "It's open. " + (wrong or "It isn't in the channel yet."))
    return menu.to('poll', p=x['id'])


# ─── Running one: its answers, closing, finalizing ────────────────────────────

@menu.screen('answers', parent='polls')
async def answers(m, p='', n='', g=''):
    """A question's nominees with how many picked each, and the answer, for whoever runs the poll."""
    return _answers(m, p, await _get(m, f'polls/{int(p)}/answers'), n, g)


def _answers(m, p, a, n, g):
    poll, cats = a['poll'], a['categories']
    if not cats:
        raise menu.Sorry('That poll has no questions yet.')
    first = next((x for x, c in enumerate(cats) if not c['answer']), 0)
    i = _question(n, cats, first)
    cat = cats[i]
    here, g, pages = page_of(cat, g, 24)                         # and "No answer yet"
    go = lambda label, x, style=None: menu.button(label, menu.to('answers', p=p, n=x % len(cats) + 1), style)
    todo = _undecided(cats, i)
    run = lambda label, act, style=None: menu.button(label, menu.to('poll-run', p=p, n=i + 1, a=act), style)
    ends = poll['scoring_mode'] != 'none' and a['decided']
    return menu.Card(play_embeds.answers_embed(a, i, here), films.rows_of(
        here and menu.pick(f"The answer{f' ({g + 1} of {pages})' if pages > 1 else ''}", [
            ('No answer yet', ''), *(nominee(cat, x, o, ', '.join(filter(None, [o.get('detail'), f"{embeds.plural(o['picks'], 'pick', 'picks')}"]))) for x, o in here)],
            menu.to('poll-mark', p=p, n=i + 1, g=g, o=menu.PICK), chosen=cat['answer']),
        [*([go('Previous', i - 1), go('Next', i + 1), todo is not None and go('Next without one', todo, 'main')] if len(cats) > 1 else []),
         _more(cat, lambda g: menu.to('answers', p=p, n=i + 1, g=g), g, pages, 24)],
        [poll['status'] == 'open' and run('Close voting', 'close'), poll['status'] == 'closed' and run('Reopen voting', 'reopen'),
         ends and run('Finalize again' if poll['status'] == 'scored' else 'Finalize', 'finalize', 'yes'),
         ends and a['can_share'] and run('Finalize and post the results', 'post')]),
        last=[menu.button('Your ballot', menu.to('ballot', p=p, n=i + 1))], site=_site(p))


def _undecided(cats, i):
    """The next question without an answer after this one (and round again), or None."""
    return next((x for x in [*range(i + 1, len(cats)), *range(i)] if not cats[x]['answer']), None)


@menu.action('poll-mark')
async def mark(m, p='', n='', g='', o=''):
    """Set a question's answer (or take it back), and on to the next one without."""
    a = await _get(m, f'polls/{int(p)}/answers')
    i = _question(n, a['categories'])
    try:
        a = await api.post(f'/api/internal/polls/{int(p)}/answers', {**m.who, 'category_id': a['categories'][i]['id'], 'option_id': int(o) if o else None})
    except ApiError as e:
        raise (None if server_words(e) else _why(e)) or e
    poll = a['poll']
    if not o:
        m.say('Cleared.')
        return menu.to('answers', p=p, n=i + 1, g=g)
    if poll['live']:
        m.say(f"Set. Members see it now{', and it goes up under the poll in Discord' if poll['live_discord'] in ('feed', 'both') else ''}.")
    else:
        m.say('Set. Everyone sees it, and their kernels follow.' if poll['status'] == 'scored' and poll['scoring_mode'] != 'none' else
              'Set.' if poll['scoring_mode'] == 'none' else 'Set. Members see it when you finalize.')
    then = _undecided(a['categories'], i)
    return menu.to('answers', p=p, n=i + 1, g=g) if then is None else menu.to('answers', p=p, n=then + 1)


@menu.action('poll-run')
async def run(m, p='', n='', a=''):
    """Close or reopen voting, or finalize it (and post the results, `a=post`)."""
    try:
        x = await api.post(f'/api/internal/polls/{int(p)}/run', {
            **m.who, 'action': 'finalize' if a == 'post' else a,
            **({'post_results': True, **({} if m.dm else {'channel_id': str(m.interaction.channel_id)})} if a == 'post' else {})})
    except ApiError as e:
        raise (None if server_words(e) else _why(e)) or e
    if a in ('close', 'reopen'):
        m.say('Voting is closed.' if a == 'close' else 'Voting is open again.')
    else:
        wrong = await threads.do_now(m.interaction, x['posts']) if a == 'post' else None
        m.say(f"Finalized: the kernels are in everyone's totals.{f' {wrong}' if wrong else ' The results are in the channel.' if x['results_posted'] else ''}")
    return menu.to('answers', p=p, n=n)


# ─── In the channel, and buttons from before the menus ────────────────────────

VOTE_ID = r'vote:(?P<kind>[bs]):(?P<act>[a-z]+):(?P<poll>[0-9]+):(?P<idx>[0-9]+):(?P<arg>[0-9]+):(?P<page>[0-9]+)'


def _vote_at(act, poll, idx=0, arg=0, page=0, value=''):
    """Where a ballot's button from before the menus goes now (questions counted from 0 there)."""
    here = {'p': poll, 'n': idx + 1, 'g': page}
    if act == 'pick' and value:
        return menu.to('vote', o=value, **here)
    if act in ('conf', 'tier'):
        return menu.to('vote-sure', k=value or arg, **here)
    if act == 'rank':
        return menu.to('vote-rank', r=arg, o='' if value == '0' else value, **here)
    if act == 'clear':
        return menu.to('vote-clear', **here)
    if act == 'jump' and value:
        return menu.to('ballot', p=poll, n=int(value) + 1)
    return menu.to('ballot', p=poll) if act == 'open' else menu.to('ballot', **here)


class VoteButton(discord.ui.DynamicItem[discord.ui.Button], template=VOTE_ID.replace('[bs]', 'b')):
    """Vote, on a poll's post: your own ballot, only you see it. (And a ballot's buttons from before the menus.)"""
    def __init__(self, act, poll, idx=0, arg=0, page=0, label='Vote', style=discord.ButtonStyle.secondary):
        super().__init__(discord.ui.Button(label=label[:80], style=style, custom_id=f'vote:b:{act}:{poll}:{idx}:{arg}:{page}'))
        self.at = _vote_at(act, int(poll), int(idx), int(arg), int(page))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['act'], match['poll'], match['idx'], match['arg'], match['page'])

    async def callback(self, interaction: discord.Interaction):
        await menu.press(interaction, self.at)


class VoteSelect(discord.ui.DynamicItem[discord.ui.Select], template=VOTE_ID.replace('[bs]', 's')):
    """A ballot's lists from before the menus."""
    def __init__(self, match):
        super().__init__(discord.ui.Select(custom_id=match.string, options=[discord.SelectOption(label='…', value='0')]))
        self.said = match['act'], *(int(match[k]) for k in ('poll', 'idx', 'arg', 'page'))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match)

    async def callback(self, interaction: discord.Interaction):
        await menu.press(interaction, _vote_at(*self.said, value=((interaction.data or {}).get('values') or [''])[0]))


class DraftCreateButton(discord.ui.DynamicItem[discord.ui.Button], template=r'polldraft:create:(?P<id>[0-9]+)'):
    """Create now, on a draft from before the menus."""
    def __init__(self, draft_id):
        super().__init__(discord.ui.Button(label='Create now', custom_id=f'polldraft:create:{draft_id}'))
        self.draft_id = int(draft_id)

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['id'])

    async def callback(self, interaction: discord.Interaction):
        await menu.press(interaction, menu.to('draft-make', d=self.draft_id))


class AnswerSelect(discord.ui.DynamicItem[discord.ui.Select], template=r'pollans:(?P<poll>[0-9]+):(?P<idx>[0-9]+)'):
    """Setting an answer, from before the menus."""
    def __init__(self, poll, idx):
        super().__init__(discord.ui.Select(custom_id=f'pollans:{poll}:{idx}', options=[discord.SelectOption(label='…', value='0')]))
        self.poll, self.idx = int(poll), int(idx)

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['poll'], match['idx'])

    async def callback(self, interaction: discord.Interaction):
        value = ((interaction.data or {}).get('values') or ['0'])[0]
        await menu.press(interaction, menu.to('poll-mark', p=self.poll, n=self.idx + 1, o='' if value == '0' else value))


class RunButton(discord.ui.DynamicItem[discord.ui.Button],
                template=r'pollrun:(?P<act>open|nav|close|reopen|finalize|post):(?P<poll>[0-9]+):(?P<idx>[0-9]+)'):
    """Running a poll, from before the menus."""
    def __init__(self, act, poll, idx):
        super().__init__(discord.ui.Button(label='Answers', custom_id=f'pollrun:{act}:{poll}:{idx}'))
        self.at = (menu.to('answers', p=int(poll), n=int(idx) + 1) if act in ('open', 'nav') else
                   menu.to('poll-run', p=int(poll), n=int(idx) + 1, a=act))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['act'], match['poll'], match['idx'])

    async def callback(self, interaction: discord.Interaction):
        await menu.press(interaction, self.at)


def vote_open_view(polls):
    """Vote, under a poll's post in the channel (the shared-posts queue)."""
    return menu.view_of([[VoteButton('open', p['id'], style=discord.ButtonStyle.primary) for p in polls[:5]]])


register(items=(VoteButton, VoteSelect, DraftCreateButton, AnswerSelect, RunButton))
