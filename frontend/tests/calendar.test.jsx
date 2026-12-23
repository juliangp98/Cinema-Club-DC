import { screen, waitFor } from "@testing-library/react";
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
