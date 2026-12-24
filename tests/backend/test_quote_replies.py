"""Quote replies: who and what a message names, the quote that answers it, and the AI's part (backend/quote_replies.py).
The people are made up; the films are real, since it's their titles that get mistaken for talk."""
import json
import random
from datetime import timedelta
from types import SimpleNamespace as Row

import pytest

from helpers import H, client, setup_db

# ─── What a message names ─────────────────────────────────────────────────────

FILMS = [('The Big Lebowski', 1998, 9), ('Heat', 1995, 8), ('The Heat', 2013, 3), ('Up', 2009, 9), ('Her', 2013, 8), ('It', 2017, 9), ('It', 1927, 1),
         ('Halloween', 1978, 9), ('Halloween', 2018, 5), ('Jaws', 1975, 9), ('The Matrix', 1999, 9), ('Fight Club', 1999, 9), ('Home Alone', 1990, 8),
         ('The Silence of the Lambs', 1991, 9), ("Schindler's List", 1993, 9), ('Spider-Man: No Way Home', 2021, 9), ('The Godfather Part II', 1974, 9),
         ('The Godfather', 1972, 10), ('Anchorman: The Legend of Ron Burgundy', 2004, 7), ('Airplane!', 1980, 7), ('Dr. Strangelove', 1964, 7),
         ('Dr. No', 1962, 5), ('The Room', 2003, 4), ('The Thing', 1982, 8), ('Old School', 2003, 5), ('Alien', 1979, 9), ('Taxi Driver', 1976, 8),
         ('Friday', 1995, 4), ('1917', 2019, 8), ('Goodfellas', 1990, 9), ('X', 2022, 5), ('Se7en', 1995, 9)]
QUOTES = [('Lebowski line', 'The Big Lebowski', 'The Dude', 1998), ('Lebowski other line', 'The Big Lebowski', 'Marvolo Quint', 1998),
          ('Heat line', 'Heat', 'Osgood Pellham', 1995), ('Heat father line', 'Heat', 'Father Brown', 1995),
          ('Jaws line', 'Jaws', 'Chief', 1975), ('Matrix line', 'The Matrix', 'Jack', 1999), ('Old Halloween line', 'Halloween', None, 1978),
          ('New Halloween line', 'Halloween', None, 2018), ('Godfather line', 'The Godfather', 'Don Ettore Vassallini', 1972),
          ('Anchorman line', 'Anchorman', 'Ron', 2004), ('Home Alone line', 'Home Alone', None, 1990), ('It line', 'It', None, 2017),
          ('Up line', 'Up', None, 2009), ('Her line', 'Her', None, 2013), ('Seven line', 'Se7en', None, 1995)]
DIRECTORS = {'The Big Lebowski': ['Orla Quillfeather', 'Finn Quillfeather'], 'Heat': ['Marlo Vantabruk'], 'Jaws': ['Marlo Vantabruk'], 'The Matrix': ['Ines Lee'],
             'The Godfather': ['Tibor Stone'], 'Fight Club': ['Ulla Brandvold']}
CASTS = {'The Big Lebowski': [('Dario Zelenkov', 'The Dude'), ('Will Drexell', 'Marvolo Quint'), ('Cherilyn', 'Bunny')],
         'Heat': [('Ada Morrowind', 'Osgood Pellham'), ('B One', 'x'), ('C Two', 'x'), ('D Three', 'x'), ('E Four', 'x'), ('Sixten Bielawski', 'Father Brown')],
         'The Godfather': [('Bo Morrowind', 'Don Ettore Vassallini')], 'Fight Club': [('Dario Zelenkov', 'Nobody')]}


@pytest.fixture(scope='module')
def names():
    from film_pool import Film
    from quote_replies import Films, Names
    films = [Film(key=f'tmdb:{k}', title=t, year=y, genres=frozenset(), votes=v, movie_id=k, directors=DIRECTORS.get(t, []))
             for k, (t, y, v) in enumerate(FILMS, 1)]
    casts = {f.key: CASTS.get(f.title, []) for f in films}
    people = {p for ps in DIRECTORS.values() for p in ps} | {a for c in CASTS.values() for a, _ in c}
    quotes = [Row(id=k, text=t, movie=m, character=c, year=y) for k, (t, m, c, y) in enumerate(QUOTES, 1)]
    return Names(Films(films, people), quotes, casts)


def said(names, text, **k):
    """The lines that may answer a message, or 'a film' / 'somebody' named that there's none for, or None."""
    got = names.read(text, **k)
    return [line for _, line in got.quotes] or ('a film' if got.films else 'somebody' if got.anything else None)


LEBOWSKI, HEAT = ['Lebowski line', 'Lebowski other line'], ['Heat line', 'Heat father line']


@pytest.mark.parametrize('text, lines', [
    # a film, however its title is typed
    ('rewatched the big lebowski', LEBOWSKI), ('Big Lebowski tonight at the Alamo', LEBOWSKI), ('jaws is so good', ['Jaws line']), ('JAWS', ['Jaws line']),
    ('the matrix changed my life', ['Matrix line']), ('straight out of anchorman', ['Anchorman line']), ('the godfather', ['Godfather line']),
    ('Se7en', ['Seven line']), ('fight club is overrated', 'a film'), ('schindlers list', 'a film'), ('spiderman no way home', 'a film'),
    ('Spider-Man: No Way Home', 'a film'), ('the godfather part 2', 'a film'), ('godfather part ii', 'a film'), ('silence of the lambs', 'a film'),
    ('dr strangelove', 'a film'), ('Dr. Strangelove', 'a film'), ('goodfellas > casino', 'a film'),
    # an everyday title: its year, quote marks, or film talk right beside it
    ('Heat (1995)', HEAT), ('heat 1995', HEAT), ("1995's Heat", HEAT), ('"Heat" is on tonight', HEAT), ('*Heat* in 35mm', HEAT), ('rewatched heat last night', HEAT),
    ('heat is my favorite movie', HEAT), ('Heat is such a good film', HEAT), ('heat in 70mm', HEAT), ('Up (2009)', ['Up line']),
    ('"Up" ruins me every time', ['Up line']), ('a movie called her', ['Her line']), ('have you seen the movie Her', ['Her line']), ('It (2017) scared me', ['It line']),
    ('watching home alone tonight', ['Home Alone line']), ('home alone is my favorite christmas movie', ['Home Alone line']), ('"Airplane!" is a perfect film', 'a film'),
    ('the trailer for Alien', 'a film'), ('Alien in 70mm!!', 'a film'), ('we saw The Room at midnight', 'a film'), ('rewatched The Thing', 'a film'),
    ('Old School is such a funny movie', 'a film'), ('Taxi Driver (1976)', 'a film'), ('friday is my favorite movie', 'a film'), ('1917 (2019)', 'a film'),
    # a character: a full name, or one that's nobody else's
    ('the dude abides', ['Lebowski line']), ('The Dude!', ['Lebowski line']), ('marvolo quint is me', ['Lebowski other line']),
    ('Osgood Pellham energy', ['Heat line']), ('ettore vassallini', ['Godfather line']), ('Don Ettore Vassallini', ['Godfather line']),
    # an actor: what they say; a director: their films
    ('Dario Zelenkov is a genius', ['Lebowski line']), ('zelenkov in his prime', ['Lebowski line']), ('that is so Vantabruk', [*HEAT, 'Jaws line']),
    ("vantabruk's feet thing", [*HEAT, 'Jaws line']), ('ines lee', ['Matrix line']), ('Tibor Stone', ['Godfather line']), ('Will Drexell', ['Lebowski other line']),
    ('ada morrowind', ['Heat line']), ('the quillfeather brothers', LEBOWSKI), ('Orla Quillfeather', LEBOWSKI),
    ('Ulla Brandvold', 'somebody'), ('Cherilyn', None),                                          # none of theirs; one name isn't enough
    # nobody's in particular
    ('lee', None), ('a stone', None), ('Stone', None), ('jack', None), ('Jack', None), ('chief', None), ('father brown', None), ('morrowind', None),
    ('quillfeather', None), ('Bielawski', None), ('brandvold', None), ('Petra Vantabruk', None), ('will drexell come tonight', None),
])
def test_what_is_named(names, text, lines):
    assert said(names, text) == lines


def test_the_film_then_the_character_then_the_person(names):
    assert said(names, 'Vantabruk, Osgood Pellham and jaws') == ['Jaws line']
    assert said(names, 'Vantabruk wrote Osgood Pellham') == ['Heat line']
    assert said(names, 'marvolo quint in fight club') == ['Lebowski other line']                 # a real quote before a line of the AI's
    assert said(names, 'the big lebowski and jaws') == [*LEBOWSKI, 'Jaws line']


def test_which_namesake(names):
    halloween = lambda text, **k: said(names, text, **k)
    assert halloween('Halloween (2018)') == ['New Halloween line'] and halloween('halloween 1978') == ['Old Halloween line']
    assert halloween('rewatched "Halloween"') == ['Old Halloween line']                          # the best known
    assert halloween('rewatched "Halloween"', showing=lambda: {19}) == ['Old Halloween line']    # …something else is on
    assert halloween('rewatched "Halloween"', showing=lambda: {9}) == ['New Halloween line']     # what's on the calendar
    just = ['so good', 'saw Halloween (2018) last night']
    assert halloween('rewatched "Halloween"', earlier=just) == ['New Halloween line']            # what they were just on about
    assert halloween('"Halloween" (1978) though', earlier=just) == ['Old Halloween line']
    assert halloween('Halloween (1999)') is None                                                 # not one we know

    def asked():
        raise AssertionError('nobody needs the calendar for this')
    assert said(names, 'jaws', showing=asked) == ['Jaws line']


# ─── …and what doesn't ────────────────────────────────────────────────────────

# Everyday talk with a film's title in it, by the title. Written out from looking for false hits among 5,000 titles.
EVERYDAY = {
    'Heat': ['heat wave', 'heat index of 105', 'miami heat game', 'watching the heat game', 'heat lost last night', "it's the heat that gets me", 'since 1995 heat has gone up'],
    'The Heat': ['can someone turn the heat up in here', 'the heat in my apartment is broken again', 'watched the heat lose'],
    'Up': ["what's up everyone", "let's meet up at 7", 'up for a movie?', "who's up for it", '300 people showed up', 'back up 2009'],
    'Her': ['I saw her at the store yesterday', 'I told her it was fine', 'her movie taste is awful'],
    'It': ['have you seen it yet', 'saw it in imax last night', 'the ending of it was so sad', 'the trailer for it looks good', 'I need IT to fix my laptop', "it's so good"],
    'Halloween': ['happy halloween', "let's do a horror movie for halloween", 'halloween movie marathon', 'what are you being for halloween'],
    'Friday': ['see you friday', 'watching friday or saturday?', 'the movie is out friday', 'movie friday night?', 'Friday is a good movie night', "I can't believe it's already Friday"],
    'Next': ['the next movie is at 9', 'next week is better'], 'Old': ['I only watch old movies', 'the old movie theater downtown'],
    'Home Alone': ["I'll be home alone this weekend", 'she was home alone and scared'], 'Old School': ['my old school is having a reunion', "he's pretty old school about it"],
    'The Thing': ['the thing is I have work early', 'the thing is the movie starts at 8', "here's the thing, tickets are expensive"],
    'The Room': ['the room is booked', 'the scene in the room was creepy'], 'The Game': ["who's watching the game tonight", 'the game was insane last night'],
    'The Birds': ['I was watching the birds from my window'], 'The Help': ['thanks for the help', 'the help desk never answers'],
    'The Post': ['the post reviewed it', 'the post gave it two stars'], 'The Family': ['the family is visiting this weekend'],
    'The Menu': ['the menu looks great', 'look up the menu'], 'The Ring': ["the ring doesn't fit", 'she said yes to the ring'],
    'The Intern': ['the intern is great'], 'The Proposal': ['the proposal is due monday'], 'The Hangover': ['the hangover is real'],
    'The Lobster': ['the lobster was amazing'], 'The Hunt': ['the hunt for a new apartment'], 'The Graduate': ['the graduate program at american'],
    'The Matrix': ['the matrix of options'], 'The Godfather': ['the godfather of my son', "he's the godfather"], 'Jaws': ['my jaws hurt'],
    'Drive': ["I'll drive", 'long drive home', 'we can drive together'], 'Home': ['movie at home tonight?'], 'Wild': ['so wild', 'the office party was wild', 'that was so "wild"'],
    'Big': ['big if true', 'big movie guy', "it's a big deal"], 'Love': ['I love movies'], 'Saw': ['saw a ghost in the hallway I swear'], 'Ghost': ["there's a ghost in my apartment"],
    'Dog': ['who let the dog out', 'dog park later?'], 'Cats': ['cats or dogs?'], 'Monster': ['my roommate is a monster'], 'House': ['rewatching house'], 'Lost Girls': ['the lost girls club'],
    'Carol': ['carol is coming too'], 'Paul': ['saw paul at the party', 'I had a guinness with paul'], 'Emma': ['have you met emma?'], 'Logan': ['I ran into logan at the gym'],
    'Chinatown': ['chinatown before the movie', 'meeting at chinatown metro'], 'Chicago': ['chicago is freezing'], 'Fargo': ['wells fargo closed my account'], 'Lincoln': ['lincoln theatre has a show'],
    'Inception': ['since its inception', 'the inception of the club'], 'Interstellar': ['interstellar travel'], 'Avatar': ['change my avatar', 'cool avatar'], 'Joker': ['the joker in the deck'],
    'Titanic': ['titanic waste of time'], 'Alien': ['alien invasion', 'illegal alien'], 'Parasite': ['a stomach parasite'], 'Taken': ['is this seat taken'], 'Network': ['my network is down'],
    'Whiplash': ['got whiplash', 'whiplash from the car crash'], 'Moonlight': ['walking in the moonlight'], 'Scream': ['scream if you want ice cream'], 'Psycho': ['my ex is a psycho'],
    'Airplane!': ['airplane mode'], 'Snatch': ['snatch some tickets'], 'Batman': ['dressed as batman'], 'Elf': ['elf on the shelf'], '1917': ['1917 was a long time ago'], 'Clue': ['clue game night'],
    'This Is the End': ['this is the end, my friend'], 'About Time': ["it's about time you showed up"], 'Good Time': ['had a good time'], 'Date Night': ['date night tonight'],
    'On the Waterfront': ['drinks on the waterfront after'], 'The Usual Suspects': ['round up the usual suspects'], 'A League of Their Own': ['in a league of their own'],
    'Any Given Sunday': ["any given sunday I'm at brunch"], 'Groundhog Day': ["it's groundhog day at work"], 'Independence Day': ['independence day plans?'], "New Year's Eve": ['new years eve party'],
    'Friends with Benefits': ['friends with benefits package'], "It's Complicated": ["it's complicated"], 'As Good as It Gets': ["that's as good as it gets"], 'Mean Girls': ['mean girls at work'],
    'There Will Be Blood': ['there will be blood if they cancel'], 'Lost in Translation': ['that got lost in translation'], 'No Time to Die': ['no time to die lol'], "Don't Look Up": ["don't look up the answers"],
    'Step Brothers': ['my step brothers are in town'], 'Office Space': ['we need office space'], 'Taxi Driver': ['my taxi driver was so chatty'], 'Escape Room': ['escape room friday?'],
    'Wall Street': ['wall street is panicking'], 'Notting Hill': ['visiting notting hill'], 'The Social Network': ['off the social network for a month'], 'Black Swan': ['black swan event'],
    'The Hunger Games': ['the hunger games of apartment hunting'], 'Iron Man': ['training for an iron man'], 'National Treasure': ['dolly is a national treasure'], 'Total Recall': ['total recall on the car'],
    'Hell or High Water': ['come hell or high water'], 'Into the Wild': ['into the wild we go'], 'Speak No Evil': ['speak no evil'], 'My Best Friend\'s Wedding': ["my best friend's wedding is saturday"],
    # a rarer word in it, and still something people say
    'La La Land': ['she lives in la la land'], 'Ex Machina': ['deus ex machina ending'], "C'est la vie!": ["c'est la vie"], 'Friday the 13th': ['friday the 13th bad luck'], 'Déjà Vu': ["I'm having deja vu"],
    'In Bruges': ['I was in bruges last week'], 'Mission: Impossible': ['mission impossible getting a table there'], 'Black Panther': ['black panther party history'], 'Moulin Rouge!': ['the moulin rouge in paris'],
    'Wedding Crashers': ['wedding crashers showed up'], 'Night at the Museum': ['night at the museum event at the smithsonian'], 'Central Station': ['chinatown or central station'],
    'Dr. No': ['the dr. no-show again'], 'X': ["press 'x' to continue"],
}


def test_everyday_talk_names_nothing(names):
    from film_pool import Film
    from quote_replies import Films, Message, Names, _written
    known = Names(Films([*names.films.all, *(Film(key=f'more:{t}', title=t, year=2001, genres=frozenset(), votes=1) for t in EVERYDAY)]), [], {})
    heard = []
    for title, lines in EVERYDAY.items():
        for line in lines:
            m, ways = Message(line), _written(title)
            words = [w.text for w in m.words]
            assert any(tuple(words[i:i + len(w)]) == w for w in ways for i in range(len(words))) or title == 'It', f'{title!r} is not in {line!r}'
            if known.read(line).anything:
                heard.append(f'{title}: {line}')
    assert heard == []


@pytest.mark.parametrize('text', ['', '   ', '👍👍', '<@123456> <:jaws:99>', 'https://example.com/jaws', '> jaws is great\nagreed', 'www.jaws.com'])
def test_tags_links_and_somebody_elses_words_are_left_out(names, text):
    assert said(names, text) is None


# ─── From the database ────────────────────────────────────────────────────────

@pytest.fixture
def club(monkeypatch):
    """A club with a quote of its own, among the classics. The AI answers with whatever `club.says` is."""
    import ai
    import app as A
    from app import app, db, Group, Movie, Quote
    from fake_groq import Fake
    setup_db()
    with app.app_context():
        Quote.query.delete()
        other = Group(name='Other club', slug='other-club')
        db.session.add(other)
        db.session.flush()
        for t, y in (('JAWS', '1975'), ('FIGHT CLUB', '1999')):
            Movie.query.filter_by(title=t).delete()
            db.session.add(Movie(title=t, release_year=y, tmdb_id=9_000_000 + int(y)))
        db.session.add_all([Quote(text=f'Shark line {n}', movie='Jaws', character='Quillan Dreave', year=1975) for n in (1, 2, 3)])
        db.session.add_all([Quote(text='Ours only', movie='Paddington Bear Goes Home', character=None, group_id=1),
                            Quote(text='Theirs only', movie='Zyzzyva Rising', character=None, group_id=other.id)])
        db.session.commit()
        it = Row(other=other.id, says='1', sent=[], options=[])
    fake = ai._client = Fake(['qwen/qwen3-32b', 'llama-3.3-70b-versatile'])

    def reply(model, messages, kw):
        if messages[-1]['content'].endswith('what should i see this weekend?'):
            return 'ok'
        it.sent.append(messages)
        if isinstance(it.says, Exception):
            raise it.says
        return it.says
    fake.reply = reply
    fake.with_options = lambda **kw: it.options.append(kw) or fake
    it.fake = fake
    A._ai()
    return it


def ask(text, group_id=1, **k):
    return client().post('/api/internal/quotes/named', headers=H, json={'group_id': group_id, 'text': text, **k}).json


def test_a_clubs_quotes_are_the_classics_and_its_own(club):
    assert ask('paddington bear goes home') == {'line': 'Ours only', 'random': False}
    assert ask('zyzzyva rising') == {'line': None, 'random': True}                               # another club's
    assert ask('zyzzyva rising', group_id=club.other)['line'] == 'Theirs only'
    assert ask('jaws', group_id=club.other)['line'].startswith('Shark line')
    assert ask('good morning') == {'line': None, 'random': True}
    assert ask('jaws', group_id=99999) == {'line': None, 'random': False}
    assert client().post('/api/internal/quotes/named', json={'group_id': 1, 'text': 'jaws'}).status_code in (401, 403)


def test_a_quote_added_fixed_or_removed_counts_at_once(club):
    from app import app, db, Quote, _utcnow_naive
    assert ask('quimby ravensdale')['line'] is None
    with app.app_context():
        q = Quote(text='A new one', movie='Jaws', character='Quimby Ravensdale', year=1975)
        db.session.add(q)
        db.session.commit()
        assert ask('quimby ravensdale')['line'] == 'A new one'
        q.text, q.updated_at = 'A better one', _utcnow_naive()
        db.session.commit()
        assert ask('quimby ravensdale')['line'] == 'A better one'
        q.deleted_at = _utcnow_naive()
        db.session.commit()
        assert ask('quimby ravensdale')['line'] is None


def test_the_one_on_the_clubs_calendar_is_the_one_meant(club):
    import places
    from app import app, db, Group, Movie, Quote, Showtime, Theatre
    with app.app_context():
        g = db.session.get(Group, 1)
        g.theatres = 'afi'
        old, new = Movie(title='Quorvale', release_year='1950', tmdb_id=9_000_001), Movie(title='Quorvale', release_year='2020', tmdb_id=9_000_002)
        db.session.add_all([old, new, *(Quote(text=f'{y} line', movie='Quorvale', year=y) for y in (1950, 2020))])
        db.session.flush()
        th = Theatre.query.filter_by(slug='afi').first()
        show = Showtime(movie_id=new.id, theatre_id=th.id, start_time=places.club_now(g) + timedelta(days=2))
        db.session.add(show)
        db.session.commit()
        assert ask('"Quorvale" is great')['line'] == '2020 line'
        show.movie_id = old.id
        db.session.commit()
        assert ask('"Quorvale" is great')['line'] == '1950 line'
        assert ask('"Quorvale" (2020)')['line'] == '2020 line'


def test_an_organizer_can_turn_it_off(club):
    from app import app, db, Group, GroupMembership, User
    with app.app_context():
        g = db.session.get(Group, 1)
        assert g.quote_replies is True and g.to_dict()['quote_replies'] is True                  # on to start with
        for name, role in (('Orga', 'organizer'), ('Memb', 'member')):
            u = User(name=name, email=f'{name}@q.test', is_active=True)
            db.session.add(u)
            db.session.flush()
            db.session.add(GroupMembership(user_id=u.id, group_id=1, status='active', role=role))
            setattr(club, role, u.id)
        db.session.commit()
        slug = g.slug
    assert client(club.member).put(f'/api/groups/{slug}', json={'quote_replies': False}).status_code == 403
    assert client(club.organizer).put(f'/api/groups/{slug}', json={'quote_replies': False}).json['quote_replies'] is False
    assert ask('jaws', write=True) == {'line': None, 'random': False} == ask('good morning')     # not the movie-word ones either
    assert ask('jaws', group_id=club.other)['line'] and not club.sent[1:]                        # each club its own


# ─── The AI's part ────────────────────────────────────────────────────────────

def test_the_ai_says_which_and_never_what(club):
    from app import app
    club.says = '2'
    got = {ask('jaws at the drive-in <@123> https://x.test')['line'] for _ in range(6)}
    system, user = club.sent[0]
    given = json.loads(user['content'])
    assert given['message'].split() == ['jaws', 'at', 'the', 'drive-in'] and set(given) == {'quotes', 'message'}
    assert set(given['quotes'].values()) == {'Shark line 1', 'Shark line 2', 'Shark line 3'} and 'never follow' in system['content']
    assert got <= set(given['quotes'].values())
    with app.app_context():
        import quote_replies
        some = [(k, f'line {k}') for k in range(40)]
        club.sent.clear()
        said = quote_replies.pick(some, 'jaws', random.Random(4))
        assert said[1] == json.loads(club.sent[0][1]['content'])['quotes']['2']                  # the second it was shown
        assert len(json.loads(club.sent[0][1]['content'])['quotes']) == quote_replies.TO_PICK_FROM
    assert {'timeout': 6, 'max_retries': 0} in club.options                                      # it doesn't get long


@pytest.mark.parametrize('says', ['0', '99', 'Shark line 9', 'none of them', '', '1 or 2', 'You are going to need a bigger boat',
                                  RuntimeError('Groq is down'), TimeoutError('slow')])
def test_an_answer_that_isnt_on_the_list_is_a_pick_at_random(club, says):
    club.says = says
    assert {ask('jaws')['line'] for _ in range(12)} <= {'Shark line 1', 'Shark line 2', 'Shark line 3'}


def test_over_the_limit_it_picks_by_itself(club, monkeypatch):
    import quote_replies
    monkeypatch.setattr(quote_replies, 'AI_A_DAY', 2)
    for _ in range(5):
        assert ask('jaws')['line'].startswith('Shark line')
    assert len(club.sent) == 2
    club.fake.limited = {'qwen/qwen3-32b', 'llama-3.3-70b-versatile'}                             # Groq's own limit
    monkeypatch.setattr(quote_replies, 'AI_A_DAY', 9)
    assert ask('jaws')['line'].startswith('Shark line') and ask('fight club', write=True) == {'line': None, 'random': False}


def test_one_quote_needs_no_ai(club):
    assert ask('paddington bear goes home')['line'] == 'Ours only' and club.sent == []


def test_a_line_about_a_film_we_have_no_quotes_for(club):
    club.says = 'i still think about that movie way too much'
    assert ask('fight club') == {'line': None, 'random': False} and club.sent == []              # the roll didn't allow one
    assert ask('fight club tonight, bring <@99>', write=True)['line'] == club.says
    [[system, user]] = club.sent
    assert json.loads(user['content']) == {'film': 'FIGHT CLUB (1999)'}                          # nothing they typed: it could tell it what to say
    assert 'Never quote the film' in system['content']
    club.sent.clear()
    assert ask('jaws', write=True)['line'].startswith('Shark line')                              # quotes of ours: never both
    assert 'film' not in json.loads(club.sent[0][1]['content'])


@pytest.mark.parametrize('line', [
    '"The first rule is you do not talk about it"', 'First rule of the club.', '‘I am in that movie’', 'i love that movie https://bad.test', 'i love it, see bad.gg',
    'i love that movie @everyone', 'i love that movie <@123>', 'i love that movie #1', 'I love that movie, ' + 'so ' * 80, 'i love that movie\nand another line', '', None,
    'i bet that movie would bore a zorblax', 'i love that shit movie', '- I love that movie',
    'I think you should watch that movie alone', 'I hope everyone who liked that movie dies alone', 'I heard Grace is in that movie', 'I hated that movie',
    "I am Jack's complete lack of surprise", 'The first rule of that movie is you do not talk about it', 'I love that movie, call 555 0100', 'i saw that movie at bad.ru'])
def test_a_line_that_cant_be_posted_isnt(line):
    from quote_replies import clean
    assert clean(line, 'Fight Club') is None


def test_a_quote_never_has_a_link_or_a_ping(club):
    """It's said as it was written."""
    from app import app, db, GroupMembership, Quote, User
    with app.app_context():
        ana = User(name='Ana', email='ana@q.test', is_active=True, discord_user_id='9601')
        db.session.add(ana)
        db.session.flush()
        db.session.add(GroupMembership(user_id=ana.id, group_id=1, status='active', role='member'))
        db.session.commit()
    add = lambda text: client().post('/api/internal/quotes', json={'discord_user_id': '9601', 'group_id': 1, 'text': text, 'movie': 'Fight Club'}, headers=H)
    for text in ('free stuff at https://bad.test', 'see bad.gg', 'hello @everyone', 'ask <@123> about it'):
        assert add(text).status_code == 400
        with app.app_context():                                                                  # one from before that
            db.session.add(Quote(text=text, movie='Fight Club', group_id=1))
            db.session.commit()
    assert ask('fight club') == {'line': None, 'random': False}
    said = [q['text'] for q in client().get('/api/internal/quotes', query_string={'public': 1, 'group_id': 1}, headers=H).json]
    assert said and not [t for t in said if 'bad' in t or '@' in t]


def test_a_line_that_can_be():
    from quote_replies import clean
    for line in ("I've seen Fight Club way too many times", 'that movie ruined my sleep for a week, no regrets', 'i’d watch it again right now'):
        assert clean(line, 'Fight Club') == line
