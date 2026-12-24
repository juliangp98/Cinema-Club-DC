"""The month's card, and the year's (recaps.py): what's on it, who's named, when it goes up."""
import json
from io import BytesIO

import pytest

from helpers import H, client
from news_club import NOON, c, change, clock, saw, says, shares, show  # noqa: F401 — fixtures
from test_club_news import due, up


def recap(c, period='2031-06', who='Ana'):
    r = client(c[who]).get('/api/groups/1/recap', query_string={'period': period})
    assert r.status_code == 200, r.json
    return r.json


def went(c, sid, *names):
    from app import app, db, Attendance
    with app.app_context():
        for n in names:
            db.session.add(Attendance(user_id=c[n], showtime_id=sid, status='went', source='site'))
        db.session.commit()


def film(sid, **fields):
    from app import app, db, Showtime
    with app.app_context():
        for k, v in fields.items():
            setattr(db.session.get(Showtime, sid).movie, k, v)
        db.session.commit()


def test_a_month(c, clock):
    clock(day=8)
    shoes, seven = show('The Red Shoes', day=-3), show('Seven Samurai', day=-5, theatre='suns')
    film(shoes, release_year='1948', runtime_minutes=134), film(seven, release_year='1954', runtime_minutes=207)
    went(c, shoes, 'Ana', 'Bo'), went(c, seven, 'Bo')
    went(c, show('The Red Shoes', day=2), 'Cy')                    # the same film another night: still one film
    saw(c, 'Bo', 1), saw(c, 'Bo', 3, theatre='afi', day=-6), saw(c, 'Ana', 9, day=-40)
    r = recap(c)
    assert (r['title'], r['year'], r['films'], r['together']) == ('June', 2031, 6, 1)
    assert [(p['user']['name'], p['films']) for p in r['people']] == [('Bo', 6), ('Ana', 1), ('Cy', 1)]
    assert r['lines'] == [['Most films', 'Bo, 6'], ['Keys taken', 'AFI Silver by Bo'], ['Oldest', 'The Red Shoes, 1948'], ['Longest', 'Seven Samurai, 3h 27m']]
    assert {t['slug']: t['visits'] for t in r['map']['theatres']} == {'afi': 6, 'suns': 1}


def test_a_year(c, clock):
    saw(c, 'Bo', 3, theatre='afi', day=-100), saw(c, 'Cy', 3, theatre='suns', day=-90), saw(c, 'Cy', 3, theatre='avalon', day=-30), saw(c, 'Ana', 2, day=-300)
    r = recap(c, '2031')
    assert (r['title'], r['films'], r['together']) == ('2031', 9, 0)
    assert r['lines'][:2] == [['Most films', 'Cy, 6'], ['Most keys', 'Cy, 2']]
    assert recap(c, '2030')['films'] == 2


def test_a_key_kept_is_not_a_key_taken(c, clock):
    saw(c, 'Bo', 3, theatre='afi', day=-40), saw(c, 'Bo', 2, theatre='afi', day=-2), saw(c, 'Cy', 4, theatre='afi', day=-1)
    assert 'Keys taken' not in dict(recap(c)['lines'])
    saw(c, 'Cy', 2, theatre='afi', day=-1, title='more')
    assert dict(recap(c)['lines'])['Keys taken'] == 'AFI Silver by Cy'


def test_a_tied_key_is_whoever_got_there_first(c, clock):
    """Bo drew level with Cy, then they went together: it's still Cy's, as the map has it."""
    saw(c, 'Cy', 3, theatre='afi', day=-12), saw(c, 'Bo', 3, theatre='afi', day=-8)
    went(c, show('Together', day=-5), 'Bo', 'Cy')
    assert dict(recap(c)['lines'])['Keys taken'] == 'AFI Silver by Cy'
    assert recap(c, '2031')['map']['people'].keys() == {str(c['Cy'])}


def test_a_month_still_going_settles_a_tie_as_the_map_does(c, clock):
    """Bo had it when the bot last counted. Cy's visits, read in later, were earlier."""
    import club_news
    from app import app, db, Group
    saw(c, 'Bo', 3, theatre='afi', day=-3)
    with app.app_context():
        club_news.settle(db.session.get(Group, 1))
        db.session.commit()
    saw(c, 'Cy', 3, theatre='afi', day=-4)
    assert dict(recap(c)['lines'])['Keys taken'] == 'AFI Silver by Bo'


def test_a_finished_months_tie_is_as_it_was_when_the_month_closed(c, clock):
    """Cy's visits were read in after Bo had the key: the map kept it Bo's, so July and New Year's cards do too."""
    import club_news
    from datetime import datetime
    from app import app, db, Group, Theatre
    from test_club_news import tick
    afi = lambda: Theatre.query.filter_by(slug='afi').one().id
    saw(c, 'Bo', 3, theatre='afi', day=-3)
    tick()
    saw(c, 'Cy', 3, theatre='afi', day=-4)
    clock(day=12, hour=22)                                             # June 30
    tick()
    held = lambda period: {t['slug']: t['key'] for t in recap(c, period)['map']['theatres']}
    assert held('2031-06') == held('2031') == {'afi': c['Bo']}
    clock(day=FIRST, hour=9)
    [post] = due('recap')
    assert ['Keys taken', 'AFI Silver by Bo'] in post['cards'][0]['lines']
    saw(c, 'Cy', theatre='afi', day=14)                                # July 2: now it's Cy's
    clock(day=20)
    tick()
    assert held('2031-06') == {'afi': c['Bo']} and held('2031') == held('2031-07') == {'afi': c['Cy']}
    assert dict(recap(c, '2031-07')['lines'])['Keys taken'] == 'AFI Silver by Cy'
    clock(day=200)                                                     # next January: the year's card, and last year's map
    tick()
    assert held('2031') == {'afi': c['Cy']} and dict(recap(c, '2031')['lines'])['Most keys'] == 'Cy, 1'
    with app.app_context():
        g = db.session.get(Group, 1)
        assert club_news.held_at(g, datetime(2032, 1, 1)) == {str(afi()): c['Cy']} and club_news.held(g, 2032) == {}


def test_the_card_the_map_and_the_milestone_name_the_same_person(c, clock):
    """Level at New Year: whoever the milestone named has it on December's card, the year's, and last year's map."""
    import theatre_map
    from app import app, db, Group
    from test_club_news import news
    clock(day=196, hour=12)                                            # December 31
    assert news() == []
    saw(c, 'Bo', 3, theatre='afi', day=195)
    assert news() == [('AFI Silver', ('Bo', 3))]
    saw(c, 'Cy', 3, theatre='afi', day=190)                            # …read in later, and seen before
    assert news() == []
    clock(day=197, hour=9)
    [post] = due('recap')
    assert [dict(card['lines']).get('Keys taken') or dict(card['lines'])['Most keys'] for card in post['cards']] == ['AFI Silver by Bo', 'Bo, 1']
    with app.app_context():
        [t] = [t for t in theatre_map.of_club(db.session.get(Group, 1), year=2031)['theatres'] if t['slug'] == 'afi']
        assert t['key'] == c['Bo'] and [n for _, n in t['going']] == [3, 3]


def test_a_year_that_starts_later_says_so(c, clock):
    from PIL import Image
    import map_pictures
    clock(day=200)
    saw(c, 'Bo', 3, day=100), saw(c, 'Cy', 1, day=150)
    r = recap(c, '2031')
    assert (r['films'], r['since']) == (4, 'September') and recap(c, '2031-09')['since'] is None
    assert map_pictures.card(r).size == (1080, 1350) and isinstance(map_pictures.card({**r, 'together': 118, 'films': 1240}), Image.Image)
    saw(c, 'Ana', day=-150)                                            # January 19
    assert recap(c, '2031')['since'] is None


def test_the_longest_may_be_one_we_do_not_list(c, clock):
    """Its length comes from the diary it was in, if the club has heard of it. A 120 is only as good as its TMDB id."""
    from datetime import date
    from app import app, db, LetterboxdEntry, Stub
    with app.app_context():
        for title, minutes, tmdb_id, known in (('Satantango', 439, 5, True), ('Private Epic', 500, 6, False), ('Marathon', 120, None, True)):
            day = date(2031, 6, 10)
            db.session.add(Stub(user_id=c['Bo'], title=title, title_key=title.lower().replace(' ', ''), year=1994, seen_on=day, place='home', source='post', tap_club_id=1 if known else None))
            db.session.add(LetterboxdEntry(user_id=c['Bo'], guid=title, watched_on=day, title=title, year=1994, tmdb_id=tmdb_id, runtime=minutes))
        db.session.commit()
    assert dict(recap(c)['lines'])['Longest'] == 'Satantango, 7h 19m'
    with app.app_context():
        Stub.query.filter_by(title='Satantango').delete()
        db.session.commit()
    assert 'Longest' not in dict(recap(c)['lines'])


def test_a_length_nobody_gave_is_no_longest(c, clock):
    """The scrapers put 120 minutes when a venue doesn't say. Only TMDB makes a 120 real."""
    from app import app, db, Showtime
    marathon = show('Tales From the Crypt Marathon', day=-2)
    film(marathon, runtime_minutes=120, tmdb_id=None)
    went(c, marathon, 'Ana')
    assert 'Longest' not in dict(recap(c)['lines'])
    with app.app_context():
        assert db.session.get(Showtime, marathon).movie.to_dict()['runtime_minutes'] is None
    film(marathon, tmdb_id=77)
    assert dict(recap(c)['lines'])['Longest'] == 'Tales From the Crypt Marathon, 2h 00m'


def test_its_map_shows_who_holds_the_keys(c):
    """As big as the month's visits, in the color of whoever holds the keys, as on the site."""
    saw(c, 'Bo', 4, theatre='afi', day=-40), saw(c, 'Cy', 2, theatre='afi', day=-1), saw(c, 'Cy', theatre='suns', day=-1)
    m = recap(c)['map']
    assert {t['slug']: (t['visits'], t['key']) for t in m['theatres']} == {'afi': (2, c['Bo']), 'suns': (1, None)}
    assert [u['name'] for u in m['people'].values()] == ['Bo']         # nothing in June, but still named
    assert recap(c, '2031-05')['map']['people'].keys() == {str(c['Bo'])}


def test_ties(c):
    saw(c, 'Bo', 3), saw(c, 'Cy', 3)
    assert recap(c)['lines'][0] == ['Most films', 'Bo and Cy, 3']
    saw(c, 'Ana', 3), saw(c, 'Vi', 3)
    assert 'Most films' not in dict(recap(c)['lines'])


def test_the_low_point_is_what_went_wrong(c):
    from app import app, db, Group, ScreeningNote
    sid = show('Gilda', day=-1)
    went(c, sid, 'Ana', 'Bo')
    with app.app_context():
        db.session.add_all([ScreeningNote(user_id=c['Ana'], showtime_id=sid, tag=t) for t in ('sound_trouble', 'packed')]
                           + [ScreeningNote(user_id=c['Bo'], showtime_id=sid, tag=t) for t in ('sound_trouble', 'worn')])
        db.session.commit()
    assert 'Low point' not in dict(recap(c)['lines'])                 # the club hasn't notes on
    with app.app_context():
        db.session.get(Group, 1).notes_enabled = True
        db.session.commit()
    assert dict(recap(c)['lines'])['Low point'] == 'Sound trouble, Gilda'


def test_an_empty_month_and_one_that_makes_no_sense(c):
    r = recap(c, '2031-02')
    assert (r['films'], r['lines'], r['people']) == (0, [], [])
    for bad in ('june', '2031-13', '0000', '20311', '2032', '2031-07'):
        assert client(c['Ana']).get('/api/groups/1/recap', query_string={'period': bad}).status_code == 400, bad
        assert client(c['Ana']).get('/api/groups/1/recap.png', query_string={'period': bad}).status_code == 400
    assert client(c['Ana']).get('/api/groups/1/recap').json['period'] == '2031-06'


def test_the_card_is_a_picture(c, monkeypatch):
    from PIL import Image
    import map_pictures
    saw(c, 'Bo', 3, theatre='afi'), saw(c, 'Cy', 2, theatre='suns')
    drawn, card = [], map_pictures.card
    monkeypatch.setattr(map_pictures, 'card', lambda r: drawn.append(1) or card(r))
    for _ in range(2):
        r = client(c['Ana']).get('/api/groups/1/recap.png?period=2031-06')
        assert r.status_code == 200 and r.mimetype == 'image/png' and 'private' in r.headers['Cache-Control']
        assert Image.open(BytesIO(r.data)).size == (1080, 1350)
    assert len(drawn) == 1                                             # kept until something on it changes
    saw(c, 'Bo', theatre='afi')
    client(c['Ana']).get('/api/groups/1/recap.png?period=2031-06')
    assert len(drawn) == 2
    assert client(c['Ana']).get('/api/groups/1/recap.png?period=2031-01').status_code == 200      # nothing on it, but it draws


def test_the_cards_lettering_is_the_sites():
    """The fonts come with the backend, licences beside them: without them it's Pillow's plain one."""
    from pathlib import Path
    import map_pictures
    folder = Path(map_pictures.__file__).parent / 'fonts'
    assert map_pictures._font('deco', 80).getname() == ('Limelight', 'Regular')
    assert map_pictures._font('body', 40).getname()[0] == 'DM Sans'
    assert {p.name for p in folder.glob('*-OFL.txt')} == {'Limelight-OFL.txt', 'DMSans-OFL.txt'}


@pytest.mark.parametrize('name', ['Zoë 🎬 van der Something-Very-Long the Third', '🎬', 'Ł', '王家衛'])
def test_any_name_can_be_drawn(c, name):
    from app import app, db, Group, User
    with app.app_context():
        db.session.get(User, c['Bo']).name = db.session.get(Group, 1).name = name
        db.session.commit()
    saw(c, 'Bo', 3, theatre='afi')
    assert client(c['Ana']).get('/api/groups/1/recap.png?period=2031-06').status_code == 200
    for asks in ({}, {'key': 'afi'}):
        r = client().get('/api/internal/pictures/map', query_string={'public': 1, 'group_id': 1, **asks}, headers=H)
        assert r.status_code == 200 and r.data[:4] == b'\x89PNG'


# ─── In Discord ───────────────────────────────────────────────────────────────

FIRST = 13                                   # days from the tests' June 18 to July 1


def test_it_goes_up_on_the_first(c, clock):
    saw(c, 'Bo', 3, theatre='afi')
    clock(day=FIRST - 1, hour=23)
    assert due('recap') == []
    clock(day=FIRST, hour=1)
    assert due('recap') == []
    clock(day=FIRST, hour=8, minute=59)
    assert due('recap') == []
    clock(day=FIRST, hour=9, minute=0)
    [post] = due('recap')
    [card] = post['cards']
    assert (card['period'], card['title'], card['films']) == ('2031-06', 'June', 3)
    up(post)
    assert due('recap') == []
    clock(day=FIRST + 1)
    assert due('recap') == []


def test_it_does_not_go_up_late_or_with_nothing_on_it(c, clock):
    from app import app, GamePost
    saw(c, 'Bo', 2)
    clock(day=FIRST)
    assert due('recap') == []
    saw(c, 'Bo', 1)
    clock(day=FIRST + 1, hour=5)
    assert due('recap') == []
    clock(day=FIRST + 1)
    assert len(due('recap')) == 1                                      # (the bot was away)
    clock(day=FIRST + 3, hour=1)
    assert len(due('recap')) == 1
    clock(day=FIRST + 3)
    assert due('recap') == []
    with app.app_context():
        assert GamePost.query.filter_by(kind='recap').one().status == 'expired'


def test_january_has_the_year_with_it_and_waits_for_old_messages(c, clock):
    from app import app, db, BotSetting
    saw(c, 'Bo', 3, day=170), saw(c, 'Cy', 4, day=20)
    with app.app_context():
        db.session.add(BotSetting(key='stubs_older_typed:1:77', value='123'))
        db.session.commit()
    clock(day=197)                                                     # January 1
    assert due('recap') == []
    with app.app_context():
        BotSetting.query.filter_by(key='stubs_older_typed:1:77').one().value = '0'
        db.session.commit()
    clock(day=199)
    [post] = due('recap')
    assert [(x['title'], x['films']) for x in post['cards']] == [('December', 3), ('2031', 7)]


def test_january_does_not_wait_for_ever(c, clock):
    from app import app, db, BotSetting
    saw(c, 'Cy', 4, day=20)                                            # a December with nothing in it
    with app.app_context():
        db.session.add(BotSetting(key='stubs_older_typed:1:77', value='123'))
        db.session.commit()
    clock(day=202)
    assert due('recap') == []
    clock(day=203)
    [post] = due('recap')
    assert [x['title'] for x in post['cards']] == ['2031']


def test_nobody_is_named_who_would_rather_not_be(c, clock):
    """Said Never to milestones, or isn't in the server: they count, without a name."""
    saw(c, 'Bo', 4, theatre='afi'), saw(c, 'Cy', 3, theatre='suns'), saw(c, 'Vi', 3, theatre='avalon')
    shares(c, 'Bo', 'milestones', 'never')
    clock(day=FIRST)
    [post] = due('recap')
    [card] = post['cards']
    assert card['films'] == 10 and card['lines'] == [['Keys taken', 'Suns by Cy']]
    keys = client().get('/api/internal/keys', query_string={'public': 1, 'group_id': 1}, headers=H).json
    assert keys == {'held': [{'name': 'Cy', 'theatres': ['Suns']}], 'takes': 3, 'closest': None}


def test_the_race_for_a_key(c):
    """Somebody a visit from one, or level with who holds it. Not with anyone who said Never."""
    closest = lambda: client().get('/api/internal/keys', query_string={'public': 1, 'group_id': 1}, headers=H).json['closest']
    saw(c, 'Bo', 4, theatre='afi'), saw(c, 'Cy', 2, theatre='afi')
    assert closest() is None                                           # two behind
    saw(c, 'Cy', theatre='afi', day=-2)
    assert closest() == {'name': 'Cy', 'holder': 'Bo', 'theatre': 'AFI Silver', 'behind': 1}
    saw(c, 'Cy', theatre='afi', day=-3)
    assert closest()['behind'] == 0
    shares(c, 'Cy', 'milestones', 'never')
    assert closest() is None


def test_the_keys_in_discord_are_this_years(c, clock):
    """The site shows last year's until someone's been out, and says so; the bot's words and pictures can't."""
    saw(c, 'Bo', 3, theatre='afi')
    ask = lambda what, **q: client().get(f'/api/internal/{what}', query_string={'public': 1, 'group_id': 1, **q}, headers=H)
    clock(day=197, hour=1)                                             # New Year's Eve, still
    assert ask('keys').json['held'] == [{'name': 'Bo', 'theatres': ['AFI Silver']}] and ask('pictures/map', key='afi').status_code == 200
    clock(day=197, hour=12)
    assert ask('keys').json['held'] == [] and ask('pictures/map', key='afi').status_code == 404 and ask('pictures/map').status_code == 200


def test_the_clubs_choice(c, clock):
    from app import app, db, Group
    path = f"/api/groups/{c['slug']}"
    assert client(c['Bo']).put(path, json={'recap_post': False}).status_code == 403
    assert client(c['Ana']).put(path, json={'recap_post': False}).json['recap_post'] is False
    saw(c, 'Bo', 3)
    clock(day=FIRST)
    assert due('recap') == []
    client(c['Ana']).put(path, json={'recap_post': True})
    assert len(due('recap')) == 1
    with app.app_context():
        g = db.session.get(Group, 1)
        g.tonight_post = g.milestones_post = g.trivia_enabled = g.bingo_enabled = False
        db.session.commit()
    assert len(due('recap')) == 1


def test_switched_on_after_the_first_it_starts_with_the_next(c, clock):
    from app import app, GamePost
    path, day = f"/api/groups/{c['slug']}", FIRST + 1                  # July 2
    client(c['Ana']).put(path, json={'recap_post': False})
    saw(c, 'Bo', 3), clock(day=day)
    client(c['Ana']).put(path, json={'recap_post': True})
    assert due('recap') == []
    client(c['Ana']).put(path, json={'recap_post': True})              # saved again: nothing new about it
    with app.app_context():
        assert [(p.ref, p.status) for p in GamePost.query.filter_by(kind='recap')] == [('2031-06', 'expired')]
    saw(c, 'Bo', 3, day=day), clock(day=44)                            # August 1
    [post] = due('recap')
    assert [x['title'] for x in post['cards']] == ['July']


def test_a_ticket_posted_before_the_film_counts_once(c, clock):
    """Photographed on December 30 for January 5: it's on December's card, and the year's."""
    from datetime import date, datetime
    from app import app, db, Stub
    with app.app_context():
        db.session.add(Stub(user_id=c['Bo'], title='Soon', title_key='soon', seen_on=date(2032, 1, 5), created_at=datetime(2031, 12, 30, 20), place='theatre', source='photo'))
        db.session.commit()
    clock(day=230)                                                     # February
    assert [recap(c, p)['films'] for p in ('2031-12', '2031', '2032-01', '2032')] == [1, 1, 0, 0]


def test_pictures_are_the_bots_only(c):
    saw(c, 'Bo', 3, theatre='afi')
    ask = lambda what, headers=H, **q: client().get(f'/api/internal/pictures/{what}', query_string={'public': 1, 'group_id': 1, **q}, headers=headers).status_code
    assert ask('map') == ask('map', key='afi') == ask('card', period='2031-06') == 200
    assert ask('map', headers={}) in (401, 403) and client().get('/api/internal/keys?group_id=1').status_code in (401, 403)
    saw(c, 'Cy', theatre='suns')
    assert ask('map', key='suns') == 404                               # nobody has that one's
    assert ask('map', key='nowhere') == ask('map', key='smi-udvar') == ask('card', period='x') == ask('card') == ask('poster') == ask('map', group_id=999) == 404
