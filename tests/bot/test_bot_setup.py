"""/setup: connecting a server to its club with a code, where the bot posts and what it can't do
there, moving it (it asks first), Club settings from here, and the AI models in the home server."""
from types import SimpleNamespace as NS

import discord
import pytest

from discord_phone import Phone, Room
from helpers import H, client
from test_bot_servers import HOME, OTHER, two   # noqa: F401  (the two-club setup)


class Place(Room):
    """A channel the bot can do everything in, but for `cant`."""
    def __init__(self, cid, guild_id=OTHER, name='general', cant=()):
        super().__init__(cid, guild_id)
        self.name, self.cant = name, cant
        self.guild.name, self.guild.member_count = 'Film Friends', 3

    def permissions_for(self, me):
        can = discord.Permissions.all()
        can.update(**{p: False for p in self.cant})
        return can


@pytest.fixture
def places(two):   # noqa: F811
    """What the bot can see: Film Friends' #films (where it posts), and any channel a test adds."""
    films = Place(7001, name='films')
    seen = {901: two.home_ch, 7001: films}
    two.bot.client.get_channel = seen.get
    return NS(two=two, bot=two.bot, films=films, seen=seen)


def fay(channel, **k):
    """Runs Film Friends' server."""
    return Phone('Fay', uid=803, guild_id=channel.guild.id, channel=channel, **{'manages': True, **k})


def server(guild_id=OTHER):
    from app import app, db, DiscordServer
    with app.app_context():
        s = db.session.get(DiscordServer, str(guild_id))
        return NS(channel_id=s.channel_id, group_id=s.group_id, missing=s.missing_perms, name=s.channel_name)


def third_club(w):
    """A code for a club that isn't connected yet."""
    from app import app, db, Group, GroupMembership
    with app.app_context():
        g3 = Group(name='Third Club', slug='third-club', is_public=False)
        db.session.add(g3)
        db.session.flush()
        db.session.add(GroupMembership(user_id=w.two.fay, group_id=g3.id, status='active', role='admin'))
        db.session.commit()
    return client(w.two.fay).post('/api/groups/third-club/discord/code').json['code']


# ─── Connecting ───────────────────────────────────────────────────────────────

def test_the_code_as_the_site_prints_it(places):
    from features import shared
    here = Place(5001, 555)
    places.seen[5001] = here
    p = fay(here).type(places.bot.setup_cmd, code=third_club(places))
    assert p.embed.title == 'Connected to Third Club' and p.words == 'Connected.' and p.menu.private and here.up == []
    assert f'I post in {here.mention}.' in p.text and 'Nobody needs a site account' in p.text
    assert shared.club_for_guild(555) is not None and server(555).channel_id == '5001'              # the map knows it right away
    p.press('Club settings')
    assert p.embed.title == 'Club settings' and 'What the bot posts' in p.labels                     # and the rest of the menu works
    assert 'Nobody needs a site account' not in fay(here).type(places.bot.setup_cmd).text            # said once


def test_a_code_entered_in_the_menu(places):
    here = Place(5001, 555)
    places.seen[5001] = here
    code = third_club(places)
    p = fay(here).type(places.bot.setup_cmd)
    assert p.embed.title == 'Not connected yet' and p.labels[0] == 'Enter a code'
    p.press('Enter a code').fill(code='WRONGCODE')
    assert "That code doesn't work" in p.words and p.embed.title == 'Not connected yet'
    p.press('Enter a code').fill(code=code)
    assert p.embed.title == 'Connected to Third Club' and p.words == 'Connected.'


def test_only_whoever_manages_the_server_connects_or_moves_it(places):
    """Discord hides /setup from the rest, but a server can give it to a role; the backend says no all the same."""
    here = Place(5001, 555)
    p = fay(here, manages=False).type(places.bot.setup_cmd)
    assert 'Enter a code' not in p.labels
    p = fay(here, manages=False).type(places.bot.setup_cmd, code=third_club(places))
    assert p.words == 'Only someone who can manage this server can connect it.' and p.embed.title == 'Not connected yet'
    general = Place(7002)
    p = fay(general, manages=False).type(places.bot.setup_cmd)
    assert not [x for x in p.labels if x.startswith('Move me')]
    p.open('move-here').press('Move here')
    assert p.words.startswith('Only someone who can manage this server can change its channel.') and server().channel_id == '7001'


# ─── Where it posts ───────────────────────────────────────────────────────────

def test_it_asks_before_it_moves(places):
    from features import shared
    general = Place(7002)
    places.seen[7002] = general
    p = fay(general).type(places.bot.setup_cmd)
    assert p.embed.title == 'Connected to Film Friends' and f'I post in {places.films.mention}.' in p.text
    assert p.labels[:2] == ['Move me to #general', 'Club settings'] and 'AI models' not in p.labels
    p.press('Move me to #general')
    assert p.words == f'I post in {places.films.mention} now. Post in {general.mention} instead?' and server().channel_id == '7001'
    p.press('Back')
    assert p.at == 'setup' and server().channel_id == '7001'
    p.press('Move me to #general').press('Move here')
    assert server().channel_id == '7002' and shared._servers[OTHER]['channel_id'] == 7002
    assert p.words == 'Moved.' and f'I post in {general.mention}.' in p.text and p.labels[0] == 'Club settings'
    assert p.open('move-here').at == 'setup'                                                          # it's there already: nothing to ask


def test_typed_in_a_thread_it_means_the_channel(places):
    general, thread = Place(7002), Place(7999, name='Heat, Friday')
    thread.parent = places.seen[7002] = general
    p = fay(thread).type(places.bot.setup_cmd).press('Move me to #general').press('Move here')
    assert server().channel_id == '7002' and server().name == 'general' and f'I post in {general.mention}.' in p.text


def test_what_it_cant_do_there(places):
    places.films.cant = ('attach_files', 'manage_webhooks')
    p = fay(places.films).type(places.bot.setup_cmd)
    assert "I'm missing **Attach Files** and **Manage Webhooks** there. The month's card goes up as text. Showings won't have their threads." in p.text
    assert server().missing and 'Attach Files' in server().missing                                    # Club settings on the site says so too
    places.films.cant = ()
    assert "I'm missing" not in fay(places.films).type(places.bot.setup_cmd).text and not server().missing


def test_every_permission_it_asks_for_says_what_its_for():
    import club_embeds
    from features.servers import NEEDED
    assert sorted(p for those, _ in club_embeds.WITHOUT for p in those) == sorted(label for _, label in NEEDED)


def test_looking_at_it_sends_no_dm(places):
    """Whoever connected it hears about a lost permission by DM, but not while they're reading it here."""
    sent = []

    async def send(embed, **_):
        sent.append(embed.description)
    places.bot.client.get_user = lambda uid: NS(id=uid, send=send)
    places.films.cant = ('attach_files',)
    fay(places.films).type(places.bot.setup_cmd)                                                       # Fay connected it
    assert sent == []
    places.films.cant = ('attach_files', 'add_reactions')
    Phone('Hal', uid=802, guild_id=OTHER, channel=places.films, manages=True).type(places.bot.setup_cmd)
    assert len(sent) == 1 and 'Add Reactions' in sent[0]


def test_a_channel_thats_gone(places):
    del places.seen[7001]
    general = Place(7002)
    places.seen[7002] = general
    p = fay(general).type(places.bot.setup_cmd)
    assert "I can't find the channel I was posting in." in p.text and p.labels[0] == 'Move me to #general'
    p.press('Move me to #general')
    assert p.words == f'I post in another channel now. Post in {general.mention} instead?'


def test_it_is_never_posted(places):
    from types import SimpleNamespace
    p = fay(places.films).open('setup', show=SimpleNamespace(value='channel'))
    assert places.films.up == [] and "isn't in the channel" in p.words and 'Post it here' not in p.labels


# ─── The AI models ────────────────────────────────────────────────────────────

LLAMA, QWEN = 'llama-3.3-70b-versatile', 'qwen/qwen3-32b'


@pytest.fixture
def groq(places):
    import ai
    from fake_groq import Fake
    ai._client = Fake([LLAMA, QWEN])
    places.bot.llm.configure(places.bot.api)
    client().post('/api/internal/servers/hello', headers=H, json={'home': {'guild_id': str(HOME), 'channel_id': '901', 'name': 'Cinema Club'}})
    home = places.seen[901] = Place(901, HOME, 'movies')
    return NS(fake=ai._client, home=home, bot=places.bot, films=places.films)


def boss(w, **k):
    return Phone('Boss', uid=802, guild_id=HOME, channel=w.home, **{'manages': True, **k})


def pins():
    r = client().get('/api/internal/settings?keys=llm_primary,llm_fallback', headers=H).json
    return r['llm_primary'], r['llm_fallback']


def test_seeing_and_pinning_the_models(groq):
    p = boss(groq).type(groq.bot.setup_cmd).press('AI models')
    assert f'**Primary:** `{QWEN}` (automatic)' in p.text and f'**Fallback:** `{LLAMA}` (automatic)' in p.text and 'poll drafts' in p.text
    assert [v for _, v in p.options('Primary model')] == ['auto', QWEN, LLAMA] and p.chosen('Primary model') == ['Automatic']
    assert [v for _, v in p.options('Fallback model')][:2] == ['auto', 'none']                         # only the fallback can be off
    p.pick('Primary model', LLAMA)
    assert p.words == f'Primary: `{LLAMA}`.' and f'`{LLAMA}` (picked here)' in p.text and p.chosen('Primary model') == [LLAMA] and pins() == (LLAMA, '')
    p.pick('Fallback model', 'none')
    assert p.words == 'Fallback: `none`.' and pins() == (LLAMA, 'none')
    p.pick('Primary model', 'auto').pick('Fallback model', 'auto')
    assert pins() == ('', '') and f'**Primary:** `{QWEN}` (automatic)' in p.text


def test_a_model_that_doesnt_answer_or_isnt_offered_anymore(groq, monkeypatch):
    import ai
    p = boss(groq).open('ai')
    real = ai._probe
    monkeypatch.setattr(ai, '_probe', lambda model: model != LLAMA and real(model))
    p.pick('Primary model', LLAMA)
    assert p.words == f"`{LLAMA}` didn't answer a test call, so it's `{QWEN}` for now."
    from app import app, db, BotSetting
    with app.app_context():
        db.session.get(BotSetting, 'llm_primary').value = 'gone-7b'
        db.session.commit()
    ai._state.update(loaded_at=0.0)
    p = boss(groq).open('ai')
    assert p.chosen('Primary model') == ['gone-7b']                                                    # still says what's pinned
    p.pick('Primary model', 'gone-7b')
    assert "Groq doesn't offer that one right now" in p.words


def test_the_models_are_the_home_servers(groq):
    from features import admin
    p = fay(groq.films).open('ai')
    assert admin.HOME_ONLY_MSG in p.text and p.labels == ['Back', 'Home']
    p = boss(groq, manages=False).type(groq.bot.setup_cmd)
    assert 'AI models' not in p.labels and 'Only someone who can manage this server' in p.open('ai').text


def test_everything_the_old_llm_did_is_still_here(groq):
    from features import commands
    p = boss(groq).open('ai')
    assert p.labels[:2] == ['[Primary model]', '[Fallback model]']                                     # action: show and set, slot:, model:
    assert not commands.exists('llm') and '`/setup`' in commands.moved('llm')
