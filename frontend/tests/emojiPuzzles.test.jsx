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
  const answers = [{ on: true, waiting: [PSYCHO], more: 0, in_game: [], left_out: [] }, { on: true, waiting: [], more: 0, in_game: [], left_out: [PSYCHO] },
                   { on: true, waiting: [], more: 0, in_game: [], left_out: [] }];
  const calls = mockApi({ [`GET ${URL}`]: { on: true, waiting: [VERTIGO, PSYCHO], more: 3, in_game: [], left_out: [] }, [`POST ${URL}`]: () => answers.shift() });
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
  const calls = mockApi({ [`GET ${URL}`]: { on: true, waiting: [VERTIGO, PSYCHO], more: 0, in_game: [], left_out: [] },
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
                          [`GET ${URL}`]: () => ({ on: group.emoji_approval, waiting: group.emoji_approval ? [VERTIGO] : [], more: 0, in_game: [], left_out: [] }),
                          "PUT /api/groups/club": body => (group = { ...group, ...body }) });
  function Page() {
    const [g, setG] = useState(group);
    return <ClubSettings group={g} apiBase="" viewerId={1} onChanged={setG} />;
  }
  renderPage(<Page />, { route: "/club?tab=settings&page=games" });
  const emoji = await screen.findByRole("switch", { name: /Emoji plot/ });
  expect(screen.queryByRole("switch", { name: "Puzzles need approval" })).toBeNull();
  await userEvent.click(emoji);
  const ask = await screen.findByRole("switch", { name: "Puzzles need approval" });
  expect(ask).not.toBeChecked();
  expect(screen.queryByRole("region", { name: "Emoji puzzles to check" })).toBeNull();
  await userEvent.click(ask);
  expect(calls.filter(c => c.method === "PUT").at(-1).body).toEqual({ emoji_approval: true });
  expect(await screen.findByText("🕵️🗼😵")).toBeInTheDocument();
});

test("a member's puzzle waits there with approval off, and says whose it is", async () => {
  const calls = mockApi({ [`GET ${URL}`]: { on: false, waiting: [{ ...VERTIGO, id: "m4", by: "Ana" }], more: 0, in_game: [], left_out: [] },
                          [`POST ${URL}`]: { on: false, waiting: [], more: 0, in_game: [], left_out: [] } });
  renderPage(<EmojiPuzzles apiBase="" slug="club" />);
  expect(await screen.findByText(/Suggested by Ana/)).toHaveTextContent("Vertigo (1958)");
  await userEvent.click(screen.getByRole("button", { name: "Use the puzzle for Vertigo (1958)" }));
  expect(calls.at(-1).body).toEqual({ ids: ["m4"], ok: true });
  expect(screen.queryByRole("region", { name: "Emoji puzzles to check" })).toBeNull();          // nothing left, and nothing about the AI's
});

test("a yes to a member's puzzle can be taken back, and so can that", async () => {
  const mine = { ...VERTIGO, id: "m4", by: "Ana" }, gone = { ...PSYCHO, id: "m3", by: "Dee" };
  const answers = [{ on: false, waiting: [], more: 0, in_game: [gone], left_out: [mine] }, { on: false, waiting: [], more: 0, in_game: [mine, gone], left_out: [] }];
  const calls = mockApi({ [`GET ${URL}`]: { on: false, waiting: [], more: 0, in_game: [mine, gone], left_out: [] }, [`POST ${URL}`]: () => answers.shift() });
  renderPage(<EmojiPuzzles apiBase="" slug="club" />);
  await userEvent.click(await screen.findByText("In the game, from members (2)"));                // there with nothing waiting, and approval off
  expect(screen.getByText(/Suggested by Dee/)).toHaveTextContent("Psycho (1960)");
  await userEvent.click(screen.getByRole("button", { name: "Leave out the puzzle for Vertigo (1958)" }));
  expect(calls.at(-1).body).toEqual({ ids: ["m4"], ok: false });
  expect(await screen.findByText("In the game, from members (1)")).toBeInTheDocument();
  await userEvent.click(screen.getByText("Left out"));
  await userEvent.click(screen.getByRole("button", { name: "Use the puzzle for Vertigo (1958) after all" }));
  expect(calls.at(-1).body).toEqual({ ids: ["m4"], ok: true });
  expect(await screen.findByText("In the game, from members (2)")).toBeInTheDocument();
});

const GAME = { kind: "emoji", emoji: "🎭", label: "Emoji plot", blurb: "Which film is it?", each: 1, cap: 5, earned_today: 0, best: 0, round: null, nothing: null };
const MINE = "/api/quizzes/suggested";

test("a member suggests one: the film, then its story, then how it stands", async () => {
  const yours = { ...PSYCHO, ok: true, says: "In the game" };
  let answer = reply(400, { error: "Write it with 3 to 10 emojis." });
  const calls = mockApi({ "GET /api/quizzes": { games: [{ ...GAME, suggest: true }] }, [`GET ${MINE}`]: { puzzles: [yours], left: 3 },
                          [`GET ${MINE}/films`]: { films: [{ key: "tmdb:1", ...VERTIGO.film }] }, [`POST ${MINE}`]: () => answer });
  renderPage(<QuizGames apiBase="" groupId={1} />);
  await userEvent.click(await screen.findByRole("button", { name: "Suggest a puzzle" }));
  const sheet = within(await screen.findByRole("dialog", { name: "Suggest a puzzle" }));
  expect(await sheet.findByText("In the game")).toBeInTheDocument();
  await userEvent.type(sheet.getByRole("searchbox", { name: "Which film?" }), "vert");
  await userEvent.click(await sheet.findByRole("button", { name: /Vertigo/ }));
  const send = sheet.getByRole("button", { name: "Suggest it" }), box = sheet.getByRole("textbox", { name: "Its story in emojis" });
  expect(send).toBeDisabled();
  await userEvent.type(box, "🕵️");
  await userEvent.click(send);
  expect(await sheet.findByRole("alert")).toHaveTextContent("3 to 10 emojis");
  expect(box).toHaveValue("🕵️");                                                                // still there to finish
  answer = { puzzles: [{ ...VERTIGO, id: 9, ok: null, says: "Waiting for a yes" }, yours], left: 2 };
  await userEvent.type(box, "🗼😵");
  await userEvent.click(send);
  expect(calls.at(-1).body).toEqual({ group_id: 1, film: "tmdb:1", emojis: "🕵️🗼😵" });
  expect(await sheet.findByText("Waiting for a yes")).toBeInTheDocument();
  expect(sheet.getByRole("status")).toHaveTextContent("An organizer or admin will have a look.");
  expect(sheet.getByRole("searchbox", { name: "Which film?" })).toBeInTheDocument();               // for another
});

test("with as many waiting as you can have, it says what you can still do", async () => {
  mockApi({ "GET /api/quizzes": { games: [{ ...GAME, suggest: true }] }, [`GET ${MINE}`]: { puzzles: [], left: 0 } });
  renderPage(<QuizGames apiBase="" groupId={1} />);
  await userEvent.click(await screen.findByRole("button", { name: "Suggest a puzzle" }));
  expect(await screen.findByText(/as many waiting as you can/)).toBeInTheDocument();
  expect(screen.getByRole("searchbox", { name: "Which film?" })).toBeInTheDocument();
});

test("someone who's read-only isn't offered it", async () => {
  mockApi({ "GET /api/quizzes": { games: [{ ...GAME, suggest: false }] } });
  renderPage(<QuizGames apiBase="" groupId={1} />);
  expect(await screen.findByText(/Which film is it/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Suggest a puzzle" })).toBeNull();
});

test("Play tells organizers how many are waiting", async () => {
  mockApi({ "GET /api/groups/club/game-posts": { waiting: [], skipped: [], puzzles: 7 } });
  renderPage(<GamesRunPanel apiBase="" slug="club" />);
  expect(await screen.findByRole("link", { name: "7 emoji puzzles to check →" })).toHaveAttribute("href", "/club?tab=settings&page=games#emoji-puzzles");
  expect(screen.queryByText("Nothing waiting for an OK.")).toBeNull();
});

test("with no puzzle to play, the game says so instead of offering a round", async () => {
  mockApi({ "GET /api/quizzes": { games: [{ kind: "emoji", emoji: "🎭", label: "Emoji plot", blurb: "Which film is it?", each: 1, cap: 5, earned_today: 0,
                                            best: 0, round: null, nothing: "No puzzles are approved yet." }] } });
  renderPage(<QuizGames apiBase="" groupId={1} canRun={false} />);
  const game = (await screen.findByText(/No puzzles are approved yet/)).closest(".quiz-game");
  expect(within(game).queryByRole("button")).toBeNull();
});
