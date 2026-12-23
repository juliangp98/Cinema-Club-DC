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
        print(f'⚠️  Backup failed: {e}', flush=True)
        return None
    try:
        if os.path.exists(part) and time.time() - os.path.getmtime(part) > 3600:
            os.remove(part)                               # one that was cut off
        os.close(os.open(part, os.O_CREAT | os.O_EXCL, 0o600))      # the other server process has it: FileExistsError
    except FileExistsError:
        print(f'{kind} backup: another one is being made (or was cut off in the last hour), so not this time', flush=True)
        return None
    except OSError as e:
        print(f'⚠️  Backup failed: {e}', flush=True)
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
        return target
    except Exception as e:
        print(f'⚠️  Backup failed: {e}', flush=True)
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
    print(f'Restored {file}. Restart the backend and the bot.')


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
