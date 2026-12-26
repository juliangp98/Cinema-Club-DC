"""Somebody's new stats, in the club's channel by themselves (stat_news.py): what's news and what never is, who may be named,
and how seldom. (What each one says is test_tidbits.py's; the reply when their stars for a film move is at the end.)"""
import json
from datetime import datetime, timedelta

import pytest

from helpers import H, client
from letterboxd_club import HALF, STAR, TODAY, ago, channel, club, filmlinkd, message_id  # noqa: F401 — fixtures
from news_club import NOON, c, clock, heard, saw, seen, shares  # noqa: F401 — fixtures
from test_club_news import due, handed, tick, up
from test_second_looks import rated
from test_stat_shares import post, quiet
from test_tidbits import logged, member, out
from test_years import at_tmdb


def waiting(check=True):
    """The stats the bot is handed now (after a check). Whoever takes a theatre's key along the way is somebody else's test."""
    return [p for p in (due('news') if check else handed('news', own=1)) if p['what'] == 'stat']


def goes_up():
    """What the channel reads, and they're up."""
    posts = waiting()
    for p in posts:
        up(p)
    return [p['text'] for p in posts]


def kept(what='stats'):
    from app import app, db, BotSetting
    with app.app_context():
        return json.loads(db.session.get(BotSetting, 'news:1').value).get(what)


def long(c, who, minutes, day=-1):
    """A film that long, that the channel's heard about."""
    return seen(c, f'{who} {minutes}', who, day=day, runtime_minutes=minutes)


def sit(who, minutes):
    return f"{who}'s longest sit this year: {who} {minutes}, {minutes // 60}h {minutes % 60:02d}m."


@pytest.fixture
def begun(c, clock):
    """Everybody has seen a film of 110 minutes a while ago, and the bot has looked."""
    for n in ('Ana', 'Bo', 'Cy'):
        long(c, n, 110, day=-20)
    assert waiting() == []
    return c


# ─── What's news ──────────────────────────────────────────────────────────────

def test_a_record_is_news_when_its_beaten(begun):
    c = begun
    long(c, 'Bo', 160)
    [p] = waiting()
    assert (p['text'], p['number'], p['unit'], p['film']['title'], p['picture']['icon']) == (sit('Bo', 160), '160', 'minutes', 'Bo 160', 'clock')
    assert 'by' not in p
    up(p)
    assert waiting() == []


def test_a_first_film_beats_nothing(c, clock):
    assert waiting() == []
    long(c, 'Bo', 200)
    assert waiting() == []


def test_weeks_in_a_row_every_four(c, clock):
    """At four, and at eight; not at five, six and seven."""
    for week in range(1, 4):
        seen(c, f'week {week}', 'Bo', day=-1 - 7 * week)
    assert goes_up() == []
    for week, says in enumerate(('four', None, None, None, 'eight')):
        clock(day=7 * week)
        seen(c, f'now {week}', 'Bo', day=7 * week - 1)
        assert goes_up() == ([f'Bo has been to the movies {says} weeks in a row.'] if says else [])


def test_every_one_of_them_goes_up_when_it_begins_to_stand(c, clock):
    """All but the one about stars that changed: the reply says that. And the film they're alone on: that's theirs to bring up. Each a sentence
    that starts with their name."""
    import places
    import stat_news
    import tidbits
    assert set(tidbits.STEPS) == set(tidbits.THEIRS) - {'changed', 'apart'}
    ready = {
        'genre': lambda: [seen(c, f'g{i}', 'Bo', day=-30 - i, genres='comedy' if i < 3 else 'western' if i < 5 else 'horror') for i in range(8)]
        + [out(c, f'h{i}', 'Cy', day=-30 - i, genres='drama,war') for i in range(8)],
        'age': lambda: [seen(c, f'old{i}', 'Bo', day=-30 - i, year='1971') for i in range(9)],
        'time_of_day': lambda: [seen(c, f'late{i}', 'Bo', day=-30 - i, hour=22) for i in range(7)],
        'on_film': lambda: [seen(c, f'print{i}', 'Bo', day=-30 - i, label='35mm') for i in range(2)],
        'again': lambda: [seen(c, 'Heat', 'Bo', day=-30)],
        'second_time': lambda: [rated(c, 'Bo', t, day, n) for t in ('A', 'B', 'C') for day, n in ((-40, 3), (-9, 4)) if (t, day) != ('C', -9)],
        'holds_up': lambda: [rated(c, 'Bo', 'Ran', day, 5) for day in (-40, -20)],
        'next_to_club': lambda: [rated(c, n, f'f{i}', -30 - i, s) for i in range(5) for n, s in (('Bo', 2), ('Ana', 3), ('Cy', 3)) if (n, i) != ('Bo', 0)],
        'next_to_all': lambda: at_tmdb(c, 0) or [rated(c, 'Bo', f'a{i}', -30 - i, 3, tmdb=i) for i in range(1, 10)]}
    then = {
        'genre': (lambda: seen(c, 'g9', 'Bo', genres='comedy'), 'Bo goes to more comedies than anyone: 4 this year.'),
        'age': (lambda: seen(c, 'old9', 'Bo', year='1961'), "Bo's films this year are 61 years old on average."),
        'time_of_day': (lambda: seen(c, 'late9', 'Bo', hour=22), 'Bo likes the late show: eight screenings this year started at 9:30 PM or later.'),
        'on_film': (lambda: seen(c, 'print9', 'Bo', label='70mm'), 'Bo has seen three films on 35mm or 70mm this year.'),
        'again': (lambda: seen(c, 'Heat', 'Bo'), 'Bo saw Heat on May 19, then again on June 17.'),
        'second_time': (lambda: rated(c, 'Bo', 'C', -1, 4), 'Bo likes a film more on a rewatch, by a star on average.'),
        'holds_up': (lambda: rated(c, 'Bo', 'Ran', -1, 5), 'Bo has seen Ran three times and given it five stars every time.'),
        'next_to_club': (lambda: rated(c, 'Bo', 'f0', -1, 2), 'Bo rates films lower than the rest of the club this year, by a star on average.'),
        'next_to_all': (lambda: rated(c, 'Bo', 'a0', -1, 3, tmdb=10), 'Bo rates films lower than audiences this year, by a star on average.')}
    from app import app, db, Attendance, BotSetting, DiscordPost, GamePost, Group, LetterboxdEntry, SharedRsvp, Showtime, Stub, StubPost
    for which in ready:
        ready[which]()
        assert goes_up() == [], which
        see, says = then[which]
        see()
        tick()
        with app.app_context():
            g = db.session.get(Group, 1)
            told = {d['key']: stat_news.told(g, d, places.club_now(g))['text'] for d in kept('due')}
        assert told[which] == says and all(text.startswith(('Bo ', "Bo's ")) and text.endswith('.') for text in told.values()), told
        [text] = goes_up()
        assert text in told.values()
        with app.app_context():                                                            # (the next starts from nothing)
            for model in (SharedRsvp, DiscordPost, StubPost, Stub, LetterboxdEntry, Attendance, GamePost, Showtime):
                model.query.delete()
            BotSetting.query.filter_by(key='news:1').delete()
            db.session.commit()


def test_steps():
    from tidbits import step
    assert [step('weeks', n) for n in (3, 4, 7, 8, 11, 12, 52, 55)] == [0, 4, 4, 8, 8, 12, 52, 52]
    assert [step('on_film', n) for n in (2, 3, 4, 5, 9, 10, 19, 20, 34)] == [0, 3, 3, 5, 5, 10, 10, 20, 30]
    assert [step('again', n) for n in (1, 2, 3, 5, 9, 10)] == [0, 2, 3, 5, 5, 10]
    assert (step('longest_sit', 201), step('genre', 1.7), step('age', 40)) == (201, 1, 1)


def test_the_channel_hears_of_it_later(begun):
    """The diary had it first, or somebody was only down as going. It's news once the channel knows."""
    c = begun
    sid = out(c, 'Bo 160', 'Bo', runtime_minutes=160)
    assert waiting() == []
    heard(c, 'Bo', sid)
    assert goes_up() == [sit('Bo', 160)]


def test_they_say_where_it_was_after_the_post(c, clock):
    """Filmlinkd's post counted a film, and the week isn't one at the movies until they tap that it was at a theatre."""
    from app import app, db, Stub
    for week in range(1, 4):
        seen(c, f'week {week}', 'Bo', day=-1 - 7 * week)
    assert goes_up() == []
    logged(c, 'Bo', 'This one', posted=True, place=None)
    assert goes_up() == []
    with app.app_context():
        Stub.query.filter_by(title='This one').one().place = 'theatre'
        db.session.commit()
    assert goes_up() == ['Bo has been to the movies four weeks in a row.']


# ─── What never is ────────────────────────────────────────────────────────────

def test_what_stands_already_is_only_written_down(c, clock):
    """The first look, with a film from last night in it, says nothing; nor does a stat that was there before the update and comes and goes."""
    for i in range(8):
        seen(c, f'c{i}', 'Bo', day=-1 - i, genres='comedy', runtime_minutes=170 + i)
        out(c, f'd{i}', 'Cy', day=-1 - i, genres='western' if i else 'comedy')
    assert waiting() == [] == waiting()
    assert set(kept()[str(c['Bo'])]) == {'genre', 'longest_sit'} and kept('due') == []
    for i in range(8):
        out(c, f'more{i}', 'Cy', day=-3, genres='comedy')
    assert waiting() == []                                       # Cy sees more of them now…
    for i in range(3):
        seen(c, f'again{i}', 'Bo', genres='comedy')
        assert waiting() == []                                   # …and then Bo again: that was so to begin with


def test_a_club_that_was_counting_before_this(begun):
    """The first start after the update: what's kept has everyone's films in it, and no stats."""
    c = begun
    from app import app, db, BotSetting
    with app.app_context():
        row = db.session.get(BotSetting, 'news:1')
        row.value = json.dumps({k: v for k, v in json.loads(row.value).items() if k not in ('heard', 'stats', 'due', 'behind')})
        db.session.commit()
    long(c, 'Bo', 160)
    assert waiting() == [] and kept()[str(c['Bo'])] == {'longest_sit': 160}
    long(c, 'Bo', 170)
    assert goes_up() == [sit('Bo', 170)]


def test_off_and_on_again(begun):
    c = begun
    path = f"/api/groups/{c['slug']}"
    long(c, 'Bo', 160)
    tick()
    assert client(c['Ana']).put(path, json={'stats_post': False}).json['stats_post'] is False
    assert waiting(check=False) == [] and kept() is None                                  # what was on its way doesn't go, and nobody counts
    long(c, 'Bo', 180)
    assert waiting() == [] and kept('films')                                             # (milestones do)
    assert client(c['Ana']).put(path, json={'stats_post': True}).json['stats_post'] is True
    assert waiting() == []
    long(c, 'Bo', 200)
    assert goes_up() == [sit('Bo', 200)]


def test_each_switch_minds_its_own(begun):
    """Milestones off, stats on: no milestones, no loss of count, and the other way around."""
    c = begun
    path = f"/api/groups/{c['slug']}"
    saw(c, 'Bo', 8, day=-3), saw(c, 'Cy', 8, day=-3)
    assert waiting() == []
    client(c['Ana']).put(path, json={'milestones_post': False})
    long(c, 'Bo', 160)                                                                     # his tenth, too
    assert [p['what'] for p in due('news')] == ['stat']
    client(c['Ana']).put(path, json={'milestones_post': True, 'stats_post': False})
    assert waiting() == []
    long(c, 'Cy', 160)
    assert [(p['what'], p['name']) for p in due('news')] == [('films', 'Cy')]
    client(c['Ana']).put(path, json={'milestones_post': False})
    from app import app, db, BotSetting
    with app.app_context():
        assert db.session.get(BotSetting, 'news:1') is None


def test_history_is_never_news(begun):
    """Whatever reads old posts or a diary says so, and even a film from last night in it says nothing."""
    import club_news
    from app import app, db, User
    c = begun
    long(c, 'Cy', 155)                                                                     # watched, before the history came
    with app.app_context():
        with club_news.quietly():
            long(c, 'Bo', 160)
            assert goes_up() == [sit('Cy', 155)]
        with club_news.quietly(db.session.get(User, c['Bo'])):
            long(c, 'Bo', 170)
    assert waiting() == [] == waiting() and kept()[str(c['Bo'])] == {'longest_sit': 170}
    long(c, 'Bo', 165)
    assert waiting() == []


def test_old_posts_read_after_a_restart(c, clock, monkeypatch):
    """The real way in: the channel's messages from while the bot was away, last night's among them."""
    from app import app, db, DiscordServer, User
    with app.app_context():
        DiscordServer.query.filter_by(group_id=1).delete()
        db.session.add(DiscordServer(guild_id='900', group_id=1))
        bo = db.session.get(User, c['Bo'])
        bo.letterboxd_username, bo.letterboxd_sync = 'bo', True
        db.session.commit()
    rated(c, 'Bo', 'Ran', -60, 5, tmdb=1), rated(c, 'Bo', 'Ran', -30, 5, tmdb=1)
    assert waiting() == []
    sent = int((NOON - timedelta(hours=3)).timestamp() * 1000) - 1420070400000 << 22
    embed = {'author_name': 'Bo watched...', 'author_url': 'https://letterboxd.com/bo/', 'title': 'Ran (2021)', 'url': 'https://letterboxd.com/bo/film/ran/',
             'description': f'**Jun 17** {STAR * 5}'}
    read = {'group_id': 1, 'guild_id': '900', 'channel_id': '78', 'posts': [{'message_id': str(sent), 'embed': embed}], 'upto': str(sent)}
    assert client().post('/api/internal/stubs/history', json=read, headers=H).status_code == 200
    assert waiting() == [] and kept()[str(c['Bo'])] == {'again': 3, 'holds_up': 3}


def test_what_an_admin_adds_is_not_news(begun):
    c = begun
    last_night = out(c, 'Long', runtime_minutes=170)
    heard(c, 'Bo', last_night)
    path = f"/api/groups/{c['slug']}/members/{c['Bo']}/edit"
    assert client(c['Ana']).post(path, json={'do': 'watch', 'showtime_id': last_night}).status_code == 200
    assert waiting() == [] and kept()[str(c['Bo'])] == {'longest_sit': 170}


def test_more_than_a_few_at_once(begun):
    c = begun
    saw(c, 'Bo', 3), long(c, 'Bo', 160)                                                    # four since the last look, one of them heard of
    assert waiting() == []
    for i in range(4):
        out(c, f'quietly {i}', 'Cy', runtime_minutes=155 + i)
        assert waiting() == []
    from app import app, db, Showtime
    with app.app_context():
        four = [s.id for s in Showtime.query.join(Showtime.movie).filter(db.text("movie.title LIKE 'quietly%'"))]
    heard(c, 'Cy', *four)
    assert waiting() == []


def test_an_older_film_the_channel_hears_of_now(begun):
    c = begun
    long(c, 'Bo', 160, day=-3)
    assert waiting() == []
    seen(c, 'Bo short', 'Bo', runtime_minutes=90)                                          # last night's isn't what did it
    assert waiting() == []


def test_somebody_joining(begun):
    c = begun
    member(c, 'Di', discord_user_id='74')
    from helpers import all_linked_present
    all_linked_present()
    long(c, 'Di', 110, day=-9), long(c, 'Di', 200)
    assert waiting() == []
    long(c, 'Di', 210)
    assert goes_up() == [sit('Di', 210)]


def test_somebody_who_was_out_of_the_club_for_a_while(begun):
    """What the channel heard of theirs meanwhile isn't news when they're back."""
    from app import app, db, GroupMembership
    c = begun

    def is_(status):
        with app.app_context():
            GroupMembership.query.filter_by(user_id=c['Bo'], group_id=1).update({'status': status})
            db.session.commit()
    is_('removed')
    assert waiting() == []
    long(c, 'Bo', 160)
    assert waiting() == []
    is_('active')
    assert waiting() == [] and waiting() == []
    long(c, 'Bo', 170)
    assert goes_up() == [sit('Bo', 170)]


def test_a_new_year(c, clock):
    """Weeks in a row go on over it. What was said in December isn't said again in January, and eight is news whenever that is."""
    for week in range(1, 4):
        seen(c, f'w{week}', 'Bo', day=195 - 7 * week)
    clock(day=196)                                                 # December 31
    assert goes_up() == []
    seen(c, 'w0', 'Bo', day=195)
    assert goes_up() == ['Bo has been to the movies four weeks in a row.']
    clock(day=197, hour=9)
    assert goes_up() == [] and kept()[str(c['Bo'])] == {'weeks': 4}
    for week, says in ((1, []), (2, []), (3, []), (4, ['Bo has been to the movies eight weeks in a row.'])):
        clock(day=195 + 7 * week + 1)
        seen(c, f'n{week}', 'Bo', day=195 + 7 * week)
        assert goes_up() == says, week


def test_the_records_of_a_new_year(begun, clock):
    c = begun
    long(c, 'Bo', 200)
    assert goes_up() == [sit('Bo', 200)]
    clock(day=199)
    seen(c, 'Bo in January', 'Bo', day=198, runtime_minutes=100)
    assert goes_up() == []
    long(c, 'Bo', 160, day=198)                                   # not much of one last year
    assert goes_up() == [sit('Bo', 160)]


def test_a_reader_that_died_halfway(begun, monkeypatch):
    """Nobody knows what was history by now."""
    import club_news
    from app import app, db, Group
    c = begun
    with app.app_context():
        club_news._change(db.session.get(Group, 1), lambda was: {**was, 'hold': {'one': datetime.utcnow().isoformat()}})
        db.session.commit()
    long(c, 'Bo', 160)
    assert waiting() == []
    monkeypatch.setattr(club_news, 'HOLD', timedelta(0))
    assert waiting() == [] and kept()[str(c['Bo'])] == {'longest_sit': 160}


def test_a_server_that_is_not_connected_for_a_while(begun, monkeypatch):
    import app as A
    c, home = begun, A.HOME_GROUP_ID
    monkeypatch.setattr(A, 'HOME_GROUP_ID', 99)
    long(c, 'Bo', 160)
    tick()
    monkeypatch.setattr(A, 'HOME_GROUP_ID', home)
    assert waiting() == [] and kept()[str(c['Bo'])] == {'longest_sit': 160}


# ─── Who's never named, and what's never told ─────────────────────────────────

@pytest.mark.parametrize('how', ['milestones', 'stats', 'server'])
def test_nobody_is_named_who_would_rather_not_be(begun, how):
    """Said beforehand or in the meantime; and saying yes later brings nothing old up."""
    c = begun
    from app import app, db, DiscordServerMember, User
    yes = lambda: shares(c, 'Bo', 'milestones', 'always')

    def no():
        with app.app_context():
            if how == 'milestones':
                shares(c, 'Bo', 'milestones', 'never')
            elif how == 'stats':
                quiet(c, 'Bo')
            else:
                DiscordServerMember.query.filter_by(discord_user_id='72').delete()
            db.session.commit()
    long(c, 'Bo', 160)
    tick()
    assert kept('due')
    no()
    assert waiting(check=False) == [] == waiting()
    long(c, 'Bo', 170)
    assert waiting() == [] and kept('due') == []
    with app.app_context():
        db.session.get(User, c['Bo']).stats_shown = True
        if how == 'server':
            db.session.add(DiscordServerMember(guild_id=db.session.query(DiscordServerMember.guild_id).first()[0], discord_user_id='72'))
        db.session.commit()
    yes()
    assert waiting() == []
    long(c, 'Bo', 180)
    assert goes_up() == [sit('Bo', 180)]


def test_saying_yes_overnight(begun, clock):
    """Never as it was found, Always by morning: that's about what comes next."""
    c = begun
    shares(c, 'Bo', 'milestones', 'never')
    clock(day=1, hour=3)
    long(c, 'Bo', 160, day=0)
    tick()
    shares(c, 'Bo', 'milestones', 'always')
    clock(day=1, hour=9)
    assert waiting() == [] == kept('due')


def test_what_the_channel_hasnt_heard_of(begun):
    """A diary film nobody else can see isn't hinted at, not even by saying nothing."""
    c = begun
    logged(c, 'Bo', 'Private', place='theatre')
    assert waiting() == []
    long(c, 'Bo', 160)
    assert goes_up() == [sit('Bo', 160)]


def test_nothing_the_site_shows_isnt_so(begun):
    """Everyone can see there that Bo sat through a longer one, which the channel hasn't heard of."""
    c = begun
    out(c, 'Unsaid', 'Bo', runtime_minutes=300)
    assert waiting() == []
    long(c, 'Bo', 160)
    assert goes_up() == []


def test_more_than_the_channel_has_heard_of(begun):
    """Late, by what it's heard; mostly matinees, by the site. And three times at one, when it's four."""
    c = begun
    for i in range(8):
        seen(c, f'late{i}', 'Bo', day=-30 - i, hour=22)
    for i in range(9):
        out(c, f'early{i}', 'Bo', day=-50 - i, hour=13)
    seen(c, 'Heat', 'Bo', day=-15), out(c, 'Heat', 'Bo', day=-12)
    assert waiting() == []
    seen(c, 'late9', 'Bo', hour=22), seen(c, 'Heat', 'Bo')
    assert goes_up() == []


@pytest.mark.parametrize('what', ['look', 'pick', 'told', 'lately'])
def test_the_rest_goes_up_whatever_goes_wrong_here(c, clock, monkeypatch, capsys, what):
    import stat_news
    for i in range(8):
        out(c, f'f{i}', 'Bo', day=-20 - i)
    long(c, 'Bo', 110, day=-19)
    assert waiting() == []

    def broken(*a, **how):
        raise RuntimeError('broken')
    monkeypatch.setattr(stat_news, what, broken)
    long(c, 'Bo', 160)
    assert [(p['what'], p['n']) for p in due('news') if p['what'] != 'key'] == [('films', 10)]
    assert "RuntimeError('broken')" in capsys.readouterr().out


# ─── How seldom ───────────────────────────────────────────────────────────────

def and_di(c):
    """A fourth, who's seen one of 110 minutes too."""
    from helpers import all_linked_present
    member(c, 'Di', discord_user_id='74')
    all_linked_present()
    long(c, 'Di', 110, day=-20)
    assert waiting() == []
    return c


def test_three_a_day_the_best_and_the_next_best_the_day_after(begun, clock):
    c = and_di(begun)
    long(c, 'Bo', 160), long(c, 'Cy', 300), long(c, 'Ana', 200), long(c, 'Di', 250)
    assert goes_up() == [sit('Cy', 300), sit('Di', 250), sit('Ana', 200)] and goes_up() == []      # (at once: that's one message)
    clock(hour=23)
    assert goes_up() == []
    clock(day=1, hour=1)                                                                   # still the same night
    assert goes_up() == []
    clock(day=1, hour=9, minute=0)
    assert goes_up() == [sit('Bo', 160)]
    clock(day=2, hour=9)
    assert goes_up() == [] and kept('due') == []


def test_room_that_is_left_later_in_the_day(begun, clock):
    c = and_di(begun)
    long(c, 'Cy', 300)
    assert goes_up() == [sit('Cy', 300)]
    clock(hour=22)
    long(c, 'Bo', 160), long(c, 'Ana', 200), long(c, 'Di', 250)
    assert goes_up() == [sit('Di', 250), sit('Ana', 200)]
    clock(day=2, hour=9)
    assert goes_up() == [] and kept('due') == []                                           # Bo's lost out, and the day after went by: never later


def test_the_day_after_and_no_later(begun, clock):
    """The bot comes for the fourth best late the next evening, and doesn't get it up before the day's over."""
    c = and_di(begun)
    long(c, 'Bo', 160), long(c, 'Cy', 300), long(c, 'Ana', 200), long(c, 'Di', 250)
    assert len(goes_up()) == 3
    clock(day=1, hour=23)
    assert [p['text'] for p in waiting()] == [sit('Bo', 160)]
    clock(day=2, hour=1)
    assert [p['text'] for p in waiting()] == [sit('Bo', 160)]
    clock(day=2, hour=9)
    assert waiting() == []


def test_one_a_day_about_anybody(begun, clock):
    c = begun
    long(c, 'Bo', 160)
    assert goes_up() == [sit('Bo', 160)]
    long(c, 'Bo', 190)
    assert goes_up() == []
    clock(day=1, hour=9, minute=0)
    assert goes_up() == [sit('Bo', 190)]


def test_one_about_a_drift_is_said_once_a_year(c, clock):
    """More comedies than anyone, then not, then again."""
    for i in range(8):
        seen(c, f'b{i}', 'Bo', day=-30 - i, genres='comedy' if i < 3 else 'horror' if i < 5 else 'war')
        out(c, f'c{i}', 'Cy', day=-30 - i, genres='western')
    assert waiting() == []
    seen(c, 'b8', 'Bo', genres='comedy')
    assert goes_up() == ['Bo goes to more comedies than anyone: 4 this year.']
    for i in range(4):
        out(c, f'cc{i}', 'Cy', day=-3, genres='comedy')
    clock(day=20)
    for i in range(3):
        seen(c, f'bb{i}', 'Bo', day=19 - i, genres='comedy')
    assert goes_up() == [] == kept('due')


def test_when_it_goes_up(begun, clock):
    c = begun
    clock(day=1, hour=2, minute=0)
    long(c, 'Bo', 160, day=0)
    assert waiting() == []
    clock(day=1, hour=8, minute=59)
    assert waiting() == []
    long(c, 'Cy', 200, day=0)                                                              # a better one overnight
    clock(day=1, hour=9, minute=0)
    assert goes_up() == [sit('Cy', 200), sit('Bo', 160)]


def test_one_found_overnight_that_loses_out(begun, clock):
    c = and_di(begun)
    clock(day=1, hour=3)
    long(c, 'Bo', 160, day=0), long(c, 'Cy', 300, day=0), long(c, 'Ana', 200, day=0), long(c, 'Di', 250, day=0)
    clock(day=1, hour=9, minute=0)
    assert len(goes_up()) == 3
    clock(day=2, hour=9, minute=0)
    assert goes_up() == [sit('Bo', 160)]                                                   # over a day ago, and it's had no turn yet


def test_it_lapses_after_a_day(begun, clock):
    c = begun
    clock(hour=22)
    long(c, 'Bo', 160)
    tick()                                                                                 # (the scraper's; the bot is off)
    clock(day=1, hour=22, minute=30)
    assert waiting() == []
    long(c, 'Bo', 170, day=0)
    [p] = waiting()                                                                      # it was handed over, and never got there
    from app import app, db, GamePost
    with app.app_context():
        db.session.get(GamePost, p['id']).created_at -= timedelta(hours=25)
        db.session.commit()
    assert waiting() == []


def test_one_that_was_shared_has_been_said(begun):
    """By its owner or anybody, from the site or in Discord, before the bot got to it."""
    c = begun
    long(c, 'Bo', 160), long(c, 'Cy', 170), long(c, 'Ana', 155)
    tick()
    assert post(c, 'Bo', 'longest_sit', 'Bo').status_code == 201
    name = f"longest_sit:{c['Cy']}:2031"
    said = lambda n: client().post('/api/internal/stats', json={'discord_user_id': '71', 'group_id': 1, 'name': n}, headers=H)
    assert said(name).status_code == 200 and said('nights:club:2031-06').status_code == 200 == said('nothing').status_code
    assert goes_up() == [sit('Ana', 155)]
    long(c, 'Bo', 165)                                                                     # (beaten again: that hasn't)
    tick()
    assert [d['step'] for d in kept('due') if d['user_id'] == c['Bo']] == [165]


def test_shared_while_it_was_on_its_way(begun):
    c = begun
    long(c, 'Bo', 160)
    [p] = waiting()
    assert post(c, 'Ana', 'longest_sit', 'Bo').status_code == 201
    assert waiting() == []


def test_not_what_a_milestone_has_just_said(c, clock):
    """Ten films, all of them on 35mm: that's one piece of news."""
    for i in range(9):
        seen(c, f'p{i}', 'Bo', day=-3 - i, label='35mm')
    for i in range(10):
        seen(c, f'q{i}', 'Cy', day=-3 - i, label='35mm' if i else None)
    assert waiting() == []
    seen(c, 'p9', 'Bo', label='35mm')
    assert [(p['what'], p['name']) for p in due('news') if p['what'] != 'key'] == [('films', 'Bo')] and kept('due') == []
    seen(c, 'q10', 'Cy', label='35mm')                                                     # Cy's eleventh, and the tenth on film
    assert goes_up() == ['Cy has seen ten films on 35mm this year.']


# ─── Once, and only while it's true ───────────────────────────────────────────

def test_two_looks_at_the_same_moment(begun, monkeypatch):
    import club_news
    from app import app, db, Group
    c, counts, inside = begun, club_news._counts, []
    long(c, 'Bo', 160)

    def while_another_looks(group, at, *since):
        got = counts(group, at, *since)
        if not inside:
            inside.append(1)
            club_news.look(group, catch_up=True)
            db.session.commit()
        return got
    monkeypatch.setattr(club_news, '_counts', while_another_looks)
    with app.app_context():
        club_news.look(db.session.get(Group, 1), catch_up=True)
        db.session.commit()
    assert len(kept('due')) == 1 and goes_up() == [sit('Bo', 160)] and goes_up() == []


def test_two_asks_at_the_same_moment(begun, monkeypatch):
    import places
    import stat_news
    from app import app, db, GamePost, Group
    c, told, inside = begun, stat_news.told, []
    long(c, 'Bo', 160), long(c, 'Cy', 200)
    tick()

    def while_another_asks(group, d, now):
        if not inside:
            inside.append(1)
            stat_news.pick(group, now)
        return told(group, d, now)
    monkeypatch.setattr(stat_news, 'told', while_another_asks)
    with app.app_context():
        g = db.session.get(Group, 1)
        stat_news.pick(g, places.club_now(g))
        assert [p.ref for p in GamePost.query.filter(GamePost.ref.like('stat:%'))] == [
            f"stat:2031:longest_sit:{c['Cy']}:200", f"stat:2031:longest_sit:{c['Bo']}:160"]          # each once


@pytest.mark.parametrize('when', ['before', 'on its way'])
def test_a_film_that_was_taken_back(begun, when):
    c = begun
    from app import app, db, Attendance, GamePost
    last_night = long(c, 'Bo', 160)
    tick() if when == 'before' else waiting()
    with app.app_context():
        Attendance.query.filter_by(user_id=c['Bo'], showtime_id=last_night).delete()
        db.session.commit()
    assert waiting(check=False) == [] == waiting()
    with app.app_context():
        assert {p.status for p in GamePost.query.filter(GamePost.ref.like('stat:%'))} == ({'expired'} if when == 'on its way' else set())


def test_a_stat_that_no_longer_stands(c, clock):
    """Four weeks with last night's film, and then it turns out one of the others wasn't at a theatre."""
    from app import app, db, Attendance
    first = [seen(c, f'week {week}', 'Bo', day=-1 - 7 * week) for week in range(1, 4)]
    assert waiting() == []
    seen(c, 'now', 'Bo')
    tick()
    assert [d['key'] for d in kept('due')] == ['weeks']
    with app.app_context():
        Attendance.query.filter_by(showtime_id=first[1]).delete()
        db.session.commit()
    assert waiting(check=False) == [] and kept('due') == []


def test_one_that_still_stands_and_isnt_there_yet(c, clock):
    """Five films on film with last night's, and then it turns out one of the others wasn't one Bo went to."""
    from app import app, db, Attendance
    first = [seen(c, f'p{i}', 'Bo', day=-3 - i, label='35mm') for i in range(4)]
    assert waiting() == []
    seen(c, 'p4', 'Bo', label='35mm')
    tick()
    assert [(d['key'], d['step']) for d in kept('due')] == [('on_film', 5)]
    with app.app_context():
        Attendance.query.filter_by(showtime_id=first[1]).delete()
        db.session.commit()
    assert waiting() == []


def test_two_accounts_that_were_one_person(begun, clock):
    import accounts
    from app import app, db, GamePost, User
    c = begun
    long(c, 'Bo', 160)
    assert goes_up() == [sit('Bo', 160)]
    long(c, 'Bo', 180)
    tick()
    member(c, 'Di', discord_user_id='74')
    from helpers import all_linked_present
    all_linked_present()
    tick()
    with app.app_context():
        accounts.merge(db.session.get(User, c['Di']), db.session.get(User, c['Bo']))
        db.session.commit()
        assert [p.ref for p in GamePost.query.filter(GamePost.ref.like('stat:%'))] == [f"stat:2031:longest_sit:{c['Di']}:160"]
    assert kept()[str(c['Di'])] == {'longest_sit': 180} and str(c['Bo']) not in kept() and [d['user_id'] for d in kept('due')] == [c['Di']]
    assert waiting() == []                                                               # one a day, whichever account it was
    clock(day=1, hour=9)
    assert [p['text'] for p in waiting()] == ["Di's longest sit this year: Bo 180, 3h 00m."]


# ─── What it costs ────────────────────────────────────────────────────────────

def test_it_reads_everyones_films_only_when_the_channel_hears_of_one(begun, monkeypatch):
    import club_news
    import tidbits
    from app import app
    c, reads = begun, []
    was = tidbits.Facts
    monkeypatch.setattr(tidbits, 'Facts', lambda *a, **k: (reads.append(1), was(*a, **k))[1])
    tick(), tick()
    out(c, 'Unsaid', 'Bo'), logged(c, 'Bo', 'Private')
    tick(), tick()
    with app.app_context():
        for _ in range(3):                                          # an old channel, a few messages at a time
            with club_news.quietly():
                long(c, 'Cy', 90, day=-50)
    assert reads == []
    tick()                                                          # …and what it adds up to, once
    assert len(reads) <= 1
    reads.clear()
    long(c, 'Bo', 160)
    tick()
    assert reads
    reads.clear()
    tick()
    assert reads == []


# ─── Their stars moved ────────────────────────────────────────────────────────
# Filmlinkd's posts, the way the bot passes them on. Ana's Letterboxd is connected (letterboxd_club), and today is today.

NEAR, FAR = 70, 400                                                 # days ago: another month, and another year


def says(n, stars, days=0, title='Ran', who='ana', year=1985, sent=0, **more):
    """Filmlinkd posts it (`sent`: days ago), and what the bot's told to say under it."""
    embed = filmlinkd(title=title, year=year, who=who, day=ago(days), marks=STAR * int(stars) + (HALF if stars % 1 else ''), **more)
    r = client().post('/api/internal/stubs/post', json={'group_id': 1, 'guild_id': '900', 'message_id': message_id(n, sent), 'embed': embed}, headers=H)
    assert r.status_code == 200 and r.json['read'], r.json
    said = r.json['reply']
    assert said is None or said.pop('post_id')
    return said


def connected(c, who):
    from app import app, db, User
    with app.app_context():
        u = db.session.get(User, c[who])
        u.letterboxd_username, u.letterboxd_sync = who.lower(), True
        db.session.commit()


def test_a_star_or_more_since_the_last_time(channel):
    assert says(1, 3, days=NEAR, sent=NEAR) is None
    assert says(2, 4.5) == {'up': True, 'by': 'a star and a half', 'since': ago(NEAR).isoformat(), 'on': TODAY.isoformat(), 'times': None}


def test_half_a_star_isnt_worth_a_word(channel):
    says(1, 3, days=NEAR, sent=NEAR)
    assert says(2, 3.5) is None


def test_the_third_time_and_against_the_last_one(channel):
    """Not against the first: from three to five, and now four."""
    says(1, 3, days=FAR, sent=FAR), says(2, 5, days=NEAR, sent=NEAR)
    assert says(3, 4) == {'up': False, 'by': 'a star', 'since': ago(NEAR).isoformat(), 'on': TODAY.isoformat(), 'times': 3}


def test_a_time_the_channel_doesnt_know_about_isnt_counted_or_hinted_at(channel):
    """Their diary has one in between that was never posted, with other stars."""
    from app import app, db, LetterboxdEntry, Stub
    says(1, 3, days=FAR, sent=FAR)
    with app.app_context():
        db.session.add(Stub(user_id=channel['Ana'], title='Ran', title_key='ran', year=1985, seen_on=ago(NEAR), logged_on=ago(NEAR), source='letterboxd', place='home', rating=5))
        db.session.add(LetterboxdEntry(user_id=channel['Ana'], guid='x', watched_on=ago(NEAR), title='Ran', year=1985, rating=5))
        db.session.commit()
    assert says(2, 4) == {'up': True, 'by': 'a star', 'since': ago(FAR).isoformat(), 'on': TODAY.isoformat(), 'times': None}


def test_stars_only_the_diary_had(channel):
    from app import app, db, Stub
    with app.app_context():
        db.session.add(Stub(user_id=channel['Ana'], title='Ran', title_key='ran', year=1985, seen_on=ago(NEAR), logged_on=ago(NEAR), source='letterboxd', place='home', rating=1))
        db.session.commit()
    assert says(1, 5) is None


def test_putting_the_stars_right_isnt_a_change_of_mind(channel):
    """The same viewing posted again; and the last one's stars changed on Letterboxd since, where the channel didn't see."""
    from app import app, db, LetterboxdEntry, Stub
    import stubs
    says(1, 3, days=NEAR, sent=NEAR)
    assert says(2, 3.5) is None and says(3, 5) is None
    says(4, 2, days=NEAR, sent=NEAR, title='Heat', year=1995)
    with app.app_context():
        db.session.add(LetterboxdEntry(user_id=channel['Ana'], guid='h', watched_on=ago(NEAR), title='Heat', year=1995, rating=4))
        db.session.flush()
        stubs.tell(Stub.query.filter_by(title='Heat').all())
        db.session.commit()
    assert says(5, 5, title='Heat', year=1995) is None


def test_the_last_stars_it_saw_arent_what_they_are_now(channel):
    """Two, then three that became four and a half on Letterboxd alone. "Up two and a half" isn't so, and the rest isn't the channel's to hear."""
    from app import app, db, LetterboxdEntry, Stub
    import stubs
    says(1, 2, days=FAR, sent=FAR), says(2, 3, days=NEAR, sent=NEAR)
    with app.app_context():
        db.session.add(LetterboxdEntry(user_id=channel['Ana'], guid='r', watched_on=ago(NEAR), title='Ran', year=1985, rating=4.5))
        db.session.flush()
        stubs.tell(Stub.query.filter_by(title='Ran').all())
        db.session.commit()
    assert says(3, 4.5) is None


def test_a_remake_seen_in_between(channel):
    of = {'title': 'Suspiria', 'year': 1977}
    says(1, 2, days=FAR, sent=FAR, **of), says(2, 5, days=NEAR, sent=NEAR, title='Suspiria', year=2018)
    assert says(3, 4, **of)['since'] == ago(FAR).isoformat()


def test_just_after_midnight(channel, monkeypatch):
    """Logged as they got home, on the new day."""
    import places
    says(1, 1, days=NEAR, sent=NEAR)
    monkeypatch.setattr(places, 'now_in', lambda city=None: datetime.combine(TODAY, datetime.min.time()).replace(minute=30))
    assert says(2, 5)['by'] == 'four stars'


def test_a_remake_is_another_film(channel):
    says(1, 1, days=NEAR, sent=NEAR, title='Suspiria', year=1977)
    assert says(2, 5, title='Suspiria', year=2018) is None


@pytest.mark.parametrize('late', [{'sent': 1}, {'days': 5}, {'days': NEAR - 5}])
def test_only_under_a_post_about_now(channel, late):
    """One the bot hears of later, or somebody logging what they saw a while ago."""
    says(1, 1, days=NEAR, sent=NEAR)
    assert says(2, 5, **late) is None


def test_no_day_no_word(channel):
    """A review with no date on it may be about the last time."""
    says(1, 1, days=NEAR, sent=NEAR)
    embed = filmlinkd(title='Ran', year=1985, marks=STAR * 5)
    assert client().post('/api/internal/stubs/post', json={'group_id': 1, 'guild_id': '900', 'message_id': message_id(2), 'embed': embed}, headers=H).json['reply'] is None


def test_older_posts_are_read_without_a_word(channel):
    """After a restart, or the channel's history: even one from a minute ago."""
    says(1, 1, days=NEAR, sent=NEAR)
    embed = filmlinkd(title='Ran', year=1985, day=TODAY, marks=STAR * 5)
    mid = message_id(2)
    read = {'group_id': 1, 'guild_id': '900', 'channel_id': '78', 'posts': [{'message_id': mid, 'embed': embed}], 'upto': mid}
    assert client().post('/api/internal/stubs/history', json=read, headers=H).json == {'after': mid}
    from app import app, GamePost
    with app.app_context():
        assert GamePost.query.filter(GamePost.ref.like('reply:%')).count() == 0


@pytest.mark.parametrize('how', ['milestones', 'stats', 'the switch'])
def test_only_about_who_may_be_named_and_where_its_on(channel, how):
    from app import app, db, Group, User, set_share_pref
    with app.app_context():
        ana = db.session.get(User, channel['Ana'])
        if how == 'milestones':
            set_share_pref(ana, 'milestones', 'never')
        elif how == 'stats':
            ana.stats_shown = False
        else:
            db.session.get(Group, 1).stats_post = False
        db.session.commit()
    says(1, 1, days=NEAR, sent=NEAR)
    assert says(2, 5) is None


def test_one_to_anybody_and_two_in_the_club_a_day(channel):
    from app import app, GamePost
    for who in ('Bo', 'Adm'):
        connected(channel, who)
    n = iter(range(1, 90))
    for who in ('ana', 'bo', 'adm'):
        for title in ('Ran', 'Heat'):
            says(next(n), 1, days=NEAR, sent=NEAR, title=title, who=who)
    assert [bool(says(next(n), 5, title=title, who=who)) for who, title in (('ana', 'Ran'), ('ana', 'Heat'), ('bo', 'Ran'), ('adm', 'Ran'))] == [True, False, True, False]
    with app.app_context():
        assert {p.status for p in GamePost.query.filter(GamePost.ref.like('reply:%'))} == {'posted'}


def test_the_same_post_twice(channel):
    """Discord can tell the bot about one message twice, and there are two of us to ask."""
    says(1, 1, days=NEAR, sent=NEAR)
    mid = message_id(2)
    embed = filmlinkd(title='Ran', year=1985, day=TODAY, marks=STAR * 5)
    ask = lambda: client().post('/api/internal/stubs/post', json={'group_id': 1, 'guild_id': '900', 'message_id': mid, 'embed': embed}, headers=H).json['reply']
    assert [bool(ask()), bool(ask())] == [True, False]


def test_a_screening_and_a_diary(channel):
    """The first time was at one of ours: the stars are on Filmlinkd's post about it."""
    from app import app, db, Attendance
    from letterboxd_club import showing
    sid = showing('RAN', 1985, days=NEAR)
    with app.app_context():
        db.session.add(Attendance(user_id=channel['Ana'], showtime_id=sid, status='went', source='site'))
        db.session.commit()
    says(1, 2, days=NEAR, sent=NEAR)
    assert says(2, 4)['by'] == 'two stars'
