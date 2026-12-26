# The Discord bot

The bot brings a club into its Discord server: everything on the site is a slash command, each
screening's discussion can be a thread mirrored with the site, and the club hears about schedule drops,
the weekly digest and games in one channel. Any club can connect its own server — one server, one club —
and the bot serves each for that club. It talks only to the backend's internal API (with
`INTERNAL_API_TOKEN`) and never touches the database itself.

Nobody needs a site account to use it: the first personal command a member uses in a connected server
makes them a Discord-only account in that server's club. "Sign in with Discord" on the site (or a code from there, in `/profile`)
joins it to a site account later. In the menus only they see, a link to one of the site's games signs in whoever pressed
(`bot/site_links.py`, `/api/auth/from-discord`): it names the account first, works once and for five minutes. Links in posts are plain ones, and
land on the film games anybody may play (`backend/visitors.py`).

## What it does

- **Slash commands** — below; `/help` lists them in Discord.
- **The Monday digest** (Mondays at 10, the club's city's time) — who's going where, what's rare, new and about to go,
  two more sections that take turns (from what the club has watched, or from what's on: Discover's shelves, a double feature, a spotlight, what's announced: `backend/digest_sections.py`), each ending with a link to its place on the site, Discover and Calendar buttons, what each theatre added, open polls, and members whose watchlisted films are playing (only those who said yes to being tagged). Only
  for clubs that have it on (Club settings → What the bot posts: on for the home club, off for new ones); the site
  publishes the same picks in the Feed and the bell at the same time. With it off, `/club` → Club settings → Monday digest
  shows it but can't post it.
- **Schedule drops** — "AFI Silver put up 23 new showtimes, January 2 to 18", only for theatres the club turned on
  (Club → Settings, or `/club` → Club settings: organizers and the server's admins). All start off. 9 AM to 2 AM: what's found overnight goes up at 9.
- **Screening threads** — a card in the channel (poster, time, who's going, Going / Maybe buttons) with a
  thread mirrored both ways with the site's discussion: site comments appear under the commenter's name
  through a webhook, messages in the thread become site comments, edits and deletions follow.
- **What's on tonight** — once a day between 9 AM and 2 AM on the club's clock, as soon as someone's Going or Maybe, or a watchlisted film has just a few
  showings left (`FEW_LEFT`). "I'm in" buttons; later answers change the same post. Nothing to say: no post. It names only who has put that plan in the
  club's channel themselves (`sharing.told_plans`) or has "Your plans" on Always; everybody else is counted ("2 going").
- **Milestones** — someone's 10th, 25th, 50th, 100th film of the year (then every 50), and who's been to a theatre the most
  this year (`backend/club_news.py`). 9 AM to 2 AM too, several in one message, and only for a film seen in the last two days: old
  posts, newly connected diaries and what an admin adds are counted without a word. Members can keep their name out ("Milestones, stats and the month's card": off).
- **New stats** — when a film someone has just seen makes one of their stats new (`backend/stat_news.py`): the fourth, eighth, twelfth week in a
  row, a longest sit that's beaten, a film they've now seen three times. The steps are in one table, `STEPS` in `backend/tidbits.py`. The same card as one
  somebody shares, told only from what the channel has heard. Three a day in a club (the best, and the next best a day later if they're still news),
  one a day about anyone, never one that's been shared by hand, and never because of old films, by Milestones' own count. In one message
  with a milestone when both are due. Members keep out with "Milestones, stats and the month's card" off, or by turning their stats off.
- **A word when a rating moves** — "Up a star and a half since October.", as a reply under a Filmlinkd post that has just gone up, when its stars are one or more away from
  the last ones the channel saw from them for that film. Twice a day in a club, once to anyone, and only on the spot: if it can't be sent it's dropped. Same switch as New stats.
- **Game posts** — the question of the day and bingo cards and wins, as each club
  chooses (Never / Ask first, where an admin approves each by DM / Always; in the site's own club they start at Always). A win goes up with a
  picture of the card, unless that member's "Your bingo wins" is off; what it shows is only what the channel has heard. Posters to pick from are one picture, lettered
  like the buttons (`poll_sheets.of_trivia`); with one missing the question is asked in words. An answer is private, and for
  films to put in order the first press opens your own copy with that one placed.
- **The month's card**: on the 1st, last month's in one picture (`backend/recaps.py`), and in January three pictures in one message: December, the year,
  and a line for everyone in the club (`backend/years.py`; two pictures past ten people). Each has its words as its description, and they go up instead where the
  pictures can't. If only everyone's can't be drawn, the cards go up with that list under them in words. The year's card has up to eight lines.
  Somebody's line is the best thing the channel already knows about their year; with their stats turned off it's how many films, and with "My
  milestones" at Never they aren't on it.
- **What members share** — RSVPs, "who's in?" invites and polls, only for members who choose to share. A poll's
  creator announces it (now, later or not; "Create now" in Discord follows their Never) and posts the results;
  a live poll's announcement keeps its standings as answers come in, and shows the voting deadline. A question
  whose answers have pictures (posters, photos) shows them as one numbered sheet, drawn by `backend/poll_sheets.py`
  and served at `/api/poll-sheets/…`; each live answer is a reply with the winner, who called it and who missed.
- **"Did you go?"** — after a screening someone was going to, a private DM (10 AM–9 PM their time, at most one a day)
  with Went / Didn't go. Closed DMs: it asks after their next command instead.
- **Alerts by DM** — for members who chose Discord for their alerts. Each is what it's about, with its buttons (a film and when it's playing,
  the question to answer, an invite, your bingo card and a button to post it); several about films are one message with their posters.
- **Chat** — `@CinemaBot what should I see this weekend?`, or anything in a DM, no tag needed: recommendations grounded in the club's data
  (club members, needs `GROQ_API_KEY`); typing `what is thy wisdom CinemaBot` gets a movie quote, and
  talk in the club's channel sometimes does too ([how](#quotes-in-the-talk)). Asked what somebody or the club has
  seen ("how many have I seen on 35mm", "what did I think of Heat", "who's seen the most"), it gets a few true lines to answer from: 150 words
  at most, and none with any other message (`backend/chat_stats.py` decides, by rules). In a channel they hold only what's been said there, about
  the person asking too; in a DM, all of theirs. Names go to Groq, and never a Discord id or an email. Asked how something works, it answers from
  the Help guide ([how](#how-things-work)).
- **Owner DMs** — scraper failures (once a day per theatre), AI model changes, and a chain's API key
  (AMC's) when it's refused and again when it starts working go to the application's owner, not the channel.

## Commands

| | |
|---|---|
| **Start here** | `/cinemabot` a menu only you see: what's on tonight, For you, films, your plans, your watchlist, your stubs, your profile, the leaderboard, theatres, games and polls |
| **Find something to see, make plans** | `/films`, a menu: What's on (the days, a theatre or part of the city, tickets, only where someone's going, coming soon) · Find: For you (picks from Your taste), My watchlist, Surprise me (one random pick), any film by name, or a kind of film (Alert me saves the search) · Theatres: where each is, what's on, members' notes · My plans. A film has its showings and + Watchlist; a showing has Going / Maybe / Can't go, who's going, Discuss (its thread) and Ask who's in. `film:`, `theatre:` and `when:` go straight to the right one, and `show:` picks who sees it |
| **Play, polls & kernels** | `/play`, a menu: what's waiting on you, Puzzles (`bot/features/puzzles.py`: the day's, and any of the seven games any time, played with buttons, lists and a pop-up to type a title in, over a picture of where you are; `/play answer:` lists TMDB's films as a title's typed), New one on every round and anytime question, Trivia (today's question, then any level, Easy, Medium or Hard; films to put in order are pressed first to last, with Undo and Submit), Bingo card (once a film has filled a square, a picture of the card with the posters; the one you post says only which squares are filled), Quiz games (Higher or lower and Who said it ask how you want to play first; Suggest a puzzle is a film's story in emojis for Emoji plot, which waits for an organizer's yes, and lists how each of yours stands), Challenge someone (the game, up to three people, the kernels each and when it closes on one screen, with what it'll cost you before it's sent; More options has open seats, questions, a gauntlet's games, when scores show and who can see it; Tell the channel starts as the club has it), Challenges (yours and the club's; a decided one has Question by question: the right answers and who got them, which can be posted), Tournaments (yours, the club's, and Start a tournament: the format, the game, everyone the format takes, 16 for double elimination and 6 for round robin + final, and the entry on one screen; More options has two forms, Times and prizes and The games) ([challenges.md](challenges.md)), Who to challenge (why, a game to try, and Roast), My kernels. `game:` goes straight to one, and `against:` to a challenge with that person filled in. How a round went, the bingo card and a roast start with only you, and can be posted; a question or an answer never can. Polls: what's open and what closed in the last 60 days, and your ballot, which can never be posted (an open poll can, with a Vote button). New poll is for organizers: one of the season's ready-made awards ballots, or describe it and the AI drafts it (the scoring, and answers at the end or live: the poll's post updates, a reply per answer, or both), then on the draft whether wrong picks cost points and whether the channel is told. Answers is for whoever runs it (organizers, admins, its maker): mark them, close, reopen, finalize, and post the results · `/leaderboard` films watched this month, with `period:` this year or all time and `by:` kernels (the same screen as in `/club`, with both to change there); My kernels under it is yours alone |
| **You and the club** | `/profile`, a menu: your card, Stubs (check in, put one right), Stats (what your films add up to, any one of them to post by itself), My month (this month, the last one or the year on a card, with everything you've seen on it; What I'd post is the one your club can see, when that's less), Watchlist (take one off), Taste (genres, bio), Letterboxd (connect, change or disconnect it, which films were at a theatre, and your whole history from its file), Alerts (where, which, how the Monday digest reaches you, and saved searches; every alert by DM has a My alerts button to it), Privacy (what the bot may say about you, what's on your page on the site, and Keep my name out), Account (enter a code from the site) and Someone else. `member:` goes straight to anyone's: stubs, stats, Their month (to look at: only they can post it), watchlist, compare, give kernels, and Edit member for a club admin. Profiles, stubs, watchlists, Compare, one stat by itself and your own month can be posted, the rest never · `/club`, a menu: the club at a glance, Leaderboard, The month (last month's card, this month or the year so far, with a line for everyone under the year's, and One at a time for a single line of the month's), Theatres and keys, Members (who's in, and Invite someone: your own link, for a friend who isn't in the server), and Quotes (another, find, add, then fix or take one off). `page:` goes straight to one. In the channel these name only members who are in the server and haven't turned off Milestones, stats and the month's card; the rest are counted. `/quiet`: no AI answers here for a while |
| **Organizers** | In `/club` → Members, who's asking to join, each with Let them in, Say no and Ignore (for organizers and admins only: running the server isn't enough, and none of it is in the card that's posted). Club settings, in `/club` (admins and whoever runs the server have it too): by the names they have on the site: What the bot posts (everything that goes up by itself on one screen, new showtimes at the theatres they pick included, and This week's digest, to see it, then post it), Who sees answers and Games (which ones are on, the question of the day and challenges included: one list with the site's, `backend/game_switches.py`). Under Games, What comes up each day (the day's puzzle's games, each on its weekday or shuffled, and the kinds of question of the day: `backend/rotation.py`), and Emoji puzzles, in a club that approves the AI's or when a member has suggested one (one at a time, with who suggested it, and a list of the members' in the game, to leave one out; for its organizers and admins only). In the home club, Answers to check too, while there are any: what a puzzle wouldn't take and a member says it should have (`backend/should_count.py`). None of it can be posted but the digest |
| **Club admins** | Edit someone in `/club` → Members, which is Edit member on someone's `/profile` or in the Apps menu of a person or a message: their Letterboxd, watches, kernels, role and name in the club. No Letterboxd yet, in `/club` → Members: who in the server hasn't got theirs connected (people who have never used the bot too), up to five usernames at a time, whose the ones Filmlinkd posts about are, and a message for the channel with a button to connect your own. Who's an admin is the club's say, not Discord's |
| **Server admins** | `/setup`, a menu: which club this server is connected to, where the bot posts and what it's missing there, Move me here (it asks first), Club settings (the same as in `/club`), and in the home server the AI models, which are the whole site's. `code:` connects the server, with a code from Club settings. Members don't see this command; granting it to a role (Server Settings → Integrations) shows it to them, but changing the connection or the models still takes Manage Server |

Filters depend on each other: pick a film and the days and theatres narrow to where it's showing.
Days can be typed too (`when:`, and Pick dates in the menu): today, Friday, 12/25, Dec 25, or two with "to" between
them. If the bot can't read one, it says so privately instead of showing other days.

**Going, from Discord:** Going, Maybe, "I'm in too" and the digest's Going buttons answer only whoever pressed, with
"Post it here" under it. Nothing goes in the channel unless they press that, or they (Your plans: Always) or the club
(Who sees answers) chose the channel; then the showing says so before they press, and a button switches it off. What's said is one line per person per showing, in the same words as a share from the site, in the
channel it was pressed in; it changes if they change their mind, and goes if they can't make it. Said from the site
first, that line is the one that changes. Can't go is never posted, and nothing pressed in a DM is said anywhere.
Someone who chose Never for their plans isn't named in any list the bot posts, only counted, and with Ask What's on tonight names them only for a plan they've
posted; on your own screen you see who's going, as on
the site.

**Keep my name out** (`sharing.keep_out`; Privacy, on the site and in `/profile`, one page from `backend/privacy.py`) is one switch over the seven choices, which are kept
under it. While it's on the bot counts them in the channel and never names them: `share_prefs` answers Never for every kind, and what has no choice of its
own asks `sharing.sayable` (poll results and standings, who had an answer, the digest's last poll, the question under a ticket it can't place, "From" under
a card somebody posts). What they put up themselves still says it's theirs. Turning it on takes down the stats about them, stops what was about to go up,
and has everything that's still kept up to date drawn again; turning it off announces nothing from meanwhile. For the chatbot the backend sends whose
names to leave out (`chat_stats.unsaid`): the bot takes them out of the message and of what was said before, so the AI never has them. Site comments from
before it went on aren't copied into a thread. A new kind of post goes in `tests/bot/test_bot_name_kept_out.py`.

**Cards about people, in the channel:** posting your own profile, stubs or watchlist is your say-so for that one card.
Someone else's follows what they chose under Privacy on the site: Milestones, stats and the month's card (profile and stubs), Your
watchlist (their list). Compare needs one of those or Your plans, and leaves out the parts they said Never to. With Never,
the card is still there for whoever looks, with no Post button, and it says why. A posted card has less on it than your
own screen: someone else's stubs are only the ones the channel already heard about, kernels are a total, and a film kept
out of Discord isn't named. One stat by itself: yours is told from the films the club knows about, someone else's only from what the channel has
already heard (and not at all with Milestones, stats and the month's card off, or if they've turned their stats off), the club's names only
who the bot may name. Shared from the site it's the same card, and the same one again within a day is the post that's
already up. Somebody's month or year on a card (`person_recaps.py`) is only theirs to post, from the site or from Discord, and what goes up is made as if
the films their club can't see didn't exist: they aren't named, counted or on the map. Who they went with is on it by what the channel has heard about that person.
The backend decides (`person_cards.py`), never the bot.

**Cities:** a club is in a city, and the bot keeps its clock (the digest, game posts, dates in its
menus). Theatre choices list the club's first; once the site has more than one city, other cities'
theatres carry their city's name, and the menus' Where list has the other cities. An unconnected server gets the site's first city.

**Which club a command is for:** its server's. In a server that isn't connected yet, the menus open, and
each screen says for itself whether it works without a club: What's on, Find, a film, the theatres and Help do, whatever is
about people says how to connect it. So do the other commands, and the bot doesn't chat or drop quotes there. In a DM, someone in more than one connected club
gets a menu first ("Which club is this for?"); buttons in the DM then follow that pick for half an hour, and a menu's
own buttons carry their club for good, as long as they're in it.

**Who gets an answer about a club:** its own people, meaning active members, and whoever is in its Discord server (their
first use still sets them up). Anybody on Discord can DM the bot, so in a DM somebody in none of the connected clubs gets
what an unconnected server does: films, theatres and Help, with nobody's plans. Somebody who left the club, or was removed, gets the
same, in the server too, and so do buttons on messages from before. They're let back in on the site, or by the answer to their request to join (`GroupMembership.is_out`), and nobody is shown them till then. When the bot can't find out which clubs they're in it
says to try again. The backend checks every request again (below), so the bot being wrong about it shows nothing.

**Menus:** one message, only for whoever asked, that redraws itself as they press: Back and Home on every
screen, and "Post it here" where the screen has something for everyone. It keeps working after the bot restarts,
and shows "One second…" when an answer takes a while. The frame is `bot/features/menu.py`; its docstring shows
how a feature adds a screen.

**Who sees answers:** some kinds of answer start private, some in the channel they were asked in. Each club
chooses, for eight kinds, in Club settings → Who sees answers, on the site or in `/club` (organizers and admins; there, Manage Server too). The
kinds and where they start are one table, `backend/showing.py`; the club's changes are `Group.show_json`, and
the bot has them within two minutes (they ride on its server map). What wins: this time's pick (`show:`), the
person's own Always or Never for that kind, the club's choice, the table. Ballots, For you, alerts, Letterboxd,
the account and settings are never posted, so they have no button. Whatever is posted from a menu goes through
`bot/features/posting.py`: in the channel or thread it was asked in, signed with who it's from, no pings, the same
card once per half hour, and whoever posted it can take it down.

**Quotes:** every server gets the classic quotes; ones a club adds show only in its server. Members add,
correct and remove their club's quotes (removing someone else's takes Manage Server; read-only members
only look); the classics are looked after from the home server.

### Turning its answers off

`/quiet` is anybody's: 15 minutes, an hour, or until 9 in the morning (`backend/bot_talk.py`: `Group.chat_off_until`, and `chat_off_by`, who asked). Whoever turned it off
can turn it back on early, and so can whoever runs the club; anybody else can only make it longer. For good is for whoever runs the club, there or in Club settings on the
site. As it goes off, the bot says one of `LAST_WORDS` (`bot/features/chat.py`) in the channel, a different one each time, ten minutes apart at least, and never who did it.

It asks `/api/internal/bot-chat` before it answers anything, and again before it sends what the AI wrote, so an answer that was on its way is dropped. Off, a message to it
gets a 😴, or the Help guide's own words if it asked how something works; it doesn't write lines of its own among the film quotes; and what was said before is forgotten.
With the site unreachable it stays as it last was. The AI on the site (search, roasts, polls) isn't part of it.

### How things work

"@CinemaBot how does bingo work?", "what's a stub", "stop dming me", or "how does this work?" in reply to one of its posts (or right after one) is
answered from the site's Help guide (`frontend/src/help.json`), the one copy of it.

- **Which questions** — `backend/help_chat.py` decides by rules, with no AI: the message has to ask how to, or how something works, and name something of
  ours. A film, a joke or a question about the bot itself is talk, whatever words are in it, and so is anything the rules miss: then the chatbot says to
  look in `/help`. The AI can only say the opposite, that what the rules took is talk after all (`[[TALK]]`), and then it's answered as talk. It could
  once start a help answer too, and got stuck in them.
- **What came before** — the last few things said to it in a channel go with the next, help answers and ones it let go for coming too fast included, and so
  does the message somebody's replying to. "Answer my question" is the one before it: what they're replying to, the last thing they asked it, or said there
  to nobody in particular. "What about at home?" and "and Ronin?" are looked up with the question before them. None of it outlasts a restart.
- **Told beside the question** — a small model forgets what's only in its long instructions, so `_beside` in `bot/features/chat.py` adds a line to some: pick one ("who's the
  hottest"), rank them, or say why. Called out on who it picked or left out, it gets the bit where it caves and over-apologizes: the joke's on it, and it's only told
  about the bit then, so it never starts it. When they're mad about its taste it's told to stand by it, and a list comes with one opinion.
- **What they'd just said** — people split a thought in two and tag it in the second half. What the same person said there in the minute before, to nobody in
  particular, goes along once, by the same rules about names.
- **What it says** — the likeliest topic goes to the AI whole, the next ones in short, with a few lines on how to say it (`bot/how_to.py`): about
  3,000 characters, a third of what a question about films costs, and nothing about whoever's asking. A command there isn't, or a number of kernels
  that's not in the guide, and the answer isn't used. With no AI to be had it's the topic's `says`: the short answer, written the way the bot talks.
  The same question is free for a day.
- **Under it** — a button to the place (`how_to.WAYS`; a test presses every one) and a link to the topic. A game the club has off says so instead.
- **Who** — anybody, in a DM too: somebody in no club gets the guide's words, without the AI.
- **A new topic** in Help is found by its own question, or a test fails: `also` holds what else people call it, and `says` the bot's short answer.
  Words people use for ours are in `same` ("dm" is a message). The questions in `tests/fixtures/help_questions.json` are tried on the bot and on the
  site's search, which rank alike, and so is the talk there that must never get one: when it answers something wrongly, add it.

### Good bot, bad bot

What people say back to the bot gets an emoji, or now and then a line from a film (`bot/good_bot.py` has the words, the emoji and
the lines; `said_back` in `bot/features/chat.py` decides when). None of it goes to the AI.

- **Said to it** (a reply to any of its messages, a tag, a DM): "nice", "thanks" and "shut up" count, if that's the whole message.
- **Said near it** (its name, or within ten minutes of its last message with no other bot since): only words that say who they're about, like
  "good bot" or "clanker", in a message of 12 words at most, and only ever an emoji.
- **With something else in the message** ("bad bot, Heat came out in 1995"), it gets the emoji and the chatbot answers the rest. A question is always the chatbot's.
- **How often:** four a minute for each person, and one line every two minutes in a channel. Where the bot can't add reactions, the chatbot answers as before.

### Quotes in the talk

Name a film, a character, an actor or a director in the club's server, in any channel or thread the bot can write in,
and it sometimes answers with a line (`backend/quote_replies.py` says what a message names, `chime_in` in
`bot/features/chat.py` when). An organizer turns all of it off with **Quotes in the talk**, in Club settings on the site or in `/club`; it's on to start with.

- **How often:** one roll a message, and at most one line every 90 seconds in each channel. 15% when the club has a quote for who's
  named. 10% for a line of the AI's own, only about a film there's no quote for, and never made to look like one. 10% for
  any quote at all when nobody's named and there's a movie word in it (movie, popcorn, 70mm).
- **What counts:** a film's exact title, however it's typed. One people say anyway (Heat, Up, Home Alone) needs its
  year, quote marks or film talk right beside it; `backend/everyday_words.txt` decides which those are, and a word added
  there makes the bot quieter. A character's or a person's full name; a surname only when it's one person's among the
  films we have quotes for, and isn't a word, a first name or a common surname. Of two films with one title, it's the
  one whose year is said, then the one on the club's calendar, then the one just talked about, then the best known.
- **Quiet:** in DMs and in channels where it may not write (take away Send Messages to keep it out of one), on a film
  somebody saw (that gets a reaction), on commands, links by themselves, other bots, and `@CinemaBot`, which has its own
  answer. In a showing's thread its line stays in Discord: only what people say is copied to the site.
- **The AI** picks which of several quotes suits, from a dozen of ours, or it's a pick at random: when it's slow (6 seconds),
  over a limit (30 a day for the whole site, both kinds) or down. For that it gets the message without links or tags, and
  the quotes. A line of its own is written from the film's title and year alone, never the message, and is said only if
  it's all everyday words, with no names, numbers or "you". Nothing from TMDB goes along.

## Add the bot to your club's server

For a club on this site (a club admin and a server admin — often the same person):

1. **Club → Settings → Discord server → Add to Discord.** Discord asks which server; you need Manage Server there.
   The invite asks for what the bot needs: View Channel, Send Messages, Embed Links, Attach Files, Add
   Reactions, Read Message History, Manage Webhooks, Create Public Threads and Send Messages in Threads.
2. **Make a code** in the same place (it works once, for 30 minutes), and in the channel the bot should post
   in, run `/setup code:…`. The page updates when it's connected.
3. **Choose what it posts** in Club settings → What the bot posts: what's on tonight, new showtimes (which theatres'), milestones, new stats, the Monday digest, the
   month's card, and each game's posts while that game is on. Members choose what they share themselves.
   Beside each, See one is a drawn example (`frontend/src/botPostExamples.json`, made from the bot's own code by `tests/bot/test_bot_post_examples.py`;
   `UPDATE_EXAMPLES=1` writes it again), and Last one links to the last real one, for organizers who are in the server (`bot_posts.last_ones`).
   Everything starts off, except in the site's own club, where what's on tonight, milestones, new stats, the month's card, the question of
   the day, and the bingo card and wins start on.

Move the bot to another channel: run `/setup` there and press Move me (no code needed; it asks before it moves). Disconnect: Club settings → Discord server
(the bot stays in the server, unconnected; your choices are kept). Removing the bot from the server also
disconnects it. If the bot loses a permission it needs, whoever connected the server gets a DM, and Club
settings and `/setup` show what's missing (`/setup` also says what doesn't work without it).

## Films logged on Letterboxd

If [Filmlinkd](https://github.com/jimlind/filmlinkd) posts in the bot's channel, every film it says a member
logged counts: a theatre visit (+5) or a film at home (+2, up to 3 a day). No AI is involved here, only the post's fixed
layout (`backend/filmlinkd.py`, `backend/stubs.py`).

- **Whose it is:** the member with that Letterboxd connected. If nobody has it and exactly one member has its name
  (its username or the name shown on it, against their Discord username, site name and name in the club), it's
  connected for them, in that club only, until they say "It's mine"; "Not my account" undoes it for good. The
  others are listed under Members → No Letterboxd yet, for an admin to say whose they are.
- **Where it was:** a screening they'd said they were going to, or a theatre named in the review; else home if no
  theatre was showing it that day. If one was, the bot adds both 🎟️ and 🏠; ignoring them is fine, and it counts
  as home.
- **What the bot says:** emojis on the post, never a message or a DM (one exception: they tap 🎟️ and two theatres
  had it, so it asks which, and deletes the question). **Fix this film** in the post's Apps menu changes the rest.
- **With a diary connected:** the member's own Letterboxd feed comes first (`stubs.tell`): its rating, like, rewatch,
  review and day are what their stub says, and follow what they change on Letterboxd. The post fills in what the feed
  doesn't say. Everybody else goes on seeing what was posted. Whichever comes first, it's one watch.
  An original and its remake on one day are two, once their diary (or they, by hand) says so (`stubs.two_films`).
- **Older posts:** read once, from the start of the channel. Anything posted while the bot or the site was off is read
  minutes after it's back (Filmlinkd's posts once a day as well).
  They count the same, kernels included, with no emojis and nothing posted or sent.

The bot needs **Add Reactions** in the channel for this (Club settings → Discord server says if it's missing).

## Somebody's whole Letterboxd history

The feed only has a member's last 50 films or so. Letterboxd gives each of its members everything in one file (Settings →
Import & Export → Export your data): they send that zip to the bot in a DM, just as it is, or upload it on the site
(Settings → Letterboxd). Letterboxd in `/profile` says how, with a link. No site account is needed, and
somebody who's in the club's server but has never used the bot gets their account that way.

- **What's read:** `diary.csv`, `reviews.csv`, `ratings.csv`, `watched.csv`, `likes/films.csv` and `watchlist.csv`
  (`backend/letterboxd_export.py`), in any order and whichever are there; `deleted/`, `orphaned/` and lists are left out. One
  of those files by itself will do. The bot passes on the file's address at Discord; the backend fetches it, reads it in
  memory and keeps only the films. The limits are at the top of that file.
- **What it's for:** their own stubs, stats and rewatches, what's picked for them, and the Monday digest's counts. Only
  they can see it, not even an admin, and nothing is posted, asked or sent about it.
- **What it earns:** kernels and the leaderboards count it from January 1 of the club's first calendar year
  (`stubs.counts_from`). Older films earn nothing.
- **Again, and undone:** a newer file brings it up to date and never counts a film twice. **Remove what I brought in**, under
  the bot's answer and in `/profile`, takes out only what the file said.
- **In a channel:** a `letterboxd….zip` somebody drops there isn't read. The bot tells them in a DM, once a month at most,
  that everybody can download it, with a **Don't tell me again** button; if they don't take DMs, it says nothing.

Reading an attachment in a DM needs no permission or intent of its own.

## Films people post themselves

With **Count films people post** on (Club settings → Discord server; admins; on from the start only in the site's own club), what
members write or photograph in the bot's channel counts the same way:

- **Typed:** "saw Heat at AFI last night", "watched Heat at home" (`backend/typed.py`). Read by rules, against our listings
  and TMDB. Questions, plans, trailers and other people's films are left alone. Only a title nobody can place goes to the
  AI, a few times a day (`AI_A_DAY`, `AI_A_DAY_CLUB`).
- **Photos:** a ticket, a marquee, or anything else that shows they went (`backend/photos.py`). The backend fetches the picture from Discord, shrinks it, drops
  its location data and sends it to a Groq model that takes pictures, which copies out only the title, theatre, date, time
  and format. `backend/stubs.py` decides the rest: the film has to be one we list or TMDB knows; it
  counts at once whenever the film is, and becomes the check-in when it starts; one with no film we know, or a marquee with
  several and not just one on around then, gets 🤷, and tapping that asks its owner which it was. Limits: `A_DAY` a person, `A_DAY_CLUB` a club, and
  `PICTURES_PER_DAY` in `backend/ai.py` for the whole site.
- **Before it was on:** what people still in the server posted earlier is read too, newest first and silently: no reactions,
  messages or DMs. Typed messages are read daily until done (up to `OLDER_AI_A_DAY` AI questions a day), photos one every 45
  minutes (`older photos` in `PICTURES_PER_DAY`), so a long history takes days or weeks. The bot's log says how many were read.
  When the AI or Discord doesn't answer, it waits for another day; a message that fails on three days is left out.
- **What's kept:** those few facts and a fingerprint of the picture (so one photo doesn't count for two people), until the
  message is deleted. Deleting it takes the film back too. The picture isn't kept.
- **At Groq:** by default, what's sent may be logged for up to 30 days to look into errors or abuse. Turn on **Zero Data Retention** in Groq's console (Settings → Data Controls) to stop that.

## Run your own copy

For a club in another city (other theatres), run your own copy — site, scrapers and bot — from this repo
([deploying.md](deploying.md)), with your own Discord application. Your first server is the bot's
**home**: its channel is `DISCORD_CHANNEL_ID`, its club `DEFAULT_GROUP_ID`, and the bot registers it
when it starts; other clubs on your site then add the bot to their servers as above.

1. **Create the application.** discord.com/developers/applications → New Application. Under **Bot**,
   reset and copy the token (`DISCORD_BOT_TOKEN`).
2. **Turn on two privileged intents** (Bot → Privileged Gateway Intents):
   - **Message Content** — the typed `what is thy wisdom` trigger, quotes in the talk, and threads' messages
     reaching the site.
   - **Server Members** — who's in the server, so the site only ever names or pings members who are.

   No verification is needed under 100 servers; past that, Discord requires verifying the bot and approving
   both intents.
3. **Make it public** (Bot → Public Bot), so your clubs' admins can add it to their servers, and **invite
   it to your home server** (OAuth2 → URL Generator): scopes `bot` and `applications.commands`; permissions
   — at least in its channel — View Channel, Send Messages, Embed Links, Attach Files, Add Reactions, Read Message History, **Manage
   Webhooks**, **Create Public Threads** and **Send Messages in Threads** (those three are for screening
   threads; without them the bot DMs its owner once to say what's missing). Once the bot has started, Club settings → Discord server
   shows the same invite for everyone else.
4. **Settings** in `.env.production`: `DISCORD_BOT_TOKEN`, `DISCORD_CHANNEL_ID` (Developer Mode on, then
   right-click the channel → Copy Channel ID), `INTERNAL_API_TOKEN` (the same file feeds the backend),
   `DEFAULT_GROUP_ID` (`1` for a fresh install's club), `SITE_URL`, and optionally `GROQ_API_KEY`.
   All of them: [configuration.md](configuration.md).
5. **Start it:** `sudo docker-compose up -d --build bot`. The log names any setting it's missing. Slash
   commands are global: the first time, they can take up to an hour to appear in a server; changes after
   that show within a minute or two.
6. **Optional — Sign in with Discord** on the site: in the same application's OAuth2 tab copy the Client ID
   and Secret (`DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET`) and add the redirect
   `<FRONTEND_URL>/api/auth/discord/callback`.

Then, on the site, your club's admins choose which theatres announce drops, which games post (and how),
and members choose what they share — all off until someone turns it on.

**Taking a command away:** add it to `MOVED` in `bot/features/commands.py` in the same change. Discord can go on
offering it for a while, and whoever picks it is told where it is now. How often each command is used is
kept as a number a week, with no names and no clubs:

```bash
sudo docker-compose exec backend python -c "from app import app, CommandUse as C
with app.app_context(): [print(r.week_of, r.name, r.uses) for r in C.query.order_by(C.week_of.desc(), C.uses.desc())]"
```

**Developing:** make a second application for a test server and use its token locally. Never run a local
bot with the live server's token — two bots on one token fight over the connection and post twice.

## How it's built

```
bot/
├── bot.py           # starts the bot; gathers every feature's names (for the tests)
├── features/
│   ├── shared.py    # settings, the client and command tree, the API, failure messages, helpers,
│   │                #   shared autocompletes, the server → club map (club_of, channel_for, club()) —
│   │                #   and the registry of buttons and loops
│   ├── servers.py   # which club a command is for (the DM menu), /setup, joining and leaving servers
│   ├── chat.py      # quotes (and their screens in /club), the @-mention chatbot and its rate limits
│   ├── alerts.py    # schedule drops, the digest, "did you go?", alerts by DM, Alerts in /profile, and the list of new
│   │                #   showtimes and This week's digest in What the bot posts
│   ├── films.py     # /films: what's on, Find, theatres, a film, a showing, your plans
│   ├── schedule.py  # + Watchlist on a film's card, and the buttons on lists from before /films
│   ├── threads.py   # screening threads, and what members share: from the site, or said from Discord
│   ├── profile.py   # /profile: you, your stubs, stats, watchlist, taste, Privacy and account, and anyone else in the club
│   ├── members.py   # Members in /club: invite links, who's asking to join, a club admin's Edit member; Letterboxd in /profile; and telling someone what an admin changed for them
│   ├── diary_file.py # somebody's whole Letterboxd history, sent as a file in a DM
│   ├── stubs.py     # films people watched: Filmlinkd's posts, what members type and photograph, the emojis, Fix this film
│   ├── polls.py     # in /play: the polls, your ballot, New poll and its draft, and running one (answers, close, finalize); its channel post's Vote
│   ├── play.py      # /play: what's waiting on you, trivia, bingo and the quiz games (challenges, tournaments and polls have their own files)
│   ├── games.py     # the games' posts in the channel and their buttons
│   ├── commands.py  # where a command that's gone went (MOVED), and how often each is used
│   ├── menu.py      # the menus' frame: a message that redraws in place, Back, Home, Post it here, forms
│   ├── posting.py   # where each kind of answer starts, and the one way to post a card in the channel
│   ├── front_desk.py # /cinemabot (the menus' Home), what's on tonight, milestones, new stats
│   ├── challenges.py # in /play: Challenge someone, the lists, one challenge, backing, Who to challenge and roasts; its channel post, invite and match DMs
│   ├── closest.py   # in /play: Closest without going over: starting one, guessing, how it came out, and its post
│   ├── tournaments.py # in /play: Start a tournament, the lists, one tournament, backing; its channel post, invite DMs
│   ├── club.py      # /club, /leaderboard, Club settings, /help, who's in the server
│   └── admin.py     # the AI models, in /setup
├── api.py           # the backend's internal API client (autocompletes answer from its cache; one retry; slow calls logged)
├── embeds.py        # the messages and embeds the bot builds (and HELP_SECTIONS for /help)
├── film_embeds.py   # the ones only /films' screens use
├── play_embeds.py   # the ones only /play's screens use
├── people_embeds.py # the ones only /profile's screens use
├── club_embeds.py  # the ones only /club's screens use
├── icon_set.py      # the bot's own icons: uploads what's missing from icons/ as it starts, and how a message uses one
├── icons/           # the drawings, as pictures (frontend/brand/ui-icons.mjs makes them)
├── wording.py       # the sentences in the posts it makes by itself, when there's something to say, and the rules for them
├── how_to.py        # "how does bingo work?": what the AI is told, where each Help topic is in Discord, and what goes under the answer
├── llm.py           # the chatbot's model choice (lives in the backend; shared with the site)
└── quotes.py        # the original quote list (seeds an empty database)
```

The backend side is `backend/routes/internal/` (posts, schedule, plans, threads, people, games, admin, servers)
and `backend/discord_servers.py` (codes, connecting, the home server, status).

**Every route says who it's for.** The internal token says the bot is asking, not who for. A route that names a club's
people, or says what they did, plan, own or wrote, is `@club_only` (or asks `club_people`, both in `routes/internal/common.py`):
the bot sends who pressed (`m.who`, `discord_identity(interaction)`), and a request with nobody in it is refused. "In the
club's server right now" counts only when the server it names is that club's own (`pressed_there`). Where the
bot also makes a post for the club's channel from the answer, the route is `@club_or_channel`, and the bot says
so with `public=1` (`shared.PUBLIC`) and the club, never by leaving either out. `tests/backend/test_internal_access.py` has every
route in a table and fails on one that isn't there; `tests/bot/test_bot_strangers.py` presses everything as somebody outside the club.

**Every Discord question is about one club.** In the backend, `on_discord(user, group_id)`,
`present_user_ids(group_id)`, `split_present(users, group_id)` and `can_share(user, group_id)` all take
the club: being in one server never names you in another club's. In the bot, a command's club is `club()`
(set before it runs), and loops go `for group_id, _ in connected_clubs()` with `use_club(group_id)` and
`channel_for(group_id)`.

**Icons:** the bot has its own (`bot/icons`), kept by Discord as emoji that belong to the bot. They need no permission and
no setup: as it starts, the bot asks which ones Discord has and uploads the rest, so a restart sends nothing and a new drawing
goes up by itself. It waits 10 seconds at most, then starts and finishes in the background; if Discord won't have it, it tries
again in 10 minutes, in 2 hours, and at the next start. Until then messages go out in words, with a plain sign where one says something alone
(✅ ❌ 🔒 ⬜ 🟩, and 1. 2. 3. for places). Use one through `icon_set` (`lead`, `sign`, `place`, `square`), in a message's words, an embed's
description or a field's value, and nowhere else: titles aren't sure to show it, footers and lists don't, and a button with an icon Discord
doesn't know gets the whole message refused. `tests/discord_phone.py` checks every message for that. Most messages need none.
What has one: the question of the day, polls, challenges and tournaments start with theirs, so you can tell them apart in
the channel, and the first three on a leaderboard or in a tournament's standings are numbers in gold. Everything else is words, with 🍿 next to an amount.

**Adding to a menu:** a thing with something to show is a screen (`@menu.screen`), a thing that changes something is
an action (`@menu.action`), and words to type are a form (`@menu.form`). Whoever adds a screen that can be posted
writes its public card apart from the private one (`@screen.public`), so nothing of the asker's can end up in the
channel. `tests/discord_phone.py` is somebody in Discord with a menu open: it presses buttons by what they say and
checks every screen against Discord's limits.

**Adding a command:** put it in the feature it belongs to. One command per thing, with its choices
as options (`by:`, `period:`, like `/leaderboard`). One with several things to show is a menu (above), with options
that go straight to a screen (`/films film:`). There are no subcommands: a command that has them
can't run bare, and a menu does the same with less typing. A test holds that, and another Discord's 100-character limits
(one description too long and the whole sync fails). Buttons that must keep working after a restart
are `DynamicItem`s; list them (and any `tasks.loop`) in that module's `register(...)` call — a test fails
if one is missed. Add the command to `embeds.HELP_SECTIONS` (its test checks every command is listed) and,
if it changes what members can do, to the site's Help (`frontend/src/help.json`). Discord gives a command 3 seconds
to answer: acknowledge first (`interaction.response.defer()`), then call the backend. Autocompletes can't
ask for more time, so their `api.get` calls answer from the bot's cache (`api.quick`, set before each one runs). Tests drive commands
against the real backend with no Discord connection (`tests/bot/`, `helpers.patch_bot_api`; swap a bot
name such as the channel lookup with `helpers.patch_bot`).
