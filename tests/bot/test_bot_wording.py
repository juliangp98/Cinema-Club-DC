"""The sentences in what the bot posts by itself (bot/wording.py): each where it's true, and in the
nearest case where it isn't. How the whole posts read: test_posts_are_plain (test_bot_front_desk.py)."""
from datetime import datetime

import pytest

from helpers import patch_bot_api


@pytest.fixture(autouse=True)
def bot():
    return patch_bot_api()


def on(title, start='19:15', going=(), maybe=(), watch=(), day=18, **kw):
    """A row of Tonight's list."""
    return {'showtime_id': 1, 'movie_id': 1, 'title': title, 'start_time': f'2031-06-{day}T{start}:00', 'theatre': 'AFI', 'format_label': None, 'note': None,
            'open': True, 'going': list(going), 'maybe': list(maybe), 'watch': list(watch), 'going_more': 0, 'maybe_more': 0, 'watch_more': 0,
            'minutes': None, 'last': False, **kw}


HEAT = on('Heat', '21:00', watch=['Cy'])


# ─── Which line ───────────────────────────────────────────────────────────────

def test_never_the_same_line_twice_running():
    import wording
    lines = [('tie', None), ('by one', 'Ana is ahead by one.'), ('source', 'Most of it came from trivia.')]
    assert wording.pick(lines) == ('by one', 'Ana is ahead by one.')
    assert wording.pick(lines, 'by one') == ('source', 'Most of it came from trivia.')
    assert wording.pick(lines[:2], 'by one') == (None, None) == wording.pick([])
    wording._said.clear()
    assert [wording.pick_in(7, lines[:2]) for _ in range(3)] == ['Ana is ahead by one.', None, 'Ana is ahead by one.']
    assert wording.pick_in(8, lines[:2]) == 'Ana is ahead by one.'                     # another channel's its own


# ─── Tonight ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('shows, says', [
    ([on('Paris, Texas', watch=['Bo'], last=True), HEAT], 'Last chance for Paris, Texas.'),
    ([on('Ran', watch=['Bo'], last=True), {**HEAT, 'last': True}], 'Last chance for Ran and Heat.'),
    ([on(t, watch=['Bo'], last=True) for t in 'ABC'], None),                           # a list of them isn't a line
    ([on('Ran', watch=['Bo'], last=True, note='sold out'), HEAT], None),               # nobody can go
    ([on('Ran', watch=['Bo'], last=True, note='cancelled'), HEAT], None),
    ([on('Ran', watch=['Bo'], last=True, open=False), HEAT], None),                    # it's started
    ([on('Psycho', going=['Ana', 'Bo'], going_more=1), HEAT], 'Three of you at Psycho tonight.'),
    ([on('Psycho', '14:30', going=['Ana', 'Bo', 'Cy']), HEAT], 'Three of you at Psycho today.'),
    ([on('Psycho', going=['Ana', 'Bo']), HEAT], None),
    ([on('Psycho', going=['Ana', 'Bo', 'Cy']), on('Heat', going=['Dee', 'Vi', 'Mo'])], None),
    ([on('Psycho', going=['Ana', 'Bo', 'Cy'], note='cancelled'), HEAT], None),
    ([on('Psycho', going=['Ana'])], "Ana's going to this one. Anyone else?"),
    ([on('Psycho', going=['James']), HEAT], 'James is going to Psycho. Anyone else?'),
    ([on('Psycho', going=['Ana'], maybe=['Bo']), HEAT], None),                         # somebody else might be
    ([on('Psycho', going=['Ana'], maybe_more=1), HEAT], None),
    ([on('Psycho', going_more=1), HEAT], None),                                        # one who isn't named here
    ([on('Psycho', going=['Ana']), on('Heat', going=['Bo'])], None),                   # two on their own: neither's singled out
    ([on('Psycho', going=['Ana'], note='sold out'), HEAT], None),
    ([on('Psycho', going=['Ana'], open=False), HEAT], None),
    ([HEAT, on('Alien', '23:15', watch=['Bo'], minutes=170)], 'The late one lets out around 2.'),
    ([on('Alien', '23:15', watch=['Bo'], minutes=117)], 'This one lets out around 1.'),
    ([on('Alien', '00:15', watch=['Bo'], minutes=100, day=19)], 'This one lets out around 2.'),
    ([HEAT, on('Alien', '22:00', watch=['Bo'], minutes=140)], None),                   # twenty past twelve isn't late
    ([HEAT, on('Alien', '23:15', watch=['Bo'])], None),                                # nobody said how long it is
    ([on('Heat', '23:15', watch=['Bo'], minutes=120), on('Alien', '23:15', watch=['Bo'], minutes=170)], None),
    ([HEAT], None),
    ([], None),
])
def test_tonight(shows, says):
    import wording
    assert wording.tonight(shows)[1] == says


def test_tonight_says_something_else_than_the_night_before():
    import wording
    shows = [on('Ran', going=['Ana'], last=True), HEAT]
    assert wording.tonight(shows) == ('last chance', 'Last chance for Ran.')
    assert wording.tonight(shows, 'last chance') == ('anyone else', "Ana's going to Ran. Anyone else?")


# ─── The Monday digest ────────────────────────────────────────────────────────

def test_the_digests_first_line():
    import wording
    plan = {**on('Stalker', '19:00'), 'wanters': ['Ana', 'Bo'], 'wanters_more': 1, 'once': True}
    ran = on('Ran', '14:00')
    says = lambda d, last=None: wording.digest(d, last)[1]
    assert says({'plans': [plan], 'last_chance': [ran]}) == 'Stalker plays once this week, Wednesday at 7 at AFI, and three of you want to see it.'
    assert says({'plans': [plan], 'last_chance': [ran]}, 'once') == 'Last chance for Ran, Wednesday at 2 PM at AFI.'
    assert says({'plans': [{**plan, 'once': False}]}) is None
    assert says({'last_chance': [ran, on('Heat')]}) is None
    assert says({}) is None and says({'plans': [], 'repertory': None}) is None


@pytest.mark.parametrize('n, where, says', [
    (0, [], None), (1, ['Suns'], 'Quiet week. One repertory screening, at Suns.'), (2, ['Suns'], 'Quiet week. Two repertory screenings, both at Suns.'),
    (3, ['AFI', 'Suns'], 'Quiet week. Three repertory screenings.'), (4, ['Suns'], None)])
def test_a_quiet_week(n, where, says):
    import wording
    d = {'repertory': {'count': n, 'theatres': where}}
    assert wording.digest(d)[1] == says
    for what in ({'kinds': ['opening']}, {'kinds': ['late-night', 'rare']}, {'whos_going': [on('Nope')]}, {'watchlist': [on('Nope')]}):      # not with something else to see
        assert wording.digest({**d, **what})[1] is None
    assert wording.digest({**d, 'kinds': ['unseen']})[1] == says


def test_last_week():
    import wording
    r = {'films': 14, 'top_film': {'title': 'Heat', 'count': 3}, 'discussed': {'title': 'Ran', 'comments': 5, 'url': None}, 'poll': {'title': 'Oscars', 'winner': 'Ana', 'kernels': 12}}
    assert wording.last_week(r) == ("14 films between you at the club's theatres, three of you at Heat. Most talked about: Ran, 5 comments. Oscars: Ana, 12 🍿.")
    assert wording.last_week({'films': 1, 'top_film': None}) == "1 film between you at the club's theatres."
    assert wording.last_week({'films': 0, 'top_film': None, 'discussed': None, 'poll': None}) == '' == wording.last_week({})


# ─── New showtimes, and who's going ───────────────────────────────────────────

def test_how_many_are_on_film():
    import wording
    assert [wording.on_film(*x) for x in ((4, 23), (1, 23), (2, 2), (5, 5), (1, 1), (0, 23), (None, 23))] == [
        'Four are on film.', 'One is on film.', 'Both are on film.', 'All of them are on film.', "It's on film.", None, None]


def test_an_rsvp_someone_shared():
    import embeds
    it = {'title': 'PSYCHO', 'start_time': '2031-06-20T21:30:00', 'theatre': 'SUNS', 'format_label': '35mm', 'status': 'going'}
    says = lambda *items: embeds.rsvp_share_embed({'user': 'Ana', 'items': list(items)}).description
    assert says(it) == "Ana's going to **PSYCHO**, Fri 6/20 at 9:30 PM, SUNS, 35mm."
    assert says({**it, 'makes': None}) == says(it)                                     # the first to say so
    assert says({**it, 'makes': 4}) == "Ana's going to **PSYCHO** too, Fri 6/20 at 9:30 PM, SUNS, 35mm. That makes four."
    assert says({**it, 'status': 'maybe'}) == 'Ana might go to **PSYCHO**, Fri 6/20 at 9:30 PM, SUNS, 35mm.'
    assert says(it, {**it, 'title': 'ALIEN', 'format_label': None}) == (
        "Ana's going to two screenings:\n• **PSYCHO**, Fri 6/20 at 9:30 PM, SUNS, 35mm\n• **ALIEN**, Fri 6/20 at 9:30 PM, SUNS")
    assert says(it, {**it, 'status': 'maybe'}).startswith('Ana has plans for two screenings:') and says(it, {**it, 'status': 'maybe'}).endswith('35mm (maybe)')


def test_whos_in():
    import wording
    card = on('PSYCHO')
    says = lambda **d: wording.company({'card': card, 'by': 'Ana', **d})
    assert says(going=True) == "Ana's going to **PSYCHO** on Wednesday 6/18 and wants company."
    assert says(going=False) == says() == "Ana's asking who's in for **PSYCHO** on Wednesday 6/18."
    assert says(by=None, going=True) == "Who's in for **PSYCHO** on Wednesday 6/18?"
    assert says(started=True, going=True) == 'Ana asked who was in for **PSYCHO** on Wednesday 6/18.'
    assert says(started=True, by=None) == '**PSYCHO** on Wednesday 6/18'


@pytest.mark.parametrize('at, says', [
    ('2031-06-17T19:30', 'last night'), ('2031-06-18T00:15', 'last night'), ('2031-06-17T14:00', 'yesterday'), ('2031-06-18T09:00', 'today'),
    ('2031-06-15T19:00', 'on Sunday'), ('2031-06-11T19:00', 'on Wednesday 6/11')])
def test_did_you_make_it(at, says, monkeypatch):
    import embeds
    from features import alerts
    monkeypatch.setattr(alerts, 'zone_now', lambda tz: datetime(2031, 6, 18, 12))
    one = {'showtime_id': 1, 'title': 'PSYCHO', 'start_time': at, 'theatre': 'AFI', 'format_label': '35mm', 'theatre_color': '#4a7c6f', 'poster_url': 'https://p.test/p.jpg'}
    card = alerts.attendance_embed([one], 'America/New_York')
    assert card.title == f'Did you make it to PSYCHO {says}?' and 'AFI, 35mm' in card.description and 'diary' not in card.description
    assert card.thumbnail.url == 'https://p.test/p.jpg' and str(card.colour) == '#4a7c6f'
    assert 'diary' not in alerts.attendance_embed([{**one, 'letterboxd': {}}]).description
    assert alerts.attendance_embed([{**one, 'letterboxd': {'rating': 4}}]).description.endswith("It's in your Letterboxd diary.")
    assert embeds.plain('*A*') in alerts.attendance_embed([{**one, 'title': '*A*'}]).title
    two = alerts.attendance_embed([one, {**one, 'title': 'ALIEN'}], None, {'sheet': '/api/poll-sheets/f1.2-a-b.jpg', 'poster_url': None})
    assert two.title == 'Did you make it to these?' and two.description.count('\n') == 1 and two.image.url.endswith('/f1.2-a-b.jpg')


# ─── Films seen ───────────────────────────────────────────────────────────────

def test_milestones():
    import wording
    film = {'what': 'films', 'name': 'Ana', 'n': 25, 'year': None}
    key = lambda *people, **kw: wording.milestone({'what': 'key', 'theatre': 'Suns', 'people': [list(p) for p in people], **kw})
    assert wording.milestone(film) == 'Ana just saw film number 25 this year.'
    assert wording.milestone({**film, 'film': 'Heat', 'at': 'AFI Silver'}) == 'Ana just saw film number 25 this year. It was Heat, at AFI Silver.'
    assert wording.milestone({**film, 'film': 'Heat', 'at': None}) == 'Ana just saw film number 25 this year. It was Heat.'
    assert wording.milestone({**film, 'film': 'Heat', 'year': 2030}) == 'Ana got to 25 films in 2030.'       # said in January
    assert key(('Cy', 7), ('Ben', 6)) == "Cy has the Suns key now, 7 visits to Ben's 6."
    assert key(('Cy', 7), ('Ben', 4)) == 'Cy has the Suns key now, with 7 visits.' == key(('Cy', 7))         # nobody's shown to be far behind
    assert key(('Cy', 3), ('Ben', 2), first=True) == 'First key of the year: Cy, Suns, three visits.'


def test_the_months_line():
    import wording
    says = lambda films, together=0, *lines: wording.month({'title': 'June', 'films': films, 'together': together, 'lines': [list(x) for x in lines]})
    most, old, long = ('Most films', 'Ana and Bo, 12'), ('Oldest', 'Sunrise, 1927'), ('Longest', 'Ran, 2h 42m')
    assert says(42, 9, most, old) == 'June: 42 films, 9 of them together. Ana and Bo saw the most, 12.'
    assert says(2, 2, old, long) == 'June: 2 films, both of them together. The oldest was Sunrise, 1927.'
    assert says(3, 3, long) == 'June: 3 films, all of them together. The longest was Ran, 2h 42m.'
    assert says(1, 1) == 'June: 1 film, together.' and says(1) == 'June: 1 film.'
    assert says(3, 0, ('Keys taken', 'Suns by Cy')) == 'June: 3 films.'


def test_the_closest_key():
    import wording
    says = lambda behind: wording.closest_key({'closest': {'name': 'Cy', 'holder': 'Ana', 'theatre': 'Suns', 'behind': behind}})
    assert says(1) == 'Cy is one visit behind Ana at Suns.' and says(0) == 'Cy is level with Ana at Suns.'
    assert wording.closest_key({'closest': None}) is None is wording.closest_key({})


# ─── The leaderboard ──────────────────────────────────────────────────────────

def board(*rows, hidden=0, by='films', period='month'):
    """What could be said under a leaderboard of (name, place, number)."""
    import wording
    return [line for _, line in wording.board({'rows': [{'place': p, by: n, 'user': {'name': who}, 'breakdown': {'trivia': n}} for who, p, n in rows], 'hidden': hidden}, by, period) if line]


def test_under_a_leaderboard():
    assert board(('Ana', 1, 9), ('Ben', 2, 8), ('Cy', 3, 1)) == ["Ana's ahead by one."]
    assert board(('Ana', 1, 9), ('Ben', 2, 7), ('Cy', 3, 1)) == ['Ben needs two more to catch Ana.']
    assert board(('Ana', 1, 9), ('Ben', 2, 7)) == []                                   # Ben's last: that isn't said
    assert board(('Ana', 1, 9), ('Ben', 2, 7), ('Cy', 2, 7)) == []                     # nor of one of two
    assert board(('Ana', 1, 20), ('Ben', 2, 13), ('Cy', 3, 1)) == ["Nobody's close to Ana this month."]
    assert board(('Ana', 1, 20), ('Ben', 2, 13), ('Cy', 3, 1), period='all') == ["Nobody's close to Ana."]
    assert board(('Ana', 1, 20), ('Ben', 2, 14), ('Cy', 3, 1)) == []                   # neither near nor far
    assert board(('Ana', 1, 4), ('Ben', 1, 4), ('Cy', 3, 1)) == ['Ana and Ben are tied at the top.'] == board(('Ana', 1, 4), ('Ben', 1, 4))
    assert board(*((n, 1, 4) for n in ('Ana', 'Ben', 'Cy')), ('Dee', 4, 1)) == ['Three-way tie at the top.']
    assert board(('Ana', 1, 4)) == [] == board()                                       # one person is no race


def test_the_leaderboard_never_speaks_for_someone_who_isnt_on_it():
    """Members who aren't in the server keep their places there, and are only counted."""
    assert board(('Ana', 2, 9), ('Ben', 3, 8), hidden=1) == []                         # somebody else is first
    assert board(('Ana', 1, 9), ('Ben', 3, 8), hidden=1) == []                         # …or second, or level with Ana
    assert board(('Ana', 1, 9), ('Ben', 1, 9), hidden=1) == []                         # …or could be a third at the top


def test_it_doesnt_say_where_anyones_kernels_came_from():
    """All of Ana's are from trivia here: who sees how someone does at games is up to them."""
    assert board(('Ana', 1, 40), ('Ben', 2, 34), ('Cy', 3, 1), by='kernels') == []


# ─── Games ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('got, of, says', [
    (3, 5, ' Three of five got it.'), (1, 5, ' One of five got it.'), (0, 5, ' Nobody got it.'), (5, 5, ' All five got it.'),
    (2, 2, ' Both got it.'), (1, 1, ' One answer, and it was right.'), (0, 1, ' Nobody got it.'), (0, 0, ''), (12, 30, ' 12 of 30 got it.')])
def test_yesterdays_question(got, of, says):
    import wording
    assert wording.yesterday({'right': 'Ida Lupino', 'stats': {'correct': got, 'answered': of}}) == f'It was **Ida Lupino**.{says}'


def test_yesterdays_lie_and_yesterdays_order():
    import wording
    says = lambda **q: wording.yesterday({'stats': {}, **q})
    assert says(kind='lie', right='It runs 1h 55m') == 'The lie: **It runs 1h 55m**.'
    assert says(kind='order', shape='order', right='Heat, Alien') == 'In order: **Heat, Alien**.'


def test_a_bingo_win():
    import embeds
    says = lambda **p: (lambda e: (e.title, e.description))(embeds.bingo_win_embed({'name': 'Ana', 'which': 'line', 'month_label': 'June', 'kernels': 5, **p}))
    assert says(first=True, square='On film') == ("Ana got bingo, the first on June's card", 'The “On film” square did it. +5 🍿')
    assert says(first=False, square=None) == ('Ana got bingo', '+5 🍿')
    full = lambda left: says(which='full', kernels=10, days_left=left)[0]
    assert [full(n) for n in (9, 1, 0, None)] == ['Ana filled the whole card with nine days to go', 'Ana filled the whole card with a day to go',
                                                  'Ana filled the whole card on the last day', 'Ana filled the whole card']


def test_who_had_a_polls_answer():
    import wording
    p = lambda name, n: {'name': name, 'kernels': n}
    assert wording.called_it([p('Ana', 4), p('Bo', 2)]) == '**Ana** +4 and **Bo** +2 called it.'
    assert wording.called_it([p(None, 4), p(None, 2)]) == '2 on the site called it.'
    assert wording.called_it([]) == 'Nobody had that one.' and wording.missed_it([]) is None
    assert wording.missed_it([p('Cy', 0), p('Dee', -2)]) == 'Missed: **Cy** and **Dee** -2'


def test_who_won_a_poll():
    import wording
    at = lambda name, n=12, right=3: {'name': name, 'kernels': n, 'correct': right}
    says = lambda *top, tied=1, winners=5: wording.poll_winner({'top': list(top), 'tied': tied, 'winners': [{}] * winners})
    assert says(at('Ana'), at('Bo', 11)) == '**Ana** wins with 12 🍿, 3 of 5 right.'
    assert says(at('Ana'), at('Bo', 11), winners=1) == '**Ana** wins with 12 🍿.'
    assert says(at('Ana'), at('Bo'), at('Cy', 1), tied=2) == '**Ana** and **Bo** tie at 12 🍿, 3 of 5 right.'
    assert says(at('Ana'), at('Bo'), at('Cy'), tied=6) == 'Six of you tie at 12 🍿, 3 of 5 right.'           # more than are listed
    assert says(at('Ana'), at('Bo'), at('Cy', 1), tied=None) == '**Ana** and **Bo** tie at 12 🍿, 3 of 5 right.'   # an older backend doesn't say
    assert says(at('Ana'), at('Bo', 11), tied=None) == '**Ana** wins with 12 🍿, 3 of 5 right.'
    assert says(at(None), at('Bo', 11)) == 'A member on the site wins with 12 🍿, 3 of 5 right.'
    assert says(at('Ana', 0, 0)) is None is says()                                     # nobody got anything: no winner


def player(name, status='finished', **kw):
    return {'name': name, 'status': status, 'invited': True, 'score': None, 'winner': False, 'net': None, 'rounds_won': None, **kw}


def duel(*players, **kw):
    return {'game': 'Trivia', 'kind': 'trivia', 'by': 'Ana', 'games': 1, 'stake': 10, 'pot': 10 * len(players), 'backing': {'count': 0}, 'players': list(players), **kw}


def test_a_challenge_opens():
    import wording
    ana, asked = player('Ana', 'accepted', invited=False), lambda *names: [player(n, 'invited') for n in names]
    says = lambda *names, **kw: wording.challenge_opens(duel(ana, *asked(*names), **kw))
    assert says('Ben') == 'Ana challenged Ben to trivia'
    assert says('Ben', 'Cy', game='Who said it', kind='who_said') == 'Ana challenged Ben and Cy to Who said it'
    assert says('Ben', 'Cy', 'Dee', 'Vi', games=2) == 'Ana challenged Ben, Cy, Dee and one more to a gauntlet'
    assert says(None) == 'Ana challenged someone to trivia' and says(None, None) == 'Ana challenged two members to trivia'
    assert says() == 'Ana started a challenge: Trivia' and says(by=None) == 'A challenge: Trivia' == says('Ben', by=None)
    assert [wording.seats(n) for n in (0, 1, 3)] == [None, 'One seat left if anyone wants it.', 'Three seats left if anyone wants one.']


def test_a_challenges_result():
    """The title, and whether it says all there is (two players, both named)."""
    import wording
    says = lambda *players, **kw: wording.challenge_result(duel(*players, **kw))
    ana, ben = player('Ana', score=4, winner=True, net=10), player('Ben', score=2, net=-10)
    assert says(ana, ben) == ('Ana beat Ben 4 to 2 and takes the 20 🍿', True)
    assert says({**ana, 'net': 0}, {**ben, 'net': 0}, stake=0, pot=0) == ('Ana beat Ben 4 to 2', True)
    assert says({**ana, 'rounds_won': 2}, {**ben, 'rounds_won': 1}, games=3) == ('Ana beat Ben 2 to 1 in games and takes the 20 🍿', True)
    assert says(ana, {**ben, 'score': 4}) == ('Ana beat Ben and takes the 20 🍿', True)          # on time, not on points
    assert says(ana, {**ben, 'status': 'forfeit'}) == ('Ana wins with 4 and takes the 20 🍿', False)     # Ben never played
    assert says(ana, {**ben, 'name': None}) == ('Ana wins with 4 and takes the 20 🍿', False)
    assert says({**ana, 'name': None}, ben) == ('Someone wins with 4 and takes the 20 🍿', False)
    assert says({**ana, 'net': 20}, ben, player('Cy', score=1, net=-10)) == ('Ana wins with 4 and takes the 30 🍿', False)


def test_a_challenge_nobody_won_outright():
    import wording
    says = lambda *players, **kw: wording.challenge_result(duel(*players, **kw))
    ana, ben, cy = (player(n, score=4, winner=True, net=0) for n in ('Ana', 'Ben', 'Cy'))
    assert says(ana, ben) == ('Ana and Ben tied at 4, so everyone gets their kernels back', True)
    assert says(ana, ben, backing={'count': 1}) == ('Ana and Ben tied at 4', True)               # the backers' may not have
    assert says(ana, ben, stake=0) == ('Ana and Ben tied at 4', True)
    assert says({**ana, 'net': 5}, {**ben, 'net': 5}, player('Cy', score=1, net=-10)) == ('Ana and Ben tied at 4 and split the pot', False)
    assert says(ana, {**ben, 'name': None}, cy, stake=0) == ('Three players tied at 4', False)
    assert says(player('Ana', 'forfeit'), player('Ben', 'forfeit')) == ('Decided', False)


def test_a_tournament():
    import wording
    cup = {'by': 'Ana', 'status': 'done', 'places': ['Ben', 'Dee', 'Cy'], 'came_back': False}
    assert wording.cup_title(cup) == 'Ben wins the tournament' and wording.cup_title({**cup, 'places': [None] * 3}) == 'A member wins the tournament'
    assert [wording.cup_title({**cup, 'status': s}) for s in ('open', 'running')] == ['Ana started a tournament', "Ana's tournament is under way"]
    assert [wording.cup_title({**cup, 'status': s, 'by': None}) for s in ('open', 'running')] == ['A new tournament', 'The tournament is under way']
    assert wording.cup_places(cup) == 'Second: **Dee**. Third: **Cy**.'
    assert wording.cup_places({**cup, 'came_back': True}) == 'Second: **Dee**. Third: **Cy**. Dee lost the opener and still got to the final.'
    assert wording.cup_places({**cup, 'came_back': True, 'places': ['Ben', None, None]}) == ''          # whoever it was isn't named


# ─── Words ────────────────────────────────────────────────────────────────────

def test_names_and_dates_as_theyre_said():
    import wording
    assert [wording.is_(n) for n in ('Ana', 'James', 'Liz', 'Max', 'Bo 2', 'Zoë')] == ["Ana's", 'James is', 'Liz is', 'Max is', 'Bo 2 is', "Zoë's"]
    assert [wording.dates(*d) for d in (('2027-01-02T10:00', '2027-01-18T10:00'), ('2027-01-30T10:00', '2027-02-06T10:00'),
                                        ('2027-01-02T10:00', '2027-01-02T21:00'), ('2026-12-30T10:00', '2027-01-02T10:00'))] == [
        'January 2 to 18', 'January 30 to February 6', 'January 2', 'December 30 to January 2']
    assert [wording.clock(datetime(2031, 6, 18, *t)) for t in ((19, 0), (19, 15), (14, 30), (12, 0), (0, 0), (10, 0), (0, 30))] == [
        '7', '7:15', '2:30 PM', 'noon', 'midnight', '10 AM', '12:30 AM']
    assert [wording.number(n) for n in (0, 1, 10, 11)] == ['no', 'one', 'ten', '11']
