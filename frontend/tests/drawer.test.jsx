import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Link, Route, Routes } from "react-router-dom";
import ShowtimeDrawer from "../src/components/ShowtimeDrawer";
import ChatSection from "../src/components/ChatSection";
import ReactionBar from "../src/components/ReactionBar";
import Feed from "../src/pages/Feed";
import Calendar from "../src/pages/Calendar";
import Sheet from "../src/ui/Sheet";
import useShowtimeSheet from "../src/shell/useShowtimeSheet";
import { mockApi, renderPage, reply } from "./support";

// A screening's sheet: your RSVP, who's going, the watchlist button, reactions
// and the discussion. What didn't work says so, right there.

const ana = { id: 1, name: "Ana" }, bo = { id: 2, name: "Bo" };
const movie = { id: 5, title: "VERTIGO", poster_url: "/v.jpg" };
const theatre = { slug: "afi", name: "AFI Silver", short_name: "AFI", color: "#c33" };
const show = (extra = {}) => ({ id: 9, movie, theatre, start_time: new Date(Date.now() + 864e5).toISOString(), attendees: [bo], maybes: [],
                                reactions: {}, user_rsvp: null, message_count: 0, ...extra });
const SHELL = { user: ana, canParticipate: true };
const API = { "GET /api/films/5": { movie, viewer_wants: true }, "GET /api/messages": [], "GET /api/screenings/9/notes": null };
const drawer = (props = {}, shell = SHELL) => renderPage(
  <ShowtimeDrawer showtimes={[show()]} user={ana} groupId={1} apiBase="" onClose={() => {}} onRsvp={() => {}} onAttendance={() => {}} {...props} />, { shell });

test("the watchlist button asks about this film only, never your whole list", async () => {
  const calls = mockApi(API);
  drawer();
  expect(await screen.findByRole("button", { name: "✓ On your watchlist" })).toBeInTheDocument();
  expect(calls.some(c => c.path.startsWith("/api/watchlist"))).toBe(false);
  expect(calls.some(c => c.path === "/api/films/5?group_id=1&")).toBe(true);
});

test("not knowing isn't the same as not on it: no ＋ Watchlist that would take it off", async () => {
  let up = false;
  mockApi({ ...API, "GET /api/films/5": () => (up ? API["GET /api/films/5"] : reply(404, {})) });
  drawer();
  expect(await screen.findByText("Couldn't load your watchlist.")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Watchlist/ })).toBeNull();
  up = true;
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("button", { name: "✓ On your watchlist" })).toBeInTheDocument();
});

test("a watchlist change that didn't save goes back, and says so", async () => {
  mockApi({ ...API, "POST /api/watchlist": reply(500, {}) });
  drawer();
  await userEvent.click(await screen.findByRole("button", { name: "✓ On your watchlist" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't change your watchlist. Try again.");
  expect(screen.getByRole("button", { name: "✓ On your watchlist" })).toBeInTheDocument();
});

test("tapping someone who's going closes the sheet on the way to their page", async () => {
  mockApi(API);
  const onClose = vi.fn();
  drawer({ onClose });
  await userEvent.click(screen.getByRole("link", { name: /Bo/ }));
  expect(onClose).toHaveBeenCalled();
});

test("any link to another page closes the sheet it's in", async () => {
  const onClose = vi.fn();
  renderPage(<><Sheet label="News" onClose={onClose}><Link to="/people/2">Bo</Link></Sheet>
    <Routes><Route path="*" element={null} /></Routes></>);
  expect(onClose).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("link", { name: "Bo" }));
  expect(onClose).toHaveBeenCalledTimes(1);
});

function Opener({ groupId = 1 }) {
  const { openShowtime, sheet } = useShowtimeSheet({ user: ana, apiBase: "", groupId });
  return <><button onClick={() => openShowtime(9)}>Open it</button>{sheet}</>;
}

test("a screening that couldn't be opened says so, with another go; a cancelled one says that", async () => {
  let answer = reply(400, {});
  mockApi({ ...API, "GET /api/showtimes/9": () => answer });
  renderPage(<Opener />, { shell: SHELL });
  await userEvent.click(screen.getByRole("button", { name: "Open it" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load this screening.");
  answer = reply(404, {});
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText(/isn't listed any more/)).toBeInTheDocument();
  answer = show();
  await userEvent.click(screen.getByRole("button", { name: "Close" }));
  fireEvent.click(screen.getByText("Open it"));
  expect(await screen.findByRole("dialog", { name: "VERTIGO" })).toBeInTheDocument();
});

test("an RSVP that didn't save says why, by the button", async () => {
  mockApi({ ...API, "GET /api/showtimes/9": show(), "POST /api/rsvp": reply(400, { error: "That one's already started." }) });
  renderPage(<Opener />, { shell: SHELL });
  fireEvent.click(screen.getByText("Open it"));
  await userEvent.click(await screen.findByRole("button", { name: "Going" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("That one's already started.");
  expect(screen.getByRole("button", { name: "Going" })).toHaveAttribute("aria-pressed", "false");
});

test("the Calendar's links and RSVPs say it too", async () => {
  mockApi({ ...API, "GET /api/theatres": [], "GET /api/discover/calendar": { showtimes: [], movies: {}, theatres: {}, total: 0, facets: {}, regions: {}, announced: [] },
            "GET /api/showtimes/9": reply(404, {}) });
  renderPage(<Calendar user={null} apiBase="" groupId={null} />, { route: "/calendar?showtime=9" });
  expect(await screen.findByText(/isn't listed any more/)).toBeInTheDocument();
});

const say = (id, body, extra = {}) => ({ id, body, user: bo, created_at: new Date().toISOString(), can_delete: true, ...extra });

test("a discussion that couldn't load isn't an empty one", async () => {
  let up = false;
  mockApi({ "GET /api/messages": () => (up ? [say(1, "Row C, anyone?")] : reply(404, {})) });
  renderPage(<ChatSection showtimeId={9} groupId={1} apiBase="" />, { shell: SHELL });
  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load the discussion.");
  expect(screen.queryByText(/No messages yet/)).toBeNull();
  up = true;
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("Row C, anyone?")).toBeInTheDocument();
});

test("a comment that didn't send stays in its box; one that couldn't be deleted stays too", async () => {
  mockApi({ "GET /api/messages": [say(1, "Row C, anyone?")], "POST /api/messages": reply(500, {}), "DELETE /api/messages/1": reply(500, {}) });
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
  renderPage(<ChatSection showtimeId={9} groupId={1} apiBase="" />, { shell: SHELL });
  const box = await screen.findByRole("textbox", { name: "Your message" });
  await userEvent.type(box, "Me!");
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't send that. Try again.");
  expect(box).toHaveValue("Me!");
  await userEvent.click(screen.getByRole("button", { name: "Delete comment" }));
  await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Couldn't delete that. Try again."));
  expect(screen.getByText("Row C, anyone?")).toBeInTheDocument();
  confirm.mockRestore();
});

test("reactions: named, pressed when they're yours, and Escape closes the picker, not the sheet", async () => {
  mockApi({ "POST /api/reactions": reply(500, {}) });
  const onClose = vi.fn();
  renderPage(<Sheet label="Screening" onClose={onClose}>
    <ReactionBar reactions={{ "🔥": { count: 2, users: [ana, bo], user_reacted: true } }} showtimeId={9} groupId={1} apiBase="" onUpdate={() => {}} />
  </Sheet>);
  expect(screen.getByRole("button", { name: "React 🔥, 2 so far" })).toHaveAttribute("aria-pressed", "true");
  await userEvent.click(screen.getByRole("button", { name: "Add a reaction" }));
  expect(screen.getByRole("button", { name: "React 🍿" })).toBeInTheDocument();
  await userEvent.keyboard("{Escape}");
  expect(screen.queryByRole("button", { name: "React 🍿" })).toBeNull();
  expect(screen.getByRole("button", { name: "Add a reaction" })).toHaveFocus();
  expect(onClose).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "React 🔥, 2 so far" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't save your reaction. Try again.");
  await userEvent.keyboard("{Escape}");
  expect(onClose).toHaveBeenCalledTimes(1);
});

test("read-only members follow a discussion in the Feed, with nothing to post or react with", async () => {
  const card = { key: "s9", type: "screening", at: new Date().toISOString(), went: [], activity: [], kernels: null, showtime: show({ reactions: { "🔥": { count: 2, users: [bo] } } }) };
  mockApi({ "GET /api/feed": { cards: [card], next_offset: null, days: 30 }, "GET /api/messages": [say(1, "Row C, anyone?", { can_delete: false })] });
  const open = async canParticipate => {
    const page = renderPage(<Feed user={ana} apiBase="" groupId={1} />, { shell: { ...SHELL, canParticipate } });
    await userEvent.click(await screen.findByRole("button", { name: /Discuss/ }));
    expect(await screen.findByText("Row C, anyone?")).toBeInTheDocument();
    return page;
  };
  const { unmount } = await open(false);
  expect(screen.getByText(/You're read-only in this club/)).toBeInTheDocument();
  expect(screen.queryByRole("textbox")).toBeNull();
  expect(screen.queryByTitle("Add reaction")).toBeNull();
  unmount();
  await open(true);
  expect(screen.getByRole("textbox")).toBeInTheDocument();
});
