"""What someone's films add up to, a line each (tidbits.py)."""
import person_cards
import tidbits
from app import _active_membership, _profile_target, app, db, Group, jsonify, post_dict, request, require_auth, stat_posts


def shareable(stats, group, me):
    """These, each with what the club's channel would be told (`share`: person_cards.with_share), and its post there if it's up (`post`)."""
    stats = person_cards.with_share(group, stats, me)
    up = stat_posts(group.id, [t['name'] for t in stats if t['share']]) if any(t['share'] for t in stats) else {}
    return [{**t, 'post': post_dict(up[t['name']]) if t['name'] in up else None} for t in stats]


@app.route('/api/users/<int:user_id>/tidbits')
@require_auth
def user_tidbits(user_id):
    """What's worth saying about someone, next to the rest of a club you're both in (?group_id=): yours from
    everything you've seen, someone else's from what the club knows about, unless they've turned it off. The ones
    a page starts with come first; the rest say `more`."""
    me, target, _, err = _profile_target(user_id)
    if err:
        return err
    group_id = request.args.get('group_id', type=int)
    if not group_id or not _active_membership(me, group_id) or not _active_membership(target, group_id):
        return jsonify([])
    group = db.session.get(Group, group_id)
    return jsonify(shareable(tidbits.of_person(group, target, me, every=True), group, me))
