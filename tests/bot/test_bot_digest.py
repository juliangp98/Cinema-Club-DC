"""The weekly digest's content (backend) and its Discord post (embeds):
rarity, plans, last chance, opening, the recap and the post's shape."""
import asyncio
import json
from datetime import datetime, timedelta

import pytest

from helpers import H, all_linked_present, client, setup_db


@pytest.fixture
def digest(monkeypatch):
    """A club at AFI + Suns over the next week: a one-night 35mm 1974 print, a
    wide re-release, a new film once on 35mm, an indie doc with a Q&A, six
    classics, SINNERS (2 watchers, nobody going), HOT TICKET (2 watchers,
    someone going), SOLO WANT (1 watcher), LEAVING (final showing), EDGE (last
    showing at the edge of the published schedule), OPENER, RETURNING; last
    week's check-ins, comments, a scored poll and a schedule drop. Everyone
    lets the digest mention their watchlist."""
    from app import (app, ClubDigest, db, User, Group, GroupMembership, RSVP, Showtime, Movie, Theatre, Watchlist,
                     Attendance, Message, Poll, PollCategory, PollOption, PollVote, ScrapeEvent)
    import digest_sections
    monkeypatch.setattr(digest_sections, '_doubles', lambda films: None)      # (it would have the best of these, and which films the ones that take turns
    monkeypatch.setattr(digest_sections, 'TAKING_TURNS', [])                  # have goes by the hour it is: tests/backend/test_digest_sections.py has them)
    setup_db()
    with app.app_context():
        now = datetime.now().replace(minute=0, second=0, microsecond=0)
        afi, suns = Theatre.query.filter_by(slug='afi').first(), Theatre.query.filter_by(slug='suns').first()
        g = Group(name='Digest Club', slug='digest-club', is_public=False, theatres='afi,suns'); db.session.add(g); db.session.flush()
        users = [User(email=f'd{i}@t.dev', name=n, is_active=True, discord_user_id=f'77{i}' if i < 3 else None)
                 for i, n in enumerate(['Ana', 'Bo', 'Cy', 'Dee'])]
        db.session.add_all(users); db.session.flush()
        A, B, C, D = users
        for u in users:
            db.session.add(GroupMembership(user_id=u.id, group_id=g.id, status='active'))
        def film(title, year):
            m = Movie(title=title, release_year=str(year)); db.session.add(m); db.session.flush(); return m
        def show(m, th, hours, fmt=None, event=None):
            s = Showtime(movie_id=m.id, theatre_id=th.id, start_time=now + timedelta(hours=hours),
                         end_time=now + timedelta(hours=hours + 2), format_label=fmt, event_label=event)
            db.session.add(s); db.session.flush(); return s
        y = now.year
        conv = film('THE CONVERSATION', 1974); conv_s = show(conv, afi, 30, '35mm')                       # one night, 35mm, old
        lotr = film('FELLOWSHIP', 2001)
        for h in range(10, 10 + 8 * 12, 12): show(lotr, afi, h); show(lotr, suns, h + 1)                # wide re-release
        new35 = film('NEW ON FILM', y); show(new35, suns, 50, '35mm')                                     # new, once, 35mm
        qa = film('INDIE DOC', y - 1); show(qa, suns, 60, event='INDIE DOC + Q&A with the director'); show(qa, suns, 84)
        olds = [film(f'CLASSIC {i}', 1950 + i) for i in range(6)]                                         # 6 more rare films
        for i, m in enumerate(olds): show(m, afi, 100 + i)
        want = film('SINNERS', y); want_s = show(want, afi, 40); show(want, afi, 64)                       # 2 watchers, nobody going
        hot = film('HOT TICKET', y); hot_s = show(hot, afi, 20); show(hot, afi, 44)                        # 2 watchers, someone going
        solo = film('SOLO WANT', y); show(solo, suns, 22); show(solo, suns, 46)                            # 1 watcher
        leaving = film('LEAVING', y - 1)
        for d in (-6, -4, -2): show(leaving, suns, d * 24)
        leave_s = show(leaving, suns, 70)                                                                  # final showing in window
        later = film('SUNS LATER', y - 3)                                                                 # suns' full schedule runs on
        for d in range(4, 13):                                                                            # without a break (older and
            for h in (12, 15, 18, 21): show(later, suns, 24 * d + h)                                     # common: in no digest section)
        edge = film('EDGE', y - 1)
        for d in (-5, -3): show(edge, afi, d * 24)
        edge_s = show(edge, afi, 24 * 6 + 20)                                                              # last afi show... see below
        opener = film('OPENER', y); show(opener, afi, 26); show(opener, suns, 27)                          # first ever showings
        returning = film('RETURNING', y); show(returning, afi, -24 * 20); show(returning, afi, 28)          # had earlier showings
        for u in (A, B):
            db.session.add(Watchlist(user_id=u.id, movie_id=want.id))
            db.session.add(Watchlist(user_id=u.id, movie_id=hot.id))
        db.session.add(Watchlist(user_id=C.id, movie_id=solo.id))
        db.session.add(RSVP(user_id=C.id, showtime_id=hot_s.id, group_id=g.id, status='going'))
        # last week: check-ins and talk
        past = show(conv, afi, -48); past2 = show(film('LAST WEEK', y), suns, -30)
        for u in (A, B):
            db.session.add(RSVP(user_id=u.id, showtime_id=past.id, group_id=g.id, status='going'))
        db.session.add(Attendance(user_id=C.id, showtime_id=past.id, status='went', answered_at=datetime.utcnow()))
        db.session.add(Attendance(user_id=D.id, showtime_id=past2.id, status='went', answered_at=datetime.utcnow()))
        for i in range(4):
            db.session.add(Message(user_id=A.id, showtime_id=past.id, group_id=g.id, body=f'c{i}', created_at=datetime.utcnow()))
        p = Poll(group_id=g.id, created_by=A.id, title='Fest picks', status='scored', scoring_mode='single',
                 scored_at=datetime.utcnow() - timedelta(days=1)); db.session.add(p); db.session.flush()
        c = PollCategory(poll_id=p.id, title='Best'); db.session.add(c); db.session.flush()
        o = PollOption(category_id=c.id, text='X'); db.session.add(o); db.session.flush(); c.correct_option_id = o.id
        db.session.add(PollVote(category_id=c.id, user_id=B.id, option_id=o.id))
        # Last week's was set out by day, so this one is by kind (test_digest_sections.py has the days)
        db.session.add(ClubDigest(group_id=g.id, week_of=(now - timedelta(days=now.weekday() + 7)).date(), published_at=datetime.utcnow(), payload_json='{"layout": "days"}'))
        db.session.add(ScrapeEvent(theatre_id=afi.id, event_type='new_drop', payload_json=json.dumps({'new_showtime_count': 23})))
        db.session.commit()
        G, IDS = g.id, {'conv': conv_s.id, 'want': want_s.id, 'leave': leave_s.id, 'edge': edge_s.id}
    import app as A
    A.HOME_GROUP_ID = G                    # the club with the Discord server (its members below)

    all_linked_present()   # R6a.1: they're all in the club's server
    with app.app_context():                # …and let the digest mention their watchlists
        Watchlist.query.update({'share_discord': True}); db.session.commit()
    d = client().get('/api/internal/digest', query_string={'group_id': G, 'days': 7, 'public': '1'}, headers=H).json
    return {'d': d, 'ids': IDS, 'now': now}


def rows(d, section):
    return d[section] if section in d else next((s['rows'] for s in d['sections'] if s['key'] == section), [])


def titles(d, section):
    return [x['title'] for x in rows(d, section)]


def test_rare_screenings_lead_with_their_reasons(digest):
    d = digest['d']
    top = rows(d, 'rare')[0]
    assert top['title'] == 'THE CONVERSATION' and top['note'] == 'one night only · 35mm · 1974'
    assert 'FELLOWSHIP' not in titles(d, 'rare')                               # a wide re-release isn't rare
    assert len(rows(d, 'rare')) == 5                                            # capped, with a way to the others
    assert next(s['more'] for s in d['sections'] if s['key'] == 'rare') > 0


def test_a_q_and_a_adds_points_and_a_reason(digest):
    from app import app, rarity, Showtime
    with app.app_context():
        s = Showtime.query.filter(Showtime.event_label.like('%Q&A%')).first()
        score, why = rarity(s, 2, 1, digest['now'].year)
    assert 'Q&A' in why and '2 showings' in why and score == 5


def test_make_plans(digest):
    d = digest['d']
    assert titles(d, 'plans') == ['SINNERS'] and d['plans'][0]['wanters'] == ['Ana', 'Bo']
    assert d['plans'][0]['showtime_id'] == digest['ids']['want']
    assert 'HOT TICKET' not in titles(d, 'plans') and 'HOT TICKET' in titles(d, 'whos_going')   # someone's going
    assert 'SOLO WANT' not in titles(d, 'plans')                                               # one watcher isn't enough
    assert [w['planned'] for w in d['watchlist'] if w['title'] == 'SINNERS'] == [True]


def test_last_chance_and_opening(digest):
    d = digest['d']
    assert [x['title'] for x in d['last_chance']] == ['LEAVING']      # final showing, its theatre's schedule runs on
    said = {r['title']: r['note'] for r in next(s['rows'] for s in d['sections'] if s['key'] == 'last_chance')}
    assert said['LEAVING'] is None and 'EDGE' not in said             # EDGE's last showing is just the schedule's edge
    assert any(o['title'] == 'OPENER' and o['note'] == 'and at one more theatre' for o in rows(d, 'opening'))
    assert 'RETURNING' not in titles(d, 'opening') and 'THE CONVERSATION' not in titles(d, 'opening')
    every = [t for s in ('plans', *(s['key'] for s in d['sections'])) for t in titles(d, s)]
    assert len(every) == len(set(every))                              # each film in one section


def test_last_weeks_recap(digest):
    d = digest['d']
    r = d['recap']
    assert r['checkins'] == 4 and r['films'] == 2 and r['top_film'] == {'title': 'THE CONVERSATION', 'count': 3}
    assert r['discussed']['comments'] == 4 and r['poll'] == {'title': 'Fest picks', 'winner': 'Bo', 'kernels': 1}
    assert d['new_on_calendar'][0]['showtimes'] == 23


@pytest.fixture
def post(digest):
    import embeds
    return embeds.digest_message(digest['d'], tag_watchers=True)


def test_the_discord_post(post):
    content, embed, tagged, plans = post
    names = [f.name for f in embed.fields]
    assert names[:2] == ["Who's going", "Make plans (nobody's going yet)"] and names[-2:] == ['On your watchlists', 'Last week']
    assert {'Rare this week', 'Opening this week', 'Last chance'} <= set(names[2:-2]) and len(names[2:-2]) <= 5
    field = {f.name: f.value for f in embed.fields}
    assert embed.footer.text == 'New on the calendar: AFI +23'
    assert all('](http' in f.value.split('\n')[-1] for f in embed.fields if f.name in ('Rare this week', 'Opening this week'))     # each leads to its place on the site
    assert 'one night only · 35mm · 1974' in field['Rare this week']
    assert 'SINNERS' not in field['On your watchlists'] and 'SINNERS' in content     # under plans only — but still pinged
    assert sum(f.value.count('\n') + 1 for f in embed.fields) <= 27          # short
    assert [p['title'] for p in plans] == ['SINNERS']                          # for the Going buttons


def test_a_section_ends_with_the_way_there():
    """How many more there are, or what's there. It's never what gets cut."""
    import embeds
    row = lambda n: {'showtime_id': n, 'movie_id': n, 'title': f'Film {n} ' + 'of a very long name ' * 9, 'start_time': '2027-01-05T18:30:00', 'theatre': 'AFI', 'format_label': None, 'note': None}
    section = lambda **k: {'key': 'x', 'title': 'Classics', 'rows': [row(1)], 'more': 0, 'path': '/browse?when=week&shelf=classics', 'see': 'On the site', **k}
    last = lambda **k: embeds.digest_message({'sections': [section(**k)]})[1].fields[0].value.split('\n')[-1]
    at = embeds.SITE_URL
    assert last() == f'[On the site]({at}/browse?when=week&shelf=classics)'
    assert last(more=3) == last(more=3, rows=[row(n) for n in range(5)]) == f'[+3 more]({at}/browse?when=week&shelf=classics)'
    assert last(path=None).startswith('**Film 1')
    assert len(embeds.digest_message({'sections': [section(rows=[row(n) for n in range(5)])]})[1].fields[0].value) <= 1024


def test_the_buttons_under_it():
    """Going for each film to plan, then Discover and the calendar, which are there with nothing to plan too."""
    from features import threads
    labels = lambda view: [[getattr(b, 'item', b).label for b in view.children if b.row == n] for n in (0, 1)]
    plan = {'title': 'SINNERS', 'start_time': '2027-01-05T18:30:00', 'showtime_id': 7}

    async def look():
        assert labels(threads.digest_view([plan])) == [['Going · SINNERS Tue 6:30 PM'], ['Discover', 'Calendar']]
        assert labels(threads.digest_view([])) == [['Discover', 'Calendar'], []]
        assert [len(r) for r in threads.digest_rows([plan] * 6)] == [5, 2] and [len(r) for r in threads.digest_rows([])] == [2, 0]
    asyncio.run(look())


def test_a_double_feature_and_a_film_thats_only_announced():
    """Both films and both times on a line, and the day alone when that's all anybody knows."""
    import embeds
    row = lambda **k: {'showtime_id': 1, 'movie_id': 1, 'title': 'The Warriors', 'start_time': '2027-01-05T18:30:00', 'theatre': 'ALAMO CC', 'format_label': '35mm', 'note': None, **k}
    bill = row(note='both on 35mm', then=row(title='Invasion of the Body Snatchers', start_time='2027-01-05T21:00:00'))
    said = "**The Warriors**, Tue 1/5 6:30 PM, then **Invasion of the Body Snatchers**, 9 PM, ALAMO CC · both on 35mm"
    assert embeds._digest_row(bill) == embeds._digest_row(bill, by_day=True) == said                 # (it isn't under its day, in a week set out by day)
    assert embeds._digest_row(row(showtime_id=None, title='Solaris', start_time='2027-01-12', theatre='SUNS', format_label=None)) == '**Solaris**, Tue 1/12, SUNS'
