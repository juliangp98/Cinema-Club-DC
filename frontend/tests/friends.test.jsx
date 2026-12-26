import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import WayIn from "../src/components/WayIn";
import FriendsPlay from "../src/pages/FriendsPlay";
import FromDiscord from "../src/pages/FromDiscord";
import ChallengePage from "../src/pages/ChallengePage";
import PollDetailPage from "../src/pages/PollDetailPage";
import PollEditorPage from "../src/pages/PollEditorPage";
import SendLink from "../src/ui/SendLink";
import { answerAsk, mockApi, renderPage, reply } from "./support";

// Taking part without an account or a club: coming in by a link (components/WayIn.jsx), starting something with friends
// (pages/FriendsPlay.jsx), and the link that's sent (ui/SendLink.jsx).

const Where = () => { const { pathname, search } = useLocation(); return <output aria-label="page">{pathname + search}</output>; };
const page = () => screen.getByRole("status", { name: "page" }).textContent;
const WAY = { signed_in: false, guest: false, name: null, it: null, servers: [], asked: [] };
const POLL = { kind: "poll", title: "Best of 2026", lobby: true, club: null, by: "Zeb", stake: 0 };
const PROVIDERS = { "GET /api/auth/providers": { discord: true } };
const shellFor = (user, more = {}) => ({ user, apiBase: "", setUser: vi.fn(), refreshGroups: vi.fn(async () => true), groupId: null, ...more });

describe("a link you were sent", () => {
  const open = (way, shell, kind = "poll", more = {}) => {
    const calls = mockApi({ ...PROVIDERS, "GET /api/way-in": { ...WAY, ...way }, ...more });
    const onIn = vi.fn();
    renderPage(<><WayIn kind={kind} apiBase="" id="7" onIn={onIn} /><Where /></>, { route: `/${kind}s/7?k=abc`, shell });
    return { calls, onIn };
  };

  test("a name, and you're in", async () => {
    const shell = shellFor(null), ada = { id: 5, name: "Ada", is_guest: true };
    const { calls, onIn } = open({ it: POLL }, shell, "poll", { "POST /api/way-in": { user: ada } });
    expect(await screen.findByRole("heading", { name: "Best of 2026" })).toBeInTheDocument();
    expect(screen.getByText("Started by Zeb")).toBeInTheDocument();
    expect(calls.find(c => c.path.startsWith("/api/way-in")).path).toContain("kind=poll&id=7&k=abc");
    expect(screen.getByRole("button", { name: "Vote" })).toBeDisabled();
    await userEvent.type(screen.getByRole("textbox", { name: "Your name" }), "Ada{Enter}");
    await waitFor(() => expect(onIn).toHaveBeenCalled());
    expect(calls.at(-1).body ?? calls.filter(c => c.method === "POST").at(-1).body).toEqual({ kind: "poll", id: 7, k: "abc", name: "Ada" });
    expect(shell.setUser).toHaveBeenCalledWith(ada);
  });

  test("a name that's taken says so, and nothing's lost", async () => {
    const { onIn } = open({ it: POLL }, shellFor(null), "poll", { "POST /api/way-in": reply(409, { error: "Somebody here goes by that already.", code: "name" }) });
    await userEvent.type(await screen.findByRole("textbox", { name: "Your name" }), "Zeb{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("Somebody here goes by that already.");
    expect(screen.getByRole("textbox", { name: "Your name" })).toHaveValue("Zeb");
    expect(onIn).not.toHaveBeenCalled();
  });

  test("a guest who's said a name goes on as them, or as somebody else", async () => {
    const { calls } = open({ it: POLL, signed_in: true, guest: true, name: "Ada" }, shellFor({ id: 5, is_guest: true }), "poll", { "POST /api/way-in": { user: { id: 5 } } });
    expect(await screen.findByText("Go on as Ada")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Use another name" }));
    expect(screen.getByRole("textbox", { name: "Your name" })).toHaveValue("Ada");
    await userEvent.type(screen.getByRole("textbox", { name: "Your name" }), " L{Enter}");
    await waitFor(() => expect(calls.filter(c => c.method === "POST").at(-1).body.name).toBe("Ada L"));
  });

  test("a club's: signing in is offered too, and Discord comes back here", async () => {
    open({ it: { ...POLL, lobby: false, club: "The Reel Ones", by: null } }, shellFor(null));
    expect(await screen.findByText("The Reel Ones")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Sign in with Discord" })).toHaveAttribute("href", "/api/auth/discord/start?next=%2Fpolls%2F7%3Fk%3Dabc");
    expect(screen.getByRole("link", { name: "Sign in with an email" })).toHaveAttribute("href", "/signin?next=%2Fpolls%2F7%3Fk%3Dabc");
    expect(screen.getByText(/button under the post there/)).toBeInTheDocument();
  });

  test("one with kernels on it: a guest is told they can watch", async () => {
    open({ it: { kind: "challenge", title: "Higher or lower", lobby: false, club: "The Reel Ones", by: null, stake: 3 } }, shellFor(null), "challenge");
    expect(await screen.findByText(/seats are for the club's members: you can watch/)).toBeInTheDocument();
  });
});

describe("without a link", () => {
  const open = (way, shell, more = {}) => {
    const calls = mockApi({ ...PROVIDERS, "GET /api/way-in": { ...WAY, ...way }, ...more });
    const onIn = vi.fn();
    renderPage(<WayIn kind="challenge" apiBase="" id="7" onIn={onIn} />, { route: "/challenges/7", shell });
    return { calls, onIn };
  };

  test("nothing's said about it, and there's no name to give", async () => {
    open({}, shellFor(null));
    expect(await screen.findByText(/This challenge is for a club's members/)).toBeInTheDocument();
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(screen.getByRole("link", { name: /Games and puzzles for anybody/ })).toHaveAttribute("href", "/play");
  });

  test("in the club's Discord server: one press", async () => {
    const shell = shellFor({ id: 9, name: "Gale" });
    const { calls, onIn } = open({ signed_in: true, name: "Gale", servers: [{ id: 1, name: "The Reel Ones" }] }, shell, { "POST /api/me/come-in": { clubs: [{ id: 1, name: "The Reel Ones" }] } });
    const panel = (await screen.findByText("You're in The Reel Ones")).closest("section");
    await userEvent.click(within(panel).getByRole("button", { name: "Come in" }));
    await waitFor(() => expect(onIn).toHaveBeenCalled());
    expect(shell.refreshGroups).toHaveBeenCalled();
    expect(calls.some(c => c.path === "/api/me/come-in")).toBe(true);
  });

  test("asked to join, or no Discord connected: what's next", async () => {
    open({ signed_in: true, name: "Pat", asked: ["The Reel Ones"] }, shellFor({ id: 9, name: "Pat" }));
    expect(await screen.findByText(/You've asked to join The Reel Ones/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Connect Discord" })).toHaveAttribute("href", "/me?tab=settings&page=account");
  });

  test("a member of a club: it isn't here", async () => {
    open({ signed_in: true, name: "Ana" }, shellFor({ id: 2, name: "Ana" }, { groupId: 1 }));
    expect(await screen.findByText(/That challenge isn't here/)).toBeInTheDocument();
  });

  test("not answering: another go", async () => {
    mockApi({ ...PROVIDERS, "GET /api/way-in": reply(429, { error: "Too many" }) });
    renderPage(<WayIn kind="poll" apiBase="" id="7" onIn={() => {}} />, { route: "/polls/7", shell: shellFor(null) });
    expect(await screen.findByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});

test("a challenge you can't open is the way in, never “couldn't load”", async () => {
  mockApi({ ...PROVIDERS, "GET /api/challenges/7": reply(401, { error: "Not authenticated" }), "GET /api/way-in": WAY });
  renderPage(<Routes><Route path="/challenges/:challengeId" element={<ChallengePage apiBase="" />} /></Routes>, { route: "/challenges/7", shell: shellFor(null) });
  expect(await screen.findByText(/This challenge is for a club's members/)).toBeInTheDocument();
  expect(screen.queryByText(/Couldn't load/)).toBeNull();
});

// ─── With friends ─────────────────────────────────────────────────────────────

const FRIENDS = { on: true, name: null, guest: false, signed_in: false, starter: 10, lobbies: [] };
const LOBBY = { id: 40, mine: true, by: "Zeb", available: 10, challenges: [], tournaments: [],
  people: [{ id: 5, name: "Zeb", you: true, owner: true, kernels: 12 }, { id: 6, name: "Ada", you: false, owner: false, kernels: 10 }, { id: 7, name: "Bo", you: false, owner: false, kernels: 10 }],
  polls: [{ id: 3, title: "Best of 2026", status: "open", poll_type: "standard", scoring_mode: "none", rules: {}, category_count: 1, you_picked: 0, voters: 2, results: null }] };

describe("with friends", () => {
  const open = (routes, { shell = shellFor(null), route = "/play/friends", user = null } = {}) => {
    const calls = mockApi(routes);
    renderPage(<><Routes><Route path="/play/friends" element={<FriendsPlay user={user} apiBase="" />} /><Route path="*" element={<p>elsewhere</p>} /></Routes><Where /></>, { route, shell });
    return calls;
  };

  test("a poll asks for a name and nothing else, then opens the form", async () => {
    const shell = shellFor(null);
    const calls = open({ "GET /api/friends": FRIENDS, "POST /api/friends": { user: { id: 5, name: "Zeb", is_guest: true }, group_id: 40 } }, { shell });
    await userEvent.click(await screen.findByRole("button", { name: /Make a poll/ }));
    const sheet = within(await screen.findByRole("dialog", { name: "Your name" }));
    expect(sheet.getByText(/You start with 10 🍿/)).toBeInTheDocument();
    await userEvent.type(sheet.getByRole("textbox", { name: "Your name" }), "Zeb{Enter}");
    await waitFor(() => expect(page()).toBe("/polls/new?with=friends"));
    expect(calls.at(-1)).toEqual({ method: "POST", path: "/api/friends", body: { name: "Zeb" } });
    expect(shell.setUser).toHaveBeenCalledWith({ id: 5, name: "Zeb", is_guest: true });
  });

  test("a button elsewhere can say which", async () => {
    open({ "GET /api/friends": FRIENDS }, { route: "/play/friends?start=challenge" });
    expect(await screen.findByRole("dialog", { name: "Your name" })).toBeInTheDocument();
    expect(page()).toBe("/play/friends");
  });

  test("what you've started, who's come, and how to keep it", async () => {
    const calls = open({ "GET /api/friends": { ...FRIENDS, name: "Zeb", guest: true, signed_in: true, lobbies: [LOBBY] }, "DELETE /api/friends/40/people/6": { ok: true } });
    expect(await screen.findByText("Best of 2026")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Add an email or Discord" })).toHaveAttribute("href", "/signin?next=%2Fplay%2Ffriends");
    const rows = within(screen.getByText("Standings").closest("section")).getAllByRole("listitem");
    expect(rows.map(r => r.textContent)).toEqual([expect.stringContaining("Zeb (you)"), expect.stringContaining("Ada"), expect.stringContaining("Bo")]);
    expect(rows.map(r => r.querySelector(".ui-place").textContent)).toEqual(["1", "2", "2"]);        // a tie shares its place
    expect(within(rows[0]).queryByRole("button")).toBeNull();
    await userEvent.click(within(rows[1]).getByRole("button", { name: "Take out" }));
    await answerAsk("Take Ada out?", "Take them out");
    await waitFor(() => expect(calls.some(c => c.method === "DELETE")).toBe(true));
  });

  test("the challenge form is the club's, with no club in it", async () => {
    const settings = { enabled: true, games: [{ kind: "higher_lower", label: "Higher or lower" }], max_stake: 10, backing: true, max_players: 8, max_seats: 6, questions: [1, 10], max_rounds: 5,
      deadlines: { tonight: "Tonight" }, available: 10, on_the_line: 0, challenges: [] };
    const user = { id: 5, name: "Zeb", is_guest: true };
    const calls = open({ "GET /api/friends": { ...FRIENDS, name: "Zeb", guest: true, signed_in: true, lobbies: [LOBBY] }, "GET /api/challenges": settings, "POST /api/challenges": { id: 9 } },
      { user, shell: shellFor(user, { group: { id: 1, slug: "reel", discord: true }, groupId: 1 }) });
    await userEvent.click(await screen.findByRole("button", { name: /Challenge a friend/ }));
    const form = within(await screen.findByRole("dialog", { name: "New challenge" }));
    expect(form.getByText(/anyone with the link can take one/)).toBeInTheDocument();
    expect(form.queryByText("Who sees it")).toBeNull();
    expect(form.queryByText("Discord")).toBeNull();
    await userEvent.click(form.getByRole("button", { name: /Ada/ }));
    await userEvent.click(form.getByRole("button", { name: "Start it" }));
    await waitFor(() => expect(page()).toBe("/challenges/9"));
    expect(calls.filter(c => c.method === "POST").at(-1).body).toMatchObject({ group_id: 40, opponents: [6], seats: 1, visibility: "club" });
    expect(calls.some(c => c.path.startsWith("/api/groups/"))).toBe(false);                             // the club's members aren't asked for
  });

  test("closed", async () => {
    open({ "GET /api/friends": { ...FRIENDS, on: false } });
    expect(await screen.findByText(/This is closed right now/)).toBeInTheDocument();
  });
});

test("the poll form with friends: no AI, no Discord, and it goes in your own", async () => {
  const user = { id: 5, name: "Zeb", is_guest: true };
  const calls = mockApi({ "GET /api/friends": { ...FRIENDS, name: "Zeb", lobbies: [LOBBY] }, "POST /api/groups/40/polls": { id: 12 }, "GET /api/groups/40/polls/suggest": { results: [] } });
  renderPage(<><Routes><Route path="/polls/new" element={<PollEditorPage apiBase="" activeGroupId={1} />} /><Route path="*" element={null} /></Routes><Where /></>,
    { route: "/polls/new?with=friends", shell: shellFor(user, { role: "viewer", group: { id: 1, discord: true }, groupId: 1 }) });
  await userEvent.type(await screen.findByLabelText("Title"), "Snacks");
  expect(screen.queryByLabelText("Describe the poll you want")).toBeNull();
  expect(screen.queryByText("Announce in Discord")).toBeNull();
  await userEvent.type(screen.getByLabelText("Category 1 title"), "Best one");
  await userEvent.type(screen.getByLabelText("Category 1 option 1"), "Popcorn");
  await userEvent.type(screen.getByLabelText("Category 1 option 2"), "Raisinets");
  await userEvent.click(screen.getByRole("button", { name: "Create poll" }));
  await waitFor(() => expect(page()).toBe("/polls/12"));
  expect(calls.filter(c => c.method === "POST").at(-1).path).toBe("/api/groups/40/polls");
});

// ─── The link ─────────────────────────────────────────────────────────────────

test("the link to send: up front with friends, folded away in a club, and none where there's none", () => {
  const it_ = { link: "https://cinemaclubdc.com/polls/3?k=abc", lobby: true, stake: 0 };
  const { unmount } = renderPage(<SendLink it={it_} kind="poll" title="Best" />);
  expect(screen.getByText("Send it to your friends")).toBeInTheDocument();
  expect(screen.getByRole("textbox", { name: "The link" })).toHaveValue("cinemaclubdc.com/polls/3?k=abc");
  unmount();
  const club = renderPage(<SendLink it={{ ...it_, lobby: false }} kind="poll" title="Best" />);
  expect(screen.getByText("Send it to somebody outside the club").closest("details").open).toBe(false);
  expect(screen.getByText(/nothing else of the club's/)).toBeInTheDocument();
  club.unmount();
  const staked = renderPage(<SendLink it={{ ...it_, lobby: false, stake: 3 }} kind="challenge" title="Best" />);
  expect(screen.getByText(/seats cost kernels, so those are for members/)).toBeInTheDocument();
  staked.unmount();
  renderPage(<SendLink it={{ link: null }} kind="poll" title="Best" />);
  expect(screen.queryByRole("textbox")).toBeNull();
});

test("whoever runs a poll sees who came by the link, and can take one out", async () => {
  const poll = { id: 3, title: "Best", status: "open", poll_type: "standard", scoring_mode: "none", rules: {}, reveal: "final", description: "", you_run: true, your_score: null, has_votes: true, group_id: 1,
    link: "https://x/polls/3?k=a", lobby: false, member: true, guests: [{ id: 8, name: "Ada (guest)" }],
    categories: [{ id: 1, title: "Film", options: [{ id: 1, text: "Heat" }, { id: 2, text: "Ran" }], correct_option_id: null, vote_count: 1, locked: false, user_vote: null }] };
  const calls = mockApi({ "GET /api/polls/3": poll, "GET /api/groups": [{ id: 1, role: "admin" }], "DELETE /api/polls/3/guests/8": { guests: [] } });
  renderPage(<Routes><Route path="/polls/:pollId" element={<PollDetailPage user={{ id: 1 }} apiBase="" />} /></Routes>, { route: "/polls/3", shell: shellFor({ id: 1 }) });
  await userEvent.click(await screen.findByText("1 guest came by the link"));
  await userEvent.click(screen.getByRole("button", { name: "Take out" }));
  await answerAsk("Take Ada (guest) out?", "Take them out");
  await waitFor(() => expect(calls.some(c => c.method === "DELETE" && c.path === "/api/polls/3/guests/8")).toBe(true));
});

test("the bot's link, signed in as somebody who never connected Discord: they may be one person", async () => {
  mockApi({ "POST /api/auth/from-discord": { name: "Ana", handle: "ana", you: false, plans: false } });
  const open = user => renderPage(<FromDiscord user={user} apiBase="" onLogin={() => {}} />, { route: "/auth/discord?next=/polls/7#tok" });
  const { unmount } = open({ id: 4, name: "Ana M", email: "a@x.test", discord_linked: false });
  expect(await screen.findByRole("link", { name: "Both yours? Make them one" })).toHaveAttribute("href", "/api/auth/discord/start?mode=connect&next=%2Fpolls%2F7");
  expect(screen.getByRole("link", { name: "Stay Ana M" })).toHaveAttribute("href", "/polls/7");
  unmount();
  const connected = open({ id: 4, name: "Ana M", email: "a@x.test", discord_linked: true });
  await screen.findByRole("link", { name: "Stay Ana M" });
  expect(screen.queryByText(/Both yours/)).toBeNull();
  connected.unmount();
  open(null);
  expect(await screen.findByRole("link", { name: "Not you? Play without signing in" })).toHaveAttribute("href", "/play");
});
