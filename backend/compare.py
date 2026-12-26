"""What Higher or lower goes by, besides the year: a film's running time, what it made, what it cost, its scores… One
definition of each, with its words, so the site and the bot ask the same (quizzes.py plays it).

  films     where a film's number comes from. None: we don't know it, or it says nothing true about the film
  apart     how far apart two films in a row are: at least enough to be fair, at most enough to be a question. A pair is
            compared by the difference, or `times` over for money, which has no other scale
  says      a number in words ("$471M")
"""
from typing import NamedTuple

from once import once

TIED_TO_A_STREAM = 10_000_000, .15  # a film that cost this much and made less than this share of it was hardly in theatres
REAL_MONEY = 1_000_000              # TMDB's figures below this are mostly slips
RATED = 300                         # votes at TMDB before its score means something
A_FEW_SHOWINGS = 3
OF_US, STARS_OF = 2, 3              # members who've seen it, and who gave it stars


class By(NamedTuple):
    label: str                      # the way to play, in the list
    said: str                       # and after the game's name: "Higher or lower, box office"
    films: object                   # group -> (film -> its number, or None)
    apart: tuple                    # (at least, at most)
    says: object                    # number -> words
    own: str                        # what a film's own is: {film}, {it}
    ask: str                        # what's asked about the next: {film}, {it} (the one before's)
    less: str
    more: str
    note: str | None = None
    times: bool = False
    members: bool = False           # made of what a club's members did: never for anybody else


# ─── Where the numbers come from ──────────────────────────────────────────────

def _facts(column):
    """{TMDB's id: a FilmFacts column} for the films that have it."""
    from app import db, FilmFacts
    col = getattr(FilmFacts, column)
    return once(('film_facts', column), lambda: dict(db.session.query(FilmFacts.tmdb_id, col).filter(col.isnot(None)).all()))


def _runtime(group):
    known = _facts('runtime')
    return lambda f: f.minutes or known.get(f.tmdb_id) or None              # (what its page here says, first)


def money(made, cost):
    """What a film made, if the figure means something: a film made for streaming has a token run in a few theatres."""
    most, share = TIED_TO_A_STREAM
    return made if (made or 0) >= REAL_MONEY and not ((cost or 0) >= most and made < share * cost) else None


def _gross(group):
    made, cost = _facts('revenue'), _facts('budget')
    return lambda f: money(made.get(f.tmdb_id), cost.get(f.tmdb_id))


def _budget(group):
    cost = _facts('budget')
    return lambda f: cost[f.tmdb_id] if cost.get(f.tmdb_id, 0) >= REAL_MONEY else None


def _back(group):
    gross, budget = _gross(group), _budget(group)
    return lambda f: (round(gross(f) / budget(f), 1) or None) if gross(f) and budget(f) else None


def _audience(group):
    score = _facts('audience')
    return lambda f: round(score[f.tmdb_id], 1) if f.votes >= RATED and score.get(f.tmdb_id) else None


def _critics(group):
    """Its Rotten Tomatoes score as we last had it from OMDb: with one of ours, or looked up for the games (film_scores.py)."""
    import discover
    from app import db, Movie
    ours = once('critics_scores', lambda: {
        m.id: discover._ratings(m).get('RT') for m in db.session.query(Movie.id, Movie.ratings_json).filter(Movie.ratings_json.isnot(None))})
    known = _facts('critics')
    return lambda f: ours.get(f.movie_id) if ours.get(f.movie_id) is not None else known.get(f.tmdb_id)


def _oscars(group):
    won = _facts('oscars')
    return lambda f: won.get(f.tmdb_id)


def _shown(group):
    """How many times the city's theatres have shown it, this past year."""
    from datetime import timedelta
    import places
    from app import db, Showtime
    now = places.club_now(group if getattr(group, 'id', None) else None)

    def count():
        n = db.func.count(Showtime.id)
        return dict(_showings(group).with_entities(Showtime.movie_id, n).filter(Showtime.start_time < now, Showtime.start_time >= now - timedelta(days=365))
                    .group_by(Showtime.movie_id).having(n >= A_FEW_SHOWINGS).all())
    known = once(('shown', getattr(group, 'id', None)), count)
    return lambda f: known.get(f.movie_id)


def _showings(group):
    import places
    return places.showtime_query(None, places.club_city(group if getattr(group, 'id', None) else None))


def _ours(group):
    """{film: how many of the club have seen it}, without anybody who's quiet (tidbits.py)."""
    def read():
        import digest_sections
        import places
        return {k: len(v) for k, v in digest_sections.History(group, places.club_now(group)).seen.items()}
    return once(('club_films', group.id), read)


def _same(f):
    return ('tmdb', f.tmdb_id) if f.tmdb_id else f.movie_id


def _seen(group):
    seen = _ours(group)
    return lambda f: seen[_same(f)] if seen.get(_same(f), 0) >= OF_US else None


def _rated(group):
    """What its page and the club's ranking say (film_ranks.py): stars nobody else can see aren't in it."""
    import film_ranks
    import tidbits
    known = once(('club_averages', group.id), lambda: {p.film.same: round(p.average, 1) for p in film_ranks.ranking(tidbits.facts(group)) if p.of >= STARS_OF})
    return lambda f: known.get(_same(f))


# ─── In words ─────────────────────────────────────────────────────────────────

def dollars(n):
    if n >= 999_500_000:
        return f'${n / 1e9:.2f}B'
    return f'${n / 1e6:.0f}M' if n >= 9_950_000 else f'${n / 1e6:.1f}M'.replace('.0M', 'M')


def _times(n):
    return f'{n:.0f}×' if n >= 10 else f'{n:.1f}×'.replace('.0×', '×')


NOT_TODAYS = 'Worldwide, from TMDB. In the dollars of the day.'

WAYS = {
    'gross': By('Box office', 'box office', _gross, (1.4, 6), dollars, '{film} made {it} worldwide', 'Did {film} make less or more than {it}?', 'Less', 'More', NOT_TODAYS, times=True),
    'budget': By('Budgets', 'budgets', _budget, (1.4, 6), dollars, '{film} cost {it} to make', 'Did {film} cost less or more than {it}?', 'Less', 'More', NOT_TODAYS.replace('Worldwide, f', 'F'), times=True),
    'back': By('Money back', 'money back', _back, (1.4, 8), _times, '{film} made its budget back {it}', 'Did {film} make its budget back fewer or more times than {it}?', 'Fewer', 'More',
               'What it made worldwide over what it cost, from TMDB.', times=True),
    'audience': By('Audience scores', 'audience scores', _audience, (.5, 2.5), lambda n: f'{n:.1f}', '{film} has {it} out of 10 from audiences', 'Did audiences score {film} lower or higher than {it}?', 'Lower', 'Higher',
                   'TMDB’s users, when we last checked.'),
    'critics': By('Critics’ scores', 'critics’ scores', _critics, (12, 40), lambda n: f'{n}%', '{film} has {it} from critics', 'Did critics score {film} lower or higher than {it}?', 'Lower', 'Higher',
                  'Rotten Tomatoes scores, when we last checked.'),
    'oscars': By('Oscars won', 'Oscars won', _oscars, (1, 8), lambda n: f"{n} Oscar{'' if n == 1 else 's'}", '{film} won {it}', 'Did {film} win fewer or more than {it}?', 'Fewer', 'More',
                 'All of these were nominated for one.'),
    'runtime': By('Running times', 'running times', _runtime, (15, 60), lambda n: f'{n} min', '{film} runs {it}', 'Is {film} shorter or longer than {it}?', 'Shorter', 'Longer'),
    'shown': By('Shown around here', 'shown around here', _shown, (1.4, 6), lambda n: f'{n} times', '{film} was shown {it} this past year', 'Was {film} shown fewer or more than {it}?', 'Fewer', 'More',
                'At all the theatres we list, over the past year.', times=True),
    'seen': By('Seen by the club', 'seen by the club', _seen, (1, 12), lambda n: f'{n} of you', '{it} have seen {film}', 'Have fewer or more than {it} seen {film}?', 'Fewer', 'More',
               'Counted from everyone’s stubs. Never who.', members=True),
    'rated': By('The club’s stars', 'the club’s stars', _rated, (.4, 2.5), lambda n: f'{n:.1f} stars', 'The club gave {film} {it}', 'Did the club give {film} fewer or more than {it}?', 'Fewer', 'More',
                'The average of everyone’s stars. Never whose.', members=True),
}


def far(way, a, b):
    """How two films' numbers lie: None (too close to be fair), True (a question), False (a gift: only if there's nothing else)."""
    least, most = WAYS[way].apart
    gap = max(a, b) / min(a, b) if WAYS[way].times else round(abs(a - b), 4)
    return None if gap < least else gap <= most


def words(way, current, following, done):
    """What a question by `way` says, for the site and the bot: a film's own, what's asked, the two answers."""
    by, v = WAYS[way], current['value']
    film = lambda f: f"{f['title']} ({f['year']})" if f.get('year') else f['title']
    out = {'own': by.own.format(film=film(current), it=by.says(v)), 'ask': by.ask.format(film=film(following), it=by.says(v)),
           'less': f'{by.less} than {by.says(v)}', 'more': f'{by.more} than {by.says(v)}', 'less_short': by.less, 'more_short': by.more, 'note': by.note}
    if done:
        out['answer'] = by.own.format(film=film(following), it=by.says(following['value']))
    return out


def says(way, value):
    return None if value is None else WAYS[way].says(value)


def size(way, value, other):
    """How full a film's bar is beside the other's, 0 to 1."""
    top = max(value or 0, other or 0)
    return round((value or 0) / top, 3) if top else 0


def oscars_in(awards):
    """The Oscars a film won, from OMDb's words: "Won 11 Oscars. 126 wins & 83 nominations total". None: it wasn't up for one."""
    import re
    m = re.match(r'(Won|Nominated for) (\d+) Oscars?\b', awards or '')
    return (int(m[2]) if m[1] == 'Won' else 0) if m else None
