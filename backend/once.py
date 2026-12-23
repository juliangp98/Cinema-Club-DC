"""What this request already looked up.

One page asks the same few things many times over: who's in the club, who went to
what, which theatres are open. `once(key, build)` asks the database the first time and
gives the same answer for the rest of the request, until anything at all is written.
Outside a request (the bot's loops, start-up jobs) it always asks.
"""
from flask import g, has_request_context
from sqlalchemy import event
from sqlalchemy.engine import Engine

READS = ('SELECT', 'PRAGMA')


def once(key, build):
    """`build()`, or what it said earlier in this request. Shared between callers: don't change it."""
    from app import db
    if not has_request_context() or db.session.new or db.session.dirty or db.session.deleted:
        return build()                        # something's waiting to be saved: asking saves it first
    kept = g.setdefault('_once', {})
    if key not in kept:
        value = build()
        g.setdefault('_once', {})[key] = value          # (build may have written, and started over)
    return g._once[key]


def forget():
    if has_request_context():
        g.pop('_once', None)


@event.listens_for(Engine, 'after_cursor_execute')
def _on_write(conn, cursor, statement, parameters, context, executemany):
    if not statement.lstrip()[:6].upper().startswith(READS):
        forget()


@event.listens_for(Engine, 'commit')
@event.listens_for(Engine, 'rollback')
def _on_end(conn):
    forget()
