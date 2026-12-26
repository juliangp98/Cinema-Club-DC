"""Discord embed builders for the site's bot."""

import os
from datetime import datetime
from zoneinfo import ZoneInfo

import discord

import wording
from icon_set import lead, place
from wording import plain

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


def _short(title, limit=256):
    """A title that fits: Discord refuses the whole message over one that doesn't."""
    return title if len(title) <= limit else title[:limit - 1].rstrip() + '…'


def _fit(rows, limit, more='and {} more'):
    """As many whole lines as fit, and how many didn't."""
    out, used = [], 0
    for i, row in enumerate(rows):
        if used + len(row) + 1 > limit - 30:
            return '\n'.join([*out, more.format(len(rows) - i)])
        out.append(row)
        used += len(row) + 1
    return '\n'.join(out)


def plural(n, one, many):
    """'1 category' / '3 categories'."""
    return f"{n} {one if n == 1 else many}"


def leaderboard_embed(board, by, period, now, line=None):
    """/leaderboard: names and numbers, and at most a line under them (wording.board). Real places (ties
    share one), the first three in gold; whoever isn't in the server, or keeps their name out of it, has theirs too, and is only counted."""
    title = {'month': now.strftime('%B'), 'year': str(now.year), 'all': 'All time'}[period]
    embed = discord.Embed(title=f'Kernels · {title}' if by == 'kernels' else title, colour=AMBER, url=f'{SITE_URL}/club?tab=leaderboard')
    rows = board.get('rows') or []
    home = by == 'films' and any(r['theatre'] != r['films'] for r in rows)       # say how many were out, once anyone's weren't
    embed.description = '\n'.join(f"{place(r['place'])} **{plain(r['user']['name'])}** {r[by]}" + (f" ({r['theatre']} at the theatre)" if home else '')
                                  for r in rows[:15]) or ('Nothing yet. Post a ticket, or type “saw Heat at AFI”, and you\'re on it.' if by == 'films'
                                                          else 'Nothing yet. Films, games and polls all earn them.')
    if line:
        embed.description += f'\n\n{line}'
    if board.get('hidden'):
        embed.set_footer(text=f"And {board['hidden']} more")
    return embed


def club_stars(f):
    """'4.3 from 5 of you'"""
    return f"{f['average']:.1f} from {f['of']} of you"


def film_ranks_embed(board, first=0, page=10):
    """The club's own ranking of the films it has rated, `page` of them from `first` on. `yours` is only there for whoever asks."""
    embed = discord.Embed(title="The club's films, ranked", colour=AMBER, url=f'{SITE_URL}/club?tab=leaderboard&of=films')
    films = board['films'][first:first + page]
    embed.description = '\n'.join(f"{place(f['place'])} **{plain(f['title'])}** {club_stars(f)}" + (f", you {f['yours']:.1f}" if f.get('yours') is not None else '')
                                  for f in films) or 'Nothing yet. It goes by the stars on what Letterboxd users in the club log.'
    if films and _image_url(films[0].get('poster_url')):
        embed.set_thumbnail(url=_image_url(films[0]['poster_url']))
    if board['total'] > first + len(films):
        embed.set_footer(text=f"And {board['total'] - first - len(films)} more")
    return embed


def short_day(iso):
    """'Sat 10/18'."""
    return datetime.fromisoformat(iso).strftime('%a %-m/%-d')


def map_url(t):
    """A theatre on Google Maps (the theatre page's map link)."""
    from urllib.parse import quote
    where = f"{t['name']}, {t.get('address') or ''}"
    return f'https://www.google.com/maps/search/?api=1&query={quote(where)}'


def with_posters(embed, d):
    """The films a post is about (poll_sheets.of_films): their posters in a row under it, or the one beside the words."""
    d = d or {}
    if d.get('sheet'):
        return _sheet(embed, d['sheet'])
    if poster := _image_url(d.get('poster_url')):
        embed.set_thumbnail(url=poster)
    return embed


def drop_embed(event):
    """A theatre's new showtimes, for the channel: how many, when, and of what."""
    p = event['payload']
    name, n = plain(p.get('theatre_name') or p.get('theatre_slug', 'A theatre')), p.get('new_showtime_count', 0)
    when = f", {wording.dates(p['date_min'], p['date_max'])}" if p.get('date_min') and p.get('date_max') else ''
    title = (f"Now tracking {name}: {plural(n, 'showtime', 'showtimes')}" if p.get('first_scrape')
             else f"{name} put up {plural(n, 'new showtime', 'new showtimes')}") + when

    films = p.get('movie_summaries', [])[:8]
    rows = []
    for m in films:
        first, count = _fmt_day(m['first_showtime']) if m.get('first_showtime') else '', m.get('showtime_count', 0)
        rows.append(f"**{plain(m['title'])}**, {first if count == 1 else f'{count} showings from {first}'}")
    # The payload lists up to 10 films; movie_ids has every film in the drop
    more = len(p.get('movie_ids') or p.get('movie_summaries', [])) - len(films)
    if more > 0:
        rows.append(f"and {plural(more, 'more film', 'more films')}")
    said = wording.on_film(p.get('on_film'), n)

    embed = discord.Embed(
        title=_short(title),
        description=(f'{said}\n\n' if said else '') + _fit(rows, 3900),
        colour=at_theatre(event.get('theatre_color')),
        url=f"{SITE_URL}/calendar?theatre={p.get('theatre_slug', '')}",
    )
    embed.set_footer(text='Tap the title to open the calendar')
    return with_posters(embed, event.get('posters'))


def owner_embed(words, title='For you, as the owner', colour=AMBER):
    """A note to the site's owner: a theatre that can't be read, a change of AI model, a key that works."""
    return discord.Embed(title=_short(title), description=words[:4000], colour=colour)


def error_embed(event):
    p = event['payload']
    name = plain(p.get('theatre_name') or p.get('theatre_slug', 'a theatre'))
    return owner_embed(lead('warning', f"The site couldn't get its showtimes, and will keep trying.\n`{(p.get('error') or 'unknown')[:180]}`"),
                       f"Trouble with {name}'s schedule", at_theatre(event.get('theatre_color')))


def and_more(names, more=0):
    """'Ana, Bo and 3 more', or '3 people' with nobody to name. `more`: the ones there's no room for, and the ones who are only ever counted: they're not
    in this server, or keep their name out of it (the backend never sends those names, and it isn't said which it is)."""
    return f"{', '.join(names)} and {more} more" if names and more else ', '.join(names) or (plural(more, 'person', 'people') if more else '')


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
        line += f" · going: {and_more([a['name'] for a in shown[:6]], (s.get('attendees_more') or 0) + max(0, len(shown) - 6))}"
    return line


NOTHING_ON = 'Nothing on the calendar for that window.'


def showtimes_embed(showtimes, title, empty_text=NOTHING_ON):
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
        line += f" · going: {and_more(row['going'][:6], row['going_more'] + max(0, len(row['going']) - 6))}"
    return line


def schedule_embed(week, title, theatre=None, empty_text=NOTHING_ON):
    """What's on: every day in the window (listings.by_day). A day shows the films
    that fit, in time order, and says how many it left out."""
    days = week['days']
    query = f'&theatres={theatre}' if theatre else ''
    embed = discord.Embed(title=title[:256], colour=at_theatre(week.get('theatre_color')),
                          url=f"{SITE_URL}/calendar{'?' + query[1:] if query else ''}")
    if not days:
        embed.description = empty_text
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


def movie_embed(showtimes, movie, rank=None):
    """Detail card for one movie + its upcoming showtimes. `rank`: its place among the films the club has rated ({rank, total})."""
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
    if rank and rank['rank']:
        desc_parts.append(f"The club: **{club_stars(rank['rank'])}**, number {rank['rank']['place']} of {rank['total']}")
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


# ─── Edit member (features/members.py) ────────────────────────────────────────

ROLES = (('viewer', 'Read-only', "Sees the club; can't RSVP, vote, comment or play"), ('member', 'Member', 'RSVP, vote, comment, react, share'),
         ('organizer', 'Organizer', "Member + runs polls, the club's theatres and games, and join requests"),
         ('admin', 'Admin', "Organizer + the club's details, invites, roles and members"))       # as the site says it (roles.js)
def when_short(iso):
    return datetime.fromisoformat(iso).strftime('%a, %b %-d, %-I:%M %p')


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
    embed.add_field(name='Kernels here', value=str(d['kernels']))
    watched = all_watched(d['watches'], d['films'])
    seen = [w for w in watched if not w.get('taken_off')][:5]
    more = (f"\n-# The list below has the latest 25. More are on the site: {SITE_URL}/people/{d['id']}?edit=1"
            if len(watched) > 25 else '')                    # what a Discord list holds
    embed.add_field(name='Last seen', inline=False, value='\n'.join(
        f"{w['title']} · {watched_when(w)}" for w in seen)[:1024 - len(more)] + more or 'Nothing yet')
    if d['log']:
        embed.add_field(name='Changes', inline=False, value='\n'.join(
            (f"~~{e['text']}~~ {e['undone']}" if e['undone'] else f"{e['text']} · {e['by']}") for e in d['log'][:6])[:1024])
    embed.set_footer(text='They see every change you make here, and who made it.')
    return embed


def news_embed(items):
    """What club admins changed for you since you were last told. Only you see it."""
    return discord.Embed(title='Changed for you', colour=AMBER, url=f'{SITE_URL}/me?tab=settings&page=account#settings-changes',
                         description='\n\n'.join(f"**{i['headline']}**" + (f"\n{i['detail']}" if i['detail'] else '')
                                                 for i in items)[:4000])


def all_watched(screenings, films):
    """Screenings and films watched anywhere else, in one list, newest first."""
    return sorted([*screenings, *films], key=lambda i: i.get('start_time') or i['seen_on'] + 'T12', reverse=True)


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


def _add_field(embed, name, lines, limit=10, last=None):
    """Add a field with as many lines as fit Discord's 1,024-character cap. `last`: a line to end on, which always fits."""
    out, used = [], len(last or '')
    for i, line in enumerate(lines):
        if i == limit or used + len(line) > 980:
            out.append(f"…and {len(lines) - i} more")
            break
        out.append(line)
        used += len(line) + 1
    if out:
        out += [last] if last else []
        embed.add_field(name=name, value='\n'.join(out)[:1024], inline=False)


def _short_when(iso):
    return datetime.fromisoformat(iso).strftime('%a %-m/%-d %-I:%M %p').replace(':00 ', ' ')


def _names(names, limit=3, more=0):
    """A few names, and how many more."""
    return and_more(names[:limit], more + max(0, len(names) - limit))


def _digest_row(x, by_day=False):
    """A film in one of the digest's sections. `note`: why it's there; the print's said once, there or by itself. `by_day`: its heading's the day."""
    at, then = datetime.fromisoformat(x['start_time']), x.get('then')
    clock = lambda at: at.strftime('%-I:%M %p').replace(':00 ', ' ')
    when = at.strftime('%a %-m/%-d') if 'T' not in x['start_time'] else clock(at) if by_day and not then else _short_when(x['start_time'])      # (announced: only the day)
    fmt = x.get('format_label') if x.get('format_label') and x['format_label'] not in (x.get('note') or '') and not then else None
    after = f", then **{plain(then['title'])}**, {clock(datetime.fromisoformat(then['start_time']))}" if then else ''
    return f"**{plain(x['title'])}**, {when}{after}, {x['theatre']}" + ''.join(f' · {plain(w)}' for w in (fmt, x.get('note')) if w)


def digest_message(digest, tag_watchers=False, line=None):
    """The weekly digest as (content, embed, tagged_watchlist_ids, plan_picks).

    `line`: what it opens with, if anything (wording.digest).
    Short by design: the backend picks the sections, trims them and says each film once
    (digest_sections.py), empty ones are skipped, and schedule
    drops are one footer line. @mentions inside an embed don't notify anyone,
    so when tag_watchers is set (the scheduled Monday post) the people to ping
    go in `content` — only for films they haven't been tagged about in two
    weeks. plan_picks are the "make plans" screenings, for Going buttons."""
    group_name = digest.get('group_name') or SITE_NAME
    embed = discord.Embed(title=_short(f'This week at the movies: {plain(group_name)}'), colour=AMBER, url=f'{SITE_URL}/calendar')
    embed.description = line
    plans = digest.get('plans', [])

    def row(item, extra=''):
        fmt = f" · {item['format_label']}" if item.get('format_label') else ''
        return f"**{plain(item['title'])}**, {_short_when(item['start_time'])}, {item['theatre']}{fmt}{extra}"

    going = digest.get('whos_going', [])
    rows = [row(s, f": {_names([plain(n) for n in s['going']], more=s.get('going_more', 0))}") for s in going[:5]]
    if len(going) > 5:
        rows.append(f'[+{len(going) - 5} more]({SITE_URL}/calendar)')
    _add_field(embed, "Who's going", rows)

    _add_field(embed, "Make plans (nobody's going yet)",
               [row(p, f"\nWant to see it: {_names([plain(n) for n in p['wanters']], 2, p.get('wanters_more', 0))}") for p in plans])
    by_day = digest.get('layout') == 'days'
    for s in digest.get('sections', []):
        there = f"+{s['more']} more" if s.get('more') else plain(s.get('see') or 'On the site')           # (a field's heading can't be a link)
        _add_field(embed, s['title'], [_digest_row(x, by_day) for x in s['rows']], last=f"[{there}]({SITE_URL}{s['path']})" if s.get('path') else None)

    tagged, pings, rows = [], {}, []
    for item in digest.get('watchlist', []):
        names = []
        if tag_watchers:                         # not named here, but marked (and emailed) all the same
            tagged += item.get('quiet_ids') or []
        for w in item['watchers']:
            if tag_watchers and w['fresh']:
                tagged.append(w['watchlist_id'])
                if w.get('discord_user_id'):
                    pings.setdefault(w['discord_user_id'], []).append(item['title'])
            names.append(f"<@{w['discord_user_id']}>" if w.get('discord_user_id') else plain(w['name']))
        if not item.get('planned') and (names or item.get('more')):   # planned: already under "Make plans"
            rows.append(f"**{plain(item['title'])}**: {and_more(names, item.get('more', 0))}")
    _add_field(embed, 'On your watchlists', rows, limit=5)

    _add_field(embed, 'Polls to vote in', [f"[{plain(p['title'])}]({page(p, 'polls')})" for p in digest.get('open_polls', [])[:3]])

    last_week = wording.last_week(digest.get('recap') or {})
    if last_week:
        embed.add_field(name='Last week', value=last_week[:1024], inline=False)

    if not embed.fields and not line:
        embed.description = 'A quiet week. Nothing on the calendar yet.'
    drops = digest.get('new_on_calendar') or []
    if drops:
        embed.set_footer(text='New on the calendar: ' + ', '.join(f"{d['theatre']} +{d['showtimes']}" for d in drops[:5]))
    with_posters(embed, digest.get('posters'))
    while len(embed) > 6000:                                           # Discord's limit for all of it
        embed.remove_field(len(embed.fields) - 1)

    content = None
    if pings:
        content = 'On your watchlists this week:\n' + '\n'.join(
            f"<@{uid}>: {', '.join(plain(t) for t in titles)}" for uid, titles in pings.items())
        content = content[:2000]
    return content, embed, tagged, plans


# ─── Polls in the channel (your ballot and the rest: play_embeds.py) ───────────

def _sheet(embed, sheet):
    """A question's pictures, or a tournament's bracket (poll_sheets.py, bracket_pictures.py: made by the site, at its
    public address)."""
    if sheet:
        embed.set_image(url=f'{SITE_URL}{sheet}')
    return embed


def answer_text(o):
    """An answer, with the line under it: "Emily Blunt (Disclosure Day)"."""
    return f"{o['text']} ({o['detail']})" if o.get('detail') else o['text']


def page(p, where):
    """The page of a poll, a challenge or a tournament: the link anybody it's sent to can take part by, when the site gives one (`path`)."""
    return SITE_URL + (p.get('path') or f"/{where}/{p.get('poll_id') or p.get('challenge_id') or p.get('tournament_id') or p.get('id')}")


def closes_line(closes_at):
    """"Voting closes <time> (<in 2 hours>)" — Discord shows it in each reader's own time."""
    if not closes_at:
        return ''
    ts = int(datetime.fromisoformat(closes_at).timestamp())
    return f"Voting closes <t:{ts}:f> (<t:{ts}:R>)"


def poll_opened_embed(p):
    embed = discord.Embed(title=_short(plain(p['title'])), colour=AMBER, url=page(p, 'polls'))
    n, live = p.get('categories', 0), p.get('reveal') == 'live' and p.get('scoring_mode') != 'none'
    what = [f"{n} categories"] if n > 1 else []
    by = f", from {plain(p['creator'])}" if p.get('creator') else ''
    embed.description = lead('poll', '\n'.join(r for r in (
        f"Voting is open{': ' + what[0] if what else ''}{by}." + (' Answers show as they come in.' if live else ''),
        p.get('how'), closes_line(p.get('closes_at'))) if r))
    embed.description += (f"\n\nTap **Vote**: your ballot is {'private until each answer is in' if live else 'private'}, "
                          'and picks save as you go.')
    _sheet(embed, p.get('sheet'))
    _live_standings(embed, p)
    return embed


def _live_standings(embed, p):
    """A live poll's announcement keeps its standings as answers come in (names only, never pings)."""
    if p.get('decided'):
        embed.add_field(name=f"Live standings, {p['decided']} of {p.get('categories', 0)} decided", inline=False,
                        value=_standings(p.get('live_top')) or 'Nobody picked those yet.')


def _standings(top):
    """'**Ana** 12 🍿, **Ben** 12 🍿, a member 9 🍿'."""
    return ', '.join(f"{_who(t.get('name'))} {t['kernels']} 🍿" for t in top or [])


def _who(name, otherwise='a member'):
    """A name in bold, or who it is without one."""
    return f'**{plain(name)}**' if name else otherwise


def poll_call_embed(p):
    """A live poll's answer as it's set, posted as a reply under the poll
    (polls.poll_call_payload): the winner, who got it, who missed. The standings
    come with it only when the lead just changed, and at the end."""
    embed = discord.Embed(title=_short(f"{plain(p['question'])}: {plain(p['answer'])}{' (corrected)' if p.get('changed') else ''}"),
                          colour=AMBER, url=page(p, 'polls'))
    right, missed = p.get('right') or [], p.get('missed') or []
    embed.description = '\n'.join(r for r in (
        plain(p.get('detail')), wording.called_it(right) if right or missed else 'Nobody voted on that one.', wording.missed_it(missed)) if r)[:4000]
    if p.get('top'):
        embed.add_field(name='Final standings' if p['decided'] == p['of'] else 'Standings', inline=False, value=_standings(p['top']))
    embed.set_footer(text=f"{_short(p['title'], 180)}, {p['decided']} of {p['of']}")
    if _image_url(p.get('picture')):
        embed.set_image(url=p['picture'])
    return embed


def poll_results_embed(p):
    embed = discord.Embed(title=_short(f"Results: {plain(p['title'])}"), colour=AMBER, url=page(p, 'polls'))
    top, voters = p.get('top') or [], p.get('voters') or 0
    if not top:
        embed.description = lead('poll', 'Nobody voted in this one.')
        return embed
    first = wording.poll_winner(p)
    rest = top[p.get('tied') or 1:] if first else top
    rows = ([first] if first else []) + [f"{_who(t['name'], 'A member')}: {t['kernels']} 🍿, {t['correct']} right" for t in rest]
    embed.description = lead('poll', '\n'.join(rows)) + f'\n\n{wording.start(wording.number(voters))} of you voted.'
    won = [f"**{plain(w['question'])}:** {plain(w['answer'])}" for w in p.get('winners') or []]
    if len(won) > 1:
        embed.description += '\n\n' + _fit(won, 3000, 'and {} more on the site')
    _sheet(embed, p.get('sheet'))
    return embed


# ─── Screening discussion threads ─────────────────────────────────────────────

def thread_name(card):
    """'SIRÂT · Thu 10/8 9:05 PM · AFI' (Discord's limit is 100)."""
    when = datetime.fromisoformat(card['start_time']).strftime('%a %-m/%-d %-I:%M %p')
    return f"{card['title']} · {when} · {card['theatre_short']}"[:100]


def _people(people, limit=10, on_site=0):
    names = [f"<@{p['discord_user_id']}>" if p.get('discord_user_id') else p['name'] for p in people[:limit]]
    return and_more(names, on_site + max(0, len(people) - limit))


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


def _club_bits(card):
    """Who in the club is going and who wants it, minus what the reasons say already."""
    club, why, bits = card.get('club') or {}, _reasons(card), []
    if club.get('you_going'):
        bits.append("you're going")
    if club.get('going') and f"{club['going']} going" not in why:
        bits.append(f"{club['going']} going")
    if club.get('wanted') and not any(r.startswith(f"{club['wanted']} ") and 'want' in r for r in why):
        bits.append(f"{club['wanted']} want{'s' if club['wanted'] == 1 else ''} it")
    return bits


def find_embed(result):
    """Find: a short list of films of one kind, linking to the same Browse view."""
    films, total = result['films'], result['total']
    embed = discord.Embed(title=result['label'][:256], colour=AMBER,
                          url=f"{SITE_URL}{result['browse_path']}")
    if not films:
        embed.description = 'Nothing matches that right now. Try more days, or fewer filters.'
        return embed
    lines = []
    for c in films:
        m = c['movie']
        extra = [f"*{' · '.join(_reasons(c))}*"] if _reasons(c) else []
        extra += _club_bits(c)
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
    embed = discord.Embed(title='For you', colour=AMBER, url=f"{SITE_URL}{result['browse_path']}")
    if not films:
        embed.description = (f"Nothing for you {when} yet. Theatres add films every week."
                             if result.get('taste_set') else
                             "Tell us what you like and this fills with films for you: pick genres under Taste, "
                             f"or set favorite films, people and theatres in Settings on the site: {SITE_URL}/me?tab=settings&page=taste")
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


def surprise_embed(pick, asked_when=None):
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
    why = _reasons(pick) + _club_bits(pick)
    if why:
        lines.append(f"**Why:** {' · '.join(why)}")
    embed = discord.Embed(title=film_title(m)[:256], description='\n'.join(lines)[:4000],
                          colour=AMBER, url=f"{SITE_URL}/films/{m['id']}")
    poster, backdrop = _image_url(m.get('poster_url')), _image_url(m.get('backdrop_url'))
    if backdrop:
        embed.set_image(url=backdrop)
        if poster:
            embed.set_thumbnail(url=poster)
    elif poster:
        embed.set_thumbnail(url=poster)
    embed.set_footer(text='Spin again for another pick')
    return embed


# ─── Shared from the site (R3d) ───────────────────────────────────────────────
# Members choose what goes to #movies; these never @-ping (plain names).

def _show_when(item):
    """'Fri 10/9 at 9:30 PM, SUNS, 35mm'."""
    at = datetime.fromisoformat(item['start_time'])
    return f"{at.strftime('%a %-m/%-d at %-I:%M %p')}, {item['theatre']}" + (f", {item['format_label']}" if item.get('format_label') else '')


def rsvp_share_embed(d):
    """"Ana's going to **Psycho**, Fri 10/9 at 9:30 PM, SUNS." and its poster, or one post for several RSVPs made in a row."""
    one = d['items'][0]
    single = len(d['items']) == 1
    return with_posters(discord.Embed(description=_rsvp_words(d), colour=at_theatre(one.get('theatre_color')) if single else AMBER), d.get('posters'))


def _rsvp_words(d):
    items = d['items']
    if len(items) == 1:
        makes = items[0].get('makes')
        return f'{wording.sharing(d)}, {_show_when(items[0])}.' + (f' That makes {wording.number(makes)}.' if makes else '')
    mixed = len({i['status'] for i in items}) > 1
    return _fit([wording.sharing(d), *(f"• **{plain(i['title'])}**, {_show_when(i)}{' (maybe)' if mixed and i['status'] == 'maybe' else ''}" for i in items)], 2000)


def invite_message(d):
    return wording.company(d)


def invite_embed(d):
    """A 'who's in?' card for one screening; its going / maybe lists stay current."""
    c = d['card']
    rows = []
    if d.get('note'):
        rows.append(f"> {d['note']}")
    rows.append(_show_when(c))
    who = []
    for key, label in (('going', 'Going'), ('maybe', 'Maybe')):
        people = c.get(key) or []
        if people or c.get(f'{key}_more'):
            who.append(f"**{label}:** "
                       f"{and_more([plain(p['name']) for p in people[:12]], (c.get(f'{key}_more') or 0) + max(0, len(people) - 12))}")
    rows.append(' · '.join(who) if who else 'Nobody has said yet.')
    rows.append('-# This screening has started.' if d.get('started') else '-# Tap Going or Maybe. It updates here and on the site.')
    embed = discord.Embed(title=_short(plain(c['title'])), url=f"{SITE_URL}{c['site_path']}",
                          description='\n'.join(rows)[:4000], colour=at_theatre(c.get('theatre_color')))
    thumb = _image_url(c.get('poster_url'))
    if thumb:
        embed.set_thumbnail(url=thumb)
    return embed


def poll_post_embed(p):
    """A poll announcement as it stands: open (vote) or closed."""
    if p.get('status', 'open') == 'open':
        return poll_opened_embed(p)
    embed = discord.Embed(title=_short(plain(p['title'])), colour=AMBER, url=page(p, 'polls'))
    embed.description = lead('poll', 'Voting is closed. ' + ('The results are on the site.' if p.get('status') == 'scored'
                                                             else 'Answers are coming in.' if p.get('decided') else 'The results are still to come.'))
    _live_standings(embed, p)
    return embed


# ─── /help ────────────────────────────────────────────────────────────────────

HELP_SECTIONS = [
    ('Start here', [
        ('/cinemabot', "a button each for what's on tonight, your picks, stubs, the leaderboard, your club's theatres, games and polls"),
        ('No account?', "none needed: the first button you press here sets you up, with 10 🍿 to start"),
        ('Not in the club?', "a poll's or a challenge's title links to a page where a name is enough to take part. Games, puzzles and polls with friends are for anybody, on the site"),
    ]),
    ('Seen something?', [
        ('Say so', '“saw Heat at AFI last night”, or a photo of the ticket or the marquee. It counts, if your club has that on'),
        ('Tap 🎟️', "on someone's post: you were there too"),
        ('Fix this film', 'press and hold (or right-click) the post, then Apps: where, when, which film, or that you didn\'t'),
        ('Letterboxd', 'connect yours in `/profile`, and the films you log there count too. For everything you ever logged, send me the file Letterboxd gives you, in a DM'),
        ('/leaderboard', "who's seen the most this month (`by:` kernels, `period:` this year, all time), and My kernels"),
    ]),
    ('Find a film', [
        ('/films', "what's on, Find, theatres and your plans, a button each"),
        ('Quicker', 'fill in `film:`, `theatre:` or `when:` (tonight, this weekend, Friday, 12/25) and it opens right there'),
        ('Find', 'in `/films`: For you, My watchlist, Surprise me, or a kind: rare, a mood, a genre… Alert me saves the search'),
        ('@CinemaBot', "ask for a rec, how anything here works, what you or the club have seen, or just talk movies. In a DM, no need to tag me. Good bot, bad bot: I hear those too"),
    ]),
    ('Go with people', [
        ('Going', "in `/films`, pick a film, then a showing: Going, Maybe or Can't go. Only you see it, with a button to post it"),
        ('Discuss', "on a showing: its thread. Ask who's in is there too"),
        ('My plans', "in `/films`: what you're going to"),
    ]),
    ('Play', [
        ('/play', "what's waiting on you, and every game a button away"),
        ('Quicker', 'fill in `game:` and it opens right there, or `against:` to challenge someone'),
        ('Puzzles', "in `/play`: one a day, the same for everybody, and all seven games any time. `answer:` lists films as you type a title"),
        ('Trivia', "in `/play`: the question of the day, then more at any level. For films to put in order, press the letters first to last, then Submit"),
        ('Challenges', "in `/play`: one game or a gauntlet, against up to three people"),
        ('Closest', "in `/play`: everybody guesses what a film made, without going over"),
        ('Tournaments', 'in `/play`: a bracket for 3 or more, with everyone you want in it picked at once'),
        ('Suggest a puzzle', "in `/play`, Quiz games: a film's story in emojis, for Emoji plot once an organizer says yes"),
        ('Post it', 'how a round went, your bingo card or a roast: only you see it until you post it, and never the answers'),
        ('Polls', "in `/play`: what's open, and your ballot. Organizers make them there, and mark the answers"),
    ]),
    ('You and the club', [
        ('/profile', "yours: stubs (check in, fix one), watchlist, stats, your stars next to everyone's, your month on a card. Then your settings: taste, Letterboxd, alerts, privacy (what I say about you) and account"),
        ('Someone else', "`/profile member:` their stubs, stats, month and watchlist, compare, give kernels"),
        ('/club', "the leaderboard, your films ranked, the month's card and the year's, theatres and keys, and Members"),
        ('Invite someone', "in `/club`, Members: your own link, for a friend. Organizers answer whoever asks"),
        ('Quotes', 'in `/club`: a line from a film, and add, find or fix one. Name a film in any channel and I might say one'),
        ('By myself', "what's on tonight, milestones, new stats and the month's card, if your club has them on. To keep your name out of all of it: `/profile`, Privacy"),
        ('In a DM', "most of this works there too, for a club you're in. In none? `/films` works for anybody"),
        ('Club settings', "in `/club`, for organizers: what I post, who sees answers, which games are on and what comes up each day"),
    ]),
]
ADMIN_HELP = ('For server admins (members don\'t see these)', [
    ('/setup', "connect this server to your club, see where I post, or move me. Club settings are there too"),
    ('/quiet', "stop my AI replies for 15 minutes, an hour, the night, or until you turn them back on. It's right away. Organizers have it in `/club`, Club settings"),
    ('Edit member', 'press and hold (or right-click) someone, then Apps: their Letterboxd and watches'),
    ('Members', "in `/club`, for the club's admins: Edit someone, and No Letterboxd yet, with a box for each and a Connect button for the channel"),
])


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
    head = [t.get('address') or '', t.get('area_label') or '',
            plural(t.get('films_month') or 0, 'film', 'films') + ' in the next month']
    embed = discord.Embed(title=t['name'][:256], colour=at_theatre(t.get('color')),
                          url=f"{SITE_URL}/theatres/{t['slug']}", description='\n'.join(h for h in head if h))
    week = [f"**[{film_title(c['movie'])}]({SITE_URL}/films/{c['movie']['id']})** — {_next_line(c)}" for c in t.get('week') or []]
    if t.get('week_total', 0) > len(week):
        week.append(f"…and {t['week_total'] - len(week)} more. Pick one below or see them all on the site.")
    _add_field(embed, 'This week', week or ['Nothing on the schedule this week.'])
    soon = [f"**{film_title(a['movie'])}** — {short_day(a['date'])}" for a in t.get('announced') or []]
    _add_field(embed, 'Coming soon (not on sale yet)', soon, limit=5)
    _add_field(embed, 'For you here', [f"**{film_title(c['movie'])}** — " + (' · '.join(_reasons(c)) or _next_line(c))
                                       for c in t.get('for_you') or []], limit=3)
    n = t.get('notes') or {}
    if n.get('tags'):
        embed.add_field(name="Members' notes lately", inline=False, value=(
            ' · '.join(f"{x['emoji']} {x['label']} ×{x['count']}" for x in n['tags'][:6])
            + f"\n-# from {plural(n['screenings'], 'screening', 'screenings')}")[:1024])
    return embed


def alerts_embed(items, title=None, sheet=None):
    """Your alerts (R8), bundled: everything new for you from one scrape run
    (`title`: what the server calls several at once, `sheet`: their films' posters)."""
    one = len(items) == 1
    embed = discord.Embed(title=_short(items[0]['headline'] if one else title or f'{len(items)} updates on your watchlist'),
                          colour=at_theatre(items[0].get('theatre_color')) if one else AMBER, url=items[0]['url'] if one else SITE_URL)
    if one:
        embed.description = items[0]['detail']
    else:
        embed.description = '\n'.join(f"**[{it['headline']}]({it['url']})**\n{it['detail']}" for it in items[:15])[:4000]
        if len(items) > 15:
            embed.description += f'\n…and {len(items) - 15} more on the site.'
    if sheet and not one:
        _sheet(embed, sheet)
    elif poster := _image_url(items[0].get('poster_url')):
        embed.set_thumbnail(url=poster)
    embed.set_footer(text='Change what you get and where: /profile, Alerts')
    return embed


def kernel_parts(k):
    """'polls 12 · going out 20 · from members 3' — where someone's kernels came
    from (trivia and bingo only once there's some)."""
    return ' · '.join(f'{label} {k.get(key, 0)}' for key, label in (('polls', 'polls'), ('going_out', 'going out'),
                                                                     ('trivia', 'trivia'), ('bingo', 'bingo'),
                                                                     ('games', 'games'), ('challenges', 'challenges'),
                                                                     ('members', 'from members'), ('admin', 'from a club admin'), ('starter', 'to start with'))
                      if key not in ('trivia', 'bingo', 'games', 'challenges', 'admin', 'starter') or k.get(key))


def kernels_embed(k):
    """My kernels: your total, where it came from, this week's allowance, and how to earn more."""
    d, r, a = k['detail'], k['rules'], k['allowance']
    embed = discord.Embed(title=f"Your kernels: {k['kernels']}", colour=AMBER, url=f'{SITE_URL}/play/kernels',
                          description=kernel_parts(k))
    embed.add_field(name='Going out', inline=False, value=(
        f"Checked in +{d['went']} · at home +{d['home']} · planned it +{d['planned']} · trailblazer +{d['trailblazer']} · crew nights +{d['crew']}"))
    embed.add_field(name='This week', inline=False, value=(
        f"{a['give_left']} to give, {a['take_left']} to take. Give kernels on someone's `/profile`, "
        f"or the feed at {SITE_URL}/feed (resets Monday)"))
    embed.add_field(name='How to earn', inline=False, value='\n'.join([
        f"• Check in after a screening: **+{r['went']}** (+{r['planned']} more if you'd said you were going)",
        f"• Watch a film at home and log it on Letterboxd: **+{r['home']}** (up to {r['home_per_day']} a day)",
        f"• Be first going to a screening: **+1** for each member who joins (up to {r['trailblazer_max']})",
        f"• Crew night, when {r['crew_min']}+ members check in to the same screening: **+{r['crew']}** each",
        '• Right picks in scored polls',
        f"• Members can give you up to {r['give']} a week for what you do (and take a few back)"]))
    games = [
        *([f"• Question of the day: {by_level(r['trivia'])} for a right answer"] if r.get('trivia') else []),
        *([f"• Anytime trivia: {by_level(r['trivia_anytime']['each'])} each, up to {r['trivia_anytime']['per_day']} a day"]
          if r.get('trivia_anytime') else []),
        *([f"• Repertory bingo: **+{r['bingo']['line']}** for a line, **+{r['bingo']['full']}** for the full card"]
          if r.get('bingo') else []),
        *[f"• {g['label']}: " + ('**3 / 2 / 1** by how much you needed to see' if g.get('by_step') else f"**+{g['each']}** a right call")
          + f", up to {g['per_day']} a day" for g in r.get('games') or []]]
    if games:                                                    # a field of their own: with every game on, the two are longer than Discord takes in one
        embed.add_field(name='The games in /play', inline=False, value='\n'.join(games))
    return embed


LETTERS = 'ABCD'


def letters(q):
    """What the buttons under a question say: a letter for each answer, or just Before and After."""
    return q['options'] if q['options'] == ['Before', 'After'] else LETTERS[:len(q['options'])]


def question_title(q, name):
    """'Question of the day: pick the poster'."""
    what = q.get('what')                                        # (none on a question from before there were kinds)
    return f'{name}: {what[0].lower()}{what[1:]}' if what else name


def question_words(q, placed=()):
    """A trivia question in words (questions.view): what it asks and its answers, lettered. To put in order, with the
    places given so far (`placed`); once it's answered, the right one in bold, theirs, and a word about each."""
    asked, _, clue = q['prompt'].partition('\n')
    out = [plain(asked), *([f'# {clue}' if q['kind'] == 'emoji' else plain(clue)] if clue else [])]
    if q.get('instead'):                                        # its picture can't be shown: a hint
        out.append(f"-# {plain(q['instead'])}.")
    done, notes, yours = q.get('answer') is not None, q.get('notes') or [None] * len(q['options']), q.get('yours')
    if done and q.get('order'):
        rows = [f"**{n + 1}.** {plain(q['options'][i])}{f', {plain(notes[i])}' if notes[i] else ''}"
                f"{f' (you had it {wording.nth(yours.index(i) + 1)})' if yours and yours[n] != i else ''}" for n, i in enumerate(q['order'])]
        return '\n'.join([*out, '', *rows])
    if not done and letters(q) == q['options']:                 # the buttons say them
        return '\n'.join(out)
    picked = (q.get('mine') or {}).get('choice')
    rows = [f"{f'**{x}.** ' if x != o else ''}{f'**{plain(o)}**' if done and i == q['answer'] else plain(o)}"
            f"{f' ({wording.nth(placed.index(i) + 1)})' if i in placed else ' (yours)' if done and i == picked else ''}"
            f"{chr(10) + '-# ' + plain(notes[i]) if done and notes[i] else ''}" for i, (x, o) in enumerate(zip(letters(q), q['options']))]
    if q.get('shape') == 'order':
        left = len(rows) - len(placed)
        rows += ['', 'Press the letters in order, first to last.' if not placed else 'All placed. Submit it, or undo one.' if not left
                 else f'{wording.start(wording.number(len(placed)))} placed, {wording.number(left)} to go.']
    return '\n'.join([*out, '', *rows])


def question_picture(embed, q):
    """Its picture: the answers' posters as one, or what it's asking about; beside the words, the film or person it was
    about. None there, or one that won't load: Discord shows the words by themselves."""
    above, after = q.get('above') or [], q.get('after') or []
    asked = bool(above) and above[0].get('asked')
    big = q.get('sheet') or asked and above[0]['url']
    if big:
        embed.set_image(url=big if _image_url(big) else f'{SITE_URL}{big}')
    small = _image_url(after[0]['url'] if after else None if big else above[0]['url'] if above else (q.get('movie') or {}).get('poster_url'))
    if small:
        embed.set_thumbnail(url=small)
    return embed


def trivia_embed(q, yesterday=None, title='Question of the day', placed=(), posted=False, puzzle=None):
    """The question of the day (R10d), or one somebody asked for: how hard it is and what it's worth (R15), and
    yesterday's answer underneath when there was one. `posted`: in the channel, with the day's `puzzle` if the club plays it."""
    words = question_words(q, placed)
    embed = question_picture(discord.Embed(title=question_title(q, title), colour=AMBER, url=f'{SITE_URL}/play/trivia',
                                           description=lead('trivia', words) if posted else words), q)
    if yesterday and yesterday.get('answer') is not None:
        embed.add_field(name='Yesterday', inline=False, value=f"{plain(_short(yesterday['prompt'], 300))}\n{wording.yesterday(yesterday)}"[:1024])
    if puzzle:
        embed.add_field(name=f"Today's puzzle: {puzzle['label']}", inline=False, value=puzzle['blurb'])
    left = q.get('kernels_left_today')
    worth = f"{q.get('kernels', 2)} 🍿" if left is None or left > 0 else "just for fun (today's anytime kernels are used up)"
    level = LEVELS.get(q.get('difficulty'))
    embed.set_footer(text=f"{f'{level}, {worth}' if level else wording.start(worth)}. One try, and only you see how you did.")
    return embed


def bingo_card_post_embed(post):
    """The month's card in the channel (R14): its eight squares around the free middle, drawn, and what each one asks for."""
    rules = post['rules']
    embed = discord.Embed(title=f"{post['month_label']}'s bingo card", colour=AMBER, url=f'{SITE_URL}/play/bingo',
                          description='Fills in by itself as you see films this month. The middle is free.\n\n'
                                      + '\n'.join(f"**{s['label']}**: {s['hint']}" for s in post['squares']))
    embed.set_footer(text=f"A line of three is bingo, +{rules['line']} 🍿. The full card is +{rules['full']} 🍿.")
    return _sheet(embed, post.get('sheet'))


def bingo_win_embed(post):
    """A win in the channel (R14): who, what did it, and their card."""
    what = [f"The “{post['square']}” square did it." if post.get('square') else None,
            f"+{post['kernels']} 🍿" if post.get('kernels') else None]                  # (a post from before Dec 2026 doesn't say)
    return _sheet(discord.Embed(title=_short(wording.bingo_win(post)), colour=AMBER, url=f'{SITE_URL}/play/bingo',
                                description=' '.join(w for w in what if w) or None), post.get('sheet'))


LEVELS = {'easy': 'Easy', 'medium': 'Medium', 'hard': 'Hard'}


def _year_film(f):
    return f"**{f['title']}**" + (f" ({f['year']})" if f.get('year') else '')


def said_last(last):
    """How the last answer went: kernels for a solo round, points in a challenge."""
    if not last:
        return ''
    if last.get('timeout'):
        return 'Time ran out on that one.'
    got = f" +{last['points']}" if last.get('points') else f" +{last['paid']} 🍿" if last.get('paid') else ''
    return f'Right.{got}' if last.get('right') else 'Not quite.'


def game_title(r):
    """A round's game, and how it's played: "Higher or lower, the 1980s"."""
    return f"{r['label']}, {r['mode_label']}" if r.get('mode_label') else r['label']


def _run(r, said):
    """Where a run of Higher or lower is, or how it ended. By anything but the year, the backend has the words for it (compare.py)."""
    cur, nxt, w = r['current'], r['next'], r.get('words')
    if w:
        def bold(text, f):
            for part in (f['title'], f.get('says')):
                text = text.replace(plain(part), f'**{plain(part)}**', 1) if part else text
            return text
        w = {k: plain(v) if v else v for k, v in w.items()}
        note = f"\n-# {w['note']}" if w['note'] else ''
        if r['done']:
            return f"{said}\n{bold(w['answer'], nxt)}. {bold(w['own'], cur)}.{note}\n\nYour run ends at **{r['score']}**"
        return f"{said + chr(10) if said else ''}{bold(w['own'], cur)}.\n\n{bold(w['ask'], {'title': nxt['title']})}\n-# {r['score']} in a row{note}"
    if r['done']:
        return (f"{said}\n{_year_film(nxt)} came out in **{nxt['year']}**, "
                f"{'before' if nxt['year'] < cur['year'] else 'after'} {_year_film(cur)}.\n\n"
                f"Your run ends at **{r['score']}**")
    return (f"{said + chr(10) if said else ''}{_year_film(cur)}\n\nDid **{nxt['title']}** come out before or after "
            f"{cur['year']}?\n-# {r['score']} in a row")


def quiz_round_embed(r, placed=()):
    """A quiz round (R15): what to answer, or once it's over, how it went. (Trivia is only in a challenge; `placed`: question_words.)"""
    said = said_last(r.get('last'))
    if r['kind'] == 'higher_lower':
        body = _run(r, said)
    elif r['kind'] == 'trivia':
        body = f"{said + chr(10) if said else ''}{question_words(r, placed)}"
    elif r['kind'] == 'connect':
        import puzzle_embeds                                     # (it draws on this one)
        body = f"{said + chr(10) if said else ''}{puzzle_embeds.connecting(r['play'])}"
    else:
        right, yours = (r.get('answer'), r.get('picked')) if r['done'] else (None, None)
        played = [f", played by {p['name']}" for p in r.get('players') or []] or [''] * 4
        opts = '\n'.join(f"**{LETTERS[i]}.** {f'**{o}**' if i == right else o}{played[i]}{' (yours)' if i == yours else ''}" for i, o in enumerate(r['options']))
        if r.get('line'):
            whole = f"“{r['quote']}”\n{r['by']}, in {_year_film(r['film'])}" if r['done'] else f"“{r['line']} …”\n\nHow does it end, in {_year_film(r['film'])}?"
            body = f"{said + chr(10) if said else ''}{whole}\n\n{opts}"
        elif r['kind'] == 'who_said':
            body = f"{said + chr(10) if said else ''}“{r['quote']}”\n\nWho says it in {_year_film(r['film'])}?\n\n{opts}"
        elif r['kind'] == 'emoji':
            body = f"{said + chr(10) if said else ''}# {r['emojis']}\n\nWhich film is this?\n\n{opts}"
        elif r['kind'] == 'reviews':
            frm = {'club': "from a club member's Letterboxd diary", 'tmdb': 'from a review on TMDB'}
            clues = '\n'.join(f"> {c['text']}\n-# {wording.start(frm.get(c['from'], ''))}" for c in r['clues'])
            body = f"{said + chr(10) if said else ''}{clues}\n\nWhich film?\n\n{opts}"
        else:
            cast = ''.join(f"{plain(p['name'])}\n" for p in r.get('faces') or [])
            body = f"{said + chr(10) if said else ''}{cast}{r.get('ask') or 'Which film is this still from?'}\n\n{opts}"
        if r['done'] and r.get('film') and r['kind'] != 'who_said':
            body += f"\n\nIt's {_year_film(r['film'])}."
    embed = discord.Embed(title=question_title(r, game_title(r)), colour=AMBER, url=f'{SITE_URL}/play/games', description=body)
    if r['kind'] == 'trivia':
        question_picture(embed, r)
    else:
        _sheet(embed, r.get('sheet'))
    if r.get('image'):
        embed.set_image(url=f"{SITE_URL}{r['image']}")
    poster = r['done'] and _image_url((r.get('film') or {}).get('poster_url'))
    if poster:
        embed.set_thumbnail(url=poster)
    worth = ('' if r['done'] else f"Worth {r['worth']} 🍿 now, " if r.get('by_step') else f"{r['each']} 🍿 a right call, ")
    embed.set_footer(text=wording.start(f"{worth}{r['left_today']} left to earn today. Only you see this."))
    return embed


# ─── Challenges ───────────────────────────────────────────────────────────────

STATUS_WORDS = {'invited': 'invited', 'accepted': 'in', 'finished': 'played', 'forfeit': "didn't play",
                'declined': 'declined', 'expired': 'never answered'}


def _signed(n):
    return f"{n:+d}".replace('-', '−')


def challenge_post_embed(p):
    """A challenge's post in the club's channel (challenges.post_payload):
    names only, never pings; members who said Never stay unnamed."""
    game, done = p['game'], p['status'] == 'done'
    if p.get('games', 1) > 1:
        length = f"{p['games']} games ({game.partition(': ')[2]})"
    else:                                                    # (while it's open, the title says which game)
        length = (f'{game}, ' if done else '') + (plural(p['questions'], *(('pair', 'pairs') if p.get('kind') == 'connect' else ('question', 'questions'))) if p.get('questions') else 'one run')
    stake, cup = (f"{p['stake']} 🍿 each" + ('' if done else f", pot {p['pot']} 🍿")) if p['stake'] else 'for bragging rights', p.get('tournament')
    title, said_it_all = wording.challenge_result(p) if done else (wording.challenge_opens(p), False)
    if p['status'] == 'cancelled':
        title = f"{'Declined' if p.get('declined') else 'Called off'}: {game}"
    rows = [f"{cup['title']}. {wording.start(length)}." if cup else f'{length}, {stake}']      # (what a match is for is on the tournament's post)
    if p['status'] == 'open':
        rows.append(closes_line(p['closes_at']).replace('Voting closes', 'Closes'))
    if not said_it_all:
        rows.append('')
        for x in sorted(p['players'], key=lambda x: -(x['score'] if x.get('score') is not None else -1)):
            how = STATUS_WORDS.get(x['status'], x['status'])
            if x['status'] == 'finished' and done and x.get('rounds_won') is not None:
                how = plural(x['rounds_won'], 'game', 'games')
            elif x['status'] == 'finished' and x.get('score') is not None:
                how = str(x['score'])
            net = f" ({_signed(x['net'])} 🍿)" if x.get('net') is not None and p['stake'] else ''
            rows.append(f"{_who(x.get('name'), 'A member')}: {how}{net}")
    rows += ['', wording.seats(p['seats_left'])] if p['status'] == 'open' and p['seats_left'] else []
    rows += _backing(p, 'the first one finishes')
    return discord.Embed(title=_short(title), colour=AMBER, description=lead('challenge', _fit(rows, 4000)), url=page(p, 'challenges'))


def _backing(p, until):
    """Under a challenge's or a tournament's post: what's been put on its players."""
    b = p['backing']
    if not (b['count'] or b['open']):
        return []
    return ['', '. '.join(([f"{b['total']} 🍿 backing from {b['count']}"] if b['count'] else [])
                          + ([f'You can back a player until {until}'] if b['open'] else [])) + '.']


def tournament_post_embed(p):
    """A tournament's post in the club's channel (tournaments.post_payload):
    names only, never pings; members who said Never stay unnamed."""
    payout = p['payout'].lower() if 'all' in p['payout'] else f"split {p['payout']}"        # winner takes all, or 60 / 30 / 10
    rows = [f"{p['title']}. {p['game']}. "
            + (f"{p['stake']} 🍿 to enter, pot {p['pot']} 🍿, {payout}." if p['stake'] else 'For bragging rights.')]
    if p['status'] == 'open':
        rows.append(closes_line(p['closes_at']).replace('Voting closes', 'Entries close'))
        rows.append('In: ' + ', '.join(_who(x['name']) for x in p['players'] if x['status'] == 'accepted'))
        if p['seats_left']:
            rows.append(wording.seats(p['seats_left']))
    if p['status'] == 'done' and (said := wording.cup_places(p)):
        rows += ['', said]
    ms = p.get('matches') or []
    if ms and p['status'] != 'open':
        def line(m):                                       # the winner first, in bold
            a, b = (m['b'], m['a']) if m['winner'] == 'b' else (m['a'], m['b'])
            return f"{m['label']}: " + (f"{_who(a)} beat {plain(b) or 'a member'}" if m['winner'] else
                                        f"{plain(a) or 'a member'} and {plain(b) or 'a member'}{', on now' if m['status'] == 'open' else ''}")
        recent = [m for m in ms if m['status'] == 'open'] + [m for m in ms if m['status'] == 'done'][-2 if p.get('sheet') else -5:]      # the picture has the rest
        rows += ['', *[line(m) for m in recent[:8]]]
    rows += _backing(p, 'the first match is decided')
    return _sheet(discord.Embed(title=_short(wording.cup_title(p)), colour=AMBER, description=lead('tournament', _fit(rows, 4000)),
                                url=page(p, 'tournaments')), p.get('sheet'))


def challenge_question_embed(q, placed=()):
    """A challenge question: the solo round's look, with the clock and where you are."""
    embed = quiz_round_embed(q, placed)
    if not q['done'] and q.get('ends_at'):
        ts = int(datetime.fromisoformat(q['ends_at'].replace('Z', '+00:00')).timestamp())
        embed.description = f"{embed.description}\n\nTime's up <t:{ts}:R>"[:4000]
    game = f"Game {q['round'] + 1} of {q['rounds']}, {q['label']}. " if q.get('rounds', 1) > 1 else ''
    worth = f"Worth {q['worth']} now. " if q.get('worth') and not q['done'] else ''
    embed.set_footer(text=f"{game}{'Pair' if q['kind'] == 'connect' else 'Question'} {q['q'] + 1}{' of ' + str(q['of']) if q['kind'] != 'higher_lower' else ''}. "
                          f"{worth}Your score so far: {q['score']}. Only you see this.")
    return embed


def by_level(table):
    """{'easy': 1, 'medium': 2, 'hard': 3} → "**+1** easy · **+2** medium · **+3** hard" (trivia's kernels, R15)."""
    return ' · '.join(f"**+{table[k]}** {k}" for k in LEVELS if k in table)


def review_note(post, error=None):
    """The line above a game post in an organizer's or admin's DM (R14). The buttons there are theirs, so it says which the channel gets."""
    status = post.get('status')
    if error:
        return error
    if status == 'waiting':
        what = 'the question of the day' if post['kind'] == 'trivia' else 'the bingo card'
        extra = f" The answer: **{plain(post['checked']['right'])}**." if post.get('checked') else ''
        buttons = 'a My card button' if post['kind'] != 'trivia' else 'a button for each answer' + (", and Play today's puzzle" if post.get('puzzle') else '')
        return f"Waiting for your OK: here's {what} as it'll look in the club's channel, where it has {buttons}.{extra}"
    if status == 'skipped' and post.get('until'):
        return f"Skipped, so nothing was posted. Changed your mind? You can post it after all until {post['until']}."
    return {'approved': "Approved. It goes up in the club's channel in a minute.", 'posted': "Posted in the club's channel.",
            'skipped': 'Skipped. Nothing was posted.', 'expired': 'Too late. Nothing was posted.'}.get(status, '')


def help_embed(admin=False):
    """/help: the commands, grouped, one line each. `admin`: the ones only server admins see too."""
    embed = discord.Embed(title='CinemaBot quick guide', colour=AMBER, url=f'{SITE_URL}/help',
                          description=f'No setup and no sign-up: everything here works as soon as you use it.\n**Full guide**: {SITE_URL}/help')
    for name, rows in HELP_SECTIONS + ([ADMIN_HELP] if admin else []):
        embed.add_field(name=name, inline=False, value='\n'.join(f'`{cmd}` {what}' if cmd.startswith(('/', '@')) else f'**{cmd}** {what}'
                                                                 for cmd, what in rows))
    embed.set_footer(text=f'Calendar, Discover and your lists: {SITE_URL}\nFilm details and posters: TMDB, which doesn’t endorse this bot, and OMDb. Credits: {SITE_URL}/help#credits')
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


def _clocks(shows):
    """When each one starts: 7:15, or 7:15 PM if they aren't all in the evening."""
    at = [datetime.fromisoformat(s['start_time']) for s in shows]
    evening = all(t.hour >= 17 for t in at)
    return [t.strftime('%-I:%M' if evening else '%-I:%M %p') for t in at], evening or all(t.hour >= 17 or t.hour < 5 for t in at)


def _who_is(s, key, label, only_counted):
    """'Going: Ana, Bo and 2 more', or '2 going' when nobody's named: only who said so in the channel themselves is (club_news.tonight)."""
    named, rest = s[key][:NAMES_SHOWN], len(s[key][NAMES_SHOWN:]) + s[f'{key}_more']
    return f"{label}: {', '.join(map(plain, named))}{f' and {rest} more' if rest else ''}" if named else only_counted(rest) if rest else None


WHO = (('going', 'Going', '{} going'.format), ('maybe', 'Maybe', '{} maybe'.format), ('watch', 'Watchlist', lambda n: f"On {plural(n, 'watchlist', 'watchlists')}"))


def tonight_embed(shows, line=None, posters=None):
    """What's on tonight that someone here is going to, or wants to see, and the films' posters. `line`: what it says over them,
    if anything (wording.tonight)."""
    clocks, evening = _clocks(shows)
    rows = []
    for s, clock in zip(shows, clocks):
        what = [f"[{plain(s['title'])}]({SITE_URL}/calendar?showtime={s['showtime_id']})", s['theatre'], s['format_label'], s['note']]
        who = [said for row in WHO if (said := _who_is(s, *row))]
        rows.append(f"**{clock}** " + ', '.join(w for w in what if w) + ('\n' + '. '.join(who) + '\n' if who else '\n'))
    return with_posters(discord.Embed(title='Tonight' if evening else 'Today', colour=AMBER,
                                      description=(f'{line}\n\n' if line else '') + _fit(rows, 3800).strip()), posters)


def im_in(shows):
    """The button for each: "I'm in, 7:15", or the film's title when two start together."""
    clocks, _ = _clocks(shows)
    return [f"I'm in, {clock if clocks.count(clock) == 1 else s['title']}"[:80] for s, clock in zip(shows, clocks)]


def milestones_embed(posts):
    """Milestones, a line each: somebody's 25th film, with its poster, or a theatre's key with someone new."""
    posters = [p['poster_url'] for p in posts if p.get('poster_url')]
    return with_posters(discord.Embed(colour=AMBER, description=lead('key' if posts[0]['what'] == 'key' else 'stub', _fit([wording.milestone(p) for p in posts], 3900))),
                        {'poster_url': posters[0]} if len(posters) == 1 else None)


def recap_text(card):
    """A month's card (or a year's) in words: the club's, or somebody's own, which comes with its first sentence."""
    head = plain(card['says']) if card.get('says') else (f"**{card['title']}**: {card['films']} film{'' if card['films'] == 1 else 's'}"
                                                         + (f", {card['together']} together" if card['together'] else ''))
    return '\n'.join([head, *(f'{what}: {plain(who)}' for what, who in card['lines'])])


def everyone_text(title, rows, limit=3400):
    """A year's line for everyone, in words: `rows` is [[name, their line]]."""
    head = f'**A line for everyone, {title}**\n'
    return head + _fit([f'{plain(name)}: {plain(line)}' for name, line in rows], limit - len(head))


def keys_text(keys):
    """Who holds which theatre's key, a line each, and the closest race for one."""
    if not keys['held']:
        return f"Nobody holds a key yet. {keys['takes']} visits to a theatre this year takes its key."
    race = wording.closest_key(keys)
    return _fit([f"**{plain(k['name'])}**: {', '.join(k['theatres'])}" for k in keys['held']], 3800) + (f'\n\n{race}' if race else '')


# ─── Servers (/setup) ─────────────────────────────────────────────────────────

def missing_permissions_embed(server_name, channel, missing):
    """A DM to whoever connected a server when the bot loses something it needs."""
    where = getattr(channel, 'mention', None) or 'its channel'
    return discord.Embed(title=_short(f"Something's missing in {plain(server_name)}"), colour=AMBER, description=lead('lock', (
        f"I can't do everything in {where} anymore. Turn these on for me again:\n"
        + '\n'.join(f'• {m}' for m in missing) + "\n\nThey're in the channel's permissions, or Server Settings, Integrations.")))


def joined_server_embed():
    """Posted once when the bot is added to a server."""
    embed = discord.Embed(title="I'm CinemaBot", colour=AMBER, url=f'{SITE_URL}/help')
    embed.description = ("I keep track of what's playing and what your club has seen.\n\n"
                         f"To connect me, a club admin makes a code on {SITE_URL} (Club settings, Discord server), "
                         "then a server admin runs `/setup code:…` in the channel I should use. "
                         "Until then, `/films` works for anyone.")
    return embed
