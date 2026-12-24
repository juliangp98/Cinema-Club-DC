import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { clearCache } from "../src/api";
import MembersTools from "../src/components/MembersTools";
import GroupDiscovery from "../src/pages/GroupDiscovery";
import InvitePage from "../src/pages/InvitePage";
import { mockApi, renderPage, reply } from "./support";

// Club invites: the emailed link's page, and the ones waiting on the Clubs page.

beforeEach(clearCache);

const CLUB = { "GET /api/auth/invite/tok": { club: { name: "Night Owls", emoji: "🦉", photo_url: null } } };

function openLink(user = null) {
  const done = { onLogin: vi.fn(), setGroupId: vi.fn() };
  renderPage(<Routes>
    <Route path="/invite/:token" element={<InvitePage user={user} apiBase="" {...done} />} />
    <Route path="/club" element={<p>the club page</p>} />
  </Routes>, { route: "/invite/tok" });
  return done;
}

test("a new person names themselves and is in", async () => {
  const calls = mockApi({ ...CLUB, "POST /api/auth/accept-invite": { user: { id: 7, name: "Newt" }, group_id: 4 } });
  const { onLogin, setGroupId } = openLink();
  expect(await screen.findByText("Night Owls")).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("Your name"), "Newt");
  await userEvent.click(screen.getByRole("button", { name: "Join the club" }));
  expect(await screen.findByText("the club page")).toBeInTheDocument();
  expect(calls.at(-1).body).toEqual({ token: "tok", name: "Newt" });
  expect(onLogin).toHaveBeenCalledWith({ id: 7, name: "Newt" });
  expect(setGroupId).toHaveBeenCalledWith(4);
});

test("someone signed in joins as themselves, with nothing to fill in", async () => {
  mockApi({ ...CLUB, "POST /api/auth/accept-invite": { user: { id: 2, name: "Vic" }, group_id: 4 } });
  openLink({ id: 2, name: "Vic" });
  expect(await screen.findByText("You'll join as Vic.")).toBeInTheDocument();
  expect(screen.queryByLabelText("Your name")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Join the club" }));
  expect(await screen.findByText("the club page")).toBeInTheDocument();
});

test("a guest names themselves too", async () => {
  mockApi(CLUB);
  openLink({ id: 3, name: "Guest", is_guest: true });
  expect(await screen.findByLabelText("Your name")).toBeInTheDocument();
});

test("an old link says what to do instead", async () => {
  mockApi({ "GET /api/auth/invite/tok": reply(404, { error: "This invite has expired or was already used.", code: "expired" }) });
  openLink();
  expect(await screen.findByRole("alert")).toHaveTextContent("expired");
  expect(screen.getByRole("link", { name: "Sign in or sign up" })).toHaveAttribute("href", "/signin?next=%2Fgroups");
  expect(screen.queryByRole("button", { name: "Join the club" })).toBeNull();
});

test("invitations wait at the top of the Clubs page for a yes or a no", async () => {
  let waiting = [{ id: 4, slug: "owls", name: "Night Owls", member_count: 3 }, { id: 5, slug: "prints", name: "Film Prints", member_count: 1 }];
  const setGroupId = vi.fn();
  const answer = slug => body => { waiting = waiting.filter(g => g.slug !== slug); return { status: body.accept ? "active" : "declined" }; };
  const calls = mockApi({
    "GET /api/me/invites": () => waiting, "GET /api/groups": [], "GET /api/theatres": [],
    "GET /api/groups/discover": { groups: [], page: 1, pages: 1 },
    "POST /api/groups/owls/invite": answer("owls"), "POST /api/groups/prints/invite": answer("prints"),
  });
  renderPage(<GroupDiscovery apiBase="" setGroupId={setGroupId} />);
  const card = async name => (await screen.findAllByRole("article")).find(a => a.textContent.includes(name));
  await userEvent.click(within(await card("Film Prints")).getByRole("button", { name: "No thanks" }));
  await waitFor(() => expect(screen.queryByText("Film Prints")).toBeNull());
  expect(calls.find(c => c.path === "/api/groups/prints/invite").body).toEqual({ accept: false });
  expect(setGroupId).not.toHaveBeenCalled();
  await userEvent.click(within(await card("Night Owls")).getByRole("button", { name: "Join" }));
  await waitFor(() => expect(screen.queryByText("Invitations")).toBeNull());
  expect(setGroupId).toHaveBeenCalledWith(4);
});

test("an admin sees who's been invited, by address, and can take it back", async () => {
  let members = [{ id: 31, status: "invited", role: "member", user: { id: null, name: "new@x.test" } }];
  const calls = mockApi({
    "GET /api/theatres": [], "GET /api/groups/club/members": () => members, "GET /api/groups/club/game-posts": { waiting: [], skipped: [] },
    "DELETE /api/groups/club/invites/31": () => { members = []; return { ok: true }; },
  });
  renderPage(<MembersTools group={{ id: 1, slug: "club", name: "Club" }} viewerId={1} apiBase="" isAdmin />);
  expect(await screen.findByText("new@x.test")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Withdraw" }));
  await waitFor(() => expect(screen.queryByText("new@x.test")).toBeNull());
  expect(calls.some(c => c.method === "DELETE" && c.path === "/api/groups/club/invites/31")).toBe(true);
});
