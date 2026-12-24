import { readdirSync, readFileSync, statSync } from "fs";
import { join } from "path";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import Prompt from "../src/ui/Prompt";
import Select from "../src/ui/Select";
import StyleguidePage from "../src/pages/StyleguidePage";
import { renderPage } from "./support";

// The style system (R15): one card surface, one prompt card, one badge, and
// the admins' style guide that shows them all.

const SRC = join(__dirname, "../src");
function files(dir, ext) {
  return readdirSync(dir).flatMap(f => {
    const p = join(dir, f);
    return statSync(p).isDirectory() ? files(p, ext) : ext.test(f) ? [p] : [];
  });
}
const css = files(SRC, /\.css$/).map(path => [path, readFileSync(path, "utf8").replace(/\/\*[\s\S]*?\*\//g, "")]);

test("the site's fonts are its own files, one for every face its styles name", () => {
  const FONTS = join(SRC, "fonts"), all = css.map(([, text]) => text).join("\n");
  expect(all + readFileSync(join(SRC, "../index.html"), "utf8")).not.toMatch(/fonts\.(googleapis|gstatic)\.com/);
  const faces = [...all.matchAll(/@font-face\s*\{([^}]*)\}/g)].map(([, body]) => body);
  const used = new Set(faces.map(f => f.match(/url\('\.\/([^']+)'\)/)[1]));
  expect([...used].sort()).toEqual(readdirSync(FONTS).filter(f => f.endsWith(".woff2")).sort());
  for (const f of used) expect(readFileSync(join(FONTS, f)).subarray(0, 4).toString("latin1")).toBe("wOF2");
  const have = new Set(faces.map(f => f.match(/font-family: '([^']+)'/)[1]));
  const named = [...all.matchAll(/--font-\w+:\s*'([^']+)'/g)].map(m => m[1]);
  expect(named.length).toBeGreaterThan(3);
  expect(named.filter(n => !have.has(n))).toEqual([]);
});

test("a class that pins something to the screen belongs to one component", () => {
  // The tour's .tour-card is position: fixed; tournament cards used the same
  // name and floated over the Feed.
  const pinned = new Set(css.flatMap(([, text]) => [...text.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
    .filter(([, , body]) => /position:\s*fixed/.test(body))
    .flatMap(([, selectors]) => selectors.split(",").map(s => (s.match(/\.([\w-]+)/g) || []).pop()?.slice(1)).filter(Boolean))));
  expect(pinned.has("tour-card")).toBe(true);
  const jsx = files(SRC, /\.jsx$/).map(path => [path, readFileSync(path, "utf8")]);
  const shared = [...pinned].map(name => [name, jsx.filter(([, text]) => new RegExp(`(?<![\\w-])${name}(?![\\w-])`).test(text)).length])
    .filter(([, n]) => n > 1);
  expect(shared).toEqual([]);
});

test("a question asked in place is the one small card, with × to put it away", async () => {
  const onClose = vi.fn();
  render(<Prompt question="Share your RSVP in Discord?" label="Share in Discord" hint="Only club members see it."
                 onClose={onClose} actions={<button>Share</button>}><label><input type="checkbox" /> Always</label></Prompt>);
  const card = screen.getByRole("group", { name: "Share in Discord" });
  expect(card).toHaveClass("ui-panel", "ui-panel-prompt");
  expect(card.querySelector(".ui-panel-body")).toHaveTextContent("Share your RSVP in Discord?");
  expect(card.querySelector(".ui-panel-body")).toHaveTextContent("Only club members see it.");
  expect(card.querySelector(".ui-panel-actions")).toContainElement(screen.getByRole("button", { name: "Share" }));
  await userEvent.click(screen.getByRole("button", { name: "Not now" }));
  expect(onClose).toHaveBeenCalled();
});

test("boxes on the card surface use the card tokens", () => {
  // Background bg3 + a border + the large radius is a card: it takes --card-*
  // so every card changes together. (The map's frame is a picture, not a card.)
  const allowed = new Set([".theatre-map iframe"]);
  const off = [];
  for (const [path, src] of css) {
    for (const [, sel, body] of src.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
      if (/background:\s*var\(--bg3\)/.test(body) && /border:\s*1px solid/.test(body)
          && /border-radius:\s*var\(--radius-lg\)/.test(body) && !allowed.has(sel.trim())) off.push(`${path}: ${sel.trim()}`);
    }
  }
  expect(off).toEqual([]);
  const root = css.find(([p]) => p.endsWith("index.css"))[1];
  for (const token of ["--card-bg", "--card-border", "--card-radius", "--card-pad"]) expect(root).toContain(`${token}:`);
});

test("the old one-off prompt and badge styles are gone", () => {
  const retired = ["share-prompt", "share-remember", "watch-discord-prompt", "alert-ask", "list-chip", "pv-status",
                   "chat-via", "theatre-card-tonight", "feed-action", "group-role-select", "club-role-select",
                   "more-scope-theatre", "ch-game-select", "club-games", "drawer-state", "play-section", "profile-editor",
                   "ui-page-subtitle"];
  const left = [];
  for (const path of files(SRC, /\.(css|jsx?)$/)) {
    const src = readFileSync(path, "utf8");
    for (const name of retired) if (new RegExp(`\\b${name}\\b`).test(src)) left.push(`${path}: ${name}`);
  }
  expect(left).toEqual([]);
});

test("every dropdown is the kit's Select: the chevron inside, the value out", async () => {
  const own = files(SRC, /\.jsx$/).filter(p => !p.endsWith(join("ui", "Select.jsx")) && /<select\b/.test(readFileSync(p, "utf8")));
  expect(own).toEqual([]);
  const onChange = vi.fn();
  render(<Select label="Game" value="random" onChange={onChange} size="sm"
                 options={[{ value: "random", label: "Random" }, { value: "trivia", label: "Trivia" }]} />);
  const box = screen.getByRole("combobox", { name: "Game" });
  expect(box.closest(".ui-select")).toHaveClass("sm");
  expect(box.nextSibling.tagName).toBe("svg");
  await userEvent.selectOptions(box, "trivia");
  expect(onChange).toHaveBeenCalledWith("trivia");
});

const group = { id: 1, name: "Cinema Club DC", slug: "ccdc", emoji: "🎬" };

test("the style guide shows the kit to admins", () => {
  renderPage(<StyleguidePage />, { shell: { group, role: "admin" } });
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Style guide");
  for (const h of ["Page width", "Buttons", "Chips and badges", "Choices", "Theatres and cities", "Panels", "Loading and errors", "Tabs",
                   "Numbers and tables", "Text", "People and clubs"]) {
    expect(screen.getByRole("heading", { name: h })).toBeInTheDocument();
  }
  expect(screen.getByRole("group", { name: "A question asked in place?" })).toHaveClass("ui-panel-prompt");
  expect(document.querySelectorAll(".ui-badge")).toHaveLength(7);                // the six tones and a city tag
  expect(screen.getByRole("group", { name: "Sample theatres" })).toHaveTextContent("Other cities");
  expect(screen.getByRole("link", { name: "‹ Club settings" })).toHaveAttribute("href", "/club?tab=settings");
  expect(screen.getByRole("navigation", { name: "Sample tabs" })).toHaveTextContent("Style guidePlayRecords");
  expect(screen.getByLabelText("Sample facts")).toHaveTextContent("Record3–1Won75%");
  expect(screen.getByLabelText("Sample details")).toHaveTextContent("closes in 2 days");
  expect(screen.getByRole("img", { name: /Sample comparison/ })).toBeInTheDocument();
  expect(screen.getByRole("list", { name: "Sample small tiles" })).toHaveClass("sm");
  expect(screen.getByRole("alert")).toHaveTextContent("Couldn't load this card.");
});

test("a long page title wraps rather than running off a phone", () => {
  const rule = css.flatMap(([, text]) => [...text.matchAll(/([^{}]+)\{([^}]*)\}/g)]).filter(([, sel]) => sel.includes(".ui-page-title .deco"));
  expect(rule.some(([, , body]) => /white-space:\s*normal/.test(body))).toBe(true);
});

test("less motion is one rule for the whole site", () => {
  const rules = css.flatMap(([, text]) => [...text.matchAll(/@media \(prefers-reduced-motion: reduce\)\s*\{([^{}]*)\{([^{}]*)\}/g)]);
  expect(rules).toHaveLength(1);
  const [, who, what] = rules[0];
  expect(who.trim()).toBe("*, *::before, *::after");
  for (const p of ["animation: none", "transition: none", "scroll-behavior: auto"]) expect(what).toContain(`${p} !important`);
  // A scroll asked for in code would ignore it.
  expect(files(SRC, /\.jsx?$/).filter(p => /behavior:\s*["']smooth/.test(readFileSync(p, "utf8")))).toEqual([]);
});

test("every field is 16px on phones, so iPhones don't zoom in on it", () => {
  const ui = css.find(([p]) => p.endsWith("ui.css"))[1];
  const phone = ui.match(/@media \(max-width: 767px\), \(pointer: coarse\)\s*\{([^{}]*)\{\s*font-size: 16px;/)?.[1] || "";
  const fields = files(SRC, /\.jsx$/).flatMap(p => [...readFileSync(p, "utf8").matchAll(/<(input|textarea)\b([^>]*?)className="([\w -]+)"/g)]
    .filter(([, , before]) => !/type="(checkbox|radio|file|range)"/.test(before)).map(m => m[3].split(" ")));
  expect(fields.length).toBeGreaterThan(10);
  expect(fields.filter(names => !names.some(n => phone.includes(`.${n}`)))).toEqual([]);
  for (const own of [".ui-search input", ".ui-select select", ".ui-select.sm select"]) expect(phone).toContain(own);
});

test("text isn't dimmed with opacity where that made it unreadable", () => {
  const text = css.map(([, t]) => t).join("\n");
  for (const sel of [".cal-cell.past", ".tour-match.status-bye", ".drawer-section-count"]) {
    const bodies = [...text.matchAll(/([^{}]+)\{([^{}]*)\}/g)].filter(([, s]) => s.split(",").some(x => x.trim() === sel)).map(m => m[2]);
    expect(bodies.length).toBeGreaterThan(0);
    expect(bodies.filter(b => /opacity/.test(b))).toEqual([]);
  }
});

test("everyone else goes back to the Club page", () => {
  renderPage(<Routes><Route path="/styleguide" element={<StyleguidePage />} /><Route path="/club" element={<p>club page</p>} /></Routes>,
             { route: "/styleguide", shell: { group, role: "member" } });
  expect(screen.getByText("club page")).toBeInTheDocument();
});

test("one search bar everywhere: Discover's (ui/SearchField)", async () => {
  const { default: SearchBox } = await import("../src/ui/SearchBox");
  const { default: PickSearch } = await import("../src/ui/PickSearch");
  const { default: HelpPage } = await import("../src/pages/HelpPage");
  const { renderPage } = await import("./support");
  const { container } = renderPage(<>
    <SearchBox ai={false} />
    <PickSearch label="Add a favorite film" search={async () => []} onPick={() => {}} />
    <HelpPage />
  </>);
  const bars = container.querySelectorAll("form.ui-search");
  expect(bars).toHaveLength(3);
  bars.forEach(bar => {
    expect(bar.querySelector("svg")).not.toBeNull();                              // the magnifier
    expect(bar.querySelector('input[type="search"]')).not.toBeNull();
  });
});
