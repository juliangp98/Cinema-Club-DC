// The page tours (7f): what each page can do, 3–6 spotlight steps on its real
// widgets, then a card to that page's part of Help (`help`: a Help section or
// topic id). Offered once per page (a card under its header), replayable from
// its ? button. Steps whose target isn't on screen (no club, a game that's
// off, phones) are skipped, as in the welcome tour.
// Which tour the page at `pathname` has (the ? in the top bar), or null.
const ROUTES = [[/^\/$/, "discover"], [/^\/calendar$/, "calendar"], [/^\/browse$/, "browse"], [/^\/theatres$/, "theatres"], [/^\/theatres\/[^/]+$/, "theatre"],
                [/^\/films\/[^/]+$/, "film"], [/^\/feed$/, "feed"], [/^\/play$/, "play"], [/^\/play\/puzzles(\/[^/]+)?$/, "play-puzzles"], [/^\/play\/challenges$/, "play-challenges"],
                [/^\/play\/trivia$/, "play-trivia"], [/^\/play\/bingo$/, "play-bingo"], [/^\/play\/games\/higher-lower$/, "play-higher-lower"], [/^\/club$/, "club"],
                [/^\/polls\/(?!new$)[^/]+$/, "poll"], [/^\/challenges\/[^/]+$/, "challenge"], [/^\/tournaments\/[^/]+$/, "tournament"],
                [/^\/me$/, "me"]];
// Play without a club is its own page (pages/OpenPlay.jsx), with its own tour.
export const tourFor = (pathname, inClub = true) => (!inClub && /^\/play(\/|$)/.test(pathname) ? "play-open" : ROUTES.find(([re]) => re.test(pathname))?.[1] || null);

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
    { target: ".film-club", title: "Your club", body: "Who's going, who wants to see it, and who's seen it." },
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
    { target: ".play-side, .play-strip", title: "Your kernels", body: "Your kernels as you earn them, what's left to earn today, this month's board and this week's movers." },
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
    { target: ".open-join", title: "With your club", body: "In a club your games earn kernels and keep your records, and there's bingo, polls, challenges and tournaments." },
  ] },
  "play-challenges": { title: "Challenges", help: "challenges", steps: [
    { target: ".ch-head", title: "Start one", body: "Challenge members to a game or a gauntlet for a pot of kernels, or start a tournament for three or more." },
    { target: ".near", title: "Closest without going over", body: "One film, and the whole club guesses what it made. The closest without going over wins. Start one any time there isn't one on." },
    { target: ".ch-arena", title: "Your record", body: "Your wins and losses, your nemesis and your best game, and the club's best." },
    { target: ".ch-scout", title: "Who to challenge", body: "Picked by your record, theirs and the kernels, with a game to try. Compare habits, or ask for a roast." },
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
      body: "The feed, every member, the leaderboard, the map of theatres and, for organizers and admins, the club's settings at the end. A number on Members is people asking to join." },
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
    { target: ".pv-manage", title: "Running the poll", body: "Organizers close voting, set the answers, finalize them (kernels to everyone's totals) and edit the poll here." },
  ] },
  challenge: { title: "a challenge", help: "challenges", steps: [
    { target: ".ch-actions", title: "Your move", body: "Accept, take a seat, or play: 30 seconds a question, the same questions as everyone else." },
    { target: ".ch-players", title: "Who's in", body: "Everyone's status, and the scores (as each finishes, or only at the end, as the challenge says)." },
    { target: ".ch-backing", title: "Back a player", body: "Not playing? Put kernels on who'll win, until the first player finishes." },
  ] },
  tournament: { title: "a tournament", help: "tournaments", steps: [
    { target: ".ch-actions", title: "Your move", body: "Join, take a seat or, once it's under way, play your match: a 1-v-1 challenge, 30 seconds a question." },
    { target: ".ch-players", title: "Who's in", body: "Seeds, who's still alive and, at the end, the places and the prizes." },
    { target: ".ch-backing", title: "Back a winner", body: "Not playing? Put kernels on who'll win it all, until the first match is decided." },
    { target: ".tour-bracket", title: "The bracket", body: "Every match: winners' and losers' brackets and the grand final, or the round robin's standings and its final. Tap a match to watch or play it." },
  ] },
  me: { title: "the Me page", help: "lists", steps: [
    { target: ".me-card", title: "You", body: "Your picture, name and a line about you, as your clubs see them." },
    { target: "#me-lists", title: "Your lists", body: "Your watchlist (films from your Letterboxd one say so) and what you're going to." },
    { target: '[data-tab="stubs"]', title: "Your stubs", body: "Every film you've seen, wherever that was, what they add up to, and your month on a card. Add one that's missing, or say where you saw one." },
    { target: '[data-tab="settings"]', title: "Settings", body: "A page each for your profile, taste, Letterboxd (your diary, and everything you ever logged, from one file), alerts, privacy, and account." },
    { target: ".me-links", title: "Your club, and more", body: "The Club page, theatres, other clubs, the tour and Help." },
  ] },
};
