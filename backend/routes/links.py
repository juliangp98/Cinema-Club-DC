"""Coming in by a link to one poll, challenge or tournament (links.py), and into a club by being in its Discord server
(joining.come_in)."""
import joining
import links
import lobbies
from app import (Group, GroupMembership, _as_int, app, current_user, db, jsonify, request, require_auth, too_many)
from refused import Refused
from routes.auth import new_guest
from routes.visitors import _place

LOOKS_AN_HOUR = 300                     # from one address: a k can't be guessed, and nobody gets to try for long


def _who(user):
    """What the page that lets somebody in needs to know of them."""
    return {'signed_in': bool(user), 'guest': bool(user and user.is_guest), 'name': user.own_name if user and links.named(user) else None}


def _servers(user):
    """The clubs whose Discord server they're in and that would have them, though they aren't in the club: Come in does it."""
    out = []
    for g in joining.servers_of(user):
        m = GroupMembership.query.filter_by(user_id=user.id, group_id=g.id).first()
        if m and m.status == 'invited' or not (m and (m.status == 'active' or m.is_out)) and not joining.taken_out(g.id, user.discord_user_id):
            out.append({'id': g.id, 'name': g.name})
    return out


@app.route('/api/way-in')
def way_in():
    """?kind=&id=&k=: how whoever's asking can get to a poll, challenge or tournament they can't open. `it`: what the link is
    to ({title, what, by, club or lobby}), None without a link that works: then nothing's said about it, or even whether there is one.
    `servers`: clubs whose Discord server they're in; `asked`: ones they've asked to join."""
    if too_many('way in', _place(), LOOKS_AN_HOUR):
        raise Refused('Too many tries from here. Try again later.', 429)
    user = current_user()
    x = links.find(request.args.get('kind'), request.args.get('id', type=int), request.args.get('k'))
    return jsonify({**_who(user), 'it': _about(x) if x else None, 'servers': _servers(user),
                    'asked': [a['name'] for a in joining.asked_by(user) if a['status'] == 'asked'] if user else []})


def _about(x):
    group, kind = db.session.get(Group, x.group_id), links.kind_of(x)
    return {'kind': kind, 'title': links.title(x), 'lobby': bool(group.lobby), 'club': None if group.lobby else group.name,
            'by': x.creator.own_name if group.lobby and x.creator else None, 'stake': getattr(x, 'stake', 0)}


@app.route('/api/og/sent/<page>/<int:ref_id>')
def og_sent(page, ref_id):
    """The preview of a link, wherever it's pasted: what it is and whose. Without a k that works, it's the site's own."""
    from routes.schedule import _og_page, og_site
    kind = next((k for k, where in links.KINDS.items() if where == page), None)
    x = links.find(kind, ref_id, request.args.get('k'))
    if not x:
        return og_site()
    it = _about(x)
    whose = f"Started by {it['by']}. " if it['by'] else f"From {it['club']}. " if it['club'] else ''
    answer = _og_page(it['title'], whose + {'poll': 'Vote', 'challenge': 'Play', 'tournament': 'Join in'}[kind] + ' with just a name, no account needed.', None, links.path(x))
    answer.headers['Cache-Control'] = 'no-store'
    return answer


@app.route('/api/way-in', methods=['POST'])
def come_by_link():
    """{kind, id, k, name}: take part, by a link. Somebody with no account gets a guest profile in this browser, under that name."""
    data = request.get_json(silent=True)
    data = data if isinstance(data, dict) else {}
    x = links.find(data.get('kind'), _as_int(data.get('id')), data.get('k'))
    if not x:
        raise Refused("That link doesn't work anymore. Ask whoever sent it for a new one.", 404, 'link')
    if too_many('come by link', _place(), LOOKS_AN_HOUR):
        raise Refused('Too many tries from here. Try again later.', 429)
    user, name = current_user(), None
    if not user or (user.is_guest and (data.get('name') or not links.named(user))):
        name = links.good_name(data.get('name'))
        links.free(name, x, user)
    if not user:
        user = new_guest(name, by_link=True)
        x = links.find(data.get('kind'), _as_int(data.get('id')), data.get('k'))     # (the session started over)
    elif name:
        user.name = links.a_guests(user, name)
    if user.is_guest and not name:
        links.free(user.own_name, x, user)
    links.let_in(user, x)
    db.session.commit()
    return jsonify({'user': user.own_dict()})


@app.route('/api/me/come-in', methods=['POST'])
@require_auth
def come_in():
    """Into the clubs whose Discord server they're in."""
    return jsonify({'clubs': [{'id': g.id, 'name': g.name} for g in joining.come_in(current_user())]})
