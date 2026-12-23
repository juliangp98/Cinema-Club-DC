import fs from "node:fs";
import Sheet from "../src/ui/Sheet";
import Tour from "../src/shell/Tour";
import { renderPage } from "./support";

// What an open sheet or tour does to the page behind it: it stops scrolling,
// and nothing else. The page scrolls on <html>; locking <body> made the top bar
// and the phone tabs slide out of view.

const locked = () => document.documentElement.classList.contains("scroll-locked");

test("a sheet holds the page itself still, and lets go when the last one closes", () => {
  const first = renderPage(<Sheet label="One" onClose={() => {}}>one</Sheet>);
  const second = renderPage(<Sheet label="Two" onClose={() => {}}>two</Sheet>);
  expect(locked()).toBe(true);
  expect(document.body.style.overflow).toBe("");
  first.unmount();                                  // closed out of order: one is still open
  expect(locked()).toBe(true);
  second.unmount();
  expect(locked()).toBe(false);
});

test("the scrollbar's room is kept, so nothing moves sideways", () => {
  const root = document.documentElement;
  Object.defineProperty(root, "clientWidth", { configurable: true, value: window.innerWidth - 11 });
  try {
    const first = renderPage(<Sheet label="One" onClose={() => {}}>one</Sheet>);
    expect(root.style.paddingRight).toBe("11px");
    Object.defineProperty(root, "clientWidth", { configurable: true, value: window.innerWidth });     // it's gone now
    const second = renderPage(<Sheet label="Two" onClose={() => {}}>two</Sheet>);
    expect(root.style.paddingRight).toBe("11px");                                                        // a second one keeps it
    first.unmount();
    second.unmount();
    expect(root.style.paddingRight).toBe("");
  } finally { delete root.clientWidth; }
});

test("only the top sheet can be reached, and the focus goes back where it was", () => {
  const root = Object.assign(document.createElement("div"), { id: "root" });
  document.body.append(root);
  try {
    root.innerHTML = "<button>open</button>";
    const opener = root.firstChild;
    opener.focus();
    const first = renderPage(<Sheet label="One" onClose={() => {}}><button>in one</button></Sheet>);
    const [one] = document.querySelectorAll(".ui-sheet-backdrop");
    expect([root.hasAttribute("inert"), one.hasAttribute("inert")]).toEqual([true, false]);
    const second = renderPage(<Sheet label="Two" onClose={() => {}}>two</Sheet>);
    expect(one.hasAttribute("inert")).toBe(true);                       // the one underneath waits too
    second.unmount();
    expect([root.hasAttribute("inert"), one.hasAttribute("inert")]).toEqual([true, false]);
    const back = vi.spyOn(opener, "focus").mockImplementation(() => expect(root.hasAttribute("inert")).toBe(false));
    first.unmount();
    expect(back).toHaveBeenCalled();
    expect(root.hasAttribute("inert")).toBe(false);
  } finally { root.remove(); }
});

test("the tour does the same", () => {
  const { unmount } = renderPage(<Tour inClub={false} onFinish={() => {}} />);
  expect([locked(), document.body.style.overflow]).toEqual([true, ""]);
  unmount();
  expect(locked()).toBe(false);
});

test("the lock is on the element that scrolls", () => {
  const css = fs.readFileSync("src/index.css", "utf8");
  expect(css).toMatch(/html\.scroll-locked\s*{[^}]*overflow-y:\s*hidden/);
});
