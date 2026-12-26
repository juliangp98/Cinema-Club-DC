"""The cards `/profile` shows: somebody's profile, stubs, watchlist, how two people line up,
and your own settings. (Edit member's card and "Fix this film" are in embeds.py: a right-click
opens those too.)

The first four, and somebody's month, can go in the channel. What's on one there is the backend's to decide
(person_cards.py): these draw whatever they're given, and leave out what they aren't.
"""
import re
from datetime import datetime

import discord

import embeds
import wording
from embeds import SITE_URL, kernel_parts, plural
from film_embeds import _card, day_and_time
from icon_set import lead
from wording import both, number, plain, start


def _picture(embed, url):
    if embeds._image_url(url):
        embed.set_thumbnail(url=embeds._image_url(url))
    return embed


def _films(n):
    return plural(n, 'film', 'films')


# ─── Somebody ─────────────────────────────────────────────────────────────────

def profile_embed(p, own=False):
    """A profile. `own`: yours, on your own screen: with what's left to fill in."""
    u = p['user']
    embed = _card(plain(u['name']), u.get('bio') or '', f"{SITE_URL}/people/{u['id']}" if u.get('id') else SITE_URL)
    genres = ', '.join(g['label'] for g in p.get('genres') or [])
    if genres or own:
        embed.add_field(name='Likes', inline=False, value=genres or 'Nothing picked yet. Taste has the list; For you and the chatbot go by it.')
    if u.get('letterboxd_username'):
        embed.add_field(name='Letterboxd', value=f"[{u['letterboxd_username']}](https://letterboxd.com/{u['letterboxd_username']}/)")
    if p.get('watchlist_count') is not None:
        embed.add_field(name='Watchlist', value=_films(p['watchlist_count']))
    if p.get('upcoming_rsvps') is not None:
        embed.add_field(name='Going to', value=plural(p['upcoming_rsvps'], 'showing', 'showings'))
    k = p.get('kernels')
    if k:                                                 # (in the channel: how many, and not what for)
        embed.add_field(name='Kernels', value=f"{k['kernels']} 🍿" + (f'\n{kernel_parts(k)}' if 'polls' in k else ''))
    # (A stat or two go here, last. In the channel, person_cards.py decides what may be on it.)
    return _picture(embed, u.get('avatar_url'))


def _stub(i, own):
    """**Heat** Dec 12, AFI, 70mm"""
    out = i.get('start_time')
    where = i['theatre'] if out else embeds._where(i)
    said = [datetime.fromisoformat(out or i['seen_on']).strftime('%b %-d, %Y' if out else '%b %-d'), plain(where or ''), i.get('format_label')]
    note = {'missed': " (didn't go)", 'going': ' (did you make it?)' if own else ''}.get(i.get('status'), '')
    return f"**{plain(i['title'])}** {', '.join(x for x in said if x)}{note}"


def stubs_embed(data, typed=False, limit=15):
    """What somebody saw, newest first (your own lists what you missed, too). `typed`: films people
    type about in the channel count here."""
    films = [f for f in data.get('films') or [] if not f.get('taken_off')]
    own, all_ = data.get('own'), embeds.all_watched(data.get('items') or [], films)
    title = 'My stubs' if own else f"{plain(data['name'])}'s stubs"
    url = f'{SITE_URL}/me?tab=stubs' if own else f"{SITE_URL}/people/{data['user_id']}"
    if not all_:
        return _card(title, 'Nothing here yet.' + ('' if not own else ' Say what you saw in the channel, like “saw Heat at AFI last night”, or post the ticket.'
                                                   if typed else ' Say you\'re going to something, then check in afterwards, or add a film on the site.'), url)
    c, head = data.get('counts'), ''
    if c and c['films']:
        head = f"**{_films(c['films'])} in {c['year']}**" + (f", {c['top']['visits']} of them at {plain(c['top']['name'])}" if c['top'] else '') + '\n\n'
    embed = _card(title, head + embeds.fit_lines([_stub(i, own) for i in all_[:limit]], 3700), url)
    if len(all_) > limit:
        embed.set_footer(text=f'{len(all_) - limit} more on the site')
    return _picture(embed, next((i['poster_url'] for i in all_ if embeds._image_url(i.get('poster_url'))), None))      # the newest film's that has one


def stats_embed(d):
    """What somebody's films add up to, or the club's month, a line each."""
    title = 'My stats' if d.get('own') else f"{plain(d['name'])}'s stats"
    if not d['items']:
        return _card(title, "Nothing to say yet. A few more films and there will be." if d.get('own') else 'Nothing to say yet.')
    return _card(title, embeds.fit_lines([f"- {plain(t['text'])}" for t in d['items']], 3900))


APART = 5                        # films, each way


def stars_embed(d):
    """My stars next to the rest of the club's, and next to audiences' (backend/star_gaps.py): what they come to, and the films they're furthest apart on."""
    url = f'{SITE_URL}/me?tab=stubs'
    if not d['sides']:
        return _card('My stars', "Not enough to go by yet. It takes five films with your stars, from Letterboxd, that the club or audiences have rated too.", url)
    embed = _card('My stars', '\n\n'.join(f"**{plain(s['text'])}**\n{s['counted']}" for s in d['sides']), url)
    side = d['sides'][0]['key']
    theirs = "the club's" if side == 'club' else "audiences'"
    apart = sorted((f for f in d['films'] if f['gaps'][side]), key=lambda f: (-abs(f['gaps'][side]), f['title']))
    for title, mine in (('You liked more', [f for f in apart if f['gaps'][side] > 0]), ('You liked less', [f for f in apart if f['gaps'][side] < 0])):
        if mine:
            embed.add_field(name=title, inline=False, value=embeds.fit_lines(
                [f"**{plain(f['title'])}** {f['stars']:.1f} to {theirs} {f[side]:.1f}" for f in mine[:APART]], 1000))
    return embed


def stat_embed(t, alone=False):
    """One of them by itself: its number, the sentence, and the film's poster if it's about one, or its icon. `alone`: only they know
    about a film it counts."""
    says = re.sub(r'(\d+h) (\d+m)', '\\1\u00a0\\2', plain(t['text']))           # (2h 55m stays on one line)
    embed = _picture(_card(f"{t['number']} {t['unit']}", says if t.get('film') else lead(t['picture'].get('icon'), says)), t['picture'].get('poster'))
    if alone:
        embed.set_footer(text="Only for you. It counts a film the club doesn't know you saw.")
    return embed


def recap_embed(card, picture=None):
    """Somebody's month (or year) in a sentence, over its picture; without one, what would have been on it. Your own says what's only for you to see."""
    embed = discord.Embed(colour=embeds.AMBER, description=(plain(card['says']) if picture or not card['films'] else embeds.recap_text(card)))
    if card.get('only_you'):
        embed.set_footer(text=card['only_you'])
    return embed.set_image(url=f'attachment://{picture}') if picture else embed


def showing_stub_embed(s):
    """One of your showings, and whether you went."""
    said = {'went': 'You went.', 'missed': "You didn't go, so it doesn't count."}.get(s['status'], 'You said you were going. Did you make it?')
    embed = _card(plain(s['title']), f"{', '.join(x for x in (day_and_time(s['start_time']), plain(s['theatre']), s.get('format_label')) if x)}\n{said}",
                  f"{SITE_URL}/calendar?showtime={s['showtime_id']}")
    return _picture(embed, s.get('poster_url'))


def watchlist_embed(items, name=None):
    """A watchlist, soonest showing first. `name`: whose, if it isn't yours."""
    title, url = (f"{plain(name)}'s watchlist", SITE_URL) if name else ('My watchlist', f'{SITE_URL}/me')
    if not items:
        return _card(title, 'Nothing on it yet.' + ('' if name else ' + Watchlist is under any film in `/films`.'), url)
    lines = []
    for i in items:
        s = i.get('next_showtime')
        lines.append(f"**{plain(i['title'])}**" + (f" ({i['year']})" if i.get('year') else '')
                     + (f", {day_and_time(s['start_time'])} at {plain(s['theatre'].get('short_name') or s['theatre']['name'])}" if s else ''))
    embed = _card(title, embeds.fit_lines(lines, 3900), url)
    imported = sum(i.get('source') == 'letterboxd' for i in items)
    if imported and not name:
        embed.set_footer(text=f"{_films(imported)} came from your Letterboxd watchlist")
    return embed


def compare_embed(d, by=None):
    """Where two people line up. `by`: whose name goes where "you" would, in the channel."""
    name = plain(d['name'])
    you, your, going = (plain(by), f"{plain(by)}'s", f'{wording.is_(plain(by))} going') if by else ('You', 'your', "You're going")
    embed = _card(f'{you} and {name}', '', f"{SITE_URL}/people/{d['user_id']}" if d.get('user_id') else SITE_URL)

    def at(i):
        return ', '.join(x for x in (f"**{plain(i['title'])}** {day_and_time(i['start_time'])}", plain(i['theatre'] or ''), i.get('format_label')) if x)

    def want(i):
        nxt = i.get('next')
        return f"**{plain(i['movie']['title'])}**" + (f", {day_and_time(nxt['start_time'])} at {plain(nxt['theatre'])}" if nxt else '')
    seen = [f"**{plain(i['title'])}** {datetime.fromisoformat(i['start_time']).strftime('%b %-d, %Y')}" for i in d.get('seen_together') or []]
    for title, lines in (('Both want to see', [want(i) for i in d.get('both_want') or []]),
                         ('Both going', [at(i) for i in d.get('both_going') or []]),
                         (f"{wording.is_(name)} going, and it's on {your} watchlist", [at(i) for i in d.get('they_go_you_want') or []]),
                         (f"{going}, and it's on {name}'s watchlist", [at(i) for i in d.get('you_go_they_want') or []]),
                         ('Seen together', seen)):
        embeds._add_field(embed, title[:256], lines, limit=5)
    t = d.get('taste')
    if t and t.get('score') is not None:
        embed.add_field(name=f"Taste match: {t['score']}%", inline=False,
                        value=f"Both love {', '.join(t['shared'][:6])}."[:1024] if t['shared'] else 'Nothing in common yet.')
    if not embed.fields:
        embed.description = 'Nothing lines up yet.' + ('' if by else " It goes by both watchlists, what you're each going to, and what you've both seen.")
    return embed


def not_here(name):
    """Somebody who isn't in the club: they've never used it, they left, or they were taken out of it."""
    return _card(plain(name), f"{plain(name)} isn't in this club.")


def private(embed):
    """The card can't be posted. (It doesn't say who'd rather not.)"""
    embed.set_footer(text="Only for you. This one doesn't go in the channel.")
    return embed


# ─── Giving kernels ───────────────────────────────────────────────────────────

DID = {'went': 'checked in', 'going': 'going', 'maybe': 'maybe going', 'commented': 'commented', 'reacted': 'reacted'}


def give_embed(data, showtime_id=None):
    """What someone did on screenings lately, what you've given for each this week, and what you have left."""
    name, cards, a = plain(data['name']), data.get('cards') or [], data['allowance']
    title, url = f'Give {name} kernels', f'{SITE_URL}/feed'
    if not cards:
        return _card(title, f"Nothing to give for yet. They're for what {name} does on a showing: going, checking in, commenting.", url)
    lines = []
    for c in cards[:10]:
        s = c['screening']
        given = f", you gave {c['mine']} 🍿" if c['mine'] > 0 else f", you took {-c['mine']} 🍿" if c['mine'] else ''
        line = f"**{plain(s['title'])}** {embeds.short_day(s['start_time'])}, {plain(s['theatre'])}: {DID.get(c['did'], c['did'])}{given}"
        lines.append(f'> {line}' if s['showtime_id'] == showtime_id else line)
    embed = _card(title, 'Pick a showing, then give one or take one back. Up to 3 for each showing a week.\n\n' + '\n'.join(lines), url)
    embed.set_footer(text=f"This week: {a['give_left']} left to give, {a['take_left']} to take. New ones on Monday.")
    return embed


# ─── Your own settings ────────────────────────────────────────────────────────

def taste_embed(p):
    embed = _card('My taste', 'For you, recommendations and the chatbot go by this. The rest of it (films, directors, what to leave out, who sees it) is on the site.',
                  f'{SITE_URL}/me?tab=settings&page=taste')
    embed.add_field(name='Genres', inline=False, value=', '.join(g['label'] for g in p.get('genres') or []) or 'None picked yet.')
    embed.add_field(name='Bio', inline=False, value=(p['user'].get('bio') or 'Nothing yet.')[:1024])
    return embed


CHECKIN = {'always': 'Films you log check you in on their own.', 'ask': 'Films you log show up when you\'re asked "Did you make it?"',
           'never': "Films you log don't check you in."}


def letterboxd_embed(s):
    """Your Letterboxd, or what connecting it does, and how to bring in all of it."""
    if not s['connected']:
        return _whole_history(_card('Letterboxd', 'Not connected. Once it is, the films in your diary count here, at home or at a theatre, and earn kernels. '
                                                  'Only your public diary is read.'), s)
    name, by, n = s['username'], s.get('set_by'), s.get('at_theatre')
    words = (f"{plain(by['by'])} connected this for you. It counts in {plain(by['club'])} only, until you say it's yours." if by else CHECKIN[s['checkin']])
    if n:
        words += f"\n\n{_films(n)} in your diary {'was' if n == 1 else 'were'} playing here the day you logged {'it' if n == 1 else 'them'}."
    return _whole_history(_card(f'Letterboxd: {name}', words, f'https://letterboxd.com/{name}/'), s)


def _whole_history(embed, s):
    """Onto either: what's in from Letterboxd's own file, or how to bring it in."""
    h, how = s['history'], 'On Letterboxd: Settings, Import & Export, Export your data. Send me the zip it gives you in a DM (press my name, then Message), just as it is.'
    if h['on']:
        some = [f"{_films(h['diary'])} in your diary since {h['since']}"] if h['diary'] else []
        some += [f"{plural(h['films'], 'more film', 'more films') if some else _films(h['films'])} you've seen or rated"] if h['films'] else []
        embed.add_field(name='Your whole history', inline=False, value=f"{' and '.join(some)}. Only you can see it. To bring it up to date, send me a newer zip in a DM.")
    else:
        embed.add_field(name='Your whole history', inline=False, value=f"{how} It's for your own stubs, stats and picks: only you can see it, and nothing gets posted.")
    return embed


def brought_in_embed(said):
    """What came in with the file they sent, a line each (the backend's words)."""
    return _card('Your Letterboxd history', '\n\n'.join(said)[:4000], f'{SITE_URL}/me?tab=stubs')


def everyones_embed(s, n, missing, these):
    """For an admin: how many of the server's `n` people have a Letterboxd connected, and who doesn't. `these`: the ones the form is for."""
    on = len(s['connected'])
    said = [f"{on} of the {n} people in this server {'has' if on == 1 else 'have'} theirs connected. What they log on Letterboxd counts here by itself: stubs, kernels, stats."]
    if missing:
        said += ['', f"**Not yet:** {', '.join(f'**{plain(x)}**' if x in these else plain(x) for x in missing)}"]
        said += ['', "Fill in the usernames you know, up to five at a time. Each of them hears about it the next time they're here, and can say it isn't theirs. "
                     'Or put a button in the channel, and they connect their own.']
    if s['only_they']:
        said += ['', f"{start(number(len(s['only_they'])))} more {'has' if len(s['only_they']) == 1 else 'have'} to do it themselves in `/profile`, you included if yours isn't."]
    return _card('No Letterboxd yet', embeds._short('\n'.join(said), 4000))


def whose_embed(name):
    return _card(f'@{plain(name)}', "Filmlinkd posts about this Letterboxd in the channel, and it isn't connected to anybody here, so its films don't count yet.")


def connect_yours_embed(n):
    """In the channel, with a button: connect your own. `n`: how many have."""
    return _card('Got a Letterboxd?', "Connect it and the films you log count here by themselves: your stubs, kernels and stats, and what gets picked for you. "
                                      f"All it takes is your username. No account, and only your public diary is read.{f' {start(number(n))} of you have already.' if n > 2 else ''}")


def at_theatre_embed(items):
    if not items:
        return _card('Which were at a theatre?', 'Nothing in your diary was playing at your theatres the day you logged it.')
    return _card('Which were at a theatre?', 'These were playing here the day you logged them. Tick the ones you saw at a theatre. The rest count as at home.')


CHANNELS = (('discord', 'Discord DMs'), ('email', 'Email'), ('push', 'Push'))


NOWHERE = {'no_club': "Your club has no Discord server, so there's nothing to choose.",
           'not_linked': "Nothing of yours goes there until your Discord is linked.",
           'not_in_server': "You're not in your club's server, so nothing of yours goes there."}


def in_channel(p):
    """What to call the club's channel: '#movies', or 'Discord' with two of them by different names."""
    return f"#{p['channel']}" if p.get('channel') else 'Discord'


def privacy_embed(p):
    """What people see of you (the backend's privacy.of): the same page as on the site, short."""
    embed = _card('Privacy', 'What people see of you, here and on the site.', f'{SITE_URL}/me?tab=settings&page=privacy')
    embed.add_field(name=f'In {in_channel(p)}', inline=False, value=NOWHERE[p['reason']] if not p['available']
                    else 'I count you there, and never name you. What you post yourself still goes up.' if p['out'] else '\n'.join(map(_chosen, p['choices'])))
    on, off = ([x['label'] for x in p['page'] if x['on'] is lit and not x['needs']] for lit in (True, False))
    embed.add_field(name='On your page on the site', inline=False, value=' '.join(
        [f'{_listed(on)}.', *([f'Not {_low(_listed(off))}.'] if off else [])]) if on else 'Nothing.')
    return embed


def _chosen(c):
    now = dict(map(tuple, c['modes']))[c['value']]
    more = " I only count you, unless you've posted it." if (c['kind'], c['value']) == ('rsvp', 'ask') else ''
    return f"{c['label']}: **{now}{'.' if more else ''}**{more}"


def _listed(labels):
    """'Your stars, stats and movie habits': one "your" for all of them."""
    return both([labels[0], *(x.removeprefix('Your ') if x.startswith('Your ') else _low(x) for x in labels[1:])])


def _low(text):
    return text[:1].lower() + text[1:]


DIGEST = (('off', 'Off', 'Not even in the bell'), ('bell', 'Bell', "A note in the bell when it's up"), ('all', 'Everywhere', "The note, and it's sent to you as well"))


def alert_kinds(s):
    """[(key, label, about, whether it's on)]: which alerts there are, as Settings, Alerts on the site has them. The digest is a choice of three, by itself."""
    out = [(t['key'], t['label'], t['hint'], s['types'][t['key']]) for t in s['types_info'] if t['key'] != 'digest']
    if s.get('letterboxd_watchlist'):
        n = s['letterboxd_watchlist']['films']
        out.insert(1, ('letterboxd', 'Your Letterboxd watchlist too', f"The {plural(n, 'film', 'films')} you brought in count the same", s['letterboxd_watchlist']['alerts']))
    if s.get('zips_quiet') is not None:
        out.append(('zips', 'Your Letterboxd file in a channel', 'A DM if you put the zip where everybody can download it. Once a month at most', not s['zips_quiet']))
    return out


def alert_settings_embed(s):
    """Where your alerts reach you, and which you get."""
    embed = _card('My alerts', 'The same settings as on the site. Every alert also shows in the bell there.', f'{SITE_URL}/me?tab=settings&page=alerts')
    where = [label for key, label in CHANNELS if s['available'].get(key) and s['channels'][key]]
    embed.add_field(name='Where', inline=False, value=', '.join(where) or 'Only the bell on the site.')
    embed.add_field(name='Which', inline=False, value='\n'.join(label for _, label, _, on in alert_kinds(s) if on)[:1024] or 'None.')
    embed.add_field(name='The Monday digest', inline=False, value=next(f'{name}. {about}.' for key, name, about in DIGEST if key == s['digest']))
    if s['stopped']:
        embed.add_field(name='Not by DM, since you stopped those', inline=False, value='\n'.join(x['label'] for x in s['stopped']))
    searches = s.get('searches') or []
    embed.add_field(name=f'Saved searches ({len(searches)})', inline=False, value=embeds.fit_lines(
        [f"[{plain(x['label'])}]({SITE_URL}{x['path']})" for x in searches], 1000) or 'None yet. In `/films`, press Find, pick a kind of film, then Alert me.')
    return embed


# What stopping one kind of DM doesn't stop. (The rest are in the bell on the site, as ever.)
STILL = {'attendance': 'The site still asks.', 'server': '`/setup` says what I need in your server.', 'owner': "It's still in the site's log."}


def dms_embed(s, kind):
    """(One kind of DM, and whether they've stopped it; whether they have). None: there's no such kind for them."""
    names = {**{t['key']: t['label'] for t in s['types_info']}, **{x['key']: x['label'] for x in s['stopped']}}
    if kind not in names and kind not in STILL:
        return None
    off = not s['types'][kind] if kind == 'attendance' else kind in {x['key'] for x in s['stopped']}
    still = STILL.get(kind, 'It still shows in the bell on the site.')
    return _card(names.get(kind, 'These DMs'), f"I won't DM you about this anymore. {still}" if off else "You'll get DMs about this again."), off


def whose_code_embed(r, site):
    """Whose account a code is from, and what a yes does."""
    since = f", there since {datetime.fromisoformat(r['user']['since']).strftime('%B %Y')}" if r['user'].get('since') else ''
    does = (f"Your Discord is linked to **{plain(r['from'])}**'s account on {site} now, and would move to this one." if r.get('from') else
            "Everything you've done here becomes part of it, and that can't be undone.")
    return _card('Is this you?', f"The code is from **{plain(r['user']['name'])}**'s account on {site}{since}.\n\n{does}\n\nIf somebody else gave you the code, stop here.")


def account_embed(p, site):
    """Their account on the site, or that they don't need one."""
    if p.get('site_account'):
        return _card('Account', f"You're **{plain(p['user']['name'])}** on {site}. Signing in there with Discord opens the same account.", f'{SITE_URL}/me')
    return _card('Account', f"You don't need one: everything here works without it. To see it all on the site, sign in there with Discord.\n\n"
                                 f"Had an account on {site} before you used the bot? Get a code there (Settings, beside Discord), and enter it here to join the two.", SITE_URL)
