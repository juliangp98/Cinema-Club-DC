import { useState } from "react";
import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import MeSettings from "../src/components/MeSettings";
import ClubSettings from "../src/components/ClubSettings";
import ClubDiscord from "../src/components/ClubDiscord";
import { SwitchRow } from "../src/ui/Settings";
import { mockApi, renderPage, reply, answerAsk } from "./support";

// Settings (7g): one standard (ui/Settings — sections, rows, switches, one
// "Saved"), your Settings by category on Me, and a club's by category.

const user = { id: 1, name: "Ana", email: "ana@x.test", is_guest: false, avatar_kind: "initials", avatar_color: "#e8a838",
               discord_linked: false, bio: "" };
const notify = {
  channels: { discord: false, email: true, push: false }, available: { discord: false, email: true, push: false }, push_ready: false,
  types: { showings: true, attendance: false, trivia_daily: false },
  types_info: [
    { key: "showings", label: "A film on your watchlist is booked or announced", hint: "h", group: "films", group_label: "Your films" },
    { key: "attendance", label: '"Did you make it?" DMs', hint: "h", group: "going", group_label: "Going out" },
    { key: "trivia_daily", label: "The question of the day is up", hint: "h", group: "games", group_label: "Games" },
  ],
  searches: [{ id: 3, label: "Horror · AFI", path: "/browse?genres=horror" }],
};
const taste = { options: { genres: [], ways: [], theatres: [] }, genres: [], avoid: [], ways: [], theatres: [], movies: [], people: [],
                hidden: [], public: false, set: false, summary: {} };

function server() {
  return mockApi({
    "GET /api/me/notifications": notify, "PUT /api/me/notifications": body => ({ ...notify, types: { ...notify.types, ...body.types } }),
    "GET /api/me/taste": taste, "PUT /api/me/taste": body => ({ ...taste, ...body }),
    "GET /api/me/letterboxd": { connected: false }, "GET /api/auth/providers": { discord: false },
    "GET /api/me/calendar": null, "GET /api/me/share-prefs": { available: false, reason: "not_linked" },
    "PUT /api/auth/profile": body => ({ user: { ...user, ...body } }),
  });
}

test("a switch row is a labelled switch", async () => {
  const onChange = vi.fn();
  renderPage(<SwitchRow label="Email" hint="Alerts by email." checked={false} onChange={onChange} />);
  const sw = screen.getByRole("switch", { name: "Email" });
  expect(sw).not.toBeChecked();
  await userEvent.click(sw);
  expect(onChange).toHaveBeenCalledWith(true);
});

test("your settings: a section menu, alerts by category, privacy in one place, saved as you go", async () => {
  const calls = server();
  const setUser = vi.fn();
  renderPage(<MeSettings user={user} apiBase="" />, { shell: { setUser } });
  const menu = screen.getByRole("navigation", { name: "Settings sections" });
  expect(within(menu).getAllByRole("link").map(a => a.textContent))
    .toEqual(["Profile", "Your taste", "Notifications", "Connections", "Privacy and sharing", "Account"]);
  expect(within(menu).getByRole("link", { name: "Notifications" })).toHaveAttribute("href", "/#settings-notify");

  for (const g of ["Where alerts reach you", "Your films", "Going out", "Games", "Saved searches"]) {
    expect(await screen.findByRole("group", { name: g })).toBeInTheDocument();
  }
  await userEvent.click(screen.getByRole("switch", { name: "The question of the day is up" }));
  expect(calls.at(-1)).toEqual({ method: "PUT", path: "/api/me/notifications", body: { types: { trivia_daily: true } } });
  expect(await screen.findByRole("status")).toHaveTextContent("Saved");

  const privacy = screen.getByRole("region", { name: "Privacy and sharing" });
  await userEvent.click(within(privacy).getByRole("switch", { name: "Show my taste on my profile" }));
  expect(calls.at(-1)).toEqual({ method: "PUT", path: "/api/me/taste", body: { public: true } });

  const adds = within(privacy).getByRole("switch", { name: "Show what my films add up to" });
  expect(adds).toBeChecked();
  await userEvent.click(adds);
  expect(calls.at(-1)).toEqual({ method: "PUT", path: "/api/auth/profile", body: { stats_shown: false } });

  const name = screen.getByRole("textbox", { name: "Name" });
  await userEvent.clear(name);
  await userEvent.type(name, "Ana B.{Enter}");                                 // saved when you leave the box
  expect(calls.at(-1)).toEqual({ method: "PUT", path: "/api/auth/profile", body: { name: "Ana B." } });
  expect(setUser).toHaveBeenCalledWith(expect.objectContaining({ name: "Ana B." }));
});

test("an account with no email isn't offered email, nor told to add one: there's no way to", async () => {
  mockApi({ ...settingsRoutes, "GET /api/me/letterboxd": noLists, "GET /api/me/notifications": { ...notify, available: { discord: true, email: false, push: false } } });
  renderPage(<MeSettings user={{ ...user, email: null, discord_linked: true }} apiBase="" />);
  expect(await screen.findByRole("switch", { name: "Discord DMs" })).toBeEnabled();
  expect(screen.queryByRole("switch", { name: "Email" })).toBeNull();
  expect(screen.queryByText(/[Aa]dd an (email )?address/)).toBeNull();
});

test("linking Discord: signing in there, or the code the bot asks for", async () => {
  mockApi({ ...settingsRoutes, "GET /api/me/letterboxd": noLists, "GET /api/auth/providers": { discord: true }, "POST /api/me/discord-link-code": { code: "ABC234" } });
  renderPage(<MeSettings user={user} apiBase="" />);
  expect(await screen.findByRole("link", { name: "Connect Discord" })).toHaveAttribute("href", "/api/auth/discord/start?mode=connect");
  await userEvent.click(screen.getByRole("button", { name: "Get a code" }));
  expect(await screen.findByText("ABC234")).toBeInTheDocument();
});

test("a club's theatres: follow them, and choose which announce new showtimes in Discord", async () => {
  const group = { id: 1, slug: "club", name: "Club", discord: true, theatres: ["afi", "suns"], announce_theatres: ["suns"],
                  trivia: { enabled: false }, bingo: { enabled: false }, notes: { enabled: false }, quizzes: {} };
  const calls = mockApi({ "GET /api/theatres": [{ slug: "afi", name: "AFI Silver", short_name: "AFI" }, { slug: "suns", name: "Suns Cinema", short_name: "SUNS" }],
                          "GET /api/groups/club/members": [], "GET /api/groups/club/game-posts": { waiting: [], skipped: [] },
                          "PUT /api/groups/club": body => ({ ...group, ...body }) });
  renderPage(<ClubSettings group={group} apiBase="" viewerId={1} isAdmin={false} onChanged={() => {}} />);
  const posts = await screen.findByRole("group", { name: "New showtimes in Discord" });
  expect(within(posts).getByRole("switch", { name: "Suns Cinema" })).toBeChecked();
  await userEvent.click(within(posts).getByRole("switch", { name: "AFI Silver" }));
  expect(calls.at(-1).body).toEqual({ announce_theatres: ["suns", "afi"] });
  await userEvent.click(within(screen.getByRole("group", { name: "Followed theatres" })).getByRole("button", { name: "AFI" }));
  expect(calls.at(-1).body).toEqual({ theatres: ["suns"] });                   // saved as you pick (no Save button)
});

// A club whose page refreshes after every save, as it does in the app.
function clubAt(put) {
  let group = { id: 1, slug: "club", name: "Club", description: "", discord: true, theatres: ["afi", "suns"], announce_theatres: [],
                trivia: { enabled: false }, bingo: { enabled: false }, notes: { enabled: false }, quizzes: {} };
  const calls = mockApi({ "GET /api/theatres": [{ slug: "afi", name: "AFI Silver", short_name: "AFI" }, { slug: "suns", name: "Suns Cinema", short_name: "SUNS" }],
                          "GET /api/groups/club/members": [], "GET /api/groups/club/game-posts": { waiting: [], skipped: [] },
                          "PUT /api/groups/club": put || (body => ({ ...body })) });
  function Club() {
    const [g, setG] = useState(group);
    return <ClubSettings group={g} apiBase="" viewerId={1} isAdmin onChanged={d => setG(prev => ({ ...prev, ...d }))} />;
  }
  renderPage(<Club />);
  return calls;
}

test("a club's settings: saving one doesn't wipe what you're typing in another", async () => {
  let go;
  clubAt(async body => { await new Promise(r => { go = r; }); return body; });
  await userEvent.click(screen.getByRole("switch", { name: "Listed on the Clubs page" }));
  await userEvent.type(screen.getByRole("textbox", { name: "Description" }), "Noir on Tuesdays");
  await act(async () => go());
  expect(await screen.findByText("Saved")).toBeInTheDocument();
  expect(screen.getByRole("textbox", { name: "Description" })).toHaveValue("Noir on Tuesdays");
});

test("the site's home club has no Delete button; any other club does", async () => {
  clubAt();
  expect(await screen.findByRole("button", { name: "Delete club" })).toBeInTheDocument();
  cleanup();
  renderPage(<ClubSettings group={{ id: 1, slug: "club", name: "Club", is_home: true, theatres: [], announce_theatres: [], trivia: {}, bingo: {}, notes: {}, quizzes: {} }}
                           apiBase="" viewerId={1} isAdmin onChanged={() => {}} />);
  expect(await screen.findByText("This is the site's home club, so it stays.")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Delete club" })).toBeNull();
});

test("someone an admin removed: an admin lets them back in; an organizer can't", async () => {
  const members = [{ id: 1, user: { id: 5, name: "Rae" }, status: "removed", role: "member", was_removed: true },
                   { id: 2, user: { id: 6, name: "Sol" }, status: "pending", role: "member", was_removed: true }];
  const group = { id: 1, slug: "club", name: "Club", theatres: [], announce_theatres: [], trivia: {}, bingo: {}, notes: {}, quizzes: {} };
  const calls = mockApi({ "GET /api/theatres": [], "GET /api/groups/club/members": members, "GET /api/groups/club/game-posts": { waiting: [], skipped: [] },
                          "POST /api/groups/club/members/5/approve": {} });
  const page = admin => renderPage(<ClubSettings group={group} apiBase="" viewerId={1} isAdmin={admin} onChanged={() => {}} />);
  page(true);
  await userEvent.click(await screen.findByRole("button", { name: "Let back in" }));
  expect(calls.some(c => c.path.endsWith("/members/5/approve"))).toBe(true);
  expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument();
  cleanup();
  members.shift();                      // the server doesn't list removed people to organizers
  page(false);
  expect(await screen.findByText(/an admin answers this one/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
});

test("someone who left: an admin can let them back in, and an organizer can once they've asked", async () => {
  const members = [{ id: 1, user: { id: 5, name: "Rae" }, status: "removed", role: "member", left_before: true },
                   { id: 2, user: { id: 6, name: "Sol" }, status: "pending", role: "member", left_before: true }];
  const group = { id: 1, slug: "club", name: "Club", theatres: [], announce_theatres: [], trivia: {}, bingo: {}, notes: {}, quizzes: {} };
  mockApi({ "GET /api/theatres": [], "GET /api/groups/club/members": members, "GET /api/groups/club/game-posts": { waiting: [], skipped: [] } });
  const page = admin => renderPage(<ClubSettings group={group} apiBase="" viewerId={1} isAdmin={admin} onChanged={() => {}} />);
  page(true);
  expect(await screen.findByText("Left or removed (1)")).toBeInTheDocument();
  expect(screen.getByText("Left")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Let back in" })).toBeInTheDocument();
  cleanup();
  members.shift();
  page(false);
  expect(await screen.findByText("Left the club before")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument();
});

test("a club's settings: two quick switches both stick, one save after the other", async () => {
  const waiting = [];
  const calls = clubAt(async body => { await new Promise(r => waiting.push(r)); return body; });
  const saves = () => calls.filter(c => c.method === "PUT").map(c => c.body);
  const posts = within(await screen.findByRole("group", { name: "New showtimes in Discord" }));
  await userEvent.click(posts.getByRole("switch", { name: "AFI Silver" }));
  await userEvent.click(posts.getByRole("switch", { name: "Suns Cinema" }));
  expect(saves()).toEqual([{ announce_theatres: ["afi"] }]);
  await act(async () => waiting[0]());
  await waitFor(() => expect(saves()).toEqual([{ announce_theatres: ["afi"] }, { announce_theatres: ["afi", "suns"] }]));
  expect(posts.getByRole("switch", { name: "Suns Cinema" })).toBeChecked();         // the first answer didn't undo it
  await act(async () => waiting[1]());
  expect(posts.getByRole("switch", { name: "AFI Silver" })).toBeChecked();
  expect(posts.getByRole("switch", { name: "Suns Cinema" })).toBeChecked();
});

test("a club's settings: a theatre that didn't save goes back", async () => {
  clubAt(() => reply(400, { error: "Pick at least one theatre." }));
  const followed = within(await screen.findByRole("group", { name: "Followed theatres" }));
  await userEvent.click(followed.getByRole("button", { name: "AFI" }));
  expect(await screen.findByText("Pick at least one theatre.")).toBeInTheDocument();
  expect(followed.getByRole("button", { name: "AFI" })).toHaveAttribute("aria-pressed", "true");
});

// Letterboxd's export (Connections → Letterboxd): one file brings in the history and the watchlist; the first asks about alerts.
const noLists = { connected: false, username: "", watchlist: { on: false, films: 0, matched: 0, alerts: null, imported_at: null },
  history: { on: false, imported_at: null, diary: 0, since: null, films: 0 } };
const withFile = alerts => ({ ...noLists, watchlist: { on: true, films: 312, matched: 41, alerts, imported_at: "2026-10-19T14:00:00Z" },
  history: { on: true, imported_at: "2026-10-19T14:00:00Z", diary: 1204, since: 2016, films: 96 } });
const settingsRoutes = {
  "GET /api/me/notifications": notify, "GET /api/me/taste": taste, "GET /api/auth/providers": { discord: false }, "GET /api/me/calendar": null,
  "GET /api/me/share-prefs": { available: false, reason: "not_linked" },
};

test("Letterboxd's file: the history and the watchlist, the alerts question, and taking either out", async () => {
  const calls = mockApi({
    ...settingsRoutes, "GET /api/me/letterboxd": noLists,
    "POST /api/me/letterboxd/export": () => ({ ...withFile(null), ask_alerts: true, said: ["1,204 films in your diary since 2016.", "Only you can see it."] }),
    "PUT /api/me/letterboxd": body => withFile(body.watch_alerts),
    "DELETE /api/me/letterboxd/watchlist": () => ({ ...withFile(false), watchlist: noLists.watchlist }),
    "DELETE /api/me/letterboxd/export": noLists,
  });
  renderPage(<MeSettings user={user} apiBase="" />);
  const group = await screen.findByRole("group", { name: "Letterboxd" });
  expect(within(group).getByText("Diary")).toBeInTheDocument();
  expect(within(group).getByRole("link", { name: "Settings → Import & Export" })).toHaveAttribute("href", expect.stringContaining("letterboxd.com/settings/data"));
  expect(within(group).getByText(/only you can see it, and nothing gets posted/)).toBeInTheDocument();

  const file = new File(["PK"], "letterboxd-ana.zip", { type: "application/zip" });
  await userEvent.upload(screen.getByLabelText("Letterboxd export file"), file);
  const sent = calls.find(c => c.method === "POST" && c.path === "/api/me/letterboxd/export");
  expect(sent.body).toBeInstanceOf(FormData);
  expect(sent.body.get("file").name).toBe("letterboxd-ana.zip");
  expect(await screen.findByText(/1,204 films in your diary since 2016 · 96 more films you've seen or rated · brought in Oct 19/)).toBeInTheDocument();
  expect(screen.getByText(/312 films · 41 in our listings/)).toBeInTheDocument();
  expect(within(screen.getByRole("status", { name: "What came in" })).getByText("Only you can see it.")).toBeInTheDocument();

  const ask = screen.getByRole("group", { name: "Alert you about these like your watchlist?" });
  await userEvent.click(within(ask).getByRole("button", { name: "Just For you" }));
  expect(calls.at(-1)).toEqual({ method: "PUT", path: "/api/me/letterboxd", body: { watch_alerts: false } });
  const choice = await screen.findByRole("group", { name: "Alerts for Letterboxd watchlist films" });
  expect(within(choice).getByRole("button", { name: "Just For you" })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByRole("button", { name: "Bring in a newer file" })).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "Turn off" }));
  await answerAsk("Turn off your Letterboxd watchlist?", "Turn off");
  expect(calls.at(-1)).toMatchObject({ method: "DELETE", path: "/api/me/letterboxd/watchlist" });
  await userEvent.click(await screen.findByRole("button", { name: "Remove the history you brought in" }));
  await answerAsk("Remove the history you brought in?", "Remove");
  expect(calls.at(-1)).toMatchObject({ method: "DELETE", path: "/api/me/letterboxd/export" });
  expect(await screen.findByRole("button", { name: "Choose the file" })).toBeInTheDocument();
  expect(screen.queryByRole("status", { name: "What came in" })).toBeNull();
});

test("a file that isn't Letterboxd's: said in the server's words, and nothing changes", async () => {
  mockApi({ ...settingsRoutes, "GET /api/me/letterboxd": noLists,
    "POST /api/me/letterboxd/export": () => reply(400, { error: "That isn't Letterboxd's export." }) });
  renderPage(<MeSettings user={user} apiBase="" />);
  await userEvent.upload(await screen.findByLabelText("Letterboxd export file"), new File(["x"], "notes.zip", { type: "application/zip" }));
  expect(await screen.findByText("That isn't Letterboxd's export.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Choose the file" })).toBeEnabled();
});

// Club settings → Discord: connect the club's server in two steps (add the
// bot; a one-time code for /setup), see it once it's connected, disconnect.
test("connecting a club's Discord server", async () => {
  const group = { id: 2, slug: "film-friends", name: "Film Friends" };
  let connected = false;
  const status = () => (connected
    ? { connected: true, home: false, invite_url: "https://discord.com/oauth2/authorize?client_id=1",
        server: { name: "Film Friends", channel: "films", missing: ["Manage Webhooks"], members: 12, linked: 3 } }
    : { connected: false, home: false, invite_url: "https://discord.com/oauth2/authorize?client_id=1" });
  const calls = mockApi({
    "GET /api/groups/film-friends/discord": () => status(),
    "POST /api/groups/film-friends/discord/code": { code: "ABCD2345", minutes: 30 },
    "DELETE /api/groups/film-friends/discord": () => { connected = false; return status(); },
  });
  const run = (fn) => fn();
  const { unmount } = renderPage(<ClubDiscord group={group} apiBase="" isAdmin run={run} onSwitch={() => () => {}} />);
  const add = await screen.findByRole("link", { name: "Add to Discord" });
  expect(add).toHaveAttribute("href", "https://discord.com/oauth2/authorize?client_id=1");
  await userEvent.click(screen.getByRole("button", { name: "Make a code" }));
  expect(await screen.findByLabelText("Setup command")).toHaveValue("/setup code:ABCD2345");
  expect(screen.getByText(/It works once, for 30 minutes/)).toBeInTheDocument();
  unmount();

  connected = true;
  const second = renderPage(<ClubDiscord group={group} apiBase="" isAdmin run={run} onSwitch={() => () => {}} />);
  expect(await screen.findByText(/Posts in #films · 3 members here are in the server/)).toBeInTheDocument();
  expect(screen.getByRole("note")).toHaveTextContent("Give it: Manage Webhooks");
  await userEvent.click(screen.getByRole("button", { name: "Disconnect" }));
  await answerAsk("Disconnect Film Friends?", "Disconnect");
  expect(calls.at(-1)).toMatchObject({ method: "DELETE", path: "/api/groups/film-friends/discord" });
  expect(await screen.findByRole("button", { name: "Make a code" })).toBeInTheDocument();
  second.unmount();

  const third = renderPage(<ClubDiscord group={group} apiBase="" isAdmin={false} run={run} onSwitch={() => () => {}} />);   // organizers: where things stand
  expect(await screen.findByText(/A club admin can connect one here/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Make a code" })).toBeNull();
  third.unmount();

  mockApi({ "GET /api/groups/film-friends/discord": { connected: true, home: true, invite_url: null } });
  renderPage(<ClubDiscord group={group} apiBase="" isAdmin run={run} onSwitch={() => () => {}} />);                     // home, not registered yet
  expect(await screen.findByText(/The bot registers it when it starts/)).toBeInTheDocument();
});

test("whether films people post in Discord count is a club admin's choice", async () => {
  mockApi({ "GET /api/groups/film-friends/discord": { connected: true, home: false, server: { name: "Film Friends", channel: "films", missing: [], members: 12, linked: 3 } } });
  const onCount = vi.fn();
  const group = { id: 2, slug: "film-friends", name: "Film Friends", count_posts: false };
  const onSwitch = field => v => onCount(field, v);
  const { unmount } = renderPage(<ClubDiscord group={group} apiBase="" isAdmin run={fn => fn()} onSwitch={onSwitch} />);
  const films = await screen.findByRole("switch", { name: "Count films people post" });
  expect(films).not.toBeChecked();
  expect(screen.getByText(/read by an AI service \(Groq\)/)).toBeInTheDocument();
  await userEvent.click(films);
  expect(onCount).toHaveBeenCalledWith("count_posts", true);
  unmount();
  renderPage(<ClubDiscord group={{ ...group, count_posts: true }} apiBase="" isAdmin={false} run={fn => fn()} onSwitch={onSwitch} />);
  expect(await screen.findByRole("switch", { name: "Count films people post" })).toBeDisabled();
  expect(screen.getByText(/is for the club's admins to turn on or off/)).toBeInTheDocument();                // and an organizer's told why
});

test("organizers choose what the bot posts by itself", async () => {
  mockApi({ "GET /api/groups/film-friends/discord": { connected: true, home: false, server: { name: "Film Friends", channel: "films", missing: [], members: 12, linked: 3 } } });
  const saved = vi.fn();
  const group = { id: 2, slug: "film-friends", name: "Film Friends", tonight_post: true };
  renderPage(<ClubDiscord group={group} apiBase="" isAdmin={false} run={fn => fn()} onSwitch={field => v => saved(field, v)} />);
  expect(await screen.findByRole("switch", { name: "What's on tonight" })).toBeChecked();
  expect(screen.getAllByRole("switch")).toHaveLength(6);                 // films people post, and these five
  const quotes = screen.getByRole("switch", { name: "Quotes in the talk" });
  expect(quotes).toBeChecked();                                          // on until somebody turns it off
  await userEvent.click(screen.getByRole("switch", { name: "What's on tonight" }));
  await userEvent.click(screen.getByRole("switch", { name: "Milestones" }));
  await userEvent.click(screen.getByRole("switch", { name: "New stats" }));
  await userEvent.click(screen.getByRole("switch", { name: "The month's card" }));
  await userEvent.click(quotes);
  expect(saved.mock.calls).toEqual([["tonight_post", false], ["milestones_post", true], ["stats_post", true], ["recap_post", true], ["quote_replies", false]]);
});

test("organizers choose where the bot's answers start", async () => {
  const kinds = [{ key: "films", label: "Film cards", about: "One film and when it plays.", start: "channel", own: null },
    { key: "lists", label: "Lists", about: "What's on.", start: "me", own: null }];
  mockApi({ "GET /api/groups/film-friends/discord": { connected: true, home: false, show_kinds: kinds, server: { name: "Film Friends", channel: "films", missing: [], members: 12, linked: 3 } } });
  const saved = vi.fn();
  const group = { id: 2, slug: "film-friends", name: "Film Friends", show: { films: "me", lists: "me" } };
  renderPage(<ClubDiscord group={group} apiBase="" isAdmin={false} run={fn => fn()} onSwitch={field => v => saved(field, v)} />);
  const films = await screen.findByRole("group", { name: "Film cards" });
  expect(within(films).getByRole("button", { name: "Only them" })).toHaveAttribute("aria-pressed", "true");       // the club's choice, not where it starts
  await userEvent.click(within(films).getByRole("button", { name: "Only them" }));                                // already that: nothing to save
  await userEvent.click(within(films).getByRole("button", { name: "The channel" }));
  await userEvent.click(within(screen.getByRole("group", { name: "Lists" })).getByRole("button", { name: "The channel" }));
  expect(saved.mock.calls).toEqual([["show", { films: "channel" }], ["show", { lists: "channel" }]]);
});
