import { useState, useEffect, useCallback, Suspense } from "react";
import PageLoading, { LoadError } from "./ui/Loading";
import { BrowserRouter, Routes, Route, Navigate, useLocation, useParams, useSearchParams } from "react-router-dom";
import DiscoverPage from "./pages/DiscoverPage";       // home: in the main bundle
import lazyPage from "./lazyPage";

// Every other page loads when first visited (R9e).
const Calendar = lazyPage(() => import("./pages/Calendar"));
const Login = lazyPage(() => import("./pages/Login"));
const GroupDiscovery = lazyPage(() => import("./pages/GroupDiscovery"));
const ClubPage = lazyPage(() => import("./pages/ClubPage"));
const PollDetailPage = lazyPage(() => import("./pages/PollDetailPage"));
const PollEditorPage = lazyPage(() => import("./pages/PollEditorPage"));
const ChallengePage = lazyPage(() => import("./pages/ChallengePage"));
const TournamentPage = lazyPage(() => import("./pages/TournamentPage"));
const VerifySignin = lazyPage(() => import("./pages/VerifySignin"));
const InvitePage = lazyPage(() => import("./pages/InvitePage"));
const JoinPage = lazyPage(() => import("./pages/JoinPage"));
const MePage = lazyPage(() => import("./pages/MePage"));
const FilmPage = lazyPage(() => import("./pages/FilmPage"));
const BrowsePage = lazyPage(() => import("./pages/BrowsePage"));
const FeedPage = lazyPage(() => import("./pages/FeedPage"));
const PlayPage = lazyPage(() => import("./pages/PlayPage"));
const OpenPlay = lazyPage(() => import("./pages/OpenPlay"));
const FriendsPlay = lazyPage(() => import("./pages/FriendsPlay"));
const FromDiscord = lazyPage(() => import("./pages/FromDiscord"));
const HelpPage = lazyPage(() => import("./pages/HelpPage"));
const TheatresPage = lazyPage(() => import("./pages/Theatres"), "TheatresPage");
const TheatrePage = lazyPage(() => import("./pages/Theatres"), "TheatrePage");
const SpotlightsPage = lazyPage(() => import("./pages/DiscoverMore"), "SpotlightsPage");
const DoublesPage = lazyPage(() => import("./pages/DiscoverMore"), "DoublesPage");
const StyleguidePage = lazyPage(() => import("./pages/StyleguidePage"));
const PersonPage = lazyPage(() => import("./pages/PersonPage"));
const DeleteAccount = lazyPage(() => import("./pages/DeleteAccount"));
const NotFound = lazyPage(() => import("./pages/NotFound"));
import AppShell from "./shell/AppShell";
import { rememberNext, safeNext } from "./afterSignIn";
import { clearCache, getJson } from "./api";
import { SITE_NAME } from "./site";
import { keep, recall } from "./storage";

const API_BASE = import.meta.env.VITE_API_BASE || "";

// Results of "Sign in with Discord" / "Connect Discord", passed back by the
// backend as ?discord=… or ?discord_error=…
const DISCORD_NOTICES = {
  connected: "Discord connected. Anything you did in Discord is now part of this account.",
  expired: "That Discord sign-in expired. Please try again.",
  cancelled: "Discord sign-in was cancelled.",
  failed: "Couldn't reach Discord. Please try again.",
  taken: "That Discord account is already connected to a different Cinema Club account.",
  inactive: "That account has been deactivated.",
  unavailable: "Discord sign-in isn't set up on this site yet.",
  signed_out: "Sign in first, then connect Discord in Settings.",
  not_you: "That's not the Discord account connected to this one.",
};

function readDiscordNotice() {
  const params = new URLSearchParams(window.location.search);
  const error = params.get("discord_error");
  const key = error || (params.get("discord") === "connected" ? "connected" : null);
  if (!key) return null;
  return { text: DISCORD_NOTICES[key] || "Discord sign-in didn't work. Please try again.", error: !!error };
}

function Loading() {
  return (
    <div className="loading-screen">
      <span className="marquee-text">{SITE_NAME.toUpperCase()}</span>
    </div>
  );
}

// The sign-in page (/signin?next=…): back to where you were once signed in.
function SignIn({ user, apiBase }) {
  const [params] = useSearchParams();
  const target = safeNext(params.get("next")) || "/";
  if (user && !user.is_guest) return <Navigate to={target} replace />;
  rememberNext(target);
  // A guest here is keeping their profile: signing up or in brings it along.
  return <Login apiBase={apiBase} next={target} keeping={!!user?.is_guest} />;
}

// Pages that need an account (your profile, a club's polls / members / board).
function RequireSignIn({ user, children }) {
  const location = useLocation();
  if (!user) return <Navigate to={`/signin?next=${encodeURIComponent(location.pathname + location.search)}`} replace />;
  return children;
}

// Play: a club's games for its members, the film games for everyone else. Polls and challenges with no club are With friends,
// which is there for members too. What only a club has (bingo, its boards) sends anybody else to Play itself.
const OPEN_SECTIONS = { today: null, puzzles: null, games: null, trivia: "trivia" };
function Play({ user, groupId }) {
  const { section = "today", game } = useParams();
  if (section === "friends") return <FriendsPlay user={user} apiBase={API_BASE} />;
  if (!groupId && ["polls", "challenges"].includes(section)) return <Navigate to="/play/friends" replace />;
  if (!groupId && !(section in OPEN_SECTIONS)) return <Navigate to="/play" replace />;
  if (!groupId && section in OPEN_SECTIONS) return <OpenPlay user={user} apiBase={API_BASE} focus={game === "higher-lower" ? "higher_lower" : OPEN_SECTIONS[section]} puzzle={section === "puzzles" ? game : null} />;
  return <RequireSignIn user={user}><PlayPage user={user} apiBase={API_BASE} groupId={groupId} /></RequireSignIn>;
}

const GROUP_KEY = "cinemaclub_group_id";             // the club you were last in, on this device
const lastGroupId = () => parseInt(recall(GROUP_KEY), 10) || null;

export default function App() {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);       // couldn't find out who you are, or your clubs
  const [hasGroups, setHasGroups] = useState(true); // assume true until proven otherwise
  const [groups, setGroups] = useState([]);          // yours, each with your role (R5c)
  const [activeGroupId, setActiveGroupId] = useState(lastGroupId);
  const [notice, setNotice] = useState(readDiscordNotice);
  // Back from "Sign in with Discord" as signed in: if the browser didn't keep
  // the session, say so instead of silently showing the sign-in page again.
  const [fromDiscord] = useState(() => new URLSearchParams(window.location.search).get("discord") === "signed_in");

  // Drop the ?discord… result params once read, keeping any others (?showtime=).
  useEffect(() => {
    const url = new URL(window.location.href);
    if (!url.searchParams.has("discord") && !url.searchParams.has("discord_error")) return;
    url.searchParams.delete("discord");
    url.searchParams.delete("discord_error");
    window.history.replaceState(null, "", url.pathname + url.search + url.hash);
  }, []);

  // Your clubs. When they can't be loaded, what was there stays (false: say so
  // if there was nothing yet).
  const fetchGroups = useCallback(async () => {
    let found;
    try { found = await getJson(`${API_BASE}/api/groups`, { cache: false }); } catch { return false; }
    setHasGroups(found.length > 0);
    setGroups(found);
    const last = lastGroupId();
    const id = found.some(g => g.id === last) ? last : found[0]?.id ?? null;
    setActiveGroupId(id);
    keep(GROUP_KEY, id);
    return true;
  }, []);

  // Only the server saying "nobody" is signed out: a slow or failed answer
  // isn't, so it offers another go instead of the visitors' site.
  const fetchUser = useCallback(async () => {
    setLoading(true);
    setFailed(false);
    try {
      const d = await getJson(`${API_BASE}/api/auth/me`, { cache: false });
      setUser(d.user || null);
      if (!d.user && fromDiscord) {
        setNotice({ error: true, text: "Discord signed you in, but this browser didn't keep the sign-in. "
          + "Try once more, or use the email link below." });
      }
      if (d.user && !(await fetchGroups())) setFailed(true);
    } catch {
      setFailed(true);
    } finally {
      setLoading(false);
    }
  }, [fetchGroups, fromDiscord]);

  useEffect(() => { fetchUser(); }, [fetchUser]);

  function handleLogin(u) {
    clearCache();                     // pages reload as this account
    setUser(u);
    fetchGroups().then(ok => { if (!ok) setFailed(true); });
  }

  function handleGone() {             // they deleted their account
    clearCache();
    setUser(null);
    setGroups([]);
  }

  // Public pages run in club mode only for a signed-in member of a club —
  // never for a guest (whatever club this browser last remembered).
  const scopeGroupId = user && !user.is_guest && hasGroups ? activeGroupId : null;
  const scopeGroup = groups.find(g => g.id === scopeGroupId) || null;   // its role decides what you can do

  function handleSetGroupId(id) {
    setActiveGroupId(id);
    setHasGroups(true);
    keep(GROUP_KEY, id);
    fetchGroups();                  // a club just joined or made: pick up your role there
  }

  // useTransitions off: tapped filters and tabs live in the address, and have to light up at once.
  return (
    <BrowserRouter useTransitions={false}>
      {notice && (
        <div className={`site-notice${notice.error ? " error" : ""}`} role="status">
          <span>{notice.text}</span>
          <button type="button" aria-label="Dismiss" onClick={() => setNotice(null)}>&times;</button>
        </div>
      )}
      {loading ? <Loading /> : failed ? <div className="page"><LoadError what={SITE_NAME} onRetry={fetchUser} /></div> : (
      <Suspense fallback={<div className="page"><PageLoading /></div>}>
      <Routes>
        {/* Emailed sign-in links land here. */}
        <Route path="/auth/verify" element={<VerifySignin apiBase={API_BASE} onLogin={handleLogin} />} />
        <Route path="/auth/discord" element={<FromDiscord user={user} apiBase={API_BASE} onLogin={handleLogin} />} />
        <Route path="/signin" element={<SignIn user={user} apiBase={API_BASE} />} />
        {/* A member's own link to ask to join their club, and an admin's emailed invite. */}
        <Route path="/join/:token" element={<JoinPage user={user} setGroupId={handleSetGroupId} apiBase={API_BASE} />} />
        <Route path="/invite/:token" element={<InvitePage user={user} onLogin={handleLogin} setGroupId={handleSetGroupId} apiBase={API_BASE} />} />
        {/* Every page shares the app shell; what's playing is public (R5a). */}
        <Route element={<AppShell user={user} setUser={setUser} apiBase={API_BASE} groupId={scopeGroupId} group={scopeGroup}
                                  groups={groups} setGroupId={handleSetGroupId} refreshGroups={fetchGroups} />}>
          <Route path="/" element={<DiscoverPage user={user} apiBase={API_BASE} groupId={scopeGroupId} />} />
          <Route path="/calendar" element={<Calendar user={user} apiBase={API_BASE} groupId={scopeGroupId} />} />
          <Route path="/films/:id" element={<FilmPage user={user} apiBase={API_BASE} groupId={scopeGroupId} />} />
          {/* Discover is home now; old /discover links land there too. */}
          <Route path="/discover" element={<Navigate to="/" replace />} />
          <Route path="/discover/spotlights" element={<SpotlightsPage apiBase={API_BASE} groupId={scopeGroupId} />} />
          <Route path="/discover/doubles" element={<DoublesPage apiBase={API_BASE} groupId={scopeGroupId} />} />
          <Route path="/browse" element={<BrowsePage apiBase={API_BASE} groupId={scopeGroupId} user={user} />} />
          <Route path="/theatres" element={<TheatresPage key={scopeGroupId} apiBase={API_BASE} groupId={scopeGroupId} />} />
          <Route path="/theatres/:slug" element={<TheatrePage apiBase={API_BASE} groupId={scopeGroupId} />} />
          <Route path="/me" element={<RequireSignIn user={user}><MePage user={user} apiBase={API_BASE} groupId={scopeGroupId} /></RequireSignIn>} />
          <Route path="/delete-account" element={<DeleteAccount user={user} apiBase={API_BASE} onLogin={handleLogin} onGone={handleGone} />} />
          <Route path="/groups" element={
            <RequireSignIn user={user}>
              <GroupDiscovery user={user} setUser={setUser} apiBase={API_BASE} activeGroupId={activeGroupId} setGroupId={handleSetGroupId} />
            </RequireSignIn>} />
          <Route path="/feed" element={
            <RequireSignIn user={user}><FeedPage user={user} apiBase={API_BASE} groupId={scopeGroupId} /></RequireSignIn>} />
          <Route path="/help" element={<HelpPage apiBase={API_BASE} />} />
          <Route path="/people/:id" element={
            <RequireSignIn user={user}><PersonPage user={user} apiBase={API_BASE} groupId={scopeGroupId} /></RequireSignIn>} />
          <Route path="/styleguide" element={<RequireSignIn user={user}><StyleguidePage /></RequireSignIn>} />
          <Route path="/play" element={<Play user={user} groupId={scopeGroupId} />} />
          <Route path="/play/:section" element={<Play user={user} groupId={scopeGroupId} />} />
          <Route path="/play/:section/:game" element={<Play user={user} groupId={scopeGroupId} />} />
          <Route path="/club" element={
            <RequireSignIn user={user}><ClubPage user={user} apiBase={API_BASE} /></RequireSignIn>} />
          {/* The old Members and Leaderboard pages are on the Club page (R6b). */}
          <Route path="/members" element={<Navigate to="/club?tab=members" replace />} />
          <Route path="/leaderboard" element={<Navigate to="/club?tab=leaderboard" replace />} />
          {/* Polls live on Play (R15). */}
          <Route path="/polls" element={<Navigate to="/play/polls" replace />} />
          <Route path="/polls/new" element={<PollEditorPage apiBase={API_BASE} activeGroupId={scopeGroupId} />} />
          {/* Anybody can open one of these with its link; without, the page says how to get in (components/WayIn.jsx). */}
          <Route path="/challenges/:challengeId" element={<ChallengePage apiBase={API_BASE} />} />
          <Route path="/tournaments/:tournamentId" element={<TournamentPage apiBase={API_BASE} user={user} />} />
          <Route path="/polls/:pollId/edit" element={
            <RequireSignIn user={user}><PollEditorPage apiBase={API_BASE} activeGroupId={scopeGroupId} /></RequireSignIn>} />
          <Route path="/polls/:pollId" element={<PollDetailPage user={user} setUser={setUser} apiBase={API_BASE} />} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Routes>
      </Suspense>
      )}
    </BrowserRouter>
  );
}
