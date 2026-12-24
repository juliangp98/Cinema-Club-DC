"""Buttons pressed twice. What takes kernels is made under a key the button carries, so the
second press, however close behind, gets the one the first made: never two, never charged twice."""
import time
from contextvars import ContextVar
from datetime import timedelta

from sqlalchemy.exc import IntegrityError

WAIT = 6                         # seconds a second press waits for the first to finish
KEPT = timedelta(days=2)         # longer than anybody leaves a menu open and presses it again
_making = ContextVar('making', default=None)


def make_once(key, make):
    """(the id of what was made, error, whether it was there already). `make()` → (a row, error), and
    calls saving() as it saves. If nothing was saved the key is free again."""
    from app import SentOnce, _utcnow_naive, app, db
    SentOnce.query.filter(SentOnce.created_at < _utcnow_naive() - KEPT).delete()
    db.session.add(SentOnce(key=key, created_at=_utcnow_naive()))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return _first(key)
    mine = _making.set(key)
    try:
        thing, err = make()
    except Exception:
        db.session.rollback()
        row = db.session.get(SentOnce, key, populate_existing=True)
        if row and row.ref_id:                               # it's made, and what came after went wrong (telling people, say)
            app.logger.exception('Made %s, but not everything after it went through', key)
            return row.ref_id, None, False
        _forget(key)
        raise
    finally:
        _making.reset(mine)
    if err:
        _forget(key)
        return None, err, False
    return thing.id, None, False


def saving(ref_id):
    """What's being made is about to be saved under this id. The key learns it in the same commit, so there's never
    a moment when it's made and a second press can't tell."""
    from app import SentOnce
    if _making.get():
        SentOnce.query.filter_by(key=_making.get()).update({'ref_id': ref_id})


def one_at_a_time():
    """From here until this request saves (or doesn't), nobody else can: of two presses at once, the second looks after the
    first has saved. It changes nothing: it takes the database's one write lock."""
    from app import db
    db.session.execute(db.text('UPDATE bot_setting SET value = value WHERE 0'))


def used(key):
    """Whether something's been made (or is being made) under this key."""
    from app import SentOnce, db
    return db.session.get(SentOnce, key) is not None


def _forget(key):
    from app import SentOnce, db
    SentOnce.query.filter_by(key=key).delete()
    db.session.commit()


def _first(key):
    """What the first press made, once it has."""
    from app import SentOnce, db
    until = time.monotonic() + WAIT
    while True:
        row = db.session.get(SentOnce, key, populate_existing=True)
        if row is None:
            return None, "That didn't go through. Try it again.", False
        if row.ref_id:
            return row.ref_id, None, True
        db.session.rollback()                                # the next look sees what others have saved since
        if time.monotonic() > until:
            return None, "Your first press is still going through. Give it a moment, and look whether it's there before sending another.", False
        time.sleep(0.15)
