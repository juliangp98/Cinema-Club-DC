import { useState } from "react";
import { send, useEditable } from "../api";
import { ago } from "../dates";
import ActionError, { useAction } from "../ui/ActionError";
import Select from "../ui/Select";
import { SettingsGroup, SettingRow } from "../ui/Settings";

const FIRST = 5;                                                       // people listed before "Show the other…"

// The club's Letterboxds, for its admins: who hasn't got one connected, with a box for each, and the ones
// Filmlinkd posts about in the club's channel that are nobody's yet (one with exactly one member's name
// connects by itself). Discord's menu has the same (Club settings → Everyone's Letterboxd), and lists
// people in the server who have never used the bot too.
export default function LetterboxdNames({ base, members, viewerId, onConnected }) {
  const [names, , , reload] = useEditable(`${base}/letterboxd-names`);
  const [busy, setBusy] = useState(null);
  const [all, setAll] = useState(false);
  const [error, run] = useAction();
  const free = members.filter(m => !m.user.letterboxd_connected).sort((a, b) => a.user.name.localeCompare(b.user.name));
  const others = free.filter(m => m.user.id !== viewerId);              // yours is in your own settings
  if (!names?.length && !others.length) return null;

  async function connect(username, userId) {
    if (!userId || !username.trim()) return;
    setBusy(username);
    const ok = await run(() => send(`${base}/members/${userId}/edit`, "POST", { do: "letterboxd", username }), "Couldn't connect that one. Try again.");
    setBusy(null);
    if (ok) { reload(); onConnected?.(); }
  }

  return (
    <SettingsGroup title={`Letterboxd (${members.length - free.length} of ${members.length} connected)`}>
      {others.length > 0 && (
        <>
          <p className="ui-hint">What somebody logs on Letterboxd counts here by itself once it's connected: stubs, kernels, stats. Fill in the
            usernames you know: they're told, and can say it isn't theirs. For people who only use Discord, and a button they can press
            themselves, open <code>/club</code> there: Club settings, Everyone's Letterboxd.</p>
          {(all ? others : others.slice(0, FIRST)).map(m => <Missing key={m.user.id} user={m.user} disabled={!!busy} onConnect={name => connect(name, m.user.id)} />)}
          {!all && others.length > FIRST && <button type="button" className="btn btn-sm" onClick={() => setAll(true)}>{others.length - FIRST === 1 ? "Show one more" : `Show the other ${others.length - FIRST}`}</button>}
        </>
      )}
      {names?.length > 0 && (
        <>
          <p className="ui-hint">Filmlinkd posts about these in your channel, but no member has them connected, so their films don't count yet. Pick
            whose each one is. Leave anyone who isn't in the club.</p>
          <ul className="club-rows">
            {names.map(n => (
              <li key={n.username} className="club-row">
                <span className="club-row-name"><a href={`https://letterboxd.com/${n.username}/`} target="_blank" rel="noreferrer">@{n.username}</a>
                  <small className="club-row-sub">{n.posts} film{n.posts === 1 ? "" : "s"} posted, the last {ago(n.last)}</small></span>
                <span className="club-row-actions">
                  <Select size="sm" label={`Whose Letterboxd is ${n.username}?`} value="" disabled={!!busy} onChange={id => connect(n.username, id)}
                          options={[{ value: "", label: busy === n.username ? "Connecting…" : "Pick a member" }, ...free.map(m => ({ value: String(m.user.id), label: m.user.name }))]} />
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
      <ActionError>{error}</ActionError>
    </SettingsGroup>
  );
}

function Missing({ user, disabled, onConnect }) {
  const [name, setName] = useState("");
  return (
    <SettingRow label={user.name}>
      <form className="settings-inline" onSubmit={e => { e.preventDefault(); onConnect(name); }}>
        <input className="share-input" value={name} onChange={e => setName(e.target.value)} maxLength={200} placeholder="Letterboxd username" aria-label={`${user.name}'s Letterboxd`} />
        <button className="btn btn-sm" disabled={disabled || !name.trim()}>Connect</button>
      </form>
    </SettingRow>
  );
}
