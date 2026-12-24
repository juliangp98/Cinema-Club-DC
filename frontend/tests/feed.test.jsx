import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import Feed from "../src/pages/Feed";
import { mockApi, renderPage, reply } from "./support";

// The Feed's endless scrolling: the next page loads as the end comes into
// view, and a page that won't load waits for a tap.

const card = n => ({ key: `j${n}`, type: "joined", at: `2026-12-${String(20 - n).padStart(2, "0")}T12:00:00+00:00`,
                     user: { id: n, name: `Member ${n}` }, users: [{ id: n, name: `Member ${n}` }] });
let watching;
beforeEach(() => {
  watching = new Set();
  // The end of the list is always in view, as on a short page.
  globalThis.IntersectionObserver = class {
    constructor(cb) { this.cb = cb; }
    observe() { watching.add(this); setTimeout(() => { if (watching.has(this)) this.cb([{ isIntersecting: true }]); }, 0); }
    disconnect() { watching.delete(this); }
  };
});
afterEach(() => { delete globalThis.IntersectionObserver; });
const settle = ms => act(() => new Promise(r => setTimeout(r, ms)));

test("a page that fails is asked for once, then waits for Try again", async () => {
  let broken = true;
  const calls = mockApi({
    "GET /api/feed?group_id=1&offset=0": { cards: [card(1)], next_offset: 20, days: 30 },
    "GET /api/feed?group_id=1&offset=20": () => (broken ? reply(404, {}) : { cards: [card(2)], next_offset: null, days: 30 }),
  });
  const second = () => calls.filter(c => c.path.endsWith("offset=20")).length;
  renderPage(<Feed user={{ id: 9, name: "Ana" }} apiBase="" groupId={1} endless />);
  await waitFor(() => expect(second()).toBe(1));
  await settle(150);
  expect(second()).toBe(1);
  broken = false;
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText(/That's everything/)).toBeInTheDocument();
  expect(screen.queryByText(/Couldn't load the feed/)).toBeNull();
  expect(second()).toBe(2);
});

test("a card from one of the games says which with its icon; the rest are words", async () => {
  mockApi({ "GET /api/feed?group_id=1&offset=0": { cards: [card(1),
    { key: "p1", type: "poll", at: "2026-12-18T12:00:00+00:00", voters: 2, poll: { id: 4, title: "Oscars", status: "scored", categories: 3 } },
    { key: "r1", type: "recap", at: "2026-12-14T12:00:00+00:00", recap: { week_of: "2026-12-14", checkins: 9, people_out: 6, crew_nights: 0,
      kernels: [], polls: [], plans: 3, comments: 5, joined: [], bingo: [] } }], next_offset: null, days: 30 } });
  renderPage(<Feed user={{ id: 9, name: "Ana" }} apiBase="" groupId={1} />);
  expect((await screen.findByText("Results are in")).querySelectorAll(".ui-icon")).toHaveLength(1);
  expect(screen.getByText(/joined the club/).textContent).toBe("Member 1 joined the club");
  expect(document.querySelectorAll(".feed-kicker .ui-icon")).toHaveLength(1);
  expect([...document.querySelectorAll(".recap-lines li")].map(li => li.textContent)).toEqual(["6 members went out — 9 check-ins", "3 plans made · 5 comments"]);
});
