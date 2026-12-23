import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import PollEditorPage from "../src/pages/PollEditorPage";
import { mockApi, renderPage, reply } from "./support";

// Making a poll: this season's ready-made awards ballots (the same draft as
// typing it, landing in the same editor), how it's scored, and answers that
// fill themselves in with a film's poster or a person's photo.

const SHELL = { role: "organizer", group: { id: 1, slug: "club", discord: false }, user: { id: 1, share_prefs: {} } };
const READY = [
  { label: "Golden Globes 2027", prompt: "Golden Globes 2027", state: "ready", note: "Nominees are in", tv: true },
  { label: "Oscars 2027", prompt: "Oscars 2027", state: "waiting", note: "Nominations are due Thursday, January 21", tv: false },
];
const film = n => ({ text: `Film ${n}`, extra: { kind: "film", tmdb_id: n, year: 2026, poster_url: `https://image.tmdb.org/t/p/w500/${n}.jpg` } });
const DRAFT = { id: 9, title: "Golden Globes 2027", description: "Sunday, January 10.", poll_type: "prediction", scoring_mode: "tiers",
                rules: { points: [1, 2, 4], locks: 5, wrong: false }, reveal: "live", closes_at: "2027-01-10T20:00", live_discord: "both",
                categories: ["Drama", "Comedy", "Animated", "Director"].map((title, i) => ({ title, options: [film(i * 2 + 1), film(i * 2 + 2)] })) };
const open = (routes = {}) => {
  const calls = mockApi({ "GET /api/groups/1/polls/ready-made": READY, "POST /api/groups/1/polls/draft": DRAFT,
                          "POST /api/groups/1/polls": body => ({ id: 3, ...body }), ...routes });
  renderPage(<Routes><Route path="/polls/new" element={<PollEditorPage apiBase="" activeGroupId={1} />} /><Route path="*" element={<p>made</p>} /></Routes>,
             { route: "/polls/new", shell: SHELL });
  return calls;
};
const made = calls => calls.find(c => c.method === "POST" && c.path === "/api/groups/1/polls").body;

test("a ready-made ballot: one tap fills the editor, and it's created as drafted", async () => {
  const calls = open();
  await userEvent.click(await screen.findByRole("button", { name: "🏆 Golden Globes 2027" }));
  await waitFor(() => expect(screen.getByLabelText("Title")).toHaveValue("Golden Globes 2027"));
  expect(calls.find(c => c.path.endsWith("/draft")).body).toMatchObject({ prompt: "Golden Globes 2027" });
  expect(screen.getByRole("button", { name: "Confidence" })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByRole("button", { name: "Basic: Hunch, Likely, Lock" })).toHaveAttribute("aria-pressed", "true");
  await userEvent.click(screen.getByRole("button", { name: "Create poll" }));
  await screen.findByText("made");
  expect(made(calls)).toMatchObject({ draft_id: 9, scoring_mode: "tiers", rules: DRAFT.rules, reveal: "live", closes_at: "2027-01-10T20:00" });
  expect(made(calls).categories).toEqual(DRAFT.categories);                               // pictures and all, nothing extra
});

test("nominations that aren't out: it says when, and can't be tapped", async () => {
  open();
  expect(await screen.findByRole("button", { name: "🏆 Oscars 2027" })).toBeDisabled();
  expect(screen.getByText("Nominations are due Thursday, January 21")).toBeInTheDocument();
});

test("TV categories too is part of the ask", async () => {
  const calls = open();
  await userEvent.click(await screen.findByRole("button", { name: "TV categories too" }));
  await userEvent.click(screen.getByRole("button", { name: "🏆 Golden Globes 2027" }));
  await waitFor(() => expect(calls.find(c => c.path.endsWith("/draft"))?.body.prompt).toBe("Golden Globes 2027 with TV"));
});

test("a draft that fails says why, and the poll can still be built by hand", async () => {
  open({ "POST /api/groups/1/polls/draft": reply(503, { error: "The AI is busy. Try again in a minute." }) });
  await userEvent.click(await screen.findByRole("button", { name: "🏆 Golden Globes 2027" }));
  expect(await screen.findByText("The AI is busy. Try again in a minute.")).toBeInTheDocument();
  expect(screen.getByLabelText("Category 1 title")).toBeInTheDocument();
});

test("a long poll opens folded: open a category to change it", async () => {
  const calls = open();
  await userEvent.click(await screen.findByRole("button", { name: "🏆 Golden Globes 2027" }));
  const row = await screen.findByRole("button", { name: /Comedy.*2 answers/ });
  expect(screen.queryByLabelText("Category 2 title")).toBeNull();
  await userEvent.click(row);
  await userEvent.type(screen.getByLabelText("Category 2 title"), " or Musical");
  await userEvent.click(screen.getByRole("button", { name: "Take Film 3's picture off" }));
  await userEvent.click(screen.getByRole("button", { name: "Done" }));
  expect(screen.getByRole("button", { name: /Comedy or Musical/ })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Create poll" }));
  await screen.findByText("made");
  const [first] = made(calls).categories[1].options;
  expect(first.text).toBe("Film 3");
  expect(first.extra).not.toHaveProperty("poster_url");
});

test("every scoring setting can be changed: Confidence basic or advanced, points, Locks, wrong picks", async () => {
  const calls = open();
  await userEvent.type(screen.getByLabelText("Title"), "Best of the year");
  await userEvent.click(screen.getByRole("button", { name: "Prediction" }));
  expect(screen.queryByRole("group", { name: "How sure" })).toBeNull();                   // one pick: nothing to be sure of
  await userEvent.click(screen.getByRole("button", { name: "Confidence" }));
  await userEvent.click(within(screen.getByRole("group", { name: "How sure" })).getByRole("button", { name: /Advanced/ }));
  expect(screen.getByRole("switch", { name: /Wrong picks lose points/ })).toBeChecked();  // 1 to 10 keeps its rule
  await userEvent.click(screen.getByRole("button", { name: /Basic/ }));
  const wrong = screen.getByRole("switch", { name: /Wrong picks lose points/ });
  expect(wrong).not.toBeChecked();
  await userEvent.click(wrong);
  await userEvent.click(screen.getByRole("button", { name: "No limit" }));
  await userEvent.type(screen.getByLabelText("Category 1 title"), "Best Picture");
  await userEvent.type(screen.getByLabelText("Category 1 option 1"), "A");
  await userEvent.type(screen.getByLabelText("Category 1 option 2"), "B");
  await userEvent.click(screen.getByRole("button", { name: "Create poll" }));
  await screen.findByText("made");
  expect(made(calls)).toMatchObject({ scoring_mode: "tiers", rules: { points: [1, 2, 4], locks: null, wrong: true } });
});

test("typing an answer offers films and people; picking one brings its picture, clearing it takes it away", async () => {
  const calls = open({ "GET /api/groups/1/polls/suggest": { results: [{ ...film(7), sub: "Film · 2026" }] } });
  const box = await screen.findByLabelText("Category 1 option 1");
  await userEvent.type(box, "fil");
  await userEvent.click(await screen.findByRole("option", { name: /Film 7/ }));
  expect(box).toHaveValue("Film 7");
  expect(screen.getByRole("button", { name: "Take Film 7's picture off" })).toBeInTheDocument();
  expect(calls.filter(c => c.path.includes("/suggest"))).toHaveLength(1);
  await userEvent.clear(box);
  expect(screen.queryByRole("button", { name: /picture off/ })).toBeNull();
});
