"""Links to the site's games in the bot's messages: in a menu only you see, one signs you in on the way (site_links.py); on
what's posted for everyone it's the plain page, which anybody can play on."""
import pytest

from discord_phone import Phone
from helpers import all_linked_present, client


@pytest.fixture
def ana(bot):
    from app import app, db, Group, GroupMembership, Poll, User
    from features import posting
    with app.app_context():
        u, adm = User(name='Ana', email='ana@links.test', discord_user_id='77001', is_active=True), User(name='Adm', email='adm@links.test', is_active=True)
        db.session.add_all([u, adm])
        db.session.flush()
        db.session.add_all([GroupMembership(user_id=u.id, group_id=1, status='active', role='member'), GroupMembership(user_id=adm.id, group_id=1, status='active', role='admin')])
        db.session.add(Poll(group_id=1, created_by=adm.id, title='Best villain', status='open'))
        db.session.commit()
        slug, aid, uid = db.session.get(Group, 1).slug, adm.id, u.id
    assert client(aid).put(f'/api/groups/{slug}', json={'quizzes': {'higher_lower': True}}).status_code == 200
    all_linked_present()
    posting._up.clear()                                        # (nothing's up from another test)
    phone = Phone('ana', 77001)
    phone.account = uid
    return phone


def links(message):
    return [getattr(i, 'item', i).url for i in message.items if getattr(getattr(i, 'item', i), 'url', None)]


def test_only_you_see_it_so_it_signs_you_in(ana):
    [url] = [u for u in links(ana.open('play').menu) if '/play' in u]
    front, token = url.split('#')
    assert front.endswith('/auth/discord?next=/play')
    c = client()
    assert c.post('/api/auth/from-discord', json={'token': token, 'go': True}).json['name'] == 'Ana'
    assert c.get('/api/auth/me').json['user']['id'] == ana.account
    again = [u for u in links(ana.open('play').menu) if '/play' in u][0].split('#')[1]
    assert c.post('/api/auth/from-discord', json={'token': token}).status_code == 400 and again != token                                                                      # each screen has a new one


def test_whats_posted_has_the_plain_page(ana):
    mine = links(ana.open('polls', show='me').menu)
    [post] = ana.press('Post it here').channel.up
    said = [*links(post), post.said['embed'].url, post.text]
    assert any('/auth/discord' in u for u in mine) and not any('/auth/discord' in (s or '') for s in said)
