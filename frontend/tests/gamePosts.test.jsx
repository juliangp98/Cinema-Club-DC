import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import GamePostsWaiting from "../src/components/GamePostsWaiting";
import { botPosts, clubPage, mockApi, renderPage, reply } from "./support";

// The games' Discord posts (R14): Never / Ask first / Always in Club
// settings, and posts waiting for an admin's OK, shown as they'll look.

const QUESTION = { kind: "trivia", id: 3, status: "waiting", can_swap: true,
  checked: { id: 9, prompt: "Who directed VERTIGO?", options: ["Lang", "Hitchcock", "Wilder", "Ford"], answer: 1, right: "Hitchcock" } };
const CARD = { kind: "bingo_card", id: 4, status: "waiting", month_label: "October 2026",
  squares: [{ key: "film", label: "On film", hint: "35mm, 16mm or 70mm" }] };

test("a waiting question: the answer shown for checking; post, swap or skip", async () => {
  const calls = mockApi({
    "GET /api/groups/club/game-posts": { waiting: [QUESTION, CARD] },
    "POST /api/groups/club/game-posts/3": body => (body.action === "another"
      ? { ...QUESTION, checked: { ...QUESTION.checked, prompt: "Who's in PSYCHO?" } } : { ...QUESTION, status: "approved" }),
  });
  renderPage(<GamePostsWaiting apiBase="" slug="club" />);
  const q = await screen.findByRole("region", { name: /question of the day/ });
  expect(within(q).getByRole("button", { name: /Hitchcock/ })).toHaveClass("right");
  expect(within(q).getByRole("button", { name: /Lang/ })).toBeDisabled();
  await userEvent.click(within(q).getByRole("button", { name: "Try another" }));
  expect(calls.at(-1).body).toEqual({ action: "another" });
  expect(await within(q).findByText("Who's in PSYCHO?")).toBeInTheDocument();
  await userEvent.click(within(q).getByRole("button", { name: "Post it" }));
  expect(screen.queryByRole("region", { name: /question of the day/ })).toBeNull();   // on its way: off the list
  const card = screen.getByRole("region", { name: /bingo card/ });
  expect(within(card).getByRole("button", { name: "Reshuffle" })).toBeInTheDocument();
  expect(within(card).queryByRole("button", { name: "Try another" })).toBeNull();
});

test("a question someone answered can't be swapped; errors show", async () => {
  mockApi({ "GET /api/groups/club/game-posts": { waiting: [{ ...QUESTION, can_swap: false }] },
            "POST /api/groups/club/game-posts/3": reply(400, { error: "Too late for that one." }) });
  renderPage(<GamePostsWaiting apiBase="" slug="club" />);
  expect(await screen.findByRole("button", { name: "Try another" })).toBeDisabled();
  await userEvent.click(screen.getByRole("button", { name: "Skip" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Too late for that one.");
});

test("nothing waiting: nothing shown", async () => {
  mockApi({ "GET /api/groups/club/game-posts": { waiting: [] } });
  const { container } = renderPage(<GamePostsWaiting apiBase="" slug="club" />);
  await new Promise(r => setTimeout(r, 0));
  expect(container).toBeEmptyDOMElement();
});

test("What the bot posts: a game's post is Never / Ask first / Always, and wins a switch; what's waiting is on top", async () => {
  const group = { id: 1, slug: "club", name: "Club", discord: true, theatres: [],
    trivia: { enabled: true, anytime: false, post: "never" }, bingo: { enabled: false, card_post: "always", wins_post: "never" } };
  const calls = mockApi({ "GET /api/groups/club/game-posts": { waiting: [QUESTION] }, "PUT /api/groups/club": body => ({ ...group, ...body }),
                          "GET /api/groups/club/bot-posts": botPosts([["trivia_post", "Question of the day", ["never", "ask", "always"]], ["bingo_wins_post", "Bingo wins", ["never", "always"]]]) });
  clubPage("posts", group);
  const trivia = await screen.findByRole("group", { name: "Question of the day" });
  expect(within(trivia).getAllByRole("button").map(b => b.textContent)).toEqual(["Never", "Ask first", "Always"]);
  expect(within(trivia).getByRole("button", { name: "Never" })).toHaveAttribute("aria-pressed", "true");
  await userEvent.click(within(trivia).getByRole("button", { name: "Ask first" }));
  await userEvent.click(screen.getByRole("switch", { name: "Bingo wins" }));
  expect(calls.filter(c => c.method === "PUT").map(c => c.body)).toEqual([{ trivia_post: "ask" }, { bingo_wins_post: "always" }]);
  expect(await screen.findByRole("button", { name: "Post it" })).toBeInTheDocument();
  expect(screen.getByText(/bingo has posts of its own once it's on/i)).toBeInTheDocument();                  // (that game's off)
});

test("the day's puzzle that goes up with a question is named, where the club plays it", async () => {
  mockApi({ "GET /api/groups/club/game-posts": { waiting: [{ ...QUESTION, puzzle: { label: "Deep cuts", blurb: "Five times…" } }, { ...QUESTION, id: 5 }] } });
  renderPage(<GamePostsWaiting apiBase="" slug="club" />);
  expect(await screen.findAllByRole("region", { name: /question of the day/ })).toHaveLength(2);
  expect(screen.getAllByText("Under it, a button to play today's puzzle: Deep cuts.")).toHaveLength(1);
});
