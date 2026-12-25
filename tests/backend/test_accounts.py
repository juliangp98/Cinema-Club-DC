"""Two accounts becoming one (linking Discord to a site account), and guest
profiles going away: nothing an account owned is left behind or lost. The
first tests put a row in every table that points at a user, whatever tables
there are, so a new one that's forgotten fails here."""
import itertools
import json
from datetime import date, datetime, timedelta

import pytest

from helpers import H, client, setup_db

_n = itertools.count(1)
# Integer columns that look like they could hold a user, but don't (tests below).
NOT_USERS = {'tmdb_id', 'ref_id', 'rematch_of', 'tournament_id', 'challenge_id', 'correct_option_id', 'home_group_id', 'poll_id', 'poster_of', 'film_id',
             'series_id'}


def fill(col):
    kind = type(col.type).__name__
    if kind in ('Integer', 'Float', 'BigInteger'):
        return 700000 + next(_n)
    return {'Date': date(2020, 1, 1) + timedelta(days=next(_n)), 'DateTime': datetime(2020, 1, 1), 'Boolean': False}.get(
        kind, f'x{next(_n)}'[:getattr(col.type, 'length', None) or 12])


def one_of_everything(uid, other):
    """A row for `uid` in every column that points at a user. {(table, column): row id}."""
    from accounts import owned_columns
    from app import db
    rows = {}
    for model, name, _ in owned_columns():
        table = model.__table__
        values = {c.name: fill(c) for c in table.columns if not c.nullable and c.default is None and not (c.primary_key and type(c.type).__name__ == 'Integer')}
        values.update({c.name: other for c in table.columns if any(fk.column.table.name == 'user' for fk in c.foreign_keys)})
        values[name] = uid
        rows[(table.name, name)] = (next(iter(table.primary_key)).name,
                                    db.session.execute(table.insert().values(**values)).inserted_primary_key[0])
    db.session.commit()
    return rows


def loose_rows(uid):
    import accounts
    import app
    rows = []
    for name, col in accounts.LOOSE:
        table = getattr(app, name).__table__
        values = {c.name: fill(c) for c in table.columns if not c.nullable and c.default is None and not (c.primary_key and type(c.type).__name__ == 'Integer')}
        rows.append((table, col, app.db.session.execute(table.insert().values(**{**values, col: uid})).inserted_primary_key[0]))
    app.db.session.commit()
    return rows


def left_behind(uid):
    from accounts import owned_columns
    from app import db
    return [(m.__table__.name, c) for m, c, _ in owned_columns() if m.query.filter(getattr(m, c) == uid).count()]


@pytest.fixture
def people():
    from app import app, db, User
    setup_db()
    with app.app_context():
        us = {n: User(name=n, email=e, discord_user_id=d, is_active=True) for n, e, d in
              (('Site', 'site@acc.test', None), ('Disco', None, '7001'), ('Pal', 'pal@acc.test', None))}
        db.session.add_all(us.values())
        db.session.commit()
        yield {n: u.id for n, u in us.items()}


def test_everything_moves(people):
    import accounts
    from app import db, User
    rows = one_of_everything(people['Disco'], people['Pal'])
    loose = loose_rows(people['Disco'])
    assert len(rows) >= 38
    accounts.merge(db.session.get(User, people['Site']), db.session.get(User, people['Disco']))
    db.session.commit()
    assert left_behind(people['Disco']) == []
    for (table, col), (pk, rid) in rows.items():
        got = db.session.execute(db.text(f'SELECT {col} FROM "{table}" WHERE {pk} = :rid'), {'rid': rid}).scalar()
        assert got == people['Site'], f"{table}.{col} didn't follow the merge"
    for table, col, rid in loose:
        assert db.session.execute(db.text(f'SELECT {col} FROM "{table.name}" WHERE id = {rid}')).scalar() == people['Site'], (table.name, col)
    assert db.session.get(User, people['Disco']) is None and db.session.get(User, people['Site']).discord_user_id == '7001'


def test_a_guest_leaves_nothing(people):
    import accounts
    from app import db, User
    rows = one_of_everything(people['Disco'], people['Pal'])
    accounts.delete_account(db.session.get(User, people['Disco']))
    db.session.commit()
    assert left_behind(people['Disco']) == [] and db.session.get(User, people['Disco']) is None
    assert rows


def test_what_they_made_goes_whole(people):
    """SQLite gives a deleted row's id to the next one, so a player or a vote left behind would turn up in someone else's game."""
    import accounts
    from app import (db, Challenge, ChallengePlayer, Poll, PollCategory, PollOption, PollVote, Tournament, TournamentPlayer, User)
    maker, pal = people['Disco'], people['Pal']
    one_of_everything(maker, pal)
    ids = {}
    for game, player, key in ((Challenge, ChallengePlayer, 'challenge_id'), (Tournament, TournamentPlayer, 'tournament_id')):
        g = game.query.filter_by(created_by=maker).first()
        db.session.add(player(**{key: g.id, 'user_id': pal}))
        ids[player, key] = g.id
    poll = Poll.query.filter_by(created_by=maker).first()
    cat = PollCategory(poll_id=poll.id, title='Best Picture')
    db.session.add(cat)
    db.session.flush()
    option = PollOption(category_id=cat.id, text='Heat')
    db.session.add(option)
    db.session.flush()
    db.session.add(PollVote(category_id=cat.id, option_id=option.id, user_id=pal))
    db.session.commit()
    ids.update({(PollCategory, 'poll_id'): poll.id, (PollOption, 'category_id'): cat.id, (PollVote, 'category_id'): cat.id})
    accounts.delete_account(db.session.get(User, maker))
    db.session.commit()
    assert [(m.__name__, k) for (m, k), was in ids.items() if m.query.filter(getattr(m, k) == was).count()] == []
    assert db.session.get(User, pal) is not None


def test_user_ids_without_a_foreign_key_are_listed():
    """A column that could hold a user id is a foreign key to user, or in accounts.LOOSE, or known not to be one."""
    import accounts
    from app import db
    loose = {(m, c) for m, c in accounts.LOOSE}
    unknown = [(m.class_.__name__, c.name) for m in db.Model.registry.mappers for c in m.local_table.columns
               if type(c.type).__name__ == 'Integer' and not c.primary_key and not c.foreign_keys
               and c.name.endswith(('_id', '_by', '_of')) and c.name not in NOT_USERS and (m.class_.__name__, c.name) not in loose]
    assert unknown == []


# ─── Linking Discord, as it's really done ────────────────────────────────────

def link(club, uid):
    """`uid` (an account made by using the bot) links to a new site account; returns its id."""
    from app import app, db, User
    with app.app_context():
        u = db.session.get(User, uid)
        u.email, u.discord_user_id = None, u.discord_user_id or f'99{uid}'
        site = User(name='Site', email=f'site{uid}@versus.test', is_active=True, discord_link_code='ABC123',
                    discord_link_code_expires=datetime.utcnow() + timedelta(hours=1))
        db.session.add(site)
        db.session.commit()
        sid, did = site.id, u.discord_user_id
    r = client().post('/api/internal/link/verify', json={'code': 'ABC123', 'discord_user_id': did, 'discord_username': 'x'}, headers=H)
    assert r.status_code == 200, r.get_data(as_text=True)
    return sid


def decided(club, winner, loser):
    """A challenge Bo and Ana finished, 3 kernels each."""
    from app import app, db, Challenge, ChallengePlayer
    with app.app_context():
        now = datetime.utcnow()
        ch = Challenge(group_id=club['G'], created_by=winner, kind='who_said', stake=3, status='done', closes_at=now, decided_at=now,
                       state_json=json.dumps({'winners': [winner], 'round_winners': [[winner]],
                                              'standing': {str(u): {'rounds_won': int(u == winner), 'score': 2, 'ms': 9} for u in (winner, loser)}}))
        db.session.add(ch)
        db.session.flush()
        db.session.add_all([ChallengePlayer(challenge_id=ch.id, user_id=u, status='finished', net=3 if u == winner else -3)
                            for u in (winner, loser)])
        db.session.commit()
        return ch.id


def test_kernels_and_wins_come_along(club):
    import challenges
    import kernels
    from app import app
    cid = decided(club, club['Bo'], club['Ana'])
    with app.app_context():
        before = kernels.breakdowns([club['Bo']], club['G'])[club['Bo']]
        won = challenges.records([club['Bo']], club['G'])[club['Bo']]
    assert before['kernels'] == 23 and won['won'] == 1
    sid = link(club, club['Bo'])
    with app.app_context():
        assert kernels.breakdowns([sid], club['G'])[sid] == before
        assert challenges.records([sid], club['G'])[sid] == won
    for path in (f"/api/challenges/{cid}", f"/api/groups/{club['G']}/leaderboard"):        # and the others' pages still open
        assert client(club['Ana']).get(path).status_code == 200, path


@pytest.mark.parametrize('kept, gone', [('forfeit', 'finished'), ('finished', 'forfeit'), ('finished', 'finished'), ('forfeit', 'forfeit')])
def test_both_accounts_in_a_decided_challenge_add_up(club, kept, gone):
    """One of them quit (3 lost), the other finished (6 won): the account they become has both, and no kernel comes from nowhere."""
    import accounts
    from app import app, db, Challenge, ChallengePlayer, User
    cid = decided(club, club['Bo'], club['Cy'])
    with app.app_context():
        ch = db.session.get(Challenge, cid)
        for p in ch.players:
            if p.user_id == club['Bo']:
                p.status, p.net = gone, 6
        db.session.add(ChallengePlayer(challenge_id=cid, user_id=club['Ana'], status=kept, net=-3))
        db.session.commit()
        accounts.merge(db.session.get(User, club['Ana']), db.session.get(User, club['Bo']))
        db.session.commit()
        db.session.refresh(ch)
        assert {p.user_id: p.net for p in ch.players} == {club['Ana']: 3, club['Cy']: -3}
        assert next(p.status for p in ch.players if p.user_id == club['Ana']) == ('forfeit' if kept == gone == 'forfeit' else 'finished')


def test_an_open_challenge_goes_on(club):
    import challenges
    from app import app, db, Group, User
    with app.app_context():
        ch, err = challenges.create(db.session.get(Group, club['G']), db.session.get(User, club['Ana']),
                                    {'opponents': [club['Bo']], 'kind': 'who_said', 'stake': 2})
        assert err is None
        cid = ch.id
    sid = link(club, club['Bo'])
    d = client(club['Ana']).get(f'/api/challenges/{cid}').json
    assert sid in [p['user']['id'] for p in d['players']] and d['status'] == 'open'
    assert client(sid).post(f'/api/challenges/{cid}/respond', json={'accept': True}).status_code == 200


def test_both_accounts_in_one_live_challenge_calls_it_off(club):
    from app import app, db, Challenge, ChallengeBet, ChallengePlayer, User
    import accounts
    with app.app_context():
        ch = Challenge(group_id=club['G'], created_by=club['Ana'], kind='who_said', stake=5, closes_at=datetime.utcnow() + timedelta(days=1))
        db.session.add(ch)
        db.session.flush()
        db.session.add_all([ChallengePlayer(challenge_id=ch.id, user_id=club[n], status='accepted') for n in ('Ana', 'Bo')])
        db.session.add(ChallengeBet(challenge_id=ch.id, user_id=club['Cy'], backing_id=club['Bo'], amount=4))
        db.session.commit()
        accounts.merge(db.session.get(User, club['Ana']), db.session.get(User, club['Bo']))
        db.session.commit()
        db.session.refresh(ch)
        assert ch.status == 'cancelled' and [p.user_id for p in ch.players] == [club['Ana']] and [b.net for b in ch.bets] == [0]


def test_a_stake_left_behind_when_leaving_a_club_comes_along(club):
    """Bo left the club partway (forfeited, stake still in the pot) and is Ana's other account, only invited."""
    from app import app, db, Challenge, ChallengePlayer, User
    import accounts
    import stakes
    with app.app_context():
        ch = Challenge(group_id=club['G'], created_by=club['Cy'], kind='who_said', stake=5, closes_at=datetime.utcnow() + timedelta(days=1))
        db.session.add(ch)
        db.session.flush()
        db.session.add_all([ChallengePlayer(challenge_id=ch.id, user_id=club[n], status=s) for n, s in
                            (('Cy', 'accepted'), ('Di', 'accepted'), ('Ana', 'invited'), ('Bo', 'forfeit'))])
        db.session.commit()
        accounts.merge(db.session.get(User, club['Ana']), db.session.get(User, club['Bo']))
        db.session.commit()
        assert {p.user_id: p.status for p in db.session.get(Challenge, ch.id).players} == {
            club['Cy']: 'accepted', club['Di']: 'accepted', club['Ana']: 'forfeit'}
        assert ch.status == 'open' and stakes.on_the_line(club['Ana'], club['G']) == 5


def test_a_challenge_between_just_the_two_of_them_is_called_off(club):
    from app import app, db, Challenge, Group, User
    import accounts
    import challenges
    with app.app_context():
        us = {n: db.session.get(User, club[n]) for n in ('Ana', 'Bo')}
        alone, _ = challenges.create(db.session.get(Group, club['G']), us['Bo'], {'opponents': [club['Ana']], 'kind': 'who_said', 'stake': 2})
        more, _ = challenges.create(db.session.get(Group, club['G']), us['Bo'], {'opponents': [club['Ana'], club['Cy']], 'kind': 'who_said', 'stake': 2})
        ids = alone.id, more.id
        accounts.merge(us['Ana'], us['Bo'])
        db.session.commit()
        db.session.expire_all()
        assert [db.session.get(Challenge, i).status for i in ids] == ['cancelled', 'open']       # Cy can still answer the other
        assert [(p.user_id, p.status) for p in db.session.get(Challenge, ids[1]).players if p.user_id == club['Ana']] == [(club['Ana'], 'accepted')]


def test_nobody_ends_up_playing_and_betting(club):
    """One account backed an opponent of the other: the bet comes back (you can't back anyone in your own game)."""
    from app import app, db, Challenge, ChallengeBet, ChallengePlayer, Tournament, TournamentBet, TournamentPlayer, User
    import accounts
    with app.app_context():
        later = datetime.utcnow() + timedelta(days=1)
        ch = Challenge(group_id=club['G'], created_by=club['Bo'], kind='who_said', stake=5, closes_at=later)
        t = Tournament(**{**{c.name: fill(c) for c in Tournament.__table__.columns if not c.nullable and c.default is None and not c.primary_key},
                          'group_id': club['G'], 'created_by': club['Bo'], 'status': 'running'})
        db.session.add_all([ch, t])
        db.session.flush()
        for player, bet, key, gid in ((ChallengePlayer, ChallengeBet, 'challenge_id', ch.id), (TournamentPlayer, TournamentBet, 'tournament_id', t.id)):
            db.session.add_all([player(**{key: gid}, user_id=club[n], status='accepted') for n in ('Bo', 'Cy')])
            db.session.add_all([bet(**{key: gid}, user_id=club[n], backing_id=club['Cy'], amount=4) for n in ('Ana', 'Di')])
        db.session.commit()
        accounts.merge(db.session.get(User, club['Ana']), db.session.get(User, club['Bo']))
        db.session.commit()
        db.session.expire_all()
        assert ch.status == 'open' and t.status == 'running'
        assert [b.user_id for b in ch.bets] == [b.user_id for b in t.bets] == [club['Di']]        # others' bets stay


def test_where_both_had_one(club):
    """The kept account's own ballot, whole; a check-in beats an unanswered
    ask; Read-only stays Read-only; kernels one gave the other come back."""
    from app import (app, db, Attendance, GroupMembership, KernelGift, Poll, PollCategory, PollOption, PollVote, Showtime, User)
    import accounts
    keep, gone, G = club['Cy'], club['Bo'], club['G']
    with app.app_context():
        shows = [s.id for s in Showtime.query.limit(2)]
        poll = Poll(title='Ranked', group_id=G, created_by=club['Ana'], scoring_mode='ranked')
        db.session.add(poll)
        db.session.flush()
        cat = PollCategory(poll_id=poll.id, title='Best')
        db.session.add(cat)
        db.session.flush()
        options = [PollOption(category_id=cat.id, text=t) for t in 'ABC']
        db.session.add_all(options)
        db.session.flush()
        db.session.add_all([PollVote(category_id=cat.id, user_id=keep, option_id=options[0].id, rank=1),
                            *[PollVote(category_id=cat.id, user_id=gone, option_id=options[2 - r].id, rank=r + 1) for r in range(3)],
                            Attendance(user_id=keep, showtime_id=shows[0], status=None),
                            Attendance(user_id=gone, showtime_id=shows[0], status='went', source='discord'),
                            KernelGift(giver_id=gone, recipient_id=keep, group_id=G, showtime_id=shows[0], week=date(2026, 3, 2), amount=5)])
        GroupMembership.query.filter_by(user_id=keep, group_id=G).first().role = 'viewer'
        db.session.commit()
        accounts.merge(db.session.get(User, keep), db.session.get(User, gone))
        db.session.commit()
        assert [(v.rank, v.option_id) for v in PollVote.query.filter_by(user_id=keep)] == [(1, options[0].id)]
        [a] = Attendance.query.filter_by(user_id=keep, showtime_id=shows[0])
        assert (a.status, a.source) == ('went', 'discord')
        assert GroupMembership.query.filter_by(user_id=keep, group_id=G).first().role == 'viewer'
        assert KernelGift.query.filter_by(giver_id=keep).count() == 0
        assert sum(g.amount for g in KernelGift.query.filter_by(recipient_id=keep)) == 40         # 20 each, from Gift


def test_choices_come_along(people):
    """What someone chose on their Discord account still holds: not sharing, not being roasted, their calendar link."""
    import accounts
    from app import db, User
    site, disco = db.session.get(User, people['Site']), db.session.get(User, people['Disco'])
    disco.share_prefs, disco.roastable, disco.stats_shown, disco.calendar_token = json.dumps({'challenge': 'never'}), False, False, 'tok'
    disco.letterboxd_username, disco.letterboxd_sync, disco.letterboxd_checkin = 'disco', True, 'always'
    db.session.commit()
    accounts.merge(site, disco)
    db.session.commit()
    assert json.loads(site.share_prefs) == {'challenge': 'never'} and site.roastable is site.stats_shown is False and site.calendar_token == 'tok'
    assert (site.letterboxd_username, site.letterboxd_sync, site.letterboxd_checkin) == ('disco', True, 'always')
