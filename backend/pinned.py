"""The message the bot keeps pinned in a club's channel: what to do there, in two lines, and buttons
(bot/features/front_desk.py). The club's choice (Club settings → Discord: Group.pin_post).

The bot does what wanted() says and tells us how it went. It never argues: if someone
deletes the message, the switch goes off; so it does if Discord won't let the bot pin it.
Where it is, is kept in a BotSetting, `pinned:<club>`: {message_id, channel_id}, or {failed: true}.
"""
import json


def _row(group):
    from app import BotSetting, db
    return db.session.get(BotSetting, f'pinned:{group.id}') or BotSetting(key=f'pinned:{group.id}', value='')


def _keep(group, what):
    """The caller commits."""
    from app import db
    row = _row(group)
    row.value = json.dumps(what)
    db.session.add(row)


def _at(group):
    return json.loads(_row(group).value or '{}')


def wanted(group):
    """{on, message_id, channel_id, counts}: should it be up, where it is (None: nowhere), and do films people
    post count here (it says so). None: nothing to do."""
    at = _at(group)
    if not group.pin_post and not at.get('message_id'):
        return None
    return {'on': bool(group.pin_post), 'message_id': at.get('message_id'), 'channel_id': at.get('channel_id'), 'counts': bool(group.count_posts)}


def failed(group):
    return bool(_at(group).get('failed')) and not group.pin_post


def switch(group, on):
    """From Club settings. The caller commits; the bot does the rest within a minute."""
    group.pin_post = on
    if on:
        _keep(group, {k: v for k, v in _at(group).items() if k != 'failed'})


def done(group, what, message_id=None, channel_id=None):
    """The bot says it's `up`, or that it took it `down`; that someone deleted it (`gone`), or that Discord said no (`failed`). Commits."""
    from app import db
    if what in ('gone', 'failed'):
        group.pin_post = False
    _keep(group, {'message_id': str(message_id), 'channel_id': str(channel_id)} if what == 'up' else {'failed': True} if what == 'failed' else {})
    db.session.commit()


def deleted(message_ids):
    """Messages deleted in Discord: is one of them ours?"""
    from app import BotSetting, Group, db
    gone = {str(i) for i in message_ids}
    for row in BotSetting.query.filter(BotSetting.key.like('pinned:%')).all():
        if json.loads(row.value or '{}').get('message_id') in gone:
            done(db.session.get(Group, int(row.key.split(':')[1])), 'gone')
