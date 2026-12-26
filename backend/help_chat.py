"""@CinemaBot asked how something here works: "how does bingo work", "what's a stub", "stop dming me". What it answers from is the Help
guide (help_ai.py), and nothing else: the bot says it in its own voice (bot/how_to.py), or, with no AI to be had, in the guide's words.

`about` decides what's asked without the AI's help, like chat_stats.asks: an outside service reads each message, out of a daily
allowance everything here shares. Most of what people say to it is about films, and has the same words in it: "how does the ending
work", "what's the best movie about bingo". Missing one costs a worse answer (the bot is told to send them to /help); taking a film for
one of ours costs a dull one, so it's told what to do about that too.
"""
import re

import chat_stats
import game_switches
import help_ai

TOPICS = 3
SAID = 420                       # characters of a topic that has no short answer of its own

# What's only ever ours, and what a film can be about too.
OURS = (r"(?:month|year)'?s card|the bot|cinema ?bot|cinema ?club|screening notes?|the feed|club page|who (?:can see|sees)|"
        r"tell (?:you|u|the bot|cinema ?bot) what i(?:'?ve)? (?:saw|see|seen|watched)|for you|not into|bingo|kernels?|popcorn number|stubs?|rsvp\w*|"
        r"check(?:ed|ing|s)?[- ]?ins?|leader ?boards?|mile ?stones?|digest|watch ?lists?|tournaments?|question of the day|emoji plots?|closest without|four reels|"
        r"deep cuts|trailblazers?")
PERHAPS = (r"polls?|ballots?|votes?|votings?|predictions?|challenges?|challenged|challenging|gauntlets?|duels?|trivia|quiz(?:zes)?|puzzles?|games?|higher or lower|keys?|"
           r"letterboxd|filmlinkd|diary|accounts?|profiles?|settings?|privacy|private|notifications?|notifs?|alerts?|messag(?:es?|ing)|dms?|dming|pings?|pinging|emails?|"
           r"emojis?|reactions?|react(?:ed)?|quot(?:es?|ing)|stats?|clubs?|members?|friends?|admins?|organizers?|bots?|commands?|discord|server|channel|my names?|names? (?:out|off)|ratings?|taste|"
           r"genres?|recaps?|cards?|the site|website|(?:sign|log) ?in|sign ?up|marquee|the grid|timeline|threads?|tours?|plans?|tickets?|showtimes|post(?:s|ed|ing)?|points?|records?|roasts?|streaks?")
SOMEBODY = (r"(?:i|we|you|u|me|my|this|the bot|cinema ?bot|people|somebody|someone|anyone|anybody|everyone|others?|other (?:people|members)|members|ppl|"
            r"my friends?|a friend|guests?)")
HELLO = r"(?:(?:so|and|but|ok|okay|hey|yo|hi|hello|wait|um|also|lol) )*"
CAN = r"(?:can|could|may|do|does|did|am|is|are|will|would)"
STOP = r"(?:please |pls )?(?:stop|turn|remove|unsubscribe|quit|hide|mute|unlink|disconnect)"
YOU_DID = (r"\b(?:you|u|bot) (?:didn'?t|did not|won'?t|don'?t|keep|kept|counted|missed)\b"                                      # …or it isn't doing it
           r"|\b(?:isn'?t|not|won'?t|doesn'?t|does not|stopped) (?:work|show|count|sync|load|updat|connect)(?:s|ing|ed|e|ing up)?\b|\b(?:is|are|seems) broken\b")
EXPLAIN = r"explain|tell me about|show me how|help|rules|confused|(?:don'?t|do not) (?:get|understand)|is there|any way|wtf"
A_QUESTION = re.compile(rf"\b(?:how|where|when|why|what|who|which)s?\b|^{HELLO}{CAN}\b|\b(?:{EXPLAIN})\b|^{HELLO}{STOP}\b|\bcan (?:you|i|we)\b|{YOU_DID}")
# "how do I…", "can you…", "stop…": somebody wants to do something, or knows what we do
TO_DO = re.compile(rf"\b(?:how|where|when|why|what|who)\b(?:'s)?(?: \w+){{0,3}} {SOMEBODY}\b|^(?:\w+ ){{0,2}}{CAN} (?:\w+ ){{0,2}}?{SOMEBODY}\b|^{HELLO}(?:{STOP}|explain)\b"
                   rf"|\b(?:show me how|any way to|what happens (?:if|when)|(?:is|are) there|difference between|who (?:picks|decides|sees|gets|makes|writes|chooses|can))\b|{YOU_DID}")
# "what's a puzzle", "the rules of trivia": that and nothing else
JUST_THAT = re.compile(rf"{HELLO}(?:(?:(?:what|who|where|when|which)(?:'s|s| is| are| does| do)?|wtf(?:'s|s| is| are)?|explain|tell me about|help(?: me)?(?: with)?|(?:the )?rules (?:of|for)|"
                       rf"how(?:'s| is| are| do| does)?|(?:i )?(?:don'?t|do not) (?:get|understand)|confused about) )?(?:(?:the|a|an|this|the club's|your|our|today's|these|those) )*(?:\w+ )?"
                       rf"(?:{PERHAPS})(?: \w+)?(?: (?:thing|work|for|mean|about|stuff|are there))*")
IT_WORKS = re.compile(rf"\bhow (?:does|do|is|are|did) [^.!?]*\b(?:{PERHAPS})\b[^.!?]*\b(?:work|scored|ranked|counted|picked|chosen)\b(?! (?:in|on) (?!discord|here|dms?\b|this|the (?:club|site|bot)))")
# …and somebody asking it of us
I_DO = re.compile(rf"\b(?:how|where|when|why|what|who)\b(?:'s)?(?: \w+){{0,3}} (?:i|we|you|u)\b|^{HELLO}{CAN} (?:i|we|you|u)\b|^{HELLO}{STOP}\b|^what (?:does|do) (?:\w+ ){{1,3}}(?:mean|do)$")
# A film to see, or somebody's opinion of one
A_FILM = re.compile(r"\b(?:recommend\w*|recs?\b|(?:did|do|would|does) (?:you|u) (?:think|like|love|hate|feel|prefer)|suggest(?!.*\b(?:puzzle|emoji|plot)\b)|should (?:i|we) (?:see|watch|go|catch)|playing (?:tonight|today|tomorrow|this|at|near|now)|"
                    r"what'?s (?:playing|showing|on(?! (?:the|my|our)\b))|(?:good|worth) (?:to|for|at|seeing|watching)|double feature|tonight|tomorrow|this week(?:end)?|"
                    r"(?:best|worst|favou?rite|greatest|scariest|highest)(?! genres?)\b)")
ITSELF = re.compile(rf"{HELLO}(?:help(?: me)?(?: please| pls)?|what (?:can|do|could) (?:you|u) (?:actually |even |all )?(?:do|help with|know)(?: for (?:me|us))?|"
                    r"what(?: all)? can i (?:ask|do with|use) (?:you|u)(?: for| about| to do)?|what are you(?: for| exactly)?|what is this(?: bot| thing)?|"
                    r"how (?:do|does|can|should) (?:i|we|you|u|one|anyone|the bot|this|this bot|cinema ?bot)(?: even| actually)? (?:use|work|talk to)"
                    r"(?: (?:you|u|this|it|the bot|this bot|this thing))?|(?:list |show )?(?:me )?(?:your |the )?commands|where (?:do|should) i (?:even )?(?:start|begin))")
ASKED_STRAIGHT = [(re.compile(rf"{HELLO}(?:{rx})(?: (?:anyway|here|exactly|even|actually))*"), topic) for rx, topic in (
    (r"who (?:runs|is running|is in charge of|manages) (?:this|it|things|the (?:club|server|site|bot))", 'roles'),
    (r"(?:is|are) (?:this|it|the (?:site|bot|club)|cinema ?club|you)(?: bot| site| club)? free(?: to (?:use|join))?|(?:does|do) (?:this|it|you|the (?:site|bot|club)) cost(?: (?:anything|money))?", 'need-account'),
    (r"what(?:'s|s| is) (?:this|the|your) (?:server|club|site|website)(?:'?s)?(?: (?:for|about))?", 'about'))]
# "how does this work?", said of what the bot just posted or explained
THIS = re.compile(r"\b(?:it|this|that|these|those|them|one|there)\b")
FILM_TALK = re.compile(r"\b(?:films?|movies?|watch\w*|good|bad|worth|long|think|like|love|hate|feel|about|scenes?|actors?|direct\w*|playing)\b")
A_SHORT_ONE = 10                 # words
ABOUT_FILMS = ('film see seen saw watch star start play day everyone everything still line reviews story who said it new make made need wrong before after end ending '
               'want favorite best know popcorn top close life different run good look rate four five going go night last name year')      # a topic's words that a film can be about too

NOT_IN_IT = "not sure about that one, and I'd rather not make it up. `/help` lists everything I do, and an organizer can tell you the rest."

SWITCH = {                       # a topic's game: the club's switch for it (game_switches.py)
    **dict.fromkeys(('bingo', 'others-bingo', 'bingo-win-name'), 'bingo_enabled'), 'trivia': 'trivia_enabled', 'trivia-films': 'trivia_enabled',
    **dict.fromkeys(('daily-puzzle', 'should-count'), 'puzzle_enabled'),
    **dict.fromkeys(('challenges', 'tournaments', 'start-tournament', 'who-to-challenge'), 'challenges_enabled')}


def _is_there(which, low):
    return re.search(rf'(?<!\w)(?:{which})(?!\w)', low)


def _names_ours(low):
    """…something that's only ever ours: by its name, or the emoji it goes by (help.json's `same` has those)."""
    return _is_there(OURS, low) or any(sign in low for sign in help_ai.guide()['same'] if not re.search(r'\w', sign))


def asks(text, on=None):
    """What a message asks about, if it's how something here works: [topic ids], the likeliest first, or []. `on`: the topic of what the
    bot just posted, or explained, for somebody who says "this"."""
    low = re.sub(r'\s+', ' ', (text or '').lower().replace('’', "'")).strip(" ?!.,")
    if not low:
        return []
    short = len(low.split()) <= A_SHORT_ONE
    if on in help_ai.guide()['topics'] and short and A_QUESTION.search(low) and not _is_there(f'{OURS}|{PERHAPS}', low) and not A_FILM.search(low) \
            and not FILM_TALK.search(low) and (THIS.search(low) or re.match(r'(?:and|so|but|ok) ', low)):
        return [on, *(t for t in help_ai.retrieve(low, 1) if t != on)]
    if ITSELF.fullmatch(low):
        return ['bot']
    if straight := next((topic for rx, topic in ASKED_STRAIGHT if rx.fullmatch(low)), None):
        return [straight]
    found = help_ai.ranked(low)
    if not found or A_FILM.search(low):
        return []
    if not A_QUESTION.search(low) and len(low.split()) > 3:       # (a puzzle that said no is a question, whatever they call it)
        return _close(found) if _is_there(f'{OURS}|{PERHAPS}', low) and _asked_like(low, found[0][1]) and re.match(r'(?:my|i|the|you)\b', low) else []
    seen = chat_stats.asks(low)                                   # "how many films have I seen" isn't, whatever else is in it
    ours = _names_ours(low) and (not seen or re.search(r"\bkernels?\b|\b(?:how (?:does|do|is|are)|why (?:am|is|are))\b|^can i (?:\w+ )?(?:ask|tell)\b|^who (?:can )?sees?\b", low))
    if ours or (not seen or re.match(r'(?:who|what|how) (?:can|do i) |can i (?:\w+ )?(?:ask|tell) ', low)) and (
            _is_there(PERHAPS, low) and (TO_DO.search(low) or JUST_THAT.fullmatch(low) or IT_WORKS.search(low)) or _asked_like(low, found[0][1])):
        return _close(found)
    return []


def _close(found):
    """The likeliest topics, and only ones about as likely as the first: a loose match is something else to get wrong."""
    return [tid for score, tid in found[:TOPICS] if score >= found[0][0] / 2]


def _shared(said, tid):
    """The words of theirs that are in a topic's question, or in what else people call it."""
    topic = help_ai.guide()['topics'][tid]
    return said & set(help_ai.words(f"{topic['q']} {topic.get('also', '')}"))


def _telling(said, tid):
    """…without the ones a film can be about too."""
    return _shared(said, tid) - set(help_ai.words(ABOUT_FILMS))


def _asked_like(low, tid):
    """Whether it's asked much as the guide does: with a word of the topic's that isn't also about films, by somebody who isn't talking
    about one; with two, in something they want to do; or with three."""
    said = set(help_ai.words(low))
    title, shared = set(help_ai.words(help_ai.guide()['topics'][tid]['q'])), _shared(said, tid)
    return bool(_telling(said, tid) and (I_DO.search(low) and not FILM_TALK.search(low) or TO_DO.search(low) and len(shared) >= 2 or len(shared) >= 3)
                or len(shared & title) >= max(2, .75 * len(title)))


def about(text, group=None, on=None, sure=False):
    """{topics: [{id, q, a}] the guide's, the likeliest one whole (two, if they ask about two things) and the others in short, said: that one
    in short (its `says` in help.json, the bot's own words for it, or else how the topic starts), and `off`: the game's name, if it's one the
    club has turned off}, or None when that's not what they're asking. `sure`: it is, the AI says so, so it's whatever comes closest. When nothing in the guide does, there are
    no topics, and what's said is where to ask."""
    ids = asks(text, on)
    if not ids and sure:
        found = help_ai.ranked(text)
        ids = _close(found) if found and _telling(set(help_ai.words(text)), found[0][1]) else []
        if not ids:
            return {'topics': [], 'said': NOT_IN_IT, 'off': None}
    if not ids:
        return None
    topics = [help_ai.guide()['topics'][tid] for tid in ids]
    short = [t.get('says') or first_of(help_ai.plain(t['a'])) for t in topics]
    asked = set(help_ai.words(text))
    whole = [not n or bool(_telling(asked, t['id']) - _telling(asked, ids[0])) for n, t in enumerate(topics)]
    out = [{'id': t['id'], 'q': t['q'], 'a': help_ai.plain(t['a']) if all_of_it else said} for t, said, all_of_it in zip(topics, short, whole)]
    switch = SWITCH.get(ids[0])
    off = group is not None and switch and not getattr(group, switch)
    return {'topics': out, 'said': short[0], 'off': game_switches.COLUMNS[switch][0] if off else None}


def first_of(answer, room=SAID):
    """The sentences an answer starts with, as many as fit."""
    out = ''
    for sentence in re.split(r'(?<=[.!?…”)]) (?=[A-Z“(/])', answer):
        if out and len(out) + 1 + len(sentence) > room:
            break
        out = f'{out} {sentence}'.strip()
    return out
