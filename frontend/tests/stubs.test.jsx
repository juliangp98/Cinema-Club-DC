import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ProfileLists from "../src/components/ProfileLists";
import Stubs from "../src/components/Stubs";
import MePage from "../src/pages/MePage";
import { mockApi, renderPage, reply } from "./support";

// Your stubs, the page: the year's number, "Where did you see these?", adding one
// by hand, who was there, and the list a page at a time. (What one ticket says and
// fixing it: films.test.jsx.)

const counts = { year: 2026, films: 3, theatre: 1, home: 2, month: 0, top: null };
const film = (id, title, extra = {}) => ({ stub_id: id, title, year: 2014, seen_on: "2026-12-10", place: "home", theatre: null, theatre_slug: null, theatre_color: null,
                                           format_label: null, rating: null, liked: false, rewatch: false, review: "", link: null, poster_url: null, movie_id: null, ...extra });
const showing = (id, theatre) => ({ showtime_id: id, title: "PADDINGTON", start_time: "2026-12-10T19:00:00", theatre, format_label: null });
const lost = [film(4, "Paddington", { place: null, options: [showing(31, "AFI"), showing(32, "Suns")] }), film(5, "Brazil", { place: null, options: [showing(33, "AFI")] })];

function page(history = {}, unplaced = { ids: [], films: [] }, more = {}) {
  const now = { history: { own: true, counts, items: [], films: [], ...history }, unplaced };
  const calls = mockApi({ "GET /api/users/2/history": () => now.history, "GET /api/stubs/unplaced": () => now.unplaced, ...more });
  const view = renderPage(<Stubs userId={2} apiBase="" own={now.history.own} groupId={7} onOpen={() => {}} />, { shell: { user: { id: now.history.own ? 2 : 9 } } });
  return { ...view, calls, now, sent: () => calls.filter(c => c.method !== "GET").map(c => [c.method, c.path, c.body]) };
}
const panel = () => screen.queryByText("Where did you see these?")?.closest("section");

beforeEach(() => localStorage.clear());

test("where did you see these: one tap each, and they aren't asked twice", async () => {
  const { sent, now } = page({ films: lost }, { ids: [4, 5], films: lost },
    { "PUT /api/stubs/4": () => { now.unplaced = { ids: [5], films: [lost[1]] }; now.history = { ...now.history, films: [film(4, "Paddington", { place: "theatre", theatre: "Suns" }), lost[1]] }; return { ok: true }; } });
  await waitFor(() => expect(panel()).toBeTruthy());
  expect(screen.getAllByRole("button", { name: /: at home$/ })).toHaveLength(2);               // in the panel only
  expect(screen.queryByRole("button", { name: "Fix Paddington" })).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Paddington: Suns" }));
  expect(sent()).toEqual([["PUT", "/api/stubs/4", { where: "32" }]]);
  await waitFor(() => expect(within(panel()).queryByText("Paddington (2014)")).toBeNull());
  expect(screen.getByRole("button", { name: "Fix Paddington" })).toBeInTheDocument();
});

test("the rest were at home, in one go", async () => {
  const { sent, now } = page({ films: lost }, { ids: [4, 5], films: lost }, { "PUT /api/stubs/unplaced": () => { now.unplaced = { ids: [], films: [] }; return { done: 2 }; } });
  await userEvent.click(await screen.findByRole("button", { name: "They were all at home" }));
  expect(sent()).toEqual([["PUT", "/api/stubs/unplaced", { home: [4, 5] }]]);
  await waitFor(() => expect(panel()).toBeUndefined());
});

test("more than fit: how many, and all of them at once", async () => {
  page({ films: lost }, { ids: [4, 5, 1, 2, 3], films: lost });
  expect(await screen.findByRole("button", { name: "All 5 were at home" })).toBeInTheDocument();
  expect(screen.getByText("3 more after these.")).toBeInTheDocument();
});

test("somewhere else opens the form on a theatre we don't list", async () => {
  const { sent } = page({ films: lost }, { ids: [4], films: [lost[0]] },
    { "GET /api/stubs/4": { formats: ["35mm"], options: [showing(31, "AFI")], showtime_id: null }, "PUT /api/stubs/4": { ok: true } });
  await userEvent.click(await screen.findByRole("button", { name: "Paddington: somewhere else" }));
  const sheet = within(await screen.findByRole("dialog"));
  await userEvent.type(await sheet.findByRole("textbox", { name: "Which theatre" }), "Senator");
  await userEvent.click(sheet.getByRole("button", { name: "Save" }));
  expect(sent()).toEqual([["PUT", "/api/stubs/4", { seen_on: "2026-12-10", where: "theatre", theatre: "Senator", format: "" }]]);
});

test("put away, it stays away until there's a newer one, and the tickets keep their buttons", async () => {
  const first = page({ films: lost }, { ids: [4, 5], films: lost });
  await userEvent.click(await screen.findByRole("button", { name: "Not now" }));
  expect(panel()).toBeUndefined();
  expect(screen.getAllByRole("button", { name: "At home" })).toHaveLength(2);
  first.unmount();
  const second = page({ films: lost }, { ids: [4, 5], films: lost });
  await screen.findByText("Paddington (2014)");
  await waitFor(() => expect(second.calls.some(c => c.path === "/api/stubs/unplaced")).toBe(true));
  expect(panel()).toBeUndefined();
  second.unmount();
  page({ films: lost }, { ids: [6, 5, 4], films: [film(6, "Heat", { place: null, options: [] }), ...lost] });
  await waitFor(() => expect(panel()).toBeTruthy());
});

test("someone else's page asks them nothing", async () => {
  const { calls } = page({ own: false, films: lost });
  await screen.findByText("Paddington (2014)");
  expect(calls.map(c => c.path)).toEqual(["/api/users/2/history"]);
  expect(screen.queryByRole("button", { name: /home|Add a stub|Fix/ })).toBeNull();
});

test("adding one: the film, the day and where", async () => {
  const found = { tmdb_id: 116149, title: "Paddington", year: 2014, poster_url: null };
  const { sent, calls } = page({}, undefined, {
    "GET /api/films/tmdb-search": { results: [found] },
    "GET /api/stubs/playing": (_, path) => ({ formats: ["35mm"], options: path.includes("day=2026-12-10") ? [showing(31, "AFI")] : [] }),
    "POST /api/stubs": { stub_id: 9, had: false } });
  await userEvent.click(await screen.findByRole("button", { name: "Add a stub" }));
  const sheet = within(await screen.findByRole("dialog", { name: "Add a stub" }));
  expect(sheet.getByRole("searchbox", { name: "Which film?" })).toHaveFocus();
  await userEvent.keyboard("padd");
  await userEvent.click(await sheet.findByRole("button", { name: /Paddington/ }));
  expect(sheet.getByText("Paddington (2014)")).toBeInTheDocument();
  expect(sheet.getByRole("button", { name: "Add it" })).toBeDisabled();                        // not until you say where
  await userEvent.click(sheet.getByRole("button", { name: "At home" }));
  await userEvent.click(sheet.getByRole("button", { name: "Add it" }));
  const day = new Date().toLocaleDateString("en-CA");
  expect(sent()).toEqual([["POST", "/api/stubs", { tmdb_id: 116149, group_id: 7, seen_on: day, where: "home" }]]);
  expect(await screen.findByRole("status")).toHaveTextContent("Paddington is on your list.");
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.getByRole("button", { name: "Add a stub" })).toHaveFocus();                    // back where they were
  expect(calls.filter(c => c.path === "/api/users/2/history")).toHaveLength(2);
});

test("adding one that's there already, and one that can't be", async () => {
  let answer = reply(429, { error: "That's a lot of films at once. Try again in a while." });
  page({}, undefined, { "GET /api/films/tmdb-search": { results: [{ tmdb_id: 1, title: "Heat", year: 1995 }] },
                        "GET /api/stubs/playing": { formats: [], options: [] }, "POST /api/stubs": () => answer });
  await userEvent.click(await screen.findByRole("button", { name: "Add a stub" }));
  const sheet = within(await screen.findByRole("dialog"));
  await userEvent.type(sheet.getByRole("searchbox"), "heat");
  await userEvent.click(await sheet.findByRole("button", { name: /Heat/ }));
  await userEvent.click(sheet.getByRole("button", { name: "At home" }));
  await userEvent.click(sheet.getByRole("button", { name: "Add it" }));
  expect(await sheet.findByRole("alert")).toHaveTextContent("That's a lot of films at once.");
  answer = { stub_id: 3, had: true };
  await userEvent.click(sheet.getByRole("button", { name: "Add it" }));
  expect(await screen.findByRole("status")).toHaveTextContent("Heat was on your list for that day already.");
});

test("who was there with them", async () => {
  const went = (id, people) => ({ showtime_id: id, title: `FILM ${id}`, start_time: `2026-12-0${id}T19:00:00`, theatre: "AFI", status: "went", with: people });
  const p = (id, name) => ({ id, name });
  page({ own: false, items: [went(1, []), went(2, [p(9, "Me")]), went(3, [p(3, "Bo"), p(9, "Me")]), went(4, [p(3, "Bo"), p(4, "Cal"), p(5, "Dee"), p(6, "Eve"), p(7, "Flo")])] });
  const line = async n => (await screen.findByRole("button", { name: `FILM ${n}` })).closest(".paper-ticket").querySelector(".paper-with")?.textContent;
  expect([await line(1), await line(2), await line(3), await line(4)]).toEqual([undefined, "With you", "With you and Bo", "With Bo, Cal, Dee and 2 more"]);
});

test("a long list comes a page at a time", async () => {
  const { container } = page({ films: Array.from({ length: 65 }, (_, i) => film(100 + i, `Film ${i}`)) });
  await screen.findByText("Film 0 (2014)");
  const n = () => container.querySelectorAll(".stubs-list .paper-ticket").length;
  expect(n()).toBe(30);
  await userEvent.click(screen.getByRole("button", { name: "Show more" }));
  await userEvent.click(screen.getByRole("button", { name: "Show more" }));
  expect(n()).toBe(65);
  expect(screen.queryByRole("button", { name: "Show more" })).toBeNull();
});

test("nothing yet says how to start", async () => {
  page({ counts: { ...counts, films: 0, home: 0 } });
  expect(await screen.findByText(/Nothing here yet\. Say what you saw/)).toBeInTheDocument();
  expect(document.querySelector(".big-count")).toHaveTextContent("0 films in 2026");
});

test("yours is a tab on Me; someone else's is on their page", async () => {
  mockApi({ "GET /api/users/2/history": { own: true, counts, items: [], films: [film(1, "Paddington")] }, "GET /api/stubs/unplaced": { ids: [], films: [] } });
  const me = renderPage(<MePage user={{ id: 2, name: "Ana" }} apiBase="" groupId={7} />, { route: "/me?tab=stubs", shell: { user: { id: 2 } } });
  expect(await screen.findByText("Paddington (2014)")).toBeInTheDocument();
  expect(screen.getByRole("tab", { name: "Your stubs" })).toHaveAttribute("aria-selected", "true");
  me.unmount();
  mockApi({ "GET /api/users/3/history": { own: false, counts, items: [], films: [film(1, "Paddington")] } });
  renderPage(<ProfileLists userId={3} apiBase="" onOpen={() => {}} />, { shell: { user: { id: 2 } } });
  await userEvent.click(screen.getByRole("tab", { name: "Stubs" }));
  expect(await screen.findByText("Paddington (2014)")).toBeInTheDocument();
});

const stat = (name, more = {}) => ({ name, text: "Your longest sit this year: Jeanne Dielman, 3h 21m.", number: "201", unit: "minutes", picture: { poster: null, icon: "clock" },
                                     film: { id: 12, title: "Jeanne Dielman" }, share: null, ...more });

test("what they add up to: over your own stubs, and counted again after a change", async () => {
  let stats = [stat("longest_sit:2:2026"), stat("weeks:2:2026", { text: "You've been to the movies five weeks in a row.", number: "5", unit: "weeks", film: null })];
  const { calls } = page({ films: [film(4, "Paddington", { place: null })] }, undefined,
    { "GET /api/users/2/tidbits": () => stats, "PUT /api/stubs/4": () => { stats = [stats[1]]; return { ok: true }; } });
  const list = await screen.findByRole("list", { name: "What your films add up to" });
  expect(within(list).getAllByRole("listitem").map(li => li.querySelector("p").textContent)).toEqual(["Your longest sit this year: Jeanne Dielman, 3h 21m.", "You've been to the movies five weeks in a row."]);
  expect(within(list).getByRole("link", { name: "Jeanne Dielman" })).toHaveAttribute("href", "/films/12");
  expect(within(list).queryAllByRole("button")).toHaveLength(0);                     // (not in the club's Discord)
  expect(calls.filter(c => c.path === "/api/users/2/tidbits?group_id=7")).toHaveLength(1);
  await userEvent.click(screen.getByRole("button", { name: "At home" }));
  await waitFor(() => expect(within(list).getAllByRole("listitem")).toHaveLength(1));
});

test("one of them goes to Discord by itself, as the club would be told it, and comes down again", async () => {
  const told = stat("changed:2:2026", { text: "Heat went from three stars to four for Ana the second time.", number: "+1", unit: "star" });
  const mine = [{ ...stat("changed:2:2026", { text: "Ran went from one star to five for you the second time." }), share: told, post: null },
    { ...stat("weeks:2:2026", { text: "You've been to the movies five weeks in a row." }), share: null }, { ...stat("age:2:2026"), text: "Your films this year are 40 years old on average.", more: true }];
  const up = { id: 31, kind: "stat", status: "posted", post_at: "2026-12-23T20:00:00", jump_url: "https://discord.test/31", by: { id: 2, name: "Ana" } };
  const { calls } = page({}, undefined, { "GET /api/users/2/tidbits": mine, "POST /api/discord/shares": reply(201, up), "DELETE /api/discord/shares/31": {} });
  const list = await screen.findByRole("list", { name: "What your films add up to" });
  expect(within(list).getAllByRole("listitem")).toHaveLength(2);
  await userEvent.click(screen.getByRole("button", { name: "See all 3" }));
  expect(within(list).getAllByRole("listitem")).toHaveLength(3);
  expect(within(list).getAllByRole("button")).toHaveLength(1);                         // the others can't go there
  await userEvent.click(within(list).getByRole("button", { name: /^Share: Ran went/ }));
  let sheet = screen.getByRole("dialog", { name: "Share this" });
  expect(sheet).toHaveTextContent("Heat went from three stars to four for Ana");
  expect(sheet).not.toHaveTextContent("Ran");
  expect(calls.some(c => c.method === "POST")).toBe(false);
  await userEvent.click(within(sheet).getByRole("button", { name: "Post in Discord" }));
  expect(calls.find(c => c.method === "POST").body).toEqual({ kind: "stat", group_id: 7, stat: "changed:2:2026" });
  await userEvent.click(await within(list).findByRole("button", { name: /^Shared: Ran went/ }));
  sheet = screen.getByRole("dialog", { name: "Share this" });
  expect(within(sheet).getByRole("link", { name: /You posted it in Discord/ })).toHaveAttribute("href", "https://discord.test/31");
  await userEvent.click(within(sheet).getByRole("button", { name: "Take it down" }));
  expect(await within(list).findByRole("button", { name: /^Share: Ran went/ })).toBeInTheDocument();
  expect(calls.at(-1)).toMatchObject({ method: "DELETE", path: "/api/discord/shares/31" });
});

test("nothing to add up is nothing there", async () => {
  page({}, undefined, { "GET /api/users/2/tidbits": [] });
  await screen.findByText("films in 2026");
  expect(screen.queryByRole("list", { name: "What your films add up to" })).toBeNull();
});

test("a member's Stubs tab doesn't have them", async () => {
  const { calls } = page({ own: false }, undefined, { "GET /api/users/2/tidbits": [stat("longest_sit:2:2026")] });
  await screen.findByText("films in 2026");
  expect(calls.some(c => c.path.includes("tidbits"))).toBe(false);
});
