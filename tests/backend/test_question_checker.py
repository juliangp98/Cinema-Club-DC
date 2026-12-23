"""Every question has one right answer (Dec 2026): a few hundred of each kind, made offline from a small
set of films that's all traps (sequels, remakes with one title, co-directors, short titles, lines that name
their film), each checked against what we know to be true here, not against the rules that made it."""
import json
import random
import re

import pytest

from helpers import setup_db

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
]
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
TWICE = {t for t in [r[0] for r in FILMS] if [r[0] for r in FILMS].count(t) > 1}
person = lambda n: re.sub(r'\W+', ' ', n).lower()


@pytest.fixture
def films(monkeypatch):
    """The set above as the site's own films, for the club `group` below; nothing's looked up."""
    import film_pool
    import quizzes
    import trivia
    from app import app, db, EmojiPlot, Group, Movie, Quote
    setup_db()
    with app.app_context():
        everyone = []
        for i, (title, year, _, directors, tagline, _, characters) in enumerate(FILMS):
            m = Movie(id=5000 + i, title=title, release_year=str(year), tmdb_id=5000 + i, genres='drama,thriller' if i % 2 else 'drama,action',
                      director=directors[0], crew_json=json.dumps([{'name': d, 'job': 'Director'} for d in directors]),
                      tagline=tagline and tagline.lstrip('!'), description='A plot.',
                      cast_json=json.dumps([{'name': f'Actor {i}-{n}', 'character': c} for n, c in enumerate(characters)]))
            everyone.append(film_pool.from_movie(m))
        monkeypatch.setattr(film_pool, 'films', lambda source='both': (everyone, everyone))
        monkeypatch.setattr(quizzes, '_backdrops', lambda tid: [f'/{tid}.jpg'])
        monkeypatch.setattr(quizzes, '_picture', lambda path: b'jpeg', raising=False)
        monkeypatch.setattr(quizzes, '_tmdb_reviews', lambda tid: [r.format(title=FILMS[tid - 5000][0], year=FILMS[tid - 5000][1],
                                                                        who=FILMS[tid - 5000][3][0]) for r in REVIEWS])
        monkeypatch.setattr(quizzes, '_too_few', set())
        Quote.query.delete()
        db.session.add_all([Quote(text=t, movie=m, character=who) for t, m, who, _, _ in QUOTES])
        db.session.add_all([EmojiPlot(key=f.key, emojis='🚀👽😱🐈') for f in everyone])
        group = Group(name='Checkers', slug='checkers', trivia_source='local')
        db.session.add(group)
        db.session.commit()
        c = {'subjects': everyone, 'everyone': everyone, 'on_calendar': set(), 'recent': set(), 'source': 'local',
             'quotes': Quote.query.order_by(Quote.id).all()}
        yield lambda kind, n: (getattr(trivia, f'_{kind}')(random.Random(n), c) if hasattr(trivia, f'_{kind}')
                               else quizzes.RULES[kind][0](group, random.Random(n)))


def tells(text, row):
    """Whether a text has any of the words that would give this film away."""
    return bool(set(re.findall(r'[a-z0-9]+', text.lower())) & {*row[5].split(), str(row[1])})


def same_series(options, right):
    return [o for o in options if o != right and BY_LABEL[o][2] == BY_LABEL[right][2]]


def wrong_with(kind, q):
    """What's wrong with a question, or None."""
    if kind == 'higher_lower':
        a, b = q['chain'][:2]
        return ('a title two films share' if {a['title'], b['title']} & TWICE else 'the same year' if a['year'] == b['year'] else None)
    options, right = q['options'], q['options'][q['answer']]
    if len(options) != 4 or len({person(o) for o in options}) != 4:
        return 'a repeated choice'
    if kind == 'director':
        credited = {person(d) for d in BY_LABEL[q['prompt'][len('Who directed '):-1]][3]}
        return None if [person(o) in credited for o in options].count(True) == 1 and person(right) in credited else 'a second right answer'
    if kind == 'cast_q':
        n = FILMS.index(BY_LABEL[q['prompt'][len('Who’s in '):-1]])
        return None if [o for o in options if o.startswith(f'Actor {n}-')] == [right] else 'a second right answer'
    if kind == 'first':
        years = {t: y for t, y, *_ in FILMS}
        return ('a title two films share' if set(options) & TWICE else None if right == min(options, key=years.get)
                and len({years[o] for o in options}) == 4 else 'a wrong or second right answer')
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


@pytest.mark.parametrize('kind', ['director', 'cast_q', 'first', 'tagline', 'quote', 'who_said', 'higher_lower', 'still', 'reviews', 'emoji'])
def test_one_right_answer(films, kind):
    made = [q for q in (films(kind, n) for n in range(EACH)) if q]
    assert len(made) >= EACH * 0.6                                 # the rules leave plenty to ask
    bad = {}
    for q in made:
        if what := wrong_with(kind, q):
            bad.setdefault(what, q)
    assert not bad, bad
