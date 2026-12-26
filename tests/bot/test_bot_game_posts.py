"""Game posts in #movies from the bot (R14): it posts what the club approved
(once), and an admin who takes DMs reviews Ask-first posts with buttons."""
import asyncio
import types
from datetime import datetime

import pytest

from helpers import all_linked_present, client, items_of, patch_bot_api, setup_db, patch_bot

NOON = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)


@pytest.fixture
def bot(monkeypatch):
    """Adm (9801, admin, takes DMs) and Ana (9802) in the Discord club; quotes to ask about."""
    import game_posts
    import notify
    from app import app, db, GroupMembership, Quote, User
    monkeypatch.setattr(game_posts, '_local_now', lambda *_: NOON)
    setup_db()
    with app.app_context():
        adm = User(name='Adm', email='adm@b.test', discord_user_id='9801', is_active=True)
        ana = User(name='Ana', discord_user_id='9802', is_active=True)
        db.session.add_all([adm, ana])
        db.session.flush()
        db.session.add(GroupMembership(user_id=adm.id, group_id=1, status='active', role='admin'))
        db.session.add(GroupMembership(user_id=ana.id, group_id=1, status='active'))
        for text, movie in (('Rosebud.', 'Citizen Kane'), ('Stella!', 'A Streetcar Named Desire'),
                            ('I’ll be back.', 'The Terminator'), ('You talking to me?', 'Taxi Driver'),
                            ('Fasten your seatbelts.', 'All About Eve')):
            db.session.add(Quote(text=text, movie=movie))
        notify.set_prefs(adm, {'channels': {'discord': True}})
        db.session.commit()
        b = patch_bot_api()
        b.test_admin = adm.id
    all_linked_present()
    b.sent = []

    class Channel:
        id = 77

        async def send(self, content=None, embed=None, view=None, **k):
            b.sent.append((embed, view, k))
            return types.SimpleNamespace(id=4242 + len(b.sent))
    patch_bot(movies_channel=lambda: Channel())
    return b


def switch(bot, **on):
    from app import app, db, Group
    with app.app_context():
        slug = db.session.get(Group, 1).slug
    assert client(bot.test_admin).put(f'/api/groups/{slug}', json=on).status_code == 200


def run(coro):
    return asyncio.run(coro)


def test_an_approved_question_goes_up_once_without_pinging(bot):
    import icon_set
    icon_set._have.update(trivia='<:cc_trivia_0000:1>')
    switch(bot, trivia_enabled=True, trivia_post='never')
    run(bot.games_loop.coro())
    assert bot.sent == []                                                     # on, but the club said not to post it
    switch(bot, trivia_post='always')
    from app import BotSetting, app, db
    with app.app_context():
        db.session.query(BotSetting).filter_by(key='games_tick_at').delete()
        db.session.commit()
    run(bot.games_loop.coro())
    run(bot.games_loop.coro())
    [(embed, view, kw)] = bot.sent
    assert embed.title.startswith('Question of the day: ') and 2 <= len(items_of(view)) <= 4
    assert embed.description.startswith('<:cc_trivia_0000:1> ')                  # so you can tell which game it is, in the channel
    assert kw['allowed_mentions'].everyone is False and kw['allowed_mentions'].roles is False


def test_an_admin_reviews_by_dm(bot, monkeypatch):
    switch(bot, trivia_enabled=True, trivia_post='ask')
    run(bot.games_loop.coro())
    assert bot.sent == []                                                     # waiting for an OK
    dms = []

    class DMUser:
        async def send(self, content=None, embed=None, view=None, **k):
            dms.append((content, embed, view))

    async def fetch_user(uid):
        return DMUser()
    bot.client.fetch_user = fetch_user

    class Day(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz).replace(hour=12)
    patch_bot(datetime=Day)
    run(bot.notify_loop.coro())
    review = next(d for d in dms if d[2] is not None)
    assert review[0].startswith('Waiting for your OK') and 'The answer:' in review[0]
    assert "where it has a button for each answer. The answer:" in review[0]        # (the puzzles are off in this club)
    labels = [i.label for i in items_of(review[2])]
    assert labels == ['Post it', 'Try another', 'Skip', 'Stop these DMs', 'My alerts']
    edits, order = [], []

    class Response:                                                   # answered first (a defer), then edited
        async def defer(self, **k):
            order.append('defer')

        def is_done(self):
            return 'defer' in order

    class Followup:
        async def send(self, content=None, **k):                      # a failure would land here
            edits.append((f'FAILED: {content}', None, None))

    async def edit_original_response(content=None, embed=None, view=None, **k):
        edits.append((content, embed, view))
    real_post = bot.api.post

    async def post(path, *a, **k):
        order.append('backend')
        return await real_post(path, *a, **k)
    monkeypatch.setattr(bot.api, 'post', post)
    it = types.SimpleNamespace(user=types.SimpleNamespace(id=9801, name='adm', display_name='Adm', display_avatar=None),
                               guild_id=None, channel_id=1, response=Response(), followup=Followup(),
                               edit_original_response=edit_original_response)
    button = lambda view, label: next(c for c in view.children if getattr(c, 'item', c).label == label)
    another = button(review[2], 'Try another')
    run(another.callback(it))
    assert order == ['defer', 'backend']                                      # Discord hears back within its 3 s
    assert edits[-1][1].description != review[1].description                 # a different question
    post = button(edits[-1][2], 'Post it')
    run(post.callback(it))
    assert edits[-1][0].startswith('Approved')
    run(bot.games_loop.coro())
    assert len(bot.sent) == 1 and bot.sent[0][0].description == edits[-2][1].description


def test_skipped_in_the_dm_then_posted_after_all(bot):
    """R15: once skipped, the DM keeps "Post it after all" while it can still go up."""
    switch(bot, trivia_enabled=True, trivia_post='ask')
    run(bot.games_loop.coro())
    from app import app, GamePost
    with app.app_context():
        pid = GamePost.query.filter_by(status='waiting').first().id
    edits = []

    class Response:
        async def defer(self, **k):
            pass

        def is_done(self):
            return True

    async def edit_original_response(content=None, embed=None, view=None, **k):
        edits.append((content, view))
    it = types.SimpleNamespace(user=types.SimpleNamespace(id=9801, name='adm', display_name='Adm', display_avatar=None),
                               guild_id=None, channel_id=1, response=Response(), edit_original_response=edit_original_response)
    run(bot.GameReviewButton('skip', pid).callback(it))
    note, view = edits[-1]
    assert note.startswith('Skipped') and 'until 2 AM' in note
    after, *_ = view.children                                   # (and Stop these DMs, My alerts)
    assert getattr(after, 'item', after).label == 'Post it after all'
    run(after.callback(it))
    assert edits[-1][0].startswith('Approved')
    run(bot.games_loop.coro())
    assert len(bot.sent) == 1                                                 # it went up


def test_a_post_the_site_couldnt_mark_isnt_posted_again(bot, site_down):
    switch(bot, trivia_enabled=True, trivia_post='always')
    down = site_down(bot, '/games/posted')
    for _ in range(3):
        run(bot.games_loop.coro())
    down.clear()
    run(bot.games_loop.coro())
    assert len(bot.sent) == 1
    from app import app, GamePost
    with app.app_context():
        post = GamePost.query.filter_by(kind='trivia').one()
        assert (post.message_id, post.channel_id) == ('4243', '77')                    # that message, marked, and where it is


def test_the_preview_says_which_buttons_the_channel_gets():
    """An organizer's has Post it and the rest where those go. What it says is what's really under the post."""
    import embeds
    from features.games import game_post_message
    q = {'id': 1, 'prompt': 'Which?', 'options': ['One', 'Two'], 'kernels': 1, 'difficulty': 'easy', 'kind': 'year', 'what': 'Year', 'shape': None}
    puzzle = {'label': 'Deep cuts', 'blurb': 'Five times, name a film that fits.'}

    async def made(post):
        return [getattr(i, 'item', i).label for i in items_of(game_post_message(post)[1])]
    under = lambda post: run(made(post))
    note = lambda post: embeds.review_note({'status': 'waiting', **post})
    both, alone = {'kind': 'trivia', 'question': q, 'puzzle': puzzle}, {'kind': 'trivia', 'question': q}
    assert "Play today's puzzle" in under(both) and "a button for each answer, and Play today's puzzle." in note(both)
    assert "Play today's puzzle" not in under(alone) and 'a button for each answer.' in note(alone)
    card = {'kind': 'bingo_card', 'month_label': 'January', 'squares': [], 'rules': {'line': 5, 'full': 15}}
    assert under(card) == ['My card'] and 'where it has a My card button.' in note(card)
