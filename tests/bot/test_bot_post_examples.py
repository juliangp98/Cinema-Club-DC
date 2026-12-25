"""See one, on Club settings → What the bot posts: small drawn posts with made-up people (frontend/src/botPostExamples.json).
They say what the bot would, word for word: each is made here from its own code, so a post that reads differently one day fails
this until its example does too. (UPDATE_EXAMPLES=1 writes them again.)"""
import asyncio
import json
import os
import re
from pathlib import Path

FILE = Path(__file__).parents[2] / 'frontend/src/botPostExamples.json'
AT = {'theatre': 'AFI', 'format_label': None, 'note': None, 'open': True, 'minutes': None, 'going': [], 'going_more': 0, 'maybe': [], 'maybe_more': 0, 'watch': [], 'watch_more': 0}
SQUARES = [('film', 'On film', 'Seen on 35mm, 16mm or 70mm'), ('long', 'Long one', 'Two and a half hours or more'), ('pre1960', 'Before 1960', 'A film from before 1960'),
           ('together', 'With somebody', 'Somebody else from the club was there')]


def said(text):
    """A post's words without Discord's marks: a link is its text, and bold stays, for the page to draw."""
    return re.sub(r'\\([.\-*_#])', r'\1', re.sub(r'\[([^\]]+)\]\(<?https?:[^)]*\)', r'\1', re.sub(r'<a?:\w+:\d+>\s*', '', text or ''))).strip()


def of(embed, view=None, posters=(), picture=None):
    lines = [said(embed.description), *(f'**{said(f.name)}**\n{said(f.value)}' for f in embed.fields)]
    buttons = [[b.label, b.style.name] for b in (getattr(b, 'item', b) for b in (view.children if view else []))]
    out = {'title': said(embed.title) or None, 'lines': '\n'.join(x for x in lines if x).splitlines(), 'buttons': buttons, 'posters': list(posters), 'picture': picture,
           'foot': said(embed.footer.text) if embed.footer and 'http' not in (embed.footer.text or '') else None}
    return {k: v for k, v in out.items() if v}


async def examples():
    import bingo
    import embeds
    import people_embeds
    import wording
    from features import front_desk, games, threads
    shows = [{**AT, 'showtime_id': 1, 'title': 'Metropolitan', 'start_time': '2031-06-18T19:15', 'format_label': '35mm', 'going': ['Ana', 'Ben'], 'maybe': ['Dee']},
             {**AT, 'showtime_id': 2, 'title': 'Candyman', 'start_time': '2031-06-18T22:00', 'theatre': 'Suns', 'watch': ['Cam']}]
    question = {'id': 1, 'prompt': 'Which of these came out first?', 'options': ['Jaws', 'Alien', 'Rocky', 'Halloween'], 'difficulty': 'easy', 'kernels': 1, 'kind': 'year'}
    drop = {'theatre_color': None, 'payload': {'theatre_name': 'AFI Silver', 'theatre_slug': 'afi', 'new_showtime_count': 14, 'date_min': '2031-07-04', 'date_max': '2031-07-17', 'on_film': 6,
                                                'movie_summaries': [{'title': 'Phantom Thread', 'first_showtime': '2031-07-04T19:00', 'showtime_count': 4},
                                                                    {'title': 'The Red Shoes', 'first_showtime': '2031-07-06T15:00', 'showtime_count': 1}]}}
    month = {'title': 'December', 'films': 31, 'together': 9, 'lines': [['Most films', 'Ana, 11'], ['Oldest', 'Sunrise, 1927'], ['New keys', 'Ben, Suns']]}
    digest = {'group_name': 'Matinee Club', 'whos_going': [{'title': 'Metropolitan', 'start_time': '2031-06-20T19:15', 'theatre': 'AFI', 'format_label': '35mm', 'going': ['Ana', 'Ben']}],
              'plans': [{'title': 'The Red Shoes', 'start_time': '2031-06-22T15:00', 'theatre': 'AFI', 'wanters': ['Cam', 'Dee'], 'showtime_id': 3}],
              'sections': [{'key': 'on-film', 'title': 'On film', 'more': 3, 'path': '/browse?when=week&shelf=on-film', 'rows': [
                  {'title': 'Sunrise', 'start_time': '2031-06-21T17:00', 'theatre': 'Suns', 'format_label': '35mm', 'note': '1927'}]}],
              'watchlist': [], 'open_polls': [], 'recap': {}}
    return {
        'tonight_post': of(embeds.tonight_embed(shows), front_desk.tonight_view(shows), ['Metropolitan', 'Candyman']),
        'trivia_post': of(embeds.trivia_embed(question, posted=True), games.trivia_view(question)),
        'announce_theatres': of(embeds.drop_embed(drop), posters=['Phantom Thread', 'The Red Shoes']),
        'milestones_post': of(embeds.milestones_embed([{'what': 'films', 'name': 'Ben', 'n': 25, 'year': None, 'film': 'Phantom Thread', 'at': 'AFI'},
                                                       {'what': 'key', 'theatre': 'Suns', 'people': [['Dee', 6], ['Ana', 5]]}])),
        'stats_post': of(people_embeds.stat_embed({'number': '8', 'unit': 'weeks', 'text': 'Dee has been to the movies eight weeks in a row.', 'film': None, 'picture': {}})),
        'bingo_wins_post': of(embeds.bingo_win_embed({'name': 'Cam', 'which': 'line', 'first': True, 'month_label': 'December', 'square': 'On film', 'kernels': bingo.LINE_KERNELS}), games.my_card(), picture='bingo'),
        'digest_enabled': of(embeds.digest_message(digest)[1], threads.digest_view(digest['plans']), ['Metropolitan', 'The Red Shoes']),
        'recap_post': {'lines': [wording.month(month)], 'picture': 'month'},
        'bingo_card_post': of(embeds.bingo_card_post_embed({'month_label': 'December', 'rules': {'line': bingo.LINE_KERNELS, 'full': bingo.FULL_KERNELS},
                                                             'squares': [{'label': label, 'hint': hint} for _, label, hint in SQUARES]}), games.my_card(), picture='bingo'),
    }


def test_they_say_what_the_bot_would():
    import bot  # noqa: F401 — loads its modules
    made = asyncio.run(examples())
    if os.environ.get('UPDATE_EXAMPLES'):
        kept = json.loads(FILE.read_text()) if FILE.exists() else {}
        FILE.write_text(json.dumps({**{'quote_replies': kept.get('quote_replies')}, **made}, ensure_ascii=False, indent=1) + '\n')
    there = json.loads(FILE.read_text())
    assert {k: v for k, v in there.items() if k != 'quote_replies'} == made
