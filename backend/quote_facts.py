"""What games need to know about the film quotes: which film each line is from, when that film came out (several share
a title), and which lines are for chat only. Also the corrections to the original list, checked by hand in
December 2026, that put the saved quotes right once (put_right). bot/quotes.py, the list a new install starts
with, has them already."""
import re

import discover

LONGEST = 300                       # characters: a longer line doesn't fit a question on a phone
CHAT_ONLY = {"Real loss is only possible when you love something more than you love yourself."}     # a paraphrase

# The line, its film and its speaker as first listed, and who says it. None: it's nobody's in particular.
SPEAKERS = (
    ("There are rich teams and there are poor teams. Then there's fifty feet of crap. And then there's us.",
     'Moneyball', 'Peter Brand', 'Billy Beane'),
    ('Try not to suck any dick on the way through the parking lot!', 'Clerks', 'Randal', 'Dante'),
    ('In another life, I would have really liked just doing laundry and taxes with you.',
     'Everything Everywhere All at Once', 'Evelyn', 'Waymond'),
    ('McLovin? What kind of a stupid name is that?', 'Superbad', 'Seth', 'Evan'),
    ("You know what they do for fun down here? Crab cakes and football. That's what Maryland does!",
     'Wedding Crashers', 'Chazz Reinhold', 'Flip'),
    ('Tina, you fat lard, come get some dinner!', 'Napoleon Dynamite', 'Kip', 'Napoleon'),
    ("I'm the guy who does his job. You must be the other guy.", 'The Departed', 'Billy Costigan', 'Dignam'),
    ('Times are hard for dreamers.', 'Amélie', 'narration', 'Eva'),
    ('Klaatu barada nikto.', 'The Day the Earth Stood Still', 'Klaatu', 'Helen Benson'),
    ('Get your ass to Mars.', 'Total Recall', 'Douglas Quaid', 'Hauser'),
    ("Whatever you do, don't fall asleep.", 'A Nightmare on Elm Street', 'tagline', 'Nancy'),
    ("Sounds like somebody's got a case of the Mondays.", 'Office Space', 'Nina', 'a temp at the office'),
    ("Badges? We don't need no stinking badges!", 'Blazing Saddles', 'Gabby Johnson riff', 'one of the bandits'),
    ("You've got red on you.", 'Shaun of the Dead', 'Ed', None),
    ("It's not who I am underneath, but what I do that defines me.", 'Batman Begins', 'Bruce/Rachel', 'Bruce Wayne'),
    ('Get busy living, or get busy dying.', 'The Shawshank Redemption', 'Andy/Red', 'Andy'),
    ('There is no spoon.', 'The Matrix', 'Spoon Boy/Neo', 'Spoon Boy'),
    ('Come with me if you want to live.', 'The Terminator / T2', 'Reese/Terminator', 'Kyle Reese'),
    ('Now I have a machine gun. Ho-ho-ho.', 'Die Hard', "McClane's message on a corpse", 'John McClane'),
    ('Do you expect me to talk? No, Mr. Bond, I expect you to die.', 'Goldfinger', 'Bond/Goldfinger', 'Goldfinger'),
    ('This is what happens when you find a stranger in the Alps!', 'The Big Lebowski', 'Walter, TV edit', 'Walter'),
    ('The power of Christ compels you!', 'The Exorcist', 'Fr. Karras/Merrin', 'Father Merrin'),
    ('Your mother sucks cocks in hell!', 'The Exorcist', 'the demon/Regan', 'Regan'),
    ("It's not how you fall that matters. It's how you land.", 'La Haine', 'closing narration', 'Hubert'),
    ("I'm finished.", 'There Will Be Blood', 'Daniel Plainview, last line', 'Daniel Plainview'),
    ('O Captain! My Captain!', 'Dead Poets Society', 'the students, quoting Whitman', 'Todd Anderson'),
    ('The path of the righteous man is beset on all sides by the inequities of the selfish and the tyranny of evil men.',
     'Pulp Fiction', 'Jules, Ezekiel 25:17', 'Jules'),
    ("Surely you can't be serious. I am serious. And don't call me Shirley.", 'Airplane!', 'Rumack/Striker', 'Dr. Rumack'),
    ('I must not fear. Fear is the mind-killer. Fear is the little-death that brings total obliteration. I will face my '
     'fear. I will permit it to pass over me and through me. And when it has gone past I will turn the inner eye to see '
     'its path. Where the fear has gone there will be nothing. Only I will remain.',
     'Dune', 'the Litany Against Fear', 'Lady Jessica'),
)
WORDING = {("There's so many activities!", 'Step Brothers', 'Brennan'): "There's so much room for activities!"}

# The film as first listed: its TMDB title.
FILMS = {
    'Star Wars: A New Hope': 'Star Wars',
    'Revenge of the Sith': 'Star Wars: Episode III - Revenge of the Sith',
    'The Terminator / T2': 'The Terminator',
    'The Fellowship of the Ring': 'The Lord of the Rings: The Fellowship of the Ring',
    'The Two Towers': 'The Lord of the Rings: The Two Towers',
    'Frankenstein 1931': 'Frankenstein',
    'Dracula 1931': 'Dracula',
    'The Fly 1986': 'The Fly',
    'The Thing 1982': 'The Thing',
    'Dr. Strangelove': 'Dr. Strangelove or: How I Learned to Stop Worrying and Love the Bomb',
    'Anchorman': 'Anchorman: The Legend of Ron Burgundy',
    'Talladega Nights': 'Talladega Nights: The Ballad of Ricky Bobby',
    'Austin Powers': 'Austin Powers: International Man of Mystery',
    'Dodgeball': 'DodgeBall: A True Underdog Story',
}

# When each of the list's films came out, as TMDB has it. The list never means two films of one title.
YEARS = {
    'Frankenstein': 1931, 'Dracula': 1931, 'Gone with the Wind': 1939, 'The Wizard of Oz': 1939, 'The Maltese Falcon': 1941,
    'Citizen Kane': 1941, 'Casablanca': 1943, 'Double Indemnity': 1944, 'To Have and Have Not': 1945, 'White Heat': 1949,
    'Sunset Boulevard': 1950, 'All About Eve': 1950, 'The Day the Earth Stood Still': 1951, 'On the Waterfront': 1954,
    'Seven Samurai': 1954, 'Psycho': 1960, 'Dr. No': 1962, 'Goldfinger': 1964,
    'Dr. Strangelove or: How I Learned to Stop Worrying and Love the Bomb': 1964, 'Bonnie and Clyde': 1967,
    'Cool Hand Luke': 1967, '2001: A Space Odyssey': 1968, 'Planet of the Apes': 1968, 'Night of the Living Dead': 1968,
    'Midnight Cowboy': 1969, 'Dirty Harry': 1971, 'Willy Wonka & the Chocolate Factory': 1971, 'The Godfather': 1972,
    'Magnum Force': 1973, 'The Exorcist': 1973, 'The Godfather Part II': 1974, 'Chinatown': 1974, 'Blazing Saddles': 1974,
    'Jaws': 1975, 'Dog Day Afternoon': 1975, 'The Rocky Horror Picture Show': 1975, 'Monty Python and the Holy Grail': 1975,
    'Taxi Driver': 1976, 'Network': 1976, 'Star Wars': 1977, 'Dawn of the Dead': 1978, 'Apocalypse Now': 1979,
    'Alien': 1979, 'Life of Brian': 1979, 'The Empire Strikes Back': 1980, 'The Shining': 1980, 'Caddyshack': 1980,
    'Airplane!': 1980, 'Blade Runner': 1982, 'E.T. the Extra-Terrestrial': 1982, 'Star Trek II: The Wrath of Khan': 1982,
    'Poltergeist': 1982, 'The Thing': 1982, 'Scarface': 1983, 'Sudden Impact': 1983, 'Return of the Jedi': 1983,
    'A Christmas Story': 1983, 'The Terminator': 1984, 'A Nightmare on Elm Street': 1984, 'Amadeus': 1984,
    'Back to the Future': 1985, 'Commando': 1985, "Ferris Bueller's Day Off": 1986, 'Aliens': 1986, 'The Fly': 1986,
    'Dirty Dancing': 1987, 'Wall Street': 1987, 'RoboCop': 1987, 'Spaceballs': 1987, 'Predator': 1987, 'Hellraiser': 1987,
    'The Princess Bride': 1987, 'Moonstruck': 1987, 'Full Metal Jacket': 1987, 'They Live': 1988, 'Die Hard': 1988,
    "Child's Play": 1988, 'Cinema Paradiso': 1988, 'When Harry Met Sally...': 1989, 'Field of Dreams': 1989,
    'Dead Poets Society': 1989, 'Pet Sematary': 1989, 'Total Recall': 1990, 'Home Alone': 1990, 'Goodfellas': 1990,
    'Terminator 2: Judgment Day': 1991, 'The Silence of the Lambs': 1991, 'A Few Good Men': 1992,
    'A League of Their Own': 1992, 'Glengarry Glen Ross': 1992, 'Twin Peaks: Fire Walk with Me': 1992,
    'Reservoir Dogs': 1992, 'The Sandlot': 1993, 'Jurassic Park': 1993, 'Tombstone': 1993, 'Groundhog Day': 1993,
    'Dazed and Confused': 1993, 'Forrest Gump': 1994, 'The Shawshank Redemption': 1994, 'Clerks': 1994,
    'Pulp Fiction': 1994, 'The Lion King': 1994, 'Dumb and Dumber': 1994, 'Apollo 13': 1995, 'Braveheart': 1995,
    'The Usual Suspects': 1995, 'Heat': 1995, 'La Haine': 1995, 'Se7en': 1995, 'Billy Madison': 1995, 'Tommy Boy': 1995,
    'Friday': 1995, 'Jerry Maguire': 1996, 'Independence Day': 1996, 'Scream': 1996, 'Fargo': 1996, 'Trainspotting': 1996,
    'Happy Gilmore': 1996, 'Good Will Hunting': 1997, 'Men in Black': 1997,
    'Austin Powers: International Man of Mystery': 1997, 'The Big Lebowski': 1998, 'Fear and Loathing in Las Vegas': 1998,
    'The Truman Show': 1998, 'Any Given Sunday': 1999, 'The Matrix': 1999, 'Galaxy Quest': 1999, 'Fight Club': 1999,
    'The Sixth Sense': 1999, 'Notting Hill': 1999, 'Office Space': 1999, 'Gladiator': 2000, 'American Psycho': 2000,
    'Snatch': 2000, 'The Lord of the Rings: The Fellowship of the Ring': 2001, 'Amélie': 2001, 'Spirited Away': 2001,
    'Zoolander': 2001, 'City of God': 2002, 'Harry Potter and the Chamber of Secrets': 2002,
    'The Lord of the Rings: The Two Towers': 2002, 'Lilo & Stitch': 2002,
    'The Lord of the Rings: The Return of the King': 2003, 'The Room': 2003, 'Elf': 2003, 'Old School': 2003,
    'Friday Night Lights': 2004, 'Shaun of the Dead': 2004, 'Anchorman: The Legend of Ron Burgundy': 2004,
    'Napoleon Dynamite': 2004, 'DodgeBall: A True Underdog Story': 2004, 'Batman Begins': 2005,
    'Star Wars: Episode III - Revenge of the Sith': 2005, 'Wedding Crashers': 2005, 'The Pursuit of Happyness': 2006,
    'Rocky Balboa': 2006, 'V for Vendetta': 2006, 'Talladega Nights: The Ballad of Ricky Bobby': 2006, 'The Departed': 2006,
    '300': 2007, 'Michael Clayton': 2007, 'Into the Wild': 2007, 'There Will Be Blood': 2007,
    'No Country for Old Men': 2007, 'Superbad': 2007, 'Hot Fuzz': 2007, 'The Dark Knight': 2008, 'Taken': 2008,
    'Horton Hears a Who!': 2008, 'In Bruges': 2008, 'Step Brothers': 2008, 'Tropic Thunder': 2008, 'The Hangover': 2009,
    'The Social Network': 2010, 'Inception': 2010, 'The Other Guys': 2010, 'Moneyball': 2011, 'The Help': 2011,
    'The Dark Knight Rises': 2012, 'Her': 2013, 'The Wolf of Wall Street': 2013, 'Whiplash': 2014,
    'The Grand Budapest Hotel': 2014, 'Moonlight': 2016, 'It': 2017, 'Parasite': 2019, 'Uncut Gems': 2019,
    'Portrait of a Lady on Fire': 2019, 'The Lighthouse': 2019, 'Dune': 2021, 'Everything Everywhere All at Once': 2022,
    'Oppenheimer': 2023,
}


# ─── In games ─────────────────────────────────────────────────────────────────

# A link or a ping, which no line from a film has: the bot says a quote as it's written, in the channel.
POINTS = re.compile(r'https?:|www\.|\b[\w-]+\.(?:com|net|org|gg|gift|io|co|ly|me|tv|xyz|ru|app|link)\b|<[@#:]|@(?:everyone|here)\b', re.I)


def for_games(q):
    """Whether games may use a quote, or it's for chat only."""
    return len(q.text) <= LONGEST and q.text not in CHAT_ONLY


def by_title(films):
    """film_pool's films by title, to find quotes' films in (film_of)."""
    out = {}
    for f in films:
        out.setdefault(discover.normalize(f.title), []).append(f)
    return out


def film_of(q, titles):
    """The film a quote is from, among `titles` (by_title), or None. Its year says which of two with one title (theirs
    can be a year off: a festival, then theatres). One a member added has no year: it's the best known of them."""
    films = titles.get(discover.normalize(q.movie or ''), [])
    if q.year:
        films = [f for f in films if f.year and abs(f.year - q.year) <= 1]
    return max(films, key=lambda f: (f.year == q.year, f.votes)) if films else None


# ─── The saved list, once ─────────────────────────────────────────────────────

def corrected(text, movie, character):
    """(text, film, speaker, year) for a quote on the original list."""
    who = next((after for line, film, before, after in SPEAKERS if (line, film, before) == (text, movie, character)), character)
    title = FILMS.get(movie, movie)
    return WORDING.get((text, movie, character), text), title, who, YEARS.get(title)


def put_right():
    """Once (Dec 2026): the corrections above, for the quotes saved before them. Only the original list's, and only
    those nobody has edited or removed since: the rest are somebody's choice. The database is copied first, where
    copies are kept (BACKUP_DIR); if that fails nothing changes, and the next start tries again."""
    from datetime import timedelta
    import backup
    import places
    from app import BotSetting, Quote, db
    if db.session.get(BotSetting, 'quotes_checked_done'):
        return
    list_ = Quote.query.filter_by(group_id=None, added_by=None, updated_at=None, deleted_at=None).all()
    now = lambda q: (q.text, q.movie, q.character, q.year)
    changes = [(q, after) for q in list_ if (after := corrected(*now(q)[:3])) != now(q)]
    # Another migration may have made a copy this very second, under the name this one would get: then it's the next second's.
    if changes and backup.folder() and not (backup.save('before-update')
                                            or backup.save('before-update', places.server_now() + timedelta(seconds=1))):
        return
    there = {text.lower() for text, in db.session.query(Quote.text)}
    counts = {'wording': 0, 'film': 0, 'speaker': 0, 'year': 0}
    for q, (text, movie, who, year) in changes:
        if text != q.text and text.lower() in there:             # somebody added the right wording: no line twice
            text = q.text
        for key, before, after in (('wording', q.text, text), ('film', q.movie, movie), ('speaker', q.character, who),
                                   ('year', q.year, year)):
            counts[key] += before != after
        q.text, q.movie, q.character, q.year = text, movie, who, year
    db.session.add(BotSetting(key='quotes_checked_done', value='1'))
    db.session.commit()
    print(f"Quotes put right: {counts['speaker']} speakers, {counts['film']} film names, {counts['wording']} wording, "
          f"{counts['year']} given their film's year")
