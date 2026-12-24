import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import BingoCard from "../src/ui/BingoCard";
import { mockApi, renderPage } from "./support";

// Repertory bingo (R10e): this month's card, filled in by check-ins.

const sq = (key, done, by) => ({ key, label: key, hint: `hint for ${key}`, done, by });
const CARD = {
  enabled: true, month_label: "October 2026", filled: 3, line: true, full: false, kernels: 5,
  rules: { line: 5, full: 15 }, club: [{ user: { id: 2, name: "Bo" }, filled: 4, line: true, full: false }],
  squares: [sq("film", true, { title: "VERTIGO", start_time: "2026-10-03T19:00:00", theatre: "AFI", poster_url: "https://p.test/vertigo.jpg" }), sq("pre1960", true),
            sq("horror", false), sq("late", false), { key: "free", label: "Free", hint: "On the house", done: true },
            sq("comedy", false), sq("matinee", false), sq("long", false), sq("double", false)],
};

test("the card: nine squares, what filled them, and how you're doing", async () => {
  mockApi({ "GET /api/bingo?group_id=1": CARD });
  renderPage(<BingoCard apiBase="" groupId={1} role="member" />);
  const card = await screen.findByRole("region", { name: "Repertory bingo for October 2026" });
  expect(card).toHaveClass("ui-panel", "ui-panel-gold");
  const cells = within(card).getAllByRole("listitem");
  expect(cells).toHaveLength(9);
  expect(cells[0]).toHaveClass("done");
  expect(cells[0]).toHaveTextContent("VERTIGO");
  expect(cells[0].querySelector("img.bingo-poster")).toHaveAttribute("src", "https://p.test/vertigo.jpg");
  expect(card.querySelectorAll(".bingo-poster")).toHaveLength(1);                  // the others have only words
  expect(cells[4]).toHaveClass("free");
  expect(within(card).getByText("Bingo! Now fill the whole card")).toBeInTheDocument();
  expect(within(card).getByText(/You've earned 5/)).toBeInTheDocument();
  expect(within(card).queryByText(/The club:/)).toBeNull();                        // everyone's cards: the strip under it (records.test)
});

test("a filled square and one on a finished line look different, and say so", async () => {
  const squares = CARD.squares.map((s, i) => ({ ...s, line: i === 0 }));
  mockApi({ "GET /api/bingo?group_id=1": { ...CARD, squares } });
  renderPage(<BingoCard apiBase="" groupId={1} role="member" />);
  const cells = within(await screen.findByRole("region", { name: /Repertory bingo/ })).getAllByRole("listitem");
  expect(cells[0]).toHaveClass("done", "line");
  expect(cells[0]).toHaveTextContent("done, on a finished line");
  expect(cells[1]).toHaveClass("done");
  expect(cells[1]).not.toHaveClass("line");
});

test("putting your card in Discord: a look at it first, then where it is", async () => {
  const post = { id: 9, kind: "bingo", status: "pending", post_at: "2026-10-05T12:00:00Z", by: { id: 1, name: "Ana" } };
  const calls = mockApi({
    "GET /api/bingo?group_id=1": { ...CARD, share: { picture: "/api/poll-sheets/g1.1-x.jpg", post: null } },
    "POST /api/discord/shares": post,
  });
  renderPage(<BingoCard apiBase="" groupId={1} role="member" me={1} />);
  await userEvent.click(await screen.findByRole("button", { name: "Share: your bingo card for October 2026" }));
  expect(screen.getByRole("img", { name: /as the channel sees it: 3 of 8/ })).toHaveAttribute("src", "/api/poll-sheets/g1.1-x.jpg");
  await userEvent.click(screen.getByRole("button", { name: "Post in Discord" }));
  await waitFor(() => expect(screen.getByRole("button", { name: /^Shared: / })).toBeInTheDocument());
  expect(calls.find(c => c.method === "POST").body).toEqual({ kind: "bingo", group_id: 1 });
});

test("nobody to share it with, or nothing on it yet: no button", async () => {
  mockApi({ "GET /api/bingo?group_id=1": { ...CARD, filled: 0, share: { picture: "/x.jpg", post: null } } });
  renderPage(<BingoCard apiBase="" groupId={1} role="member" />);
  await screen.findByRole("region", { name: /Repertory bingo/ });
  expect(screen.queryByRole("button", { name: /Share/ })).toBeNull();
});

test("off: only admins see where to turn it on", async () => {
  mockApi({ "GET /api/bingo?group_id=1": { enabled: false } });
  renderPage(<BingoCard apiBase="" groupId={1} role="admin" />);
  expect(await screen.findByRole("link", { name: "Turn it on in Club settings" })).toBeInTheDocument();
});

test("home viewing (R15): a square a diary entry filled, and how it counts", async () => {
  const squares = CARD.squares.map((s, i) => (i === 1 ? { ...s, home: { title: "OLD DOC", watched_on: "2026-10-05", link: "" } } : s));
  mockApi({ "GET /api/bingo?group_id=1": { ...CARD, squares, rules: { line: 5, full: 15, home: true, home_line: 3, home_full: 10 } } });
  renderPage(<BingoCard apiBase="" groupId={1} role="member" />);
  const card = await screen.findByRole("region", { name: "Repertory bingo for October 2026" });
  const cell = within(card).getAllByRole("listitem")[1];
  expect(cell).toHaveClass("done");
  expect(cell).toHaveTextContent("At home: OLD DOC");
  expect(within(cell).getByRole("img", { name: "OLD DOC" })).toHaveClass("bingo-poster", "poster-ph");      // no poster of it: its name
  expect(cell).toHaveAttribute("title", "OLD DOC · watched at home Oct 5");
  expect(within(card).getByText(/A line that needs one is \+3, the full card \+10/)).toBeInTheDocument();
});
