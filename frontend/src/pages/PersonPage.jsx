import { useState } from "react";
import { Link, Navigate, useNavigate, useParams, useSearchParams } from "react-router-dom";
import PageHeader, { SectionTitle } from "../ui/PageHeader";
import Avatar from "../ui/Avatar";
import Loading, { LoadError } from "../ui/Loading";
import TasteChips, { TasteMatch } from "../ui/TasteChips";
import EditMember from "../components/EditMember";
import ProfileLists from "../components/ProfileLists";
import StarGaps from "../components/StarGaps";
import StatStubs from "../components/StatStubs";
import useShowtimeSheet from "../shell/useShowtimeSheet";
import { accountLabel } from "../accountLabel";
import { useJson } from "../api";
import { kernelParts } from "../kernels";
import { useShell } from "../shell/AppShell";
import Icon from "../ui/Icon";
import { MemberGames } from "../components/GameRecords";

const BACK = { to: "/club?tab=members", label: "Members" };

// A member's page (R15 — it was a drawer): who they are, their kernels and
// taste (if they show it), and their lists — Compare first, to plan
// something together. Every member's picture and name leads here; your own
// is the Me page. Only people who share a club with you. An admin of the club
// you're looking from has Edit on it, the same as on Members (?edit=1 opens it:
// the bot's Edit member links there).
export default function PersonPage({ user, apiBase, groupId }) {
  const shell = useShell() || {};
  const id = Number(useParams().id);
  const own = user && id === user.id;
  const { data: person, error, reload } = useJson(own || !id ? null : `${apiBase}/api/users/${id}/profile`);
  const { data: kernels, reload: reloadKernels } = useJson(own || !id ? null : `${apiBase}/api/users/${id}/kernels`);
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const [editing, setEditing] = useState(params.has("edit"));
  const { openShowtime, sheet } = useShowtimeSheet({ user, apiBase, groupId });

  if (own) return <Navigate to="/me" replace />;
  if (error && !person && ![403, 404].includes(error.status)) {
    return <div className="page"><PageHeader title="Member" back={BACK} /><LoadError what="this member" onRetry={reload} /></div>;
  }
  if ((error && !person) || !id) {
    const hidden = error?.status === 403;
    return (
      <div className="page">
        <PageHeader title={hidden ? "Not in your clubs" : "Member not found"} back={BACK} />
        <p className="pv-empty">
          {hidden ? "You can see the members of clubs you're in." : "There's no one here. They may have left."}{" "}
          <Link to="/club?tab=members">See your club's members →</Link>
        </p>
      </div>
    );
  }
  if (!person) return <div className="page"><Loading /></div>;

  const parts = kernels?.breakdown;
  const canEdit = !!shell.group && !!person.can_edit?.includes(shell.group.id);
  function close() {
    setEditing(false);
    if (params.has("edit")) setParams(was => { const next = new URLSearchParams(was); next.delete("edit"); return next; }, { replace: true });
  }
  return (
    <div className="page person-page">
      <PageHeader title={person.name} back={BACK}
                  actions={canEdit && <button type="button" className="btn btn-sm" onClick={() => setEditing(true)}><Icon name="edit" size={16} /> Edit</button>}
                  meta={[kernels && { label: `${kernels.kernels} kernel${kernels.kernels === 1 ? "" : "s"}`, gold: true }]} />

      <div className="ui-split" style={{ "--split-side": "400px" }}>
      <div className="person-main">
      <section className="me-card">
        <Avatar user={person} size={64} />
        <div className="me-card-text">
          <div className="me-sub">{accountLabel(person)}</div>
          {parts && <small className="profile-kernels-parts">{kernelParts(parts)}</small>}
        </div>
        {person.letterboxd_username && (
          <div className="me-card-actions">
            <a className="btn" href={`https://letterboxd.com/${person.letterboxd_username}`} target="_blank" rel="noreferrer">
              @{person.letterboxd_username} on Letterboxd
            </a>
          </div>
        )}
      </section>

      <p className="person-bio">{person.bio || <span className="ui-hint">No bio yet.</span>}</p>

      {person.taste && (
        <>
          <SectionTitle>Taste</SectionTitle>
          <TasteMatch match={person.taste_match} />
          <TasteChips taste={person.taste} empty={<p className="ui-hint">Nothing picked yet.</p>} />
        </>
      )}

      {/* 7g: their bingo and game records, in the club you're looking from. */}
      <MemberGames apiBase={apiBase} group={shell.group} userId={person.id} name={person.name} />

      </div>
      {/* Wide screens (7f): their lists beside who they are. */}
      <aside className="ui-split-side person-side" aria-label="Their lists">
        <StatStubs userId={id} me={user?.id} apiBase={apiBase} groupId={groupId} title="At the movies" name={person.name} month={person.recaps_in?.includes(groupId) ? "Their month" : null} />
        <StarGaps userId={id} me={user?.id} apiBase={apiBase} groupId={groupId} name={person.name} />
        <SectionTitle>Lists</SectionTitle>
        <ProfileLists userId={id} apiBase={apiBase} own={false} onOpen={openShowtime} />
      </aside>
      </div>
      {canEdit && editing && (
        <EditMember base={`${apiBase}/api/groups/${shell.group.slug}`} member={person} viewerId={user?.id} onClose={close}
                    onChanged={() => { reload(); reloadKernels(); }} onRemoved={() => navigate(BACK.to, { replace: true })} />
      )}
      {sheet}
    </div>
  );
}
