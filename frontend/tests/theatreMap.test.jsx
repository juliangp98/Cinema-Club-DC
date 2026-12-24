import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useLocation } from "react-router-dom";
import ClubTabs, { DiscoverTabs } from "../src/components/SectionTabs";
import { TheatresPage } from "../src/pages/Theatres";
import TheatreMap, { MixBar } from "../src/ui/TheatreMap";
import { count, inWords, people } from "../src/names";
import { mockApi, renderPage, reply } from "./support";

// The map of theatres (ui/TheatreMap), the Theatres page around it, and the
// row of pages at the top of Discover and Club.

const ANA = { id: 1, name: "Ana", avatar_color: "#5fa392" }, BO = { id: 2, name: "Bo", avatar_color: "#8fb3e8" };
const spot = (slug, name, extra = {}) => ({ slug, name, label: name, x: 800, y: 500, off: null, side: "right", films: 12, tonight: 0, visits: 0,
  going: [], key: null, r: { who: 40, plays: 50, tonight: 20 }, mix: [{ kind: "repertory", share: 80 }, { kind: "big", share: 20 }], ...extra });
const MAP = { city: "dc", size: [1760, 1428], year: 2099, years: [2099, 2098], takes: 3, people: { 1: ANA, 2: BO }, taken: null, theatres: [
  spot("afi", "AFI Silver", { visits: 8, key: 1, going: [[1, 5], [2, 3]], tonight: 2 }),
  spot("suns", "Suns", { visits: 2, going: [[2, 2]] }),
  spot("new", "Newhouse", { mix: [], films: 0 }),
  spot("far", "Far Away", { off: "left", x: 0, visits: 1, going: [[1, 1]] }),
] };

test("each view says what its bubbles mean, and a tap picks a theatre", async () => {
  const onPick = vi.fn();
  const { rerender } = renderPage(<TheatreMap map={MAP} selected="afi" onPick={onPick} />);
  expect(screen.getByRole("button", { name: "AFI Silver: 8 visits, Ana has the key" })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByRole("button", { name: "Suns: 2 visits, nobody has the key" })).toHaveTextContent("2");
  expect(screen.getByRole("button", { name: "Newhouse: no visits yet" })).toBeInTheDocument();
  expect(within(screen.getByRole("list")).getAllByRole("listitem").map(li => li.textContent)).toEqual(["Ana", "No key yet"]);
  await userEvent.click(screen.getByRole("button", { name: "← Far Away, 1 visit" }));             // off the edge
  expect(onPick).toHaveBeenCalledWith("far");
  rerender(<TheatreMap map={MAP} view="plays" onPick={onPick} />);
  expect(screen.getByRole("button", { name: "AFI Silver: 12 films, mostly repertory" })).toHaveClass("repertory");
  expect(screen.getByRole("button", { name: "Newhouse: nothing listed" })).toHaveClass("none");
  rerender(<TheatreMap map={{ ...MAP, theatres: [spot("odd", "Odd", { mix: [], films: 2 })] }} view="plays" onPick={onPick} />);
  expect(screen.getByRole("button", { name: "Odd: 2 films" })).toHaveTextContent("2");             // films of no known year
  rerender(<TheatreMap map={MAP} view="tonight" onPick={onPick} />);
  expect(screen.getByRole("button", { name: "AFI Silver: 2 showings left tonight" })).toHaveClass("lit");
  expect(screen.getByRole("button", { name: "Suns: nothing left tonight" })).toHaveClass("none");
});

test("it centers on the theatre you picked, again when the screen turns, and otherwise stays where you dragged it", () => {
  const { rerender } = renderPage(<TheatreMap map={MAP} selected="afi" onPick={() => {}} />);
  const box = document.querySelector(".tmap-pan"), wide = (el, n) => Object.defineProperty(el, "clientWidth", { value: n, configurable: true });
  wide(document.querySelector(".tmap-sheet"), 880), wide(box, 300);
  fireEvent(window, new Event("resize"));
  expect(box.scrollLeft).toBe(250);                                                               // 800/1760 of 880, less half of 300
  box.scrollLeft = 10;
  fireEvent(window, new Event("resize"));                                                         // only taller: a phone's address bar
  rerender(<TheatreMap map={MAP} view="plays" selected="afi" onPick={() => {}} />);
  expect(box.scrollLeft).toBe(10);
});

test("a strip has nothing to press; a city with no places says so", () => {
  const { unmount } = renderPage(<TheatreMap map={MAP} />);
  expect(screen.queryByRole("button")).toBeNull();
  expect(document.querySelectorAll(".tmap-pin")).toHaveLength(3);
  unmount();
  renderPage(<TheatreMap map={{ ...MAP, size: null, theatres: [] }} onPick={() => {}} />);
  expect(screen.getByText(/there's no map/)).toBeInTheDocument();
});

test("MixBar: each kind and its share", () => {
  renderPage(<MixBar mix={MAP.theatres[0].mix} />);
  expect(screen.getAllByRole("listitem").map(li => li.textContent)).toEqual(["Repertory 80%", "Big releases 20%"]);
});

test("names: you first, then the rest as a number", () => {
  expect(people([ANA, BO], 2)).toBe("you and Ana");
  expect(people([ANA], 2)).toBe("Ana");
  expect(people([ANA, BO, { id: 3, name: "Cy" }, { id: 4, name: "Di" }], 9, { most: 3 })).toBe("Ana, Bo and 2 more");
  expect([count(1, "film"), count(2, "film"), inWords(3), inWords(12)]).toEqual(["1 film", "2 films", "three", "12"]);
});

const overview = ["afi", "suns"].map(slug => ({ slug, name: `${slug} page`, color: "#c33", region: "DC", address: "", city: "dc",
  preview: { posters: [], rare: 0, formats: [], tonight: 0, film_count: 3, next: null } }));
function Where() { const { pathname, search } = useLocation(); return <output aria-label="address">{pathname + search}</output>; }
const address = () => screen.getByRole("status", { name: "address" }).textContent;
const clubShell = { user: { id: 2, name: "Bo" }, group: { id: 1, theatres: ["afi", "suns"] }, groupId: 1, role: "member" };

test("the Theatres page in a club: who goes, the keys, and what you picked is in the address", async () => {
  const calls = mockApi({ "GET /api/theatres-overview": overview, "GET /api/for-you/theatres": {}, "GET /api/groups/1/map": (_, path) =>
    (path.includes("year=2098") ? { ...MAP, year: 2098 } : MAP) });
  renderPage(<><TheatresPage apiBase="" groupId={1} /><Where /></>, { shell: clubShell, route: "/theatres" });
  const card = await screen.findByRole("complementary", { name: "The theatre you picked" });
  expect(card).toHaveTextContent("AFI Silver8 club visits this year");                            // the busiest, to start
  expect(card).toHaveTextContent("Ana holds the keys5 visits, two more than you");
  expect(within(card).getByRole("link", { name: "See 2 showings tonight" })).toHaveAttribute("href", "/browse?when=tonight&theatres=afi");
  await userEvent.click(screen.getByRole("button", { name: /^Suns:/ }));
  expect(card).toHaveTextContent("Nobody holds the keys yet. Three visits gets them.");
  expect(within(card).getByRole("link", { name: "See what's coming" })).toHaveAttribute("href", "/theatres/suns");
  await userEvent.click(screen.getByRole("button", { name: "Tonight" }));
  expect(address()).toBe("/theatres?at=suns&view=tonight");
  await userEvent.selectOptions(screen.getByRole("combobox", { name: "Year" }), "2098");
  expect(await screen.findByText("Who held the keys")).toBeInTheDocument();
  expect(card).toHaveTextContent("Nobody held the keys.");
  expect(calls.map(c => c.path)).toContain("/api/groups/1/map?year=2098");
});

test("the Theatres page for visitors: what plays and tonight, nobody's visits", async () => {
  const { people: _, ...open } = MAP;
  mockApi({ "GET /api/theatres-overview": overview, "GET /api/theatres-map": { ...open, theatres: MAP.theatres.map(({ visits, key, going, ...t }) => t) } });
  renderPage(<TheatresPage apiBase="" />, { shell: { user: null }, route: "/theatres?view=who" });
  const views = await screen.findByRole("group", { name: "Show on the map" });
  expect(within(views).getAllByRole("button").map(b => b.textContent)).toEqual(["What plays", "Tonight"]);
  expect(await screen.findByRole("button", { name: "AFI Silver: 12 films, mostly repertory" })).toBeInTheDocument();
  expect(screen.queryByText(/visit|keys/)).toBeNull();
  expect(screen.queryByRole("navigation", { name: "Club" })).toBeNull();
});

test("a year that won't load says so, and changing city keeps the year", async () => {
  const cities = [{ slug: "dc", name: "DC", short: "DC" }, { slug: "nyc", name: "New York", short: "NYC" }];
  mockApi({ "GET /api/theatres-overview": [...overview, { ...overview[0], slug: "ny", name: "ny page", city: "nyc" }], "GET /api/for-you/theatres": {},
    "GET /api/groups/1/map": (_, path) => (path.includes("2098") && !path.includes("nyc") ? reply(500, {}) : MAP) });
  renderPage(<><TheatresPage apiBase="" groupId={1} /><Where /></>, { route: "/theatres?at=suns&view=plays",
    shell: { ...clubShell, group: { id: 1, theatres: ["afi", "ny"] }, cities, city: "dc" } });
  await userEvent.selectOptions(await screen.findByRole("combobox", { name: "Year" }), "2098");
  expect(await screen.findByText("Couldn't load 2098's map.", {}, { timeout: 5000 })).toBeInTheDocument();
  await userEvent.selectOptions(screen.getByRole("combobox", { name: "City" }), "nyc");
  expect(address()).toBe("/theatres?view=plays&year=2098&city=nyc");
  await waitFor(() => expect(screen.queryByText("Couldn't load 2098's map.")).toBeNull());
});

test("the row of pages is there while the theatres load, and when they don't", async () => {
  mockApi({ "GET /api/theatres-overview": reply(500, {}), "GET /api/for-you/theatres": {}, "GET /api/groups/1/map": MAP });
  renderPage(<TheatresPage apiBase="" groupId={1} />, { shell: clubShell, route: "/theatres" });
  expect(screen.getByRole("navigation", { name: "Club" })).toBeInTheDocument();
  expect(await screen.findByText("Couldn't load the theatres.", {}, { timeout: 5000 })).toBeInTheDocument();
  expect(screen.getByRole("navigation", { name: "Club" })).toBeInTheDocument();
});

test("a map that won't load leaves the theatres", async () => {
  mockApi({ "GET /api/theatres-overview": overview, "GET /api/theatres-map": undefined });
  renderPage(<TheatresPage apiBase="" />, { shell: { user: null } });
  expect(await screen.findByText("afi page")).toBeInTheDocument();
  expect(await screen.findByText(/Couldn't load the map/, {}, { timeout: 5000 })).toBeInTheDocument();
});

describe("a section's row of pages", () => {
  const row = (ui, route, shell) => {
    const { unmount } = renderPage(ui, { route, shell });
    const links = screen.queryAllByRole("link").map(a => a.textContent + (a.getAttribute("aria-current") ? "*" : ""));
    unmount();
    return links;
  };
  test("Club: Settings for those who run it, and the one you're on marked", async () => {
    expect(row(<ClubTabs />, "/club", clubShell)).toEqual(["Home*", "Feed", "Members", "Leaderboard", "Theatres"]);
    expect(row(<ClubTabs />, "/club?tab=members", clubShell)).toEqual(["Home", "Feed", "Members*", "Leaderboard", "Theatres"]);
    expect(row(<ClubTabs />, "/club?tab=settings", clubShell)[0]).toBe("Home*");                 // not theirs to open
    expect(row(<ClubTabs />, "/theatres", { ...clubShell, role: "organizer" })).toEqual(["Home", "Feed", "Members", "Leaderboard", "Theatres*", "Settings"]);
  });
  test("Discover; and nothing for visitors, guests or anyone without a club", async () => {
    expect(row(<DiscoverTabs />, "/calendar", clubShell)).toEqual(["Discover", "Calendar*", "Browse"]);
    for (const shell of [{ user: null }, { ...clubShell, group: null }, { ...clubShell, user: { id: 2, is_guest: true } }]) {
      expect(row(<><DiscoverTabs /><ClubTabs /></>, "/", shell)).toEqual([]);
    }
    await waitFor(() => expect(screen.queryByRole("navigation")).toBeNull());
  });
});
