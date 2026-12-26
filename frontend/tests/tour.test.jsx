import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useLocation } from "react-router-dom";
import Tour, { PageTour, cardPlace, holeFor } from "../src/shell/Tour";
import { PAGE_TOURS } from "../src/shell/pageTours";
import { TopbarTour } from "../src/ui/PageTourControls";
import { renderPage } from "./support";

function Where() {
  const { pathname } = useLocation();
  return <output aria-label="page">{pathname}</output>;
}
const page = () => screen.getByRole("status", { name: "page" }).textContent;

// The welcome tour (R11): slides with the essentials, then a spotlight on
// the real navigation page by page, ending on the ? that tours any page,
// then Your taste. Page tours (7f): each page's own steps, then its Help.
// Steps for things you can't use, or can't see, are skipped.

test("slides: the club one only for club members; skip, Escape and Back", async () => {
  const onFinish = vi.fn();
  const { unmount } = renderPage(<Tour inClub={false} onFinish={onFinish} />);
  expect(screen.getByRole("dialog", { name: "Welcome to Cinema Club DC" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Next" }));
  await userEvent.click(screen.getByRole("button", { name: "Next" }));
  expect(screen.getByRole("dialog", { name: "Nothing sent without a yes" })).toBeInTheDocument();   // no "Your club"
  await userEvent.click(screen.getByRole("button", { name: "Back" }));
  expect(screen.getByRole("dialog", { name: "Make plans together" }).querySelector(".tour-slide-icon svg")).toBeInTheDocument();
  fireEvent.keyDown(window, { key: "Escape" });
  expect(onFinish).toHaveBeenCalledTimes(1);
  unmount();
  renderPage(<Tour inClub onFinish={onFinish} />);
  await userEvent.click(screen.getByRole("button", { name: "Skip" }));
  expect(onFinish).toHaveBeenCalledTimes(2);
});

describe("the spotlight", () => {
  // jsdom lays nothing out: pretend whatever's in the page is on screen.
  beforeEach(() => {
    vi.spyOn(HTMLElement.prototype, "offsetParent", "get").mockImplementation(function () { return this.parentNode; });
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue(
      { top: 10, left: 10, bottom: 40, right: 90, width: 80, height: 30, x: 10, y: 10 });
  });

  afterEach(() => document.querySelectorAll(".topbar-nav, .topbar-bell, .topbar-tour").forEach(e => e.remove()));

  test("goes page by page through what's on screen, ends on the ?, then back to where it started", async () => {
    document.body.insertAdjacentHTML("beforeend", `<nav class="topbar-nav"><a href="/">Discover</a>
      <a href="/calendar">Calendar</a></nav><button class="topbar-bell">bell</button><button class="topbar-tour">?</button>`);
    const onFinish = vi.fn();
    renderPage(<><Tour inClub={false} onFinish={onFinish} /><Where /></>, { route: "/help" });
    for (let i = 0; i < 2; i += 1) await userEvent.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() => expect(page()).toBe("/help"));                   // slides stay put
    await userEvent.click(screen.getByRole("button", { name: "Show me around" }));
    expect(screen.getByRole("dialog", { name: "Discover" })).toHaveTextContent("1 of 4");
    await waitFor(() => expect(page()).toBe("/"));
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByRole("dialog", { name: "Calendar" })).toBeInTheDocument();
    await waitFor(() => expect(page()).toBe("/calendar"));
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByRole("dialog", { name: "The bell" })).toHaveTextContent("3 of 4");
    await waitFor(() => expect(page()).toBe("/calendar"));               // the bell isn't a page
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByRole("dialog", { name: "A tour of any page" })).toHaveTextContent("tap ? up here");
    await waitFor(() => expect(page()).toBe("/me"));                     // a page that has a tour
    await userEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(onFinish).toHaveBeenCalled();
    await waitFor(() => expect(page()).toBe("/help"));
  });

  test("nobody's club yet: what Play has for anybody, and where clubs are", async () => {
    document.body.insertAdjacentHTML("beforeend", `<nav class="topbar-nav"><a href="/play">Play</a><a href="/groups">Clubs</a></nav>`);
    const { unmount } = renderPage(<><Tour inClub={false} onFinish={() => {}} /><Where /></>, { route: "/help" });
    for (let i = 0; i < 2; i += 1) await userEvent.click(screen.getByRole("button", { name: "Next" }));
    await userEvent.click(screen.getByRole("button", { name: "Show me around" }));
    expect(screen.getByRole("dialog", { name: "Play" })).toHaveTextContent(/With friends makes a poll or a challenge.*just a name/);
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByRole("dialog", { name: "Clubs" })).toHaveTextContent(/start your own/);
    unmount();
    renderPage(<><Tour inClub onFinish={() => {}} /><Where /></>, { route: "/help" });
    for (let i = 0; i < 3; i += 1) await userEvent.click(screen.getByRole("button", { name: "Next" }));
    await userEvent.click(screen.getByRole("button", { name: "Show me around" }));
    expect(screen.getByRole("dialog", { name: "Play" })).toHaveTextContent("10 kernels to start with");
  });

  test("members: a page that's a tab on another's shows once the step before has opened it", async () => {
    document.body.insertAdjacentHTML("beforeend", `<nav class="topbar-nav"><a href="/">Discover</a><a href="/club">Club</a></nav>`);
    const Row = () => <nav className="route-tabs">{["/", "/calendar", "/club", "/theatres"].map(to => <a key={to} href={to}>{to}</a>)}</nav>;
    renderPage(<><Tour inClub onFinish={() => {}} /><Where /><Row /></>, { route: "/help" });
    for (let i = 0; i < 3; i += 1) await userEvent.click(screen.getByRole("button", { name: "Next" }));
    await userEvent.click(screen.getByRole("button", { name: "Show me around" }));
    for (const [title, at] of [["Discover", "/"], ["Calendar", "/calendar"], ["Club", "/club"], ["Theatres", "/theatres"]]) {
      expect(await screen.findByRole("dialog", { name: title })).toBeInTheDocument();
      await waitFor(() => expect(page()).toBe(at));
      await userEvent.click(screen.getByRole("button", { name: /^(Next|Done)$/ }));
    }
  });

  test("then an invitation to set up Your taste — now, or later", async () => {
    document.body.insertAdjacentHTML("beforeend", `<nav class="topbar-nav"><a href="/">Discover</a></nav>`);   // and nothing else
    const onFinish = vi.fn(), onTaste = vi.fn();
    const { unmount } = renderPage(<Tour inClub={false} onFinish={onFinish} onTaste={onTaste} />);
    for (let i = 0; i < 2; i += 1) await userEvent.click(screen.getByRole("button", { name: "Next" }));
    await userEvent.click(screen.getByRole("button", { name: "Show me around" }));
    await userEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(screen.getByRole("dialog", { name: "Make it yours" })).toBeInTheDocument();
    expect(onFinish).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Pick what you like" }));
    expect(onFinish).toHaveBeenCalledTimes(1);
    expect(onTaste).toHaveBeenCalledTimes(1);
    unmount();
    renderPage(<Tour inClub={false} onFinish={onFinish} onTaste={onTaste} />);
    for (let i = 0; i < 2; i += 1) await userEvent.click(screen.getByRole("button", { name: "Next" }));
    await userEvent.click(screen.getByRole("button", { name: "Show me around" }));
    await userEvent.click(screen.getByRole("button", { name: "Done" }));
    await userEvent.click(screen.getByRole("button", { name: "Later" }));
    expect(onFinish).toHaveBeenCalledTimes(2);
    expect(onTaste).toHaveBeenCalledTimes(1);
  });

  test("nothing on screen to show: straight to the end", async () => {
    const onFinish = vi.fn();
    renderPage(<Tour inClub={false} onFinish={onFinish} />);
    for (let i = 0; i < 2; i += 1) await userEvent.click(screen.getByRole("button", { name: "Next" }));
    await userEvent.click(screen.getByRole("button", { name: "Show me around" }));
    expect(onFinish).toHaveBeenCalled();
  });
});

describe("a page's tour", () => {
  beforeEach(() => {
    vi.spyOn(HTMLElement.prototype, "offsetParent", "get").mockImplementation(function () { return this.parentNode; });
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue(
      { top: 100, left: 10, bottom: 140, right: 90, width: 80, height: 40, x: 10, y: 100 });
  });

  test("what's on the page, then its part of Help", async () => {
    document.body.insertAdjacentHTML("beforeend", `<section class="play-turn">t</section><ul class="play-tiles"><li>g</li></ul>`);
    const onFinish = vi.fn();
    renderPage(<><PageTour tour={PAGE_TOURS.play} onFinish={onFinish} /><Where /></>, { route: "/play" });
    expect(screen.getByRole("dialog", { name: "Your turn" })).toHaveTextContent("1 of 3");   // the tabs and the boards: not here
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByRole("dialog", { name: "Every game" })).toHaveTextContent("2 of 3");
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByRole("dialog", { name: "There's more in Help" })).toHaveTextContent("Everything about Play");
    await userEvent.click(screen.getByRole("button", { name: "Open Help" }));
    expect(onFinish).toHaveBeenCalled();
    await waitFor(() => expect(page()).toBe("/help"));
    document.querySelector(".play-turn").remove();
    document.querySelector(".play-tiles").remove();
  });

  test("every page's tour ends at Help that exists, in 3 to 6 steps", async () => {
    const { TOPICS, SECTIONS } = await import("../src/help");
    const ids = new Set([...Object.keys(TOPICS), ...SECTIONS.map(s => s.id)]);
    for (const [key, t] of Object.entries(PAGE_TOURS)) {
      expect(ids.has(t.help), `${key} → ${t.help}`).toBe(true);
      expect(t.steps.length + 1).toBeGreaterThanOrEqual(3);
      expect(t.steps.length + 1).toBeLessThanOrEqual(6);
    }
    expect(Object.keys(PAGE_TOURS).sort()).toEqual(["browse", "calendar", "challenge", "club", "discover", "feed", "film", "groups", "me",
      "play", "play-bingo", "play-challenges", "play-friends", "play-games", "play-higher-lower", "play-kernels", "play-open", "play-polls", "play-puzzles",
      "play-records", "play-trivia", "poll", "poll-editor", "theatre", "theatres", "tournament"]);
  });

  test("every step of every tour points at something the site has", async () => {
    const { readFileSync, readdirSync } = await import("node:fs");
    const walk = d => readdirSync(d, { withFileTypes: true }).flatMap(e => (e.isDirectory() ? walk(`${d}/${e.name}`) : /\.jsx$/.test(e.name) && e.name !== "Tour.jsx" ? [`${d}/${e.name}`] : []));
    const src = walk("src").map(f => readFileSync(f, "utf8")).join("\n");
    const welcome = [...readFileSync("src/shell/Tour.jsx", "utf8").matchAll(/target: "([^"]+)"/g)].map(m => m[1]);
    const lost = [["welcome", welcome], ...Object.entries(PAGE_TOURS).map(([k, x]) => [k, x.steps.map(st => st.target)])].flatMap(([k, targets]) =>
      targets.flatMap(at => at.match(/[.#][\w-]+|data-tab="[^"]+"/g) || []).filter(at => {
        const name = at.replace(/^[.#]|^data-tab="|"$/g, "");
        return !new RegExp(`(?<![\\w-])${name}(?![\\w-])`).test(src);
      }).map(at => `${k}: ${at}`));
    expect(lost).toEqual([]);
  });
});

test("the ? in the top bar, on pages with a tour", async () => {
  const shell = { startPageTour: vi.fn(), group: { id: 1 } };
  const { unmount } = renderPage(<TopbarTour />, { shell, route: "/play" });
  await userEvent.click(screen.getByRole("button", { name: "Tour of Play" }));
  expect(shell.startPageTour).toHaveBeenLastCalledWith("play");
  unmount();
  const out = renderPage(<TopbarTour />, { shell: { ...shell, group: null }, route: "/play" });
  await userEvent.click(screen.getByRole("button", { name: "Tour of Play" }));
  expect(shell.startPageTour).toHaveBeenLastCalledWith("play-open");             // without a club it's another page
  out.unmount();
  renderPage(<TopbarTour />, { shell, route: "/help" });
  expect(screen.queryByRole("button", { name: /Tour of/ })).toBeNull();            // Help has no tour of its own
});

test("the spotlight's outline stays on screen, the same size across a bar", () => {
  const topbar = { top: 0, bottom: 58 };
  const link = holeFor({ top: 12, bottom: 43, left: 300, right: 383, width: 83, height: 31 }, 1024, 800, topbar);
  const bell = holeFor({ top: 8.5, bottom: 46.5, left: 900, right: 938, width: 38, height: 38 }, 1024, 800, topbar);
  const clubs = holeFor({ top: 13.5, bottom: 41.5, left: 800, right: 852, width: 52, height: 28 }, 1024, 800, topbar);
  expect([link.top, bell.top, clubs.top]).toEqual([6, 6, 6]);                // the 4px outline stays in the bar
  expect([link.height, bell.height, clubs.height]).toEqual([46, 46, 46]);
  expect(bell).toMatchObject({ left: 894, width: 50 });
  const tabbar = { top: 752, bottom: 812 };                                   // phones
  const tab = holeFor({ top: 756, bottom: 808, left: 0, right: 75, width: 75, height: 52 }, 375, 812, tabbar);
  expect(tab.top + tab.height).toBeLessThanOrEqual(812 - 6);
  expect(tab.left).toBeGreaterThanOrEqual(6);
  const loose = holeFor({ top: 300, bottom: 330, left: 100, right: 200, width: 100, height: 30 }, 1024, 800);
  expect(loose).toEqual({ top: 294, left: 94, width: 112, height: 42 });     // anywhere else: PAD all round
});

test("a step's card is always on screen: below, above, or pinned over a tall target", () => {
  const vh = 800;
  expect(cardPlace({ top: 100, height: 40 }, 200, vh)).toBe(150);                         // room below
  expect(cardPlace({ top: 600, height: 150 }, 200, vh)).toBe(390);                        // room above
  const tall = cardPlace({ top: 6, height: 788 }, 220, vh);                               // fills the screen
  expect(tall).toBeGreaterThanOrEqual(12);
  expect(tall + 220).toBeLessThanOrEqual(vh - 12);
  expect(cardPlace({ top: 400, height: 200 }, 200, vh, 740) + 200).toBeLessThanOrEqual(740 - 12);   // above the phone tab bar
});

test("the welcome tour waits while you're on what you came for", async () => {
  const { default: AppShell } = await import("../src/shell/AppShell");
  const { Link, Route, Routes } = await import("react-router-dom");
  const { mockApi } = await import("./support");
  mockApi({ "GET /api/cities": { default: "dc", cities: [] }, "GET /api/notifications": { items: [] } });
  const user = { id: 3, name: "Newcomer", is_guest: false, tour_seen: false };
  const at = <Routes><Route element={<AppShell user={user} setUser={() => {}} apiBase="" groupId={null} group={null} groups={[]} setGroupId={() => {}} refreshGroups={() => {}} />}>
    <Route path="/polls/4" element={<Link to="/play">On to Play</Link>} /><Route path="/play" element={<p>play</p>} /></Route></Routes>;
  renderPage(at, { route: "/polls/4" });
  await new Promise(r => setTimeout(r, 1100));
  expect(screen.queryByRole("dialog", { name: /Welcome/ })).toBeNull();
  await userEvent.click(screen.getByRole("link", { name: "On to Play" }));
  expect(await screen.findByRole("dialog", { name: /Welcome to/ }, { timeout: 3000 })).toBeInTheDocument();
});
