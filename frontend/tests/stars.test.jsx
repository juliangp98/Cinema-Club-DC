import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import ClubBoard from "../src/components/ClubBoard";
import StarGaps from "../src/components/StarGaps";
import FilmPage from "../src/pages/FilmPage";
import { mockApi, renderPage, reply } from "./support";

// Somebody's stars next to everyone's (components/StarGaps), and the club's own ranking of films (components/FilmRanks).

const side = (key, extra = {}) => ({ key, label: key === "club" ? "The rest of the club" : "Audiences", text: `You rate films about half a star lower than ${key === "club" ? "the rest of the club" : "audiences"}.`,
  counted: "Lower on 2 of 3 films, higher on 1.", films: 3, lower: 2, same: 0, higher: 1, way: "lower", by: "−½", ...extra });
const film = (title, stars, club, audience, extra = {}) => ({ id: 5, title, year: 1995, poster_url: null, stars, club, of: club == null ? 0 : 3, audience,
  gaps: { club: club == null ? null : Math.round((stars - club) * 10) / 10, audience: audience == null ? null : Math.round((stars - audience) * 10) / 10 }, ...extra });
const FILMS = [film("Heat", 4.5, 4, 4.1), film("Ran", 1, 4, 4.3, { id: null }), film("Ikiru", 3, 3.5, null)];
const gaps = (data, props = {}) => {
  const calls = mockApi({ "GET /api/users/2/stars": data });
  renderPage(<StarGaps userId={2} me={2} name="Ana" apiBase="" groupId={7} {...props} />);
  return calls;
};
const rows = () => within(screen.getByRole("table")).getAllByRole("row").slice(1).map(r => [...r.cells].map(c => (c.querySelector(".film-cell-in > span:last-child") || c).textContent));

test("which way you lean, in words and in a bar, next to each side", async () => {
  gaps({ own: true, sides: [side("club"), side("audience")], films: [] });
  expect(await screen.findByText("You rate films about half a star lower than the rest of the club.")).toBeInTheDocument();
  expect(screen.getByText("Your stars next to everyone's")).toBeInTheDocument();
  expect(screen.getAllByRole("img", { name: "Lower on 2 of 3 films, higher on 1." })).toHaveLength(2);
});

test("film by film: the furthest apart first, and by any column, both ways", async () => {
  const calls = gaps({ own: true, sides: [side("club"), side("audience")], films: FILMS });
  await userEvent.click(await screen.findByRole("button", { name: "Film by film" }));
  await screen.findByRole("table");
  expect(calls.at(-1).path).toBe("/api/users/2/stars?group_id=7&films=1");
  expect(rows()).toEqual([["Ran 1995", "1.0", "4.0", "−3.0"], ["Heat 1995", "4.5", "4.0", "+0.5"], ["Ikiru 1995", "3.0", "3.5", "−0.5"]]);
  expect(screen.getByRole("link", { name: /Heat/ })).toHaveAttribute("href", "/films/5");
  expect(screen.queryByRole("link", { name: /Ran/ })).toBeNull();                        // it isn't in our listings
  await userEvent.click(screen.getByRole("button", { name: "Gap" }));
  expect(rows().map(r => r[3])).toEqual(["+0.5", "−0.5", "−3.0"]);
  await userEvent.click(screen.getByRole("button", { name: "Gap ↓" }));
  expect(rows().map(r => r[3])).toEqual(["−3.0", "−0.5", "+0.5"]);
  expect(screen.getByRole("columnheader", { name: "Gap ↑" })).toHaveAttribute("aria-sort", "ascending");
  await userEvent.click(screen.getByRole("button", { name: "Audiences" }));
  expect(rows().map(r => r[0])).toEqual(["Ran 1995", "Heat 1995"]);                      // Ikiru has no score
});

test("a member's says whose", async () => {
  gaps({ own: false, sides: [side("club", { text: "Ana rates films about half a star lower than the rest of the club." })], films: FILMS }, { me: 1 });
  await userEvent.click(await screen.findByRole("button", { name: "Film by film" }));
  expect(await screen.findByRole("dialog", { name: "Ana's stars next to everyone's" })).toBeInTheDocument();
  expect(await screen.findByRole("columnheader", { name: "Theirs" })).toBeInTheDocument();
  expect(screen.queryByRole("group", { name: "Next to" })).toBeNull();                   // only one side to it
});

test("nothing until there's something to say", async () => {
  gaps({ own: true, sides: [], films: [] });
  await new Promise(r => setTimeout(r, 30));
  expect(screen.queryByText(/next to everyone's/)).toBeNull();
});

// ─── The club's films, ranked ────────────────────────────────────────────────

const ranked = (place, title, average, of, yours, id = place) => ({ place, id, title, year: 1995, poster_url: null, average, of, yours });
const top = { name: "top_films:club:all", text: "The club's top five of the 41 films it has rated: Heat, Ran, Ikiru, Alien and Cats.", number: "41", unit: "films rated", picture: { poster: null, icon: "records" }, film: { id: 1, title: "Heat" } };
const board = (ranking, route = "/club?tab=leaderboard&of=films") => {
  const calls = mockApi({ "GET /api/groups/7/ranking": ranking, "GET /api/groups/7/leaderboard": { period: "month", rows: [], superlatives: [] } });
  renderPage(<ClubBoard group={{ id: 7, slug: "club" }} apiBase="" viewerId={2} />, { route });
  return calls;
};

test("the leaderboard has films, with their place, the average, how many and yours", async () => {
  board({ total: 2, films: [ranked(1, "Heat", 4.5, 3, 5), ranked(2, "Ran", 5, 1, null, null)], top: { ...top, share: top, post: null } });
  await screen.findByRole("table", { name: "Every film the club has rated" });
  expect(rows()).toEqual([["1", "Heat 1995", "4.5", "3", "5.0"], ["2", "Ran 1995", "5.0", "1", "–"]]);
  expect(screen.getByText(top.text)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /^Share: The club's top five/ })).toBeInTheDocument();
});

test("members first, films a tap away; and what to do when nobody's rated any", async () => {
  const calls = board({ total: 0, films: [], top: null }, "/club?tab=leaderboard");
  await screen.findByRole("group", { name: "Leaderboard period" });
  expect(calls.some(c => c.path.includes("ranking"))).toBe(false);
  await userEvent.click(screen.getByRole("button", { name: "Films" }));
  expect(await screen.findByText(/Nobody has rated a film yet/)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "connect yours" })).toHaveAttribute("href", "/me?tab=settings&page=letterboxd");
});

test("a long list, fifty at a time", async () => {
  board({ total: 60, films: Array.from({ length: 60 }, (_, i) => ranked(i + 1, `Film ${i}`, 4, 2, null)), top: null });
  await screen.findByRole("table");
  expect(rows()).toHaveLength(50);
  await userEvent.click(screen.getByRole("button", { name: "Show more" }));
  expect(rows()).toHaveLength(60);
});

// ─── One film's page ─────────────────────────────────────────────────────────

const movie = { id: 5, title: "Heat", release_year: "1995", genres: "", cast: [], crew: [], ratings: [] };
const page = (stars, detail = {}, groupId = 7) => {
  const calls = mockApi({ "GET /api/films/5": { movie, showtimes: [], club: groupId ? { wanters: [], going: [], seen: [] } : null, viewer_wants: false, your_stars: [], rare: null, announced: [], ...detail }, "GET /api/films/5/stars": stars });
  renderPage(<Routes><Route path="/films/:id" element={<FilmPage user={{ id: 2, name: "Ana" }} apiBase="" groupId={groupId} />} /></Routes>, { route: "/films/5" });
  return calls;
};

test("a film's page: what the club gave it, its place, and yours next to theirs", async () => {
  page({ rank: { place: 3, total: 41, average: 4.3, of: 5 }, stat: { ...top, name: "film_rank:club:t949", text: "Heat is number 3 of the 41 films the club has rated.", share: top, post: null },
         next_to: [{ key: "club", text: "About half a star higher than the rest of the club", theirs: 4.1, of: 4 }, { key: "audience", text: "About the same as audiences", theirs: 4, of: null }] }, { your_stars: [4.5] });
  expect(await screen.findByRole("link", { name: "number 3 of 41" })).toHaveAttribute("href", "/club?tab=leaderboard&of=films");
  expect(screen.getByText("4.3").parentElement).toHaveTextContent("4.3 from 5 of you, number 3 of 41");
  expect(screen.getByText("About half a star higher than the rest of the club (4.1, from 4 of you)")).toBeInTheDocument();
  expect(screen.getByText("About the same as audiences (4.0)")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /^Share: Heat is number 3/ })).toBeInTheDocument();
});

test("nothing about the club's stars when it hasn't rated it, can't be reached, or there's no club", async () => {
  page({ rank: null, stat: null, next_to: [] });
  await screen.findByRole("heading", { name: "Heat" });
  expect(screen.queryByText("The club's stars")).toBeNull();
  document.body.innerHTML = "";
  page(reply(500, {}));
  await screen.findByRole("heading", { name: "Heat" });
  expect(screen.queryByText("The club's stars")).toBeNull();
  document.body.innerHTML = "";
  const calls = page({}, {}, null);
  await screen.findByRole("heading", { name: "Heat" });
  expect(calls.some(c => c.path.includes("/stars"))).toBe(false);
});
