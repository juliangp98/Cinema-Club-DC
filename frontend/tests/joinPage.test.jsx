import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { render } from "@testing-library/react";
import { clearCache } from "../src/api";
import { rememberAsk, takeAsk } from "../src/joinAsk";
import GroupDiscovery from "../src/pages/GroupDiscovery";
import JoinPage from "../src/pages/JoinPage";
import Login from "../src/pages/Login";
import VerifySignin from "../src/pages/VerifySignin";
import { mockApi, renderPage, reply } from "./support";

// A member's invite link (/join/<token>): what it says to whom, and asking with it, signed in or on the way there.

const TOKEN = "k9TzPa_abcdefghijkl12345";
const URL = `/api/join/${TOKEN}`;
const LOU = { id: 9, name: "Lou" };
const link = you => ({ club: { name: "Matinee Club", emoji: "🎟️", photo_url: null }, by: "Dee", you });
const NEW = { status: "new", straight_in: false }, ASKED = { status: "asked", email: true };

beforeEach(() => { clearCache(); localStorage.clear(); sessionStorage.clear(); });

function open(user, routes) {
  const setGroupId = vi.fn();
  const calls = mockApi({ "GET /api/auth/providers": { discord: true }, ...routes });
  render(<MemoryRouter useTransitions={false} initialEntries={[`/join/${TOKEN}`]}><Routes>
    <Route path="/join/:token" element={<JoinPage user={user} apiBase="" setGroupId={setGroupId} />} />
    <Route path="/club" element={<p>the club page</p>} />
  </Routes></MemoryRouter>);
  return { calls, setGroupId, posts: () => calls.filter(c => c.method === "POST" && c.path === URL).length };
}

test("a visitor: the club, who asked them, and two ways to ask", async () => {
  const { posts } = open(null, { [`GET ${URL}`]: link(null) });
  expect(await screen.findByText("Matinee Club")).toBeInTheDocument();
  expect(screen.getByText(/Dee asked you along. Sign in or make an account to ask to join. You're in once somebody who runs the club says yes./)).toBeInTheDocument();
  expect(await screen.findByRole("link", { name: "Ask with Discord" })).toHaveAttribute("href", `/api/auth/discord/start?next=%2Fjoin%2F${TOKEN}`);
  expect(screen.getByRole("link", { name: "Ask with an email" })).toHaveAttribute("href", `/signin?next=%2Fjoin%2F${TOKEN}`);
  expect(posts()).toBe(0);
  expect(document.title).toContain("Club invite");
  expect(document.title).not.toContain("Matinee");
});

test("a guest is told their plans come along", async () => {
  open({ id: 3, name: "Guest", is_guest: true }, { [`GET ${URL}`]: link(null) });
  expect(await screen.findByText(/your plans come with you/)).toBeInTheDocument();
});

test("signed in: one press asks, and it says so", async () => {
  const { posts } = open(LOU, { [`GET ${URL}`]: link(NEW), [`POST ${URL}`]: link(ASKED) });
  expect(await screen.findByText(/They'll see you as Lou./)).toBeInTheDocument();
  expect(posts()).toBe(0);                                                                      // opening a link never asks by itself
  await userEvent.click(screen.getByRole("button", { name: "Ask to join" }));
  expect(await screen.findByRole("status")).toHaveTextContent("You've asked to join, Lou. Somebody who runs the club says yes or no. You'll get an email if it's a yes.");
  expect(posts()).toBe(1);
});

test("back from signing in, having pressed Ask, sends it", async () => {
  rememberAsk(TOKEN);
  let { posts } = open(LOU, { [`GET ${URL}`]: link(NEW), [`POST ${URL}`]: link({ status: "asked", email: false }) });
  expect(await screen.findByText(/You've asked to join, Lou/)).toBeInTheDocument();
  expect(screen.getByRole("status")).toHaveTextContent("Look here, or on your Clubs page, to see how it went.");
  expect(posts()).toBe(1);
  expect(takeAsk(TOKEN)).toBe(false);                                                            // once
  cleanup();
  expect(localStorage).toHaveLength(0);                                                          // another tab, or somebody else here later, finds nothing
  rememberAsk("another-link-entirely-123");
  ({ posts } = open(LOU, { [`GET ${URL}`]: link(NEW) }));
  await screen.findByRole("button", { name: "Ask to join" });
  expect(posts()).toBe(0);
});

test("coming back to it later says how it went", async () => {
  for (const [you, said] of [[ASKED, "You've asked. Somebody will say yes or no."], [{ status: "no", again: "2027-01-23T18:00:00+00:00" }, "Not this time. You can ask again from Jan 23."],
                             [{ status: "in", group_id: 7 }, "You're in already."]]) {
    rememberAsk(TOKEN);
    const { posts, setGroupId } = open(LOU, { [`GET ${URL}`]: link(you) });
    expect(await screen.findByRole("status")).toHaveTextContent(said);
    expect(posts()).toBe(0);
    if (you.status === "in") {
      await userEvent.click(screen.getByRole("button", { name: "Open the club" }));
      expect(setGroupId).toHaveBeenCalledWith(7);
      expect(screen.getByText("the club page")).toBeInTheDocument();
    }
    cleanup();
  }
});

test("a link that's stopped, and one with no room left", async () => {
  open(null, { [`GET ${URL}`]: reply(404, { error: "This link doesn't work anymore. Ask whoever sent it for a new one.", code: "stopped" }) });
  expect(await screen.findByRole("alert")).toHaveTextContent("This link doesn't work anymore. Ask whoever sent it for a new one.");
  expect(screen.queryByRole("link", { name: /^Ask/ })).toBeNull();
  cleanup();
  open(LOU, { [`GET ${URL}`]: link(NEW), [`POST ${URL}`]: reply(429, { error: "A lot of people are asking with this link. Try again in a few days.", code: "full" }) });
  await userEvent.click(await screen.findByRole("button", { name: "Ask to join" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Try again in a few days.");
});

test("signing in on the way: the email remembers the link", async () => {
  const calls = mockApi({ "GET /api/auth/providers": {}, "POST /api/auth/signup": { sent: true, email: "lou@x.test" } });
  renderPage(<Login apiBase="" next={`/join/${TOKEN}`} />);
  expect(screen.getByText("Once you're signed in, you can ask to join.")).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("Your Email"), "lou@x.test");
  await userEvent.type(screen.getByLabelText("Your Name"), "Lou");                                // most people with an invite are new here
  await userEvent.click(screen.getByRole("button", { name: "Email me a link" }));
  await screen.findByText("Check Your Email");
  expect(calls.find(c => c.method === "POST").body).toEqual({ email: "lou@x.test", name: "Lou", join: TOKEN });
});

test("the emailed link goes on to the invite, and asks nothing: somebody else may have typed the address in", async () => {
  const calls = mockApi({ "POST /api/auth/verify": { user: LOU, join: TOKEN }, "GET /api/auth/providers": {}, [`GET ${URL}`]: link(NEW) });
  renderPage(<Routes><Route path="/auth/verify" element={<VerifySignin apiBase="" onLogin={() => {}} />} />
    <Route path="/join/:token" element={<JoinPage user={LOU} apiBase="" setGroupId={() => {}} />} /></Routes>, { route: "/auth/verify?token=abc&join=1" });
  expect(screen.getByText(/Then you'll see the club you were invited to, and can ask to join./)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Continue" }));
  expect(await screen.findByRole("button", { name: "Ask to join" })).toBeInTheDocument();
  expect(screen.getByText(/Dee asked you along./)).toBeInTheDocument();
  expect(calls.filter(c => c.method === "POST").map(c => c.path)).toEqual(["/api/auth/verify"]);
});

test("the Clubs page says how your asks are going, and one can be taken back", async () => {
  const calls = mockApi({ "GET /api/me/invites": [], "GET /api/groups": [], "GET /api/theatres": [], "DELETE /api/me/asks/31": { ok: true },
            "GET /api/me/asks": [{ id: 31, name: "Matinee Club", status: "asked", again: null }, { id: 32, name: "Night Owls", status: "no", again: "2027-01-23T18:00:00+00:00" }],
            "GET /api/groups/discover": { groups: [{ id: 5, slug: "owls", name: "Night Owls", member_count: 3, membership_status: "refused" }], page: 1, pages: 1 } });
  renderPage(<GroupDiscovery apiBase="" setGroupId={() => {}} />);
  expect(await screen.findByText("Somebody will say yes or no.")).toBeInTheDocument();
  expect(screen.getByText("Not this time. You can ask again from Jan 23.")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Ask to join" })).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Take it back" }));                  // only the one that's waiting has it
  await waitFor(() => expect(calls.filter(c => c.path === "/api/me/asks" && c.method === "GET")).toHaveLength(2));
  expect(calls.some(c => c.method === "DELETE" && c.path === "/api/me/asks/31")).toBe(true);
});
