"""Reading a post by Filmlinkd, the Discord bot that says when someone it follows
logs a film on Letterboxd (https://github.com/jimlind/filmlinkd). Always the same
layout, so no AI is involved:

  author       "Dee watched..." or "Dee reviewed...", linked to letterboxd.com/<username>/
  title        "The Third Man (1949)", linked to the entry
  description  **Dec 22** (with the year when it's a while ago; missing when they gave
               no date), then stars (<:s:…>, a half <:h:…>), seen before (<:r:…>) and
               liked (<:l:…>), a rule, then the start of the review. With no date and no
               marks there's no rule either: it's all review

The bot passes the post on as it is; everything about its layout is here.
"""
import re
from datetime import date, timedelta

VERSION = 1            # one more whenever read() learns to read something new: the channel's older posts are gone through again
PROFILE = re.compile(r'^https?://(?:www\.)?letterboxd\.com/([A-Za-z0-9_]{1,60})/?$')
LOGGED = re.compile(r'^(.*?)\s*\b(watched|re-?watched|reviewed|logged)\s*(?:\.\.\.|…)\s*$', re.I)
ENTRY = re.compile(r'^https://(?:www\.)?(?:letterboxd\.com|boxd\.it)/[\w/:-]*$')
TITLE = re.compile(r'^(?::underage:|🔞)?\s*(.+?)\s*\((\d{4})\)\s*$')
DAY = re.compile(r'^\s*\*\*([A-Za-z]{3})[a-z]* (\d{1,2})(?:,? (\d{4}))?\*\*')
RULE = re.compile(r'┈{3,}')
MARK = re.compile(r'<:[shrl]:\d+>')
LINK = re.compile(r'(?<!\\)\[([^\]\n]*)\]\([^)\s]*\)')
STRONG = re.compile(r'(?<!\\)(\*\*|_)(?=\S)(.+?)(?<=\S)(?<!\\)\1')
ESCAPED = re.compile(r'\\([^\w\s]|_)')
MONTHS = ('jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec')


def read(embed, today):
    """{username, name, title, year, watched_on (None: not given), rating (None: no stars),
    liked, rewatch, review, spoilers, link} from {author_name, author_url, title, url, description}, or None when it isn't someone
    logging a film (Filmlinkd answers commands too). `today`: on the club's clock."""
    text = {k: str((embed or {}).get(k) or '') for k in ('author_name', 'author_url', 'title', 'url', 'description')}
    who, film, logged = PROFILE.match(text['author_url'].strip()), TITLE.match(text['title'].strip()), LOGGED.match(text['author_name'].strip())
    if not who or not film or not logged:
        if who:                                            # about someone, but in no layout we know: worth a look (then VERSION)
            print(f"filmlinkd: couldn't read {text['author_name'][:80]!r}, {text['title'][:80]!r}")
        return None
    parts = RULE.split(text['description'], maxsplit=1)
    if len(parts) == 1 and not DAY.match(parts[0]) and not MARK.search(parts[0]):
        parts = ['', parts[0]]
    marks = lambda name: len(re.findall(f'<:{name}:\\d+>', parts[0]))
    return {'username': who[1], 'name': logged[1][:80], 'title': film[1][:200], 'year': int(film[2]), 'watched_on': _day(parts[0], today),
            'rating': min(marks('s') + marks('h') / 2, 5) or None, 'liked': marks('l') > 0,
            'rewatch': marks('r') > 0 or 'rewatched' in logged[2].lower().replace('-', ''),
            'link': text['url'].strip() if ENTRY.match(text['url'].strip()) and len(text['url']) < 300 else None,
            'spoilers': '||' in (parts[1] if len(parts) > 1 else ''),
            'review': _plain(parts[1].replace('||', '')).strip() if len(parts) > 1 else ''}


def _plain(review):
    """What they wrote. Filmlinkd puts italics, bold, quotes and links in Discord's marks, and a backslash before a * they typed."""
    text = LINK.sub(r'\1', re.sub(r'^> ?', '', review, flags=re.M))
    for _ in range(2):                                    # bold in italics
        text = STRONG.sub(r'\2', text)
    return ESCAPED.sub(r'\1', re.sub(r'^(\d+)\\\.', r'\1.', text, flags=re.M))


def _day(text, today):
    m = DAY.match(text)
    if not m or m[1].lower() not in MONTHS:
        return None
    month, day = MONTHS.index(m[1].lower()) + 1, int(m[2])
    try:
        if m[3]:
            return date(int(m[3]), month, day)
        this_year = date(today.year, month, day)
        # No year: the last time it was that day (tomorrow is fine, they may be ahead of us).
        return this_year if this_year <= today + timedelta(days=1) else date(today.year - 1, month, day)
    except ValueError:                                    # Feb 29 of another year
        return None
