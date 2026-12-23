import { useEffect, useRef } from "react";

// Runs `fn` every `ms` while `on` and the tab is on screen, and at once when
// you come back to it.
export default function usePolling(fn, ms, on = true) {
  const latest = useRef(fn);
  latest.current = fn;
  useEffect(() => {
    if (!on) return undefined;
    const tick = () => { if (!document.hidden) latest.current(); };
    const timer = setInterval(tick, ms);
    document.addEventListener("visibilitychange", tick);
    return () => { clearInterval(timer); document.removeEventListener("visibilitychange", tick); };
  }, [ms, on]);
}
