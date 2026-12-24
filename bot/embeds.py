"""Discord embed builders for the site's bot."""

import os
from datetime import datetime
from zoneinfo import ZoneInfo

import discord

SITE_URL = os.environ.get('SITE_URL', 'https://cinemaclubdc.com')
SITE_NAME = os.environ.get('SITE_NAME') or 'Cinema Club DC'
ET = ZoneInfo('America/New_York')          # a fallback; callers pass the club's clock

AMBER = discord.Colour.from_str('#e8a838')


def at_theatre(color):
    """The strip beside a message about one theatre or one of its showings: the
    theatre's own color, as on the site. Anything wider is AMBER."""
    try:
        return discord.Colour.from_str(color)
    except (TypeError, ValueError, AttributeError):
        return AMBER

MEDALS = ['🥇', '🥈', '🥉']


def _fmt_time(iso):
    dt = datetime.fromisoformat(iso)
    return dt.strftime('%-I:%M %p')


def _fmt_day(iso):
    dt = datetime.fromisoformat(iso)
    return dt.strftime('%a %-m/%-d')


def _image_url(url):
    """Discord rejects an entire embed (400 Bad Request) if a thumbnail/image
    URL isn't a valid absolute http(s) URL. Many scraped poster URLs are
    relative paths or malformed, so drop anything that isn't clearly valid.
    (A 404 on a valid URL is fine — Discord just shows no image.)"""
    if isinstance(url, str):
        url = url.strip()
        if url.startswith(('http://', 'https://')) and ' ' not in url:
            return url
    return None


def plural(n, one, many):
    """'1 category' / '3 categories'."""
    return f"{n} {one if n == 1 else many}"


def medal(place, kernels):
    """🥇🥈🥉 for the top three places (ties share one) — none at 0 kernels."""
    return MEDALS[place - 1] if kernels > 0 and place <= len(MEDALS) else f'{place}.'


def leaderboard_embed(board, by, period, now):
    """/leaderboard: names and numbers, nothing else. Real places (ties share one);
    members who aren't in the server keep theirs, and are only counted."""
    title = {'month': now.strftime('%B'), 'year': str(now.year), 'all': 'All time'}[period]
    embed = discord.Embed(title=f'Kernels · {title}' if by == 'kernels' else title, colour=AMBER, url=f'{SITE_URL}/club?tab=leaderboard')
    rows = board.get('rows') or []
    home = by == 'films' and any(r['theatre'] != r['films'] for r in rows)       # say how many were out, once anyone's weren't
    embed.description = '\n'.join(f"{r['place']}. **{r['user']['name']}** {r[by]}" + (f" ({r['theatre']} at the theatre)" if home else '')
                                  for r in rows[:15]) or ('Nothing yet. Post a ticket, or type “saw Heat at AFI”, and you\'re on it.' if by == 'films'
                                                          else 'Nothing yet. Films, games and polls all earn them.')
    if board.get('hidden'):
        embed.set_footer(text=f"+{board['hidden']} on the site")
    return embed


def short_day(iso):
    """'Sat 10/18'."""
    return datetime.fromisoformat(iso).strftime('%a %-m/%-d')


def map_url(t):
    """A theatre on Google Maps (the theatre page's map link)."""
    from urllib.parse import quote
    where = f"{t['name']}, {t.get('address') or ''}"
    return f'https://www.google.com/maps/search/?api=1&query={quote(where)}'


def drop_embed(event):
    """Rich announcement for a 'new_drop' scrape event."""
    p = event['payload']
    name = p.get('theatre_name') or p.get('theatre_slug', 'A theatre')
    n = p.get('new_showtime_count', 0)
    date_min, date_max = p.get('date_min'), p.get('date_max')

    if p.get('first_scrape'):
        title = f"🎬 Now tracking {name} ({n} showtimes)"
    else:
        title = f"🎬 {name} just dropped {n} new showtimes"

    desc_lines = []
    if date_min and date_max:
        lo, hi = _fmt_day(date_min), _fmt_day(date_max)
        desc_lines.append(f"**{lo} – {hi}**" if lo != hi else f"**{lo}**")

    for m in p.get('movie_summaries', [])[:8]:
        first = _fmt_day(m['first_showtime']) if m.get('first_showtime') else ''
        count = m.get('showtime_count', 0)
        plural = 's' if count != 1 else ''
        desc_lines.append(f"• **{m['title']}** — {count} showing{plural}, from {first}")

    # The payload lists up to 10 films; movie_ids has every film in the drop
    more = len(p.get('movie_ids') or p.get('movie_summaries', [])) - 8
    if more > 0:
        desc_lines.append(f"…and {more} more film{'s' if more != 1 else ''}")

    embed = discord.Embed(
        title=title,
        description='\n'.join(desc_lines)[:4000],
        colour=at_theatre(event.get('theatre_color')),
        url=f"{SITE_URL}/calendar?theatre={p.get('theatre_slug', '')}",
    )
    posters = [_image_url(m.get('poster_url')) for m in p.get('movie_summaries', [])]
    posters = [p for p in posters if p]
    if posters:
        embed.set_thumbnail(url=posters[0])
    embed.set_footer(text=f'{SITE_NAME} — tap the title to open the calendar')
    return embed


def error_message(event):
    p = event['payload']
    name = p.get('theatre_name') or p.get('theatre_slug', 'a theatre')
    return f"⚠️ Scraper trouble at **{name}**: `{(p.get('error') or 'unknown')[:180]}` (I'll keep retrying)"


def actor_ref(name, discord_user_id):
    """@-mention when we know the person's Discord id, else fall back to their
    site display name so unlinked members still get a readable callout."""
    return f"<@{discord_user_id}>" if discord_user_id else f"**{name}**"


def more_on_site(names, on_site=0, extra=0):
    """'Ana, Bo +1 · +2 on the site': `extra` more names that didn't fit, and
    members who aren't in this server, who are only ever counted (the backend
    never sends their names)."""
    text = ', '.join(names) + (f" +{extra}" if extra else '')
    if on_site:
        text += f" · +{on_site} on the site" if text else f"{on_site} on the site"
    return text


def activity_message(event):
    """Plain-text announcement for a site action (currently RSVPs)."""
    if event.get('kind') != 'rsvp':
        return None
    p = event['payload']
    verb = {'going': 'is going to', 'maybe': 'might go to'}.get(p.get('status'), 'RSVP’d to')
    when = ''
    if p.get('start_time'):
        when = ' — ' + datetime.fromisoformat(p['start_time']).strftime('%a %-m/%-d %-I:%M %p')
    theatre = f" at {p['theatre_name']}" if p.get('theatre_name') else ''
    link = f"\n{SITE_URL}/calendar?showtime={p['showtime_id']}" if p.get('showtime_id') else ''
    who = actor_ref(p.get('user_name'), p.get('discord_user_id'))
    return f"🎟️ {who} {verb} **{p.get('movie_title')}**{when}{theatre}.{link}"


def group_showtimes_by_day(showtimes):
    days = {}
    for s in showtimes:
        key = s['start_time'][:10]
        days.setdefault(key, []).append(s)
    return dict(sorted(days.items()))


def _showtime_line(s, include_counts=True):
    theatre = s['theatre'].get('short_name') or s['theatre']['name']
    line = f"`{_fmt_time(s['start_time'])}` **{s['movie']['title']}** @ {theatre}"
    if s.get('format_label'):
        line += f" · {s['format_label']}"
    if s.get('off_sale'):
        line += ' *(off sale, likely sold out)*'
    elif s.get('is_sold_out'):
        line += ' *(sold out)*'
    if include_counts and (s.get('attendees') or s.get('attendees_more')):
        shown = s.get('attendees') or []
        line += f" — 🎟️ {more_on_site([a['name'] for a in shown[:6]], s.get('attendees_more'), max(0, len(shown) - 6))}"
    return line


def showtimes_embed(showtimes, title, empty_text='Nothing on the calendar for that window.'):
    embed = discord.Embed(title=title, colour=AMBER, url=SITE_URL)
    if not showtimes:
        embed.description = empty_text
        return embed

    _day_fields(embed, showtimes)
    return embed


EMBED_ROOM = 5700             # Discord refuses an embed over 6,000 characters in all
MAX_DAYS = 24                 # and 25 fields


def fit_lines(lines, room, more=lambda n: f'+{n} more'):
    """As many whole lines as fit in `room` characters, then how many didn't."""
    kept, used = [], 0
    for i, line in enumerate(lines):
        left = len(lines) - i - 1
        if used + len(line) + 1 + (len(more(left)) + 1 if left else 0) > room:
            return '\n'.join([*kept, more(len(lines) - i)])
        kept.append(line)
        used += len(line) + 1
    return '\n'.join(kept)


def _day_fields(embed, showtimes, days=MAX_DAYS):
    """A field per day, a line per showing, sharing the room an embed has."""
    by_day = list(group_showtimes_by_day(showtimes).items())
    for i, (_, shows) in enumerate(by_day[:days]):
        heading = datetime.fromisoformat(shows[0]['start_time']).strftime('%A %-m/%-d')
        room = (EMBED_ROOM - len(embed)) // (min(len(by_day), days) - i) - len(heading)
        embed.add_field(name=heading, value=fit_lines([_showtime_line(s) for s in shows], min(1000, room)), inline=False)
    if len(by_day) > days:
        embed.set_footer(text=f'And {len(by_day) - days} more days on the site')


def _film_line(row, one_theatre=False):
    """One film on one day: its times at a theatre, or where it's playing."""
    names = [p['name'] for p in row['places']]
    if len(names) == 1:
        times = row['places'][0]['times']
        gone = lambda x: ' *(off sale, likely sold out)*' if x['off_sale'] else ' *(sold out)*' if x['sold_out'] else ''
        marks = {gone(x) for x in times}
        shown = ' '.join(f"`{_fmt_time(x['at'])}`{gone(x) if len(marks) > 1 else ''}" for x in times[:4])
        line = f"{shown}{f' +{len(times) - 4}' if len(times) > 4 else ''} **{row['title']}**" + \
            ('' if one_theatre else f' @ {names[0]}')
        formats = list(dict.fromkeys(x['format'] for x in times if x['format']))
        line += (f" · {', '.join(formats[:2])}" if formats else '') + (marks.pop() if len(marks) == 1 else '')
    else:
        first = min(x['at'] for p in row['places'] for x in p['times'])
        where = ', '.join(names) if len(names) <= 3 else f'{len(names)} theatres'
        line = f"`{_fmt_time(first)}` **{row['title']}** @ {where} ({row['showings']} showings)"
    if row['going'] or row['going_more']:
        line += f" — 🎟️ {more_on_site(row['going'][:6], row['going_more'], max(0, len(row['going']) - 6))}"
    return line


def schedule_embed(week, title, theatre=None):
    """What's on: every day in the window (listings.by_day). A day shows the films
    that fit, in time order, and says how many it left out."""
    days = week['days']
    query = f'&theatres={theatre}' if theatre else ''
    embed = discord.Embed(title=title[:256], colour=at_theatre(week.get('theatre_color')),
                          url=f"{SITE_URL}/calendar{'?' + query[1:] if query else ''}")
    if not days:
        embed.description = 'Nothing on the calendar for that window.'
        return embed
    shown, cut = days[:MAX_DAYS], False
    linked = len(shown) <= 10                                 # a link per day costs too much room beyond that
    fields = []
    room = EMBED_ROOM - len(embed) - 200
    for i, d in enumerate(shown):
        heading = datetime.fromisoformat(d['date']).strftime('%A %-m/%-d')
        link = f"{SITE_URL}/calendar?view=agenda&only=1&date={d['date']}{query}"
        more = lambda n: (f"[+{n} more film{'s' if n != 1 else ''}]({link})" if linked else f"+{n} more film{'s' if n != 1 else ''}")
        space = min(1000, room // (len(shown) - i) - len(heading))
        # As many as fit, best first; then in the order of the day.
        keep, used = [], len(more(d['films'])) + 1
        for row in d['rows']:
            line = _film_line(row, one_theatre=bool(theatre))
            if used + len(line) + 1 > space:
                break
            keep.append((min(x['at'] for p in row['places'] for x in p['times']), line))
            used += len(line) + 1
        lines = [line for _, line in sorted(keep)]
        if len(keep) < d['films']:
            cut = True
            lines.append(more(d['films'] - len(keep)))
        value = '\n'.join(lines)
        room -= len(heading) + len(value)
        fields.append((heading, value))
    for name, value in fields:
        embed.add_field(name=name, value=value, inline=False)
    if cut:
        embed.description = (f"{week['total']:,} showings of {week['films']} films. Shown here: what members want to see, "
                             'then the films with the fewest showings.')
    if len(days) > len(shown):
        embed.set_footer(text=f"And {len(days) - len(shown)} more day{'s' if len(days) - len(shown) != 1 else ''} on the site")
    return embed


def movie_embed(showtimes, movie):
    """Detail card for one movie + its upcoming showtimes."""
    ratings = movie.get('ratings') or []
    bits = []
    if movie.get('release_year'):
        bits.append(str(movie['release_year']))
    if movie.get('director'):
        bits.append(f"dir. {movie['director']}")
    if movie.get('runtime_minutes'):
        bits.append(f"{movie['runtime_minutes']} min")
    if movie.get('content_rating'):
        bits.append(movie['content_rating'])

    desc_parts = []
    if movie.get('tagline'):
        desc_parts.append(f"*{movie['tagline']}*")
    if bits:
        desc_parts.append(' · '.join(bits))
    rating_bits = [f"{r['Source'].replace('Internet Movie Database', 'IMDb')}: {r['Value']}"
                   for r in ratings if isinstance(r, dict) and r.get('Source') and r.get('Value')]
    if movie.get('vote_average'):
        rating_bits.insert(0, f"TMDB: {movie['vote_average']:.1f}")
    if rating_bits:
        desc_parts.append(' · '.join(rating_bits[:4]))
    if movie.get('description'):
        desc_parts.append(movie['description'][:500])

    first_id = showtimes[0]['id'] if showtimes else None
    colors = {s['theatre'].get('color') for s in showtimes}
    embed = discord.Embed(
        title=movie['title'],
        description='\n\n'.join(desc_parts)[:4000],
        colour=at_theatre(colors.pop() if len(colors) == 1 else None),
        url=(f"{SITE_URL}/films/{movie['id']}" if movie.get('id')       # every showing, on the film page
             else f"{SITE_URL}/calendar?showtime={first_id}" if first_id else SITE_URL),
    )
    thumb = _image_url(movie.get('poster_url'))
    if thumb:
        embed.set_thumbnail(url=thumb)

    _day_fields(embed, showtimes, days=10)
    return embed


def watchlist_embed(items, owner_name, window_label=None):
    """A member's watchlist — each movie with its next upcoming showtime."""
    title = f"👀 {owner_name}'s watchlist"
    if window_label:
        title += f" · {window_label}"
    embed = discord.Embed(title=title, colour=AMBER, url=SITE_URL)
    if not items:
        embed.description = ('Nothing on the watchlist for that window.'
                             if window_label else 'Watchlist is empty.')
        return embed

    lines = []
    for it in items[:40]:
        year = f" ({it['year']})" if it.get('year') else ''
        mark = ' 📓' if it.get('source') == 'letterboxd' else ''      # from their Letterboxd watchlist
        st = it.get('next_showtime')
        if st:
            theatre = st['theatre'].get('short_name') or st['theatre']['name']
            when = datetime.fromisoformat(st['start_time']).strftime('%a %-m/%-d %-I:%M %p')
            lines.append(f"• **{it['title']}**{year}{mark} — next: {when} @ {theatre}")
        else:
            lines.append(f"• **{it['title']}**{year}{mark} — *(no upcoming showtimes)*")
    embed.description = '\n'.join(lines)[:4000]
    imported = any(it.get('source') == 'letterboxd' for it in items[:40])
    embed.set_footer(text=f"{'📓 = from Letterboxd · ' if imported else ''}Full watchlist → {SITE_URL}")
    return embed


def profile_embed(profile, own=False):
    """A member's /profile card. `own` adds the prompts for editing it."""
    u = profile['user']
    embed = discord.Embed(title=f"🎬 {u['name']}", colour=AMBER, description=u.get('bio') or None,
                          url=f"{SITE_URL}/people/{u['id']}" if u.get('id') else SITE_URL)
    genres = ', '.join(g['label'] for g in profile.get('genres') or [])
    embed.add_field(name='Favorite genres', inline=False, value=genres or (
        'None yet. Pick some below (and the rest of Your taste on the site); they shape For you (in `/films`) and the chatbot.' if own
        else 'Kept private' if profile.get('taste_hidden') else '—'))
    if u.get('letterboxd_username'):
        handle = u['letterboxd_username']
        embed.add_field(name='Letterboxd', value=f"[{handle}](https://letterboxd.com/{handle}/)")
    embed.add_field(name='Watchlist', value=f"{profile['watchlist_count']} films")
    embed.add_field(name='Going to', value=f"{profile['upcoming_rsvps']} upcoming")
    if profile.get('kernels'):
        embed.add_field(name='Kernels', value=f"🍿 {profile['kernels']['kernels']} ({kernel_parts(profile['kernels'])})")
    avatar = _image_url(u.get('avatar_url'))
    if avatar:
        embed.set_thumbnail(url=avatar)
    if own and not profile.get('site_account'):
        embed.set_footer(text=f"Optional: sign in at {SITE_URL} with Discord to see it all on the calendar.")
    elif not own:
        embed.set_footer(text='Stubs, watchlist, compare and give kernels: the buttons below')
    return embed


# ─── Letterboxd and Edit member (features/members.py) ─────────────────────────

ROLES = (('viewer', 'Read-only', "Sees the club; can't RSVP, vote or comment"), ('member', 'Member', 'RSVP, vote, comment, react, share'),
         ('organizer', 'Organizer', "Member + runs polls, the club's theatres and games, and join requests"),
         ('admin', 'Admin', "Organizer + the club's details, invites, roles and members"))       # as the site says it (roles.js)
CHECKIN = {'always': 'Films you log check you in on their own.', 'ask': 'Films you log show up when you\'re asked "Did you make it?"',
           'never': "Films you log don't check you in."}


def when_short(iso):
    return datetime.fromisoformat(iso).strftime('%a, %b %-d, %-I:%M %p')


def letterboxd_embed(s):
    """/letterboxd: yours, or how to connect it."""
    if not s['connected']:
        return discord.Embed(title='Letterboxd', colour=AMBER, description=(
            'Not connected. Once it is, the films in your diary count here, at home or at a theatre, for the kernels. '
            'Only your public diary is read.\n\nTap the button, or `/letterboxd username:yours`.'))
    name = s['username']
    embed = discord.Embed(title=f'Letterboxd: {name}', colour=AMBER, url=f'https://letterboxd.com/{name}/')
    by = s.get('set_by')
    embed.description = (f"{by['by']} connected this for you. It counts in {by['club']} only, until you say it's yours." if by
                         else CHECKIN[s['checkin']])
    if s.get('at_theatre'):
        n = s['at_theatre']
        embed.description += f"\n\n{n} film{'' if n == 1 else 's'} in your diary {'was' if n == 1 else 'were'} playing here the day you logged {'it' if n == 1 else 'them'}."
    return embed


def edit_member_embed(d):
    """A member as their club's admin can edit them."""
    embed = discord.Embed(title=f"Edit {d['name']}", colour=AMBER,
                          url=f"{SITE_URL}/people/{d['id']}" if d['id'] else None)
    if d['club_name']:
        embed.description = f"Their own name is {d['own_name']}."
    lb = d['letterboxd']
    embed.add_field(name='Letterboxd', value=(f"[{lb['username']}](https://letterboxd.com/{lb['username']}/)"
                                              + ('' if lb['connected'] else ' (not connected)')
                                              + (' · set by an admin' if lb['by_admin'] else '')) if lb
                    else 'Not connected' if d['can_connect'] else 'Not connected here (only they can connect one now)')
    embed.add_field(name='Role', value=next(label for key, label, _ in ROLES if key == d['role']))
    embed.add_field(name='Kernels here', value=f"🍿 {d['kernels']}")
    seen = [w for w in all_watched(d['watches'], d['films']) if not w.get('taken_off')]
    embed.add_field(name='Last seen', inline=False, value='\n'.join(
        f"{w['title']} · {watched_when(w)}" for w in seen[:5])[:1024] or 'Nothing yet')
    if d['log']:
        embed.add_field(name='Changes', inline=False, value='\n'.join(
            (f"~~{e['text']}~~ {e['undone']}" if e['undone'] else f"{e['text']} · {e['by']}") for e in d['log'][:6])[:1024])
    embed.set_footer(text='They see every change you make here, and who made it.')
    return embed


def news_embed(items):
    """What club admins changed for you since you were last told. Only you see it."""
    return discord.Embed(title='Changed for you', colour=AMBER, url=f'{SITE_URL}/me?tab=settings#settings-changes',
                         description='\n\n'.join(f"**{i['headline']}**" + (f"\n{i['detail']}" if i['detail'] else '')
                                                 for i in items)[:4000])


def compare_embed(data, limit=5):
    """Compare, on someone's /profile: where the two of you line up, to plan outings together."""
    name = data.get('name', 'them')
    embed = discord.Embed(title=f"🤝 You & {name}", colour=AMBER,
                          url=f"{SITE_URL}/people/{data['user_id']}" if data.get('user_id') else SITE_URL)

    def next_line(item):
        nxt = item.get('next')
        return (f"**{item['movie']['title']}** — next: {_when(nxt['start_time'])} @ {nxt['theatre']}"
                if nxt else f"**{item['movie']['title']}** — no showings yet")

    sections = [
        ('🎯 You both want to see', [next_line(i) for i in data.get('both_want', [])]),
        ('🎟️ You\'re both going', [_screening(i) for i in data.get('both_going', [])]),
        (f"👀 {name}'s going to something on your watchlist", [_screening(i) for i in data.get('they_go_you_want', [])]),
        (f"📣 You're going to something on {name}'s watchlist", [_screening(i) for i in data.get('you_go_they_want', [])]),
        ('🍿 Seen together', [f"**{i['title']}** — {datetime.fromisoformat(i['start_time']).strftime('%b %-d, %Y')}"
                             for i in data.get('seen_together', [])]),
    ]
    for title, lines in sections:
        _add_field(embed, title[:256], lines, limit=limit)
    t = data.get('taste')                                    # R13: only when they show their taste
    if t and t.get('score') is not None:
        shared = ', '.join(t['shared'][:6])
        embed.add_field(name=f"🎨 Taste match: {t['score']}%", inline=False,
                        value=f"You both love {shared}"[:1024] if shared else 'Nothing in common yet.')
    if not embed.fields:
        embed.description = "Nothing lines up yet. In `/films`, put what you want to see on your watchlist, and say what you're going to."
    embed.set_footer(text='Their profile on the site has the full picture')
    return embed


HISTORY_MARKS = {'went': '✅', 'going': '🎟️', 'missed': '❌'}


def all_watched(screenings, films):
    """Screenings and films watched anywhere else, in one list, newest first."""
    return sorted([*screenings, *films], key=lambda i: i.get('start_time') or i['seen_on'] + 'T12', reverse=True)


def plain(text):
    """What a member typed (a theatre's name), as they typed it: no links or bold."""
    return discord.utils.escape_markdown(text or '')


def _where(film):
    return plain(film['theatre']) or {'home': 'at home', 'theatre': 'at a theatre'}.get(film['place'])


def watched_when(i):
    """'Sat, Dec 12, 7:00 PM · AFI', or 'Dec 12 · at home' for a film from anywhere else."""
    if i.get('start_time'):
        return f"{when_short(i['start_time'])} · {i['theatre']}"
    return ' · '.join(p for p in (datetime.fromisoformat(i['seen_on']).strftime('%b %-d'), _where(i), i['format_label']) if p)


def film_embed(f):
    """Fix this film: what's down for it now."""
    title = f['title'] + (f" ({f['year']})" if f['year'] else '')
    if f['off']:
        return discord.Embed(title=title, colour=AMBER, description='Off your stubs, so it doesn’t count. Say where it was to put it back.')
    at = next((s for s in f['options'] if s['showtime_id'] == f['showtime_id']), None)
    embed = discord.Embed(title=title, colour=AMBER,
                          description=watched_when(at or f) if at or _where(f) else f"{watched_when(f)} · where was it?")
    if _image_url(f.get('poster_url')):
        embed.set_thumbnail(url=_image_url(f['poster_url']))
    embed.set_footer(text='Only you see this. Each choice saves at once.')
    return embed


def history_embed(data, limit=15, check_in=False, typed=False):
    """Stubs on /profile, and My stubs on /cinemabot: what someone saw, newest
    first (your own also lists the ones you missed). `check_in`: Went /
    Didn't go buttons are underneath. `typed`: films people type about in the channel count."""
    items, films = data.get('items') or [], [f for f in data.get('films') or [] if not f.get('taken_off')]
    you = data.get('own')
    embed = discord.Embed(title='🎞️ Your stubs' if you else f"🎞️ {data.get('name', 'Someone')}'s stubs",
                          colour=AMBER)
    if not items and not films:
        embed.description = ('Nothing here yet. RSVP to a screening, then check in (**Went**) afterwards, or '
                             + ('say so in the channel: “saw Heat at AFI last night”.' if typed else 'add a film on the site.')
                             if you else 'Nothing here yet.')
        return embed
    lines, c = [], data.get('counts')
    if c and c['films']:                                                 # the year's number first, as on the site
        lines.append(', '.join([f"**{plural(c['films'], 'film', 'films')} in {c['year']}**"] + ([f"{c['top']['visits']} at {c['top']['name']}"] if c['top'] else [])) + '\n')
    for i in all_watched(items, films)[:limit]:
        if not i.get('start_time'):
            lines.append(f"{'🏠' if i['place'] == 'home' else '✅'} **{i['title']}** · {watched_when(i)}")
            continue
        fmt = f" · {i['format_label']}" if i.get('format_label') else ''
        day = datetime.fromisoformat(i['start_time']).strftime('%b %-d, %Y')
        lines.append(f"{HISTORY_MARKS.get(i['status'], '🎟️')} **{i['title']}** — {day} @ {i['theatre']}{fmt}")
    if len(items) + len(films) > limit:
        lines.append(f"…and {len(items) + len(films) - limit} more on the site")
    if check_in:
        lines.append('\nDid you make it to the 🎟️ ones? Check in below to keep your stubs and kernels right.')
    embed.description = '\n'.join(lines)[:4096]
    poster = next((url for i in all_watched(items, films) if (url := _image_url(i.get('poster_url')))), None)        # the newest film's that has one
    if poster:
        embed.set_thumbnail(url=poster)
    seen = sum(1 for i in items if i['status'] != 'missed')
    embed.set_footer(text=f"{plural(seen, 'screening', 'screenings')}" + (f" · {plural(len(films), 'other film', 'other films')}" if films else '') + " · ✅ checked in · 🎟️ RSVP'd going"
                          + (' · ❌ missed' if you else ''))
    return embed


def _when(iso):
    return f"{_fmt_day(iso)} {_fmt_time(iso)}"


def _screening(item, after_title=''):
    """'**TITLE** — Sat 10/10 9:00 PM @ AFI · 70mm'"""
    fmt = f" · {item['format_label']}" if item.get('format_label') else ''
    return f"**{item['title']}**{after_title} — {_when(item['start_time'])} @ {item['theatre']}{fmt}"


def _add_field(embed, name, lines, limit=10):
    """Add a field with as many lines as fit Discord's 1,024-character cap."""
    out, used = [], 0
    for i, line in enumerate(lines):
        if i == limit or used + len(line) > 980:
            out.append(f"…and {len(lines) - i} more")
            break
        out.append(line)
        used += len(line) + 1
    if out:
        embed.add_field(name=name, value='\n'.join(out)[:1024], inline=False)


def _short_when(iso):
    return datetime.fromisoformat(iso).strftime('%a %-m/%-d %-I:%M %p').replace(':00 ', ' ')


def _names(names, limit=3, more=0):
    """A few names, then '+N', then members on the site (counted only)."""
    return more_on_site(names[:limit], more, max(0, len(names) - limit))


def digest_message(digest, tag_watchers=False):
    """The weekly digest as (content, embed, tagged_watchlist_ids, plan_picks).

    Short by design: each section is capped (the backend already trims and
    de-duplicates films across sections), empty ones are skipped, and schedule
    drops are one footer line. @mentions inside an embed don't notify anyone,
    so when tag_watchers is set (the scheduled Monday post) the people to ping
    go in `content` — only for films they haven't been tagged about in two
    weeks. plan_picks are the "make plans" screenings, for Going buttons."""
    group_name = digest.get('group_name') or SITE_NAME
    embed = discord.Embed(title=f"🍿 This week at the movies — {group_name}",
                          colour=AMBER, url=f'{SITE_URL}/calendar')

    def line(item, extra=''):
        fmt = f" · {item['format_label']}" if item.get('format_label') else ''
        return f"**{item['title']}** — {_short_when(item['start_time'])} @ {item['theatre']}{fmt}{extra}"

    going = digest.get('whos_going', [])
    if going:
        lines = [line(s, f" — {_names(s['going'], more=s.get('going_more', 0))}") for s in going[:5]]
        if len(going) > 5:
            lines.append(f"+{len(going) - 5} more in `/films`: What's on")
        embed.add_field(name="🎟️ Who's going", value='\n'.join(lines)[:1024], inline=False)

    plans = digest.get('plans', [])
    if plans:
        _add_field(embed, '🤝 Make plans (nobody’s going yet)',
                   [f"**{p['title']}** — {_names(p['wanters'], 2, p.get('wanters_more', 0))} want to see it · next "
                    f"{_short_when(p['start_time'])} @ {p['theatre']}" for p in plans])
    _add_field(embed, '💎 Rare this week',      # the reasons already name the print format
               [f"**{r['title']}** — {_short_when(r['start_time'])} @ {r['theatre']}"
                + (f" · {' · '.join(r['reasons'])}" if r.get('reasons') else '')
                for r in digest.get('rare', [])])
    _add_field(embed, '🆕 Opening this week',
               [f"**{o['title']}** — from {_short_when(o['start_time'])} @ {o['theatre']}"
                + (f" (+{o['theatres'] - 1} more)" if o.get('theatres', 1) > 1 else '')
                for o in digest.get('opening', [])])
    _add_field(embed, '⏳ Last chance', [line(x, ' · last showing') for x in digest.get('last_chance', [])])

    tagged, pings, lines = [], {}, []
    for item in digest.get('watchlist', []):
        names = []
        if tag_watchers:                         # not named here, but marked (and emailed) all the same
            tagged += item.get('quiet_ids') or []
        for w in item['watchers']:
            if tag_watchers and w['fresh']:
                tagged.append(w['watchlist_id'])
                if w.get('discord_user_id'):
                    pings.setdefault(w['discord_user_id'], []).append(item['title'])
            names.append(f"<@{w['discord_user_id']}>" if w.get('discord_user_id') else w['name'])
        if not item.get('planned') and (names or item.get('more')):   # planned: already under "Make plans"
            lines.append(f"**{item['title']}** — {more_on_site(names, item.get('more', 0))}")
    _add_field(embed, '👀 On your watchlists', lines, limit=5)

    polls = digest.get('open_polls', [])
    if polls:
        embed.add_field(name='🗳️ Polls', inline=False,
                        value=(' · '.join(f"**{p['title']}**" for p in polls[:3]) + '. Vote with `/poll vote`')[:1024])

    recap = digest.get('recap') or {}
    bits = []
    if recap.get('checkins'):
        top = recap.get('top_film')
        bits.append(f"{recap['checkins']} check-in{'s' if recap['checkins'] != 1 else ''} across "
                    f"{recap['films']} film{'s' if recap['films'] != 1 else ''}"
                    + (f" (most: {top['title']} ×{top['count']})" if top else ''))
    if recap.get('discussed'):
        d = recap['discussed']
        title = f"[{d['title']}]({d['url']})" if d.get('url') else d['title']
        bits.append(f"most talked about: {title} ({d['comments']} comments)")
    if recap.get('poll'):
        p = recap['poll']
        bits.append(f"🏆 {p['title']}: {p['winner'] or 'a member on the site'} ({p['kernels']} 🍿)")
    if bits:
        embed.add_field(name='📊 Last week', value=' · '.join(bits)[:1024], inline=False)

    if not embed.fields:
        embed.description = 'A quiet week. Nothing on the calendar yet.'
    drops = digest.get('new_on_calendar') or []
    new_line = ('New on the calendar: ' + ' · '.join(f"{d['theatre']} +{d['showtimes']}" for d in drops[:5]) + '\n') \
        if drops else ''
    embed.set_footer(text=f"{new_line}Full calendar → {SITE_URL}/calendar")

    content = None
    if pings:
        content = '👀 **On your watchlists this week:**\n' + '\n'.join(
            f"<@{uid}> — {', '.join(titles)}" for uid, titles in pings.items())
        content = content[:2000]
    return content, embed, tagged, plans


# ─── Polls (/poll vote ballots and #movies posts) ─────────────────────────────

POLL_TIERS = {1: 'Hunch', 2: 'Likely', 3: '🔒 Lock'}          # poll_rules.TIERS, as a pick's confidence is kept


def _sheet(embed, sheet):
    """A question's pictures (poll_sheets.py: made by the site, at its public address)."""
    if sheet:
        embed.set_image(url=f'{SITE_URL}{sheet}')


def answer_text(o):
    """An answer, with the line under it: "Emily Blunt (Disclosure Day)"."""
    return f"{o['text']} ({o['detail']})" if o.get('detail') else o['text']


def closes_line(closes_at):
    """"Voting closes <time> (<in 2 hours>)" — Discord shows it in each reader's own time."""
    if not closes_at:
        return ''
    ts = int(datetime.fromisoformat(closes_at).timestamp())
    return f"Voting closes <t:{ts}:f> (<t:{ts}:R>)"


def _pct(count, total):
    return f"{round(100 * count / total)}%" if total else '0%'


def _pick_line(cat, mode, rules):
    """The member's current pick(s) for a category, as one line."""
    names = {o['id']: o['text'] for o in cat['options']}
    picks = cat['picks']
    if not picks:
        return '*No pick yet*'
    if mode == 'ranked':
        return '  '.join(f"**{p['rank']}.** {names.get(p['option_id'], '?')}" for p in picks)
    p = picks[0]
    tier = min(max(p.get('confidence') or 1, 1), 3)
    stake = (f" · {p['confidence']} 🍿" if mode == 'confidence'
             else f" · {POLL_TIERS[tier]} ({rules['points'][tier - 1]} 🍿)" if mode == 'tiers' else '')
    return f"**{names.get(p['option_id'], '?')}**{stake}"


def ballot_embed(ballot, idx, note=None):
    """One category of a /poll vote ballot. Open polls show your pick and (once
    you've picked) the split; closed ones show the split; answers members can
    see (all at once when scored, or one by one in a live poll) mark the
    winner, ✅/❌ on your picks, and the kernels they earned."""
    poll, cats = ballot['poll'], ballot['categories']
    cat = cats[idx]
    mode, status = poll['scoring_mode'], poll['status']
    picked = {p['option_id'] for p in cat['picks']}
    lines = [f"### {cat['title']}", f"Category {idx + 1} of {len(cats)}"]
    if status == 'open':
        lines[-1] += f" · **{ballot['answered']}/{len(cats)} answered**"
        if locks_left(poll) is not None:
            lines[-1] += f" · 🔒 {locks_left(poll)} of {poll['rules']['locks']} Locks left"
        lines.append(f"Your pick: {_pick_line(cat, mode, poll.get('rules') or {})}")
        if cat.get('locked'):
            lines.append("🔒 *This one's answer is in, so picks are locked.*")
    number = {o['id']: f'`{i}` ' for i, o in enumerate(cat['options'], 1)} if cat.get('sheet') else {}      # as on the picture
    if 'split' in cat:
        win = cat.get('correct_option_id')
        rows = []
        for o in sorted(cat['options'], key=lambda o: -cat['split'].get(str(o['id']), 0)):
            n = cat['split'].get(str(o['id']), 0)
            mark = '🏆 ' if o['id'] == win else ''
            if o['id'] in picked:
                mark += '✅ ' if win and o['id'] == win else '❌ ' if win else '👉 '
            rows.append(f"{number.get(o['id'], '')}{mark}{answer_text(o)}: {_pct(n, cat['voters'])}")
        header = f"**How everyone voted** ({cat['voters']} {'vote' if cat['voters'] == 1 else 'votes'})"
        lines += ['', header] + rows[:15]
    elif status == 'open':
        if number:
            lines += ['', *(f"{number[o['id']]}{answer_text(o)}" for o in cat['options'])]
        lines += ['', '*Pick yours to see how everyone voted.*']
    if cat.get('kernels') is not None:
        lines.append(f"\nYou earned **{cat['kernels']:+d} 🍿** here")
    if note:
        lines += ['', note]

    if status == 'open' and poll.get('closes_at'):
        lines += ['', closes_line(poll['closes_at'])]

    state = {'open': '🗳️', 'closed': '🔒', 'scored': '🏆'}.get(status, '🗳️')
    embed = discord.Embed(title=f"{state} {poll['title']}"[:256], colour=AMBER,
                          description='\n'.join(lines)[:4000], url=f"{SITE_URL}/polls/{poll['id']}")
    score = ballot.get('score')
    if score:
        so_far = '' if status == 'scored' else f" · so far ({ballot.get('decided', 0)} of {len(cats)} decided)"
        embed.add_field(name='Your result' if status == 'scored' else 'Your score', inline=False,
                        value=f"**{score['kernels']} 🍿** · {score['correct']} of {score['total']} right · "
                              f"#{score['place']} of {score['of']}{so_far}")
    live = poll.get('reveal') == 'live' and mode != 'none'
    footer = {'open': 'Picks save as you go. Finish any time, here or on the site.'
                      + (' Answers show as they come in.' if live else ''),
              'closed': 'Voting has closed. ' + ('Answers show as they come in.' if live else 'Results come once it’s scored.'),
              'scored': 'Final results.'}.get(status, '')
    embed.set_footer(text=f"{poll.get('how') or ''} {footer}".strip() if status == 'open' else footer)
    _sheet(embed, cat.get('sheet'))
    return embed


def locks_left(poll):
    """How many more picks this member can call a Lock (None: no limit, or not that kind of poll)."""
    limit = (poll.get('rules') or {}).get('locks')
    return None if poll.get('scoring_mode') != 'tiers' or limit is None else max(0, limit - (poll.get('locks_used') or 0))


def poll_opened_embed(p):
    embed = discord.Embed(title=f"🗳️ New poll: {p['title']}"[:256], colour=AMBER, url=f"{SITE_URL}/polls/{p['poll_id']}")
    by = f" · from {p['creator']}" if p.get('creator') else ''
    n = p.get('categories', 0)
    live = ' · answers show as they come in' if p.get('reveal') == 'live' and p.get('scoring_mode') != 'none' else ''
    deadline = f"\n{closes_line(p['closes_at'])}" if p.get('closes_at') else ''
    private = 'private until each answer is in' if live else 'private'
    embed.description = (f"{plural(n, 'category', 'categories')}{by}{live}\n{p.get('how') or ''}"
                         f"{deadline}\n\nTap **Vote**: your ballot is {private}, and picks save as you go.")
    _sheet(embed, p.get('sheet'))
    _live_standings(embed, p)
    return embed


def _live_standings(embed, p):
    """A live poll's announcement keeps its standings as answers come in (names only, never pings)."""
    if not p.get('decided'):
        return
    who = lambda t: f"**{t['name']}**" if t.get('name') else '*a member on the site*'
    rows = [f"{MEDALS[i]} {who(t)}: {t['kernels']} 🍿" for i, t in enumerate(p.get('live_top') or [])]
    embed.add_field(name=f"Live standings · {p['decided']} of {p.get('categories', 0)} decided", inline=False,
                    value='\n'.join(rows) or 'Nobody picked those yet.')


POLL_STATUS = {'open': 'Voting is open', 'closed': 'Voting is closed', 'scored': 'Finalized'}


def poll_answers_embed(a, idx, note=None):
    """Marking a poll's answers (whoever runs it): one question, its answers
    with how many picked each, the one set so far."""
    poll, cats = a['poll'], a['categories']
    cat = cats[idx]
    number = lambda i: f'`{i}` ' if cat.get('sheet') else ''
    rows = [f"{number(i)}{'✅' if cat['answer'] == o['id'] else '▫️'} {answer_text(o)} · {plural(o['picks'], 'pick', 'picks')}"
            for i, o in enumerate(cat['options'][:24], 1)]
    if len(cat['options']) > 24:
        rows.append(f"…and {len(cat['options']) - 24} more (set those on the site)")
    when = ('Members see each answer as you set it, and the question locks.' if poll['live']
            else 'Members see the answers when you finalize.' if poll['scoring_mode'] != 'none' else 'A plain vote: no right answers.')
    embed = discord.Embed(title=f"🛠️ {poll['title']}"[:256], colour=AMBER, url=f"{SITE_URL}/polls/{poll['id']}",
                          description='\n'.join([f"**{cat['title']}**", *rows, '', when, *([note] if note else [])])[:4000])
    embed.set_footer(text=f"Question {idx + 1} of {len(cats)} · {a['decided']} answered · {POLL_STATUS.get(poll['status'], '')}")
    _sheet(embed, cat.get('sheet'))
    return embed


def _called(people, sign):
    """"Ben +4, Ana +2, and 2 on the site": who got it (or missed), names only."""
    points = lambda p: f" {p['kernels']:+d}" if p['kernels'] else ''
    named = [f"**{p['name']}**{points(p)}" for p in people if p.get('name')]
    more = len(people) - len(named[:25])
    return f"{sign} {', '.join(named[:25])}" + (f"{' and ' if named else ''}{more} {'more' if named else 'on the site'}" if more else '')


def poll_call_embed(p):
    """A live poll's answer as it's set, posted as a reply under the poll
    (app.poll_call_payload): the winner, who got it, who missed. The standings
    come with it only when the lead just changed, and at the end."""
    head = '🔁' if p.get('changed') else '📣'
    embed = discord.Embed(title=f"{head} {p['question']}: {p['answer']}"[:256], colour=AMBER, url=f"{SITE_URL}/polls/{p['poll_id']}")
    right, missed = p.get('right') or [], p.get('missed') or []
    lines = [p['detail']] if p.get('detail') else []
    lines.append(_called(right, '✅') if right else '✅ Nobody')
    if missed:
        lines.append(_called(missed, '❌'))
    embed.description = '\n'.join(lines)[:4000]
    who = lambda t: f"**{t['name']}**" if t.get('name') else 'a member on the site'
    if p.get('top'):
        embed.add_field(name='Final standings' if p['decided'] == p['of'] else 'Standings', inline=False,
                        value='\n'.join(f"{MEDALS[i]} {who(t)}: {t['kernels']} 🍿" for i, t in enumerate(p['top'])))
    embed.set_footer(text=f"{p['title'][:180]} · {p['decided']} of {p['of']}")
    if _image_url(p.get('picture')):
        embed.set_image(url=p['picture'])
    return embed


def poll_results_embed(p):
    embed = discord.Embed(title=f"🏆 Results: {p['title']}"[:256], colour=AMBER, url=f"{SITE_URL}/polls/{p['poll_id']}")
    top = p.get('top') or []
    if not top:
        embed.description = 'Scored, but nobody voted this time.'
        return embed
    lines = [f"{MEDALS[i]} {actor_ref(t['name'], t.get('discord_user_id')) if t.get('name') else '*a member on the site*'}"
             f": **{t['kernels']} 🍿** ({t['correct']} right)" for i, t in enumerate(top)]
    voters = p.get('voters', len(top))
    embed.description = '\n'.join(lines) + f"\n\n{voters} {'member' if voters == 1 else 'members'} voted · " \
                                           f"see your own picks with `/poll vote`"
    won, rows = p.get('winners') or [], []
    for w in won:
        row = f"**{w['question']}:** {w['answer']}"
        if sum(len(r) + 1 for r in rows) + len(row) > 3000:
            rows.append(f'and {len(won) - len(rows)} more on the site')
            break
        rows.append(row)
    if len(won) > 1:
        embed.description += '\n\n' + '\n'.join(rows)
    _sheet(embed, p.get('sheet'))
    return embed


# ─── Screening discussion threads ─────────────────────────────────────────────

def thread_name(card):
    """'SIRÂT · Thu 10/8 9:05 PM · AFI' (Discord's limit is 100)."""
    when = datetime.fromisoformat(card['start_time']).strftime('%a %-m/%-d %-I:%M %p')
    return f"{card['title']} · {when} · {card['theatre_short']}"[:100]


def _people(people, limit=10, on_site=0):
    names = [f"<@{p['discord_user_id']}>" if p.get('discord_user_id') else p['name'] for p in people[:limit]]
    return more_on_site(names, on_site, max(0, len(people) - limit))


def thread_card_embed(card):
    """The #movies post a screening's thread hangs off. Mentions inside an
    embed never notify anyone."""
    when = datetime.fromisoformat(card['start_time']).strftime('%a, %b %-d · %-I:%M %p')
    fmt = f" · {card['format_label']}" if card.get('format_label') else ''
    lines = [f"{when} · {card['theatre']}{fmt}"]
    who = []
    if card.get('going') or card.get('going_more'):
        who.append(f"**Going:** {_people(card.get('going') or [], on_site=card.get('going_more', 0))}")
    if card.get('maybe') or card.get('maybe_more'):
        who.append(f"**Maybe:** {_people(card.get('maybe') or [], on_site=card.get('maybe_more', 0))}")
    lines.append(' · '.join(who) if who else '*Nobody has RSVP’d yet.*')
    lines.append('-# Discuss in the thread below. Comments here and on the site stay in sync.')
    embed = discord.Embed(title=card['title'][:256], url=f"{SITE_URL}{card['site_path']}",
                          description='\n'.join(lines), colour=at_theatre(card.get('theatre_color')))
    if card.get('poster_url'):
        embed.set_thumbnail(url=card['poster_url'])
    return embed


def backfill_intro(total, shown, site_path):
    link = f"[full discussion]({SITE_URL}{site_path})"
    if total > shown:
        return f"-# Earlier on the site · {total} comments, the last {shown} below · {link}"
    return f"-# Earlier on the site · {total} {'comment' if total == 1 else 'comments'}"


def backfilled_comment(item, zone=ET):
    """A copied site comment: its text, then when it was really written (the club's day)."""
    day = datetime.fromisoformat(item['created_at']).astimezone(zone).strftime('%b %-d')
    return f"{item['body'][:1950]}\n-# {day} · on the site"


# ─── Discover: Find, in /films ───────────────────────────────────────────────

def film_title(movie):
    return f"{movie['title']} ({movie['year']})" if movie.get('year') else movie['title']


def _next_line(card):
    nxt = card['next']
    bits = [f"{_fmt_day(nxt['start_time'])} {_fmt_time(nxt['start_time'])}", nxt['theatre']]
    if nxt.get('format_label'):
        bits.append(nxt['format_label'])
    more = card.get('showings', 1) - 1
    return ' · '.join(bits) + (f"  (+{more} more)" if more > 0 else '')


def _reasons(card):
    """Why it's notable, minus the year (already in the title)."""
    year = str(card['movie'].get('year') or '')
    return [str(r) for r in card.get('reasons') or [] if str(r) != year]


def _club_bits(club):
    bits = []
    if club.get('you_going'):
        bits.append("you're going")
    if club.get('going'):
        bits.append(f"🎟️ {club['going']} going")
    if club.get('wanted'):
        bits.append(f"⭐ {club['wanted']} want it")
    return bits


def find_embed(result):
    """Find: a short list of films of one kind, linking to the same Browse view."""
    films, total = result['films'], result['total']
    embed = discord.Embed(title=f"🔎 {result['label']}"[:256], colour=AMBER,
                          url=f"{SITE_URL}{result['browse_path']}")
    if not films:
        embed.description = 'Nothing matches that right now. Try more days, or fewer filters.'
        return embed
    lines = []
    for c in films:
        m = c['movie']
        extra = [f"*{' · '.join(_reasons(c))}*"] if _reasons(c) else []
        extra += _club_bits(c.get('club') or {})
        lines.append(f"**[{film_title(m)}]({SITE_URL}/films/{m['id']})**\n{_next_line(c)}"
                     + (f"\n{' · '.join(extra)}" if extra else ''))
    embed.description = '\n\n'.join(lines)[:4000]
    thumb = _image_url(films[0]['movie'].get('poster_url'))
    if thumb:
        embed.set_thumbnail(url=thumb)
    shown = len(films)
    embed.set_footer(text=f"{total} film{'s' if total != 1 else ''} match"
                          + (f" · showing {shown}" if total > shown else '')
                          + ' · pick one below for showtimes')
    return embed


def foryou_embed(result):
    """For you (R13): your picks, each with why — the site's shelf."""
    films, total, when = result['films'], result['total'], FIND_WHEN.get(result.get('when'), 'in the next two weeks')
    embed = discord.Embed(title='✨ For you', colour=AMBER, url=f"{SITE_URL}{result['browse_path']}")
    if not films:
        embed.description = (f"Nothing for you {when} yet. Theatres add films every week."
                             if result.get('taste_set') else
                             "Tell us what you like and this fills with films for you: pick genres with `/profile`, "
                             f"or set favorite films, people and theatres in Your taste on the site: {SITE_URL}/me?tab=settings#settings-taste")
        return embed
    lines = []
    for c in films:
        m = c['movie']
        why = ' · '.join(_reasons(c))
        lines.append(f"**[{film_title(m)}]({SITE_URL}/films/{m['id']})**\n{_next_line(c)}" + (f"\n*{why}*" if why else ''))
    embed.description = '\n\n'.join(lines)[:4000]
    thumb = _image_url(films[0]['movie'].get('poster_url'))
    if thumb:
        embed.set_thumbnail(url=thumb)
    embed.set_footer(text=f"{total} for you {when}" + (f" · showing {len(films)}" if total > len(films) else '')
                          + ' · pick one below for showtimes')
    return embed


FIND_WHEN = {'tonight': 'tonight', 'tomorrow': 'tomorrow', 'weekend': 'this weekend',
             'week': 'this week', '2weeks': 'in the next two weeks', 'month': 'this month'}


def surprise_embed(pick, asked_when=None, spun_by=None):
    """Surprise me: one film, why it was picked, and its next showing."""
    m = pick['movie']
    meta = [b for b in (f"dir. {m['director']}" if m.get('director') else None,
                        f"{m['runtime']} min" if m.get('runtime') else None,
                        ', '.join(g.title() for g in (m.get('genres') or [])[:3]) or None) if b]
    lines = []
    if asked_when and pick.get('when') != asked_when:
        lines.append(f"*Nothing left {FIND_WHEN.get(asked_when, asked_when)}, so here's one from this week.*")
    if meta:
        lines.append(' · '.join(meta))
    lines.append(f"**Next:** {_next_line(pick)}")
    why = _reasons(pick) + _club_bits(pick.get('club') or {})
    if why:
        lines.append(f"**Why:** {' · '.join(why)}")
    embed = discord.Embed(title=f"🎲 {film_title(m)}"[:256], description='\n'.join(lines)[:4000],
                          colour=AMBER, url=f"{SITE_URL}/films/{m['id']}")
    poster, backdrop = _image_url(m.get('poster_url')), _image_url(m.get('backdrop_url'))
    if backdrop:
        embed.set_image(url=backdrop)
        if poster:
            embed.set_thumbnail(url=poster)
    elif poster:
        embed.set_thumbnail(url=poster)
    embed.set_footer(text=(f"Spun by {spun_by} · " if spun_by else '') + 'Spin again for another pick')
    return embed


# ─── Shared from the site (R3d) ───────────────────────────────────────────────
# Members choose what goes to #movies; these never @-ping (plain names).

def _show_when(item):
    dt = datetime.fromisoformat(item['start_time'])
    fmt = f" · {item['format_label']}" if item.get('format_label') else ''
    return f"{dt.strftime('%a %-m/%-d %-I:%M %p')} · {item['theatre']}{fmt}"


def rsvp_share_message(d):
    """'🎟️ **Ana** is going to **Psycho** — Fri 10/9 9:30 PM · SUNS', or one
    post for several RSVPs made in a row."""
    items = d['items']
    statuses = {i['status'] for i in items}
    verb = 'is going to' if statuses == {'going'} else 'might go to' if statuses == {'maybe'} else 'has plans for'
    if len(items) == 1:
        i = items[0]
        return f"🎟️ **{d['user']}** {verb} **{i['title']}** — {_show_when(i)}"
    lines = [f"🎟️ **{d['user']}** {verb} {len(items)} screenings:"]
    for i in items:
        maybe = ' *(maybe)*' if i['status'] == 'maybe' and statuses != {'maybe'} else ''
        lines.append(f"• **{i['title']}** — {_show_when(i)}{maybe}")
    return '\n'.join(lines)[:2000]


def invite_message(d):
    return f"🍿 **{d['by']}** is asking: who's in?" if d.get('by') else "🍿 Who's in?"


def invite_embed(d):
    """A 'who's in?' card for one screening; its going / maybe lists stay current."""
    c = d['card']
    lines = []
    if d.get('note'):
        lines.append(f"> {d['note']}")
    lines.append(_show_when({**c, 'theatre': c['theatre']}))
    who = []
    for key, label in (('going', 'Going'), ('maybe', 'Maybe')):
        people = c.get(key) or []
        if people or c.get(f'{key}_more'):
            who.append(f"**{label}:** "
                       f"{more_on_site([p['name'] for p in people[:12]], c.get(f'{key}_more'), max(0, len(people) - 12))}")
    lines.append(' · '.join(who) if who else '*Nobody has said yet.*')
    if d.get('started'):
        lines.append('-# This screening has started.')
    else:
        lines.append('-# Tap Going or Maybe. It updates here and on the site.')
    embed = discord.Embed(title=c['title'][:256], url=f"{SITE_URL}{c['site_path']}",
                          description='\n'.join(lines)[:4000], colour=at_theatre(c.get('theatre_color')))
    thumb = _image_url(c.get('poster_url'))
    if thumb:
        embed.set_thumbnail(url=thumb)
    return embed


def poll_post_embed(p):
    """A poll announcement as it stands: open (vote) or closed."""
    if p.get('status', 'open') == 'open':
        return poll_opened_embed(p)
    embed = discord.Embed(title=f"🔒 Voting closed: {p['title']}"[:256], colour=AMBER,
                          url=f"{SITE_URL}/polls/{p['poll_id']}")
    embed.description = ('Results are in. See them on the site.' if p.get('status') == 'scored'
                         else 'Answers are coming in.' if p.get('decided') else 'Results coming soon.')
    _live_standings(embed, p)
    return embed


# ─── /help ────────────────────────────────────────────────────────────────────

HELP_SECTIONS = [
    ('⭐ Start here', [
        ('/cinemabot', "a button each for what's on tonight, your picks, stubs, the leaderboard, your club's theatres, games and polls"),
    ]),
    ('🎟️ Seen something?', [
        ('Say so', '“saw Heat at AFI last night”, or a photo of the ticket or the marquee. It counts, if your club has that on'),
        ('Tap 🎟️', "on someone's post: you were there too"),
        ('Fix this film', 'press and hold (or right-click) the post, then Apps: where, when, which film, or that you didn\'t'),
        ('/letterboxd', 'connect yours, and the films you log there count too'),
        ('/leaderboard', "who's seen the most this month (`by:` kernels, `period:` this year, all time)"),
    ]),
    ('🎬 Find a film', [
        ('/films', "what's on, Find, theatres and your plans, a button each"),
        ('Quicker', 'fill in `film:`, `theatre:` or `when:` (tonight, this weekend, Friday, 12/25) and it opens right there'),
        ('Find', 'in `/films`: For you, My watchlist, Surprise me, or a kind: rare, a mood, a genre… Alert me saves the search'),
        ('@CinemaBot', 'ask for a rec, or just talk movies'),
    ]),
    ('📅 Go with people', [
        ('Going', "in `/films`, pick a film, then a showing: Going, Maybe or Can't go. It says first if it'll tell the channel"),
        ('Discuss', "on a showing: its thread. Ask who's in is there too"),
        ('My plans', "in `/films`: what you're going to"),
        ('/notifications', 'what alerts you get and where, and if milestones can name you'),
    ]),
    ('🎮 Play', [
        ('/play today', "what's waiting on you, and every game a tap away"),
        ('/play solo', 'trivia, your bingo card or a quiz game'),
        ('/play challenge start', 'one game or a gauntlet, against anyone'),
        ('/play challenge list', "yours, or the club's open ones"),
        ('/play challenge scout', 'who to challenge, with a 🔥 roast'),
        ('/play tournament start', 'a bracket for 3 or more'),
        ('/play tournament list', "yours, or the club's"),
        ('/poll vote', "what's open, and your ballot (`post:True` puts them in the channel)"),
        ('/poll make', 'describe one, or pick an awards ballot (organizers)'),
        ('/poll answers', 'mark the answers, close and finalize (whoever runs it)'),
    ]),
    ('👤 You and the club', [
        ('/profile', "yours, or @someone's: stubs, watchlist, compare, give kernels"),
        ('/club', 'the club at a glance'),
        ('/quote', 'a line from a film (`action:` add, fix, remove, find)'),
        ('/link', 'optional: connect an existing site account'),
        ('/announcements', "which theatres' new showtimes post in the channel (organizers change it)"),
    ]),
]
ADMIN_HELP = ('🔧 For server admins (members don\'t see these)', [
    ('/setup', "connect this server to your club, or move the bot's channel"),
    ('/digest', "this week's digest, here or as a preview"),
    ('/llm', "the chatbot's AI models"),
    ('Edit member', 'press and hold (or right-click) someone, then Apps: their Letterboxd and watches'),
])


GIVE_DID = {'went': 'checked in', 'going': 'going', 'maybe': 'maybe going', 'commented': 'commented',
            'reacted': 'reacted'}


def give_embed(data, showtime_id=None):
    """🍿 Give kernels on someone's /profile: their screenings from lately,
    what you've given for each this week, and your allowance."""
    name, cards, a = data['name'], data.get('cards') or [], data['allowance']
    embed = discord.Embed(title=f"🍿 Give {name} kernels", colour=AMBER, url=f'{SITE_URL}/feed')
    if not cards:
        embed.description = (f"Nothing to give for yet. Kernels go to what {name} does on a screening "
                             "(going, checking in, commenting).")
        return embed
    lines = []
    for c in cards[:10]:
        sc = c['screening']
        given = f" · you: {'+' if c['mine'] > 0 else ''}{c['mine']}" if c['mine'] else ''
        here = '▶ ' if sc['showtime_id'] == showtime_id else ''
        lines.append(f"{here}**{sc['title']}** — {short_day(sc['start_time'])} @ {sc['theatre']} · "
                     f"{GIVE_DID.get(c['did'], c['did'])}{given}")
    embed.description = ('Pick a screening, then **+1** (or −1 to take one back). Up to 3 per screening a week.\n\n'
                         + '\n'.join(lines))[:4000]
    embed.set_footer(text=f"This week you have {a['give_left']} to give · {a['take_left']} to take (resets Monday)")
    return embed


def announced_embed(items, title):
    """What's on, coming soon: announced films, tickets not on sale yet."""
    embed = discord.Embed(title=title, colour=AMBER, url=f'{SITE_URL}/calendar?tickets=soon')
    if not items:
        embed.description = 'Nothing announced for that window. These show up as theatres post upcoming dates.'
        return embed
    lines = [f"**[{film_title(a['movie'])}]({SITE_URL}/films/{a['movie']['id']})** — {short_day(a['date'])} @ "
             f"{a['theatre'].get('short_name') or a['theatre']['name']}" for a in items[:20]]
    if len(items) > 20:
        lines.append(f"…and {len(items) - 20} more on the site")
    embed.description = '\n'.join(lines)[:4000]
    embed.set_footer(text='Tickets not on sale yet · put one on your watchlist to hear when they are')
    return embed


def theatre_embed(t):
    """A theatre: where it is, what's on this week, your For you picks there,
    and what members noted about its screenings lately."""
    head = [t.get('address') or '', f"📍 {t['area_label']}" if t.get('area_label') else '',
            plural(t.get('films_month') or 0, 'film', 'films') + ' in the next month']
    embed = discord.Embed(title=f"🏛️ {t['name']}", colour=at_theatre(t.get('color')),
                          url=f"{SITE_URL}/theatres/{t['slug']}", description='\n'.join(h for h in head if h))
    week = [f"**[{film_title(c['movie'])}]({SITE_URL}/films/{c['movie']['id']})** — {_next_line(c)}" for c in t.get('week') or []]
    if t.get('week_total', 0) > len(week):
        week.append(f"…and {t['week_total'] - len(week)} more. Pick one below or see them all on the site.")
    _add_field(embed, '🎬 This week', week or ['Nothing on the schedule this week.'])
    soon = [f"**{film_title(a['movie'])}** — {short_day(a['date'])}" for a in t.get('announced') or []]
    _add_field(embed, '🔜 Coming soon (not on sale yet)', soon, limit=5)
    _add_field(embed, '✨ For you here', [f"**{film_title(c['movie'])}** — " + (' · '.join(_reasons(c)) or _next_line(c))
                                          for c in t.get('for_you') or []], limit=3)
    n = t.get('notes') or {}
    if n.get('tags'):
        embed.add_field(name="📝 Members' notes lately", inline=False, value=(
            ' · '.join(f"{x['emoji']} {x['label']} ×{x['count']}" for x in n['tags'][:6])
            + f"\n-# from {plural(n['screenings'], 'screening', 'screenings')}")[:1024])
    return embed


def club_embed(c):
    """/club: the club at a glance — members, theatres, the month's numbers."""
    embed = discord.Embed(title=f"{c.get('emoji') or '🍿'} {c['name']}", colour=AMBER, url=f'{SITE_URL}/club',
                          description=(c.get('description') or '')[:1000] or None)
    embed.add_field(name=f"👥 {plural(c['members'], 'member', 'members')}", inline=False,
                    value=more_on_site(c['named'][:20], c.get('on_site', 0), max(0, len(c['named']) - 20))[:1024] or '—')
    embed.add_field(name='🏛️ Theatres', inline=False,
                    value=', '.join(t['short_name'] for t in c['theatres'])[:1024] or 'All of them')
    month = [f"🎟️ {plural(c['member_screenings'], 'screening', 'screenings')} checked in to",
             f"🤝 {plural(c['screenings_together'], 'night', 'nights')} out together (2+ members)"]
    if c.get('busiest_theatre'):
        b = c['busiest_theatre']
        month.append(f"🏛️ Busiest: {b['theatre']['short_name'] or b['theatre']['name']} ({b['screenings']})")
    if c.get('most_wanted'):
        w = c['most_wanted']
        month.append(f"⭐ Most wanted: **{w['movie']['title']}** ({plural(w['wanters'], 'member', 'members')}) — next {short_day(w['next'])}")
    if c.get('top'):
        month.append('🍿 Top: ' + ' · '.join(f"{medal(t['place'], t['kernels'])} {t['name']} {t['kernels']}" for t in c['top']))
    embed.add_field(name=f"📊 {c['month_label']} so far", value='\n'.join(month)[:1024], inline=False)
    return embed


def alerts_embed(items, title=None):
    """Your alerts (R8), bundled: everything new for you from one scrape run
    (`title`: what the server calls several at once)."""
    one = len(items) == 1
    many = title or f'{len(items)} updates on your watchlist'
    embed = discord.Embed(title=f"🔔 {items[0]['headline']}" if one else f'🔔 {many}',
                          colour=at_theatre(items[0].get('theatre_color')) if one else AMBER, url=items[0]['url'] if one else SITE_URL)
    if one:
        embed.description = items[0]['detail']
    else:
        embed.description = '\n'.join(f"**[{it['headline']}]({it['url']})**\n{it['detail']}" for it in items[:15])[:4000]
        if len(items) > 15:
            embed.description += f'\n…and {len(items) - 15} more on the site.'
    if poster := _image_url(items[0].get('poster_url')):
        embed.set_thumbnail(url=poster)
    embed.set_footer(text='Change what you get and where: /notifications')
    return embed


NOTIFY_CHANNELS = (('discord', 'Discord DMs'), ('email', 'Email'), ('push', 'Push'))


def notify_settings_embed(s):
    """/notifications: where your alerts reach you, and which you get."""
    embed = discord.Embed(title='🔔 Your notifications', colour=AMBER, url=SITE_URL,
                          description='The same setting as on the site. Every alert also shows in the bell there.')
    where = [f"{'✅' if s['channels'][k] else '⬜'} {label}" for k, label in NOTIFY_CHANNELS if s['available'].get(k)]
    if not s['available'].get('email'):
        where.append('*Email: add an address to your account on the site to get alerts by email.*')
    embed.add_field(name='Where', value='\n'.join(where), inline=False)
    embed.add_field(name='What', inline=False, value='\n'.join(
        f"{'✅' if s['types'][t['key']] else '⬜'} {t['label']}" for t in s['types_info']))
    embed.add_field(name='In the channel', inline=False, value=(
        f"{'✅' if s['milestones'] else '⬜'} Milestones can name you: your 25th film of the year, the most visits to a theatre"))
    searches = s.get('searches') or []
    embed.add_field(name=f'Saved searches ({len(searches)})', inline=False, value=(
        '\n'.join(f"• [{x['label']}]({SITE_URL}{x['path']})" for x in searches)[:1000] if searches
        else '*None yet. In `/films`, press Find, pick a kind of film, then Alert me.*'))
    return embed


def kernel_parts(k):
    """'polls 12 · going out 20 · from members 3' — where someone's kernels came
    from (trivia and bingo only once there's some)."""
    return ' · '.join(f'{label} {k.get(key, 0)}' for key, label in (('polls', 'polls'), ('going_out', 'going out'),
                                                                     ('trivia', 'trivia'), ('bingo', 'bingo'),
                                                                     ('games', 'games'), ('challenges', 'challenges'),
                                                                     ('members', 'from members'), ('admin', 'from a club admin'))
                      if key not in ('trivia', 'bingo', 'games', 'challenges', 'admin') or k.get(key))


def kernels_embed(k):
    """🍿 My kernels on /play: your total, where it came from, this week's allowance, and how to earn more."""
    d, r, a = k['detail'], k['rules'], k['allowance']
    embed = discord.Embed(title=f"🍿 Your kernels: {k['kernels']}", colour=AMBER, url=f'{SITE_URL}/play/kernels',
                          description=kernel_parts(k))
    embed.add_field(name='Going out', inline=False, value=(
        f"Checked in +{d['went']} · at home +{d['home']} · planned it +{d['planned']} · trailblazer +{d['trailblazer']} · crew nights +{d['crew']}"))
    embed.add_field(name='This week', inline=False, value=(
        f"{a['give_left']} to give, {a['take_left']} to take. 🍿 Give kernels on someone's `/profile`, "
        f"or the feed at {SITE_URL}/feed (resets Monday)"))
    embed.add_field(name='How to earn', inline=False, value='\n'.join([
        f"• Check in after a screening: **+{r['went']}** (+{r['planned']} more if you'd said you were going)",
        f"• Watch a film at home and log it on Letterboxd: **+{r['home']}** (up to {r['home_per_day']} a day)",
        f"• Be first going to a screening: **+1** for each member who joins (up to {r['trailblazer_max']})",
        f"• Crew night, when {r['crew_min']}+ members check in to the same screening: **+{r['crew']}** each",
        '• Right picks in scored polls',
        *([f"• Trivia question of the day: {by_level(r['trivia'])} for a right answer (`/play solo`)"] if r.get('trivia') else []),
        *([f"• Anytime trivia: {by_level(r['trivia_anytime']['each'])} each, up to {r['trivia_anytime']['per_day']} a day"]
          if r.get('trivia_anytime') else []),
        *([f"• Repertory bingo: **+{r['bingo']['line']}** for a line, **+{r['bingo']['full']}** for the full card (`/play solo`)"]
          if r.get('bingo') else []),
        *[f"• {g['label']}: " + ('**3 / 2 / 1** by how much you needed to see' if g.get('by_step') else f"**+{g['each']}** a right call")
          + f", up to {g['per_day']} a day (`/play solo`)" for g in r.get('games') or []],
        f"• Members can give you up to {r['give']} a week for what you do (and take a few back)",
    ]))
    return embed


LETTERS = 'ABCD'


def trivia_embed(q, yesterday=None, title='🧠 Daily trivia'):
    """The question of the day (R10d): the options lettered, how hard it is
    and what it's worth (R15), and yesterday's answer underneath when there was one."""
    embed = discord.Embed(title=title, colour=AMBER, url=f'{SITE_URL}/play/trivia', description='\n'.join(
        [q['prompt'], ''] + [f"**{LETTERS[i]}.** {o}" for i, o in enumerate(q['options'])]))
    if yesterday and yesterday.get('answer') is not None:
        st = yesterday.get('stats') or {}
        embed.add_field(name='Yesterday', inline=False, value=(
            f"{yesterday['prompt'][:300]} → **{yesterday['options'][yesterday['answer']]}**"
            f" ({st.get('correct', 0)} of {st.get('answered', 0)} got it)")[:1024])
    left = q.get('kernels_left_today')
    worth = (f"+{q.get('kernels', 2)} 🍿 for a right answer" if left is None or left > 0
             else "just for fun (today's anytime kernels are used up)")
    level = LEVELS.get(q.get('difficulty'))
    embed.set_footer(text=f"{level + ' · ' if level else ''}One try · {worth} · your answer stays private")
    return embed


def bingo_card_post_embed(post):
    """The month's card in #movies (R14): its eight squares around the free middle."""
    sq = post['squares']
    lines = [f"{s['emoji']} **{s['label']}**: {s['hint']}" for s in sq]
    embed = discord.Embed(title=f"🎱 {post['month_label']}'s repertory bingo card", colour=AMBER, url=f'{SITE_URL}/play/bingo',
                          description='Fills in by itself as you see films this month. '
                                      'The middle is free.\n\n' + '\n'.join(lines))
    embed.set_footer(text=f"A line of 3 is bingo: +{post['rules']['line']} 🍿 · the full card +{post['rules']['full']} 🍿 · yours: /play solo")
    return embed


def bingo_win_embed(post):
    """A win in #movies (R14) — naming them only if they said Always."""
    who = post.get('name') or 'Someone'
    what = 'filled the whole card' if post.get('which') == 'full' else 'got bingo'
    won = f"+{post['kernels']} 🍿 · " if post.get('kernels') else ''      # (a post from before Dec 2026 doesn't say)
    return discord.Embed(title=f"🎱 {who} {what}", colour=AMBER, url=f'{SITE_URL}/play/bingo',
                         description=f"{won}{post.get('month_label', 'This month')}'s repertory bingo · your card: /play solo")


LEVELS = {'easy': 'Easy', 'medium': 'Medium', 'hard': 'Hard'}


def _year_film(f):
    return f"**{f['title']}**" + (f" ({f['year']})" if f.get('year') else '')


def said_last(last):
    """How the last answer went: kernels for a solo round, points in a challenge."""
    if not last:
        return ''
    if last.get('timeout'):
        return '⏱️ Time ran out on that one.'
    got = f" +{last['points']}" if last.get('points') else f" +{last['paid']} 🍿" if last.get('paid') else ''
    return f'✅ Right!{got}' if last.get('right') else '❌ Not quite.'


def quiz_round_embed(r):
    """A quiz round (R15): what to answer — or, once it's over, how it went."""
    said = said_last(r.get('last'))
    if r['kind'] == 'higher_lower':
        cur, nxt = r['current'], r['next']
        if r['done']:
            body = (f"{said}\n{_year_film(nxt)} came out in **{nxt['year']}**, "
                    f"{'before' if nxt['year'] < cur['year'] else 'after'} {_year_film(cur)}.\n\n"
                    f"Streak: **{r['score']}**")
        else:
            body = (f"{said + chr(10) if said else ''}{_year_film(cur)}\n\nDid **{nxt['title']}** come out before or after "
                    f"{cur['year']}?\n-# Streak: {r['score']}{', in the ' + r['decade'] if r.get('decade') else ''}")
    else:
        mark = {r.get('picked'): ' ❌', r.get('answer'): ' ✅'} if r['done'] else {}       # yours, and the right one
        opts = '\n'.join(f"**{LETTERS[i]}.** {o}{mark.get(i, '')}" for i, o in enumerate(r['options']))
        if r['kind'] == 'who_said':
            body = f"{said + chr(10) if said else ''}“{r['quote']}”\n\nWho says it in {_year_film(r['film'])}?\n\n{opts}"
        elif r['kind'] == 'emoji':
            body = f"{said + chr(10) if said else ''}# {r['emojis']}\n\nWhich film is this?\n\n{opts}"
        elif r['kind'] == 'trivia':
            body = f"{said + chr(10) if said else ''}**{r['prompt']}**\n\n{opts}"
        elif r['kind'] == 'reviews':
            frm = {'club': "from a club member's diary", 'tmdb': 'from a review on TMDB'}
            clues = '\n'.join(f"> {c['text']}\n-# — {frm.get(c['from'], '')}" for c in r['clues'])
            body = f"{said + chr(10) if said else ''}{clues}\n\nWhich film?\n\n{opts}"
        else:
            body = f"{said + chr(10) if said else ''}Which film is this still from?\n\n{opts}"
        if r['done'] and r.get('film'):
            body += f"\n\n🎬 {_year_film(r['film'])}"
    embed = discord.Embed(title=f"{r['emoji']} {r['label']}", colour=AMBER, url=f'{SITE_URL}/play/games', description=body)
    if r['kind'] == 'still':
        embed.set_image(url=f"{SITE_URL}{r['image']}")
    worth = (f"worth {r['worth']} 🍿 now" if r.get('by_step') and not r['done'] else
             '3 / 2 / 1 🍿' if r.get('by_step') else f"+{r['each']} 🍿 a right call")
    embed.set_footer(text=f"{worth} · {r['left_today']} left to earn today · only you see this")
    return embed


# ─── Challenges ───────────────────────────────────────────────────────────────

STATUS_ICONS = {'invited': '✉️', 'accepted': '🎮', 'finished': '✅', 'forfeit': '💤', 'declined': '✖️', 'expired': '⌛'}
STATUS_WORDS = {'invited': 'invited', 'accepted': 'in', 'finished': 'played', 'forfeit': "didn't play",
                'declined': 'declined', 'expired': 'never answered'}


def _signed(n):
    return f"{n:+d}".replace('-', '−')


def _stakes(c):
    return f"**{c['stake']} 🍿** each · pot **{c['pot']} 🍿**" if c['stake'] else 'For bragging rights (no kernels)'


def challenge_embed(c, note=None):
    """A challenge as one member sees it (challenges.as_dict): who's in, what's
    on the line, the deadline — the scores when they're out — and the results."""
    status = {'open': '⚔️', 'done': '🏆', 'cancelled': '✖️'}.get(c['status'], '⚔️')
    if c.get('gauntlet'):
        length = (f"{len(c['rounds'])} games: " + ', '.join(f"{r['emoji']} {r['label']}" for r in c['rounds'])
                  + '. Most games won takes it.')
    else:
        length = f"{c['questions']} questions" if c.get('questions') else 'one run, longest streak wins'
    lines = [f"Started by **{c['created_by']['name']}** · {length}", _stakes(c)]
    if c['status'] == 'open':
        lines.append(closes_line(c['closes_at']).replace('Voting closes', 'Closes'))
        lines.append('Scores show as each player finishes.' if c['reveal'] == 'live' else 'Scores stay sealed until everyone has played.')
        if c['seats_left']:
            lines.append(f"🪑 {c['seats_left']} open seat{'s' if c['seats_left'] != 1 else ''}. Anyone in the club can join.")
    elif c['status'] == 'cancelled':
        lines.append('Called off. Nothing changed hands.')
    rows = []
    for p in c['players']:
        score = f": **{p['score']}**" if p.get('score') is not None else ''
        if c.get('gauntlet') and p.get('rounds_won') is not None:
            score = f": **{p['rounds_won']} game{'s' if p['rounds_won'] != 1 else ''}** ({p['score']} 🍿 scored)"
        net = f" ({_signed(p['net'])} 🍿)" if p.get('net') is not None and c['stake'] else ''
        crown = '🏆 ' if p.get('winner') else ''
        rows.append(f"{STATUS_ICONS.get(p['status'], '')} {crown}{p['user']['name']} · {STATUS_WORDS.get(p['status'], p['status'])}{score}{net}")
    lines += ['', '**Players**', *rows]
    b = c['backing']
    if b['allowed'] and (b['count'] or b['open']):
        lines += ['', f"🍿 **Backing:** {b['total']} 🍿 from {b['count']} member{'s' if b['count'] != 1 else ''}"
                      + (' · open until the first player finishes' if b['open'] else '')]
        if b.get('mine'):
            backed = next((p['user']['name'] for p in c['players'] if p['user']['id'] == b['mine']['backing_id']), '?')
            got = f" · {_signed(b['mine']['net'])} 🍿" if b['mine'].get('net') is not None else ''
            lines.append(f"You backed **{backed}** with {b['mine']['amount']} 🍿{got}")
    if note:
        lines += ['', note]
    t = c.get('tournament')
    if t:                                                  # a tournament's match
        lines.insert(0, f"{t['title']} · **{t['match']}**. One winner goes on.")
    title = (f"{status} {t['match']}: {c['emoji']} {c['label']}" if t else
             f"{status} {c['emoji']} {c['label']}{'' if c.get('gauntlet') else ' challenge'}")
    embed = discord.Embed(title=title[:256], colour=AMBER, description='\n'.join(lines)[:4000], url=f"{SITE_URL}/challenges/{c['id']}")
    embed.set_footer(text='Only you see this · the site has the full results' if c['status'] == 'done' else 'Only you see this')
    return embed


def challenge_post_embed(p):
    """A challenge's post in the club's channel (challenges.post_payload):
    names only — never pings; members who said Never stay unnamed."""
    who = lambda x: f"**{x['name']}**" if x.get('name') else '*a member*'
    length = (f"{p['games']} games" if p.get('games', 1) > 1 else
              f"{p['questions']} questions" if p.get('questions') else 'one run')
    head = {'open': f"⚔️ {p['game']} challenge", 'done': f"🏆 {p['game']}: results", 'cancelled': f"✖️ {p['game']}: called off"}
    lines = [f"Started by {who({'name': p.get('by')})} · {length} · "
             + (f"{p['stake']} 🍿 each, pot {p['pot']} 🍿" if p['stake'] else 'for bragging rights')]
    if p['status'] == 'open':
        lines.append(closes_line(p['closes_at']).replace('Voting closes', 'Closes'))
    rows = []
    for x in sorted(p['players'], key=lambda x: -(x['score'] if x.get('score') is not None else -1)):
        score = f": **{x['score']}**" if x.get('score') is not None else ''
        if x.get('rounds_won') is not None and p['status'] == 'done':
            score = f": **{x['rounds_won']} game{'s' if x['rounds_won'] != 1 else ''}**"
        net = f" ({_signed(x['net'])} 🍿)" if x.get('net') is not None and p['stake'] else ''
        rows.append(f"{STATUS_ICONS.get(x['status'], '')} {'🏆 ' if x.get('winner') else ''}{who(x)} · "
                    f"{STATUS_WORDS.get(x['status'], x['status'])}{score}{net}")
    lines += ['', *rows]
    if p['backing']['count'] or p['backing']['open']:
        lines.append(f"\n🍿 {p['backing']['total']} 🍿 backing from {p['backing']['count']}"
                     + (' · back a player until the first one finishes' if p['backing']['open'] else ''))
    if p['status'] == 'open' and p['seats_left']:
        lines.append(f"🪑 {p['seats_left']} open seat{'s' if p['seats_left'] != 1 else ''}: tap Join")
    return discord.Embed(title=head.get(p['status'], head['open'])[:256], colour=AMBER, description='\n'.join(lines)[:4000],
                         url=f"{SITE_URL}/challenges/{p['challenge_id']}")


TOURNAMENT_STATUS = {'open': '🏆 Taking entries', 'running': '⚔️ Under way', 'done': '🏆 Decided', 'cancelled': '✖️ Called off'}
PLACES = {1: '🥇', 2: '🥈', 3: '🥉'}


def _match_line(m, name=lambda side: side['user']['name'] if side and side.get('user') else ('bye' if side else '?')):
    a, b = m['a'], m['b']
    win = m.get('winner_id')
    mark = lambda side: f"**{name(side)}**" if side and side.get('user') and side['user']['id'] == win else name(side)
    score = lambda side: (f" {m['scores'][str(side['user']['id'])]}" if side and side.get('user')
                          and str(side['user']['id']) in m.get('scores', {}) else '')
    state = {'open': '▶', 'done': '✓', 'waiting': '…', 'bye': '↷'}[m['status']]
    return f"{state} {m['label']}: {mark(a)}{score(a)} vs {mark(b)}{score(b)}"


def tournament_embed(t, note=None):
    """A tournament as one member sees it (tournaments.as_dict): entrants,
    the pot and prizes, the matches so far, your match."""
    people = [p for p in t['players'] if p['status'] not in ('declined', 'expired')]
    lines = [f"Started by **{t['created_by']['name']}** · {t['games_line']} · each match: {t['match_time_label'].lower()}",
             (f"**{t['stake']} 🍿** entry · pot **{t['pot']} 🍿** · {t['payout_label']}" if t['stake'] else 'For bragging rights (no kernels)')]
    if t['status'] == 'open':
        lines.append(closes_line(t['closes_at']).replace('Voting closes', 'Entries close'))
        lines.append(f"Needs {t['min_players']}–{t['max_players']} players"
                     + (f" · 🪑 {t['seats_left']} open seat{'s' if t['seats_left'] != 1 else ''}" if t['seats_left'] else ''))
    elif t['status'] == 'cancelled':
        lines.append('Called off. Nothing changed hands.')
    rows = []
    for p in sorted(people, key=lambda p: (p['place'] or 9, p['seed'] or 99)):
        seed = f"#{p['seed']} " if p['seed'] else ''
        medal = PLACES.get(p['place'], '')
        net = f" ({_signed(p['net'])} 🍿)" if p.get('net') is not None and t['stake'] else ''
        state = '' if t['status'] != 'open' else f" · {STATUS_WORDS.get(p['status'], p['status'])}"
        out = ' · out' if t['status'] == 'running' and not p['alive'] else ''
        rows.append(f"{medal}{seed}{p['user']['name']}{state}{out}{net}")
    lines += ['', '**Players**', *rows]
    played = [m for sec in ('winners', 'losers', 'league', 'final') for m in t['bracket'][sec] if m['status'] in ('open', 'done')]
    if played:
        shown = [m for m in played if m['status'] == 'open'] + [m for m in played if m['status'] == 'done'][-6:]
        lines += ['', '**Matches**', *[_match_line(m) for m in shown[:10]]]
    if t.get('standings'):
        lines += ['', '**Standings**', *[f"{n}. {r['user']['name']}: {r['won']}–{r['lost']} ({r['score']} 🍿 scored)"
                                         for n, r in enumerate(t['standings'], 1) if r.get('user')]]
    b = t['backing']
    if b['allowed'] and (b['count'] or b['open']):
        lines += ['', f"🍿 **Backing:** {b['total']} 🍿 from {b['count']}" + (' · open until the first match is decided' if b['open'] else '')]
    if t['you'].get('match'):
        lines += ['', '▶ **Your match is ready.** 30 seconds a question.']
    if note:
        lines += ['', note]
    embed = discord.Embed(title=f"{TOURNAMENT_STATUS.get(t['status'], '🏆')}: {t['format_label']}"[:256], colour=AMBER,
                          description='\n'.join(lines)[:4000], url=f"{SITE_URL}/tournaments/{t['id']}")
    embed.set_footer(text='Only you see this · the bracket is on the site')
    return embed


def tournament_post_embed(p):
    """A tournament's post in the club's channel (tournaments.post_payload):
    names only — never pings; members who said Never stay unnamed."""
    who = lambda n: f"**{n}**" if n else '*a member*'
    head = {'open': f"🏆 {p['title']}: join in", 'running': f"⚔️ {p['title']}: under way",
            'done': f"🏆 {p['title']}: the results", 'cancelled': f"✖️ {p['title']}: called off"}
    lines = [f"Started by {who(p.get('by'))} · {p['game']} · "
             + (f"{p['stake']} 🍿 entry, pot {p['pot']} 🍿 · {p['payout']}" if p['stake'] else 'for bragging rights')]
    if p['status'] == 'open':
        lines.append(closes_line(p['closes_at']).replace('Voting closes', 'Entries close'))
        lines.append('In: ' + ', '.join(who(x['name']) for x in p['players'] if x['status'] == 'accepted'))
        if p['seats_left']:
            lines.append(f"🪑 {p['seats_left']} open seat{'s' if p['seats_left'] != 1 else ''}: tap Join")
    if p['status'] == 'done':
        lines += ['', *[f"{PLACES[n]} {who(name)}" for n, name in enumerate(p['places'], 1) if name or n == 1]]
    ms = p.get('matches') or []
    if ms and p['status'] != 'open':
        def line(m):                                       # the winner in bold
            a, b = (f"**{n or 'a member'}**" if m['winner'] == side else n or 'a member' for side, n in (('a', m['a']), ('b', m['b'])))
            return f"{'▶' if m['status'] == 'open' else '✓' if m['status'] == 'done' else '…'} {m['label']}: {a} vs {b}"
        recent = [m for m in ms if m['status'] == 'open'] + [m for m in ms if m['status'] == 'done'][-5:]
        lines += ['', *[line(m) for m in recent[:8]]]
    if p['backing']['count'] or p['backing']['open']:
        lines.append(f"\n🍿 {p['backing']['total']} 🍿 backing from {p['backing']['count']}"
                     + (' · back a player until the first match is decided' if p['backing']['open'] else ''))
    return discord.Embed(title=head.get(p['status'], head['open'])[:256], colour=AMBER, description='\n'.join(lines)[:4000],
                         url=f"{SITE_URL}/tournaments/{p['tournament_id']}")


def scout_embed(got):
    """/play challenge scout: your record, the club's best, and the three best
    people to challenge, each with why (scout.py)."""
    s, lines = got['stats'], []
    you = s.get('you')
    if you and you['played']:
        bits = [f"**{you['won']}–{you['lost']}** ({you['win_rate']}%)"]
        if you.get('nemesis'):
            bits.append(f"nemesis: {you['nemesis']['user']['name']} ({you['nemesis']['lost']} losses)")
        if you.get('best_game'):
            bits.append(f"best at {you['best_game']['label']}")
        lines.append('🪞 You: ' + ' · '.join(bits))
    for row in s['club'][:4]:
        who = f" {row['user']['name']}" + (f" vs {row['other']['name']}" if row.get('other') else '') if row.get('user') else ''
        lines.append(f"{row['icon']} {row['label']}:{who} — {row['value']}")
    if not got['picks']:
        lines.append('\nNobody else in the club can play yet.')
    for p in got['picks'][:3]:
        k = p['kernels']
        lines += ['', f"{p['tag']['emoji']} **{p['user']['name']}** — {p['tag']['label']}",
                  f"🍿 {k['them']} to your {k['you']} · {p['record']['won']}–{p['record']['lost']} in challenges"
                  + (f" · you're {p['versus']['won']}–{p['versus']['lost']} against them" if p['versus']['played'] else ''),
                  *[f"• {w}" for w in p['why'][:2]]]
        if p['suggest']['kind']:
            lines.append(f"Try: {p['suggest']['emoji']} {p['suggest']['label']}" + (f" for {p['suggest']['stake']} 🍿" if p['suggest']['stake'] else ''))
    embed = discord.Embed(title='🔍 Who should you challenge?', colour=AMBER, description='\n'.join(lines)[:4000],
                          url=f"{SITE_URL}/play/challenges")
    embed.set_footer(text='Only you see this · 🔥 for a roast of their movie habits')
    return embed


def challenge_question_embed(q):
    """A challenge question: the solo round's look, with the clock and where you are."""
    embed = quiz_round_embed(q)
    if not q['done'] and q.get('ends_at'):
        ts = int(datetime.fromisoformat(q['ends_at'].replace('Z', '+00:00')).timestamp())
        embed.description = f"{embed.description}\n\n⏱️ Time's up <t:{ts}:R>"[:4000]
    worth = f"worth {q['worth']} 🍿 now · " if q.get('worth') and not q['done'] else ''
    game = f"Game {q['round'] + 1} of {q['rounds']}: {q['label']} · " if q.get('rounds', 1) > 1 else ''
    embed.set_footer(text=f"{game}Question {q['q'] + 1}{' of ' + str(q['of']) if q['kind'] != 'higher_lower' else ''} · "
                          f"{worth}score {q['score']} · only you see this")
    return embed


def by_level(table):
    """{'easy': 1, 'medium': 2, 'hard': 3} → "**+1** easy · **+2** medium · **+3** hard" (trivia's kernels, R15)."""
    return ' · '.join(f"**+{table[k]}** {k}" for k in LEVELS if k in table)


def review_note(post, error=None):
    """The line above a game post in an organizer's or admin's DM (R14)."""
    status = post.get('status')
    if error:
        return f"⚠️ {error}"
    if status == 'waiting':
        what = "today's trivia question" if post['kind'] == 'trivia' else 'the bingo card'
        extra = (f" The answer: **{post['question']['options'][post['answer']]}**."
                 if post['kind'] == 'trivia' and post.get('answer') is not None else '')
        return f"👀 Waiting for your OK: here's {what} as it'll look in the club's channel.{extra}"
    if status == 'skipped' and post.get('until'):
        return f"⏭️ Skipped, so nothing was posted. Changed your mind? You can post it after all until {post['until']}."
    return {'approved': "✅ Approved. It goes up in the club's channel in a minute.", 'posted': "✅ Posted in the club's channel.",
            'skipped': '⏭️ Skipped. Nothing was posted.', 'expired': '⌛ Too late. Nothing was posted.'}.get(status, '')


def play_embed(p):
    """/play today, the games hub: trivia, bingo, the quiz games, polls waiting for
    your vote, your kernels (games the club has off are left out)."""
    lines = []
    t = p.get('trivia')
    if t:
        if t['to_answer']:
            lines.append("🧠 **Today's trivia question is waiting** (one try)")
        elif t['answered']:
            lines.append(f"🧠 Today's question: {'✅ you got it' if t['correct'] else '❌ missed'}"
                         + (' · more anytime' if t['anytime'] else ' · a new one tomorrow'))
        elif t['anytime']:
            lines.append('🎲 Anytime trivia is on: play a question whenever you like')
    b = p.get('bingo')
    if b:
        grid = '\n'.join(' '.join('🟩' if b['cells'][r * 3 + c] else '⬛' for c in range(3)) for r in range(3))
        lines.append(f"🎱 Bingo · {b['month_label']}: **{b['filled']}/8**"
                     + (' — 🎉 full card!' if b['full'] else ' — 🎉 bingo!' if b['line'] else '') + f"\n{grid}")
    games = p.get('games') or []
    if games:
        left = sum(max(0, g['cap'] - g['earned_today']) for g in games)
        lines.append('🎮 Quiz games: ' + ' · '.join(f"{g['emoji']} {g['label']}" for g in games)
                     + f" — {left} 🍿 left to earn today")
    ch = p.get('challenges')
    if ch and (ch['invites'] or ch['your_turn'] or ch.get('tournaments')):
        bits = [f"**{c['by']}** challenged you ({c['game']})" for c in ch['invites'][:3]]
        bits += [f"**{t['by']}** invited you to a tournament" for t in (ch.get('tournaments') or [])[:2]]
        bits += [f"your turn{' vs ' + c['against'] if c.get('against') else ''} in {c['game']}" for c in ch['your_turn'][:3]]
        lines.append('⚔️ ' + ' · '.join(bits))
    elif ch is not None:
        lines.append('⚔️ Challenge someone: `/play challenge start`')
    waiting = [x for x in p.get('polls', []) if not x['you_voted']]
    if waiting:
        lines.append('🗳️ Waiting for your vote: ' + ', '.join(f"**{x['title']}**" for x in waiting[:3]))
    elif p.get('polls'):
        lines.append("🗳️ You've voted in every open poll")
    k = p['kernels']
    lines.append(f"🍿 **{k['kernels']}** kernels ({kernel_parts(k)}) · {k['allowance']['give_left']} to give, "
                 f"{k['allowance']['take_left']} to take this week")
    embed = discord.Embed(title=f"🎮 Play at {p.get('club') or 'the club'}", colour=AMBER, url=f'{SITE_URL}/play',
                          description='\n\n'.join(lines))
    embed.set_footer(text='Tap a button to play (only you see it). How to earn kernels: 🍿 My kernels')
    return embed


def bingo_embed(b):
    """🎱 My bingo card on /play: your card for the month (R10e) — the grid, what each square
    asks for (✅ with the screening that filled it; 🏠 with the diary entry,
    when the club counts home viewing, R15), and your lines."""
    sq = b['squares']
    mark = lambda s: '🏠' if s.get('home') else '✅'
    grid = '\n'.join(' '.join(mark(sq[r * 3 + c]) if sq[r * 3 + c]['done'] and sq[r * 3 + c]['key'] != 'free'
                               else sq[r * 3 + c]['emoji'] if sq[r * 3 + c]['key'] == 'free' else '⬜'
                               for c in range(3)) for r in range(3))
    lines = [f"{mark(s) if s['done'] else '⬜'} {s['emoji']} **{s['label']}**"
             + (f" — {s['by']['title']}" if s.get('by') else f" — {s['home']['title']} (at home)" if s.get('home')
                else f" — *{s['hint']}*") for s in sq if s['key'] != 'free']
    status = ('🎉 **Full card!**' if b['full'] else '🎉 **Bingo!** Now the full card…' if b['line']
              else f"{b['filled']} of 8. A line of 3 (the middle's free) is bingo")
    embed = discord.Embed(title=f"🎱 Repertory bingo · {b['month_label']}", colour=AMBER, url=f'{SITE_URL}/play/bingo',
                          description=f"{grid}\n\n{status}\n\n" + '\n'.join(lines))
    leaders = [f"{r['user']['name']} {r['filled']}/8" + (' 🎉' if r['line'] else '') for r in b.get('club', [])[:6]]
    if leaders:
        embed.add_field(name='The club', value=' · '.join(leaders)[:1024], inline=False)
    r = b['rules']
    home = (f" · 🏠 your Letterboxd diary fills film squares (a line that needs one +{r['home_line']}, "
            f"the full card +{r['home_full']})") if r.get('home') else ''
    embed.set_footer(text=f"Fills in from your check-ins · first line +{r['line']} 🍿, full card "
                          f"+{r['full']} 🍿{home} · you've earned {b['kernels']} this month")
    return embed


def trivia_result(q):
    """What you see after answering: right or not, the answer, and the tally."""
    right = q['options'][q['answer']]
    st = q.get('stats') or {}
    earned = q.get('earned', q.get('kernels', 2))
    head = (f"✅ Right, it's **{right}**!" + (f" +{earned} 🍿" if earned else '') if q['mine']['correct']
            else f"❌ Not quite. It was **{right}**.")
    if q.get('anytime'):
        return head
    return f"{head}\n-# {st.get('correct', 0)} of {st.get('answered', 0)} got it so far. New question tomorrow."


def help_embed(admin=False):
    """/help: the commands, grouped, one line each. `admin`: the ones only server admins see too."""
    embed = discord.Embed(title='🍿 CinemaBot quick guide', colour=AMBER, url=f'{SITE_URL}/help',
                          description=f'No setup and no sign-up: everything here works as soon as you use it.\n📖 **Full guide**: {SITE_URL}/help')
    for name, rows in HELP_SECTIONS + ([ADMIN_HELP] if admin else []):
        embed.add_field(name=name, inline=False, value='\n'.join(f'`{cmd}` {what}' if cmd.startswith(('/', '@')) else f'**{cmd}** {what}'
                                                                 for cmd, what in rows))
    embed.set_footer(text=f'Calendar, Discover and your lists: {SITE_URL}')
    return embed


# ─── /cinemabot, and the channel's own posts (features/front_desk.py) ─────────

NAMES_SHOWN = 8


def desk_embed(channel=None):
    """/cinemabot, over its buttons. `channel`: where films people type about or photograph count, if they do."""
    embed = discord.Embed(title='CinemaBot', colour=AMBER, description='Only you see this menu.')
    if channel:
        embed.description = f'Saw something? Post the ticket in {channel.mention}, or just type it.\n' + embed.description
        embed.set_footer(text='Photos are read by an AI service (Groq) and not kept. Cover barcodes and anything private.')
    return embed


def starts_embed(now):
    """Where answers start: which kinds go in the channel when they're typed, and which are private first."""
    lines = ['What people type the command for goes where it says here. They can pick each time, and their own Always or Never comes first.', '']
    for place, words in (('channel', 'In the channel'), ('me', 'Only them')):
        kinds = [k['label'] for k in now['kinds'] if now['show'][k['key']] == place]
        lines.append(f"**{words}:** {', '.join(kinds) or 'nothing'}")
    if not now['may']:
        lines += ['', "The club's organizers and admins change this, and whoever runs the server."]
    return discord.Embed(title='Where answers start', colour=AMBER, description='\n'.join(lines))


def _clocks(shows):
    """When each one starts: 7:15, or 7:15 PM if they aren't all in the evening."""
    at = [datetime.fromisoformat(s['start_time']) for s in shows]
    evening = all(t.hour >= 17 for t in at)
    return [t.strftime('%-I:%M' if evening else '%-I:%M %p') for t in at], evening or all(t.hour >= 17 or t.hour < 5 for t in at)


def tonight_embed(shows):
    """What's on tonight that someone here is going to, or wants to see."""
    clocks, evening = _clocks(shows)
    lines = []
    for s, clock in zip(shows, clocks):
        what = [f"[{plain(s['title'])}]({SITE_URL}/calendar?showtime={s['showtime_id']})", s['theatre'], s['format_label'], s['note']]
        lines.append(f"**{clock}** " + ', '.join(w for w in what if w))
        who = [f'{label}: ' + more_on_site([plain(n) for n in s[key][:NAMES_SHOWN]], s[f'{key}_more'], len(s[key][NAMES_SHOWN:]))
               for key, label in (('going', 'Going'), ('maybe', 'Maybe'), ('watch', 'Watchlist')) if s[key] or s[f'{key}_more']]
        lines.append('. '.join(who) + '\n' if who else '')
    return discord.Embed(title='Tonight' if evening else 'Today', colour=AMBER, description='\n'.join(lines).strip()[:4000])


def im_in(shows):
    """The button for each: "I'm in, 7:15", or the film's title when two start together."""
    clocks, _ = _clocks(shows)
    return [f"I'm in, {clock if clocks.count(clock) == 1 else s['title']}"[:80] for s, clock in zip(shows, clocks)]


def news_message(posts):
    """Milestones, a line each: how many films, or who's been to a theatre the most."""
    lines = []
    for p in posts:
        if p['what'] == 'films':
            lines.append(f"🎬 **{plain(p['name'])}**: {p['n']} films " + (f"in {p['year']}" if p['year'] else 'this year'))
        else:
            (first, n), *others = p['people']
            lines.append(f"🔑 {p['theatre']}: " + ', '.join([f'**{plain(first)}** {n}', *(f'{plain(name)} {k}' for name, k in others)]))
    return '\n'.join(lines)[:2000]


def recap_text(card):
    """A month's card (or a year's) in words."""
    head = f"**{card['title']}**: {card['films']} film{'' if card['films'] == 1 else 's'}" + (f", {card['together']} together" if card['together'] else '')
    return '\n'.join([head, *(f'{what}: {plain(who)}' for what, who in card['lines'])])


def keys_text(keys):
    """Who holds which theatre's key, a line each."""
    if not keys['held']:
        return f"Nobody holds a key yet. {keys['takes']} visits to a theatre this year takes its key."
    return '\n'.join(f"🔑 **{plain(k['name'])}**: {', '.join(k['theatres'])}" for k in keys['held'])


# ─── Servers (/setup) ─────────────────────────────────────────────────────────

def setup_done_embed(club_name, channel, missing, connected):
    """/setup's private reply: connected (or moved), where it posts, anything missing."""
    mention = getattr(channel, 'mention', '#this-channel')
    title = f'✅ Connected to {club_name}' if connected else f'✅ {club_name} posts here now'
    embed = discord.Embed(title=title, colour=AMBER, url=f'{SITE_URL}/club?tab=settings#club-settings-discord-server')
    embed.description = (f"I'll post in {mention}, only what the club turns on in Club settings: "
                         "what's on tonight, milestones, new showtimes, the Monday digest, games and screening threads.\n"
                         "Anyone here who uses a command joins the club; nobody needs a site account. `/cinemabot` is a good first one.")
    if missing:
        embed.add_field(name="⚠️ I can't do everything here yet", inline=False,
                        value=f"Give me these in {mention}: " + ', '.join(missing) + '.')
    embed.set_footer(text='Move me: run /setup in another channel. Disconnect: Club settings on the site.')
    return embed


def missing_permissions_message(server_name, channel, missing):
    """A DM to whoever connected a server when the bot loses something it needs."""
    where = getattr(channel, 'mention', None) or 'its channel'
    return (f"Heads up: in **{server_name}** I can't do everything in {where} anymore. "
            f"I need: {', '.join(missing)}. (Server Settings → Integrations, or the channel's permissions.)")


def joined_server_embed():
    """Posted once when the bot is added to a server."""
    embed = discord.Embed(title='🍿 Hi! I\'m CinemaBot', colour=AMBER, url=f'{SITE_URL}/help')
    embed.description = (f"I bring a {SITE_NAME} club to this server: what's playing at its city's theatres, "
                         "RSVPs, screening threads, the weekly digest and games.\n"
                         "**To connect me to your club:** a club admin makes a code in Club settings → Discord on "
                         f"{SITE_URL}, then a server admin runs `/setup code:…` in the channel I should use.\n"
                         "Meanwhile `/films` works for everyone.")
    return embed

