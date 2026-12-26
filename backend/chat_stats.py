"""What @CinemaBot is told when somebody asks what they, another member or the club have seen: a few true lines for the AI that
answers (bot/features/chat.py). For any other message there's nothing: an outside service reads each one, out of a daily
allowance everything here shares, so `asks` decides without its help.

Who may be told what. In a channel everybody reads the answer, so there's only what the channel may be told, whoever is
asking: asking isn't a yes to showing everybody a film they never posted. In a DM it's all of theirs. Anybody else is there by
the rules of their card (person_cards.py), and where nothing may be said of them, nothing says that either.
"""
import re
from collections import Counter

import club_news
import film_ranks
import letterboxd
import quote_replies
import recaps
import star_gaps
import years
from film_pool import LITTLE
from tidbits import THEIRS_TO_BRING_UP, Look, _nth, both, bounds, facts, figure, pick

WORDS = 150                      # at most, all told
FILMS, LATEST = 2, 5             # that a message names, and of somebody's last ones


# ─── Is that what it's about? ─────────────────────────────────────────────────

SOMEBODY = 'zzname'              # what stands for a member's name, once it's been found
ME, WE = "i|i've|ive|i'd|me|my|mine", r"we|we've|weve|us|our|(?:the |this |our )?club|everyone|everybody|anyone|anybody|any of us|either of us"
ONE = rf"(?:{ME}|{WE}|{SOMEBODY})"
WHO, WHOSE = rf"{ONE}(?: and {ONE})?", rf"(?:my|our|(?:the |this |our )?club's|everyone's|{SOMEBODY}'s)"
SAW = r"(?:seen|see|saw|(?:re-?)?watch(?:ed|ing)?|logged|rated|caught|gone|go|went|been)"
FILM = r"(?:films?|movies?|screenings?|showings?)"
WHEN = r"(?=\s*(?:$|[?.!,]|this|last|so far|right now|in the club|of the club|here|overall))"
ASKS = [re.compile(p) for p in (
    # how many…
    rf"\bhow (?:many (?!people|members|tickets|seats)|(?:much|often)\b(?=[^.!?]*\b(?:{SAW}|gave|give|like)\b))[^.!?]*\b{WHO}\b",
    rf"\bhow many {FILM}(?: so far)? (?:this|last) (?:year|month)\b",
    # what did I think of it, have we seen it
    rf"\bwhat(?:'s|s| did| has| have| had)? {WHO} (?:\w+ )?(?:thought|think|say|said|make of|rate|rated|give|gave|see|saw|seen|watch|watched|logged|caught|been (?:to|up to|seeing|watching))\b",
    rf"\bwhat do(?:es)? {WHO} (?:\w+ )?(?:give|rate)\b",
    rf"\bhow did {WHO} (?:\w+ )?(?:like|rate|feel about|enjoy)\b",
    rf"\b(?:did|didn't) {WHO} (?:\w+ )?(?:see|like|love|hate|watch|rate|enjoy|catch|log|give)\b",
    rf"\b(?:have|has|haven't|hasn't) {WHO} (?:\w+ )?(?:seen|watched|rated|logged|caught|given|been to|gone to)\b",
    rf"\b(?:when|where) did {WHO} (?:\w+ )?(?:see|watch|go)\b",
    rf"\b(?:last|latest|first) (?:film|movie|thing|one|time|\w+ (?:films|movies|things)) (?:that )?{WHO} (?:\w+ )?{SAW}\b",
    rf"\b(?:which|what) (?:\w+ )?(?:{FILM}|theat(?:re|er)s?)\b[^.!?]*\b(?:have|has|did|do|does) {WHO}\b[^.!?]*\b{SAW}\b",
    # who's ahead
    r"\bwh(?:o|ich of us)\b[^.!?]*\b(?:seen|watched|saw|logged|rated|been (?:to|out)|gone to|goes|went)\b[^.!?]*\b(?:most|more|fewest|least)\b",
    r"\bwho\b[^.!?]*\b(?:most|more|fewest|least) (?:kernels|screenings|stubs|keys)\b",
    rf"\bwho(?:'s|s| has| have)(?: got)? (?:seen |watched )?the most(?: {FILM})?{WHEN}",
    rf"\bwho(?:'s|s| is) (?:winning|ahead|leading|on top|in the lead|in first(?: place)?)\b{WHEN}",
    r"\bleader ?board\b",
    rf"\b(?:am|is|are) {WHO} (?:ahead|behind|winning|in the lead|in first)\b|\bbehind {WHO}\b|\bwhat place (?:am|is|are) {WHO}\b|\bwho has more {FILM}\b",
    rf"\b{WHO} (?:\w+ )?(?:have|see|seen|watch|watched) (?:more|the most)\b|\bam i the only one (?:who|that)(?:'s| has)? (?:seen|saw|watched|caught|went)\b",
    # my stats, our year
    rf"\b{WHOSE} (?:\w+ )?(?:stats|numbers|count|totals?|ratings?|average|streak|recap|most[- ]watched)\b",
    rf"\b(?:how(?:'s|s| is| was| did| has)|sum up|recap|describe|show me|tell me about|what(?:'s|s| is| did| does| was)) {WHOSE} (?:film |movie |whole )?(?:year|month)\b",
    rf"\bhow(?:'s|s| is| has| are| am) {WHO} (?:doing|been)\b.*\b(?:year|month|so far|films|movies)\b",
    # am I harder on them than the rest of you
    rf"\bdo(?:es)? {WHO} (?:\w+ )?rate\b[^.!?]*\b(?:higher|lower|harsher|harder|tougher|differently|than|like)\b",
    rf"\b(?:am|is|are) {WHO} (?:\w+ ){{0,3}}(?:harsh|tough|hard|generous|easy|soft|kind|strict|picky)(?:er|est)?\b[^.!?]*\b(?:critics?|raters?|ratings?|stars|films|movies|than (?:the rest|the club|everyone|everybody|most|others|{ONE}))\b",
    rf"\bhow (?:harsh|tough|hard|generous|easy|strict|picky) (?:\w+ ){{0,2}}(?:am|is|are) {WHO}\b[^.!?]*\b(?:critics?|raters?|ratings?|stars|films|movies|on them)\b",
    rf"\b(?:what|who|which)(?:'s|s| is| are| was)? {WHOSE} (?:all[- ]time )?(?:favou?rite|top|(?:most|highest|lowest|best|worst)[- ](?:watched|rated)|last (?:{FILM}|month|night|stub))\b",
    rf"\b{WHOSE} (?:biggest|longest|oldest|latest) (?:{FILM}|month|night|stub)\b",
    r"\b(?:most|biggest|highest|longest|oldest|favou?rite)\b[^.!?]*\b(?:in|of|for) (?:the|this|our) club\b",
)]
# …but not what they're going to see, how the site works, or something else that's watched.
NOT_YET = re.compile(r"\b(?:should|could|would|can|will|shall|gonna|going to|wanna|want to|have to|has to|need to|got to|must|supposed to)\b")
NOT_THAT = re.compile(r"\b(?:trailers?|teasers?|posters?|clips?|news|announcements?|oscars?|globes?|emmys?|awards?|nominat\w+|polls?|game|match|finale|episodes?|series|season)\b"
                      r"|\b(?:seen?|saw) my\b|\bhow (?:do|can|to)\b(?!.*\b(?:most|compare)\b)|\bwhere (?:do|can|are|is)\b|\bwhy (?:do|does|did|is|was|are) (?!i\b)"
                      r"|\b(?:add|change|delete|remove|edit|import|connect|export|hide|turn (?:on|off))\b")


def asks(text):
    """Whether a message asks what somebody's seen, or how much, or what they thought. `text`: with SOMEBODY for each member it names."""
    text = re.sub(r'\s+', ' ', text.lower().replace('’', "'"))
    return not NOT_THAT.search(text) and any(m and not NOT_YET.search(m[0]) for m in (p.search(text) for p in ASKS))


def _find_people(group, text):
    """(the text with SOMEBODY for each member it names, who they are): of the ones the bot may name, so it reads the same about anybody
    else as about nobody. By their first name if it's only theirs, and a name that's also a word (Mark, Will) only when it's written as one."""
    people, may, found = facts(group).people, set(club_news.nameable(group)), []
    first = Counter(u.name.split()[0].lower() for u in people.values() if u.name.strip())
    names, ids = {}, {}
    for uid in sorted(may & set(people)):
        u = people[uid]
        ids[u.discord_user_id] = u
        for name in {u.name.strip(), *(n for n in u.name.split()[:1] if first[n.lower()] == 1)} - {''}:
            names[name] = u

    def put(u):
        found.append(u)
        return SOMEBODY
    text = re.sub(r'<@!?(\d+)>', lambda m: put(ids[m[1]]) if m[1] in ids else ' ', text)
    for name in sorted(names, key=len, reverse=True):
        exact = all(quote_replies.is_word(w) for w in name.lower().split())
        text = re.sub(rf'(?<!\w){re.escape(name)}(?!\w)', lambda _: put(names[name]), text, flags=0 if exact else re.I)
    return text, list(dict.fromkeys(found))


def unsaid(group):
    """Whoever keeps their name out of the club's channel, for the bot to leave out of what it sends the AI, which could say it back: [{id: their
    Discord id, names: [[a name, whether only when it's written just so]], since: when they turned it on}], by the same rules as above."""
    import sharing
    people, kept = facts(group).people, sharing.kept_out(group.id)
    first = Counter(u.name.split()[0].lower() for u in people.values() if u.name.strip())
    names = lambda u: {u.name.strip(), *(n for n in u.name.split()[:1] if first[n.lower()] == 1), u.own_name.strip()} - {''}
    return [{'id': people[uid].discord_user_id, 'names': [[n, all(quote_replies.is_word(w) for w in n.lower().split())] for n in sorted(names(people[uid]), key=len, reverse=True)],
             'since': kept[uid].isoformat()} for uid in kept if uid in people]


# ─── What's true ──────────────────────────────────────────────────────────────

class _Theirs:
    """What may be said of one person's films: `own`, to them, in a DM; else to somebody of their club, or to a whole channel (`aloud`)."""

    def __init__(self, group, user, own, aloud):
        self.group, self.user, self.own, self.aloud, self.name = group, user, own, aloud, user.name
        self.facts = facts(group).theirs(user.id) if own else facts(group)
        self.quiet = not own and facts(group).quiet(user.id)           # only how many
        self.heard = set(recaps.told_of(group, user.id)) if aloud else None

    def look(self, period):
        return Look(facts(self.group), period, self.user.id, mine=self.own, said=recaps.was_at(self.group, self.user.id) if self.aloud else None)

    def shows(self, view):
        return self.own or not self.quiet and view.known and (not self.aloud or not view.show or view.show in self.heard)

    def stars(self, viewing):
        return viewing.stars if self.own or (viewing.posted if self.aloud else viewing.open) else None

    def viewings(self):
        """[[Viewing]], a film each, with only the ones that may be said."""
        out = ([w for w in seen if self.shows(w.view)] for (uid, _), seen in self.facts.viewings.items() if uid == self.user.id)
        return [seen for seen in out if seen]

    def seen(self):
        """The Views, oldest first."""
        return [v for v in self.facts.views if v.who == self.user.id and self.shows(v)]


def about(group, user, text, dm=False):
    """What the AI's told, [a line each]: [] when that's not what the message is about. `user`: who's asking (None: nobody we know).
    `dm`: nobody else reads the answer."""
    said, others = _find_people(group, text)
    if not asks(said):
        return []
    f, may, low = facts(group), set(club_news.nameable(group)), said.lower()
    asking = user if user and user.id in f.people and (dm or user.id in may) else None
    who = [_Theirs(group, u, False, not dm) for u in others if not user or u.id != user.id]
    if asking and (not who or re.search(rf'\b(?:{ME}|{WE})\b', low)):
        who.append(_Theirs(group, asking, dm, not dm))
    lines = [line for p in who for line in _films(p, text)]
    for p in who:
        lines += _person(p, low)
    lines += [*_clubs_stars(group, text, low, not dm), _ahead(group, may), *_club(group, may, low)]
    note = (f'This is a DM with {user.name}: it all may be said to them.' if dm and user else
            "Everybody here reads this, so it's only what's been posted. The rest of theirs they can ask you in a DM.")
    out, left = [], WORDS - len(note.split())
    for line in filter(None, lines):
        if len(line.split()) <= left:
            out.append(line)
            left -= len(line.split())
    return [*out, note]


def _stars(n):
    return f"{figure(n)} star{'' if n <= 1 else 's'}"


def _on(p, view):
    now = p.facts.now
    return view.at.strftime('%B %-d') + (f', {view.at.year}' if view.at.year != now.year else '')


def _films(p, text):
    """What they gave a film it names, each time they saw it."""
    from app import LetterboxdPast
    named, found = _titles(text), {}
    for seen in p.viewings():
        film = seen[-1].view.film
        if named(film.title):
            when = [f'{_on(p, w.view)}{f" ({_stars(p.stars(w))})" if p.stars(w) is not None else ""}' for w in seen]
            found[film.title, film.year] = f'{film.title}{f" ({film.year})" if film.year else ""}, when {p.name} saw it: {", ".join(when)}.'
    if p.own:                                                # …and what only their export has, and with no day
        for row in LetterboxdPast.query.filter(LetterboxdPast.user_id == p.user.id, LetterboxdPast.watched_on.is_(None), LetterboxdPast.title_key.in_(named.runs)):
            if named(row.title) and not any(letterboxd.clean_title(title) == row.title_key and (not year or not row.year or abs(year - row.year) < 2) for title, year in found):
                found[row.title, row.year] = (f'{row.title}{f" ({row.year})" if row.year else ""}: {p.name} has seen it, they never said when'
                                              f'{f", {_stars(row.rating)}" if row.rating is not None else ""}.')
    longest = max((len(title) for title, _ in found), default=0)
    return [line for (title, _), line in found.items() if len(title) == longest or len(found) <= FILMS][:FILMS]


ABOUT_IT = r'(?:of|see|saw|seen|watch|watched|rewatch|rewatched|rate|rated|like|liked|love|loved|hate|hated|give|gave|given|for|to|about|catch|caught|enjoy|enjoyed|logged|and|or)(?: the| a| that)?'


def _titles(text):
    """(title) → whether the message names it. One that's also something people say has to be where a film goes ("think of Heat"),
    and a little word (It, Her, Up) has to be written as a title too."""
    words = letterboxd.clean_title(text).split()[:80]
    plain = f" {' '.join(words)} "

    def named(title):
        key = letterboxd.clean_title(title).split()
        for ws in (key, key[1:] if key[:1] == ['the'] and len(key) > 2 else []):
            if not ws or f" {' '.join(ws)} " not in plain:
                continue
            if not quote_replies.everyday(ws) or (re.search(rf" {ABOUT_IT} {re.escape(' '.join(ws))} ", plain)
                                                  and (not all(w in LITTLE for w in ws) or re.search(rf'(?<!\w){re.escape(title)}(?!\w)', text))):
                return True
        return False
    named.runs = {' '.join(words[i:j]) for i in range(len(words)) for j in range(i + 1, min(i + 13, len(words) + 1))}
    return named


def _person(p, low):
    """How many, the best of the rest, and whatever the message asks for by name."""
    f, uid, year = facts(p.group), p.user.id, str(facts(p.group).now.year)
    start, end = bounds(year)
    count = Counter(v.who for v in f.between(start, end))
    month = sum(v.who == uid for v in f.between(*bounds(f.now.strftime('%Y-%m'))))
    ahead = {who for who, n in count.items() if n > count[uid]}
    place = f', {_nth(1 + len(ahead))} in the club' if ahead <= set(club_news.nameable(p.group)) else ''          # (else it says somebody is)
    out = [f'{p.name}: {years.films(count[uid])} this year{place}, and {years.films(month)} this month.' if count[uid] else
           f'{p.name}: no films this year yet.']
    if p.quiet:
        return out
    look, say = p.look(year), [k for k in years.LINES if p.own or k not in THEIRS_TO_BRING_UP]
    best = pick(look, say, 3)
    if not best:                                             # (in January there's more to say of the year before)
        year = str(int(year) - 1)
        best = pick(p.look(year), say, 3)
    if best:
        out.append(f"{p.name} in {year}: {'; '.join(years.LINES[key](g) for key, g in best)}.")
    seen = p.seen()
    if re.search(r'\b(?:35|70|16)\s*mm\b|\bon film\b|\bprints?\b', low):
        sizes = Counter(size for size, _ in {(v.print, v.film.same) for v in seen if v.print and v.at >= start})
        out.append(sizes and f"{p.name} this year, by print: {', '.join(f'{n} on {size}' for size, n in sorted(sizes.items()))}.")
    if re.search(r'\brat(?:e|ed|ings?)\b|\bstars?\b|\bfavou?rites?\b|\baverage\b|\b(?:best|worst|loved?|hated?)\b', low):
        rated = [(p.stars(w), w.view.film.title) for ws in p.viewings() for w in ws if p.stars(w) is not None and w.view.at >= start]
        if rated:
            top = max(n for n, _ in rated)
            most = list(dict.fromkeys(title for n, title in rated if n == top))
            out.append(f"{p.name} rated {len(rated)} this year, {sum(n for n, _ in rated) / len(rated):.1f} on average. The most, {_stars(top)}: {both(most[-3:])}.")
    if re.search(r"\brat(?:e|er|ers|ed|ings?)\b|\bstars\b|\bcritics?\b|\b(?:harsh|tough|hard|generous|strict|picky)(?:er|est)?\b", low):
        rated = star_gaps.ever(p.group, uid, lambda w: p.shows(w.view) and p.stars(w) is not None, mine=p.own, posted=p.aloud)
        out += [f'{star_gaps.says(it, side, p.name)} {star_gaps.counted(it)}' for side in star_gaps.SIDES if (it := star_gaps.lean(rated, side))]
    if re.search(r'\b(?:last|latest|lately|recent\w*)\b|\bwhat\b.*\b(?:seen|see|saw|watch\w*)\b|\bwh(?:at|ich) (?:films|movies)\b', low):
        last = list({v.film.same: v for v in seen}.values())[-LATEST:]
        out.append(last and f"{p.name}'s latest: {', '.join(f'{v.film.title} ({_on(p, v)})' for v in reversed(last))}.")
    return out


RATING = r"\brat(?:e|er|ers|ed|ings?)\b|\brank\w*\b|\bstars?\b|\bfavou?rites?\b|\b(?:best|worst|loved?|hated?|liked?|think|thought|make of)\b"


def _clubs_stars(group, text, low, aloud):
    """What the club gave a film the message names, or the ones it gave the most."""
    if not re.search(rf'\b(?:{WE})\b', low) or not re.search(RATING, low):
        return []
    ranked, named = film_ranks.ranking(facts(group), posted=aloud), _titles(text)
    found = [p for p in ranked if named(p.film.title)]
    longest = max((len(p.film.title) for p in found), default=0)
    if found:
        return [film_ranks.in_words(p, len(ranked)) for p in found if len(p.film.title) == longest or len(found) <= FILMS][:FILMS]
    return [f"The club's highest rated films: {', '.join(f'{p.film.title} ({film_ranks.stars_from(p.average, p.of)})' for p in ranked[:3])}."] if len(ranked) >= 3 else []


def _ahead(group, may):
    """Who's seen the most. Nobody's called first who isn't: if whoever is can't be named, that's not said."""
    f, out = facts(group), []
    for period, when in ((str(f.now.year), 'this year'), (f.now.strftime('%Y-%m'), 'this month')):
        count = Counter(v.who for v in f.between(*bounds(period)))
        most = max(count.values(), default=0)
        first = [uid for uid, n in count.items() if n == most]
        if first and len(first) <= recaps.SHOWN and set(first) <= may:
            out.append(f'{both(sorted(f.names[uid] for uid in first))} {when}, {most}')
    return out and f"Seen the most films: {'; '.join(out)}."


def _club(group, may, low):
    f, said = facts(group), []
    for period, when in ((f.now.strftime('%Y-%m'), 'this month'), (str(f.now.year), 'this year')):
        films, together = recaps.how_many(f.between(*bounds(period)))
        said.append(f"{films or 'no'} different films {when}{f', {together} of them together' if together else ''}")
    out = [f"The club: {'; '.join(said)}."]
    if re.search(rf'\b(?:{WE})\b', low):
        best = years.lines(group, str(f.now.year), 3, may, recaps.knows(group))
        out.append(best and f"The club this year: {'; '.join(f'{what}: {which}' for what, which in best)}.")
    return out
