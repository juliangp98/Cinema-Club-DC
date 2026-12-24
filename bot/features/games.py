"""Games: /leaderboard, the games' posts in the channel, and the buttons on them. (Playing is
in play.py: a button here opens the menu on the right screen.)
"""

import discord
from discord import app_commands
from discord.ext import tasks
import embeds
import wording
from .shared import (api, channel_for, client, club, club_now, connected_clubs, discord_identity, marked, register, reply_failure,
                     send_once, use_club)
from . import challenges, front_desk, menu, threads, tournaments      # used at call time, so the order they load in doesn't matter


LEADERBOARD_PERIODS = [app_commands.Choice(name=n, value=v) for v, n in (
    ('month', 'This month'), ('year', 'This year'), ('all', 'All time'))]
LEADERBOARD_BY = [app_commands.Choice(name=n, value=v) for v, n in (('films', 'Films watched'), ('kernels', 'Kernels'))]


@client.tree.command(name='leaderboard', description="Who's seen the most films, or has the most kernels")
@app_commands.describe(by='What to count (default: films watched)', period='Since when (default: this month)')
@app_commands.choices(by=LEADERBOARD_BY, period=LEADERBOARD_PERIODS)
async def leaderboard(interaction: discord.Interaction, by: app_commands.Choice[str] = None,
                      period: app_commands.Choice[str] = None):
    await interaction.response.defer()
    await send_leaderboard(interaction, by.value if by else 'films', period.value if period else 'month')


async def send_leaderboard(interaction, by='films', period='month', private=False):
    """After a defer (as public as it was)."""
    try:
        board = await api.get('/api/internal/leaderboard', group_id=club(), by=by, period=period)
    except Exception as e:
        await reply_failure(interaction, e, '/leaderboard', ephemeral=private)
        return
    view = discord.ui.View(timeout=None)
    view.add_item(PlayButton('kernels'))
    under = wording.board(board, by, period)
    line = wording.pick(under)[1] if private else wording.pick_in(interaction.channel_id, under)
    await interaction.followup.send(embed=embeds.leaderboard_embed(board, by, period, club_now(), line), view=view, ephemeral=private)


# ─── Trivia (R10d) ────────────────────────────────────────────────────────────
# All off unless the club turned it on (a club admin, in Club settings on the
# site): the question of the day, its post in #movies (a second yes), and
# anytime questions. Answers are private.

TRIVIA_OFF_MSG = "Trivia is off for this club. A club admin can turn it on in Club settings on the site."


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


def trivia_view(q):
    view = discord.ui.View(timeout=None)
    for i in range(len(q['options'])):
        view.add_item(TriviaButton(q['id'], i))
    return view


class TriviaButton(discord.ui.DynamicItem[discord.ui.Button], template=r'trivia:(?P<qid>[0-9]+):(?P<i>[0-3])'):
    """A / B / C / D under the question of the day in the channel: answers privately (one try)."""
    def __init__(self, question_id, choice):
        super().__init__(discord.ui.Button(label=embeds.LETTERS[choice], style=discord.ButtonStyle.secondary,
                                           custom_id=f'trivia:{question_id}:{choice}'))
        self.question_id, self.choice = question_id, choice

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match['qid']), int(match['i']))

    async def callback(self, interaction: discord.Interaction):
        await menu.press(interaction, menu.to('trivia-say', q=self.question_id, c=str(self.choice)))


# ─── Quiz games (R15) ─────────────────────────────────────────────────────────

class QuizButton(discord.ui.DynamicItem[discord.ui.Button],
                 template=r'quiz:(?P<act>start|ans):(?P<ref>[a-z_]+|[0-9]+)(?::t(?P<turn>[0-9-]+))?(?::(?P<choice>[a-z0-9]+))?'):
    """A game, or an answer to a round, on messages from before the menus: quiz:start:<game>[:<decade>]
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


async def fetch_decades():
    """The decades Higher or lower can play in this club (cached: the menu's list, and the warm loop)."""
    return (await api.get('/api/internal/quizzes/decades', group_id=club())).get('decades') or []


# ─── Kernels ──────────────────────────────────────────────────────────────────

async def kernels_flow(interaction):
    """My kernels (under /leaderboard and in /play), after a defer: your total, where it came from,
    this week's allowance, and how to earn more."""
    try:
        k = await api.get('/api/internal/kernels', **discord_identity(interaction))
    except Exception as e:
        await reply_failure(interaction, e, 'play kernels', 'Kernel lookup failed ({status}).')
        return
    await interaction.followup.send(embed=embeds.kernels_embed(k), ephemeral=True)


def kernels_button():
    """My kernels: its screen, or a message of its own while there isn't one."""
    return menu.button('My kernels', menu.to('kernels')) if menu.known('kernels') else PlayButton('kernels')


class PlayButton(discord.ui.DynamicItem[discord.ui.Button], template=r'play:(?P<what>trivia|bingo|kernels)'):
    """My kernels under /leaderboard; trivia and the bingo card on messages from before the menus."""
    def __init__(self, what):
        super().__init__(discord.ui.Button(label={'trivia': 'Trivia', 'bingo': 'Bingo card', 'kernels': 'My kernels'}[what],
                                           style=discord.ButtonStyle.secondary, custom_id=f'play:{what}'))
        self.what = what

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['what'])

    async def callback(self, interaction: discord.Interaction):
        if menu.known(self.what):
            await menu.press(interaction, menu.to(self.what))
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        await kernels_flow(interaction)


V, T = challenges, tournaments

challenge_group = app_commands.Group(name='challenge', description='Challenge members: start one, yours and the club\'s, '
                                     'who to challenge')
tournament_group = app_commands.Group(name='tournament', description='Tournaments for 3 or more: start one, yours and '
                                      'the club\'s')


@challenge_group.command(name='start', description='Challenge members: one game, a random one, or a gauntlet')
@app_commands.describe(
    game='The game: one, 🎲 a random one, or a 🧩 gauntlet of several',
    opponent='Who you challenge', opponent2='Another player', opponent3='Another player',
    stake='Kernels each player puts in the pot (0 = for bragging rights)',
    seats='Open seats anyone in the club can take',
    questions='Questions in each game, 1–10 (Higher or lower is one run)',
    games='Gauntlet: how many games, 2–6 (random, or pick them after)',
    closes='When it closes (default: tonight)',
    scores='Show scores as each player finishes, or only once everyone has',
    club_visible='The club can see it and back players (default: yes)',
    post='Post it in the channel (default: yes, unless you said Never to sharing challenges)')
@app_commands.rename(club_visible='club')
@app_commands.choices(game=V.VERSUS_GAMES, closes=V.DEADLINES, scores=V.REVEALS)
async def challenge_start(interaction: discord.Interaction, game: app_commands.Choice[str],
                          opponent: discord.Member = None, opponent2: discord.Member = None,
                          opponent3: discord.Member = None, stake: app_commands.Range[int, 0, 50] = None,
                          seats: app_commands.Range[int, 0, 6] = None, questions: app_commands.Range[int, 1, 10] = None,
                          games: app_commands.Range[int, 2, 6] = None, closes: app_commands.Choice[str] = None,
                          scores: app_commands.Choice[str] = None, club_visible: bool = None, post: bool = None):
    await interaction.response.defer(ephemeral=True, thinking=True)
    await V.versus_flow(interaction, game.value, [opponent, opponent2, opponent3], stake, seats, questions,
                        closes.value if closes else None, scores.value if scores else None, club_visible, post, games)


@challenge_group.command(name='list', description="Your challenges and tournaments, or the club's open ones")
@app_commands.describe(which="Yours (default) or the club's open ones")
@app_commands.choices(which=V.LISTS)
async def challenge_list(interaction: discord.Interaction, which: app_commands.Choice[str] = None):
    await interaction.response.defer(ephemeral=True, thinking=True)
    await V.list_flow(interaction, which.value if which else 'mine')


@tournament_group.command(name='start', description='A tournament for 3 or more: double elimination, or round robin + a final')
@app_commands.describe(
    fmt='Double elimination (3–16 players) or round robin + a final (3–6)',
    game='The game every match plays: one, 🎲 random (drawn for each match), or a 🧩 gauntlet',
    player='Who you invite', player2='Another player', player3='Another player', player4='Another player',
    player5='Another player',
    entry='Kernels each player puts in the prize pot (0 = for bragging rights)',
    seats='Open seats anyone in the club can take',
    questions='Questions in each game, 1–10 (Higher or lower is one run)',
    games='Gauntlet: how many games, 2–6',
    closes='When entries close (default: tonight)',
    match_time='How long each match stays open (default: a day)',
    prizes='Winner takes all, or 60 / 30 / 10',
    scores="Show each match's scores as each player finishes, or only once both have",
    club_visible='The club can see it and back players (default: yes)',
    post='Post it in the channel (default: yes, unless you said Never to sharing challenges)')
@app_commands.rename(fmt='format', club_visible='club')
@app_commands.choices(fmt=T.TOURNAMENT_FORMATS, game=V.VERSUS_GAMES, closes=V.DEADLINES,
                      match_time=T.TOURNAMENT_MATCH_TIMES, prizes=T.TOURNAMENT_PAYOUTS, scores=V.REVEALS)
async def tournament_start(interaction: discord.Interaction, fmt: app_commands.Choice[str],
                           game: app_commands.Choice[str] = None, player: discord.Member = None,
                           player2: discord.Member = None, player3: discord.Member = None,
                           player4: discord.Member = None, player5: discord.Member = None,
                           entry: app_commands.Range[int, 0, 50] = None, seats: app_commands.Range[int, 0, 8] = None,
                           questions: app_commands.Range[int, 1, 10] = None, games: app_commands.Range[int, 2, 6] = None,
                           closes: app_commands.Choice[str] = None, match_time: app_commands.Choice[str] = None,
                           prizes: app_commands.Choice[str] = None, scores: app_commands.Choice[str] = None,
                           club_visible: bool = None, post: bool = None):
    await interaction.response.defer(ephemeral=True, thinking=True)
    await T.tournament_flow(interaction, fmt.value, game.value if game else None,
                            [player, player2, player3, player4, player5], entry, seats, questions, games,
                            closes.value if closes else None, match_time.value if match_time else None,
                            prizes.value if prizes else None, scores.value if scores else None, club_visible, post)


@tournament_group.command(name='list', description="Your tournaments, or the club's open and running ones")
@app_commands.describe(which="Yours (default) or the club's open ones")
@app_commands.choices(which=V.LISTS)
async def tournament_list(interaction: discord.Interaction, which: app_commands.Choice[str] = None):
    await interaction.response.defer(ephemeral=True, thinking=True)
    await V.list_flow(interaction, which.value if which else 'mine', tournaments_only=True)


client.tree.add_command(challenge_group)
client.tree.add_command(tournament_group)


# ─── Game posts in #movies (R14) ───────────────────────────────────────────────
# The backend decides what's due (game_posts.py: the question of the day, the
# month's card, wins — each Never / Ask first / Always in Club settings); this
# posts what's approved, and gives admins Post / Skip / change buttons in a DM.

def game_post_message(post):
    """(embed, view) for a game post in #movies."""
    if post['kind'] == 'trivia':
        return (embeds.trivia_embed(post['question'], post.get('yesterday'), title='Question of the day'),
                trivia_view(post['question']))
    if post['kind'] == 'bingo_card':
        return embeds.bingo_card_post_embed(post), None
    return embeds.bingo_win_embed(post), None


@tasks.loop(minutes=1)
async def games_loop():
    """Each connected club's posts, in its own server: the games', and what's on tonight and milestones (front_desk.py)."""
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
            try:
                embed, view = game_post_message(post)
                msg = await send_once(('game', post['id']), lambda: channel.send(
                    embed=embed, view=view, allowed_mentions=threads.NO_PINGS))
                await api.post('/api/internal/games/posted', {'post_id': post['id'], 'message_id': str(msg.id)})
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
    return view


async def send_review(user, discord_user_id, post_id):
    """DM an admin a waiting game post exactly as it'll look, with the buttons."""
    try:
        post = await api.get(f'/api/internal/games/post/{post_id}', discord_user_id=str(discord_user_id))
    except Exception as e:
        print(f'review {post_id}: {e}')
        return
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
