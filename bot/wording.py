"""What the bot's own posts say in a sentence, and when they say nothing. embeds.py lays the posts out.

The rules, for every one of them:
- At most one line in a post that isn't data, first or last.
- It has to be true of that very post, from what's in it: a tie, a last showing, a gap of one. Nothing
  worth saying: no line. There's no list of jokes to pick from.
- Never the same line twice running in one channel (pick(), given what was said last).
- Never at the expense of whoever's last or behind. They're about who's ahead, and who's going.
- The only names are ones the backend sent for that post: it leaves out whoever said Never. Nobody is
  "they", "he" or "she": it's their name again, or a sentence that doesn't need it.
- Plain and short. No exclamation marks, no em dashes, and no emoji but the popcorn beside an amount.
"""
import re
from datetime import date, datetime, timedelta

from discord.utils import escape_markdown

NUMBERS = ('no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten')
NTHS = ('', 'first', 'second', 'third', 'fourth', 'fifth', 'sixth', 'seventh', 'eighth', 'ninth', 'tenth')
SOMEONE = 'someone'                       # who isn't named here

_said = {}                                # channel id → the last line on a leaderboard there (until the bot restarts)


def pick(lines, last=None):
    """The first of [(which, the line or None)] there's something to say in, other than `last`, the one said
    here the time before: (which, line), or (None, None)."""
    return next(((which, line) for which, line in lines if line and which != last), (None, None))


def pick_in(channel_id, lines):
    """The same for a post people ask for, in a channel: what was said there last is kept here."""
    which, line = pick(lines, _said.get(channel_id))
    _said[channel_id] = which
    return line


# ─── Words ────────────────────────────────────────────────────────────────────

def plain(text):
    """A name or a title as it's written: no links or bold."""
    return escape_markdown(text or '')


def number(n):
    """'three', and '12' from eleven up."""
    return NUMBERS[n] if 0 <= n < len(NUMBERS) else str(n)


def nth(n):
    """'1st', '2nd', '11th'."""
    return f"{n}{'th' if 10 < n % 100 < 14 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def start(text):
    """With a capital, to start a sentence."""
    return text[:1].upper() + text[1:]


def both(names):
    """'Ana', 'Ana and Bo', 'Ana, Bo and Cy'."""
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def is_(who):
    """"Ana's", or "James is", for before "going"."""
    return f'{who} is' if not who[-1:].isalpha() or who[-1:].lower() in 'sxz' else f"{who}'s"


def _at(show):
    return datetime.fromisoformat(show['start_time'])


def clock(at):
    """'7', '7:15' in the evening; '2:30 PM', 'noon' or '10 AM' before that."""
    if (at.hour, at.minute) in ((0, 0), (12, 0)):
        return 'noon' if at.hour else 'midnight'
    return at.strftime('%-I:%M' if at.hour >= 17 else '%-I:%M %p').replace(':00', '')


def dates(first, last):
    """'January 2 to 18', 'January 30 to February 6', 'January 2'."""
    a, b = datetime.fromisoformat(first), datetime.fromisoformat(last)
    if a.date() == b.date():
        return a.strftime('%B %-d')
    return f"{a.strftime('%B %-d')} to {b.strftime('%-d' if (a.year, a.month) == (b.year, b.month) else '%B %-d')}"


def when_it_was(at, now):
    """'last night', 'yesterday', 'today', 'on Thursday', 'on Friday 1/2': a screening that's over, from `now`."""
    days = (now.date() - at.date()).days
    if (days == 1 and at.hour >= 17) or (days == 0 and at.hour < 5):
        return 'last night'
    if days in (0, 1):
        return ('today', 'yesterday')[days] if at.hour < 17 or days else 'tonight'
    return at.strftime('on %A' if 1 < days < 7 else 'on %A %-m/%-d')


def day_it_was(at, now):
    """'today', 'yesterday', 'on Thursday', 'on December 2': something that happened, from `now`."""
    days = (now.date() - at.date()).days
    return ('today', 'yesterday')[max(days, 0)] if days < 2 else at.strftime('on %A' if days < 7 else 'on %B %-d')


# ─── What's on ────────────────────────────────────────────────────────────────

ENOUGH_GOING = 3                          # to be worth a line of their own


def tonight(shows, last=None):
    """Over Tonight's list: (which line, the line)."""
    on = [s for s in shows if s['note'] != 'cancelled']
    can_go = [s for s in on if s['open'] and not s['note']]
    going = lambda s: len(s['going']) + s['going_more']
    final = list(dict.fromkeys(plain(s['title']) for s in can_go if s.get('last')))
    most = max(map(going, on), default=0)
    there = [s for s in on if going(s) == most]
    alone = [s for s in can_go if s['going'] and going(s) == 1 and not (s['maybe'] or s['maybe_more'])]
    late = [s for s in on if _lets_out_late(s)]
    return pick([
        ('last chance', f'Last chance for {both(final)}.' if 0 < len(final) < 3 else None),
        ('together', f"{start(number(most))} of you at {plain(there[0]['title'])} {'tonight' if _is_evening(_at(there[0])) else 'today'}."
         if most >= ENOUGH_GOING and len(there) == 1 else None),
        ('anyone else', f"{is_(plain(alone[0]['going'][0]))} going to {'this one' if len(shows) == 1 else plain(alone[0]['title'])}. Anyone else?"
         if len(alone) == 1 else None),
        ('late', f"{'This' if len(on) == 1 else 'The late'} one lets out around {_lets_out_late(late[0])}."
         if len(late) == 1 and all(_at(s) < _at(late[0]) for s in on if s is not late[0]) else None),
    ], last)


def _is_evening(at):
    return at.hour >= 17 or at.hour < 5


def _lets_out_late(show):
    """'2', '1:30': about when it's over, if that's between half past midnight and 4 (and we know how long it is)."""
    if not show.get('minutes'):
        return None
    begins = _at(show)
    ends, midnight = begins + timedelta(minutes=show['minutes']), datetime.combine((begins - timedelta(hours=5)).date(), datetime.min.time()) + timedelta(days=1)
    if not timedelta(minutes=30) <= ends - midnight <= timedelta(hours=4):
        return None
    about = ends + timedelta(minutes=15)
    return about.replace(minute=about.minute // 30 * 30).strftime('%-I:%M').replace(':00', '')


def digest(d, last=None):
    """The Monday digest's first line: (which line, the line)."""
    plans, final, old = d.get('plans') or [], d.get('last_chance') or [], d.get('repertory') or {}
    when = lambda s: f"{_at(s).strftime('%A')} at {clock(_at(s))} at {s['theatre']}"
    once = next((p for p in plans if p.get('once')), None)
    want = len(once['wanters']) + once.get('wanters_more', 0) if once else 0
    n, where = old.get('count', 0), old.get('theatres') or []
    return pick([
        ('once', f"{plain(once['title'])} plays once this week, {when(once)}, and {number(want)} of you want to see it." if want > 1 else None),
        ('last chance', f"Last chance for {plain(final[0]['title'])}, {when(final[0])}." if len(final) == 1 else None),
        ('quiet', f"Quiet week. {start(number(n))} repertory screening{'s' if n > 1 else ''}"
         + (f", {('', '', 'both ', 'all ')[n]}at {where[0]}." if len(where) == 1 else '.')
         if 0 < n <= 3 and not (plans or final or {'rare', 'opening'} & set(d.get('kinds') or ()) or d.get('whos_going') or d.get('watchlist')) else None),
    ], last)


def last_week(recap):
    """How the club's week went, in up to three sentences."""
    out = []
    if recap.get('films'):
        top = recap.get('top_film')
        out.append(f"{recap['films']} film{'s' if recap['films'] != 1 else ''} between you at the club's theatres"
                   + (f", {number(top['count'])} of you at {plain(top['title'])}." if top else '.'))
    if recap.get('discussed'):
        d = recap['discussed']
        out.append(f"Most talked about: {f'[{plain(d['title'])}]({d['url']})' if d.get('url') else plain(d['title'])}, {d['comments']} comments.")
    if recap.get('poll'):
        p = recap['poll']
        out.append(f"{plain(p['title'])}: {plain(p['winner']) or 'a member on the site'}, {p['kernels']} 🍿.")
    return ' '.join(out)


def on_film(prints, n):
    """Of a theatre's `n` new showtimes, how many are 35mm (or 16, or 70)."""
    if not prints:
        return None
    if prints >= n:
        return "It's on film." if n == 1 else f"{'Both' if n == 2 else 'All of them'} are on film."
    return f"{start(number(prints))} {'is' if prints == 1 else 'are'} on film."


def sharing(d):
    """An RSVP someone shared: "Ana's going to **Psycho** too". `makes`: how many are now, if theirs was the last."""
    items, who = d['items'], plain(d['user'])
    said = {i['status'] for i in items}
    does = f'{is_(who)} going to' if said == {'going'} else f'{who} might go to' if said == {'maybe'} else f'{who} has plans for'
    if len(items) > 1:
        return f'{does} {number(len(items))} screenings:'
    return f"{does} **{plain(items[0]['title'])}**{' too' if items[0].get('makes') else ''}"


def company(d):
    """"Who's in?" for a screening, over its card."""
    c, who = d['card'], d.get('by') and plain(d['by'])
    film = f"**{plain(c['title'])}** on {_at(c).strftime('%A %-m/%-d')}"
    if d.get('started'):
        return f'{who} asked who was in for {film}.' if who else film
    if not who:
        return f"Who's in for {film}?"
    return f'{is_(who)} going to {film} and wants company.' if d.get('going') else f"{is_(who)} asking who's in for {film}."


# ─── Films seen ───────────────────────────────────────────────────────────────

CLOSE = 2                                 # visits: a key's runner-up is named only this near


def milestone(p):
    """Someone's 25th film of the year, or a theatre's key with someone new."""
    if p['what'] == 'films':
        who = plain(p['name'])
        if p['year']:                                                   # said in January, about December
            return f"{who} got to {p['n']} films in {p['year']}."
        film = f" It was {plain(p['film'])}{', at ' + p['at'] if p.get('at') else ''}." if p.get('film') else ''
        return f"{who} just saw film number {p['n']} this year.{film}"
    (first, n), *others = p['people']
    if p.get('first'):
        return f"First key of the year: {plain(first)}, {p['theatre']}, {number(n)} visits."
    near = others and 0 < n - others[0][1] <= CLOSE
    return f"{plain(first)} has the {p['theatre']} key now, " + (f"{n} visits to {plain(others[0][0])}'s {others[0][1]}." if near else f'with {n} visits.')


def stars_moved(d, n=0):
    """Under somebody's post about a film, when they'd given it a star more or less the last time. `n`: which way to put it (any number)."""
    then, now, way = date.fromisoformat(d['since']), date.fromisoformat(d['on']), 'up' if d['up'] else 'down'
    this_month = (then.year, then.month) == (now.year, now.month)
    when = then.strftime('%B %-d' if this_month else '%B' if then.year == now.year else '%B %Y')
    if d.get('times'):
        return f"{start(NTHS[d['times']] if d['times'] < len(NTHS) else nth(d['times']))} time, and {way} {d['by']} since {when}."
    return (f"{start(way)} {d['by']} since {when}.", f"{start(d['by'])} {'higher' if d['up'] else 'lower'} than {'on' if this_month else 'in'} {when}.")[n % 2]


def month(card):
    """Over a month's card (or a year's): how much, and who saw the most. Without a name for that, the oldest or the longest."""
    n, two = card['films'], card['together']
    lines = dict(card['lines'])
    how = '' if not two else ', together' if n == 1 else f", {('both' if n == 2 else 'all') if two == n else two} of them together"
    out = f"{card['title']}: {n} film{'' if n == 1 else 's'}{how}."
    if lines.get('Most films'):
        who, most = lines['Most films'].rsplit(', ', 1)
        return f'{out} {plain(who)} saw the most, {most}.'
    what = next((k for k in ('Oldest', 'Longest') if lines.get(k)), None)
    return f'{out} The {what.lower()} was {plain(lines[what])}.' if what else out


EVERYONE = 'And a line for each of you.'      # with the year's: the last picture, or two


def closest_key(k):
    """Under who holds the keys: the race that's nearly even."""
    c = k.get('closest')
    if not c:
        return None
    who, holder = plain(c['name']), plain(c['holder'])
    return f"{who} is {'level with' if not c['behind'] else f'{number(c['behind'])} visit{'s' if c['behind'] > 1 else ''} behind'} {holder} at {c['theatre']}."


FAR = 5                                   # ahead by this many (and half as many again as the next) is far ahead


def board(b, by, period):
    """Under a leaderboard: [(which line, the line or None)], for pick(). Real places, so one that isn't here
    (a member who isn't in the server) is never spoken for. Not where anyone's came from: that's on their profile."""
    rows = b.get('rows') or []
    if len(rows) < 2 or rows[0]['place'] != 1:
        return []
    others = [r for r in rows if r['place'] > 1]
    tied = others[0]['place'] - 1 if others else len(rows) if not b.get('hidden') else None
    if tied == 2:
        names = [plain(r['user']['name']) for r in rows if r['place'] == 1]
        return [('tie', f'{both(names)} are tied at the top.' if len(names) == 2 else None)]
    if tied != 1:
        return [('tie', f'{start(number(tied))}-way tie at the top.' if tied else None)]
    who, second = plain(rows[0]['user']['name']), [r for r in others if r['place'] == 2]
    if not second:                                                      # somebody who isn't on this list
        return []
    ahead, next_ = rows[0][by] - second[0][by], plain(second[0]['user']['name'])
    chasing = len(others) > 1 and others[1]['place'] == 3               # alone in second, with someone after
    far = ahead >= FAR and 2 * rows[0][by] >= 3 * second[0][by]
    during = {'month': ' this month', 'year': ' this year'}.get(period, '')
    return [('by one', f'{is_(who)} ahead by one.' if ahead == 1 else None),
            ('to catch', f'{next_} needs {number(ahead)} more to catch {who}.' if 1 < ahead < FAR and chasing else None),
            ('far ahead', f"Nobody's close to {who}{during}." if far else None)]


# ─── Games ────────────────────────────────────────────────────────────────────

def yesterday(q):
    """Yesterday's question's answer, and how many got it. (Never who: they were told only they'd see how they did.)"""
    how = how_many_got_it(q)
    was = 'The lie: ' if q.get('kind') == 'lie' else 'In order: ' if q.get('shape') == 'order' else 'It was '
    return f"{was}**{plain(q['right'])}**." + (f' {how}' if how else '')


def how_many_got_it(q):
    """How the club did with a question that's over. None if nobody answered it."""
    st = q.get('stats') or {}
    got, of = st.get('correct', 0), st.get('answered', 0)
    return (None if not of else 'Nobody got it.' if not got else 'One answer, and it was right.' if of == 1 else
            f"{'Both' if of == 2 else f'All {number(of)}'} got it." if got == of else f'{start(number(got))} of {number(of)} got it.')


def bingo_win(post):
    """Who won what: a line (and whether it's the card's first), or the whole card (and how early)."""
    who, of = plain(post['name']), post.get('month_label', 'this month')
    if post.get('which') != 'full':
        return f"{who} got bingo" + (f", the first on {of}'s card" if post.get('first') else '')
    left = post.get('days_left')
    return f'{who} filled the whole card' + ('' if left is None else ' on the last day' if not left else f" with {'a day' if left == 1 else f'{number(left)} days'} to go")


def called_it(people):
    """Who had a poll's answer: "**Ana** +4 and **Bo** +2 called it"."""
    return f'{_scores(people)} called it.' if people else 'Nobody had that one.'


def missed_it(people):
    return f'Missed: {_scores(people)}' if people else None


def _scores(people, limit=25):
    named = [f"**{plain(p['name'])}**" + (f" {p['kernels']:+d}" if p['kernels'] else '') for p in people if p.get('name')]
    more = len(people) - len(named[:limit])
    return both(named[:limit] + ([f"{more} {'more' if named else 'on the site'}"] if more else []))


def poll_winner(p):
    """A scored poll's first line: who won, or how many share it. None if nobody has any."""
    top = p.get('top') or []
    if not top or top[0]['kernels'] <= 0:
        return None
    same = sum((t['kernels'], t['correct']) == (top[0]['kernels'], top[0]['correct']) for t in top)
    tied, of = p.get('tied') or same, len(p.get('winners') or [])       # (a backend from before `tied`: as many as it lists)
    how = f"{top[0]['kernels']} 🍿" + (f", {top[0]['correct']} of {of} right" if of > 1 else '')
    names = [f"**{plain(t['name'])}**" if t.get('name') else 'a member on the site' for t in top[:tied]]
    return f'{start(names[0])} wins with {how}.' if tied == 1 else f"{start(both(names) if tied <= len(top) else f'{number(tied)} of you')} tie at {how}."


def challenge_opens(p):
    """A challenge's title while it's open: who's asked whom, or which match of a tournament it is."""
    game, t = p['game'], p.get('tournament')
    if t and t['match']:
        return f"{t['match']}: {game.partition(':')[0]}"
    what = 'a gauntlet' if p.get('games', 1) > 1 else game.lower() if p.get('kind') == 'trivia' else game
    asked = [x['name'] and plain(x['name']) for x in p['players'] if x.get('invited')]
    named = [n for n in asked if n][:3]
    more = len(asked) - len(named)
    who = plain(p.get('by'))
    if not who or not asked:
        return f"{f'{who} started a challenge' if who else 'A challenge'}: {game.partition(':')[0]}"
    return f"{who} challenged {both(named + ([f'{number(more)} more' if named else SOMEONE if more == 1 else f'{number(more)} members'] if more else []))} to {what}"


def seats(n):
    return None if not n else 'One seat left if anyone wants it.' if n == 1 else f'{start(number(n))} seats left if anyone wants one.'


def challenge_result(p):
    """A challenge's title once it's decided, and whether that says it all (two players, both named)."""
    played = [x for x in p['players'] if x['status'] == 'finished']
    won = [x for x in p['players'] if x.get('winner')]
    games = p.get('games', 1) > 1
    score = lambda x: x.get('rounds_won') if games else x.get('score')
    name = lambda x: plain(x['name']) if x.get('name') else SOMEONE
    if not won:
        return 'Decided', False
    takes = p['stake'] and len(won) == 1 and won[0].get('net') == p['pot'] - p['stake'] and f" and takes the {p['pot']} 🍿"
    if len(won) == 1:
        lost = [x for x in played if x is not won[0]]
        if len(p['players']) == 2 and lost and won[0].get('name') and lost[0].get('name'):
            a, b = score(won[0]), score(lost[0])
            by = f" {a} to {b}{' in games' if games else ''}" if a is not None and b is not None and a > b else ''
            return f"{name(won[0])} beat {name(lost[0])}{by}{takes or ''}", True
        at = f" with {score(won[0])}{f' of {p['games']} games' if games else ''}" if score(won[0]) else ''
        return f"{start(name(won[0]))} wins{at}{takes or ''}", False
    names = [name(x) for x in won] if all(x.get('name') for x in won) and len(won) <= 3 else [f'{number(len(won))} players']
    tie = f"{start(both(names))} tied" + (f' at {score(won[0])}' if not games and score(won[0]) is not None else '')
    if p['stake'] and all(x.get('net') == 0 for x in p['players']):
        return f"{tie}, so everyone gets their kernels back" if not p['backing']['count'] else tie, len(p['players']) == len(names)
    return f"{tie}{' and split the pot' if p['stake'] else ''}", len(p['players']) == len(names)


def cup_title(p):
    """A tournament's title: being filled, under way, or won."""
    who = plain(p.get('by'))
    if p['status'] == 'done':
        return f"{plain(p['places'][0]) or 'A member'} wins the tournament"
    if p['status'] == 'running':
        return f"{who}'s tournament is under way" if who else 'The tournament is under way'
    return f'{who} started a tournament' if who else 'A new tournament'


def cup_places(p):
    """Who came second and third, and the best thing the bracket has to say about it."""
    named = [f'{what}: **{plain(name)}**.' for what, name in zip(('Second', 'Third'), p['places'][1:]) if name]
    if p.get('came_back') and p['places'][1]:
        named.append(f"{plain(p['places'][1])} lost the opener and still got to the final.")
    return ' '.join(named)
