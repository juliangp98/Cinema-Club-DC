import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Link, useLocation } from "react-router-dom";
import Calendar from "../src/pages/Calendar";
import { mockApi, renderPage, reply } from "./support";

// Links into the calendar (Discord posts, screening notes): each one opens its
// screening or its theatre, however many you follow in one visit.

function Where() {
  const { search } = useLocation();
  return <output aria-label="address">{search}</output>;
}
const address = () => screen.getByRole("status", { name: "address" }).textContent;

test("every link opens its screening, not only the first of the visit", async () => {
  const calls = mockApi({ "GET /api/theatres": [], "GET /api/discover/calendar": { showtimes: [], total: 0, facets: null, regions: {} } });
  const asked = id => calls.filter(c => c.path.startsWith(`/api/showtimes/${id}`)).length;
  renderPage(<><Calendar user={{ id: 1, name: "Ana" }} apiBase="" groupId={null} /><Where />
    <Link to="/calendar?showtime=8">another</Link><Link to="/calendar?theatre=afi">a theatre</Link></>, { route: "/calendar?showtime=7" });
  await waitFor(() => expect(asked(7)).toBe(1));
  expect(address()).toBe("");                                             // and it's gone from the address
  await userEvent.click(screen.getByRole("link", { name: "another" }));
  await waitFor(() => expect(asked(8)).toBe(1));
  await userEvent.click(screen.getByRole("link", { name: "a theatre" }));
  await waitFor(() => expect(address()).toBe("?theatres=afi"));
});

test("a calendar that couldn't load says so, not that there are 0 films", async () => {
  mockApi({ "GET /api/theatres": [], "GET /api/discover/calendar": reply(404, {}) });
  renderPage(<Calendar user={{ id: 1, name: "Ana" }} apiBase="" groupId={null} />, { route: "/calendar" });
  expect(await screen.findByText("Couldn't load the calendar.")).toBeInTheDocument();
  expect(screen.queryByText("0 films")).toBeNull();
});

test("one row of controls: what's on shows as chips, and the sheet has every quick pick", async () => {
  mockApi({ "GET /api/theatres": [{ slug: "afi", name: "AFI Silver", short_name: "AFI" }],
            "GET /api/discover/calendar": { showtimes: [], total: 0, facets: null, regions: {} } });
  renderPage(<><Calendar user={{ id: 1, name: "Ana" }} apiBase="" groupId={null} /><Where /></>, { route: "/calendar?theatres=afi&shelf=classics" });
  const on = screen.getByRole("group", { name: "Filters on" });
  await waitFor(() => expect(within(on).getByRole("button", { name: "Remove AFI" })).toBeInTheDocument());
  const row = screen.getByRole("group", { name: "Quick filters" });          // wide screens: beside the quick ones while it's on
  expect(within(row).getByRole("button", { name: "Classics" })).toHaveAttribute("aria-pressed", "true");
  await userEvent.click(within(on).getByRole("button", { name: "Remove Classics" }));
  expect(within(row).queryByRole("button", { name: "Classics" })).toBeNull();
  expect(address()).toBe("?theatres=afi");
  await userEvent.click(screen.getByRole("button", { name: "Filters, 1 on" }));
  await userEvent.click(within(screen.getByRole("dialog", { name: "Filters" })).getByRole("button", { name: "One night only" }));
  expect(address()).toBe("?theatres=afi&shelf=one-night");
});

test("the date says where you are, and takes you back to today", async () => {
  mockApi({ "GET /api/theatres": [], "GET /api/discover/calendar": { showtimes: [], total: 0, facets: null, regions: {} } });
  renderPage(<><Calendar user={{ id: 1, name: "Ana" }} apiBase="" groupId={null} /><Where /></>, { route: "/calendar?view=agenda" });
  expect(screen.queryByRole("button", { name: /Back to today/ })).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Later" }));
  expect(address()).toMatch(/date=/);
  await userEvent.click(screen.getByRole("button", { name: /Back to today/ }));
  expect(address()).toBe("?view=agenda");
});

test("a week with nothing in it says so once", async () => {
  mockApi({ "GET /api/theatres": [], "GET /api/discover/calendar": { showtimes: [], total: 0, facets: null, regions: {} } });
  renderPage(<Calendar user={{ id: 1, name: "Ana" }} apiBase="" groupId={null} />, { route: "/calendar?view=week&rarity=rare" });
  expect(await screen.findAllByText(/Nothing matches/)).toHaveLength(1);
  expect(screen.getByRole("button", { name: "Clear filters" })).toBeInTheDocument();
});

test("who's going is a ticket stub and a number on the poster, and said with its name", async () => {
  const at = new Date(Date.now() + 2 * 864e5).toISOString();
  mockApi({ "GET /api/theatres": [], "GET /api/discover/calendar": { total: 1, facets: null, regions: {}, showtimes: [
    { id: 1, start_time: at, movie: { id: 5, title: "VERTIGO" }, theatre: { id: 1, slug: "afi", name: "AFI" }, attendees: [{ id: 2, name: "Bo" }, { id: 3, name: "Cy" }] }] } });
  renderPage(<Calendar user={{ id: 1, name: "Ana" }} apiBase="" groupId={null} />, { route: "/calendar?view=agenda" });
  const poster = await screen.findByRole("button", { name: "VERTIGO — showtimes, 2 going" });
  const pill = poster.querySelector(".cal-pill.going");
  expect(pill.textContent.trim()).toBe("2");
  expect(pill.querySelector(".ui-icon")).toBeInTheDocument();
});
