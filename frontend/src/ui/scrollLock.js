// Holding the page still behind an overlay (sheets, the tour). The page
// scrolls on <html>, so that's what stops: locking <body> instead made body its
// own scroller and the pinned top bar and phone tabs slid away with the page.
// The scrollbar goes while it's held, so its room is kept as padding (Chrome
// ignores scrollbar-gutter once scrollbars are styled): nothing moves sideways.
// Counted, because sheets stack and can close in any order.
let holds = 0;

export function lockScroll() {
  const root = document.documentElement;
  if (!holds) root.style.paddingRight = `${Math.max(0, window.innerWidth - root.clientWidth)}px`;
  holds += 1;
  root.classList.add("scroll-locked");
  let held = true;
  return () => {
    if (!held) return;
    held = false;
    holds -= 1;
    if (holds) return;
    root.classList.remove("scroll-locked");
    root.style.removeProperty("padding-right");
  };
}
