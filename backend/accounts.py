"""Everything an account owns: moved when two accounts become one, deleted with
a guest profile.

What it owns is read from the database itself: every column with a foreign key
to user (owned_columns), so a new table is covered the day it's added. User ids
kept anywhere else are listed here by hand (LOOSE, _in_results): a tournament's
bracket, a challenge's results, a bingo post. tests/backend/test_accounts.py
merges an account with a row in every table and fails if its id is left anywhere.

Where both accounts have the same row (an RSVP to one screening, a vote in one
category) the kept account's wins, except as _clash says.
"""
import json

# Columns that hold a user id without a foreign key: (model, column).
LOOSE = [('TournamentMatch', 'a_id'), ('TournamentMatch', 'b_id'), ('TournamentMatch', 'winner_id'),
         ('TournamentMatch', 'loser_id'), ('LoginToken', 'guest_user_id')]
LIVE = ('open', 'running')
IN_IT = ('accepted', 'finished')
IN = (*IN_IT, 'forfeit')                        # or left the club partway: their stake is still in
AROUND = ('invited', *IN)                       # playing, or still could
# What someone connected or chose, moved together when the kept account has none of it.
LETTERBOXD = ('letterboxd_username', 'letterboxd_sync', 'letterboxd_club_id', 'letterboxd_checkin', 'letterboxd_ratings', 'letterboxd_clues',
              'letterboxd_synced_at')
PROFILE = ('bio', 'avatar_url', 'city', 'tour_seen_at', 'share_prefs', 'notify_prefs')


def owned_columns():
    """[(model, column name, its unique column sets)]: every foreign key to user."""
    from app import db
    out = []
    for mapper in sorted(db.Model.registry.mappers, key=lambda m: m.class_.__name__):
        table = mapper.local_table
        uniques = [tuple(c.name for c in u.columns) for u in table.constraints
                   if type(u).__name__ == 'UniqueConstraint' and len(u.columns) > 1]
        for col in table.columns:
            if any(fk.column.table.name == 'user' for fk in col.foreign_keys):
                out.append((mapper.class_, col.name, [u for u in uniques if col.name in u]))
    return out


# ─── Two accounts become one ─────────────────────────────────────────────────

def merge(keep, gone):
    """Fold `gone` (a Discord-only account) into `keep` when someone links
    Discord to their site account, and hand over the Discord link."""
    from app import db
    _letterboxd(keep, gone)
    _move_everything(keep, gone)
    _profile(keep, gone)
    discord_id, handle = gone.discord_user_id, gone.discord_username
    gone.discord_user_id = None
    db.session.flush()                 # free the unique Discord id first
    keep.discord_user_id = discord_id
    keep.discord_username = keep.discord_username or handle
    import sharing
    if sharing.share_prefs(keep)['milestones'] == 'never' or keep.stats_shown is False:      # theirs to say for what the other one had up, too
        db.session.flush()
        sharing.take_down_stats(keep)
    _drop(gone)


def absorb_guest(keep, guest):
    """Fold a guest profile into an existing account. Never touches the
    account's Discord link or its profile."""
    _move_everything(keep, guest)
    _drop(guest)


def _letterboxd(keep, gone):
    """Whose Letterboxd the one account has: the kept one's, unless it has none, or
    a club's admin connected it and the other's is the member's own. An admin's guess
    that isn't kept goes with the check-ins it made; if it's the same diary as the
    member's own, it was right."""
    import letterboxd
    if not gone.letterboxd_username:
        return
    guessed = keep.letterboxd_club_id and not gone.letterboxd_club_id
    dropped = (keep if guessed else gone) if keep.letterboxd_username else None
    same = (keep.letterboxd_username or '').lower() == gone.letterboxd_username.lower()
    if dropped is not None and dropped.letterboxd_club_id:
        both_guesses = keep.letterboxd_club_id and gone.letterboxd_club_id
        if not same or both_guesses:
            letterboxd.unlink(dropped)
        else:
            letterboxd.claim(dropped)
    if keep.letterboxd_username and not guessed:
        return
    if not same:
        letterboxd.drop_diary(keep)
    for col in LETTERBOXD:
        setattr(keep, col, getattr(gone, col))


def _drop(user):
    from app import db
    db.session.flush()
    db.session.expire(user)            # so nothing it used to own is still attached to it
    db.session.delete(user)


def _move_everything(keep, gone):
    from app import LetterboxdWatch, db
    import app
    import letterboxd
    import letterboxd_export
    import stubs
    _shared_games(keep, gone)
    if keep.letterboxd_username and (gone.letterboxd_username or '').lower() != keep.letterboxd_username.lower():
        letterboxd.drop_diary(gone)                                           # their own diary, not a second one
    if LetterboxdWatch.query.filter_by(user_id=keep.id).first():                # their own import wins
        LetterboxdWatch.query.filter_by(user_id=gone.id).delete()
    elif gone.letterboxd_watch_on:
        keep.letterboxd_watch_on, keep.letterboxd_watch_imported_at = True, gone.letterboxd_watch_imported_at
        if keep.letterboxd_watch_alerts is None:
            keep.letterboxd_watch_alerts = gone.letterboxd_watch_alerts
    if keep.letterboxd_past_at:                                                 # …and so does the history they brought in
        letterboxd_export.forget(gone)
    else:
        keep.letterboxd_past_at = gone.letterboxd_past_at
    _ballots(keep, gone)
    folded = []                                                                 # stubs they both had
    with db.session.no_autoflush:
        for model, col, uniques in owned_columns():
            rows = model.query.filter(getattr(model, col) == gone.id).all()
            if len(rows) > MANY:                                                # (somebody's whole history: only the ones both have are looked at one by one)
                rows = _move_most(model, col, uniques, rows, keep)
            for row in rows:
                other = next((x for x in (_same(model, row, u, col, keep.id) for u in uniques) if x), None)
                if model.__name__ == 'Stub' and other and stubs.apart(other, row):      # an original and its remake, one from each
                    row.user_id = keep.id
                    stubs.put_on(row, row.seen_on)
                    db.session.flush()
                    continue
                if other is None:
                    setattr(row, col, keep.id)
                else:
                    _clash(other, row, keep)
                    db.session.delete(row)
                    folded += [other] if model.__name__ == 'Stub' else []
                db.session.flush()
    for name, col in LOOSE:
        model = getattr(app, name)
        model.query.filter(getattr(model, col) == gone.id).update({col: keep.id}, synchronize_session='fetch')
    stubs.no_doubles(keep)
    stubs.tell(folded)
    _to_yourself(keep)
    _in_results(keep.id, gone.id)


MANY = 200                                                 # rows of one kind


def _move_most(model, col, uniques, rows, keep):
    """The ones of these the kept account has nothing like go over together. Returns the rest."""
    from app import db
    of = lambda row, u: tuple(getattr(row, c) for c in u if c != col)
    theirs = [(u, {of(r, u) for r in model.query.filter(getattr(model, col) == keep.id)}) for u in uniques]
    alike = [row for row in rows if any(of(row, u) in has for u, has in theirs)]
    for row in set(rows) - set(alike):
        setattr(row, col, keep.id)
    db.session.flush()
    return alike


def _same(model, row, unique, col, keep_id):
    """The kept account's row that `row` would become a second one of."""
    same = {c: getattr(row, c) for c in unique if c != col}
    return model.query.filter_by(**{col: keep_id}, **same).filter(model.id != row.id).first()


def _clash(mine, theirs, keep):
    """Both had one: `mine` stays, with what counts from `theirs`."""
    from app import ROLE_RANK
    kind = type(mine).__name__
    if kind == 'GroupMembership':
        if theirs.status == 'active':
            mine.status = 'active'
        elif mine.status != 'active':                      # being out goes along: asking from the other account isn't a way back in
            mine.removed_at, mine.left_at = mine.removed_at or theirs.removed_at, mine.left_at or theirs.left_at
            mine.removed_discord_id = mine.removed_discord_id or theirs.removed_discord_id
            mine.ignored_at, mine.refused_at = mine.ignored_at or theirs.ignored_at, mine.refused_at or theirs.refused_at
        # An organizer or admin stays one. Plain membership never lifts "Read-only".
        if ROLE_RANK.get(theirs.role, 1) > ROLE_RANK.get(mine.role, 1) and theirs.role in ('organizer', 'admin'):
            mine.role = theirs.role
        mine.club_name = mine.club_name or theirs.club_name
        mine.invited_by = mine.invited_by or theirs.invited_by
    elif kind == 'EmojiSuggestion' and theirs.ok and not mine.ok:        # both wrote one for the same film: the one that's in the game stays in it
        mine.emojis, mine.ok, mine.decided_by, mine.decided_at = theirs.emojis, theirs.ok, theirs.decided_by, theirs.decided_at
    elif kind == 'Attendance' and theirs.status and (mine.status is None or mine.source == 'lb_admin'):      # their word over a guess
        mine.status, mine.source, mine.answered_at = theirs.status, theirs.source, theirs.answered_at
    elif kind == 'Stub':                                    # both logged the same film
        import stubs
        stubs.fold(mine, theirs)
    elif kind == 'KernelGift':
        mine.amount += theirs.amount
    elif kind == 'ClosestGuess' and (theirs.earned or 0) > (mine.earned or 0):       # both guessed about one film: the one that won stays
        mine.amount, mine.earned = theirs.amount, theirs.earned
    elif kind == 'PuzzlePlay' and (theirs.earned or 0, theirs.status == 'done') > (mine.earned or 0, mine.status == 'done'):      # both played one puzzle: the better
        for col in ('group_id', 'day', 'state_json', 'status', 'score', 'earned', 'finished_at'):
            setattr(mine, col, getattr(theirs, col))
    elif kind in ('ChallengePlayer', 'ChallengeBet', 'TournamentPlayer', 'TournamentBet'):
        nets = [x.net for x in (mine, theirs) if x.net is not None]
        places = [x.place for x in (mine, theirs) if getattr(x, 'place', None)]
        if kind.endswith('Player') and (theirs.status in IN_IT and mine.status not in IN_IT
                                        or theirs.status == 'forfeit' and mine.status not in IN):
            for col in mine.__table__.columns.keys():       # one of them was in it, the other only invited (or quit)
                if col not in ('id', 'user_id'):
                    setattr(mine, col, getattr(theirs, col))
        if nets:                                            # decided: what both won or lost
            mine.net = sum(nets)
        if places:
            mine.place = min(places)


def _ballots(keep, gone):
    """A category's ballot is one answer (a ranked one is several rows): never half of each."""
    from app import PollVote
    voted = {v.category_id for v in PollVote.query.filter_by(user_id=keep.id)}
    if voted:
        PollVote.query.filter(PollVote.user_id == gone.id, PollVote.category_id.in_(voted)).delete()


def _shared_games(keep, gone):
    """Both accounts in one live game would be playing themselves: it's called
    off and everyone's stake comes back. So is a challenge between just the two
    of them, answered or not."""
    from app import Challenge, ChallengePlayer, Tournament, TournamentPlayer, _utcnow_naive
    import challenges

    def shared(player, game, key, statuses=IN):
        ids = lambda u: {getattr(p, key) for p in player.query.filter(player.user_id == u.id, player.status.in_(statuses))}
        both = ids(keep) & ids(gone)
        return game.query.filter(game.id.in_(both), game.status.in_(LIVE)).all() if both else []
    void = shared(ChallengePlayer, Challenge, 'challenge_id')
    for ch in shared(ChallengePlayer, Challenge, 'challenge_id', AROUND):
        others = ChallengePlayer.query.filter(ChallengePlayer.challenge_id == ch.id, ChallengePlayer.status.in_(AROUND),
                                              ChallengePlayer.user_id.notin_([keep.id, gone.id])).count()
        if ch not in void and not others and not challenges.seats_left(ch):
            void.append(ch)
    for t in shared(TournamentPlayer, Tournament, 'tournament_id'):
        void += [t, *Challenge.query.filter(Challenge.tournament_id == t.id, Challenge.status == 'open')]
    for t_id in {c.tournament_id for c in void if isinstance(c, Challenge) and c.tournament_id}:
        void += [t for t in Tournament.query.filter(Tournament.id == t_id, Tournament.status.in_(LIVE)) if t not in void]
    for game in void:
        game.status, game.decided_at = 'cancelled', _utcnow_naive()
        for b in game.bets:
            b.net = 0
        _redraw(game)


def _redraw(game):
    """Its post in Discord catches up."""
    from app import DiscordPost, Tournament
    kind = 'tournament' if isinstance(game, Tournament) else 'challenge'
    DiscordPost.query.filter(DiscordPost.kind == kind, DiscordPost.ref_id == game.id,
                             DiscordPost.status == 'posted').update({'dirty': True}, synchronize_session=False)


def _to_yourself(keep):
    """Kernels between the two accounts come back, and so does backing anyone
    (yourself or an opponent) in an undecided game you're playing in. Nobody asked themselves along."""
    from app import Challenge, ChallengeBet, ChallengePlayer, GroupMembership, KernelGift, Tournament, TournamentBet, TournamentPlayer, db
    GroupMembership.query.filter(GroupMembership.user_id == keep.id, GroupMembership.invited_by == keep.id).update({'invited_by': None})
    KernelGift.query.filter(KernelGift.giver_id == keep.id, KernelGift.recipient_id == keep.id).delete()
    for bet, player, game, key in ((ChallengeBet, ChallengePlayer, Challenge, 'challenge_id'),
                                   (TournamentBet, TournamentPlayer, Tournament, 'tournament_id')):
        for b in bet.query.filter(bet.user_id == keep.id, bet.net.is_(None)).all():
            g = db.session.get(game, getattr(b, key))
            if g and g.status in LIVE and player.query.filter(getattr(player, key) == g.id, player.user_id == keep.id, player.status.in_(AROUND)).count():
                db.session.delete(b)
                _redraw(g)


def _in_results(new, old):
    """User ids inside stored results: a challenge's winners and standings, a bingo post's winner."""
    from app import Challenge, ChallengePlayer, GamePost
    swap = lambda ids: list(dict.fromkeys(new if i == old else i for i in ids))
    for ch in Challenge.query.join(ChallengePlayer).filter(ChallengePlayer.user_id == new, Challenge.status == 'done'):
        state = json.loads(ch.state_json or '{}')
        before = json.dumps(state)
        if 'winners' in state:
            state['winners'] = swap(state['winners'])
        if 'round_winners' in state:
            state['round_winners'] = [swap(w) for w in state['round_winners']]
        standing = state.get('standing', {})
        if str(old) in standing:
            theirs = standing.pop(str(old))
            standing.setdefault(str(new), theirs)
        if json.dumps(state) != before:
            ch.state_json = json.dumps(state)
    for post in GamePost.query.filter(GamePost.kind == 'bingo_win', GamePost.ref.like(f'%:{old}:%')):
        month, _, which = post.ref.split(':')
        ref = f'{month}:{new}:{which}'
        if not GamePost.query.filter_by(group_id=post.group_id, kind=post.kind, ref=ref).first():
            post.ref = ref
        post.payload_json = json.dumps({**json.loads(post.payload_json or '{}'), 'user_id': new})
    import club_news
    club_news.merged(old, new)


def _profile(keep, gone):
    for col in PROFILE:
        if not getattr(keep, col) and getattr(gone, col):
            setattr(keep, col, getattr(gone, col))
    import sharing
    if sharing.out_since(gone) and not sharing.out_since(keep):
        sharing.keep_out(keep, True)
    for col in ('roastable', 'stats_shown'):                   # asked not to be: still so
        if getattr(gone, col) is False:
            setattr(keep, col, False)
    if not keep.calendar_token and gone.calendar_token:       # their subscribed calendar keeps working
        token, gone.calendar_token = gone.calendar_token, None
        from app import db
        db.session.flush()
        keep.calendar_token = token


# ─── An account goes ────────────────────────────────────────────────────

def delete_account(user):
    """Delete an account and everything it owned (guest profiles, invites nobody used)."""
    from app import db, Stub
    import app
    import stubs
    stubs.forget_photos(user)
    stubs.drop(Stub.query.filter_by(user_id=user.id).all(), all_of_them=True)
    for model, col, _ in owned_columns():
        mine = model.query.filter(getattr(model, col) == user.id)
        if model.__table__.columns[col].nullable:
            mine.update({col: None}, synchronize_session=False)
        elif any(r.cascade.delete for r in model.__mapper__.relationships):
            for row in mine.all():                 # one at a time, so what belongs to it goes too: SQLite gives
                db.session.delete(row)             # a deleted poll's id to the next one, along with any votes left
            db.session.flush()
        else:
            mine.delete(synchronize_session=False)
    for name, col in LOOSE:
        model = getattr(app, name)
        model.query.filter(getattr(model, col) == user.id).update({col: None}, synchronize_session=False)
    db.session.expire(user)
    db.session.delete(user)
