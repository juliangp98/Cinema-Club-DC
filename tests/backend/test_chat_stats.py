"""What @CinemaBot is told when it's asked what somebody has seen (chat_stats.py): when that's what a message is about, what's true, and who may
hear it. (What the AI is sent with it: tests/bot/test_bot_chat_stats.py.)"""
import re

import pytest

from asked import NO, YES
from helpers import H, client
from news_club import NOON, c, clock, saw, shares  # noqa: F401 — fixtures
from test_second_looks import rated, shares_ratings
from test_tidbits import logged, member, out
from test_years import quiet, told_all

IDS = {'Ana': '71', 'Bo': '72', 'Cy': '73'}


def told(c, text, who='Ana', dm=False):
    """The lines, as one text; '' for nothing at all."""
    r = client().get('/api/internal/chat-context', query_string={'group_id': 1, 'discord_user_id': IDS[who], 'prompt': text, **({'dm': '1'} if dm else {})}, headers=H)
    assert r.status_code == 200, r.get_data(as_text=True)
    return '\n'.join(r.json['seen'])


def asks(text):
    import chat_stats
    return chat_stats.asks(re.sub(r'\bBo\b', chat_stats.SOMEBODY, text))


@pytest.mark.parametrize('text', YES)
def test_it_asks_what_somebody_has_seen(text):
    assert asks(text)


@pytest.mark.parametrize('text', NO)
def test_it_doesnt(text):
    assert not asks(text)


def test_nothing_for_any_other_message(c, clock):
    saw(c, 'Ana', 6, theatre='afi'), told_all(c, 'Ana')
    for text in ('what should I see this weekend', 'have you seen Heat', 'lol nice', 'Bo is so wrong about Heat', ''):
        assert told(c, text) == '' == told(c, text, dm=True)


def test_the_basics(c, clock):
    """The asker's own, who's ahead, and the club's month and year."""
    for i in range(6):
        out(c, f'a{i}', 'Ana', 'Bo', *(['Cy'] if i < 2 else []), day=-1 - 7 * i, label='35mm' if i < 3 else None)
    saw(c, 'Bo', 2, day=-3), told_all(c, 'Ana', 'Bo')
    said = told(c, 'how many films have I seen this year?')
    assert 'Ana: six films this year, 2nd in the club, and three films this month.' in said and 'Ana in 2031: at the movies six weeks in a row; ' in said
    assert 'Seen the most films: Bo this year, 8; Bo this month, 5.' in said
    assert 'The club: 5 different films this month, 3 of them together; 8 different films this year, 6 of them together.' in said
    assert 'by print' not in said and 'Ana this year, by print: 3 on 35mm.' in told(c, 'how many have i seen on 35mm')


def test_the_clubs_own_lines_when_its_the_club_they_ask_about(c, clock):
    for i in range(8):
        out(c, f'a{i}', 'Ana', 'Bo', day=-1 - 7 * i)
    pair = 'Pair of the year: Ana and Bo, 8 films together'
    assert pair not in told(c, 'how was our year', dm=True)             # (the channel hasn't heard, so nor has anyone from the bot)
    told_all(c, 'Ana', 'Bo')
    assert f'The club this year: {pair}' in told(c, 'how was our year') and pair not in told(c, 'how was my year')


def test_a_film_it_names_with_every_rating(c, clock):
    rated(c, 'Ana', 'Heat', -200, 3, year=1995), rated(c, 'Ana', 'Heat', -40, 4.5, year=1995), rated(c, 'Ana', 'The Red Shoes', -9, .5, year=1948), rated(c, 'Ana', 'Heathers', -5, 4, year=1988)
    assert told(c, 'what did i think of heat').startswith('Heat (1995), when Ana saw it: November 30, 2030 (3 stars), May 9 (4½ stars).')
    assert told(c, 'what did I rate Red Shoes?').startswith('The Red Shoes (1948), when Ana saw it: June 9 (½ star).')
    assert 'when Ana saw it' not in told(c, 'what did I think of Ran') and 'Heathers' not in told(c, 'did i like Heat')
    assert 'Ana rated 3 this year, 3.0 on average. The most, 4½ stars: Heat.' in told(c, 'what are my ratings like')


def test_a_title_thats_also_a_word(c, clock):
    for title in ('It', 'Up', 'Wild', 'Her'):
        rated(c, 'Ana', title, -9, 4, year=2017)
    named = lambda text: re.findall(r'^(\w+) \(2017\), when', told(c, text), re.M)
    assert named('what did i think of it') == [] == named('how many have i seen up to now') == named('did i see her there, wild night')
    assert named('what did I think of It?') == ['It'] and named('what did i think of wild') == ['Wild'] and named('did I like Up') == ['Up']


def test_what_they_never_posted_is_for_a_dm(c, clock):
    """Asking in the channel isn't a yes to telling it: not a private film, a rating, or a screening it hasn't heard they were at. It doesn't say
    there's more of that than there is, either: the same words as when there's nothing."""
    empty = told(c, 'what did I think of Heat')
    rated(c, 'Ana', 'Heat', -40, 2, year=1995, posted=False), rated(c, 'Ana', 'Heat', -4, 5, year=1995, posted=False)
    out(c, 'Quiet Night', 'Ana', day=-3)
    said = told(c, 'what did I think of Heat')
    assert 'Heat' not in said and said.splitlines()[-1] == empty.splitlines()[-1] and 'in a DM' in said
    assert 'three films this year' in said                             # (the leaderboard says as much)
    for text in ("what have I seen lately", "what's my average rating", 'did i see Quiet Night'):
        assert not any(x in told(c, text) for x in ('Heat', 'Quiet Night,', 'Quiet Night (', 'on average'))
    mine = told(c, 'what did I think of Heat', dm=True)
    assert 'Heat (1995), when Ana saw it: May 9 (2 stars), June 14 (5 stars).' in mine and 'took Heat from two stars to five' in mine
    assert "Ana's latest: Quiet Night (June 15), Heat (June 14)." in told(c, 'what have I seen lately', dm=True)
    told_all(c, 'Ana')
    assert "Ana's latest: Quiet Night (June 15)." in told(c, 'what have I seen lately')


def test_stars_that_came_after_the_post_stay_out_of_the_channel(c, clock):
    """It was posted without any; the diary has them since."""
    from app import app, db, LetterboxdEntry
    from datetime import timedelta
    logged(c, 'Ana', 'Heat', day=-4, posted=True, year=1995)
    with app.app_context():
        db.session.add(LetterboxdEntry(user_id=c['Ana'], guid='g', watched_on=(NOON - timedelta(days=4)).date(), title='Heat', year=1995, rating=1.5))
        db.session.commit()
    shares_ratings(c, 'Ana')
    assert 'Heat (1995), when Ana saw it: June 14.' in told(c, 'what did I think of Heat')
    assert 'June 14 (1½ stars)' in told(c, 'what did I think of Heat', dm=True)
    assert 'June 14 (1½ stars)' in told(c, 'what did Ana think of Heat', who='Bo', dm=True) and '1½' not in told(c, 'what did Ana think of Heat', who='Bo')      # she shows them on her page


def test_a_film_only_their_export_has(c, clock):
    from app import app, db, LetterboxdPast
    with app.app_context():
        db.session.add_all([LetterboxdPast(user_id=c['Ana'], title='Heat', title_key='heat', year=1995, rating=4), LetterboxdPast(user_id=c['Bo'], title='Heat', title_key='heat', year=1995, rating=1)])
        db.session.commit()
    assert told(c, 'what did i think of heat', dm=True).startswith('Heat (1995): Ana has seen it, they never said when, 4 stars.')
    assert 'Heat' not in told(c, 'what did i think of heat') and 'Heat' not in told(c, 'what did Bo think of Heat', dm=True)


def test_about_somebody_else(c, clock):
    """By the rules of their card; and in a DM what their club can see on the site."""
    for i in range(5):
        out(c, f'b{i}', 'Bo', day=-1 - 7 * i, runtime_minutes=100)
    out(c, 'Long One', 'Bo', day=-2, runtime_minutes=200), logged(c, 'Bo', 'Secret', day=-3), rated(c, 'Bo', 'Heat', -5, 4, year=1995)
    said = told(c, 'what has Bo seen this month')
    assert 'Bo: eight films this year' in said and 'Heat (June 13)' in said and 'Long One' not in said and 'Secret' not in said
    dm = told(c, 'what has <@72> seen this month', dm=True)
    assert 'Long One' in dm and 'Secret' not in dm and '72' not in dm and 'b0' in dm
    assert 'Heat (1995), when Bo saw it: June 13 (4 stars).' in told(c, 'did bo like Heat')
    quiet(c, 'Bo')
    said = told(c, 'what has Bo seen this month', dm=True)
    assert 'Bo: eight films this year' in said and not any(x in said for x in ('Heat', 'Long One', 'weeks'))


def test_somebody_who_cant_be_named_reads_as_nobody(c, clock):
    """Said Never, or isn't in the server: the same as a name nobody has."""
    saw(c, 'Cy', 9, theatre='afi'), saw(c, 'Vi', 7), told_all(c, 'Cy'), rated(c, 'Cy', 'Heat', -5, 4, year=1995)
    shares(c, 'Cy', 'milestones', 'never')
    for dm in (False, True):
        assert told(c, 'how many has Cy seen', dm=dm) == told(c, 'how many has Vi seen', dm=dm) == told(c, 'how many has Zed seen', dm=dm) == told(c, 'how many has <@73> seen', dm=dm) == ''
        said = told(c, 'has Cy seen more than me? who has seen the most', dm=dm)
        assert said and 'Cy' not in said and 'Seen the most' not in said and 'Heat' not in said          # …and whoever's second isn't called first


def test_their_own_never_holds_in_the_channel_when_they_ask(c, clock):
    saw(c, 'Ana', 6, theatre='afi'), told_all(c, 'Ana'), rated(c, 'Ana', 'Heat', -5, 4, year=1995)
    shares(c, 'Ana', 'milestones', 'never')
    said = told(c, 'what did I think of Heat')
    assert 'Ana' not in said and 'Heat' not in said and 'in a DM' in said
    assert 'June 13 (4 stars)' in told(c, 'what did I think of Heat', dm=True)
    shares(c, 'Ana', 'milestones', 'always'), quiet(c, 'Ana')
    said = told(c, 'what did I think of Heat')
    assert 'Ana: seven films this year' in said and 'Heat' not in said and 'Ana in 2031' not in said
    assert 'June 13 (4 stars)' in told(c, 'what did I think of Heat', dm=True)


def test_a_name_thats_a_word_and_a_name_two_have(c, clock):
    member(c, 'Will', discord_user_id='75'), member(c, 'Sam Lee', discord_user_id='76'), member(c, 'Sam Poe', discord_user_id='77')
    from helpers import all_linked_present
    all_linked_present()
    for n in ('Will', 'Sam Lee', 'Sam Poe'):
        saw(c, n, 3)
    assert 'Will: three films' in told(c, 'how many has Will seen') and told(c, 'how many movies will there be') == ''
    assert 'Will: ' not in told(c, 'will I like how many i have seen')
    assert 'Sam Lee: three films' in told(c, 'how many has sam lee seen') and told(c, 'how many has sam seen') == ''


def test_it_stays_short_and_has_nothing_personal(c, clock):
    """150 words at the very most, whoever's asked about and whatever's named."""
    for n in ('Ana', 'Bo', 'Cy'):
        for i in range(12):
            out(c, f'The Assassination of Jesse James by the Coward {n} {i}', n, day=-1 - 7 * i, hour=22, label='35mm', runtime_minutes=200)
        for day, stars in ((-90, 1), (-60, 2), (-30, 5)):
            rated(c, n, 'The Unbearable Lightness of Being', day, stars, year=1988)
    told_all(c, 'Ana', 'Bo', 'Cy')
    text = 'what did me, Bo and Cy think of The Unbearable Lightness of Being, what have we seen on 35mm lately, and who has seen the most?'
    for dm in (False, True):
        said = told(c, text, dm=dm)
        assert 60 < len(said.split()) <= 150 and 'The Unbearable Lightness of Being (1988), when Bo saw it' in said, said
        assert not any(x in said for x in ('@', 'news.test', '71', '72', '73', 'None')) and said.splitlines()[-1].endswith(('in a DM.', 'said to them.'))


def test_in_january_its_last_years(c, clock):
    for i in range(6):
        out(c, f'a{i}', 'Ana', day=150 + 7 * i)
    told_all(c, 'Ana'), clock(day=200)
    said = told(c, 'how was my year')
    assert 'Ana: no films this year yet.' in said and 'Ana in 2031: ' in said and 'at the movies six weeks in a row' in said and 'Seen the most' not in said


def test_an_empty_club_and_somebody_new(c, clock):
    said = told(c, "who's seen the most movies")
    assert 'Ana: no films this year yet.' in said and 'Seen the most' not in said and 'The club: no different films this month; no different films this year.' in said


def test_a_place_doesnt_give_away_who_is_ahead(c, clock):
    """Cy has seen the most and would rather not be named. "Second in the club" would say that somebody is."""
    saw(c, 'Ana', 6, theatre='afi'), saw(c, 'Bo', 4), saw(c, 'Cy', 8), told_all(c, 'Ana', 'Bo', 'Cy')
    assert 'Ana: six films this year, 2nd in the club, and' in told(c, 'how many films have I seen this year?')
    shares(c, 'Cy', 'milestones', 'never')
    for dm in (False, True):
        said = told(c, 'how many films have I seen this year?', dm=dm)
        assert 'Ana: six films this year, and' in said and 'in the club' not in said and 'the most films' not in said
