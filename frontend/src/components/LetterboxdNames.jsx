import { useState } from "react";
import { send, useEditable } from "../api";
import { ago } from "../dates";
import ActionError, { useAction } from "../ui/ActionError";
import Select from "../ui/Select";
import { SettingsGroup } from "../ui/Settings";

// Letterboxds that Filmlinkd posts about in the club's channel and no member has
// connected (one with exactly one member's name connects by itself): an admin
// says whose each one is, once. Nothing when there are none.
export default function LetterboxdNames({ base, members, onConnected }) {
  const [names, , , reload] = useEditable(`${base}/letterboxd-names`);
  const [busy, setBusy] = useState(null);
  const [error, run] = useAction();
  const free = members.filter(m => !m.user.letterboxd_connected).map(m => ({ value: String(m.user.id), label: m.user.name }));
  if (!names?.length) return null;

  async function connect(name, userId) {
    if (!userId) return;
    setBusy(name);
    const ok = await run(() => send(`${base}/members/${userId}/edit`, "POST", { do: "letterboxd", username: name }), "Couldn't connect that one. Try again.");
    setBusy(null);
    if (ok) { reload(); onConnected?.(); }
  }

  return (
    <SettingsGroup title={`Whose Letterboxd is this? (${names.length})`}>
      <p className="ui-hint">Filmlinkd posts about these in your channel, but no member has them connected, so their films don't count yet. Pick
        whose each one is: they're told, and can say it isn't theirs. Leave anyone who isn't in the club.</p>
      <ul className="club-rows">
        {names.map(n => (
          <li key={n.username} className="club-row">
            <span className="club-row-name"><a href={`https://letterboxd.com/${n.username}/`} target="_blank" rel="noreferrer">@{n.username}</a>
              <small className="club-row-sub">{n.posts} film{n.posts === 1 ? "" : "s"} posted, the last {ago(n.last)}</small></span>
            <span className="club-row-actions">
              <Select size="sm" label={`Whose Letterboxd is ${n.username}?`} value="" disabled={!!busy} onChange={id => connect(n.username, id)}
                      options={[{ value: "", label: busy === n.username ? "Connecting…" : "Pick a member" }, ...free]} />
            </span>
          </li>
        ))}
      </ul>
      <ActionError>{error}</ActionError>
    </SettingsGroup>
  );
}
