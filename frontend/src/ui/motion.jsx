import { useEffect, useState } from "react";

// What moves on the site, from one place (the style guide's Motion section shows each, and says
// what it's for). Timings are tokens in index.css: --quick for an answer to a tap, --move for
// something arriving, --slow for a moment. Someone who asks for less motion gets none of it:
// that's one rule in index.css, so nothing here needs to check.

// A number that rolls up into place, and again when it changes.
export function RollUp({ children }) {
  return <span className="roll"><span key={String(children)}>{children}</span></span>;
}

// A small pop-up that goes away by itself, for a result or a milestone you'd otherwise miss:
//   popUp("Paddington is on your list.")
// One at a time, in turn. What it says is always somewhere on the page too. The shell (and the
// tests' renderPage) mounts the one PopHost.
export const POP_FOR = 4500;
let say = null;
export const popUp = text => say?.(text);

export function PopHost() {
  const [waiting, setWaiting] = useState([]);
  useEffect(() => {
    let n = 0;
    const add = text => setWaiting(prev => [...prev, { id: n += 1, text }]);
    say = add;
    return () => { if (say === add) say = null; };
  }, []);
  const now = waiting[0];
  useEffect(() => {
    if (!now) return undefined;
    const timer = setTimeout(() => setWaiting(prev => prev.slice(1)), POP_FOR);
    return () => clearTimeout(timer);
  }, [now]);
  return now ? <p key={now.id} className="pop-note" role="status">{now.text}</p> : null;
}
