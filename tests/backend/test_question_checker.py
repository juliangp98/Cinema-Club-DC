"""Every question has one right answer (Dec 2026): a few hundred of each kind, made offline from a small
set of films that's all traps (sequels, remakes with one title, co-directors, short titles, lines that name
their film, two people with one name, a cast we don't know all of), each checked against what we know to be
true here, not against the rules that made it. Then a year of a club's daily questions, for how they take turns."""
import asyncio
import hashlib
import json
import random
import re
from collections import Counter
from datetime import date, timedelta

import pytest

from helpers import H, client, keep_reviews, keep_stills, setup_db

EACH = 300
NOBODY = None
# title, year, series, directors, tagline (None: none, '!…': gives the film away), words that would, characters
FILMS = [
    ('Alien', 1979, 'alien', ['Ridley Scott'], 'In space no one can hear you scream.', 'alien aliens', ['Ripley', 'Dallas', 'Lambert', 'Ash']),
    ('Aliens', 1986, 'alien', ['James Cameron'], 'This time it’s war.', 'alien aliens', ['Ellen Ripley', 'Newt', 'Corporal Hicks', 'Burke']),
    ('Alien 3', 1992, 'alien', ['David Fincher'], '!The bitch is back in Alien 3.', 'alien aliens', ['Ellen Ripley', 'Dillon', 'Clemens', 'Golic']),
    ('Heat', 1995, 'heat', ['Michael Mann'], '!Feel the heat.', 'heat', ['Vincent Hanna', 'Neil McCauley', 'Chris Shiherlis', 'Nate']),
    ('Elf', 2003, 'elf', ['Jon Favreau'], '!Discover your inner elf.', 'elf', ['Buddy', 'Walter', 'Jovie', 'Emily']),
    ('Superman', 1978, 'superman', ['Richard Donner'], 'You’ll believe a man can fly.', 'superman', ['Clark Kent', 'Lex Luthor', 'Lois Lane', 'Otis']),
    ('Superman', 2025, 'superman', ['James Gunn'], 'Look up.', 'superman', ['Clark Kent', 'Lex Luthor', 'Lois Lane', 'Krypto']),
    ('The Matrix', 1999, 'matrix', ['Lana Wachowski', 'Lilly Wachowski'], 'Free your mind.', 'matrix', ['Neo', 'Morpheus', 'Trinity', 'Agent Smith']),
    ('The Matrix Reloaded', 2003, 'matrix', ['Lana Wachowski', 'Lilly Wachowski'], 'Free your mind again.', 'matrix reloaded', ['Neo', 'Morpheus', 'Trinity', 'Agent Smith']),
    ('Bound', 1996, 'bound', ['Lilly Wachowski', 'Lana Wachowski'], 'In their world, you can’t buy freedom.', 'bound', ['Corky', 'Violet', 'Caesar', 'Shelly']),
    ('Fargo', 1996, 'fargo', ['Joel Coen', 'Ethan Coen'], 'A lot can happen in the middle of nowhere.', 'fargo', ['Marge', 'Jerry', 'Carl', 'Gaear']),
    ('Blood Simple', 1984, 'blood simple', ['Ethan Coen', 'Joel Coen'], 'Breaking up is hard to do.', 'blood simple', ['Ray', 'Abby', 'Marty', 'Visser']),
    ('The Godfather', 1972, 'godfather', ['Francis Ford Coppola'], 'He wasn’t meant for this life.', 'godfather',
     ['Don Vito Corleone', 'Michael Corleone', 'Sonny Corleone', 'Tom Hagen', 'Kay Adams']),
    ('The Godfather Part II', 1974, 'godfather', ['Francis Ford Coppola'], 'The rise and fall of the family.', 'godfather',
     ['Michael Corleone', 'Tom Hagen', 'Vito Corleone', 'Fredo Corleone', 'Kay']),
    ('Star Wars', 1977, 'star wars', ['George Lucas'], 'A long time ago in a galaxy far, far away.', 'star wars', ['Luke Skywalker', 'Han Solo', 'Leia Organa', 'Ben Kenobi']),
    ('The Empire Strikes Back', 1980, 'star wars', ['Irvin Kershner'], '!The saga continues, and so does the Empire.', 'empire strikes', ['Luke Skywalker', 'Han Solo', 'Leia Organa', 'Yoda']),
    ('Dawn of the Dead', 1978, 'of the dead', ['George A. Romero'], '!When there’s no more room in hell, the dead will walk the earth.', 'dawn dead', ['Stephen', 'Peter', 'Roger', 'Francine']),
    ('Day of the Dead', 1985, 'of the dead', ['George A. Romero'], 'The darkest one the world has ever known.', 'dead', ['Sarah', 'John', 'Rhodes', 'Logan']),
    ('The Dark Knight', 2008, 'batman', ['Christopher Nolan'], 'Why so serious?', 'dark knight', ['Bruce Wayne', 'Joker', 'Harvey Dent', 'Alfred']),
    ('Batman Begins', 2005, 'batman', ['Christopher Nolan'], '!Evil fears the Batman.', 'batman begins', ['Bruce Wayne', 'Henri Ducard', 'Rachel Dawes', 'Alfred']),
    ('Vertigo', 1958, 'vertigo', ['Alfred Hitchcock'], 'He was a detective until he looked down.', 'vertigo', ['Scottie', 'Madeleine', 'Midge', 'Gavin']),
    ('Parasite', 2019, 'parasite', ['Bong Joon-ho'], 'Act like you own the place.', 'parasite', ['Ki-taek', 'Park Dong-ik', 'Yeon-kyo', 'Ki-woo']),
    ('Okja', 2017, 'okja', ['Bong Joon Ho'], 'No one can separate them.', 'okja', ['Mija', 'Lucy', 'Jay', 'Johnny']),
    ('Up', 2009, 'up', ['Pete Docter', 'Bob Peterson'], 'Adventure is out there.', '', ['Carl', 'Russell', 'Charles Muntz', 'Dug']),
    ('Rope', 1948, 'rope', ['Alfred Hitchcock'], None, 'rope', ['Rupert', 'Brandon', 'Phillip', 'Janet']),
    ('Psycho', 1960, 'psycho', ['Alfred Hitchcock'], None, 'psycho', ['Norman', 'Marion', 'Lila', 'Arbogast', 'Young Norman']),
    ('Suspiria', 1977, 'suspiria', ['Dario Argento'], None, 'suspiria', ['Suzy', 'Sara', 'Daniel', 'Olga']),
    ('Suspiria', 2018, 'suspiria', ['Luca Guadagnino'], None, 'suspiria', ['Susie', 'Sara', 'Patricia', 'Olga']),
    ('Michael Clayton', 2007, 'michael clayton', ['Tony Gilroy'], None, 'michael clayton', ['Michael Clayton', 'Arthur Edens', 'Karen Crowder', 'Marty']),
    ('The Last Waltz', 1978, 'last waltz', ['Martin Scorsese'], None, 'last waltz', ['Self', 'Self - Guitar', 'Himself', 'Narrator (voice)']),
]
KNOWN, OBSCURE = 20000, 100              # votes: every third film is one few people know, and so is the second Suspiria
RUNTIMES = {row[:2]: 88 + 7 * i % 95 for i, row in enumerate(FILMS)}
NO_POSTER, NO_CAST = {'Okja'}, {'Rope'}                    # we've no picture of it; or no list of who's in it
# Who's in more than one of them, billed fifth or later: name, TMDB's id, films. Everyone else is only in one.
STARS = [
    ('Ada Reel', 900, ['Heat', 'Vertigo']),                                          # the one link between two films
    ('Bo Foley', 901, ['Elf', 'Up', 'Fargo', 'Psycho', 'Alien']),
    ('Cy Klieg', 902, ['Bound', 'Parasite']), ('Di Grip', 903, ['Bound', 'Parasite']),       # two links: who's in both?
    ('Ed Slate', 904, ['Heat', 'Day of the Dead']), ('Ed Slate', 905, ['Okja', 'Parasite']),       # two people
    ('Flo Boom', 906, ['Blood Simple', 'Vertigo']),
    ('Gus Dolly', 907, ['Star Wars', 'Michael Clayton', 'The Dark Knight']),       # three films with the same two people
    ('Ida Loupe', 908, ['Star Wars', 'Michael Clayton', 'The Dark Knight']),
]
# Not among the top billed, only in the full list. The last three are the stars of Elf, Heat and Vertigo.
EXTRAS = [('Hal Wipe', ['Blood Simple', 'Vertigo']), ('Actor 4-0', ['Up', 'The Dark Knight', 'Batman Begins', 'Heat']),
          ('Actor 3-0', ['Fargo', 'Bound', 'Elf', 'Michael Clayton']), ('Actor 20-0', ['Psycho', 'Heat', 'Elf', 'Fargo'])]
TWO_PHOTOS = 'Actor 3-0'                                      # another film has someone by this name, with another face
FACELESS = {'Actor 12-1', 'Actor 5-0', 'Actor 7-2'}
PLOTS = {       # what OMDb says of it, and whether it can be asked with at most three blanks
    'Alien': ('The crew of a mining ship answers a call from a dead planet and brings something back. The alien grows, and it hunts them one by one.', True),
    'Heat': ('A thief who lives by one rule plans a last job in Los Angeles while a tired detective closes in on him and on everyone he loves.', True),
    'Elf': ('An elf finds out he’s human. The elf leaves the other elves, and at the store with no elf in sight an elf is what everyone takes him for.', False),
    'Fargo': ('A car salesman in debt has his own wife kidnapped, and a police chief who is seven months pregnant follows the trail from Brainerd to Fargo.', True),
    'Psycho': ('A secretary on the run with her boss’s money stops for the night at an empty motel, kept by a shy young man and, up at the house, his mother.', True),
    'Vertigo': ('Retired from the police for his fear of heights, a man is hired to follow a friend’s wife. Actor 20-0 is the man, and his vertigo costs him her life.', True),
    'Parasite': ('One by one, a family with nothing takes every job in a rich family’s house. They aren’t the only ones living off it, and it rains for days.', True),
    'Michael Clayton': ('A law firm’s fixer has four days to clean up after a colleague who stopped taking his medicine and started telling the truth.', True),
}
# text, film, our note on who says it, who does (the film's own name for them; NOBODY: it mustn't be asked), it names the film
QUOTES = [
    ("I'm gonna make him an offer he can't refuse.", 'The Godfather', 'Vito Corleone', 'Don Vito Corleone', False),
    ("It's not personal, Sonny. It's strictly business.", 'The Godfather', 'Michael Corleone', 'Michael Corleone', False),
    ("That's my family, Kay. It's not me.", 'The Godfather', 'Corleone', NOBODY, False),
    ('Fredo, you broke my heart, I know it was you.', 'The Godfather Part II', 'Michael Corleone', 'Michael Corleone', False),
    ('There is no spoon.', 'The Matrix', 'The Boy', NOBODY, False),
    ('Mr. Anderson.', 'The Matrix', 'Agent Smith', 'Agent Smith', False),
    ('No one can be told what the Matrix is.', 'The Matrix', 'Morpheus', 'Morpheus', True),
    ('Get away from her, you!', 'Aliens', 'Ripley', 'Ellen Ripley', False),
    ('Game over, man. Game over!', 'Aliens', 'Private Hudson', NOBODY, False),
    ('Don’t let yourself get attached to anything when you feel the heat around the corner.', 'Heat', 'Neil McCauley', 'Neil McCauley', True),
    ('The dead will walk the earth.', 'Dawn of the Dead', 'Peter', 'Peter', True),
    ('Why so serious?', 'The Dark Knight', 'The Joker', 'Joker', False),
    ('Son of a nutcracker!', 'Elf', 'Buddy', 'Buddy', False),
    ('My name is Buddy the Elf, what’s your favorite color?', 'Elf', 'Buddy', NOBODY, True),
    ('I love you. I know.', 'The Empire Strikes Back', 'Leia & Han', NOBODY, False),
    ('Do. Or do not. There is no try.', 'The Empire Strikes Back', 'Yoda', 'Yoda', False),
    ('I was hiding under your porch because I love you.', 'Up', 'Dug', 'Dug', False),
]
REVIEWS = ('**Every frame** of it is *beautiful*, and I would sit through it twice. A film I keep coming back to on cold nights!\n\n'
           '{title} is the best thing {who} ever did, and I will not hear otherwise.',
           'The last half hour had me [holding my breath](https://x.test/r) from start to finish. Nobody else could have made it. '
           'I saw it in {year} and __never__ quite got over it.')

BY_LABEL = {f'{t} ({y})': row for row in FILMS for t, y in [row[:2]]}
AT = {row[:2]: i for i, row in enumerate(FILMS)}
TWICE = {t for t in [r[0] for r in FILMS] if [r[0] for r in FILMS].count(t) > 1}
person = lambda n: re.sub(r'\W+', ' ', n).lower()
# The club's awards ballot, just finished: category, who was up for it, who won (None: never marked), whether it can be asked
BALLOT = [('Best Picture', ['Heat', 'Vertigo', 'Alien', 'Fargo', 'Psycho', 'Up'], 'Alien', True),
          ('Best Song?', ['Slow Boat', 'Night Bus', 'Long Walk Home', 'Heat Wave'], 'Night Bus', True),
          ('Best Score', ['Heat', 'Vertigo', 'Alien'], 'Heat', False),
          ('Best Actress', ['Ada Reel', 'Bo Foley', 'Ada Reel', 'Cy Klieg', 'Di Grip'], 'Ada Reel', False),       # up for it twice
          ('Best Short', ['Elf', 'Okja', 'Rope', 'Bound'], None, False)]
# film, which of five theatres, days from now
PLAYING = [(('Vertigo', 1958), 0, 1), (('Vertigo', 1958), 0, 3), (('Psycho', 1960), 1, 2), (('Heat', 1995), 2, 2), (('Heat', 1995), 3, 3),
           (('Fargo', 1996), 3, 4), (('Fargo', 1996), 4, -2), (('Elf', 2003), 3, 5), (('Superman', 1978), 0, 2), (('Up', 2009), 4, 20)]


def hashed(n):
    """A picture's file name, which says as little as TMDB's do."""
    return hashlib.sha256(str(n).encode()).hexdigest()[:20]


def billed(i):
    """[[id, name, photo, who they play]] for a film's top billed."""
    title, *_, characters = FILMS[i]
    rows = [[i * 10 + n, f'Actor {i}-{n}', None if f'Actor {i}-{n}' in FACELESS else f'/{hashed(i * 10 + n)}.jpg', c] for n, c in enumerate(characters)]
    rows += [[pid, name, f'/{hashed(pid)}.jpg', f'Role {pid}{i}'] for name, pid, films in STARS if title in films]
    return rows + ([[7999, TWO_PHOTOS, '/other.jpg', 'A Stranger']] if title == 'Okja' else [])


def everyone_in(i):
    return [r[1] for r in billed(i)] + [name for name, films in EXTRAS if FILMS[i][0] in films]


def a_ballot(group, now):
    from app import db, Poll, PollCategory, PollOption, User
    poll = Poll(group_id=group.id, created_by=User.query.first().id, title='Golden Globes 2027', poll_type='prediction', scoring_mode='single', status='scored', scored_at=now)
    db.session.add(poll)
    for title, names, won, _ in BALLOT:
        cat = PollCategory(poll=poll, title=title, options=[
            PollOption(text=n, extra_data=None if title == 'Best Song?' else json.dumps({'poster_url': f'https://image.tmdb.org/t/p/w342/{hashed(title + n)}.jpg'})) for n in names])
        db.session.add(cat)
        db.session.flush()
        cat.correct_option_id = next((o.id for o in cat.options if o.text == won), None)


@pytest.fixture
def films(monkeypatch):
    """The set above as the site's own films, for the club `group` below; nothing's looked up."""
    import film_pool
    import questions
    import quizzes
    from app import app, db, EmojiPlot, FilmFacts, FilmPlot, Group, Movie, Quote, Showtime, Theatre, _utcnow_naive
    setup_db()
    with app.app_context():
        everyone = []
        for i, (title, year, series, directors, tagline, _, characters) in enumerate(FILMS):
            cast = billed(i)
            m = Movie(id=5000 + i, title=title, release_year=str(year), tmdb_id=5000 + i, genres='drama,thriller' if i % 2 else 'drama,action',
                      director=directors[0], crew_json=json.dumps([{'name': d, 'job': 'Director'} for d in directors]),
                      tagline=tagline and tagline.lstrip('!'), description='A plot.',
                      cast_json=json.dumps([{'name': name, 'character': c} for _, name, _, c in cast]),
                      poster_url=None if title in NO_POSTER else f'https://image.tmdb.org/t/p/w342/{hashed(i)}.jpg')
            db.session.add(m)
            db.session.add(FilmFacts(
                tmdb_id=5000 + i, asked_at=_utcnow_naive(), runtime=RUNTIMES[title, year], series_id=1 + sorted({r[2] for r in FILMS}).index(series),
                cast_json=json.dumps(cast), directors_json=json.dumps([[7000 + sum(map(ord, d)), d, None] for d in directors]),
                cast_names='' if title in NO_CAST else '\n'.join(everyone_in(i))))
            if title in PLOTS:
                db.session.add(FilmPlot(tmdb_id=5000 + i, text=PLOTS[title][0]))
            db.session.flush()
            everyone.append(film_pool.from_movie(m))
            everyone[-1].votes = OBSCURE if i % 3 == 2 and (title, year) != ('Superman', 1978) or (title, year) == ('Suspiria', 2018) else KNOWN
        now = _utcnow_naive()
        five = Theatre.query.filter_by(is_active=True).order_by(Theatre.id).limit(5).all()
        db.session.add_all([Showtime(movie_id=5000 + AT[film], theatre_id=five[t].id, start_time=now + timedelta(days=days)) for film, t, days in PLAYING])
        monkeypatch.setattr(film_pool, 'films', lambda source='both': (everyone, everyone))
        Quote.query.delete()
        db.session.add_all([Quote(text=t, movie=m, character=who) for t, m, who, _, _ in QUOTES])
        db.session.add_all([EmojiPlot(key=f.key, emojis='🚀👽😱🐈') for f in everyone])
        group = Group(name='Checkers', slug='checkers', trivia_source='local', theatres=','.join(t.slug for t in five))
        db.session.add(group)
        db.session.flush()
        a_ballot(group, now)
        db.session.commit()
        keep_stills(monkeypatch)
        keep_reviews(lambda f: [r.format(title=f.title, year=f.year, who=f.directors[0]) for r in REVIEWS])
        c = {'subjects': everyone, 'everyone': everyone, 'on_calendar': set(), 'recent': set(), 'source': 'local',
             'quotes': Quote.query.order_by(Quote.id).all(), 'group': group, 'now': now, 'level': None}
        yield lambda kind, n: (quizzes.RULES[kind][0](group, random.Random(n)) if kind in quizzes.RULES
                               else questions.KINDS[kind.removeprefix('daily ')].make(random.Random(n), c))


def tells(text, row):
    """Whether a text has any of the words that would give this film away."""
    return bool(set(re.findall(r'[a-z0-9]+', text.lower())) & {*row[5].split(), str(row[1])})


def same_series(options, right):
    return [o for o in options if o != right and BY_LABEL[o][2] == BY_LABEL[right][2]]


def titled(title):
    """The only one with this title."""
    row, = [r for r in FILMS if r[0] == title]
    return row


def one_series(rows):
    return len({r[2] for r in rows}) < len(rows)


def unclear(options):
    """What's wrong with the films a question shows by title alone, or None."""
    return 'a title two films share' if set(options) & TWICE else 'one series' if one_series([titled(o) for o in options]) else None


def named(text):
    """The film a text names as "Heat (1995)"."""
    return next(row for label, row in BY_LABEL.items() if label in text)


ids = lambda row: {r[0]: r for r in billed(AT[row[:2]])}
people = lambda row: {person(n) for n in [*everyone_in(AT[row[:2]]), *row[3]]}


def poster(q, options, right):
    who = q['prompt'].removeprefix('Which of these did ').removesuffix(' direct?')
    theirs = [o for o in options if o not in TWICE and any(person(d) in person(who) for d in titled(o)[3])]
    return unclear(options) or (None if theirs == [right] else 'a second right answer')


def order(q, options, _):
    import questions
    by, gap = ((lambda o: titled(o)[1]), 3) if 'oldest' in q['prompt'] else ((lambda o: RUNTIMES[titled(o)[:2]]), 15)
    if why := unclear(options):
        return why
    values = [by(options[i]) for i in questions.order_of(q['answer'], 4)]
    numbered = any(re.search(r'\b(?:\d|II|Part)\b', o) for o in options)
    return 'a numbered sequel' if numbered else None if all(b - a >= gap for a, b in zip(values, values[1:])) else 'the wrong order, or too close'


def lie(q, options, right):
    row = titled(q['prompt'].split(':')[0])

    def true(line):
        if m := re.fullmatch(r'It runs (?:(\d+)h )?(\d+)m', line):
            return RUNTIMES[row[:2]] == int(m[1] or 0) * 60 + int(m[2])
        if m := re.fullmatch(r'It came out in (\d+)', line):
            return row[1] == int(m[1])
        if m := re.fullmatch(r'(.+) directed it', line):
            return {person(d) for d in m[1].split(' and ')} <= {person(d) for d in row[3]}
        return person(line.removesuffix(' is in it')) in people(row)
    return 'we don’t know all of who’s in it' if row[0] in NO_CAST else None if [o for o in options if not true(o)] == [right] else 'not one lie'


def face(q, options, right):
    (ref,) = q['show']['above']
    pid, at = map(int, ref.split(':')[1:])
    who = ids(FILMS[at - 5000])[pid]
    if who[1] != right or not who[2] or right in (TWO_PHOTOS, 'Ed Slate'):
        return 'a photo that may be of someone else'
    return None if [o for o in options if person(o) in people(FILMS[at - 5000])] == [right] else 'a second right answer without the photo'


def role(q, options, right):
    row = named(q['prompt'])
    plays = q['prompt'].removeprefix('Who plays ').rsplit(' in ', 1)[0]
    return ('no part to ask about' if row[0] == 'The Last Waltz' else
            None if [r[1] for r in billed(AT[row[:2]]) if plays in r[3]] == [right] and {person(o) for o in options} <= people(row) else 'the wrong actor')


def odd(q, options, right):
    if why := unclear(options):
        return why
    rows = [titled(o) for o in options]
    shared = [n for n, times in Counter(p for r in rows for p in people(r)).items() if times > 2]
    if len({r[0] for row in rows for r in billed(AT[row[:2]]) if person(r[1]) in shared}) > 1:
        return 'two people with one name'
    return None if len(shared) == 1 and [o for o, r in zip(options, rows) if shared[0] not in people(r)] == [right] else 'not one odd one out'


def link(q, options, right):
    a, b = [row for label, row in BY_LABEL.items() if label in q['prompt']]
    return ('two people link them' if len(people(a) & people(b)) != 1 else 'two people with one name' if len(ids(a).keys() & ids(b)) != 1 else
            None if [o for o in options if person(o) in people(a) & people(b)] == [right] else 'the wrong person')


def names(q, options, right):
    said = re.fullmatch(r'Which film are (.+), (.+) and (.+) in\?', q['prompt']).groups()
    fits = [o for o in options if set(said) <= {r[3] for r in billed(AT[BY_LABEL[o][:2]])}]
    return 'a giveaway' if tells(' '.join(said), BY_LABEL[right]) else 'its own series' if same_series(options, right) else None if fits == [right] else 'a second right answer'


def twin(q, options, right):
    title, who = re.fullmatch(r'Which version of (.+) did (.+) direct\?', q['prompt']).groups()
    return None if title == 'Superman' and [o for o in options if who in BY_LABEL[f'{title} ({o})'][3]] == [right] else 'a film few know, or the wrong one'


def absent(q, options, right):
    row = named(q['prompt'])
    return 'we don’t know all of who’s in it' if row[0] in NO_CAST else None if [o for o in options if person(o) not in people(row)] == [right] else 'a second right answer'


def town(q, options, right):
    from app import Theatre
    title = q['prompt'].removeprefix('Where’s ').removesuffix(' playing this week?')
    at = {t for f, t, days in PLAYING if f[0] == title and abs(days) <= 7}
    five = [t.name for t in Theatre.query.filter_by(is_active=True).order_by(Theatre.id).limit(5)]
    return unclear([title]) or (None if [five[t] for t in at] == [right] else 'at two theatres, or not this week')


def plot(q, options, right):
    row, said = BY_LABEL[right], q['prompt'].split('“', 1)[1]
    whose = [t for t, (text, _) in PLOTS.items() if said[:20] == text[:20]]
    return ('the wrong film' if whose != [row[0]] else 'too many blanks' if not PLOTS[row[0]][1] or said.count('____') > 3 else
            'a giveaway' if tells(said, row) or any(n in person(said) for n in people(row)) else 'its own series' if same_series(options, right) else None)


def awards(q, options, right):
    asked = next(row for row in BALLOT if f"Golden Globes 2027, {row[0].rstrip('?')}: which of these won?" == q['prompt'])
    return ('one that can’t be asked' if not asked[3] else 'the wrong winner' if right != asked[2] else 'somebody who wasn’t up for it' if set(options) - set(asked[1]) else
            'pictures for some' if bool(q['show']) != (asked[0] == 'Best Picture') else None)


def daily_still(q, options, right):
    # what's said if it can't be shown has to do on its own
    who = q['show']['instead'].removesuffix(' directed it')
    return None if [o for o in options if person(who) in {person(d) for d in BY_LABEL[o][3]}] == [right] and right.startswith(titled_by_id(q)) else 'the wrong film'


def titled_by_id(q):
    return FILMS[q['movie_id'] - 5000][0]


def daily_emoji(q, options, right):
    return 'its own series' if same_series(options, right) else None if '🚀' in q['prompt'] and right.startswith(titled_by_id(q)) else 'the wrong film'


def daily_who_said(q, options, right):
    text, title, _, speaker, _ = next(x for x in QUOTES if x[0] in q['prompt'])
    return None if speaker == right and title in q['prompt'] and title == titled_by_id(q) else 'the wrong speaker'


def daily_higher_lower(q, options, right):
    first, year, then = re.fullmatch(r'(.+) came out in (\d+)\. Did (.+) come out before or after it\?', q['prompt']).groups()
    return unclear([first]) or unclear([then]) or (
        None if options == ['Before', 'After'] and titled(first)[1] == int(year) and right == ('After' if titled(then)[1] > int(year) else 'Before') else 'the wrong way round')


NEW = {'poster': poster, 'order': order, 'lie': lie, 'face': face, 'role': role, 'plot': plot, 'odd': odd, 'link': link, 'names': names, 'twin': twin,
       'absent': absent, 'town': town, 'awards': awards, 'daily still': daily_still, 'daily emoji': daily_emoji, 'daily who_said': daily_who_said,
       'daily higher_lower': daily_higher_lower}


def pictured_in(ref):
    """The film or person a picture is of."""
    from app import db, PollOption
    what, n, *film_ = ref.split(':')
    if what == 'option':
        return db.session.get(PollOption, int(n)).text
    return ids(FILMS[int(film_[0]) - 5000])[int(n)][1] if what == 'person' else FILMS[int(n) - 5000][0]


def wrong_to_show(q):
    """What the question gives away before it's answered, in what's sent to a page or to Discord, or None."""
    import questions
    out, done = questions.view(q), questions.view(q, done=True, choice=q['answer'])
    if {'answer', 'right', 'notes', 'more', 'after', 'order', 'yours'} & set(out):
        return 'the answer beside the question'
    shown = [*(p['url'] + ' ' + p['alt'] for p in out.get('above', ())), *out.get('beside', ())]
    if q['kind'] != 'order' and any(person(done['right']) in person(s) for s in shown):
        return 'a picture that names the answer'
    show = q['show'] or {}
    if 'instead' in out and 'above' in out:
        return 'a hint beside the picture'
    if q['kind'] not in ('face', 'still') and any(pictured_in(ref) not in q['prompt'] or pictured_in(ref) not in p['alt'] for ref, p in zip(show.get('above', ()), out.get('above', ()))):
        return 'a picture of a film the question doesn’t name'
    if any(pictured_in(ref) != o for ref, o in zip(show.get('beside') or (), q['options'])):
        return 'a picture beside another’s name'
    if len(show.get('beside') or q['options']) != len(q['options']) or show.get('beside') and 'beside' not in out:
        return 'a missing picture'
    return None


def wrong_with(kind, q):
    """What's wrong with a question, or None."""
    if kind == 'higher_lower':
        a, b = q['chain'][:2]
        return ('a title two films share' if {a['title'], b['title']} & TWICE else 'the same year' if a['year'] == b['year'] else None)
    options = q['options']
    if len(options) != {'lie': 3, 'twin': 2, 'daily higher_lower': 2}.get(kind, 4) or len({person(o) for o in options}) != len(options):
        return 'a repeated choice'
    if kind in NEW:
        return NEW[kind](q, options, options[q['answer']] if kind != 'order' else None) or wrong_to_show(q)
    right = options[q['answer']]
    if kind == 'director':
        credited = {person(d) for d in BY_LABEL[q['prompt'][len('Who directed '):-1]][3]}
        return None if [person(o) in credited for o in options].count(True) == 1 and person(right) in credited else 'a second right answer'
    if kind == 'cast':
        n = FILMS.index(BY_LABEL[q['prompt'][len('Who’s in '):-1]])
        return None if [o for o in options if o.startswith(f'Actor {n}-')] == [right] else 'a second right answer'
    if kind == 'first':
        years = {t: y for t, y, *_ in FILMS}
        return ('a title two films share' if set(options) & TWICE else 'one series' if one_series([titled(o) for o in options]) else
                None if right == min(options, key=years.get) and len({years[o] for o in options}) == 4 else 'a wrong or second right answer')
    if kind == 'who_said':
        text, film, _, speaker, _ = next(x for x in QUOTES if x[0] == q['quote'])
        if speaker is NOBODY:
            return 'a quote whose speaker is unclear, or in it'
        return None if right == speaker and right in next(r for r in FILMS if r[0] == film)[6] else 'the wrong speaker'
    row = BY_LABEL[right]
    if kind == 'tagline':
        return ('a giveaway' if tells(row[4], row) or row[4].startswith('!') or row[4] not in q['prompt'] else
                'its own series' if same_series(options, right) else None)
    if kind == 'quote':
        text, film, *_, names_it = next(x for x in QUOTES if x[0] in q['prompt'])
        return ('the wrong film' if film != row[0] else 'a giveaway' if names_it or tells(text, row) else
                'its own series' if same_series(options, right) else None)
    if q['film']['title'] != row[0]:
        return 'the wrong film'
    if kind == 'reviews':
        clues = ' '.join(c['text'] for c in q['clues'])
        return ('a giveaway' if tells(clues, row) or any(p in clues for d in row[3] for p in d.split()) else
                'markdown' if re.search(r'[*\[\]]|http', clues) else None)
    return None


def test_every_kind_is_checked():
    import questions
    import quizzes
    assert {*(k for k in questions.KINDS if k not in quizzes.RULES), *(f'daily {k}' for k in questions.KINDS if k in quizzes.RULES), *quizzes.RULES} == {*CHECKED}


CHECKED = ['director', 'cast', 'first', 'tagline', 'quote', 'who_said', 'higher_lower', 'still', 'reviews', 'emoji', *NEW]


@pytest.mark.parametrize('kind', CHECKED)
def test_one_right_answer(films, kind):
    made = [q for q in (films(kind, n) for n in range(EACH)) if q]
    assert len(made) >= EACH * 0.3 and len({json.dumps(q, default=str) for q in made}) > 1         # the rules leave plenty to ask
    bad = {}
    for q in made:
        if what := wrong_with(kind, q):
            bad.setdefault(what, q)
    assert not bad, bad


# ── What's sent before it's answered ──

BEFORE = {'id', 'day', 'sheet', 'anytime', 'kernels', 'kind', 'what', 'prompt', 'options', 'shape', 'difficulty', 'above', 'beside', 'instead'}


def given_away(q, sent):
    """What a question sent to a page or to Discord says of its answer besides the question, or None: `q` as it was made."""
    if more := set(sent) - BEFORE:
        return f'{more} is sent'
    rest = json.dumps({k: v for k, v in sent.items() if k not in ('id', 'day', 'kind', 'what', 'prompt', 'options')}, ensure_ascii=False)
    right = q['options'][q['answer']] if q['shape'] != 'order' else None
    if right and person(right) in person(rest):
        return 'the answer'
    show, whole = q['show'] or {}, r'\b\d{2,}\b'
    numbers = {str(n) for n in (q['movie_id'], q['tmdb_id']) if n} | set(re.findall(whole, ' '.join([q['ref'], *show.get('beside', ()), *show.get('above', ())])))
    if seen := numbers & set(re.findall(whole, rest)):
        return f'whose pictures they are: {seen}'
    film_ = FILMS[q['movie_id'] - 5000] if q['movie_id'] else None
    if film_ and film_[0] not in q['prompt'] and (person(film_[0]) in person(rest).split() or str(film_[1]) in rest):
        return 'the film it’s about'
    return None


ALL_ON = json.dumps(dict.fromkeys(('still', 'emoji', 'who_said', 'higher_lower'), True))       # one that's a game's own comes up only with it on


def in_discord(sent):
    """What Discord would refuse of a question the bot was sent, or what its message has besides the question, or None: the
    words are all in `sent`, and a button's address says only which question it's for and which answer it is."""
    import embeds
    from discord_phone import check
    from features import games, play

    async def drawn():
        card = play._question(sent, 'Question of the day')
        return card.embed, [[b.item.custom_id for b in row] for row in card.rows], [b.item.custom_id for b in games.trivia_view(sent).children]
    embed, menu, posted = asyncio.run(drawn())
    check(embed=embed)
    if sent['prompt'].split('\n')[0][:20] not in embed.description.replace('\\', ''):
        return 'not what it asks'
    ids, *under = [[re.sub(r'^m:\d*:', '', x) for x in row] for row in menu]
    if sum(under, []) != ([f"asked?q={sent['id']}", f"trivia-say?q={sent['id']}"] if sent['shape'] == 'order' else []):      # Undo and Submit, nothing placed yet
        return f'buttons {under}'
    way = r'asked\?q=(\d+)&o=(\d)' if sent['shape'] == 'order' else r'trivia-say\?q=(\d+)&c=(\d)'
    each = [(str(sent['id']), str(i)) for i in range(len(sent['options']))]
    if [re.fullmatch(way, x).groups() for x in ids] != each or [re.fullmatch(r'trivia:(\d+):(\d)o?', x).groups() for x in posted] != each:
        return f'buttons {ids}, {posted}'
    ours = [*(p['url'] for p in sent.get('above', ())), sent['sheet']]
    shown = [u.replace(embeds.SITE_URL, '') for u in (embed.image.url, embed.thumbnail.url) if u]
    if not set(shown) <= set(ours) or sent['sheet'] and not re.fullmatch(r'/api/poll-sheets/t\d+-[0-9a-f]{16}-[0-9a-f]{20}\.jpg', sent['sheet']):
        return f'a picture of something else: {shown}'
    if any(k in sent for k in ('above', 'beside')) and not shown:
        return 'no picture'
    return None


@pytest.mark.parametrize('kind', [k for k in CHECKED if k in NEW or k in ('director', 'cast', 'first', 'tagline', 'quote')])
def test_what_is_sent_doesnt_give_it_away(films, kind):
    """The question as the site's page gets it and as the bot does, over the wire, before anyone's answered."""
    import trivia
    from app import db, Group, GroupMembership, TriviaQuestion, User
    group = Group.query.filter_by(slug='checkers').one()
    group.trivia_enabled, group.quizzes_json = True, ALL_ON
    ana = User(name='Ana', email='ana@checkers.test', is_active=True, discord_user_id='9700')
    db.session.add(ana)
    db.session.flush()
    db.session.add(GroupMembership(user_id=ana.id, group_id=group.id, status='active', role='member'))
    db.session.commit()
    gid, uid, told = group.id, ana.id, 0
    for q in filter(None, (films(kind, n) for n in range(25))):
        TriviaQuestion.query.delete()
        trivia._save(db.session.get(Group, gid), trivia.today(db.session.get(Group, gid)), 'daily', q)
        db.session.commit()
        page = client(uid).get(f'/api/trivia/today?group_id={gid}').json['question']
        bot = client().get('/api/internal/trivia/today', query_string={'discord_user_id': '9700', 'group_id': gid}, headers=H).json['question']
        for sent in (page, bot):
            assert sent['options'] == q['options'] and given_away(q, sent) is None, (given_away(q, sent), q, sent)
        assert in_discord(bot) is None, (in_discord(bot), q)
        told += 1
    assert told >= 5


# A challenge's question has the game's place in the challenge around it, and nothing yet of how it went.
AROUND = {'seconds', 'challenge', 'emoji', 'label', 'done', 'turn', 'round', 'rounds', 'q', 'of', 'score', 'round_score', 'last', 'each', 'by_step', 'left_today', 'picked',
          'worth', 'ends_at', 'left_ms'}


@pytest.mark.parametrize('kind', [k for k in CHECKED if k in NEW and not k.startswith('daily') and k not in ('plot', 'town')]
                         + ['director', 'cast', 'first', 'tagline', 'quote'])
def test_what_a_challenge_sends_doesnt_give_it_away(films, kind):
    from app import db, Challenge, ChallengePlayer, Group, GroupMembership, User
    group = Group.query.filter_by(slug='checkers').one()
    group.trivia_enabled = group.challenges_enabled = True
    ana, bo = (User(name=n, email=f'{n}@checkers.test', is_active=True, discord_user_id=d) for n, d in (('Ana', '9700'), ('Bo', '9701')))
    db.session.add_all([ana, bo])
    db.session.flush()
    db.session.add_all([GroupMembership(user_id=u.id, group_id=group.id, status='active', role='member') for u in (ana, bo)])
    db.session.commit()
    uid, told = ana.id, 0
    cid = client(uid).post('/api/challenges', json={'group_id': group.id, 'kind': 'trivia', 'opponents': [bo.id], 'stake': 0, 'questions': 1, 'deadline': 'tonight',
                                                    'visibility': 'club', 'reveal': 'sealed'}).json['id']
    for q in filter(None, (films(kind, n) for n in range(25))):
        ch = db.session.get(Challenge, cid)
        ch.state_json = json.dumps({**json.loads(ch.state_json), 'sets': {'0': [q]}})
        ChallengePlayer.query.filter_by(challenge_id=cid, user_id=uid).one().progress_json = '{}'
        db.session.commit()
        page = client(uid).get(f'/api/challenges/{cid}/play').json['question']
        bot = client().post('/api/internal/challenges', json={'action': 'play', 'challenge_id': cid, 'discord_user_id': '9700'}, headers=H).json['question']
        for sent in (page, bot):
            assert (sent['done'], sent['last'], sent['picked'], sent['score']) == (False, None, None, 0)
            sent = {k: v for k, v in sent.items() if k not in AROUND}
            assert sent['options'] == q['options'] and given_away(q, sent) is None, (given_away(q, sent), q, sent)
        told += 1
    assert told >= 5


# ── A year of them ──

def a_year_of_films():
    """300 films in the pool, everyone in them, their plots, and quotes: enough for every kind."""
    from app import db, EmojiPlot, FilmFacts, FilmPlot, PoolFilm, Quote, _utcnow_naive
    rng = random.Random(7)
    words = [a + b + c for a in ('ba', 'de', 'ki', 'lo', 'mu', 'ra', 'so') for b in ('la', 'ne', 'ri', 'to', 'vu', 'zi', 'pa') for c in ('dor', 'mek', 'sil', 'tan', 'wex', 'gol', 'fip')]
    stars, directors = [[(n, f'{w.title()} {last}') for n, w in enumerate(words[:k], start)] for k, start, last in ((330, 1000, 'Star'), (110, 5000, 'Boss'))]
    Quote.query.delete()
    for i in range(300):
        remake = i % 15 == 1                                                         # the film before's title, years later
        title, year = f'{words[i - remake].title()} {("Lane", "Hill", "Lake")[(i - remake) % 3]}', 1935 + i * 7 % 60 + 28 * remake
        who, (did, boss) = rng.sample(stars, 9), directors[i % 110]
        cast = [[pid, name, f'/{pid}.jpg', f'{words[(i * 9 + n) % 343].title()} {words[(i * 5 + n * 11) % 343].title()}'] for n, (pid, name) in enumerate(who)]
        db.session.add(PoolFilm(tmdb_id=i + 1, title=title, year=year, genres=('drama', 'comedy', 'horror')[i % 3], vote_count=(9000, 2000, 1600)[i % 3 if not remake else 0],
                                poster_url=f'https://image.tmdb.org/t/p/w342/{i}.jpg', director=boss, tagline=f'It all ends on day {i} of the long rain.', details_at=_utcnow_naive(),
                                cast_json=json.dumps([{'name': name, 'character': c} for _, name, _, c in cast])))
        db.session.add(FilmFacts(tmdb_id=i + 1, asked_at=_utcnow_naive(), runtime=80 + i * 11 % 100, cast_json=json.dumps(cast), cast_names='\n'.join(n for _, n in who),
                                 directors_json=json.dumps([[did, boss, None]])))
        db.session.add(FilmPlot(tmdb_id=i + 1, text=f'Number {i} on a list nobody was meant to read goes looking for whoever wrote it, and finds out why it was kept so long.'))
        if i % 4 == 0:
            db.session.add(Quote(text=f'That makes {i} of them, and counting.', movie=title, year=year, character=cast[0][3]))
            db.session.add(EmojiPlot(key=f'tmdb:{i + 1}', emojis='🚀👽😱🐈'))


@pytest.fixture(scope='module')
def year():
    """[the question of the day] for 400 days of a club's, as they'd be made one after the other."""
    import quizzes
    import trivia
    from app import app, db, Group
    setup_db()
    with app.app_context():
        a_year_of_films()
        group = Group(name='Yearlong', slug='yearlong', trivia_source='pool', trivia_enabled=True, quizzes_json=ALL_ON)
        db.session.add(group)
        db.session.commit()
        def still(group, rng, avoid):                         # the game's own, without fetching the picture
            films_, everyone = quizzes._films(group)
            f = rng.choice([x for x in films_ if x.key not in avoid])
            options = quizzes._options(rng, f, everyone)
            return options and {'focus': [.5, .5], 'film': quizzes._brief(f), 'options': options, 'answer': options.index(f.label)}
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(quizzes, '_still_start', still)
            asked = [trivia.question_for(group, date(2026, 1, 1) + timedelta(days=n)) for n in range(400)]
        return [{'kind': q.kind, 'ref': q.ref, 'show': json.loads(q.show_json or 'null')} for q in asked]


def test_a_year_of_kinds_in_turn(year):
    """All but Awards night, with no ballot, and maybe This week in town: little is playing."""
    import questions
    kinds = [q['kind'] for q in year]
    for i in range(6, len(year)):
        assert len(set(kinds[i - 6:i + 1])) == 7, (i, kinds[i - 6:i + 1])
    often = Counter(kinds)
    assert {*often} | {'town'} == {*questions.KINDS} - {'awards'} and max(often.values()) <= len(year) / 7 + 1, often


def test_a_year_with_pictures_twice_a_week(year):
    import questions
    had = [questions.pictured(q) for q in year]
    assert all(sum(had[i - 6:i + 1]) >= 2 for i in range(6, len(year)))


def test_a_year_with_no_film_or_quote_twice_in_90_days(year):
    import trivia
    last = {}
    for i, q in enumerate(year):
        assert i - last.get(q['ref'], -999) > trivia.REPEAT_AFTER.days, (i, q)
        last[q['ref']] = i
