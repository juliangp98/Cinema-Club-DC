import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import Members from "../src/components/Members";
import Stubs from "../src/components/Stubs";
import { Awards } from "../src/components/film/FilmInfo";
import FeedPage from "../src/pages/FeedPage";
import { mockApi, renderPage, reply } from "./support";

// Someone's stubs: screenings, and films watched anywhere else (stubs.py), put right
// or added by them; in the feed once Filmlinkd has posted them, and the
// Letterboxds in the channel that nobody has connected.

const film = (id, title, extra = {}) => ({ stub_id: id, title, year: 2014, seen_on: "2026-12-10", place: "home", theatre: null, theatre_slug: null, theatre_color: null,
                                           format_label: null, rating: null, liked: false, rewatch: false, review: "", link: null, poster_url: null, movie_id: null, ...extra });
const vertigo = { showtime_id: 7, title: "VERTIGO", start_time: "2026-12-12T19:00:00", theatre: "AFI", theatre_slug: "afi", status: "went", log: { rating: 5, review: "Dizzying" } };
const counts = { year: 2026, films: 41, theatre: 28, home: 13, month: 4, top: { name: "Suns", slug: "suns", visits: 10 } };
const ticket = title => screen.getByText(title, { selector: ".paper-title" }).closest(".paper-ticket");

function history(data, more = {}) {
  let now = data;
  const calls = mockApi({ "GET /api/users/2/history": () => now, "GET /api/stubs/unplaced": { ids: [], films: [] }, ...more });
  const { container } = renderPage(<Stubs userId={2} apiBase="" own={data.own} groupId={1} onOpen={() => {}} />, { shell: { user: { id: data.own ? 2 : 9 } } });
  return { calls, container, set: d => { now = d; }, saved: () => calls.filter(c => c.method === "PUT").map(c => [c.path, c.body]) };
}

test("screenings and films from anywhere else, newest first", async () => {
  const { container } = history({ own: false, counts, items: [vertigo], films: [
    film(1, "Paddington", { seen_on: "2026-12-14", rating: 4.5, liked: true, review: "Kind bear", link: "https://letterboxd.com/ana/film/paddington/" }),
    film(2, "Brazil", { place: "theatre", theatre: "Senator", format_label: "35mm" })] });
  await screen.findByText("Paddington (2014)");
  expect([...container.querySelectorAll(".paper-title")].map(t => t.textContent)).toEqual(["Paddington (2014)", "VERTIGO", "Brazil (2014)"]);
  expect(container.querySelector(".big-count")).toHaveTextContent("41 films in 20264 in December10 at Suns13 at home");
  expect(screen.queryByRole("button", { name: "Add a stub" })).toBeNull();
  expect(ticket("Paddington (2014)")).toHaveTextContent(/At home.*Dec 14.*★★★★½ ♥Kind bear/);
  expect(ticket("Paddington (2014)")).not.toHaveTextContent("12:00");                                 // just its day
  expect(within(ticket("Paddington (2014)")).getByRole("link", { name: "4.5 stars, liked" })).toHaveAttribute("href", "https://letterboxd.com/ana/film/paddington/");
  expect(ticket("Brazil (2014)")).toHaveTextContent(/Senator.*35mm/);
  expect(ticket("VERTIGO")).toHaveTextContent("★★★★★Dizzying");
  expect(screen.queryByRole("button", { name: /Fix/ })).toBeNull();                                    // not yours
  await userEvent.click(screen.getByRole("button", { name: "At home" }));
  expect(container.querySelectorAll(".paper-ticket")).toHaveLength(1);
});

test("every ticket has its film's poster, or its initials", async () => {
  const { container } = history({ own: true, items: [{ ...vertigo, poster_url: "https://image.tmdb.org/v.jpg" }],
                                  films: [film(1, "Paddington", { poster_url: "https://image.tmdb.org/p.jpg" }), film(2, "Night Train", { poster_url: "" })] });
  await screen.findByText("Paddington (2014)");
  expect([...container.querySelectorAll(".paper-ticket .poster-img")].map(p => p.getAttribute("src")).sort()).toEqual(["https://image.tmdb.org/p.jpg", "https://image.tmdb.org/v.jpg"]);
  expect(ticket("Night Train (2014)").querySelector(".poster-ph-initials")).toHaveTextContent("NT");
});

test("one the bot took from what you posted can have been another film", async () => {
  const form = { options: [], formats: ["35mm"], showtime_id: null, can_rename: true };
  const { saved } = history({ own: true, items: [], films: [film(1, "Paddington")] }, { "GET /api/stubs/1": form, "PUT /api/stubs/1": { ok: true } });
  await userEvent.click(await screen.findByRole("button", { name: /Fix/ }));
  const sheet = await screen.findByRole("dialog");
  await userEvent.click(await within(sheet).findByRole("button", { name: "Another film" }));
  expect(within(sheet).getByRole("button", { name: "Save" })).toBeDisabled();
  await userEvent.type(within(sheet).getByLabelText("Which film it was"), " Paddington 2 ");
  await userEvent.click(within(sheet).getByRole("button", { name: "Save" }));
  await waitFor(() => expect(saved()).toEqual([["/api/stubs/1", { title: "Paddington 2" }]]));
});

test("only films: they show even with no screenings", async () => {
  history({ own: true, items: [], films: [film(1, "Paddington", { taken_off: true })] });
  await screen.findByText("Paddington (2014)");
  expect(ticket("Paddington (2014)")).toHaveClass("missed");
  expect(ticket("Paddington (2014)")).toHaveTextContent("Taken off by a club admin");
  expect(screen.queryByRole("button", { name: /Fix/ })).toBeNull();
});

test("one we can't place asks nothing of you, but one tap settles it", async () => {
  const { saved, set } = history({ own: true, items: [], films: [film(1, "Paddington", { place: null })] }, { "PUT /api/stubs/1": { ok: true } });
  await userEvent.click(await screen.findByRole("button", { name: "At home" }));
  expect(saved()).toEqual([["/api/stubs/1", { where: "home" }]]);
  set({ own: true, items: [], films: [film(1, "Paddington")] });
});

const form = { stub_id: 1, showtime_id: null, formats: ["70mm", "35mm"], options: [] };
const AFI = { showtime_id: 31, title: "PADDINGTON", start_time: "2026-12-10T19:00:00", theatre: "AFI", format_label: "35mm" };

test("fixing where: one of our screenings that day", async () => {
  const { saved } = history({ own: true, items: [], films: [film(1, "Paddington")] },
    { "GET /api/stubs/1?day=2026-12-10": { ...form, options: [AFI] }, "PUT /api/stubs/1": { ok: true } });
  await userEvent.click(await screen.findByRole("button", { name: "Fix Paddington" }));
  const sheet = within(await screen.findByRole("dialog", { name: "Fix Paddington" }));
  await userEvent.click(sheet.getByRole("button", { name: "At a theatre" }));
  expect(await sheet.findByRole("combobox", { name: "Which screening" })).toHaveDisplayValue("AFI, 7:00 PM · 35mm");
  await userEvent.click(sheet.getByRole("button", { name: "Save" }));
  expect(saved()).toEqual([["/api/stubs/1", { seen_on: "2026-12-10", where: "31" }]]);
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});

test("fixing where: a theatre we don't list, another day", async () => {
  const { saved } = history({ own: true, items: [], films: [film(1, "Paddington")] },
    { "GET /api/stubs/1": (_, path) => ({ ...form, options: path.endsWith("12-10") ? [AFI] : [] }), "PUT /api/stubs/1": { ok: true } });
  await userEvent.click(await screen.findByRole("button", { name: "Fix Paddington" }));
  const sheet = within(await screen.findByRole("dialog"));
  await userEvent.click(sheet.getByRole("button", { name: "At a theatre" }));
  fireEvent.change(sheet.getByLabelText("The day you saw it"), { target: { value: "2026-12-09" } });
  await userEvent.type(await sheet.findByRole("textbox", { name: "Which theatre" }), "Senator");
  await userEvent.selectOptions(sheet.getByRole("combobox", { name: "Format" }), "70mm");
  await userEvent.click(sheet.getByRole("button", { name: "Save" }));
  expect(saved()).toEqual([["/api/stubs/1", { seen_on: "2026-12-09", where: "theatre", theatre: "Senator", format: "70mm" }]]);
});

test("one you didn't see leaves, and can come back", async () => {
  const all = { own: true, items: [], films: [film(1, "Paddington")] };
  const { saved, set } = history(all, { "GET /api/stubs/1": form, "PUT /api/stubs/1": body => { set(body.where === "off" ? { ...all, films: [] } : all); return { ok: true }; } });
  await userEvent.click(await screen.findByRole("button", { name: "Fix Paddington" }));
  await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "I didn't see this" }));
  await waitFor(() => expect(ticket("Paddington (2014)")).toHaveClass("missed"));
  await userEvent.click(screen.getByRole("button", { name: "Put back" }));
  await waitFor(() => expect(ticket("Paddington (2014)")).not.toHaveClass("missed"));
  expect(saved().map(([, b]) => b)).toEqual([{ where: "off" }, { where: "back" }]);
});

test("a save that fails says so, and the form stays", async () => {
  history({ own: true, items: [], films: [film(1, "Paddington")] }, { "GET /api/stubs/1": form, "PUT /api/stubs/1": reply(409, { error: "That film is on your list for that day already." }) });
  await userEvent.click(await screen.findByRole("button", { name: "Fix Paddington" }));
  const sheet = within(await screen.findByRole("dialog"));
  await userEvent.click(sheet.getByRole("button", { name: "Save" }));
  expect(await sheet.findByText("That film is on your list for that day already.")).toBeInTheDocument();
});

test("the feed: the films someone watched in a day are one card", async () => {
  const films = [1, 2, 3, 4, 5, 6].map(i => film(i, `Film ${i}`, { rating: i === 1 ? 3 : null, review: i === 1 ? "<b>Fine</b>" : "", movie_id: i === 2 ? 9 : null }));
  const calls = mockApi({ "GET /api/play": null, "GET /api/feed": { cards: [{ key: "f2:2026-12-10", type: "films", at: "2026-12-10T20:00:00Z", user: { id: 2, name: "Ana" }, films }], days: 90 } });
  renderPage(<FeedPage user={{ id: 1 }} apiBase="" groupId={1} />);
  const card = within((await screen.findByText("Film 1 (2014)")).closest("article"));
  expect(card.getByText(/watched 6 films/)).toHaveTextContent("Ana watched 6 films");
  expect(card.getByText("<b>Fine</b>")).toBeInTheDocument();                                          // words, not markup
  expect(card.getAllByRole("link", { name: /Film 2/ })[0]).toHaveAttribute("href", "/films/9");
  expect(card.queryByText("Film 5 (2014)")).toBeNull();
  await userEvent.click(card.getByRole("button", { name: "Show 2 more" }));
  expect(card.getByText("Film 6 (2014)")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Films" }));
  await waitFor(() => expect(calls.at(-1).path).toContain("type=films"));
});

test("an admin says whose Letterboxd one is", async () => {
  let names = [{ username: "cine_bo", posts: 3, last: "2026-12-10T20:00:00Z" }], cy = {};
  const calls = mockApi({
    "GET /api/groups/1/stats": { members: {} }, "GET /api/groups/club/letterboxd-names": () => names,
    "GET /api/groups/club/members": [{ id: 11, status: "active", role: "admin", user: { id: 1, name: "Adm" } },
                                     { id: 12, status: "active", role: "member", user: { id: 2, name: "Ana", letterboxd_username: "ana", letterboxd_connected: true } },
                                     { id: 13, status: "active", role: "member", user: { id: 3, name: "Bo" } }, { id: 14, status: "active", role: "member", user: { id: 4, name: "Cy", ...cy } }],
    "POST /api/groups/club/members/3/edit": () => { names = []; return {}; }, "POST /api/groups/club/members/4/edit": () => { cy = { letterboxd_username: "cy", letterboxd_connected: true }; return {}; },
  });
  renderPage(<Members group={{ id: 1, slug: "club", name: "Club" }} apiBase="" viewerId={1} role="admin" />);
  await userEvent.click(await screen.findByRole("button", { name: /^No Letterboxd yet/ }));
  const pick = await screen.findByRole("combobox", { name: "Whose Letterboxd is cine_bo?" });
  expect(within(pick).queryByRole("option", { name: "Ana" })).toBeNull();                              // has one
  await userEvent.selectOptions(pick, "Bo");
  await waitFor(() => expect(screen.queryByText("@cine_bo")).toBeNull());
  expect(calls.find(c => c.method === "POST").body).toEqual({ do: "letterboxd", username: "cine_bo" });
  expect(screen.getByRole("button", { name: /^No Letterboxd yet/ })).toHaveTextContent("2");            // Bo's and Cy's
  expect(screen.queryByRole("textbox", { name: "Adm's Letterboxd" })).toBeNull();                       // yours is in your own settings
  await userEvent.type(screen.getByRole("textbox", { name: "Cy's Letterboxd" }), "cy{Enter}");
  await waitFor(() => expect(calls.filter(c => c.method === "POST").at(-1)).toMatchObject({ path: "/api/groups/club/members/4/edit", body: { do: "letterboxd", username: "cy" } }));
});

test("a film that won its big award has the cup; one that was only nominated hasn't", () => {
  const cup = awards => {
    const { container, unmount } = renderPage(<Awards movie={{ awards }} />);
    const out = [container.querySelector(".marquee").textContent.trim(), container.querySelectorAll(".ui-icon").length];
    unmount();
    return out;
  };
  expect(cup("Won 3 Oscars. 44 wins & 27 nominations total")).toEqual(["Won 3 Oscars", 1]);
  expect(cup("Nominated for 2 Oscars. 5 wins & 9 nominations total")).toEqual(["Nominated for 2 Oscars", 0]);
});
