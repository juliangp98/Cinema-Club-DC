"""Cards about somebody in the club's channel (person_cards.py): what each privacy choice keeps
off them, and what's never on one, whoever posts it."""
import pytest

from helpers import H, client, film_id, seed_compare_pair

ANA, BO = '7701', '7702'
ALL = ('profile', 'stubs', 'watchlist', 'compare')


@pytest.fixture
def pair():
    """Ana was at SIRÂT with Bo, and at HAMNET. (Everything else: helpers.seed_compare_pair.)"""
    ids = seed_compare_pair()
    from app import app, db, Attendance
    with app.app_context():
        db.session.add_all(Attendance(user_id=ids[who], showtime_id=ids[s], status='went', source='site')
                           for who, s in (('ana', 'together'), ('bo', 'together'), ('ana', 'ana_only')))
        db.session.commit()
    return ids


def card(what, about=ANA, by=None, says=200):
    r = client().get(f'/api/internal/cards/{what}', query_string={'public': 1, 'member_discord_id': about, 'group_id': 1, **({'by': by} if by else {})}, headers=H)
    assert r.status_code == says, r.get_data(as_text=True)
    return r.json


def chose(who, **prefs):
    from app import app, db, User, set_share_pref
    with app.app_context():
        for kind, choice in prefs.items():
            set_share_pref(db.session.get(User, who), kind, choice)
        db.session.commit()


def told(pair, who, sid, theatre=True, how='rsvp'):
    """The channel heard they'd be at this one: they shared their plan, or posted about the film."""
    from app import app, db, DiscordPost, SharedRsvp, Showtime, Stub, StubPost
    import letterboxd
    with app.app_context():
        s = db.session.get(Showtime, pair[sid])
        if how == 'rsvp':
            db.session.add(DiscordPost(group_id=1, kind='rsvp', user_id=pair[who], status='posted', post_at=s.start_time,
                                       rsvps=[SharedRsvp(user_id=pair[who], showtime_id=s.id)]))
        else:
            stub = Stub(user_id=pair[who], title=s.movie.title, title_key=letterboxd.clean_title(s.movie.title), seen_on=s.start_time.date(),
                        source='post', theatre_id=s.theatre_id if theatre else None)
            db.session.add(stub)
            db.session.flush()
            db.session.add(StubPost(message_id=f'told-{who}-{s.id}', group_id=1, stub_id=stub.id))
        db.session.commit()


def titles(items):
    return {i['title'] for i in items}


def may(what, who='ana'):
    """What the bot goes by to show a Post button on someone else's."""
    path = {'profile': 'profile', 'stubs': 'history', 'watchlist': 'watchlist', 'compare': 'compare'}[what]
    q = {'member_discord_id': ANA, 'group_id': 1, 'discord_user_id': BO, 'discord_name': 'Bo'}
    r = client().get(f'/api/internal/{path}', query_string=q, headers=H)
    assert r.status_code == 200, r.get_data(as_text=True)
    return r.json['may_post']


@pytest.mark.parametrize('what, kinds', [('profile', ['milestones']), ('stubs', ['milestones']), ('watchlist', ['watchlist']),
                                         ('compare', ['milestones', 'watchlist', 'rsvp'])])
def test_never_keeps_the_card_out_of_the_channel(pair, what, kinds):
    """Said once by the button that isn't there, and again by the card itself."""
    told(pair, 'ana', 'together')
    by = BO if what == 'compare' else None
    assert may(what) and card(what, by=by)
    for kind in kinds:
        assert may(what), 'one of them is enough'
        chose(pair['ana'], **{kind: 'never'})
    assert not may(what)
    assert 'Ana would rather not have that in the channel.' in card(what, by=by, says=403)['error']


def test_posting_your_own_is_your_say_so(pair):
    chose(pair['ana'], milestones='never', watchlist='never', rsvp='never')
    assert card('profile', by=ANA)['watchlist_count'] == 3 and card('profile', by=ANA)['upcoming_rsvps']
    assert titles(card('stubs', by=ANA)['items']) == {'SIRÂT', 'HAMNET'}
    assert titles(card('watchlist', by=ANA)['items']) == {'SINNERS', 'VERTIGO', 'KHARTOUM'}


def test_a_profile_says_less_in_the_channel(pair):
    """How many kernels, and not what for; plans and a watchlist only if they share those."""
    mine = client().get('/api/internal/profile', query_string={'discord_user_id': BO, 'member_discord_id': ANA, 'group_id': 1}, headers=H).json
    out = card('profile')
    assert set(out['kernels']) == {'kernels'} and 'polls' in mine['kernels'] and out['watchlist_count'] == 3
    assert 'email' not in str(out)
    chose(pair['ana'], watchlist='never', rsvp='never')
    assert card('profile')['watchlist_count'] is None and card('profile')['upcoming_rsvps'] is None


def test_stubs_are_only_what_the_channel_has_heard(pair):
    from app import app, db, Attendance
    assert 'Nothing on it has been in the channel yet' in card('stubs', says=400)['error']
    told(pair, 'ana', 'together')
    out = card('stubs')
    assert titles(out['items']) == {'SIRÂT'} and out['items'][0]['theatre'] and out['counts']['top'] is None and out['own'] is False
    told(pair, 'ana', 'ana_only', how='post', theatre=False)                             # said what, and not where: neither does the card
    out = {i['title']: i for i in card('stubs')['items']}
    assert set(out) == {'SIRÂT', 'HAMNET'} and out['HAMNET']['theatre'] is None
    with app.app_context():                                                              # missed: never on a card, not even their own
        Attendance.query.filter_by(user_id=pair['ana'], showtime_id=pair['ana_only']).one().status = 'missed'
        db.session.commit()
    assert 'HAMNET' not in titles(card('stubs', by=ANA)['items'])


def test_a_film_they_said_not_to_share_is_on_no_card(pair):
    from app import app, db, Watchlist
    with app.app_context():
        for who, title in (('ana', 'SINNERS'), ('ana', 'VERTIGO')):
            Watchlist.query.filter_by(user_id=pair[who], movie_id=film_id(title)).one().share_discord = False
        db.session.commit()
    assert titles(card('watchlist')['items']) == titles(card('watchlist', by=ANA)['items']) == {'KHARTOUM'}
    both = card('compare', by=BO)
    assert both['both_want'] == [] and both['you_go_they_want'] == []                    # both of those would say Ana wants to see it
    mine = card('compare', about=BO, by=ANA)
    assert mine['both_want'] == [] and mine['they_go_you_want'] == []


def test_compare_leaves_out_what_they_said_never_to(pair):
    told(pair, 'ana', 'together')
    full = card('compare', by=BO)
    assert full['by'] == 'Bo' and [i['movie']['title'] for i in full['both_want']] == ['SINNERS'] and titles(full['both_going']) == {'SIRÂT'}
    assert titles(full['they_go_you_want']) == {'HAMNET'} and titles(full['you_go_they_want']) == {'VERTIGO'} and titles(full['seen_together']) == {'SIRÂT'}
    chose(pair['ana'], rsvp='never')
    out = card('compare', by=BO)
    assert out['both_going'] == out['they_go_you_want'] == [] and out['both_want'] and out['you_go_they_want']
    chose(pair['ana'], rsvp='ask', watchlist='never')
    out = card('compare', by=BO)
    assert out['both_want'] == out['you_go_they_want'] == [] and out['both_going']
    chose(pair['ana'], milestones='never')
    assert card('compare', by=BO)['seen_together'] == []


def test_seen_together_is_only_what_the_channel_heard(pair):
    assert card('compare', by=BO)['seen_together'] == []


def test_a_taste_kept_to_yourself_isnt_given_away_by_a_match(pair):
    """What they both love says what each of them loves."""
    import taste
    from app import app, db, User
    with app.app_context():
        for who, public in (('ana', True), ('bo', False)):
            taste.update(db.session.get(User, pair[who]), {'genres': ['horror'], 'public': public})
    assert card('compare', by=BO)['taste'] is None
    with app.app_context():
        taste.update(db.session.get(User, pair['bo']), {'public': True})
    assert card('compare', by=BO)['taste']['score'] == 100
    with app.app_context():
        taste.update(db.session.get(User, pair['ana']), {'public': False})
    assert not card('compare', by=BO)['taste']


def test_nobody_outside_the_server_is_on_one(pair):
    from app import app, db, DiscordServerMember
    with app.app_context():
        DiscordServerMember.query.filter_by(discord_user_id=ANA).delete()
        db.session.commit()
    for what in ALL:
        assert "aren't in this club's server" in card(what, by=BO if what == 'compare' else None, says=404)['error']
    card('profile', about='424242', says=404)
    card('compare', about=BO, by=BO, says=404)                                           # with yourself
    assert client().get('/api/internal/cards/profile', query_string={'public': 1, 'member_discord_id': BO}).status_code in (401, 403)      # the bot's only


def test_one_of_your_own_put_right_by_its_id(pair):
    """/profile's Fix one: any of yours, whether the club has a post about it or not. Nobody else's."""
    from app import app, db, Stub
    import stubs
    with app.app_context():
        s = Stub(user_id=pair['ana'], title='Paddington', title_key=stubs.title_key('Paddington'), seen_on=__import__('datetime').date(2026, 12, 1), source='site', place='home')
        db.session.add(s)
        db.session.commit()
        sid = s.id
    fix = lambda who, **kw: client().open('/api/internal/stubs/fix', method='POST', headers=H, json={'discord_user_id': who, 'discord_name': 'x', 'group_id': 1, 'stub_id': sid, **kw})
    said = fix(ANA, where='theatre', theatre='The Biograph').json
    assert said['form']['theatre'] == 'The Biograph' and said['message_id'] is None and said['facts']['place'] == 'theatre'
    assert fix(BO, where='off').status_code == 404
    r = fix(ANA, title='Vertigo')                                                        # logged on the site: that's the film they picked
    assert r.status_code == 400 and 'typed about or photographed' in r.json['error']
    assert fix(ANA, where='off').json['facts'] is None and fix(ANA, where='back').json['form']['off'] is False


def test_an_empty_watchlist_isnt_posted(pair):
    from app import app, db, Watchlist
    with app.app_context():
        Watchlist.query.filter_by(user_id=pair['ana']).delete()
        db.session.commit()
    for by, says in ((ANA, "There's nothing on it to post yet."), (BO, "There's nothing on it that can be posted.")):
        assert card('watchlist', by=by, says=400)['error'] == says
