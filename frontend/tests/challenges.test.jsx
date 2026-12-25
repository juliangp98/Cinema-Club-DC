import { useState } from "react";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import ChallengesSection from "../src/components/Challenges";
import Closest from "../src/components/Closest";
import ChallengePage from "../src/pages/ChallengePage";
import { dollars, readDollars } from "../src/money";
import NumberInput from "../src/ui/NumberInput";
import { mockApi, renderPage, reply } from "./support";

// Challenges (challenges.py): Play's section and the new-challenge sheet,
// and a challenge's page — accept, play against the clock, see the results.

const ana = { id: 1, name: "Ana" }, bo = { id: 2, name: "Bo" }, cy = { id: 3, name: "Cy" };
const you = (extra = {}) => ({ status: null, can_accept: false, can_join: false, can_play: false, can_back: false, can_cancel: false,
                               can_end: false, can_rematch: false, can_set_games: false, ...extra });
const player = (user, status, extra = {}) => ({ user, status, seat: false, score: null, round_scores: null, rounds_won: null,
                                                took_ms: null, net: null, winner: false, backers: 0, ...extra });
const challenge = (extra = {}) => ({
  id: 5, group_id: 1, kind: "who_said", label: "Who said it", games_line: "Who said it", gauntlet: false,
  rounds: [{ kind: "who_said", label: "Who said it", questions: 2 }], questions: 2, stake: 3, pot: 6, seats: 0,
  seats_left: 0, visibility: "club", reveal: "sealed", status: "open", closes_at: new Date(Date.now() + 3600e3).toISOString(),
  created_at: new Date().toISOString(), decided_at: null, created_by: { id: 1, name: "Ana" }, rematch_of: null, rematch: null,
  players: [player(ana, "accepted"), player(bo, "invited")], available: 17,
  backing: { open: true, total: 0, count: 0, allowed: true, mine: null, max: 10 }, you: you(), game_choices: null, ...extra,
});
const SETTINGS = { enabled: true, games: [{ kind: "who_said", label: "Who said it" }, { kind: "trivia", label: "Trivia" }],
                   max_stake: 10, backing: true, max_bet: 10, max_players: 8, max_seats: 6, questions: [1, 10], max_rounds: 6,
                   deadlines: { hour: "In an hour", tonight: "Tonight", days: "In 3 days" }, available: 17, on_the_line: 3 };
const SHELL = { role: "member", group: { id: 1, slug: "club", discord: false }, user: { id: 2, share_prefs: {} } };

test("Play's challenges: yours first, then the club's, then results — and a new one", async () => {
  const calls = mockApi({
    "GET /api/challenges": { ...SETTINGS, challenges: [
      challenge({ id: 5, you: you({ status: "invited", can_accept: true }) }),
      challenge({ id: 6, players: [player(ana, "finished"), player(cy, "accepted")], you: you({ can_back: true }) }),
      challenge({ id: 7, status: "done", players: [player(ana, "finished", { score: 4, winner: true, net: 3 }), player(bo, "finished", { score: 2, net: -3 })] }),
    ] },
    "GET /api/groups/club/members": [{ status: "active", user: ana }, { status: "active", user: bo }, { status: "active", user: cy }],
    "POST /api/challenges": body => challenge({ id: 9, ...body }),
  });
  renderPage(<ChallengesSection apiBase="" groupId={1} viewerId={2} />, { shell: SHELL });
  expect(await screen.findByRole("heading", { name: "Waiting for you" })).toBeInTheDocument();
  const [mine, live, done] = ["Waiting for you", "Live in the club", "Decided"].map(t => screen.getByRole("heading", { name: t }).nextSibling);
  expect(within(mine).getByRole("button", { name: "Accept or decline" })).toHaveClass("btn-primary");
  expect(within(live).getByRole("button", { name: "Back a player" })).toBeInTheDocument();
  expect(within(done).getByText("Ana").closest(".ch-person")).toContainElement(within(done).getByRole("img", { name: "won" }));
  expect(screen.getByText(/You have 17 🍿 to put in, and 3 🍿 on the line/)).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "Challenge someone" }));
  const sheet = within(screen.getByRole("dialog", { name: "New challenge" }));
  await userEvent.click(sheet.getByRole("button", { name: "Gauntlet" }));
  const games = sheet.getAllByRole("combobox", { name: /Game \d/ });
  expect(games).toHaveLength(3);
  await userEvent.selectOptions(games[0], "trivia");
  await userEvent.click(await sheet.findByRole("button", { name: /Cy/ }));
  await userEvent.click(sheet.getByRole("button", { name: "5 🍿" }));
  await userEvent.click(sheet.getByRole("button", { name: "Live" }));
  await userEvent.click(sheet.getByRole("button", { name: "Send the challenge" }));
  const sent = calls.find(c => c.method === "POST").body;
  expect(sent).toMatchObject({ group_id: 1, opponents: [3], stake: 5, reveal: "live", visibility: "club", deadline: "tonight",
                               rounds: [{ kind: "trivia", questions: 5 }, { kind: "random", questions: 5 }, { kind: "random", questions: 5 }] });
  expect(sent.announce).toBeUndefined();                        // no Discord here: nothing to post
});

test("a challenge's page: accept, play against the clock, then the results", async () => {
  const q = (n, extra = {}) => ({ id: 5, challenge: true, kind: "who_said", label: "Who said it", done: false, round: 0,
                                  rounds: 1, q: n, of: 2, score: n, round_score: n, last: null, each: 1, by_step: false,
                                  quote: `Line ${n + 1}`, film: { title: "Casablanca", year: 1942 }, options: ["Rick", "Ilsa", "Victor", "Louis"],
                                  turn: `0-${n}-1`, ends_at: new Date(Date.now() + 30e3).toISOString(), ...extra });
  let state = challenge({ you: you({ status: "invited", can_accept: true }) });
  const calls = mockApi({
    "GET /api/challenges/5": () => state,
    "POST /api/challenges/5/respond": () => (state = challenge({ players: [player(ana, "accepted"), player(bo, "accepted")], you: you({ status: "accepted", can_play: true }) })),
    "GET /api/challenges/5/play": () => ({ question: q(0), challenge: state }),
    "POST /api/challenges/5/play": () => ({ answered: q(0, { done: true, answer: 0, last: { right: true, paid: 1, points: 1 } }),
                                            question: q(1, { last: { right: true, paid: 1, points: 1 } }), challenge: state }),
  });
  renderPage(<Routes><Route path="/challenges/:challengeId" element={<ChallengePage apiBase="" />} /></Routes>, { route: "/challenges/5" });
  expect(await screen.findByText(/The kernels you score decide the winner/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Accept (3 🍿)" }));
  expect(calls.at(-1)).toEqual({ method: "POST", path: "/api/challenges/5/respond", body: { accept: true } });
  await userEvent.click(await screen.findByRole("button", { name: "Play now" }));
  expect(await screen.findByRole("timer")).toHaveTextContent(/(29|30)s/);
  expect(screen.getByText("“Line 1”")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /A Rick/ }));
  expect(await screen.findByText("“Line 2”")).toBeInTheDocument();
  expect(calls.at(-1).body).toEqual({ choice: 0, turn: "0-0-1" });
  expect(screen.getByRole("status")).toHaveTextContent("Right! +1 🍿");                        // kernels, like the solo games
  expect(screen.getByText(/Question 2 of 2\. 1 🍿 scored/)).toBeInTheDocument();
});

test("decided: game by game, side by side, and a rematch", async () => {
  const done = challenge({
    status: "done", gauntlet: true, games_line: "Gauntlet: Who said it, Trivia", kind: "gauntlet", label: "Gauntlet",
    rounds: [{ kind: "who_said", label: "Who said it", questions: 1 }, { kind: "trivia", label: "Trivia", questions: 1 }],
    players: [player(ana, "finished", { score: 3, rounds_won: 2, winner: true, net: 3 }), player(bo, "finished", { score: 0, rounds_won: 0, net: -3 })],
    you: you({ status: "finished", can_rematch: true }),
    results: [{ round: 0, kind: "who_said", label: "Who said it", winners: [1],
                questions: [{ q: 0, what: null, prompt: "“Play it.”", answer: "Ilsa", picture: { title: "Casablanca", poster_url: "/casablanca.jpg" },
                              answers: { 1: { right: true, points: 1 }, 2: { right: false, points: 0, said: "Rick" } } }] },
              { round: 1, kind: "trivia", label: "Trivia", winners: [1],
                questions: [{ q: 0, what: "Who directed it", prompt: "Who directed Vertigo?", answer: "Hitchcock", picture: { title: "Vertigo", poster_url: null },
                              answers: { 1: { right: true, points: 2 }, 2: { timeout: true, points: 0 } } },
                            { q: 1, what: "Put in order", prompt: "Oldest first.", answer: "Vertigo, Alien", picture: { title: "Vertigo", poster_url: null },
                              answers: { 1: { right: true, points: 3 } } }] }],
  });
  const calls = mockApi({ "GET /api/challenges/5": done, "POST /api/challenges/5/rematch": challenge({ id: 8, stake: 6 }), "GET /api/challenges/8": challenge({ id: 8 }) });
  renderPage(<Routes><Route path="/challenges/:challengeId" element={<ChallengePage apiBase="" />} /></Routes>, { route: "/challenges/5" });
  expect(await screen.findByText("Game 1: Who said it")).toBeInTheDocument();
  expect(screen.getByText("2 games, 3 🍿 scored")).toBeInTheDocument();
  const trivia = screen.getByText("Game 2: Trivia").closest(".ui-panel");
  const said = panel => within(panel).getAllByRole("list", { name: "Who got it" }).map(l => within(l).getAllByRole("listitem").map(x => x.lastChild.textContent));
  expect(said(trivia)).toEqual([["Ana +2 🍿", "Bo ran out of time"], ["Ana +3 🍿", "Bo didn't get to it"]]);
  expect(within(trivia).getByText("Hitchcock")).toBeInTheDocument();
  const lines = screen.getByText("Game 1: Who said it").closest(".ui-panel");
  expect(said(lines)).toEqual([["Ana +1 🍿", "Bo said Rick"]]);                                   // what they said instead
  expect(lines.querySelector("img.ch-asked-poster")).toHaveAttribute("src", expect.stringContaining("/casablanca.jpg"));
  await userEvent.click(screen.getByRole("button", { name: "Double or nothing" }));
  expect(calls.find(c => c.path === "/api/challenges/5/rematch").body).toEqual({ double: true });
});

const question = (n, extra = {}) => ({
  id: 5, challenge: true, kind: "who_said", label: "Who said it", done: false, round: 0, rounds: 1, q: n, of: 3,
  score: 0, round_score: 0, last: null, each: 1, by_step: false, quote: `Line ${n + 1}`, film: { title: "Casablanca", year: 1942 },
  options: ["Rick", "Ilsa", "Victor", "Louis"], turn: `0-${n}-1`, left_ms: 30000, ends_at: new Date(Date.now() + 30e3).toISOString(), ...extra });
const playing = challenge({ players: [player(ana, "accepted"), player(bo, "accepted")], you: you({ status: "accepted", can_play: true }) });
const openPage = () => renderPage(<Routes><Route path="/challenges/:challengeId" element={<ChallengePage apiBase="" />} /></Routes>, { route: "/challenges/5" });

test("the clock counts from what the server says is left, whatever this phone's clock says", async () => {
  mockApi({ "GET /api/challenges/5": playing,
            // This phone is ten minutes ahead: by its clock the question ended long ago.
            "GET /api/challenges/5/play": { challenge: playing, question: question(0, { left_ms: 20000, ends_at: new Date(Date.now() - 580e3).toISOString() }) } });
  openPage();
  await userEvent.click(await screen.findByRole("button", { name: "Play now" }));
  expect(await screen.findByRole("timer")).toHaveTextContent(/(19|20)s/);
});

test("an answer to a question that's behind you: shows where you are, with nothing to say about it", async () => {
  let at = 0;
  const calls = mockApi({ "GET /api/challenges/5": playing,
                          "GET /api/challenges/5/play": () => ({ challenge: playing, question: question(at) }),
                          "POST /api/challenges/5/play": () => { at = 2; return reply(409, { error: "That question has moved on.", code: "stale" }); } });
  openPage();
  await userEvent.click(await screen.findByRole("button", { name: "Play now" }));
  const rick = await screen.findByRole("button", { name: /A Rick/ });
  fireEvent.click(rick);
  fireEvent.click(rick);                                                  // the same tap, twice
  expect(await screen.findByText("“Line 3”")).toBeInTheDocument();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(calls.filter(c => c.method === "POST")).toHaveLength(1);
});

test("an answer that couldn't be saved says so", async () => {
  mockApi({ "GET /api/challenges/5": playing, "GET /api/challenges/5/play": { challenge: playing, question: question(0) },
            "POST /api/challenges/5/play": reply(500, {}) });
  openPage();
  await userEvent.click(await screen.findByRole("button", { name: "Play now" }));
  await userEvent.click(await screen.findByRole("button", { name: /A Rick/ }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't save that. Try again.");
  expect(screen.getByRole("button", { name: /A Rick/ })).toBeEnabled();
});

test("films to put in order, in a challenge: sent together, and the next question starts with none placed", async () => {
  const order = n => question(n, { kind: "trivia", label: "Trivia", what: "Put in order", difficulty: "hard", shape: "order", quote: null, film: null,
                                   prompt: "Put these in order, oldest first.", options: ["Vertigo", "Heat", "Alien", "Stalker"] });
  const calls = mockApi({ "GET /api/challenges/5": playing, "GET /api/challenges/5/play": { challenge: playing, question: order(0) },
                          "POST /api/challenges/5/play": () => ({ challenge: playing, answered: {}, question: { ...order(1), options: ["Ran", "Jaws", "Brazil", "Tampopo"] } }) });
  openPage();
  await userEvent.click(await screen.findByRole("button", { name: "Play now" }));
  for (const film of [/Vertigo/, /Stalker/, /Alien/]) await userEvent.click(await screen.findByRole("button", { name: film }));
  expect(screen.getByRole("button", { name: "Submit" })).toBeDisabled();
  await userEvent.keyboard("2");
  await userEvent.click(screen.getByRole("button", { name: "Submit" }));
  expect(await screen.findByRole("button", { name: /Tampopo/ })).toHaveAttribute("aria-pressed", "false");
  expect(screen.getByText("Tap them in order, first to last.")).toBeInTheDocument();
  expect(calls.find(c => c.method === "POST").body).toEqual({ choice: [0, 3, 2, 1], turn: "0-0-1" });
});

test("nothing for you to do: no empty box", async () => {
  mockApi({ "GET /api/challenges/5": challenge() });
  openPage();
  expect(await screen.findByText(/The kernels you score/)).toBeInTheDocument();
  expect(screen.queryByRole("region", { name: "What you can do" })).toBeNull();
});

test("one failed check for news leaves the challenge on the page; none while it's out of sight", async () => {
  vi.useFakeTimers();
  const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(false);
  try {
    let up = true;
    const calls = mockApi({ "GET /api/challenges/5": () => (up ? playing : reply(404, {})) });
    openPage();
    await act(() => vi.advanceTimersByTimeAsync(10));
    expect(screen.getByRole("button", { name: "Play now" })).toBeInTheDocument();
    up = false;
    await act(() => vi.advanceTimersByTimeAsync(15000));
    expect(calls).toHaveLength(2);
    expect(screen.getByRole("button", { name: "Play now" })).toBeInTheDocument();
    hidden.mockReturnValue(true);
    await act(() => vi.advanceTimersByTimeAsync(60000));
    expect(calls).toHaveLength(2);
    hidden.mockReturnValue(false);
    await act(async () => document.dispatchEvent(new Event("visibilitychange")));      // back: at once
    expect(calls).toHaveLength(3);
  } finally { vi.useRealTimers(); hidden.mockRestore(); }
});

test("a number box lets you clear it and type; it's held to its range when you leave", async () => {
  const Box = () => { const [n, setN] = useState(5); return <><label htmlFor="n">Questions</label><NumberInput id="n" min={3} max={12} value={n} onChange={setN} /><p>{n} set</p></>; };
  render(<Box />);
  const box = screen.getByLabelText("Questions");
  await userEvent.clear(box);
  expect(box).toHaveValue(null);
  await userEvent.type(box, "12");                                        // the 1 on the way isn't turned into 3
  expect(box).toHaveValue(12);
  expect(screen.getByText("12 set")).toBeInTheDocument();
  await userEvent.clear(box);
  await userEvent.type(box, "40");
  await userEvent.tab();
  expect(box).toHaveValue(12);
  await userEvent.clear(box);
  await userEvent.tab();
  expect(box).toHaveValue(12);                                            // left empty: as it was
});

test("switched off: the ones being played are still there to finish, and nothing to start", async () => {
  const off = list => mockApi({ "GET /api/challenges": { enabled: false, games: [], available: 0, on_the_line: 0, challenges: list }, "GET /api/tournaments": { tournaments: [] } });
  off([challenge({ id: 5, you: you({ status: "accepted", can_play: true }) }), challenge({ id: 7, status: "done" })]);
  const { unmount } = renderPage(<ChallengesSection apiBase="" groupId={1} viewerId={1} canRun={false} />);
  expect(await screen.findByText(/The ones that had started can still be finished/)).toBeInTheDocument();
  expect(screen.getByText("Waiting for you")).toBeInTheDocument();
  expect(screen.queryByText("Decided")).toBeNull();
  expect(screen.queryByRole("button", { name: "Challenge someone" })).toBeNull();
  unmount();
  off([]);
  renderPage(<ChallengesSection apiBase="" groupId={1} viewerId={1} canRun={false} />);
  expect(await screen.findByText("Challenges aren't on in this club yet.")).toBeInTheDocument();
});

test("two films to connect: a move at a time, two minutes on the clock, and how each got there", async () => {
  const film = (id, title, year) => ({ id, title, year, poster_url: null });
  const heat = film(1, "Heat", 1995), fargo = film(2, "Fargo", 1996);
  const q = (turn, extra = {}) => ({ id: 5, challenge: true, kind: "connect", label: "Connect two films", done: false, round: 0, rounds: 1, q: 0, of: 1, score: 0,
    turn, seconds: 120, left_ms: 110000, ends_at: new Date(Date.now() + 110000).toISOString(), last: null,
    play: { from: heat, to: fargo, chain: [], of: "people", choices: [{ id: 7, name: "Val Kilmer", photo: null }], tried: 0, most: 10, connected: false }, ...extra });
  const c = challenge({ id: 5, kind: "connect", label: "Connect two films", questions: 1, rounds: [{ kind: "connect", label: "Connect two films", questions: 1 }],
                        players: [player(ana, "accepted"), player(bo, "accepted")], you: you({ status: "accepted", can_play: true }) });
  const moved = q("0-0-2", { play: { ...q("").play, chain: [{ id: 7, name: "Val Kilmer", photo: null }], of: "films", choices: [film(3, "Willow", 1988)], tried: 1 } });
  const calls = mockApi({
    "GET /api/challenges/5": c,
    "GET /api/challenges/5/play": { question: q("0-0-1"), challenge: c },
    "POST /api/challenges/5/play": { answered: null, question: moved, challenge: c },
  });
  renderPage(<Routes><Route path="/challenges/:challengeId" element={<ChallengePage apiBase="" />} /></Routes>, { route: "/challenges/5", shell: SHELL });
  expect(await screen.findByText(/Two minutes a pair\. Once you start/)).toBeInTheDocument();
  expect(screen.getByText("1 pair")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Play now" }));
  expect(await screen.findByText("Who from Heat?")).toBeInTheDocument();
  expect(screen.getByText(/Pair 1 of 1/)).toBeInTheDocument();
  expect(screen.getByRole("timer")).toHaveTextContent(/1:(49|50)/);
  await userEvent.click(screen.getByRole("button", { name: /Val Kilmer/ }));
  expect(calls.at(-1).body).toEqual({ choice: "p7", turn: "0-0-1" });
  expect(await screen.findByText("Which of Val Kilmer's films?")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Go back one" }));
  expect(calls.at(-1).body).toEqual({ choice: "undo", turn: "0-0-2" });
  await userEvent.click(screen.getByRole("button", { name: "Give up" }));
  expect(calls.at(-1).body.choice).toBe("end");
});

test("what was asked of two films to connect says how they got there", async () => {
  mockApi({ "GET /api/challenges/5": challenge({
    status: "done", kind: "connect", label: "Connect two films", players: [player(ana, "finished", { score: 5, winner: true, net: 3 }), player(bo, "finished", { score: 0, net: -3 })],
    results: [{ round: 0, kind: "connect", label: "Connect two films", winners: [1], questions: [{ q: 0, what: null, prompt: "From Heat (1995) to Fargo (1996)", answer: "Val Kilmer → Willow → Bo Actor",
      picture: { title: "Heat", poster_url: null }, answers: { 1: { right: true, points: 5, ms: 9000, timeout: false, said: null, how: "through 2 people" }, 2: { right: false, points: 0, ms: 1, timeout: false, said: null, how: null } } }] }] }) });
  renderPage(<Routes><Route path="/challenges/:challengeId" element={<ChallengePage apiBase="" />} /></Routes>, { route: "/challenges/5", shell: SHELL });
  expect(await screen.findByText(/\+5 🍿, through 2 people/)).toBeInTheDocument();
  expect(screen.getByText("missed it", { exact: false })).toBeInTheDocument();
});

// ─── Closest without going over ───────────────────────────────────────────────

const FILM = { id: 9, title: "Heat", year: 1995, poster_url: null };
const near = (extra = {}) => ({ id: 3, status: "open", film: FILM, closes_at: new Date(Date.now() + 3600e3).toISOString(), guesses: 0, by: "Ana", mine: null, can_cancel: false, ...extra });
const table = (extra = {}) => ({ enabled: true, takes_part: true, on: null, last: null, ...extra });
const show = (first, answers = {}) => {
  const calls = mockApi({ "GET /api/closest": first, ...answers });
  renderPage(<Closest apiBase="" groupId={1} />, { shell: SHELL });
  return calls;
};

test("closest: start one about the film you're dealt, or another", async () => {
  const calls = show((b, url) => (url.includes("deal=1") ? { film: url.includes("but=9") ? { ...FILM, id: 10, title: "Fargo" } : FILM } : table()),
                     { "POST /api/closest": table({ on: near({ can_cancel: true }) }) });
  await userEvent.click(await screen.findByRole("button", { name: "Start one" }));
  expect(await screen.findByText("Heat", { selector: "strong" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Another film" }));
  expect(await screen.findByText("Fargo", { selector: "strong" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "In an hour" }));
  await userEvent.click(screen.getByRole("button", { name: "Start it" }));
  expect(calls.find(c => c.body?.film).body).toEqual({ group_id: 1, film: 10, deadline: "hour" });
  expect(await screen.findByRole("button", { name: "Call it off" })).toBeInTheDocument();
});

test("closest: slide to a guess or type one, and change it; nobody's is shown", async () => {
  const calls = show(table({ on: near({ guesses: 2 }) }), { "POST /api/closest/3/guess": b => table({ on: near({ guesses: 3, mine: { amount: b.guess, says: "$187.4M" } }) }) });
  expect(await screen.findByText(/2 guesses/)).toBeInTheDocument();
  const go = screen.getByRole("button", { name: "Guess" }), box = screen.getByRole("textbox"), line = screen.getByRole("slider");
  expect(go).toBeDisabled();
  fireEvent.change(line, { target: { value: "300" } });
  expect(box).toHaveValue("$55M");
  await userEvent.clear(box);
  await userEvent.type(box, "187.4 million");
  expect(line).toHaveAttribute("aria-valuetext", "$187.4M");
  await userEvent.click(go);
  expect(calls.find(c => c.body?.guess).body).toEqual({ guess: 187400000 });
  expect(await screen.findByText(/You can change it until it closes/)).toHaveTextContent("You said $187.4M.");
  expect(screen.getByRole("button", { name: "Change it" })).toBeDisabled();
});

test("closest: how it came out, whoever won first, and those who only look on can't guess", async () => {
  const said = (user, amount, says, extra) => ({ user, amount, says, over: false, winner: false, earned: 0, ...extra });
  show(table({ takes_part: false, last: near({ status: "done", made: 187400000, made_says: "$187.4M", guesses: 3,
    said: [said(cy, 25e7, "$250M", { over: true }), said(ana, 18e7, "$180M", { winner: true, earned: 3 }), said(bo, 9e7, "$90M")] }) }));
  expect(await screen.findByRole("status")).toHaveTextContent("Ana came closest, with $180M. +3 🍿");
  expect(within(screen.getByRole("list", { name: "Everybody else" })).getAllByRole("listitem").map(x => x.textContent.trim())).toEqual([expect.stringContaining("Cy $250Mover"), expect.stringContaining("Bo $90M")]);
  expect(screen.queryByRole("button")).toBeNull();
});

test("money as people type it, the same as the backend reads it", () => {
  const read = { "$250 million": 25e7, "250m": 25e7, "250": 25e7, "1.2 billion": 12e8, "250,000,000": 25e7, " 90  Million dollars ": 9e7, "750k": 75e4, "1500": 15e8, "1 dollar": 1, "": null, "lots": null, "0": null, "1.2.3": null, "99 billion": null };
  expect(Object.keys(read).map(readDollars)).toEqual(Object.values(read));
  expect([187400000, 25e7, 1245000000, 2e9, 999000, 1].map(dollars)).toEqual(["$187.4M", "$250M", "$1.245B", "$2B", "$999K", "$1"]);
});
