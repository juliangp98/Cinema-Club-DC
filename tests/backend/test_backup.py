"""Database copies: one a night outside the database, good ones only, and a way back."""
import glob
import gzip
import os
import sqlite3
import stat
from datetime import datetime, timedelta

import pytest

NIGHT = datetime(2026, 12, 30, 4, 5)


@pytest.fixture
def db(tmp_path, monkeypatch):
    import backup
    monkeypatch.setenv('BACKUP_DIR', str(tmp_path / 'backups'))
    monkeypatch.setattr(backup, 'uploads', lambda: str(tmp_path / 'media'))
    path = str(tmp_path / 'live.db')
    con = sqlite3.connect(path)
    con.execute('PRAGMA journal_mode=WAL')
    con.execute('CREATE TABLE user (id INTEGER PRIMARY KEY, name TEXT)')
    con.execute("INSERT INTO user (name) VALUES ('Ana')")
    con.commit()
    yield path, con                                       # still open: what it wrote last is only in the WAL
    con.close()


def names(file, tmp_path):
    out = tmp_path / 'opened.db'
    out.write_bytes(gzip.open(file).read())
    con = sqlite3.connect(out)
    try:
        return [n for (n,) in con.execute('SELECT name FROM user ORDER BY id')]
    finally:
        con.close()


def test_one_a_night_whole_and_private(db, tmp_path):
    import backup
    path, _ = db
    made = backup.save('nightly', NIGHT, path)
    assert os.path.basename(made) == 'cinemaclub-2026-12-30-nightly.db.gz' and names(made, tmp_path) == ['Ana']
    assert stat.S_IMODE(os.stat(made).st_mode) == 0o600
    assert backup.save('nightly', NIGHT + timedelta(hours=3), path) is None           # the other process, or later that day
    assert os.listdir(backup.folder()) == [os.path.basename(made)]                    # nothing half-made left


def test_the_newest_are_kept(db):
    import backup
    path, _ = db
    backup.save('before-start', NIGHT, path)
    for d in range(17):
        backup.save('nightly', NIGHT + timedelta(days=d), path)
    kept = sorted(os.path.basename(f) for f in glob.glob(backup.folder() + '/*nightly*'))
    assert len(kept) == 14 and kept[-1].startswith('cinemaclub-2027-01-15') and len(os.listdir(backup.folder())) == 15


def test_a_failed_copy_is_said_and_leaves_no_file(db, tmp_path, capsys, monkeypatch):
    import backup
    bad = tmp_path / 'bad.db'
    bad.write_bytes(b'not a database' * 100)
    assert backup.save('nightly', NIGHT, str(bad)) is None and 'Backup failed' in capsys.readouterr().out
    assert os.listdir(backup.folder()) == []
    monkeypatch.setenv('BACKUP_DIR', str(bad))                                        # not a folder: the site still starts
    assert backup.save('before-start', NIGHT, db[0]) is None and 'Backup failed' in capsys.readouterr().out
    monkeypatch.delenv('BACKUP_DIR')
    assert backup.save('nightly', NIGHT, db[0]) is None and capsys.readouterr().out == ''


def test_restoring_puts_it_back_and_copies_what_was_there(db, tmp_path):
    import backup
    path, con = db
    made = backup.save('nightly', NIGHT, path)
    con.execute("UPDATE user SET name = 'Wrong'")
    con.commit()
    backup.restore(os.path.basename(made), path)
    assert [n for (n,) in con.execute('SELECT name FROM user')] == ['Ana']            # a connection that was open sees it too
    [before] = glob.glob(backup.folder() + '/*before-restore*')
    assert names(before, tmp_path) == ['Wrong'] and not os.path.exists(path + '.restoring')


def test_no_restore_without_a_copy_first(db, tmp_path, monkeypatch):
    import backup
    path, con = db
    made = backup.save('nightly', NIGHT, path)
    con.execute("UPDATE user SET name = 'Newer'")
    con.commit()
    monkeypatch.delenv('BACKUP_DIR')
    with pytest.raises(SystemExit):
        backup.restore(made, path)
    assert [n for (n,) in con.execute('SELECT name FROM user')] == ['Newer']


def test_one_cut_off_is_said_and_folder_names_dont_matter(db, tmp_path, monkeypatch, capsys):
    import backup
    monkeypatch.setenv('BACKUP_DIR', str(tmp_path / 'manual-copies'))
    assert os.path.basename(backup.save('manual', NIGHT, db[0])) == 'cinemaclub-2026-12-30-manual-040500.db.gz'
    open(tmp_path / 'manual-copies' / 'cinemaclub-2026-12-30-before-start.db.gz.part', 'w').close()
    capsys.readouterr()
    assert backup.save('before-start', NIGHT, db[0]) is None and 'cut off' in capsys.readouterr().out


def test_a_broken_copy_isnt_restored(db, tmp_path):
    import backup
    path, con = db
    broken = tmp_path / 'broken.db.gz'
    broken.write_bytes(gzip.compress(b'nope' * 500))
    with pytest.raises(Exception):
        backup.restore(str(broken), path)
    assert [n for (n,) in con.execute('SELECT name FROM user')] == ['Ana']


def picture(tmp_path, letter, words=b'a face'):
    (tmp_path / 'media' / 'pictures').mkdir(parents=True, exist_ok=True)
    name = letter * 32 + '.webp'
    (tmp_path / 'media' / name).write_bytes(words)
    return name


def test_uploaded_pictures_go_along_once(db, tmp_path, monkeypatch, capsys):
    import backup
    path, _ = db
    face = picture(tmp_path, 'a')
    (tmp_path / 'media' / 'pictures' / 'map.png').write_bytes(b'drawn again when asked for')
    (tmp_path / 'media' / 'notes.txt').write_bytes(b'not one of ours')
    backup.save('nightly', NIGHT, path)
    kept = tmp_path / 'backups' / 'media'
    assert [p.name for p in kept.iterdir()] == [face] and (kept / face).read_bytes() == b'a face'
    assert stat.S_IMODE((kept / face).stat().st_mode) == 0o600 and '1 uploaded picture backed up' in capsys.readouterr().out
    copied = []
    real = backup._copy_picture
    monkeypatch.setattr(backup, '_copy_picture', lambda *a: copied.append(a) or real(*a))
    another = picture(tmp_path, 'b')
    backup.save('nightly', NIGHT + timedelta(days=1), path)
    assert len(copied) == 1 and {p.name for p in kept.iterdir()} == {face, another}


def test_a_picture_taken_down_goes_when_no_copy_wants_it(db, tmp_path):
    import backup
    path, _ = db
    face = picture(tmp_path, 'a')
    first = backup.save('nightly', NIGHT, path)
    os.remove(tmp_path / 'media' / face)
    kept = tmp_path / 'backups' / 'media' / face
    long_ago = datetime(2026, 1, 1).timestamp()
    os.utime(first, (long_ago, long_ago))
    backup.save('nightly', NIGHT + timedelta(days=1), path)
    assert kept.exists()                                       # the first night's copy still has them in it
    os.remove(first)
    os.utime(kept, (long_ago, long_ago))
    backup.save('nightly', NIGHT + timedelta(days=2), path)
    assert not kept.exists()


def test_restoring_brings_back_the_pictures_it_wants(db, tmp_path, capsys):
    import backup
    path, con = db
    face, other = picture(tmp_path, 'a'), picture(tmp_path, 'b')
    con.execute('ALTER TABLE user ADD COLUMN avatar_url TEXT')
    con.execute('UPDATE user SET avatar_url = ?', (f'/api/media/{face}',))
    con.commit()
    made = backup.save('nightly', NIGHT, path)
    for n in (face, other):
        os.remove(tmp_path / 'media' / n)
    backup.restore(made, path)
    assert (tmp_path / 'media' / face).read_bytes() == b'a face' and not (tmp_path / 'media' / other).exists()
    assert 'and 1 uploaded picture.' in capsys.readouterr().out


def test_trouble_with_a_picture_doesnt_spoil_the_copy(db, tmp_path, monkeypatch, capsys):
    import backup
    path, _ = db
    picture(tmp_path, 'a')

    def full(*_):
        raise OSError('No space left on device')
    monkeypatch.setattr(backup, '_copy_picture', full)
    made = backup.save('nightly', NIGHT, path)
    assert names(made, tmp_path) == ['Ana'] and 'pictures failed: No space left' in capsys.readouterr().out


def test_docker_keeps_them_outside_the_database_and_out_of_git():
    root = os.path.join(os.path.dirname(__file__), '..', '..')
    read = lambda f: open(os.path.join(root, f)).read()
    assert './backups:/app/backups' in read('docker-compose.yml') and 'BACKUP_DIR=/app/backups' in read('docker-compose.yml')
    assert 'backups/' in read('.dockerignore') and 'backups/*' in read('.gitignore') and os.path.exists(os.path.join(root, 'backups/.gitkeep'))
    start = read('backend/entrypoint.sh')
    assert start.index("backup.save('before-start')") < start.index('prepare_db()\n')
