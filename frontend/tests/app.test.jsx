import fs from "node:fs";
import { useEffect } from "react";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Link, Route, Routes, useLocation } from "react-router-dom";
import App from "../src/App";
import AppShell from "../src/shell/AppShell";
import { mockApi, renderPage, reply } from "./support";

// The app around the pages: who you are, your clubs, addresses that don't
// exist, a page that crashes, your city.

const ME = { user: { id: 1, name: "Ana", is_guest: false, tour_seen: true } };
const CLUB = { id: 7, name: "Cinema Club", slug: "cc", role: "member", city: "dc" };
const at = path => window.history.pushState(null, "", path);
const SLOW = { timeout: 5000 };                    // getJson tries twice before it gives up

test("a failed answer about who you are isn't 'signed out': it offers another go", async () => {
  at("/help");
  let up = false;
  mockApi({ "GET /api/auth/me": () => (up ? ME : reply(502, {})), "GET /api/groups": [CLUB] });
  render(<App />);
  expect(await screen.findByRole("alert", {}, SLOW)).toHaveTextContent("Couldn't load Cinema Club DC.");
  expect(screen.queryByRole("link", { name: "Sign in" })).toBeNull();
  up = true;
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("button", { name: "Your account" }, SLOW)).toBeInTheDocument();
  expect(screen.getAllByRole("link", { name: "Club" }).length).toBeGreaterThan(0);
});

test("clubs that couldn't be loaded aren't 'no club'", async () => {
  at("/help");
  mockApi({ "GET /api/auth/me": ME, "GET /api/groups": reply(502, {}) });
  render(<App />);
  expect(await screen.findByRole("alert", {}, SLOW)).toHaveTextContent("Couldn't load Cinema Club DC.");
  expect(screen.queryByRole("link", { name: "Clubs" })).toBeNull();
});

test("an address that doesn't exist says so, with the site around it", async () => {
  at("/flims/12");
  mockApi({ "GET /api/auth/me": { user: null } });
  render(<App />);
  expect(await screen.findByRole("heading", { name: /Page not found/ }, SLOW)).toBeInTheDocument();
  expect(window.location.pathname).toBe("/flims/12");
  await waitFor(() => expect(document.querySelector('meta[name="robots"]').content).toBe("noindex, follow"));
  expect(screen.getAllByRole("link", { name: "Calendar" }).length).toBeGreaterThan(0);
  expect(screen.getByRole("link", { name: "Go to Discover" })).toHaveAttribute("href", "/");
});

test("a browser that blocks storage still gets the site", async () => {
  at("/help");
  const real = globalThis.localStorage;
  const no = () => { throw new DOMException("blocked", "SecurityError"); };
  Object.defineProperty(globalThis, "localStorage", { configurable: true, value: { getItem: no, setItem: no, removeItem: no } });
  try {
    mockApi({ "GET /api/auth/me": ME, "GET /api/groups": [CLUB] });
    render(<App />);
    expect((await screen.findAllByRole("link", { name: "Club" }, SLOW)).length).toBeGreaterThan(0);
  } finally { Object.defineProperty(globalThis, "localStorage", { configurable: true, value: real }); }
});

const shellProps = { user: null, setUser: () => {}, apiBase: "", groupId: null, group: null, groups: [], setGroupId: () => {}, refreshGroups: () => {} };

test("a page that crashes leaves the top bar and tabs working", async () => {
  const quiet = vi.spyOn(console, "error").mockImplementation(() => {});
  try {
    mockApi({});
    const Broken = () => { throw new Error("no"); };
    renderPage(
      <Routes><Route element={<AppShell {...shellProps} />}>
        <Route path="/broken" element={<Broken />} />
        <Route path="/calendar" element={<p>the calendar</p>} />
      </Route></Routes>, { route: "/broken" });
    expect(screen.getByRole("alert")).toHaveTextContent("Something went wrong showing this page.");
    await userEvent.click(screen.getAllByRole("link", { name: "Calendar" })[0]);
    expect(screen.getByText("the calendar")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
  } finally { quiet.mockRestore(); }
});

test("your own city is there from the start: the page doesn't begin again when the list of cities arrives", async () => {
  let go;
  mockApi({ "GET /api/cities": new Promise(r => { go = r; }) });
  let started = 0;
  const Page = () => { useEffect(() => { started += 1; }, []); return <p>page</p>; };
  renderPage(<Routes><Route element={<AppShell {...shellProps} user={{ ...ME.user, city: "testville" }} />}><Route path="/" element={<Page />} /></Route></Routes>);
  expect(started).toBe(1);
  await act(async () => go({ default: "dc", multi: true, cities: [{ slug: "dc", name: "Washington, DC", tz: "America/New_York" },
                                                                 { slug: "testville", name: "Testville", tz: "America/Chicago" }] }));
  await waitFor(() => expect(screen.getByRole("button", { name: /City: Testville/ })).toBeInTheDocument());
  expect(started).toBe(1);
});

test("on phones, whatever comes first on the right of the top bar sits at the right", () => {
  // Signed out that's Sign in; with no club, the bell. The spacer that does it on wide screens is gone there.
  const phone = fs.readFileSync("src/ui/ui.css", "utf8").match(/@media \(max-width: 767px\) \{\s*:root[\s\S]*?\n\}/)[0];
  expect(phone).toMatch(/\.topbar-spacer \+ \* \{ margin-left: auto; \}/);
});

test("?taste=1 and ?profile=1, from Discord's old links, open those settings", async () => {
  mockApi({});
  function Where() { const { pathname, search, hash } = useLocation(); return <p>{pathname + search + hash}</p>; }
  for (const [from, to] of [["/me?taste=1", "/me?tab=settings&page=taste"], ["/me?profile=1", "/me?tab=settings&page=profile"], ["/me?profile=1#profile-letterboxd", "/me?tab=settings#profile-letterboxd"]]) {
    const [path, hash] = from.split("#");
    window.history.replaceState(null, "", hash ? `/#${hash}` : "/");
    const { unmount } = renderPage(<Routes><Route element={<AppShell {...shellProps} user={ME.user} />}><Route path="*" element={<Where />} /></Route></Routes>, { route: path });
    expect(await screen.findByText(to)).toBeInTheDocument();
    unmount();
  }
});
