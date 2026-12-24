"""What someone's films add up to, a line each (tidbits.py)."""
import tidbits
from app import _active_membership, _profile_target, app, db, Group, jsonify, request, require_auth


@app.route('/api/users/<int:user_id>/tidbits')
@require_auth
def user_tidbits(user_id):
    """The few worth saying about someone, next to the rest of a club you're both in (?group_id=): yours from
    everything you've seen, someone else's from what the club knows about, unless they've turned it off."""
    me, target, _, err = _profile_target(user_id)
    if err:
        return err
    group_id = request.args.get('group_id', type=int)
    if not group_id or not _active_membership(me, group_id) or not _active_membership(target, group_id):
        return jsonify([])
    return jsonify(tidbits.of_person(db.session.get(Group, group_id), target, me))
