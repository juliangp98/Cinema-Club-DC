// The page tours (7f): what each page can do, 3–6 spotlight steps on its real
// widgets, then a card to that page's part of Help (`help`: a Help section or
// topic id). Offered once per page (a card under its header), replayable from
// its ? button. Steps whose target isn't on screen (no club, a game that's
// off, phones) are skipped, as in the welcome tour.
// Which tour the page at `pathname` has (the ? in the top bar), or null.
const ROUTES = [[/^\/$/, "discover"], [/^\/calendar$/, "calendar"], [/^\/browse$/, "browse"], [/^\/theatres$/, "theatres"], [/^\/theatres\/[^/]+$/, "theatre"],
                [/^\/films\/[^/]+$/, "film"], [/^\/feed$/, "feed"], [/^\/play$/, "play"], [/^\/play\/puzzles(\/[^/]+)?$/, "play-puzzles"], [/^\/play\/challenges$/, "play-challenges"],
                [/^\/play\/trivia$/, "play-trivia"], [/^\/play\/bingo$/, "play-bingo"], [/^\/play\/games\/higher-lower$/, "play-higher-lower"], [/^\/play\/polls$/, "play-polls"],
                [/^\/play\/games$/, "play-games"], [/^\/play\/records$/, "play-records"], [/^\/play\/kernels$/, "play-kernels"], [/^\/play\/friends$/, "play-friends"],
                [/^\/club$/, "club"], [/^\/groups$/, "groups"], [/^\/polls\/(new|[^/]+\/edit)$/, "poll-editor"], [/^\/polls\/[^/]+$/, "poll"], [/^\/challenges\/[^/]+$/, "challenge"], [/^\/tournaments\/[^/]+$/, "tournament"],
                [/^\/me$/, "me"]];
// Play without a club is its own page (pages/OpenPlay.jsx), with its own tour. With friends is the same for everybody.
export const tourFor = (pathname, inClub = true) => (!inClub && /^\/play(\/|$)/.test(pathname) && pathname !== "/play/friends" ? "play-open" : ROUTES.find(([re]) => re.test(pathname))?.[1] || null);

export const PAGE_TOURS = {
  discover: { title: "Discover", help: "finding", steps: [
    { target: "#site-search", title: "Search, or just ask",
      body: "Type a film, person, theatre or genre, or describe what you're in the mood for (\"a 70mm epic this weekend\") and tap Ask." },
    { target: "#shelf-for-you", title: "For you",
      body: "Films in the next two weeks that fit Your taste, each with why. Tap “Not for me” on any that miss." },
    { target: "#surprise", title: "Surprise me",
      body: "One pick for tonight, tomorrow or the weekend. Spin again for another." },
    { target: ".club-week", title: "This week in the club",
      body: "What your club's going to, wants to see and is voting on." },
    { target: ".discover .shelf:not(#shelf-for-you)", title: "Shelves",
      body: "Rare screenings, film prints, last chances, spotlights and double features. “See all” opens each in Browse." },
  ] },
  calendar: { title: "the Calendar", help: "plans", steps: [
    { target: ".cal-bar", title: "Your view",
      body: "Agenda, week or month, and arrows to step through time. Tap the date to come back to today." },
    { target: "#calendar-filters", title: "Filters",
      body: "Theatres, tickets, film prints, late shows, what the club's going to. Coming soon shows what's announced but not on sale yet." },
    { target: ".cal-tile, .cal-time", title: "Make a plan",
      body: "Tap any showing to RSVP Going or Maybe, see who's going, and discuss it with the club." },
  ] },
  browse: { title: "Browse", help: "search", steps: [
    { target: ".browse-when", title: "When", body: "Tonight, this weekend, the next two weeks or the month." },
    { target: "#browse-tickets", title: "Tickets", body: "All, available, sold out, or coming soon." },
    { target: "#browse-filters", title: "Filters, sort and alerts",
      body: "Theatre, region, on film, decade, genre, mood and more. Alert me saves the search: you'll hear when a theatre books a film that fits." },
    { target: ".browse .poster-grid", title: "The films", body: "Each with its next showing. Every view is a link you can share." },
  ] },
  theatres: { title: "the map", help: "theatre-map", steps: [
    { target: ".theatres .seg", title: "Choose a view",
      body: "What plays at each theatre, or how many showings are left tonight. In a club, who goes where too." },
    { target: ".theatres-stage", title: "Tap a theatre",
      body: "In a club, the bigger the bubble, the more the club has been there this year, and its color is whoever holds the keys." },
    { target: ".map-holders", title: "The keys",
      body: "Whoever has been to a theatre the most this year holds its keys, from three visits up. A tie leaves them where they are." },
    { target: ".theatres-list", title: "Every theatre", body: "What's coming at each, by area. Tap a name for its page." },
  ] },
  theatre: { title: "this theatre's page", help: "film-theatre-pages", steps: [
    { target: ".theatre-where", title: "Getting there", body: "The address, maps and the theatre's own site." },
    { target: ".theatre-notes", title: "What members say",
      body: "Notes from your club's check-ins here: gorgeous prints, sound trouble, great Q&As." },
    { target: "#shelf-for-you", title: "For you here", body: "What's playing here that fits Your taste." },
    { target: ".theatre-page .browse-tickets", title: "Everything in the next month",
      body: "Filter by tickets, or open the whole month in Browse." },
  ] },
  film: { title: "a film's page", help: "film-theatre-pages", steps: [
    { target: ".film-actions", title: "Keep track",
      body: "＋ Watchlist it, even before it's booked, and you can hear when a theatre books it or tickets go on sale." },
    { target: ".film-club", title: "Your club", body: "Who's going, who wants to see it, who's seen it, what you've all given it and its place among the films the club has rated." },
    { target: ".film-venues", title: "Where it's playing", body: "Pick a theatre to see just its showings." },
    { target: ".film-days", title: "Pick a showing", body: "Tap a time to RSVP, see who's going and discuss it." },
  ] },
  feed: { title: "the feed", help: "feed", steps: [
    { target: "#feed-filters", title: "What to show", body: "Everything, or one kind: screenings, films people logged on Letterboxd, polls, games, the Monday digests and more." },
    { target: ".feed-card", title: "The club's activity",
      body: "Plans, check-ins and comments, newest first, with a marker for what's new since you were last here." },
    { target: ".feed-kernels-btn", title: "Give kernels",
      body: "Reward what someone did on a screening: 10 to give and 3 to take each week." },
    { target: ".games-rail, .feed-strip", title: "Waiting for you", body: "The question of the day, polls to vote in, and your kernels." },
  ] },
  play: { title: "Play", help: "games", steps: [
    { target: ".play-turn", title: "Your turn", body: "Everything waiting on you, with one button each: the day's puzzle, the question of the day, polls to vote in, challenge invites, your matches." },
    { target: ".play-tiles", title: "Every game", body: "A tile for each part of Play, with what's new in it. Tap one for its page." },
    { target: ".route-tabs", title: "Play's pages", body: "The day's puzzle, challenges, trivia, bingo, polls, the quiz games, records and your kernels, each on its own page." },
    { target: ".play-side, .play-strip", title: "Your kernels", body: "Ten to start with, and more as you earn them, what's left to earn today, this month's board and this week's movers." },
  ] },
  "play-puzzles": { title: "the puzzles", help: "daily-puzzle", steps: [
    { target: ".daily-puzzle", title: "One a day", body: "The same for everybody, and another game from one day to the next. You play it once, and nothing you do is posted." },
    { target: ".any-time", title: "Any time", body: "Every one of the games, as many as you like. New one leaves the one you're in for another." },
    { target: ".reel-tiles", title: "Sixteen films", body: "Tap four that go together, then Submit. Some would fit two groups, but only one answer works for all sixteen." },
    { target: ".chain", title: "The chain", body: "Pick somebody in the film, then another film of theirs, until you're at the other end. Everybody you try counts." },
    { target: ".daily-results", title: "How it went", body: "What you earned, how that compares, and the club's results. Copy yours to send it: it gives nothing away." },
  ] },
  "play-open": { title: "Play", help: "open-games", steps: [
    { target: ".daily-puzzle", title: "Today's puzzle", body: "One a day, the same for everybody, and another game from one day to the next." },
    { target: ".open-games", title: "Film games", body: "Press Play on any of them. There's no account to make, and everyone gets the same rounds, new every day." },
    { target: ".open-games .seg, .open-games .ui-select", title: "Ways to play", body: "Some have more than one: go by running time instead of the year, keep to a decade, finish the line, or pick a level." },
    { target: ".open-friends", title: "With friends", body: "Make a poll or a challenge, send the link, and anybody can join in with just a name. No account for you or for them." },
    { target: ".open-join", title: "With your club", body: "In a club your games earn kernels and keep your records, and there's bingo and a board to climb." },
  ] },
  "play-challenges": { title: "Challenges", help: "challenges", steps: [
    { target: ".ch-head", title: "Start one", body: "Challenge members to a game or a gauntlet for a pot of kernels, or start a tournament for three or more." },
    { target: ".near", title: "Closest without going over", body: "One film, and the whole club guesses what it made. The closest without going over wins. Start one any time there isn't one on." },
    { target: ".ch-arena", title: "Your record", body: "Your wins and losses, your nemesis and your best game, and the club's best." },
    { target: ".ch-scout", title: "Who to challenge", body: "Picked by your record, theirs and the kernels, with a game to try. Compare habits, or ask for a roast." },
    { target: ".play-outside", title: "Friends outside the club", body: "Start one with friends instead: whoever has the link plays, with just a name." },
  ] },
  "play-friends": { title: "With friends", help: "with-friends", steps: [
    { target: ".friends-start", title: "Start something", body: "A poll, a challenge or a tournament that isn't any club's. A name is all it takes, and you send the link." },
    { target: ".friends-lobby", title: "What's going on", body: "What you've started, then what friends have sent you, with what's left for you to do on each." },
    { target: ".friends-people", title: "Standings", body: "Everybody who's come by one of the links, by the kernels won in here. If you started it, you can take somebody out." },
    { target: ".friends-keep", title: "Keep it", body: "It's in this browser for 90 days after your last visit. An email or Discord makes it yours for good, on any device." },
  ] },
  "play-polls": { title: "Polls", help: "polls", steps: [
    { target: ".play-actions", title: "Make one", body: "Organizers and admins: describe it and the AI drafts it, take a ready-made awards ballot, or build it by hand." },
    { target: ".pv-cards", title: "The polls", body: "Open ones first, with how far you've got on each, then the ones that are over and who won." },
    { target: ".play-outside", title: "Friends outside the club", body: "A poll of your own, that anybody with the link can vote in. Every poll here has a link to send, too." },
  ] },
  "play-games": { title: "the quiz games", help: "quiz-games", steps: [
    { target: ".quiz-games", title: "The games", body: "Each one the club has on, with a round whenever you like. Some ask how you want to play first." },
    { target: ".quiz-games .seg, .quiz-games .ui-select", title: "Ways to play", body: "By running time or what a film made instead of the year, the cast instead of a still, one decade, one series." },
    { target: ".route-tabs", title: "There's more", body: "The day's puzzle, trivia and challenges have pages of their own up here." },
  ] },
  "play-records": { title: "the records", help: "records", steps: [
    { target: ".records-head", title: "When", body: "This month, this year or all time." },
    { target: "#records-you", title: "Yours", body: "Every game you've played here, and your best at each." },
    { target: "#records-everyone", title: "Everyone's", body: "The club side by side. Tap a column to sort by it." },
    { target: "#records-club", title: "The club's", body: "What all of you add up to." },
  ] },
  "play-kernels": { title: "your kernels", help: "earn-kernels", steps: [
    { target: "#kernels", title: "Yours", body: "What you have and where it came from, the 10 everybody starts with among them, and how to earn more." },
    { target: ".play-kernels .play-board", title: "This month's board", body: "The top five, and you. What you started with doesn't count here, only what you've earned." },
    { target: ".route-tabs", title: "Play's pages", body: "Every game that pays has a page up here." },
  ] },
  "poll-editor": { title: "making a poll", help: "make-a-poll", steps: [
    { target: ".pv-ask", title: "Describe it", body: "Say what it's about and the AI drafts it, or tap a ready-made awards ballot. You can change everything before it's out." },
    { target: ".pv-form .pv-row", title: "What kind", body: "An opinion, or a prediction with right answers you'll mark later. Then how it's scored, and when answers show." },
    { target: ".pv-deadline", title: "When it closes", body: "When you say so, or by itself at a time you set." },
    { target: ".pv-edit-cat, .pv-edit-fold", title: "The questions", body: "A question and its answers. Type a film or a person and pick them for the poster or the photo. Add as many as you like." },
  ] },
  groups: { title: "Clubs", help: "clubs", steps: [
    { target: ".clubs-yours", title: "Your clubs", body: "The ones you're in, and any that have invited you. Open one to go there." },
    { target: ".clubs-find", title: "Find one", body: "Clubs that are listed. Asking to join tells whoever runs it, and they say yes or no." },
    { target: ".clubs-start", title: "Start your own", body: "Pick its theatres, invite people with a link, and connect your Discord server from its settings." },
  ] },
  "play-trivia": { title: "Trivia", help: "trivia", steps: [
    { target: ".trivia-card", title: "Question of the day", body: "One for the whole club, from trivia or any other game that's on: a poster to pick, films to put in order, a still, a line. One try; the harder it is, the more it pays." },
    { target: ".trivia-another", title: "Anytime questions", body: "More whenever you like, if your club has them on. Pick a level, or leave it on Any." },
    { target: "#trivia-you", title: "Your numbers", body: "Right answers, accuracy and your streak of daily questions, by difficulty, for this month, this year or all time." },
    { target: "#trivia-club", title: "The club", body: "Who's answered the most right. Your row is in gold." },
  ] },
  "play-higher-lower": { title: "Higher or lower", help: "quiz-games", steps: [
    { target: ".quiz-game", title: "Your run", body: "Did the next film come out before or after? A miss ends the run. Before you start, pick how to play: by year, by what they made or cost, by scores, Oscars or running time, a bit of everything, or one series or decade." },
    { target: "#hl-you", title: "Your runs", body: "Your best streak, your average and your best at each way to play." },
    { target: "#hl-club", title: "The club's best", body: "Everyone's longest run this month, this year or all time." },
  ] },
  "play-bingo": { title: "Bingo", help: "bingo", steps: [
    { target: ".bingo-card", title: "This month's card", body: "It fills in by itself as you check in to screenings, with the poster of the film that filled each square." },
    { target: "#bingo-you", title: "Your bingo", body: "Cards played, lines, full cards and kernels, your best month and the square you fill most." },
    { target: "#bingo-club", title: "The club", body: "Who's filled the most cards." },
  ] },
  club: { title: "the Club page", help: "club", steps: [
    { target: ".route-tabs", title: "Your club's pages",
      body: "The feed, every member, the leaderboard (of members, and of every film you've rated), the map of theatres and, for organizers and admins, the club's settings at the end. A number on Members is people asking to join." },
    { target: ".club-tonight", title: "The next plan", body: "What people are going to tonight, or next this week. I'm in adds you; tap the title to talk about it." },
    { target: ".club-month", title: "The month so far", body: "Who's seen how many films, and what stood out, on a ticket or two when there's something to say. See the card is the same as a picture, for any month or year. Under it, the last films anyone saw." },
    { target: ".members", title: "Members", body: "Tap anyone for their page. Invite someone gives you a link of your own to send. Whoever's asking to join is on top, for organizers and admins, and admins have Edit on each row." },
    { target: ".club-settings .set-pages", title: "Settings",
      body: "A page for each part of the club, and what it's set to now: its theatres and games, what the bot posts, who sees its answers, and the Discord server. What's waiting for your OK is on top." },
  ] },
  poll: { title: "a poll", help: "polls", steps: [
    { target: ".pv-tabs", title: "Vote or see results", body: "Switch between your ballot, how everyone voted (with the answers once they're in, all at once or live as they come) and the standings." },
    { target: ".pv-progress", title: "Your progress", body: "Picks save as you go. Finish any time before voting closes. If the poll has Locks, it counts the ones you have left. In a live poll, a category closes once its answer is in." },
    { target: ".pv-jump", title: "Categories", body: "Jump to any category; the filled dots are ones you've picked." },
    { target: ".send-link-panel, .send-link-more", title: "Send it to somebody", body: "Its link lets anybody vote with just a name. They see this poll and nothing else of the club's." },
    { target: ".pv-manage", title: "Running the poll", body: "Whoever runs it closes voting, sets the answers, finalizes them (kernels to everyone's totals) and edits the poll here." },
  ] },
  challenge: { title: "a challenge", help: "challenges", steps: [
    { target: ".ch-actions", title: "Your move", body: "Accept, take a seat, or play: 30 seconds a question, the same questions as everyone else." },
    { target: ".send-link-panel, .send-link-more", title: "Fill the seats", body: "Its link lets somebody take an open seat with just a name, when there's no stake." },
    { target: ".ch-players", title: "Who's in", body: "Everyone's status, and the scores (as each finishes, or only at the end, as the challenge says)." },
    { target: ".ch-backing", title: "Back a player", body: "Not playing? Put kernels on who'll win, until the first player finishes." },
  ] },
  tournament: { title: "a tournament", help: "tournaments", steps: [
    { target: ".ch-actions", title: "Your move", body: "Join, take a seat or, once it's under way, play your match: a 1-v-1 challenge, 30 seconds a question." },
    { target: ".send-link-panel, .send-link-more", title: "Fill the seats", body: "Its link lets somebody take an open seat with just a name, when there's no entry to pay." },
    { target: ".ch-players", title: "Who's in", body: "Seeds, who's still alive and, at the end, the places and the prizes." },
    { target: ".ch-backing", title: "Back a winner", body: "Not playing? Put kernels on who'll win it all, until the first match is decided." },
    { target: ".tour-bracket", title: "The bracket", body: "Every match: winners' and losers' brackets and the grand final, or the round robin's standings and its final. Tap a match to watch or play it." },
  ] },
  me: { title: "the Me page", help: "lists", steps: [
    { target: ".me-card", title: "You", body: "Your picture, name and a line about you, as your clubs see them." },
    { target: "#me-lists", title: "Your lists", body: "Your watchlist (films from your Letterboxd one say so) and what you're going to." },
    { target: '[data-tab="stubs"]', title: "Your stubs", body: "Every film you've seen, wherever that was, what they add up to, your stars next to everyone's, and your month on a card. Add one that's missing, or say where you saw one." },
    { target: '[data-tab="settings"]', title: "Settings", body: "A page each for your profile, taste, Letterboxd (your diary, and everything you ever logged, from one file), alerts, privacy, and account." },
    { target: ".me-links", title: "Your club, and more", body: "The Club page, theatres, other clubs, the tour and Help." },
  ] },
};
