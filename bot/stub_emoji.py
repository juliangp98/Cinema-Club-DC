"""What the bot reacts with on a post about a film someone watched. Change an emoji here
and nowhere else. Discord takes each emoji once per message, so a theatre can only be
spelled out if its letters are all different (tests/bot/test_bot_stubs.py checks every mix).
"""
TICKET, HOME = '🎟️', '🏠'                       # also what people tap: at a theatre, at home
MIDNIGHT, FIRST = '🌙', '🥇'                    # a midnight show; first in the club to see it

# By the start of the theatre's slug (cities.json)
THEATRES = {
    'afi': ('🇦', '🇫', '🇮'), 'suns': ('☀️',), 'nga': ('🖼️',), 'alamo': ('🤠',), 'regal': ('👑',),
    'angelika': ('👼',), 'avalon': ('🗡️',), 'smi': ('🚀',), 'amc': ('🇦', '🇲', '🇨'),
}
FORMATS = {'70mm': ('7️⃣', '0️⃣'), '35mm': ('3️⃣', '5️⃣'), '16mm': ('1️⃣', '6️⃣'), '3D': ('🕶️',)}

OURS = {TICKET, HOME, MIDNIGHT, FIRST, *(e for es in (*THEATRES.values(), *FORMATS.values()) for e in es)}


def plain(emoji):
    """Discord sometimes leaves off the mark that asks for the color version."""
    return str(emoji).replace('\ufe0f', '')


def of(facts):
    """The reactions for what's known (stubs.facts on the backend), in order."""
    if not facts:
        return []
    if facts['ask']:
        return [TICKET, HOME]
    if facts['place'] == 'home':
        return [HOME]
    slug = facts['theatre'] or ''
    where = next((es for start, es in THEATRES.items() if slug == start or slug.startswith(start + '-')), ())
    return [TICKET, *where, *FORMATS.get(facts['format'], ()), *([MIDNIGHT] if facts['midnight'] else []),
            *([FIRST] if facts['first'] else [])]


def meaning(emoji):
    """What tapping it says: 'theatre' | 'home' | None."""
    return {plain(TICKET): 'theatre', plain(HOME): 'home'}.get(plain(emoji))
