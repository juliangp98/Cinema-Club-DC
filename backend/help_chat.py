"""@CinemaBot asked how something here works: "how does bingo work", "what's a stub", "stop dming me". What it answers from is the Help
guide (help_ai.py), and nothing else: the bot says it in its own voice (bot/how_to.py), or, with no AI to be had, in the guide's words.

`about` decides what's asked without the AI's help, like chat_stats.asks: an outside service reads each message, out of a daily
allowance everything here shares. Most of what people say to it is about films, and has the same words in it: "how does the ending
work", "what's the best movie about bingo". Only these rules start a help answer. The AI was once let to say so too, for one they'd missed, and
it said so of "what's your favorite movie". Missing one is nothing much (the bot tells them about /help); taking talk for one is the bot stuck.
So it may only say the opposite: that what these took isn't one (how_to.TALK), and then it's talk.
"""
import re

import chat_stats
import game_switches
import help_ai

TOPICS = 3
SAID = 420                       # characters of a topic that has no short answer of its own

# What's only ever ours, and what a film can be about too.
OURS = (r"(?:month|year)'?s card|cinema ?club|screening notes?|the feed|club page|who (?:can see|sees)|"
        r"tell (?:you|u|the bot|cinema ?bot) what i(?:'?ve)? (?:saw|see|seen|watched)|(?:people|say) i'?m going|for you|not into|bingo|kernels?|popcorn number|stubs?|rsvp\w*|"
        r"check(?:ed|ing|s)?[- ]?ins?|leader ?boards?|mile ?stones?|digest|watch ?lists?|tournaments?|question of the day|emoji plots?|closest without|play closest|does closest|four reels|"
        r"deep cuts|trailblazers?")
PERHAPS = (r"polls?|ballots?|gauntlets?|duels?|trivia|quiz(?:zes)?|puzzles?|higher or lower|filmlinkd|diary|accounts?|profiles?|settings?|privacy|"
           r"notifications?|notifs?|alerts?|dms?|dming|pings?|pinging|emails?|reactions?|genres?|recaps?|the site|website|sign ?up|commands?|organizers?|admins?|"
           r"marquee|the grid|showtimes|mute|share (?:my |a |the )?(?:how i did|results?|scores?)")
# …and what's plain English besides: only in a question about how to
COMMON = (r"letterboxd|the bot|cinema ?bot|votes?|votings?|predictions?|challenges?|challenged|challenging|games?|keys?|private|messag(?:es?|ing)|emojis?|react(?:ed)?|quot(?:es?|ing)|stats?|clubs?|"
          r"members?|my friends?|a friend|with friends|invit\w*|bots?|discord|server|channel|my names?|names? (?:out|off)|ratings?|taste|cards?|(?:sign|log) ?in|timeline|"
          r"threads?|tours?|plans?|tickets?|post(?:s|ed|ing)?(?! credits?)|points|records?|streaks?|bets?|squares?")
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
# …said the way people ask how to: not "did you watch the game", nor "who posted that"
HOW_TO = re.compile(rf"^{HELLO}(?:how (?:do|does|can|is|are|come|often|many|long)|where(?:'s| is| are| do| can| did)|what(?:'s|s| is| are| do| does| happens| counts| \w+ (?:do|does|can) (?:you|i|we))|when(?:'s| is| do| does)|"
                    rf"why (?:did|do|does|are|is|won'?t|can'?t|isn'?t) (?:you|u|the bot|my|i|it)|who (?:can|sees|gets|picks|decides)|(?:can|could|may|do|does|am|will) (?:i|we|my|other|people|anyone|"
                    rf"someone|somebody|everyone|guests?|members|others|it|the)|can (?:you|u) (?:stop|turn|remove|hide|mute|add|import)|(?:is|are) there (?:a|any)|{STOP}|explain|help (?:me )?with|"
                    rf"i (?:don'?t|do not|can'?t) )\b|{YOU_DID}")
# "what's a puzzle", "the rules of trivia": that and nothing else
JUST_THAT = re.compile(rf"{HELLO}(?:(?:(?:what|where|when|which)(?:'s|s| is| are| does| do)?|wtf(?:'s|s| is| are)?|explain|tell me about|help(?: me)?(?: with)?|(?:the )?rules (?:of|for)|"
                       rf"how(?:'s| is| are| do| does)?|(?:i )?(?:don'?t|do not) (?:get|understand)|confused about) )(?:(?:the|a|an|this|the club's|your|our|today's|these|those) )*(?:\w+ )?"
                       rf"(?:{PERHAPS}|{COMMON})(?: \w+)?(?: (?:thing|work|for|mean|about|stuff|are there))*")
# "is voting anonymous", "does letterboxd count"
IS_IT = re.compile(rf"{HELLO}(?:is|are|does|do) (?:the |my )?(?:letterboxd|voting|{PERHAPS}) \w+(?: \w+)?")
# "bingo?", "trivia rules": its name, and that's all. ("trivia sucks" is an opinion.)
BY_NAME = re.compile(rf"(?:the )?(?:{OURS}|{PERHAPS})(?: (?:rules?|help|card|cards|how|info))?")
IT_WORKS = re.compile(rf"\bhow (?:does|do|is|are|did) [^.!?]*\b(?:{PERHAPS}|{COMMON})\b[^.!?]*\b(?:work|scored|ranked|counted|picked|chosen)\b(?! (?:in|on) (?!discord|here|dms?\b|this|the (?:club|site|bot)))")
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
    (r"(?:is|are) (?:this|it|that|these|my (?:answers?|menus?)) private", 'answers-start'),
    (r"what(?:'s|s| is) (?:this|the|your) (?:server|club|site|website)(?:'?s)?(?: (?:for|about))?", 'about'))]
# "how does this work?", said of what the bot just posted or explained: that, and nothing longer or looser. ("why are you like this" is only talk.)
IT = r"(?:this|that|it|these|those|them|one|this (?:thing|game|one)|that (?:thing|game|one)|mine)"
THIS = re.compile(rf"{HELLO}(?:how (?:do|does|did|would|is) {IT}(?: even| actually)? (?:work|supposed to work|go)|how(?:'s| is) {IT} work|(?:what|wtf)(?:'s|s| is| are) (?:this|that|these|those)(?: for| thing| about)?|"
                  rf"what (?:do|does) (?:{IT}|the buttons?) (?:do|mean)|how (?:do|can|would) (?:i|we|you|u|one) (?:play|do|join|use|enter|win|get|see|answer|start|vote|open|stop|change|fill|turn off)(?: more| another)?(?: {IT})?(?: in| on| off| out)?|"
                  rf"what (?:do|can|would|will) (?:i|we) (?:win|get)(?: more| another)?(?: {IT})?|why (?:did|do|are) (?:you|u) post(?:ing|ed)? {IT}|where (?:is|are|do i (?:find|see|get)|can i (?:find|see|get)) {IT}|"
                  rf"who (?:can|gets to) (?:play|join|see|do|answer) {IT}|explain {IT}|help (?:me )?with {IT})")
# Talk that has our words in it: about the bot itself, or a roast, or somebody's taste
BANTER = re.compile(rf"^{HELLO}why (?:do|did|don'?t|didn'?t|would|wouldn'?t) (?:you|u) (?:\w+ ){{0,2}}?(?:list|rank|pick|name|choose|hate|love|like|think)\b(?!.*\b(?:my|our|the club)\b)|^what an? |^{HELLO}(?:are|were|r) (?:you|u)\b(?!.*\b(?:count|track|read|post|free))|\broast\b(?!s)(?<!how do i roast)|\b(?:good|bad|better|best|worst|terrible|awful|great|no|shit|trash) taste\b|"
                    rf"^{HELLO}(?:please |pls )?stop(?: it| that| this| talking| please)?$|\b(?:saying|said) (?:that|this|it)\b|\b(?:your|me on|saying on|say on) letterboxd\b|\bhear me\b|\bdo (?:you|u) have (?:any )?(?:friends|feelings|a (?:name|life|job))\b")
ABOUT_FILMS = ('film see seen saw watch star start play day everyone everything still line reviews story who said it new make made need wrong before after end ending '
               'want favorite best know popcorn top close life different run good look rate four five going go night last name year come people')      # a topic's words that a film can be about too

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
    if on in help_ai.guide()['topics'] and THIS.fullmatch(low) and not _is_there(f'{OURS}|{PERHAPS}|{COMMON}', low):
        return [on]
    if BANTER.search(low):
        return []
    if ITSELF.fullmatch(low):
        return ['bot']
    if straight := next((topic for rx, topic in ASKED_STRAIGHT if rx.fullmatch(low)), None):
        return [straight]
    found = help_ai.ranked(low)
    if not found or A_FILM.search(low):
        return []
    if BY_NAME.fullmatch(low):
        return _close(found)
    if not A_QUESTION.search(low):                                # (a puzzle that said no is a question, whatever they call it)
        return _close(found) if _is_there(f'{OURS}|{PERHAPS}|{COMMON}', low) and _asked_like(low, found[0][1]) and re.match(r'(?:my|i|the|you)\b', low) else []
    seen = chat_stats.asks(low)                                   # "how many films have I seen" isn't, whatever else is in it
    ours = _names_ours(low) and (not seen or re.search(r"\bkernels?\b|\b(?:how (?:does|do|is|are)|why (?:am|is|are))\b|^can i (?:\w+ )?(?:ask|tell)\b|^who (?:can )?sees?\b", low))
    if ours or (not seen or re.match(r'(?:who|what|how) (?:can|do i) |can i (?:\w+ )?(?:ask|tell) ', low)) and (
            _is_there(PERHAPS, low) and TO_DO.search(low) or _is_there(COMMON, low) and HOW_TO.search(low) and TO_DO.search(low) or JUST_THAT.fullmatch(low) or IS_IT.fullmatch(low) or IT_WORKS.search(low)
            or _asked_like(low, found[0][1])):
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
    """Whether it's asked much as the guide does: with two of the topic's words, one that isn't also about films, in something they want
    to do; or with three. (One word alone is anybody's: "do you ever sleep".)"""
    said = set(help_ai.words(low))
    title, shared = set(help_ai.words(help_ai.guide()['topics'][tid]['q'])), _shared(said, tid)
    return bool(_telling(said, tid) and (TO_DO.search(low) and len(shared) >= 2 or len(shared) >= 3)
                or len(shared & title) >= max(2, .75 * len(title)))


def about(text, group=None, on=None, before=None):
    """{topics: [{id, q, a}] the guide's, the likeliest one whole (two, if they ask about two things) and the others in short, said: that one
    in short (its `says` in help.json, the bot's own words for it, or else how the topic starts), and `off`: the game's name, if it's one the
    club has turned off}, or None when that's not what they're asking. `before`: what they'd said just before, when this goes with it."""
    ids = asks(text, on) or asks(before, on)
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
