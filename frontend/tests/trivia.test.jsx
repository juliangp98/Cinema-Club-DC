import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import TriviaCard from "../src/ui/TriviaCard";
import { mockApi, renderPage, reply } from "./support";

// Club trivia (R10d): off until an admin turns it on; one try per question.

const URL = "GET /api/trivia/today?group_id=1";
const QUESTION = { id: 7, prompt: "Who directed VERTIGO?", options: ["Hitchcock", "Lang", "Wilder", "Ford"],
                   kernels: 2, anytime: false };

test("off: organizers and admins get the switch, others a note only where asked", async () => {
  mockApi({ [URL]: { enabled: false } });
  for (const role of ["admin", "organizer"]) {
    const { unmount } = renderPage(<TriviaCard apiBase="" groupId={1} role={role} />);
    expect(await screen.findByRole("link", { name: "Turn it on in Club settings" }))
      .toHaveAttribute("href", "/club?tab=settings&page=games");
    unmount();
  }
  const { container, unmount: u2 } = renderPage(<TriviaCard apiBase="" groupId={1} role="member" />);
  await new Promise(r => setTimeout(r, 0));
  expect(container).toBeEmptyDOMElement();
  u2();
  renderPage(<TriviaCard apiBase="" groupId={1} role="member" offNote />);
  expect(await screen.findByText(/isn't on in this club yet/)).toHaveClass("ui-note");
});

test("answering the question of the day", async () => {
  const calls = mockApi({
    [URL]: { enabled: true, daily: true, anytime: false, question: QUESTION },
    "POST /api/trivia/answer": body => ({ ...QUESTION, mine: { choice: body.choice, correct: true }, answer: 0,
                                          earned: 2, stats: { correct: 3, answered: 4 } }),
  });
  renderPage(<TriviaCard apiBase="" groupId={1} role="member" />);
  expect(await screen.findByRole("region", { name: /Question of the day/ })).toHaveClass("ui-panel");
  expect(screen.getByText("One try, +2 🍿 if you're right")).toHaveClass("ui-hint");
  await userEvent.click(screen.getByRole("button", { name: /Hitchcock/ }));
  expect(calls.at(-1)).toEqual({ method: "POST", path: "/api/trivia/answer", body: { group_id: 1, question_id: 7, choice: 0 } });
  expect(await screen.findByRole("status")).toHaveTextContent("Right! +2 🍿3 of 4 got it so far.");
  expect(screen.getAllByRole("button", { name: /Hitchcock|Lang|Wilder|Ford/ }).every(b => b.disabled)).toBe(true);
});

test("the server's reason when an answer is refused; read-only members can't answer", async () => {
  mockApi({ [URL]: { enabled: true, daily: true, anytime: false, question: QUESTION },
            "POST /api/trivia/answer": reply(400, { error: "You already answered this one." }) });
  const { unmount } = renderPage(<TriviaCard apiBase="" groupId={1} role="member" />);
  await userEvent.click(await screen.findByRole("button", { name: /Lang/ }));
  expect(await screen.findByText("You already answered this one.")).toBeInTheDocument();
  unmount();
  renderPage(<TriviaCard apiBase="" groupId={1} role="viewer" />);
  expect(await screen.findByText("Read-only members can't answer.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Hitchcock/ })).toBeDisabled();
});

test("how hard a question is, and what a hard one pays (R15)", async () => {
  mockApi({ [URL]: { enabled: true, daily: true, anytime: false,
                     question: { ...QUESTION, difficulty: "hard", kernels: 3 } } });
  renderPage(<TriviaCard apiBase="" groupId={1} role="member" />);
  const card = await screen.findByRole("region", { name: /Question of the day/ });
  expect(card.querySelector(".ui-panel-aside .ui-badge")).toHaveTextContent("hard");
  expect(screen.getByText("One try, +3 🍿 if you're right")).toBeInTheDocument();
});

// ── Every shape a question comes in (ui/Question.jsx) ──

const POSTERS = ["a", "b", "c", "d"].map(n => `https://pictures.test/${n}.jpg`);
const names = () => screen.getAllByRole("button", { name: /Hitchcock|Lang|Wilder|Ford/ }).map(b => b.textContent);

async function asked(q, answered) {
  const calls = mockApi({ [URL]: { enabled: true, daily: true, anytime: false, question: { ...QUESTION, shape: "pick", ...q } },
                          "POST /api/trivia/answer": body => ({ ...QUESTION, shape: "pick", ...q, ...answered, earned: 0, mine: { choice: body.choice, correct: false },
                                                                stats: { correct: 1, answered: 2 } }) });
  const { container } = renderPage(<TriviaCard apiBase="" groupId={1} role="member" />);
  await screen.findByRole("region", { name: /Question of the day/ });
  return { container, sent: () => calls.filter(c => c.method === "POST").map(c => c.body.choice) };
}

test("four posters: names under them, never in what they're said to be; yours and the right one are marked", async () => {
  const { container, sent } = await asked({ what: "Pick the poster", beside: POSTERS },
                                          { answer: 2, right: "Wilder", missed: "It was Wilder.", more: "Wilder runs 2h.", movie: { id: 9, title: "Wilder", poster_url: POSTERS[2] } });
  expect(screen.getByText("Pick the poster")).toHaveClass("ui-badge");
  const pictures = [...container.querySelectorAll(".trivia-question img")];
  expect(pictures.map(p => p.getAttribute("src"))).toEqual(POSTERS);
  expect(pictures.every(p => p.alt === "")).toBe(true);
  await userEvent.click(screen.getByRole("button", { name: "Lang" }));
  expect(sent()).toEqual([1]);
  expect(await screen.findByRole("status")).toHaveTextContent("It was Wilder.Wilder runs 2h.1 of 2 got it so far.About Wilder");
  expect(screen.getByRole("button", { name: /Lang/ })).toHaveClass("wrong");
  expect(within(screen.getByRole("button", { name: /Lang/ })).getByRole("img", { name: "Your pick" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Wilder/ })).toHaveClass("right");
  expect(container.querySelectorAll(".trivia-reveal img")).toHaveLength(0);                      // it's up there already
});

test("keys 1 to 4 choose, but not while typing or for someone who can't answer", async () => {
  const { sent } = await asked({}, { answer: 0, right: "Hitchcock" });
  const box = document.body.appendChild(document.createElement("input"));
  fireEvent.keyDown(box, { key: "2" });
  fireEvent.keyDown(document.body, { key: "2", metaKey: true });
  fireEvent.keyDown(document.body, { key: "5" });
  expect(sent()).toEqual([]);
  fireEvent.keyDown(document.body, { key: "3" });
  await screen.findByRole("status");
  fireEvent.keyDown(document.body, { key: "1" });
  expect(sent()).toEqual([2]);
  box.remove();
});

test("to put in order: tap, tap again to take back, undo, and submit once all four are placed", async () => {
  const { sent } = await asked({ shape: "order", prompt: "Oldest first.", beside: POSTERS },
                               { answer: 1, order: [0, 1, 3, 2], yours: [1, 0, 3, 2], notes: ["1954", "1960", "1970", "1965"], missed: "Not quite." });
  const tap = name => userEvent.click(screen.getByRole("button", { name: new RegExp(name) }));
  const submit = screen.getByRole("button", { name: "Submit" });
  expect(screen.getByRole("status")).toHaveTextContent("Tap them in order, first to last.");
  for (const n of ["Ford", "Lang"]) await tap(n);
  expect(screen.getByRole("status")).toHaveTextContent("Two placed, two to go.");
  expect(names()).toEqual(["Hitchcock", "2Lang", "Wilder", "1Ford"]);
  await tap("Ford");
  expect(names()).toEqual(["Hitchcock", "1Lang", "Wilder", "Ford"]);
  for (const n of ["Hitchcock", "Wilder"]) await tap(n);
  await userEvent.click(screen.getByRole("button", { name: "Undo" }));
  expect(submit).toBeDisabled();
  fireEvent.keyDown(document.body, { key: "4" });
  await tap("Wilder");
  expect(sent()).toEqual([]);
  await userEvent.click(submit);
  expect(sent()).toEqual([[1, 0, 3, 2]]);
  expect(await screen.findByText("Not quite.")).toBeInTheDocument();
  expect(names()).toEqual(["1Hitchcock1954, you had it 2nd", "2Lang1960, you had it 1st", "3Ford1965", "4Wilder1970"]);
  expect(screen.getAllByRole("button", { name: /Hitchcock|Lang/ }).every(b => b.classList.contains("wrong"))).toBe(true);
  expect(screen.getAllByRole("button", { name: /Ford|Wilder/ }).every(b => b.classList.contains("right"))).toBe(true);
});

test("arrow keys go from choice to choice", async () => {
  await asked({});
  const [first, second] = screen.getAllByRole("button", { name: /Hitchcock|Lang/ });
  first.focus();
  fireEvent.keyDown(first, { key: "ArrowRight" });
  expect(second).toHaveFocus();
  fireEvent.keyDown(second, { key: "ArrowUp" });
  fireEvent.keyDown(first, { key: "ArrowLeft" });
  expect(first).toHaveFocus();
});

test("a picture above: what it is, not who; and what's said when there's none, or it won't load", async () => {
  const above = [{ url: POSTERS[0], alt: "Photo of an actor", asked: true }];
  const { container } = await asked({ kind: "face", above }, { above, after: [], answer: 1, missed: "It was Lang.", movie: { id: 2, title: "M", poster_url: POSTERS[1] } });
  fireEvent.error(screen.getByRole("img", { name: "Photo of an actor" }));
  expect(screen.getByText(/The picture won't load/)).toBeInTheDocument();
  expect(container.querySelector(".poster-ph")).toBeNull();                                      // never an empty frame
});

test("no picture to show: the hint in its place; three choices; the photo once it's answered", async () => {
  const { container } = await asked({ kind: "face", instead: "They’re in Heat (1995)", options: ["Lang", "Wilder", "Ford"] },
                                    { answer: 1, missed: "It was Wilder.", after: [{ url: POSTERS[3], alt: "Wilder" }], notes: [null, "The lie. It runs 2h.", null] });
  expect(screen.getByText("They’re in Heat (1995).")).toBeInTheDocument();
  expect(container.querySelector(".trivia-options.three")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /Ford/ }));
  expect(await screen.findByRole("img", { name: "Wilder" })).toHaveAttribute("src", POSTERS[3]);
  expect(screen.getByRole("button", { name: /Wilder/ })).toHaveTextContent("The lie. It runs 2h.");
});

test("a clue on a line of its own is shown large, and yesterday's answer in words", async () => {
  mockApi({ [URL]: { enabled: true, daily: true, anytime: false, question: { ...QUESTION, kind: "emoji", prompt: "Which film is this?\n🔪🚿" },
                     yesterday: { ...QUESTION, prompt: "Oldest first.", shape: "order", right: "Ford, Lang, Hitchcock, Wilder", stats: { correct: 0, answered: 3 } } } });
  renderPage(<TriviaCard apiBase="" groupId={1} role="member" />);
  expect(await screen.findByText("🔪🚿")).toHaveClass("quiz-emojis");
  expect(screen.getByText("Which film is this?")).toHaveClass("trivia-q");
  expect(screen.getByText(/Yesterday: Oldest first/)).toHaveTextContent("Ford, Lang, Hitchcock, Wilder (0 of 3 got it)");
});

test("another question instead of the one you've got, and more without answering the day's first", async () => {
  const any = { ...QUESTION, id: 9, prompt: "Which came first?", anytime: true, kernels: 1, kernels_left_today: 5 };
  const answers = [any, { ...any, id: 10, prompt: "Who's in HEAT?" }];
  const calls = mockApi({ [URL]: { enabled: true, daily: true, anytime: true, question: QUESTION }, "POST /api/trivia/another": () => answers.shift() });
  renderPage(<TriviaCard apiBase="" groupId={1} role="member" />);
  await userEvent.click(await screen.findByRole("button", { name: "More trivia" }));
  expect(calls.at(-1).body).toEqual({ group_id: 1, new: true });
  expect(await screen.findByText("Which came first?")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Hard" }));
  await userEvent.click(screen.getByRole("button", { name: "New question" }));
  expect(calls.at(-1).body).toEqual({ group_id: 1, new: true, difficulty: "hard" });
  expect(await screen.findByText("Who's in HEAT?")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Today's question" }));
  expect(screen.getByText("Who directed VERTIGO?")).toBeInTheDocument();
});
