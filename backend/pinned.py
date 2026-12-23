"""The message with buttons the bot keeps in a club's channel: what to do there, in two lines
(bot/features/front_desk.py). The club's choice (Club settings → Discord: Group.pin_post).

The bot does what wanted() says and tells us how it went. It pins the message once, if it's allowed to
(Pin Messages) and there's room; if not, the message does its job where it is. It never argues: if someone
deletes the message the switch goes off, and if someone unpins it, it stays unpinned.
Where it is, is kept in a BotSetting, `pinned:<club>`: {message_id, channel_id, pinned: has it ever been}.
"""
import json


def _row(group):
    from app import BotSetting, db
    return db.session.get(BotSetting, f'pinned:{group.id}') or BotSetting(key=f'pinned:{group.id}', value='')


def _at(group):
    return json.loads(_row(group).value or '{}')


def wanted(group):
    """{on, message_id, channel_id, pinned, counts}: should it be up, where it is (None: nowhere), and do films
    people post count here (it says so). None: nothing to do."""
    at = _at(group)
    if not group.pin_post and not at.get('message_id'):
        return None
    return {'on': bool(group.pin_post), 'message_id': at.get('message_id'), 'channel_id': at.get('channel_id'),
            'pinned': bool(at.get('pinned')), 'counts': bool(group.count_posts)}


def unpinned(group):
    """It's up, and the bot hasn't been able to pin it."""
    at = _at(group)
    return bool(group.pin_post and at.get('message_id') and not at.get('pinned'))


def left():
    """Messages in servers that aren't their club's any more, to be taken down: [{group_id, message_id, channel_id}]."""
    from app import BotSetting, discord_group
    ours = [(int(row.key.split(':')[1]), json.loads(row.value or '{}')) for row in BotSetting.query.filter(BotSetting.key.like('pinned:%'))]
    return [{'group_id': gid, 'message_id': at['message_id'], 'channel_id': at['channel_id']}
            for gid, at in ours if at.get('message_id') and not discord_group(gid)]


def done(group, what, message_id=None, channel_id=None, pinned=False):
    """The bot says it's `up`, or that it took it `down`; or that someone deleted it (`gone`). Commits."""
    from app import db
    if what == 'gone':
        group.pin_post = False
    row = _row(group)
    row.value = json.dumps({'message_id': str(message_id), 'channel_id': str(channel_id), 'pinned': pinned} if what == 'up' else {})
    db.session.add(row)
    db.session.commit()


def deleted(message_ids):
    """Messages deleted in Discord: is one of them ours?"""
    from app import BotSetting, Group, db
    gone = {str(i) for i in message_ids}
    for row in BotSetting.query.filter(BotSetting.key.like('pinned:%')).all():
        if json.loads(row.value or '{}').get('message_id') in gone:
            done(db.session.get(Group, int(row.key.split(':')[1])), 'gone')
