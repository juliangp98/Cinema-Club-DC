import { useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { send, useEditable, useJson } from "../api";
import { monthDay } from "../dates";
import { count } from "../names";
import { ROLES, runsClub } from "../roles";
import ActionError, { useAction } from "../ui/ActionError";
import Avatar from "../ui/Avatar";
import Icon from "../ui/Icon";
import { CardState } from "../ui/Loading";
import { personPath } from "../ui/PersonLink";
import ToggleChip from "../ui/ToggleChip";
import EditMember from "./EditMember";
import AskingToJoin, { Requests } from "./JoinRequests";
import NoLetterboxd from "./NoLetterboxd";

// The club's members, one list for everybody: who's in, their month, and a tap to their page. Whoever runs the
// club has who's asking to join on top, and the ones that were ignored; an admin has Edit on each row, and who has
// no Letterboxd yet, who's invited and who's left (?show=). The server decides who may see and do each of those.

const BADGES = { admin: "gold", organizer: "go", viewer: "" };                      // (a plain member needs no badge)
const ORDER = { admin: 0, organizer: 1, member: 2, viewer: 3 };
const byRole = (a, b) => (ORDER[a.role] ?? 2) - (ORDER[b.role] ?? 2) || a.user.name.localeCompare(b.user.name);

function month(s) {
  if (!s) return null;
  if (s.screenings) return `${count(s.screenings, "screening")} this month`;
  return s.last_out ? `Last out ${monthDay(s.last_out)}` : "No screenings yet";
}

// `children`: what comes under the list of who's in (Leave this club).
export default function Members({ group, apiBase, viewerId, role, requests, onChanged, children }) {
  const base = `${apiBase}/api/groups/${group.slug}`;
  const isAdmin = role === "admin";
  const [params, setParams] = useSearchParams();
  const { hash } = useLocation();
  const { data, error, reload } = useJson(`${base}/members`, { refreshOn: "members" });
  const { data: stats } = useJson(`${apiBase}/api/groups/${group.id}/stats`);
  const [names, , , reloadNames] = useEditable(isAdmin ? `${base}/letterboxd-names` : null);
  const [editing, setEditing] = useState(null);
  const [byMe, setByMe] = useState(false);               // answered here, just now: that says how it went
  if (!data) return <CardState what="the members" error={error} onRetry={reload} />;

  const has = status => data.filter(m => m.status === status && m.user);
  const active = has("active").sort(byRole), missing = active.filter(m => !m.user.letterboxd_connected && m.user.id !== viewerId);
  const waiting = requests?.waiting || [], ignored = requests?.ignored || [];
  const filters = [["in", "In the club", active.length, true],
                   ["letterboxd", "No Letterboxd yet", missing.length, isAdmin && (missing.length > 0 || names?.length > 0)],
                   ["invited", "Invited", has("invited").length, isAdmin && has("invited").length > 0],
                   ["left", "Left", has("removed").length, isAdmin && has("removed").length > 0],
                   ["ignored", "Ignored", ignored.length, runsClub(role) && ignored.length > 0]].filter(f => f[3]);
  const show = filters.find(([key]) => key === params.get("show"))?.[0] || "in";
  const pick = key => setParams(was => { const next = new URLSearchParams(was); if (key === "in") next.delete("show"); else next.set("show", key); return next; }, { replace: true });
  const refresh = () => { reload(); reloadNames(); onChanged?.(); };
  const answered = !byMe && /^#ask-\d+$/.test(hash) && requests && ![...waiting, ...ignored].some(r => hash === `#ask-${r.id}`);

  return (
    <>
      {answered && <p className="ui-hint asking-gone">That request has been answered already.</p>}
      {show === "in" && <AskingToJoin rows={waiting} apiBase={apiBase} slug={group.slug} onAnswered={() => { setByMe(true); refresh(); }} />}
      {filters.length > 1 && (
        <div className="filter-chips members-filter" role="group" aria-label="Which members">
          {filters.map(([key, label, n]) => <ToggleChip key={key} on={show === key} count={n} onClick={() => pick(key)}>{label}</ToggleChip>)}
        </div>
      )}
      {show === "in" && (
        <ul className="club-rows members">
          {active.map(m => {
            const mine = m.user.id === viewerId;
            const about = [month(stats?.members?.[m.user.id]), isAdmin && m.user.letterboxd_connected && m.user.letterboxd_username && `@${m.user.letterboxd_username}`].filter(Boolean);
            return (
              <li key={m.id} className={`club-row${mine ? " me" : ""}`}>
                <Link className="member-link" to={personPath(m.user.id)}>
                  <span aria-hidden="true"><Avatar user={m.user} size={38} /></span>
                  <span className="member-who">
                    <span className="member-name">{m.user.name}{mine && <span className="club-you"> (you)</span>}
                      {m.role in BADGES && <span className={`ui-badge ${BADGES[m.role]}`}>{ROLES.find(r => r.value === m.role).label}</span>}</span>
                    {about.length > 0 && <small className="club-row-sub">{about.join(" · ")}</small>}
                  </span>
                  {!isAdmin && <Icon name="chevron" size={16} className="member-go" />}
                </Link>
                {isAdmin && <button type="button" className="btn btn-sm" aria-label={`Edit ${m.user.name}`} onClick={() => setEditing(m.user)}>Edit</button>}
              </li>
            );
          })}
        </ul>
      )}
      {show === "in" && children}
      {show === "letterboxd" && <NoLetterboxd base={base} members={missing} names={names || []} everyone={active.filter(m => !m.user.letterboxd_connected)} onConnected={refresh} />}
      {show === "invited" && (
        <Rows intro="Invited by email. They're in once they say yes." rows={has("invited")} label="Withdraw" onPress={m => send(`${base}/invites/${m.id}`, "DELETE")} onDone={refresh} />
      )}
      {show === "left" && (
        <Rows intro="They can't see the club's pages, and using the bot doesn't add them again." rows={has("removed")} faces label="Let back in"
              about={m => (m.left_before ? "Left" : "Removed by an admin")} onPress={m => send(`${base}/members/${m.user.id}/approve`)} onDone={refresh} />
      )}
      {show === "ignored" && (
        <>
          <p className="ui-hint members-intro">They think they're still waiting. You can answer whenever you like.</p>
          <div className="ignored"><Requests rows={ignored} apiBase={apiBase} slug={group.slug} answers={["in", "no"]} onAnswered={refresh} /></div>
        </>
      )}
      {editing && <EditMember base={base} member={editing} viewerId={viewerId} onClose={() => setEditing(null)} onChanged={refresh} onRemoved={() => { setEditing(null); refresh(); }} />}
    </>
  );
}

// People with one thing to do about each: the invited, and those who've left.
function Rows({ intro, rows, faces, about, label, onPress, onDone }) {
  const [busy, setBusy] = useState(null);
  const [error, run] = useAction();
  async function press(m) {
    setBusy(m.id);
    const ok = await run(() => onPress(m), "Couldn't save that. Try again.");
    setBusy(null);
    if (ok) onDone();
  }
  return (
    <>
      <p className="ui-hint members-intro">{intro}</p>
      <ul className="club-rows">
        {rows.map(m => (
          <li key={m.id} className="club-row">
            {faces && <Avatar user={m.user} size={34} />}
            <span className="club-row-name">{m.user.name}{about && <small className="club-row-sub">{about(m)}</small>}</span>
            <button type="button" className="btn btn-sm" disabled={busy === m.id} aria-label={`${label}: ${m.user.name}`} onClick={() => press(m)}>{label}</button>
          </li>
        ))}
      </ul>
      <ActionError>{error}</ActionError>
    </>
  );
}
