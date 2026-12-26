"""/club: the club at a glance, the leaderboard, the month, theatres and keys, members, and the
club's settings for the bot (Quotes: test_bot_quotes.py). Who's named in the channel is each
member's say; who changes the settings is the backend's."""
import re
import asyncio
from datetime import datetime
from types import SimpleNamespace as NS

import pytest

from discord_phone import Phone
from helpers import H, client, patch_bot, patch_bot_api, setup_db

NOW = datetime(2026, 12, 23, 20)


def seen(title, who, slug='afi', day=20, group=1):
    """They all saw it there, this month."""
    from app import db, Attendance, Movie, RSVP, Showtime, Theatre
    m = Movie(title=title)
    db.session.add(m)
    db.session.flush()
    s = Showtime(movie_id=m.id, theatre_id=Theatre.query.filter_by(slug=slug).first().id, start_time=datetime(2026, 12, day, 19))
    db.session.add(s)
    db.session.flush()
    for uid in who:
        db.session.add_all([RSVP(user_id=uid, showtime_id=s.id, group_id=group, status='going'),
                            Attendance(user_id=uid, showtime_id=s.id, status='went', source='site', answered_at=datetime(2026, 12, day, 23))])


@pytest.fixture
def ids(monkeypatch):
    """Ana, Cy and Oz are in the server, Bo's only on the site (and so is whoever set the site up). Cy never wants to be named by the bot; Oz is an organizer.
    This month: Cy saw 4, Ana 3, Bo 1."""
    import places
    from app import app, db, Group, GroupMembership, Theatre, User, set_share_pref
    from scrapers import THEATRE_REGISTRY
    setup_db()
    monkeypatch.setattr(places, 'now_in', lambda city=None: NOW)
    with app.app_context():
        for cfg in THEATRE_REGISTRY:                       # where each one is, for the map
            Theatre.query.filter_by(slug=cfg.slug).update({'latitude': cfg.lat, 'longitude': cfg.lon})
        people = {name: User(name=name, email=f'{name.lower()}@club.test', discord_user_id=uid, is_active=True)
                  for name, uid in (('Ana', '9201'), ('Bo', None), ('Cy', '9203'), ('Oz', '9204'))}
        db.session.add_all(people.values())
        db.session.flush()
        for name, u in people.items():
            db.session.add(GroupMembership(user_id=u.id, group_id=1, status='active', role='organizer' if name == 'Oz' else 'member'))
        set_share_pref(people['Cy'], 'milestones', 'never')
        g = db.session.get(Group, 1)
        g.tonight_post = g.milestones_post = g.stats_post = g.recap_post = False
        got = {name: u.id for name, u in people.items()}
        seen('CLUB NIGHT', [got['Ana'], got['Bo']], day=18)
        for n, day in enumerate((19, 20)):
            seen(f'ANA {n}', [got['Ana']], day=day)
        for n, day in enumerate((15, 16, 17, 21)):
            seen(f'CY {n}', [got['Cy']], 'suns', day=day)
        db.session.commit()
    assert client().post('/api/internal/servers/hello', headers=H, json={'home': {'guild_id': '900', 'channel_id': '1'}}).status_code == 200
    assert client().post('/api/internal/discord/members', json={'full': True, 'ids': ['9201', '9203', '9204']}, headers=H).status_code == 200
    return got


@pytest.fixture
def bot(ids):
    from features import posting
    b = patch_bot_api()
    patch_bot(club_now=lambda gid=None: NOW)
    asyncio.run(posting.load_kinds())
    return b


def ana():
    return Phone('ana', uid=9201)


def fields(embed):
    return {f.name: f.value for f in embed.fields}


# ─── The club ─────────────────────────────────────────────────────────────────

def test_the_club_at_a_glance(bot):
    a = ana().type(bot.club_cmd)
    said = fields(a.embed)
    assert said['December so far'].startswith('8 check-ins, 1 night out together\nKernels: 1st ')         # AFI and Suns are level: neither's the busiest
    assert said['5 members'] == 'Ana, Cy, Oz, and 2 on the site' and 'Bo' not in a.text            # Bo isn't in the server: counted
    assert 'New showtimes go up here for' not in said
    assert a.menu.private and a.channel.up == []                                                    # hers, until she posts it
    assert a.labels == ['Leaderboard', 'Films, ranked', 'The month', 'Theatres and keys', 'Members', 'Quotes', 'Back', 'Home', 'Post it here', 'Club page']
    a.press('Post it here')
    [post] = a.channel.up
    assert 'Ana, Oz' in post.text and 'Cy' not in post.text and '5 members' in post.text            # Cy never wants to be named there
    assert post.labels == ['Leaderboard', 'Films, ranked', 'The month', 'Theatres and keys', 'Club page']
    a.press('Leaderboard', on=post)
    assert a.embed.title == 'December' and a.menu.private and len(a.channel.up) == 1


def test_the_busiest_theatre(bot, ids):
    from app import app, db
    with app.app_context():
        seen('ONE MORE', [ids['Cy']], 'suns', day=22)
        db.session.commit()
    month = fields(ana().type(bot.club_cmd).embed)['December so far']
    assert month.startswith('9 check-ins, 1 night out together\nBusiest: SUNS, 5\nKernels: 1st ')


def test_which_theatres_new_showtimes_go_up_is_for_anyone_to_see(bot):
    client().post('/api/internal/club-settings', headers=H, json={'group_id': 1, 'is_admin': True, 'theatres': ['afi']})
    assert fields(ana().type(bot.club_cmd).embed)['New showtimes go up here for'].startswith('AFI')


@pytest.mark.parametrize('page, title', [('leaderboard', 'December'), ('keys', 'Our theatres'), ('members', '5 members'), ('club-settings', 'Club settings')])
def test_going_straight_to_a_page(bot, page, title):
    from types import SimpleNamespace as NS
    from features import club, menu
    assert ana().type(bot.club_cmd, page=NS(value=page), show=NS(value='me')).embed.title == title
    assert all(isinstance(menu._places[c.value], menu.Screen) for c in club.PAGES)


def test_members(bot):
    a = ana().open('club').press('Members')
    assert a.embed.title == '5 members' and a.embed.description == 'Ana, Cy, Oz, and 2 on the site'
    a.press('Post it here')
    assert a.channel.up[0].text.startswith('5 members\nAna, Oz and 3 more')
    a.pick("Someone's profile", 9203)
    assert a.embed.title == 'Cy' and a.press('Back').embed.title == '5 members'


def test_a_club_with_a_hundred_members_fits():
    import club_embeds
    e = club_embeds.members_embed({'members': 400, 'on_site': 100, 'named': ['A' * 60] * 300})
    assert len(e.description) < 4096 and ' more, and 100 on the site' in e.description


# ─── The leaderboard ──────────────────────────────────────────────────────────

def test_the_leaderboard_and_who_it_names(bot):
    a = ana().open('leaderboard', show='me')
    assert '**Cy** 4' in a.embed.description and '**Ana** 3' in a.embed.description and a.embed.footer.text == 'And 1 more'
    a.press('Post it here')
    [post] = a.channel.up
    assert '**Ana** 3' in post.text and 'Cy' not in post.text and 'And 2 more' in post.text      # with her real place
    assert '2' in post.said['embed'].description.split('**Ana**')[0]
    a.pick('What to count', 'kernels').pick('Since when', 'all')
    assert a.embed.title == 'Kernels · All time' and a.chosen('What to count') == ['Kernels'] and a.chosen('Since when') == ['All time']
    a.press('My kernels')
    assert 'Your kernels' in a.embed.title and 'Post it here' not in a.labels
    b = Phone('oz', uid=9204, channel=a.channel).press('My kernels', on=post)
    assert 'Your kernels: 10' in b.embed.title and b.menu.private and len(a.channel.up) == 1


def test_an_empty_leaderboard_isnt_posted(bot, monkeypatch):
    patch_bot(club_now=lambda gid=None: datetime(2027, 1, 1))
    import places
    monkeypatch.setattr(places, 'now_in', lambda city=None: datetime(2027, 1, 1, 9))
    a = ana().open('leaderboard')
    assert 'Post a ticket' in a.embed.description and a.channel.up == [] and 'Post it here' not in a.labels


# ─── The month, and the keys ──────────────────────────────────────────────────

def test_the_month(bot):
    a = ana().open('month', show='me')
    assert a.options('Which month') == [('December so far', '2026-12'), ('November', '2026-11'), ('2026 so far', '2026')]
    assert a.at == 'month?p=2026-12' and a.menu.said['files'][0].filename == '2026-12.png' and 'edit' not in a.log
    assert a.embed.description == 'December so far: 7 films, 1 of them together.'                    # Cy saw the most, and never wants to be named
    a.press('Post it here')
    assert a.channel.up[0].said['files'][0].filename == '2026-12.png' and 'Which month' not in str(a.channel.up[0].labels)
    a.pick('Which month', '2026-11')
    assert a.embed.title == 'November' and 'Post it here' not in a.labels                            # nothing happened: nothing to post
    a.pick('Which month', '2026')
    assert a.menu.said['files'][0].filename == '2026.png'


def test_the_year_has_a_line_for_everyone_under_it(bot, ids):
    """In words, with its card: whoever the bot can name, and only once there's something to say that the channel has heard."""
    from app import app, db, Attendance, DiscordPost, SharedRsvp
    a = ana().open('month', show='me').pick('Which month', '2026')
    assert a.menu.said['files'][0].filename == '2026.png' and 'A line for everyone' not in a.text
    with app.app_context():
        for n in range(4):
            seen(f'MORE {n}', [ids['Ana'], ids['Oz'], ids['Cy']], day=10 + n)
        db.session.add(DiscordPost(group_id=1, kind='rsvp', user_id=ids['Ana'], status='posted', post_at=NOW,
                                   rsvps=[SharedRsvp(user_id=ids['Ana'], showtime_id=a.showtime_id) for a in Attendance.query.filter_by(user_id=ids['Ana'])]))
        db.session.commit()
    a = ana().open('month', show='me').pick('Which month', '2026')
    assert '**A line for everyone, 2026 so far**\nAna: ' in a.embed.description and 'Oz: Four films' in a.embed.description and 'Cy: ' not in a.text and 'Bo: ' not in a.text
    a.press('Post it here')
    assert 'Oz: Four films' in a.channel.up[0].text
    a.pick('Which month', '2026-12')
    assert 'A line for everyone' not in a.text


def test_the_month_a_line_at_a_time(bot):
    from app import app, db, Movie
    with app.app_context():
        Movie.query.filter_by(title='CLUB NIGHT').one().runtime_minutes = 190
        Movie.query.filter_by(title='CY 1').one().runtime_minutes = 260
        db.session.commit()
    a = ana().open('month', show='me').press('One at a time')
    assert '- The longest film this month: CY 1, 4h 20m.' in a.text and 'Cy ' not in a.text and 'Post it here' not in a.labels
    a.pick('Show one', 'Longest')
    assert a.embed.title == '260 minutes'
    [card] = a.press('Post it here').channel.up
    assert card.text == '260 minutes\nThe longest film this month: CY 1, 4h\u00a020m.\nFrom Ana' and card.labels == ['The month']


def test_the_month_without_its_picture(bot, monkeypatch):
    async def nothing(path, **params):
        return None
    monkeypatch.setattr(bot.api, 'picture', nothing)
    a = ana().open('month', show='me')
    assert not a.menu.said['files'] and 'Keys taken: AFI Silver by Ana' in a.embed.description and 'Cy' not in a.text


def test_in_january_its_last_year(bot, monkeypatch):
    from features import shared
    patch_bot(club_now=lambda gid=None: datetime(2027, 1, 4))
    assert shared.recap_periods() == [('January so far', '2027-01'), ('December', '2026-12'), ('2026', '2026')]


def test_a_period_there_is_no_card_for(bot):
    assert client().get('/api/internal/recap?group_id=1&period=soon&public=1', headers=H).status_code == 404
    assert client().get('/api/internal/recap?group_id=99&period=2026-12&public=1', headers=H).status_code == 404
    assert client().get('/api/internal/recap?group_id=1&period=2026-12').status_code == 403           # the bot's only


def test_theatres_and_keys(bot):
    a = ana().open('keys')                                                                           # starts in the channel
    [post] = a.channel.up
    assert a.embed.title == 'Our theatres' and 'Ana' in a.embed.description and 'Cy' not in a.text
    assert post.said['files'][0].filename == 'theatres.png' and 'Ana' in post.text


# ─── Club settings ────────────────────────────────────────────────────────────

def test_club_settings_are_the_organizers_and_whoever_runs_the_server(bot):
    a = ana().open('club-settings')
    assert "The club's organizers and admins change this, and whoever runs the server." in a.text and a.labels == ['Back', 'Home']
    assert 'Club settings' not in ana().open('club').labels
    for phone in (Phone('oz', uid=9204), Phone('sam', uid=9299, manages=True)):
        phone.open('club').press('Club settings')
        assert phone.labels == ['What the bot posts', 'Who sees answers', 'Games', 'Members', "CinemaBot's chat", 'Back', 'Home', 'All of them, on the site']      # the site's names
        said = fields(phone.embed)
        assert list(said) == ['What the bot posts', 'Who sees answers', 'Games', 'Members', "CinemaBot's chat"] and said['What the bot posts'] == 'Quotes in the talk, Monday digest'
        assert said['Who sees answers'].startswith('The channel: ') and '\nOnly them: ' in said['Who sees answers'] and said['Members'] in ('5.', '6.')            # (Sam's in it from now on)
        assert phone.press('Members').at == 'members' and phone.press('Back').at == 'club-settings'
    assert 'each server\'s own' in Phone('oz', uid=9204, guild_id=None).open('club-settings').text


@pytest.fixture
def hush(bot):
    """(whether it's off in the club, a choice of /quiet's)"""
    from app import app, db, Group
    from features import chat
    import bot_talk
    chat._last_words.clear()

    def off():
        with app.app_context():
            return bot_talk.off(db.session.get(Group, 1))
    return off, lambda v: NS(value=v)


def test_anybody_can_turn_its_answers_off(bot, hush):
    from features import chat, club as club_screens
    (off, how), cmd = hush, club_screens.quiet_cmd
    a = ana().type(cmd)
    assert '**On.**' in a.text and a.labels[:3] == ['15 minutes', 'An hour', 'Until 9 in the morning'] and "Until it's turned back on" not in a.labels
    a = ana().type(cmd, how_long=how('1h'))
    assert off() and re.search(r'\*\*Off until <t:\d+:t>\.\*\*', a.text) and a.words == "Done. I didn't say it was you." and 'Turn it back on' in a.labels
    [said] = a.channel.up                                                                               # its last words, and not whose doing it was
    line, under = said.said['content'].split('\n')
    assert line in chat.LAST_WORDS and re.fullmatch(r"-# My chat is off until <t:\d+:t>\. Everything else still works\.", under) and 'Ana' not in said.text
    other = Phone('cy', uid=9203).type(cmd)
    assert 'Turn it back on' not in other.labels and 'Whoever turned me off can turn me back on early' in other.text
    other = Phone('cy', uid=9203).type(cmd, how_long=how('on'))
    assert off() and 'Only whoever turned it off, or whoever runs the club' in other.text
    a.press('Turn it back on')
    assert not off() and a.words == 'Saved.'


def test_turning_it_off_for_good_is_for_whoever_runs_the_club(bot, hush):
    from features import club as club_screens
    (off, how), cmd = hush, club_screens.quiet_cmd
    a = ana().type(cmd, how_long=how('off'))
    assert not off() and 'Only whoever runs the club can turn it off for good' in a.text and not a.channel.up
    ana().type(cmd, how_long=how('15m'))
    sam = Phone('sam', uid=9299, manages=True).type(cmd)
    assert "Until it's turned back on" in sam.labels and 'Turn it back on' in sam.labels
    sam.press('Turn it back on')                                                                        # whoever runs the club undoes anybody's
    assert not off()
    oz = Phone('oz', uid=9204).open('club-settings').press("CinemaBot's chat").press("Until it's turned back on")          # an organizer, with no Manage Server
    assert off() and '**Off.**' in oz.text and fields(oz.press('Back').embed)["CinemaBot's chat"] == 'Off'
    a = ana().type(cmd, how_long=how('on'))
    assert off() and 'Only whoever turned it off' in a.text


def test_it_has_a_last_word_each_time_but_not_every_minute(bot, hush):
    from features import chat, club as club_screens
    (off, how), cmd = hush, club_screens.quiet_cmd
    a = ana().type(cmd, how_long=how('15m'))
    a.type(cmd, how_long=how('on')), a.type(cmd, how_long=how('15m'))
    assert off() and len(a.channel.up) == 1                                                            # on and off again: it's said its piece
    heard = [a.channel.up[0].said['content'].split('\n')[0]]
    for _ in range(len(chat.LAST_WORDS) - 1):
        at, left = chat._last_words[1]
        chat._last_words[1] = (at - chat.LAST_WORDS_EVERY - 1, left)
        heard.append(chat.last_words(1))
    assert sorted(heard) == sorted(chat.LAST_WORDS)                                                     # all of them before any twice
    assert not [w for w in chat.LAST_WORDS if not re.search(r"\b(?:muted?|muting|shut (?:me |it )?(?:off|up)|turned me off|i'm off)\b", w)]      # each says what happened


def test_what_the_bot_posts(bot):
    """All of it on one screen, in the site's groups: a tick for each, a list for the two that can ask first, and new showtimes."""
    from app import app, db, Group
    group = lambda: db.session.get(Group, 1)
    oz = Phone('oz', uid=9204).open('bot-posts')
    assert oz.chosen('Goes up by itself') == ['Quotes in the talk', 'Monday digest'] and not [l for l in oz.labels if 'Question' in l]      # trivia's off here
    assert fields(oz.embed) == {'Every day': "What's on tonight: **Off**", 'When something happens': 'New showtimes, Milestones, New stats: **Off**\nQuotes in the talk: **On**',
                                'Every week and month': "Monday digest: **On**\nThe month's card: **Off**"}
    oz.pick('Goes up by itself', 'Milestones', 'New stats', "The month's card")
    assert oz.words == 'Saved.' and fields(oz.embed)['Every week and month'] == "Monday digest: **Off**\nThe month's card: **On**"
    with app.app_context():
        assert (group().tonight_post, group().milestones_post, group().recap_post, group().digest_enabled) == (False, True, True, False)
        assert group().quote_replies is False and group().stats_post is True
        group().trivia_enabled = group().bingo_enabled = True
        db.session.commit()
    oz.open('bot-posts')
    assert oz.options('Question of the day')[1] == ('Question of the day: Ask first', 'ask')
    oz.pick('Question of the day', 'ask').pick("The month's bingo card", 'always').pick('Goes up by itself', 'Bingo wins').pick('New showtimes', 'suns')
    said = fields(oz.embed)
    assert said['Every day'] == "What's on tonight: **Off**\nQuestion of the day: **Ask first**" and said['Every week and month'].endswith("The month's bingo card: **Always**")
    assert said['When something happens'].startswith('New showtimes: **SUNS**\n') and said['When something happens'].endswith('\nBingo wins: **On**')
    assert oz.labels == ['[Goes up by itself: tick any]', '[Question of the day]', "[The month's bingo card]", '[New showtimes: tick any theatre]', "This week's digest", 'Back', 'Home', 'On the site']
    with app.app_context():
        assert (group().trivia_post, group().bingo_card_post, group().bingo_wins_post, group().milestones_post) == ('ask', 'always', 'always', False)


def test_turning_games_on_and_off(bot):
    from app import app, db, Group
    import quizzes
    group = lambda: db.session.get(Group, 1)
    oz = Phone('oz', uid=9204).open('club-settings').press('Games')
    before = oz.chosen('Games')
    assert [label for label, _ in oz.options('Games')] == ['Puzzles', 'Question of the day', 'Trivia anytime', 'Bingo', 'Higher or lower', 'Who said it', 'Name the film',
                                                           'Guess from the reviews', 'Emoji plot', 'Challenges']
    oz.pick('Games', 'Question of the day', 'Name the film', 'Challenges')
    assert oz.words == 'Saved.' and '**On:** Question of the day, Name the film, Challenges\n**Off:** Puzzles, Trivia anytime, Bingo, Higher or lower,' in oz.text
    with app.app_context():
        g = group()
        assert (g.trivia_enabled, bool(g.trivia_anytime), bool(g.bingo_enabled), g.challenges_enabled) == (True, False, False, True)
        assert [k for k, on in quizzes.switches(g).items() if on] == ['still']
    assert fields(oz.press('Back').embed)['Games'] == 'Question of the day, Name the film, Challenges'
    oz.open('club-games').pick('Games')
    assert '**On:** nothing' in oz.text and before is not None
    a = ana().open('club-games')
    assert "The club's organizers and admins change this" in a.text and a.labels == ['Back', 'Home'] and 'Name the film' in a.text


def test_the_games_are_the_same_ones_on_the_site(ids):
    """One list (backend/game_switches.py), whichever end it's changed from."""
    import game_switches
    import quizzes
    from app import app, db, Group
    with app.app_context():
        g = db.session.get(Group, 1)
        assert set(game_switches.QUIZZES) == set(quizzes.GAMES) and all(len(r['about']) <= 100 for r in game_switches.rows(g))
        game_switches.choose(g, {'bingo_enabled': True, 'emoji': True, 'still': 'yes', 'name': 'Mine now', 'trivia_enabled': None})
        now = {r['key']: r['on'] for r in game_switches.rows(g)}
        assert now['bingo_enabled'] and now['emoji'] and not now['still'] and g.name != 'Mine now'


def test_the_site_and_the_bot_change_the_same_ones(ids):
    """One list of what there is to choose (backend/bot_posts.py), whichever end it's changed from."""
    import bot_posts
    import game_posts
    from app import app, db, Group
    with app.app_context():
        g = db.session.get(Group, 1)
        g.trivia_enabled = g.bingo_enabled = True
        g.recap_post = g.milestones_post = False
        g.trivia_post = g.bingo_wins_post = 'never'
        bot_posts.choose(g, {'recap_post': True, 'milestones_post': 'yes', 'trivia_post': 'sometimes', 'bingo_wins_post': 'ask', 'name': 'Mine now'})
        now = {r['key']: r['value'] for r in bot_posts.rows(g)}
        assert set(now) == {*bot_posts.SWITCHES, *game_posts.SETTINGS.values()}
        assert now['recap_post'] is True and now['milestones_post'] is False and now['trivia_post'] == now['bingo_wins_post'] == 'never'
        assert g.name != 'Mine now'                                                                   # only what's listed


def test_the_sites_page_of_them(ids):
    """GET /api/groups/<club>/bot-posts: the same rows, in three groups, for whoever runs the club. A game's are only there while it's on."""
    import bot_posts
    from app import app, db, Group
    with app.app_context():
        g = db.session.get(Group, 1)
        slug, g.trivia_enabled, g.bingo_enabled = g.slug, True, False
        db.session.commit()
        assert all(r['hint'] and len(r['about']) <= 100 and r['when'] in dict(bot_posts.WHENS) for r in bot_posts.rows(g))
    url = f'/api/groups/{slug}/bot-posts'
    page = client(ids['Oz']).get(url).json
    assert [(g['title'], [r['label'] for r in g['rows']]) for g in page['groups']] == [
        ('Every day', ["What's on tonight", 'Question of the day']), ('When something happens', ['New showtimes', 'Milestones', 'New stats', 'Quotes in the talk']),
        ('Every week and month', ['Monday digest', "The month's card"])]
    assert page['connected'] and client(ids['Ana']).get(url).status_code == 403
    with app.app_context():
        db.session.add(Group(name='No server', slug='no-server', bingo_enabled=True))
        db.session.commit()
        only = bot_posts.page(Group.query.filter_by(slug='no-server').one(), None)
    assert not only['connected'] and [r['key'] for g in only['groups'] for r in g['rows']] == ['digest_enabled']


def test_new_showtimes(bot):
    from app import app, db, Group
    oz = Phone('oz', uid=9204).open('new-shows')                                   # a screen of its own once: old buttons still lead to it
    assert oz.at == 'bot-posts' and oz.chosen('New showtimes') == []
    assert all(len(label) <= 100 for label, _ in oz.options('New showtimes'))
    oz.pick('New showtimes', 'afi', 'suns')
    assert oz.words == 'Saved.' and len(oz.chosen('New showtimes')) == 2 and 'New showtimes: **AFI, SUNS**' in oz.text
    with app.app_context():
        assert set(db.session.get(Group, 1).announce_enabled_theatres.split(',')) == {'afi', 'suns'}
    oz.pick('New showtimes')
    assert oz.chosen('New showtimes') == []
    assert ana().open('new-shows').labels == ['Back', 'Home']


def test_theatres_past_what_a_list_holds_stay_on(bot, monkeypatch):
    from features import alerts
    monkeypatch.setattr(alerts, 'LISTED', 1)
    client().post('/api/internal/club-settings', headers=H, json={'group_id': 1, 'is_admin': True, 'theatres': ['afi', 'suns']})
    oz = Phone('oz', uid=9204).open('bot-posts')
    [(_, first)] = oz.options('New showtimes')
    oz.pick('New showtimes', first)
    assert {'afi', 'suns'} <= set(client().get('/api/internal/alerts?group_id=1', headers=H).json['slugs'])


@pytest.mark.parametrize('what', [{'posts': {'recap_post': True}}, {'theatres': ['afi']}, {'games': {'bingo_enabled': True}}])
def test_the_backend_refuses_whoever_cant(ids, what):
    ask = lambda **who: client().post('/api/internal/club-settings', headers=H, json={'group_id': 1, **who, **what}).status_code
    assert ask(discord_user_id='9201') == 403                                                         # a member
    assert ask() == 400                                                                               # nobody named: no change
    assert ask(discord_user_id='9204') == 200 and ask(is_admin=True) == 200
    assert client().post('/api/internal/club-settings', json={'group_id': 1, 'is_admin': True, **what}).status_code == 403      # not the bot
    assert client().get('/api/internal/club-settings?group_id=99', headers=H).status_code == 404


# ─── The Monday digest ────────────────────────────────────────────────────────

def test_the_digest_seen_first_then_posted(bot, monkeypatch):
    from app import app, db, Group
    sent = []
    real = bot.api.post

    async def post(path, body=None, **k):
        sent.append((path, body))
        return await real(path, body, **k)
    monkeypatch.setattr(bot.api, 'post', post)
    oz = Phone('oz', uid=9204).open('club-settings').press('What the bot posts').press("This week's digest")
    assert oz.embed.title.startswith('This week at the movies') and oz.menu.private and oz.channel.up == []
    oz.press('Post it here')
    [up] = oz.channel.up
    assert up.said['embed'].title == oz.embed.title and up.said['content'] is None and 'From Oz' in up.text      # nobody tagged
    assert [b['watchlist_ids'] for p, b in sent if p.endswith('/digest/delivered')] == [[]]
    assert oz.words == 'Posted.' and 'See it' in oz.labels and 'Post it here' not in oz.labels
    sam = Phone('sam', uid=9299, manages=True, channel=oz.channel).open('digest').press('Post it here')            # twice in half an hour
    assert 'Oz posted this a little while ago' in sam.words and len(oz.channel.up) == 1
    assert len([p for p, _ in sent if p.endswith('/digest/delivered')]) == 1
    oz.press('Take it down')
    assert oz.channel.up == [] and 'Post it here' in oz.labels
    with app.app_context():
        db.session.get(Group, 1).digest_enabled = False
        db.session.commit()
    oz.press('Post it here')                                                                                     # turned off meanwhile
    assert 'is off in this club' in oz.words and oz.channel.up == []
    assert oz.labels[-3:] == ['What the bot posts', 'Back', 'Home'] and oz.embed.title.startswith('This week')     # it still shows


def test_a_member_cant_post_the_digest(bot):
    from features import menu
    a = ana().open('digest')
    assert 'organizers and admins change this' in a.text and 'Post it here' not in a.labels

    async def a_button():
        return menu.view_of([[menu.button('Sneak', 'digest-post')]])
    a.menu.said['view'] = asyncio.run(a_button())
    assert 'organizers and admins change this' in a.press('Sneak').words and a.channel.up == []


# ─── Nothing was lost with /announcements, /digest and /quote ─────────────────

def test_everything_the_old_commands_did_is_still_here(bot):
    from features import commands
    oz = Phone('oz', uid=9204)
    places = {'announcements show, enable, disable': ('new-shows', '[New showtimes: tick any theatre]'), 'digest preview, post': ('digest', 'Post it here'),
              'quote random': ('quotes', 'Another'), 'quote add': ('quotes', 'Add one'), 'quote find': ('quotes', 'Find')}
    for old, (screen, label) in places.items():
        assert label in oz.open(screen, show='me').labels, old
    for old in ('quote', 'announcements', 'digest'):
        assert not commands.exists(old) and '`/club`' in commands.moved(old)


def test_what_comes_up_each_day(bot):
    """The day's puzzle's games and order, and the question's kinds, from /club: the same as on the site."""
    from app import app, db, Group
    oz = Phone('oz', uid=9204).open('club-games').press('What comes up each day')
    assert "**The day's puzzle:** a game for each weekday." in oz.text and 'Monday: Deep cuts' in oz.text and 'Every kind comes up.' in oz.text
    assert oz.labels[:3] == ["[The day's puzzle: tick any]", '[Its order]', '[The question of the day: tick any]']
    assert [x for x, _ in oz.options("The day's puzzle: tick any")] == ['Deep cuts', 'Four reels', 'Ten in a row', 'The grid', 'Connect two films', 'Marquee', 'Timeline']
    oz.pick("The day's puzzle: tick any", 'The grid', 'Marquee', 'Timeline')
    assert oz.words == 'Saved.' and 'Left out: Deep cuts, Four reels, Ten in a row, Connect two films.' in oz.text
    oz.pick('Its order', 'Shuffled')
    assert 'shuffled, each game once' in oz.text and 'Monday:' not in oz.text
    oz.pick('The question of the day: tick any', 'Who directed it', 'Odd one out')
    assert 'Left out: ' in oz.text.split('question of the day:**')[1] and 'Two truths and a lie' in oz.text
    with app.app_context():
        import json
        said = json.loads(db.session.get(Group, 1).rotation_json)
        assert said['shuffled'] and set(said['puzzle']) == {'deep_cuts', 'four_reels', 'run', 'connect'} and 'odd' not in said['trivia']
    a = ana().open('rotation')
    assert a.labels[0] == 'Back' and 'organizer' in a.text.lower()                          # a member can look, and not change it


def test_the_films_it_has_rated(bot, ids):
    """Best first, ten at a time, with your own stars; in the channel, only what it has seen, and nobody's."""
    import json
    from datetime import date
    from app import app, db, Movie, Stub, StubPost
    a = ana().open('film-ranks')
    assert 'Nothing yet' in a.text and 'Post it here' not in a.labels
    with app.app_context():
        for i in range(12):
            db.session.add(Movie(title=f'Film {i:02d}', release_year='1985'))
            for who in ('Ana', 'Oz'):
                db.session.add(s := Stub(user_id=ids[who], title=f'Film {i:02d}', title_key=f'film {i:02d}', year=1985, seen_on=date(2026, 12, 1 + i), place='home', source='post', rating=5 - i * .25 // .5 / 2))
                db.session.flush()
                db.session.add(StubPost(message_id=f's{s.id}', group_id=1, stub_id=s.id, username=who.lower(), read_json=json.dumps({'rating': s.rating})))
        db.session.commit()
    a = ana().type(bot.club_cmd).press('Films, ranked')
    assert a.embed.title == "The club's films, ranked" and '**Film 00** 5.0 from 2 of you, you 5.0' in a.text and 'Film 11' not in a.text
    assert a.embed.footer.text == 'And 2 more'
    [post] = ana().open('film-ranks').channel.up                                                   # (it starts where the leaderboard does)
    assert '**Film 00** 5.0 from 2 of you' in post.text and ', you' not in post.text
    a.pick('Which places', '11 to 12')
    assert 'Film 11' in a.text and 'Film 00' not in a.text and a.embed.footer.text is None
    a.pick('Pick a film', next(label for label, *_ in a.options('Pick a film') if 'Film 11' in label))
    assert a.embed.title == 'Film 11' and 'The club: **2.5 from 2 of you**, number 11 of 12' in a.text
