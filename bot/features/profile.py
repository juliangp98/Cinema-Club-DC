"""/profile: you (stubs, watchlist, stats, your month), your settings (taste, Letterboxd, alerts, privacy, account), and anyone else in
the club. Screens on the menus' frame (menu.py). Letterboxd's are in members.py, the alerts' in alerts.py.

In an address: `u` who it's about, by their Discord id, `a` who's asking (compare), `i` one of your stubs
(`s12` a showing, `f34` a film from anywhere else), `s` a showing.

Your profile, stubs, watchlist, and the same of someone else's, can be posted, and your own month. The card in the channel is asked
for on its own (person_cards.py on the backend decides what's on it). Your own screens have your id in them, and
send anybody else to the ones about you: only you can post what you'd show yourself.
"""
import json
from datetime import datetime, timezone

import discord
from discord import app_commands

import embeds
import film_embeds
import people_embeds
from wording import plain
from .shared import PUBLIC, SITE_NAME, SITE_URL, api, channel_for, club, counts_posts, discord_identity, no_account, recap_periods
from . import films, front_desk, members, menu, stubs      # used at call time, so the order they load in doesn't matter

MOST = 25                          # what a Discord list holds
GONE = "They aren't in this club's server anymore."
OWN = 'own'                        # posting.py's kinds are the club's to choose; this one is always private first


def _name(m, u):
    """What someone's called in this server, for when the site doesn't know them."""
    guild = getattr(m.interaction, 'guild', None)
    member = guild.get_member(int(u)) if guild and u.isdigit() else None
    return getattr(member, 'display_name', None) or 'That person'


async def _about(call, otherwise=GONE):
    """What the backend says about somebody else: a 404 is about them, unless it says you're the one with no account."""
    try:
        return await call
    except Exception as e:
        raise menu.Sorry(otherwise) if getattr(e, 'status', None) == 404 and not no_account(e) else e


async def _card_of(what, u, by=None):
    return await api.get(f'/api/internal/cards/{what}', **PUBLIC, member_discord_id=u, by=by, group_id=club())


# ─── Your profile ─────────────────────────────────────────────────────────────

@menu.screen('profile', kind=OWN)
async def mine(m, u=''):
    """You, then what's yours to look at, then your settings, by the names they have on the site."""
    if u != m.uid:
        return menu.to('person', u=u) if u else menu.to('profile', u=m.uid)
    p = await api.get('/api/internal/profile', **m.who)
    return menu.Card(people_embeds.profile_embed(p, own=True), [
        [menu.button('Stubs', menu.to('stubs', u=u)), menu.button('Watchlist', menu.to('watchlist', u=u)), menu.button('Stats', menu.to('stats', u=u)),
         menu.button('My month', menu.to('my-month', u=u))] + ([] if m.dm else [menu.button('Someone else', menu.to('someone'))]),
        [menu.button('Taste', menu.to('taste')), menu.button('Letterboxd', menu.to('letterboxd')), menu.button('Alerts', menu.to('alerts')),
         menu.button('Privacy', menu.to('privacy')), menu.button('Account', menu.to('account'))]],
        site=('Your page', f'{SITE_URL}/me'))


def _under(p, u):
    """Under a profile in the channel, for whoever presses. (No month, where they keep what their films add up to for themselves.)"""
    return [menu.button('Stubs', menu.to('their-stubs', u=u)), menu.button('Watchlist', menu.to('their-list', u=u)), menu.button('Stats', menu.to('their-stats', u=u)),
            *([menu.button('Their month', menu.to('their-month', u=u))] if p['recap'] else []), menu.button('Compare', menu.to('compare', u=u))]


@mine.public
async def my_card(_, u=''):
    p = await _card_of('profile', u, by=u)
    return menu.Card(people_embeds.profile_embed(p), [_under(p, u)])


# ─── Your stubs ───────────────────────────────────────────────────────────────

def _which(i):
    return f"f{i['stub_id']}" if i.get('stub_id') else f"s{i['showtime_id']}"


@menu.screen('stubs', parent='profile', kind=OWN)
async def my_stubs(m, u=''):
    """What you saw. The latest showings you said you'd go to and haven't checked in to are first in line."""
    if u != m.uid:
        return menu.to('their-stubs', u=u) if u else menu.to('stubs', u=m.uid)
    data = await api.get('/api/internal/history', **m.who)
    now, here = datetime.now(timezone.utc), [i for i in embeds.all_watched(data['items'], data['films']) if not i.get('taken_off')]
    unsaid = [i for i in here if i.get('status') == 'going' and datetime.fromisoformat(i['starts_at']) < now][:3]
    return menu.Card(people_embeds.stubs_embed(data, typed=counts_posts()), films.rows_of(
        *([menu.button(f"Went: {i['title']}"[:80], menu.to('went', s=i['showtime_id'], a='1'), 'yes'),
           menu.button(f"Didn't go: {i['title']}"[:80], menu.to('went', s=i['showtime_id'], a='0'))] for i in unsaid),
        here and menu.pick('Fix one', [(i['title'], _which(i), embeds.watched_when(i)) for i in here[:MOST]], menu.to('stub', i=menu.PICK)),
        here and [menu.button('What they add up to', menu.to('stats', u=u))]),
        site=('All of them', f'{SITE_URL}/me?tab=stubs'))


@my_stubs.public
async def my_stubs_card(_, u=''):
    return menu.Card(people_embeds.stubs_embed(await _card_of('stubs', u, by=u)), [_about_them(u)])


@menu.action('went')
async def went(m, s='', a='1'):
    """Went, or Didn't go."""
    r = await _about(api.post('/api/internal/attendance', {**m.who, 'showtime_id': int(s), 'status': 'went' if a == '1' else 'missed'}), films.GONE)
    m.say(f"**{plain(r['title'])}** is on your stubs." if a == '1' else f"You didn't go to **{plain(r['title'])}**. It doesn't count.")
    return None if m.here else menu.to('stubs')


# ─── What they add up to ──────────────────────────────────────────────────────

async def _stats(m, **of):
    return await _about(api.get('/api/internal/stats', **m.who, **of))


def pick_a_stat(d, at):
    """One of these, to see by itself (and post)."""
    return d['items'] and menu.pick('Show one', [(t['label'], t['name'], t['short']) for t in d['items'][:MOST]], at)


def the_one(d, n):
    """The one they picked, while it still stands."""
    t = next((t for t in d['items'] if t['name'] == n), None)
    if not t:
        raise menu.Sorry("That one doesn't stand anymore.")
    return t


async def stat_of(n, asker, by=None):
    """One as the channel's told it (person_cards.stat)."""
    return people_embeds.stat_embed(await api.get('/api/internal/cards/stat', **{'group_id': club(), **asker}, name=n, by=by))


def said_here(n):
    """For once a stat has been posted: in the club's own channel it's been said, so the bot doesn't say it by itself."""
    async def say_so(press, up):
        if getattr(channel_for(club()), 'id', None) == press.channel_id:
            await api.post('/api/internal/stats', {**discord_identity(press), 'name': n, 'message_id': str(up.message_id)})
    return say_so


@menu.screen('stats', parent='profile')
async def my_stats(m, u=''):
    if u != m.uid:
        return menu.to('their-stats', u=u) if u else menu.to('stats', u=m.uid)
    d = await _stats(m)
    return menu.Card(people_embeds.stats_embed(d), films.rows_of(pick_a_stat(d, menu.to('stat', n=menu.PICK, u=u)), [menu.button("My stars next to everyone's", menu.to('stars'))]),
                     site=('On your page', f'{SITE_URL}/me?tab=stubs'))


@menu.screen('stars', parent='stats')
async def my_stars(m):
    """Whether you're harder on films than the rest of the club, or than audiences."""
    return menu.Card(people_embeds.stars_embed(await _about(api.get('/api/internal/stars', **m.who))), site=('Film by film', f'{SITE_URL}/me?tab=stubs'))


@menu.screen('stat', parent='stats', kind=OWN)
async def my_stat(m, n='', u=''):
    """One of yours, as it would go in the channel."""
    if u != m.uid:
        return menu.to('their-stats', u=u) if u else menu.to('stats', u=m.uid)
    t = the_one(await _stats(m), n)
    return menu.Card(people_embeds.stat_embed(t['share'] or t, alone=not t['share'] and not m.dm), post=bool(t['share']))


@my_stat.public
async def my_stat_card(_, n='', u=''):
    return menu.Card(await stat_of(n, PUBLIC, by=u), [[menu.button('Their stats', menu.to('their-stats', u=u))]], posted=said_here(n))


# ─── A month, or the year, on a card ─────────────────────────────────────────
# What's on one is person_recaps.py's, on the backend. Yours has everything you've seen; what goes in the channel is only what your
# club can see, so when that's less there's a look at it first, and the Post button's there.

RECAP = '/api/internal/person-recap'


async def recap_card(asker, p, **of):
    """Somebody's month or year, as whoever's asking may have it: (what it says, its picture or None)."""
    asked = {'group_id': club(), **asker, 'period': p, **of}
    d = await api.get(RECAP, **asked)
    return d, front_desk._file(await api.picture(f'{RECAP}/picture', **asked), p, embeds.recap_text(d)) if d['films'] else None


def _which_month(m, p):
    return menu.pick('Which month, or the year', recap_periods(), m.same(p=menu.PICK), chosen=p)


@menu.screen('my-month', parent='profile', kind=OWN, slow=True)
async def my_month(m, p='', u=''):
    """Your month (or year) on a card, with everything on it."""
    if u != m.uid:
        return menu.to('their-month', p=p, u=u) if u else menu.to('my-month', p=p, u=m.uid)
    if not p:
        return menu.to('my-month', p=recap_periods()[0][1], u=u)
    d, file = await recap_card(m.who, p)
    return menu.Card(people_embeds.recap_embed(d, file and file.filename), films.rows_of(
        _which_month(m, p), d['goes'] == 'with less' and not m.dm and [menu.button("What I'd post", menu.to('month-to-post', p=p, u=u))]),
        site=('Any month, on the site', f'{SITE_URL}/me?tab=stubs'), file=file, post=d['goes'] == 'as it is')


@menu.screen('month-to-post', parent='my-month?p&u', kind=OWN, slow=True)
async def month_to_post(m, p='', u=''):
    """Yours as your club sees it, which is what goes in the channel."""
    if u != m.uid:
        return menu.to('my-month')
    d, file = await recap_card(m.who, p, goes='1')
    return menu.Card(people_embeds.recap_embed(d, file and file.filename), file=file)


@my_month.public
@month_to_post.public
async def my_month_card(_, p='', u=''):
    d, file = await recap_card(PUBLIC, p, by=u)
    return menu.Card(people_embeds.recap_embed(d, file and file.filename), [under_a_month(u)], file=file, posted=month_said(p))


def month_said(p):
    """For once theirs has gone up: whoever else is named on it can still say Never (sharing.recap_said)."""
    async def say_so(press, up):
        await api.post(RECAP, {**discord_identity(press), 'period': p, 'message_id': str(up.message_id), 'channel_id': str(press.channel_id)})
    return say_so


def under_a_month(u):
    """Under somebody's month in the channel."""
    return [menu.button('Their profile', menu.to('person', u=u)), menu.button('My month', menu.to('my-month'))]


@menu.screen('their-month', parent='someone', slow=True)
async def their_month(m, p='', u=''):
    """Somebody's, as the club sees it: to look at, and only theirs to post."""
    if u == m.uid:
        return menu.to('my-month', u=u)
    if not p:
        return menu.to('their-month', p=recap_periods()[0][1], u=u)
    d, file = await _about(recap_card(m.who, p, member_discord_id=u), 'Nothing to say yet.')
    return menu.Card(people_embeds.recap_embed(d, file and file.filename), films.rows_of(_which_month(m, p), _about_them(u)),
                     site=('On the site', f"{SITE_URL}/people/{d['user_id']}"), file=file)


async def _form(m, i):
    """One film of yours from somewhere other than a showing, as it stands."""
    return (await api.get('/api/internal/stubs/fix', **m.who, stub_id=i[1:]))['form']


@menu.screen('stub', parent='stubs')
async def stub(m, i=''):
    """One of yours, to put right: each choice saves at once."""
    if i.startswith('s'):
        data = await api.get('/api/internal/history', **m.who)
        s = next((x for x in data['items'] if str(x['showtime_id']) == i[1:]), None)
        if not s:
            raise menu.Sorry("That one isn't on your stubs anymore.")
        return menu.Card(people_embeds.showing_stub_embed(s), [
            [menu.button('Went', menu.to('went', s=i[1:], a='1'), 'yes' if s['status'] == 'went' else None),
             menu.button("Didn't go", menu.to('went', s=i[1:], a='0'), 'yes' if s['status'] == 'missed' else None),
             menu.button('The showing', menu.to('show', s=i[1:]))]])
    f = await _form(m, i)
    elsewhere = f['place'] == 'theatre' and not f['showtime_id'] and not f['off']
    where = [('At home', 'home')] + [(f"{s['theatre']}, {film_embeds.day_and_time(s['start_time'])}", s['showtime_id'], s.get('format_label'))
                                     for s in f['options'][:MOST - 2]]
    if elsewhere:
        where.append((f['theatre'] or 'At a theatre', stubs.ELSEWHERE))
    now = '' if f['off'] else stubs.ELSEWHERE if elsewhere else f['showtime_id'] or ('home' if f['place'] == 'home' else '')
    return menu.Card(embeds.film_embed(f), films.rows_of(
        menu.pick('Where was it?', where, menu.to('fix-where', i=i, w=menu.PICK), chosen=now),
        elsewhere and menu.pick('Format', [('No special format', 'none')] + [(x, x) for x in f['formats']], menu.to('fix-format', i=i, x=menu.PICK),
                                chosen=f['format_label'] or 'none'),
        [menu.button('Another theatre or day', menu.to('fix-day', i=i)),
         f['can_rename'] and not f['off'] and menu.button('Another film', menu.to('fix-film', i=i)),
         menu.button('Put it back', menu.to('fix-where', i=i, w='back'), 'yes') if f['off'] else
         menu.button('Take it off my stubs', menu.to('fix-where', i=i, w='off')),
         f.get('movie_id') and menu.button('About the film', menu.to('film', f=f['movie_id']))]))


async def _fix(m, i, **what):
    """Your word on one, and the reactions on the club's post about it to match."""
    said = await api.post('/api/internal/stubs/fix', {**m.who, 'stub_id': int(i[1:]), **what}, timeout=60)
    m.say('Saved.')
    if said['message_id']:
        m.later(lambda: _react(said))
    return menu.to('stub', i=f"f{said['form']['stub_id']}")


async def _react(said):
    channel = channel_for(club())
    try:
        await stubs.react(await channel.fetch_message(int(said['message_id'])), said['facts'])
    except (discord.HTTPException, AttributeError) as e:                 # (deleted, or the bot can't see it now)
        print(f"reactions on {said['message_id']}: {e!r}")


@menu.action('fix-where')
async def fix_where(m, i='', w=''):
    if w == stubs.ELSEWHERE:                                             # the one it's at already
        return None
    return await _fix(m, i, where=w)


@menu.action('fix-format')
async def fix_format(m, i='', x='none'):
    return await _fix(m, i, where=stubs.ELSEWHERE, theatre=(await _form(m, i))['theatre'], format=x)


async def _day_fields(m, i=''):
    f = await _form(m, i)
    return [menu.Field('theatre', 'Theatre', 'Leave empty if you\'re not sure', f['theatre'] if f['place'] == 'theatre' else None, required=False, max=80),
            menu.Field('day', 'Day', 'Like 2026-12-22', f['seen_on'], max=10)]


@menu.form('fix-day', 'Another theatre or day', _day_fields)
async def fix_day(m, theatre, day, i=''):
    return await _fix(m, i, where=stubs.ELSEWHERE, theatre=theatre, seen_on=day)


@menu.form('fix-film', 'What film was it?', [menu.Field('title', 'Film', 'Like Solaris (1972)', max=200)])
async def fix_film(m, title, i=''):
    return await _fix(m, i, title=title)


# ─── Your watchlist ───────────────────────────────────────────────────────────

def _films(items):
    """A list's films to pick from: (title and year, id, when it's next on)."""
    return [(embeds.film_title(i), i['movie_id'], film_embeds.day_and_time(i['next_showtime']['start_time']) if i.get('next_showtime') else None)
            for i in items[:MOST]]


@menu.screen('watchlist', parent='profile', kind=OWN)
async def watchlist(m, u=''):
    if u != m.uid:
        return menu.to('their-list', u=u) if u else menu.to('watchlist', u=m.uid)
    items = (await api.get('/api/internal/watchlist', **m.who))['items']
    return menu.Card(people_embeds.watchlist_embed(items), films.rows_of(
        items and menu.pick('Pick a film', _films(items), menu.to('film', f=menu.PICK)),
        items and menu.pick('Take one off', _films(items), menu.to('want', f=menu.PICK, off='1')),
        [] if items else [menu.button('Find a film', menu.to('find'), 'main')]), site=('My page', f'{SITE_URL}/me'))


@watchlist.public
async def watchlist_card(_, u=''):
    d = await _card_of('watchlist', u, by=u)
    return menu.Card(people_embeds.watchlist_embed(d['items'], d['owner']), films.rows_of(
        d['items'] and menu.pick('Pick a film', _films(d['items']), menu.to('film', f=menu.PICK)), _about_them(u)))


# ─── Your taste ───────────────────────────────────────────────────────────────

@menu.screen('taste', parent='profile')
async def taste(m):
    """Genres and a bio; the rest is on the site."""
    p = await api.get('/api/internal/profile', **m.who)
    genres = [(g['label'], g['key']) for g in p['genre_options'][:MOST]]
    return menu.Card(people_embeds.taste_embed(p), [
        menu.pick('Genres you like: tick any', genres, menu.to('genres'), chosen=[g['key'] for g in p['genres']], least=0, most=len(genres)),
        [menu.button('Edit your bio', menu.to('bio'))]], site=('The rest of it', f'{SITE_URL}/me?tab=settings&page=taste'))


@menu.action('genres')
async def genres(m):
    await api.post('/api/internal/profile', {**m.who, 'genres': m.picked})
    m.say('Saved.')
    return menu.to('taste')


async def _bio_field(m):
    p = await api.get('/api/internal/profile', **m.who)
    return [menu.Field('bio', 'Bio', 'Anyone in your clubs can read it', p['user'].get('bio'), required=False, long=True, max=500)]


@menu.form('bio', 'Your bio', _bio_field)
async def bio(m, bio):
    await api.post('/api/internal/profile', {**m.who, 'bio': bio})
    m.say('Saved.')
    return menu.to('taste')


# ─── Privacy ──────────────────────────────────────────────────────────────────
# What people see of you: the same page as on the site, in the backend's words (privacy.py there). `k`: what's being changed, 'rsvp-never'.

PRIVACY = '/api/internal/privacy'


@menu.screen('privacy', parent='profile')
async def privacy(m):
    """What the bot may do with your name in the channel, what's on your page on the site, and one button that keeps your name out."""
    p = await api.get(PRIVACY, **m.who)
    where, page = people_embeds.in_channel(p), [x for x in p['page'] if not x['needs']]
    return menu.Card(people_embeds.privacy_embed(p), films.rows_of(
        p['available'] and not p['out'] and menu.pick(f'Change one in {where}', [(f"{c['label']}: {name}", f"{c['kind']}-{v}") for c in p['choices'] for v, name in c['modes'] if v != c['value']],
                                                      menu.to('priv-one', k=menu.PICK)),
        menu.pick('On your page: tick any', [(x['label'], x['key'], x['about']) for x in page], menu.to('priv-page'),
                  chosen=[x['key'] for x in page if x['on']], least=0, most=len(page)),
        p['available'] and [menu.button('Use my name again', menu.to('priv-out')) if p['out'] else menu.button(f'Keep my name out of {where}'[:80], menu.to('priv-out', on='1'), 'main')]),
        site=('On the site', f'{SITE_URL}/me?tab=settings&page=privacy'))


async def _private(m, **what):
    await api.post(PRIVACY, {**m.who, **what})
    m.say('Saved.')
    return menu.to('privacy')


@menu.action('priv-one')
async def privacy_one(m, k=''):
    return await _private(m, choice=k.split('-'))


@menu.action('priv-page')
async def privacy_page(m):
    return await _private(m, page={x['key']: x['key'] in m.picked for x in (await api.get(PRIVACY, **m.who))['page'] if not x['needs']})


@menu.action('priv-out')
async def privacy_out(m, on=''):
    return await _private(m, out=on == '1')


# ─── Your account on the site ─────────────────────────────────────────────────

@menu.screen('account', parent='profile')
async def account(m):
    p = await api.get('/api/internal/profile', **m.who)
    return menu.Card(people_embeds.account_embed(p, SITE_NAME), [[menu.button('Enter a code', menu.to('code')), menu.link('Delete my account', f'{SITE_URL}/delete-account')]],
                     site=('Open the site', SITE_URL))


@menu.form('code', 'Your code from the site', [menu.Field('code', 'Code', 'The six characters, from Settings on the site, beside Discord', max=12)])
async def code(m, code):
    code = ''.join(c for c in code if c.isalnum())[:12]
    await _code(m, code, look=True)                                     # (a wrong one is said here, over the form's own screen)
    return menu.to('whose-code', c=code)


async def _code(m, code, **how):
    try:
        return await api.post('/api/internal/link/verify', {'code': code, 'discord_user_id': m.uid, 'discord_username': m.interaction.user.name, **how})
    except Exception as e:
        raise menu.Sorry({404: "That code isn't right. Check it on the site and try again.",
                          410: 'That code has run out. Get a new one on the site, in Settings, beside Discord.'}[e.status]) if getattr(e, 'status', None) in (404, 410) else e


@menu.screen('whose-code', parent='account')
async def whose_code(m, c=''):
    """Whose account the code is from, before anything's joined: it can't be undone, and somebody could have given them theirs."""
    r = await _code(m, c, look=True)
    return menu.Card(people_embeds.whose_code_embed(r, SITE_NAME), [[menu.button("Yes, that's me", menu.to('use-code', c=c), 'yes')]])


@menu.action('use-code')
async def use_code(m, c=''):
    """Joins what they did here with the account the code is from."""
    r = await _code(m, c)
    m.say(f"You're **{plain(r['user']['name'])}** on {SITE_NAME} now. What you did here is part of that account.")
    return menu.to('account')


# ─── Someone else ─────────────────────────────────────────────────────────────

@menu.screen('someone', parent='profile')
async def someone(m):
    return menu.Card(film_embeds._card('Someone else', "Pick anyone in the server: their stubs and watchlist, how you two line up, and kernels to give."),
                     [menu.people('Who?', menu.to('person', u=menu.PICK))])


@menu.screen('person', parent='someone', kind=OWN)
async def person(m, u=''):
    if not u or u == m.uid:
        return menu.to('profile', u=m.uid)
    edit = [menu.button('Edit member', menu.to('edit', u=u))]
    try:
        p = await api.get('/api/internal/profile', **m.who, member_discord_id=u)
    except Exception as e:
        if getattr(e, 'status', None) != 404 or no_account(e):
            raise
        return menu.Card(people_embeds.not_here(_name(m, u)), [edit] if json.loads(e.body).get('may_edit') else [], post=False)
    embed = people_embeds.profile_embed(p)
    return menu.Card(embed if p['may_post'] or m.dm else people_embeds.private(embed), films.rows_of(
        _under(p, u), [menu.button('Give kernels', menu.to('give', u=u))] + (edit if p['may_edit'] else [])),
        site=('On the site', f"{SITE_URL}/people/{p['user']['id']}"), post=p['may_post'])


@person.public
async def person_card(_, u=''):
    p = await _card_of('profile', u)
    return menu.Card(people_embeds.profile_embed(p), [_under(p, u)])


def _about_them(u):
    return [menu.button('Their profile', menu.to('person', u=u))]


@menu.screen('their-stubs', parent='someone', kind=OWN)
async def their_stubs(m, u=''):
    if u == m.uid:
        return menu.to('stubs', u=u)
    d = await _about(api.get('/api/internal/history', **m.who, member_discord_id=u))
    embed = people_embeds.stubs_embed(d)
    return menu.Card(embed if d['may_post'] or m.dm else people_embeds.private(embed), [_about_them(u)],
                     site=('On the site', f"{SITE_URL}/people/{d['user_id']}"), post=d['may_post'])


@their_stubs.public
async def their_stubs_card(_, u=''):
    return menu.Card(people_embeds.stubs_embed(await _card_of('stubs', u)), [_about_them(u)])


@menu.screen('their-stats', parent='someone')
async def their_stats(m, u=''):
    if u == m.uid:
        return menu.to('stats', u=u)
    d = await _stats(m, member_discord_id=u)
    return menu.Card(people_embeds.stats_embed(d), films.rows_of(pick_a_stat(d, menu.to('their-stat', n=menu.PICK, u=u)), _about_them(u)),
                     site=('On the site', f"{SITE_URL}/people/{d['user_id']}"))


@menu.screen('their-stat', parent='someone', kind=OWN)
async def their_stat(m, n='', u=''):
    """One of somebody's: the channel gets it only from what it has heard about them."""
    t = the_one(await _stats(m, member_discord_id=u), n)
    embed = people_embeds.stat_embed(t['share'] or t)
    if not t['share'] and not m.dm:
        embed.set_footer(text="Only for you. It counts something the channel hasn't heard, or they'd rather it stayed out.")
    return menu.Card(embed, [[menu.button('Their stats', menu.to('their-stats', u=u))]], post=bool(t['share']))


@their_stat.public
async def their_stat_card(_, n='', u=''):
    return menu.Card(await stat_of(n, PUBLIC), [[menu.button('Their stats', menu.to('their-stats', u=u))]], posted=said_here(n))


@menu.screen('their-list', parent='someone', kind=OWN)
async def their_list(m, u=''):
    if u == m.uid:
        return menu.to('watchlist', u=u)
    d = await _about(api.get('/api/internal/watchlist', **m.who, member_discord_id=u))
    embed = people_embeds.watchlist_embed(d['items'], d['owner'])
    return menu.Card(embed if d['may_post'] or m.dm else people_embeds.private(embed), films.rows_of(
        d['items'] and menu.pick('Pick a film', _films(d['items']), menu.to('film', f=menu.PICK)), _about_them(u)), post=d['may_post'])


@their_list.public
async def their_list_card(_, u=''):
    d = await _card_of('watchlist', u)
    return menu.Card(people_embeds.watchlist_embed(d['items'], d['owner']), films.rows_of(
        d['items'] and menu.pick('Pick a film', _films(d['items']), menu.to('film', f=menu.PICK)), _about_them(u)))


@menu.screen('compare', parent='someone', kind=OWN)
async def compare(m, u='', a=''):
    """How you and someone line up. `a` is you: the card in the channel says who the two are."""
    if u == m.uid:
        m.say("That's you. Pick somebody to compare with.")
        return menu.to('someone')
    if a != m.uid:
        return menu.to('compare', u=u, a=m.uid)
    d = await _about(api.get('/api/internal/compare', **m.who, member_discord_id=u))
    embed = people_embeds.compare_embed(d)
    return menu.Card(embed if d['may_post'] or m.dm else people_embeds.private(embed), [_about_them(u)],
                     site=('On the site', f"{SITE_URL}/people/{d['user_id']}"), post=d['may_post'])


@compare.public
async def compare_card(_, u='', a=''):
    d = await _card_of('compare', u, by=a)
    return menu.Card(people_embeds.compare_embed(d, by=d['by']), [[menu.button('Compare with me', menu.to('compare', u=u))]])


@menu.action('edit')
async def edit(m, u=''):
    """Edit member, in a message of its own (the backend checks who may)."""
    guild = getattr(m.interaction, 'guild', None)
    member = guild.get_member(int(u)) if guild else None
    m.later(lambda: members.send_edit(m.interaction, members.target_of(member) if member else {'member_discord_id': u}))


# ─── Give kernels ─────────────────────────────────────────────────────────────
# The feed's buttons: pick one of a member's showings from lately (what they did on it), then give
# one or take one back. The same weekly allowance and rules as the site (kernels.toss).

@menu.screen('give', parent='someone')
async def give(m, u='', s=''):
    if u == m.uid:
        m.say("That's you. Pick somebody to give them to.")
        return menu.to('someone')
    d = await _about(api.get('/api/internal/kernels/cards', **m.who, member_discord_id=u))
    cards = d['cards'][:MOST]
    if s not in [str(c['screening']['showtime_id']) for c in cards]:
        s = ''
    return menu.Card(people_embeds.give_embed(d, int(s or 0)), films.rows_of(
        cards and menu.pick('Pick a showing', [
            (f"{c['screening']['title']}, {embeds.short_day(c['screening']['start_time'])}", c['screening']['showtime_id'], people_embeds.DID.get(c['did'], c['did']))
            for c in cards], menu.to('give', u=u, s=menu.PICK), chosen=s),
        s and [menu.button('Give 1 🍿', menu.to('toss', u=u, s=s, d='1'), 'yes'), menu.button('Take 1 back', menu.to('toss', u=u, s=s, d='-1'))],
        _about_them(u)))


@menu.action('toss')
async def toss(m, u='', s='', d='1'):
    await _about(api.post('/api/internal/kernels/toss', {**m.who, 'member_discord_id': u, 'showtime_id': int(s), 'delta': int(d)}))
    return menu.to('give', u=u, s=s)


# ─── /profile ─────────────────────────────────────────────────────────────────

@menu.command('profile', "Your stubs, watchlist, taste, Letterboxd and alerts, or anyone else's profile")
@app_commands.describe(member='Whose profile (leave out for yours)')
async def profile(interaction: discord.Interaction, member: discord.User = None, show: menu.SHOW = None):
    await menu.open(interaction, 'person' if member and member.id != interaction.user.id else 'profile', show,
                    u=str(member.id if member else interaction.user.id))
