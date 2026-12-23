import { render } from "@testing-library/react";
import fs from "node:fs";
import Sheet from "../src/ui/Sheet";
import Tour from "../src/shell/Tour";
import { renderPage } from "./support";

// What an open sheet or tour does to the page behind it: it stops scrolling,
// and nothing else. The page scrolls on <html>; locking <body> made the top bar
// and the phone tabs slide out of view.

const locked = () => document.documentElement.classList.contains("scroll-locked");

test("a sheet holds the page itself still, and lets go when the last one closes", () => {
  const first = render(<Sheet label="One" onClose={() => {}}>one</Sheet>);
  const second = render(<Sheet label="Two" onClose={() => {}}>two</Sheet>);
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
    const first = render(<Sheet label="One" onClose={() => {}}>one</Sheet>);
    expect(root.style.paddingRight).toBe("11px");
    Object.defineProperty(root, "clientWidth", { configurable: true, value: window.innerWidth });     // it's gone now
    const second = render(<Sheet label="Two" onClose={() => {}}>two</Sheet>);
    expect(root.style.paddingRight).toBe("11px");                                                        // a second one keeps it
    first.unmount();
    second.unmount();
    expect(root.style.paddingRight).toBe("");
  } finally { delete root.clientWidth; }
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
