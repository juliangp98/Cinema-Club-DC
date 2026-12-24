import { useLocation, useSearchParams } from "react-router-dom";
import { useShell } from "../shell/AppShell";
import RouteTabs from "../ui/RouteTabs";
import { runsClub } from "../roles";
import { answerable, useRequests } from "./JoinRequests";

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

// `requests`: who's asking to join (useRequests), where the page has them already.
export default function ClubTabs({ requests }) {
  const shell = useShell(), { pathname } = useLocation(), [params] = useSearchParams();
  const { data } = useRequests(requests || !usable(shell) ? null : shell);
  if (!usable(shell)) return null;
  const runs = runsClub(shell.role), asked = params.get("tab");
  const tab = CLUB_TABS.includes(asked) && (asked !== "settings" || runs) ? asked : null;
  const page = (to, label) => ({ to, label, on: pathname === to && (to !== "/club" || !tab) });
  const own = (key, label) => ({ to: `/club?tab=${key}`, label, on: pathname === "/club" && tab === key });
  const asking = answerable(requests || data).length;
  return <RouteTabs label="Club" tabs={[page("/club", "Home"), page("/feed", "Feed"),
                                        { ...own("members", "Members"), count: asking, counted: `${asking} asking to join` },
                                        own("leaderboard", "Leaderboard"), page("/theatres", "Theatres")]}
                    pin={runs ? { ...own("settings", "Settings"), icon: "filter" } : null} />;
}
