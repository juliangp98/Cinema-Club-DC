# Tests

The whole site and bot, tested together: the real backend (Flask, on a copy of
an old database) and the real bot code (its calls go to the backend in-process,
so there's no server, no network and no Discord connection) — then the site's
own components (React, in a simulated browser, with the server faked).

```bash
tests/run.sh                         # everything (several minutes)
tests/run.sh -k discord              # tests whose names match
tests/run.sh backend/test_search.py  # one file
tests/run.sh -x -s                   # stop at the first failure, show prints
tests/run.sh frontend                # only the component tests
```

With no arguments it runs everything and exits non-zero if anything failed.

`run.sh` builds its own environment (`tests/.venv`, from `requirements.txt`) the
first time.

## Layout

| | |
|---|---|
| `backend/` | the site's API, by feature (`test_basics.py`, `test_search.py`, …) |
| `bot/` | the Discord bot's commands, buttons and loops |
| `fixtures/base.db` | an old database (real films and showtimes, fake accounts) every test starts from, so migrations are exercised too |
| `fixtures/scrapers/` | each venue's page or feed as it was served (trimmed to a few films, contact details removed), for `test_scraper_pages.py`. When a site changes, save a fresh copy here and update its test |
| `conftest.py` | per-test setup: a fresh database copy, a private uploads folder, cleared caches, module settings put back afterwards |
| `helpers.py` | `client(uid)` (signed-in test client), `H` (internal API header), `setup_db()`, `all_linked_present()`, `film_id()`, `patch_bot_api()`, `FakeInteraction`, `items_of()`, `seed_compare_pair()` |
| `fake_groq.py` | a stand-in for the AI provider (scripted replies, real error types) |
| `fake_discord.py` | a stand-in for Discord's API on this machine, for what the bot does as it starts (its icons) |
| `discord_phone.py` | somebody's Discord: types a command, presses a button or fills in a form by its id, and checks what comes back is something Discord takes |
| `all_buttons.py` | an id for every button, list, menu place and command the bot has, in that club; a new one goes in here |
| `bot/test_everyone.py` | every kind of person at every game, in Discord, by the bot's link and on the site: a new game or kind of person goes in its tables |
| `full_club.py` | a made-up club with something on every screen, and the words nobody outside it may read (`told(text)`) |
| `club_posts.py` | puts everything the bot posts by itself up in that club's channel, and in people's DMs |
| `crawler.py` | presses every button, picks from every list and fills in every form in the bot, as one person in one place, and says what broke. `bot/test_bot_crawl.py` sends it round (below) |
| `demo/` | a whole made-up club to click around in, and a script that acts out every game (below) |
| `../frontend/tests/` | component tests (Vitest + React Testing Library): a component renders, gets clicked like a person would, and what's on screen is checked. `support.jsx` has `mockApi(routes)` (a fake server; returns the calls made), `reply(status, json)` and `renderPage(ui, {route, shell})` |

## The demo club

Five made-up people, every game on, two months of history: for looking at the site by hand, or acting
out Play from end to end. It has a database of its own in `demo/scratch/` (never committed), and email,
Discord, push and the AI are switched off.

```bash
tests/.venv/bin/python tests/demo/build.py          # make it (again); --scrape adds today's real showtimes
tests/.venv/bin/python tests/demo/serve.py          # the backend on it, port 5001; run the frontend as usual
tests/.venv/bin/python tests/demo/signin.py morgan  # a sign-in link: morgan (admin), ben (organizer) or ana
tests/.venv/bin/python tests/demo/play.py           # members play on the site and in a pretend Discord; it checks as it goes
```

`DEMO_TMDB=1` in front of any of them allows TMDB lookups, with the token in `backend/.env.development`.
`backend/test_demo.py` builds it and plays part of it, so it keeps working.

## Going everywhere in the bot

`bot/test_bot_crawl.py` goes through every menu in the bot the way people do, about a minute of the suite. It fails on
an error, no answer, something Discord wouldn't take, a dead end, a Back or Home that goes somewhere else, a private
answer in the channel, the club's own things shown to somebody outside it, a button that's offered and then refused,
and a screen nothing leads to. New screens and buttons are walked without being listed; when it needs something for one
(what to type in a new box, something in the club to show), it says what and where.

```bash
CRAWL=all tests/run.sh bot/test_bot_crawl.py                 # everybody, everywhere, every choice, and with the club's games off: after a change to the menus
CRAWL='a member, a DM' tests/run.sh bot/test_bot_crawl.py    # one of those rounds
CRAWL_PAGES=/tmp/pages tests/run.sh bot/test_bot_crawl.py    # and write down every screen, to read them
```

All of it is 27 rounds, about an hour and a half in a row. Each round is one to seven minutes by itself, so it's quicker
to run them one by one, two or three at a time. The people and places are in `crawler.py`.

## Writing a test

Prefer small tests with plain `assert`s and a fixture for shared setup; see
`backend/test_basics.py` and `bot/test_bot_find_surprise.py`:

```python
from helpers import client, setup_db

def test_something(world):            # a fixture that seeds what you need
    r = client(world['member']).get('/api/...')
    assert r.status_code == 200
```

Every test starts from a fresh copy of `fixtures/base.db`, so tests never depend
on each other. Call `setup_db()` (or a fixture that does) before using the
database.

When later steps build on earlier ones, layer fixtures (`club` → `posted` →
…) rather than writing one long test; `backend/test_discord_sharing.py` and
`bot/test_bot_threads.py` show the pattern. Patch module settings and outside
calls with `monkeypatch` so nothing leaks into the next test.

## Writing a component test

New screens and changed ones get one alongside the backend test, in
`frontend/tests/<feature>.test.jsx` (see `saveSearch.test.jsx`):

```jsx
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { mockApi, renderPage } from "./support";

test("saving a search", async () => {
  const calls = mockApi({ "GET /api/searches": [], "POST /api/searches": { search: { id: 9 } } });
  renderPage(<SaveSearch apiBase="" groupId={1} query={{ format: "35mm" }} />);
  await userEvent.click(await screen.findByRole("button", { name: "🔔 Alert me" }));
  expect(calls.at(-1).method).toBe("POST");
});
```

Find things the way a person would (role and name, visible text), not by CSS class.
