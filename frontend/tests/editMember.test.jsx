import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ClubSettings from "../src/components/ClubSettings";
import MeSettings from "../src/components/MeSettings";
import { HistoryTab } from "../src/components/ProfileLists";
import { kernelParts } from "../src/kernels";
import { ActivityPanel } from "../src/shell/Activity";
import { mockApi, renderPage, reply } from "./support";

// A club admin editing a member (Club settings → Members → Edit), and what the
// member sees of it: "is this yours?" in Settings and the bell, the list of
// changes, and the films their diary had that were playing here.

const group = { id: 1, slug: "club", name: "Club", theatres: [], trivia: {}, bingo: {}, notes: {}, quizzes: {} };
const show = (id, title, extra = {}) => ({ showtime_id: id, title, start_time: "2026-12-05T19:00:00", theatre: "AFI", theatre_slug: "afi", ...extra });
const ana = { id: 2, name: "Ana", own_name: "Ana", club_name: null, role: "member", kernels: 12, letterboxd: null, can_connect: true, can_give: true,
              watches: [show(7, "VERTIGO"), show(8, "PSYCHO", { taken_off: true })], log: [], kernels_max: 100 };
const EDIT = "/api/groups/club/members/2/edit";

async function openEdit(view = ana, answer) {
  let now = view;
  const calls = mockApi({
    "GET /api/theatres": [], "GET /api/groups/club/game-posts": { waiting: [] },
    "GET /api/groups/club/members": [{ id: 11, status: "active", role: "admin", user: { id: 1, name: "Adm" } },
                                     { id: 12, status: "active", role: "member", user: { id: 2, name: "Ana", letterboxd_username: "ana", letterboxd_connected: true } }],
    [`GET ${EDIT}`]: () => now, [`POST ${EDIT}`]: body => (answer ? answer(body) : (now = { ...now })),
    "GET /api/groups/club/screenings": [show(9, "HIGH NOON"), show(7, "VERTIGO")],
    "DELETE /api/groups/club/members/2": {},
  });
  renderPage(<ClubSettings group={group} apiBase="" viewerId={1} isAdmin onChanged={() => {}} />);
  await userEvent.click(await screen.findByRole("button", { name: "Edit Ana" }));
  const sheet = await screen.findByRole("dialog", { name: "Edit Ana" });
  await within(sheet).findByRole("combobox", { name: "Role" });
  return { calls, sheet: within(sheet), sent: () => calls.filter(c => c.method === "POST" && c.path === EDIT).map(c => c.body) };
}

test("an admin edits a member: each change saves at once", async () => {
  const { sheet, sent } = await openEdit();
  await userEvent.selectOptions(sheet.getByRole("combobox", { name: "Role" }), "organizer");
  await userEvent.type(sheet.getByRole("textbox", { name: "Name in this club" }), "Nana{Enter}");
  expect(sheet.getByRole("button", { name: "Give" })).toBeDisabled();                 // not without a reason
  await userEvent.type(sheet.getByRole("textbox", { name: "What for?" }), "Ran the raffle");
  await userEvent.click(sheet.getByRole("button", { name: "Take back" }));
  await userEvent.type(sheet.getByRole("textbox", { name: "Their Letterboxd username" }), "ana_films");
  await userEvent.click(sheet.getByRole("button", { name: "Connect" }));
  expect(sent()).toEqual([{ do: "role", role: "organizer" }, { do: "name", name: "Nana" },
                          { do: "kernels", amount: -5, note: "Ran the raffle" }, { do: "letterboxd", username: "ana_films" }]);
  expect(await sheet.findByText("✓ Connected")).toBeInTheDocument();
});

test("watches: take one off, put one back, and add one by its film", async () => {
  const { sheet, sent } = await openEdit();
  await userEvent.click(sheet.getByRole("button", { name: "Take off" }));
  await userEvent.click(sheet.getByRole("button", { name: "Put back" }));
  await userEvent.type(sheet.getByRole("searchbox"), "high noon{Enter}");
  const found = within(await sheet.findByRole("list", { name: "Screenings to add" }));
  expect(found.getAllByRole("listitem")).toHaveLength(1);                             // not the one they have
  await userEvent.click(found.getByRole("button", { name: "Add" }));
  expect(sent()).toEqual([{ do: "watch_off", showtime_id: 7 }, { do: "watch", showtime_id: 8 }, { do: "watch", showtime_id: 9 }]);
  expect(await sheet.findByRole("list", { name: "Their watch history" })).toBeInTheDocument();
});

test("the list of changes, with Undo only where it still works; a refusal is said", async () => {
  const log = [{ id: 5, kind: "kernels", text: "+5 🍿: Raffle", by: "Adm", at: "2026-12-20T12:00:00Z", undone: null, can_undo: true },
               { id: 4, kind: "name", text: "Name here: Nana", by: "Adm", at: "2026-12-19T12:00:00Z", undone: "Undone by Ana", can_undo: false }];
  const { sheet, sent } = await openEdit({ ...ana, log }, () => reply(409, { error: "That was undone already." }));
  expect(sheet.getAllByRole("button", { name: /^Undo/ })).toHaveLength(1);
  await userEvent.click(sheet.getByRole("button", { name: "Undo: +5 🍿: Raffle" }));
  expect(sent()).toEqual([{ do: "undo", edit_id: 5 }]);
  expect(await sheet.findByText("That was undone already.")).toBeInTheDocument();
});

test("your own kernels aren't yours to give, and a diary only they can connect says so", async () => {
  const { sheet } = await openEdit({ ...ana, can_give: false, can_connect: false });
  expect(sheet.queryByRole("button", { name: "Give" })).toBeNull();
  expect(sheet.getByText(/another admin can/)).toBeInTheDocument();
  expect(sheet.getByText(/Only they can connect one now/)).toBeInTheDocument();
  expect(sheet.queryByText(/another club/)).toBeNull();
});

test("a diary they connected themselves: disconnecting asks first, and it can't be replaced", async () => {
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  const { sheet, sent } = await openEdit({ ...ana, letterboxd: { username: "ana", connected: true, by_admin: false }, can_connect: false });
  expect(sheet.queryByRole("textbox", { name: "Their Letterboxd username" })).toBeNull();
  await userEvent.click(sheet.getByRole("button", { name: "Disconnect" }));
  expect(confirm).toHaveBeenCalledTimes(1);
  expect(sent()).toEqual([]);
  confirm.mockRestore();
});

test("removing someone is in Edit too, after asking", async () => {
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
  const { sheet, calls } = await openEdit();
  await userEvent.click(sheet.getByRole("button", { name: "Remove from the club" }));
  await waitFor(() => expect(calls.some(c => c.method === "DELETE" && c.path === "/api/groups/club/members/2")).toBe(true));
  expect(screen.queryByRole("dialog")).toBeNull();
  confirm.mockRestore();
});

// ── The member's side ──
const user = { id: 2, name: "Ana", email: "ana@x.test", is_guest: false, avatar_kind: "initials", discord_linked: false };
const lb = { connected: true, username: "ana", checkin: "ask", set_by: null, at_theatre: 0, watchlist: {} };
function me(letterboxd, more = {}) {
  const calls = mockApi({ "GET /api/me/letterboxd": letterboxd, "GET /api/me/taste": null, "GET /api/me/notifications": null, "GET /api/me/calendar": null,
                          "GET /api/auth/providers": {}, "GET /api/me/share-prefs": { available: false }, "GET /api/me/changes": { items: [] }, ...more });
  renderPage(<MeSettings user={user} apiBase="" />, { shell: { setUser: () => {} } });
  return calls;
}

test("a Letterboxd an admin connected: it's mine, or not my account", async () => {
  const calls = me({ ...lb, set_by: { club: "Club", by: "Adm" } }, { "POST /api/me/letterboxd/owner": { ...lb, connected: false, username: "" } });
  expect(await screen.findByText(/It counts in Club only/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Disconnect" })).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Not my account" }));
  expect(calls.find(c => c.path === "/api/me/letterboxd/owner").body).toEqual({ mine: false });
  expect(await screen.findByRole("textbox", { name: "Letterboxd username" })).toHaveValue("");
});

test("films in your diary that were playing here: filled in when there's one place it could be, saved only when you say", async () => {
  const items = [{ id: 31, title: "HOME ALONE", watched_on: "2026-12-05", pick: 7, options: [show(7, "HOME ALONE")] },
                 { id: 32, title: "SUSPIRIA", watched_on: "2026-12-06", pick: null, options: [show(8, "SUSPIRIA"), show(9, "SUSPIRIA", { theatre: "Suns" })] },
                 { id: 33, title: "PSYCHO", watched_on: "2026-12-07", pick: 10, options: [show(10, "PSYCHO")] }];
  const calls = me({ ...lb, at_theatre: 3 }, { "GET /api/me/letterboxd/theatre": { items }, "POST /api/me/letterboxd/theatre": { ...lb, added: 2 } });
  await userEvent.click(await screen.findByRole("button", { name: "Take a look" }));
  expect(await screen.findByRole("combobox", { name: "Where you saw HOME ALONE" })).toHaveValue("7");
  expect(screen.getByRole("combobox", { name: "Where you saw SUSPIRIA" })).toHaveValue("");       // two theatres: you say
  await userEvent.selectOptions(screen.getByRole("combobox", { name: "Where you saw SUSPIRIA" }), "9");
  await userEvent.selectOptions(screen.getByRole("combobox", { name: "Where you saw PSYCHO" }), "");
  await userEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(calls.find(c => c.method === "POST").body).toEqual({ seen: { 31: 7, 32: 9 }, asked: [31, 32, 33] });
  expect(await screen.findByText("✓ 2 added to your history")).toBeInTheDocument();
  expect(screen.queryByText("Seen at a theatre?")).toBeNull();
});

test("what admins changed for you, with Undo for what's yours to undo", async () => {
  const item = { id: 5, kind: "name", headline: "Adm changed your name in Club to Nana", detail: "", club: "Club", at: "2026-12-20T12:00:00Z", undone: null, can_undo: true };
  const calls = me(lb, { "GET /api/me/changes": { items: [item] }, "POST /api/me/changes/5/undo": { items: [{ ...item, can_undo: false, undone: "You undid it" }] } });
  const list = within(await screen.findByRole("group", { name: "Changes by club admins" }));
  await userEvent.click(list.getByRole("button", { name: /^Undo/ }));
  expect(await list.findByText(/You undid it/)).toBeInTheDocument();
  expect(calls.some(c => c.path === "/api/me/changes/5/undo")).toBe(true);
  expect(document.getElementById("settings-changes")).toBeTruthy();                                // the bell's link
});

test("the bell asks whether it's yours", async () => {
  const alert = { id: 1, kind: "member_edit", headline: "Adm connected your Letterboxd: @ana", detail: "", icon: "🪪", link: "/me", created_at: "2026-12-20T12:00:00Z", read: true, needs_answer: true };
  const items = [alert, { ...alert, id: 2, headline: "Adm made you an organizer", needs_answer: false }];
  let answered = false;
  const calls = mockApi({ "GET /api/notifications": () => ({ unread: 0, items: answered ? [items[1]] : items }),
                          "POST /api/me/letterboxd/owner": () => { answered = true; return lb; } });
  renderPage(<ActivityPanel user={user} apiBase="" groupId={null}
                            activity={{ tab: "mine", setTab: () => {}, close: () => {}, seeMine: () => {}, seeClub: () => {} }} />);
  await userEvent.click(await screen.findByRole("button", { name: "It's mine" }));                // one alert asks
  expect(calls.find(c => c.method === "POST").body).toEqual({ mine: true });
  await waitFor(() => expect(screen.queryByRole("button", { name: "It's mine" })).toBeNull());
});

test("a watch an admin took off has no buttons to put it back", async () => {
  mockApi({ "GET /api/users/2/history": { own: true, items: [show(7, "VERTIGO", { status: "missed", taken_off: true }), show(8, "PSYCHO", { status: "went" })] } });
  renderPage(<HistoryTab userId={2} apiBase="" onOpen={() => {}} />);
  expect(await screen.findByText("Taken off by a club admin")).toBeInTheDocument();
  expect(screen.getAllByRole("button", { name: "Went" })).toHaveLength(1);
});

test("kernels from an admin show only when there are some", () => {
  const k = { polls: 0, going_out: 5, trivia: 0, bingo: 0, games: 0, challenges: 0, members: 0 };
  expect(kernelParts({ ...k, admin: 0 })).not.toMatch("admin");
  expect(kernelParts({ ...k, admin: 5 })).toMatch("from a club admin 5");
});
