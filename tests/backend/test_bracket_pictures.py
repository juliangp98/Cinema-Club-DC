"""A tournament's bracket as a picture for Discord (bracket_pictures.py): every match that's really played, once; byes
nowhere; names as each view may have them; and a link nobody can make up."""
import io
from types import SimpleNamespace as N

import pytest
from PIL import Image

from helpers import client
from test_tournaments import big, everyone_in, get, new, run  # noqa: F401 (big: a fixture)


def drawn(tid, view='a'):
    import bracket_pictures
    from app import app, db, Tournament
    with app.app_context():
        t = db.session.get(Tournament, tid)
        return bracket_pictures.of(t, view), bracket_pictures.link(t, view)


def names(d):
    return {m[s]['name'] for h in d['halves'] for m in [*h['matches'], d['final']] for s in 'ab' if m[s]}


@pytest.mark.parametrize('n', range(3, 17))
def test_every_real_match_is_there_once(n):
    """With `n` players everyone but the champion loses twice, or once if they lost the final: 2n - 2 matches."""
    import bracket_pictures
    import tournaments
    t = N(matches=[N(**m) for m in tournaments.double_bracket(n)], players=[N(seed=i, user_id=i) for i in range(1, n + 1)])
    source, keys, spots = bracket_pictures._source(t), ['GF'], set()
    for half in ('winners', 'losers'):
        placed, rows = bracket_pictures._tree(t, half, source)
        at = {m.key: (c, row) for m, c, row, _ in placed}
        keys += at
        for c, row in at.values():                              # nothing on top of anything else, or off the end
            assert 0 <= row <= rows - 1 and all(abs(row - r) >= 1 for x, r in at.values() if x == c and r != row)
        spots |= {(half, *spot) for spot in at.values()}
        for m, c, _, before in placed:
            assert all(at[key][0] < c for key, _ in before)     # what comes before it is on its left
    assert len(keys) == len(set(keys)) == 2 * n - 2 and len(spots) == 2 * n - 3


def test_three_play_it_out(big):  # noqa: F811
    tid = new(big).json['id']
    assert drawn(tid) == (None, None)                           # nothing to draw before it starts
    everyone_in(big, tid, ['Bo', 'Cy'])
    d, first = drawn(tid)
    up, down = d['halves']
    assert [len(up['matches']), len(down['matches'])] == [2, 1] and (up['columns'], down['columns']) == (2, 1)
    assert [m['on'] for m in up['matches']].count(True) == 1 and not d['final']['a'] and not d['champion']
    assert all(m[s]['score'] == '' for h in d['halves'] for m in h['matches'] for s in 'ab' if m[s])       # sealed till it's decided

    run(big, tid, ['Bo', 'Ana', 'Cy'])
    d, last = drawn(tid)
    assert d['champion'] == 'Bo' and d['final']['done'] and last != first
    assert [d['final'][s]['won'] for s in 'ab' if d['final'][s]['name'] == 'Bo'] == [True]
    assert names(d) == {'Ana', 'Bo', 'Cy'}


def test_a_round_robin_is_a_table(big):  # noqa: F811
    tid = new(big, format='round_robin', players=('Bo', 'Cy', 'Fay')).json['id']
    everyone_in(big, tid, ['Bo', 'Cy', 'Fay'])
    assert all(cell is None for p in drawn(tid)[0]['people'] for cell in p['against'])
    run(big, tid, ['Fay', 'Bo', 'Ana', 'Cy'])
    d, link = drawn(tid)
    assert d['champion'] == 'Fay' and [p['name'] for p in d['people']] == ['Fay', 'Bo', 'Ana', 'Cy']
    fay, bo = d['people'][:2]
    assert fay['against'][0] is None and fay['against'][1]['won'] and not bo['against'][0]['won']
    assert fay['against'][1]['said'].split(' to ') == bo['against'][0]['said'].split(' to ')[::-1]        # each from their own side
    assert client().get(link).status_code == 200


def test_who_can_be_named(big):  # noqa: F811
    """You see everyone's name. In the channel only Bo (in the server, and hasn't said Never) and whoever posted it can have
    one; and if somebody else posts it, whoever started it is named by their own setting too."""
    import app as A
    from app import app, db, User, set_share_pref
    from helpers import all_linked_present
    with app.app_context():
        for n, did in (('Ana', '9910'), ('Cy', '9912')):
            db.session.get(User, big[n]).discord_user_id = did
            set_share_pref(db.session.get(User, big[n]), 'challenge', 'never')
        db.session.commit()
    A.HOME_GROUP_ID = big['G']
    all_linked_present()
    tid = new(big).json['id']
    everyone_in(big, tid, ['Bo', 'Cy'])
    run(big, tid, ['Ana', 'Bo', 'Cy'])
    assert names(drawn(tid)[0]) == {'Ana', 'Bo', 'Cy'}
    assert names(drawn(tid, 'p')[0]) == {'Ana', 'Bo', 'A member'}
    theirs = drawn(tid, 's')[0]
    assert names(theirs) == {'Bo', 'A member'} and theirs['champion'] == 'A member'
    assert not any(x in str(theirs) for x in ('Ana', 'Cy', "'AN'", "'CY'"))                              # nor by their initials
    assert len({drawn(tid, v)[1] for v in 'aps'}) == 3


def test_its_link(big):  # noqa: F811
    tid = new(big).json['id']
    everyone_in(big, tid, ['Bo', 'Cy'])
    link, stale = drawn(tid)[1], drawn(tid, 's')[1]
    got = client().get(link)                                    # Discord isn't signed in
    assert got.status_code == 200 and got.mimetype == 'image/png' and Image.open(io.BytesIO(got.data)).width > 600
    assert 'immutable' in got.headers['Cache-Control']
    head, view, tail = link.partition(f'/{tid}a-')
    for bad in (f'{head}/{tid}p-{tail}', f'{head}/{tid + 1}a-{tail}', link[:-5] + ('0' if link[-5] != '0' else '1') + '.png', f'{head}/x.png'):
        assert client().get(bad).status_code == 404, bad
    run(big, tid, ['Bo', 'Ana', 'Cy'])
    assert client().get(link).status_code == 200                # what a message is still showing
    assert client().get(stale).status_code == 404               # never drawn, and it's not how things stand now


def test_called_off_has_none(big):  # noqa: F811
    from test_tournaments import act
    tid = new(big).json['id']
    act(big, 'Ana', tid, 'cancel')
    assert get(big, 'Ana', tid)['status'] == 'cancelled' and drawn(tid) == (None, None)
