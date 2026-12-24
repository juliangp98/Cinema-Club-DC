import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import Stubs from "../src/components/Stubs";
import PersonPage from "../src/pages/PersonPage";
import { mockApi, renderPage, reply } from "./support";

// Somebody's own month or year on a card (components/PersonRecap): yours over your stubs, to save and to post; a member's on
// their page, to look at. (The club's, in the same sheet: clubHome.test.jsx.)

const JUNE = { period: "2099-06", title: "June", films: 9, lines: [["Out with", "Bo, 4 times"], ["Oldest", "Secretfilm, 1921"]], says: "June so far: 9 films, 5 of them at theatres.",
  years: [2099, 2098], own: true, only_you: "Only for you. It counts four films your club doesn't know you saw." };
const CLUBS = { period: "2099-06", films: 5, lines: [["Oldest", "Heat, 1995"]], says: "Ana's June so far: 5 films, all at theatres.", post: null, again: false };
const UP = { id: 31, kind: "recap", status: "posted", post_at: "2099-06-18T20:00:00", jump_url: "https://discord.test/31", by: { id: 2, name: "Ana" } };

function mine(recap, routes = {}) {
  const calls = mockApi({ "GET /api/users/2/history": { own: true, counts: { year: 2099, films: 9, theatre: 5, home: 4, month: 9, top: null }, items: [], films: [] },
    "GET /api/stubs/unplaced": { ids: [], films: [] }, "GET /api/users/2/tidbits": [], "GET /api/users/2/recap": recap, ...routes });
  renderPage(<Stubs userId={2} apiBase="" own groupId={7} onOpen={() => {}} />, { shell: { user: { id: 2, name: "Ana" } } });
  return calls;
}
const open = async () => {
  await userEvent.click(await screen.findByRole("button", { name: "Your month" }));
  return screen.getByRole("dialog", { name: "Your card" });
};

test("yours: everything on it, what's only for you, and the picture to save", async () => {
  const calls = mine({ ...JUNE, share: null });
  expect(await screen.findByText("Nothing to say yet. A few more films and there will be.")).toBeInTheDocument();       // the way in is there from the first film
  const sheet = await open();
  const card = await within(sheet).findByRole("img");
  expect(calls.at(-1).path).toBe("/api/users/2/recap?group_id=7&period=");                      // the club's clock says which month it is
  expect(card).toHaveAttribute("src", "/api/users/2/recap.png?group_id=7&period=2099-06");
  expect(card).toHaveAccessibleName("June so far: 9 films, 5 of them at theatres. Out with: Bo, 4 times. Oldest: Secretfilm, 1921.");
  expect(within(sheet).getByRole("heading", { name: "Your month" })).toBeInTheDocument();
  expect(sheet).toHaveTextContent("Only for you. It counts four films your club doesn't know you saw.");
  expect(within(sheet).getByRole("link", { name: "Save the picture" })).toHaveAttribute("download", "my-2099-06.png");
  expect(within(sheet).queryByRole("button", { name: "Post to Discord" })).toBeNull();           // not in the club's server, or read-only here
});

test("any month or year there is, and one with nothing in it", async () => {
  mine((_, path) => (path.endsWith("period=2098") ? { ...JUNE, period: "2098", title: "2098", says: "2098: 71 films.", only_you: null, share: null }
    : path.endsWith("period=2098-12") ? { ...JUNE, period: "2098-12", films: 0, lines: [], says: "Nothing in December.", only_you: null, share: null } : { ...JUNE, share: null }));
  const sheet = await open();
  const which = await within(sheet).findByRole("combobox", { name: "Which month or year" });
  const said = within(which).getAllByRole("option").map(o => o.textContent);
  expect(said[0]).toBe("June");
  expect(said).toHaveLength(14);
  expect(said.slice(-2)).toEqual(["All of 2099", "All of 2098"]);
  await userEvent.selectOptions(which, "2098");
  expect(await within(sheet).findByRole("img", { name: /^2098: 71 films/ })).toHaveAttribute("src", "/api/users/2/recap.png?group_id=7&period=2098");
  expect(within(sheet).getByRole("heading", { name: "Your year" })).toBeInTheDocument();
  expect(sheet).not.toHaveTextContent("Only for you");
  await userEvent.selectOptions(which, "2098-12");
  expect(await within(sheet).findByText("Nothing in December.")).toBeInTheDocument();
  expect(within(sheet).queryByRole("img")).toBeNull();
  expect(within(sheet).queryByRole("link", { name: "Save the picture" })).toBeNull();
});

test("posting it: what goes up is shown first, and it comes down again", async () => {
  const calls = mine({ ...JUNE, share: CLUBS }, { "POST /api/discord/shares": reply(201, UP), "DELETE /api/discord/shares/31": {} });
  const sheet = await open();
  await userEvent.click(await within(sheet).findByRole("button", { name: "Post to Discord" }));
  let ask = screen.getByRole("dialog", { name: "Share this" });
  const goes = within(ask).getByRole("img");
  expect(goes).toHaveAttribute("src", "/api/users/2/recap.png?group_id=7&period=2099-06&goes=1");
  expect(goes).toHaveAccessibleName("Ana's June so far: 5 films, all at theatres. Oldest: Heat, 1995.");
  expect(ask).not.toHaveTextContent("Secretfilm");
  expect(calls.some(c => c.method === "POST")).toBe(false);
  await userEvent.click(within(ask).getByRole("button", { name: "Post in Discord" }));
  expect(calls.find(c => c.method === "POST").body).toEqual({ kind: "recap", period: "2099-06", group_id: 7 });
  await userEvent.click(await within(sheet).findByRole("button", { name: "In Discord" }));
  ask = screen.getByRole("dialog", { name: "Share this" });
  expect(within(ask).getByRole("link", { name: /You posted it in Discord/ })).toHaveAttribute("href", "https://discord.test/31");
  expect(within(ask).queryByRole("button", { name: "Post in Discord" })).toBeNull();
  await userEvent.click(within(ask).getByRole("button", { name: "Take it down" }));
  expect(await within(sheet).findByRole("button", { name: "Post to Discord" })).toBeInTheDocument();
  expect(calls.at(-1)).toMatchObject({ method: "DELETE", path: "/api/discord/shares/31" });
});

test("one that's up, and there's more on it since: post it again, or take the old one down", async () => {
  mine({ ...JUNE, share: { ...CLUBS, post: UP, again: true } }, { "POST /api/discord/shares": reply(201, { ...UP, id: 32 }) });
  const sheet = await open();
  await userEvent.click(await within(sheet).findByRole("button", { name: "Post to Discord" }));
  const ask = screen.getByRole("dialog", { name: "Share this" });
  expect(ask).toHaveTextContent("You posted an earlier one in Discord. This one goes in your club's Discord channel");
  expect(within(ask).getByRole("button", { name: "Take it down" })).toBeInTheDocument();
  await userEvent.click(within(ask).getByRole("button", { name: "Post in Discord" }));
  expect(await within(sheet).findByRole("button", { name: "In Discord" })).toBeInTheDocument();
});

test("without a club there's no card, and nothing to open one with", async () => {
  mockApi({ "GET /api/users/2/history": { own: true, counts: { year: 2099, films: 0, theatre: 0, home: 0, month: 0, top: null }, items: [], films: [] }, "GET /api/stubs/unplaced": { ids: [], films: [] } });
  renderPage(<Stubs userId={2} apiBase="" own groupId={null} onOpen={() => {}} />, { shell: { user: { id: 2, name: "Ana" } } });
  await screen.findByText("films in 2099");
  expect(screen.queryByRole("button", { name: "Your month" })).toBeNull();
});

function theirs(profile = {}, recap) {
  const calls = mockApi({ "GET /api/users/3/profile": { id: 3, name: "Bo", recaps_in: [7], ...profile }, "GET /api/users/3/tidbits": [], "GET /api/users/3/recap": recap });
  renderPage(<Routes><Route path="/people/:id" element={<PersonPage user={{ id: 2, name: "Ana" }} apiBase="" groupId={7} />} /></Routes>, { route: "/people/3", shell: { user: { id: 2 } } });
  return calls;
}

test("a member's: the same sheet, to look at", async () => {
  theirs({}, { ...JUNE, own: false, only_you: undefined, says: "Bo's June so far: 9 films." });
  await userEvent.click(await screen.findByRole("button", { name: "Their month" }));
  const sheet = screen.getByRole("dialog", { name: "Bo's card" });
  expect(await within(sheet).findByRole("img", { name: /^Bo's June so far: 9 films/ })).toHaveAttribute("src", "/api/users/3/recap.png?group_id=7&period=2099-06");
  expect(within(sheet).getByRole("heading", { name: "Bo's month" })).toBeInTheDocument();
  expect(within(sheet).getAllByRole("button").map(b => b.getAttribute("aria-label") || b.textContent)).toEqual(["Close"]);
  expect(within(sheet).queryByRole("link")).toBeNull();
});

test.each([["they keep what their films add up to for themselves", []], ["it's another club you're both in", [9]]])("no way to open one when %s", async (_, recaps_in) => {
  const calls = theirs({ recaps_in }, JUNE);
  await screen.findByRole("heading", { name: "Lists" });
  await waitFor(() => expect(calls.some(c => c.path.includes("tidbits"))).toBe(true));
  expect(screen.queryByRole("button", { name: "Their month" })).toBeNull();
  expect(screen.queryByText("At the movies")).toBeNull();
  expect(calls.some(c => c.path.includes("recap"))).toBe(false);
});
