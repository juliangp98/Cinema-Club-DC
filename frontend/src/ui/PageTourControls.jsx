import { useLocation } from "react-router-dom";
import { useShell } from "../shell/AppShell";
import { PAGE_TOURS, tourFor } from "../shell/pageTours";
import Icon from "./Icon";

// The ? in the top bar, beside the bell, on pages that have a tour. The
// welcome tour ends on it; nothing on the page itself offers one.
export function TopbarTour() {
  const shell = useShell() || {};
  const page = tourFor(useLocation().pathname, !!shell.group);
  if (!page || !shell.startPageTour) return null;
  return (
    <button type="button" className="topbar-icon topbar-tour" aria-label={`Tour of ${PAGE_TOURS[page].title}`}
            title={`A quick tour of ${PAGE_TOURS[page].title}`} onClick={() => shell.startPageTour(page)}>
      <Icon name="help" />
    </button>
  );
}
