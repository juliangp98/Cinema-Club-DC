"""The menus' frame (features/menu.py): one private message that redraws itself,
Back and Home on every screen, working after a restart, and what can and can't go
in the channel. Toy screens here; each feature's own are tested with it."""
import asyncio
import re

import discord
import pytest

from discord_phone import Phone, Room
from helpers import client, H


@pytest.fixture
def toys(bot):
    """A few screens: a list, a film (posted as "film cards"), notes (never posted), and what goes wrong."""
    from features import menu, posting
    from features.shared import ApiError
    asyncio.run(posting.load_kinds())
    before, state = dict(menu._places), {'kept': [], 'slow': 0, 'broken': False}

    @menu.screen('list', kind='lists')
    async def films(m, when='week', page='1'):
        return menu.Card(discord.Embed(title=f'Films, {when}'), [
            menu.pick('When', [('This week', 'week'), ('A month', 'month')], m.same(when=menu.PICK), chosen=when),
            menu.pick('Pick a film', [('Heat', 1), ('Psycho', 2)], menu.to('one', f=menu.PICK, when=when)),
            [menu.button('Search', menu.to('lookup')), menu.button('Notes', menu.to('notes')), menu.button('Pay', menu.to('pay'))]])

    @films.public
    async def films_card(p, when='week', page='1'):
        return menu.Card(discord.Embed(title=f'Films, {when}'), [menu.pick('Pick a film', [('Heat', 1)], menu.to('one', f=menu.PICK))])

    @menu.screen('one', parent='list', kind='films')
    async def one(m, f, when=None):
        await asyncio.sleep(state['slow'])
        if state['broken']:
            raise ApiError(500 if state['broken'] is True else state['broken'], '')
        if f == '404':
            raise menu.Sorry("I don't know that film.")
        if f.startswith('named '):
            return menu.to('one', f=f[6:])
        return menu.Card(discord.Embed(title=f'Film {f}', description=f"{m.name}'s seen it twice."), [
            [menu.button('Keep', menu.to('keep', f=f), 'main'), menu.button('Its notes', menu.to('notes', f=f)),
             menu.button('Films', menu.to('list')), menu.button('Films again', menu.to('list'))]], site=('Film page', 'https://x.test/f'))

    @one.public
    async def one_card(p, f, when=None):
        return menu.Card(discord.Embed(title=f'Film {f}'), [[menu.button('Me too', menu.to('one', f=f)), menu.button('Keep', menu.to('keep', f=f))]])

    @menu.screen('notes', parent='list')
    async def notes(m, f=None):
        return menu.Card(discord.Embed(title=f'Notes {f or ""}'), [menu.people('Who', menu.to('share', f=f), most=3),
                                                                   [menu.button('The film', menu.to('open', f=f)), menu.button('More', menu.to('more', f=f))]])

    @menu.screen('open', parent='list')
    async def goes_on(m, f=None):
        return menu.to('one', f=f)

    @menu.screen('more', parent='one?f')
    async def more(m, f=None):
        return menu.Card(discord.Embed(title=f'More about {f}'))

    @menu.action('share')
    async def share(m, f=None):
        m.say(','.join(m.picked))

    @menu.action('keep')
    async def keep(m, f):
        state['kept'].append((m.who['discord_user_id'], m.who['group_id'], f))
        m.say('Kept.')
        return menu.to('one', f=f)

    @menu.action('pay')
    async def pay(m):
        raise ApiError(400, '{"error": "Not enough kernels."}')

    @menu.form('lookup', 'Look for a film', [menu.Field('q', 'What?', hint='A title', max=40),
                                           menu.Field('where', 'Where', options=[('Here', 'here'), ('There', 'over-there')], required=False)])
    async def look(m, q, where=''):
        return menu.to('one', f=f'{q}@{where}' if where else q)
    yield state
    menu._places.clear()
    menu._places.update(before)


def opened(phone, name='list', show=None, **args):
    return phone.open(name, show, **args)


def test_a_command_opens_a_menu_of_your_own(toys):
    ana = opened(Phone('ana'))
    assert ana.log == ['thinking', 'drawn'] and ana.menu.private and ana.channel.up == []
    assert ana.embed.title == 'Films, week' and ana.labels[-3:] == ['Back', 'Home', 'Post it here']


def test_it_redraws_in_place_and_goes_back(toys):
    ana = opened(Phone('ana'))
    first = ana.menu
    ana.pick('When', 'month').pick('Pick a film', 'Heat')
    assert ana.menu is first and ana.embed.title == 'Film 1' and ana.labels[-3:] == ['Home', 'Post it here', 'Film page'] and ana.also == []
    ana.press('Its notes')
    assert ana.embed.title == 'Notes 1' and ana.labels[-2:] == ['Back', 'Home']          # never posted: no button
    ana.press('Back')
    assert ana.embed.title == 'Film 1'
    ana.press('Back')
    assert ana.embed.title == 'Films, month'                                             # as they'd filtered it: a filter isn't a step
    ana.press('Back')
    assert ana.at == 'home' and 'Back' not in ana.labels and 'Home' not in ana.labels
    assert all(how in ('thinking', 'defer', 'drawn') for how in ana.log)


def test_going_somewhere_youve_been_cuts_the_way_back(toys):
    from features import menu
    ana = opened(Phone('ana')).pick('Pick a film', '2').press('Its notes').press('Back').press('Films')
    assert ana.at == 'list' and menu._state(type('I', (), {'message': ana.menu}))[1] == []
    assert menu._step(['home', 'list?when=week'], 'one?f=1', 'list') == ['home']
    assert menu._step(['home'], 'list?when=week', 'list?when=month') == ['home']


def test_back_with_nowhere_to_go_is_the_screens_parent(toys):
    ana = opened(Phone('ana'), 'one', f='1').press('Back')
    assert ana.at == 'list'
    assert ana.press('Home').at == 'home'
    assert opened(Phone('ana'), 'more', f='2').press('Back').at == 'one?f=2'            # about the same film


def test_a_post_leads_to_the_same_way_back_as_typing_does(toys):
    ana = opened(Phone('ana'), 'one', show='channel', f='1')
    ana.press('Me too', on=ana.channel.up[-1])
    assert ana.at == 'one?f=1' and ana.press('Back').at == 'list'


def test_a_screen_that_sends_you_on_isnt_a_step(toys):
    ana = opened(Phone('ana'), 'one', f='1').press('Its notes').press('The film')
    assert ana.at == 'one?f=1' and ana.press('Back').at == 'list'                       # not the notes: they came after it


def test_a_long_way_back_forgets_the_oldest_steps(toys):
    from features import menu
    back = menu.MenuBack([f'list?when={"x" * 40}', f'one?f={"y" * 40}', 'notes?f=2'])
    assert len(back.custom_id) <= 100 and back.trail == [f'one?f={"y" * 40}', 'notes?f=2']


def test_addresses(toys):
    from features import menu
    for hard in ('a&b=c', '50% | ~x?', 'Amélie', '1', 'who: me'):
        at = menu.to('one', f=hard)
        assert menu.read(at) == ('one', {'f': hard}) and '|' not in at and '~' not in at
    assert menu.to('one', when='week', f=1) == menu.to('one', f='1', when='week') == 'one?f=1&when=week'      # one address per screen
    assert menu.to('list', when=None, page='') == 'list' and menu.to('one', f=menu.PICK) == 'one?f=~'
    with pytest.raises(TypeError):
        menu.to('one', film=1)
    with pytest.raises(ValueError):
        menu.to('one', f='x' * 90)
    with pytest.raises(KeyError):
        menu.to('nowhere')


def test_two_buttons_to_the_same_place(toys):
    """Discord refuses the same id twice in a message."""
    ana = opened(Phone('ana'), 'one', f='1')
    assert ana.press('Films again').at.startswith('list')


def test_an_action_says_what_it_did(toys):
    ana = opened(Phone('ana', uid=71), 'one', f='1').press('Keep')
    assert toys['kept'] == [('71', 1, '1')] and ana.words == 'Kept.' and ana.embed.title == 'Film 1'
    ana.press('Its notes').pick('Who', 71, 72)
    assert ana.words == '71,72' and ana.embed.title == 'Notes 1'                        # nothing said where: this screen again
    ana.press('Back').press('Films').press('Pay')
    assert ana.words == 'Not enough kernels.' and ana.at == 'list'


def test_a_form(toys):
    ana = opened(Phone('ana')).press('Search')
    assert ana.form.title == 'Look for a film' and ana.log[-1] == 'form'
    ana.fill(q='Heat', where='over-there')                                              # a choice keeps its hyphen
    assert ana.embed.title == 'Film Heat@over-there' and ana.press('Back').at == 'list'


def test_something_goes_wrong(toys):
    toys['broken'] = True
    ana = opened(Phone('ana'), 'one', f='1')
    assert "That didn't work (500)." in ana.text and ana.labels == ['Try again', 'Back', 'Home']
    toys['broken'] = False
    assert ana.press('Try again').embed.title == 'Film 1'
    toys['broken'] = 404                                                                # refused, and it would be again
    ana = opened(Phone('ana'), 'one', f='1')
    assert "I can't find that one anymore." in ana.text and ana.labels == ['Back', 'Home']
    toys['broken'] = False
    ana = opened(Phone('ana'), 'one', show='channel', f='404')
    assert "I don't know that film." in ana.text and ana.labels == ['Back', 'Home'] and ana.channel.up == []


def test_a_screen_can_send_you_on(toys):
    ana = opened(Phone('ana'), 'one', f='named 2')
    assert ana.at == 'one?f=2' and ana.embed.title == 'Film 2'


def test_a_slow_screen_says_so_at_once(toys, monkeypatch):
    from features import menu
    monkeypatch.setattr(menu, 'PATIENCE', 0.02)
    drawn = []
    ana = opened(Phone('ana'))
    change = ana.menu.change
    ana.menu.change = lambda **kw: (drawn.append(kw['embed'].title or kw['embed'].description), change(**kw))
    ana.pick('Pick a film', '1')
    assert drawn == ['Film 1']
    ana.press('Back')
    drawn.clear()
    toys['slow'] = 0.1
    ana.pick('Pick a film', '1')
    assert drawn == ['One second…', 'Film 1']
    menu._places['one'].slow = True                                                    # known to be: no wait to find out
    ana.press('Back')
    ana.log.clear(), drawn.clear()
    ana.pick('Pick a film', '1')
    assert ana.log[0] == 'edit' and drawn[0] == 'One second…' and drawn[-1] == 'Film 1'


def test_the_last_screens_picture_goes(toys):
    import io
    from features import menu

    @menu.screen('picture')
    async def picture(m):
        return menu.Card(discord.Embed(title='Map'), file=discord.File(io.BytesIO(b'x'), 'map.png'), rows=[[menu.button('List', menu.to('list'))]])
    ana = opened(Phone('ana'), 'picture')
    assert [f.filename for f in ana.menu.said['files']] == ['map.png']
    assert ana.press('List').menu.said['files'] == []


# ─── In the channel ───────────────────────────────────────────────────────────

def test_posting_what_youre_looking_at(toys):
    """Its own card, with nothing of the asker's on it; then Take it down is theirs."""
    ana = opened(Phone('ana'), show='me').pick('Pick a film', '1')
    assert "Ana's seen it twice" in ana.text
    ana.press('Post it here')
    post, = ana.channel.up
    assert post.text == 'Film 1\nFrom Ana' and not post.private and ana.words == 'Posted.'
    assert ana.labels[-4:] == ['Home', 'See it', 'Take it down', 'Film page']
    ana.press('Its notes').press('Back')
    assert 'Take it down' in ana.labels                                                # still, when they come back to it
    ben = opened(Phone('ben', uid=501, channel=ana.channel), 'one', show='me', f='1', when='week')
    assert 'Take it down' not in ben.labels
    ana.press('Take it down')
    assert ana.channel.up == [] and ana.words == 'Taken down.' and 'Post it here' in ana.labels


def test_the_same_card_twice_links_to_the_first(toys):
    room = Room()
    opened(Phone('ana', channel=room), 'one', f='1')
    ben = opened(Phone('ben', uid=501, channel=room), 'one', f='1')
    assert len(room.up) == 1 and ben.words == f'Ana posted this a little while ago: {room.up[0].jump_url}'
    assert opened(Phone('cy', uid=502, channel=Room(2)), 'one', f='1').channel.up != []      # another channel


def test_a_button_on_a_channel_card_opens_your_own(toys):
    room = Room()
    opened(Phone('ana', channel=room), 'one', f='1')
    card, before = room.up[0], room.up[0].text
    assert all(re.match(r'mos?:', i.custom_id) for i in card.items)
    ben = Phone('ben', uid=501, channel=room).press('Me too', on=card)
    assert ben.menu.private and ben.embed.title == 'Film 1' and "Ben's" in ben.text and card.text == before
    assert ben.labels[4:6] == ['Back', 'Home']
    ben = Phone('ben', uid=501, channel=room).press('Keep', on=card)
    assert ben.words == 'Kept.' and toys['kept'][-1][0] == '501' and card.text == before and len(room.up) == 1
    list_card = opened(Phone('ana', channel=room), 'list', show='channel').channel.up[-1]
    assert Phone('ben', uid=501, channel=room).pick('Pick a film', '1', on=list_card).embed.title == 'Film 1'


def test_a_menu_button_on_a_message_others_see_never_redraws_it(toys):
    """Should one ever end up there."""
    ana = opened(Phone('ana'), 'one', show='me', f='1')
    ana.menu.private, ana.menu.flags.ephemeral = False, False
    shared_by_all, text = ana.menu, ana.menu.text
    ben = Phone('ben', uid=501, channel=ana.channel).press('Films', on=shared_by_all)
    assert shared_by_all.text == text and ben.menu.private and ben.embed.title.startswith('Films')


@pytest.mark.parametrize('club, show, up', [(None, None, 1), ('me', None, 0), ('channel', None, 1), ('me', 'channel', 1), ('channel', 'me', 0)])
def test_a_typed_answer_goes_where_the_club_says_or_they_do(toys, club, show, up):
    from features import shared
    shared._servers[900]['show'] = {'films': club} if club else {}
    ana = opened(Phone('ana'), 'one', show, f='1')
    assert len(ana.channel.up) == up and ana.menu.private and ana.embed.title == 'Film 1'
    assert ('Take it down' in ana.labels) == bool(up)
    assert ana.words == ''


def test_what_the_button_looks_like_follows_the_club(toys):
    from features import shared

    def style(place):
        shared._servers[900]['show'] = {'films': place}
        ana = opened(Phone('ana'), 'one', 'me', f='1')
        return next(i.item.style for i in ana.menu.items if getattr(i, 'item', i).label == 'Post it here')
    assert (style('channel'), style('me')) == (discord.ButtonStyle.primary, discord.ButtonStyle.secondary)


def test_something_never_posted_stays_private_even_asked_for(toys):
    ana = opened(Phone('ana'), 'notes', 'channel')
    assert ana.channel.up == [] and 'only for you' in ana.words


def test_a_public_card_knows_nobody(toys):
    from features import menu
    p = menu.Public('one?f=1')
    for private in ('who', 'uid', 'name', 'interaction', 'manages', 'say'):
        with pytest.raises(AttributeError):
            getattr(p, private)


def test_a_dm_has_nobody_to_post_to(toys):
    from features import shared
    shared._dm_clubs[500] = (float('inf'), [{'id': 1, 'name': 'Home Club', 'server': True}])
    ana = opened(Phone('ana', guild_id=None), 'one', 'channel', f='1')
    assert ana.channel.up == [] and 'Post it here' not in ana.labels and ana.embed.title == 'Film 1'


def test_a_card_that_cant_be_posted_says_so(toys):
    ana = opened(Phone('ana'), 'one', 'me', f='1')

    async def broken(*a, **k):
        raise RuntimeError('down')
    ana.channel.send = broken
    ana.press('Post it here')
    assert ana.words == "I couldn't post that here. Try again in a bit." and 'Post it here' in ana.labels and ana.embed.title == 'Film 1'


# ─── Which club ───────────────────────────────────────────────────────────────

def test_in_a_dm_the_buttons_carry_the_club(toys):
    """Which one was picked is forgotten after a while (or a restart); the buttons know."""
    from features import shared
    shared._dm_clubs[71] = (float('inf'), [{'id': 1, 'name': 'Home Club', 'server': True}, {'id': 2, 'name': 'Film Friends', 'server': True}])
    ana = Phone('ana', uid=71, guild_id=None)

    async def callback(it):
        from features import menu
        shared.use_club(2)
        await menu.open(it, 'one', f='1')
    shared._club.set(shared._UNSET)
    ana._run(callback(ana._interaction()))
    assert ana.embed.author.name == 'Film Friends'
    shared._dm_last.clear()
    ana.press('Keep')
    assert toys['kept'][-1] == ('71', 2, '1') and ana.embed.author.name == 'Film Friends'


def test_a_server_with_no_club(toys):
    from features import shared
    ana = opened(Phone('ana', guild_id=4040), 'one', f='1')
    assert shared.NOT_CONNECTED_MSG in ana.text and ana.channel.up == []
    ana.press('Home')
    assert ana.labels == ["What's on tonight", 'Films', 'Help', 'Open the site'] and shared.NOT_CONNECTED_MSG in ana.text
    assert ana.press('Help').labels == ['Back', 'Home'] and '/cinemabot' in ana.text


def test_a_server_never_goes_by_the_club_in_a_button(toys):
    ana = opened(Phone('ana', uid=71), 'one', f='1')
    keep = next(i for i in ana.menu.items if getattr(i, 'item', i).label == 'Keep')
    keep.item.custom_id = keep.custom_id.replace('m:1:', 'm:2:')
    ana.press('Keep')
    assert toys['kept'][-1] == ('71', 1, '1')


def test_a_screen_thats_gone_goes_to_the_start(toys):
    from features import menu
    ana = opened(Phone('ana'))
    menu._places.pop('notes')
    ana.press('Notes')
    assert ana.at == 'home' and 'has moved' in ana.words


def test_did_you_go_waits_for_a_press_too(toys):
    from features import alerts
    alerts._dm_fallback.clear()
    ana = opened(Phone('ana'))
    alerts._dm_fallback['500'] = {'tz': None, 'screenings': [{'showtime_id': 3, 'title': 'Heat', 'theatre': 'AFI', 'start_time': '2026-12-20T19:00:00'}]}
    ana.press('Notes')
    assert len(ana.also) == 1 and 'Heat' in ana.also[0].text and not alerts._dm_fallback


# ─── Every real screen ────────────────────────────────────────────────────────

def test_every_screen_has_a_way_back_and_a_card_if_it_can_be_posted(bot):
    from features import menu, posting
    asyncio.run(posting.load_kinds())
    for name, place in menu._places.items():
        if isinstance(place, menu.Screen):
            parent = menu._places.get(menu._name(place.parent))
            assert isinstance(parent, menu.Screen), f'{name}: Back goes nowhere'
            assert bool(place.kind) == bool(place.card), f'{name}: {place.kind}, but {place.card}'
            assert place.kind in (None, 'own', *posting._kinds), name


# ─── Home, and where answers start ────────────────────────────────────────────

@pytest.fixture
def people(bot):
    from app import app, db, GroupMembership, User
    from helpers import setup_db
    setup_db()
    with app.app_context():
        for name, uid, role in (('Ana', '71', 'member'), ('Oz', '72', 'organizer')):
            u = User(name=name, email=f'{name.lower()}@menu.test', is_active=True, discord_user_id=uid)
            db.session.add(u)
            db.session.flush()
            db.session.add(GroupMembership(user_id=u.id, group_id=1, role=role, status='active'))
        db.session.commit()
    client().post('/api/internal/servers/hello', headers=H, json={'home': {'guild_id': '900', 'channel_id': '1'}})


def test_choosing_where_answers_start_in_discord(people, bot):
    import showing
    from features import shared
    start = {place: [label for label, _, where, _ in showing.KINDS.values() if where == place] for place in showing.PLACES}       # until the club says
    ana = Phone('ana', uid=71).open('starts')
    assert f"**In the channel:** {', '.join(start[showing.CHANNEL])}\n" in ana.text and f"**Only them:** {', '.join(start[showing.ME])}\n" in ana.text
    assert 'organizers and admins change this' in ana.text and ana.labels == ['Back', 'Home']
    oz = Phone('oz', uid=72).open('club-settings').press('Where answers start')
    assert oz.chosen('Starts in the channel') == start[showing.CHANNEL]
    oz.pick('Starts in the channel', 'Lists', 'Quotes')
    assert oz.words == 'Saved.' and '**In the channel:** Lists, Quotes' in oz.text
    assert shared._servers[900]['show']['lists'] == 'channel' and shared._servers[900]['show']['films'] == 'me'      # at once
    sam = Phone('sam', uid=73, manages=True).open('club-settings').press('Where answers start')                 # runs the server
    sam.pick('Starts in the channel')
    assert '**In the channel:** nothing' in sam.text
