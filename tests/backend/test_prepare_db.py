"""Every way in brings the database up to date (Oct 2026): the server and
the scripts run prepare_db(), so a scrape or backfill against a database the
new code hasn't started on yet doesn't fail on a missing column."""
import sqlite3


def test_prepare_db_adds_whats_missing_and_is_safe_to_rerun():
    from app import app, db, prepare_db
    from helpers import setup_db
    setup_db()
    with app.app_context():
        path = db.engine.url.database
        db.session.remove()
        db.engine.dispose()
    con = sqlite3.connect(path)
    con.execute('ALTER TABLE movie DROP COLUMN original_language')         # as if from before R13
    con.commit()
    con.close()
    prepare_db()
    prepare_db()
    with app.app_context():
        cols = {r[1] for r in db.session.execute(db.text('PRAGMA table_info(movie)'))}
    assert 'original_language' in cols


def test_a_start_that_was_cut_short_is_finished_the_next_time():
    """The home club's own posts start on, even if the first start got no further than one of the columns.
    After that they're its admins' to turn off."""
    from app import app, db, BotSetting, Group, HOME_GROUP_ID, migrate
    from helpers import setup_db
    setup_db()
    mine = ('tonight_post', 'milestones_post', 'stats_post', 'recap_post')
    on = lambda: [getattr(db.session.get(Group, HOME_GROUP_ID), k) for k in mine]
    with app.app_context():
        for column in ('milestones_post', 'stats_post'):
            db.session.execute(db.text(f"ALTER TABLE 'group' DROP COLUMN {column}"))
        db.session.execute(db.text("UPDATE 'group' SET tonight_post = 0"))
        BotSetting.query.filter(BotSetting.key.in_(('club_news_home_done', 'recap_home_done', 'stats_home_done'))).delete()
        db.session.commit()
        migrate()
        assert on() == [True] * 4
        assert not any(g.stats_post for g in Group.query if g.id != HOME_GROUP_ID)
        db.session.get(Group, HOME_GROUP_ID).tonight_post = False
        db.session.commit()
        migrate()
        assert on() == [False, True, True, True]
        db.session.get(Group, HOME_GROUP_ID).stats_post = False
        db.session.commit()
        migrate()
        assert on() == [False, True, False, True]


def test_the_home_clubs_games_post_by_themselves_once():
    """Whatever was off goes up by itself from here on, Ask first stays that way, and other clubs choose for themselves."""
    from app import app, db, BotSetting, Group, HOME_GROUP_ID, migrate
    from helpers import setup_db
    setup_db()
    home = lambda: db.session.get(Group, HOME_GROUP_ID)
    posts = lambda g: (g.trivia_post, g.bingo_card_post, g.bingo_wins_post)
    with app.app_context():
        assert posts(home()) == ('always',) * 3                                            # a new site's, too
        db.session.add(Group(name='Another club', slug='another-club'))
        home().trivia_post, home().bingo_card_post, home().bingo_wins_post = 'ask', 'never', 'never'
        BotSetting.query.filter_by(key='game_posts_home_done').delete()
        db.session.commit()
        migrate()
        assert posts(home()) == ('ask', 'always', 'always')
        assert posts(Group.query.filter_by(slug='another-club').one()) == ('never',) * 3
        home().bingo_wins_post = 'never'
        db.session.commit()
        migrate()
        assert posts(home()) == ('ask', 'always', 'never')                                 # it's theirs to turn off


def test_a_month_already_under_way_isnt_posted_by_the_update():
    """The card's been out since the 1st: the next month's is the first to go up by itself. One waiting for an OK still waits."""
    import bingo
    from app import app, db, BotSetting, GamePost, Group, HOME_GROUP_ID, migrate
    from helpers import setup_db

    def after(card_post, waiting=False):
        setup_db()
        with app.app_context():
            g = db.session.get(Group, HOME_GROUP_ID)
            g.bingo_enabled, g.bingo_card_post = True, card_post
            GamePost.query.delete()
            if waiting:
                db.session.add(GamePost(group_id=g.id, kind='bingo_card', ref=bingo.month_of(), status='waiting'))
            BotSetting.query.filter_by(key='game_posts_home_done').delete()
            db.session.commit()
            migrate()
            migrate()
            return [(p.ref, p.status) for p in GamePost.query.filter_by(kind='bingo_card')]
    assert after('never') == [(bingo.month_of(), 'expired')]
    assert after('ask', waiting=True) == [(bingo.month_of(), 'waiting')]
    assert after('always') == []                                                          # on already: tick() has it in hand


def test_every_club_keeps_its_quotes_until_it_turns_them_off():
    """The bot always dropped quotes into the talk: the switch for it starts on for the clubs there are, once."""
    from app import app, db, Group, migrate
    from helpers import setup_db
    setup_db()
    with app.app_context():
        db.session.add(Group(name='Another club', slug='another-club'))
        db.session.commit()
        db.session.execute(db.text("ALTER TABLE 'group' DROP COLUMN quote_replies"))
        db.session.commit()
        migrate()
        assert {g.quote_replies for g in Group.query} == {True}
        Group.query.filter_by(slug='another-club').one().quote_replies = False
        db.session.commit()
        migrate()
        assert Group.query.filter_by(slug='another-club').one().quote_replies is False


def test_the_scripts_prepare_the_database_first(monkeypatch):
    import app as A
    import backfill_enrichment as B
    calls = []
    monkeypatch.setattr(B, 'prepare_db', lambda: calls.append('backfill'))
    monkeypatch.setattr(B, 'consolidate_catalog', lambda: {'retitled': 0, 'merged': 0, 'labelled': 0})
    monkeypatch.setattr(B, 'lookup_unmatched', lambda force=False: None)
    monkeypatch.setattr('sys.argv', ['backfill_enrichment.py'])
    B.main()
    assert calls == ['backfill']
    src = open(A.__file__.replace('app.py', 'scraper.py')).read()
    assert 'prepare_db()' in src and open(A.__file__.replace('app.py', 'entrypoint.sh')).read().count('prepare_db()') == 1


def test_the_indexes_reach_a_database_from_before(tmp_path):
    """The live database gets them on its next start, not only new ones; and a
    plan stored twice (possible before the rule) becomes one, the latest."""
    from datetime import datetime
    from app import app, db, Movie, RSVP, Showtime, Theatre, User, migrate, prepare_db
    from helpers import setup_db
    setup_db()
    want = {'ix_showtime_start_time', 'ix_showtime_movie_id', 'ix_rsvp_showtime_id', 'ix_attendance_showtime_id',
            'ix_message_showtime_id', 'ix_poll_option_category_id', 'ix_movie_tmdb_id', 'ux_rsvp_personal'}
    have = lambda: {r[0] for r in db.session.execute(db.text("SELECT name FROM sqlite_master WHERE type = 'index'"))}
    with app.app_context():
        assert want <= have()
        for name in want:
            db.session.execute(db.text(f'DROP INDEX {name}'))
        u, m = User(name='Twice', email='twice@db.test', is_active=True), Movie(title='TWICE')
        db.session.add_all([u, m, Movie(title='TWICE: A SUNDAY SPECIAL', tmdb_id=5), Movie(title='TWICE IN 35MM', tmdb_id=5)])
        db.session.flush()
        s = Showtime(movie_id=m.id, theatre_id=Theatre.query.first().id, start_time=datetime(2026, 12, 30, 19))
        db.session.add(s)
        db.session.flush()
        v = User(name='Double tap', email='tap@db.test', is_active=True)
        db.session.add(v)
        db.session.flush()
        day = lambda n: datetime(2026, 12, n)
        db.session.add_all([RSVP(user_id=u.id, showtime_id=s.id, status=x, updated_at=day(d)) for x, d in (('not_going', 20), ('going', 1))]
                           + [RSVP(user_id=v.id, showtime_id=s.id, status=x, updated_at=day(1)) for x in ('maybe', 'going')])
        db.session.commit()
    prepare_db()
    with app.app_context():
        assert want <= have()
        kept = lambda name: [r.status for r in RSVP.query.join(User).filter(User.name == name)]
        assert kept('Twice') == ['not_going'] and kept('Double tap') == ['maybe']       # changed last; else the one the site showed
        assert [x.title for x in Movie.query.filter_by(tmdb_id=5)] == ['TWICE IN 35MM']        # one film again


def test_a_film_merge_that_fails_doesnt_stop_the_site(monkeypatch, capsys):
    import migrations
    monkeypatch.setattr(migrations, 'merge_same_films', lambda: 1 / 0)
    migrations.prepare_db()
    assert 'Merging repeated films failed: ZeroDivisionError' in capsys.readouterr().out
