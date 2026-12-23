"""What the bot says in a club's channel by itself (club_news.py, pinned.py): what's on tonight,
milestones, and its pinned message."""
import json
from datetime import timedelta

import pytest

from helpers import H, client
from news_club import NOON, c, change, clock, saw, says, shares, show, wants  # noqa: F401 — fixtures

def due(kind):
    """What the bot's handed now, after a check."""
    import game_posts
    from app import app
    with app.app_context():
        game_posts.tick()
    r = client().get('/api/internal/games/posts', query_string={'group_id': 1}, headers=H)
    assert r.status_code == 200, r.json
    return [p for p in r.json['posts'] if p['kind'] == kind]


def up(post, message_id='555'):
    assert client().post('/api/internal/games/posted', json={'post_id': post['id'], 'message_id': message_id, 'shown': post.get('shown')}, headers=H).status_code == 200


def lines(post):
    return [(s['title'], *((k, s[k], s[f'{k}_more']) for k in ('going', 'maybe', 'watch') if s[k] or s[f'{k}_more'])) for s in post['shows']]


# ─── Tonight ──────────────────────────────────────────────────────────────────

def test_a_day_nobody_has_plans_for(c, clock):
    sid = show('THE RED SHOES')
    clock(hour=11)
    assert due('tonight') == []
    clock()
    assert due('tonight') == []
    says(c, 'Bo', sid)                               # it was asked at noon: that's today's
    clock(hour=14)
    assert due('tonight') == []


def test_who_is_going_and_who_wants_to(c, clock):
    red, eraser = show('THE RED SHOES', format_label='35mm'), show('ERASERHEAD', hour=20, minute=0, theatre='suns')
    show('NOBODY ASKED'), show('TOMORROW', day=1)
    says(c, 'Bo', red), says(c, 'Cy', red, 'maybe'), says(c, 'Vi', red), says(c, 'Ana', eraser, 'not_going')
    wants(c, 'Ana', 'ERASERHEAD'), wants(c, 'Bo', 'ERASERHEAD'), wants(c, 'Cy', 'ERASERHEAD', share=False), wants(c, 'Bo', 'THE RED SHOES')
    clock(hour=11)
    assert due('tonight') == []
    clock()
    [post] = due('tonight')
    assert lines(post) == [('THE RED SHOES', ('going', ['Bo'], 1), ('maybe', ['Cy'], 0)), ('ERASERHEAD', ('watch', ['Bo'], 1))]      # Vi isn't in the server; Cy keeps it private; Ana can't go
    assert [(s['open'], s['note'], s['format_label']) for s in post['shows']] == [(True, None, '35mm'), (True, None, None)]
    shares(c, 'Bo', 'rsvp', 'never')
    [post] = due('tonight')
    assert lines(post)[0] == ('THE RED SHOES', ('going', [], 2), ('maybe', ['Cy'], 0))


def test_a_new_release_on_a_watchlist_is_not_news(c):
    from club_news import FEW_LEFT
    for i in range(FEW_LEFT + 1):
        show('BLOCKBUSTER', hour=13 + i)
    show('LAST CHANCE', hour=14), show('LAST CHANCE', hour=19), show('LAST CHANCE', hour=21), show('FROM LETTERBOXD')
    wants(c, 'Bo', 'BLOCKBUSTER'), wants(c, 'Bo', 'LAST CHANCE'), wants(c, 'Bo', 'FROM LETTERBOXD', source='letterboxd')       # (imported, and they didn't ask to hear about those)
    [post] = due('tonight')
    assert [(s['title'], s['start_time'][11:16]) for s in post['shows']] == [('LAST CHANCE', '19:15')]


def test_the_plans_come_first_when_there_is_a_lot_on(c):
    from club_news import MOST_SHOWS
    for i in range(MOST_SHOWS):
        show(f'WANTED {i}', hour=14)
        wants(c, 'Bo', f'WANTED {i}')
    says(c, 'Cy', show('MIDNIGHT MOVIE', day=1, hour=0, minute=30))
    [post] = due('tonight')
    assert len(post['shows']) == MOST_SHOWS and post['shows'][-1]['title'] == 'MIDNIGHT MOVIE'


def test_later_answers_change_the_same_post(c, clock):
    red = show('THE RED SHOES')
    says(c, 'Bo', red)
    [post] = due('tonight')
    assert 'edit' not in post
    up(post)
    assert due('tonight') == []                      # it's right as it is
    gilda = show('GILDA', hour=21)
    says(c, 'Cy', gilda, 'maybe')
    [post] = due('tonight')
    assert post['edit'] == '555' and lines(post) == [('THE RED SHOES', ('going', ['Bo'], 0)), ('GILDA', ('maybe', ['Cy'], 0))]
    up(post)
    says(c, 'Bo', red, 'not_going'), change('is_cancelled', gilda, True)
    [post] = due('tonight')
    assert [(s['title'], s['open'], s['note']) for s in post['shows']] == [('THE RED SHOES', True, None), ('GILDA', False, 'cancelled')]
    up(post)
    clock(hour=19, minute=30)                        # it's started: no more "I'm in"
    [post] = due('tonight')
    assert [s['open'] for s in post['shows']] == [False, False]
    up(post)
    clock(day=1, hour=0)
    assert due('tonight') == []
    says(c, 'Bo', red)
    [post] = due('tonight')                          # still last night's
    up(post, None)                                   # …but someone has deleted it
    says(c, 'Ana', red)
    assert due('tonight') == []
    clock(day=1)
    assert due('tonight') == []


def test_a_bot_that_was_off_at_noon(c, clock):
    says(c, 'Bo', show('THE RED SHOES'))
    says(c, 'Bo', show('GILDA', day=1))
    clock(hour=18)
    assert due('tonight') == []                      # too late to bother
    clock(day=1, hour=17, minute=50)
    [post] = due('tonight')
    assert [s['title'] for s in post['shows']] == ['GILDA']
    clock(day=1, hour=20)
    assert due('tonight') == []                      # never went up, and it's started
    clock(day=2, hour=1)
    assert due('tonight') == []


# ─── Milestones ───────────────────────────────────────────────────────────────

def news():
    out = []
    for p in due('news'):
        up(p)
        out.append((p['name'], p['n'], p['year']) if p['what'] == 'films' else (p['theatre'], *map(tuple, p['people'])))
    return out


def test_the_tenth_film_of_the_year(c, clock):
    saw(c, 'Bo', 9), saw(c, 'Cy', 30), saw(c, 'Bo', 5, day=-300)       # (last year's)
    assert news() == []                              # what they'd seen already is no news
    assert news() == []
    saw(c, 'Bo')
    assert news() == [('Bo', 10, None)] and news() == []
    saw(c, 'Bo')
    assert news() == []


def test_milestones_wait_for_the_morning_and_not_for_long(c, clock):
    saw(c, 'Bo', 9), saw(c, 'Cy', 24)
    assert news() == []
    saw(c, 'Bo'), saw(c, 'Cy')
    clock(hour=23)
    assert news() == []
    clock(day=1, hour=9)
    assert news() == [('Bo', 10, None), ('Cy', 25, None)]
    saw(c, 'Cy', 3), saw(c, 'Cy', 3)                 # six at once were read from somewhere, not watched
    assert news() == []
    for n in (34, 37, 40, 43, 46, 49):
        saw(c, 'Cy', 3)
        assert news() == []
    saw(c, 'Cy')
    clock(day=1, hour=23)
    assert news() == []
    from app import app, db, GamePost
    with app.app_context():
        GamePost.query.filter_by(status='approved', kind='news').one().created_at -= timedelta(hours=25)
        db.session.commit()
    clock(day=2)
    assert news() == []
    with app.app_context():
        assert GamePost.query.filter(GamePost.ref.like('films:%:50')).one().status == 'expired'


def test_nobody_is_named_who_would_rather_not_be(c):
    saw(c, 'Bo', 9), saw(c, 'Cy', 9), saw(c, 'Vi', 9)
    assert news() == []
    shares(c, 'Bo', 'milestones', 'never')
    saw(c, 'Bo'), saw(c, 'Cy'), saw(c, 'Vi')         # Vi isn't in the Discord server
    assert news() == [('Cy', 10, None)]


def test_history_is_never_news(c):
    """Whatever reads old posts or a diary says so, and even one film from there says nothing."""
    import club_news
    from app import app, db, User
    saw(c, 'Bo', 8), saw(c, 'Cy', 9)
    assert news() == []
    saw(c, 'Cy')                                     # watched, before the history came
    with app.app_context():
        with club_news.quietly():
            saw(c, 'Bo', 2)
            assert news() == [('Cy', 10, None)]      # someone else's check, halfway: it leaves the rest alone
        with club_news.quietly(db.session.get(User, c['Cy'])), club_news.quietly():
            saw(c, 'Cy', 15)
        with pytest.raises(ValueError), club_news.quietly():
            saw(c, 'Ana', 10)
            raise ValueError
    assert news() == []
    saw(c, 'Bo', 3)
    assert news() == []
    saw(c, 'Bo', 3), saw(c, 'Cy', 1)
    assert news() == []


def test_a_reader_that_died_halfway(c, monkeypatch):
    import club_news
    from app import app
    saw(c, 'Bo', 9)
    assert news() == []
    with app.app_context():
        reading = club_news.quietly()
        reading.__enter__()                          # …and never comes back
        saw(c, 'Bo')
    assert news() == []
    monkeypatch.setattr(club_news, 'HOLD', timedelta(0))
    assert news() == []                              # nobody knows what was history by now
    saw(c, 'Bo', 3)
    assert news() == []


def test_off_and_on_again(c):
    path = f"/api/groups/{c['slug']}"
    saw(c, 'Bo', 9)
    assert news() == []
    assert client(c['Ana']).put(path, json={'milestones_post': False}).status_code == 200
    saw(c, 'Bo')
    assert news() == []
    assert client(c['Ana']).put(path, json={'milestones_post': True}).json['milestones_post'] is True
    assert news() == []


def test_the_key_to_a_theatre(c):
    saw(c, 'Bo', 2, theatre='afi'), saw(c, 'Ana', 1, theatre='afi')
    assert news() == []
    saw(c, 'Bo', theatre='afi', day=-2)
    assert news() == [('AFI', ('Bo', 3), ('Ana', 1))]
    saw(c, 'Ana', 2, theatre='afi', day=-3)
    assert news() == []                              # as many as Bo: it stays put
    saw(c, 'Ana', theatre='afi', day=-4)
    assert news() == [('AFI', ('Ana', 4), ('Bo', 3))]
    saw(c, 'Cy', 2, theatre='suns')
    assert news() == []
    shares(c, 'Ana', 'milestones', 'never')
    saw(c, 'Bo', 2, theatre='afi', day=-5)
    assert news() == [('AFI', ('Bo', 5))]


def test_a_plan_counts_once_the_film_is_over(c, clock):
    saw(c, 'Bo', 9)
    assert news() == []
    says(c, 'Bo', show('THE RED SHOES', hour=19))
    clock(hour=20)
    assert news() == []
    clock(hour=22, minute=30)
    assert news() == [('Bo', 10, None)]


def test_a_new_year_starts_from_nothing(c, clock):
    clock(day=196, hour=9)                           # December 31
    saw(c, 'Bo', 9, day=190)
    assert news() == []
    saw(c, 'Bo', day=195)
    clock(day=196, hour=22, minute=55)
    from app import app
    import game_posts
    with app.app_context():
        game_posts.tick()
    clock(day=197, hour=9)
    assert news() == [('Bo', 10, 2031)]              # said on New Year's Day, about last year
    saw(c, 'Bo', 2, day=197)
    clock(day=197, hour=20)
    assert news() == []


def test_two_checks_at_once(c, monkeypatch):
    import club_news
    from app import app, db, GamePost, Group
    saw(c, 'Bo', 9)
    assert news() == []
    saw(c, 'Bo')
    counts, inside = club_news._counts, []

    def while_another_looks(group, at):
        out = counts(group, at)
        if not inside:
            inside.append(1)
            club_news.look(group)
            db.session.commit()
        return out
    monkeypatch.setattr(club_news, '_counts', while_another_looks)
    with app.app_context():
        club_news.look(db.session.get(Group, 1))
        db.session.commit()
        assert GamePost.query.filter_by(kind='news').count() == 1


def test_older_posts_and_diaries_are_read_quietly(c, monkeypatch):
    """The real ways history comes in."""
    import club_news
    from app import app, db, DiscordServer, User
    seen = []

    def quietly(user=None):
        seen.append(user and user.name)
        return was(user)
    was = club_news.quietly
    monkeypatch.setattr(club_news, 'quietly', quietly)
    with app.app_context():
        DiscordServer.query.filter_by(group_id=1).delete()
        db.session.add(DiscordServer(guild_id='900', group_id=1))
        db.session.commit()
    me = {'group_id': 1, 'guild_id': '900', 'channel_id': '78'}
    for path, batch in (('history', {'posts': [{'message_id': '1', 'embed': {}}]}), ('older', {'what': 'typed', 'messages': [{'message_id': '1', 'text': 'hm'}]})):
        assert client().post(f'/api/internal/stubs/{path}', json={**me, **batch}, headers=H).status_code == 200
    assert seen == [None, None]
    client().post('/api/internal/stubs/history', json=me, headers=H)          # (only asking where it got to)
    import letterboxd
    monkeypatch.setattr(letterboxd, 'fetch', lambda name: ([], None))
    with app.app_context():
        letterboxd.connect(db.session.get(User, c['Bo']), 'bo')
    assert seen == [None, None, 'Bo']


# ─── The pinned message ───────────────────────────────────────────────────────

def pin():
    return client().get('/api/internal/games/posts', query_string={'group_id': 1}, headers=H).json['pin']


def tell(what, **where):
    r = client().post('/api/internal/pin', json={'group_id': 1, 'what': what, **where}, headers=H)
    return r.status_code


def test_the_pinned_message(c):
    path = f"/api/groups/{c['slug']}"
    assert pin() == {'on': True, 'message_id': None, 'channel_id': None, 'counts': True}
    assert tell('up', message_id='900', channel_id='78') == 200 and tell('nonsense') == 404
    assert pin()['message_id'] == '900' and pin()['channel_id'] == '78'
    assert client(c['Bo']).put(path, json={'pin_post': False}).status_code == 403
    assert client(c['Ana']).put(path, json={'pin_post': False}).json['pin_post'] is False
    assert pin()['on'] is False and pin()['message_id'] == '900'             # to be taken down
    tell('down')
    assert pin() is None
    client(c['Ana']).put(path, json={'pin_post': True})
    tell('failed')
    assert pin() is None
    assert client(c['Ana']).get(f'{path}/discord').json['pin_failed'] is True
    client(c['Ana']).put(path, json={'pin_post': True})
    assert pin()['on'] is True and client(c['Ana']).get(f'{path}/discord').json['pin_failed'] is False


def test_deleting_the_pinned_message_turns_it_off(c):
    tell('up', message_id='900', channel_id='78')
    gone = lambda *ids: client().post('/api/internal/stubs/gone', json={'message_ids': list(ids)}, headers=H).status_code
    assert gone('899') == 200 and pin()['on'] is True
    assert gone('899', '900') == 200 and pin() is None
    assert client(c['Ana']).get(f"/api/groups/{c['slug']}").json['pin_post'] is False


def test_a_new_club_starts_with_all_of_it_off_and_leaves_nothing_behind(c):
    import references
    from app import app, db, BotSetting, Group
    with app.app_context():
        g = Group(name='New', slug='new', city='dc')
        db.session.add(g)
        db.session.commit()
        assert {g.to_dict()[k] for k in ('pin_post', 'tonight_post', 'milestones_post')} == {False}
        for key in ('news:{}', 'pinned:{}', 'stubs_older_typed:{}:78'):
            db.session.add(BotSetting(key=key.format(g.id), value=json.dumps({})))
        db.session.commit()
        gid = g.id
        references.delete_club(g)
        db.session.commit()
        assert not [r.key for r in BotSetting.query if f':{gid}' in r.key]
