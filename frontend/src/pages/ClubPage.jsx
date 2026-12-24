import { useState } from "react";
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import PageHeader from "../ui/PageHeader";
import { CardState } from "../ui/Loading";
import Avatar, { ClubBadge } from "../ui/Avatar";
import ClubBoard from "../components/ClubBoard";
import ClubHome from "../components/ClubHome";
import ClubSettings from "../components/ClubSettings";
import MembersTools from "../components/MembersTools";
import ClubTabs, { CLUB_TABS } from "../components/SectionTabs";
import { useShell } from "../shell/AppShell";
import useShowtimeSheet from "../shell/useShowtimeSheet";
import { roleLabel, runsClub } from "../roles";
import { personPath } from "../ui/PersonLink";
import { count } from "../names";
import { monthDay } from "../dates";
import { MOVED } from "../settingsPages";
import { useJson, send } from "../api";
import { askFirst } from "../ui/ask";
import "./Club.css";

const ROLE_ORDER = { admin: 0, organizer: 1, member: 2, viewer: 3 };
const TITLES = { members: "Members", leaderboard: "Leaderboard" };       // (Settings has its own, by page)

// The club's page (R6b): its front (ClubHome: tonight, the map, the month and
// the latest films); members as tiles; the leaderboard by period; and settings
// for organizers and admins, a page for each part of them (ClubSettings).
// ?tab= picks which, so the old /members and /leaderboard links land on
// theirs. The row at the top (ClubTabs) has the Feed and Theatres in it too.
export default function ClubPage({ user, apiBase }) {
  const shell = useShell();
  const navigate = useNavigate();
  const group = shell?.group;
  const [params] = useSearchParams(), { hash } = useLocation();
  const isAdmin = shell?.role === "admin";
  const asked = params.get("tab");
  const tab = CLUB_TABS.includes(asked) && (asked !== "settings" || runsClub(shell?.role)) ? asked : null;
  const { openShowtime, sheet } = useShowtimeSheet({ user, apiBase, groupId: group?.id });

  if (!group) {
    return (
      <div className="page">
        <p className="pv-empty">You're not in a club yet. <Link to="/groups">Find or start one →</Link></p>
      </div>
    );
  }

  if (asked === "settings" && MOVED[hash.slice(1)]) return <Navigate to={MOVED[hash.slice(1)]} replace />;
  return (
    <div className="page club-page">
      <ClubTabs />
      {tab ? TITLES[tab] && <PageHeader title={TITLES[tab]} /> : (
        <>
          <header className="club-hero">
            <ClubBadge group={group} size={56} />
            <div className="club-hero-text">
              <h1 className="deco club-hero-name">{group.name}</h1>
              {group.description && <p className="club-hero-desc">{group.description}</p>}
              <p className="club-hero-meta">
                <Link to="/club?tab=members">{count(group.member_count, "member")}</Link> · you're {isAdmin ? "an" : "a"} {roleLabel(shell.role).toLowerCase()}
              </p>
            </div>
          </header>
          <ClubHome group={group} apiBase={apiBase} user={user} canParticipate={shell.canParticipate} openShowtime={openShowtime} />
        </>
      )}
      {tab === "members" && (
        <>
          <Members group={group} apiBase={apiBase} viewerId={user.id} />
          {runsClub(shell.role) && <MembersTools group={group} apiBase={apiBase} viewerId={user.id} isAdmin={isAdmin} onChanged={() => shell.refreshGroups?.()} />}
          <LeaveClub group={group} apiBase={apiBase} userId={user.id}
                     onLeft={async () => { await shell.refreshGroups?.(); navigate("/", { replace: true }); }} />
        </>
      )}
      {tab === "leaderboard" && <ClubBoard group={group} apiBase={apiBase} viewerId={user.id} />}
      {tab === "settings" && (
        <ClubSettings group={group} apiBase={apiBase} isAdmin={isAdmin}
                      onChanged={() => shell.refreshGroups?.()}
                      onDeleted={async () => { await shell.refreshGroups?.(); navigate("/groups"); }} />
      )}
      {sheet}
    </div>
  );
}

const activeMembers = data => (data || []).filter(m => m.status === "active" && m.user)
  .sort((a, b) => (ROLE_ORDER[a.role] ?? 2) - (ROLE_ORDER[b.role] ?? 2) || a.user.name.localeCompare(b.user.name));

// Members as poster-style tiles: picture, name, role, and how often they've
// been out this month (or when they last were).
function Members({ group, apiBase, viewerId }) {
  const { data, error, reload } = useJson(`${apiBase}/api/groups/${group.slug}/members`);
  const { data: stats } = useJson(`${apiBase}/api/groups/${group.id}/stats`);
  if (!data) return <CardState what="the members" error={error} onRetry={reload} />;
  const stat = uid => {
    const s = stats?.members?.[uid];
    if (!s) return null;
    if (s.screenings) return `${s.screenings} screening${s.screenings === 1 ? "" : "s"} this month`;
    return s.last_out ? `Last out ${monthDay(s.last_out)}` : "No screenings yet";
  };
  return (
    <ul className="club-tiles">
      {activeMembers(data).map(m => (
        <li key={m.id}>
          <Link className={`club-tile${m.user.id === viewerId ? " me" : ""}`} to={personPath(m.user.id)}>
            <Avatar user={m.user} size={72} />
            <span className="club-tile-name">{m.user.name}{m.user.id === viewerId && <span className="club-you"> (you)</span>}</span>
            <span className={`ui-badge${m.role === "admin" ? " gold" : m.role === "organizer" ? " go" : ""}`}>{roleLabel(m.role || "member")}</span>
            {stat(m.user.id) && <span className="club-tile-stat">{stat(m.user.id)}</span>}
          </Link>
        </li>
      ))}
    </ul>
  );
}

// Leave the club: your plans and history stay yours, but you stop seeing
// the club. The server keeps a club from losing its only admin.
export function LeaveClub({ group, apiBase, userId, onLeft }) {
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  async function leave() {
    if (!(await askFirst(`Leave ${group.name}?`, { yes: "Leave", danger: true, detail: `You'll stop seeing its plans, feed and games, here and in Discord, where the bot stops counting you as a member. ${group.is_public ? "You can ask to join again later." : "To come back, you'd need an invite."}` }))) return;
    setBusy(true);
    setError(null);
    try {
      await send(`${apiBase}/api/groups/${group.slug}/members/${userId}`, "DELETE");
      onLeft();
    } catch (e) {
      setError(e.data?.error || "Couldn't leave right now. Try again.");
    } finally { setBusy(false); }
  }
  return (
    <div className="club-leave" id="leave-club">
      <button type="button" className="btn btn-sm btn-ghost club-leave-btn" disabled={busy} onClick={leave}>Leave this club</button>
      {error && <p className="ui-hint" role="status">{error}</p>}
    </div>
  );
}
