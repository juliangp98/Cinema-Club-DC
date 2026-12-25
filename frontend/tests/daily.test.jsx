import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import DailyPuzzle from "../src/components/DailyPuzzle";
import { gamesNow } from "../src/components/ClubGames";
import { waitingItems } from "../src/ui/GamesSummary";
import { mockApi, renderPage, reply } from "./support";

// The day's puzzle (components/DailyPuzzle.jsx): the same way in and the same end for each game of it, and each one's own piece.

const film = (id, title) => ({ id, n: id, title, year: 1990 + id, poster_url: `https://image.tmdb.org/t/p/w500/${id}.jpg` });
const puzzle = (kind, label, play = null, results = null, most = 5) => ({ puzzle: { day: "2026-12-28", kind, label, blurb: "What it is.", most, play, results } });
const DONE = { everyone: { others: 9, beat: 67 }, streak: 3, club: [{ user: { id: 1, name: "Ana" }, said: "got all ten in a row", you: false }, { user: { id: 2, name: "Bo" }, said: "got 4 in a row", you: true }] };
const show = props => renderPage(<DailyPuzzle apiBase="" {...props} />);

const TILES = Array.from({ length: 16 }, (_, i) => film(i + 1, `Film ${i + 1}`));
const reels = (extra = {}) => ({ id: "p", turn: "t1", done: false, earned: 0, tiles: TILES, groups: [], left: 4, last: null, ...extra });

test("not begun: what it is, and Play; begun, sixteen films to pick four from", async () => {
  const calls = mockApi({ "GET /api/daily": puzzle("four_reels", "Four reels"), "POST /api/daily": puzzle("four_reels", "Four reels", reels()) });
  show({ groupId: 1 });
  expect(await screen.findByText(/Monday, Dec 28, up to 5 🍿/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Play" }));
  expect(calls.at(-1).body).toEqual({ group_id: 1, day: "2026-12-28", start: true });
  const films = within(await screen.findByRole("group", { name: "Films" }));
  expect(films.getAllByRole("button")).toHaveLength(16);
  const submit = screen.getByRole("button", { name: "Submit" });
  for (const n of [1, 2, 3]) await userEvent.click(films.getByRole("button", { name: `Film ${n}` }));
  expect(submit).toBeDisabled();
  for (const n of [5, 6]) await userEvent.click(films.getByRole("button", { name: `Film ${n}` }));      // a fifth does nothing
  expect(films.getAllByRole("button", { pressed: true }).map(b => b.textContent)).toEqual(["Film 1", "Film 2", "Film 3", "Film 5"]);
  await userEvent.click(submit);
  expect(calls.at(-1).body).toEqual({ group_id: 1, day: "2026-12-28", turn: "t1", pick: [1, 2, 3, 5] });
});

test("a group that's found goes up with its name, and the rest stay picked or not as they were", async () => {
  const group = { n: 0, name: "Directed by Ada", found: true, films: TILES.slice(0, 4) };
  mockApi({ "GET /api/daily": puzzle("four_reels", "Four reels", reels(), null, 0), "POST /api/daily": puzzle("four_reels", "Four reels", reels({ turn: "t2", tiles: TILES.slice(4), groups: [group], last: "found" }), null, 0) });
  show();
  const films = within(await screen.findByRole("group", { name: "Films" }));
  for (const n of [1, 2, 3, 4]) await userEvent.click(films.getByRole("button", { name: `Film ${n}` }));
  await userEvent.click(screen.getByRole("button", { name: "Submit" }));
  const found = within(await screen.findByRole("region", { name: "Directed by Ada" }));
  expect(found.getAllByRole("listitem")).toHaveLength(4);
  expect(screen.getByRole("status")).toHaveTextContent("That's a group. 4 mistakes left");
  expect(films.getAllByRole("button")).toHaveLength(12);
  expect(document.body.textContent).not.toContain("🍿");                                     // nobody's club: nothing's earned, so nothing says so
});

const FLOORS = ["Lobby", "Balcony", "Projection booth", "Basement", "The vault"].map((name, i) => ({ name, points: [10, 25, 45, 70, 100][i] }));
const cuts = (extra = {}) => ({ id: "p", turn: "c1", done: false, earned: 0, floors: FLOORS, of: 5, n: 0, log: [], points: 0, most: 500, seconds: 40, question: null, ...extra });
const ASK = { ask: "Name a film with Ada Marsh", photo: "https://image.tmdb.org/t/p/w185/a.jpg", name: "Ada Marsh", left: 40, not_one: null };
const VAULT = { ask: ASK.ask, how: "said", film: { title: "Deep One", year: 1981, poster_url: null, floor: 4, points: 100 }, fit: 40, deepest: [{ title: "Deeper", year: 1979, poster_url: "/d.jpg", floor: 4, points: 100 }] };

test("Deep cuts: a film typed, the wrong one said back, and the lift goes down to the right one's floor", async () => {
  const answers = [puzzle("deep_cuts", "Deep cuts", cuts({ turn: "c2", question: { ...ASK, not_one: "Titanic", left: 31 } })), puzzle("deep_cuts", "Deep cuts", cuts({ turn: "c3", n: 1, points: 100, log: [VAULT] }))];
  const calls = mockApi({ "GET /api/daily": puzzle("deep_cuts", "Deep cuts", cuts({ question: ASK })), "POST /api/daily": () => answers.shift() });
  show();
  const box = await screen.findByRole("textbox", { name: "A film" });
  expect(box).toHaveFocus();
  await userEvent.type(box, "Titanic{Enter}");
  expect(await screen.findByText("“Titanic” doesn't fit. Try another.")).toBeInTheDocument();
  expect(box).toHaveValue("");
  await userEvent.type(box, "deep one{Enter}");
  expect(calls.at(-1).body).toEqual({ day: "2026-12-28", turn: "c2", say: "deep one" });
  expect(await screen.findByText("Next question")).toBeInTheDocument();
  expect(document.querySelector(".lift-floors .here")).toHaveTextContent(/^The vault.*100$/);
  expect(document.querySelector(".cut-side")).toHaveTextContent("100 points, 4 questions to go");
  expect(screen.getByText("Some of the deepest, of the 40 that fit")).toBeInTheDocument();
});

test("out of time: what's in the box is their answer, and if it isn't one, it's over", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    const answers = [puzzle("deep_cuts", "Deep cuts", cuts({ turn: "c2", question: { ...ASK, not_one: "Tita", left: 0 } })), puzzle("deep_cuts", "Deep cuts", cuts({ turn: "c3", n: 1, log: [{ ...VAULT, how: "time", film: null }] }))];
    const calls = mockApi({ "GET /api/daily": puzzle("deep_cuts", "Deep cuts", cuts({ question: { ...ASK, left: 3 } })), "POST /api/daily": () => answers.shift() || puzzle("deep_cuts", "Deep cuts", cuts({ turn: "c3", n: 1, log: [{ ...VAULT, how: "time", film: null }] })) });
    show();
    fireEvent.change(await screen.findByRole("textbox", { name: "A film" }), { target: { value: "Tita" } });
    await act(async () => { await vi.advanceTimersByTimeAsync(3600); });
    await waitFor(() => expect(screen.getByText("Out of time.")).toBeInTheDocument());
    const sent = calls.filter(c => c.method === "POST").map(c => c.body);
    expect(sent.slice(0, 2)).toEqual([{ day: "2026-12-28", turn: "c1", say: "Tita" }, { day: "2026-12-28", turn: "c2", skip: true }]);
  } finally { vi.useRealTimers(); }
});

test("out of time and the site can't be reached: it's told again, until it hears", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    let tries = 0;
    const calls = mockApi({ "GET /api/daily": puzzle("deep_cuts", "Deep cuts", cuts({ question: { ...ASK, left: 1 } })),
      "POST /api/daily": () => { tries += 1; if (tries < 3) return reply(502, null); return puzzle("deep_cuts", "Deep cuts", cuts({ turn: "c3", n: 1, log: [{ ...VAULT, how: "time", film: null }] })); } });
    show();
    await screen.findByRole("textbox", { name: "A film" });
    await act(async () => { await vi.advanceTimersByTimeAsync(11000); });
    await waitFor(() => expect(screen.getByText("Out of time.")).toBeInTheDocument());
    expect(calls.filter(c => c.method === "POST").map(c => c.body.skip)).toEqual([true, true, true]);
  } finally { vi.useRealTimers(); }
});

const run = (extra = {}) => ({ id: "p", turn: "r1", done: false, earned: 0, of: 10, right: 2, last: null, by: "year", mode: "", history: [], current: { key: "a", title: "Vertigo", year: 1958 }, next: { key: "b", title: "Alien", year: null }, ...extra });

test("the daily run: how far you are, and before or after", async () => {
  const calls = mockApi({ "GET /api/daily": puzzle("run", "The run", run()), "POST /api/daily": puzzle("run", "The run", run({ turn: "r2", done: true, last: { right: false, paid: 0 }, next: { key: "b", title: "Alien", year: 1979 }, said: "got 2 in a row", earned: 1, worth: 1 }), { ...DONE, everyone: null, streak: 1, club: [] }) });
  show({ groupId: 1 });
  expect(await screen.findByRole("list", { name: "2 of 10 right" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Before 1958" }));
  expect(calls.at(-1).body).toMatchObject({ choice: "before", turn: "r1" });
  expect(await screen.findByText("You got 2 in a row. +1 🍿")).toBeInTheDocument();
  expect(document.querySelectorAll(".run-steps .got")).toHaveLength(2);
  expect(document.querySelectorAll(".run-steps .missed")).toHaveLength(1);
});

test("over: how it compares, the club's, and words to send that give nothing away", async () => {
  const user = userEvent.setup();
  mockApi({ "GET /api/daily": puzzle("run", "The run", run({ done: true, said: "got 4 in a row", earned: 2, worth: 2, right: 4, last: { right: false, paid: 0 }, next: { key: "b", title: "Alien", year: 1979 } }), DONE) });
  show({ groupId: 1 });
  expect(await screen.findByText("You got 4 in a row. +2 🍿")).toBeInTheDocument();
  expect(screen.getByText("Better than 67% of the 9 other people who've played today's.")).toBeInTheDocument();
  expect(screen.getByText("3 days in a row.")).toBeInTheDocument();
  const rows = within(screen.getByRole("list", { name: "The club" })).getAllByRole("listitem");
  expect(rows.map(r => r.className)).toEqual(["", "me"]);
  await user.click(screen.getByRole("button", { name: "Copy my result" }));
  expect(await screen.findByRole("button", { name: "Copied" })).toBeInTheDocument();
  const copied = await navigator.clipboard.readText();
  expect(copied).toBe("Cinema Club DC, Monday, Dec 28\nThe run: got 4 in a row\nhttps://cinemaclubdc.com/play/daily");
});

test("off in the club, none today, and one from an earlier day", async () => {
  mockApi({ "GET /api/daily": reply(404, { error: "Off.", code: "off" }) });
  const { unmount } = show({ groupId: 1, canRun: true });
  expect(await screen.findByRole("link", { name: "Turn it on in Club settings" })).toHaveAttribute("href", "/club?tab=settings&page=games");
  unmount();
  mockApi({ "GET /api/daily": { puzzle: null } });
  const second = show();
  expect(await screen.findByText("There's no puzzle today. There'll be one tomorrow.")).toBeInTheDocument();
  second.unmount();
  const seen = [puzzle("four_reels", "Four reels", reels()), puzzle("run", "The run")];
  mockApi({ "GET /api/daily": () => (seen.length > 1 ? seen.shift() : seen[0]), "POST /api/daily": reply(400, { error: "That was another day's puzzle. Today's is here now." }) });
  show();
  for (const n of [1, 2, 3, 4]) await userEvent.click(await screen.findByRole("button", { name: `Film ${n}` }));
  await userEvent.click(screen.getByRole("button", { name: "Submit" }));
  expect(await screen.findByText("That was another day's puzzle. Today's is here now.")).toBeInTheDocument();
  expect(screen.getByText("The run")).toBeInTheDocument();
});

test("it's on the list of what's waiting until it's done, and in the club's games", () => {
  const s = { polls: [], takes_part: true, puzzle: { label: "Four reels", done: false, begun: true } };
  expect(waitingItems(s)).toEqual([{ key: "d", icon: "puzzle", text: "Today's puzzle: Four reels", to: "/play/daily", action: "Go on" }]);
  expect(waitingItems({ ...s, puzzle: { ...s.puzzle, done: true } })).toEqual([]);
  expect(waitingItems({ ...s, takes_part: false })).toEqual([]);
  expect(gamesNow({ puzzle_enabled: true, bingo: { enabled: true } })).toBe("On: the day's puzzle and bingo");
});

// ── The four in components/daily/ ──

const GRID = (extra = {}) => ({ id: "p", turn: "g1", done: false, earned: 0, cols: ["1990s", "Comedy", "Drama"], rows: ["Ada", "Bo", "Cy"].map(name => ({ name, photo: null })),
                                cells: Array.from({ length: 9 }, (_, n) => ({ n, film: null })), left: 4, filled: 0, last: null, ...extra });

test("the grid: tap a square, type a film; why one doesn't fit; and what would have", async () => {
  const filled = GRID().cells.map(c => (c.n === 4 ? { n: 4, film: { title: "Heat", year: 1995, poster_url: null } } : c));
  const next = [GRID({ turn: "g2", left: 3, last: { cell: 4, right: false, why: "Ronin isn't it: it's from 1998." } }), GRID({ turn: "g3", left: 3, cells: filled, filled: 1, last: { cell: 4, right: true, title: "Heat" } })];
  const calls = mockApi({ "GET /api/daily": puzzle("grid", "The grid", GRID()), "POST /api/daily": () => puzzle("grid", "The grid", next.shift()) });
  const { unmount } = show();
  await screen.findByRole("button", { name: "Bo, Comedy: empty" });
  await userEvent.click(screen.getByRole("button", { name: "Bo, Comedy: empty" }));
  const box = screen.getByLabelText("Bo, Comedy");
  expect(box).toHaveFocus();
  await userEvent.type(box, "Ronin{Enter}");
  expect(calls.at(-1).body).toEqual({ day: "2026-12-28", turn: "g1", cell: 4, say: "Ronin" });
  expect(await screen.findByRole("status")).toHaveTextContent("Ronin isn't it: it's from 1998. 3 mistakes left");
  await userEvent.clear(box);
  await userEvent.type(box, "Heat{Enter}");
  expect(await screen.findByRole("button", { name: "Bo, Comedy: Heat (1995)" })).toBeDisabled();
  expect(screen.getByLabelText("Pick a square")).toHaveValue("");
  await userEvent.click(screen.getByRole("button", { name: "Cy, Drama: empty" }));
  expect(screen.getByLabelText("Cy, Drama")).toHaveFocus();                                 // one tap, and you're typing
  unmount();
  const over = GRID({ done: true, said: "filled 8 of the nine squares", filled: 8, cells: GRID().cells.map(c => (c.n ? { n: c.n, film: { title: `F${c.n}`, year: 1990, poster_url: null }, fit: 1, could: [] } : { n: 0, film: null, fit: 5, could: [{ title: "Clue", year: 1985 }] })) });
  mockApi({ "GET /api/daily": puzzle("grid", "The grid", over, { ...DONE, club: [] }) });
  show();
  expect(await screen.findByText(/Clue \(1985\) and 4 more/)).toBeInTheDocument();
});

test("timeline: a gap between any two, said by its years, and the one just placed", async () => {
  const strip = [1970, 1980].map((year, i) => ({ id: i, title: `Film ${year}`, year, poster_url: null, missed: i === 1, new: i === 1 }));
  const state = { id: "p", turn: "t1", done: false, earned: 0, strip, next: { id: 9, title: "Ran", poster_url: null }, right: 0, of: 9, n: 1, last: { right: false, title: "Film 1980", year: 1980 } };
  const calls = mockApi({ "GET /api/daily": puzzle("timeline", "Timeline", state), "POST /api/daily": puzzle("timeline", "Timeline", { ...state, turn: "t2" }) });
  show();
  expect(await screen.findByText(/Not there. Film 1980 came out in 1980./)).toBeInTheDocument();
  expect(screen.getAllByRole("button").map(b => b.getAttribute("aria-label"))).toEqual(["Before 1970", "Between 1970 and 1980", "After 1980"]);
  expect(document.querySelector(".strip-film.new.missed")).toHaveTextContent("1980");
  await userEvent.click(screen.getByRole("button", { name: "Between 1970 and 1980" }));
  expect(calls.at(-1).body).toMatchObject({ gap: 1, turn: "t1" });
});

test("connect two films: people, then films, back one, and a shorter way at the end", async () => {
  const from = { id: 1, title: "Alien", year: 1979, poster_url: null }, to = { id: 2, title: "Heat", year: 1995, poster_url: null }, ann = { id: 5, name: "Ann", photo: null };
  const at = (extra = {}) => ({ id: "p", turn: "k1", done: false, earned: 0, from, to, chain: [], of: "people", choices: [ann, { id: 6, name: "Bea", photo: null }], tried: 0, most: 10, connected: false, ...extra });
  const films = at({ turn: "k2", chain: [ann], of: "films", tried: 1, choices: [{ id: 7, title: "Ran", year: 1985, poster_url: null }] });
  const over = at({ turn: "k3", done: true, chain: [ann], tried: 4, connected: true, par: 1, way: [from, { id: 6, name: "Bea", photo: null }, to], choices: [], said: "connected them through 1 person after trying 4", worth: 2 });
  const answers = [films, over];
  const calls = mockApi({ "GET /api/daily": puzzle("connect", "Connect two films", at()), "POST /api/daily": () => { const a = answers.shift(); return puzzle("connect", "Connect two films", a, a.done ? { ...DONE, club: [] } : null); } });
  show();
  expect(await screen.findByText("Who from Alien?")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Go back one" })).toBeDisabled();
  await userEvent.click(within(screen.getByRole("group", { name: "People" })).getByRole("button", { name: /Ann/ }));
  expect(calls.at(-1).body).toMatchObject({ pick: 5, turn: "k1" });
  expect(await screen.findByText("Which of Ann's films?")).toBeInTheDocument();
  expect(screen.getByRole("status")).toHaveTextContent("9 more people to try");
  await userEvent.click(within(screen.getByRole("group", { name: "Films" })).getByRole("button", { name: /Ran/ }));
  expect(within(await screen.findByRole("list", { name: "One way there" })).getAllByText("Bea").at(-1)).toHaveTextContent("Bea");
});

test("marquee: letters by the keys or a keyboard, bulbs that go out, and solving it", async () => {
  const at = (extra = {}) => ({ id: "p", turn: "m1", done: false, earned: 0, board: [[null, null, "E"], ["-"]], used: [{ letter: "E", right: true }, { letter: "Z", right: false }], bulbs: 6, out: 1, hints: ["It came out in 1946."],
                                last: { letter: "Z", right: false, times: 0 }, solved: false, film: null, ...extra });
  const calls = mockApi({ "GET /api/daily": puzzle("marquee", "Marquee", at()), "POST /api/daily": puzzle("marquee", "Marquee", at({ turn: "m2" })) });
  show();
  expect(await screen.findByRole("img", { name: "5 of 6 bulbs lit" })).toBeInTheDocument();
  expect(screen.getByRole("img", { name: "blank blank E, -" })).toBeInTheDocument();
  expect(screen.getByRole("status")).toHaveTextContent("No Z. It came out in 1946.");
  expect(screen.getByRole("button", { name: "E" })).toBeDisabled();
  await userEvent.click(screen.getByRole("button", { name: "A" }));
  expect(calls.at(-1).body).toMatchObject({ letter: "A" });
  await waitFor(() => expect(screen.getByRole("button", { name: "B" })).toBeEnabled());
  await userEvent.keyboard("b");
  expect(calls.at(-1).body).toMatchObject({ letter: "B", turn: "m2" });
  const posts = calls.length;
  await userEvent.type(screen.getByRole("textbox", { name: "The title" }), "the big");               // typing a title names no letters
  expect(calls).toHaveLength(posts);
  await userEvent.click(screen.getByRole("button", { name: "Solve" }));
  expect(calls.at(-1).body).toMatchObject({ solve: "the big" });
});
