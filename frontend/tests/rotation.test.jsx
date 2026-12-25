import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { clubPage, mockApi, reply } from "./support";

// What comes up each day (backend/rotation.py), in Club settings → Games.
const GROUP = { id: 1, slug: "club", is_home: true, puzzle_enabled: true, trivia: { enabled: true }, quizzes: {}, bingo: {}, challenges: {} };
const ROTATION = (out = [], more = {}) => ({
  puzzles: [["deep_cuts", "Deep cuts"], ["grid", "The grid"]].map(([key, label]) => ({ key, label, on: !out.includes(key) })), shuffled: false,
  kinds: [["lie", "Two truths and a lie"], ["order", "Put in order"]].map(([key, label]) => ({ key, label, on: !out.includes(key) })),
  coming: [{ day: "2026-12-29", key: "grid", label: "The grid" }, { day: "2026-12-30", key: "deep_cuts", label: "Deep cuts" }], ...more });

test("leave a game out, have them shuffled, and leave a kind of question out", async () => {
  let now = ROTATION();
  const calls = mockApi({ "GET /api/groups/club/rotation": () => now, "PUT /api/groups/club": () => GROUP });
  clubPage("games", GROUP);
  const games = within(await screen.findByRole("group", { name: "In the day's rotation" }));
  expect(games.getAllByRole("button").map(x => [x.textContent, x.getAttribute("aria-pressed")])).toEqual([["Deep cuts", "true"], ["The grid", "true"]]);
  expect(within(screen.getByRole("list", { name: "The next seven days" })).getAllByRole("listitem").map(x => x.textContent)).toEqual(["TuesdayThe grid", "WednesdayDeep cuts"]);
  expect(screen.getByText(/People who aren't in a club get this club's puzzle/)).toBeInTheDocument();
  now = ROTATION(["deep_cuts"]);
  await userEvent.click(games.getByRole("button", { name: "Deep cuts" }));
  expect(calls.filter(c => c.method === "PUT").at(-1).body).toEqual({ rotation: { puzzles: ["grid"] } });
  expect(await games.findByRole("button", { name: "The grid" })).toBeDisabled();                    // the last one stays in
  now = ROTATION(["deep_cuts"], { shuffled: true });
  await userEvent.click(screen.getByRole("button", { name: "Shuffled" }));
  expect(calls.filter(c => c.method === "PUT").at(-1).body).toEqual({ rotation: { shuffled: true } });
  expect(await screen.findByText(/Every game comes up once before any comes round again/)).toBeInTheDocument();
  expect(screen.queryByRole("list", { name: "The next seven days" })).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Two truths and a lie" }));
  expect(calls.filter(c => c.method === "PUT").at(-1).body).toEqual({ rotation: { kinds: ["order"] } });
});

test("one that didn't save goes back to how it was, and says so; with the puzzles off there's nothing to pick", async () => {
  mockApi({ "GET /api/groups/club/rotation": ROTATION(), "PUT /api/groups/club": reply(400, { error: "Leave at least one in." }) });
  const { unmount } = clubPage("games", GROUP);
  await userEvent.click(within(await screen.findByRole("group", { name: "In the day's rotation" })).getByRole("button", { name: "Deep cuts" }));
  expect((await screen.findAllByText("Leave at least one in."))[0]).toBeInTheDocument();
  expect(within(screen.getByRole("group", { name: "In the day's rotation" })).getByRole("button", { name: "Deep cuts" })).toHaveAttribute("aria-pressed", "true");
  unmount();
  clubPage("games", { ...GROUP, puzzle_enabled: false, trivia: { enabled: false } });
  expect(await screen.findByRole("switch", { name: /Puzzles/ })).toBeInTheDocument();
  expect(screen.queryByRole("group", { name: "In the day's rotation" })).toBeNull();
});
