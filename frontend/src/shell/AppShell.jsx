import { createContext, useContext, useState, useCallback, useEffect, useLayoutEffect, Suspense } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import GroupSwitcher from "../components/GroupSwitcher";
import lazyPage from "../lazyPage";
import ErrorBoundary from "../ui/ErrorBoundary";
import Loading from "../ui/Loading";
import Menu, { MenuItem, MenuDivider, MenuLabel } from "../ui/Menu";
import Avatar from "../ui/Avatar";
import Icon from "../ui/Icon";
import { useActivity, ActivityBell, ActivityPanel } from "./Activity";
import { accountLabel } from "../accountLabel";
import InstallPrompt from "./InstallPrompt";
import { clearCache, send, setRequestCity } from "../api";
import { DEFAULT_CITY, guessCity, readCity, useCities, writeCity } from "../places";
import { SITE_NAME } from "../site";
import { keep, recall } from "../storage";
import CityMenu from "./CityMenu";
import useArrival from "../arrive";
import { routeMeta, setPageMeta, setSeoCity } from "../seo";
import { PAGE_TOURS } from "./pageTours";
import { TopbarTour } from "../ui/PageTourControls";
import { AskHost, askFirst } from "../ui/ask";
import { PopHost } from "../ui/motion";

const Tour = lazyPage(() => import("./Tour"));                                 // R11, on demand
const PageTour = lazyPage(() => import("./Tour"), "PageTour");                  // 7f, on demand

// Everything signed-in pages share: the top bar (desktop nav, group switcher,
// the activity bell, your menu), the bottom tab bar on phones, the profile
// editor and the activity panel. Pages get at these through useShell()
// instead of each building its own header.
export const ShellContext = createContext(null);
export const useShell = () => useContext(ShellContext);

// Discover is home (R3c). Visitors get the public pages; Clubs is for finding
// a club (R5a). Members get three places, each with its pages in a row at the
// top (components/SectionTabs, Play's own): Discover holds the Calendar and
// Browse; Club the Feed, the Theatres map, members and the leaderboard; Play
// (R10) the games, polls and kernels. `also`: the addresses that belong to one.
const DISCOVER = { to: "/", label: "Discover", icon: "compass", end: true };
const PUBLIC_NAV = [
  { ...DISCOVER, also: ["/browse", "/films", "/discover"] },
  { to: "/calendar", label: "Calendar", icon: "calendar" },
  { to: "/theatres", label: "Theatres", icon: "theatre" },
  { to: "/play", label: "Play", icon: "games", also: ["/polls", "/challenges", "/tournaments"] },
];
const CLUB_NAV = [
  { ...DISCOVER, also: ["/browse", "/films", "/discover", "/calendar"] },
  { to: "/club", label: "Club", icon: "users", also: ["/feed", "/theatres", "/people"] },
  { to: "/play", label: "Play", icon: "games", also: ["/polls", "/challenges", "/tournaments"] },
];
const NO_CLUB_NAV = [...PUBLIC_NAV, { to: "/groups", label: "Clubs", icon: "users" }];

const CAME_FOR = /^\/(auth|join|invite|signin|polls|challenges|tournaments|play\/.+|delete-account)(\/|$)/;
const linkClass = (base, also, pathname) => ({ isActive }) =>
  `${base}${isActive || also?.some(a => pathname === a || pathname.startsWith(`${a}/`)) ? " active" : ""}`;

export default function AppShell({ user, setUser, apiBase, groupId, group, groups, setGroupId, refreshGroups }) {
  const navigate = useNavigate();
  const { pathname, search } = useLocation();
  const NAV = !user || user.is_guest ? PUBLIC_NAV : groupId ? CLUB_NAV : NO_CLUB_NAV;
  const signInLink = `/signin?next=${encodeURIComponent(pathname + search)}`;
  const [touring, setTouring] = useState(false);
  const [tasteVersion, setTasteVersion] = useState(0);        // bumped when Your taste changes: Discover re-picks

  // Your city (the backend's cities.py): a club's pages are its city's;
  // without one, the city you picked in the city menu (your account's, else
  // this device's), else a guess from your time zone. Every API call names it
  // (api.js), and pages start over when it changes. So until the list of
  // cities is in, yours is taken at its word (and the last guess stands in).
  const cityData = useCities(apiBase);
  const cityList = cityData?.cities || [];
  const [picked, setPicked] = useState(readCity);
  const known = slug => (!cityData || cityList.some(c => c.slug === slug) ? slug || null : null);
  const guess = cityData ? guessCity(cityList) : recall("cinemaclub_city_guess");
  useEffect(() => { if (cityData) keep("cinemaclub_city_guess", guess); }, [cityData, guess]);
  const homeCity = cityData?.default || DEFAULT_CITY;
  const city = (group?.city && (known(group.city) || group.city)) || known(user?.city) || known(picked)
    || guess || homeCity;
  setRequestCity(city);
  const pickCity = useCallback(slug => {
    setPicked(slug);
    writeCity(slug);
    if (user && !user.is_guest) {
      send(`${apiBase}/api/auth/profile`, "PUT", { city: slug }).then(d => d?.user && setUser(d.user)).catch(() => {});
    }
  }, [user, apiBase, setUser]);
  const cityInfo = cityList.find(c => c.slug === city) || null;
  const cityName = cityInfo?.name || null;
  setSeoCity(cityInfo);

  // The welcome tour (R11): on its own once per account (new ones, and
  // everyone the first time it shipped); replayable from the menu and Help.
  // Somebody who came for something (a poll, a game, a link they were sent)
  // gets that first: it waits for the first page that isn't one.
  useEffect(() => {
    if (!user || user.is_guest || user.tour_seen !== false || CAME_FOR.test(pathname)) return undefined;
    const t = setTimeout(() => setTouring(true), 900);
    return () => clearTimeout(t);
  }, [user?.id, user?.tour_seen, pathname]);   // eslint-disable-line react-hooks/exhaustive-deps
  // Page tours (7f): the ? in the top bar, any time.
  const [pageTour, setPageTour] = useState(null);
  const startPageTour = page => { if (PAGE_TOURS[page]) setPageTour(page); };

  const finishTour = useCallback(() => {
    setTouring(false);
    if (user && user.tour_seen === false) {
      send(`${apiBase}/api/me/tour`).catch(() => {});
      setUser({ ...user, tour_seen: true });
    }
  }, [user, apiBase, setUser]);

  // A visitor's first RSVP / watchlist add / reaction makes a private guest
  // profile (R5b); returns the signed-in user either way, and throws if it couldn't.
  const ensureProfile = useCallback(async () => {
    if (user) return user;
    const u = (await send(`${apiBase}/api/auth/guest`)).user;
    setUser(u);
    return u;
  }, [user, apiBase, setUser]);

  const logout = useCallback(async () => {
    if (user?.is_guest && !(await askFirst("Sign out of your guest profile?", { yes: "Sign out", danger: true,
      detail: "Your plans and watchlist can't be recovered unless you keep the profile first (add an email or Discord)." }))) return;
    try {
      await send(`${apiBase}/api/auth/logout`).catch(() => {});
    } finally {
      clearCache();                   // nothing loaded while signed in stays around
      setUser(null);
      navigate("/", { replace: true });
    }
  }, [apiBase, setUser, navigate, user]);

  useArrival();                                   // any #link glows on arrival (7f)
  // What search engines see (SEO): each address's title, description and
  // noindex for private pages — before the page's own details (a layout
  // effect runs before the pages' effects).
  useLayoutEffect(() => { setPageMeta(routeMeta(pathname, search)); }, [pathname, search, city]);
  const activity = useActivity({ apiBase, groupId: user ? groupId : null, user });
  // Links that open something the address can't show (7f): ?alerts=1 the
  // bell (a push about several alerts). Older links to the Edit profile and
  // Your taste sheets (?profile=1, ?taste=1 — Discord's /profile has them) go
  // to that page of Me → Settings, or to wherever their #anchor is now.
  useEffect(() => {
    const q = new URLSearchParams(search);
    const opener = ["alerts", "taste", "profile"].find(k => q.has(k));
    if (!user || !opener) return;
    if (opener === "alerts") {
      activity.open("mine");
      q.delete(opener);
      const rest = q.toString();
      navigate(`${pathname}${rest ? `?${rest}` : ""}${window.location.hash}`, { replace: true });
      return;
    }
    navigate(window.location.hash ? `/me?tab=settings${window.location.hash}` : `/me?tab=settings&page=${opener}`, { replace: true });
  }, [user, search]);   // eslint-disable-line react-hooks/exhaustive-deps
  // Your role in the club you're viewing (R5c): read-only members see, but don't post.
  const role = group?.role || null;
  const canParticipate = !!groupId && role !== "viewer";
  const shell = { user, setUser, apiBase, groupId, group, groups, role, canParticipate, setGroupId, refreshGroups, logout, ensureProfile,
                  city, cityName, cities: cityList, multiCity: !!cityData?.multi, pickCity,
                  editProfile: () => navigate("/me?tab=settings"), startTour: () => setTouring(true),
                  startPageTour,
                  editTaste: () => navigate("/me?tab=settings&page=taste"), tasteVersion,
                  tasteChanged: () => setTasteVersion(v => v + 1),
                  openActivity: () => activity.open("club") };

  return (
    <ShellContext.Provider value={shell}>
      <div className="shell">
        <header className="topbar">
          <NavLink to="/" className="topbar-logo" aria-label={`${SITE_NAME} — home`}>
            <span className="deco">{SITE_NAME}</span>
          </NavLink>
          <nav className="topbar-nav" aria-label="Main">
            {NAV.map(n => (
              <NavLink key={n.to} to={n.to} end={n.end} className={linkClass("topbar-link", n.also, pathname)}>{n.label}</NavLink>
            ))}
          </nav>
          <div className="topbar-spacer" />
          {cityData?.multi && !groupId && <CityMenu cities={cityList} city={city} onPick={pickCity} />}
          {user && groupId && <GroupSwitcher groups={groups} activeGroupId={groupId} setGroupId={setGroupId}
                                             cityName={cityData?.multi ? cityName : null} />}
          <TopbarTour />
          {user && <ActivityBell unread={activity.unread} onOpen={activity.open} />}
          {!user && <Link className="btn btn-sm btn-primary topbar-signin" to={signInLink}>Sign in</Link>}
          {user && <Menu
            className="topbar-avatar"
            label="Your account"
            trigger={<Avatar user={user} size={32} />}
          >
            <MenuLabel>{user.name} · {accountLabel(user)}</MenuLabel>
            <MenuItem onSelect={() => navigate("/me")}><Icon name="user" /> {user.is_guest ? "Your plans & watchlist" : <>Your profile &amp; lists</>}</MenuItem>
            {user.is_guest && <MenuItem onSelect={() => navigate("/signin?next=%2Fme")}><Icon name="edit" /> Keep your profile</MenuItem>}
            <MenuItem onSelect={() => navigate("/me?tab=settings")}><Icon name="edit" /> Settings</MenuItem>
            <MenuItem onSelect={() => setTouring(true)}><Icon name="compass" /> Take the tour</MenuItem>
            <MenuItem onSelect={() => navigate("/help")}><Icon name="help" /> Help</MenuItem>
            <MenuDivider />
            <MenuItem danger onSelect={logout}><Icon name="logout" /> Sign out</MenuItem>
          </Menu>}
        </header>

        <main className="shell-main">
          <ErrorBoundary page at={pathname}>
            <Suspense key={city === homeCity ? "home-city" : city} fallback={<div className="page"><Loading /></div>}><Outlet /></Suspense>
          </ErrorBoundary>
        </main>

        <nav className="tabbar" aria-label="Main">
          {[...NAV, user ? { to: "/me", label: "Me", icon: "user" } : { to: signInLink, label: "Sign in", icon: "user" }].map(({ to, label, icon, end, also }) => (
            <NavLink key={to} to={to} end={end} className={linkClass("tabbar-link", also, pathname)}>
              <Icon name={icon} />{label}
            </NavLink>
          ))}
        </nav>

        <InstallPrompt />
        <AskHost />
        <PopHost />

        {pageTour && <Suspense fallback={null}>
          <PageTour tour={PAGE_TOURS[pageTour]} onFinish={() => setPageTour(null)} /></Suspense>}

        {touring && <Suspense fallback={null}>
          <Tour inClub={!!groupId} onFinish={finishTour} onTaste={user ? () => navigate("/me?tab=settings&page=taste") : null} /></Suspense>}

        {activity.isOpen && (
          <ActivityPanel user={user} apiBase={apiBase} groupId={groupId} activity={activity} />
        )}

      </div>
    </ShellContext.Provider>
  );
}
