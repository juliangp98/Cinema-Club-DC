"""/club: the club at a glance, the leaderboard (/leaderboard goes straight to it), the month,
theatres and keys, and the club's settings for the bot. Screens on the menus' frame (menu.py); Members are in members.py, Quotes in chat.py, New
showtimes and the Monday digest in alerts.py. Also /help, and who's in the server (joins,
leaves, the sync with the site).

What's posted names only people the bot may name in the channel (`public=1`, or always, for the
month and the keys: club_news.nameable on the backend). Everyone else is counted.
"""
import discord
from discord import app_commands
from discord.ext import tasks
from api import ApiError
import club_embeds
import embeds
import people_embeds
import wording
from .shared import (DEFAULT_GROUP_ID, PUBLIC, SITE_URL, api, api_failure, backend_ready, channel_for, client, club, club_for_guild, club_now,
                     connected_clubs, is_home_guild, movies_channel, recap_periods, refresh_servers, register, server_words)
from . import alerts, chat, films, front_desk, menu, profile      # used at call time, so the order they load in doesn't matter


@menu.command('help', 'A quick guide to the club bot’s commands')
async def help_cmd(interaction: discord.Interaction):
    await menu.open(interaction, 'help')


@menu.screen('help', anywhere=True)
async def help_screen(m):
    return menu.Card(embeds.help_embed(admin=m.manages))


# ─── /club ────────────────────────────────────────────────────────────────────

PAGES = [app_commands.Choice(name=name, value=screen) for name, screen in (
    ('Leaderboard', 'leaderboard'), ('Films, ranked', 'film-ranks'), ('The month', 'month'), ('Theatres and keys', 'keys'), ('Members', 'members'),
    ('Quotes', 'quotes'), ('Club settings', 'club-settings'))]


@menu.command('club', 'The club: its month, the leaderboard, theatres and keys, members, quotes')
@app_commands.describe(page='Go straight to one of them')
@app_commands.choices(page=PAGES)
async def club_cmd(interaction: discord.Interaction, page: app_commands.Choice[str] = None, show: menu.SHOW = None):
    await menu.open(interaction, page.value if page else 'club', show)


@menu.screen('club', kind='own')
async def the_club(m):
    """The club at a glance, and a button for each thing that's everyone's."""
    c = await api.get('/api/internal/club', **m.who, is_admin='1' if m.manages else None)
    return menu.Card(club_embeds.club_embed(c), [_about_it(), [menu.button('Members', menu.to('members')), menu.button('Quotes', menu.to('quotes'))]
                                                 + ([menu.button('Club settings', menu.to('club-settings'))] if c['may'] else [])],
                     site=('Club page', f'{SITE_URL}/club'))


def _about_it():
    return [menu.button('Leaderboard', menu.to('leaderboard')), menu.button('Films, ranked', menu.to('film-ranks')), menu.button('The month', menu.to('month')),
            menu.button('Theatres and keys', menu.to('keys'))]


@the_club.public
async def the_club_card(_):
    return menu.Card(club_embeds.club_embed(await api.get('/api/internal/club', **PUBLIC, group_id=club())), [_about_it()],
                     site=('Club page', f'{SITE_URL}/club'))


# ─── Leaderboard ──────────────────────────────────────────────────────────────

BY = [('Films watched', 'films'), ('Kernels', 'kernels')]
SINCE = [('This month', 'month'), ('This year', 'year'), ('All time', 'all')]


@menu.command('leaderboard', "Who's seen the most films, or has the most kernels")
@app_commands.describe(by='What to count (default: films watched)', period='Since when (default: this month)')
@app_commands.choices(by=[app_commands.Choice(name=n, value=v) for n, v in BY], period=[app_commands.Choice(name=n, value=v) for n, v in SINCE])
async def leaderboard(interaction: discord.Interaction, by: app_commands.Choice[str] = None, period: app_commands.Choice[str] = None,
                      show: menu.SHOW = None):
    await menu.open(interaction, 'leaderboard', show, by=by.value if by else 'films', period=period.value if period else 'month')


async def _board(by, period, asker):
    return await api.get('/api/internal/leaderboard', **{'group_id': club(), **asker}, by=by, period=period)


@menu.screen('leaderboard', parent='club', kind='board')
async def the_leaderboard(m, by='films', period='month'):
    """Who's seen the most films, or has the most kernels."""
    board = await _board(by, period, m.who)
    line = wording.pick(wording.board(board, by, period))[1]
    return menu.Card(embeds.leaderboard_embed(board, by, period, club_now(), line), [
        menu.pick('What to count', BY, m.same(by=menu.PICK), chosen=by), menu.pick('Since when', SINCE, m.same(period=menu.PICK), chosen=period),
        [menu.button('My kernels', menu.to('my-kernels'))]], site=('On the site', f'{SITE_URL}/club?tab=leaderboard'), post=bool(board['rows']))


@the_leaderboard.public
async def the_leaderboard_card(p, by='films', period='month'):
    board = await _board(by, period, PUBLIC)
    line = wording.pick_in(p.channel, wording.board(board, by, period))
    return menu.Card(embeds.leaderboard_embed(board, by, period, club_now(), line), [[menu.button('My kernels', menu.to('my-kernels'))]])


# ─── The films it has rated ───────────────────────────────────────────────────

A_PAGE = 10


async def _film_ranks(n, asker):
    board = await api.get('/api/internal/film-ranks', **{'group_id': club(), **asker})
    first = min(int(n), max(len(board['films']) - 1, 0) // A_PAGE) * A_PAGE if n.isdigit() else 0
    return board, first, embeds.film_ranks_embed(board, first, A_PAGE)


@menu.screen('film-ranks', parent='club', kind='board')
async def film_ranks(m, n='0'):
    """Every film the club has rated, best first."""
    board, first, embed = await _film_ranks(n, m.who)
    rated, pages = board['films'], [(f'{i + 1} to {min(i + A_PAGE, len(board["films"]))}', str(i // A_PAGE)) for i in range(0, len(board['films']), A_PAGE)]
    listed = [(f"{f['place']}. {f['title']}", f['id'], embeds.club_stars(f)) for f in rated[first:first + A_PAGE] if f['id']]
    return menu.Card(embed, films.rows_of(
        listed and menu.pick('Pick a film', listed, menu.to('film', f=menu.PICK)),
        len(pages) > 1 and menu.pick('Which places', pages[:films.MOST], m.same(n=menu.PICK), chosen=str(first // A_PAGE))),
                     site=('All of them, on the site', f'{SITE_URL}/club?tab=leaderboard&of=films'), post=bool(rated))


@film_ranks.public
async def film_ranks_card(_, n='0'):
    return menu.Card((await _film_ranks(n, PUBLIC))[2], site=('All of them', f'{SITE_URL}/club?tab=leaderboard&of=films'))


@menu.screen('my-kernels', parent='leaderboard')
async def my_kernels(m):
    """Yours, where they came from, and how to earn more. Nobody else's to see."""
    return menu.Card(embeds.kernels_embed(await api.get('/api/internal/kernels', **m.who)), site=('On the site', f'{SITE_URL}/play/kernels'))


# ─── The month, and who holds which key ───────────────────────────────────────

async def _month(p, asker, rows=()):
    asked = {'group_id': club(), **asker, 'period': p}
    card = await api.get('/api/internal/recap', **asked)
    file = front_desk._file(await api.picture('/api/internal/pictures/card', **asked), p, embeds.recap_text(card)) if card['films'] else None
    now = p in (f'{club_now():%Y-%m}', f'{club_now():%Y}')
    return menu.Card(club_embeds.month_embed(card, now, file and file.filename), rows, site=('Any month, on the site', f'{SITE_URL}/club'),
                     file=file, post=bool(card['films']))


@menu.screen('month', parent='club', kind='board', slow=True)
async def the_month(m, p=''):
    """The club's month (or year) on one card: how many films, who saw the most, whose keys are new."""
    if not p:
        return menu.to('month', p=recap_periods()[0][1])
    return await _month(p, m.who, [menu.pick('Which month, or the year', recap_periods(), m.same(p=menu.PICK), chosen=p),
                                   [menu.button('One at a time', menu.to('club-stats'))]])


@the_month.public
async def the_month_card(_, p=''):
    return await _month(p, PUBLIC)


@menu.screen('club-stats', parent='month')
async def club_stats(m):
    """The month so far, a line each, naming only who the bot may."""
    d = await api.get('/api/internal/stats', **m.who, of='club')
    return menu.Card(people_embeds.stats_embed({**d, 'items': [t['share'] for t in d['items']]}),
                     [row for row in (profile.pick_a_stat(d, menu.to('club-stat', n=menu.PICK)),) if row])


@menu.screen('club-stat', parent='club-stats', kind='board')
async def club_stat(m, n=''):
    return menu.Card(await profile.stat_of(n, m.who))


@club_stat.public
async def club_stat_card(_, n=''):
    return menu.Card(await profile.stat_of(n, PUBLIC), [[menu.button('The month', menu.to('month'))]])


async def _keys(asker):
    asked = {'group_id': club(), **asker}
    keys = await api.get('/api/internal/keys', **asked)
    file = front_desk._file(await api.picture('/api/internal/pictures/map', **asked), 'theatres', embeds.keys_text(keys))
    return menu.Card(club_embeds.keys_embed(keys, file and file.filename), file=file, site=('Theatres on the site', f'{SITE_URL}/theatres'))


@menu.screen('keys', parent='club', kind='board', slow=True)
async def the_keys(m):
    """The club's theatres on a map, by who goes, and who holds each one's key."""
    return await _keys(m.who)


@the_keys.public
async def the_keys_card(_):
    return await _keys(PUBLIC)


# ─── Club settings ────────────────────────────────────────────────────────────
# What the club has the bot do, the same as Club settings on the site, by the same names. Anyone can look; its
# organizers and admins change it, and whoever runs the server (the backend checks: runs_club).
# New showtimes' list and the Monday digest are in alerts.py, the members' screens in members.py.

SETTINGS = '/api/internal/club-settings'


def _in_a_server(m):
    if m.dm:
        raise menu.Sorry("This is each server's own. Open it in your club's server.")


async def club_choices(m):
    """What the club has chosen, and whether they may change it."""
    _in_a_server(m)
    return await api.get(SETTINGS, **m.who, is_admin='1' if m.manages else None)


async def choose_for_club(m, **what):
    await api.post(SETTINGS, {**m.who, 'is_admin': m.manages, **what})
    m.say('Saved.')


def where_it_posts():
    """The club's channel, to name in a sentence."""
    return getattr(channel_for(club()), 'mention', None)


@menu.screen('club-settings', parent='club')
async def club_settings(m):
    s, starts_now = await club_choices(m), await api.get('/api/internal/showing', group_id=club())
    c, mine = await api.get('/api/internal/club', **m.who), await api.get('/api/internal/members/mine', **m.who)
    return menu.Card(club_embeds.settings_embed(s, starts_now, c['members'], len(mine['asking'])), [[
        menu.button('What the bot posts', menu.to('bot-posts')), menu.button('Who sees answers', menu.to('starts')),
        menu.button('Games', menu.to('club-games')), menu.button('Members', menu.to('members')), menu.button("CinemaBot's chat", menu.to('quiet'))]] if s['may'] else [],
        site=('All of them, on the site', club_embeds.SETTINGS_URL) if s['may'] else None)


# Its AI's answers, off for a while: anybody's to do, in one go, with /quiet. For good is for whoever runs the club (the backend's bot_talk.py).
# It says one last thing in the channel, and not who did it.

CHAT = '/api/internal/bot-chat'


@menu.command('quiet', "Had enough of me? Stop my AI replies here for a while, or turn them back on")
@app_commands.describe(how_long='Leave it out to see whether they\'re on')
@app_commands.rename(how_long='for')
@app_commands.choices(how_long=[app_commands.Choice(name=n, value=v) for v, n in (
    ('15m', '15 minutes'), ('1h', 'An hour'), ('morning', 'Until 9 in the morning'), ('off', "Until it's turned back on (whoever runs the club)"), ('on', 'Turn it back on'))])
@app_commands.guild_only()
async def quiet_cmd(interaction: discord.Interaction, how_long: app_commands.Choice[str] = None):
    if how_long:
        await menu.press(interaction, menu.to('hush', how=how_long.value), new=True)
    else:
        await menu.open(interaction, 'quiet')


@menu.screen('quiet', parent='club')
async def quiet(m):
    """Whether it answers when it's talked to, and for how long it doesn't."""
    _in_a_server(m)
    s = await api.get(CHAT, **m.who, is_admin='1' if m.manages else None)
    return menu.Card(club_embeds.quiet_embed(s), [[menu.button(label, menu.to('hush', how=how)) for how, label in s['choices']],
                                                  [menu.button('Turn it back on', menu.to('hush', how='on'), 'main')] if s['wake'] else []],
                     site=('On the site', f'{club_embeds.SETTINGS_URL}&page=posts') if s['runs'] else None)


@menu.action('hush')
async def hush(m, how=''):
    _in_a_server(m)
    try:
        s = await api.post(CHAT, {**m.who, 'is_admin': m.manages, 'how': how})
    except ApiError as e:
        raise menu.Sorry(server_words(e) or api_failure(e, "Couldn't do that ({status}).")) if e.status == 409 else e
    m.say('Saved.' if s['on'] else "Done. I didn't say it was you.")
    if s['stopped'] and (said := chat.last_words(club())):
        m.later(lambda: _said_last(m.interaction.channel, said, s))
    return menu.to('quiet')


async def _said_last(channel, said, s):
    try:
        await channel.send(f'{said}\n-# {club_embeds.back_when(s)}', allowed_mentions=discord.AllowedMentions.none())
    except (discord.HTTPException, AttributeError) as e:      # (it can't write there: it's off all the same)
        print(f'last words: {e!r}')


@menu.screen('starts', parent='club-settings')
async def starts(m):
    """The club's choice for each kind of answer; the same eight as Club settings → Who sees answers."""
    _in_a_server(m)
    now = await api.get('/api/internal/showing', **m.who, is_admin='1' if m.manages else None)
    channel = [k['key'] for k in now['kinds'] if now['show'][k['key']] == 'channel']
    rows = [menu.pick('The channel sees: tick any', [(k['label'], k['key'], k['about']) for k in now['kinds']],
                      menu.to('start'), chosen=channel, least=0, most=len(now['kinds']))] if now['may'] else []
    return menu.Card(club_embeds.starts_embed(now), rows, site=('The same on the site', f'{club_embeds.SETTINGS_URL}&page=answers')
                     if now['may'] else None)


@menu.action('start')
async def start(m):
    """What's ticked starts in the channel, the rest with whoever asked."""
    kinds = [k['key'] for k in (await api.get('/api/internal/showing'))['kinds']]
    await api.post('/api/internal/showing', {**m.who, 'is_admin': m.manages,
                                             'show': {k: 'channel' if k in m.picked else 'me' for k in kinds}})
    await refresh_servers()                                  # the map carries it: it counts from the next answer
    m.say('Saved.')
    return menu.to('starts')


@menu.screen('bot-posts', parent='club-settings')
async def bot_posts(m):
    """What goes up without anyone asking: a tick for each, a list for the ones that can ask first, and which theatres' new showtimes do."""
    s = await club_choices(m)
    switches, others = [r for r in s['posts'] if len(r['modes']) == 2], [r for r in s['posts'] if len(r['modes']) > 2]
    rows = [menu.pick('Goes up by itself: tick any', [(r['label'], r['key'], r['about']) for r in switches], menu.to('posts-on'),
                      chosen=[r['key'] for r in switches if r['value'] == r['modes'][1][0]], least=0, most=len(switches)),
            *(menu.pick(r['label'], [(f"{r['label']}: {name}", v) for v, name in r['modes']], menu.to('post-mode', k=r['key'], v=menu.PICK), chosen=r['value'])
              for r in others), alerts.showtimes_list(s)] if s['may'] else []
    return menu.Card(club_embeds.posts_embed(s, where_it_posts()), rows, last=[menu.button("This week's digest", menu.to('digest'))] if s['may'] else [], site=('On the site', f'{club_embeds.SETTINGS_URL}&page=posts') if s['may'] else None)


@menu.action('posts-on')
async def posts_on(m):
    switches = [r for r in (await club_choices(m))['posts'] if len(r['modes']) == 2]
    await choose_for_club(m, posts={r['key']: r['modes'][r['key'] in m.picked][0] for r in switches})
    return menu.to('bot-posts')


@menu.action('post-mode')
async def post_mode(m, k='', v=''):
    await choose_for_club(m, posts={k: v})
    return menu.to('bot-posts')


@menu.screen('club-games', parent='club-settings')
async def club_games(m):
    """Which games the club plays: a tick for each, the same as Club settings → Games. The question of the day goes by them too."""
    s = await club_choices(m)
    rows = [menu.pick('Games: tick any', [(g['label'], g['key'], g['about']) for g in s['games']], menu.to('games-on'),
                      chosen=[g['key'] for g in s['games'] if g['on']], least=0, most=len(s['games'])),
            [menu.button('What comes up each day', menu.to('rotation')), *([menu.button('Emoji puzzles', menu.to('puzzles'))] if s['puzzles'] else []),
             *([menu.button(f"Answers to check ({s['answers']})", menu.to('to-check'), 'main')] if s['answers'] else [])]] if s['may'] else []
    return menu.Card(club_embeds.games_embed(s), rows, site=('More on the site', f'{club_embeds.SETTINGS_URL}&page=games') if s['may'] else None)


@menu.action('games-on')
async def games_on(m):
    await choose_for_club(m, games={g['key']: g['key'] in m.picked for g in (await club_choices(m))['games']})
    return menu.to('club-games')


@menu.screen('rotation', parent='club-games')
async def rotation(m):
    """Which games the day's puzzle goes through and in what order, and what the question of the day is asked from; the same as on the site."""
    s = await club_choices(m)
    r = s['rotation']
    ticks = lambda says, what, rows: menu.pick(says, [(x['label'], x['key']) for x in rows], menu.to('rotate', k=what), chosen=[x['key'] for x in rows if x['on']], least=1, most=len(rows))
    return menu.Card(club_embeds.rotation_embed(s), [
        ticks("The day's puzzle: tick any", 'puzzles', r['puzzles']),
        menu.pick('Its order', [('A game for each weekday', 'week'), ('Shuffled', 'shuffled')], menu.to('rotate', k='order'), chosen='shuffled' if r['shuffled'] else 'week'),
        ticks('The question of the day: tick any', 'kinds', r['kinds'])] if s['may'] else [], site=('On the site', f'{club_embeds.SETTINGS_URL}&page=games') if s['may'] else None)


@menu.action('rotate')
async def rotate(m, k=''):
    await choose_for_club(m, rotation={'shuffled': m.picked == ['shuffled']} if k == 'order' else {k: list(m.picked)})
    return menu.to('rotation')


@menu.screen('puzzles', parent='club-games')
async def puzzles(m):
    """The Emoji plot puzzles waiting for a yes, members' own first, one at a time, and the members' in the game, to take a yes back.
    For the club's organizers and admins, as on the site."""
    _in_a_server(m)
    p = await api.get('/api/internal/quizzes/puzzles', **m.who)
    say = lambda label, ok, style=None: menu.button(label, menu.to('puzzle-say', p=p['waiting'][0]['id'], ok=ok), style)
    return menu.Card(club_embeds.puzzle_embed(p), [
        p['waiting'] and [say('Use it', '1', 'main'), say('Leave it out', '0')],
        p['in_game'] and menu.pick('Leave out one in the game', [club_embeds.puzzle_option(x) for x in p['in_game'][:25]], menu.to('puzzle-out', p=menu.PICK))],
                     site=('All of them, on the site', f'{club_embeds.SETTINGS_URL}&page=games#emoji-puzzles'))


async def _decide(m, p, ok):
    await api.post('/api/internal/quizzes/puzzles', {**m.who, 'ids': [int(p) if p.isdigit() else p], 'ok': ok})
    return menu.to('puzzles')


@menu.action('puzzle-say')
async def puzzle_say(m, p='', ok=''):
    return await _decide(m, p, ok == '1')


@menu.action('puzzle-out')
async def puzzle_out(m, p=''):
    then = await _decide(m, p, False)
    m.say("Left out. It won't come up in new rounds.")
    return then


@menu.screen('to-check', parent='club-games')
async def to_check(m):
    """Answers a puzzle wouldn't take, and whoever gave them says it should have: one at a time, for the home club's organizers and admins."""
    return _answer_card((await api.get('/api/internal/puzzle/answers', **m.who)))


def _answer_card(got):
    a = next(iter(got['waiting']), None)
    films = a and [(f"{f['title']}{' (' + str(f['year']) + ')' if f['year'] else ''}", str(f['id']), 'Fits there, by TMDB' if f['fits'] else "TMDB doesn't have it there") for f in a['films']]
    return menu.Card(club_embeds.answer_embed(got), [
        films and menu.pick('Yes, it was…', films, menu.to('answer-say', i=a['id'], f=menu.PICK)), a and [menu.button("No, it doesn't count", menu.to('answer-say', i=a['id']))]],
                     site=('On the site', f'{club_embeds.SETTINGS_URL}&page=games#answers'))


@menu.action('answer-say')
async def answer_say(m, i='', f=''):
    await api.post('/api/internal/puzzle/answers', {**m.who, 'id': i, **({'film': f} if f else {})})
    m.say('It counts now, for everybody who gave it.' if f else "Left as it was. They'll see that in their bell.")
    return menu.to('to-check')


# ─── Who's in the server ──────────────────────────────────────────────────────
# The site only ever names (or posts for) members who've linked Discord and are
# in a club's server, so it needs each connected server's list: the whole of
# it once the bot is ready and every half hour after (member_sync_loop), and
# joins/leaves as they happen. Until a server's first sync, the site posts
# nothing there.

def home_guild():
    return getattr(movies_channel(), 'guild', None)


async def sync_members():
    for group_id, guild_id in connected_clubs():
        guild = client.get_guild(guild_id) if guild_id else None
        if guild is None and group_id == DEFAULT_GROUP_ID:
            guild = home_guild()
        if guild is None:
            continue
        if not guild.chunked:                 # never send a partial list as the whole one
            try:
                await guild.chunk()
            except Exception as e:
                print(f'member sync: fetching members of {guild.id} failed: {e}')
                continue
        try:
            r = await api.post('/api/internal/discord/members', {
                'full': True, 'ids': [str(m.id) for m in guild.members if not m.bot],
                'pending': [str(m.id) for m in guild.members if not m.bot and getattr(m, 'pending', False)],
                'guild_id': str(guild.id), 'home': group_id == DEFAULT_GROUP_ID})
            if r.get('joined') or r.get('left'):
                print(f"member sync: {r['members']} in {guild.id} (+{r['joined']} / -{r['left']})")
        except Exception as e:
            print(f'member sync for {guild.id} failed: {e}')


@tasks.loop(minutes=30)
async def member_sync_loop():
    await sync_members()


@member_sync_loop.before_loop
async def before_member_sync():
    await client.wait_until_ready()
    await backend_ready()


async def member_changed(member, key):
    if member.bot or club_for_guild(member.guild.id) is None:     # only connected servers
        return
    try:
        new = {'pending': [str(member.id)]} if key == 'joined' and getattr(member, 'pending', False) else {}      # (still to say yes to the server's rules)
        await api.post('/api/internal/discord/members', {key: [str(member.id)], **new, 'guild_id': str(member.guild.id),
                                                         'home': is_home_guild(member.guild.id)})
    except Exception as e:                    # the half-hourly sync catches up
        print(f'member sync ({key}) failed: {e}')


@client.event
async def on_member_join(member):
    await member_changed(member, 'joined')


@client.event
async def on_member_update(before, after):
    if getattr(before, 'pending', False) and not getattr(after, 'pending', False):
        await member_changed(after, 'accepted')


@client.event
async def on_member_remove(member):
    await member_changed(member, 'left')


register(loops=(member_sync_loop,))
