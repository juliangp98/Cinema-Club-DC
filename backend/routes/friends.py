"""Polls, challenges and tournaments without a club (lobbies.py): what somebody's started or come to by a link, and starting."""
import challenges
import cities
import kernels
import links
import lobbies
import places
import stakes
import tournaments
from app import Group, Poll, _active_membership, app, current_user, db, face, jsonify, member_ids, request, require_auth, User
from refused import Refused
from routes.auth import new_guest


@app.route('/api/friends')
def friends():
    """{on, name: what they go by (None: not said yet), guest, signed_in, starter, lobbies: [{id, mine, by, people, polls, challenges, tournaments,
    available}], sent: the clubs' polls and challenges they came to by a link}. Anybody may ask; somebody who hasn't started or come to anything has none."""
    user = current_user()
    return jsonify({'on': lobbies.open_(), 'name': user.own_name if user and links.named(user) else None, 'guest': bool(user and user.is_guest),
                    'signed_in': bool(user), 'starter': kernels.STARTER,
                    'lobbies': [_lobby(g, m, user) for g, m in lobbies.all_of(user)] if user else [], 'sent': links.sent(user) if user else []})


def _lobby(group, membership, user):
    _active_membership(user, group.id)                              # (their names, as they are in here)
    ids = member_ids(group.id)
    there = {u.id: u for u in User.query.filter(User.id.in_(ids))}
    have = kernels.breakdowns(list(ids), group.id)
    people = sorted(({'id': u.id, 'name': u.name, **face(u), 'you': u.id == user.id, 'owner': u.id == group.created_by, 'kernels': have[u.id]['kernels']}
                     for u in there.values()), key=lambda p: (-p['kernels'], p['name'].casefold()))
    owner = next((p['name'] for p in people if p['owner']), None)
    polls = Poll.query.filter_by(group_id=group.id).order_by(Poll.created_at.desc()).limit(30).all()
    return {'id': group.id, 'mine': membership.role == 'admin', 'by': owner, 'people': people,
            'available': stakes.available(user.id, group.id),
            'polls': _polls(polls, user),
            'challenges': [challenges.as_dict(c, user.id, asked=False) for c in challenges.visible(group.id, user.id)],
            'tournaments': [tournaments.as_dict(t, user.id) for t in tournaments.visible(group.id, user.id)]}


def _polls(polls, user):
    from app import PollVote, poll_open
    from polls import poll_voter_count
    out = []
    for p in polls:
        poll_open(p)
        mine = {c for c, in db.session.query(PollVote.category_id).filter(PollVote.user_id == user.id, PollVote.category_id.in_([c.id for c in p.categories]))}
        out.append({**p.to_dict(), 'voters': poll_voter_count(p), 'you_picked': len(mine), 'results': None})
    return out


@app.route('/api/friends', methods=['POST'])
def start_with_friends():
    """{name}: somewhere to start a poll or a challenge with friends. No account needed: a name is. Returns {user, group_id}."""
    if not lobbies.open_():
        raise Refused('The games are only open to club members right now.', 403, 'closed')
    data = request.get_json(silent=True)
    said = data.get('name') if isinstance(data, dict) else None
    user = current_user()
    if not user:
        user = new_guest(links.good_name(said))
    elif user.is_guest and (said or not links.named(user)):
        user.name = links.a_guests(user, said)
    group = lobbies.make(user, places.asked_city() or user.city or cities.DEFAULT_CITY)
    return jsonify({'user': user.own_dict(), 'group_id': group.id})


@app.route('/api/friends/<int:group_id>/people/<int:user_id>', methods=['DELETE'])
@require_auth
def friend_out(group_id, user_id):
    """Whoever started it takes somebody out."""
    group, m = db.session.get(Group, group_id), _active_membership(current_user(), group_id)
    if not group or not group.lobby or not m or m.role != 'admin':
        raise Refused("That isn't yours to change.", 403, 'role')
    lobbies.take_out(group, user_id)
    return jsonify({'ok': True})
