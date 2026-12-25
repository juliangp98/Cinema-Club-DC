import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import NotifySettings from "../src/components/NotifySettings";
import { DigestCard } from "../src/pages/Feed";
import { botPosts, clubPage, mockApi, renderPage } from "./support";

// The Monday digest: a club setting (Club settings → Theatres), a card in the
// Feed with your own watchlist first, and its alerts in Settings → Notifications.

const show = (id, title, extra = {}) => ({ showtime_id: id, movie_id: id, title, start_time: "2026-10-21T19:30:00",
                                           theatre: "AFI", format_label: null, ...extra });

test("the card: your watchlist, then the week's picks; titles open the showtime", async () => {
  const onOpen = vi.fn();
  const card = { key: "d2026-10-19", at: "2026-10-19T14:00:00Z", type: "digest", digest: {
    week_of: "2026-10-19", yours: [show(1, "WANTED", { count: 2 })], yours_more: 1,
    plans: [show(2, "SINNERS", { wanted: 3 })], sections: [
      { key: "rare", title: "Rare this week", rows: [show(3, "RARE PRINT", { format_label: "35mm", note: "one night only · 35mm" })], more: 4, path: "/browse?when=week&shelf=rare", see: "On the site", here: true },
      { key: "opening", title: "New in theatres", rows: [show(5, "ELSINORE", { note: "opened Friday" })], more: 0, path: "/browse?when=week&shelf=opening", see: "What opens this week", here: false },
      { key: "loved", title: "Films you've loved", rows: [show(4, "STALKER", { note: "three of you gave it four stars or more" })], more: 0, path: null }], polls: [{ id: 9, title: "Fest picks" }], new_on_calendar: [{ theatre: "AFI", showtimes: 23 }] } };
  renderPage(<DigestCard card={card} onOpenShowtime={onOpen} />);
  expect(screen.getByText(/This week at the movies · Oct 19 – Oct 25/)).toBeInTheDocument();
  const yours = screen.getByText("On your watchlist").closest("section");
  expect(within(yours).getByText(/2 showings/)).toBeInTheDocument();
  expect(within(yours).getByRole("link", { name: "+1 more on your watchlist" })).toBeInTheDocument();
  expect(screen.getByText(/3 members want to see it/)).toBeInTheDocument();
  const rare = screen.getByText("Rare this week").closest("section");
  expect(rare.textContent.match(/35mm/g)).toHaveLength(1);                     // said once
  expect(within(rare).getByRole("link", { name: "+4 more" })).toHaveAttribute("href", "/browse?when=week&shelf=rare");
  expect(within(rare).getByRole("link", { name: "Rare this week" })).toHaveAttribute("href", "/browse?when=week&shelf=rare");
  expect(within(screen.getByText("Films you've loved").closest("section")).getByText(/three of you gave it four stars/)).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "New in theatres" })).toBeNull();                          // (not all of these are there: the link says what is)
  expect(screen.getByRole("link", { name: "What opens this week" })).toHaveAttribute("href", "/browse?when=week&shelf=opening");
  expect(screen.queryByRole("link", { name: "Films you've loved" })).toBeNull();                       // (the site has no page of those)
  expect(screen.getByRole("link", { name: "Everything on Discover" })).toHaveAttribute("href", "/");
  expect(screen.getByRole("link", { name: "The calendar" })).toHaveAttribute("href", "/calendar");
  expect(screen.getByRole("link", { name: "Fest picks" })).toHaveAttribute("href", "/polls/9");
  expect(screen.getByText(/AFI \+23/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "RARE PRINT" }));
  expect(onOpen).toHaveBeenCalledWith(3);
});

test("a double feature opens either film, and one that's only announced has its page", async () => {
  const onOpen = vi.fn();
  const card = { key: "d", at: "2026-10-19T14:00:00Z", type: "digest", digest: { week_of: "2026-10-19", yours: [], yours_more: 0, plans: [], polls: [], new_on_calendar: [], sections: [
    { key: "doubles", title: "Make it a double feature", more: 0, path: null, rows: [show(3, "THE WARRIORS", { note: "both from the '70s", then: show(4, "BODY SNATCHERS", { start_time: "2026-10-21T21:45:00" }) })] },
    { key: "announced", title: "Announced, no tickets yet", more: 0, path: null, rows: [{ ...show(null, "SOLARIS"), movie_id: 12, start_time: "2026-10-29" }] }] } };
  renderPage(<DigestCard card={card} onOpenShowtime={onOpen} />);
  const bill = screen.getByText("Make it a double feature").closest("section");
  expect(bill.querySelector("li").textContent.replace(/\s+/g, " ")).toBe("THE WARRIORS, then BODY SNATCHERS — Wed, Oct 21 · 7:30 PM and 9:45 PM @ AFI · both from the '70s");
  await userEvent.click(within(bill).getByRole("button", { name: "BODY SNATCHERS" }));
  expect(onOpen).toHaveBeenCalledWith(4);
  expect(screen.getByRole("link", { name: "SOLARIS" })).toHaveAttribute("href", "/films/12");
  expect(screen.getByRole("link", { name: "SOLARIS" }).closest("li")).toHaveTextContent("SOLARIS — Thu, Oct 29 @ AFI");
});

test("one that was published before its sections said where they lead", () => {
  const section = more => ({ key: `k${more}`, title: `Rare ${more}`, rows: [show(3 + more, `PRINT ${more}`)], more, path: "/browse?when=week&shelf=rare" });
  renderPage(<DigestCard onOpenShowtime={() => {}} card={{ key: "d", at: "2026-10-19T14:00:00Z", type: "digest", digest: { week_of: "2026-10-19", yours: [], yours_more: 0, plans: [], polls: [], new_on_calendar: [], sections: [section(0), section(2)] } }} />);
  expect(screen.getAllByRole("link").map(a => a.textContent)).toEqual(["Rare 0 →", "Rare 2 →", "+2 more", "Everything on Discover →", "The calendar →"]);
});

test("a quiet week says so", () => {
  const card = { key: "d", at: "2026-10-19T14:00:00Z", type: "digest", digest: {
    week_of: "2026-10-19", yours: [], yours_more: 0, plans: [], sections: [], polls: [], new_on_calendar: [] } };
  renderPage(<DigestCard card={card} onOpenShowtime={() => {}} />);
  expect(screen.getByText(/A quiet week/)).toBeInTheDocument();
});

test("organizers turn the Monday digest on, on What the bot posts", async () => {
  const group = { id: 1, slug: "club", name: "Club", discord: true, theatres: ["afi"], announce_theatres: [],
                  digest: { enabled: false }, trivia: { enabled: false }, bingo: { enabled: false }, notes: { enabled: false }, quizzes: {} };
  const calls = mockApi({ "GET /api/theatres": [{ slug: "afi", name: "AFI Silver", short_name: "AFI" }],
                          "GET /api/groups/club/bot-posts": botPosts([["digest_enabled", "Monday digest"]]), "GET /api/groups/club/game-posts": { waiting: [], skipped: [] },
                          "PUT /api/groups/club": body => ({ ...group, ...body }) });
  clubPage("posts", group, { isAdmin: false });
  const sw = await screen.findByRole("switch", { name: "Monday digest" });
  expect(sw).not.toBeChecked();
  await userEvent.click(sw);
  expect(calls.at(-1).body).toEqual({ digest_enabled: true });
});

test("the digest alert is one choice: Off, Bell or Everywhere", async () => {
  const types_info = [{ key: "digest", label: "The Monday digest", hint: "Bell: a note when it’s up. Everywhere: it’s sent to you as well.", group: "club", group_label: "Your club" }];
  const settings = { channels: { discord: false, email: true, push: false }, available: { discord: false, email: true, push: false },
                     push_ready: false, types: { digest: true, digest_out: false }, digest: "bell", types_info, searches: [] };
  const calls = mockApi({ "GET /api/me/notifications": settings, "PUT /api/me/notifications": body => ({ ...settings, ...body }) });
  renderPage(<NotifySettings apiBase="" />);
  const choice = within(await screen.findByRole("group", { name: "The Monday digest" }));
  expect(choice.getAllByRole("button").map(b => [b.textContent, b.getAttribute("aria-pressed")])).toEqual([["Off", "false"], ["Bell", "true"], ["Everywhere", "false"]]);
  await userEvent.click(choice.getByRole("button", { name: "Everywhere" }));
  expect(calls.at(-1).body).toEqual({ digest: "all" });
  expect(choice.getByRole("button", { name: "Everywhere" })).toHaveAttribute("aria-pressed", "true");
});
