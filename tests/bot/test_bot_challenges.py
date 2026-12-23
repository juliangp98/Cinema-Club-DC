"""Challenges in Discord: /play challenge start (one game, random, or a
gauntlet), the buttons (accept, play a private ballot, pick a gauntlet's
games), the channel post, invite DMs and /play challenge list."""
import asyncio
import json
import types

from discord import app_commands

from helpers import FakeInteraction, items_of, press


def pick(v):
    return app_commands.Choice(name=v, value=v)


BEA = types.SimpleNamespace(id=502, display_name='Bea', name='bea', bot=False)


def play(cmd, it, **kw):
    """Run one of /play's subcommands (bot.challenge_start…) as a member."""
    asyncio.run(cmd.callback(it, **kw))
    return it.last


def ids(view):
    return [getattr(i, 'custom_id', None) for i in items_of(view)]


def right(cid, r, i):
    from app import app, db, Challenge
    with app.app_context():
        return json.loads(db.session.get(Challenge, cid).state_json)['sets'][str(r)][i]['answer']


def test_a_versus_from_play(bot):
    _, _, kw = play(bot.challenge_start, FakeInteraction(501, 'ana'), game=pick('who_said'), opponent=BEA, questions=2)
    embed, view = kw['embed'], kw['view']
    cid = int(embed.url.rsplit('/', 1)[1])
    assert kw['ephemeral'] and embed.title == '⚔️ 🗣️ Who said it challenge' and '2 questions' in embed.description
    assert 'Bea · invited' in embed.description and f'chal:play:{cid}' in ids(view) and f'chal:accept:{cid}' not in ids(view)

    _, _, kw = press(bot.ChallengeButton, f'chal:accept:{cid}', FakeInteraction(502, 'bea')).last
    assert "You're in" in kw['embed'].description and f'chal:play:{cid}' in ids(kw['view'])

    _, _, kw = press(bot.ChallengeButton, f'chal:play:{cid}', FakeInteraction(501, 'ana')).last
    q = kw['embed']
    assert 'Who says it in' in q.description and "Time's up <t:" in q.description and q.footer.text.startswith('Question 1 of 2')
    assert ids(kw['view']) == [f'chans:{cid}:0:t0-0-1:{n}' for n in range(4)]
    it = press(bot.ChallengeAnswer, f'chans:{cid}:0:{right(cid, 0, 0)}', FakeInteraction(501, 'ana'))   # an id from before turns
    assert it.last[0] == 'edit' and it.last[2]['embed'].description.startswith('✅ Right! +1\n')
    assert it.last[2]['embed'].description.count('Right!') == 1
    assert it.last[2]['embed'].footer.text.startswith('Question 2 of 2')
    it = press(bot.ChallengeAnswer, f'chans:{cid}:1:{(right(cid, 0, 1) + 1) % 4}', FakeInteraction(501, 'ana'))
    assert "You've played" in it.last[2]['embed'].description and 'the results come once everyone has' in it.last[2]['embed'].description


def test_a_gauntlet_and_picking_its_games(bot):
    _, _, kw = play(bot.challenge_start, FakeInteraction(501, 'ana'), game=pick('gauntlet'), games=2, opponent=BEA, questions=3)
    embed, view = kw['embed'], kw['view']
    cid = int(embed.url.rsplit('/', 1)[1])
    assert embed.title == '⚔️ 🧩 Gauntlet' and '2 games:' in embed.description
    select = next(i for i in items_of(view) if (i.custom_id or '').startswith('chgames:'))
    assert select.custom_id == f'chgames:{cid}:3' and {o.value for o in select.options} == {'who_said', 'higher_lower'}
    it = press(bot.ChallengeGamesSelect, select.custom_id, FakeInteraction(501, 'ana'), item=select,
               values=['who_said', 'higher_lower'])
    assert '2 games: 🗣️ Who said it, ↕️ Higher or lower' in it.last[2]['embed'].description
    _, _, kw = press(bot.ChallengeButton, f'chal:play:{cid}', FakeInteraction(501, 'ana')).last
    assert kw['embed'].footer.text.startswith('Game 1 of 2: Who said it · Question 1 of 3')


def test_the_channel_post_names_and_buttons():
    import embeds
    from features import challenges
    p = {'challenge_id': 7, 'game': '🗣️ Who said it', 'kind': 'who_said', 'status': 'open', 'stake': 3, 'pot': 6,
         'seats_left': 1, 'reveal': 'sealed', 'questions': 5, 'games': 1, 'closes_at': '2027-03-15T00:00:00+00:00', 'by': 'Ana',
         'backing': {'open': True, 'total': 4, 'count': 1},
         'players': [{'name': 'Ana', 'status': 'finished', 'score': None, 'winner': False, 'net': None, 'rounds_won': None},
                     {'name': None, 'status': 'accepted', 'score': None, 'winner': False, 'net': None, 'rounds_won': None}]}
    async def render():
        return challenges.post_content(p)
    embed, view = asyncio.run(render())
    assert embed.title == '⚔️ 🗣️ Who said it challenge' and '**Ana**' in embed.description and '*a member*' in embed.description
    assert '<@' not in embed.description and '3 🍿 each, pot 6 🍿' in embed.description
    assert ids(view)[:3] == ['chal:view:7', 'chal:join:7', 'chal:back:7']
    done = embeds.challenge_post_embed({**p, 'status': 'done', 'players': [{**p['players'][0], 'score': 4, 'winner': True, 'net': 3}]})
    assert done.title == '🏆 🗣️ Who said it: results' and '🏆 **Ana**' in done.description and '(+3 🍿)' in done.description


def test_invites_by_dm_and_your_list(bot):
    _, _, kw = play(bot.challenge_start, FakeInteraction(501, 'ana'), game=pick('who_said'), opponent=BEA)
    cid = int(kw['embed'].url.rsplit('/', 1)[1])
    sent = []

    class Bea:
        async def send(self, content=None, **k):
            sent.append(k)
    asyncio.run(bot.send_invite(Bea(), 502, cid))
    assert "You've been challenged" in sent[0]['embed'].description and f'chal:accept:{cid}' in ids(sent[0]['view'])
    _, content, _ = play(bot.challenge_list, FakeInteraction(502, 'bea'))                    # yours, by default
    assert '🗣️ **Who said it** · Ana, Bea' in content and 'to put in' in content


def test_help_lists_the_challenge_commands():
    import embeds
    rows = {name: desc for _, rows in embeds.HELP_SECTIONS for name, desc in rows}
    assert {'/play solo', '/play challenge start', '/play challenge list', '/play challenge scout'} <= set(rows)
    assert '🧩 gauntlet' in rows['/play challenge start'] and '`opponent`' in rows['/play challenge start']


def test_the_person_challenged_finds_out(bot):
    """Nothing pings an invitee, so a challenge from Discord goes up in the
    channel unless its maker says no — and then the reply says who to tell."""
    from app import app, db, DiscordPost, User, set_share_pref
    from helpers import all_linked_present

    def start(**kw):
        _, _, kw = play(bot.challenge_start, FakeInteraction(501, 'ana'), game=pick('who_said'), opponent=BEA, questions=2, **kw)
        cid = int(kw['embed'].url.rsplit('/', 1)[1])
        with app.app_context():
            return kw['embed'].description, DiscordPost.query.filter_by(kind='challenge', ref_id=cid).count(), cid
    start()                                                       # everyone's account is made by their first command
    all_linked_present()
    said, posts, cid = start()
    assert posts == 1 and 'Challenge sent and posted in the channel.' in said
    said, posts, quiet = start(post=False)
    assert posts == 0 and "isn't posted in the channel, so tell Bea yourself" in said and '`/play today`' in said
    said, posts, _ = start(club_visible=False)                    # only the players may see it: never the channel
    assert posts == 0 and 'tell Bea yourself' in said
    with app.app_context():
        set_share_pref(User.query.filter_by(discord_user_id='501').one(), 'challenge', 'never')
        db.session.commit()
    said, posts, _ = start()
    assert posts == 0 and 'tell Bea yourself' in said


def test_a_rematch_is_posted_like_the_first_one(bot):
    from app import app, db, Challenge, DiscordPost
    from helpers import all_linked_present
    play(bot.challenge_start, FakeInteraction(501, 'ana'), game=pick('who_said'), opponent=BEA, questions=1)
    all_linked_present()
    for post, words in ((True, 'Rematch on and posted in the channel.'), (False, 'tell Bea yourself')):
        _, _, kw = play(bot.challenge_start, FakeInteraction(501, 'ana'), game=pick('who_said'), opponent=BEA, questions=1, post=post)
        cid = int(kw['embed'].url.rsplit('/', 1)[1])
        press(bot.ChallengeButton, f'chal:accept:{cid}', FakeInteraction(502, 'bea'))
        for uid, name in ((501, 'ana'), (502, 'bea')):
            press(bot.ChallengeButton, f'chal:play:{cid}', FakeInteraction(uid, name))
            press(bot.ChallengeAnswer, f'chans:{cid}:0:{right(cid, 0, 0)}', FakeInteraction(uid, name))
        _, _, kw = press(bot.ChallengeButton, f'chal:rematch:{cid}', FakeInteraction(501, 'ana')).last
        assert words in kw['embed'].description
        with app.app_context():
            new = Challenge.query.order_by(Challenge.id.desc()).first()
            assert new.id != cid and DiscordPost.query.filter_by(kind='challenge', ref_id=new.id).count() == int(post)


def test_a_double_tap_answers_once_and_says_nothing(bot):
    from app import app, db, Challenge
    _, _, kw = play(bot.challenge_start, FakeInteraction(501, 'ana'), game=pick('who_said'), opponent=BEA, questions=2)
    cid = int(kw['embed'].url.rsplit('/', 1)[1])
    first = ids(press(bot.ChallengeButton, f'chal:play:{cid}', FakeInteraction(501, 'ana')).last[2]['view'])
    tap = first[right(cid, 0, 0)]
    ana = lambda: FakeInteraction(501, 'ana')
    second = ids(press(bot.ChallengeAnswer, tap, ana()).last[2]['view'])
    it = press(bot.ChallengeAnswer, tap, ana())                                               # the second tap
    assert [k for k, *_ in it.sent] == ['defer', 'edit'] and it.last[2]['embed'].footer.text.startswith('Question 2 of 2')
    assert ids(it.last[2]['view']) == second and all(':t0-1-1:' in i and len(i) <= 100 for i in second)
    press(bot.ChallengeAnswer, second[right(cid, 0, 1)], ana())
    it = press(bot.ChallengeAnswer, second[right(cid, 0, 1)], ana())                          # and on the last question
    assert [k for k, *_ in it.sent] == ['defer', 'edit'] and "You've played" in it.last[2]['embed'].description
    with app.app_context():
        assert 'answers' in db.session.get(Challenge, cid).players[0].progress_json
    it = press(bot.ChallengeAnswer, f'chans:{cid}:1:0', ana())                                # an old button, long after: say why
    assert it.last[0] == 'followup' and it.last[2]['ephemeral']


def test_time_ran_out_is_said_on_the_next_question():
    import embeds
    assert embeds.said_last({'right': False, 'timeout': True}) == '⏱️ Time ran out on that one.'
    assert embeds.said_last({'right': True, 'points': 3, 'paid': 3}) == '✅ Right! +3'
    assert embeds.said_last({'right': True, 'paid': 1}) == '✅ Right! +1 🍿' and embeds.said_last(None) == ''


def test_a_refusal_is_in_words_not_codes(bot):
    from api import ApiError
    from features.challenges import _error
    assert _error(ApiError(403, '{"error": "read_only"}'), 'Ask an admin.') == 'Ask an admin.'
    assert _error(ApiError(400, '{"error": "That one is full."}'), 'x') == 'That one is full.'
    it = press(bot.ChallengeButton, 'chal:play:1', FakeInteraction(599, 'zed', guild_id=555))  # no account, no club here
    assert it.last[1] and '_' not in it.last[1].replace('`', '') and ' ' in it.last[1]
