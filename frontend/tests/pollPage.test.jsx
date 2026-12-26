import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import PollDetailPage from "../src/pages/PollDetailPage";
import PollList from "../src/components/PollList";
import { mockApi, renderPage, reply } from "./support";

// A live poll part way through, from a member's side: your score as facts
// (kernels, right, place, how many are answered so far), each locked
// category's answer and how your pick did, and the vote split.

const POLL = {
  id: 3, group_id: 1, title: "Election night", status: "open", poll_type: "prediction", scoring_mode: "single",
  reveal: "live", decided: 1, you_run: false,
  your_score: { kernels: 1, correct: 1, total: 1, place: 1, of: 4 },
  categories: [
    { id: 10, title: "Senate: PA", locked: true, correct_option_id: 100, your_kernels: 1,
      user_vote: { option_id: 100 }, vote_distribution: { 100: 3, 101: 1 },
      options: [{ id: 100, text: "Red" }, { id: 101, text: "Blue" }] },
    { id: 11, title: "Senate: OH", locked: false, user_vote: { option_id: 103 }, vote_distribution: { 102: 2, 103: 2 },
      options: [{ id: 102, text: "Red" }, { id: 103, text: "Blue" }] },
  ],
};

test("a live poll part way through: your score, a locked answer, the split", async () => {
  mockApi({ "GET /api/polls/3": POLL, "GET /api/groups": [{ id: 1, role: "member" }] });
  renderPage(<Routes><Route path="/polls/:pollId" element={<PollDetailPage user={{ id: 1 }} apiBase="" />} /></Routes>,
             { route: "/polls/3" });
  const score = await screen.findByRole("group", { name: "Your score" });
  expect(score).toHaveTextContent("+1 🍿");
  expect(within(score).getByLabelText("How you did")).toHaveTextContent("Right1 of 1Place1st of 4Answered so far1 of 2");
  expect(screen.getByText("answered")).toBeInTheDocument();                     // Senate: PA is decided
  expect(screen.getAllByText("3 (75%)")).toHaveLength(1);                          // the split, count and share
  expect(screen.getAllByText("2 (50%)")).toHaveLength(2);
  expect(screen.queryByText(/ · /)).toBeNull();                                   // no dot-joined lines
});

// The ballot: an open poll with two categories.
const cat = (id, a, b, extra = {}) => ({ id, title: `Best ${id}`, options: [{ id: a, text: `Film ${a}` }, { id: b, text: `Film ${b}` }], ...extra });
const OPEN = { ...POLL, title: "Oscars", reveal: "final", decided: 0, your_score: null, categories: [cat(10, 100, 101), cat(11, 102, 103)] };
const GROUPS = { "GET /api/groups": [{ id: 1, role: "member" }] };
const Where = () => <p data-testid="where">{useLocation().pathname}</p>;
const openPoll = () => renderPage(
  <><Routes><Route path="/polls/:pollId" element={<PollDetailPage user={{ id: 1 }} apiBase="" />} /><Route path="*" element={null} /></Routes><Where /></>,
  { route: "/polls/3" });
const later = () => { let go; const p = new Promise(r => { go = r; }); return [p, go]; };

test("a category that's answered shows a lock among the numbers", async () => {
  mockApi({ ...GROUPS, "GET /api/polls/3": { ...OPEN, reveal: "live", decided: 1, categories: [cat(10, 100, 101, { locked: true, correct_option_id: 100 }), cat(11, 102, 103)] } });
  openPoll();
  await userEvent.click(await screen.findByRole("button", { name: "One at a time" }));
  expect(within(screen.getByRole("tablist", { name: "Categories" })).getAllByRole("tab").map(t => t.textContent || t.querySelector("svg").getAttribute("aria-label")))
    .toEqual(["1, answered", "2"]);
});

test("a poll that couldn't be loaded says so where you are, with another go", async () => {
  let up = false;
  mockApi({ ...GROUPS, "GET /api/polls/3": () => (up ? OPEN : reply(400, {})) });
  openPoll();
  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load this poll.");
  expect(screen.getByTestId("where")).toHaveTextContent("/polls/3");
  up = true;
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("heading", { name: "Oscars" })).toBeInTheDocument();
});

test("one you can't open says how to get in, instead of the ballot", async () => {
  mockApi({ ...GROUPS, "GET /api/polls/3": reply(404, { error: "Poll not found" }), "GET /api/way-in": { signed_in: true, guest: false, name: "Ana", it: null, servers: [], asked: [] } });
  openPoll();
  expect(await screen.findByText(/This poll is for a club's members/)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "‹ Play" })).toHaveAttribute("href", "/play");
});

test("half picked: the ballot is open; closing the voting keeps the page up while it changes", async () => {
  let status = "open";
  const [slow, go] = later();
  let asked = 0;
  mockApi({ ...GROUPS, "PUT /api/polls/3": () => { status = "closed"; return {}; },
            "GET /api/polls/3": async () => { if (asked++) await slow; return { ...OPEN, status, you_run: true, categories: [cat(10, 100, 101, { user_vote: { option_id: 100 } }), cat(11, 102, 103)] }; } });
  openPoll();
  expect(await screen.findByText(/1 of 2 picked, saved as you go/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Close voting" }));
  expect(screen.getByRole("heading", { name: "Oscars" })).toBeInTheDocument();          // no blank page in between
  await act(async () => go());
  expect(await screen.findByRole("button", { name: "Reopen voting" })).toBeInTheDocument();
  expect(screen.queryByText(/saved as you go/)).toBeNull();
  expect(screen.getByRole("button", { name: "Results" })).toHaveAttribute("aria-pressed", "true");
});

test("ranked picks save one after another, so the last ones you tapped are the ones kept", async () => {
  const [slow, go] = later();
  const calls = mockApi({ ...GROUPS, "GET /api/polls/3": { ...OPEN, scoring_mode: "ranked" },
                          "POST /api/polls/3/vote": async () => { await slow; return {}; } });
  openPoll();
  const saved = () => calls.filter(c => c.method === "POST").map(c => c.body.votes.map(v => v.option_id));
  await userEvent.click(await screen.findByRole("button", { name: /Film 100/ }));
  await userEvent.click(screen.getByRole("button", { name: /Film 101/ }));
  await userEvent.click(screen.getByRole("button", { name: /Film 100/ }));               // changed your mind
  expect(saved()).toEqual([[100]]);                                                       // the rest wait their turn
  await act(async () => go());
  await waitFor(() => expect(saved()).toEqual([[100], [101]]));
  expect(await screen.findByText("Saved")).toBeInTheDocument();
});

test("a confidence just set is saved even if you leave straight away", async () => {
  const calls = mockApi({ ...GROUPS, "POST /api/polls/3/vote": {},
                          "GET /api/polls/3": { ...OPEN, scoring_mode: "confidence", categories: [cat(10, 100, 101, { user_vote: { option_id: 100, confidence: 2 } }), cat(11, 102, 103)] } });
  const { unmount } = openPoll();
  fireEvent.change(await screen.findByRole("slider"), { target: { value: "8" } });
  expect(calls.filter(c => c.method === "POST")).toHaveLength(0);
  unmount();
  expect(calls.at(-1)).toMatchObject({ method: "POST", body: { votes: [{ category_id: 10, option_id: 100, confidence: 8 }] } });
});

test("a pick that couldn't be saved: try it again from there", async () => {
  let up = false;
  mockApi({ ...GROUPS, "GET /api/polls/3": OPEN, "POST /api/polls/3/vote": () => (up ? {} : reply(500, {})) });
  openPoll();
  await userEvent.click(await screen.findByRole("button", { name: /Film 100/ }));
  up = true;
  await userEvent.click(await screen.findByRole("button", { name: "Try again" }));
  expect(await screen.findByText("Saved")).toBeInTheDocument();
});

test("the list's button opens what it says: Change picks, the ballot", async () => {
  mockApi({ ...GROUPS, "GET /api/groups/1/polls": [{ id: 3, title: "Oscars", status: "open", poll_type: "prediction", scoring_mode: "single", category_count: 1, you_picked: 1 }],
            "GET /api/polls/3": { ...OPEN, categories: [cat(10, 100, 101, { user_vote: { option_id: 100 } })] } });
  renderPage(<Routes>
    <Route path="/play/polls" element={<PollList apiBase="" groupId={1} />} />
    <Route path="/polls/:pollId" element={<PollDetailPage user={{ id: 1 }} apiBase="" />} />
  </Routes>, { route: "/play/polls" });
  await userEvent.click(await screen.findByRole("button", { name: "Change picks" }));
  expect(await screen.findByText(/All picked\. Change anything/)).toBeInTheDocument();
});

test("a list of polls that couldn't be loaded has another go", async () => {
  let up = false;
  mockApi({ "GET /api/groups/1/polls": () => (up ? [] : reply(400, {})) });
  renderPage(<PollList apiBase="" groupId={1} />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load polls.");
  up = true;
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("No open polls.")).toBeInTheDocument();
});

test("pictures: a question whose answers have them is cards, one without stays rows", async () => {
  const extra = n => ({ kind: "film", detail: `Line ${n}`, poster_url: `https://image.tmdb.org/t/p/w500/${n}.jpg` });
  mockApi({ ...GROUPS, "GET /api/polls/3": { ...OPEN, categories: [
    cat(10, 100, 101, { options: [{ id: 100, text: "Film 100", extra: extra(100) }, { id: 101, text: "Film 101", extra: extra(101) }] }), cat(11, 102, 103)] } });
  const { container } = openPoll();
  await userEvent.click(await screen.findByRole("button", { name: "All" }));
  expect(screen.getByRole("button", { name: /Film 100\s*Line 100/ })).toHaveClass("answer-card");
  expect(screen.getByRole("button", { name: /Film 102/ })).not.toHaveClass("answer-card");
  expect([...container.querySelectorAll("img")].map(i => i.getAttribute("src"))).toEqual([100, 101].map(n => `https://image.tmdb.org/t/p/w500/${n}.jpg`));
});

test("Hunch, Likely or Lock: what each is worth, and no more Locks than you get", async () => {
  const rules = { points: [1, 2, 4], locks: 1, wrong: false };
  const calls = mockApi({ ...GROUPS, "POST /api/polls/3/vote": {},
                          "GET /api/polls/3": { ...OPEN, scoring_mode: "tiers", rules,
                                                categories: [cat(10, 100, 101, { user_vote: { option_id: 100, confidence: 1 } }), cat(11, 102, 103, { user_vote: { option_id: 102, confidence: 2 } })] } });
  openPoll();
  await userEvent.click(await screen.findByRole("button", { name: "Vote 2/2" }));        // all picked: it opens on the results
  await userEvent.click(screen.getByRole("button", { name: "All" }));
  expect(screen.getByText(/1 of 1 Locks? left/)).toBeInTheDocument();
  const locks = () => screen.getAllByRole("button", { name: /Lock · 4/ });
  await userEvent.click(locks()[0]);
  await waitFor(() => expect(calls.filter(c => c.method === "POST").at(-1)?.body).toMatchObject({ votes: [{ category_id: 10, option_id: 100, confidence: 3 }] }));
  expect(screen.getByText(/0 of 1 Locks? left/)).toBeInTheDocument();
  expect(locks()[0]).toBeEnabled();                                                       // the one you have can be changed
  expect(locks()[1]).toBeDisabled();
  expect(locks()[1]).toHaveAttribute("title", "You've used all your Locks. Change one to use it here.");
  expect(screen.getByText(/Right, \+4 🍿\. Wrong, nothing lost/)).toBeInTheDocument();
});
