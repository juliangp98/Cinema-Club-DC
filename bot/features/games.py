"""The games' posts in the channel, and the buttons on them. (Playing is in play.py: a button here
opens the menu on the right screen.)
"""

import discord
from discord.ext import tasks
import embeds
from .shared import HOW_ON, api, channel_for, client, club, connected_clubs, discord_identity, known_as, marked, register, reply_failure, send_once, use_club
from . import front_desk, menu, threads      # used at call time, so the order they load in doesn't matter


# ─── Trivia (R10d) ────────────────────────────────────────────────────────────
# All off unless the club turned it on (a club admin, in Club settings on the
# site): the question of the day, its post in #movies (a second yes), and
# anytime questions. Answers are private.

TRIVIA_OFF_MSG = f"Trivia is off in this club. {HOW_ON.format('it')}"


class TriviaMoreButton(discord.ui.DynamicItem[discord.ui.Button], template=r'trivia:more(?::(?P<level>easy|medium|hard))?'):
    """Another question, on messages from before the menus."""
    def __init__(self, level=None):
        super().__init__(discord.ui.Button(label=level.title() if level else 'Another one', style=discord.ButtonStyle.secondary,
                                           custom_id=f'trivia:more:{level}' if level else 'trivia:more'))
        self.level = level

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['level'])

    async def callback(self, interaction: discord.Interaction):
        await menu.press(interaction, menu.to('trivia-more', c=self.level))


def trivia_view(q, puzzle=None):
    """The question's answers, and under them the day's puzzle, if the club plays it: one post a day for both."""
    view = menu.view_of([[menu.button("Play today's puzzle", menu.to('daily'))]], public=True) if puzzle else discord.ui.View(timeout=None)
    for item in view.children:
        item.row = 1
    for i, says in enumerate(embeds.letters(q)):
        view.add_item(TriviaButton(q['id'], i, says, first=q.get('shape') == 'order', row=0))
    return view


class TriviaButton(discord.ui.DynamicItem[discord.ui.Button], template=r'trivia:(?P<qid>[0-9]+):(?P<i>[0-3])(?P<first>o?)'):
    """A / B / C / D under the question of the day in the channel: answers privately (one try). One to put in order
    opens privately (`first`), with this one first."""
    def __init__(self, question_id, choice, says=None, first=False, row=None):
        super().__init__(discord.ui.Button(label=says or embeds.LETTERS[choice], style=discord.ButtonStyle.secondary, row=row,
                                           custom_id=f"trivia:{question_id}:{choice}{'o' if first else ''}"))
        self.question_id, self.choice, self.first = question_id, choice, first

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match['qid']), int(match['i']), first=bool(match['first']))

    async def callback(self, interaction: discord.Interaction):
        await menu.press(interaction, menu.to('asked', q=self.question_id, o=str(self.choice)) if self.first
                         else menu.to('trivia-say', q=self.question_id, c=str(self.choice)))


# ─── Quiz games (R15) ─────────────────────────────────────────────────────────

class QuizButton(discord.ui.DynamicItem[discord.ui.Button],
                 template=r'quiz:(?P<act>start|ans):(?P<ref>[a-z_]+|[0-9]+)(?::t(?P<turn>[0-9-]+))?(?::(?P<choice>[a-z0-9]+))?'):
    """A game, or an answer to a round, on messages from before the menus: quiz:start:<game>[:<mode>]
    and quiz:ans:<round>[:t<turn>]:<choice>."""
    def __init__(self, act, ref, choice=None, label=None, turn=None):
        cid = f'quiz:{act}:{ref}' + (f':t{turn}' if turn is not None else '') + (f':{choice}' if choice is not None else '')
        super().__init__(discord.ui.Button(label=label or 'Play', custom_id=cid))
        self.act, self.ref, self.choice, self.turn = act, ref, choice, turn

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['act'], match['ref'], match['choice'], label=item.label, turn=match['turn'])

    async def callback(self, interaction: discord.Interaction):
        await menu.press(interaction, menu.to('quiz-go', g=self.ref, d=self.choice) if self.act == 'start'
                         else menu.to('quiz-say', r=self.ref, t=self.turn, c=self.choice))


async def fetch_years():
    """The ways this club can play Higher or lower: years, running times, critics' scores, a decade (cached: the menu's list, and
    the warm loop)."""
    return (await api.get('/api/internal/quizzes/modes', group_id=club(), kind='higher_lower')).get('modes') or []


# ─── Kernels ──────────────────────────────────────────────────────────────────

class PlayButton(discord.ui.DynamicItem[discord.ui.Button], template=r'play:(?P<what>trivia|bingo|kernels)'):
    """Trivia, the bingo card and My kernels, on messages from before the menus."""
    def __init__(self, what):
        super().__init__(discord.ui.Button(label={'trivia': 'Trivia', 'bingo': 'Bingo card', 'kernels': 'My kernels'}[what],
                                           style=discord.ButtonStyle.secondary, custom_id=f'play:{what}'))
        self.what = what

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['what'])

    async def callback(self, interaction: discord.Interaction):
        await menu.press(interaction, menu.to('my-kernels' if self.what == 'kernels' else self.what))


# ─── Game posts in #movies (R14) ───────────────────────────────────────────────
# The backend decides what's due (game_posts.py: the question of the day, the
# month's card, wins — each Never / Ask first / Always in Club settings); this
# posts what's approved, and gives admins Post / Skip / change buttons in a DM.

GAME_POSTS = ('trivia', 'bingo_card', 'bingo_win')


def game_post_message(post):
    """(embed, view) for a game post in #movies."""
    if post['kind'] == 'trivia':
        return (embeds.trivia_embed(post['question'], post.get('yesterday'), posted=True, puzzle=post.get('puzzle')),
                trivia_view(post['question'], post.get('puzzle')))
    return (embeds.bingo_card_post_embed if post['kind'] == 'bingo_card' else embeds.bingo_win_embed)(post), my_card()


def my_card():
    """Under anything about bingo in the channel: your own card, for whoever presses."""
    return menu.view_of([[menu.button('My card', menu.to('bingo'))]], public=True)


@tasks.loop(minutes=1)
async def games_loop():
    """Each connected club's posts, in its own server: the games', and what's on tonight, milestones and new stats (front_desk.py)."""
    for group_id, _ in connected_clubs():
        channel = channel_for(group_id)
        if channel is None:
            continue
        use_club(group_id)
        try:
            due = await api.get('/api/internal/games/posts', group_id=group_id, own=1)
        except Exception as e:
            print(f'games_loop (club {group_id}): {e}')
            continue
        posts = due.get('posts') or []
        own = [p for p in posts if p['kind'] in ('tonight', 'news', 'recap')]
        try:
            await front_desk.show(channel, own)
        except Exception as e:
            print(f'games_loop: own posts (club {group_id}): {e!r}')
        for post in [p for p in posts if p not in own]:
            if post['kind'] not in GAME_POSTS:                      # the site is newer than this bot: it waits for the bot's own update
                print(f"games_loop: don't know how to post a {post['kind']!r}")
                continue
            try:
                embed, view = game_post_message(post)
                msg = await send_once(('game', post['id']), lambda: channel.send(
                    embed=embed, view=view, allowed_mentions=threads.NO_PINGS, nonce=known_as('game', post['id'])))
                await api.post('/api/internal/games/posted', {'post_id': post['id'], 'message_id': str(msg.id), 'channel_id': str(channel.id)})
                marked(('game', post['id']))
            except Exception as e:
                print(f"games_loop: post {post.get('id')} failed: {e}")


@games_loop.before_loop
async def before_games():
    await client.wait_until_ready()


REVIEW_ACTIONS = {'trivia': ('post', 'another', 'skip'), 'bingo_card': ('post', 'reshuffle', 'skip')}
REVIEW_LABELS = {'post': ('Post it', discord.ButtonStyle.success), 'skip': ('Skip', discord.ButtonStyle.secondary),
                 'unskip': ('Post it after all', discord.ButtonStyle.success),
                 'another': ('Try another', discord.ButtonStyle.primary),
                 'reshuffle': ('Reshuffle', discord.ButtonStyle.primary)}


def review_view(post):
    view = discord.ui.View(timeout=None)
    if post.get('status') == 'skipped' and post.get('until'):         # changed your mind (R15)
        view.add_item(GameReviewButton('unskip', post['id']))
    if post.get('status') == 'waiting':
        for action in REVIEW_ACTIONS.get(post['kind'], ()):
            if action == 'another' and not post.get('can_swap'):
                continue
            view.add_item(GameReviewButton(action, post['id']))
    return menu.my_alerts(view)


async def send_review(user, discord_user_id, post_id):
    """DM an admin a waiting game post exactly as it'll look, with the buttons."""
    post = await api.get(f'/api/internal/games/post/{post_id}', discord_user_id=str(discord_user_id))
    embed, _ = game_post_message(post)
    await user.send(embeds.review_note(post), embed=embed, view=review_view(post))


class GameReviewButton(discord.ui.DynamicItem[discord.ui.Button], template=r'game:(?P<action>post|skip|another|reshuffle|unskip):(?P<pid>[0-9]+)'):
    """Post it / Try another / Reshuffle / Skip — and, once skipped, Post it
    after all — under a game post in an organizer's or admin's DM."""
    def __init__(self, action, post_id):
        label, style = REVIEW_LABELS[action]
        super().__init__(discord.ui.Button(label=label, style=style, custom_id=f'game:{action}:{post_id}'))
        self.action, self.post_id = action, post_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['action'], int(match['pid']))

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        try:
            post = await api.post(f'/api/internal/games/post/{self.post_id}',
                                  {**discord_identity(interaction), 'action': 'post' if self.action == 'unskip' else self.action})
        except Exception as e:
            await reply_failure(interaction, e, 'game review')
            return
        embed, _ = game_post_message(post)
        await interaction.edit_original_response(content=embeds.review_note(post, post.get('error')), embed=embed,
                                                 view=review_view(post))


register(items=(TriviaMoreButton, TriviaButton, QuizButton, PlayButton, GameReviewButton,), loops=(games_loop,))
