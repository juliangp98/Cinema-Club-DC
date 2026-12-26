# Cinema Club DC

A film club for the DC area's repertory and independent theatres — **[cinemaclubdc.com](https://cinemaclubdc.com)**.
It gathers every showtime from the area's theatres into one place, helps you find something worth seeing,
and lets a club of friends make plans, talk about films, and play games around them — on the site
and in the club's Discord server.

Anyone can browse what's playing. Clubs are private groups (ours is invite-only); members RSVP,
keep watchlists, check in after screenings, and earn 🍿 kernels.

---

## What's on the site

| Page | What it does |
|---|---|
| **Discover** (home) | Shelves of what's worth seeing — rare screenings and 35/70mm prints, last chances, openings, **For you** (from Your taste), double features, spotlights — plus one search bar (club members can describe what they want and tap Ask) and *Surprise me*. |
| **Browse** | Every film in a time window with filters: theatres and areas, genres, decade, format, time of day, rarity, runtime, mood, tickets (available, sold out, coming soon). Any search can be saved as an alert. |
| **Calendar** | Every showtime as an agenda, a week or a month, with the same filters. Announced films show on the day a theatre expects them. |
| **Film** and **Theatre** pages | A film's details, ratings, trailer and every showing; a theatre's map, what's on this week, and members' notes. |
| **Feed** | The club's activity: who's going where, check-ins (with Letterboxd ratings if shared), discussion, polls, weekly recaps, and the Monday digest of the week ahead (a club setting). |
| **Play** | The games hub: **puzzles** (one a day, the same for everybody, and all seven games any time, with or without an account), daily and anytime **trivia**, **repertory bingo** (a monthly card filled by screenings, with their posters — and Letterboxd diary entries, if the club allows), **quiz games** (Higher or lower, Who said it, Name the film, Guess from the reviews, Emoji plot), **polls and predictions** (kernel stakes, answers revealed live or all at once, voting deadlines), **challenges** (members against each other — one game or a gauntlet — for a pot of kernels, others backing a player, with stats and a "who should you challenge?" scout that roasts their movie habits), **tournaments** (double elimination or round robin + a final, with prizes), and **Records** for you, everyone and the club. Polls, challenges and tournaments also work **with friends**, outside any club: a name and a link, no account; and a club's own can be sent to somebody outside it the same way. |
| **Club** | Members (invite somebody with a link of your own; an organizer or admin says yes, no, or ignores it), the leaderboard, the club's theatres and settings (organizers and admins). |
| **Me** | Your plans and watchlist, **Your stubs** (every film you've seen, wherever that was; add one, or say where), **Your month** (or your year, on a card to save or post) and **Settings** — a page each for your profile, taste, Letterboxd, alerts, privacy and account. |
| **People** pages | A member's profile, taste match, stubs and game records (within your clubs). |
| **Help** | Every question answered, with links to the place; **Ask** answers in your own words (club members). Every page has a short tour (**?** in the top bar). |

Around the pages:

- **Alerts, all opt-in** — watchlist films booked or going on sale, saved searches, favorites booked,
  game reminders — in the bell, by email, Discord DM or phone push, as each member chooses.
- **Sold out and off sale** — sold-out showings are marked; one that disappears from a theatre's site
  stays listed as "Off sale — likely sold out", with RSVPs kept.
- **Discord** — any club can connect its own Discord server (Club settings → Discord server): the bot mirrors
  the site there for that club — slash commands for everything above, screening threads mirrored with
  the site's discussions, a Monday digest, game posts, and an @-mention chatbot. See
  [docs/discord-bot.md](docs/discord-bot.md).
- **Letterboxd** — connect your diary to check in automatically, fill bingo squares from home
  viewings, and show your ratings; bring in your whole history and your watchlist from Letterboxd's
  export, on the site or in a DM to the bot (for your own stubs, stats and picks: nobody else sees it).
- **Calendar feeds** — your plans (or your club's) in Google, Apple or Outlook calendar.
- **Cities** — every theatre is in a city (DC; New York's AMCs wait on AMC's API key) and an area of it;
  a showtime is on its city's clock. Cities, areas and theatres are data (`backend/cities.json`): adding
  Chicago, or another AMC or Regal, is an entry there, not code. The site then shows a city menu,
  groups theatres and clubs by city, and keeps every page, alert, digest and calendar on the right clock
  ([docs/scrapers.md](docs/scrapers.md#adding-a-city)).

### Theatres

Suns Cinema · AFI Silver · Alamo Drafthouse (DC Bryant Street, Crystal City) · Regal (Gallery Place,
Ballston Quarter, Majestic) · Smithsonian IMAX (Air & Space, Udvar-Hazy) · Avalon · National Gallery of
Art · Angelika (Mosaic, Union Market Pop-Up) · AMC (Georgetown, Hoffman Center). **New York:** AMC Lincoln Square,
Empire 25 and 34th Street; **New Jersey:** AMC Newport Centre and Clifton Commons. The AMCs switch on once AMC
authorizes the site's API key.
How each is read: [docs/scrapers.md](docs/scrapers.md).

---

## How it's built

- **Backend** — Flask, SQLAlchemy and SQLite (WAL), served by Gunicorn. Scrapers use requests,
  BeautifulSoup and curl_cffi; films are enriched from TMDB and OMDb; AI (Ask, in Help and the search bar,
  poll drafts, photos of tickets, the chatbot) runs on Groq.
- **Frontend** — React 18 and Vite, React Router; a hand-made UI kit (`frontend/src/ui`) with one set of
  design tokens. Admins can see every piece live at `/styleguide`.
- **Discord bot** — discord.py, talking to the backend's internal API only.
- **Deployment** — three Docker containers (backend, frontend on nginx, bot) on a Synology NAS behind a
  Cloudflare Tunnel.

```
├── backend/
│   ├── app.py                 # Flask app: config, sessions, roles, shared helpers; hands on what the areas below define
│   ├── screenings.py, attendance.py, sharing.py, polls.py   # Showtimes as people see them; watch history; what goes to Discord; polls
│   ├── emails.py, ai_shared.py, warming.py   # Sending email, this server's AI, keeping the public pages warm
│   ├── models.py              # The database tables
│   ├── migrations.py          # Bringing the database up to date on start (prepare_db)
│   ├── config_check.py        # Names unset settings at start
│   ├── routes/                # The site's API by area (auth, people, clubs, schedule, plans,
│   │   │                      #   social, polls, quizzes, alerts, help, discord)
│   │   └── internal/          # The bot's API by area (posts, schedule, threads, people, games, admin, servers)
│   ├── cities.json            # The cities, their areas and their theatres (data: add a theatre here)
│   ├── cities.py, places.py   # Reading it; "which theatres" and "what time is it there"
│   ├── discover.py            # Shelves, Browse, Calendar, digest picks
│   ├── notify.py              # Personal alerts: bell, Discord DM, email, push
│   ├── digest.py              # The Monday digest on the site: published weekly, the Feed card
│   ├── digest_sections.py     # What it lists: rare, new, about to go, two sections that take turns, by category or by day
│   ├── discord_servers.py     # Each club's Discord server: setup codes, connecting, the home server
│   ├── club_news.py           # What the bot posts there by itself: what's on tonight, milestones
│   ├── stat_news.py           # …somebody's new stats, and the word under a post when their stars for a film move
│   ├── quote_replies.py       # Who and what a message in the club's channel names, and the quote that answers it
│   ├── trivia.py, bingo.py, quizzes.py, stills.py, emoji_plots.py, emoji_list.py, review_clues.py, film_plots.py, made_ahead.py, play.py, share_lines.py, kernels.py, club_stats.py, tidbits.py, second_looks.py, years.py, recaps.py, person_recaps.py, chat_stats.py   # Games and standings, a month or a year on a card
│   ├── challenges.py, tournaments.py, stakes.py   # Playing each other, and what both share: stakes, seats, backing
│   ├── lobbies.py      # Polls, challenges and tournaments with no club: where they're kept, and what keeps them apart from every club's
│   ├── links.py        # A link to one of them for anybody it's sent to: what it opens, and what a guest of a club's sees
│   ├── closest.py                 # Closest without going over: what a film made, guessed by the whole club
│   ├── award_questions.py  # The question of the day after an awards night, from the club's ballot
│   ├── poll_ai.py, awards.py, poll_rules.py, poll_pictures.py, poll_sheets.py   # Polls: drafts, awards ballots, scoring, posters and photos
│   ├── bracket_pictures.py # A tournament's bracket as a picture for Discord
│   ├── rotation.py     # What comes up each day in a club: the day's puzzle's games and their order, the kinds of question of the day
│   ├── puzzles.py      # The puzzles: one a day for everybody, and any of them any time; the games are deep_cuts, four_reels, daily_run, grid, connect, marquee and timeline
│   ├── game_pages.py   # Play's Trivia, Higher or lower and Bingo pages: your numbers, history, the club's board
│   ├── letterboxd.py, taste.py, help_ai.py, help_chat.py, ai.py, …
│   ├── scraper.py + scrapers/ # One scraper per theatre chain, and the sync into the database
│   └── entrypoint.sh          # Docker start: prepare_db, settings check, gunicorn
├── bot/
│   ├── bot.py                 # Starts the bot
│   ├── features/              # By feature: shared, servers, chat, alerts, schedule, threads,
│   │                          #   profile, polls, admin, games, club
│   └── api.py, embeds.py, llm.py, quotes.py
├── frontend/src/
│   ├── pages/, components/    # The pages and their parts
│   ├── ui/                    # The UI kit (ui.css, Panel, Settings, SearchField, TicketRow, …)
│   ├── shell/                 # App shell: top bar, nav, tours, activity
│   └── help.json              # Help's questions and answers (Ask and CinemaBot answer from it)
├── tests/                     # pytest (backend + bot) and vitest (frontend): tests/run.sh
├── docs/                      # Configuration, deploying, the bot, scrapers, contributing
├── docker-compose.yml, Dockerfile.backend, Dockerfile.frontend, Dockerfile.bot
└── .env.production.example    # Every setting, with where to get it
```

---

## Running it locally

You need Python 3.12 and Node 20.

```bash
# Backend (http://localhost:5001)
cd backend
python3.12 -m venv venv
./venv/bin/pip install -r requirements.txt
cp .env.example .env.development        # set ADMIN_EMAIL to your address
./venv/bin/python app.py
```

```bash
# Showtimes (a full run takes 10–15 minutes; --only suns,afi for a quick one)
cd backend
./venv/bin/python scraper.py --only suns,afi
```

```bash
# Frontend (http://localhost:5173, proxies /api to :5001)
cd frontend
npm install
npm run dev
```

Sign in with your `ADMIN_EMAIL`: without email settings, the sign-in link prints in the backend's
console. Every setting is optional locally — the backend names what's missing when it starts.

Tests: `tests/run.sh` (everything), `tests/run.sh -k discord`, `tests/run.sh frontend`.

---

## Docs

- [Configuration](docs/configuration.md) — every setting, what it's for and where to get it
- [Deploying](docs/deploying.md) — Docker on a NAS, a domain through Cloudflare, scheduled scrapes, updates and backups
- [The Discord bot](docs/discord-bot.md) — what it does, its commands, and setting it up for your own server
- [Challenges and tournaments](docs/challenges.md) — members against each other, brackets, scouting and roasts: the rules, who sees what, the code
- [Scrapers](docs/scrapers.md) — each theatre, how it's read, sold-out handling, adding a theatre
- [Contributing](docs/contributing.md) — the dev setup, tests, the UI kit and house rules
- [Tests](tests/README.md) — how the suite is laid out

**Start a club in your city:** the whole stack — site, bot and scrapers — runs from this repo.
Put your city and theatres in `backend/cities.json`, then follow [Deploying](docs/deploying.md) and
[The Discord bot](docs/discord-bot.md).
