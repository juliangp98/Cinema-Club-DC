import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ClubSettings from "../src/components/ClubSettings";
import ClubBoard from "../src/components/ClubBoard";
import { mockApi, renderPage } from "./support";

// The Club page (R15): settings by role, and the leaderboard by period. Its
// front is in clubHome.test.jsx.

const group = { id: 1, slug: "club", name: "Club", discord: true, theatres: ["afi"],
  trivia: { enabled: true, anytime: false, post: "never" }, bingo: { enabled: false }, notes: { enabled: false } };
const person = (id, name, extra = {}) => ({ id: 10 + id, status: "active", role: "member", user: { id, name }, ...extra });
const settingsApi = () => mockApi({
  "GET /api/theatres": [{ slug: "afi", name: "AFI Silver", color: "#c33" }, { slug: "suns", name: "Suns", color: "#3c3" }],
  "GET /api/groups/club/members": [person(1, "Ana", { role: "admin" }), person(2, "Newt", { status: "pending" })],
  "GET /api/groups/club/game-posts": { waiting: [] },
  "PUT /api/groups/club": body => ({ ...group, ...body }),
});

test("organizers get join requests, theatres and games — not the club's details", async () => {
  const calls = settingsApi();
  renderPage(<ClubSettings group={group} apiBase="" viewerId={3} isAdmin={false} onChanged={() => {}} />, { route: "/club?tab=settings" });
  const jump = screen.getByRole("navigation", { name: "Settings sections" });
  expect(within(jump).getAllByRole("link").map(a => a.textContent)).toEqual(["Members", "Theatres", "Discord", "Games"]);
  expect(await screen.findByText("Newt")).toBeInTheDocument();                         // join requests
  expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument();
  expect(screen.queryByLabelText("Name")).toBeNull();                                 // admins'
  expect(screen.queryByText("In the club (1)")).toBeNull();
  expect(screen.queryByRole("button", { name: "Delete club" })).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Suns" }));             // saved as you pick
  expect(calls.find(c => c.method === "PUT").body).toEqual({ theatres: ["afi", "suns"] });
});

test("admins get every section", async () => {
  settingsApi();
  renderPage(<ClubSettings group={group} apiBase="" viewerId={1} isAdmin onChanged={() => {}} />, { route: "/club?tab=settings" });
  const jump = screen.getByRole("navigation", { name: "Settings sections" });
  expect(within(jump).getAllByRole("link").map(a => a.textContent))
    .toEqual(["Club", "Members", "Theatres", "Discord", "Games", "Admin"]);
  expect(within(jump).getByRole("link", { name: "Games" })).toHaveAttribute("href", "/club?tab=settings#settings-games");
  expect(await screen.findByText("In the club (1)")).toBeInTheDocument();
});

const stats = { screenings: 3, film_prints: 1, theatres: 2, late: 1, crew_nights: 0, week_streak: 2, first_going: 1,
  comments: 4, trivia: { answered: 10, correct: 9, accuracy: 90, streak: 5 }, bingo: { lines: 1, cards: 0 }, last_out: null };
const row = (id, name, kernels, place = id) => ({ user: { id, name }, kernels, place, correct: 1, attendance: 3, stats,
  breakdown: { polls: 1, going_out: kernels - 1, trivia: 0, bingo: 0, members: 0 } });

test("the leaderboard: a period, its superlatives, kernels as a bar, stats a tap away", async () => {
  const calls = mockApi({
    "GET /api/groups/1/leaderboard?period=month": { period: "month", rows: [row(1, "Ana", 12), row(2, "Bo", 6)],
      superlatives: [{ key: "night_owl", title: "Night owl", what: "screenings at 9:30 PM or later", value: 2,
                       users: [{ id: 1, name: "Ana" }] },
                     { key: "explorer", title: "Explorer", what: "different theatres", value: 6,
                       users: ["Ana", "Bo", "Cy", "Di"].map((name, i) => ({ id: i + 1, name })) }] },
    "GET /api/groups/1/leaderboard?period=year": { period: "year", rows: [row(2, "Bo", 30, 1), row(1, "Ana", 20, 2)], superlatives: [] },
  });
  renderPage(<ClubBoard group={group} apiBase="" viewerId={2} />);
  const titles = await screen.findByRole("list", { name: "Superlatives" });
  expect(within(titles).getAllByRole("listitem").map(li => li.textContent)).toEqual(
    ["Night owl Ana 2 screenings at 9:30 PM or later", "Explorer Ana, Bo and 2 more 6 different theatres"]);
  const rows = screen.getAllByRole("listitem").filter(li => li.classList.contains("club-board-row"));
  expect(rows.map(r => within(r).getAllByRole("link")[1].textContent)).toEqual(["Ana", "Bo"]);
  expect(within(rows[0]).getByRole("img")).toHaveAttribute("aria-label", "polls 1, going out 11");
  await userEvent.click(within(rows[0]).getByText("Stats"));
  expect(within(rows[0]).getByText("9 of 10 (90%)")).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: "This year" }));
  expect(await screen.findByText("Bo", { selector: ".club-board-row:first-child a.person-link" })).toBeInTheDocument();
  expect(calls.map(c => c.path)).toContain("/api/groups/1/leaderboard?period=year");
});

test("the leaderboard: ties share a place, in gold for the top three, and nobody's place is gold at 0", async () => {
  mockApi({ "GET /api/groups/1/leaderboard?period=month": { period: "month", superlatives: [],
    rows: [row(1, "Ana", 9, 1), row(2, "Bo", 9, 1), row(3, "Cy", 4, 3), row(4, "Di", 0, 4)] },
    "GET /api/groups/1/leaderboard?period=year": { period: "year", superlatives: [], rows: [{ ...row(1, "Ana", 0, 1), attendance: 1 }] } });
  renderPage(<ClubBoard group={group} apiBase="" viewerId={2} />);
  await screen.findByText("Cy", { selector: "a.person-link" });
  const ranks = [...document.querySelectorAll(".club-board-row .club-rank")].map(e => e.textContent);
  expect(ranks).toEqual(["1", "1", "3", "4"]);
  expect([...document.querySelectorAll(".club-rank.top")].map(e => e.textContent)).toEqual(["1", "1", "3"]);        // in gold
  await userEvent.click(screen.getByRole("button", { name: "This year" }));
  await waitFor(() => expect(document.querySelector(".club-rank").textContent).toBe("1"));
  await waitFor(() => expect(document.querySelector(".club-rank.top")).toBeNull());                                 // first of nobody
});

test("where trivia's films come from: ours, well-known ones, or both", async () => {
  const calls = settingsApi();
  renderPage(<ClubSettings group={group} apiBase="" viewerId={3} isAdmin={false} onChanged={() => {}} />, { route: "/club?tab=settings" });
  const choice = await screen.findByRole("group", { name: "Trivia's films" });
  expect(within(choice).getByRole("button", { name: "Both" })).toHaveAttribute("aria-pressed", "true");
  await userEvent.click(within(choice).getByRole("button", { name: "Well-known films" }));
  expect(calls.find(c => c.method === "PUT").body).toEqual({ trivia_source: "tmdb" });
});
