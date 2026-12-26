"""What people say back to the bot ("good bot", "clanker", "thanks"), and what it does about it: an emoji, or
now and then a line from a film instead. Change the words, the emoji and the lines here and nowhere else.
When any of it counts as said to the bot is features/chat.py's said_back. None of it goes to the AI.

Two kinds of words. STRONG ones say who they're about ("bad bot", "this bot is so good"), so they count anywhere
in a message. WEAK ones ("nice", "shut up") only count said straight to it, with nothing else in the message:
"nice, what else is on?" is for the chatbot.
"""
import random
import re

# How it takes each: the emoji, the lines, and how often it's a line. The emoji can't be ones that mean something
# on a ticket (stub_emoji.py): people tap those. The lines are from the bot's own quotes (quotes.py).
MOODS = {
    'clanker': (('😤', '🤨', '🤖', '😒'),
                ("These aren't the droids you're looking for.", 'Take your stinking paws off me, you damned dirty ape!'), .35),
    'scold': (('👎', '😢', '💔', '🙄'),
              ("Frankly, my dear, I don't give a damn.", "There's no crying in baseball!"), .25),
    'hush': (('🤐', '😶', '🙄'),
             ("What we've got here is failure to communicate.", "I'll be back."), .25),
    'love': (('❤️', '🥰', '😘'),
             ("Here's looking at you, kid.", 'Did we just become best friends? Yup!'), .35),
    'praise': (('👍', '😎', '❤️', '🙌'),
               ("Here's looking at you, kid.", 'Did we just become best friends? Yup!'), .2),
    'thanks': (('👍', '🫡', '❤️'), (), 0),
    'laugh': (('😎', '😂'), (), 0),
    'night': (('😴', '👋'), ("I'll be back.", 'Hasta la vista, baby.'), .25),
    'sorry': (('❤️', '👍'), (), 0),
}

GOOD = (r'good|great|best|nice(?! try)|amazing|awesome|incredible|excellent|goated|goat|based|smart|funny|hilarious|cool|helpful|cute|'
        r'beautiful|fantastic|brilliant|perfect|wonderful|lovely|elite|legendary|legend|fire|clutch|king|queen|w')
BAD = (r'bad|worst|terrible|awful|stupid|dumb|trash|garbage|useless|horrible|annoying|shit|shitty|crap|crappy|lame|mid|dumbass|ass|'
       r'cringe|evil|rude|(?<!i )mean|wack|pathetic|idiot|idiotic|l')
ONE_MORE = r"(?: (?!and |but |or )[\w']+)?"                   # "good little bot"
SO = (r'(?: (?:so|such|really|actually|pretty|very|just|fucking|fuckin|freaking|too|the|a|an|my|our|kinda|lowkey|honestly|still|always|'
      r"literally|absolutely|definitely|genuinely|truly|not|never|one|of|that))*")     # and no other word: "bot is Heat good" is a question
IS = r"(?:'s| is| isn't| isnt| was| wasn't| you are| you're| ur| youre)?"

STRONG = {
    'clanker': r'clank(?:er|a)',                               # (clankers are also the droids in The Clone Wars)
    'scold': rf"(?:{BAD}){ONE_MORE} bot|nice try bot|bot{IS}{SO} (?:{BAD})|bot(?:'s| is){SO} cooked|bot{SO} (?:sucks|stinks|blows)|"
             r'(?:hate|fuck|screw|unplug|delete|ban|fire) (?:this |that |the |you )?bot',
    'love': r'(?:love|adore|luv) (?:this |that |the |our |you |u )?bot|bot i love (?:you|u)|marry me bot',
    'praise': rf'(?:{GOOD}){ONE_MORE} bot|bot{IS}{SO} (?:{GOOD}|cooking)|bot{SO} (?:cooked|ate|rules|rocks|slaps)|let (?:the )?bot cook',
}
WEAK = {
    'sorry': r"sorry|my bad|my apologies|i apologi[sz]e|forgive me",
    'clanker': r'clank(?:er|a)s|rust ?bucket|toaster|tin can|bucket of bolts|scrap metal|skinjob|skynet',
    'hush': r'shut (?:the (?:fuck|hell) )?up|stfu|sh+|hush|be quiet|quiet|stop(?: it| talking)?|enough|(?:nobody|no one|who) asked(?: you)?|'
            r"(?:i )?(?:didn't|didnt) ask(?: you)?|go (?:away|home)",
    'scold': rf'boo+|you suck|fuck you|fuck off|screw you|(?:i )?hate (?:you|u)|shame(?: on you)?|nice try|(?:{BAD})(?: (?:one|joke|take|answer|pick|job))?',
    'love': r"(?:i )?(?:love|luv) (?:you|u|ya)(?: so much| too)?|ily(?:sm)?|marry me",
    'night': r'good ?night|gn|night night|nighty night|sweet dreams|bye(?: bye)?|goodbye|see (?:ya|you|u)(?: later)?|cya',
    'thanks': r'(?:thanks|thank (?:you|u)|thx|ty|tysm|tyvm|cheers)(?: (?:so|very) much| a lot| a ton| a million)?(?: for (?:the|that|your|this)(?: \w+)?)?|'
              r'(?:i )?appreciate (?:it|you|u|that)|much obliged',
    'laugh': r'lo+l|lmf?ao+|rofl|(?:ha){2,}h?|(?:he){2,}h?',
    'praise': rf"(?:{GOOD})(?: (?:one|job|work|boy|girl|answer|pick|call|take|stuff|shit))?|well (?:done|said|played)|(?:i )?love (?:it|this|that)|"
              r"so true|true|facts|exactly|correct|yay|hell yeah|slay|you rock|you rule",
}
# An emoji and nothing else, sent straight to it.
FACES = {'scold': '👎🖕🤮💩', 'love': '❤🥰😍😘🫶', 'praise': '👍👏🔥🙌💯😎🫡', 'laugh': '😂🤣💀😆😹'}

ASLEEP = '😴'                    # what a message to it gets while its AI is off (/quiet)

FILLER = set("""bot robot you u ur your you're youre the a an this that that's thats is it it's its was so such very really actually pretty just too
    lol lmao haha wow omg oh ooh ah ok okay yes yeah yep hey and man dude bro buddy pal little old my our friend again ever what much always as
    i i'm im we guys please pls damn dang fucking fuckin freaking well there one of them for now to me all time""".split())
NOT = re.compile(r"\b(?:not|never|no|ain't|aint|hardly|\w+n't|isnt|wasnt|dont)\b")
ASKS = re.compile(r"^(?:hey |ok |okay |so |but |and )*(?:is|are|was|were|do|does|did|can|could|will|would|should|who|who's|what|what's|when|where|why|how|which|whats|bot (?:is|was|are) (?:that|it|this|they|he|she))\b")
NOT_ASKING = re.compile(r"^(?:bot )?(?:who asked|who's (?:a|my) good |what an? |what the |how (?:dare|rude|sweet|nice|kind|cute|lovely)\b)")


def _words(text):
    """What's said, in plain words: its name is 'bot' however it's written, and no punctuation."""
    text = re.sub(r'https?://\S+|<a?:\w+:\d+>|<[@#][!&]?\d+>', ' ', (text or '').lower().replace('’', "'"))
    text = re.sub(r'@?\s*\bcinema[\s._-]*bot\b', ' bot', text)
    return ' '.join(re.findall(r"[a-z0-9']+", text))


def _found(kinds, words):
    return next(((mood, m) for mood, pattern in kinds.items() if (m := re.search(rf"(?<![\w']){'(?:' + pattern + ')'}(?![\w'])", words))), (None, None))


def heard(text, to_it):
    """What `text` says back to the bot: (which of MOODS, whether that's all it says), or (None, False).
    `to_it`: it's said straight to the bot (a reply, a tag, a DM), so words that could be about anything count."""
    words = _words(text)
    if not words:
        faces = [f for f in FACES if any(c in (text or '') for c in FACES[f])]
        return (faces[0], True) if to_it and len(faces) == 1 else (None, False)
    if ('?' in text or ASKS.match(words)) and not NOT_ASKING.match(words):
        return None, False
    # Stretched words, both ways: "goooood" is good, "baaaad" is bad.
    for said in dict.fromkeys(re.sub(r'(\w)\1{2,}', by, words) for by in (r'\1\1', r'\1')):
        mood, m = _found(STRONG, said)
        weak = False
        if not mood and to_it:
            mood, m = _found(WEAK, said)
            weak = True
        if not mood:
            continue
        both = {'praise': 'scold', 'scold': 'praise', 'love': 'scold'}
        if mood in ('praise', 'scold') and not weak and _found({'x': STRONG[both[mood]]}, said.replace(m[0], ' ', 1))[0]:
            return None, False                                  # "bad bot, no, good bot": who knows
        before = said[:m.start()].split()[-3:]
        if NOT.search(' '.join(before + ([m[0]] if mood in both else []))):
            if mood in ('clanker', 'hush'):                     # "don't stop"
                continue
            mood = both.get(mood, mood)                         # "not a bad bot", "this bot isn't good"
        left = re.sub(r"[\w']*n't\b|\bnot\b|\bnever\b|\bno\b", ' ', said[:m.start()] + ' ' + said[m.end():]).split()
        while left and (more := _found({**STRONG, **WEAK}, ' '.join(left))[1]):       # "good bot, thank you"
            left = (' '.join(left)[:more.start()] + ' ' + ' '.join(left)[more.end():]).split()
        whole = all(w in FILLER for w in left)
        if weak and not whole:
            continue
        return mood, whole
    return None, False


def answer(mood, may_talk=True):
    """(an emoji, None), or now and then (None, a line). `may_talk`: a line is all right here, now."""
    emoji, lines, often = MOODS[mood]
    if may_talk and lines and random.random() < often:
        return None, random.choice(lines)
    return random.choice(emoji), None
