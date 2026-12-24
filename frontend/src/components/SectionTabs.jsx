import { Link, useLocation, useSearchParams } from "react-router-dom";
import { useShell } from "../shell/AppShell";
import Icon from "../ui/Icon";
import RouteTabs from "../ui/RouteTabs";
import { runsClub } from "../roles";

// A section's pages, in the same row at the top of each, for club members (the
// menu is just Discover, Club and Play for them; everyone else's menu has
// Calendar and Theatres in it, so there's no row to show).
const usable = shell => !!shell?.group && !!shell.user && !shell.user.is_guest;

export function DiscoverTabs() {
  const shell = useShell(), { pathname } = useLocation();
  if (!usable(shell)) return null;
  const tabs = [["/", "Discover"], ["/calendar", "Calendar"], ["/browse", "Browse"]].map(([to, label]) => ({ to, label, on: pathname === to }));
  return <RouteTabs label="Discover" tabs={tabs} />;
}

export const CLUB_TABS = ["members", "leaderboard", "settings"];             // the Club page's own, by ?tab=

export default function ClubTabs() {
  const shell = useShell(), { pathname } = useLocation(), [params] = useSearchParams();
  if (!usable(shell)) return null;
  const runs = runsClub(shell.role), asked = params.get("tab");
  const tab = CLUB_TABS.includes(asked) && (asked !== "settings" || runs) ? asked : null;
  const page = (to, label) => ({ to, label, on: pathname === to && (to !== "/club" || !tab) });
  const own = (key, label) => ({ to: `/club?tab=${key}`, label, on: pathname === "/club" && tab === key });
  // Settings is pinned at the end, so it's never off the side of a phone.
  return (
    <div className="route-tabs-wrap">
      <RouteTabs label="Club" tabs={[page("/club", "Home"), page("/feed", "Feed"), own("members", "Members"), own("leaderboard", "Leaderboard"), page("/theatres", "Theatres")]} />
      {runs && <Link to="/club?tab=settings" className={`route-tabs-pin${pathname === "/club" && tab === "settings" ? " active" : ""}`}
                     aria-label="Club settings" aria-current={pathname === "/club" && tab === "settings" ? "page" : undefined}><Icon name="filter" size={20} /><span>Settings</span></Link>}
    </div>
  );
}
