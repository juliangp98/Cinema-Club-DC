import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { clearCache } from "../src/api";
import ClubTabs from "../src/components/SectionTabs";
import ClubPage from "../src/pages/ClubPage";
import PersonPage from "../src/pages/PersonPage";
import { answerAsk, mockApi, renderPage, reply } from "./support";

// The Members tab: one list for everybody, who's asking to join, inviting somebody, and what an admin does for a
// member, from the list and from their own page.

beforeEach(clearCache);

const CLUB = { id: 1, slug: "club", name: "Matinee Club", member_count: 4, member_links: true };
const person = (id, name, role = "member", user = {}, more = {}) => ({ id: 10 + id, status: "active", role, user: { id, name, ...user }, ...more });
const PEOPLE = [person(4, "Dee"), person(3, "Otis", "viewer"), person(2, "Ben", "organizer"), person(1, "Ana", "admin", { letterboxd_username: "ana", letterboxd_connected: true })];
const LOU = { id: 31, user: { id: 9, name: "Lou" }, how: "Dee asked them along", at: new Date(Date.now() - 24 * 3600e3).toISOString(), before: null, can_answer: true };
const NONE = { waiting: [], ignored: [] };

function Where() { const l = useLocation(); return <output data-testid="at">{l.pathname + l.search + l.hash}</output>; }

function open(route, { role = "member", me = 4, routes = {}, group = CLUB, groups } = {}) {
  const calls = mockApi({
    "GET /api/groups/club/members": PEOPLE, "GET /api/groups/1/stats": { members: { 4: { screenings: 2 }, 2: { screenings: 1 }, 3: { screenings: 0, last_out: "2026-11-20T19:00:00" } } },
    "GET /api/groups/club/requests": NONE, "GET /api/groups/club/letterboxd-names": [], "GET /api/groups/1/home": reply(500, {}), ...routes });
  const shell = { group, groups, groupId: 1, role, canParticipate: role !== "viewer", user: { id: me, name: "Me" }, apiBase: "", refreshGroups: vi.fn(), setGroupId: vi.fn() };
  renderPage(<Routes>
    <Route path="/club" element={<><ClubPage user={shell.user} apiBase="" /><Where /></>} />
    <Route path="/people/:id" element={<><PersonPage user={shell.user} apiBase="" groupId={1} /><Where /></>} />
  </Routes>, { route, shell });
  return { calls, shell };
}
const rows = () => [...document.querySelectorAll(".members .club-row")];

test("a row for everybody, whoever runs the club first, and a tap to their page", async () => {
  open("/club?tab=members");
  await waitFor(() => expect(rows()[3]).toHaveTextContent("Otis"));
  await waitFor(() => expect(rows().map(r => r.textContent)).toEqual(["AN Ana Admin".replaceAll(" ", ""), "BEBenOrganizer1 screening this month", "DEDee (you)2 screenings this month",
                                                                       "OTOtisRead-onlyLast out Nov 20"]));
  expect(within(rows()[1]).getByRole("link")).toHaveAttribute("href", "/people/2");
  expect(screen.queryByRole("button", { name: /^Edit/ })).toBeNull();
  expect(screen.queryByRole("group", { name: "Which members" })).toBeNull();                      // nothing to choose between
  expect(screen.getByRole("button", { name: "Invite someone" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Leave this club" })).toBeInTheDocument();
});

test("read-only members have nobody to invite, and nor has anyone while links are off", async () => {
  open("/club?tab=members", { role: "viewer", me: 3 });
  await screen.findByText("Ben");
  expect(screen.queryByRole("button", { name: "Invite someone" })).toBeNull();
  cleanup();
  open("/club?tab=members", { group: { ...CLUB, member_links: false } });
  await screen.findByText("Ben");
  expect(screen.queryByRole("button", { name: "Invite someone" })).toBeNull();
});

test("an old link to Club settings → Members lands here", async () => {
  open("/club?tab=settings#settings-members", { role: "admin", me: 1 });
  expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("Members");
  expect(screen.getByTestId("at")).toHaveTextContent("/club?tab=members");
});

test("an admin has Edit on each row, and filters for the rest", async () => {
  const people = [...PEOPLE, { id: 41, status: "invited", role: "member", user: { id: null, name: "new@x.test" } },
                  { id: 42, status: "removed", role: "member", user: { id: 7, name: "Rae" }, was_removed: true },
                  { id: 43, status: "removed", role: "member", user: { id: 8, name: "Sol" }, left_before: true }];
  const { calls } = open("/club?tab=members", { role: "admin", me: 1, routes: {
    "GET /api/groups/club/members": () => people.filter(p => !p.gone), "DELETE /api/groups/club/invites/41": () => { people[4].gone = true; return {}; },
    "POST /api/groups/club/members/7/approve": () => { people[5].gone = true; return {}; } } });
  expect(await screen.findAllByRole("button", { name: /^Edit / })).toHaveLength(4);
  expect(rows()[0]).toHaveTextContent("@ana");
  const which = within(screen.getByRole("group", { name: "Which members" }));
  expect(which.getAllByRole("button").map(b => b.textContent)).toEqual(["In the club4", "No Letterboxd yet3", "Invited1", "Left2"]);
  await userEvent.click(which.getByRole("button", { name: /^Invited/ }));
  expect(screen.getByTestId("at")).toHaveTextContent("/club?tab=members&show=invited");
  await userEvent.click(screen.getByRole("button", { name: "Withdraw: new@x.test" }));
  await waitFor(() => expect(which.queryByRole("button", { name: /^Invited/ })).toBeNull());
  await userEvent.click(which.getByRole("button", { name: /^Left/ }));
  expect(screen.getByText("Removed by an admin")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Let back in: Rae" }));
  expect(calls.some(c => c.method === "POST" && c.path.endsWith("/members/7/approve"))).toBe(true);
  await waitFor(() => expect(screen.queryByText("Rae")).toBeNull());
});

test("who's asking: the three answers, a count on the tab, and what was said", async () => {
  let now = { waiting: [LOU], ignored: [] };
  const { calls, shell } = open("/club?tab=members", { role: "organizer", me: 2, routes: {
    "GET /api/groups/club/requests": () => now, "POST /api/groups/club/requests/31": () => { now = NONE; return { status: "in", said: "Lou's in.", ...NONE }; } } });
  expect(await screen.findByText("Dee asked them along, yesterday")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Members, 1 asking to join" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Say no: Lou" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Ignore: Lou" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /^Edit/ })).toBeNull();                              // that's admins'
  await userEvent.click(screen.getByRole("button", { name: "Let them in: Lou" }));
  expect(calls.find(c => c.method === "POST").body).toEqual({ say: "in" });
  expect(await screen.findByText("Lou's in.")).toBeInTheDocument();
  await waitFor(() => expect(screen.getByRole("link", { name: "Members" })).toBeInTheDocument());
  expect(shell.refreshGroups).toHaveBeenCalled();
});

test("somebody an admin removed isn't an organizer's to answer, or on their count", async () => {
  open("/club?tab=members", { role: "organizer", me: 2, routes: { "GET /api/groups/club/requests": { waiting: [{ ...LOU, before: "An admin removed them before", can_answer: false }], ignored: [] } } });
  expect(await screen.findByText("An admin removed them before, so an admin answers this one")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /: Lou$/ })).toBeNull();
  expect(screen.getByRole("link", { name: "Members" })).toBeInTheDocument();
  cleanup();
  open("/club", { role: "organizer", me: 2, routes: { "GET /api/groups/club/requests": { waiting: [{ ...LOU, can_answer: false }], ignored: [] } } });
  await screen.findByRole("heading", { level: 1 });
  expect(screen.queryByText("Asking to join")).toBeNull();                                         // nor on the front
});

test("somebody else answered first", async () => {
  open("/club", { role: "organizer", me: 2, routes: { "GET /api/groups/club/requests": { waiting: [LOU], ignored: [] },
    "POST /api/groups/club/requests/31": reply(409, { error: "Somebody's answered that one already.", code: "answered" }) } });
  await userEvent.click(await screen.findByRole("button", { name: "Say no: Lou" }));                // the Club page has them too
  expect(await screen.findByRole("alert")).toHaveTextContent("Somebody's answered that one already.");
});

test("ignored ones wait under their own filter, to answer later", async () => {
  open("/club?tab=members&show=ignored", { role: "organizer", me: 2, routes: { "GET /api/groups/club/requests": { waiting: [], ignored: [LOU] } } });
  expect(await screen.findByRole("button", { name: "Let them in: Lou" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Ignore: Lou" })).toBeNull();
  expect(screen.queryByText("Asking to join")).toBeNull();
  expect(screen.getByRole("link", { name: "Members" })).toBeInTheDocument();                       // off the count
});

test("the email's link: the right club, and a request that's gone says so", async () => {
  const { shell } = open("/club?tab=members&club=2#ask-31", { role: "organizer", me: 2, groups: [CLUB, { id: 2, name: "Other" }] });
  await waitFor(() => expect(shell.setGroupId).toHaveBeenCalledWith(2));
  cleanup();
  open("/club?tab=members&club=1#ask-31", { role: "organizer", me: 2, groups: [CLUB] });
  expect(await screen.findByText("That request has been answered already.")).toBeInTheDocument();
});

test("answering from the email's link says how it went, and not that somebody has already", async () => {
  let waiting = [LOU];
  open("/club?tab=members&club=1#ask-31", { role: "organizer", me: 2, groups: [CLUB], routes: {
    "GET /api/groups/club/requests": () => ({ waiting, ignored: [] }),
    "POST /api/groups/club/requests/31": () => { waiting = []; return { status: "in", said: "Lou's in." }; } } });
  await userEvent.click(await screen.findByRole("button", { name: "Let them in: Lou" }));
  expect(await screen.findByText("Lou's in.")).toBeInTheDocument();
  await waitFor(() => expect(screen.queryByRole("button", { name: "Let them in: Lou" })).toBeNull());
  expect(screen.queryByText("That request has been answered already.")).toBeNull();
});

test("members don't ask the server who's asking", async () => {
  const { calls } = open("/club?tab=members");
  await screen.findByText("Ben");
  expect(calls.some(c => c.path.includes("/requests") || c.path.includes("letterboxd-names"))).toBe(false);
});

// ── Invite someone ──
const LINK = { on: true, url: "https://club.test/join/abcdefgh12345678", name: "Dee", people: [{ id: null, name: "Lou", said: "Waiting for a yes" }, { id: 8, name: "Hana", said: "In since October" }] };

test("your own link: copy it, get a new one, and how it went", async () => {
  const copied = [];
  vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText: async text => { copied.push(text); } } });
  const { calls } = open("/club", { routes: { "GET /api/groups/club/link": LINK, "POST /api/groups/club/link": { ...LINK, url: "https://club.test/join/new" } } });
  await userEvent.click(await screen.findByRole("button", { name: "Invite someone" }));
  const sheet = within(await screen.findByRole("dialog", { name: "Invite someone" }));
  expect(await sheet.findByRole("textbox", { name: "Your link" })).toHaveValue("club.test/join/abcdefgh12345678");
  expect(sheet.getByText(/an organizer says yes/)).toBeInTheDocument();
  await userEvent.click(sheet.getByRole("button", { name: "Copy" }));
  expect(copied).toEqual([LINK.url]);
  expect(sheet.getByRole("button", { name: "Copied" })).toBeInTheDocument();
  expect(sheet.queryByRole("button", { name: "Share" })).toBeNull();                               // this browser has no share sheet
  expect(sheet.getAllByRole("listitem").map(l => l.textContent)).toEqual(["LOLouWaiting for a yes", "HAHanaIn since October"]);
  expect(sheet.getByRole("link", { name: "Hana" })).toHaveAttribute("href", "/people/8");
  expect(sheet.queryByText("Or by email")).toBeNull();
  await userEvent.click(sheet.getByRole("button", { name: "Get a new link" }));
  expect(await sheet.findByDisplayValue("club.test/join/new")).toBeInTheDocument();
  expect(calls.filter(c => c.path === "/api/groups/club/link").map(c => c.method)).toEqual(["GET", "POST"]);
  vi.unstubAllGlobals();
});

test("an admin has email beside it, and only that while links are off", async () => {
  const { calls } = open("/club?tab=members", { role: "admin", me: 1, group: { ...CLUB, member_links: false }, routes: {
    "GET /api/groups/club/link": { ...LINK, on: false, url: null, people: [] }, "POST /api/admin/invite": { status: "invited", message: "Invited friend@x.test. They're in once they say yes." } } });
  await userEvent.click(await screen.findByRole("button", { name: "Invite someone" }));
  const sheet = within(await screen.findByRole("dialog", { name: "Invite someone" }));
  expect(await sheet.findByText(/switched off in Club settings/)).toBeInTheDocument();
  expect(sheet.queryByRole("textbox", { name: "Your link" })).toBeNull();
  await userEvent.type(sheet.getByRole("textbox", { name: "Email to invite" }), "friend@x.test{Enter}");
  expect(await sheet.findByText(/^Invited friend@x.test/)).toBeInTheDocument();
  expect(calls.find(c => c.path === "/api/admin/invite").body).toEqual({ email: "friend@x.test", group_id: 1 });
});

// ── Edit, on somebody's own page ──
const DEE = { id: 4, name: "Dee", own_name: "Dee", club_name: null, role: "member", kernels: 3, letterboxd: null, can_connect: true, can_give: true, kernels_max: 100, log: [], films: [],
              watches: [1, 2, 3].map(i => ({ showtime_id: i, title: `FILM ${i}`, start_time: `2026-12-0${i}T19:00:00`, theatre: "AFI", theatre_slug: "afi" })) };
const page = can_edit => ({ "GET /api/users/4/profile": { id: 4, name: "Dee", bio: "", can_edit }, "GET /api/users/4/kernels": { kernels: 3, breakdown: {} },
                            "GET /api/groups/club/members/4/edit": DEE, "DELETE /api/groups/club/members/4": {} });

test("an admin has Edit on a member's page: the same sheet, their stubs first", async () => {
  open("/people/4", { role: "admin", me: 1, routes: page([1]) });
  await userEvent.click(await screen.findByRole("button", { name: "Edit" }));
  const sheet = within(await screen.findByRole("dialog", { name: "Edit Dee" }));
  expect((await sheet.findAllByRole("group")).slice(0, 3).map(g => g.getAttribute("aria-label"))).toEqual(["Stubs", "In this club", "Letterboxd"]);
  expect(sheet.getByRole("list", { name: "Their stubs" }).children).toHaveLength(2);               // two, so Role isn't a screen away
  await userEvent.click(sheet.getByRole("button", { name: "Show 1 more" }));
  expect(sheet.getByRole("list", { name: "Their stubs" }).children).toHaveLength(3);
});

test("?edit=1 opens it, closing leaves the page, and removing them goes back to Members", async () => {
  open("/people/4?edit=1", { role: "admin", me: 1, routes: page([1]) });
  let sheet = within(await screen.findByRole("dialog", { name: "Edit Dee" }));
  await userEvent.click(sheet.getByRole("button", { name: "Close" }));
  expect(screen.getByTestId("at")).toHaveTextContent(/^\/people\/4$/);
  await userEvent.click(screen.getByRole("button", { name: "Edit" }));
  sheet = within(await screen.findByRole("dialog", { name: "Edit Dee" }));
  await userEvent.click(await sheet.findByRole("button", { name: "Remove from the club" }));
  await answerAsk("Remove Dee from the club?", "Remove");
  await waitFor(() => expect(screen.getByTestId("at")).toHaveTextContent("/club?tab=members"));
});

test("nobody else has it, nor an admin of another club they're both in", async () => {
  for (const can_edit of [[], [2]]) {
    open("/people/4?edit=1", { role: "member", me: 2, routes: page(can_edit) });
    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("Dee");
    expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
    expect(screen.queryByRole("dialog")).toBeNull();
    cleanup();
    clearCache();
  }
});

test("the count is on the tab from the club's other pages too, and Settings stays at the end", async () => {
  mockApi({ "GET /api/groups/club/requests": { waiting: [LOU], ignored: [] } });
  renderPage(<ClubTabs />, { route: "/feed", shell: { group: CLUB, role: "organizer", user: { id: 2 }, apiBase: "" } });
  expect(await screen.findByRole("link", { name: "Members, 1 asking to join" })).toBeInTheDocument();
  const settings = screen.getByRole("link", { name: "Settings" });
  expect(settings.closest("nav")).toBeNull();                                                       // outside the row that scrolls
});
