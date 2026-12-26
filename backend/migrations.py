"""Bringing the database up to date on start: tables, ADD COLUMN migrations,
one-time backfills (each marked done in BotSetting), the theatres from the
scraper registry, and a fresh install's first admin. prepare_db() runs it all
— the server (entrypoint.sh, `python app.py`) and the scripts call it.
Moved out of app.py in the sprint wrap-up; app re-exports these names."""
import os
import re
from datetime import datetime

import quote_facts
from references import merge_same_films
from app import BotSetting, DiscordServerMember, HOME_GROUP_ID, Group, GroupMembership, Movie, Theatre, User, app, db


def _home_games_post_by_themselves():
    """The games' posts in the site's own club, once (Dec 2026): what was off goes up by itself from here on, and Ask first
    stays Ask first. Nothing from before: this month's card has had its day, and the wins so far are old news (the
    flag keeps when this ran: game_posts._news_since)."""
    import bingo
    if db.session.get(BotSetting, 'game_posts_home_done'):
        return
    playing = db.session.execute(db.text("SELECT bingo_card_post FROM 'group' WHERE id = :g AND bingo_enabled = 1"), {'g': HOME_GROUP_ID}).first()
    db.session.execute(db.text("UPDATE 'group' SET bingo_wins_post = 'always', " + ', '.join(
        f"{c} = CASE WHEN {c} = 'ask' THEN 'ask' ELSE 'always' END" for c in ('trivia_post', 'bingo_card_post')) + ' WHERE id = :g'), {'g': HOME_GROUP_ID})
    if playing and playing[0] not in ('ask', 'always'):
        db.session.execute(db.text("INSERT OR IGNORE INTO game_post (group_id, kind, ref, status, created_at) "
                                   "VALUES (:g, 'bingo_card', :month, 'expired', CURRENT_TIMESTAMP)"), {'g': HOME_GROUP_ID, 'month': bingo.month_of()})
    db.session.add(BotSetting(key='game_posts_home_done', value=datetime.utcnow().isoformat() if playing else '1'))
    db.session.commit()


def migrate():
    """Idempotent migrations for SQLite (ADD COLUMN only)."""
    stmts = [
        "ALTER TABLE user ADD COLUMN bio TEXT DEFAULT ''",
        "ALTER TABLE user ADD COLUMN favorite_genres TEXT DEFAULT ''",
        "ALTER TABLE user ADD COLUMN taste_public BOOLEAN DEFAULT 0",
        # Sign-in: what a browser's session must carry; invites are emailed links that expire
        "ALTER TABLE user ADD COLUMN session_key VARCHAR(32)",
        "ALTER TABLE login_token ADD COLUMN group_id INTEGER REFERENCES 'group'(id)",
        "ALTER TABLE login_token ADD COLUMN created_by INTEGER REFERENCES user(id)",
        "ALTER TABLE 'group' ADD COLUMN trivia_post VARCHAR(8) DEFAULT 'never'",
        "ALTER TABLE 'group' ADD COLUMN bingo_card_post VARCHAR(8) DEFAULT 'never'",
        "ALTER TABLE 'group' ADD COLUMN bingo_wins_post VARCHAR(8) DEFAULT 'never'",
        "ALTER TABLE movie ADD COLUMN original_language VARCHAR(8)",
        "ALTER TABLE movie ADD COLUMN details_refreshed_at DATETIME",
        # R15: home bingo — diary entries fill film squares
        "ALTER TABLE 'group' ADD COLUMN bingo_home BOOLEAN DEFAULT 0",
        "ALTER TABLE 'group' ADD COLUMN digest_enabled BOOLEAN DEFAULT 0",
        "ALTER TABLE notification ADD COLUMN cleared_at DATETIME",
        # Cities: theatres, clubs, people and saved searches know theirs (all DC so far)
        "ALTER TABLE theatre ADD COLUMN city VARCHAR(20) DEFAULT 'dc'",
        "ALTER TABLE theatre ADD COLUMN area VARCHAR(30)",
        "ALTER TABLE 'group' ADD COLUMN city VARCHAR(20) DEFAULT 'dc'",
        "ALTER TABLE user ADD COLUMN city VARCHAR(20)",
        "ALTER TABLE saved_search ADD COLUMN city VARCHAR(20)",
        "ALTER TABLE letterboxd_entry ADD COLUMN genres TEXT",
        "ALTER TABLE member_edit ADD COLUMN stub_id INTEGER",
        "ALTER TABLE letterboxd_entry ADD COLUMN runtime INTEGER",
        "ALTER TABLE letterboxd_entry ADD COLUMN details_at DATETIME",
        # Polls: answers live or all at once, and a voting deadline; each live answer posted in Discord
        "ALTER TABLE poll ADD COLUMN live_discord VARCHAR(6) DEFAULT 'both'",
        "ALTER TABLE poll ADD COLUMN rules_json TEXT",
        "ALTER TABLE poll ADD COLUMN reveal VARCHAR(8) DEFAULT 'final'",
        "ALTER TABLE poll ADD COLUMN closes_at DATETIME",
        # Challenges: the club's switches
        "ALTER TABLE 'group' ADD COLUMN challenges_enabled BOOLEAN DEFAULT 0",
        "ALTER TABLE 'group' ADD COLUMN challenge_max_stake INTEGER DEFAULT 10",
        "ALTER TABLE 'group' ADD COLUMN challenge_backing BOOLEAN DEFAULT 1",
        # Tournaments: a challenge can be one of a tournament's matches; scouting can roast you (or not)
        "ALTER TABLE user ADD COLUMN roastable BOOLEAN DEFAULT 1",
        "ALTER TABLE user ADD COLUMN stats_shown BOOLEAN DEFAULT 1",
        "ALTER TABLE challenge ADD COLUMN tournament_id INTEGER",
        # R15: trivia difficulty and sources (film_pool.py)
        "ALTER TABLE trivia_question ADD COLUMN difficulty VARCHAR(8)",
        "ALTER TABLE trivia_question ADD COLUMN tmdb_id INTEGER",
        "ALTER TABLE trivia_question ADD COLUMN shape VARCHAR(10)",
        "ALTER TABLE trivia_question ADD COLUMN show_json TEXT",
        "ALTER TABLE 'group' ADD COLUMN trivia_source VARCHAR(8) DEFAULT 'both'",
        "ALTER TABLE 'group' ADD COLUMN quizzes_json TEXT",
        "ALTER TABLE 'group' ADD COLUMN show_json TEXT",
        "ALTER TABLE 'group' ADD COLUMN emoji_approval BOOLEAN DEFAULT 0",
        "ALTER TABLE discord_post ADD COLUMN channel_id VARCHAR(30)",
        "ALTER TABLE user ADD COLUMN letterboxd_clues BOOLEAN DEFAULT 1",
        "ALTER TABLE letterboxd_entry ADD COLUMN review TEXT",
        "ALTER TABLE letterboxd_entry ADD COLUMN language VARCHAR(8)",
        # The feed is read again each time, not only once (Dec 2026)
        "ALTER TABLE letterboxd_entry ADD COLUMN liked BOOLEAN",
        "ALTER TABLE letterboxd_entry ADD COLUMN spoilers BOOLEAN",
        "ALTER TABLE letterboxd_entry ADD COLUMN taken_back VARCHAR(40)",
        "ALTER TABLE user ADD COLUMN letterboxd_past_at DATETIME",
        "ALTER TABLE pool_film DROP COLUMN overview",        # TMDB's plots: the Emoji plot game has OMDb's (Dec 2026)
        "ALTER TABLE quote ADD COLUMN year INTEGER",
        "ALTER TABLE movie ADD COLUMN tmdb_fields TEXT",
        "ALTER TABLE stub ADD COLUMN poster_of INTEGER",
        "ALTER TABLE film_facts ADD COLUMN genres TEXT",
        "ALTER TABLE film_facts ADD COLUMN imdb_id VARCHAR(20)",
        "ALTER TABLE film_facts ADD COLUMN missing_at DATETIME",
        "ALTER TABLE film_facts ADD COLUMN revenue BIGINT",
        "ALTER TABLE film_facts ADD COLUMN budget BIGINT",
        "ALTER TABLE film_facts ADD COLUMN audience FLOAT",
        "ALTER TABLE film_facts ADD COLUMN votes INTEGER",
        "ALTER TABLE film_facts ADD COLUMN keywords_json TEXT",
        "ALTER TABLE film_facts ADD COLUMN posters_json TEXT",
        "ALTER TABLE film_facts ADD COLUMN also_json TEXT",
        "ALTER TABLE trivia_question ADD COLUMN skipped BOOLEAN NOT NULL DEFAULT 0",
        "ALTER TABLE film_facts ADD COLUMN asked_for INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE film_facts ADD COLUMN critics INTEGER",
        "ALTER TABLE film_facts ADD COLUMN oscars INTEGER",
        "ALTER TABLE film_facts ADD COLUMN scores_at DATETIME",
        "ALTER TABLE movie ADD COLUMN year_until DATETIME",
        "ALTER TABLE movie ADD COLUMN tmdb_was INTEGER",
        "ALTER TABLE user ADD COLUMN avatar_url TEXT",
        "ALTER TABLE movie ADD COLUMN genres TEXT DEFAULT ''",
        "ALTER TABLE rsvp ADD COLUMN group_id INTEGER REFERENCES 'group'(id)",
        "ALTER TABLE 'group' ADD COLUMN theatres TEXT DEFAULT ''",
        "ALTER TABLE 'group' ADD COLUMN announce_muted_theatres TEXT DEFAULT ''",
        # TMDB / OMDb enrichment columns
        "ALTER TABLE movie ADD COLUMN tmdb_id INTEGER",
        "ALTER TABLE movie ADD COLUMN imdb_id VARCHAR(20)",
        "ALTER TABLE movie ADD COLUMN backdrop_url VARCHAR(500)",
        "ALTER TABLE movie ADD COLUMN tagline VARCHAR(500)",
        "ALTER TABLE movie ADD COLUMN vote_average FLOAT",
        "ALTER TABLE movie ADD COLUMN content_rating VARCHAR(10)",
        "ALTER TABLE movie ADD COLUMN cast_json TEXT",
        "ALTER TABLE movie ADD COLUMN crew_json TEXT",
        "ALTER TABLE movie ADD COLUMN awards VARCHAR(500)",
        "ALTER TABLE movie ADD COLUMN ratings_json TEXT",
        "ALTER TABLE movie ADD COLUMN trailer_key VARCHAR(50)",
        # Scraper platform / multi-theatre columns
        "ALTER TABLE theatre ADD COLUMN short_name VARCHAR(20)",
        "ALTER TABLE theatre ADD COLUMN is_active BOOLEAN DEFAULT 1",
        "ALTER TABLE showtime ADD COLUMN is_cancelled BOOLEAN DEFAULT 0",
        "ALTER TABLE movie ADD COLUMN title_normalized VARCHAR(220)",
        # Discord account linking
        "ALTER TABLE user ADD COLUMN discord_user_id VARCHAR(30)",
        "ALTER TABLE user ADD COLUMN discord_link_code VARCHAR(12)",
        "ALTER TABLE user ADD COLUMN discord_link_code_expires DATETIME",
        "ALTER TABLE user ADD COLUMN letterboxd_username VARCHAR(60)",
        # Catalog cleanup: lookup retry throttle, per-screening format/event labels
        "ALTER TABLE movie ADD COLUMN enrich_attempted_at DATETIME",
        "ALTER TABLE showtime ADD COLUMN format_label VARCHAR(60)",
        "ALTER TABLE showtime ADD COLUMN event_label VARCHAR(200)",
        # Opt-in Discord drop alerts (empty = all off)
        "ALTER TABLE 'group' ADD COLUMN announce_enabled_theatres VARCHAR(400) DEFAULT ''",
        # Discord-first accounts
        "ALTER TABLE user ADD COLUMN discord_username VARCHAR(40)",
        # Feed: when an RSVP last changed, when a poll was scored
        "ALTER TABLE rsvp ADD COLUMN updated_at DATETIME",
        "ALTER TABLE poll ADD COLUMN scored_at DATETIME",
        # Discussion threads mirrored with Discord
        "ALTER TABLE message ADD COLUMN source VARCHAR(12)",
        "ALTER TABLE message ADD COLUMN discord_message_id VARCHAR(30)",
        # R3d: choose what goes to Discord
        "ALTER TABLE user ADD COLUMN share_prefs TEXT",
        "ALTER TABLE message ADD COLUMN to_discord BOOLEAN",
        # R5b: guest profiles
        "ALTER TABLE user ADD COLUMN is_guest BOOLEAN DEFAULT 0",
        "ALTER TABLE user ADD COLUMN last_seen_at DATETIME",
        "ALTER TABLE user ADD COLUMN guest_ip_hash VARCHAR(64)",
        "ALTER TABLE login_token ADD COLUMN guest_user_id INTEGER",
        # R6b: pictures
        "ALTER TABLE user ADD COLUMN avatar_emoji VARCHAR(16)",
        "ALTER TABLE user ADD COLUMN avatar_kind VARCHAR(10)",
        "ALTER TABLE user ADD COLUMN discord_avatar_url TEXT",
        "ALTER TABLE 'group' ADD COLUMN photo_url VARCHAR(200)",
        "ALTER TABLE 'group' ADD COLUMN emoji VARCHAR(16)",
        "ALTER TABLE 'group' ADD COLUMN short_name VARCHAR(12)",
        "ALTER TABLE 'group' ADD COLUMN trivia_enabled BOOLEAN DEFAULT 0",
        "ALTER TABLE 'group' ADD COLUMN trivia_discord BOOLEAN DEFAULT 0",
        "ALTER TABLE 'group' ADD COLUMN trivia_anytime BOOLEAN DEFAULT 0",
        "ALTER TABLE 'group' ADD COLUMN bingo_enabled BOOLEAN DEFAULT 0",
        "ALTER TABLE user ADD COLUMN letterboxd_sync BOOLEAN DEFAULT 0",
        "ALTER TABLE user ADD COLUMN letterboxd_checkin VARCHAR(10) DEFAULT 'ask'",
        "ALTER TABLE user ADD COLUMN letterboxd_ratings BOOLEAN DEFAULT 0",
        "ALTER TABLE user ADD COLUMN letterboxd_synced_at DATETIME",
        "ALTER TABLE 'group' ADD COLUMN notes_enabled BOOLEAN DEFAULT 0",
        "ALTER TABLE user ADD COLUMN tour_seen_at DATETIME",
        "ALTER TABLE user ADD COLUMN tours_json TEXT",              # 7f: page tours
        # R7a: theatre maps, calendar subscriptions
        "ALTER TABLE theatre ADD COLUMN latitude FLOAT",
        "ALTER TABLE theatre ADD COLUMN longitude FLOAT",
        "ALTER TABLE user ADD COLUMN calendar_token VARCHAR(64)",
        "CREATE UNIQUE INDEX IF NOT EXISTS ux_user_calendar_token ON user (calendar_token)",
        "ALTER TABLE group_membership ADD COLUMN calendar_token VARCHAR(64)",
        "ALTER TABLE group_membership ADD COLUMN removed_at DATETIME",
        "ALTER TABLE group_membership ADD COLUMN left_at DATETIME",
        # A club admin's changes to a member (member_edits.py)
        "ALTER TABLE group_membership ADD COLUMN club_name VARCHAR(40)",
        "ALTER TABLE game_post ADD COLUMN channel_id VARCHAR(30)",
        "ALTER TABLE user ADD COLUMN letterboxd_club_id INTEGER REFERENCES 'group'(id)",
        "CREATE UNIQUE INDEX IF NOT EXISTS ux_membership_calendar_token ON group_membership (calendar_token)",
        # Members' invite links, and what became of a request to join (joining.py)
        "ALTER TABLE 'group' ADD COLUMN member_links BOOLEAN DEFAULT 1",
        "ALTER TABLE 'group' ADD COLUMN guest_links BOOLEAN DEFAULT 1",
        "ALTER TABLE 'group' ADD COLUMN lobby BOOLEAN DEFAULT 0",
        "ALTER TABLE discord_server_member ADD COLUMN pending BOOLEAN DEFAULT 0",
        "ALTER TABLE group_membership ADD COLUMN join_token VARCHAR(64)",
        "CREATE UNIQUE INDEX IF NOT EXISTS ux_membership_join_token ON group_membership (join_token)",
        "ALTER TABLE group_membership ADD COLUMN asked_at DATETIME",
        "ALTER TABLE group_membership ADD COLUMN invited_by INTEGER REFERENCES user(id)",
        "ALTER TABLE group_membership ADD COLUMN ignored_at DATETIME",
        "ALTER TABLE group_membership ADD COLUMN refused_at DATETIME",
        "ALTER TABLE login_token ADD COLUMN join_token VARCHAR(64)",
        "ALTER TABLE group_membership ADD COLUMN removed_discord_id VARCHAR(30)",
        "UPDATE group_membership SET removed_discord_id = (SELECT discord_user_id FROM user WHERE user.id = group_membership.user_id) "
        "WHERE removed_at IS NOT NULL AND removed_discord_id IS NULL",
        # R8: alerts
        "ALTER TABLE user ADD COLUMN notify_prefs TEXT",
        "ALTER TABLE user ADD COLUMN gone_at DATETIME",
        "ALTER TABLE stub ADD COLUMN twin INTEGER NOT NULL DEFAULT 0",
        # Phase 8: a show gone from the venue's site is off sale (likely sold out), not cancelled
        "ALTER TABLE showtime ADD COLUMN off_sale_at DATETIME",
        "ALTER TABLE scrape_run ADD COLUMN off_sale_showtimes INTEGER DEFAULT 0",
        # Letterboxd watchlist import
        "ALTER TABLE watchlist ADD COLUMN source VARCHAR(12)",
        "ALTER TABLE user ADD COLUMN letterboxd_watch_on BOOLEAN DEFAULT 0",
        "ALTER TABLE user ADD COLUMN letterboxd_watch_alerts BOOLEAN",
        "ALTER TABLE user ADD COLUMN letterboxd_watch_imported_at DATETIME",
        # The bot in other servers: quotes added in a club's server show only there
        "ALTER TABLE quote ADD COLUMN group_id INTEGER REFERENCES 'group'(id)",
    ]
    for sql in stmts:
        try:
            db.session.execute(db.text(sql))
        except Exception:
            pass  # column already exists
    db.session.commit()
    # R6a.1: the digest's watchlist mentions became a choice. Members already
    # on Discord keep being mentioned for what's on their lists today.
    try:
        db.session.execute(db.text("ALTER TABLE watchlist ADD COLUMN share_discord BOOLEAN"))
        db.session.execute(db.text(
            "UPDATE watchlist SET share_discord = 1 WHERE user_id IN "
            "(SELECT id FROM user WHERE discord_user_id IS NOT NULL)"))
        db.session.commit()
    except Exception:
        db.session.rollback()   # already added
    # Opt-in notifications (Oct 2026): digest pings were turned on for every
    # Discord member in R6a.1 and for every film added there; clear those so each
    # person is asked. A "No" stays, and so does "Always" chosen in settings.
    if not db.session.get(BotSetting, 'optin_reset_done'):
        db.session.execute(db.text("UPDATE watchlist SET share_discord = NULL WHERE share_discord = 1"))
        db.session.add(BotSetting(key='optin_reset_done', value='1'))
        db.session.commit()
    db.session.execute(db.text("UPDATE rsvp SET updated_at = created_at WHERE updated_at IS NULL"))
    # Pictures so far all came from Discord: remember them as such.
    db.session.execute(db.text("UPDATE user SET discord_avatar_url = avatar_url WHERE discord_avatar_url IS NULL "
                               "AND avatar_url LIKE 'https://cdn.discordapp.com/%'"))
    db.session.commit()
    # A film with no venue label yet: its title is one the scraper may see again.
    db.session.execute(db.text("INSERT OR IGNORE INTO movie_alias (title, movie_id) SELECT title, id FROM movie "
                               "WHERE id NOT IN (SELECT movie_id FROM movie_alias)"))
    db.session.commit()
    _titles_out_of_capitals()
    _migrate_poll_vote_ranked_constraint()
    _migrate_trivia_slots()
    __import__('taste').migrate_legacy_genres()
    # Films refreshed before the marker existed: done if OMDb clearly answered (it gave ratings).
    if not db.session.get(BotSetting, 'details_marker_backfilled'):
        db.session.execute(db.text("UPDATE movie SET details_refreshed_at = CURRENT_TIMESTAMP WHERE details_refreshed_at IS NULL "
                                   "AND original_language IS NOT NULL AND ratings_json IS NOT NULL"))
        db.session.add(BotSetting(key='details_marker_backfilled', value='1'))
        db.session.commit()
    # How many votes are behind a film's score (Dec 2026): the pool has that for its own films, so only the others are asked about again (film_facts.WANTS).
    if not db.session.get(BotSetting, 'votes_from_pool'):
        db.session.execute(db.text("UPDATE film_facts SET asked_for = 3, votes = (SELECT vote_count FROM pool_film WHERE pool_film.tmdb_id = film_facts.tmdb_id) "
                                   "WHERE asked_for = 2 AND tmdb_id IN (SELECT tmdb_id FROM pool_film WHERE vote_count IS NOT NULL)"))
        db.session.add(BotSetting(key='votes_from_pool', value='1'))
        db.session.commit()
    # A film whose year is one off TMDB's was put down as having no poster there (Dec 2026): those are looked for once more (stubs.fill_posters).
    if not db.session.get(BotSetting, 'posters_a_year_off'):
        db.session.execute(db.text("UPDATE stub SET poster_url = NULL, poster_of = NULL WHERE poster_url = ''"))
        db.session.add(BotSetting(key='posters_a_year_off', value='1'))
        db.session.commit()
    # Films people type about or photograph count in the site's own club from the
    # start (Dec 2026); any other club's admin turns it on.
    try:
        db.session.execute(db.text("ALTER TABLE 'group' ADD COLUMN count_posts BOOLEAN DEFAULT 0"))
        db.session.execute(db.text("UPDATE 'group' SET count_posts = 1 WHERE id = :g"), {'g': HOME_GROUP_ID})
        db.session.commit()
    except Exception:
        db.session.rollback()   # already added
    # So are Tonight, milestones, the month's card and new stats (Dec 2026). Each step on its own, so one
    # that's interrupted is finished the next time.
    for column in ('tonight_post', 'milestones_post', 'recap_post', 'stats_post', 'puzzle_enabled'):
        try:
            db.session.execute(db.text(f"ALTER TABLE 'group' ADD COLUMN {column} BOOLEAN DEFAULT 0"))
            db.session.commit()
        except Exception:
            db.session.rollback()   # already added
    try:                                                      # what comes up each day (rotation.py)
        db.session.execute(db.text("ALTER TABLE 'group' ADD COLUMN rotation_json TEXT"))
        db.session.commit()
    except Exception:
        db.session.rollback()   # already added
    for done, on in (('club_news_home_done', 'tonight_post = 1, milestones_post = 1'), ('recap_home_done', 'recap_post = 1'),
                     ('stats_home_done', 'stats_post = 1'), ('puzzle_home_done', 'puzzle_enabled = 1')):
        if not db.session.get(BotSetting, done):
            db.session.execute(db.text(f"UPDATE 'group' SET {on} WHERE id = :g"), {'g': HOME_GROUP_ID})
            db.session.add(BotSetting(key=done, value='1'))
            db.session.commit()
    _home_games_post_by_themselves()
    # The quotes it drops into the talk were always on: every club keeps them until an organizer turns them off (Dec 2026).
    try:
        db.session.execute(db.text("ALTER TABLE 'group' ADD COLUMN quote_replies BOOLEAN DEFAULT 1"))
        db.session.commit()
    except Exception:
        db.session.rollback()   # already added
    # Whether CinemaBot's AI answers in a club: it does, everywhere, until somebody turns it off (Dec 2026).
    try:
        db.session.execute(db.text("ALTER TABLE 'group' ADD COLUMN chat_off_until DATETIME"))
        db.session.commit()
    except Exception:
        db.session.rollback()   # already added
    try:
        db.session.execute(db.text("ALTER TABLE 'group' ADD COLUMN chat_off_by VARCHAR(30)"))
        db.session.commit()
    except Exception:
        db.session.rollback()   # already added
    # SEO (Oct 2026): with the site open to search engines, the Discord
    # server's club becomes invite-only — not listed on the Clubs page, and
    # strangers can't ask to join (an admin can change it in Club settings).
    if not db.session.get(BotSetting, 'discord_club_private_done'):
        db.session.execute(db.text("UPDATE 'group' SET is_public = 0 WHERE id = :g"), {'g': HOME_GROUP_ID})
        db.session.add(BotSetting(key='discord_club_private_done', value='1'))
        db.session.commit()
    # Phase 8: until now a show gone from a venue's site was marked cancelled
    # (hidden, RSVPs dropped). No venue we scrape ever said "cancelled", so
    # every one of those was off sale — usually sold out. Bring them back as that.
    if not db.session.get(BotSetting, 'off_sale_backfill_done'):
        db.session.execute(db.text("UPDATE showtime SET off_sale_at = CURRENT_TIMESTAMP, is_sold_out = 1, "
                                   "is_cancelled = 0 WHERE is_cancelled = 1"))
        db.session.add(BotSetting(key='off_sale_backfill_done', value='1'))
        db.session.commit()
    # R14: "post the question of the day in Discord" (a yes/no) is now Always.
    db.session.execute(db.text("UPDATE 'group' SET trivia_post = 'always' WHERE trivia_discord = 1"))
    db.session.execute(db.text("UPDATE 'group' SET trivia_discord = 0 WHERE trivia_discord = 1"))
    db.session.commit()
    # Invites wait for the person's yes ('invited'; 'pending' is asking to join),
    # and their links expire: the ones sent before that did neither, so they stop
    # working (signing up with the same email finds the invite).
    db.session.execute(db.text("UPDATE group_membership SET status = 'invited' WHERE status = 'pending' "
                               "AND user_id IN (SELECT id FROM user WHERE is_active = 0)"))
    db.session.execute(db.text("UPDATE user SET invite_token = NULL WHERE invite_token IS NOT NULL"))
    # Accounts nobody has signed in to yet get their session key now: no cookie from before opens them.
    db.session.execute(db.text("UPDATE user SET session_key = lower(hex(randomblob(16))) WHERE is_active = 0 AND session_key IS NULL"))
    db.session.commit()
    _migrate_user_email_nullable()
    _backfill_title_normalized()
    _migrate_server_members()
    _one_personal_plan()
    _two_films_of_one_title()
    _index_lookups()
    # Cities: every theatre's city and area come from the scraper registry
    # (seed_theatres keeps them current; this fills them in before it runs).
    from scrapers import THEATRE_REGISTRY
    for cfg in THEATRE_REGISTRY:
        db.session.execute(db.text("UPDATE theatre SET city = :c, area = :a WHERE slug = :s AND area IS NULL"),
                           {'c': cfg.city, 'a': cfg.area, 's': cfg.slug})
    db.session.commit()
    # The Monday digest became a club setting: the home club had it all along.
    if not db.session.get(BotSetting, 'digest_setting_done'):
        db.session.execute(db.text("UPDATE 'group' SET digest_enabled = 1 WHERE id = :g"), {'g': HOME_GROUP_ID})
        db.session.add(BotSetting(key='digest_setting_done', value='1'))
        db.session.commit()
    # The bot in other servers: quotes members added so far were added in the
    # home server, so they're the home club's; the original list stays shared.
    if not db.session.get(BotSetting, 'quotes_per_club_done'):
        db.session.execute(db.text("UPDATE quote SET group_id = :g WHERE added_by IS NOT NULL AND group_id IS NULL"),
                           {'g': HOME_GROUP_ID})
        db.session.add(BotSetting(key='quotes_per_club_done', value='1'))
        db.session.commit()
    _two_quotes_put_right()
    quote_facts.put_right()
    _codirectors_looked_up()


def _index_lookups():
    """Every index the models name, in a database made before they did (after
    the rebuilds above: a rebuilt table loses its own)."""
    for table in db.metadata.sorted_tables:
        for index in table.indexes:
            index.create(db.session.connection(), checkfirst=True)
    db.session.commit()


def _one_personal_plan():
    """A personal plan (an RSVP in no club) is one per screening; the table's own
    rule doesn't see that, since no club never equals no club. Of two, the one
    changed last stays (the first made, if neither was: that's the one the site showed)."""
    db.session.execute(db.text(
        "DELETE FROM rsvp WHERE id IN (SELECT id FROM (SELECT id, ROW_NUMBER() OVER (PARTITION BY user_id, showtime_id "
        "ORDER BY COALESCE(updated_at, created_at) DESC, id) AS n FROM rsvp WHERE group_id IS NULL) WHERE n > 1)"))
    db.session.execute(db.text("CREATE UNIQUE INDEX IF NOT EXISTS ux_rsvp_personal ON rsvp (user_id, showtime_id) WHERE group_id IS NULL"))
    db.session.commit()


def _migrate_server_members():
    """discord_server_member was one server's list (keyed by Discord id); now
    it's per server. Rebuild it once, keeping today's rows as the home
    server's (guild None until the bot reports its id)."""
    cols = [r[1] for r in db.session.execute(db.text("PRAGMA table_info(discord_server_member)"))]
    if not cols or 'guild_id' in cols:
        return
    _backup_sqlite('pre-server-members')
    db.session.execute(db.text("ALTER TABLE discord_server_member RENAME TO discord_server_member_old"))
    db.session.commit()
    DiscordServerMember.__table__.create(db.engine)
    db.session.execute(db.text("INSERT INTO discord_server_member (guild_id, discord_user_id, seen_at) "
                               "SELECT NULL, discord_user_id, seen_at FROM discord_server_member_old"))
    db.session.execute(db.text("DROP TABLE discord_server_member_old"))
    db.session.commit()


def _backup_sqlite(suffix):
    """Consistent copy of the SQLite file next to it (VACUUM INTO also captures
    WAL contents). Returns the path, or None when not on a SQLite file."""
    path = db.engine.url.database
    if db.engine.url.get_backend_name() != 'sqlite' or not path or path == ':memory:':
        return None
    target = f"{path}.{suffix}.bak"
    if os.path.exists(target):
        return target
    con = db.engine.raw_connection()
    try:
        con.isolation_level = None
        con.execute("VACUUM INTO ?", (target,))
    finally:
        con.close()
    print(f'Database backed up to {target}')
    return target


def _migrate_user_email_nullable():
    """Discord-only accounts have no email, so user.email must allow NULL.
    SQLite can't relax NOT NULL in place: rebuild the table from its own stored
    definition (column order and every added column preserved), after backing
    up the database. Also enforce one account per Discord user — the column was
    added with ALTER TABLE, which can't add its UNIQUE constraint."""
    row = db.session.execute(db.text(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='user'")).fetchone()
    if row and row[0] and re.search(r'\bemail VARCHAR\(120\) NOT NULL', row[0]):
        _backup_sqlite('pre-discord-accounts')
        new_sql = re.sub(r'\bemail VARCHAR\(120\) NOT NULL', 'email VARCHAR(120)', row[0], count=1)
        new_sql = re.sub(r'^CREATE TABLE "?user"?', 'CREATE TABLE user_new', new_sql, count=1)
        db.session.execute(db.text("DROP TABLE IF EXISTS user_new"))
        db.session.execute(db.text(new_sql))
        db.session.execute(db.text("INSERT INTO user_new SELECT * FROM user"))
        db.session.execute(db.text("DROP TABLE user"))
        db.session.execute(db.text("ALTER TABLE user_new RENAME TO user"))
        db.session.commit()
        print('Migrated user.email to allow Discord-only accounts')

    dupes = db.session.execute(db.text(
        "SELECT discord_user_id FROM user WHERE discord_user_id IS NOT NULL "
        "GROUP BY discord_user_id HAVING COUNT(*) > 1")).fetchall()
    if dupes:
        print(f'Not adding the unique Discord index: duplicate ids {[d[0] for d in dupes]}')
    else:
        db.session.execute(db.text(
            "CREATE UNIQUE INDEX IF NOT EXISTS ux_user_discord_user_id ON user (discord_user_id)"))
        db.session.commit()


def _titles_out_of_capitals():
    """Once (Dec 2026): films titled the way a theatre lists them ("THE APARTMENT") get
    their title as people write it. The theatre's own spelling stays a venue label (so
    the scraper still knows it, and it can be put back from there), and the database is
    copied first. No copy, no change: the next start tries again."""
    if db.session.get(BotSetting, 'titles_out_of_capitals_done'):
        return
    import backup
    from app import MovieAlias, PoolFilm
    from scrapers.base import nice_title, normalize_title
    tmdb = dict(db.session.query(PoolFilm.tmdb_id, PoolFilm.title))
    labels = {title for title, in db.session.query(MovieAlias.title)}
    nicer = [(m, title) for m in Movie.query.all() if (title := nice_title(m.title, tmdb.get(m.tmdb_id))[:200]) != m.title]
    if nicer and backup.folder() and not backup.save('before-update'):
        return
    for m, title in nicer:
        if m.title not in labels:
            db.session.add(MovieAlias(title=m.title, movie_id=m.id))
            labels.add(m.title)
        m.title, m.title_normalized = title, normalize_title(title)
    db.session.add(BotSetting(key='titles_out_of_capitals_done', value='1'))
    db.session.commit()


WATERMARK = ('Look at that subtle off-white coloring. The tasteful thickness of it. Oh my God, it even has a watermark.',
             'American Psycho', 'Patrick Bateman')
KLAATU = ('Klaatu barada nikto.', 'The Day the Earth Stood Still', 'Klaatu')
OFFER = ("I'm gonna make him an offer he can't refuse.", 'The Godfather')


def _two_quotes_put_right():
    """Once (Dec 2026): a missing comma in the bot's list had run two of its quotes together, and the Godfather's
    offer is Vito's line, not Michael's. Only rows still exactly as the list had them change (one that's
    been edited or removed is somebody's choice), and no line is added that's there already, removed ones
    included. The database is copied first, where
    copies are kept (BACKUP_DIR); if that fails nothing changes, and the next start tries again."""
    if db.session.get(BotSetting, 'two_quotes_put_right_done'):
        return
    import backup
    from app import Quote, _utcnow_naive
    ours = lambda text, movie, who: Quote.query.filter_by(text=text, movie=movie, character=who, group_id=None, added_by=None,
                                                         deleted_at=None).all()
    merged = ours(WATERMARK[0] + KLAATU[0], *KLAATU[1:])
    offers = ours(*OFFER, 'Michael Corleone')
    if (merged or offers) and backup.folder() and not backup.save('before-update'):
        return
    for q in merged:
        there = {text.lower() for text, in db.session.query(Quote.text)}
        missing = [line for line in (KLAATU, WATERMARK) if line[0].lower() not in there]
        if not missing:                                     # both are there on their own: this one can go
            q.deleted_at = _utcnow_naive()
            continue
        q.text, q.movie, q.character = missing[0]
        for text, movie, who in missing[1:]:
            db.session.add(Quote(text=text, movie=movie, character=who))
    for q in offers:
        q.character = 'Vito Corleone'
    db.session.add(BotSetting(key='two_quotes_put_right_done', value='1'))
    db.session.commit()
    print(f'Quotes put right: {len(merged)} run together, {len(offers)} given to the wrong Corleone')


def _codirectors_looked_up():
    """Once (Dec 2026): TMDB's films kept only their first director, so a co-director could be offered as a wrong
    answer. The ones looked up so far are looked up again, each the next time a question needs it."""
    if db.session.get(BotSetting, 'codirectors_done'):
        return
    db.session.execute(db.text('UPDATE pool_film SET details_at = NULL WHERE director IS NOT NULL'))
    db.session.add(BotSetting(key='codirectors_done', value='1'))
    db.session.commit()


def _backfill_title_normalized():
    """One-time fill of movie.title_normalized for rows created before the column existed."""
    from scrapers.base import normalize_title
    movies = Movie.query.filter(Movie.title_normalized.is_(None)).all()
    for m in movies:
        m.title_normalized = normalize_title(m.title)
    if movies:
        db.session.commit()


def _migrate_poll_vote_ranked_constraint():
    """Recreate poll_vote with UNIQUE(category_id, user_id, rank) to support ranked voting."""
    import re
    row = db.session.execute(db.text(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='poll_vote'"
    )).fetchone()
    if not row or not row[0]:
        return
    create_sql = row[0].lower()
    # Check if there's a UNIQUE constraint on (category_id, user_id) without rank
    needs_migration = False
    for match in re.finditer(r'unique\s*\(([^)]+)\)', create_sql):
        cols = [c.strip() for c in match.group(1).split(',')]
        if 'category_id' in cols and 'user_id' in cols and 'rank' not in cols:
            needs_migration = True
            break
    if not needs_migration:
        return
    db.session.execute(db.text("DROP TABLE IF EXISTS poll_vote_new"))
    db.session.execute(db.text("""
        CREATE TABLE poll_vote_new (
            id INTEGER PRIMARY KEY,
            category_id INTEGER NOT NULL REFERENCES poll_category(id),
            user_id INTEGER NOT NULL REFERENCES user(id),
            option_id INTEGER NOT NULL REFERENCES poll_option(id),
            confidence INTEGER DEFAULT 1,
            rank INTEGER,
            created_at DATETIME,
            UNIQUE (category_id, user_id, rank)
        )
    """))
    db.session.execute(db.text("INSERT OR IGNORE INTO poll_vote_new SELECT * FROM poll_vote"))
    db.session.execute(db.text("DROP TABLE poll_vote"))
    db.session.execute(db.text("ALTER TABLE poll_vote_new RENAME TO poll_vote"))
    db.session.commit()


def _migrate_trivia_slots():
    """R10d first kept one question per club per day; anytime questions need
    UNIQUE(group_id, day, slot). Rebuild an older trivia_question, keeping its
    rows as the club's daily questions."""
    cols = [r[1] for r in db.session.execute(db.text("PRAGMA table_info(trivia_question)"))]
    if not cols or 'slot' in cols:
        return
    db.session.execute(db.text("DROP TABLE IF EXISTS trivia_question_new"))
    db.session.execute(db.text("""
        CREATE TABLE trivia_question_new (
            id INTEGER PRIMARY KEY,
            group_id INTEGER NOT NULL REFERENCES 'group'(id),
            day DATE NOT NULL,
            slot VARCHAR(30) NOT NULL DEFAULT 'daily',
            asked_by INTEGER REFERENCES user(id),
            kind VARCHAR(20) NOT NULL,
            prompt TEXT NOT NULL,
            options_json TEXT NOT NULL,
            answer INTEGER NOT NULL,
            movie_id INTEGER REFERENCES movie(id),
            ref VARCHAR(200),
            discord_message_id VARCHAR(30),
            created_at DATETIME,
            difficulty VARCHAR(8),
            tmdb_id INTEGER,
            shape VARCHAR(10),
            show_json TEXT,
            skipped BOOLEAN NOT NULL DEFAULT 0,
            UNIQUE (group_id, day, slot)
        )
    """))
    db.session.execute(db.text("""
        INSERT INTO trivia_question_new (id, group_id, day, slot, kind, prompt, options_json, answer, movie_id, ref,
                                         discord_message_id, created_at)
        SELECT id, group_id, day, 'daily', kind, prompt, options_json, answer, movie_id, ref, discord_message_id, created_at
        FROM trivia_question"""))
    db.session.execute(db.text("DROP TABLE trivia_question"))
    db.session.execute(db.text("ALTER TABLE trivia_question_new RENAME TO trivia_question"))
    db.session.commit()


def _two_films_of_one_title():
    """A person had one film of a title a day; an original and its remake can be two (Stub.twin). What a table is unique by can only be
    changed by making it again: all in one go, so it's the old one or the new one whatever happens, and never without a copy first. If
    it can't be done now the site goes on with one a day (stubs._one_a_day), and the next start tries again."""
    import sqlite3
    from sqlalchemy.schema import CreateIndex, CreateTable
    import backup
    from app import Stub
    db.session.commit()
    path = db.engine.url.database
    if db.engine.url.get_backend_name() != 'sqlite' or not path or path == ':memory:':
        return
    con = sqlite3.connect(path, timeout=60, isolation_level=None)
    try:
        made = (con.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'stub'").fetchone() or [None])[0]
        if not made or re.search(r'UNIQUE\s*\([^)]*\btwin\b', made):
            return
        if backup.folder() and not backup.save('before-update'):
            print('An original and its remake on one day: not yet, since the database could not be copied first', flush=True)
            return
        table, have = Stub.__table__, [r[1] for r in con.execute('PRAGMA table_info(stub)')]
        if unknown := set(have) - set(table.columns.keys()):
            raise RuntimeError(f"columns it doesn't know: {', '.join(sorted(unknown))}")
        cols = ', '.join(have)
        con.execute('BEGIN IMMEDIATE')
        con.execute('DROP TABLE IF EXISTS stub_new')
        con.execute(str(CreateTable(table).compile(db.engine)).strip().replace('CREATE TABLE stub ', 'CREATE TABLE stub_new ', 1))
        con.execute(f'INSERT INTO stub_new ({cols}) SELECT {cols} FROM stub')
        before, after = (con.execute(f'SELECT count(*), coalesce(sum(id), 0) FROM {t}').fetchone() for t in ('stub', 'stub_new'))
        if before != after:
            raise RuntimeError(f'the new table has {after[0]} films, and the old one {before[0]}')
        con.execute('DROP TABLE stub')
        con.execute('ALTER TABLE stub_new RENAME TO stub')
        for i in table.indexes:
            con.execute(str(CreateIndex(i).compile(db.engine)))
        con.execute('COMMIT')
    except Exception as e:                                     # the old table's as it was, and works
        if con.in_transaction:
            con.execute('ROLLBACK')
        print(f'An original and its remake on one day: not yet ({e})', flush=True)
    finally:
        con.close()


def seed_theatres():
    """Upsert theatres from the scraper registry; deactivate ones no longer registered
    (e.g. the closed E Street Cinema) without deleting their showtime history."""
    from scrapers import THEATRE_REGISTRY
    from scrapers.sync import service_ready

    registry_slugs = set()
    for cfg in THEATRE_REGISTRY:
        registry_slugs.add(cfg.slug)
        theatre = Theatre.query.filter_by(slug=cfg.slug).first()
        if not theatre:
            theatre = Theatre(slug=cfg.slug)
            db.session.add(theatre)
        theatre.name = cfg.name
        theatre.short_name = cfg.short_name
        theatre.address = cfg.address
        theatre.website = cfg.website
        theatre.color = cfg.color
        theatre.is_active = cfg.enabled and (not cfg.needs or service_ready(cfg.needs))   # AMC: once its key works
        theatre.city, theatre.area = cfg.city, cfg.area
        theatre.latitude, theatre.longitude = cfg.lat, cfg.lon

    for theatre in Theatre.query.all():
        if theatre.slug not in registry_slugs:
            theatre.is_active = False

    db.session.commit()


def prepare_db():
    """Bring the database up to date — tables, migrations, theatres, the first
    admin. Every way in runs it: the server (entrypoint.sh, `python app.py`)
    and the scripts (scraper.py, backfill_enrichment.py), so a script run
    against a database the new code hasn't started on yet doesn't fail on a
    missing column. Safe to run any number of times."""
    with app.app_context():
        db.create_all()
        migrate()
        try:
            merge_same_films()
        except Exception as e:                             # the site starts all the same; the next scrape tries again
            db.session.rollback()
            print(f'Merging repeated films failed: {type(e).__name__}: {e}', flush=True)
        seed_theatres()
        seed_admin()
    import leaving
    leaving.again()                                        # (if a backup from before somebody left was put back)


def seed_admin():
    """A fresh install's first admin and default club, from ADMIN_EMAIL (and
    ADMIN_NAME) in the environment; without them there's nothing to seed."""
    email = os.environ.get('ADMIN_EMAIL', '').strip().lower()
    if not email:
        return
    user = User.query.filter_by(email=email).first()
    if not user and GroupMembership.query.filter_by(role='admin', status='active').first():
        return                                             # it's been set up, and they've deleted their account since
    if not user:
        user = User(
            email=email,
            name=os.environ.get('ADMIN_NAME', '').strip() or 'Admin',
            avatar_color='#e8a838',
            is_active=True,
        )
        db.session.add(user)
        db.session.flush()

    # Seed the default group
    slug = 'motion-picture-hate-and-derision-society'
    group = Group.query.filter_by(slug=slug).first()
    if not group:
        group = Group(
            name='Motion Picture Hate and Derision Society',
            slug=slug,
            description='',
            created_by=user.id,
            is_public=False,                 # the Discord server's club: invite-only
        )
        db.session.add(group)
        db.session.flush()

    # Ensure admin membership exists
    existing_membership = GroupMembership.query.filter_by(user_id=user.id, group_id=group.id).first()
    if not existing_membership:
        membership = GroupMembership(user_id=user.id, group_id=group.id, role='admin', status='active')
        db.session.add(membership)

    db.session.commit()
    # (A one-time backfill that moved club-less RSVPs into this group used to
    # run here on every start. Club-less RSVPs are now people's private
    # personal plans (R5b) and must never be moved: removed in R5c.)
