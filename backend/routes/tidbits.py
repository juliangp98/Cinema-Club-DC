"""What someone's films add up to: a line each (tidbits.py), and their month or year on a card (person_recaps.py)."""
from flask import send_file

import film_ranks
import person_cards
import person_recaps
import recaps
import second_looks
import star_gaps
import tidbits
from app import _active_membership, _profile_target, app, can_share, current_user, db, Group, jsonify, Movie, only_looks_on, post_dict, request, require_auth, require_group_member, stat_posts
from sharing import recap_posts


def shareable(stats, group, me):
    """These, each with what the club's channel would be told (`share`: person_cards.with_share), and its post there if it's up (`post`)."""
    if only_looks_on(me, group.id):                          # (read-only: from here it would only be refused)
        return [{**t, 'share': None, 'post': None} for t in stats]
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


@app.route('/api/users/<int:user_id>/stars')
@require_auth
def user_stars(user_id):
    """How someone's stars sit next to the rest of a club's you're both in (?group_id=), and audiences' (star_gaps.panel): yours from everything you've
    rated, someone else's from the stars their club can see, unless they've turned their stats off. ?films=1: film by film, too."""
    me, target, _, err = _profile_target(user_id)
    if err:
        return err
    group_id = request.args.get('group_id', type=int)
    if not group_id or not _active_membership(me, group_id) or not _active_membership(target, group_id):
        return jsonify({'own': me.id == target.id, 'sides': [], 'films': []})
    return jsonify(star_gaps.panel(db.session.get(Group, group_id), target, me, films=bool(request.args.get('films'))))


@app.route('/api/groups/<int:group_id>/ranking')
@require_auth
def group_ranking(group_id):
    """Every film the club has rated, best first, with your own stars (film_ranks.board), and `top`: the first few in a line, to share."""
    if err := require_group_member(group_id):
        return err
    group, me = db.session.get(Group, group_id), current_user()
    top = film_ranks.stat(tidbits.facts(group), 'top_films', 'all')
    return jsonify({**film_ranks.board(group, me), 'top': shareable([top], group, me)[0] if top else None})


@app.route('/api/films/<int:movie_id>/stars')
@require_auth
def film_stars(movie_id):
    """A film's stars in a club (?group_id=): its place in the club's ranking (`rank`, None: nobody has rated it) with `stat`, that in a line to share;
    and `next_to`, how your own sit next to the rest of the club's and audiences' (star_gaps.next_to)."""
    group_id = request.args.get('group_id', type=int) or 0
    if err := require_group_member(group_id):
        return err
    group, me, movie = db.session.get(Group, group_id), current_user(), db.session.get(Movie, movie_id)
    if not movie:
        return jsonify({'error': 'Film not found'}), 404
    p, total = film_ranks.of_film(group, movie)
    stat = p and film_ranks.stat(tidbits.facts(group), 'film_rank', film_ranks.ref(p.film, p.view))
    return jsonify({'rank': p and {'place': p.place, 'total': total, 'average': round(p.average, 1), 'of': p.of}, 'stat': shareable([stat], group, me)[0] if stat else None,
                    'next_to': star_gaps.next_to(group, me.id, movie, second_looks.yours(group, me.id, movie))})


def _whose_recap(user_id):
    """(the club, whose, whether it's their own, which month or year) a request for a card is about, and the error. Nobody else's says why there isn't one."""
    me, target, _, err = _profile_target(user_id)
    group = None if err else db.session.get(Group, request.args.get('group_id', type=int) or 0)
    if not err and not (group and person_recaps.may_look(group, target, me)):
        err = jsonify({'error': "There's nothing here."}), 404
    if err:
        return None, None, False, None, err
    return group, target, target.id == me.id, recaps.asked(group, request.args.get('period')), None


@app.route('/api/users/<int:user_id>/recap')
@require_auth
def user_recap(user_id):
    """Somebody's month (?period=2026-12) or year (?period=2026) in a club (?group_id=), in words; none given: this month so far. Your own has everything,
    with `only_you` (what nobody else sees of it) and `share`: what would go in the club's channel, with `post`, the last one of it that's there, and
    `again`, whether there's something else on it since. Somebody else's is what the club can see, if they show what their films add up to."""
    group, user, own, period, err = _whose_recap(user_id)
    if err:
        return err
    if not own:
        card = person_recaps.of(group, user, period)
        return jsonify({**person_recaps.words(card), 'years': card['years'], 'own': False})
    card, clubs, only_you = person_recaps.as_they_see(group, user, period)
    share = None
    if clubs['films'] and can_share(user, group.id) and not only_looks_on(user, group.id):
        up = recap_posts(user.id, group.id, period)
        share = {**person_recaps.words(clubs), 'post': post_dict(up[-1]) if up else None, 'again': bool(up) and up[-1].note != person_recaps.as_it_stands(clubs)}
    return jsonify({**person_recaps.words(card), 'years': card['years'], 'own': True, 'only_you': only_you, 'share': share})


@app.route('/api/users/<int:user_id>/recap.png')
@require_auth
def user_recap_card(user_id):
    """The same as a picture, made for whoever's asking: the address is the same for everybody, so nothing keeps it without asking again. `goes=1`: your own
    as it would go in the channel."""
    group, user, own, period, err = _whose_recap(user_id)
    if err:
        return err
    path = person_recaps.picture(person_recaps.of(group, user, period, mine=own and not request.args.get('goes')))
    if not path:
        return jsonify({'error': "There's nothing on it."}), 404
    resp = send_file(path, mimetype='image/png', download_name=f'{period}.png')
    resp.headers['Cache-Control'] = 'private, no-cache'
    return resp
