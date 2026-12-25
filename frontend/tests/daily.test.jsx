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
  expect(screen.getByText("The deepest of the 40 that fit")).toBeInTheDocument();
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
