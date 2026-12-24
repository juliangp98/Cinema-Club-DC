"""The cards `/films` shows that no other post uses. (What's on, a film, Find, For you, a
theatre and the random pick are in embeds.py: the digest and the chatbot send those too.)
"""
from datetime import datetime

import discord

import embeds
from embeds import AMBER, SITE_URL
from wording import plain

YOU = {'going': "You're going.", 'maybe': 'You might go.', 'not_going': "You can't make it."}


def _card(title, words, url=None):
    return discord.Embed(title=embeds._short(title), description=words[:4000] or None, colour=AMBER, url=url)


def day_and_time(iso):
    """Fri 12/25, 7:15 PM"""
    return datetime.fromisoformat(iso).strftime('%a %-m/%-d, %-I:%M %p')


def films_embed(connected):
    return _card('Films', "What's playing, any film there is" + (", and what you're going to." if connected else '.'), f'{SITE_URL}/calendar')


def find_embed():
    return _card('Find a film', 'Your picks, one at random, a kind of film, or words from a title, a director or the cast.', f'{SITE_URL}/browse')


def named_embed(words, films):
    return _card(f'Films called “{plain(words)}”', 'Pick one from the list.' if films else f"I don't know a film called **{plain(words)}**. Try fewer words.")


def theatres_embed(theatres, where):
    names = [f"[{t['name']}]({SITE_URL}/theatres/{t['slug']})" for t in theatres]
    return _card(f'Theatres: {where}' if where else 'Our theatres',
                 embeds.fit_lines(names, 3900) or 'None here yet.', f'{SITE_URL}/theatres')


def showing_embed(s, me):
    """One showing: when, where, what you said, and who's going."""
    lines = [', '.join(x for x in (day_and_time(s['start_time']), s['theatre'], s['format_label']) if x)]
    if s['cancelled']:
        lines.append('The theatre cancelled this one.')
    elif s['started']:
        lines.append('This one has started.')
    elif s['off_sale'] or s['sold_out']:
        lines.append('Sold out.' if s['sold_out'] else "It's off sale, so it's probably sold out.")
    if me['status']:
        lines.append(f"**{YOU[me['status']]}**" + (" It's in the channel." if me['said'] and me['said'].get('jump_url') else ''))
    embed = discord.Embed(title=embeds._short(plain(s['title'])), description='\n'.join(lines), colour=embeds.at_theatre(s['theatre_color']),
                          url=f"{SITE_URL}{s['site_path']}")
    for key, label in (('going', 'Going'), ('maybe', 'Maybe')):
        names, more = [plain(p['name']) for p in s[key]], s[f'{key}_more']
        if names or more:
            embed.add_field(name=f'{label} ({len(names) + more})', value=embeds.more_on_site(names[:15], more, max(0, len(names) - 15))[:1024], inline=False)
    if not embed.fields and not s['started'] and not s['cancelled']:
        embed.add_field(name='Going', value='Nobody yet.', inline=False)
    poster = embeds._image_url(s['poster_url'])
    if poster:
        embed.set_thumbnail(url=poster)
    return embed


def plans_embed(plans):
    if not plans:
        return _card('My plans', "Nothing yet. Pick a film, then a showing, and say you're going.", f'{SITE_URL}/me')
    lines = [f"**{plain(p['title'])}**\n{day_and_time(p['start_time'])}, {p['theatre']}" + (' (maybe)' if p['status'] == 'maybe' else '') for p in plans]
    return _card('My plans', embeds.fit_lines(lines, 3900), f'{SITE_URL}/me')
