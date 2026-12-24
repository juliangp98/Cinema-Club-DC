import { useState } from "react";
import { Link } from "react-router-dom";
import { getJson, send, useEditable } from "../api";
import { ROLES } from "../roles";
import ActionError, { useAction } from "../ui/ActionError";
import ChangeList from "../ui/ChangeList";
import { CardState } from "../ui/Loading";
import NumberInput from "../ui/NumberInput";
import PaperTicket, { filmTicket } from "../ui/PaperTicket";
import SearchField from "../ui/SearchField";
import Select from "../ui/Select";
import { SaveStatus, SettingRow, SettingsGroup, useSaveStatus } from "../ui/Settings";
import Sheet, { SheetTitle } from "../ui/Sheet";
import { askFirst } from "../ui/ask";

// What a club's admin can change for a member, from Members and from their own page
// (the same things as Edit member in Discord; the server decides, member_edits.py).
// Their stubs first: it's what an admin comes for most. Each change saves at once, is
// listed at the bottom with Undo, and the member is told. Everything else of
// theirs — email, sign-in, notifications, privacy, ratings — stays their own.

const FEW = 2;                                            // of their stubs, until you ask for the rest: the role is under them
const ticketOf = s => ({ title: s.title, poster: s.poster_url, at: s.start_time, format: s.format_label,
                         theatre: { name: s.theatre, slug: s.theatre_slug, color: s.theatre_color } });
// Their screenings and the films they watched anywhere else, newest first.
const everything = d => [...d.watches.map(w => ({ ...w, key: `s${w.showtime_id}`, which: { showtime_id: w.showtime_id }, day: w.start_time, ticket: ticketOf(w) })),
                         ...(d.films || []).map(f => ({ ...f, key: `f${f.stub_id}`, which: { stub_id: f.stub_id }, day: `${f.seen_on}T12`, ticket: filmTicket(f) }))]
  .sort((a, b) => b.day.localeCompare(a.day));

function LetterboxdRow({ lb, canConnect, isMe, change, busy }) {
  const [name, setName] = useState(lb?.username || "");
  if (lb?.connected) {
    return (
      <SettingRow label="Diary" hint={<>Connected to <a href={`https://letterboxd.com/${lb.username}/`} target="_blank" rel="noreferrer">@{lb.username}</a>
        {lb.by_admin ? ", set by an admin. It counts in this club until they say it's theirs." : ", by them."}</>}>
        <button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={async () => {
          if (lb.by_admin || await askFirst(`Disconnect @${lb.username}?`, { yes: "Disconnect", danger: true,
            detail: "They connected it themselves, so this is for a diary that isn't theirs. After this, only they can connect one." }))
            change({ do: "letterboxd_off" }, "Disconnected");
        }}>Disconnect</button>
      </SettingRow>
    );
  }
  if (isMe) return <SettingRow label="Diary" hint="Yours is in your own settings."><Link className="btn btn-sm" to="/me?tab=settings#profile-letterboxd">Open Settings</Link></SettingRow>;
  if (!canConnect) return <SettingRow label="Diary" hint="Not connected here. Only they can connect one now, in their settings or with /profile in Discord." />;
  return (
    <SettingRow stack label="Diary" hint="It works straight away, for this club. They're told, and can say it isn't theirs.">
      <form className="settings-inline" onSubmit={e => { e.preventDefault(); change({ do: "letterboxd", username: name }, "Connected"); }}>
        <input className="share-input" value={name} onChange={e => setName(e.target.value)} maxLength={200}
               placeholder="Username or profile link" aria-label="Their Letterboxd username" />
        <button className="btn btn-sm" disabled={busy || !name.trim()}>{busy ? "Checking…" : "Connect"}</button>
      </form>
    </SettingRow>
  );
}

function NameRow({ d, change }) {
  const [name, setName] = useState(d.club_name || "");
  const save = () => name.trim() !== (d.club_name || "") && change({ do: "name", name: name.trim() });
  return (
    <SettingRow label="Name in this club" hint={`Empty: their own, ${d.own_name}. Saved when you leave the box.`}>
      <input className="share-input settings-name" value={name} maxLength={40} aria-label="Name in this club" placeholder={d.own_name}
             onChange={e => setName(e.target.value)} onBlur={save} onKeyDown={e => e.key === "Enter" && e.currentTarget.blur()} />
    </SettingRow>
  );
}

function KernelsRow({ d, change, busy }) {
  const [amount, setAmount] = useState(5);
  const [note, setNote] = useState("");
  const give = async sign => { if (await change({ do: "kernels", amount: sign * amount, note })) setNote(""); };
  if (!d.can_give) return <SettingRow label="Kernels" hint={`${d.kernels} 🍿 here. You can't give yourself kernels; another admin can.`} />;
  return (
    <SettingRow stack label="Kernels" hint={`${d.kernels} 🍿 here. Give some or take some back; they see how many and what for.`}>
      <div className="settings-inline edit-kernels">
        <NumberInput label="How many kernels" value={amount} min={1} max={d.kernels_max} onChange={setAmount} />
        <input className="share-input" value={note} maxLength={140} placeholder="What for?" aria-label="What for?"
               onChange={e => setNote(e.target.value)} />
        <button type="button" className="btn btn-sm" disabled={busy || !note.trim()} onClick={() => give(1)}>Give</button>
        <button type="button" className="btn btn-sm btn-ghost" disabled={busy || !note.trim()} onClick={() => give(-1)}>Take back</button>
      </div>
    </SettingRow>
  );
}

function Watches({ d, base, change, busy }) {
  const [q, setQ] = useState("");
  const [found, setFound] = useState(null);             // { q, rows }
  const [all, setAll] = useState(false);
  const [error, run] = useAction();
  async function look() {
    if (q.trim().length < 2) return;
    const rows = await run(() => getJson(`${base}/screenings?q=${encodeURIComponent(q.trim())}`, { cache: false }), "Couldn't look that up. Try again.");
    if (rows) setFound({ q: q.trim(), rows });
  }
  async function add(s) {
    if (await change({ do: "watch", showtime_id: s.showtime_id }, "Added")) { setFound(null); setQ(""); }
  }
  const on = new Set(d.watches.filter(w => !w.taken_off).map(w => w.showtime_id));
  const rows = found?.rows.filter(s => !on.has(s.showtime_id));
  const seen = everything(d);
  return (
    <SettingsGroup title="Stubs">
      <SearchField value={q} onChange={setQ} onSubmit={look} onClear={() => { setQ(""); setFound(null); }} label="Add a watch: which film?"
                   placeholder="Add a watch: which film?" />
      <ActionError>{error}</ActionError>
      {rows && !rows.length && <p className="ui-hint">No other past screening of “{found.q}” at the club's theatres in the last four months.</p>}
      {rows?.length > 0 && (
        <ul className="ticket-list" aria-label="Screenings to add">
          {rows.map(s => <PaperTicket as="li" key={s.showtime_id} {...ticketOf(s)}
                                      actions={<button type="button" className="btn btn-sm" disabled={busy} onClick={() => add(s)}>Add</button>} />)}
        </ul>
      )}
      {!rows?.length && (seen.length ? (
        <ul className="ticket-list" aria-label="Their stubs">
          {seen.slice(0, all ? undefined : FEW).map(w => (
            <PaperTicket as="li" key={w.key} {...w.ticket} missed={w.taken_off}
                         actions={<button type="button" className="btn btn-sm" disabled={busy}
                                          onClick={() => change({ do: w.taken_off ? "watch" : "watch_off", ...w.which },
                                                                w.taken_off ? "Put back" : "Taken off")}>
                           {w.taken_off ? "Put back" : "Take off"}</button>} />
          ))}
        </ul>
      ) : <p className="ui-hint">Nothing here yet.</p>)}
      {!rows?.length && !all && seen.length > FEW && (
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => setAll(true)}>Show {seen.length - FEW} more</button>
      )}
    </SettingsGroup>
  );
}

// `onRemoved`: they're out of the club.
export default function EditMember({ base, member, viewerId, onClose, onChanged, onRemoved }) {
  const url = `${base}/members/${member.id}/edit`;
  const [d, setD, lost, reload] = useEditable(url);
  const [status, save] = useSaveStatus();
  const [busy, setBusy] = useState(false);

  async function change(what, done) {
    setBusy(true);
    const now = await save(() => send(url, "POST", what), done);
    setBusy(false);
    if (now) { setD(now); onChanged?.(); }
    return !!now;
  }
  async function remove() {
    if (!(await askFirst(`Remove ${d.name} from the club?`, { yes: "Remove", danger: true,
      detail: "They're out until an admin lets them back in, from Members or with an invite." }))) return;
    setBusy(true);
    const gone = await save(() => send(`${base}/members/${member.id}`, "DELETE"), "Removed");
    setBusy(false);
    if (gone) onRemoved?.();
  }

  return (
    <Sheet label={`Edit ${member.name}`} onClose={onClose} className="share-sheet">
      <div className="share-sheet-body edit-member">
        <SheetTitle>Edit {d?.name || member.name}</SheetTitle>
        <p className="share-sheet-lead">They see every change you make here, and who made it.</p>
        <SaveStatus status={status} />
        {!d ? <CardState what="this member" error={lost} onRetry={reload} /> : (
          <>
            <Watches d={d} base={base} change={change} busy={busy} />
            <SettingsGroup title="In this club">
              <SettingRow label="Role" hint={ROLES.find(r => r.value === d.role)?.hint}>
                <Select size="sm" label="Role" value={d.role} options={ROLES} onChange={role => change({ do: "role", role })} />
              </SettingRow>
              <NameRow key={d.club_name || ""} d={d} change={change} />
              <KernelsRow d={d} change={change} busy={busy} />
            </SettingsGroup>
            <SettingsGroup title="Letterboxd">
              <LetterboxdRow key={d.letterboxd?.username || ""} lb={d.letterboxd} canConnect={d.can_connect} isMe={d.id === viewerId}
                             change={change} busy={busy} />
            </SettingsGroup>
            {d.log.length > 0 && (
              <SettingsGroup title="Changes">
                <ChangeList items={d.log} busy={busy} onUndo={e => change({ do: "undo", edit_id: e.id }, "Undone")} />
              </SettingsGroup>
            )}
            {onRemoved && d.role !== "admin" && (
              <div className="share-sheet-foot">
                <button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={remove}>Remove from the club</button>
              </div>
            )}
          </>
        )}
      </div>
    </Sheet>
  );
}
