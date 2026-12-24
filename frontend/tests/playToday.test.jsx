import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { getJson } from "../src/api";
import PlayPage from "../src/pages/PlayPage";
import { mockApi, renderPage, reply } from "./support";

// Play is a hub: Today lists what's waiting on you (one button each), then a
// tile per part; each part is its own page. Links from before (/play#trivia,
// ?tab=records) land on the new pages.

const me = { id: 7, name: "Dee" };
const SUMMARY = {
  trivia: { to_answer: true, waiting: false, anytime: false, answered: false, correct: false },
  bingo: { month_label: "November", filled: 5, line: true, full: false, cells: [] },
  polls: [{ id: 4, title: "Election night", you_voted: false }, { id: 5, title: "Oscars", you_voted: true }],
  challenges: { invites: [{ id: 9, by: "Ana", game: "🧠 Trivia" }], your_turn: [{ id: 8, game: "🏆 Winners' round 1", against: "Bo" }],
                tournaments: [] },
  kernels: { kernels: 14, allowance: { give_left: 10, take_left: 3 }, today: { total: 6 } },
};

function Where() {
  const { pathname } = useLocation();
  return <p data-testid="where">{pathname}</p>;
}

const play = route => {
  const page = <><PlayPage user={me} apiBase="" groupId={1} /><Where /></>;
  return renderPage(<Routes><Route path="/play" element={page} /><Route path="/play/:section" element={page} /></Routes>,
                    { route, shell: { role: "member" } });
};

test("Today: what's waiting on you first, then a tile for each part", async () => {
  mockApi({ "GET /api/play": SUMMARY, "GET /api/kernels": null, "GET /api/groups/1/leaderboard": { rows: [] } });
  play("/play");
  const turn = within(await screen.findByRole("region", { name: "Your turn" }));
  expect(turn.getAllByRole("listitem").map(li => li.textContent)).toEqual([
    "⚔️Ana challenged you: 🧠 TriviaAnswer", "⚔️Your turn vs Bo: 🏆 Winners' round 1Play", "🧠Today's trivia questionAnswer",
    "🗳️Election nightVote"]);
  expect(turn.getByRole("link", { name: "Vote" })).toHaveAttribute("href", "/polls/4");
  const tiles = within(screen.getByRole("list", { name: "Play" }));
  const line = name => tiles.getByRole("link", { name: new RegExp(`^${name}`) });
  expect(line("Challenges")).toHaveTextContent("2 things waiting for you");
  expect(line("Challenges")).toHaveClass("hot");
  expect(line("Trivia")).toHaveTextContent("Today's question is waiting");
  expect(line("Bingo")).toHaveTextContent("5 of 8, a line! 🎉");
  expect(line("Polls")).toHaveTextContent("1 to vote in");
  expect(line("Games")).toHaveAttribute("href", "/play/games");
  expect(line("Games")).toHaveTextContent("6 🍿 left to earn today");
  const tabs = within(screen.getByRole("navigation", { name: "Play" }));
  expect(tabs.getAllByRole("link").map(a => a.textContent)).toEqual(
    ["Today", "Challenges", "Trivia", "Bingo", "Polls", "Games", "Records", "Kernels"]);
  expect(tabs.getByRole("link", { name: "Today" })).toHaveClass("active");
});

const WINNER = (id, question, text, extra = {}) => ({ id, question, text, extra });

test("a poll that just finished: Today says so, and Polls shows who won and who called it", async () => {
  const done = { id: 6, title: "Golden Globes", status: "scored", poll_type: "prediction", scoring_mode: "simple", category_count: 9, voters: 4 };
  const results = { total: 9, correct: 7, best: ["Ana", "Bo"], tied: 2, winners: [
    WINNER(1, "Best Picture, Drama", "The Slow Harbor", { poster_url: "/a.jpg" }), WINNER(2, "Best Director", "Nora Vane", { photo_url: "/b.jpg" })] };
  mockApi({ "GET /api/play": { ...SUMMARY, polls: [], poll_results: { id: 6, title: "Golden Globes" } }, "GET /api/kernels": null,
            "GET /api/groups/1/leaderboard": { rows: [] }, "GET /api/groups/1/polls": [{ ...done, results }, { ...done, id: 3, title: "Last year", results: null }] });
  play("/play");
  await userEvent.click(await screen.findByRole("link", { name: /The results are in: Golden Globes/ }));
  const won = within(await screen.findByRole("list", { name: "Golden Globes: the winners" }));
  expect(won.getAllByRole("listitem").map(li => li.textContent)).toEqual(["Best Picture, DramaThe Slow Harbor", "Best DirectorNora Vane"]);
  expect(screen.getByText("Ana and Bo did best, 7 of 9 right each. 7 more winners in the results.")).toBeInTheDocument();
  expect(screen.queryByRole("list", { name: /Last year/ })).toBeNull();
});

test("caught up: a line saying so", async () => {
  mockApi({ "GET /api/play": { ...SUMMARY, trivia: null, polls: [], challenges: null }, "GET /api/kernels": null,
            "GET /api/groups/1/leaderboard": { rows: [] } });
  play("/play");
  expect(await screen.findByText(/You're all caught up/)).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: /Challenges/, hidden: false, exact: false })).not.toBeNull();   // the tab
  expect(within(screen.getByRole("list", { name: "Play" })).queryByRole("link", { name: /Trivia/ })).toBeNull();   // off, and you don't run the club
});

test("old links land on the new pages", async () => {
  mockApi({ "GET /api/play": SUMMARY, "GET /api/kernels": null, "GET /api/groups/1/leaderboard": { rows: [] },
            "GET /api/trivia/today": { enabled: false } });
  const { unmount } = play("/play#trivia");
  expect(await screen.findByTestId("where")).toHaveTextContent("/play/trivia");
  unmount();
  mockApi({ "GET /api/play": SUMMARY, "GET /api/kernels": null, "GET /api/groups/1/leaderboard": { rows: [] } });
  play("/play?tab=records");
  expect(await screen.findByTestId("where")).toHaveTextContent("/play/records");
});

test("the Kernels page: the boards in their grid, the page itself left as a page", async () => {
  mockApi({ "GET /api/kernels": null, "GET /api/groups/1/leaderboard": { rows: [] } });
  const { container } = play("/play/kernels");
  expect(container.querySelector(".play-page")).toHaveClass("play-on-kernels");
  expect(container.querySelectorAll(".play-kernels")).toHaveLength(1);           // only the boards' grid, not the page
  expect(container.querySelector(".play-page")).not.toHaveClass("play-kernels");
});

test("Today that couldn't be loaded says so, with another go", async () => {
  let up = false;
  mockApi({ "GET /api/play": () => (up ? SUMMARY : reply(404, {})), "GET /api/kernels": null, "GET /api/groups/1/leaderboard": { rows: [] } });
  play("/play");
  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load today's games.");
  up = true;
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("region", { name: "Your turn" })).toBeInTheDocument();
});

test("another club's games start fresh: nothing carries over from the last one", async () => {
  const film = (key, title, year) => ({ key, title, year, poster_url: null });
  const round = { id: 4, turn: "t0", kind: "higher_lower", done: false, score: 0, each: 1, left_today: 5, last: null,
                  current: film("a", "Vertigo", 1958), next: film("b", "Alien", null) };
  mockApi({ "GET /api/quizzes": (_, path) => ({ games: [{ kind: "higher_lower", emoji: "↕️", label: "Higher or lower", blurb: "Before or after?",
                                                          each: 1, cap: 5, earned_today: 0, best: 0, round: null }], for: path }),
            "POST /api/quizzes/start": round, "GET /api/kernels": null });
  const at = id => (
    <MemoryRouter useTransitions={false} initialEntries={["/play/games"]}><Routes>
      <Route path="/play/:section" element={<PlayPage user={me} apiBase="" groupId={id} />} />
    </Routes></MemoryRouter>);
  // Both clubs' lists are remembered, so nothing unmounts for loading in between.
  await getJson("/api/quizzes?group_id=1");
  await getJson("/api/quizzes?group_id=2");
  const { rerender } = render(at(1));
  await userEvent.click(await screen.findByRole("button", { name: "▶ Play" }));
  await screen.findByRole("button", { name: "After 1958 ➡️" });
  rerender(at(2));
  expect(screen.queryByRole("button", { name: "After 1958 ➡️" })).toBeNull();
  expect(await screen.findByRole("button", { name: "▶ Play" })).toBeInTheDocument();
});
