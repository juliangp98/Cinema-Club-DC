import { useState } from "react";
import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ClubSettings from "../src/components/ClubSettings";
import ClubDiscord, { ClubAnswers } from "../src/components/ClubDiscord";
import { SwitchRow } from "../src/ui/Settings";
import { answerAsk, botPosts, clubPage, mockApi, myPage, renderPage, reply } from "./support";

// Settings (7g): one standard (ui/Settings — sections, rows, switches, one
// "Saved"), your Settings by category on Me, and a club's by category.

const user = { id: 1, name: "Ana", email: "ana@x.test", is_guest: false, avatar_kind: "initials", avatar_color: "#e8a838",
               discord_linked: false, bio: "" };
const notify = {
  channels: { discord: false, email: true, push: false }, available: { discord: false, email: true, push: false }, push_ready: false,
  types: { showings: true, attendance: false, trivia_daily: false },
  types_info: [
    { key: "showings", label: "One on your watchlist is booked", hint: "h", group: "films", group_label: "Films you want" },
    { key: "attendance", label: "Ask me “Did you make it?”", hint: "h", group: "going", group_label: "Going out" },
    { key: "trivia_daily", label: "The question of the day", hint: "h", group: "club", group_label: "Your club" },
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
    "GET /api/me/calendar": null,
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

test("your settings: which alerts, and your name, saved as you go", async () => {
  const calls = server();
  const setUser = vi.fn();
  const page = myPage("alerts", user, { shell: { setUser } });
  for (const g of ["Send them to", "Films you want", "Going out", "Your club"]) {
    expect(await screen.findByRole("group", { name: g })).toBeInTheDocument();
  }
  await userEvent.click(screen.getByRole("switch", { name: "The question of the day" }));
  expect(calls.at(-1)).toEqual({ method: "PUT", path: "/api/me/notifications", body: { types: { trivia_daily: true } } });
  expect(await screen.findByRole("status")).toHaveTextContent("Saved");
  expect(screen.getByText("To ana@x.test, one for each batch of news.")).toBeInTheDocument();
  page.unmount();

  myPage("profile", user, { shell: { setUser } });
  expect(screen.getByRole("group", { name: "Initials color" })).toBeInTheDocument();
  const name = screen.getByRole("textbox", { name: "Name" });
  await userEvent.clear(name);
  await userEvent.type(name, "Ana B.{Enter}");                                 // saved when you leave the box
  expect(calls.at(-1)).toEqual({ method: "PUT", path: "/api/auth/profile", body: { name: "Ana B." } });
  expect(setUser).toHaveBeenCalledWith(expect.objectContaining({ name: "Ana B." }));
  cleanup();
  myPage("profile", { ...user, avatar_kind: "emoji" });
  expect(screen.queryByRole("group", { name: "Initials color" })).toBeNull();  // it's only behind initials
});

const THREE = [["ask", "Ask me"], ["always", "Always"], ["never", "Never"]], TWO_WAYS = [["never", "Off"], ["always", "On"]];
// Privacy, as the backend has it (privacy.of): it keeps the choices under "Keep my name out" and gives them back.
function privacy(more) {
  const kept = { rsvp: "ask", milestones: "always", comment: "ask", ...more?.choices };
  const on = { taste: false, stars: false, stats: true, habits: true, lines: true };
  let out = !!more?.out;
  const page = () => ({
    available: true, reason: null, channel: "movies", out, user: { ...user, share_prefs: kept },
    choices: [["rsvp", "Your plans", THREE], ["milestones", "Milestones, stats and the month's card", TWO_WAYS], ["comment", "Your comments", THREE]]
      .map(([kind, label, modes]) => ({ kind, label, hint: "h", modes, value: out ? "never" : kept[kind] })),
    page: [["taste", "Your taste"], ["stars", "Your stars"], ["stats", "Your stats"], ["habits", "Your movie habits"], ["lines", "Lines from your reviews"]]
      .map(([key, label]) => ({ key, label, hint: "h", on: on[key], needs: key === "stars" ? more?.needs ?? null : null })), ...more?.page });
  return { "GET /api/me/privacy": () => page(), "PUT /api/me/privacy": body => {
    if ("out" in body) out = body.out;
    if (body.choice) kept[body.choice[0]] = body.choice[1];
    Object.assign(on, body.page);
    return page();
  } };
}

test("privacy: what the bot can say in the channel, then what's on your page", async () => {
  const calls = mockApi(privacy());
  const setUser = vi.fn(), tasteChanged = vi.fn();
  myPage("privacy", user, { shell: { setUser, tasteChanged } });
  const channel = within(await screen.findByRole("group", { name: "In #movies" }));
  expect([...document.querySelectorAll("#profile-sharing .ui-setting-label > span")].map(e => e.textContent))
    .toEqual(["Your plans", "Milestones, stats and the month's card", "Your comments"]);
  await userEvent.click(within(channel.getByRole("group", { name: "Your plans" })).getByRole("button", { name: "Never" }));
  await userEvent.click(channel.getByRole("switch", { name: "Milestones, stats and the month's card" }));
  const mine = within(screen.getByRole("group", { name: "On your page here" }));
  for (const name of ["Your taste", "Your stars", "Your stats", "Your movie habits", "Lines from your reviews"]) await userEvent.click(mine.getByRole("switch", { name }));
  expect(calls.filter(c => c.method === "PUT").map(c => c.body)).toEqual([{ choice: ["rsvp", "never"] }, { choice: ["milestones", "never"] },
    { page: { taste: true } }, { page: { stars: true } }, { page: { stats: false } }, { page: { habits: false } }, { page: { lines: false } }]);
  expect(setUser).toHaveBeenCalledWith(expect.objectContaining({ share_prefs: expect.objectContaining({ rsvp: "never" }) }));
  expect(tasteChanged).toHaveBeenCalled();
  cleanup();
  mockApi(privacy({ needs: "letterboxd", page: { channel: null } }));
  myPage("privacy", user);
  expect(await screen.findByRole("group", { name: "In Discord" })).toBeInTheDocument();                             // two clubs, two channels
  expect(screen.getByRole("switch", { name: "Your stars" })).toBeDisabled();
  expect(screen.getByText("Connect Letterboxd first.")).toBeInTheDocument();
  cleanup();
  mockApi(privacy({ page: { available: false, reason: "not_linked" } }));
  myPage("privacy", user);
  expect(await screen.findByRole("link", { name: "link yours" })).toHaveAttribute("href", "/me?tab=settings&page=account#profile-discord");
  expect(screen.queryByRole("switch", { name: /Keep my name out/ })).toBeNull();                                     // there's no channel to keep it out of
});

test("one switch keeps your name out of the channel, and gives your choices back", async () => {
  const calls = mockApi(privacy({ choices: { comment: "always" } }));
  myPage("privacy", user);
  const master = await screen.findByRole("switch", { name: "Keep my name out of #movies" });
  expect(master).not.toBeChecked();
  await userEvent.click(master);
  expect(calls.at(-1).body).toEqual({ out: true });
  expect(master).toBeChecked();
  expect(screen.getByText(/The bot counts you there without naming you/)).toBeInTheDocument();
  expect(screen.getByText(/Everything the bot could post about you is on Never/)).toBeInTheDocument();
  expect(screen.queryByRole("group", { name: "Your plans" })).toBeNull();
  expect(screen.getByRole("switch", { name: "Your stats" })).toBeInTheDocument();                                    // your page here is its own thing
  await userEvent.click(master);
  const comments = within(screen.getByRole("group", { name: "Your comments" }));
  expect(comments.getByRole("button", { name: "Always" })).toHaveAttribute("aria-pressed", "true");
});

test("alerts: your Letterboxd watchlist, saved searches, and the DM about a file in a channel", async () => {
  const base = { ...notify, available: { discord: true, email: false, push: false }, digest: "bell", zips_quiet: true, letterboxd_watchlist: { films: 88, alerts: true },
                 types_info: [...notify.types_info, { key: "searches", label: "A film fits a saved search", hint: "h", group: "films", group_label: "Films you want" }] };
  const calls = mockApi({ "GET /api/me/notifications": base, "PUT /api/me/notifications": body => ({ ...base, ...body }), "PUT /api/me/letterboxd": noLists, "DELETE /api/searches/3": {} });
  myPage("alerts", { ...user, email: null, discord_linked: true });
  const lb = await screen.findByRole("switch", { name: "Your Letterboxd watchlist too" });
  expect(lb).toBeChecked();
  await userEvent.click(lb);
  expect(calls.at(-1)).toEqual({ method: "PUT", path: "/api/me/letterboxd", body: { watch_alerts: false } });
  expect(lb).not.toBeChecked();
  expect(screen.getByRole("link", { name: "Horror · AFI" })).toHaveAttribute("href", "/browse?genres=horror");
  await userEvent.click(screen.getByRole("button", { name: "Remove Horror · AFI" }));
  expect(calls.at(-1)).toMatchObject({ method: "DELETE", path: "/api/searches/3" });
  expect(await screen.findByText("None saved yet.")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("switch", { name: "Your Letterboxd file in a channel" }));
  expect(calls.at(-1).body).toEqual({ zips_quiet: false });
});

test("alerts: the DMs you stopped from the DM itself are listed, and × sends them again", async () => {
  const base = { ...notify, channels: { ...notify.channels, discord: true }, available: { discord: true, email: false, push: false }, digest: "bell", searches: [] };
  const calls = mockApi({ "GET /api/me/notifications": { ...base, stopped: [{ key: "on_sale", label: "Tickets go on sale" }] }, "PUT /api/me/notifications": { ...base, stopped: [] } });
  myPage("alerts", { ...user, discord_linked: true });
  await userEvent.click(await screen.findByRole("button", { name: "Remove Tickets go on sale" }));
  expect(calls.at(-1).body).toEqual({ dms: { on_sale: true } });
  await waitFor(() => expect(screen.queryByText("Tickets go on sale")).toBeNull());
  expect(screen.queryByText(/since you stopped them/)).toBeNull();
});

test("an account with no email isn't offered email, nor told to add one: there's no way to", async () => {
  mockApi({ ...settingsRoutes, "GET /api/me/letterboxd": noLists, "GET /api/me/notifications": { ...notify, available: { discord: true, email: false, push: false } } });
  myPage("alerts", { ...user, email: null, discord_linked: true });
  expect(await screen.findByRole("switch", { name: "Discord DMs" })).toBeEnabled();
  expect(screen.queryByRole("switch", { name: "Email" })).toBeNull();
  expect(screen.queryByText(/[Aa]dd an (email )?address/)).toBeNull();
});

test("linking Discord: signing in there, or the code the bot asks for", async () => {
  mockApi({ ...settingsRoutes, "GET /api/me/letterboxd": noLists, "GET /api/auth/providers": { discord: true }, "POST /api/me/discord-link-code": { code: "ABC234" } });
  myPage("account", user);
  expect(await screen.findByRole("link", { name: "Connect Discord" })).toHaveAttribute("href", "/api/auth/discord/start?mode=connect");
  await userEvent.click(screen.getByRole("button", { name: "Get a code" }));
  expect(await screen.findByText("ABC234")).toBeInTheDocument();
});

const TWO = [{ slug: "afi", name: "AFI Silver", short_name: "AFI" }, { slug: "suns", name: "Suns Cinema", short_name: "SUNS" }];
const SHOWTIMES = botPosts([["announce_theatres", "New showtimes", "theatres"]]);

test("a club's theatres: follow them, and choose which announce new showtimes in Discord", async () => {
  const group = { id: 1, slug: "club", name: "Club", discord: true, theatres: ["afi", "suns"], announce_theatres: ["suns"] };
  const calls = mockApi({ "GET /api/theatres": TWO, "GET /api/groups/club/bot-posts": SHOWTIMES, "GET /api/groups/club/game-posts": { waiting: [], skipped: [] },
                          "PUT /api/groups/club": body => ({ ...group, ...body }) });
  const { unmount } = clubPage("posts", group, { isAdmin: false });
  const posts = within(await screen.findByRole("group", { name: "New showtimes" }));
  expect(await posts.findByRole("button", { name: "SUNS" })).toHaveAttribute("aria-pressed", "true");
  await userEvent.click(posts.getByRole("button", { name: "AFI" }));
  expect(calls.at(-1).body).toEqual({ announce_theatres: ["suns", "afi"] });
  unmount();
  clubPage("theatres", group, { isAdmin: false });
  const followed = within(await screen.findByRole("group", { name: "Followed theatres" }));
  await userEvent.click(followed.getByRole("button", { name: "AFI" }));
  expect(calls.at(-1).body).toEqual({ theatres: ["suns"] });                   // saved as you pick (no Save button)
  const before = calls.length;
  await userEvent.click(followed.getByRole("button", { name: "SUNS" }));       // the last one stays
  expect(calls).toHaveLength(before);
});

// A club whose page refreshes after every save, as it does in the app.
function clubAt(page, put) {
  const group = { id: 1, slug: "club", name: "Club", description: "", discord: true, theatres: ["afi", "suns"], announce_theatres: [] };
  const calls = mockApi({ "GET /api/theatres": TWO, "GET /api/groups/club/bot-posts": SHOWTIMES, "GET /api/groups/club/game-posts": { waiting: [], skipped: [] },
                          "PUT /api/groups/club": put || (body => ({ ...body })) });
  function Club() {
    const [g, setG] = useState(group);
    return <ClubSettings group={g} apiBase="" isAdmin onChanged={d => setG(prev => ({ ...prev, ...d }))} />;
  }
  renderPage(<Club />, { route: `/club?tab=settings&page=${page}` });
  return calls;
}

test("a club's settings: saving one doesn't wipe what you're typing in another", async () => {
  let go;
  clubAt("about", async body => { await new Promise(r => { go = r; }); return body; });
  await userEvent.click(screen.getByRole("switch", { name: "Anyone can find it" }));
  await userEvent.type(screen.getByRole("textbox", { name: "Description" }), "Noir on Tuesdays");
  await act(async () => go());
  expect(await screen.findByRole("status")).toHaveTextContent("Saved");
  expect(screen.getByRole("textbox", { name: "Description" })).toHaveValue("Noir on Tuesdays");
});

test("the site's home club has no Delete button; any other club does", async () => {
  clubAt("about");
  expect(await screen.findByRole("button", { name: "Delete club" })).toBeInTheDocument();
  cleanup();
  clubPage("about", { id: 1, slug: "club", name: "Club", is_home: true });
  expect(await screen.findByText("This is the site's home club, so it stays.")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Delete club" })).toBeNull();
});

test("a club's settings: two quick switches both stick, one save after the other", async () => {
  const waiting = [];
  const calls = clubAt("posts", async body => { await new Promise(r => waiting.push(r)); return body; });
  const saves = () => calls.filter(c => c.method === "PUT").map(c => c.body);
  const posts = within(await screen.findByRole("group", { name: "New showtimes" }));
  const on = name => posts.getByRole("button", { name }).getAttribute("aria-pressed");
  await userEvent.click(await posts.findByRole("button", { name: "AFI" }));
  await userEvent.click(posts.getByRole("button", { name: "SUNS" }));
  expect(saves()).toEqual([{ announce_theatres: ["afi"] }]);
  await act(async () => waiting[0]());
  await waitFor(() => expect(saves()).toEqual([{ announce_theatres: ["afi"] }, { announce_theatres: ["afi", "suns"] }]));
  expect(on("SUNS")).toBe("true");                                             // the first answer didn't undo it
  await act(async () => waiting[1]());
  expect([on("AFI"), on("SUNS")]).toEqual(["true", "true"]);
});

test("a club's settings: a theatre that didn't save goes back", async () => {
  clubAt("theatres", () => reply(400, { error: "Pick at least one theatre." }));
  const followed = within(await screen.findByRole("group", { name: "Followed theatres" }));
  await userEvent.click(followed.getByRole("button", { name: "AFI" }));
  expect(await screen.findByRole("status")).toHaveTextContent("Pick at least one theatre.");
  expect(document.querySelector(".ui-saved.err")).toHaveTextContent("Pick at least one theatre.");          // and in sight, under them
  expect(followed.getByRole("button", { name: "AFI" })).toHaveAttribute("aria-pressed", "true");
});

// Letterboxd's export (Settings → Letterboxd): one file brings in the history and the watchlist; the first asks about alerts.
const noLists = { connected: false, username: "", watchlist: { on: false, films: 0, matched: 0, alerts: null, imported_at: null },
  history: { on: false, imported_at: null, diary: 0, since: null, films: 0 } };
const withFile = alerts => ({ ...noLists, watchlist: { on: true, films: 312, matched: 41, alerts, imported_at: "2026-10-19T14:00:00Z" },
  history: { on: true, imported_at: "2026-10-19T14:00:00Z", diary: 1204, since: 2016, films: 96 } });
const settingsRoutes = {
  "GET /api/me/notifications": notify, "GET /api/me/taste": taste, "GET /api/auth/providers": { discord: false }, "GET /api/me/calendar": null,
};

test("Letterboxd's file: the history and the watchlist, the alerts question, and taking either out", async () => {
  const calls = mockApi({
    ...settingsRoutes, "GET /api/me/letterboxd": noLists,
    "POST /api/me/letterboxd/export": () => ({ ...withFile(null), ask_alerts: true, said: ["1,204 films in your diary since 2016.", "Only you can see it."] }),
    "PUT /api/me/letterboxd": body => withFile(body.watch_alerts),
    "DELETE /api/me/letterboxd/watchlist": () => ({ ...withFile(false), watchlist: noLists.watchlist }),
    "DELETE /api/me/letterboxd/export": noLists,
  });
  myPage("letterboxd", user);
  const group = document.body;
  await screen.findByText("Your whole history");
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
  await waitFor(() => expect(screen.queryByRole("group", { name: "Alert you about these like your watchlist?" })).toBeNull());       // from here on it's under Alerts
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
  myPage("letterboxd", user);
  await userEvent.upload(await screen.findByLabelText("Letterboxd export file"), new File(["x"], "notes.zip", { type: "application/zip" }));
  expect(await screen.findByRole("status")).toHaveTextContent("That isn't Letterboxd's export.");
  expect(screen.getByRole("button", { name: "Choose the file" })).toBeEnabled();
});

// Club settings → Discord server: connect the club's server in two steps (add the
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
  const club = { run: fn => fn(), set: () => () => {} };
  const { unmount } = renderPage(<ClubDiscord group={group} apiBase="" isAdmin club={club} />);
  const add = await screen.findByRole("link", { name: "Add to Discord" });
  expect(add).toHaveAttribute("href", "https://discord.com/oauth2/authorize?client_id=1");
  await userEvent.click(screen.getByRole("button", { name: "Make a code" }));
  expect(await screen.findByLabelText("Setup command")).toHaveValue("/setup code:ABCD2345");
  expect(screen.getByText(/It works once, for 30 minutes/)).toBeInTheDocument();
  unmount();

  connected = true;
  const second = renderPage(<ClubDiscord group={group} apiBase="" isAdmin club={club} />);
  expect(await screen.findByText(/Posts in #films. 3 members here are in the server/)).toBeInTheDocument();
  expect(screen.getByRole("note")).toHaveTextContent("Give it: Manage Webhooks");
  await userEvent.click(screen.getByRole("button", { name: "Disconnect" }));
  await answerAsk("Disconnect Film Friends?", "Disconnect");
  expect(calls.at(-1)).toMatchObject({ method: "DELETE", path: "/api/groups/film-friends/discord" });
  expect(await screen.findByRole("button", { name: "Make a code" })).toBeInTheDocument();
  second.unmount();

  const third = renderPage(<ClubDiscord group={group} apiBase="" isAdmin={false} club={club} />);   // organizers: where things stand
  expect(await screen.findByText(/A club admin can connect one here/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Make a code" })).toBeNull();
  third.unmount();

  mockApi({ "GET /api/groups/film-friends/discord": { connected: true, home: true, invite_url: null } });
  renderPage(<ClubDiscord group={group} apiBase="" isAdmin club={club} />);                     // home, not registered yet
  expect(await screen.findByText(/The bot registers it when it starts/)).toBeInTheDocument();
});

test("whether films people post in Discord count is a club admin's choice", async () => {
  mockApi({ "GET /api/groups/film-friends/discord": { connected: true, home: false, server: { name: "Film Friends", channel: "films", missing: [], members: 12, linked: 3 } } });
  const onCount = vi.fn();
  const group = { id: 2, slug: "film-friends", name: "Film Friends", count_posts: false };
  const onSwitch = field => v => onCount(field, v);
  const { unmount } = renderPage(<ClubDiscord group={group} apiBase="" isAdmin club={{ run: fn => fn(), set: onSwitch }} />);
  const films = await screen.findByRole("switch", { name: "Count films people post" });
  expect(films).not.toBeChecked();
  expect(screen.getByText(/read by an AI service \(Groq\)/)).toBeInTheDocument();
  await userEvent.click(films);
  expect(onCount).toHaveBeenCalledWith("count_posts", true);
  unmount();
  renderPage(<ClubDiscord group={{ ...group, count_posts: true }} apiBase="" isAdmin={false} club={{ run: fn => fn(), set: onSwitch }} />);
  expect(await screen.findByRole("switch", { name: "Count films people post" })).toBeDisabled();
  expect(screen.getByText(/It's for the club's admins to turn on or off/)).toBeInTheDocument();                // and an organizer's told why
});

test("organizers choose what the bot posts by itself, in the backend's words and groups", async () => {
  const group = { id: 1, slug: "club", name: "Club", discord: true, tonight_post: true, digest: { enabled: false }, trivia: { enabled: true }, bingo: { enabled: true } };
  const ON = [[false, "Off"], [true, "On"]];
  const calls = mockApi({ "GET /api/groups/club/game-posts": { waiting: [], skipped: [] }, "PUT /api/groups/club": body => ({ ...group, ...body }),
    "GET /api/groups/club/bot-posts": { connected: true, channel: "films", groups: [{ key: "day", title: "Every day", rows: [{ key: "tonight_post", label: "What's on tonight", hint: "If someone's going out.", modes: ON }] },
      { key: "happens", title: "When something happens", rows: [{ key: "quote_replies", label: "Quotes in the talk", hint: "h", modes: ON }] },
      { key: "month", title: "Every week and month", rows: [{ key: "digest_enabled", label: "Monday digest", hint: "h", modes: ON }] }] } });
  clubPage("posts", group, { isAdmin: false });
  const day = await screen.findByRole("group", { name: "Every day" });
  expect(within(day).getByText("If someone's going out.")).toBeInTheDocument();
  expect(screen.getByText(/^Everything below goes up in #films without anyone asking/)).toBeInTheDocument();
  expect(within(day).getByRole("switch", { name: "What's on tonight" })).toBeChecked();
  const quotes = screen.getByRole("switch", { name: "Quotes in the talk" });
  expect(quotes).toBeChecked();                                          // on until somebody turns it off
  await userEvent.click(within(day).getByRole("switch"));
  await userEvent.click(quotes);
  await userEvent.click(screen.getByRole("switch", { name: "Monday digest" }));
  expect(calls.filter(c => c.method === "PUT").map(c => c.body)).toEqual([{ tonight_post: false }, { quote_replies: false }, { digest_enabled: true }]);
});

test("CinemaBot's answers go off for a while, or until somebody turns them back on", async () => {
  const group = { id: 1, slug: "club", name: "Club", discord: true, bot_chat: { on: true, until: null } };
  const until = "2026-12-26T21:40:00Z";
  const calls = mockApi({ "GET /api/groups/club/game-posts": { waiting: [], skipped: [] }, "GET /api/groups/club/bot-posts": botPosts([["digest_enabled", "Monday digest"]]),
    "PUT /api/groups/club": body => ({ ...group, bot_chat: body.bot_chat === "on" ? { on: true, until: null } : { on: false, until: body.bot_chat === "off" ? null : until } }) });
  function Club() {                                                             // (the page loads the club again after a save)
    const [now, setNow] = useState(group);
    return <ClubSettings group={now} apiBase="" isAdmin={false} onChanged={setNow} />;
  }
  renderPage(<Club />, { route: "/club?tab=settings&page=posts" });
  const chat = await screen.findByRole("combobox", { name: "CinemaBot's chat" });
  expect(chat).toHaveValue("on");
  expect(within(chat).getAllByRole("option").map(o => o.textContent)).toEqual(["On", "Off for 15 minutes", "Off for an hour", "Off until 9 in the morning", "Off until it's turned back on"]);
  await userEvent.selectOptions(chat, "1h");
  await waitFor(() => expect(chat).toHaveValue("till"));                       // and says when it's back
  expect(chat.selectedOptions[0].textContent).toMatch(/^Off until \d+:\d\d [AP]M$/);
  expect(screen.getByText(/only reacts with a sleepy face/)).toBeInTheDocument();
  await userEvent.selectOptions(chat, "off");
  await waitFor(() => expect(chat).toHaveValue("off"));
  await userEvent.selectOptions(chat, "on");
  await waitFor(() => expect(chat).toHaveValue("on"));
  expect(calls.filter(c => c.method === "PUT").map(c => c.body)).toEqual([{ bot_chat: "1h" }, { bot_chat: "off" }, { bot_chat: "on" }]);
});

test("with no Discord server there's the digest, and where to connect one", async () => {
  mockApi({ "GET /api/groups/club/game-posts": { waiting: [], skipped: [] }, "GET /api/groups/club/bot-posts": { ...botPosts([["digest_enabled", "Monday digest"]]), connected: false, channel: null },
            "GET /api/groups/club/discord": { connected: false, home: false, show_kinds: [] } });
  const group = { id: 1, slug: "club", name: "Club", discord: false };
  const { unmount } = clubPage("posts", group);
  expect(await screen.findByRole("switch", { name: "Monday digest" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "connect one" })).toHaveAttribute("href", "/club?tab=settings&page=server");
  expect(screen.queryByText(/has posts of its own/)).toBeNull();
  unmount();
  clubPage("answers", group);
  expect(await screen.findByRole("link", { name: "connect one" })).toBeInTheDocument();
});

test("organizers choose where the bot's answers start", async () => {
  const kinds = [{ key: "films", label: "Film cards", about: "One film and when it plays.", start: "channel", own: null },
    { key: "lists", label: "Lists", about: "What's on.", start: "me", own: null }];
  mockApi({ "GET /api/groups/film-friends/discord": { connected: true, home: false, show_kinds: kinds, server: { name: "Film Friends", channel: "films", missing: [], members: 12, linked: 3 } } });
  const saved = vi.fn();
  const group = { id: 2, slug: "film-friends", name: "Film Friends", show: { films: "me", lists: "me" } };
  renderPage(<ClubAnswers group={group} base="/api/groups/film-friends" club={{ set: field => v => saved(field, v) }} />);
  const films = await screen.findByRole("group", { name: "Film cards" });
  expect(within(films).getByRole("button", { name: "Only them" })).toHaveAttribute("aria-pressed", "true");       // the club's choice, not where it starts
  await userEvent.click(within(films).getByRole("button", { name: "Only them" }));                                // already that: nothing to save
  await userEvent.click(within(films).getByRole("button", { name: "The channel" }));
  await userEvent.click(within(screen.getByRole("group", { name: "Lists" })).getByRole("button", { name: "The channel" }));
  expect(saved.mock.calls).toEqual([["show", { films: "channel" }], ["show", { lists: "channel" }]]);
});
