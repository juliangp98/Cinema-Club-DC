import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import QuizGames from "../src/components/QuizGames";
import { clubPage, mockApi, renderPage, reply } from "./support";

// Quiz games on Play (R15): each one the club has on, played in place.

const film = (key, title, year) => ({ key, title, year, poster_url: null });
const game = { kind: "higher_lower", emoji: "↕️", label: "Higher or lower", blurb: "Before or after?", each: 1, cap: 5,
               earned_today: 0, best: 0, round: null };
const round = (extra = {}) => ({ id: 4, turn: "t0", kind: "higher_lower", label: "Higher or lower", emoji: "↕️", done: false, score: 0,
                                 earned: 0, each: 1, left_today: 5, last: null, history: [],
                                 current: film("a", "Vertigo", 1958), next: film("b", "Alien", null), ...extra });

test("higher or lower: start, call it, and the run goes on", async () => {
  const calls = mockApi({
    "GET /api/quizzes": { games: [game] },
    "POST /api/quizzes/start": round(),
    "POST /api/quizzes/answer": round({ score: 1, earned: 1, left_today: 4, last: { right: true, paid: 1 },
                                        history: [film("a", "Vertigo", 1958)], current: film("b", "Alien", 1979),
                                        next: film("c", "Heat", null) }),
  });
  renderPage(<QuizGames apiBase="" groupId={1} canRun={false} />);
  await userEvent.click(await screen.findByRole("button", { name: "Play" }));
  const group = await screen.findByRole("group", { name: "Did Alien come out before or after 1958?" });
  await userEvent.click(within(group).getByRole("button", { name: "After 1958" }));
  expect(calls.at(-1)).toEqual({ method: "POST", path: "/api/quizzes/answer", body: { group_id: 1, round_id: 4, choice: "after", turn: "t0" } });
  expect(await screen.findByRole("status")).toHaveTextContent("Right! +1 🍿");
  expect(screen.getByRole("button", { name: "Before 1979" })).toBeInTheDocument();          // the next call
  expect(screen.getByText(/4 left today/)).toBeInTheDocument();
});

test("none on: organizers see where to turn them on", async () => {
  mockApi({ "GET /api/quizzes": { games: [] } });
  renderPage(<QuizGames apiBase="" groupId={1} canRun />);
  expect(await screen.findByRole("link", { name: "Turn them on in Club settings" })).toHaveAttribute("href", "/club?tab=settings&page=games");
});

test("each game is its own switch in Club settings", async () => {
  const group = { id: 1, slug: "club", name: "Club", discord: false, theatres: [], trivia: { enabled: false }, bingo: { enabled: false },
                  notes: { enabled: false }, quizzes: { higher_lower: false, who_said: true } };
  const calls = mockApi({ "GET /api/theatres": [], "GET /api/groups/club/members": [], "GET /api/groups/club/game-posts": { waiting: [], skipped: [] },
                          "PUT /api/groups/club": body => ({ ...group, ...body }) });
  clubPage("games", group);
  const hl = await screen.findByRole("switch", { name: /Higher or lower/ });
  expect(hl).not.toBeChecked();
  expect(screen.getByRole("switch", { name: /Who said it/ })).toBeChecked();
  await userEvent.click(hl);
  expect(calls.find(c => c.method === "PUT").body).toEqual({ quizzes: { higher_lower: true } });
});

test("guess from the reviews: another review costs a kernel, the source is said but no one's named", async () => {
  const rev = (extra = {}) => ({ id: 9, kind: "reviews", label: "Guess from the reviews", done: false, score: 0, earned: 0,
                                 each: 3, by_step: true, left_today: 5, last: null, step: 1, steps: 3, worth: 3, worth_next: 2, ask: "Which film?", more: "Another line",
                                 clues: [{ text: "The score alone will follow you home.", from: "club" }],
                                 options: ["Vertigo (1958)", "Psycho (1960)", "The Birds (1963)", "Rear Window (1954)"], ...extra });
  const calls = mockApi({
    "GET /api/quizzes": { games: [{ ...game, kind: "reviews", label: "Guess from the reviews", each: 3, by_step: true }] },
    "POST /api/quizzes/start": rev(),
    "POST /api/quizzes/answer": body => (body.choice === "more"
      ? rev({ step: 2, worth: 2, clues: [...rev().clues, { text: "Dreamy, sad and perfectly made.", from: "tmdb" }] })
      : rev({ done: true, step: 2, worth: 2, answer: 0, film: { title: "Vertigo", year: 1958 }, last: { right: true, paid: 2 },
              clues: [...rev().clues, { text: "Dreamy, sad and perfectly made.", from: "tmdb" }] })),
  });
  renderPage(<QuizGames apiBase="" groupId={1} canRun={false} />);
  expect(await screen.findByText("3, 2 or 1 🍿, 5 left today")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Play" }));
  expect(await screen.findByText(/from a club member's Letterboxd diary/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Another line (then worth 2)" }));
  expect(await screen.findByText(/from a review on TMDB/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /Vertigo \(1958\)/ }));
  expect(calls.at(-1).body).toEqual({ group_id: 1, round_id: 9, choice: 0 });
  expect(await screen.findByRole("status")).toHaveTextContent("Right! +2 🍿");
});

test("play again shows the loading reel while the next round is found", async () => {
  let release;
  mockApi({
    "GET /api/quizzes": { games: [{ ...game, round: round({ done: true, last: { right: false, paid: 0 } }) }] },
    "POST /api/quizzes/start": () => new Promise(r => { release = () => r(round({ id: 5 })); }),
  });
  renderPage(<QuizGames apiBase="" groupId={1} canRun={false} />);
  await userEvent.click(await screen.findByRole("button", { name: "Play again" }));
  expect(await screen.findByText("Setting up a round…")).toBeInTheDocument();             // the site's loading reel
  expect(screen.getByRole("button", { name: "Play again" })).toBeDisabled();
  release();
  expect(await screen.findByRole("group", { name: /Did Alien come out before or after 1958/ })).toBeInTheDocument();
  expect(screen.queryByText("Setting up a round…")).not.toBeInTheDocument();
});

test("a round started in Discord shows here, even over what this tab remembers", async () => {
  mockApi({ "GET /api/quizzes": { games: [game] } });
  const { unmount } = renderPage(<QuizGames apiBase="" groupId={1} />);
  await screen.findByRole("button", { name: "Play" });
  unmount();
  mockApi({ "GET /api/quizzes": { games: [{ ...game, round: round() }] } });
  renderPage(<QuizGames apiBase="" groupId={1} />);
  expect(await screen.findByRole("button", { name: "After 1958" })).toBeInTheDocument();
});

test("an answer to a call that's behind you: shows the one you're on, with nothing to say about it", async () => {
  let now = round();
  mockApi({ "GET /api/quizzes": () => ({ games: [{ ...game, round: now }] }),
            "POST /api/quizzes/answer": () => { now = round({ turn: "t3", score: 3, current: film("c", "Heat", 1995) });
                                                return reply(409, { error: "That one has moved on.", code: "stale" }); } });
  renderPage(<QuizGames apiBase="" groupId={1} />);
  await userEvent.click(await screen.findByRole("button", { name: "After 1958" }));
  expect(await screen.findByRole("button", { name: "After 1995" })).toBeEnabled();
  expect(screen.queryByRole("alert")).toBeNull();
});

test("a round finished somewhere else: says so, and you can start another", async () => {
  let now = round();
  mockApi({ "GET /api/quizzes": () => ({ games: [{ ...game, round: now }] }),
            "POST /api/quizzes/answer": () => { now = null; return reply(400, { error: "That round is over. Start another." }); } });
  renderPage(<QuizGames apiBase="" groupId={1} />);
  await userEvent.click(await screen.findByRole("button", { name: "After 1958" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("That round is over. Start another.");
  expect(screen.getByRole("button", { name: "Play" })).toBeEnabled();
});

const still = (extra = {}) => ({ id: 12, turn: "1", kind: "still", label: "Name the film", done: false, score: 0, earned: 0, each: 3,
                                 by_step: true, left_today: 5, last: null, picked: null, step: 1, steps: 3, worth: 3, worth_next: 2, ask: "Which film is this still from?", more: "Zoom out", mode: "", image: "/api/quizzes/still/12/tok-1.jpg",
                                 options: ["Vertigo (1958)", "Psycho (1960)", "The Birds (1963)", "Rear Window (1954)"], ...extra });
const stillGame = { ...game, kind: "still", label: "Name the film", each: 3, by_step: true };

test("higher or lower by running time and by critics' scores", async () => {
  const WORDS = { runtime: it => ({ ask: `Is Alien (1979) shorter or longer than ${it}?`, less: `Shorter than ${it}`, more: `Longer than ${it}`, note: null }),
                  critics: it => ({ ask: `Did critics score Alien (1979) lower or higher than ${it}?`, less: `Lower than ${it}`, more: `Higher than ${it}`, note: "Rotten Tomatoes scores, when we last checked." }) };
  const by = (kind, now, next, extra = {}) => round({ by: kind, mode: kind, mode_label: kind === "runtime" ? "running times" : "critics’ scores", words: WORDS[kind](now),
                                                      current: { ...film("a", "Vertigo", 1958), value: 1, says: now },
                                                      next: { ...film("b", "Alien", 1979), value: next, says: next }, ...extra });
  const calls = mockApi({
    "GET /api/quizzes": { games: [{ ...game, round: by("runtime", "128 min", null) }] },
    "POST /api/quizzes/answer": by("critics", "92%", null, { last: { right: true, paid: 1 } }),
  });
  renderPage(<QuizGames apiBase="" groupId={1} canRun={false} />);
  expect(await screen.findByRole("group", { name: "Is Alien (1979) shorter or longer than 128 min?" })).toBeInTheDocument();
  expect(screen.getByText("Alien (1979)").nextSibling).toHaveTextContent("?");
  await userEvent.click(screen.getByRole("button", { name: "Shorter than 128 min" }));
  expect(calls.at(-1).body.choice).toBe("before");
  expect(await screen.findByRole("group", { name: "Did critics score Alien (1979) lower or higher than 92%?" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Higher than 92%" })).toBeEnabled();
  expect(screen.getByText("Rotten Tomatoes scores, when we last checked.")).toBeInTheDocument();
});

test("once a run's over, how the two measure up", async () => {
  const words = { ask: "Did Alien (1979) make less or more than $471M?", less: "Less than $471M", more: "More than $471M", note: "Worldwide, from TMDB. In the dollars of the day." };
  mockApi({ "GET /api/quizzes": { games: [{ ...game, round: round({ by: "gross", mode: "gross", mode_label: "box office", words, done: true, last: { right: false, paid: 0 },
    current: { ...film("a", "Jaws", 1975), value: 470653000, says: "$471M", size: 1 }, next: { ...film("b", "Alien", 1979), value: 104931801, says: "$105M", size: 0.223 } }) }] } });
  renderPage(<QuizGames apiBase="" groupId={1} canRun={false} />);
  expect(await screen.findByText("$105M")).toBeInTheDocument();
  expect([...document.querySelectorAll(".quiz-film-bar i")].map(b => b.style.width)).toEqual(["100%", "22.3%"]);
  expect(screen.queryByRole("group", { name: words.ask })).toBeNull();
  expect(screen.getByText(words.note)).toBeInTheDocument();
});

test("name the film from its cast: fifth billed first, and a frame for each still to come", async () => {
  const faces = ["Eve", "Dan", "Cam", "Bo", "Ana"].map(name => ({ name, photo: `https://image.tmdb.org/t/p/w185/${name}.jpg` }));
  const cast = (n, extra = {}) => still({ mode: "cast", mode_label: "the cast", image: undefined, steps: 5, step: n, faces: faces.slice(0, n), ask: "Which film are they all in?", more: "One higher up the bill", ...extra });
  const calls = mockApi({ "GET /api/quizzes": { games: [{ ...stillGame, round: cast(1, { worth: 3, worth_next: 3 }) }] }, "POST /api/quizzes/answer": cast(2, { turn: "2", worth: 3, worth_next: 2 }) });
  renderPage(<QuizGames apiBase="" groupId={1} canRun={false} />);
  const bill = within(await screen.findByRole("list", { name: "The cast, from fifth billed up" }));
  expect(bill.getAllByRole("listitem").map(li => li.textContent)).toEqual(["Eve"]);
  expect(document.querySelectorAll(".quiz-cast .hidden")).toHaveLength(4);
  expect(screen.getByText("Which film are they all in?")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "One higher up the bill (still worth 3)" }));
  expect(calls.at(-1).body.choice).toBe("more");
  expect(await screen.findByRole("button", { name: "One higher up the bill (then worth 2)" })).toBeInTheDocument();
  expect(bill.getAllByRole("listitem")).toHaveLength(2);
});

test("name the film from a blurred poster", async () => {
  mockApi({ "GET /api/quizzes": { games: [{ ...stillGame, round: still({ mode: "poster", mode_label: "blurred poster", ask: "Which film is this the poster of?", more: "Sharpen it" }) }] } });
  renderPage(<QuizGames apiBase="" groupId={1} canRun={false} />);
  expect(await screen.findByAltText("A poster, blurred")).toHaveClass("quiz-blurred");
  expect(screen.getByRole("button", { name: "Sharpen it (then worth 2)" })).toBeInTheDocument();
});

const whoGame = { ...game, kind: "who_said", label: "Who said it" };
const said = (extra = {}) => ({ id: 14, turn: "1", kind: "who_said", label: "Who said it", done: false, score: 0, earned: 0, each: 1,
                                left_today: 5, last: null, picked: null, mode: "", mode_label: null, quote: "Here’s looking at you, kid.",
                                film: film("c", "Casablanca", 1942), options: ["Ilsa", "Rick", "Sam", "Ugarte"], ...extra });

test("who said it: the actors beside their characters, once it's over", async () => {
  const players = ["Bea", "Ann", "Cy", "Di"].map(name => ({ name, photo: `https://image.tmdb.org/t/p/w185/${name}.jpg` }));
  mockApi({
    "GET /api/quizzes": { games: [{ ...whoGame, round: said() }] },
    "POST /api/quizzes/answer": said({ done: true, answer: 1, picked: 1, last: { right: true, paid: 1 }, players }),
  });
  const { container } = renderPage(<QuizGames apiBase="" groupId={1} canRun={false} />);
  expect((await screen.findAllByRole("button", { name: /Ilsa|Rick|Sam|Ugarte/ })).map(b => b.querySelector("img"))).toEqual([null, null, null, null]);
  await userEvent.click(screen.getByRole("button", { name: /Rick/ }));
  expect(await screen.findByRole("button", { name: "B Rick Ann The answer" })).toHaveClass("right");
  expect(container.querySelectorAll(".trivia-option img")).toHaveLength(4);
});

test("who said it: names alone when a photo's missing", async () => {
  mockApi({ "GET /api/quizzes": { games: [{ ...whoGame, round: said({ done: true, answer: 1, picked: 0, last: { right: false, paid: 0 },
                                                                      players: ["Bea", "Ann", "Cy", "Di"].map(name => ({ name, photo: null })) }) }] } });
  const { container } = renderPage(<QuizGames apiBase="" groupId={1} canRun={false} />);
  expect(await screen.findByRole("button", { name: "A Ilsa Bea Your pick" })).toHaveClass("wrong");
  expect(container.querySelector(".trivia-option img, .answer-pic")).toBeNull();
});

test("finish the line: picked before a round, and it says whose line it was after", async () => {
  const line = { mode: "line", mode_label: "finish the line", quote: undefined, line: "We'll always have", options: ["Rome", "Paris", "that summer", "this song"] };
  const calls = mockApi({
    "GET /api/quizzes": { games: [{ ...whoGame, modes: [{ value: "", label: "Who said it" }, { value: "line", label: "Finish the line" }] }] },
    "POST /api/quizzes/start": said(line),
    "POST /api/quizzes/answer": said({ ...line, done: true, answer: 1, picked: 1, last: { right: true, paid: 1 }, quote: "We'll always have Paris.", by: "Rick Blaine" }),
  });
  renderPage(<QuizGames apiBase="" groupId={1} canRun={false} />);
  await userEvent.click(within(await screen.findByRole("group", { name: "How to play" })).getByRole("button", { name: "Finish the line" }));
  await userEvent.click(screen.getByRole("button", { name: "Play" }));
  expect(calls.at(-1).body).toEqual({ group_id: 1, kind: "who_said", mode: "line" });
  expect(await screen.findByText("“We'll always have …”")).toBeInTheDocument();
  expect(screen.getByText(/How does it end, in/)).toHaveTextContent("How does it end, in Casablanca (1942)?");
  expect(screen.queryByRole("group", { name: "How to play" })).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: /Paris/ }));
  expect(await screen.findByText("“We'll always have Paris.”")).toBeInTheDocument();
  expect(screen.getByText(/Rick Blaine, in/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Play again" }));                     // the same way again
  expect(calls.at(-1).body).toEqual({ group_id: 1, kind: "who_said", mode: "line" });
});

test("a wrong pick is marked, next to the right answer", async () => {
  mockApi({
    "GET /api/quizzes": { games: [{ ...stillGame, round: still() }] },
    "POST /api/quizzes/answer": still({ done: true, answer: 0, picked: 2, film: { title: "Vertigo", year: 1958 }, last: { right: false, paid: 0 } }),
  });
  renderPage(<QuizGames apiBase="" groupId={1} canRun={false} />);
  await userEvent.click(await screen.findByRole("button", { name: /The Birds/ }));
  expect(await screen.findByRole("status")).toHaveTextContent("Not quite.");
  expect(screen.getByRole("button", { name: /The Birds/ })).toHaveClass("wrong");
  expect(screen.getByRole("button", { name: /Vertigo/ })).toHaveClass("right");
  expect(screen.getByRole("button", { name: /Psycho/ })).not.toHaveClass("wrong");
});

test("a still that won't load shows a card in its place, and never names the film", async () => {
  mockApi({ "GET /api/quizzes": { games: [{ ...stillGame, round: still() }] },
            "POST /api/quizzes/answer": still({ step: 2, worth: 2, turn: "2", image: "/api/quizzes/still/12/tok-2.jpg" }) });
  renderPage(<QuizGames apiBase="" groupId={1} canRun={false} />);
  const picture = await screen.findByRole("img", { name: "A still, close up" });
  expect(picture).toHaveAttribute("src", "/api/quizzes/still/12/tok-1.jpg");
  fireEvent.error(picture);
  expect(screen.getByRole("img", { name: "This still won't load" })).toHaveClass("quiz-still", "poster-ph");
  await userEvent.click(screen.getByRole("button", { name: "Zoom out (then worth 2)" }));       // the next one gets its own try
  expect(await screen.findByRole("img", { name: "A still, close up" })).toHaveAttribute("src", "/api/quizzes/still/12/tok-2.jpg");
});

test("after a still: all of it, the poster and the film's page; organizers can say not this one", async () => {
  const done = still({ done: true, answer: 0, picked: 0, image: "/api/quizzes/still/12/tok-3.jpg", last: { right: true, paid: 3 }, not_this: { out: false },
                       film: { title: "Vertigo", year: 1958, movie_id: 7, poster_url: "https://image.tmdb.org/t/p/w500/v.jpg" } });
  const calls = mockApi({
    "GET /api/quizzes": { games: [{ ...stillGame, round: still() }] },
    "POST /api/quizzes/answer": done,
    "POST /api/quizzes/not-this": body => ({ ...done, not_this: { out: body.out } }),
  });
  renderPage(<QuizGames apiBase="" groupId={1} canRun />);
  expect(await screen.findByRole("img", { name: "A still, close up" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Not this one" })).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: /Vertigo/ }));
  expect(await screen.findByRole("img", { name: "A still from Vertigo" })).toHaveAttribute("src", "/api/quizzes/still/12/tok-3.jpg");
  expect(screen.getByRole("link", { name: "Vertigo (1958)" })).toHaveAttribute("href", "/films/7");
  await userEvent.click(screen.getByRole("button", { name: "Not this one" }));
  expect(calls.at(-1).body).toEqual({ group_id: 1, round_id: 12, out: true });
  expect(await screen.findByText("This one won't come up again, for anyone.")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Let it back in" }));
  expect(calls.at(-1).body).toEqual({ group_id: 1, round_id: 12, out: false });
});

test("members don't see Not this one", async () => {
  mockApi({ "GET /api/quizzes": { games: [{ ...stillGame, round: still({ done: true, answer: 0, picked: 0, not_this: null, film: { title: "Vertigo", year: 1958 } }) }] } });
  renderPage(<QuizGames apiBase="" groupId={1} canRun={false} />);
  expect(await screen.findByText("Vertigo (1958)", { selector: "strong" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Not this one" })).toBeNull();
});

test("a new round instead of the one you're in, played the same way", async () => {
  const calls = mockApi({ "GET /api/quizzes": { games: [{ ...stillGame, round: still({ mode: "poster" }) }] }, "POST /api/quizzes/start": still({ id: 13, mode: "poster" }) });
  renderPage(<QuizGames apiBase="" groupId={1} canRun={false} />);
  await userEvent.click(await screen.findByRole("button", { name: "New one" }));
  expect(calls.at(-1)).toEqual({ method: "POST", path: "/api/quizzes/start", body: { group_id: 1, kind: "still", new: true, mode: "poster" } });
});
