import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import AttendancePrompt from "../src/components/AttendancePrompt";
import CalendarLinks from "../src/components/CalendarLinks";
import { ChallengeStats } from "../src/components/ChallengeScout";
import ClubBoard from "../src/components/ClubBoard";
import ClubDiscord from "../src/components/ClubDiscord";
import { RecordsTab } from "../src/components/GameRecords";
import GamePostsWaiting from "../src/components/GamePostsWaiting";
import { GamesRunPanel } from "../src/components/PlaySide";
import TasteEditor from "../src/components/TasteEditor";
import NotifySettings from "../src/components/NotifySettings";
import Stubs from "../src/components/Stubs";
import DiscoverPage, { Shelf } from "../src/pages/DiscoverPage";
import GroupDiscovery from "../src/pages/GroupDiscovery";
import Login from "../src/pages/Login";
import PersonPage from "../src/pages/PersonPage";
import { ActivityPanel } from "../src/shell/Activity";
import { AttendanceAsk, WatchAlertPrompt } from "../src/ui/AlertPrompts";
import BingoCard from "../src/ui/BingoCard";
import TriviaCard from "../src/ui/TriviaCard";
import { clubPage, mockApi, myPage, renderPage, reply } from "./support";

// When something doesn't load or doesn't save, it says so where you are, and
// gives you another go (ui/Loading CardState, ui/ActionError).

const group = { id: 1, slug: "club", name: "Club" };
const down = reply(404, {});

test.each([
  ["the bingo card", "/api/bingo", <BingoCard apiBase="" groupId={1} role="member" />],
  ["trivia", "/api/trivia/today", <TriviaCard apiBase="" groupId={1} role="member" />],
  ["your challenge stats", "/api/challenges/scout", <ChallengeStats apiBase="" groupId={1} />],
  ["the Discord connection", "/api/groups/club/discord", <ClubDiscord apiBase="" group={group} club={{}} />],
  ["your calendar links", "/api/me/calendar", <CalendarLinks apiBase="" />],
  ["your notification settings", "/api/me/notifications", <NotifySettings apiBase="" />],
  ["the leaderboard", "/api/groups/1/leaderboard", <ClubBoard apiBase="" group={group} />],
  ["the records", "/api/groups/1/leaderboard", <RecordsTab apiBase="" group={{ ...group, quizzes: { who_said: true } }} />],
  ["your taste", "/api/me/taste", <TasteEditor apiBase="" />],
  ["the posts waiting for your OK", "/api/groups/club/game-posts", <GamePostsWaiting apiBase="" slug="club" />],
  ["what's waiting for your OK", "/api/groups/club/game-posts", <GamesRunPanel apiBase="" slug="club" />],
  ["your alerts", "/api/notifications", <ActivityPanel user={{ id: 1 }} apiBase="" groupId={null} activity={{ tab: "mine", seeMine() {}, seeClub() {}, close() {} }} />],
])("%s: says it couldn't load, and Try again asks again", async (what, path, card) => {
  const calls = mockApi({ [`GET ${path}`]: down });
  renderPage(card);
  expect(await screen.findByRole("alert")).toHaveTextContent(`Couldn't load ${what}.`);
  const asked = () => calls.filter(c => c.path.startsWith(path)).length;
  const before = asked();
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));
  await waitFor(() => expect(asked()).toBeGreaterThan(before));
});

test("your stubs: marking one keeps the list where it is; one that didn't save says which", async () => {
  const row = (id, title, status) => ({ showtime_id: id, title, status, start_time: "2026-12-01T19:00:00Z", theatre: "AFI" });
  let ok = true, items = [row(1, "VERTIGO", "going"), row(2, "ALIEN", "going")];
  mockApi({ "GET /api/stubs/unplaced": { ids: [], films: [] },
            "GET /api/users/1/history": () => ({ own: true, items, counts: { year: 2026, films: items.filter(i => i.status !== "missed").length, month: 0, home: 0, top: null } }),
            "POST /api/attendance": b => { if (!ok) return reply(500, {}); items = items.map(i => (i.showtime_id === b.showtime_id ? { ...i, status: b.status } : i)); return {}; } });
  let key = 0;
  const lists = () => <Stubs userId={1} apiBase="" own onOpen={() => {}} refreshKey={key} onChange={() => { key += 1; view.rerender(page()); }} />;
  const page = () => <MemoryRouter useTransitions={false}>{lists()}</MemoryRouter>;
  const view = render(page());
  const vertigo = (await screen.findByRole("button", { name: "VERTIGO" })).closest("li");
  const seenLoading = [];
  const watch = new MutationObserver(() => seenLoading.push(/Loading…/.test(document.body.textContent)));
  watch.observe(document.body, { childList: true, subtree: true });
  await userEvent.click(within(vertigo).getByRole("button", { name: "Didn't go" }));
  expect(await screen.findByText("film in 2026")).toBeInTheDocument();
  await waitFor(() => expect(within(screen.getByRole("button", { name: "VERTIGO" }).closest("li")).getByRole("button", { name: "Didn't go" })).toHaveClass("selected"));
  watch.disconnect();
  expect(vertigo).toBeInTheDocument();                       // the same row, not a new list
  expect(seenLoading).not.toContain(true);
  ok = false;
  await userEvent.click(within(screen.getByRole("button", { name: "ALIEN" }).closest("li")).getByRole("button", { name: "Went" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't save that for ALIEN. Try again.");
});

test("your settings: each part that didn't load says so", async () => {
  mockApi({});
  for (const [page, ...parts] of [["taste", "your taste"], ["alerts", "your notification settings"], ["letterboxd", "Letterboxd"], ["account", "your calendar links"], ["privacy", "your sharing choices", "your taste settings"]]) {
    const { unmount } = myPage(page, { id: 1, name: "Ana", is_guest: false }, { shell: {} });
    for (const what of parts) expect(await screen.findByText(`Couldn't load ${what}.`)).toBeInTheDocument();
    unmount();
  }
  for (const [page, what] of [["theatres", "the theatres"], ["posts", "what the bot posts"], ["answers", "who sees answers"], ["server", "the Discord connection"]]) {
    const { unmount } = clubPage(page, group);
    expect(await screen.findByText(`Couldn't load ${what}.`)).toBeInTheDocument();
    unmount();
  }
});

test("a search that failed says so, not nothing", async () => {
  mockApi({ "GET /api/me/taste": { options: { genres: [], ways: [], theatres: [] }, genres: [], avoid: [], ways: [], theatres: [], movies: [], people: [],
                                   hidden: [], public: false, set: false, summary: {} } });
  renderPage(<TasteEditor apiBase="" />);
  await userEvent.type(await screen.findByRole("searchbox", { name: "Add a favorite film" }), "ver");
  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't search just now.");
});

const person = answer => {
  mockApi({ "GET /api/users/2/profile": answer });
  return renderPage(<Routes><Route path="/people/:id" element={<PersonPage user={{ id: 1 }} apiBase="" groupId={1} />} /></Routes>, { route: "/people/2" });
};
test("someone's page: only a missing member is said to have left", async () => {
  const { unmount } = person(reply(400, {}));
  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load this member.");
  expect(screen.queryByText(/They may have left/)).toBeNull();
  unmount();
  person(reply(404, {}));
  expect(await screen.findByText(/They may have left/)).toBeInTheDocument();
});

test("did you make it: an answer that didn't save says so, and the question stays", async () => {
  mockApi({ "GET /api/attendance/pending": [{ showtime_id: 4, title: "VERTIGO", start_time: "2026-12-01T19:00:00Z", theatre: "AFI" }] });
  renderPage(<AttendancePrompt apiBase="" onAnswer={async () => { throw new Error("no"); }} onOpenShowtime={() => {}} />);
  await userEvent.click(await screen.findByRole("button", { name: "Went" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't save that. Try again.");
  expect(screen.getByText("VERTIGO")).toBeInTheDocument();
});

test("the alerts questions wait for a yes to be saved before they go", async () => {
  mockApi({ "GET /api/me/notifications": { available: { discord: true, email: true } }, "PUT /api/me/notifications": reply(500, {}) });
  const onDone = vi.fn();
  const { unmount } = renderPage(<WatchAlertPrompt apiBase="" movieId={5} onDone={onDone} />);
  await userEvent.click(await screen.findByRole("switch", { name: "Email" }));
  await userEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't save that. Try again.");
  expect(onDone).not.toHaveBeenCalled();
  unmount();
  renderPage(<AttendanceAsk apiBase="" />);
  await userEvent.click(screen.getByRole("button", { name: "Yes, DM me" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't turn that on. Try again.");
  await userEvent.click(screen.getByRole("button", { name: "No thanks" }));
  expect(screen.queryByRole("button", { name: "Yes, DM me" })).toBeNull();
});

test("Surprise me: couldn't ask isn't the same as nothing left", async () => {
  let answer = reply(400, {});
  mockApi({ "GET /api/discover": { shelves: [], double_features: [], spotlights: [], moods: [] }, "GET /api/theatres": [],
            "GET /api/discover/surprise": () => answer });
  renderPage(<DiscoverPage user={null} apiBase="" groupId={null} />, { shell: {} });
  await userEvent.click(await screen.findByRole("button", { name: /Pick a film/ }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't pick one. Try again.");
  expect(screen.queryByText(/Nothing left to suggest/)).toBeNull();
  answer = reply(404, { error: "nothing_playing" });
  await userEvent.click(screen.getByRole("button", { name: /Pick a film/ }));
  expect(await screen.findByText(/Nothing left to suggest/)).toBeInTheDocument();
});

test("Not for me that didn't save: the film comes back", async () => {
  const film = { movie: { id: 5, title: "VERTIGO", poster_url: "/v.jpg" }, next: { start_time: "2026-12-30T19:00:00Z", theatre: "AFI" }, count: 1, reasons: [], theatres: ["AFI"], formats: [] };
  renderPage(<Shelf s={{ key: "for-you", title: "For you", blurb: "", total: 2, items: [film, { ...film, movie: { id: 6, title: "ALIEN", poster_url: "/a.jpg" } }] }}
                    onHide={async () => { throw new Error("no"); }} />);
  await userEvent.click(screen.getByRole("button", { name: "Not for me: VERTIGO" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't save that. Try again.");
  expect(screen.getByRole("button", { name: "Not for me: VERTIGO" })).toBeInTheDocument();
});

test("clubs: a list that didn't load isn't “No clubs found”, and asking to join that failed says why", async () => {
  let up = false;
  mockApi({ "GET /api/theatres": [], "GET /api/groups": [], "GET /api/me/invites": [],
            "GET /api/groups/discover": () => (up ? { groups: [{ id: 3, slug: "noir", name: "Noir Night", member_count: 4 }], page: 1, pages: 1 } : reply(404, {})),
            "POST /api/groups/noir/join": reply(400, { error: "That club isn't taking requests." }) });
  renderPage(<GroupDiscovery user={{ id: 1 }} apiBase="" setGroupId={() => {}} />, { shell: { cities: [] } });
  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load the clubs.");
  expect(screen.queryByText(/No clubs found/)).toBeNull();
  up = true;
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));
  await userEvent.click(await screen.findByRole("button", { name: "Ask to join" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("That club isn't taking requests.");
});

test("signing in: the boxes have names, and what went wrong is read out", async () => {
  mockApi({ "GET /api/auth/providers": {}, "POST /api/auth/signup": reply(400, { error: "That email has an account." }) });
  renderPage(<Login apiBase="" />);
  await userEvent.click(screen.getByRole("button", { name: "Sign up" }));
  await userEvent.type(screen.getByLabelText("Your Email"), "ana@example.com");
  await userEvent.type(screen.getByLabelText("Your Name"), "Ana");
  await userEvent.click(screen.getByRole("button", { name: "Email me a link" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("That email has an account.");
});
