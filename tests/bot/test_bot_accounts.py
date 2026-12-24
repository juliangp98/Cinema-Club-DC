"""Discord members need no site account: Going, + Watchlist and /profile make
one on first use (in the club's server), and its name follows Discord."""
import asyncio
import types
from datetime import datetime, timedelta

import pytest
from discord import app_commands

from discord_phone import Phone, Room
from helpers import H, client, patch_bot_api, setup_db, patch_bot

HOME = 1000
Choice = app_commands.Choice


class Channel:
    id = 42
    guild = types.SimpleNamespace(id=HOME)

    def __init__(self):
        self.sent = []

    async def send(self, content=None, embed=None, **kw):
        self.sent.append((content, embed))


def user(uid, name, nick=None):
    return types.SimpleNamespace(id=uid, name=name, display_name=nick or name, mention=f'<@{uid}>',
                                 display_avatar=types.SimpleNamespace(url=f'https://cdn.discordapp.com/{uid}.png'))


class Interaction:
    """Records (kind, ephemeral, content, embed, view-or-modal)."""
    def __init__(self, u, guild_id=HOME, **ns):
        self.log, self.user, self.guild_id = [], u, guild_id
        self.channel, self.channel_id = Channel(), 42
        self.namespace = types.SimpleNamespace(**ns)
        outer = self

        class R:
            async def defer(self, ephemeral=False, **k):
                outer.log.append(('defer', ephemeral, None, None, None))

            async def send_message(self, content=None, ephemeral=False, embed=None, **k):
                outer.log.append(('reply', ephemeral, content, embed, None))

            async def edit_message(self, embed=None, view=None, **k):
                outer.log.append(('edit', None, None, embed, view))

            async def send_modal(self, modal):
                outer.log.append(('modal', None, None, None, modal))

            def is_done(self):
                return any(e[0] in ('defer', 'reply', 'edit', 'modal') for e in outer.log)

        class F:
            async def send(self, content=None, ephemeral=False, embed=None, view=None, **k):
                outer.log.append(('followup', ephemeral, content, embed, view))
        self.response, self.followup = R(), F()

    async def edit_original_response(self, embed=None, view=None, **k):     # the edit after a defer
        self.log.append(('edit', None, None, embed, view))

    def last(self):
        return self.log[-1]


ZOE = user(9101, 'zoe_k', 'Zoe')


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def bot():
    """The bot against the backend; a screening to RSVP to."""
    from app import app, db, Movie, Showtime, Theatre
    setup_db()
    b = patch_bot_api()
    patch_bot(movies_channel=lambda: Channel())
    with app.app_context():
        s = Showtime(movie_id=Movie.query.first().id, theatre_id=Theatre.query.filter_by(slug='afi').first().id, start_time=datetime.now() + timedelta(days=2))
        db.session.add(s)
        db.session.commit()
        b.test_showtime = str(s.id)
    client().post('/api/internal/discord/members', headers=H, json={'full': True, 'ids': [str(ZOE.id)], 'guild_id': str(HOME), 'home': True})
    from features import posting
    run(posting.load_kinds())
    return b


def film_id(bot):
    from app import app, db, Showtime
    with app.app_context():
        return db.session.get(Showtime, int(bot.test_showtime)).movie_id


@pytest.fixture
def zoe(bot):
    """Zoe said Going and added a film to her watchlist (so she has an account)."""
    going(bot)
    run(bot.change_watchlist(Interaction(ZOE), film_id(bot), 'add'))
    return bot


def going(bot, says='Going', **phone):
    """Zoe opens the screening and presses it."""
    who = Phone('zoe', uid=ZOE.id, guild_id=HOME, channel=Room(guild_id=HOME))
    for k, v in phone.items():
        setattr(who, k, v)
    return who.open('show', s=bot.test_showtime).press(says)


def test_from_a_dm_without_an_account(bot):
    who = Phone('stranger', uid=9999, guild_id=None).open('show', s=bot.test_showtime).press('Going')
    assert bot.NO_ACCOUNT_MSG in who.text


def test_going_in_the_server_needs_no_account(bot):
    who = going(bot)
    assert who.channel.up == []                                                       # hers alone, until she posts it
    [line] = who.press('Post it here').channel.up
    assert '<@9101> is going to' in line.text or 'Zoe' in line.text                   # public, no linking needed
    assert any('log whether you made it' in p.text for p in who.also)                 # first Going: asked privately


def test_plans_nobody_should_see_are_answered_privately(zoe):
    """My RSVPs: Never. Nothing about it is posted, not even "can't make"."""
    from app import app, db, User, set_share_pref
    with app.app_context():
        set_share_pref(User.query.filter_by(discord_user_id=str(ZOE.id)).one(), 'rsvp', 'never')
        db.session.commit()
    for press, says in (('Going', "You're going."), ('Maybe', 'You might go.'), ("Can't go", "You can't make it.")):
        who = going(zoe, press)
        assert who.channel.up == [] and says in who.text


def test_the_watchlist_needs_no_account_either(bot):
    it = Interaction(ZOE)
    run(bot.change_watchlist(it, film_id(bot), 'add'))
    assert any('is on your watchlist' in (x[2] or '') for x in it.log) and all(x[1] is not False for x in it.log)     # nobody else sees it
    assert it.last()[1] is True and 'books (or announces)' in it.last()[2]     # first add: asked privately
    it = Interaction(ZOE)
    run(bot.send_watchlist(it))
    assert 'Zoe' in (it.last()[3].title or '')                                # under her Discord name


def test_own_profile_card(zoe):
    it = Interaction(ZOE)
    run(zoe.profile.callback(it))
    _, ephemeral, _, emb, view = it.last()
    assert ephemeral and emb.title == '🎬 Zoe' and isinstance(view, zoe.ProfileView)
    assert any(f.name == 'Watchlist' and f.value == '1 films' for f in emb.fields)
    assert 'sign in' in (emb.footer.text or '').lower()                       # Discord-only: the site is optional
    assert len(view.genres.options) == 22 and view.genres.max_values == 22


def test_choosing_genres(zoe):
    it = Interaction(ZOE)
    run(zoe.profile.callback(it))
    view = it.last()[4]
    view.genres._values = ['horror', 'science fiction']
    view.genres._selected_values = ['horror', 'science fiction']
    comp = Interaction(ZOE)
    run(view.on_genres(comp))
    kind, _, _, emb, view2 = comp.last()
    assert kind == 'edit' and 'Horror, Sci-fi' in emb.fields[0].value
    assert {o.value for o in view2.genres.options if o.default} == {'horror', 'science fiction'}


def test_editing_your_bio(zoe):
    it = Interaction(ZOE)
    run(zoe.profile.callback(it))
    btn = Interaction(ZOE)
    run(it.last()[4].edit_text.callback(btn))
    modal = btn.last()[4]
    assert btn.last()[0] == 'modal' and isinstance(modal, zoe.ProfileModal)
    modal.bio._value = 'midnight movie goblin'
    sub = Interaction(ZOE)
    run(modal.on_submit(sub))
    emb = sub.last()[3]
    assert emb.description == 'midnight movie goblin'


def test_other_peoples_profiles(zoe):
    it = Interaction(user(1, 'admin'))
    run(zoe.profile.callback(it, member=ZOE))
    _, ephemeral, _, emb, view = it.last()
    assert emb.title == '🎬 Zoe' and ephemeral and emb.url.endswith('/people/' + str(emb.url.rsplit('/', 1)[1]))
    labels = [getattr(getattr(i, 'item', i), 'label', None) for i in view.children]   # no editing someone else's:
    assert labels == ['🎞️ Stubs', '📋 Watchlist', '🤝 Compare', '🍿 Give kernels', 'Profile on the site']
    it = Interaction(ZOE)
    run(zoe.profile.callback(it, member=user(7777, 'nobody', 'Nobody')))
    assert it.last()[2] == "Nobody hasn't used Cinema Club yet."


def test_the_name_follows_the_server_nickname(zoe):
    it = Interaction(user(9101, 'zoe_k', 'Zoe K.'))
    run(zoe.profile.callback(it))
    assert it.last()[3].title == '🎬 Zoe K.'
