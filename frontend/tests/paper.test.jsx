import { existsSync, readFileSync } from "fs";
import { join } from "path";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ProfileLists from "../src/components/ProfileLists";
import Feed from "../src/pages/Feed";
import { AnswerWinner } from "../src/ui/AnswerCard";
import PaperTicket from "../src/ui/PaperTicket";
import Poster from "../src/ui/Poster";
import { mockApi, renderPage } from "./support";

// What a color means on the site: a theatre's says where (paper tickets), a
// poster's says which film. And the mark's files, all in place.

const ROOT = join(__dirname, "..");
const read = path => readFileSync(join(ROOT, path), "utf8");
const tokens = read("src/index.css"), kit = read("src/ui/ui.css");
const token = name => tokens.match(new RegExp(`${name}:\\s*(#[0-9a-f]{6})`))[1];
const rgb = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16));
const mix = (a, b, share) => rgb(a).map((x, i) => x * share + rgb(b)[i] * (1 - share));
const light = c => c.map(x => x / 255).map(x => (x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4))
  .reduce((sum, x, i) => sum + x * [0.2126, 0.7152, 0.0722][i], 0);
const contrast = (a, b) => { const [hi, lo] = [light(a), light(b)].sort((x, y) => y - x); return (hi + 0.05) / (lo + 0.05); };

test("every theatre's paper is readable, and so is plain paper", () => {
  const share = name => Number(kit.match(new RegExp(`${name}: color-mix\\(in srgb, var\\(--tcolor\\) (\\d+)%, var\\(--paper-base\\)\\)`))[1]) / 100;
  const [body, edge] = [share("--paper"), share("--paper-edge")];
  const theatres = JSON.parse(read("../backend/cities.json")).cities.flatMap(c => c.theatres);
  expect(theatres.length).toBeGreaterThan(15);
  const ink = rgb(token("--ink")), soft = rgb(token("--paper-soft")), base = token("--paper-base");
  const hard = theatres.flatMap(t => [["text", ink, body], ["small text", soft, body], ["the stub", ink, edge]]
    .map(([what, text, part]) => [`${what} at ${t.name}`, contrast(text, mix(t.color, base, part))])).filter(([, c]) => c < 4.5);
  expect(hard).toEqual([]);
  expect(contrast(soft, rgb(token("--paper-plain")))).toBeGreaterThan(4.5);
  expect(contrast(ink, rgb(token("--paper-plain-edge")))).toBeGreaterThan(4.5);
});

test("text on any poster's color is readable", () => {
  const [dark, strong] = read("../backend/poster_colors.py").match(/^DARK, STRONG = ([\d.]+), ([\d.]+)/m).slice(1).map(Number);
  const hue = h => [0, 8, 4].map(n => {                                         // the lightest and strongest color a poster can have
    const k = (n + h / 30) % 12;
    return 255 * (dark - strong * dark * Math.max(-1, Math.min(k - 3, 9 - k, 1)));
  });
  const hard = [];
  for (let h = 0; h < 360; h += 5) for (const name of ["--cream", "--parchment", "--muted-on-film"]) {
    if (contrast(rgb(token(name)), hue(h)) < 4.5) hard.push([name, h]);
  }
  expect(hard).toEqual([]);
});

test("a ticket opens its screening, and its theatre's name opens the theatre", async () => {
  const onOpen = vi.fn();
  const { container } = renderPage(<PaperTicket title="Suspiria" at="2099-01-09T19:00:00" format="35mm" chip="Going" onOpen={onOpen}
                                                theatre={{ name: "AFI Silver Theatre", slug: "afi", color: "#c45c3a" }} />);
  expect(container.firstChild).toHaveClass("tinted");
  expect(container.firstChild.style.getPropertyValue("--tcolor")).toBe("#c45c3a");
  expect(container.querySelector(".paper-stub")).toHaveTextContent("Fri9Jan");
  expect(screen.getByText("Jan 9, 2099 · 7:00 PM · 35mm")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "AFI Silver Theatre" })).toHaveAttribute("href", "/theatres/afi");
  await userEvent.click(screen.getByRole("button", { name: "Suspiria" }));
  expect(onOpen).toHaveBeenCalledTimes(1);
});

test("a theatre we don't list still gets a ticket, on plain paper", () => {
  const { container } = renderPage(<PaperTicket title="Whalefall" at="2099-01-09T19:00:00" theatre={{ name: "Senator Theatre" }} />);
  expect(container.firstChild).not.toHaveClass("tinted");
  expect(screen.queryByRole("link")).toBeNull();
  expect(screen.getByText("Senator Theatre")).toBeInTheDocument();
});

const film = { id: 7, title: "Suspiria", poster_url: null };
const show = (over = {}) => ({ id: 3, movie: film, start_time: "2026-12-20T19:00:00", format_label: "35mm", attendees: [], maybes: [], reactions: {},
                               theatre: { slug: "afi", name: "AFI Silver Theatre", short_name: "AFI Silver", color: "#c45c3a" }, ...over });
const ana = { id: 2, name: "Ana" }, bo = { id: 4, name: "Bo" };
const feed = card => {
  mockApi({ "GET /api/feed": { cards: [{ key: "s3", type: "screening", at: "2026-12-21T12:00:00+00:00", went: [], activity: [], ...card }], next_offset: null, days: 30 } });
  return renderPage(<Feed user={{ id: 9, name: "Me" }} apiBase="" groupId={1} />);
};

test("in the Feed, someone who went leaves their ticket, stars and all", async () => {
  const { container } = feed({ showtime: show(), went: [ana], activity: [{ kind: "went", user: ana }],
                               letterboxd: [{ user: ana, rating: 4, link: "https://letterboxd.com/ana/film/suspiria/" }] });
  const ticket = (await screen.findByRole("button", { name: "Suspiria" })).closest(".paper-ticket");
  expect(within(ticket).getByRole("link", { name: "★★★★" })).toHaveAttribute("href", "https://letterboxd.com/ana/film/suspiria/");
  expect(ticket).not.toHaveTextContent("Ana");                                  // the line above says who
  expect(container.querySelector(".feed-activity")).toBeNull();                 // "Ana went", once
  expect(screen.getByRole("button", { name: /Discuss/ })).toBeInTheDocument();
});

test("two people's stars say whose they are", async () => {
  feed({ showtime: show(), went: [ana, bo], letterboxd: [{ user: ana, rating: 4 }, { user: bo, rating: 2.5 }] });
  const ticket = (await screen.findByRole("button", { name: "Suspiria" })).closest(".paper-ticket");
  expect(ticket.querySelector(".paper-note")).toHaveTextContent("📓 Ana ★★★★ · Bo ★★½");
});

test("plans keep the dark card, with where and when on a strip of paper", async () => {
  const { container } = feed({ showtime: show({ start_time: "2099-01-09T19:00:00", attendees: [ana] }), activity: [{ kind: "rsvp", user: ana }] });
  await screen.findByRole("button", { name: "Suspiria" });
  expect(container.querySelector(".paper-ticket")).toBeNull();
  expect(container.querySelector(".paper-strip")).toHaveTextContent("AFI SilverJan 9, 2099 · 7:00 PM · 35mm");
});

test("your history is tickets you can correct", async () => {
  const item = { showtime_id: 3, title: "Suspiria", start_time: "2026-12-20T19:00:00", theatre: "AFI Silver", theatre_slug: "afi", theatre_color: "#c45c3a", status: "went" };
  const calls = mockApi({ "GET /api/users/9/watchlist": { items: [] }, "GET /api/users/9/history": { own: true, items: [item] }, "POST /api/attendance": {} });
  renderPage(<ProfileLists userId={9} apiBase="" own onOpen={() => {}} />);
  await userEvent.click(screen.getByRole("tab", { name: "History" }));
  const ticket = (await screen.findByRole("button", { name: "Suspiria" })).closest(".paper-ticket");
  expect(ticket).toHaveClass("tinted");
  expect(within(ticket).getByRole("button", { name: "Went" })).toHaveAttribute("aria-pressed", "true");
  await userEvent.click(within(ticket).getByRole("button", { name: "Didn't go" }));
  expect(calls.find(c => c.path === "/api/attendance").body).toEqual({ showtime_id: 3, status: "missed" });
  expect(ticket).toHaveClass("missed");
});

test("a poll's winner sits on its poster's color, or on gold when it has none", () => {
  const option = { text: "Whalefall", extra: { poster_url: "https://image.tmdb.org/t/p/w342/w.jpg" } };
  const { container, rerender } = render(<AnswerWinner option={{ ...option, color: "#1c4b5f" }} />);
  expect(container.firstChild).toHaveClass("toned");
  expect(container.firstChild.style.getPropertyValue("--film")).toBe("#1c4b5f");
  rerender(<AnswerWinner option={option} />);
  expect(container.firstChild).not.toHaveClass("toned");
});

test("every icon the site asks for is there", () => {
  const { container } = render(<Poster movie={{ title: "The Thing" }} />);
  expect(container.querySelector(".poster-ph-mark")).toBeInTheDocument();
  const asked = ["index.html", "vite.config.js", "public/push-sw.js", "src/ui/ui.css", "src/shell/InstallPrompt.jsx", "src/pages/StyleguidePage.jsx"]
    .flatMap(f => [...read(f).matchAll(/(?:["'(]|%SITE_URL%)\/([\w-]+\.(?:png|svg|ico))/g)].map(m => m[1]));
  expect(new Set(asked).size).toBeGreaterThan(8);
  expect(asked).toContain("share-card.png");
  expect(asked.filter(f => !existsSync(join(ROOT, "public", f)))).toEqual([]);
});
