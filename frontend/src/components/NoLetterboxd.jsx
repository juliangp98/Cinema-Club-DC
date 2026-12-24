import { useState } from "react";
import { send } from "../api";
import { count } from "../names";
import ActionError, { useAction } from "../ui/ActionError";
import Avatar from "../ui/Avatar";
import Select from "../ui/Select";

// Members → No Letterboxd yet, for the club's admins: a box for each member who hasn't got one connected, and the
// Letterboxds Filmlinkd posts about in the club's channel that are nobody's yet (one with exactly one member's
// name connects by itself). Discord has the same (/club, Members), and lists people in the server who have never
// used the bot too. `everyone`: who one of those could be, the admin looking included.
export default function NoLetterboxd({ base, members, names, everyone, onConnected }) {
  const [busy, setBusy] = useState(null);
  const [error, run] = useAction();

  async function connect(username, userId) {
    if (!userId || !username.trim()) return;
    setBusy(username);
    const ok = await run(() => send(`${base}/members/${userId}/edit`, "POST", { do: "letterboxd", username }), "Couldn't connect that one. Try again.");
    setBusy(null);
    if (ok) onConnected?.();
  }

  return (
    <>
      {members.length > 0 && (
        <>
          <p className="ui-hint members-intro">Connect somebody's and the films they log count here by themselves. They're told, and can say it isn't theirs.</p>
          <ul className="club-rows no-letterboxd">
            {members.map(m => <Missing key={m.user.id} user={m.user} busy={busy} onConnect={name => connect(name, m.user.id)} />)}
          </ul>
        </>
      )}
      <ActionError>{error}</ActionError>
      {names.length > 0 && (
        <>
          <h3 className="ui-settings-group-title members-sub">Whose is this one?</h3>
          <ul className="club-rows">
            {names.map(n => (
              <li key={n.username} className="club-row whose">
                <span className="club-row-name"><a href={`https://letterboxd.com/${n.username}/`} target="_blank" rel="noreferrer">@{n.username}</a>
                  <small className="club-row-sub">{count(n.posts, "film")} posted, none counted yet</small></span>
                <Select size="sm" label={`Whose Letterboxd is ${n.username}?`} value="" disabled={!!busy} onChange={id => connect(n.username, id)}
                        options={[{ value: "", label: busy === n.username ? "Connecting…" : "Pick a member" }, ...everyone.map(m => ({ value: String(m.user.id), label: m.user.name }))]} />
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  );
}

function Missing({ user, busy, onConnect }) {
  const [name, setName] = useState("");
  return (
    <li className="club-row">
      <Avatar user={user} size={34} />
      <span className="club-row-name">{user.name}</span>
      <form className="settings-inline" onSubmit={e => { e.preventDefault(); onConnect(name); }}>
        <input className="share-input" value={name} onChange={e => setName(e.target.value)} maxLength={200} placeholder="Letterboxd username" aria-label={`${user.name}'s Letterboxd`} />
        <button className="btn btn-sm" disabled={!!busy || !name.trim()}>{busy && busy === name ? "Checking…" : "Connect"}</button>
      </form>
    </li>
  );
}
