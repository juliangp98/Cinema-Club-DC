"""Copies of the database, kept outside it: one a night, and one before the
day's first start (so before an update's migrations). They go to BACKUP_DIR (Docker: the
project's backups/ folder on the NAS, see docker-compose.yml); without it,
nothing here runs.

    python backup.py                       make one now
    python backup.py restore FILE          put one back (the current database is copied first)

A copy is taken with SQLite's own VACUUM INTO (whole, even while the site is
writing), checked, compressed, and only then given its name, so a file with
the right name is a good one. They hold members' emails: only the owner can
read them, and they stay out of git and the Docker images.

The pictures people uploaded (media.py) go along, each once, in the folder's
`media`; restoring puts back any the database wants that are gone. (The rest of
instance/media is drawn again when it's asked for.)
"""
import glob
import gzip
import os
import shutil
import sqlite3
import sys
import time

import places

KEEP = {'nightly': 14, 'before-start': 5, 'before-restore': 3, 'before-delete': 5, 'before-update': 3, 'manual': 5}
ONCE_A_DAY = ('nightly', 'before-start')           # a server that keeps restarting can't push out the good ones
NIGHT_HOUR = 4                     # after the last screening, before the morning scrape
CHECK_EVERY = 600


def folder():
    return os.environ.get('BACKUP_DIR') or None


def uploads():
    from app import app
    return os.path.join(app.instance_path, 'media')


def database():
    from app import app, db
    with app.app_context():
        path = db.engine.url.database if db.engine.url.get_backend_name() == 'sqlite' else None
    return path if path and os.path.exists(path) else None


def _name(kind, now):
    at = '' if kind in ONCE_A_DAY else f'-{now:%H%M%S}'
    return f'cinemaclub-{now:%Y-%m-%d}-{kind}{at}.db.gz'


def save(kind='manual', now=None, path=None):
    """Make a `kind` copy (today's, once, for the automatic ones). Its path; None if there's nothing to do
    or it failed (said in the log: a backup never stops the site)."""
    where, path = folder(), path or database()
    if not where or not path:
        return None
    now = now or places.server_now()
    target = os.path.join(where, _name(kind, now))
    if os.path.exists(target):
        return None
    part = target + '.part'
    try:
        os.makedirs(where, exist_ok=True)
    except OSError as e:
        print(f'Backup failed: {e}', flush=True)
        return None
    try:
        if os.path.exists(part) and time.time() - os.path.getmtime(part) > 3600:
            os.remove(part)                               # one that was cut off
        os.close(os.open(part, os.O_CREAT | os.O_EXCL, 0o600))      # the other server process has it: FileExistsError
    except FileExistsError:
        print(f'{kind} backup: another one is being made (or was cut off in the last hour), so not this time', flush=True)
        return None
    except OSError as e:
        print(f'Backup failed: {e}', flush=True)
        return None
    copy = target + '.copy'
    try:
        os.close(os.open(copy, os.O_CREAT | os.O_TRUNC, 0o600))        # only the owner's from the first byte
        con = sqlite3.connect(path, timeout=60)
        try:
            con.execute('VACUUM INTO ?', (copy,))
        finally:
            con.close()
        _check(copy)
        with open(copy, 'rb') as src, open(part, 'wb') as raw, gzip.GzipFile(fileobj=raw, mode='wb', mtime=0) as out:
            shutil.copyfileobj(src, out, 1 << 20)
        os.replace(part, target)
        print(f'Database backed up to {target} ({os.path.getsize(target) // 1024} KB)', flush=True)
        prune(where)
        keep_pictures(where)
        return target
    except Exception as e:
        print(f'Backup failed: {e}', flush=True)
        return None
    finally:
        for leftover in (copy, part):
            if os.path.exists(leftover):
                os.remove(leftover)


def _check(path):
    con = sqlite3.connect(path)
    try:
        said = con.execute('PRAGMA quick_check').fetchone()[0]
        if said != 'ok' or not con.execute("SELECT count(*) FROM sqlite_master WHERE name = 'user'").fetchone()[0]:
            raise ValueError(f"the copy doesn't check out: {said}")
    finally:
        con.close()


def prune(where):
    """Keep the newest few of each kind."""
    for kind, n in KEEP.items():
        for old in sorted(glob.glob(os.path.join(where, f'cinemaclub-????-??-??-{kind}*.db.gz')))[:-n]:
            os.remove(old)


def _pictures(where):
    import media
    return {n for n in os.listdir(where) if media.NAME_RE.match(n)} if os.path.isdir(where) else set()


def _copy_picture(src, to):
    part = f'{to}.part'
    with open(src, 'rb') as a, open(os.open(part, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600), 'wb') as b:
        shutil.copyfileobj(a, b, 1 << 20)
    os.replace(part, to)


def keep_pictures(where):
    """A copy of each uploaded picture that hasn't got one. One that's gone from the site is kept as long as there's a copy of
    the database from when it was there. A picture that can't be copied never spoils the database's own."""
    try:
        live, kept = uploads(), os.path.join(where, 'media')
        there, have, now = _pictures(live), _pictures(kept), time.time()
        if there:
            os.makedirs(kept, mode=0o700, exist_ok=True)
        for n in there - have:
            _copy_picture(os.path.join(live, n), os.path.join(kept, n))
        for n in there:
            os.utime(os.path.join(kept, n), (now, now))                       # when it was last seen on the site
        oldest = min(map(os.path.getmtime, glob.glob(os.path.join(where, 'cinemaclub-*.db.gz'))), default=now)
        for n in have - there:
            if os.path.getmtime(os.path.join(kept, n)) < oldest:
                os.remove(os.path.join(kept, n))
        if there - have:
            print(f'{len(there - have)} uploaded picture{"" if len(there - have) == 1 else "s"} backed up', flush=True)
    except Exception as e:
        print(f'Backing up the uploaded pictures failed: {e}', flush=True)


def forget_picture(url):
    """Whoever it's of deleted their account: no copy of it is kept either."""
    name = (url or '').rpartition('/')[2]
    if folder() and name in _pictures(os.path.join(folder(), 'media')):
        os.remove(os.path.join(folder(), 'media', name))


def note_gone(uid, made):
    """Somebody deleted their account: only their number, and when it was made, so an old copy that's put back doesn't bring them back."""
    if folder():
        os.makedirs(folder(), exist_ok=True)
        # (again if it's there already: leaving.again)
        with open(os.open(os.path.join(folder(), 'gone.txt'), os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600), 'a', encoding='utf-8') as f:
            f.write(f'{uid} {made}\n')


def gone():
    """[(number, when it was made)] of those."""
    path = os.path.join(folder() or '.', 'gone.txt')
    if not folder() or not os.path.exists(path):
        return []
    with open(path, encoding='utf-8') as f:
        return [(int(uid), made) for uid, _, made in (line.strip().partition(' ') for line in f) if uid.isdigit()]


def _pictures_back(path):
    """The pictures the restored database wants that aren't on the site any more. How many."""
    kept, live = os.path.join(folder() or '.', 'media'), uploads()
    con = sqlite3.connect(path)
    try:
        columns = {(t, c) for t in ('user', 'group') for _, c, *_ in con.execute(f'PRAGMA table_info("{t}")')}
        urls = [u for t, c in (('user', 'avatar_url'), ('group', 'photo_url')) if (t, c) in columns
                for u, in con.execute(f'SELECT "{c}" FROM "{t}" WHERE "{c}" IS NOT NULL')]
    finally:
        con.close()
    wanted = ({u.rpartition('/')[2] for u in urls} & _pictures(kept)) - _pictures(live)
    os.makedirs(live, exist_ok=True)
    for n in wanted:
        _copy_picture(os.path.join(kept, n), os.path.join(live, n))
    return len(wanted)


def restore(file, path=None):
    """Put a copy back as the database (its own transaction: all of it or none)."""
    path = path or database()
    file = file if os.path.exists(file) else os.path.join(folder() or '.', file)
    plain = f'{path}.restoring'
    try:
        with gzip.open(file, 'rb') as src, open(plain, 'wb') as out:
            shutil.copyfileobj(src, out, 1 << 20)
        _check(plain)
        if not save('before-restore', path=path):
            raise SystemExit("Couldn't copy the current database first, so nothing was restored. Is BACKUP_DIR set, and can it be written to?")
        src, live = sqlite3.connect(plain), sqlite3.connect(path, timeout=60)
        try:
            src.backup(live)
        finally:
            src.close()
            live.close()
    finally:
        if os.path.exists(plain):
            os.remove(plain)
    back = _pictures_back(path)
    print(f'Restored {file}{f", and {back} uploaded picture" if back else ""}{"s" if back > 1 else ""}. Restart the backend and the bot.')


def start_nightly():
    """The server's own timer: tonight's copy at NIGHT_HOUR (or as soon as it's up after that)."""
    import threading

    def loop():
        while True:
            now = places.server_now()
            if now.hour >= NIGHT_HOUR:
                save('nightly', now)
            time.sleep(CHECK_EVERY)
    if folder():
        threading.Thread(target=loop, name='nightly-backup', daemon=True).start()


if __name__ == '__main__':
    if sys.argv[1:2] == ['restore'] and len(sys.argv) == 3:
        restore(sys.argv[2])
    elif len(sys.argv) == 1:
        if not folder():
            sys.exit('Set BACKUP_DIR to the folder for backups.')
        sys.exit(0 if save() else 1)
    else:
        sys.exit(__doc__)
