import { useState } from "react";
import { send, useEditable } from "../api";
import ActionError, { useAction } from "../ui/ActionError";
import Avatar from "../ui/Avatar";
import Icon from "../ui/Icon";
import { CardState } from "../ui/Loading";
import PersonLink from "../ui/PersonLink";
import { SettingsGroup } from "../ui/Settings";
import Sheet, { SheetTitle } from "../ui/Sheet";

// Invite someone: your own link, to copy or send with the phone's share sheet, and how it went with the
// people who used it. Whoever opens it asks to join, and an organizer or admin says yes (joining.py). An
// admin can also email an invite, which is the yes already (invites.py). Discord has the link too.
export default function InviteSheet({ group, apiBase, isAdmin, onClose, onChanged }) {
  const url = `${apiBase}/api/groups/${group.slug}/link`;
  const [d, setD, lost, reload] = useEditable(url);
  const [copied, setCopied] = useState(false);
  const [error, run] = useAction();
  const canShare = typeof navigator !== "undefined" && !!navigator.share;

  async function copy() {
    try { await navigator.clipboard.writeText(d.url); setCopied(true); setTimeout(() => setCopied(false), 2000); }
    catch { window.prompt("Copy this link:", d.url); }
  }
  const share = () => navigator.share({ title: `Join ${group.name}`, url: d.url }).catch(() => { /* they changed their mind */ });
  async function another() {
    const now = await run(() => send(url), "Couldn't make a new link. Try again.");
    if (now) setD(now);
  }

  return (
    <Sheet label="Invite someone" onClose={onClose} className="share-sheet">
      <div className="share-sheet-body">
        <SheetTitle>Invite someone</SheetTitle>
        {!d ? <CardState what="your link" error={lost} onRetry={reload} /> : (
          <>
            {d.on ? (
              <>
                <p className="share-sheet-lead">Send them your link. They can ask to join with it, and {isAdmin ? "you or another organizer says" : "an organizer says"} yes
                  before they're in.</p>
                <input className="share-input invite-link" readOnly value={d.url.replace(/^https?:\/\//, "")} aria-label="Your link" onFocus={e => e.target.select()} />
                <div className="settings-inline">
                  {canShare && <button type="button" className="btn btn-primary" onClick={share}><Icon name="share" size={18} /> Share</button>}
                  <button type="button" className={`btn${canShare ? "" : " btn-primary"}`} onClick={copy}>{copied ? "Copied" : "Copy"}</button>
                </div>
                <p className="ui-hint">It's yours: they see that {d.name} asked them. <button type="button" className="linkish" onClick={another}>Get a new link</button> and
                  this one stops working.</p>
                <ActionError>{error}</ActionError>
              </>
            ) : <p className="share-sheet-lead">Members' links are switched off in Club settings, so nobody can ask with one.</p>}
            {isAdmin && <ByEmail group={group} apiBase={apiBase} onChanged={onChanged} />}
            {d.people.length > 0 && (
              <SettingsGroup title="People you've asked">
                <ul className="club-rows invite-people">
                  {d.people.map((p, i) => (
                    <li key={p.id || `w${i}`} className="club-row">
                      <Avatar user={p} size={30} />
                      <PersonLink user={p} className="club-row-name" />
                      <span className="ui-hint">{p.said}</span>
                    </li>
                  ))}
                </ul>
              </SettingsGroup>
            )}
          </>
        )}
      </div>
    </Sheet>
  );
}

function ByEmail({ group, apiBase, onChanged }) {
  const [email, setEmail] = useState("");
  const [said, setSaid] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, run] = useAction();
  async function invite(e) {
    e.preventDefault();
    if (!email.trim()) return;
    setBusy(true);
    setSaid("");
    const d = await run(() => send(`${apiBase}/api/admin/invite`, "POST", { email: email.trim(), group_id: group.id }), "Couldn't send that. Try again.");
    setBusy(false);
    if (!d) return;
    setSaid(d.message);
    setEmail("");
    onChanged?.();
  }
  return (
    <SettingsGroup title="Or by email">
      <p className="ui-hint invite-email-hint">You've said yes already, so they're in as soon as they do.</p>
      <form className="settings-inline invite-email" onSubmit={invite}>
        <input className="share-input" type="email" placeholder="friend@example.com" value={email} onChange={e => setEmail(e.target.value)} aria-label="Email to invite" />
        <button className="btn btn-sm" disabled={busy}>{busy ? "Sending…" : "Invite"}</button>
      </form>
      {said && <p className="ui-hint" role="status">{said}</p>}
      <ActionError>{error}</ActionError>
    </SettingsGroup>
  );
}
