import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ClubHome from "../src/components/ClubHome";
import { mockApi, renderPage, reply } from "./support";

// The Club page's front (components/ClubHome): the next plan, the map, the
// month so far and the latest films, and the month's card.

const ANA = { id: 1, name: "Ana", avatar_color: "#5fa392" }, BO = { id: 2, name: "Bo", avatar_color: "#8fb3e8" };
const plan = { showtime_id: 9, start_time: "2099-01-09T19:00:00", tonight: true, movie: { id: 5, title: "Vertigo", poster_url: null },
  theatre: { slug: "afi", name: "AFI Silver", color: "#c33" }, format_label: "70mm", going: [ANA], you: null };
const HOME = { tonight: plan, wanted: { movie: { id: 6, title: "Playtime" }, wanters: 3 },
  map: { city: "dc", size: [1760, 1428], year: 2099, years: [2099, 2098], takes: 3, people: { 1: ANA, 2: BO }, taken: { theatre: "afi", by: 1, from: 2 },
         theatres: [{ slug: "afi", name: "AFI Silver", label: "AFI Silver", x: 800, y: 300, off: null, side: "right", visits: 7, going: [[1, 4], [2, 3]], key: 1, films: 3, tonight: 1, mix: [], r: { who: 40, plays: 40, tonight: 40 } }] },
  month: { period: "2099-01", title: "January", year: 2099, club: "Club", films: 5, together: 2, people: [{ user: ANA, films: 4 }, { user: BO, films: 1 }],
           lines: [["Most films", "Ana"], ["Oldest", "Sunrise, 1927"]] },
  latest: [{ key: "s1", title: "Playtime", year: 1967, poster_url: null, at: "2099-01-08T19:00:00", theatre: "Suns", theatre_slug: "suns", theatre_color: "#3c3", place: null, format_label: null, people: [ANA, BO] }] };
const group = { id: 1, slug: "club", name: "Club" };
const front = (home = {}, routes = {}, props = {}) => {
  const openShowtime = vi.fn();
  const calls = mockApi({ "GET /api/groups/1/home": { ...HOME, ...home }, ...routes });
  renderPage(<ClubHome group={group} apiBase="" user={BO} canParticipate openShowtime={openShowtime} {...props} />);
  return { calls, openShowtime };
};

test("the front: tonight, the map's news, the month and the latest films", async () => {
  const { openShowtime } = front();
  await userEvent.click(await screen.findByRole("button", { name: "Vertigo" }));
  expect(openShowtime).toHaveBeenCalledWith(9);
  expect(screen.getByText("Tonight at 7 PM")).toBeInTheDocument();
  expect(screen.getByText("AFI Silver, 70mm")).toBeInTheDocument();
  expect(screen.getByText("Ana is going")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: /Our theatres/ })).toHaveTextContent("Ana just took AFI Silver from you");
  const bars = screen.getByRole("list", { name: "Viewings in January" });
  expect(within(bars).getAllByRole("listitem").map(li => li.textContent)).toEqual(["Ana4 viewings", "Bo1 viewing"]);
  expect([...document.querySelectorAll(".club-facts div")].map(d => d.textContent)).toEqual(["Films5, 2 together", "OldestSunrise, 1927", "Most wantedPlaytime, on 3 watchlists"]);
  expect(screen.getByText("You and Ana")).toBeInTheDocument();                                    // the latest stub
});

test("what stood out this month, on a ticket each", async () => {
  const night = { name: "biggest_night:club:2099-01", text: "Five of you were at Vertigo on January 9.", number: "5", unit: "of you", picture: { poster: null, icon: "users" }, film: { id: 3, title: "Vertigo" }, share: "x" };
  front({ month: { ...HOME.month, tidbits: [night] } });
  const list = await screen.findByRole("list", { name: "What stood out" });
  expect(within(list).getByText(night.text)).toBeInTheDocument();
  expect(within(list).getByRole("link", { name: "Vertigo" })).toHaveAttribute("href", "/films/3");
});

test("I'm in: saved, and the ticket opens only when there's something to ask", async () => {
  const { calls, openShowtime } = front({}, { "POST /api/rsvp": { id: 9 } });
  await userEvent.click(await screen.findByRole("button", { name: "I'm in" }));
  expect(calls.find(c => c.method === "POST").body).toEqual({ showtime_id: 9, status: "going", group_id: 1 });
  expect(openShowtime).not.toHaveBeenCalled();
  expect(await screen.findByRole("button", { name: "You're in" })).toBeInTheDocument();          // before the page has caught up
  document.body.innerHTML = "";
  const answer = { id: 9, attendance_prompt: true };
  const again = front({}, { "POST /api/rsvp": answer });
  await userEvent.click(await screen.findByRole("button", { name: "I'm in" }));
  await waitFor(() => expect(again.openShowtime).toHaveBeenCalledWith(answer));
});

test("I'm in that didn't save says so; already in opens the ticket; guests can't", async () => {
  front({}, { "POST /api/rsvp": reply(500, {}) });
  await userEvent.click(await screen.findByRole("button", { name: "I'm in" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't save your RSVP");
  document.body.innerHTML = "";
  const { openShowtime } = front({ tonight: { ...plan, tonight: false, going: [BO], you: "going" } });
  expect(await screen.findByText("Friday at 7 PM")).toBeInTheDocument();
  expect(screen.getByText("You are going")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "You're in" }));
  expect(openShowtime).toHaveBeenCalledWith(9);
  document.body.innerHTML = "";
  front({}, {}, { canParticipate: false });
  await screen.findByText("Ana is going");
  expect(screen.queryByRole("button", { name: "I'm in" })).toBeNull();
});

test("early in January the map's numbers are last year's, and say so", async () => {
  front({ map: { ...HOME.map, year: 2098, taken: null } });
  expect(await screen.findByRole("link", { name: /Our theatres/ })).toHaveTextContent("7 visits in 2098");
});

test("a new club: nothing planned, nobody out, no films", async () => {
  front({ tonight: null, wanted: null, latest: [], month: { ...HOME.month, films: 0, together: 0, people: [], lines: [] },
          map: { ...HOME.map, taken: null, theatres: [{ ...HOME.map.theatres[0], visits: 0, key: null, going: [] }] } });
  expect(await screen.findByText("Nothing planned")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "See what's on" })).toHaveAttribute("href", "/browse?when=week");
  expect(screen.getByText("Nobody's been out yet this year")).toBeInTheDocument();
  expect(screen.getByText("None yet")).toBeInTheDocument();
  expect(screen.getByText(/No films yet/)).toBeInTheDocument();
});

test("the card: this month's picture, another's, a year's, and a month with nothing", async () => {
  const recap = { ...HOME.month };
  front({}, { "GET /api/groups/1/recap?period=2099-01": recap, "GET /api/groups/1/recap?period=2099": { ...recap, period: "2099", title: "2099", films: 40, since: "March" },
              "GET /api/groups/1/recap?period=2098-12": { ...recap, films: 0 } });
  await userEvent.click(await screen.findByRole("button", { name: "See the card" }));
  const sheet = screen.getByRole("dialog", { name: "The club's card" });
  const card = await within(sheet).findByRole("img");
  expect(card).toHaveAttribute("src", "/api/groups/1/recap.png?period=2099-01");
  expect(card).toHaveAccessibleName("January, Club: 5 films, 2 together. Ana 4. Bo 1. Most films: Ana. Oldest: Sunrise, 1927.");
  expect(within(sheet).getByRole("link", { name: "Save the picture" })).toHaveAttribute("download", "club-2099-01.png");
  const which = within(sheet).getByRole("combobox", { name: "Which month or year" });
  expect(within(which).getAllByRole("option").map(o => o.textContent).filter(t => /^All|^Jan|December/.test(t))).toEqual(["January", "December 2098", "All of 2099", "All of 2098"]);
  await userEvent.selectOptions(which, "2099");
  expect(await within(sheet).findByRole("img", { name: /^2099, Club: 40 films since March, 2 together/ })).toHaveAttribute("src", "/api/groups/1/recap.png?period=2099");
  expect(within(sheet).queryByRole("list")).toBeNull();                                            // nobody's year has anything to say yet
  await userEvent.selectOptions(which, "2098-12");
  expect(await within(sheet).findByText("Nobody saw anything the club knows about then.")).toBeInTheDocument();
});

test("a year has what's on its card in words, and a line for everyone", async () => {
  const everyone = [{ user: ANA, line: "Went back to see Heat again", film: { id: 7, title: "Heat", poster: "/heat.jpg" } }, { user: BO, line: "Two films", film: null },
                    { user: { id: 3, name: "Cy" }, line: "7h 19m of Satantango in one sitting", film: { id: null, title: "Satantango", poster: null } }];
  const year = { ...HOME.month, title: "2099", period: "2099", lines: [["Most films", "Ana, 40"], ["Pair of the year", "Ana and Bo, 9 films together"]], everyone };
  front({}, { "GET /api/groups/1/recap?period=2099-01": HOME.month, "GET /api/groups/1/recap?period=2099": year, "GET /api/groups/1/recap?period=2098": { ...year, title: "2098", period: "2098" } });
  await userEvent.click(await screen.findByRole("button", { name: "See the card" }));
  const sheet = screen.getByRole("dialog", { name: "The club's card" });
  await within(sheet).findByRole("img");
  expect(within(sheet).queryByText("A line for everyone")).toBeNull();                             // a month has only its picture
  const which = within(sheet).getByRole("combobox", { name: "Which month or year" });
  await userEvent.selectOptions(which, "2099");
  expect(await within(sheet).findByRole("heading", { name: "2099 so far" })).toBeInTheDocument();
  expect([...sheet.querySelectorAll(".club-facts div")].map(d => d.textContent)).toEqual(["Most filmsAna, 40", "Pair of the yearAna and Bo, 9 films together"]);
  const rows = within(within(sheet).getByRole("list")).getAllByRole("listitem");
  expect(rows.map(r => r.querySelector("p").textContent)).toEqual(["AnaWent back to see Heat again", "BoTwo films", "Cy7h 19m of Satantango in one sitting"]);
  expect(within(rows[0]).getByRole("link", { name: "Ana" })).toHaveAttribute("href", "/people/1");
  expect(within(rows[0]).getByRole("link", { name: "Heat" })).toHaveAttribute("href", "/films/7");
  expect(within(rows[2]).queryByRole("link", { name: "Satantango" })).toBeNull();                  // one we don't list has no page
  await userEvent.selectOptions(which, "2098");
  expect(await within(sheet).findByRole("heading", { name: "2098" })).toBeInTheDocument();           // over
});
