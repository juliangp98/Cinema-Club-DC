import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { ShellContext } from "../src/shell/AppShell";
import ClubSettings from "../src/components/ClubSettings";
import MeSettings from "../src/components/MeSettings";
import { MY_SETTINGS } from "../src/settingsPages";
import { AskHost } from "../src/ui/ask";
import { PopHost } from "../src/ui/motion";

// A fake server for one test: routes are "METHOD /path?query" (or just
// "METHOD /path", matching any query) → the JSON to answer with, a
// function (body, path) → JSON, or reply(status, json). Unknown routes
// answer 404. Returns the list of calls made: {method, path, body}.
export function mockApi(routes = {}) {
  const calls = [];
  globalThis.fetch = vi.fn(async (url, opts = {}) => {
    const method = (opts.method || "GET").toUpperCase();
    const path = String(url).replace(/^https?:\/\/[^/]+/, "");
    const body = typeof opts.body === "string" ? JSON.parse(opts.body) : opts.body;
    calls.push({ method, path, body });
    let h = routes[`${method} ${path}`] ?? routes[`${method} ${path.split("?")[0]}`];
    if (typeof h === "function") h = await h(body, path);
    const { status, json } = h?.__reply ? h : h === undefined ? reply(404, { error: `no mock for ${method} ${path}` }) : reply(200, h);
    return { ok: status < 400, status, json: async () => json };
  });
  return calls;
}

export const reply = (status, json) => ({ __reply: true, status, json });

// Render inside a router (and, if given, the app shell's context).
export function renderPage(ui, { route = "/", shell } = {}) {
  const tree = <MemoryRouter useTransitions={false} initialEntries={[route]}>{ui}<AskHost /><PopHost /></MemoryRouter>;
  return render(shell ? <ShellContext.Provider value={shell}>{tree}</ShellContext.Provider> : tree);
}

// A page of settings, as its address opens it: a club's (`page` as in settingsPages.js), or yours.
export const clubPage = (page, group, props = {}, options = {}) => renderPage(
  <ClubSettings group={group} apiBase="" isAdmin onChanged={() => {}} {...props} />, { route: `/club?tab=settings${page ? `&page=${page}` : ""}`, ...options });
export const myPage = (page, user, options = {}) => renderPage(
  <MeSettings user={user} apiBase="" page={MY_SETTINGS.pages.find(p => p.key === page)} />, { route: `/me?tab=settings&page=${page}`, ...options });
export const botPosts = (rows, more = {}) => ({ connected: true, channel: "movies", ...more,         // GET …/bot-posts, with every row in one group
  groups: [{ key: "day", title: "Every day", rows: rows.map(([key, label, modes = "switch"]) => ({ key, label, hint: "h",
    ...(modes === "theatres" ? { theatres: [] } : { modes: modes === "switch" ? [[false, "Off"], [true, "On"]] : modes.map(m => [m, { never: "Never", ask: "Ask first", always: "Always" }[m]]) }) })) }] });

// Answer the site's "are you sure?" (ui/ask.jsx): press one of its buttons.
export async function answerAsk(question, button) {
  const dialog = await screen.findByRole("dialog", { name: question });
  await userEvent.click(within(dialog).getByRole("button", { name: button }));
}
