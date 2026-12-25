import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getJson, send, useEditable } from "../api";
import { count } from "../names";
import { CardState } from "../ui/Loading";
import { SettingRow, SettingsGroup, SwitchRow } from "../ui/Settings";
import { Segmented } from "../ui/TicketRow";
import { RemovableChip } from "../ui/ToggleChip";

// Push on this device (R8d): needs the browser's permission and, on iPhone,
// the site added to the Home Screen.
const pushSupported = () => "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
// This device's subscription, or null (none, or it can't have one).
export const pushHere = async () => (pushSupported() ? (await navigator.serviceWorker.getRegistration().catch(() => null))?.pushManager?.getSubscription().catch(() => null) : null);
const isIos = () => /iPhone|iPad|iPod/.test(navigator.userAgent);
const thisDevice = () => (/iPhone|iPod|Android.*Mobile/.test(navigator.userAgent) ? "this phone" : /iPad|Android/.test(navigator.userAgent) ? "this tablet" : "this computer");
const standalone = () => window.matchMedia?.("(display-mode: standalone)").matches || navigator.standalone;
const keyBytes = b64 => Uint8Array.from(atob((b64 + "=".repeat((4 - (b64.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/")), c => c.charCodeAt(0));

export function PushDevice({ apiBase, onSettings, more }) {
  const [key, setKey] = useState(null);
  const [sub, setSub] = useState(undefined);       // this device's subscription (null: none)
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  useEffect(() => {
    getJson(`${apiBase}/api/push/key`).then(d => setKey(d?.key || "")).catch(() => setKey(""));
    if (pushSupported()) navigator.serviceWorker.ready.then(reg => reg.pushManager.getSubscription()).then(setSub).catch(() => setSub(null));
  }, [apiBase]);
  if (!key) return null;                             // push isn't set up on the server
  const post = (path, body) => send(`${apiBase}/api/push/${path}`, "POST", body);

  async function turnOn() {
    setBusy(true); setMsg("");
    try {
      if (await Notification.requestPermission() !== "granted") {
        setMsg("Notifications are blocked for this site. Allow them in your browser's site settings, then try again.");
        return;
      }
      const reg = await navigator.serviceWorker.ready;
      const s = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(key) });
      const d = await post("subscribe", s.toJSON());
      setSub(s);
      onSettings(d);
    } catch {
      setMsg("Couldn't turn on push here. Try again in a bit.");
    } finally { setBusy(false); }
  }
  async function turnOff() {
    setBusy(true);
    try {
      const d = await post("unsubscribe", { endpoint: sub.endpoint }).catch(() => null);
      await sub.unsubscribe().catch(() => {});
      setSub(null);
      if (d) onSettings(d);
    } finally { setBusy(false); }
  }
  async function test() {
    const ok = await post("test", {}).then(() => true, () => false);
    setMsg(ok ? "Sent. It should pop up in a moment." : "Couldn't send a test just now.");
  }

  let body;
  if (!pushSupported()) {
    body = isIos() && !standalone()
      ? "On iPhone: tap Share → Add to Home Screen, open Cinema Club from there, and turn it on here."
      : "This browser can't get them.";
  } else if (sub === undefined) {
    body = null;
  } else if (sub) {
    body = <>On for {thisDevice()}. <button type="button" className="linkish" disabled={busy} onClick={test}>Send a test</button> ·{" "}
      <button type="button" className="linkish" disabled={busy} onClick={turnOff}>Turn off here</button></>;
  } else {
    body = more ? <button type="button" className="linkish" disabled={busy} onClick={turnOn}>Turn on for {thisDevice()} too</button>
      : <button type="button" className="btn btn-sm" disabled={busy} onClick={turnOn}>Turn on</button>;
  }
  return (
    <div className="notify-push">
      {body && <div className="ui-hint">{body}</div>}
      {msg && <div className="ui-hint" role="status">{msg}</div>}
    </div>
  );
}

// Your one notification setting (R8), Settings → Alerts: where they're sent
// (the bell always has them), and which you get, in the groups and words of
// the backend's notify.py. Alerts in /profile in Discord is the same setting.
// Saved as you change it (`save`: the page's useSaveStatus, so it's said
// beside the row). Email is only there for an account that has an address:
// there's no way to add one.
const DIGEST = [{ status: "off", label: "Off" }, { status: "bell", label: "Bell" }, { status: "all", label: "Everywhere" }];
const capital = text => text[0].toUpperCase() + text.slice(1);

export default function NotifySettings({ apiBase, email, save = fn => fn() }) {
  const [s, setS, lost, reload] = useEditable(`${apiBase}/api/me/notifications`);
  const put = change => save(async () => setS(await send(`${apiBase}/api/me/notifications`, "PUT", change)));
  const removeSearch = id => save(async () => {
    await send(`${apiBase}/api/searches/${id}`, "DELETE");
    setS(cur => ({ ...cur, searches: cur.searches.filter(x => x.id !== id) }));
  }, "Removed");
  const letterboxd = alerts => save(async () => {
    await send(`${apiBase}/api/me/letterboxd`, "PUT", { watch_alerts: alerts });
    setS(cur => ({ ...cur, letterboxd_watchlist: { ...cur.letterboxd_watchlist, alerts } }));
  });

  if (!s) return <CardState what="your alerts" error={lost} onRetry={reload} />;
  const groups = [];
  for (const t of s.types_info) {
    if (!groups.length || groups.at(-1).key !== t.group) groups.push({ key: t.group, label: t.group_label, types: [] });
    groups.at(-1).types.push(t);
  }
  const channel = key => ({ checked: s.channels[key], disabled: !s.available[key], onChange: v => put({ channels: { [key]: v } }) });
  const row = t => {
    if (t.key === "digest") {
      return (
        <SettingRow key={t.key} stack id="alert-digest" label={t.label} hint={t.hint}>
          <Segmented label={t.label} options={DIGEST} value={s.digest} onChange={v => v && put({ digest: v })} />
        </SettingRow>
      );
    }
    const more = t.key !== "searches" ? null : (
      <span id="notify-searches" className="filter-chips">
        {s.searches.map(x => <RemovableChip key={x.id} label={x.label} onRemove={() => removeSearch(x.id)}><Link to={x.path}>{x.label}</Link></RemovableChip>)}
        {!s.searches.length && <span className="ui-hint">None saved yet.</span>}
      </span>
    );
    return <SwitchRow key={t.key} id={`alert-${t.key}`} label={t.label} hint={t.hint} checked={s.types[t.key]} onChange={v => put({ types: { [t.key]: v } })} links={more} />;
  };
  const w = s.letterboxd_watchlist;
  return (
    <div className="notify-settings">
      <SettingsGroup title="Send them to">
        <SwitchRow label="Discord DMs" {...channel("discord")} links={s.stopped?.length > 0 && (
          <span id="notify-stopped" className="filter-chips">
            <span className="ui-hint">Not about these, since you stopped them. × sends them again.</span>
            {s.stopped.map(x => <RemovableChip key={x.key} label={x.label} onRemove={() => put({ dms: { [x.key]: true } })}>{x.label}</RemovableChip>)}
          </span>
        )} hint={s.available.discord ? "CinemaBot messages you between 8 AM and 11 PM."
          : <>Connect Discord first, under <Link to="/me?tab=settings&page=account#profile-discord">Account</Link>.</>} />
        {s.available.email && <SwitchRow label="Email" {...channel("email")} hint={`${email ? `To ${email}, one` : "One"} for each batch of news.`} />}
        {s.push_ready && (s.available.push ? (
          <SwitchRow label="Push" {...channel("push")} hint="A pop-up on each device you've turned it on for, even with the site closed."
                     links={<PushDevice apiBase={apiBase} onSettings={setS} more />} />
        ) : (
          <SettingRow label={capital(thisDevice())} hint="A pop-up, even with the site closed."><PushDevice apiBase={apiBase} onSettings={setS} /></SettingRow>
        ))}
      </SettingsGroup>
      {groups.map(g => (
        <div key={g.key} id={`alerts-${g.key}`}>
          <SettingsGroup title={g.label}>
            {g.types.flatMap(t => [row(t), t.key === "showings" && w && (
              <SwitchRow key="letterboxd" id="alert-letterboxd" label="Your Letterboxd watchlist too" checked={w.alerts === true} onChange={letterboxd}
                         hint={w.alerts ? `The ${count(w.films, "film")} you brought in count the same.` : `The ${count(w.films, "film")} you brought in would count the same. Now they only shape For you.`} />
            )])}
          </SettingsGroup>
        </div>
      ))}
      {s.zips_quiet != null && (
        <SettingsGroup title="If it goes wrong">
          <SwitchRow id="alert-zip" label="Your Letterboxd file in a channel" checked={!s.zips_quiet} onChange={v => put({ zips_quiet: !v })}
                     hint="If you put the zip in a channel by mistake, CinemaBot DMs you that everybody there can download it. Once a month at most." />
        </SettingsGroup>
      )}
    </div>
  );
}
