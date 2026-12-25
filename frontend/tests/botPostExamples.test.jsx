import { expect, test } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import EXAMPLES from "../src/botPostExamples.json";
import { lately } from "../src/dates";
import { botPosts, clubPage, mockApi } from "./support";

const group = { id: 1, slug: "club", name: "Club", theatres: ["afi"], announce_theatres: [], trivia: { enabled: true, post: "ask" }, bingo: { enabled: true, card_post: "never", wins_post: "always" },
                digest: { enabled: true }, tonight_post: true };
const MODES = { trivia_post: ["never", "ask", "always"], bingo_card_post: ["never", "ask", "always"], bingo_wins_post: ["never", "always"], announce_theatres: "theatres" };
const page = (keys, last = {}) => { const p = botPosts(keys.map(k => [k, k, MODES[k]])); p.groups[0].rows.forEach(r => { r.last = last[r.key] || null; }); return p; };
const KEYS = ["tonight_post", "trivia_post", "announce_theatres", "milestones_post", "stats_post", "bingo_wins_post", "quote_replies", "digest_enabled", "recap_post", "bingo_card_post"];

test("every post has an example, and none of them is anybody's", async () => {
  expect(Object.keys(EXAMPLES).sort()).toEqual([...KEYS].sort());
  mockApi({ "GET /api/groups/club/bot-posts": page(KEYS), "GET /api/theatres": [], "GET /api/groups/club/game-posts": { waiting: [], skipped: [], puzzles: 0 } });
  const calls = globalThis.fetch;
  clubPage("posts", group);
  const buttons = await screen.findAllByRole("button", { name: /^See one: / });
  expect(buttons).toHaveLength(KEYS.length);
  const asked = () => calls.mock.calls.map(([url]) => new URL(url, "http://x").pathname).sort();
  const opening = ["/api/groups/club/bot-posts", "/api/groups/club/game-posts", "/api/theatres"];
  await waitFor(() => expect(asked()).toEqual(opening));                                          // the page's own, which can still be on their way
  for (const b of buttons) await userEvent.click(b);
  expect(screen.getAllByRole("figure")).toHaveLength(KEYS.length);
  expect(screen.getAllByText("Made up, to show how it looks.")).toHaveLength(KEYS.length);
  expect(asked()).toEqual(opening);                                                               // it's drawn here: nothing's asked, and nothing's saved
  const tonight = screen.getAllByRole("figure")[0];
  expect(within(tonight).getByText("Tonight")).toBeInTheDocument();
  expect(tonight).toHaveTextContent("Going: Ana, Ben. Maybe: Dee");
  await userEvent.click(screen.getAllByRole("button", { name: /^Hide the example: / })[0]);
  expect(screen.getAllByRole("figure")).toHaveLength(KEYS.length - 1);
});

test("Last one opens the real one, if there's been one to look at", async () => {
  const at = new Date().toISOString();
  mockApi({ "GET /api/theatres": [], "GET /api/groups/club/game-posts": { waiting: [], skipped: [], puzzles: 0 },
    "GET /api/groups/club/bot-posts": page(["tonight_post", "stats_post", "digest_enabled"], { tonight_post: { at, url: "https://discord.com/channels/9/7/5" }, digest_enabled: { at, url: "/feed?type=digests" } }) });
  clubPage("posts", group);
  const [tonight, digest, ...more] = await screen.findAllByRole("link", { name: "Last one: today" });
  expect(tonight).toHaveAttribute("href", "https://discord.com/channels/9/7/5");
  expect(tonight).toHaveAttribute("target", "_blank");
  expect(digest).toHaveAttribute("href", "/feed?type=digests");
  expect(more).toEqual([]);
});

test("when it was, in a word", () => {
  const now = "2026-12-24T09:00:00";
  expect(["2026-12-24T01:00:00", "2026-12-23T23:59:00", "2026-12-20T12:00:00", "2026-12-18T08:00:00", "2026-12-17T20:00:00", "2026-12-01T10:00:00"].map(v => lately(v, now)))
    .toEqual(["today", "yesterday", "Sunday", "Friday", "Dec 17", "Dec 1"]);
});
