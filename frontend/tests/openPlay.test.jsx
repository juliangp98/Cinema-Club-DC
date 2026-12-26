import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import App from "../src/App";
import OpenPlay from "../src/pages/OpenPlay";
import FromDiscord from "../src/pages/FromDiscord";
import { PAGE_TOURS, tourFor } from "../src/shell/pageTours";
import { mockApi, renderPage, reply } from "./support";

// Play for anybody who isn't in a club: the film games with nothing asked first (pages/OpenPlay.jsx), and the link from
// the bot's menu that signs its presser in (pages/FromDiscord.jsx).

const film = (key, title, year) => ({ key, title, year, poster_url: null });
const game = (kind, label, extra = {}) => ({ kind, label, blurb: `About ${label}.`, each: 1, by_step: false, modes: [], nothing: null, round: null, ...extra });
const GAMES = [game("higher_lower", "Higher or lower", { modes: [{ value: "", label: "Years" }, { value: "runtime", label: "Running times" }] }), game("still", "Name the film", { by_step: true }), game("trivia", "Trivia")];
const run = (extra = {}) => ({ id: "ab1", visitor: true, turn: "2-1", kind: "higher_lower", label: "Higher or lower", done: false, score: 0, earned: 0, each: 1, by_step: false, left_today: null, last: null,
                               by: "year", mode: "", history: [], current: film("a", "Vertigo", 1958), next: film("b", "Alien", null), ...extra });

beforeEach(() => localStorage.clear());

test("no account, no question: press Play, and a run's best stays on this device", async () => {
  const calls = mockApi({ "GET /api/open": { games: GAMES }, "POST /api/open/start": run(),
    "POST /api/open/answer": run({ done: true, score: 4, last: { right: false, paid: 0 }, picked: "before", next: film("b", "Alien", 1979) }) });
  const { unmount } = renderPage(<OpenPlay user={null} apiBase="" />);
  const panel = within((await screen.findByText("Higher or lower")).closest("section"));
  await userEvent.click(panel.getByRole("button", { name: "Running times" }));
  await userEvent.click(panel.getByRole("button", { name: "Play" }));
  expect(calls.at(-1)).toEqual({ method: "POST", path: "/api/open/start", body: { kind: "higher_lower", mode: "runtime" } });
  await userEvent.click(await panel.findByRole("button", { name: "Before 1958" }));
  expect(calls.filter(c => c.method === "POST").at(-1).body).toEqual({ round_id: "ab1", choice: "before", turn: "2-1" });
  expect(await panel.findByRole("status")).toHaveTextContent("Not quite. Streak: 4.");
  expect(panel.getByText("Your best run here: 4")).toBeInTheDocument();
  expect(panel.getByRole("status").closest("section").textContent).not.toContain("🍿");         // nothing's earned, so nothing says so
  unmount();
  renderPage(<OpenPlay user={null} apiBase="" />);
  expect(await screen.findByText("Your best run here: 4")).toBeInTheDocument();
});

test("the way to a club is under them: sign in, or find one", async () => {
  mockApi({ "GET /api/open": { games: GAMES } });
  const { unmount } = renderPage(<OpenPlay user={null} apiBase="" />);
  expect(await screen.findByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/signin?next=%2Fplay");
  unmount();
  renderPage(<OpenPlay user={{ id: 3, name: "Nia" }} apiBase="" />);
  expect(await screen.findByRole("link", { name: "Find or start a club" })).toHaveAttribute("href", "/groups");
});

test("points, not kernels, for a still; and the game an address was for comes first", async () => {
  const still = { id: "s1", visitor: true, turn: "2-1", kind: "still", label: "Name the film", done: false, score: 0, by_step: true, left_today: null, last: null, step: 1, steps: 3, worth: 3,
                  image: "/api/open/still/4-1-x.jpg", options: ["Heat", "Alien", "Ran", "Jaws"] };
  mockApi({ "GET /api/open": { games: GAMES.map(g => (g.kind === "still" ? { ...g, round: still } : g)) } });
  renderPage(<OpenPlay user={null} apiBase="" focus="trivia" />);
  expect(await screen.findByText(/worth 3 points now/)).toBeInTheDocument();
  expect([...document.querySelectorAll(".open-games .ui-panel-title")].map(t => t.textContent)).toEqual(["Trivia", "Higher or lower", "Name the film"]);
});

test("closed", async () => {
  mockApi({ "GET /api/open": { games: [] } });
  renderPage(<OpenPlay user={null} apiBase="" />);
  expect(await screen.findByText("The games are only open to club members right now.")).toBeInTheDocument();
});

test("not answering: another go", async () => {
  mockApi({ "GET /api/open": reply(400, {}) });
  renderPage(<OpenPlay user={null} apiBase="" />);
  expect(await screen.findByRole("button", { name: /Try again/ })).toBeInTheDocument();
});

test("in the app: /play and its game pages are open, a club's own aren't", async () => {
  const quiet = { "GET /api/auth/me": { user: null }, "GET /api/open": { games: GAMES }, "GET /api/cities": { default: "dc", cities: [] }, "GET /api/auth/providers": { discord: false } };
  const friends = { "GET /api/friends": { on: true, name: null, guest: false, signed_in: false, starter: 10, lobbies: [] } };
  for (const [path, at] of [["/play", "/play"], ["/play/trivia", "/play/trivia"], ["/play/games/higher-lower", "/play/games/higher-lower"], ["/play/bingo", "/play"], ["/play/kernels", "/play"],
    ["/play/polls", "/play/friends"], ["/play/challenges", "/play/friends"], ["/polls/new", "/play/friends"]]) {
    mockApi({ ...quiet, ...friends });
    window.history.replaceState(null, "", path);
    const { unmount } = render(<App />);
    expect(await screen.findByText(at === "/play/friends" ? /anybody can join in with just a name/ : /Film games for anybody/)).toBeInTheDocument();
    expect(window.location.pathname).toBe(at);
    unmount();
  }
});

test("its tour is its own", () => {
  expect(tourFor("/play", false)).toBe("play-open");
  expect(tourFor("/play/trivia", false)).toBe("play-open");
  expect(tourFor("/play")).toBe("play");
  expect(tourFor("/calendar", false)).toBe("calendar");
  expect(PAGE_TOURS["play-open"].steps).toHaveLength(5);
  expect(tourFor("/play/friends", false)).toBe("play-friends");
  expect(tourFor("/play/puzzles", false)).toBe("play-open");
  expect(tourFor("/play/puzzles")).toBe("play-puzzles");
});

const landing = (props = {}) => (
  <Routes>
    <Route path="/auth/discord" element={<FromDiscord user={null} apiBase="" onLogin={() => {}} {...props} />} />
    <Route path="*" element={<p>Somewhere else</p>} />
  </Routes>
);

test("from Discord: whose account it is, then in, and on to the game", async () => {
  const onLogin = vi.fn();
  const calls = mockApi({ "POST /api/auth/from-discord": body => (body.go ? { name: "Ana", you: true, user: { id: 2, name: "Ana" } } : { name: "Ana", handle: "ana.b", plans: false, you: false }) });
  renderPage(landing({ onLogin }), { route: "/auth/discord?next=/play/trivia#88001.1.a.b" });
  const go = await screen.findByRole("button", { name: "Go on as Ana" });
  expect(calls.map(c => c.body)).toEqual([{ token: "88001.1.a.b" }]);                          // nobody's signed in by opening it
  expect(onLogin).not.toHaveBeenCalled();
  expect(screen.getByText(/signed in on this device as @ana.b from Discord/)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Not you? Play without signing in" })).toHaveAttribute("href", "/play/trivia");
  await userEvent.click(go);
  expect(calls.at(-1).body).toEqual({ token: "88001.1.a.b", go: true });
  expect(onLogin).toHaveBeenCalledWith({ id: 2, name: "Ana" });
  expect(await screen.findByText("Somewhere else")).toBeInTheDocument();
});

test("from Discord: signed in as them already goes straight on; as somebody else, it asks", async () => {
  mockApi({ "POST /api/auth/from-discord": { name: "Ana", you: true, user: { id: 2, name: "Ana" } } });
  const { unmount } = renderPage(landing({ user: { id: 2, name: "Ana" } }), { route: "/auth/discord?next=/play#t" });
  expect(await screen.findByText("Somewhere else")).toBeInTheDocument();
  unmount();
  mockApi({ "POST /api/auth/from-discord": { name: "Ana", handle: "ana.b", plans: false, you: false } });
  renderPage(landing({ user: { id: 5, name: "Bo" } }), { route: "/auth/discord?next=/play#t" });
  expect(await screen.findByText("You're signed in here as Bo.")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Stay Bo" })).toBeInTheDocument();
});

test("from Discord: the plans of somebody who hasn't an account move, and it says so first", async () => {
  mockApi({ "POST /api/auth/from-discord": { name: "Ana", handle: "ana.b", plans: true, you: false } });
  renderPage(landing({ user: { id: 9, name: "Guest", is_guest: true } }), { route: "/auth/discord?next=/play#t" });
  expect(await screen.findByText(/plans and watchlist you've made here will move to that account/)).toBeInTheDocument();
});

test("from Discord: too late says so, and there's still a game to play; it never leaves the site", async () => {
  mockApi({ "POST /api/auth/from-discord": reply(400, { error: "That link was only good for a few minutes, and once." }) });
  renderPage(landing(), { route: "/auth/discord?next=//evil.test#t" });
  expect(await screen.findByRole("alert")).toHaveTextContent("only good for a few minutes");
  expect(screen.getByRole("link", { name: "Play without signing in" })).toHaveAttribute("href", "/play");
});
