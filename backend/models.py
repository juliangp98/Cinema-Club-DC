"""The database: every table, as a SQLAlchemy model (R9b: split out of
app.py, which re-exports them, so `from app import User` still works)."""
import json
import secrets

from sqlalchemy.ext.hybrid import hybrid_property

import app as core
import club_names
import poll_rules
import cities
import places
from app import (datetime, db, timezone)


# ─── Models ───────────────────────────────────────────────────────────────────

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    # None for Discord-only accounts: created automatically the first time a
    # server member uses a personal bot command, or by "Sign in with Discord".
    email = db.Column(db.String(120), unique=True, nullable=True)
    own_name = db.Column('name', db.String(100), nullable=False)      # shown as `name`, below
    avatar_color = db.Column(db.String(20), default='#e8a838')
    # The picture shown for you (R6b): avatar_kind is your choice — 'photo'
    # (an upload: avatar_url), 'emoji', 'initials' or 'discord'; None means you
    # haven't chosen, so your Discord picture shows if you have one.
    avatar_url = db.Column(db.Text)
    avatar_emoji = db.Column(db.String(16))
    avatar_kind = db.Column(db.String(10))
    discord_avatar_url = db.Column(db.Text)        # your Discord picture, for "use my Discord picture"
    bio = db.Column(db.Text, default='')
    favorite_genres = db.Column(db.Text, default='')   # before R13; moved to TasteItem (taste.py), unused
    invite_token = db.Column(db.String(64), unique=True)   # unused: invites are LoginTokens now (they expire)
    is_active = db.Column(db.Boolean, default=False)
    # What a signed-in browser's cookie must carry besides the id (app.signed_in):
    # a deleted account's id is used again, its key isn't. None: an account from
    # before keys (its cookies have none either).
    session_key = db.Column(db.String(32), default=lambda: secrets.token_hex(16))
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    discord_user_id = db.Column(db.String(30), unique=True)
    discord_username = db.Column(db.String(40))   # @handle, for display
    # R3d: what to do with your site actions in Discord, per kind:
    # {"rsvp"|"poll"|"comment": "ask"|"always"|"never"} (missing = ask)
    share_prefs = db.Column(db.Text)
    gone_at = db.Column(db.DateTime)                 # they deleted their account: nothing of them is left in this row (leaving.py)
    # R5b: a guest profile — made automatically on a visitor's first RSVP,
    # watchlist add or reaction; private to them until they keep it.
    is_guest = db.Column(db.Boolean, default=False)
    last_seen_at = db.Column(db.DateTime)           # guests: for idle expiry
    guest_ip_hash = db.Column(db.String(64), index=True)   # guests: creation cap (a hash, not the address)
    calendar_token = db.Column(db.String(64), unique=True)   # R7a: your calendar subscription link
    discord_link_code = db.Column(db.String(12))
    discord_link_code_expires = db.Column(db.DateTime)
    letterboxd_username = db.Column(db.String(60))
    # Letterboxd diary sync (R10f), off until you connect it: what a diary
    # entry matching a screening you were going to does ('ask' | 'always' |
    # 'never'), and whether your ratings show with your check-ins.
    letterboxd_sync = db.Column(db.Boolean, default=False)
    letterboxd_checkin = db.Column(db.String(10), default='ask')
    letterboxd_ratings = db.Column(db.Boolean, default=False)
    letterboxd_clues = db.Column(db.Boolean, default=True)    # R15: diary reviews may be quiz clues (unnamed)
    letterboxd_synced_at = db.Column(db.DateTime)
    # Set: a club's admin connected it (member_edits.py), and it counts in that
    # club only, until they say it's theirs. None: they connected it themselves.
    # (use_alter: a club points at who made it too, and tables are made in an order.)
    letterboxd_club_id = db.Column(db.Integer, db.ForeignKey('group.id', use_alter=True, name='fk_user_letterboxd_club'))
    # Your Letterboxd watchlist, brought in from Letterboxd's export (an upload,
    # not a sync): on?, whether its films alert you like your site watchlist
    # (None = not asked yet), and when it was last imported.
    letterboxd_watch_on = db.Column(db.Boolean, default=False)
    letterboxd_watch_alerts = db.Column(db.Boolean)
    letterboxd_watch_imported_at = db.Column(db.DateTime)
    letterboxd_past_at = db.Column(db.DateTime)              # when they last brought in their whole history (letterboxd_export.py)
    # Your city (cities.py) when you're not in a club's: chosen in the top
    # bar's city menu; None until then (the browser's time zone guesses).
    city = db.Column(db.String(20))
    tour_seen_at = db.Column(db.DateTime)    # R11: the welcome tour, shown once (replay any time)
    tours_json = db.Column(db.Text)          # not used any more (page tours open only when asked for)
    # R13: show your taste (favorite genres, films, people…) on your profile to
    # people in your clubs. Off by default; recommendations use it either way.
    taste_public = db.Column(db.Boolean, default=False)
    # Challenge scouting (scout.py): members may see your movie habits next to
    # theirs, and get a roast of them. On by default; off: only the numbers.
    roastable = db.Column(db.Boolean, default=True)
    # Your page may say what your films add up to (tidbits.of_person), from the ones your clubs can see.
    stats_shown = db.Column(db.Boolean, default=True)
    # R8: where your alerts reach you and which ones you get (see notify.py);
    # JSON of only what you changed — the rest follows your account's defaults.
    notify_prefs = db.Column(db.Text)
    rsvps = db.relationship('RSVP', backref='user', lazy=True)

    @hybrid_property
    def name(self):
        """What they go by here: in a club, the name its admin gave them, if any."""
        return club_names.of(self)

    @name.setter
    def name(self, value):
        self.own_name = value

    @name.expression
    def name(cls):
        return cls.own_name

    def to_dict(self):
        return {
            'id': self.id,
            'email': self.email,
            'name': self.name,
            'avatar_color': self.avatar_color,
            'avatar_url': self.avatar_url,
            'avatar_emoji': self.avatar_emoji,
            'avatar_kind': self.avatar_kind or ('discord' if self.avatar_url else 'initials'),
            'discord_avatar_url': self.discord_avatar_url,
            'bio': self.bio or '',
            'discord_linked': bool(self.discord_user_id),
            'city': cities.clean(self.city),               # chosen in the city menu (None: not yet)
            'discord_username': self.discord_username or '',
            'discord_only': self.email is None,
            'letterboxd_username': self.letterboxd_username or '',
            'letterboxd_connected': bool(self.letterboxd_sync),      # diary sync on (R10f)
            'share_prefs': core.share_prefs(self),
            'is_guest': bool(self.is_guest),
            **({'gone': True} if self.gone_at else {}),
            'tour_seen': self.tour_seen_at is not None,
            'taste_public': bool(self.taste_public),
            'roastable': self.roastable is not False,
            'stats_shown': self.stats_shown is not False,
        }

    def own_dict(self):
        """What you get about yourself: with the clubs whose Discord server you're in."""
        return {**self.to_dict(), 'discord_clubs': core.discord_clubs(self)}

    # What other members see: no email (unless they're an admin of a club you
    # share), and none of your private settings.
    PRIVATE = ('email', 'share_prefs', 'discord_avatar_url', 'avatar_kind', 'tour_seen', 'taste_public',
               'roastable', 'stats_shown')

    def public_dict(self, with_email=False, clubs=None):
        """`clubs`: the clubs this is being shown in. Letterboxd that one club's
        admin connected shows only there."""
        d = {k: v for k, v in self.to_dict().items() if k not in self.PRIVATE}
        if __import__('links').hides(self):                  # asked by somebody who isn't in a club with them (links.py, lobbies.py)
            return {**d, **{k: '' for k in ('bio', 'discord_username', 'letterboxd_username')}, 'no_page': True, 'avatar_url': None, 'avatar_emoji': None,
                    'city': None, 'discord_linked': False, 'letterboxd_connected': False}
        if self.is_guest:                                    # (a guest has no page)
            d['no_page'] = True
        if self.letterboxd_club_id and self.letterboxd_club_id not in (clubs or ()):
            d.update(letterboxd_username='', letterboxd_connected=False)
        if with_email:
            d['email'] = self.email
        return d


class LoginToken(db.Model):
    """A one-time emailed link: signing in, confirming an account, or a club's
    invite (group_id, created_by: the admin who sent it). Only a SHA-256 hash
    of the token is stored, so a leaked database can't be used to sign in. Rows
    are also what the email limits count."""
    id = db.Column(db.Integer, primary_key=True)
    token_hash = db.Column(db.String(64), unique=True, nullable=False)
    email = db.Column(db.String(120), nullable=False, index=True)
    purpose = db.Column(db.String(10), nullable=False)  # 'login' | 'signup' | 'invite' | 'discord' | 'delete'
    name = db.Column(db.String(100))                    # display name, for signups
    request_ip = db.Column(db.String(64), index=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    expires_at = db.Column(db.DateTime, nullable=False)
    used_at = db.Column(db.DateTime)
    guest_user_id = db.Column(db.Integer)           # R5b: the guest who asked for it (kept on redeem)
    join_token = db.Column(db.String(64))           # signing in to ask to join a club: whose invite link it was (joining.py)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'))      # invites
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'))


class Group(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    slug = db.Column(db.String(50), unique=True, nullable=False)
    description = db.Column(db.Text, default='')
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'))
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    is_public = db.Column(db.Boolean, default=True)
    theatres = db.Column(db.String(200), default='')  # comma-separated theatre slugs
    city = db.Column(db.String(20), default='dc')     # its home city (cities.py): theatres, clock
    # Theatres whose new-showtime drops the bot announces in Discord (opt-in:
    # empty means none — new showtimes reach people through the weekly digest).
    # Doesn't affect the calendar or commands.
    announce_enabled_theatres = db.Column(db.String(400), default='')
    # Superseded by announce_enabled_theatres (alerts are now opt-in); kept
    # only because SQLite can't drop columns.
    announce_muted_theatres = db.Column(db.String(400), default='')
    # Its picture (R6b): a photo, or an emoji; short_name is what the top bar
    # shows when there's no room for the name (initials if blank).
    photo_url = db.Column(db.String(200))
    emoji = db.Column(db.String(16))
    short_name = db.Column(db.String(12))
    # Trivia (R10d), all off until a club admin turns it on: the question of
    # the day (trivia_enabled), posting it in Discord (trivia_discord, its own
    # yes), and extra questions whenever members ask (trivia_anytime).
    trivia_enabled = db.Column(db.Boolean, default=False)
    trivia_discord = db.Column(db.Boolean, default=False)      # before R14; moved to trivia_post, unused
    trivia_anytime = db.Column(db.Boolean, default=False)
    # Repertory bingo (R10e): a monthly card for the club, off until an admin turns it on.
    bingo_enabled = db.Column(db.Boolean, default=False)
    bingo_home = db.Column(db.Boolean, default=False)       # R15: Letterboxd diaries fill film squares
    trivia_source = db.Column(db.String(8), default='both')  # R15: local | tmdb | both (film_pool.SOURCES)
    puzzle_enabled = db.Column(db.Boolean, default=False)    # the puzzles (puzzles.py): the day's, on Play and with the question of the day's post, and any of them any time
    rotation_json = db.Column(db.Text)                       # what comes up each day: what's left out of the day's puzzle and question, and the puzzle's order (rotation.py)
    quizzes_json = db.Column(db.Text)                        # R15: {game: on} — each quiz game's switch (quizzes.GAMES)
    emoji_approval = db.Column(db.Boolean, default=False)    # Emoji plot: only puzzles an organizer or admin said yes to (emoji_plots.py)
    # Challenges (challenges.py): off to start; the most each player can stake; whether others may back players
    challenges_enabled = db.Column(db.Boolean, default=False)
    challenge_max_stake = db.Column(db.Integer, default=10)
    challenge_backing = db.Column(db.Boolean, default=True)
    # R14: what the games post in the club's Discord (game_posts.py), each its
    # own choice, all off by default: the question of the day and the month's
    # card 'never' | 'ask' (an admin OKs it first) | 'always'; wins 'never' | 'always'.
    trivia_post = db.Column(db.String(8), default='never')
    bingo_card_post = db.Column(db.String(8), default='never')
    bingo_wins_post = db.Column(db.String(8), default='never')
    # Screening notes (R10f): tags about the screening itself, off until an admin turns them on.
    notes_enabled = db.Column(db.Boolean, default=False)
    # Films people type about or post photos of in the club's channel count (stubs.py). Photos go to the AI.
    count_posts = db.Column(db.Boolean, default=False)
    # What the bot says there on its own: what's on tonight, milestones, the month's card (club_news.py).
    tonight_post = db.Column(db.Boolean, default=False)
    milestones_post = db.Column(db.Boolean, default=False)
    recap_post = db.Column(db.Boolean, default=False)
    stats_post = db.Column(db.Boolean, default=False)        # …and somebody's films adding up to something new (stat_news.py)
    # …and the quotes it drops into the talk there (quote_replies.py): the one that's on until an organizer turns it off
    quote_replies = db.Column(db.Boolean, default=True)
    chat_off_until = db.Column(db.DateTime)                  # CinemaBot's AI doesn't answer here till then (UTC); None: it does (bot_talk.py)
    chat_off_by = db.Column(db.String(30))                   # …who asked for that, on Discord, so they can take it back; None: whoever runs the club
    show_json = db.Column(db.Text)                           # {kind: me | channel}: where the bot's answers start (showing.py)
    # The Monday digest: in the Feed and the bell, and in the club's Discord
    # server. Off for new clubs; on for the home club, which always had it.
    digest_enabled = db.Column(db.Boolean, default=False)
    # Members can invite people, each with a link of their own (joining.py). On to start: nobody's in without a yes.
    member_links = db.Column(db.Boolean, default=True)
    # A link to one of its polls, challenges or tournaments lets somebody with no account, or not in the club, take part with a name (links.py)
    guest_links = db.Column(db.Boolean, default=True)
    # Not a club: where the polls and challenges somebody starts without one are kept (lobbies.py)
    lobby = db.Column(db.Boolean, default=False)
    memberships = db.relationship('GroupMembership', backref='group', lazy=True)

    def to_dict(self, include_members=False, with_email=False):
        d = {
            'id': self.id,
            'name': self.name,
            'slug': self.slug,
            'description': self.description or '',
            'is_public': self.is_public,
            'member_links': self.member_links is not False, 'guest_links': self.guest_links is not False,
            'theatres': sorted(places.club_slugs(self)),     # (none picked yet: all of its city's, and that's what it says)
            'city': self.city or cities.DEFAULT_CITY,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'member_count': sum(1 for m in self.memberships if m.status == 'active'),
            'photo_url': self.photo_url,
            'emoji': self.emoji,
            'short_name': self.short_name or '',
            'discord': core.discord_group(self.id),        # the club's Discord server's group
            'is_home': self.id == core.HOME_GROUP_ID,      # the site's own club: it can't be deleted
            'trivia': {'enabled': bool(self.trivia_enabled), 'anytime': bool(self.trivia_anytime),
                       'post': self.trivia_post or 'never', 'source': self.trivia_source or 'both'},
            'bingo': {'enabled': bool(self.bingo_enabled), 'card_post': self.bingo_card_post or 'never',
                      'wins_post': self.bingo_wins_post or 'never', 'home': bool(self.bingo_home)},
            'notes': {'enabled': bool(self.notes_enabled)}, 'puzzle_enabled': bool(self.puzzle_enabled),
            'count_posts': bool(self.count_posts),
            'tonight_post': bool(self.tonight_post), 'milestones_post': bool(self.milestones_post), 'stats_post': bool(self.stats_post),
            'recap_post': bool(self.recap_post),
            'quote_replies': self.quote_replies is not False, 'bot_chat': __import__('bot_talk').state(self),
            'show': __import__('showing').places_for(self),
            'digest': {'enabled': bool(self.digest_enabled)},
            'quizzes': __import__('quizzes').switches(self), 'emoji_approval': bool(self.emoji_approval),
            'challenges': {'enabled': bool(self.challenges_enabled), 'max_stake': self.challenge_max_stake or 10,
                           'backing': self.challenge_backing is not False},
            'announce_theatres': __import__('bot_posts').announced(self),      # 7g: whose new showtimes the bot posts in #movies
        }
        if include_members:
            d['members'] = [m.to_dict(with_email) for m in self.memberships if m.status == 'active']
        return d


class GroupMembership(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), nullable=False, index=True)
    role = db.Column(db.String(20), default='member')  # see ROLE_RANK: viewer, member, organizer, admin
    # 'active' · 'pending': asked to join · 'invited': hasn't said yes · 'removed': they left, or an admin took them out
    # · 'refused': asked, and was told no (or took back a request that was being ignored), and was never in
    # · 'lobby': one of the people in a lobby, which isn't a club: whatever asks who's active in one doesn't see them (lobbies.py)
    status = db.Column(db.String(20), default='active')
    joined_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    calendar_token = db.Column(db.String(64), unique=True)   # R7a: this member's club-plans link
    removed_at = db.Column(db.DateTime)                      # an admin took them out: only an admin lets them back in
    removed_discord_id = db.Column(db.String(30))            # …and who they were on Discord then: another site account isn't a way back in either
    left_at = db.Column(db.DateTime)                         # they left: somebody who runs the club has to say yes to them again
    club_name = db.Column(db.String(40))                     # what they go by in this club, if an admin set it (club_names.py)
    # Asking to join (joining.py): their own link to invite people with, and about their own request, when they last
    # asked, who asked them along, and whether it's being ignored or was a no.
    join_token = db.Column(db.String(64), unique=True)
    asked_at = db.Column(db.DateTime)
    invited_by = db.Column(db.Integer, db.ForeignKey('user.id'))
    ignored_at = db.Column(db.DateTime)
    refused_at = db.Column(db.DateTime)
    user = db.relationship('User', foreign_keys=[user_id], lazy=True)
    inviter = db.relationship('User', foreign_keys=[invited_by], lazy=True)
    __table_args__ = (db.UniqueConstraint('user_id', 'group_id'),)

    @db.validates('status')
    def _back_in(self, _, status):
        if status == 'active':
            self.removed_at = self.removed_discord_id = self.left_at = None
        else:
            self.join_token = None                           # their link stops with them
        if status in ('active', 'invited'):                  # whatever was said to an earlier request, the club wants them now
            self.ignored_at = self.refused_at = None
        return status

    @db.validates('role')
    def _looks_on(self, _, role):
        if role == 'viewer':
            self.join_token = None                           # they're there to look on: no link
        return role

    @property
    def is_out(self):
        """They left, or were taken out, and aren't back (whether or not they've asked): being in the club's
        Discord server doesn't count for them."""
        return self.status != 'active' and bool(self.status == core.REMOVED or self.removed_at or self.left_at)

    def leave(self, taken_out=False):
        """They left, or an admin took them out. It stays on record, or using the bot in the club's server would
        put them straight back in. Read-only stays read-only: that was an admin's to say."""
        self.status, self.role, self.calendar_token = core.REMOVED, 'viewer' if self.role == 'viewer' else 'member', None
        if taken_out:
            self.removed_at, self.removed_discord_id = datetime.utcnow(), self.user.discord_user_id if self.user else None
        else:
            self.left_at = datetime.utcnow()

    def end(self):
        """A request or an invite came to nothing: the row goes. Somebody who was in before stays on record as out,
        and a request that was ignored or refused as that, or asking once more would start it over."""
        if self.is_out:
            self.status = core.REMOVED
        elif self.ignored_at or self.refused_at:
            self.status = core.REFUSED
        else:
            db.session.delete(self)

    def to_dict(self, with_email=False):
        """A membership as other members see it; emails only for club admins.
        Someone invited is only the address the invite went to: who that is
        stays theirs until they say yes."""
        person = self.user.public_dict(with_email, clubs=(self.group_id,)) if self.user else None
        if person and self.status == 'invited':
            person = {'id': None, 'name': self.user.email if with_email else 'Invited'}
        return {
            'id': self.id,
            'user': person,
            'role': self.role,
            'status': self.status,
            'club_name': self.club_name,
            'joined_at': self.joined_at.isoformat() if self.joined_at else None,
            **({'was_removed': True} if self.removed_at else {'left_before': True} if self.left_at else {}),      # shown to whoever answers their request
        }


class Theatre(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    slug = db.Column(db.String(50), unique=True, nullable=False)
    address = db.Column(db.String(200))
    website = db.Column(db.String(200))
    color = db.Column(db.String(20), default='#e8a838')
    short_name = db.Column(db.String(20))
    is_active = db.Column(db.Boolean, default=True)
    city = db.Column(db.String(20), default='dc')  # from cities.json, via the scraper registry
    area = db.Column(db.String(30))                # one of its city's areas
    latitude = db.Column(db.Float)                 # for the theatre page's map (R7a)
    longitude = db.Column(db.Float)
    showtimes = db.relationship('Showtime', backref='theatre', lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'slug': self.slug,
            'address': self.address,
            'website': self.website,
            'color': self.color,
            'short_name': self.short_name or self.name,
            'is_active': bool(self.is_active),
            'city': self.city or 'dc',
            'area': self.area,
            'area_label': cities.area_label(self.city, self.area),
            'lat': self.latitude,
            'lon': self.longitude,
        }


class Movie(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    director = db.Column(db.String(100))
    release_year = db.Column(db.String(10))
    runtime_minutes = db.Column(db.Integer)
    starring = db.Column(db.Text)
    description = db.Column(db.Text)
    trailer_link = db.Column(db.String(500))
    poster_url = db.Column(db.String(500))
    genres = db.Column(db.Text, default='')
    title_normalized = db.Column(db.String(220), index=True)
    last_updated = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    # TMDB / OMDb enrichment fields
    tmdb_id = db.Column(db.Integer, index=True)
    imdb_id = db.Column(db.String(20))
    backdrop_url = db.Column(db.String(500))
    tagline = db.Column(db.String(500))
    vote_average = db.Column(db.Float)
    content_rating = db.Column(db.String(10))
    cast_json = db.Column(db.Text)       # JSON: [{name, character, profile_path}]
    crew_json = db.Column(db.Text)       # JSON: [{name, job}]
    awards = db.Column(db.String(500))
    ratings_json = db.Column(db.Text)    # JSON: [{source, value}]
    trailer_key = db.Column(db.String(50))  # YouTube video key
    original_language = db.Column(db.String(8))   # TMDB's ISO 639-1 code (R13: foreign-language films)
    tmdb_fields = db.Column(db.Text)     # which details are TMDB's, of those a theatre can give too (tmdb_terms.py); None: from before that
    year_until = db.Column(db.DateTime)  # TMDB doesn't have this film anymore: how long its year, if TMDB's, may stay (tmdb_terms.forget)
    tmdb_was = db.Column(db.Integer)     # and the number it had there, which stubs and diary entries still say
    details_refreshed_at = db.Column(db.DateTime)  # last time TMDB *and* OMDb both answered (backfill --refresh)
    # Last TMDB lookup that found nothing; retried weekly, not every scrape.
    enrich_attempted_at = db.Column(db.DateTime)
    showtimes = db.relationship('Showtime', backref='movie', lazy=True)

    @property
    def minutes(self):
        """How long it is, or None if nobody said: the scrapers put 120 when a venue doesn't, so a 120 is
        only believed for a film TMDB knows."""
        return None if self.runtime_minutes == 120 and not self.tmdb_id else self.runtime_minutes

    def to_dict(self):
        import json as _json
        return {
            'id': self.id,
            'title': self.title,
            'director': self.director,
            'release_year': self.release_year,
            'runtime_minutes': self.minutes,
            'starring': self.starring,
            'description': self.description,
            'trailer_link': self.trailer_link,
            'poster_url': self.poster_url,
            'genres': self.genres or '',
            'tmdb_id': self.tmdb_id,
            'imdb_id': self.imdb_id,
            'backdrop_url': self.backdrop_url,
            'tagline': self.tagline,
            'vote_average': self.vote_average,
            'content_rating': self.content_rating,
            'cast': _json.loads(self.cast_json) if self.cast_json else [],
            'crew': _json.loads(self.crew_json) if self.crew_json else [],
            'awards': self.awards,
            'ratings': _json.loads(self.ratings_json) if self.ratings_json else [],
            'trailer_key': self.trailer_key,
        }


class MovieAlias(db.Model):
    """Every venue label ever seen for a film ('LICORICE PIZZA in 70mm',
    'LICORICE PIZZA (Digital)') → its Movie. The scraper recognises known labels
    without another TMDB lookup, and display titles can be cleaned up or
    duplicate films merged without breaking that recognition."""
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(255), unique=True, nullable=False)
    movie_id = db.Column(db.Integer, db.ForeignKey('movie.id'), nullable=False, index=True)
    movie = db.relationship('Movie', lazy=True)


class Showtime(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    movie_id = db.Column(db.Integer, db.ForeignKey('movie.id'), nullable=False, index=True)
    theatre_id = db.Column(db.Integer, db.ForeignKey('theatre.id'), nullable=False, index=True)
    start_time = db.Column(db.DateTime, nullable=False, index=True)
    end_time = db.Column(db.DateTime)
    purchase_link = db.Column(db.String(500))
    is_sold_out = db.Column(db.Boolean, default=False)
    is_cancelled = db.Column(db.Boolean, default=False)     # the venue said so (AMC); never guessed
    # When it vanished from the venue's site — off sale, most likely sold out
    # (AFI and others just drop a full show). It stays findable and
    # RSVP-able, counted as sold out, until it reappears.
    off_sale_at = db.Column(db.DateTime)
    # From the venue's label: '70mm', 'Digital', '70mm · IMAX'…
    format_label = db.Column(db.String(60))
    # The venue's own title when it differs from the film's ('EPIC SUNDAY: BATMAN BEGINS').
    event_label = db.Column(db.String(200))
    rsvps = db.relationship('RSVP', backref='showtime', lazy=True)
    reactions = db.relationship('Reaction', backref='showtime', lazy=True)
    messages = db.relationship('Message', backref='showtime', lazy=True)

    def to_dict(self, user_id=None, group_id=None, user_genres=None, comments=None, film=True):
        # Filter RSVPs by group if provided
        rsvps = self.rsvps
        if group_id:
            rsvps = [r for r in rsvps if r.group_id == group_id]

        attendees = [
            {'id': r.user.id, 'name': r.user.name, **core.face(r.user)}
            for r in rsvps if r.status == 'going'
        ]
        maybes = [
            {'id': r.user.id, 'name': r.user.name, **core.face(r.user)}
            for r in rsvps if r.status == 'maybe'
        ]
        user_rsvp = None
        if user_id:
            rsvp = next((r for r in rsvps if r.user_id == user_id), None)
            user_rsvp = rsvp.status if rsvp else None

        # Reactions summary by group
        group_reactions = self.reactions
        if group_id:
            group_reactions = [r for r in group_reactions if r.group_id == group_id]
        reaction_summary = {}
        for r in group_reactions:
            if r.emoji not in reaction_summary:
                reaction_summary[r.emoji] = {'count': 0, 'users': [], 'user_reacted': False}
            reaction_summary[r.emoji]['count'] += 1
            reaction_summary[r.emoji]['users'].append({'id': r.user.id, 'name': r.user.name})
            if user_id and r.user_id == user_id:
                reaction_summary[r.emoji]['user_reacted'] = True

        if comments is None:                      # (club_showings counts a whole list's at once)
            comments = sum(1 for m in self.messages if not group_id or m.group_id == group_id)

        # Smart suggestion
        recommended = False
        if user_genres and self.movie.genres:     # your favorite genres' keys (taste.genres)
            if set(user_genres) & {g.strip() for g in self.movie.genres.split(',')}:
                recommended = True

        return {
            'id': self.id,
            **({'movie': self.movie.to_dict(), 'theatre': self.theatre.to_dict()} if film else {}),
            'start_time': self.start_time.isoformat(),          # the theatre's wall clock (what's shown)
            'starts_at': places.starts_at(self),                 # with its city's offset (countdowns)
            'end_time': self.end_time.isoformat() if self.end_time else None,
            'purchase_link': self.purchase_link,
            'is_sold_out': self.is_sold_out,
            'off_sale': bool(self.off_sale_at),
            'format_label': self.format_label,
            'event_label': self.event_label,
            'attendees': attendees,
            'maybes': maybes,
            'user_rsvp': user_rsvp,
            'reactions': reaction_summary,
            'message_count': comments,
            'recommended': recommended,
        }


class ScrapeRun(db.Model):
    """One scraper execution for one theatre, with diff stats."""
    id = db.Column(db.Integer, primary_key=True)
    theatre_id = db.Column(db.Integer, db.ForeignKey('theatre.id'), nullable=False)
    started_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    finished_at = db.Column(db.DateTime)
    status = db.Column(db.String(20), default='ok')  # 'ok', 'partial' (took nothing off sale), 'empty', 'error'
    movies_found = db.Column(db.Integer, default=0)
    new_movies = db.Column(db.Integer, default=0)
    new_showtimes = db.Column(db.Integer, default=0)
    cancelled_showtimes = db.Column(db.Integer, default=0)     # the venue cancelled them
    off_sale_showtimes = db.Column(db.Integer, default=0)      # gone from the venue's site
    prev_max_date = db.Column(db.DateTime)
    new_max_date = db.Column(db.DateTime)
    error_text = db.Column(db.Text)
    theatre = db.relationship('Theatre', lazy=True)


class ScrapeEvent(db.Model):
    """A notable change detected by a scrape (schedule drop, error) for the bot to announce."""
    id = db.Column(db.Integer, primary_key=True)
    theatre_id = db.Column(db.Integer, db.ForeignKey('theatre.id'), nullable=False)
    run_id = db.Column(db.Integer, db.ForeignKey('scrape_run.id'))
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    event_type = db.Column(db.String(30), nullable=False)  # 'new_drop', 'new_showtimes', 'scrape_error'
    payload_json = db.Column(db.Text)
    announced_at = db.Column(db.DateTime)
    theatre = db.relationship('Theatre', lazy=True)
    run = db.relationship('ScrapeRun', lazy=True)

    def to_dict(self):
        import json as _json
        return {
            'id': self.id,
            'theatre_slug': self.theatre.slug if self.theatre else None,
            'theatre_color': self.theatre.color if self.theatre else None,
            'event_type': self.event_type,
            'payload': _json.loads(self.payload_json) if self.payload_json else {},
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'announced_at': self.announced_at.isoformat() if self.announced_at else None,
        }


class ActivityEvent(db.Model):
    """A user action on the site worth announcing in Discord (e.g. an RSVP).
    The bot polls these the same way it polls ScrapeEvents."""
    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(30), nullable=False)  # 'rsvp'
    payload_json = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    announced_at = db.Column(db.DateTime)

    def to_dict(self):
        import json as _json
        return {
            'id': self.id,
            'kind': self.kind,
            'payload': _json.loads(self.payload_json) if self.payload_json else {},
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class Quote(db.Model):
    """A line the bot drops for "what is thy wisdom", Quotes in /club and ambient
    triggers. Only `text` is ever shown in the channel; movie and character are
    the silent source, kept for accuracy and visible only when managing quotes.
    Removal is soft (deleted_at) so a mistaken delete can be undone."""
    id = db.Column(db.Integer, primary_key=True)
    text = db.Column(db.Text, nullable=False)
    movie = db.Column(db.String(200))
    character = db.Column(db.String(200))
    year = db.Column(db.Integer)                                   # that film's, for the original list (quote_facts.py)
    added_by = db.Column(db.Integer, db.ForeignKey('user.id'))     # None for the original list
    # The club whose server it was added in (it shows only there); None = a classic, in every server
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), index=True)
    updated_by = db.Column(db.Integer, db.ForeignKey('user.id'))
    deleted_by = db.Column(db.Integer, db.ForeignKey('user.id'))
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    updated_at = db.Column(db.DateTime)
    deleted_at = db.Column(db.DateTime)
    author = db.relationship('User', foreign_keys=[added_by], lazy=True)

    @classmethod
    def seen_by(cls, group_id):
        """The quotes a club may see, in its server and its games: the classics, and its own."""
        ours = cls.group_id.is_(None)
        return cls.query.filter(cls.deleted_at.is_(None), db.or_(ours, cls.group_id == group_id) if group_id else ours)

    def to_dict(self):
        return {
            'id': self.id, 'text': self.text, 'movie': self.movie or '', 'character': self.character or '',
            'classic': self.group_id is None,
            'added_by': {'id': self.author.id, 'name': self.author.name,
                         'discord_user_id': self.author.discord_user_id} if self.author else None,
        }


class BotSetting(db.Model):
    """Small settings the Discord bot persists here (it has no storage of its
    own), e.g. the AI model overrides (/setup)."""
    key = db.Column(db.String(50), primary_key=True)
    value = db.Column(db.Text, default='')


class CommandUse(db.Model):
    """How many times a Discord command was used in a week, everywhere together. Never by whom, or in which club."""
    id = db.Column(db.Integer, primary_key=True)
    week_of = db.Column(db.Date, nullable=False)               # that Monday
    name = db.Column(db.String(60), nullable=False)            # as typed: 'films', 'play solo', or one that's gone
    uses = db.Column(db.Integer, nullable=False, default=0)
    __table_args__ = (db.UniqueConstraint('week_of', 'name'),)


class SentOnce(db.Model):
    """A button that makes something takes this key first, so pressing it twice makes one (sent_once.py)."""
    key = db.Column(db.String(60), primary_key=True)
    ref_id = db.Column(db.Integer)                              # what it made; empty while it's being made
    created_at = db.Column(db.DateTime, nullable=False)


class Roast(db.Model):
    """A roast somebody asked for (scout.py), kept a couple of days: to show it again, or to everyone."""
    id = db.Column(db.String(12), primary_key=True)
    viewer_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    about_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), nullable=False)
    words = db.Column(db.Text, nullable=False)                  # THEM and YOU where the names go
    by = db.Column(db.String(10), nullable=False)               # ai | facts
    created_at = db.Column(db.DateTime, nullable=False)


class DiscordServer(db.Model):
    """A Discord server the bot is in, and the club it's connected to (one
    server, one club). A club admin connects it with /setup and a code from
    Club settings; the home server (DEFAULT_GROUP_ID's, the bot's first) is
    registered by the bot itself. group_id None: the bot is there, unconnected."""
    guild_id = db.Column(db.String(30), primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), unique=True)
    channel_id = db.Column(db.String(30))               # drops, the digest, game posts, threads
    name = db.Column(db.String(100))
    channel_name = db.Column(db.String(100))
    home = db.Column(db.Boolean, default=False)          # the AI models and the classic quotes are managed here
    linked_by = db.Column(db.Integer, db.ForeignKey('user.id'))
    linked_at = db.Column(db.DateTime)
    missing_perms = db.Column(db.String(300))            # what the bot can't do in its channel (Club settings shows it)
    member_count = db.Column(db.Integer)
    reported_at = db.Column(db.DateTime)


class ClubDigest(db.Model):
    """A club's Monday digest as it was published (digest.py): the week's
    picks, kept so the Feed shows the same card all week."""
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), nullable=False)
    week_of = db.Column(db.Date, nullable=False)              # that Monday
    published_at = db.Column(db.DateTime, nullable=False)     # UTC
    payload_json = db.Column(db.Text, nullable=False)
    __table_args__ = (db.UniqueConstraint('group_id', 'week_of'),)


class DiscordSetupCode(db.Model):
    """A one-time code a club admin makes in Club settings and runs as
    /setup code:… in the server's channel (30 minutes)."""
    code = db.Column(db.String(12), primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), nullable=False)
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    used_at = db.Column(db.DateTime)


class DiscordServerMember(db.Model):
    """Who's in each connected Discord server right now; the bot keeps this
    current. Only members who've linked Discord and are in a club's server ever
    appear there. guild_id None: the home server, before the bot first reported
    its id (from before servers were per club)."""
    id = db.Column(db.Integer, primary_key=True)
    guild_id = db.Column(db.String(30), index=True)
    discord_user_id = db.Column(db.String(30), nullable=False, index=True)
    seen_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    pending = db.Column(db.Boolean, default=False)           # hasn't said yes to the server's rules yet: signing in on the site doesn't let them in the club
    __table_args__ = (db.UniqueConstraint('guild_id', 'discord_user_id'),)


class GuestPass(db.Model):
    """Somebody who isn't in a club came by a link to one of its polls, challenges or tournaments: that one thing is
    open to them, and nothing else of the club's (links.py)."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), nullable=False, index=True)
    kind = db.Column(db.String(12), nullable=False)          # links.KINDS
    ref_id = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    stopped_at = db.Column(db.DateTime)                      # whoever runs it took them out
    __table_args__ = (db.UniqueConstraint('user_id', 'kind', 'ref_id'),)


class Watchlist(db.Model):
    """'I want to see this' — drives Discord pings when new showtimes appear."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    movie_id = db.Column(db.Integer, db.ForeignKey('movie.id'), nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    last_notified_at = db.Column(db.DateTime)
    # May the digest name or ping you about this one? None = not chosen yet
    # (your "watchlist" sharing choice decides; see watch_shared).
    share_discord = db.Column(db.Boolean)
    source = db.Column(db.String(12))      # None = added on the site (or Discord); 'letterboxd' = imported
    user = db.relationship('User', lazy=True)
    movie = db.relationship('Movie', lazy=True)
    __table_args__ = (db.UniqueConstraint('user_id', 'movie_id'),)


class Announcement(db.Model):
    """A film a theatre has announced, with its date, before the showtimes
    and tickets are up (R8b: Suns posts films about a week ahead). Marked
    on sale once its showtimes appear."""
    id = db.Column(db.Integer, primary_key=True)
    theatre_id = db.Column(db.Integer, db.ForeignKey('theatre.id'), nullable=False)
    movie_id = db.Column(db.Integer, db.ForeignKey('movie.id'), nullable=False, index=True)
    expected_on = db.Column(db.Date, nullable=False)
    url = db.Column(db.String(500))
    first_seen_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    last_seen_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    on_sale_at = db.Column(db.DateTime)
    theatre = db.relationship('Theatre', lazy=True)
    movie = db.relationship('Movie', lazy=True)
    __table_args__ = (db.UniqueConstraint('theatre_id', 'movie_id'),)


class PushSubscription(db.Model):
    """A browser or phone that gets your alerts as push notifications (R8d)."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    endpoint = db.Column(db.String(800), unique=True, nullable=False)
    p256dh = db.Column(db.String(200), nullable=False)
    auth = db.Column(db.String(100), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    user = db.relationship('User', lazy=True)


class KernelGift(db.Model):
    """Kernels a member gave (amount > 0) or took (< 0) for another member's
    activity at a screening (R10b) — one row per giver, recipient, screening,
    club and week, so the per-card and weekly limits are easy to hold."""
    id = db.Column(db.Integer, primary_key=True)
    giver_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    recipient_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), nullable=False, index=True)
    showtime_id = db.Column(db.Integer, db.ForeignKey('showtime.id'), nullable=False)
    week = db.Column(db.Date, nullable=False)              # the Monday it counts against
    amount = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    updated_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    __table_args__ = (db.UniqueConstraint('giver_id', 'recipient_id', 'group_id', 'showtime_id', 'week'),)


class MemberEdit(db.Model):
    """Something a club admin changed for a member (member_edits.py): the log both
    of them see, and what Undo needs. One row per change; undoing marks it. Kernels
    an admin gave or took back count from here (kernels.from_admins)."""
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)      # the member
    actor_id = db.Column(db.Integer, db.ForeignKey('user.id'))                                 # the admin
    kind = db.Column(db.String(16), nullable=False)        # member_edits.KINDS
    old = db.Column(db.String(200))
    new = db.Column(db.String(200))
    amount = db.Column(db.Integer)                         # kernels
    note = db.Column(db.String(140))                       # why (kernels)
    showtime_id = db.Column(db.Integer, db.ForeignKey('showtime.id'))      # a watch at one of our screenings
    stub_id = db.Column(db.Integer, db.ForeignKey('stub.id'), index=True)              # …or of a film anywhere else
    via = db.Column(db.String(10))                         # 'site' | 'discord'
    created_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    undone_at = db.Column(db.DateTime)
    undone_by = db.Column(db.Integer, db.ForeignKey('user.id'))
    actor = db.relationship('User', foreign_keys=[actor_id], lazy=True)
    user = db.relationship('User', foreign_keys=[user_id], lazy=True)
    group = db.relationship('Group', lazy=True)
    showtime = db.relationship('Showtime', lazy=True)

    @property
    def status(self):
        """A watch reads like a check-in (check_ins.py): 'went', or 'missed' when taken off."""
        return {'watch': 'went', 'watch_off': 'missed'}.get(self.kind)

    @property
    def answered_at(self):
        return self.created_at


class LetterboxdEntry(db.Model):
    """A diary entry from a member's Letterboxd feed (R10f), as the feed has it now — kept so it
    isn't a new one the next time it's read, and (when it matched a screening) for the "Did you make
    it?" hint and the rating shown with the check-in. status: 'checked_in' |
    'suggested' | 'ignored' | 'already' (answered before) | 'unmatched' |
    'elsewhere' (it was playing here that day, but they saw it somewhere else)."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    guid = db.Column(db.String(80), nullable=False)
    watched_on = db.Column(db.Date, nullable=False)
    title = db.Column(db.String(200))
    year = db.Column(db.Integer)
    tmdb_id = db.Column(db.Integer)
    rating = db.Column(db.Float)
    rewatch = db.Column(db.Boolean, default=False)
    link = db.Column(db.String(300))
    showtime_id = db.Column(db.Integer, db.ForeignKey('showtime.id'), index=True)
    status = db.Column(db.String(12), nullable=False, default='unmatched')
    review = db.Column(db.Text)                     # R15: the review's words (a quiz clue, never named)
    genres = db.Column(db.Text)                     # R15 home bingo: the film's genres and runtime,
    runtime = db.Column(db.Integer)                 # from our films or TMDB (letterboxd.fill_details)
    language = db.Column(db.String(8))              # …and its language, since January 2027
    details_at = db.Column(db.DateTime)             # when they were looked up
    liked = db.Column(db.Boolean)                   # None: the feed didn't say
    spoilers = db.Column(db.Boolean)                # there's a review, and Letterboxd marks it as having spoilers (so it isn't in `review`)
    taken_back = db.Column(db.String(40))           # what it said once and doesn't now ('rating,review'): nothing older fills those in (stubs.tell)
    created_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    __table_args__ = (db.UniqueConstraint('user_id', 'guid'),)

    @property
    def film(self):
        """As letterboxd.same_film and letterboxd.playing take one."""
        return {'title': self.title, 'year': self.year, 'tmdb_id': self.tmdb_id, 'watched_on': self.watched_on}


class Stub(db.Model):
    """A film someone watched, wherever that was (stubs.py): from Filmlinkd's posts in
    the club's channel, their Letterboxd diary, what they typed or photographed, a tap on someone else's post, or
    added by hand on the site. When it was
    one of our screenings the check-in (Attendance) is what counts, and this row stands
    aside: that's worked out each time it's read, never stored."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    club_id = db.Column(db.Integer, db.ForeignKey('group.id'), index=True)     # it counts in this club only (a diary its admin connected)
    title = db.Column(db.String(200), nullable=False)
    title_key = db.Column(db.String(200), nullable=False)                      # letterboxd.clean_title(title)
    year = db.Column(db.Integer)
    tmdb_id = db.Column(db.Integer, index=True)
    seen_on = db.Column(db.Date, nullable=False)
    # 0, but for a remake seen on the same day as the original (stubs.two_films): two films of one title, a day
    twin = db.Column(db.Integer, nullable=False, default=0, server_default='0')
    sure = False                                                               # (while a diary's being read: which film it is comes from there)
    logged_on = db.Column(db.Date)                                             # the day their diary has it (they can change seen_on)
    place = db.Column(db.String(8))                                            # 'home' | 'theatre' | None: not known
    told = db.Column(db.Boolean, default=False)                                # they said where themselves
    theatre_id = db.Column(db.Integer, db.ForeignKey('theatre.id'))            # one we list…
    theatre_name = db.Column(db.String(80))                                    # …or any other, as they put it
    format = db.Column(db.String(8))                                           # stubs.FORMATS
    source = db.Column(db.String(10), nullable=False)                          # 'post' | 'letterboxd' | 'message' | 'photo' | 'tap' | 'site' | 'export' (only their Letterboxd export says so)
    rating = db.Column(db.Float)                                               # what they wrote about it on Letterboxd
    liked = db.Column(db.Boolean)
    rewatch = db.Column(db.Boolean)
    review = db.Column(db.Text)
    link = db.Column(db.String(300))
    tap_club_id = db.Column(db.Integer, db.ForeignKey('group.id'))             # where they tapped "I was there too", or added it from (it's listed in that club)
    poster_url = db.Column(db.Text)                                            # from TMDB, when it isn't one of our films
    poster_of = db.Column(db.Integer)                                          # TMDB's id of the film it's of, when that was found by title
    undone_at = db.Column(db.DateTime)                                         # they took it off their history
    created_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    theatre = db.relationship('Theatre', lazy=True)
    __table_args__ = (db.UniqueConstraint('user_id', 'seen_on', 'title_key', 'twin'), db.Index('ix_stub_whose_source_day', 'user_id', 'source', 'seen_on'))

    # Where theatre visits are counted (club_stats.py), it reads like a screening.
    event_label = None
    format_label = property(lambda self: self.format)
    start_time = property(lambda self: datetime.combine(self.seen_on, datetime.min.time().replace(hour=12)))      # (no time known)

    @property
    def film(self):
        """As letterboxd.same_film and letterboxd.playing take one."""
        return {'title': self.title, 'year': self.year, 'tmdb_id': self.tmdb_id, 'watched_on': self.seen_on}


class StubPost(db.Model):
    """A message in a club's Discord channel about a film someone watched, so a tap on it
    is about the right one. stub_id None: Filmlinkd posted about a Letterboxd that no
    member has connected (its club admin sees whose), or it's a ticket for we don't know
    what film (stubs.named)."""
    id = db.Column(db.Integer, primary_key=True)
    message_id = db.Column(db.String(30), nullable=False, unique=True)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), nullable=False, index=True)
    stub_id = db.Column(db.Integer, db.ForeignKey('stub.id'), index=True)
    username = db.Column(db.String(60), index=True)                            # the Letterboxd it was about
    read_json = db.Column(db.Text)                                             # what it said (filmlinkd.read), for when someone connects it; or what's kept of a photo (photos.look), and `guess`: the film's day, when they didn't say (stubs._guessed)
    created_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())  # when it was posted
    stub = db.relationship('Stub', lazy=True)


class LetterboxdPast(db.Model):
    """What somebody's Letterboxd export says of a film (letterboxd_export.py): a row for each day they logged it, or
    one with no `watched_on` for a film they've seen or rated and never gave a day ("seen, some time"). Theirs alone:
    nobody else is shown any of it. It's kept beside the stub it's about, so bringing in a newer file changes what the last
    one said, and taking it out again leaves what anything else says."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    title = db.Column(db.String(200), nullable=False)
    title_key = db.Column(db.String(200), nullable=False)                      # stubs.title_key(title)
    year = db.Column(db.Integer)
    watched_on = db.Column(db.Date)
    rating = db.Column(db.Float)                                               # (None, here and below: it doesn't say)
    liked = db.Column(db.Boolean)
    rewatch = db.Column(db.Boolean)
    review = db.Column(db.Text)
    link = db.Column(db.String(200))
    stub_id = db.Column(db.Integer, db.ForeignKey('stub.id'), index=True)      # the viewing it's about, if it has a day
    movie_id = db.Column(db.Integer, db.ForeignKey('movie.id'), index=True)    # our film, once we list it (letterboxd.match_films)
    stub = db.relationship('Stub', lazy=True)
    __table_args__ = (db.Index('ix_letterboxd_past_film', 'title_key', 'user_id'),)

    @property
    def film(self):
        """As letterboxd.same_film takes one."""
        return {'title': self.title, 'year': self.year, 'tmdb_id': None, 'watched_on': self.watched_on}


class LetterboxdWatch(db.Model):
    """A film on a member's Letterboxd watchlist, from their last import (the
    export's watchlist.csv). It joins their watchlist here (a Watchlist row,
    source 'letterboxd') once the film is in our catalog — at import, or when
    a scrape or a TMDB search adds it (letterboxd.match_films). `dismissed`:
    they removed it here, so re-imports leave it out."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    title = db.Column(db.String(255), nullable=False)
    title_key = db.Column(db.String(255), nullable=False, index=True)   # letterboxd.clean_title(title)
    year = db.Column(db.Integer)
    uri = db.Column(db.String(200))
    added_on = db.Column(db.Date)                    # when they added it on Letterboxd
    movie_id = db.Column(db.Integer, db.ForeignKey('movie.id'), index=True)
    dismissed = db.Column(db.Boolean, default=False)
    imported_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    movie = db.relationship('Movie', lazy=True)


class GamePost(db.Model):
    """Something a club posts in Discord by itself (R14, game_posts.py): today's
    trivia question (ref: the day), the month's bingo card (ref: the month), a
    member's win (ref: month:user:line|full), what's on tonight (ref: the day),
    a milestone ('news'; both club_news.py), or a new stat of somebody's (news too, ref: stat:year:which:user:step) and the reply
    to a post when their stars for a film move (reply:day:user:message; both stat_news.py). 'waiting' for an admin's OK
    (Ask first), 'approved' (the bot posts it), 'posted', 'skipped' (by an
    admin) or 'expired' (nobody said yes in time, or it was never the channel's news). A stat can be 'unsaid' (the bot is to take it down),
    then 'removed'. New showtimes ('showtimes', ref: the scrape event) and the Monday digest ('digest', ref: its Monday) are only written down once they're
    up, for the last one (bot_posts.last_ones)."""
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), nullable=False, index=True)
    kind = db.Column(db.String(12), nullable=False)          # 'trivia' | 'bingo_card' | 'bingo_win' | 'tonight' | 'news'
    ref = db.Column(db.String(60), nullable=False)
    status = db.Column(db.String(10), nullable=False, default='waiting')
    payload_json = db.Column(db.Text)                        # wins: {user_id, which}; tonight: what's up there; news: what it says
    created_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    decided_by = db.Column(db.Integer, db.ForeignKey('user.id'))
    decided_at = db.Column(db.DateTime)
    posted_at = db.Column(db.DateTime)
    message_id = db.Column(db.String(30))
    channel_id = db.Column(db.String(30))                    # where it went up (None: before that was kept)
    __table_args__ = (db.UniqueConstraint('group_id', 'kind', 'ref'),)


class TasteItem(db.Model):
    """One thing in someone's taste (R13, see taste.py): a favorite genre, a
    genre they're not into, a way they like to watch, a favorite theatre,
    film or person, or a film they said is not for them. `key` identifies it
    within its kind; `label` is what to show."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    kind = db.Column(db.String(12), nullable=False)
    key = db.Column(db.String(200), nullable=False)
    label = db.Column(db.String(200))
    movie_id = db.Column(db.Integer, db.ForeignKey('movie.id'))
    created_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    movie = db.relationship('Movie', lazy=True)
    __table_args__ = (db.UniqueConstraint('user_id', 'kind', 'key'),)


class ScreeningNote(db.Model):
    """A quick tag about a screening from someone who checked in (R10f): the
    print, the sound, the crowd… (see notes.py)."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    showtime_id = db.Column(db.Integer, db.ForeignKey('showtime.id'), nullable=False, index=True)
    tag = db.Column(db.String(20), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    __table_args__ = (db.UniqueConstraint('user_id', 'showtime_id', 'tag'),)


class BingoCard(db.Model):
    """A club's repertory bingo card for a month (R10e): 8 squares around a
    free middle, the same for every member, filled in from check-ins (see
    bingo.py). Kept once made, so it doesn't change as the calendar does."""
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), nullable=False)
    month = db.Column(db.String(7), nullable=False)            # 'YYYY-MM'
    squares_json = db.Column(db.Text, nullable=False)          # 8 square keys, in grid order (the middle is free)
    created_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    __table_args__ = (db.UniqueConstraint('group_id', 'month'),)


class BingoKept(db.Model):
    """What one watch fills on one card, written down the moment its film's details were about to change (bingo.keep), so
    neither a correction of TMDB's nor a film it drops moves anyone's kernels. The squares are our own result: no genre,
    year, length or name is kept with them (for "A director's second film": our film's id, and marks of our own, bingo._by).
    `watch`: 'showtime:<id>', or 'diary:<the entry's guid>' (an entry's id can be used again). `over`: the month had ended by
    then, so what the film's details say later adds nothing either."""
    id = db.Column(db.Integer, primary_key=True)
    card_id = db.Column(db.Integer, db.ForeignKey('bingo_card.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    watch = db.Column(db.String(90), nullable=False)
    squares = db.Column(db.Text, nullable=False)                # square keys (and those marks), with commas; '' for none
    over = db.Column(db.Boolean, nullable=False, default=False)
    __table_args__ = (db.UniqueConstraint('card_id', 'user_id', 'watch'),)


class TriviaQuestion(db.Model):
    """A trivia question (R10d), made from the films and quotes we have (see
    trivia.py): the club's question of the day (slot 'daily'), or one a member
    asked for (asked_by; slot '<user id>:<n>'). `answer` is the right option's
    index, or to put in order, the right order as one number (questions.py)."""
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), nullable=False)
    day = db.Column(db.Date, nullable=False)
    slot = db.Column(db.String(30), nullable=False, default='daily')
    asked_by = db.Column(db.Integer, db.ForeignKey('user.id'))
    kind = db.Column(db.String(20), nullable=False)           # one of questions.KINDS
    prompt = db.Column(db.Text, nullable=False)
    options_json = db.Column(db.Text, nullable=False)
    answer = db.Column(db.Integer, nullable=False)
    movie_id = db.Column(db.Integer, db.ForeignKey('movie.id'))
    ref = db.Column(db.String(200))                           # what it's about, so it isn't asked again soon
    discord_message_id = db.Column(db.String(30))
    created_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    difficulty = db.Column(db.String(8))                      # easy | medium | hard (R15; None: before, = medium)
    tmdb_id = db.Column(db.Integer)                           # about a film from the TMDB pool, not one of ours
    shape = db.Column(db.String(10))                          # 'order'; None: pick one
    show_json = db.Column(db.Text)                            # its pictures (what they're of, never where) and what's said after
    skipped = db.Column(db.Boolean, nullable=False, default=False)      # they'd rather have another (anytime ones)
    __table_args__ = (db.UniqueConstraint('group_id', 'day', 'slot'),)


class QuizRound(db.Model):
    """One go at a quiz game (R15, quizzes.py): a higher-or-lower run, a
    who-said-it question… `state_json` holds what it shows and its answers;
    `earned` the kernels it paid (within each game's daily cap)."""
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    kind = db.Column(db.String(20), nullable=False)
    day = db.Column(db.Date, nullable=False)
    state_json = db.Column(db.Text, nullable=False, default='{}')
    status = db.Column(db.String(8), nullable=False, default='open')     # open | done | left (for another)
    score = db.Column(db.Integer, nullable=False, default=0)             # right calls (a streak's length)
    earned = db.Column(db.Integer, nullable=False, default=0)
    source = db.Column(db.String(10))                                    # 'site' | 'discord'
    created_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    finished_at = db.Column(db.DateTime)


class SharedRound(db.Model):
    """A round of a game that everybody without an account gets (visitors.py): a day's first of its kind, its second… `state_json`:
    all of it, answers included. Goes after a few days."""
    id = db.Column(db.Integer, primary_key=True)
    day = db.Column(db.Date, nullable=False, index=True)
    kind = db.Column(db.String(20), nullable=False)
    mode = db.Column(db.String(20), nullable=False, default='')
    n = db.Column(db.Integer, nullable=False)
    state_json = db.Column(db.Text, nullable=False)
    __table_args__ = (db.UniqueConstraint('day', 'kind', 'mode', 'n'),)


class VisitorRound(db.Model):
    """What somebody without an account has done with a SharedRound. `visitor`: a random number in their browser's session
    ('u<id>' for an account with no club). `state_json`: how far they are and what they picked. Goes after a few days too."""
    id = db.Column(db.String(20), primary_key=True)
    visitor = db.Column(db.String(40), nullable=False, index=True)
    shared_id = db.Column(db.Integer, db.ForeignKey('shared_round.id'), nullable=False)
    day = db.Column(db.Date, nullable=False, index=True)
    kind = db.Column(db.String(20), nullable=False)
    mode = db.Column(db.String(20), nullable=False, default='')
    n = db.Column(db.Integer, nullable=False)
    state_json = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(8), nullable=False, default='open')     # open | done
    score = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    shared = db.relationship('SharedRound', lazy='joined')
    __table_args__ = (db.UniqueConstraint('visitor', 'day', 'kind', 'mode', 'n'),)


class VisitorCount(db.Model):
    """How many rounds visitors began and finished, a day and a game. All that's kept of them."""
    day = db.Column(db.Date, primary_key=True)
    kind = db.Column(db.String(20), primary_key=True)
    started = db.Column(db.Integer, nullable=False, default=0)
    finished = db.Column(db.Integer, nullable=False, default=0)


class Puzzle(db.Model):
    """A puzzle (puzzles.py): the day's, the same for everybody, or (`day` None) one of the stock anybody draws from any time.
    `state_json`: all of it, answers included."""
    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(20), nullable=False, index=True)          # puzzles.GAMES
    day = db.Column(db.Date, index=True)
    state_json = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    __table_args__ = (db.UniqueConstraint('day', 'kind'),)               # a game a day: clubs that have it that day share it


class PuzzlePlay(db.Model):
    """Somebody's go at a puzzle: a member's (`user_id`), or a browser's without an account (`visitor`, as VisitorRound's). One go
    each. `daily`: it was the day's, on that `day`; otherwise the day they began it. `puzzle_id` None: the puzzle's gone, and the
    result is kept. `group_id`: the club it was played in, which paid the kernels."""
    id = db.Column(db.String(20), primary_key=True)
    puzzle_id = db.Column(db.Integer, db.ForeignKey('puzzle.id'), index=True)
    kind = db.Column(db.String(20), nullable=False)
    daily = db.Column(db.Boolean, nullable=False, default=False)
    day = db.Column(db.Date, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), index=True)
    visitor = db.Column(db.String(40), index=True)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), index=True)
    state_json = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(8), nullable=False, default='open')     # open | done | left (for another)
    score = db.Column(db.Integer)
    earned = db.Column(db.Integer, nullable=False, default=0)
    source = db.Column(db.String(10))                                    # 'site' | 'discord'
    created_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    finished_at = db.Column(db.DateTime)
    __table_args__ = (db.UniqueConstraint('user_id', 'puzzle_id'), db.UniqueConstraint('visitor', 'puzzle_id'))


class AnswerAsk(db.Model):
    """An answer a puzzle wouldn't take, sent on by the member who gave it (should_count.py). `at`: which question or square. `picked`:
    the film they picked from the list, if they did. `ok` None: nobody's answered yet; `film_id`: the film it turned out to be."""
    id = db.Column(db.Integer, primary_key=True)
    play_id = db.Column(db.String(20), db.ForeignKey('puzzle_play.id'), nullable=False)
    puzzle_id = db.Column(db.Integer, db.ForeignKey('puzzle.id'), index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    kind = db.Column(db.String(20), nullable=False)
    at = db.Column(db.Integer, nullable=False)
    said = db.Column(db.String(80), nullable=False)
    picked = db.Column(db.Integer)                         # TMDB's number, as film_id
    asked = db.Column(db.String(200), nullable=False)
    ok = db.Column(db.Boolean, index=True)
    film_id = db.Column(db.Integer)
    decided_by = db.Column(db.Integer, db.ForeignKey('user.id'))
    decided_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    user = db.relationship('User', foreign_keys=[user_id], lazy=True)
    __table_args__ = (db.UniqueConstraint('play_id', 'at', 'said'),)


class FilmAlias(db.Model):
    """What else a film is called, since somebody said so (should_count.py): `name` as answers.loose has it."""
    id = db.Column(db.Integer, primary_key=True)
    tmdb_id = db.Column(db.Integer, nullable=False)
    name = db.Column(db.String(200), nullable=False, index=True)
    __table_args__ = (db.UniqueConstraint('tmdb_id', 'name'),)


class Challenge(db.Model):
    """Members playing the same set of a game against each other, with
    kernels on the line (challenges.py). `state_json`: the questions, made as
    the first player reaches each one, so everyone gets the same."""
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), nullable=False, index=True)
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    kind = db.Column(db.String(20), nullable=False)                      # a quiz game, or 'trivia'
    questions = db.Column(db.Integer, nullable=False, default=5)         # how many (higher or lower: one run)
    stake = db.Column(db.Integer, nullable=False, default=0)             # each player's, into the pot
    seats = db.Column(db.Integer, nullable=False, default=0)             # open to anyone in the club
    visibility = db.Column(db.String(8), nullable=False, default='players')   # players | club
    reveal = db.Column(db.String(8), nullable=False, default='sealed')   # sealed | live: scores as each finishes
    closes_at = db.Column(db.DateTime, nullable=False)                   # the deadline (naive UTC)
    status = db.Column(db.String(10), nullable=False, default='open')    # open | done | cancelled
    state_json = db.Column(db.Text, nullable=False, default='{}')
    rematch_of = db.Column(db.Integer, index=True)
    tournament_id = db.Column(db.Integer, index=True)                   # a tournament's match (tournaments.py)
    created_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    decided_at = db.Column(db.DateTime)
    creator = db.relationship('User', lazy=True)
    players = db.relationship('ChallengePlayer', backref='challenge', lazy='selectin', cascade='all, delete-orphan',
                              order_by='ChallengePlayer.id')
    bets = db.relationship('ChallengeBet', backref='challenge', lazy='selectin', cascade='all, delete-orphan',
                           order_by='ChallengeBet.id')


class ChallengePlayer(db.Model):
    """Someone in a challenge: invited (or took an open seat), then their run."""
    id = db.Column(db.Integer, primary_key=True)
    challenge_id = db.Column(db.Integer, db.ForeignKey('challenge.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    # invited | accepted | declined | expired (never answered) | finished | forfeit (accepted, never played)
    status = db.Column(db.String(10), nullable=False, default='invited')
    seat = db.Column(db.Boolean, default=False)                          # took an open seat (wasn't invited)
    progress_json = db.Column(db.Text, nullable=False, default='{}')     # where they are, their answers, the timer
    score = db.Column(db.Integer, nullable=False, default=0)
    took_ms = db.Column(db.Integer, nullable=False, default=0)           # time spent answering
    finished_at = db.Column(db.DateTime)
    net = db.Column(db.Integer)                                          # kernels won (+) or lost (−), once decided
    user = db.relationship('User', lazy='joined')
    __table_args__ = (db.UniqueConstraint('challenge_id', 'user_id'),)


class ChallengeBet(db.Model):
    """A member backing a player: the backing pot goes to whoever backed the winner."""
    id = db.Column(db.Integer, primary_key=True)
    challenge_id = db.Column(db.Integer, db.ForeignKey('challenge.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    backing_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    amount = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    net = db.Column(db.Integer)
    user = db.relationship('User', lazy=True, foreign_keys=[user_id])
    backing = db.relationship('User', lazy=True, foreign_keys=[backing_id])
    __table_args__ = (db.UniqueConstraint('challenge_id', 'user_id'),)


class Closest(db.Model):
    """Closest without going over (closest.py): one film, and what a club's members think it made."""
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), nullable=False, index=True)
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    tmdb_id = db.Column(db.Integer, nullable=False)
    title = db.Column(db.String(200), nullable=False)
    year = db.Column(db.Integer)
    poster_url = db.Column(db.String(300))
    made = db.Column(db.BigInteger, nullable=False)                      # worldwide, in dollars, as TMDB had it when it was started
    closes_at = db.Column(db.DateTime, nullable=False)                   # naive UTC
    status = db.Column(db.String(10), nullable=False, default='open')    # open | done | cancelled
    created_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    decided_at = db.Column(db.DateTime)
    creator = db.relationship('User', lazy=True)
    guesses = db.relationship('ClosestGuess', backref='closest', lazy='selectin', cascade='all, delete-orphan', order_by='ClosestGuess.id')
    visibility = 'club'                                                  # (stakes.announce asks: the whole club sees every one)


class ClosestGuess(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    closest_id = db.Column(db.Integer, db.ForeignKey('closest.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    amount = db.Column(db.BigInteger, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    earned = db.Column(db.Integer)                                       # kernels, once it's decided
    user = db.relationship('User', lazy='joined')
    __table_args__ = (db.UniqueConstraint('closest_id', 'user_id'),)


class Tournament(db.Model):
    """A bracket of 1-v-1 challenges (tournaments.py): double elimination, or
    a round robin and a final. Each match is a Challenge with tournament_id."""
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), nullable=False, index=True)
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    format = db.Column(db.String(12), nullable=False, default='double')  # double | round_robin
    rounds_json = db.Column(db.Text, nullable=False, default='[]')       # each match's games: [{kind | 'random', questions}]
    stake = db.Column(db.Integer, nullable=False, default=0)             # each entrant's, into the prize pot
    payout = db.Column(db.String(6), nullable=False, default='all')      # all | top3 (60 / 30 / 10)
    seats = db.Column(db.Integer, nullable=False, default=0)             # open to anyone in the club
    seeding = db.Column(db.String(8), nullable=False, default='random')  # random | record
    match_time = db.Column(db.String(8), nullable=False, default='day')  # each match's deadline once it opens
    visibility = db.Column(db.String(8), nullable=False, default='club')     # players | club
    reveal = db.Column(db.String(8), nullable=False, default='sealed')   # each match's scores: sealed | live
    closes_at = db.Column(db.DateTime, nullable=False)                   # entries close (then it starts)
    status = db.Column(db.String(10), nullable=False, default='open')    # open | running | done | cancelled
    created_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    started_at = db.Column(db.DateTime)
    decided_at = db.Column(db.DateTime)
    creator = db.relationship('User', lazy=True)
    players = db.relationship('TournamentPlayer', backref='tournament', lazy=True, cascade='all, delete-orphan',
                              order_by='TournamentPlayer.id')
    matches = db.relationship('TournamentMatch', backref='tournament', lazy=True, cascade='all, delete-orphan',
                              order_by='TournamentMatch.id')
    bets = db.relationship('TournamentBet', backref='tournament', lazy=True, cascade='all, delete-orphan',
                           order_by='TournamentBet.id')


class TournamentPlayer(db.Model):
    """An entrant: invited (or took an open seat), then their seed and how they finished."""
    id = db.Column(db.Integer, primary_key=True)
    tournament_id = db.Column(db.Integer, db.ForeignKey('tournament.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    status = db.Column(db.String(10), nullable=False, default='invited')  # invited | accepted | declined | expired
    seat = db.Column(db.Boolean, default=False)
    seed = db.Column(db.Integer)
    place = db.Column(db.Integer)                                        # 1–3, once decided
    net = db.Column(db.Integer)
    user = db.relationship('User', lazy=True)
    __table_args__ = (db.UniqueConstraint('tournament_id', 'user_id'),)


class TournamentMatch(db.Model):
    """One match in the bracket. Each side comes from a seed, another match's
    winner or loser, or the round robin's standings; once both are known it's
    played as a challenge. A side of 0 is nobody (a bye: the other goes through)."""
    id = db.Column(db.Integer, primary_key=True)
    tournament_id = db.Column(db.Integer, db.ForeignKey('tournament.id'), nullable=False, index=True)
    key = db.Column(db.String(12), nullable=False)                       # W1-0, L2-1, GF · R1-0, F
    section = db.Column(db.String(8), nullable=False)                    # winners | losers | final | league
    round = db.Column(db.Integer, nullable=False)
    slot = db.Column(db.Integer, nullable=False)
    a_from = db.Column(db.String(20), nullable=False)                    # seed:3 · winner:W1-0 · loser:W1-1 · place:1
    b_from = db.Column(db.String(20), nullable=False)
    a_id = db.Column(db.Integer)                                         # None: not known yet · 0: nobody
    b_id = db.Column(db.Integer)
    challenge_id = db.Column(db.Integer)                                 # 0 while it's being made
    winner_id = db.Column(db.Integer)
    loser_id = db.Column(db.Integer)
    decided_at = db.Column(db.DateTime)
    __table_args__ = (db.UniqueConstraint('tournament_id', 'key'),)


class TournamentBet(db.Model):
    """A member backing an entrant to win it all: the backing pot goes to whoever backed the champion."""
    id = db.Column(db.Integer, primary_key=True)
    tournament_id = db.Column(db.Integer, db.ForeignKey('tournament.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    backing_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    amount = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    net = db.Column(db.Integer)
    user = db.relationship('User', lazy=True, foreign_keys=[user_id])
    backing = db.relationship('User', lazy=True, foreign_keys=[backing_id])
    __table_args__ = (db.UniqueConstraint('tournament_id', 'user_id'),)


class PoolFilm(db.Model):
    """A well-known film from TMDB (R15, film_pool.py): trivia's wider pool
    and its look-alike wrong answers. Refreshed weekly; who directed it, its
    tagline and cast are looked up ahead of time (film_facts.py), or when a question needs them."""
    id = db.Column(db.Integer, primary_key=True)
    tmdb_id = db.Column(db.Integer, unique=True, nullable=False)
    title = db.Column(db.String(200), nullable=False)
    year = db.Column(db.Integer)
    genres = db.Column(db.Text)
    popularity = db.Column(db.Float)
    vote_count = db.Column(db.Integer)
    poster_url = db.Column(db.String(500))
    refreshed_at = db.Column(db.DateTime)
    director = db.Column(db.String(200))
    tagline = db.Column(db.String(500))
    cast_json = db.Column(db.Text)                            # JSON: [{name, character}, …] (top billed)
    details_at = db.Column(db.DateTime)


class FilmFacts(db.Model):
    """What TMDB has on a film for the games, ours or the pool's, looked up ahead of time (film_facts.py). Photos and
    stills are TMDB's file names. cast_names '': it has nothing on this one. `asked_at` is the clock for everything we
    keep of TMDB's about the film (tmdb_terms.py); tries 0: it hasn't answered yet. `missing_at`: when it said, once, that
    it has no such film. It's believed the second time, a day later."""
    tmdb_id = db.Column(db.Integer, primary_key=True, autoincrement=False)
    directors_json = db.Column(db.Text)                       # JSON: [[person's id, name, photo], …]
    cast_json = db.Column(db.Text)                            # JSON: [[id, name, photo, character], …], top billed first
    cast_names = db.Column(db.Text, nullable=False, default='')      # everyone in it, a line each
    stills_json = db.Column(db.Text)                          # JSON: [still, …], without words on them, best first
    runtime = db.Column(db.Integer)
    language = db.Column(db.String(8))
    series_id = db.Column(db.Integer)                         # TMDB's collection
    genres = db.Column(db.Text)                               # TMDB's alone (a film of ours has OMDb's too)
    revenue = db.Column(db.BigInteger)                        # worldwide, in the dollars of the day (compare.py says which mean something)
    budget = db.Column(db.BigInteger)
    audience = db.Column(db.Float)                            # its users' score, of 10…
    votes = db.Column(db.Integer)                             # …and how many of them gave one
    keywords_json = db.Column(db.Text)                        # JSON: [what it's about, …]
    posters_json = db.Column(db.Text)                         # JSON: [a poster with no words on it, …], best first
    also_json = db.Column(db.Text)                            # JSON: [what else it's called in English, …] (answers.py)
    asked_for = db.Column(db.Integer, nullable=False, default=0)      # which of the above it was asked for: film_facts.WANTS
    critics = db.Column(db.Integer)                           # OMDb's (film_scores.py): Rotten Tomatoes, of 100
    oscars = db.Column(db.Integer)                            # and the Oscars it won. None: it wasn't up for any
    scores_at = db.Column(db.DateTime)                        # when OMDb said
    imdb_id = db.Column(db.String(20))                        # what OMDb has its plot under (emoji_plots.py)
    asked_at = db.Column(db.DateTime, nullable=False)
    missing_at = db.Column(db.DateTime)
    tries = db.Column(db.Integer, nullable=False, default=1)


class EmojiPlot(db.Model):
    """A film's plot as emojis (R15, the Emoji plot game): asked of the AI once
    per film and kept (emoji_plots.py). key: film_pool's ('film:<id>' / 'tmdb:<id>').
    emojis '': OMDb has no plot of it worth telling, so it isn't asked about again."""
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(40), unique=True, nullable=False)
    emojis = db.Column(db.String(80), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())


class ReviewClues(db.Model):
    """The best lines of TMDB's reviews of a film, none of which name it (Guess from the reviews: review_clues.py), read
    ahead of time. `asked_at` is when, and its six months run from there. count 0: there was nothing to use."""
    tmdb_id = db.Column(db.Integer, primary_key=True, autoincrement=False)
    lines_json = db.Column(db.Text, nullable=False)           # JSON: [line, …]
    count = db.Column(db.Integer, nullable=False)
    asked_at = db.Column(db.DateTime, nullable=False)


class EmojiPlotChoice(db.Model):
    """What a club said of a puzzle: it may come up there, or not (emoji_plots.for_club). The puzzle
    (key: EmojiPlot's) is everyone's; the choice is that club's alone."""
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), nullable=False, index=True)
    key = db.Column(db.String(40), nullable=False)
    ok = db.Column(db.Boolean, nullable=False)
    decided_by = db.Column(db.Integer, db.ForeignKey('user.id'))
    decided_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    __table_args__ = (db.UniqueConstraint('group_id', 'key'),)


class EmojiSuggestion(db.Model):
    """A member's own puzzle for a film (key: as EmojiPlot's), for that club alone. ok None: no organizer or admin has said yes
    or no yet. It goes with its writer's account. An id is never used again: a yes is to the emojis somebody was looking at."""
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    key = db.Column(db.String(40), nullable=False)
    emojis = db.Column(db.String(80), nullable=False)
    ok = db.Column(db.Boolean)
    decided_by = db.Column(db.Integer, db.ForeignKey('user.id'))
    decided_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    user = db.relationship('User', lazy=True, foreign_keys=[user_id])
    __table_args__ = (db.UniqueConstraint('group_id', 'user_id', 'key'), {'sqlite_autoincrement': True})


class StillOut(db.Model):
    """A film's still (or poster) that Name the film never asks about again, in any club: the title's in it, say (stills.py, whose
    name for it this is; TMDB's address for it isn't kept)."""
    id = db.Column(db.Integer, primary_key=True)
    tmdb_id = db.Column(db.Integer, nullable=False)
    still = db.Column(db.String(12), nullable=False)
    decided_by = db.Column(db.Integer, db.ForeignKey('user.id'))
    decided_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    __table_args__ = (db.UniqueConstraint('tmdb_id', 'still'),)


class FilmPlot(db.Model):
    """How OMDb's plot of a film begins (film_plots.py). text '': it has none worth telling."""
    tmdb_id = db.Column(db.Integer, primary_key=True, autoincrement=False)
    text = db.Column(db.Text, nullable=False)
    asked_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())


class TriviaAnswer(db.Model):
    """One member's answer to a question of the day — one try each."""
    id = db.Column(db.Integer, primary_key=True)
    question_id = db.Column(db.Integer, db.ForeignKey('trivia_question.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    choice = db.Column(db.Integer, nullable=False)
    correct = db.Column(db.Boolean, nullable=False)
    source = db.Column(db.String(10))                         # 'site' | 'discord'
    answered_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    question = db.relationship('TriviaQuestion', lazy=True)
    __table_args__ = (db.UniqueConstraint('question_id', 'user_id'),)


class SavedSearch(db.Model):
    """A Browse search someone wants alerts for (R10a): when a theatre books a
    film that fits it, they get an alert (see notify.alert_saved_searches).
    `params_json`: the filters (notify.search_params), never a date window."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'))    # the club's theatres; None = the city's
    city = db.Column(db.String(20))                                 # whose theatres (None: the owner's city)
    params_json = db.Column(db.Text, nullable=False)
    label = db.Column(db.String(200), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    user = db.relationship('User', lazy=True)
    hits = db.relationship('SavedSearchHit', lazy=True, cascade='all, delete-orphan', backref='search')


class SavedSearchHit(db.Model):
    """A film already fitting a saved search at a theatre, so it alerts once.
    Forgotten when the film has been gone a few days (a later booking alerts
    again)."""
    id = db.Column(db.Integer, primary_key=True)
    search_id = db.Column(db.Integer, db.ForeignKey('saved_search.id'), nullable=False, index=True)
    movie_id = db.Column(db.Integer, db.ForeignKey('movie.id'), nullable=False)
    theatre_id = db.Column(db.Integer, db.ForeignKey('theatre.id'), nullable=False)
    seen_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    __table_args__ = (db.UniqueConstraint('search_id', 'movie_id', 'theatre_id'),)


class Notification(db.Model):
    """A personal alert (R8), e.g. a film on your watchlist got showings. Kept
    for the bell; also sent by Discord DM / email (and push) as your
    notification setting says, bundled per scrape run (see notify.py)."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    kind = db.Column(db.String(20), nullable=False)       # 'showings' | 'announced' | 'on_sale' | 'search'
    movie_id = db.Column(db.Integer, db.ForeignKey('movie.id'))
    theatre_id = db.Column(db.Integer, db.ForeignKey('theatre.id'))
    payload_json = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=lambda: core._utcnow_naive())
    ready_at = db.Column(db.DateTime)       # the scrape run finished: send it
    read_at = db.Column(db.DateTime)
    cleared_at = db.Column(db.DateTime)     # cleared from the bell; kept so it isn't sent again
    channels = db.Column(db.String(40), default='')       # where to send it, decided when made
    discord_at = db.Column(db.DateTime)
    email_at = db.Column(db.DateTime)
    push_at = db.Column(db.DateTime)
    user = db.relationship('User', lazy=True)
    movie = db.relationship('Movie', lazy=True)
    theatre = db.relationship('Theatre', lazy=True)


class RSVP(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    showtime_id = db.Column(db.Integer, db.ForeignKey('showtime.id'), nullable=False, index=True)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), index=True)
    status = db.Column(db.String(20), nullable=False)  # 'going', 'maybe', 'not_going'
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))  # last status change
    __table_args__ = (db.UniqueConstraint('user_id', 'showtime_id', 'group_id'),
                      db.Index('ux_rsvp_personal', 'user_id', 'showtime_id', unique=True,       # one personal plan each
                               sqlite_where=db.text('group_id IS NULL')))


class Attendance(db.Model):
    """Whether someone actually made it to a screening, answered afterwards (an
    RSVP is only the plan). Personal, not per group; read them through check_ins.py,
    which knows what a club's admins said too. status None means the bot asked by
    DM and there's no answer yet."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    showtime_id = db.Column(db.Integer, db.ForeignKey('showtime.id'), nullable=False, index=True)
    status = db.Column(db.String(10))          # 'went' | 'missed' | None
    source = db.Column(db.String(10))          # 'site' | 'discord' | 'letterboxd' | 'post' | 'message' | 'photo' | 'tap' (stubs.py) | 'lb_admin' (from a diary an admin connected)
    prompted_at = db.Column(db.DateTime)       # when the bot DMed about it
    answered_at = db.Column(db.DateTime)
    showtime = db.relationship('Showtime', lazy=True)
    __table_args__ = (db.UniqueConstraint('user_id', 'showtime_id'),)


class Reaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    showtime_id = db.Column(db.Integer, db.ForeignKey('showtime.id'), nullable=False, index=True)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), index=True)
    emoji = db.Column(db.String(10), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    user = db.relationship('User', lazy=True)
    __table_args__ = (db.UniqueConstraint('user_id', 'showtime_id', 'group_id', 'emoji'),)


class Message(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    showtime_id = db.Column(db.Integer, db.ForeignKey('showtime.id'), nullable=False, index=True)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), index=True)
    body = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    # Where it was written: 'site', 'discord' (typed in a screening thread), or
    # 'discord_bot' (posted by the bot for a member via a Discuss button). None = from before threads existed.
    source = db.Column(db.String(12))
    discord_message_id = db.Column(db.String(30), index=True)   # its copy/original in the thread
    # R3d: site comments go to the screening's Discord thread only when the
    # writer leaves "also post in Discord" on (None = from before the choice).
    to_discord = db.Column(db.Boolean)
    user = db.relationship('User', lazy=True)

    @property
    def deletable_on_site(self):
        """The bot can remove its own posts from Discord, but not a member's typed
        message — those are deleted in Discord (which then removes the site copy)."""
        return self.source != 'discord'


class ShowtimeThread(db.Model):
    """A screening's discussion thread in the club's #movies channel, mirrored
    with the site discussion for one group. Created on the first comment."""
    id = db.Column(db.Integer, primary_key=True)
    showtime_id = db.Column(db.Integer, db.ForeignKey('showtime.id'), nullable=False)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), nullable=False)
    guild_id = db.Column(db.String(30), nullable=False)
    channel_id = db.Column(db.String(30), nullable=False)
    thread_id = db.Column(db.String(30), nullable=False, unique=True)
    starter_message_id = db.Column(db.String(30))
    card_dirty = db.Column(db.Boolean, default=False)       # RSVPs changed: refresh the starter card
    card_refreshed_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    __table_args__ = (db.UniqueConstraint('showtime_id', 'group_id'),)

    @property
    def url(self):
        return f'https://discord.com/channels/{self.guild_id}/{self.thread_id}'


class DiscordPost(db.Model):
    """Something a member chose to post in Discord: their RSVPs (from the site,
    batched, in the club's channel; from Discord, one line each, where they
    pressed it), one of their stats, their month, their bingo card, a "who's in?" invite for a screening, a poll announcement or
    its results, or a request to start a screening's thread. The bot posts it once `post_at` passes, keeps it up to date while
    `dirty`, and deletes it when what it shows is gone."""
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), nullable=False, index=True)
    kind = db.Column(db.String(16), nullable=False)        # rsvp | invite | stat | recap | bingo | poll | poll_results | poll_call | thread | …
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    ref_id = db.Column(db.Integer)                          # showtime (invite, thread) or poll id
    note = db.Column(db.String(200))                        # what they added to it; for a stat, a month or a bingo card, which one
    status = db.Column(db.String(12), default='pending')    # pending | posted | removed | cancelled
    post_at = db.Column(db.DateTime, nullable=False)        # local time, like showtimes
    dirty = db.Column(db.Boolean, default=False)
    message_id = db.Column(db.String(30))
    channel_id = db.Column(db.String(30))                   # said from Discord: the channel it was said in; none: the club's
    jump_url = db.Column(db.String(200))
    posted_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.now)
    user = db.relationship('User', lazy=True)
    rsvps = db.relationship('SharedRsvp', backref='post', lazy=True, cascade='all, delete-orphan')


class PollDraft(db.Model):
    """An AI-drafted poll (R6a), kept so the editor (site) or "Create now"
    (Discord) can pick it up. Becomes a poll only when someone creates it."""
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    prompt = db.Column(db.String(300), nullable=False)
    data_json = db.Column(db.Text, nullable=False)
    poll_id = db.Column(db.Integer)                 # once created
    created_at = db.Column(db.DateTime, default=datetime.now)


class AwardsList(db.Model):
    """A year's nominations for an awards show (awards.py), looked up once and
    kept: every club's ballot is made from it. `data_json`: whether they're
    out, when they're due, the ceremony's date, and the categories found."""
    id = db.Column(db.Integer, primary_key=True)
    show = db.Column(db.String(20), nullable=False)
    year = db.Column(db.Integer, nullable=False)              # the ceremony's
    data_json = db.Column(db.Text, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    __table_args__ = (db.UniqueConstraint('show', 'year'),)


class PosterColor(db.Model):
    """A poster's color, by the picture's address (poster_colors.py). '' = it
    was read and has no strong color."""
    url = db.Column(db.String(500), primary_key=True)
    color = db.Column(db.String(7), nullable=False)
    read_at = db.Column(db.DateTime)


class SharedRsvp(db.Model):
    """One screening in an RSVP post (several quick RSVPs share one post)."""
    id = db.Column(db.Integer, primary_key=True)
    post_id = db.Column(db.Integer, db.ForeignKey('discord_post.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    showtime_id = db.Column(db.Integer, db.ForeignKey('showtime.id'), nullable=False)


class DiscordDeletion(db.Model):
    """A site-deleted comment whose copy in a Discord thread the bot must remove."""
    id = db.Column(db.Integer, primary_key=True)
    thread_id = db.Column(db.String(30), nullable=False)
    discord_message_id = db.Column(db.String(30), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    done_at = db.Column(db.DateTime)


# ─── Poll Models ─────────────────────────────────────────────────────────────

class Poll(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('group.id'), nullable=False)
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, default='')
    poll_type = db.Column(db.String(20), default='standard')  # 'standard' | 'prediction'
    scoring_mode = db.Column(db.String(20), default='none')   # one of poll_rules.MODES
    rules_json = db.Column(db.Text)                           # that mode's settings (poll_rules); None: its defaults
    status = db.Column(db.String(20), default='open')         # 'open' | 'closed' | 'scored'
    # When members see the answers (scored polls): 'final' — all at once, when
    # it's finalized; 'live' — each as it's set, and that category stops
    # taking votes (timing counts). Kernels reach totals at finalize either way.
    reveal = db.Column(db.String(8), default='final')
    # A live poll posted in Discord, as answers come in: 'post' — the poll's
    # own post keeps its standings up to date; 'feed' — each answer goes up as
    # a new reply under it ("Called: …"); 'both' (the default).
    live_discord = db.Column(db.String(6), default='both')
    closes_at = db.Column(db.DateTime, nullable=True)          # voting deadline (naive UTC); closes by itself
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    closed_at = db.Column(db.DateTime, nullable=True)
    scored_at = db.Column(db.DateTime, nullable=True)

    group = db.relationship('Group', lazy=True)
    creator = db.relationship('User', lazy=True)
    categories = db.relationship('PollCategory', backref='poll', lazy=True, cascade='all, delete-orphan',
                                 order_by='PollCategory.sort_order')

    @property
    def live(self):
        return self.reveal == 'live' and self.scoring_mode != 'none'

    def answer_shown(self, cat):
        """May members see this category's answer yet?"""
        return bool(cat.correct_option_id) and (self.status == 'scored' or self.live)

    def has_votes(self):
        return PollVote.query.join(PollCategory).filter(PollCategory.poll_id == self.id).first() is not None

    def to_dict(self, include_categories=False, user_id=None, runner=False):
        """`runner`: the viewer runs the club, so sees the answers they've
        saved (`saved_answer`) before members do."""
        city = places.club_city(self.group)
        d = {
            'id': self.id,
            'group_id': self.group_id,
            'created_by': self.created_by,
            'creator_name': self.creator.name if self.creator else None,
            'title': self.title,
            'description': self.description or '',
            'poll_type': self.poll_type,
            'scoring_mode': self.scoring_mode,
            'rules': poll_rules.of(self),
            'status': self.status,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'closed_at': self.closed_at.isoformat() if self.closed_at else None,
            'category_count': len(self.categories),
            'reveal': self.reveal or 'final',
            'live_discord': self.live_discord or 'both',
            # The deadline: when (UTC, for "in 2 hours") and as the club's city's wall clock (to show and edit)
            'closes_at': core.utc_iso(self.closes_at),
            'closes_at_local': places.from_utc(self.closes_at, city).isoformat(timespec='minutes') if self.closes_at else None,
            'decided': sum(1 for c in self.categories if self.answer_shown(c)),
        }
        if include_categories:
            d['categories'] = [c.to_dict(user_id=user_id, show_winner=self.answer_shown(c), runner=runner)
                               for c in self.categories]
        return d


class PollCategory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    poll_id = db.Column(db.Integer, db.ForeignKey('poll.id'), nullable=False, index=True)
    title = db.Column(db.String(200), nullable=False)
    sort_order = db.Column(db.Integer, default=0)
    correct_option_id = db.Column(db.Integer, nullable=True)

    options = db.relationship('PollOption', backref='category', lazy=True, cascade='all, delete-orphan',
                              order_by='PollOption.sort_order')
    votes = db.relationship('PollVote', backref='category', lazy=True, cascade='all, delete-orphan')

    def to_dict(self, user_id=None, show_winner=False, runner=False):
        d = {
            'id': self.id,
            'title': self.title,
            'sort_order': self.sort_order,
            'options': [o.to_dict() for o in self.options],
            'correct_option_id': self.correct_option_id if show_winner else None,
            'vote_count': len(self.votes),
            # A live poll's decided category takes no more votes.
            'locked': bool(self.correct_option_id) and self.poll.live,
        }
        if runner:
            d['saved_answer'] = self.correct_option_id
        user_votes = [v for v in self.votes if v.user_id == user_id] if user_id else []
        if show_winner and user_votes:
            d['your_kernels'] = poll_rules.earned(self.poll.scoring_mode, poll_rules.of(self.poll), user_votes, self.correct_option_id)
        if user_id:
            if user_votes:
                if self.poll.scoring_mode == 'ranked':
                    d['user_votes'] = sorted(
                        [{'option_id': v.option_id, 'rank': v.rank} for v in user_votes],
                        key=lambda x: x['rank'] or 99
                    )
                else:
                    uv = user_votes[0]
                    d['user_vote'] = {
                        'option_id': uv.option_id,
                        'confidence': uv.confidence,
                        'rank': uv.rank,
                    }
        # How everyone voted: only once you've picked here, or voting has closed,
        # so nobody is swayed before choosing.
        if user_votes or show_winner or self.poll.status != 'open':
            dist = {}
            for v in self.votes:
                dist[v.option_id] = dist.get(v.option_id, 0) + 1
            d['vote_distribution'] = dist
        return d


class PollOption(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    category_id = db.Column(db.Integer, db.ForeignKey('poll_category.id'), nullable=False, index=True)
    text = db.Column(db.String(300), nullable=False)
    sort_order = db.Column(db.Integer, default=0)
    extra_data = db.Column(db.Text, nullable=True)  # JSON: poster_url, details, etc.

    def to_dict(self):
        import json as _json
        extra = {}
        if self.extra_data:
            try:
                extra = _json.loads(self.extra_data)
            except Exception:
                pass
        return {
            'id': self.id,
            'text': self.text,
            'sort_order': self.sort_order,
            'extra': extra,
        }


class PollVote(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    category_id = db.Column(db.Integer, db.ForeignKey('poll_category.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    option_id = db.Column(db.Integer, db.ForeignKey('poll_option.id'), nullable=False)
    confidence = db.Column(db.Integer, default=1)  # 1-10 for confidence scoring; 1-3 (Hunch, Likely, Lock) for tiers
    rank = db.Column(db.Integer, nullable=True)     # for ranked scoring
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    user = db.relationship('User', lazy=True)
    option = db.relationship('PollOption', lazy=True)
    __table_args__ = (db.UniqueConstraint('category_id', 'user_id', 'rank'),)
