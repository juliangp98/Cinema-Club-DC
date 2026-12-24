"""What an emoji is, in one place: Unicode's own list (emoji-data.txt, version 17), which Python's unicodedata doesn't
have. A puzzle is made of nothing else (emoji_plots.clean), and tests/backend/test_emoji.py counts the ones in our labels.
"""
import re

# Drawn in color as they are, with room at the end for the ones Unicode adds each year.
COLORED = (r'\u231A\u231B\u23E9-\u23EC\u23F0\u23F3\u25FD\u25FE\u2614\u2615\u2648-\u2653\u267F\u2693\u26A1\u26AA\u26AB\u26BD\u26BE\u26C4\u26C5'
           r'\u26CE\u26D4\u26EA\u26F2\u26F3\u26F5\u26FA\u26FD\u2705\u270A\u270B\u2728\u274C\u274E\u2753-\u2755\u2757\u2795-\u2797\u27B0\u27BF'
           r'\u2B1B\u2B1C\u2B50\u2B55\U0001F004\U0001F0CF\U0001F300-\U0001F321\U0001F324-\U0001F393\U0001F396\U0001F397\U0001F399-\U0001F39B'
           r'\U0001F39E-\U0001F3F0\U0001F3F3-\U0001F3F5\U0001F3F7-\U0001F4FD\U0001F4FF-\U0001F53D\U0001F549-\U0001F54E\U0001F550-\U0001F567'
           r'\U0001F56F\U0001F570\U0001F573-\U0001F57A\U0001F587\U0001F58A-\U0001F58D\U0001F590\U0001F595\U0001F596\U0001F5A4\U0001F5A5\U0001F5A8'
           r'\U0001F5B1\U0001F5B2\U0001F5BC\U0001F5C2-\U0001F5C4\U0001F5D1-\U0001F5D3\U0001F5DC-\U0001F5DE\U0001F5E1\U0001F5E3\U0001F5E8'
           r'\U0001F5EF\U0001F5F3\U0001F5FA-\U0001F64F\U0001F680-\U0001F6C5\U0001F6CB-\U0001F6D2\U0001F6D5-\U0001F6E5\U0001F6E9\U0001F6EB-\U0001F6F0'
           r'\U0001F6F3-\U0001F6FF\U0001F7E0-\U0001F7EB\U0001F7F0\U0001F90C-\U0001F93A\U0001F93C-\U0001F945\U0001F947-\U0001F9FF\U0001FA70-\U0001FAFF')
# Older signs, in color with the mark after them (FE0F) and plain text without it.
MARKED = (r'\u203C\u2049\u2194-\u2199\u21A9\u21AA\u2328\u23CF\u23ED-\u23EF\u23F1\u23F2\u23F8-\u23FA\u25AA\u25AB\u25B6\u25C0\u25FB\u25FC\u2600-\u2604'
          r'\u260E\u2611\u2618\u261D\u2620\u2622\u2623\u2626\u262A\u262E\u262F\u2638-\u263A\u2640\u2642\u265F\u2660\u2663\u2665\u2666\u2668\u267B\u267E'
          r'\u2692\u2694-\u2697\u2699\u269B\u269C\u26A0\u26A7\u26B0\u26B1\u26C8\u26CF\u26D1\u26D3\u26E9\u26F0\u26F1\u26F4\u26F7-\u26F9\u2702\u2708\u2709'
          r'\u270C\u270D\u270F\u2712\u2714\u2716\u271D\u2721\u2733\u2734\u2744\u2747\u2763\u2764\u27A1\u2934\u2935\u2B05-\u2B07\u3030\u303D')
# Letters and words in a circle or a box, and the letters flags are made of, the same two ways: emojis, but ones that spell.
SPELLING, SPELLING_MARKED = r'\U0001F170-\U0001F251', r'\u00A9\u00AE\u2122\u2139\u24C2\u3297\u3299'
A = 0x1F1E6                          # the first of the 26 letters that flags are written with, two to a flag
# The flags there are: a first letter, then every second one that goes with it. Any other two are drawn as letters.
FLAGS = {a + b for a, *rest in ('ACDEFGILMOQRSTUWXZ BABDEFGHIJLMNOQRSTVWYZ CACDFGHIKLMNOPQRUVWXYZ DEGJKMOZ EACEGHRSTU FIJKMOR GABDEFGHILMNPQRSTUWY '
         'HKMNRTU ICDELMNOQRST JEMOP KEGHIMNPRWYZ LABCIKRSTUVY MACDEFGHKLMNOPQRSTUVWXYZ NACEFGILOPRUZ OM PAEFGHKLMNRSTWY QA REOSUW '
         'SABCDEGHIJKLMNORSTVXYZ TACDFGHJKLMNORTVWZ UAGMNSYZ VACEGINU WFS XK YET ZAMW').split() for b in rest}

ANY = re.compile(fr'[{COLORED}{SPELLING}]|[{MARKED}{SPELLING_MARKED}]\uFE0F')                                # one, wherever it is
_TONE = r'[\U0001F3FB-\U0001F3FF]'
_ONE = fr'(?!{_TONE})(?:[{COLORED}]|[{MARKED}])\uFE0F?{_TONE}?'
_WHOLE = re.compile(fr'(?P<flag>[\U0001F1E6-\U0001F1FF]{{2}})|{_ONE}(?:\u200D{_ONE}){{0,3}}')                # a family is four, joined


def only(text):
    """The emojis in a text, each whole (its skin tone, the ones joined into it), and nothing that spells: no letters in boxes, and of
    flags only real ones, never two in a row. An older sign gets its mark if it came without."""
    out, after_flag = [], False
    for found in _WHOLE.finditer(re.sub(fr'([{MARKED}])(?!\uFE0F|{_TONE})', '\\1\uFE0F', text)):
        flag = found['flag']
        if flag and (after_flag or ''.join(chr(ord(c) - A + ord('A')) for c in flag) not in FLAGS):
            continue
        out.append(found[0])
        after_flag = bool(flag)
    return out
