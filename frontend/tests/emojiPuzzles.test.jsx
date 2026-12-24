import { useState } from "react";
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ClubSettings from "../src/components/ClubSettings";
import EmojiPuzzles from "../src/components/EmojiPuzzles";
import { GamesRunPanel } from "../src/components/PlaySide";
import QuizGames from "../src/components/QuizGames";
import { mockApi, renderPage, reply } from "./support";

// Emoji plot's puzzles: a club can approve them first, in Club settings → Games.

const puzzle = (id, emojis, title, year) => ({ id, emojis, film: { title, year, poster_url: null } });
const VERTIGO = puzzle(1, "🕵️🗼😵", "Vertigo", 1958), PSYCHO = puzzle(2, "🚿🔪😱", "Psycho", 1960);
const URL = "/api/groups/club/emoji-plots";

test("puzzles to check: use one, leave one out, and use it after all", async () => {
  const answers = [{ on: true, waiting: [PSYCHO], more: 0, left_out: [] }, { on: true, waiting: [], more: 0, left_out: [PSYCHO] },
                   { on: true, waiting: [], more: 0, left_out: [] }];
  const calls = mockApi({ [`GET ${URL}`]: { on: true, waiting: [VERTIGO, PSYCHO], more: 3, left_out: [] }, [`POST ${URL}`]: () => answers.shift() });
  renderPage(<EmojiPuzzles apiBase="" slug="club" />);
  expect(await screen.findByText("🕵️🗼😵")).toBeInTheDocument();
  expect(screen.getByText("3 more after these")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Use the puzzle for Vertigo (1958)" }));
  expect(calls.at(-1).body).toEqual({ ids: [1], ok: true });
  expect(screen.queryByText("🕵️🗼😵")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Leave out the puzzle for Psycho (1960)" }));
  expect(calls.at(-1).body).toEqual({ ids: [2], ok: false });
  expect(await screen.findByText(/No puzzles to check/)).toBeInTheDocument();
  await userEvent.click(screen.getByText("Left out"));
  await userEvent.click(screen.getByRole("button", { name: "Use the puzzle for Psycho (1960) after all" }));
  expect(calls.at(-1).body).toEqual({ ids: [2], ok: true });
});

test("all the ones shown at once; a refusal says why and keeps them", async () => {
  const calls = mockApi({ [`GET ${URL}`]: { on: true, waiting: [VERTIGO, PSYCHO], more: 0, left_out: [] },
                          [`POST ${URL}`]: reply(403, { error: "Organizer access required" }) });
  renderPage(<EmojiPuzzles apiBase="" slug="club" />);
  await userEvent.click(await screen.findByRole("button", { name: "Use all 2" }));
  expect(calls.at(-1).body).toEqual({ ids: [1, 2], ok: true });
  expect(await screen.findByRole("alert")).toHaveTextContent("Organizer access required");
  expect(screen.getByText("🚿🔪😱")).toBeInTheDocument();
});

test("the setting is there once Emoji plot is on, and off until someone turns it on", async () => {
  let group = { id: 1, slug: "club", name: "Club", theatres: [], quizzes: { emoji: false }, emoji_approval: false };
  const calls = mockApi({ "GET /api/theatres": [], "GET /api/groups/club/members": [], "GET /api/groups/club/game-posts": { waiting: [] },
                          [`GET ${URL}`]: { on: true, waiting: [VERTIGO], more: 0, left_out: [] },
                          "PUT /api/groups/club": body => (group = { ...group, ...body }) });
  function Page() {
    const [g, setG] = useState(group);
    return <ClubSettings group={g} apiBase="" viewerId={1} onChanged={setG} />;
  }
  renderPage(<Page />);
  const emoji = await screen.findByRole("switch", { name: /Emoji plot/ });
  expect(screen.queryByRole("switch", { name: "Puzzles need approval" })).toBeNull();
  await userEvent.click(emoji);
  const ask = await screen.findByRole("switch", { name: "Puzzles need approval" });
  expect(ask).not.toBeChecked();
  expect(calls.some(c => c.path === URL)).toBe(false);
  await userEvent.click(ask);
  expect(calls.filter(c => c.method === "PUT").at(-1).body).toEqual({ emoji_approval: true });
  expect(await screen.findByText("🕵️🗼😵")).toBeInTheDocument();
});

test("Play tells organizers how many are waiting", async () => {
  mockApi({ "GET /api/groups/club/game-posts": { waiting: [], skipped: [], puzzles: 7 } });
  renderPage(<GamesRunPanel apiBase="" slug="club" />);
  expect(await screen.findByRole("link", { name: "7 emoji puzzles to check →" })).toHaveAttribute("href", "/club?tab=settings#emoji-puzzles");
  expect(screen.queryByText("Nothing waiting for an OK.")).toBeNull();
});

test("with no puzzle to play, the game says so instead of offering a round", async () => {
  mockApi({ "GET /api/quizzes": { games: [{ kind: "emoji", emoji: "🎭", label: "Emoji plot", blurb: "Which film is it?", each: 1, cap: 5, earned_today: 0,
                                            best: 0, round: null, nothing: "No puzzles are approved yet." }] } });
  renderPage(<QuizGames apiBase="" groupId={1} canRun={false} />);
  const game = (await screen.findByText(/No puzzles are approved yet/)).closest(".quiz-game");
  expect(within(game).queryByRole("button")).toBeNull();
});
