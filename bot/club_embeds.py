"""The cards `/club` and `/setup` show: the club, its month, who holds which theatre's key, its members, a
quote, and what the club has the bot do. (The leaderboard's is embeds.leaderboard_embed.)

The first four can go in the channel. Who's named there is the backend's to say: everyone it
doesn't name is only counted.
"""
from datetime import date, datetime

import discord

import embeds
import wording
from embeds import AMBER, SITE_URL, plural
from film_embeds import _card, day_and_time
from wording import nth, number, plain, start

ORGANIZERS = "The club's organizers and admins change this, and whoever runs the server."
SETTINGS_URL = f'{SITE_URL}/club?tab=settings'


def _names(names, on_site, room, none='', public=False):
    """'Ana, Bo, Cy and 4 more, and 3 on the site': as many as there's room for. On a card for the channel (`public`) it's 'Ana, Bo and 7 more': some of
    the ones it doesn't name are in the server, and keep their name out of it."""
    kept = []
    for n in map(plain, names):
        if sum(len(k) + 2 for k in kept) + len(n) > room:
            break
        kept.append(n)
    more = len(names) - len(kept) + (on_site if public else 0)
    if public:
        return ', '.join(kept) + (f' and {more} more' if more and kept else '') or none
    said = ', '.join(kept) + (f' and {more} more' if more else '')
    return said + (f"{', and ' if said else ''}{on_site} on the site" if on_site else '') or none


# ─── The club ─────────────────────────────────────────────────────────────────

def club_embed(c):
    """The club at a glance: its theatres, and the month's numbers."""
    embed = _card(f"{c['emoji']} {plain(c['name'])}" if c.get('emoji') else plain(c['name']), plain((c.get('description') or '')[:1000]), f'{SITE_URL}/club')
    month = [plural(c['member_screenings'], 'check-in', 'check-ins')
             + (f", {plural(c['screenings_together'], 'night', 'nights')} out together" if c['screenings_together'] else '')]
    if c.get('busiest_theatre'):
        b = c['busiest_theatre']
        month.append(f"Busiest: {plain(b['theatre']['short_name'] or b['theatre']['name'])}, {b['screenings']}")
    # (A line or two about what the club's been up to fit here, in this field.)
    if c.get('most_wanted'):
        w = c['most_wanted']
        month.append(f"Most wanted: **{plain(w['movie']['title'])}**, on {plural(w['wanters'], 'watchlist', 'watchlists')}, next {day_and_time(w['next'])}")
    if c.get('top'):                                        # (by their real places: somebody who isn't named can be ahead of them)
        month.append('Kernels: ' + ', '.join(f"{nth(t['place'])} {plain(t['name'])} {t['kernels']}" for t in c['top']))
    embed.add_field(name=f"{c['month_label']} so far", value='\n'.join(month)[:1024], inline=False)
    embed.add_field(name=plural(len(c['theatres']), 'theatre', 'theatres'), inline=False,
                    value=embeds._short(', '.join(plain(t['short_name']) for t in c['theatres']), 1024) or 'All of them')
    if c.get('announced'):
        embed.add_field(name='New showtimes go up here for', inline=False, value=embeds._short(', '.join(map(plain, c['announced'])), 1024))
    embed.add_field(name=plural(c['members'], 'member', 'members'), inline=False, value=_names(c['named'][:20], 0, 900, 'Counted, not named.' if c.get('public') else 'All on the site')
                    + (f" and {c['members'] - 20} more" if len(c['named']) > 20 else '' if not (c['on_site'] and c['named'])
                       else f" and {c['on_site']} more" if c.get('public') else f", and {c['on_site']} on the site"))
    return embed


MEMBERS_URL = f'{SITE_URL}/club?tab=members'


def members_embed(c, asking=()):
    """Everyone in the club: by name if they're in its server, the rest counted. `asking`: who's waiting for an answer,
    on the screen of somebody who runs the club."""
    embed = _card(plural(c['members'], 'member', 'members'), _names(c['named'], c['on_site'], 3700, 'Counted, not named.' if c.get('public') else 'Nobody yet.', c.get('public')), MEMBERS_URL)
    if asking:
        lines = [f"**{plain(r['user']['name'])}.** {_how(r)}" for r in asking[:8]]
        embed.add_field(name='Asking to join', inline=False, value='\n'.join([*lines, *([f'{len(asking) - 8} more on the site'] if len(asking) > 8 else [])])[:1024])
    return embed


def _how(r, when=''):
    """"Dee asked them along. Left the club before.", and who has to answer it, if it isn't whoever's looking."""
    said = [f"{plain(r['how'])}{when}."]
    if r['before']:
        said.append(f"{r['before']}{'' if r['can_answer'] else ', so an admin answers this one'}.")
    return ' '.join(said)


def request_embed(r, when):
    """Somebody who's asking to join, and what Ignore does."""
    return _card(f"{plain(r['user']['name'])} is asking to join", f"{_how(r, f' {when}')}\n\n"
                 "Ignore puts it out of the way and tells nobody. It's under Members on the site if you change your mind.", MEMBERS_URL)


def invite_embed(d):
    """Somebody's own invite link. Only they see it."""
    return _card(f"Your link for {plain(d['club'])}", f"{d['url']}\n\nSend it to a friend. They can ask to join with it, and an organizer says yes before they're in.\n\n"
                 "Somebody in this server doesn't need it: they're in the club once they use me here.", d['url'])


def month_embed(card, now=False, picture=None):
    """A month (or a year) in a sentence, over its card. Without a picture, what would have been on it."""
    card = {**card, 'title': f"{card['title']} so far" if now else card['title']}
    if not card['films']:
        return _card(card['title'], 'Nothing yet.' if now else 'Nobody saw anything, or nobody said so.', f'{SITE_URL}/club')
    embed = discord.Embed(colour=AMBER, description=wording.month(card) if picture else embeds.recap_text(card))
    if card.get('everyone'):                                # (a year's)
        embed.description += '\n\n' + embeds.everyone_text(card['title'], card['everyone'])
    return embed.set_image(url=f'attachment://{picture}') if picture else embed


def keys_embed(keys, picture=None):
    """Who holds which theatre's key, under the map of where everyone goes."""
    embed = _card('Our theatres', embeds.keys_text(keys), f'{SITE_URL}/theatres')
    return embed.set_image(url=f'attachment://{picture}') if picture else embed


# ─── Quotes ───────────────────────────────────────────────────────────────────

def source(q):
    """Where a line's from: 'Alien, Ripley'. Never shown in the channel."""
    return ', '.join(x for x in (q.get('movie') or 'a film nobody wrote down', q.get('character')) if x)


def quote_embed(q):
    """A quote, for whoever asked: with where it's from."""
    embed = discord.Embed(description=q['text'][:4096], colour=AMBER)
    by = q.get('added_by')
    return embed.set_footer(text=embeds._short(f"{source(q)}. " + (f"{by['name']} added it." if by else "One of the classics."), 2048))


def quotes_embed(rows, q, shown, more):
    """What a search found, or the newest."""
    title = f'Quotes with “{plain(q)}”' if q else 'The newest quotes'
    if not rows:
        return _card(title, 'None. Try fewer words, or the name of the film.')
    embed = _card(title, embeds.fit_lines([f"{embeds._short(r['text'], 200)}\n-# {plain(source(r))}" for r in rows[:shown]], 3900))
    if more:
        embed.set_footer(text='There are more. More words narrow it down.')
    return embed


# ─── Club settings ────────────────────────────────────────────────────────────

def _on(row):
    return row['value'] != row['modes'][0][0]


def _said(rows):
    """'Milestones, Question of the day (Ask first)': the ones that are on."""
    named = {r['key']: dict((v, name) for v, name in r['modes'])[r['value']] for r in rows}
    return ', '.join(r['label'] + (f" ({named[r['key']]})" if len(r['modes']) > 2 and r['value'] == 'ask' else '') for r in rows if _on(r))


def _theatres(s):
    """The ones whose new showtimes go up: 'AFI, Suns'."""
    return ', '.join(plain(t['short_name']) for t in s['theatres'] if t['on'])


def _who_sees(starts):
    return [(words, [k['label'] for k in starts['kinds'] if starts['show'][k['key']] == place]) for place, words in (('channel', 'The channel'), ('me', 'Only them'))]


def settings_embed(s, starts, members, asking):
    """What the club has the bot do, at a glance, by the names it has on the site. `asking`: how many are waiting for an answer, for whoever gives those."""
    embed = _card('Club settings', '' if s['may'] else ORGANIZERS, SETTINGS_URL)
    posts = [x for x in (_said(s['posts']), _theatres(s) and f'New showtimes at {_theatres(s)}') if x]
    for name, said in (('What the bot posts', ', '.join(posts)), ('Who sees answers', '\n'.join(f"{words}: {', '.join(kinds)}" for words, kinds in _who_sees(starts) if kinds)),
                       ('Games', ', '.join(g['label'] for g in s['games'] if g['on'])),
                       ('Members', f"{members}." + (f" {start(number(asking))} {'person is' if asking == 1 else 'people are'} asking to join." if asking else '')), ("CinemaBot's chat", _chat_now(s['bot_chat']))):
        embed.add_field(name=name, value=embeds._short(said, 1024) or 'None', inline=False)
    return embed


def _chat_now(chat):
    if chat['on']:
        return 'On'
    return f"Off until <t:{int(datetime.fromisoformat(chat['until']).timestamp())}:t>" if chat['until'] else 'Off'


def quiet_embed(s):
    """Whether its AI answers when it's talked to (/quiet)."""
    lines = [f"**{_chat_now(s)}.** " + ("When somebody tags me or DMs me, an AI writes what I say. Had enough? Anybody here can turn that off for a while. It stops right away, "
                                        "and I say one last thing without saying who did it." if s['on'] else
             "Tag me or DM me and I'll only react with a sleepy face, or give you the Help guide's own words if you asked how something works."
             + ('' if s['wake'] else ' Whoever turned me off can turn me back on early, and so can whoever runs the club.')), '',
             'My menus, games and posts carry on either way, and so do the film quotes.']
    return _card("CinemaBot's chat", '\n'.join(lines), f'{SETTINGS_URL}&page=posts')


def back_when(chat):
    """Under its last words: how long it's off, and that the rest of it isn't."""
    till = f"until <t:{int(datetime.fromisoformat(chat['until']).timestamp())}:t>" if chat['until'] else 'until somebody who runs the club turns it back on'
    return f'My chat is off {till}. Everything else still works.'


def starts_embed(now):
    """Who sees answers: which kinds go in the channel when they're typed, and which are private first."""
    lines = ["Who sees the answer when somebody types a command here: the channel, or only them. They can pick each time, and their own Always or Never comes first.", '']
    lines += [f"**{words}:** {', '.join(kinds) or 'nothing'}" for words, kinds in _who_sees(now)]
    return _card('Who sees answers', '\n'.join([*lines, *([] if now['may'] else ['', ORGANIZERS])]), f'{SETTINGS_URL}&page=answers')


def posts_embed(s, there=None):
    """What the bot puts up by itself, by when: in the site's groups, the ones set the same way on a line. `there`: the channel."""
    embed = _card('What the bot posts', f"These go up in {there or 'your channel'} without anyone asking." + ('' if s['may'] else f'\n\n{ORGANIZERS}'), f'{SETTINGS_URL}&page=posts')
    for when, title in s['whens']:
        lines = {}
        if when == 'happens':
            lines[_theatres(s) or 'Off'] = ['New showtimes']
        for r in s['posts']:
            if r['when'] == when:
                how = dict((v, name) for v, name in r['modes'])[r['value']] if len(r['modes']) > 2 else 'On' if _on(r) else 'Off'
                lines.setdefault(how, []).append(r['label'])
        if lines:
            embed.add_field(name=title, inline=False, value='\n'.join(f"{', '.join(labels)}: **{embeds._short(how, 700)}**" for how, labels in lines.items()))
    if any(['ask', 'Ask first'] in r['modes'] for r in s['posts']):
        embed.set_footer(text='Ask first: an organizer or admin has a look before it goes up.')
    return embed


def games_embed(s):
    """Which games the club plays."""
    named = lambda on: ', '.join(g['label'] for g in s['games'] if g['on'] is on) or 'nothing'
    lines = [f'**On:** {named(True)}', f'**Off:** {named(False)}', '',
             "A game that's off isn't in the question of the day or in challenges. What a game posts here is under What the bot posts."]
    return _card('Games', '\n'.join([*lines, *([] if s['may'] else ['', ORGANIZERS])]), f'{SETTINGS_URL}&page=games')


def rotation_embed(s):
    """What comes up each day: the puzzle's games and their order, and the kinds of question (rotation.choices)."""
    r = s['rotation']
    out = lambda rows: ', '.join(x['label'] for x in rows if not x['on'])
    puzzle = [f"**The day's puzzle:** {'shuffled, each game once before any comes round again' if r['shuffled'] else 'a game for each weekday'}."
              + (f" Left out: {out(r['puzzles'])}." if out(r['puzzles']) else '')]
    if not r['shuffled']:
        puzzle.append('\n'.join(f"-# {date.fromisoformat(d['day']):%A}: {d['label']}" for d in r['coming']))
    lines = [*puzzle, '', '**The question of the day:** shuffled.' + (f" Left out: {out(r['kinds'])}." if out(r['kinds']) else ' Every kind comes up.'), '',
             "Today's puzzle stays as it is: changes count from tomorrow. If nothing you've ticked can be made one day, something else stands in."]
    return _card('What comes up each day', '\n'.join([*lines, *([] if s['may'] else ['', ORGANIZERS])]), f'{SETTINGS_URL}&page=games')


def puzzle_embed(p):
    """The next emoji puzzle to say yes or no to, with the film it's of, and how many of the members' are in the game."""
    url, n = f'{SETTINGS_URL}&page=games#emoji-puzzles', len(p['in_game'])
    theirs = ['', f"Members' puzzles in the game: {n}. Pick one below to leave it out." + (' The rest are on the site.' if n > 25 else '')] if n else []
    if not p['waiting']:
        return _card('Emoji puzzles', '\n'.join(['Nothing to check. ' + ('A few new ones are made every day.' if p['on'] else
                     "Ones members suggest wait here. The AI's don't need approval in this club."), *theirs]), url)
    now, left = p['waiting'][0], len(p['waiting']) - 1 + p['more']
    film, year = now['film'], now['film']['year']
    lines = [f"**{plain(film['title'])}**" + (f' ({year})' if year else ''), *([f"Suggested by {plain(now['by'])}"] if now.get('by') else []),
             '', 'May it come up in Emoji plot here?',
             f'{left} more to check after it.' if left else "It's the last one for now.", *theirs]
    embed = _card(now['emojis'], '\n'.join(lines), url)
    poster = embeds._image_url(film['poster_url'])
    return embed.set_thumbnail(url=poster) if poster else embed


def answer_embed(got):
    """The next answer somebody says a puzzle should have taken."""
    url = f'{SETTINGS_URL}&page=games#answers'
    if not got['waiting']:
        held = got['held']
        return _card('Answers to check', f"{'One is' if held == 1 else f'{held} are'} about a puzzle you haven't finished, and would give it away. Come back once you have, or tomorrow." if held else
                     "Nothing to check. When a puzzle won't take what a member typed, they can say it's right, and it waits here.", url)
    a, left = got['waiting'][0], len(got['waiting']) - 1 + got['more']
    return _card(f"“{plain(a['said'])}”", '\n'.join([
        f"{a['label']}: {plain(a['asked'])}", f"{plain(a['by'])} says it should count.", '',
        "If it's right, pick the film it is. It then counts for everybody who gave it, and another name for a film is right from now on." if a['films'] else
        "I couldn't find a film like that.", *([f'{left} more after it.'] if left else [])]), url)


def puzzle_option(p):
    """A member's puzzle that's in the game, for a list."""
    film = p['film']
    return f"{p['emojis']} {film['title']}" + (f" ({film['year']})" if film['year'] else ''), p['id'], f"Suggested by {p['by']}"



# ─── /setup ───────────────────────────────────────────────────────────────────

SERVER_URL = f'{SETTINGS_URL}&page=server'
# What doesn't happen without them (Discord's names, features/servers.NEEDED), the worst first.
WITHOUT = ((('View Channel', 'Send Messages'), "I can't post there at all."),
           (('Embed Links',), "Most of what I post won't go up."),
           (('Attach Files',), "The month's card goes up as text."),
           (('Add Reactions', 'Read Message History'), "I can't mark the posts that counted."),
           (('Manage Webhooks', 'Create Public Threads', 'Send Messages in Threads'), "Showings won't have their threads."))


def connection_embed(club, there, missing, new=False):
    """Which club this server's connected to, where the bot posts, and what it can't do there.
    `there`: that channel (None: it's gone, or the bot can't see it). `new`: it was connected just now."""
    if not club:
        return _card('Not connected yet', f'A club admin makes a code on {SITE_URL} (Club settings, Discord server). '
                     'Enter it here, in the channel I should post in.', SERVER_URL)
    lines = [f'I post in {there}. What goes up is in Club settings.' if there else "I can't find the channel I was posting in. Move me to this one, or another."]
    if missing and there:
        lines += ['', f"I'm missing {wording.both([f'**{p}**' for p in missing])} there. "
                  + ' '.join(what for those, what in WITHOUT if set(those) & set(missing))]
    if new:
        lines += ['', 'Anyone here who uses a command joins the club. Nobody needs a site account. `/cinemabot` is a good first one.']
    return _card(f'Connected to {plain(club)}', '\n'.join(lines), SERVER_URL)


WHY = {'override': 'picked here', 'env': "pinned in the site's own settings", 'auto': 'automatic'}      # ai.py's words for how each was chosen


def models_embed(s):
    """The AI models in use, and why those."""
    why = {slot: WHY.get(how, how) for slot, how in s['how'].items()}
    lines = [f"**Primary:** `{s['primary'] or 'none'}` ({why.get('primary') or 'not chosen yet'})",
             f"**Fallback:** `{s['fallback'] or 'none'}`" + (f" ({why['fallback']})" if why.get('fallback') else '')]
    pins = [f'{slot} `{s["env"][slot]}`' for slot in ('primary', 'fallback') if s['env'][slot]]
    if pins:
        lines.append(f"Pinned in the site's own settings: {wording.both(pins)}.")
    lines += ['', 'The chatbot and the site (poll drafts) share these. They\'re checked every day, and when Groq retires one. The owner gets a DM if they change.']
    return _card('AI models', '\n'.join(lines), SITE_URL)
