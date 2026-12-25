import { useEffect, useState } from "react";
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import PageHeader from "../ui/PageHeader";
import Loading from "../ui/Loading";
import { ClubBadge } from "../ui/Avatar";
import ClubBoard from "../components/ClubBoard";
import ClubHome from "../components/ClubHome";
import ClubSettings from "../components/ClubSettings";
import InviteSheet from "../components/InviteSheet";
import AskingToJoin, { answerable, useRequests } from "../components/JoinRequests";
import Members from "../components/Members";
import ClubTabs, { CLUB_TABS } from "../components/SectionTabs";
import { useShell } from "../shell/AppShell";
import useShowtimeSheet from "../shell/useShowtimeSheet";
import { roleLabel, runsClub } from "../roles";
import { count } from "../names";
import { MOVED } from "../settingsPages";
import { changed, send } from "../api";
import { askFirst } from "../ui/ask";
import "./Club.css";

const TITLES = { members: "Members", leaderboard: "Leaderboard" };       // (Settings has its own, by page)

// The club's page (R6b): its front (ClubHome: tonight, the map, the month and
// the latest films, and on top who's asking to join, for whoever answers);
// members, with everything an admin does for one; the leaderboard by period;
// and settings for organizers and admins, a page for each part (ClubSettings).
// ?tab= picks which, so the old /members and /leaderboard links land on
// theirs. The row at the top (ClubTabs) has the Feed and Theatres in it too.
// ?club= is for links that come by email or from Discord: it's about that one
// of your clubs, whichever you were last in.
export default function ClubPage({ user, apiBase }) {
  const shell = useShell();
  const navigate = useNavigate();
  const group = shell?.group;
  const [params] = useSearchParams(), { hash } = useLocation();
  const isAdmin = shell?.role === "admin";
  const asked = params.get("tab");
  const tab = CLUB_TABS.includes(asked) && (asked !== "settings" || runsClub(shell?.role)) ? asked : null;
  const { openShowtime, sheet } = useShowtimeSheet({ user, apiBase, groupId: group?.id });
  const [inviting, setInviting] = useState(false);
  const { data: requests } = useRequests(shell);
  const about = Number(params.get("club")), elsewhere = about !== group?.id && shell?.groups?.some(g => g.id === about);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { if (elsewhere) shell.setGroupId(about); }, [elsewhere, about]);

  if (elsewhere) return <div className="page"><Loading /></div>;
  // Members had a section in Club settings, with links to it: it's the Members tab now.
  if (MOVED[hash.slice(1)]) return <Navigate to={MOVED[hash.slice(1)]} replace />;
  if (!group) {
    return (
      <div className="page">
        <p className="pv-empty">You're not in a club yet. <Link to="/groups">Find or start one →</Link></p>
      </div>
    );
  }

  const canInvite = isAdmin || (shell.canParticipate && group.member_links !== false);
  const invite = look => canInvite && <button type="button" className={look} onClick={() => setInviting(true)}>Invite someone</button>;
  const letIn = () => { shell.refreshGroups?.(); changed("members"); };        // how many are in, wherever that's shown
  return (
    <div className="page club-page">
      <ClubTabs requests={requests || {}} />
      {tab ? TITLES[tab] && <PageHeader title={TITLES[tab]} actions={tab === "members" && invite("btn btn-sm btn-primary")} /> : (
        <>
          <header className="club-hero">
            <ClubBadge group={group} size={56} />
            <div className="club-hero-text">
              <h1 className="deco club-hero-name">{group.name}</h1>
              {group.description && <p className="club-hero-desc">{group.description}</p>}
              <p className="club-hero-meta">
                <Link to="/club?tab=members">{count(group.member_count, "member")}</Link> · you're {isAdmin || shell.role === "organizer" ? "an" : "a"} {roleLabel(shell.role).toLowerCase()}
                {canInvite && <span className="club-hero-invite"> · {invite("linkish")}</span>}
              </p>
            </div>
          </header>
          <AskingToJoin rows={answerable(requests)} apiBase={apiBase} slug={group.slug} onAnswered={letIn} />
          <ClubHome group={group} apiBase={apiBase} user={user} canParticipate={shell.canParticipate} openShowtime={openShowtime} />
        </>
      )}
      {tab === "members" && (
        <Members group={group} apiBase={apiBase} viewerId={user.id} role={shell.role} requests={requests} onChanged={() => shell.refreshGroups?.()}>
          <LeaveClub group={group} apiBase={apiBase} userId={user.id}
                     onLeft={async () => { await shell.refreshGroups?.(); navigate("/", { replace: true }); }} />
        </Members>
      )}
      {tab === "leaderboard" && <ClubBoard group={group} apiBase={apiBase} viewerId={user.id} />}
      {tab === "settings" && (
        <ClubSettings group={group} apiBase={apiBase} isAdmin={isAdmin}
                      onChanged={() => shell.refreshGroups?.()}
                      onDeleted={async () => { await shell.refreshGroups?.(); navigate("/groups"); }} />
      )}
      {inviting && <InviteSheet group={group} apiBase={apiBase} isAdmin={isAdmin} onClose={() => setInviting(false)} onChanged={letIn} />}
      {sheet}
    </div>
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
