"""A club whose members have a Letterboxd diary, for the tests about it (site and bot):
`club`, the fixture, with the diary Letterboxd answers with (DIARY)."""
import csv
import io
import zipfile
from datetime import date, datetime, timedelta

import pytest

from helpers import client, setup_db


def feed(*entries):
    items = []
    for e in entries:
        if e.get('list'):
            items.append(f"<item><title>{e['title']}</title><link>https://letterboxd.com/x/list/y/</link>"
                         f"<guid>letterboxd-list-{e['guid']}</guid></item>")
            continue
        rating = f"<letterboxd:memberRating>{e['rating']}</letterboxd:memberRating>" if e.get('rating') else ''
        liked = f"<letterboxd:memberLike>{e['liked']}</letterboxd:memberLike>" if e.get('liked') else ''
        tmdb = f"<tmdb:movieId>{e['tmdb']}</tmdb:movieId>" if e.get('tmdb') else ''
        warning = '<p><em>This review may contain spoilers.</em></p>' if e.get('spoilers') else ''
        words = f"<description><![CDATA[<p><img src='x'/></p> {warning}<p>{e['review']}</p>]]></description>" if e.get('review') else ''
        items.append(f"""<item><title>{e['title']}</title><link>https://letterboxd.com/ana/film/{e['guid']}/</link>
          <guid isPermaLink="false">letterboxd-{e.get('kind', 'review')}-{e['guid']}</guid>
          <letterboxd:watchedDate>{e['day'].isoformat()}</letterboxd:watchedDate><letterboxd:rewatch>{e.get('rewatch', 'No')}</letterboxd:rewatch>
          <letterboxd:filmTitle>{e['title']}</letterboxd:filmTitle><letterboxd:filmYear>{e['year']}</letterboxd:filmYear>
          {rating}{liked}{tmdb}{words}</item>""")
    return ("""<?xml version='1.0' encoding='utf-8'?><rss version="2.0" xmlns:letterboxd="https://letterboxd.com"
      xmlns:tmdb="https://themoviedb.org"><channel><title>Letterboxd - ana</title>""" + ''.join(items)
            + '</channel></rss>').encode()


TODAY = date.today()


def ago(n):
    return TODAY - timedelta(days=n)


DIARY = [
    {'guid': 1, 'title': 'Vertigo', 'year': 1958, 'tmdb': 426, 'rating': '4.5', 'day': TODAY - timedelta(days=1)},
    {'guid': 2, 'title': 'North by Northwest', 'year': 1959, 'tmdb': 213, 'day': TODAY - timedelta(days=2)},
    {'guid': 3, 'title': 'Home Alone', 'year': 1990, 'tmdb': 771, 'day': TODAY - timedelta(days=1)},   # no RSVP
    {'guid': 4, 'title': 'A list', 'list': True},
]


@pytest.fixture
def club(monkeypatch):
    """Ana and Bo in club 1 (Adm its admin). Ana said she was going to VERTIGO
    (TMDB 426) last night and "NORTH BY NORTHWEST in 70mm" (no TMDB id) two
    nights ago. Letterboxd answers with DIARY for any username but "nobody"."""
    import letterboxd
    from app import app, db, GroupMembership, Movie, RSVP, Showtime, Theatre, User
    setup_db()
    with app.app_context():
        us = {n: User(name=n, email=f'{n.lower()}@lb.test', is_active=True) for n in ('Ana', 'Bo', 'Adm')}
        db.session.add_all(us.values())
        db.session.flush()
        for n, u in us.items():
            db.session.add(GroupMembership(user_id=u.id, group_id=1, status='active', role='admin' if n == 'Adm' else 'member'))
        afi = Theatre.query.filter_by(slug='afi').first()
        ids = {n: u.id for n, u in us.items()}
        for key, title, tmdb, year, days in (('VERTIGO', 'VERTIGO', 426, '1958', 1),
                                             ('NXNW', 'NORTH BY NORTHWEST in 70mm', None, '1959', 2)):
            m = Movie(title=title, tmdb_id=tmdb, release_year=year)
            db.session.add(m)
            db.session.flush()
            s = Showtime(movie_id=m.id, theatre_id=afi.id,
                         start_time=datetime.combine(TODAY - timedelta(days=days), datetime.min.time()).replace(hour=19))
            db.session.add(s)
            db.session.flush()
            db.session.add(RSVP(user_id=us['Ana'].id, showtime_id=s.id, group_id=1, status='going'))
            ids[key] = s.id
        db.session.commit()
        slug = db.session.get(__import__('app').Group, 1).slug
    calls = []

    def fake_fetch(username):
        calls.append(username)
        return (None, 'not_found') if username == 'nobody' else (letterboxd.parse(feed(*DIARY)), None)
    monkeypatch.setattr(letterboxd, 'fetch', fake_fetch)
    return {**ids, 'slug': slug, 'calls': calls}


def connect(c, who='Ana', username='ana'):
    return client(c[who]).post('/api/me/letterboxd', json={'username': username})


def attendance(uid, sid):
    from app import app, Attendance
    with app.app_context():
        a = Attendance.query.filter_by(user_id=uid, showtime_id=sid).first()
        return (a.status, a.source) if a else None


def counted(uid, sid, group_id=1):
    """What a club counts for them: 'went', 'missed' or None (their own check-in is `attendance`)."""
    from app import app
    import check_ins
    with app.app_context():
        return next((r.status for r in check_ins.answers([uid], group_id, sid)), None)


# ─── The club's channel, where Filmlinkd posts ────────────────────────────────

DISCORD = {'Adm': '11', 'Ana': '12', 'Bo': '13'}


@pytest.fixture
def channel(club):
    """`club` with its Discord server (900), everyone in it, and Ana's diary connected.
    Nothing's been read from it yet: DIARY is what the next read finds."""
    from app import app, db, DiscordServer, DiscordServerMember, User
    with app.app_context():
        DiscordServer.query.filter_by(group_id=1).delete()
        db.session.add(DiscordServer(guild_id='900', group_id=1))
        for n, did in DISCORD.items():
            db.session.get(User, club[n]).discord_user_id = did
            db.session.add(DiscordServerMember(guild_id='900', discord_user_id=did))
        ana = db.session.get(User, club['Ana'])
        ana.letterboxd_username, ana.letterboxd_sync = 'ana', True
        db.session.commit()
    return club


STAR, HALF, AGAIN, LIKED = '<:s:851134022251970610>', '<:h:851199023854649374>', '<:r:851135667546488903>', '<:l:851138401557676073>'


def message_id(n=1, days=0):
    """A Discord message's id: when it was sent (now, or at noon `days` ago), and which of that moment's."""
    sent = datetime.now().astimezone() - timedelta(days=days)
    sent = sent.replace(hour=12) if days else sent           # (before 5 AM "saw Heat" is the evening before: not for a test to run into)
    return str((int(sent.timestamp() * 1000) - 1420070400000 << 22) + int(n))


def filmlinkd(title='Vertigo', year=1958, day=None, review='', who='ana', verb='watched', name=None, marks=STAR * 4 + HALF):
    """What the bot passes on of one of its posts."""
    lines = [f"**{day.strftime('%b')} {day.day}{f' {day.year}' if day.year != TODAY.year else ''}**" if day else '', marks]
    return {'author_name': f'{name or who.title()} {verb}...', 'author_url': f'https://letterboxd.com/{who}/', 'title': f'{title} ({year})',
            'url': f"https://letterboxd.com/{who}/film/{title.lower().replace(' ', '-')}/", 'description': ' '.join(lines) + ('\n┈┈┈┈┈┈┈┈┈┈┈┈\n' + review if review else '')}


def showing(title, year, days=1, theatre='afi', hour=19, tmdb=None, fmt=None):
    """A screening `days` ago. Returns its id."""
    from app import app, db, Movie, Showtime, Theatre
    with app.app_context():
        m = Movie.query.filter_by(title=title).first() or Movie(title=title, release_year=str(year), tmdb_id=tmdb)
        db.session.add(m)
        db.session.flush()
        s = Showtime(movie_id=m.id, theatre_id=Theatre.query.filter_by(slug=theatre).first().id, format_label=fmt,
                     start_time=datetime.combine(TODAY - timedelta(days=days), datetime.min.time()).replace(hour=hour))
        db.session.add(s)
        db.session.commit()
        return s.id


# ─── The file Letterboxd gives them ───────────────────────────────────────────

EXPORT_NAMES = {'watchlist': 'watchlist.csv', 'diary': 'diary.csv', 'reviews': 'reviews.csv', 'ratings': 'ratings.csv', 'watched': 'watched.csv', 'likes': 'likes/films.csv'}
EXPORT_COLS = {'watchlist': 'Date,Name,Year,Letterboxd URI', 'watched': 'Date,Name,Year,Letterboxd URI', 'likes': 'Date,Name,Year,Letterboxd URI',
               'ratings': 'Date,Name,Year,Letterboxd URI,Rating', 'diary': 'Date,Name,Year,Letterboxd URI,Rating,Rewatch,Tags,Watched Date',
               'reviews': 'Date,Name,Year,Letterboxd URI,Rating,Rewatch,Review,Tags,Watched Date'}


def line(title='Heat', year=1995, day=None, rating='', rewatch='', review='', uri=None):
    return {'Date': '2026-12-01', 'Name': title, 'Year': year, 'Letterboxd URI': uri or f'https://boxd.it/{title.replace(" ", "")}{year}', 'Rating': rating,
            'Rewatch': rewatch, 'Tags': '', 'Watched Date': day.isoformat() if day else '', 'Review': review}


def table(part, lines, cols=None):
    out = io.StringIO()
    w = csv.DictWriter(out, (cols or EXPORT_COLS[part]).split(','), extrasaction='ignore', lineterminator='\r\n')
    w.writeheader(), w.writerows(lines)
    return ('\ufeff' + out.getvalue()).encode()


def export(folder='', **parts):
    """The zip, with these parts: diary=[line(…), …]."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for part, lines in parts.items():
            z.writestr(folder + EXPORT_NAMES.get(part, part), lines if isinstance(lines, bytes) else table(part, lines))
    return buf.getvalue()


def whole(*days, **parts):
    """A whole export with these in the diary, and the films in the lists it always has."""
    films = [{**d, 'Watched Date': '', 'Rating': '', 'Letterboxd URI': f"https://boxd.it/film{d['Name']}{d['Year']}".replace(' ', '')} for d in days]
    return export(**{'diary': list(days), 'reviews': [d for d in days if d['Review']], 'watched': films, 'ratings': [], 'likes': [], 'watchlist': [], **parts})


def brought_in(c, name='Ana'):
    """What's kept of their file: [(title, day, stars, liked, rewatch, review)], the ones with no day first."""
    from app import app, LetterboxdPast
    with app.app_context():
        return [(r.title, r.watched_on, r.rating, r.liked, r.rewatch, r.review) for r in LetterboxdPast.query.filter_by(user_id=c[name]).order_by(LetterboxdPast.watched_on, LetterboxdPast.title)]
