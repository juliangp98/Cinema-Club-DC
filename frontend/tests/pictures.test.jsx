import { render, screen, waitFor } from "@testing-library/react";
import { pictureAt } from "../src/ui/pictures";
import Poster from "../src/ui/Poster";
import { AnswerPic } from "../src/ui/AnswerCard";
import Calendar from "../src/pages/Calendar";
import { useActivity, ActivityBell } from "../src/shell/Activity";
import { mockApi, renderPage } from "./support";

// Loading only what's shown: posters at the size of their slot, a light
// calendar put back together, and a bell that asks for a number.

const T = "https://image.tmdb.org/t/p/";

test("a TMDB picture comes with every width of it, and how wide it's shown", () => {
  const p = pictureAt(`${T}w500/abc.jpg`, 44);
  expect(p.src).toBe(`${T}w500/abc.jpg`);
  expect(p.sizes).toBe("44px");
  expect(p.srcSet).toContain(`${T}w92/abc.jpg 92w`);
  expect(p.srcSet).toContain(`${T}w780/abc.jpg 780w`);
  expect(pictureAt(`${T}w185/face.jpg`, 50).srcSet).toContain("h632/face.jpg 421w");
  expect(pictureAt(`${T}w1280/scene.jpg`, "100vw").sizes).toBe("100vw");
});

test("any other picture is left as it is", () => {
  expect(pictureAt("https://m.media-amazon.com/x.jpg", 44)).toEqual({ src: "https://m.media-amazon.com/x.jpg" });
  expect(pictureAt(null, 44).src).toBeNull();
});

test("posters say how wide they are", () => {
  render(<><Poster movie={{ title: "A", poster_url: `${T}w500/a.jpg` }} wide={46} alt="A" />
    <AnswerPic option={{ text: "B", extra: { poster_url: `${T}w342/b.jpg` } }} /></>);
  expect(screen.getByAltText("A").sizes).toBe("46px");
  expect(document.querySelector(".answer-pic img").sizes).toBe("50px");
});

test("the calendar puts each showing's film and theatre back", async () => {
  const at = new Date(); at.setHours(23, 30, 0, 0);
  const iso = new Date(at - at.getTimezoneOffset() * 6e4).toISOString().slice(0, 19);
  mockApi({ "GET /api/theatres": [], "GET /api/discover/calendar": {
    showtimes: [{ id: 1, movie_id: 5, theatre_id: 2, start_time: iso, starts_at: iso }], total: 1, facets: null, regions: {}, announced: [],
    movies: { 5: { id: 5, title: "VERTIGO" } }, theatres: { 2: { id: 2, slug: "afi", name: "AFI Silver", short_name: "AFI", color: "#c33" } } } });
  renderPage(<Calendar user={{ id: 1, name: "Ana" }} apiBase="" groupId={null} />, { route: "/calendar" });
  expect((await screen.findAllByText("VERTIGO")).length).toBeGreaterThan(0);
  expect(screen.getAllByText(/AFI/).length).toBeGreaterThan(0);
});

function Bell({ groupId = 1 }) {
  const a = useActivity({ apiBase: "", groupId, user: ME });
  return <ActivityBell unread={a.unread} onOpen={a.open} />;
}
const ME = { id: 1, name: "Ana" };

test("the bell asks how many, and never loads the Feed", async () => {
  localStorage.setItem("cinemaclub_activity_seen_1", "2026-12-20T00:00:00.000Z");
  const calls = mockApi({ "GET /api/notifications": { unread: 1 }, "GET /api/feed/unread": { unread: 3 } });
  render(<Bell />);
  expect(await screen.findByRole("button", { name: "Notifications, 4 new" })).toBeInTheDocument();
  expect(calls.find(c => c.path.startsWith("/api/feed")).path).toBe("/api/feed/unread?group_id=1&since=2026-12-20T00%3A00%3A00.000Z");
  expect(calls.filter(c => c.path.startsWith("/api/feed")).every(c => c.path.startsWith("/api/feed/unread"))).toBe(true);
  localStorage.clear();
});

test("a first visit counts from now", async () => {
  localStorage.clear();
  const calls = mockApi({ "GET /api/notifications": { unread: 0 } });
  render(<Bell />);
  await waitFor(() => expect(localStorage.getItem("cinemaclub_activity_seen_1")).toBeTruthy());
  expect(calls.some(c => c.path.startsWith("/api/feed"))).toBe(false);
  localStorage.clear();
});
