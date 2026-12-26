"""What a club's admin can change for a member, on the site and through the bot's
API: who may, what each change does, the log, undo, and telling the member."""
from datetime import datetime, timedelta

import pytest

from helpers import H, client
from letterboxd_club import TODAY, attendance, club, connect  # noqa: F401 — the fixture


def edit(c, who='Ana', by='Adm', **data):
    return client(c[by]).post(f"/api/groups/{c['slug']}/members/{c[who]}/edit", json=data)


def page(c, who='Ana', by='Adm'):
    return client(c[by]).get(f"/api/groups/{c['slug']}/members/{c[who]}/edit").json


def bell(c, who='Ana'):
    return [n for n in client(c[who]).get('/api/notifications').json['items'] if n['kind'] == 'member_edit']


def user(uid):
    from app import app, db, User
    with app.app_context():
        u = db.session.get(User, uid)
        return u.letterboxd_username, bool(u.letterboxd_sync), u.letterboxd_club_id


def another_club(c, name='Other', admin='Bo', members=('Ana',)):
    from app import app, db, Group, GroupMembership
    with app.app_context():
        g = Group(name=name, slug=name.lower(), created_by=c[admin])
        db.session.add(g)
        db.session.flush()
        db.session.add(GroupMembership(user_id=c[admin], group_id=g.id, role='admin', status='active'))
        for m in members:
            db.session.add(GroupMembership(user_id=c[m], group_id=g.id, role='member', status='active'))
        db.session.commit()
        return g.id


# ─── Who may ──────────────────────────────────────────────────────────────────

def test_only_an_admin_of_a_club_the_member_is_in(club):
    from app import app, db, GroupMembership
    other = another_club(club, members=())
    assert edit(club, by='Bo', do='kernels', amount=5, note='x').status_code == 403                    # a member
    assert client().post(f"/api/groups/{club['slug']}/members/{club['Ana']}/edit", json={'do': 'kernels'}).status_code == 401
    assert client(club['Bo']).post(f"/api/groups/other/members/{club['Ana']}/edit",                     # an admin, but not of her club
                                   json={'do': 'kernels', 'amount': 5, 'note': 'x'}).status_code == 404
    with app.app_context():
        GroupMembership.query.filter_by(user_id=club['Bo'], group_id=1).one().role = 'organizer'
        GroupMembership.query.filter_by(user_id=club['Ana'], group_id=1).one().status = 'pending'
        db.session.commit()
    assert edit(club, by='Bo', do='name', name='Ana B').status_code == 403                             # an organizer
    assert edit(club, do='name', name='Ana B').status_code == 404                                      # not in the club yet
    assert other and edit(club, who='Bo', do='email', email='x@y.z').status_code == 400                # nothing else is theirs to change


def test_a_days_worth_of_changes(club, monkeypatch):
    import member_edits
    monkeypatch.setattr(member_edits, 'PER_DAY', 2)
    codes = [edit(club, do='kernels', amount=1, note='x').status_code for _ in range(3)]
    assert codes == [200, 200, 429]


# ─── Letterboxd ───────────────────────────────────────────────────────────────

def test_connecting_a_members_letterboxd(club):
    r = edit(club, do='letterboxd', username='https://letterboxd.com/ana/films/')
    assert r.status_code == 200 and r.json['letterboxd'] == {'username': 'ana', 'connected': True, 'by_admin': True}
    assert user(club['Ana']) == ('ana', True, 1)
    [n] = bell(club)
    assert n['headline'] == 'Adm connected your Letterboxd: @ana' and n['needs_answer'] and not n['read']
    mine = client(club['Ana']).get('/api/me/letterboxd').json
    assert mine['connected'] and mine['set_by']['by'] == 'Adm' and mine['ratings'] is False
    # Hers in every club once she says so
    assert client(club['Ana']).post('/api/me/letterboxd/owner', json={'mine': True}).json['set_by'] is None
    assert user(club['Ana']) == ('ana', True, None)
    [n] = bell(club)
    assert n['read'] and not n['needs_answer']
    assert client(club['Ana']).post('/api/me/letterboxd/owner', json={'mine': False}).status_code == 409   # answered


def test_not_my_account_takes_everything_back(club):
    from app import app, LetterboxdEntry
    client(club['Ana']).put('/api/me/letterboxd', json={'checkin': 'always'})
    edit(club, do='letterboxd', username='ana')
    assert attendance(club['Ana'], club['VERTIGO']) == ('went', 'lb_admin')
    gone = client(club['Ana']).post('/api/me/letterboxd/owner', json={'mine': False}).json
    assert not gone['connected'] and gone['username'] == '' and attendance(club['Ana'], club['VERTIGO']) is None
    with app.app_context():
        assert LetterboxdEntry.query.filter_by(user_id=club['Ana']).count() == 0
    [row] = page(club)['log']
    assert row['undone'] == 'They said it isn’t theirs' and not row['can_undo']
    assert edit(club, do='letterboxd', username='ANA').status_code == 409                              # her no stands
    assert edit(club, do='letterboxd', username='ana_real').status_code == 200                         # another one is a new question
    assert connect(club, username='ana').status_code == 200                                            # and she can always connect it herself


def test_check_ins_stay_once_its_hers(club):
    client(club['Ana']).put('/api/me/letterboxd', json={'checkin': 'always'})
    edit(club, do='letterboxd', username='ana')
    connect(club)                                                                                      # she connects the same one
    assert user(club['Ana']) == ('ana', True, None) and attendance(club['Ana'], club['VERTIGO']) == ('went', 'letterboxd')
    client(club['Ana']).delete('/api/me/letterboxd')
    assert attendance(club['Ana'], club['VERTIGO']) == ('went', 'letterboxd')


def test_a_members_own_letterboxd_cant_be_replaced(club):
    connect(club)
    r = edit(club, do='letterboxd', username='someone')
    assert r.status_code == 409 and 'only they can change it' in r.json['error']
    assert user(club['Ana']) == ('ana', True, None)
    assert edit(club, who='Bo', do='letterboxd', username='ana').status_code == 409                    # hers already
    assert edit(club, who='Bo', do='letterboxd', username='nobody').status_code == 400                 # no such diary
    assert edit(club, who='Bo', do='letterboxd', username='a b!').status_code == 400
    assert edit(club, who='Adm', do='letterboxd', username='adm').status_code == 400                   # their own: the usual way
    assert user(club['Bo']) == (None, False, None)


def test_it_counts_in_that_club_only(club):
    """Another club's plans, profile and games don't see a diary this one's admin connected."""
    from app import app, db, Group, RSVP, User
    other = another_club(club)
    client(club['Ana']).put('/api/me/letterboxd', json={'checkin': 'always'})
    with app.app_context():
        RSVP.query.filter_by(user_id=club['Ana'], showtime_id=club['VERTIGO']).update({'group_id': other})
        db.session.commit()
    edit(club, do='letterboxd', username='ana')
    assert attendance(club['Ana'], club['VERTIGO']) is None                                            # a plan made in the other club
    assert attendance(club['Ana'], club['NXNW']) == ('went', 'lb_admin')
    names = lambda slug, by: {m['user']['id']: m['user']['letterboxd_username'] for m in client(club[by]).get(f'/api/groups/{slug}/members').json}
    assert names(club['slug'], 'Bo')[club['Ana']] == 'ana' and names('other', 'Bo')[club['Ana']] == ''
    assert client(club['Bo']).post(f"/api/groups/other/members/{club['Ana']}/edit", json={'do': 'letterboxd', 'username': 'x'}).status_code == 409
    seen = client(club['Bo']).get(f"/api/groups/other/members/{club['Ana']}/edit").json
    assert seen['letterboxd'] is None and not seen['can_connect']
    with app.app_context():
        import bingo
        import scout
        ana = db.session.get(User, club['Ana'])
        assert 'diary' in scout.habits(ana, db.session.get(Group, 1)) and 'diary' not in scout.habits(ana, db.session.get(Group, other))
        assert bingo.Reads(1, [ana.id]).diary and not bingo.Reads(other, [ana.id]).diary


def test_disconnecting_one_tells_them(club):
    connect(club)
    assert edit(club, do='letterboxd_off').json['letterboxd'] is None
    [n] = bell(club)
    assert n['headline'] == 'Adm disconnected your Letterboxd (@ana)' and not n['needs_answer']
    assert edit(club, do='letterboxd_off').status_code == 404
    assert not page(club)['log'][0]['can_undo']
    # …and isn't a way around "one they connected themselves can't be replaced"
    again = edit(club, do='letterboxd', username='someone')
    assert again.status_code == 409 and 'Only they can' in again.json['error'] and not page(club)['can_connect']
    assert connect(club).status_code == 200
    client(club['Ana']).delete('/api/me/letterboxd')
    assert edit(club, do='letterboxd', username='someone').status_code == 200                          # she's had one since, and let it go


def test_an_admins_wrong_guess_doesnt_keep_the_owner_out(club):
    from app import app, db, MemberEdit
    client(club['Ana']).put('/api/me/letterboxd', json={'checkin': 'always'})
    edit(club, do='letterboxd', username='bo_films')
    client(club['Ana']).post('/api/notifications/read', json={})
    assert connect(club, who='Bo', username='bo_films').status_code == 200                             # he's the owner
    assert user(club['Bo']) == ('bo_films', True, None) and user(club['Ana']) == (None, False, None)
    assert attendance(club['Ana'], club['VERTIGO']) is None
    [row] = page(club)['log']
    assert row['undone'] == 'It was someone else’s' and not row['can_undo']
    assert [n['detail'] for n in bell(club) if not n['read']] == ['It was someone else’s.']
    assert edit(club, do='letterboxd', username='bo_films').status_code == 409
    assert connect(club, who='Ana', username='BO_FILMS').status_code == 409                            # his own holds
    with app.app_context():
        assert db.session.query(MemberEdit).count() == 1


def test_leaving_the_club_ends_it(club):
    edit(club, do='letterboxd', username='ana')
    edit(club, do='name', name='Nana')
    assert client(club['Ana']).delete(f"/api/groups/{club['slug']}/members/{club['Ana']}").status_code == 200
    assert user(club['Ana']) == (None, False, None)


# ─── Seen at the theatre? ─────────────────────────────────────────────────────

@pytest.fixture
def home_alone(club):
    """HOME ALONE (in the diary, no plan for it) played at AFI yesterday at 4 and 7:30."""
    from app import app, db, Movie, Showtime, Theatre, User
    with app.app_context():
        for n, did in (('Ana', '12'), ('Bo', '13')):
            db.session.get(User, club[n]).discord_user_id = did
        afi = Theatre.query.filter_by(slug='afi').first()
        m = Movie(title='HOME ALONE', tmdb_id=771, release_year='1990')
        db.session.add(m)
        db.session.flush()
        day = datetime.combine(TODAY - timedelta(days=1), datetime.min.time())
        shows = [Showtime(movie_id=m.id, theatre_id=afi.id, start_time=day.replace(hour=h, minute=mi)) for h, mi in ((16, 0), (19, 30))]
        db.session.add_all(shows)
        db.session.commit()
        return {**club, 'early': shows[0].id, 'late': shows[1].id, 'film': m.id}


def guesses(who='12'):
    """What Letterboxd's button in Discord's /profile asks about (the site asks on Your stubs: test_your_stubs.py)."""
    return bot('get', 'letterboxd/theatre', who=who).json['items']


def test_films_in_the_diary_that_were_playing_here(home_alone):
    c = home_alone
    connect(c)
    ana = client(c['Ana'])
    [g] = guesses()                                          # the two with plans are their own question
    assert g['title'] == 'HOME ALONE' and [o['showtime_id'] for o in g['options']] == [c['early'], c['late']]
    assert g['pick'] == c['late'] and attendance(c['Ana'], c['late']) is None                          # ticked, never saved for them
    assert ana.get('/api/me/letterboxd').json['at_theatre'] == 1
    r = bot('post', 'letterboxd/theatre', who='12', seen={str(g['id']): c['early']}, asked=[g['id']]).json
    assert len(r['added']) == 1 and ana.get('/api/me/letterboxd').json['at_theatre'] == 0 and attendance(c['Ana'], c['early']) == ('went', 'letterboxd')
    assert guesses('13') == []


def test_not_at_a_theatre_isnt_asked_again(home_alone):
    c = home_alone
    connect(c)
    [g] = guesses()
    assert bot('post', 'letterboxd/theatre', who='12', seen={str(g['id']): 999999}, asked=[g['id']]).json['added'] == []
    assert guesses() == [] and attendance(c['Ana'], c['late']) is None
    for junk in ({}, {'seen': [], 'asked': 'x'}, {'seen': {'a': 'b'}, 'asked': [None, {}]}):
        assert bot('post', 'letterboxd/theatre', who='12', **junk).status_code == 200


def test_one_answered_on_the_site_isnt_asked_about_again(home_alone):
    c = home_alone
    connect(c)
    ana = client(c['Ana'])
    [film] = ana.get('/api/stubs/unplaced').json['films']
    assert film['title'] == 'Home Alone' and len(guesses()) == 1
    assert ana.put(f"/api/stubs/{film['stub_id']}", json={'where': 'home'}).status_code == 200
    assert guesses() == [] and ana.get('/api/me/letterboxd').json['at_theatre'] == 0


def test_no_pick_when_two_theatres_had_it(home_alone):
    from app import app, db, Showtime, Theatre
    c = home_alone
    with app.app_context():
        nga = Theatre.query.filter(Theatre.slug != 'afi', Theatre.city == Theatre.query.filter_by(slug='afi').first().city,
                                   Theatre.is_active.isnot(False)).first()
        db.session.add(Showtime(movie_id=c['film'], theatre_id=nga.id, start_time=db.session.get(Showtime, c['late']).start_time))
        db.session.commit()
    connect(c)
    [g] = guesses()
    assert g['pick'] is None and len(g['options']) == 3


# ─── Watches ──────────────────────────────────────────────────────────────────

def test_adding_a_watch_and_taking_it_back(club):
    r = edit(club, who='Bo', do='watch', showtime_id=club['VERTIGO'])
    assert r.status_code == 200 and [w['title'] for w in r.json['watches']] == ['VERTIGO'] and r.json['kernels'] > 0
    assert attendance(club['Bo'], club['VERTIGO']) is None                                             # his own check-in isn't touched
    assert bell(club, 'Bo')[0]['headline'] == 'Adm added VERTIGO to your stubs'
    assert edit(club, who='Bo', do='watch', showtime_id=club['VERTIGO']).status_code == 409
    undone = edit(club, who='Bo', do='undo', edit_id=r.json['log'][0]['id'])
    assert undone.json['watches'] == [] and undone.json['kernels'] == 10
    assert bell(club, 'Bo') == []                                                                      # undone before they saw it


def test_a_watch_taken_off_stays_off(club):
    client(club['Ana']).post('/api/attendance', json={'showtime_id': club['VERTIGO'], 'status': 'went'})
    r = edit(club, do='watch_off', showtime_id=club['VERTIGO'])
    assert r.status_code == 200 and next(w for w in r.json['watches'] if w['title'] == 'VERTIGO')['taken_off']
    again = client(club['Ana']).post('/api/attendance', json={'showtime_id': club['VERTIGO'], 'status': 'went'})
    assert again.status_code == 403 and again.json['code'] == 'taken_off'
    client(club['Ana']).put('/api/me/letterboxd', json={'checkin': 'always'})
    connect(club)                                                                                      # nor her diary
    assert attendance(club['Ana'], club['VERTIGO']) == ('went', 'site') and attendance(club['Ana'], club['NXNW'])[0] == 'went'
    assert page(club)['kernels'] == 19                                                                 # NORTH BY NORTHWEST, and Home Alone at home
    own = {i['title']: i for i in client(club['Ana']).get(f"/api/users/{club['Ana']}/history").json['items']}
    assert own['VERTIGO']['taken_off'] and 'taken_off' not in own['NORTH BY NORTHWEST in 70mm']
    edit(club, do='undo', edit_id=page(club)['log'][0]['id'])
    assert page(club)['kernels'] == 26 and attendance(club['Ana'], club['VERTIGO']) == ('went', 'site')


def test_the_member_has_the_last_word_on_one_an_admin_added(club):
    r = edit(club, who='Bo', do='watch', showtime_id=club['VERTIGO'])
    bo = client(club['Bo'])
    history = lambda: {i['title']: i['status'] for i in bo.get(f"/api/users/{club['Bo']}/history").json['items']}
    assert history() == {'VERTIGO': 'went'}
    bo.post('/api/attendance', json={'showtime_id': club['VERTIGO'], 'status': None})                  # un-ticks it
    assert history() == {'VERTIGO': 'missed'} and page(club, 'Bo')['kernels'] == 10
    assert edit(club, who='Bo', do='watch', showtime_id=club['VERTIGO']).status_code == 200            # asked again, later
    assert page(club, 'Bo')['kernels'] == r.json['kernels']


def test_adding_one_they_only_planned_or_checked_in_to_elsewhere(club):
    from app import app, db, RSVP
    other = another_club(club)
    before = page(club)['kernels']
    r = edit(club, do='watch', showtime_id=club['VERTIGO'])                                            # she said Going, and never checked in
    assert r.status_code == 200 and r.json['kernels'] > before
    assert edit(club, do='watch', showtime_id=club['VERTIGO']).status_code == 409
    with app.app_context():
        RSVP.query.filter_by(user_id=club['Ana'], showtime_id=club['NXNW']).update({'group_id': other})
        db.session.commit()
    client(club['Ana']).post('/api/attendance', json={'showtime_id': club['NXNW'], 'status': 'went'})
    listed = lambda: club['NXNW'] in [w['showtime_id'] for w in page(club)['watches']]
    assert not listed()
    assert edit(club, do='watch', showtime_id=club['NXNW']).status_code == 200 and listed()            # nothing hints she had it already


def test_one_clubs_admins_change_nothing_in_another(club):
    """Added or taken off, it's that club's own count: board, feed, history and bingo."""
    import bingo
    import check_ins
    import kernels
    from app import app, attended_by
    other = another_club(club, admin='Adm', members=('Ana', 'Bo'))
    client(club['Ana']).post('/api/attendance', json={'showtime_id': club['VERTIGO'], 'status': 'went'})
    client(club['Ana']).post('/api/attendance', json={'showtime_id': club['NXNW'], 'status': 'went'})
    edit(club, do='watch_off', showtime_id=club['VERTIGO'])
    edit(club, who='Bo', do='watch', showtime_id=club['VERTIGO'])
    ana, bo, v, n = (club[k] for k in ('Ana', 'Bo', 'VERTIGO', 'NXNW'))
    with app.app_context():
        went = lambda uid, gid: kernels.breakdown(uid, gid)['detail']['went']
        assert (went(ana, 1), went(ana, other), went(bo, 1), went(bo, other)) == (5, 10, 5, 0)
        assert (went(ana, None), went(bo, None)) == (10, 5)                                            # all their clubs together
        assert attended_by([ana, bo], {1}) == {ana: {n}, bo: {v}} and attended_by([ana, bo], {other}) == {ana: {v, n}, bo: set()}
        assert attended_by([ana, bo], {1, other}) == {ana: {v, n}, bo: {v}} == attended_by([ana, bo])
        reads = {g: bingo.Reads(g, [ana, bo]) for g in (1, other)}
        assert [r.showtime_id for r in reads[1].went[bo]] == [v] and bo not in reads[other].went
        assert reads[1].crew == {v: 1, n: 1} and reads[other].crew == {v: 1, n: 1}
        assert check_ins.off([ana], 1) == {(ana, v)} and not check_ins.off([ana]) and not check_ins.off([ana], other)
    feed = lambda gid: {c['showtime']['id']: [u['name'] for u in c['went']] for c in
                        client(club['Adm']).get('/api/feed', query_string={'group_id': gid}).json['cards'] if c['type'] == 'screening'}
    assert feed(1)[v] == ['Bo'] and feed(other).get(v, []) == []                                       # her plan for it was made in club 1
    assert client(ana).post('/api/attendance', json={'showtime_id': v, 'status': 'went'}).status_code == 200   # still hers elsewhere
    assert not any(e['text'] for e in client(club['Adm']).get(f'/api/groups/other/members/{ana}/edit').json['log'])


def test_an_unanswered_diary_counts_in_its_club_only(club):
    import kernels
    from app import app
    other = another_club(club)
    client(club['Ana']).put('/api/me/letterboxd', json={'checkin': 'always'})
    edit(club, do='letterboxd', username='ana')
    with app.app_context():
        assert kernels.breakdown(club['Ana'], 1)['detail']['went'] == 10 and kernels.breakdown(club['Ana'], other)['detail']['went'] == 0
    client(club['Ana']).post('/api/attendance', json={'showtime_id': club['VERTIGO'], 'status': 'went'})      # she says so herself
    client(club['Ana']).post('/api/me/letterboxd/owner', json={'mine': False})
    assert attendance(club['Ana'], club['VERTIGO']) == ('went', 'site') and attendance(club['Ana'], club['NXNW']) is None


def test_undo_never_brings_back_a_disowned_diary(club):
    client(club['Ana']).put('/api/me/letterboxd', json={'checkin': 'always'})
    edit(club, do='letterboxd', username='ana')
    off = edit(club, do='watch_off', showtime_id=club['VERTIGO']).json['log'][0]['id']
    client(club['Ana']).post('/api/me/letterboxd/owner', json={'mine': False})
    assert edit(club, do='undo', edit_id=off).status_code == 200
    assert attendance(club['Ana'], club['VERTIGO']) is None


def test_watches_that_arent_this_clubs_to_change(club):
    from app import app, db, RSVP, Showtime
    other = another_club(club)
    with app.app_context():
        RSVP.query.filter_by(user_id=club['Ana'], showtime_id=club['VERTIGO']).update({'group_id': other})
        later = Showtime(movie_id=db.session.get(Showtime, club['NXNW']).movie_id, theatre_id=db.session.get(Showtime, club['NXNW']).theatre_id,
                         start_time=datetime.now() + timedelta(days=3))
        db.session.add(later)
        db.session.commit()
        later = later.id
    assert 'VERTIGO' not in [w['title'] for w in page(club)['watches']]
    elsewhere = edit(club, do='watch_off', showtime_id=club['VERTIGO'])                                # a plan she made elsewhere…
    nowhere = edit(club, who='Bo', do='watch_off', showtime_id=club['VERTIGO'])
    assert (elsewhere.status_code, elsewhere.json) == (nowhere.status_code, nowhere.json) == (404, elsewhere.json)     # …looks like none
    assert edit(club, who='Bo', do='watch', showtime_id=later).status_code == 404                      # hasn't happened
    assert edit(club, who='Bo', do='watch', showtime_id=999999).status_code == 404
    client(club['Ana']).post('/api/attendance', json={'showtime_id': club['VERTIGO'], 'status': 'went'})
    assert edit(club, do='watch_off', showtime_id=club['VERTIGO']).json == nowhere.json                # nor once she's been


def test_finding_a_screening_to_add(club):
    find = lambda q, by='Adm': client(club[by]).get(f"/api/groups/{club['slug']}/screenings", query_string={'q': q})
    assert [s['showtime_id'] for s in find('north by').json] == [club['NXNW']]
    assert find('x').json == [] and find('').json == [] and find('north by', 'Bo').status_code == 403


def test_only_what_the_search_offers_can_be_added(club):
    """The last four months at the club's theatres."""
    from app import app, db, Showtime, Theatre
    with app.app_context():
        nx = db.session.get(Showtime, club['NXNW'])
        away = Theatre(name='Film Forum', slug='film-forum', city='nyc')
        db.session.add(away)
        db.session.flush()
        shows = [Showtime(movie_id=nx.movie_id, theatre_id=nx.theatre_id, start_time=nx.start_time - timedelta(days=400)),
                 Showtime(movie_id=nx.movie_id, theatre_id=away.id, start_time=nx.start_time),
                 Showtime(movie_id=nx.movie_id, theatre_id=nx.theatre_id, start_time=nx.start_time + timedelta(minutes=5), is_cancelled=True)]
        db.session.add_all(shows)
        db.session.commit()
        ids = [s.id for s in shows]
    assert [edit(club, who='Bo', do='watch', showtime_id=i).status_code for i in ids] == [404, 404, 404]


# ─── Kernels ──────────────────────────────────────────────────────────────────

def test_giving_and_taking_back_kernels(club):
    board = lambda: {r['user']['id']: r for r in client(club['Bo']).get('/api/groups/1/leaderboard').json['rows']}
    before = page(club, 'Bo')['kernels']
    r = edit(club, who='Bo', do='kernels', amount=15, note='  Won the   raffle ')
    assert r.json['kernels'] == before + 15 and r.json['log'][0]['text'] == '+15 🍿: Won the raffle'
    r = edit(club, who='Bo', do='kernels', amount=-4, note='Miscounted')
    assert r.json['kernels'] == before + 11 and board()[club['Bo']]['breakdown']['admin'] == 11
    assert [n['headline'] for n in bell(club, 'Bo')] == ['Adm took back 4 🍿', 'Adm gave you 15 🍿']
    assert bell(club, 'Bo')[0]['detail'] == 'Miscounted'
    edit(club, who='Bo', do='undo', edit_id=r.json['log'][1]['id'])
    assert page(club, 'Bo')['kernels'] == before - 4
    for bad in ({'amount': 0, 'note': 'x'}, {'amount': 101, 'note': 'x'}, {'amount': 'lots', 'note': 'x'}, {'amount': 5}, {'amount': 5, 'note': ' '}):
        assert edit(club, who='Bo', do='kernels', **bad).status_code == 400
    assert edit(club, who='Adm', do='kernels', amount=5, note='x').status_code == 400                  # not to yourself
    assert page(club, 'Adm')['can_give'] is False and page(club, 'Bo')['can_give'] is True


def test_an_admins_kernels_are_apart_from_gifts(club):
    """No weekly limit, only in that club, and only in the weeks they were given."""
    import kernels
    from app import app
    other = another_club(club, admin='Bo', members=('Ana',))
    edit(club, do='kernels', amount=50, note='x')
    with app.app_context():
        week = datetime.now() - timedelta(days=7)
        assert kernels.breakdown(club['Ana'], 1)['admin'] == 50 and kernels.breakdown(club['Ana'], other)['admin'] == 0
        assert kernels.breakdowns([club['Ana']], 1, since=week)[club['Ana']]['admin'] == 50
        assert kernels.breakdowns([club['Ana']], 1, since=datetime.now() + timedelta(days=1))[club['Ana']]['admin'] == 0
        assert kernels.allowance(club['Adm'])['give_left'] == kernels.allowance(club['Bo'])['give_left']


# ─── Role and name ────────────────────────────────────────────────────────────

def test_roles_are_logged_and_a_club_keeps_an_admin(club):
    assert client(club['Adm']).put(f"/api/groups/{club['slug']}/members/{club['Ana']}/role", json={'role': 'organizer'}).json['role'] == 'organizer'
    assert page(club)['log'][0]['text'] == 'Role: Member → Organizer' and 'is now Organizer' in bell(club)[0]['headline']
    others = [m['user']['id'] for m in client(club['Adm']).get(f"/api/groups/{club['slug']}/members").json if m['role'] == 'admin' and m['user']['id'] != club['Adm']]
    from app import app, db, GroupMembership
    with app.app_context():
        GroupMembership.query.filter(GroupMembership.group_id == 1, GroupMembership.user_id.in_(others)).update({'role': 'member'}, synchronize_session=False)
        db.session.commit()
    r = edit(club, who='Adm', do='role', role='member')
    assert r.status_code == 400 and r.json['code'] == 'last_admin'
    assert edit(club, do='role', role='king').status_code == 400
    assert edit(club, do='undo', edit_id=page(club)['log'][0]['id']).json['role'] == 'member'


def test_a_name_in_one_club(club):
    another_club(club)
    r = edit(club, do='name', name='  Ana   Banana ')
    assert r.json['name'] == 'Ana Banana' and r.json['own_name'] == 'Ana'
    names = lambda slug: {m['user']['id']: m['user']['name'] for m in client(club['Bo']).get(f'/api/groups/{slug}/members').json}
    assert names(club['slug'])[club['Ana']] == 'Ana Banana' and names('other')[club['Ana']] == 'Ana'
    assert client(club['Ana']).get('/api/auth/me').json['user']['name'] == 'Ana'                               # her account's own
    board = client(club['Bo']).get('/api/groups/1/leaderboard').json['rows']
    assert 'Ana Banana' in [x['user']['name'] for x in board]
    assert edit(club, who='Bo', do='name', name='ana banana').status_code == 409                       # taken in this club
    [mine] = client(club['Ana']).get('/api/me/changes').json['items']
    assert mine['headline'].startswith('You go by Ana Banana in') and mine['can_undo']
    assert client(club['Bo']).post(f"/api/me/changes/{mine['id']}/undo").status_code == 404            # hers to undo
    client(club['Ana']).post(f"/api/me/changes/{mine['id']}/undo")
    assert names(club['slug'])[club['Ana']] == 'Ana' and page(club)['log'][0]['undone'] == 'They undid it'


def test_what_a_member_cant_undo(club):
    edit(club, do='kernels', amount=-5, note='x')
    [mine] = client(club['Ana']).get('/api/me/changes').json['items']
    assert not mine['can_undo'] and client(club['Ana']).post(f"/api/me/changes/{mine['id']}/undo").status_code == 403


def test_undo_only_what_still_stands(club):
    roles = [edit(club, do='role', role=r).json['log'][0]['id'] for r in ('organizer', 'admin', 'organizer')]
    assert [edit(club, do='undo', edit_id=i).status_code for i in roles[:2]] == [409, 409]             # back to organizer, but not by that one
    assert page(club)['role'] == 'organizer'
    first = edit(club, do='name', name='One').json['log'][0]['id']
    edit(club, do='name', name='Two')
    assert edit(club, do='undo', edit_id=first).status_code == 409                                     # changed again since
    second = page(club)['log'][0]['id']
    assert edit(club, do='undo', edit_id=second).json['name'] == 'One'
    assert edit(club, do='undo', edit_id=second).status_code == 409                                    # twice
    assert edit(club, who='Bo', do='undo', edit_id=first).status_code == 404                           # someone else's
    client(club['Ana']).post('/api/notifications/read', json={})
    edit(club, do='undo', edit_id=first)
    assert [n['headline'] for n in bell(club) if not n['read']] == ['Undone: You go by One in ' + _club_name() + ' now']


def _club_name():
    from app import app, db, Group
    with app.app_context():
        return db.session.get(Group, 1).name


# ─── Two accounts, and a club that's gone ─────────────────────────────────────

def test_merging_accounts_keeps_the_members_own_letterboxd(club):
    import accounts
    from app import app, db, MemberEdit, User
    edit(club, do='letterboxd', username='guess')
    edit(club, do='kernels', amount=7, note='x')
    edit(club, do='watch_off', showtime_id=club['NXNW'])
    connect(club, who='Bo', username='real')
    client(club['Bo']).post('/api/attendance', json={'showtime_id': club['NXNW'], 'status': 'went'})
    with app.app_context():
        ana, bo = db.session.get(User, club['Ana']), db.session.get(User, club['Bo'])
        bo.email = None
        accounts.merge(ana, bo)
        db.session.commit()
    assert user(club['Ana']) == ('real', True, None)
    assert next(w for w in page(club)['watches'] if w['showtime_id'] == club['NXNW'])['taken_off']     # an admin's no stands
    with app.app_context():
        assert MemberEdit.query.filter_by(user_id=club['Ana'], kind='kernels').one().amount == 7


@pytest.mark.parametrize('guessed, own, kept', [('Ana', 'Bo', False), ('Bo', 'Ana', False), ('Ana', 'Bo', True), ('Bo', 'Ana', True)])
def test_merging_accounts_and_a_guessed_diary(club, guessed, own, kept):
    """The member's own diary is the one that's kept. A wrong guess goes with the check-ins
    it made; a right one (the same diary) makes them theirs."""
    import accounts
    from app import app, db, RSVP, User
    client(club[guessed]).put('/api/me/letterboxd', json={'checkin': 'always'})
    with app.app_context():
        RSVP.query.filter_by(user_id=club['Ana']).update({'user_id': club[guessed]})
        db.session.commit()
    edit(club, who=guessed, do='letterboxd', username='guess')
    assert attendance(club[guessed], club['VERTIGO']) == ('went', 'lb_admin')
    with app.app_context():
        db.session.get(User, club[own]).letterboxd_username = 'guess' if kept else 'real'
        ana, bo = db.session.get(User, club['Ana']), db.session.get(User, club['Bo'])
        bo.email = None
        db.session.commit()
        accounts.merge(ana, bo)
        db.session.commit()
    assert user(club['Ana'])[::2] == ('guess' if kept else 'real', None)
    assert attendance(club['Ana'], club['VERTIGO']) == (('went', 'letterboxd') if kept else None)


def test_deleting_the_club_keeps_the_person(club):
    import references
    from app import app, db, Group, MemberEdit, User
    other = another_club(club)
    assert client(club['Bo']).post(f"/api/groups/other/members/{club['Ana']}/edit", json={'do': 'letterboxd', 'username': 'ana'}).status_code == 200
    with app.app_context():
        references.delete_club(db.session.get(Group, other))
        db.session.commit()
        assert db.session.get(User, club['Ana']) and MemberEdit.query.filter_by(group_id=other).count() == 0
    assert user(club['Ana']) == (None, False, None)


# ─── Through the bot's API ────────────────────────────────────────────────────

@pytest.fixture
def server(club):
    """Club 1 has a Discord server (900) with Adm (11) and Ana (12) in it, and two who aren't members yet."""
    from app import app, db, DiscordServer, DiscordServerMember, User
    with app.app_context():
        DiscordServer.query.filter_by(group_id=1).delete()
        db.session.add(DiscordServer(guild_id='900', group_id=1))
        for n, did in (('Adm', '11'), ('Ana', '12')):
            db.session.get(User, club[n]).discord_user_id = did
        db.session.add_all(DiscordServerMember(guild_id='900', discord_user_id=did) for did in ('11', '12', '77', '88'))
        db.session.commit()
    return club


def bot(method, path, who='11', **data):
    data = {'discord_user_id': who, 'discord_name': 'Someone', 'group_id': 1, 'guild_id': '900', 'create': '1', **data}
    c = client()
    return c.get(f'/api/internal/{path}', query_string=data, headers=H) if method == 'get' else \
        c.open(f'/api/internal/{path}', method=method.upper(), json=data, headers=H)


def test_the_same_from_discord(server):
    r = bot('post', 'members/edit', member_discord_id='12', do='kernels', amount=3, note='Good taste')
    assert r.status_code == 200 and r.json['log'][0]['text'] == '+3 🍿: Good taste'
    assert bot('get', 'members/edit', member_discord_id='12').json['id'] == server['Ana']
    assert bot('post', 'members/edit', who='12', member_discord_id='11', do='kernels', amount=3, note='x').status_code == 403
    assert bot('post', 'members/edit', guild_id='901', member_discord_id='12', do='name', name='X').status_code == 403      # not this club's server
    assert bot('get', 'members/screenings', q='north by').json[0]['showtime_id'] == server['NXNW']
    assert client().post('/api/internal/members/edit', json={}).status_code == 403                     # no token


def test_a_member_who_never_used_the_bot(server):
    """Looking doesn't make an account; the first change does, with no email."""
    from app import app, User
    seen = bot('get', 'members/edit', member_discord_id='77', member_name='Cam').json
    assert seen['id'] is None and seen['name'] == 'Cam'
    with app.app_context():
        assert not User.query.filter_by(discord_user_id='77').first()
    r = bot('post', 'members/edit', member_discord_id='77', member_name='Cam', do='letterboxd', username='cam_films')
    assert r.status_code == 200 and r.json['name'] == 'Cam' and r.json['letterboxd']['username'] == 'cam_films'
    with app.app_context():
        assert User.query.filter_by(discord_user_id='77').one().email is None
    # …told the next time they use the bot, once
    [n] = bot('get', 'news', who='77').json['items']
    assert n['asks'] and n['headline'].endswith('connected your Letterboxd: @cam_films')
    bot('post', 'news', who='11', ids=[n['id']])                                                       # someone else can't mark it
    assert len(bot('get', 'news', who='77').json['items']) == 1
    bot('post', 'news', who='77', ids=[n['id']])
    assert bot('get', 'news', who='77').json['items'] == [] and bot('get', 'news', who='404').json['items'] == []
    assert bot('post', 'letterboxd/owner', who='77', mine=False).json['connected'] is False


def test_a_discord_id_isnt_a_way_into_the_club(server):
    """Someone who isn't in the server stays out of the club, and their account stays their own."""
    from app import app, db, DiscordServerMember, GroupMembership, User
    with app.app_context():
        zed = User(name='Zed', email='zed@private.test', discord_user_id='55', is_active=True)
        db.session.add(zed)
        db.session.commit()
        zed = zed.id
    for who in ('55', '56', '', 'x'):
        assert bot('post', 'members/edit', member_discord_id=who, member_name='Zed', do='kernels', amount=5, note='x').status_code == 404
        assert bot('get', 'members/edit', member_discord_id=who, member_name='Zed').status_code == 404
    with app.app_context():
        assert not GroupMembership.query.filter_by(user_id=zed, group_id=1).first() and not User.query.filter_by(discord_user_id='56').first()
        assert not DiscordServerMember.query.filter_by(discord_user_id='55').first()
    assert client(server['Adm']).get(f'/api/users/{zed}/profile').status_code == 403


def test_an_admin_cant_let_someone_in_this_way(server):
    from app import app, db, GroupMembership, User
    with app.app_context():
        u = User(name='Dee', discord_user_id='88', is_active=True)
        db.session.add(u)
        db.session.flush()
        db.session.add(GroupMembership(user_id=u.id, group_id=1, status='pending'))
        db.session.commit()
    assert bot('post', 'members/edit', member_discord_id='88', do='kernels', amount=3, note='x').status_code == 404


def test_your_own_letterboxd_from_discord(server):
    assert bot('get', 'letterboxd', who='12').json['connected'] is False
    assert bot('post', 'letterboxd', who='12', username='nobody').status_code == 400
    assert bot('post', 'letterboxd', who='12', username='ana').json['username'] == 'ana'
    assert user(server['Ana']) == ('ana', True, None)
    assert bot('get', 'letterboxd/theatre', who='12').json['items'] == []
    assert bot('delete', 'letterboxd', who='12').json['connected'] is False
    fresh = bot('post', 'letterboxd', who='99', discord_name='Eve', username='eve')                    # never used it before
    assert fresh.status_code == 200 and fresh.json['connected']


def test_posts_use_the_clubs_name_for_people(server):
    edit(server, do='name', name='Nana')
    assert bot('get', 'members/edit', member_discord_id='12').json['name'] == 'Nana'
    from app import app, db, Stub, User
    from datetime import date
    with app.app_context():
        db.session.add(Stub(user_id=User.query.filter_by(discord_user_id='12').one().id, title='HOME FILM', title_key='home film',
                            seen_on=date.today(), place='home', source='message'))
        db.session.commit()
    r = client().get('/api/internal/leaderboard', query_string={'public': 1, 'group_id': 1, 'by': 'films'}, headers=H).json
    assert 'Nana' in [x['user']['name'] for x in r['rows']] and 'Ana' not in [x['user']['name'] for x in r['rows']]
