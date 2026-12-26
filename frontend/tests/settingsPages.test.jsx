import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { Route, Routes, useLocation } from "react-router-dom";
import useArrival from "../src/arrive";
import ClubPage from "../src/pages/ClubPage";
import MePage from "../src/pages/MePage";
import { CLUB_SETTINGS, MOVED, MY_SETTINGS, settingsPage } from "../src/settingsPages";
import { clubPage, mockApi, reply, renderPage } from "./support";

// Settings as a front and pages (settingsPages.js), and every address they've had: the one the repo uses now, in the
// site, its Help, the bot, the emails; and the ones from when each was one long page, which old messages still carry.

const REPO = join(__dirname, "../..");
const user = { id: 1, name: "Ana", email: "ana@x.test", avatar_kind: "initials", avatar_color: "#e8a838", discord_linked: true, share_prefs: {} };
const group = { id: 1, slug: "club", name: "Club", description: "", discord: true, is_public: true, city: "dc", member_count: 2, role: "admin", theatres: ["afi"], announce_theatres: ["afi"],
  tonight_post: true, milestones_post: true, quote_replies: true, bot_chat: { on: true, until: null }, digest: { enabled: true }, count_posts: true, show: { lists: "channel" },
  trivia: { enabled: true, anytime: true, post: "ask" }, bingo: { enabled: true, card_post: "always", wins_post: "always" }, notes: { enabled: true },
  quizzes: { emoji: true, still: true }, emoji_approval: true, challenges: { enabled: true, max_stake: 10 } };
const shell = { user, group, groupId: 1, role: "admin", canParticipate: true, multiCity: true, city: "dc", cities: [{ slug: "dc", name: "DC", short: "DC", areas: [] }, { slug: "tv", name: "Testville", short: "TV", areas: [] }] };
const row = (key, label, modes) => ({ key, label, hint: "h", modes });
const ON = [[false, "Off"], [true, "On"]], THREE = [["never", "Never"], ["ask", "Ask first"], ["always", "Always"]];
const SERVER = {
  "GET /api/groups/club/discord": { connected: true, home: true, server: { name: "Matinee", channel: "movies", linked: 2, missing: [] },
    show_kinds: [{ key: "films", label: "Film cards", about: "a", start: "channel" }, { key: "lists", label: "Lists", about: "a", start: "me" }, { key: "rsvp", label: "Going and Maybe", about: "a", start: "me" }] },
  "GET /api/groups/club/bot-posts": { connected: true, channel: "movies", groups: [
    { key: "day", title: "Every day", rows: [row("tonight_post", "What's on tonight", ON), row("trivia_post", "Question of the day", THREE)] },
    { key: "happens", title: "When something happens", rows: [{ key: "announce_theatres", label: "New showtimes", hint: "h", theatres: ["afi"] }, row("milestones_post", "Milestones", ON),
      row("stats_post", "New stats", ON), row("bingo_wins_post", "Bingo wins", [THREE[0], THREE[2]]), row("quote_replies", "Quotes in the talk", ON)] },
    { key: "month", title: "Every week and month", rows: [row("digest_enabled", "Monday digest", ON), row("recap_post", "The month's card", ON), row("bingo_card_post", "The month's bingo card", THREE)] }] },
  "GET /api/groups/club/game-posts": { waiting: [{ id: 5, kind: "bingo_card", month_label: "January", squares: [] }], skipped: [], puzzles: 3 },
  "GET /api/groups/club/emoji-plots": { waiting: [], in_game: [], left_out: [], more: 0, on: true },
  "GET /api/groups/club/members": [{ id: 1, status: "active", role: "admin", user }], "GET /api/groups/1/stats": { members: {} }, "GET /api/groups/club/letterboxd-names": [],
  "GET /api/theatres": [{ slug: "afi", name: "AFI Silver", short_name: "AFI", city: "dc", area_label: "Maryland" }],
  "GET /api/me/taste": { options: { genres: [{ key: "noir", label: "Film noir" }], ways: [], theatres: [] }, genres: ["noir"], avoid: [], ways: [], theatres: [], movies: [], people: [{}, {}], hidden: [], public: false },
  "GET /api/me/letterboxd": { connected: true, username: "ana", checkin: "ask", ratings: true, clues: true, synced_at: "2020-01-02T10:00:00Z", at_theatre: 0,
    history: { on: true, diary: 1204, films: 96, since: 2016 }, watchlist: { on: true, films: 12, matched: 3, alerts: true } },
  "GET /api/me/notifications": { channels: { discord: true, email: false, push: false }, available: { discord: true, email: true, push: false }, push_ready: false, posts: [], types: { showings: true }, digest: "bell", zips_quiet: false, letterboxd_watchlist: { films: 12, alerts: true },
    types_info: [["showings", "films"], ["favorites", "films"], ["searches", "films"], ["digest", "club"], ["join_requests", "running"]].map(([key, group]) => ({ key, label: key, hint: "h", group, group_label: group })), searches: [{ id: 1, label: "Noir", path: "/browse?mood=noir" }] },
  "GET /api/me/calendar": { personal: "https://x.test/1.ics", clubs: [] }, "GET /api/auth/providers": { discord: true },
  "GET /api/me/changes": { items: [{ id: 1, headline: "Ana gave you 2 kernels", club: "Club", detail: "for the popcorn", at: "2026-10-01T10:00:00Z" }] },
  "GET /api/me/privacy": { available: true, reason: null, channel: "movies", out: false,
    choices: [{ kind: "rsvp", label: "Your plans", hint: "h", value: "ask", modes: THREE.map(m => [m[0], m[1]]) }, { kind: "milestones", label: "Milestones", hint: "h", value: "always", modes: [["never", "Off"], ["always", "On"]] }],
    page: ["taste", "stars", "stats", "habits", "lines"].map(key => ({ key, label: key, hint: "h", on: true, needs: null })) },
};

let at;
function Site() {
  useArrival();
  at = useLocation();
  return <Routes><Route path="/club" element={<ClubPage user={user} apiBase="" />} /><Route path="/me" element={<MePage user={user} apiBase="" groupId={1} />} /></Routes>;
}
const open = (to, role = "admin") => { mockApi(SERVER); renderPage(<Site />, { route: to, shell: { ...shell, role, group: { ...group, role } } }); };

// Every address of settings written down in the repo. `code`: the bot writes some of them as {SETTINGS_URL}&page=….
const SOURCES = execFileSync("git", ["ls-files", "backend", "bot", "frontend/src", "docs", "README.md"], { cwd: REPO, encoding: "utf8" }).split("\n")
  .filter(f => /\.(py|jsx?|json|md)$/.test(f) && !f.endsWith("settingsPages.js"));
const code = f => readFileSync(join(REPO, f), "utf8").replace(/\{(?:club_embeds\.)?SETTINGS_URL\}/g, "/club?tab=settings").replaceAll("&amp;", "&");
const USED = new Map(SOURCES.flatMap(f => [...code(f).matchAll(/\/(?:club|me)\?tab=settings[\w&=#-]*/g)].filter(m => !m[0].endsWith("=")).map(m => [m[0], f])));

const OLD = {                                       // the table in the plan: what each opened, and the page that's on now
  "/club?tab=settings#settings-club": "About the club", "/club?tab=settings#club-settings-city": "About the club", "/club?tab=settings#settings-admin": "About the club",
  "/club?tab=settings#settings-theatres": "Theatres", "/club?tab=settings#club-settings-digest": "What the bot posts", "/club?tab=settings#game-posts": "What the bot posts",
  "/club?tab=settings#settings-discord": "What the bot posts", "/club?tab=settings#settings-games": "Games", "/club?tab=settings#emoji-puzzles": "Games",
  "/club?tab=settings#club-settings-answers": "Who sees answers", "/club?tab=settings#club-settings-discord-server": "Discord server",
  "/me?tab=settings#settings-profile": "Profile", "/me?tab=settings#settings-taste": "Taste", "/me?tab=settings#settings-connections": "Letterboxd",
  "/me?tab=settings#profile-letterboxd": "Letterboxd", "/me?tab=settings#profile-letterboxd-history": "Letterboxd", "/me?tab=settings#profile-letterboxd-watchlist": "Letterboxd",
  "/me?tab=settings#settings-notify": "Alerts", "/me?tab=settings#notify-which": "Alerts", "/me?tab=settings#notify-searches": "Alerts",
  "/me?tab=settings#settings-privacy": "Privacy", "/me?tab=settings#profile-sharing": "Privacy", "/me?tab=settings#profile-discord": "Account",
  "/me?tab=settings#me-calendar": "Account", "/me?tab=settings#settings-account": "Account", "/me?tab=settings#settings-changes": "Account",
};

test("the repo uses these addresses, and none of them is an old one", () => {
  expect(USED.size).toBeGreaterThan(20);
  expect([...USED].filter(([to]) => OLD[to] || MOVED[to.split("#")[1]])).toEqual([]);
});

test.each([...USED.keys()])("%s opens its page, with its row lit up", async to => {
  open(to);
  const [, search] = to.split(/(?=\?)/), row = to.split("#")[1];
  const set = to.startsWith("/club") ? CLUB_SETTINGS : MY_SETTINGS, page = settingsPage(set, search.split("#")[0], row ? `#${row}` : "");
  if (!page) {
    expect(search, `${to}, in ${USED.get(to)}, names a page there isn't`).toBe("?tab=settings");
    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent(set === MY_SETTINGS ? "Me" : "Club settings");
    return;
  }
  expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent(page.label);
  if (row) await waitFor(() => expect(document.querySelector(".arrive-glow")?.id).toBe(row));
});

test.each(Object.entries(OLD))("%s, from before there were pages, opens %s with it lit up", async (to, label) => {
  open(to);
  expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent(label);
  await waitFor(() => expect(document.querySelector(".arrive-glow")?.id).toBe(to.split("#")[1]));
});

test("the old Members section is the Members tab", async () => {
  open("/club?tab=settings#settings-members");
  expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("Members");
  expect(at.search).toBe("?tab=members");
});

test("a row that isn't there any more lights up the page's title instead", async () => {
  mockApi({ ...SERVER, "GET /api/groups/club/game-posts": { waiting: [], skipped: [], puzzles: 0 } });
  renderPage(<Site />, { route: "/club?tab=settings#game-posts", shell });
  await waitFor(() => expect(document.querySelector("header.arrive-glow")).toHaveTextContent("What the bot posts"), { timeout: 5000 });
});

test("the front: a row for each page, saying what it's set to now, and what's waiting on top", async () => {
  open("/club?tab=settings");
  const rows = () => [...document.querySelectorAll(".set-pages a")].map(a => [a.querySelector("span").firstChild.textContent, a.querySelector("small").textContent, a.getAttribute("href")]);
  await waitFor(() => expect(rows()[3][1]).toBe("7 things go up in #movies by themselves, 1 asks first"));
  expect(rows()).toEqual([
    ["About the club", "Name, picture, home city. Anyone can find it", "/club?tab=settings&page=about"],
    ["Theatres", "1 followed. Members can leave notes on a night", "/club?tab=settings&page=theatres"],
    ["Games", "On: question of the day, bingo, challenges and 2 quiz games", "/club?tab=settings&page=games"],
    ["What the bot posts", "7 things go up in #movies by themselves, 1 asks first", "/club?tab=settings&page=posts"],
    ["Who sees answers", "The channel sees 2 kinds, 1 is just for whoever asked", "/club?tab=settings&page=answers"],
    ["Discord server", "Matinee, posting in #movies", "/club?tab=settings&page=server"]]);
  expect(screen.getByRole("link", { name: "January's bingo card: OK it" })).toHaveAttribute("href", "/club?tab=settings&page=posts#game-posts");
  expect(screen.getByRole("link", { name: "3 emoji puzzles to check" })).toHaveAttribute("href", "/club?tab=settings&page=games#emoji-puzzles");
  expect(screen.getByText(/Roles, invites and requests are on the/)).toHaveTextContent("Roles, invites and requests are on the Members tab.");
  cleanup();

  open("/me?tab=settings");
  await waitFor(() => expect(rows()[2][1]).toContain("@ana"));
  expect(rows().map(r => r.slice(0, 2))).toEqual([
    ["Profile", "Ana. Your picture, color and bio"], ["Taste", "Film noir, 2 favorite people. Only you see it"],
    ["Letterboxd", "@ana, read Jan 2. 1,300 films brought in"], ["Alerts", "In the bell and by Discord DM. No email"],
    ["Privacy", "The bot can use your name in #movies"], ["Account", "Signed in as ana@x.test. Calendar links, changes by admins"]]);
});

test("an organizer has every page but About the club, by its address too", async () => {
  open("/club?tab=settings", "organizer");
  await screen.findByRole("heading", { level: 1, name: "Club settings" });
  expect([...document.querySelectorAll(".set-pages a > span")].map(s => s.firstChild.textContent)).toEqual(["Theatres", "Games", "What the bot posts", "Who sees answers", "Discord server"]);
  expect(screen.getByText(/The club.s name, picture and city are for admins\./)).toBeInTheDocument();
  cleanup();
  open("/club?tab=settings#settings-club", "organizer");
  expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("Club settings");
  cleanup();
  open("/club?tab=settings&page=posts", "member");                    // not theirs to open: the club's front
  expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("Club");
  expect(screen.queryByRole("link", { name: "Club settings" })).toBeNull();
});

test("on a page: the list beside it with this one marked, and the way back", async () => {
  open("/club?tab=settings&page=games");
  const list = await screen.findByRole("navigation", { name: "Club settings pages" });
  expect(within(list).getAllByRole("link").map(a => a.textContent)).toEqual(CLUB_SETTINGS.pages.map(p => p.label));
  expect(within(list).getByRole("link", { current: "page" })).toHaveTextContent("Games");
  expect(screen.getByRole("link", { name: "‹ Club settings" })).toHaveAttribute("href", "/club?tab=settings");
  const page = document.scrollingElement || document.documentElement;
  page.scrollTop = 900;
  await userEvent.click(within(list).getByRole("link", { name: "Theatres" }));
  expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("Theatres");
  expect(page.scrollTop).toBe(0);
});

test("Saved, or what went wrong, is beside the setting it's about, and read out", async () => {
  let go;
  mockApi({ ...SERVER, "PUT /api/groups/club": async body => { await new Promise(r => { go = r; }); return body.milestones_post === false ? body : reply(400, { error: "Not today." }); } });
  clubPage("posts", group);
  const beside = name => screen.getByRole("switch", { name }).closest(".ui-setting").querySelector(".ui-saved");
  await userEvent.click(await screen.findByRole("switch", { name: "Milestones" }));
  expect(beside("Milestones")).toBeNull();
  await act(async () => go());
  expect(beside("Milestones")).toHaveTextContent("Saved");
  expect(screen.getByRole("status")).toHaveTextContent("Saved");
  expect(document.querySelectorAll(".ui-saved")).toHaveLength(1);
  await userEvent.click(screen.getByRole("switch", { name: "New stats" }));
  await act(async () => go());
  expect(beside("New stats")).toHaveTextContent("Not today.");
  expect(beside("New stats")).toHaveClass("err");
  expect(beside("Milestones")).toBeNull();
});
