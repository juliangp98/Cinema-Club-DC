import { readdirSync, readFileSync, statSync } from "fs";
import { join } from "path";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import AttendancePrompt from "../src/components/AttendancePrompt";
import Stubs from "../src/components/Stubs";
import PollDetailPage from "../src/pages/PollDetailPage";
import { POP_FOR, PopHost, RollUp, popUp } from "../src/ui/motion";
import TheatreMap from "../src/ui/TheatreMap";
import { mockApi, renderPage } from "./support";

// What moves (ui/motion.jsx): only something that just happened, once, on the
// site's three timings. What it says is on the page whether or not it moves.

const files = dir => readdirSync(dir).flatMap(f => { const p = join(dir, f); return statSync(p).isDirectory() ? files(p) : [p]; });
const css = files(join(__dirname, "../src")).filter(p => p.endsWith(".css")).map(p => readFileSync(p, "utf8").replace(/\/\*[\s\S]*?\*\//g, "")).join("\n");

test("everything moves on the three timings; only these keep their own", () => {
  const own = ["flicker", "reel-spin", "search-pulse", "arrive-glow", "pick-pulse", "tmap-taken", "bar-called"];       // loops, and glows that fade
  const lines = [...css.matchAll(/(?:^|[\s;{])((?:animation|transition):[^;}]+)/g)].map(m => m[1]).filter(l => !own.some(name => l.includes(name)));
  expect(lines.length).toBeGreaterThan(30);
  // A length of its own; a delay after a timing is fine.
  expect(lines.filter(l => l.split(/,(?![^(]*\))/).some(part => !/var\(--(quick|move|slow)\)/.test(part) && /(?<![\w-])\d*\.?\d+m?s\b/.test(part)))).toEqual([]);
  for (const t of ["--quick: 0.15s", "--move: 0.24s", "--slow: 0.45s"]) expect(css).toContain(t);
});

test("every movement that's asked for is one the site has", () => {
  const has = new Set([...css.matchAll(/@keyframes ([\w-]+)/g)].map(m => m[1]));
  const asked = [...css.matchAll(/(?:^|[\s;{])animation(?:-name)?:\s*([^;}]+)/g)].flatMap(m => m[1].split(/,(?![^(]*\))/).map(s => s.trim().split(/\s+/)[0])).filter(n => n !== "none");
  expect([...new Set(asked)].filter(n => !has.has(n))).toEqual([]);
  expect([...has].filter(n => !asked.includes(n))).toEqual([]);
});

test("a number that changes rolls in again; one that hasn't stays put", () => {
  const { container, rerender } = render(<RollUp>{4}</RollUp>);
  const first = container.querySelector(".roll > span");
  rerender(<RollUp>{4}</RollUp>);
  expect(container.querySelector(".roll > span")).toBe(first);
  rerender(<RollUp>{5}</RollUp>);
  expect(container.querySelector(".roll > span")).not.toBe(first);
  expect(container).toHaveTextContent(/^5$/);
});

test("pop-ups take turns, and go by themselves", () => {
  vi.useFakeTimers();
  try {
    render(<PopHost />);
    expect(screen.queryByRole("status")).toBeNull();
    act(() => { popUp("One."); popUp("Two."); });
    expect(screen.getByRole("status")).toHaveTextContent(/^One\.$/);
    act(() => vi.advanceTimersByTime(POP_FOR));
    expect(screen.getByRole("status")).toHaveTextContent(/^Two\.$/);
    act(() => vi.advanceTimersByTime(POP_FOR));
    expect(screen.queryByRole("status")).toBeNull();
  } finally { vi.useRealTimers(); }
});

const film = (id, title) => ({ stub_id: id, title, year: 2014, seen_on: "2026-12-10", place: "home", theatre: null, rating: null, liked: false, rewatch: false, review: "", poster_url: null });
const counts = films => ({ year: 2026, films, theatre: 0, home: films, month: 0, top: null });

test("a film you add drops in, alone, and a round number of films is said once", async () => {
  let now = { own: true, counts: counts(24), items: [], films: [film(4, "Brazil")] };
  mockApi({ "GET /api/users/2/history": () => now, "GET /api/stubs/unplaced": { ids: [], films: [] }, "GET /api/stubs/playing": { formats: [], options: [] },
            "GET /api/films/tmdb-search": { results: [{ tmdb_id: 1, title: "Heat", year: 1995 }] },
            "POST /api/stubs": () => { now = { ...now, counts: counts(25), films: [film(9, "Heat"), film(4, "Brazil")] }; return { stub_id: 9, had: false }; } });
  renderPage(<Stubs userId={2} apiBase="" own groupId={7} onOpen={() => {}} />, { shell: { user: { id: 2 } } });
  await userEvent.click(await screen.findByRole("button", { name: "Add a stub" }));
  expect(screen.queryByRole("status")).toBeNull();                                        // 24 films there already: no news
  const sheet = within(await screen.findByRole("dialog"));
  await userEvent.type(sheet.getByRole("searchbox"), "heat");
  await userEvent.click(await sheet.findByRole("button", { name: /Heat/ }));
  await userEvent.click(sheet.getByRole("button", { name: "At home" }));
  await userEvent.click(sheet.getByRole("button", { name: "Add it" }));
  expect(await screen.findByRole("status")).toHaveTextContent("Heat is on your list.");
  await waitFor(() => expect(document.querySelectorAll(".paper-ticket.fresh")).toHaveLength(1));
  expect(document.querySelector(".paper-ticket.fresh")).toHaveTextContent("Heat (2014)");
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("That's 25 films in 2026."), { timeout: POP_FOR + 2000 });
});

test("did you make it: the one you went to is torn off in front of you", async () => {
  const show = { showtime_id: 4, title: "Vertigo", start_time: "2026-12-01T19:00:00", theatre: "AFI", theatre_slug: "afi", theatre_color: "#c45c3a", poster_url: null };
  mockApi({ "GET /api/attendance/pending": [show] });
  const onOpen = vi.fn();
  renderPage(<AttendancePrompt apiBase="" onAnswer={async () => {}} onOpenShowtime={onOpen} />);
  await userEvent.click(await screen.findByRole("button", { name: "Went" }));
  const done = await screen.findByRole("status");
  expect(done.querySelector(".paper-ticket.fresh")).toHaveTextContent("Vertigo");
  expect(within(done).getByRole("link", { name: "your stubs" })).toHaveAttribute("href", "/me?tab=stubs");
  await userEvent.click(within(done).getByRole("button", { name: /Share your take/ }));
  expect(onOpen).toHaveBeenCalledWith(4);
});

test("keys that changed hands turn over once on this device", () => {
  const spot = (slug, key) => ({ slug, name: slug, label: slug, x: 1, y: 1, films: 1, tonight: 0, visits: 3, key, r: { who: 9, plays: 9, tonight: 9 }, mix: [], going: [] });
  const people = { 1: { id: 1, name: "Ana", avatar_color: "#5fa392" }, 2: { id: 2, name: "Bo", avatar_color: "#8fb3e8" } };
  const map = taken => ({ city: "dc", size: [100, 100], people, theatres: [spot("afi", 1), spot("suns", 2)], taken });
  const turned = () => [...document.querySelectorAll(".tmap-pin.taken")].map(p => p.style.getPropertyValue("--was"));
  const show = m => { const view = render(<TheatreMap map={m} onPick={() => {}} />); const was = turned(); view.unmount(); return was; };
  expect(show(map(null))).toEqual([]);
  expect(show(map({ theatre: "afi", from: 2, by: 1 }))).toEqual(["#8fb3e8"]);
  expect(show(map({ theatre: "afi", from: 2, by: 1 }))).toEqual([]);
  expect(show(map({ theatre: "suns", from: null, by: 2 }))).toEqual([""]);                 // nobody had them before
});

const cat = (id, extra = {}) => ({ id, title: `Category ${id}`, options: [{ id: id * 10, text: `Film ${id}0` }, { id: id * 10 + 1, text: `Film ${id}1` }], user_vote: { option_id: id * 10 },
                                   vote_distribution: {}, ...extra });
const poll = (...categories) => ({ id: 3, group_id: 1, title: "Globes", status: "open", poll_type: "prediction", scoring_mode: "single", reveal: "live", decided: 0, you_run: false, categories });
const look = () => act(async () => { document.dispatchEvent(new Event("visibilitychange")); });

test("a category called while you're looking is said, and only that one moves", async () => {
  const done = cat(1, { correct_option_id: 11, locked: true, your_kernels: 0 });
  let now = poll(done, cat(2), cat(3), cat(4), cat(5));
  mockApi({ "GET /api/polls/3": () => now, "GET /api/groups": [{ id: 1, role: "member" }] });
  renderPage(<Routes><Route path="/polls/:pollId" element={<PollDetailPage user={{ id: 1 }} apiBase="" />} /></Routes>, { route: "/polls/3" });
  await screen.findByRole("heading", { level: 1, name: "Globes" });
  await look();
  expect(screen.queryByRole("status")).toBeNull();                                        // Category 1 was in when you came
  now = poll(done, cat(2, { correct_option_id: 20, locked: true, your_kernels: 3 }), cat(3), cat(4), cat(5));
  await look();
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Category 2: Film 20. You had it, +3 🍿"));
  await userEvent.click(screen.getByRole("button", { name: /Results/ }));
  expect([...document.querySelectorAll(".pv-cat.called .pv-cat-title")].map(t => t.textContent)).toEqual([expect.stringContaining("Category 2")]);
});
