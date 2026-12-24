import { useEffect, useState } from "react";
import Avatar from "../ui/Avatar";
import PersonLink from "../ui/PersonLink";
import { getJson, send } from "../api";
import { CardState } from "../ui/Loading";
import { SaveStatus, SettingRow, SettingsGroup, useSaveStatus } from "../ui/Settings";
import { askFirst } from "../ui/ask";
import { roleLabel } from "../roles";
import EditMember from "./EditMember";
import LetterboxdNames from "./LetterboxdNames";

// What was Club settings → Members, under the members on the Club page: invites, join requests, Edit on everyone,
// whose Letterboxd is whose, and letting people back in. Admins get all of it, organizers the join requests.
export default function MembersTools({ group, apiBase, viewerId, isAdmin, onChanged }) {
  const base = `${apiBase}/api/groups/${group.slug}`;
  const [members, setMembers] = useState([]);
  const [membersLost, setMembersLost] = useState(null);
  const [status, run] = useSaveStatus();
  const [inviteEmail, setInviteEmail] = useState("");
  const [invite, setInvite] = useState(null);
  const [editing, setEditing] = useState(null);          // the member whose Edit panel is open
  const loadMembers = () => {
    setMembersLost(null);
    return getJson(`${base}/members`, { cache: false }).then(setMembers).catch(setMembersLost);
  };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { loadMembers(); }, [base]);
  const memberAction = async (path, method = "POST", payload) => {
    await send(`${base}/members/${path}`, method, payload);
    loadMembers();
  };

  async function sendInvite(e) {
    e.preventDefault();
    if (!inviteEmail.trim()) return;
    await run(async () => {
      const d = await send(`${apiBase}/api/admin/invite`, "POST", { email: inviteEmail.trim(), group_id: group.id });
      setInvite(d);
      setInviteEmail("");
      loadMembers();
    });
  }

  const pending = members.filter(m => m.status === "pending");
  const active = members.filter(m => m.status === "active");
  const invited = members.filter(m => m.status === "invited");
  const out = members.filter(m => m.status === "removed");      // they left, or an admin took them out (admins only)

  return (
    <section className="members-tools" aria-label="Running the members">
      <SaveStatus status={status} />
      {isAdmin && (
        <SettingRow label="Invite by email" hint={invite?.message || "They get an email, and they're in once they say yes."}>
          <form className="settings-inline" onSubmit={sendInvite}>
            <input className="share-input" type="email" placeholder="friend@example.com" value={inviteEmail}
                   onChange={e => setInviteEmail(e.target.value)} aria-label="Email to invite" />
            <button className="btn btn-sm">Invite</button>
          </form>
        </SettingRow>
      )}
      {membersLost && <CardState what="the members" error={membersLost} onRetry={loadMembers} />}
      {invited.length > 0 && (
        <SettingsGroup title={`Invited (${invited.length})`}>
          <ul className="club-rows">
            {invited.map(m => (
              <li key={m.id} className="club-row">
                <span className="club-row-name">{m.user.name}</span>
                <span className="club-row-actions">
                  <button className="btn btn-sm btn-ghost" onClick={() => run(async () => { await send(`${base}/invites/${m.id}`, "DELETE"); loadMembers(); }, "Invite withdrawn")}>Withdraw</button>
                </span>
              </li>
            ))}
          </ul>
        </SettingsGroup>
      )}
      <SettingsGroup title={`Join requests (${pending.length})`}>
        {pending.length === 0 ? <p className="ui-hint">No one is waiting to join.</p> : (
          <ul className="club-rows">
            {pending.map(m => (
              <li key={m.id} className="club-row">
                <Avatar user={m.user} size={34} />{/* not a member yet: no page to open */}
                <span className="club-row-name">{m.user.name}
                  {m.was_removed && <small className="club-row-sub">Removed from the club before{isAdmin ? "" : ", so an admin answers this one"}</small>}
                  {m.left_before && <small className="club-row-sub">Left the club before</small>}</span>
                <span className="club-row-actions">
                  {(isAdmin || !m.was_removed) &&
                    <button className="btn btn-sm btn-primary" onClick={() => run(() => memberAction(`${m.user.id}/approve`), "Approved")}>Approve</button>}
                  <button className="btn btn-sm" onClick={() => run(() => memberAction(`${m.user.id}/deny`), "Denied")}>Deny</button>
                </span>
              </li>
            ))}
          </ul>
        )}
      </SettingsGroup>
      {isAdmin && (
        <SettingsGroup title={`In the club (${active.length})`}>
          <p className="ui-hint">Edit someone to set their role or the name they go by here, connect their Letterboxd, fix their
            stubs, or give and take back kernels.</p>
          <ul className="club-rows">
            {active.map(m => (
              <li key={m.id} className="club-row">
                <Avatar user={m.user} size={34} link />
                <span className="club-row-name"><PersonLink user={m.user} />{m.user.id === viewerId && <span className="club-you"> (you)</span>}
                  <small className="club-row-sub">{roleLabel(m.role)}{m.user.letterboxd_connected && m.user.letterboxd_username && ` · @${m.user.letterboxd_username} on Letterboxd`}</small>
                </span>
                <span className="club-row-actions">
                  <button type="button" className="btn btn-sm" aria-label={`Edit ${m.user.name}`} onClick={() => setEditing(m.user)}>Edit</button>
                </span>
              </li>
            ))}
          </ul>
        </SettingsGroup>
      )}
      {isAdmin && <LetterboxdNames base={base} members={active} viewerId={viewerId} onConnected={() => { loadMembers(); onChanged?.(); }} />}
      {editing && (
        <EditMember base={base} member={editing} viewerId={viewerId} onClose={() => setEditing(null)}
                    onChanged={() => { loadMembers(); onChanged?.(); }}
                    onRemove={async () => {
                      if (!(await askFirst(`Remove ${editing.name} from the club?`, { yes: "Remove", danger: true,
                        detail: "They're out until an admin lets them back in, here or with an invite." }))) return;
                      setEditing(null);
                      run(() => memberAction(`${editing.id}`, "DELETE"), "Removed");
                    }} />
      )}
      {out.length > 0 && (
        <SettingsGroup title={`Left or removed (${out.length})`}>
          <p className="ui-hint">They can't see the club's pages, and using the bot doesn't add them again.</p>
          <ul className="club-rows">
            {out.map(m => (
              <li key={m.id} className="club-row">
                <Avatar user={m.user} size={34} />
                <span className="club-row-name">{m.user.name}<small className="club-row-sub">{m.left_before ? "Left" : "Removed by an admin"}</small></span>
                <span className="club-row-actions">
                  <button className="btn btn-sm" onClick={() => run(() => memberAction(`${m.user.id}/approve`), "Back in the club")}>Let back in</button>
                </span>
              </li>
            ))}
          </ul>
        </SettingsGroup>
      )}
    </section>
  );
}
