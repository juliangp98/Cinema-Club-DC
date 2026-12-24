import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { accountLabel } from "../accountLabel";
import { getJson, send, useEditable, useJson } from "../api";
import { ago } from "../dates";
import { capitalize, count } from "../names";
import ActionError, { useAction } from "../ui/ActionError";
import { CardState } from "../ui/Loading";
import Avatar from "../ui/Avatar";
import ChangeList from "../ui/ChangeList";
import PicturePicker, { sendPicture } from "../ui/PicturePicker";
import Prompt from "../ui/Prompt";
import { SavedBeside, SavedHere, SettingRow, SettingsGroup, SwitchRow, useSaveStatus } from "../ui/Settings";
import SettingsPage, { SettingsFront } from "../ui/SettingsPages";
import { MY_SETTINGS, settingsPath } from "../settingsPages";
import { ASK_ALWAYS_NEVER, Segmented } from "../ui/TicketRow";
import { setSharePrefs } from "../ui/DiscordShare";
import { useShell } from "../shell/AppShell";
import CalendarLinks from "./CalendarLinks";
import LetterboxdOwner from "./LetterboxdOwner";
import NotifySettings from "./NotifySettings";
import TasteEditor from "./TasteEditor";
import { askFirst } from "../ui/ask";

// Your settings: Me → Settings, a front with a row for each page saying what it's set to now, and the pages (their names
// and addresses are in settingsPages.js). Built from the settings standard (ui/Settings). Everything saves as you
// change it (the name and bio when you leave the box), and says so beside it.
const AVATAR_COLORS = ["#e8a838", "#c45c3a", "#4a7c6f", "#7b5ea7", "#3a6bb5", "#b5503a"];

// Why sharing isn't on offer: only members who've linked Discord and are in
// the club's server ever appear there.
const UNAVAILABLE = {
  not_linked: "Link your Discord (under Account) to share to the club's server. Until then, nothing you do here appears there.",
  not_in_server: "Your Discord is linked, but you're not in the club's server, so nothing you do here appears there. Join it to share.",
};

function ProfileSection({ user, apiBase, onUpdate, save }) {
  const [name, setName] = useState(user.name || "");
  const [bio, setBio] = useState(user.bio || "");
  const color = user.avatar_color || AVATAR_COLORS[0];
  const putProfile = fields => save(async () => onUpdate((await send(`${apiBase}/api/auth/profile`, "PUT", fields)).user));
  const picture = body => save(async () => onUpdate((await send(`${apiBase}/api/me/picture`, "PUT", body)).user));
  return (
    <>
      <SettingRow stack label="Picture" hint={user.is_guest ? "Keep your profile (under Account) to upload a photo." : "A photo, an emoji, or your initials."}>
        <PicturePicker
          preview={<Avatar user={{ ...user, name }} size={56} />}
          canUpload={!user.is_guest}
          onUpload={file => save(async () => onUpdate((await sendPicture(`${apiBase}/api/me/picture`, file)).user))}
          onEmoji={emoji => picture({ kind: "emoji", emoji })}
          onClear={user.avatar_kind !== "initials" ? () => picture({ kind: "initials" }) : null}
          extra={user.discord_avatar_url && user.avatar_kind !== "discord" && (
            <button type="button" className="btn btn-sm" onClick={() => picture({ kind: "discord" })}>Use my Discord picture</button>
          )} />
      </SettingRow>
      <SettingRow label="Name" hint="Saved when you leave the box.">
        <input className="share-input settings-name" value={name} maxLength={100} aria-label="Name"
               onChange={e => setName(e.target.value)}
               onBlur={() => name.trim() && name.trim() !== user.name && putProfile({ name: name.trim() })}
               onKeyDown={e => e.key === "Enter" && e.currentTarget.blur()} />
      </SettingRow>
      {(user.avatar_kind || "initials") === "initials" && <SettingRow label="Initials color" hint="Behind your initials.">
        <div className="color-swatches" role="group" aria-label="Initials color">
          {AVATAR_COLORS.map(c => (
            <button key={c} type="button" className={`color-swatch${color === c ? " active" : ""}`} style={{ background: c }}
                    aria-label={`Color ${c}`} aria-pressed={color === c} onClick={() => putProfile({ avatar_color: c })} />
          ))}
        </div>
      </SettingRow>}
      <SettingRow stack label={<label htmlFor="settings-bio">Bio</label>} hint="On your page and your /profile in Discord. Saved when you leave the box.">
        <textarea id="settings-bio" className="profile-textarea" value={bio} maxLength={500} rows={3}
                  placeholder="Tell the club about yourself…" onChange={e => setBio(e.target.value)}
                  onBlur={() => bio !== (user.bio || "") && putProfile({ bio })} />
      </SettingRow>
    </>
  );
}

function DiscordRow({ user, apiBase }) {
  const [oauth, setOauth] = useState(false);
  const [code, setCode] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, run] = useAction();
  useEffect(() => {
    getJson(`${apiBase}/api/auth/providers`).then(d => setOauth(!!d?.discord)).catch(() => {});
  }, [apiBase]);
  async function linkCode() {
    setBusy(true);
    const d = await run(() => send(`${apiBase}/api/me/discord-link-code`), "Couldn't make a code. Try again.");
    if (d) setCode(d.code);
    setBusy(false);
  }
  return (
    <SettingRow label="Discord" id="profile-discord"
                hint={user.discord_linked ? `Linked${user.discord_username ? ` as @${user.discord_username}` : ""}. Your site and Discord activity are one.`
                  : code ? <>In Discord, open <code>/profile</code>, press Site account, then Enter a code: <code>{code}</code>. It runs out in 10 minutes.</>
                  : "Link it to RSVP, vote and get DMs in the club's server."}>
      {!user.discord_linked && !code && oauth && <a className="btn btn-sm" href={`${apiBase}/api/auth/discord/start?mode=connect`}>Connect Discord</a>}
      {!user.discord_linked && !code && (
        <button type="button" className={`btn btn-sm${oauth ? " btn-ghost" : ""}`} disabled={busy} onClick={linkCode}>{busy ? "…" : "Get a code"}</button>)}
      <ActionError>{error}</ActionError>
    </SettingRow>
  );
}

// Letterboxd: one row per thing connected. The diary (R10f):
// connect it by username (we check the diary exists); then what a diary entry
// for a screening you were going to does. (Showing your stars and lines from your
// reviews are under Privacy, and alerts for your watchlist there under Alerts.)
function DiaryRows({ lb, call, busy }) {
  const [name, setName] = useState(lb.username || "");
  if (!lb.connected) {
    return (
      <SettingRow label="Diary" id="profile-letterboxd"
                  hint="Connect your diary and the films you log there count here, at home or at a theatre, with your ratings and reviews on your stubs. We only read your public diary feed.">
        <form className="settings-inline" onSubmit={e => { e.preventDefault(); call("POST", { username: name }); }}>
          <input className="share-input" value={name} onChange={e => setName(e.target.value)} maxLength={60}
                 placeholder="Your Letterboxd username" aria-label="Letterboxd username" />
          <button className="btn btn-sm" disabled={busy || !name.trim()}>{busy ? "Checking…" : "Connect"}</button>
        </form>
      </SettingRow>
    );
  }
  if (lb.set_by) {
    return (
      <SettingRow label="Diary" id="profile-letterboxd"
                  hint={<>{lb.set_by.by} connected <a href={`https://letterboxd.com/${lb.username}/`} target="_blank" rel="noreferrer">@{lb.username}</a> for
                    you. It counts in {lb.set_by.club} only, until you say it's yours.</>}>
        <LetterboxdOwner busy={busy} onAnswer={mine => call("POST", { mine }, "/owner")} />
      </SettingRow>
    );
  }
  const read = lb.synced_at && new Date(lb.synced_at).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
  return (
    <>
      <SettingRow label="Diary" id="profile-letterboxd"
                  hint={<>Connected to <a href={`https://letterboxd.com/${lb.username}/`} target="_blank" rel="noreferrer">@{lb.username}</a>
                    {read && ` · read ${read}`}</>}>
        <button type="button" className="btn btn-sm" disabled={busy} onClick={() => call("POST", null, "/sync")}>Read it now</button>
        <button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={() => call("DELETE")}>Disconnect</button>
      </SettingRow>
      <SettingRow label="Check me in from my diary"
                  stack hint="For films you said you were going to. Ask me: “Did you make it?” says it's in your diary (one Filmlinkd posts in the club's channel counts straight away). Never: your diary isn't used for anything.">
        <Segmented label="Check me in from my diary" options={ASK_ALWAYS_NEVER} value={lb.checkin} onChange={v => v && call("PUT", { checkin: v })} />
      </SettingRow>
    </>
  );
}

// Letterboxd's export: one file with the whole diary, the ratings and likes,
// and the watchlist. Brought in again whenever you like; it never doubles
// anything. The history is only ever yours to see, and Remove takes out just
// what the file brought. The watchlist's films join yours as they turn up in
// our listings; the first import asks whether they alert you.
const EXPORT_PAGE = "https://letterboxd.com/settings/data/";
const films = (n, more = "") => `${n.toLocaleString("en-US")} ${more}film${n === 1 ? "" : "s"}`;
const onDay = at => at && new Date(at).toLocaleDateString(undefined, { month: "short", day: "numeric" });

function ExportRows({ lb, apiBase, save, onChange }) {
  const file = useRef(null);
  const [busy, setBusy] = useState(null);
  const [said, setSaid] = useState(null);
  const [ask, setAsk] = useState(false);
  const h = lb.history || {}, w = lb.watchlist || {};

  async function upload(f) {
    if (!f) return;
    const body = new FormData();
    body.append("file", f);
    setBusy("in");
    setSaid(null);
    const d = await save(() => send(`${apiBase}/api/me/letterboxd/export`, "POST", body), "It's in");
    setBusy(null);
    if (file.current) file.current.value = "";
    if (!d) return;
    onChange(d);
    setSaid(d.said.slice(1));                       // (what came in is what the two rows say now)
    setAsk(!!d.ask_alerts);
  }
  async function takeOut(path, question, yes, detail, done) {
    if (!(await askFirst(question, { yes, detail }))) return;
    setBusy("out");
    const d = await save(() => send(`${apiBase}/api/me/letterboxd/${path}`, "DELETE"), done);
    setBusy(null);
    if (d) { onChange(d); setSaid(null); }
  }
  async function setAlerts(on) {
    const d = await save(() => send(`${apiBase}/api/me/letterboxd`, "PUT", { watch_alerts: on }));
    if (d) { onChange(d); setAsk(false); }
  }

  const came = [h.diary && `${films(h.diary)} in your diary since ${h.since}`, h.films && `${films(h.films, h.diary ? "more " : "")} you've seen or rated`,
    onDay(h.imported_at) && `brought in ${onDay(h.imported_at)}`].filter(Boolean).join(" · ");
  return (
    <>
      <SettingRow label="Your whole history" id="profile-letterboxd-history"
                  hint={h.on ? `${came}. Only you can see it. A newer file brings it up to date.`
                    : <>Everything you've ever logged, your ratings and likes, and your watchlist, from one file. On Letterboxd:{" "}
                      <a href={EXPORT_PAGE} target="_blank" rel="noreferrer">Settings → Import & Export</a> → Export your data. Then choose the zip it
                      gives you, just as it is. It's for your own stubs, stats and picks: only you can see it, and nothing gets posted.</>}>
        <input ref={file} type="file" accept=".zip,.csv,application/zip,text/csv" hidden
               aria-label="Letterboxd export file" onChange={e => upload(e.target.files?.[0])} />
        <button type="button" className="btn btn-sm" disabled={!!busy} onClick={() => file.current?.click()}>
          {busy === "in" ? "Reading it…" : h.on || w.on ? "Bring in a newer file" : "Choose the file"}
        </button>
        {h.on && <button type="button" className="btn btn-sm btn-ghost" disabled={!!busy} aria-label="Remove the history you brought in"
                         onClick={() => takeOut("export", "Remove the history you brought in?", "Remove",
                           "Films only that file had leave your stubs. Your check-ins, films posted in Discord and what your diary feed has stay.", "Removed")}>Remove</button>}
      </SettingRow>
      {busy === "in" && <p className="ui-hint" role="status">Ten years of films can take a minute.</p>}
      {said && <div role="status" aria-label="What came in">{said.map(line => <p key={line} className="ui-hint">{line}</p>)}</div>}
      <SettingRow label="Watchlist" id="profile-letterboxd-watchlist"
                  hint={w.on ? `${films(w.films)} · ${w.matched} in our listings${w.imported_at ? ` · brought in ${onDay(w.imported_at)}` : ""}. Films you've taken off Letterboxd leave when you bring in a newer file.`
                    : "Comes in with that file (or choose just the watchlist.csv inside it). Its films join your watchlist here as theatres book them."}>
        {w.on && <button type="button" className="btn btn-sm btn-ghost" disabled={!!busy}
                         onClick={() => takeOut("watchlist", "Turn off your Letterboxd watchlist?", "Turn off",
                           "The films it brought in leave your watchlist. Films you added here stay.", "Turned off")}>Turn off</button>}
      </SettingRow>
      {w.on && ask && (                                /* (later: under Alerts) */
        <Prompt question="Alert you about these like your watchlist?"
                hint="When a theatre books or announces one, or tickets go on sale. Or just use them for For you and the digest's counts. You can change it under Alerts."
                onClose={() => setAsk(false)}
                actions={<>
                  <button type="button" className="btn btn-sm btn-primary" onClick={() => setAlerts(true)}>Alert me</button>
                  <button type="button" className="btn btn-sm" onClick={() => setAlerts(false)}>Just For you</button>
                </>} />
      )}
    </>
  );
}

function LetterboxdRows({ lb, call, busy, apiBase, save, onChange }) {
  return (
    <>
      <SettingsGroup title="Your diary">
        <DiaryRows key={lb.username} lb={lb} call={call} busy={busy} />
        {lb.at_theatre > 0 && (
          <SettingRow label="Seen at a theatre?" hint={`${lb.at_theatre} film${lb.at_theatre === 1 ? "" : "s"} in your diary ${lb.at_theatre === 1 ? "was" : "were"} playing here the day you logged ${lb.at_theatre === 1 ? "it" : "them"}.`}>
            <Link className="btn btn-sm" to="/me?tab=stubs">Say where</Link>
          </SettingRow>
        )}
      </SettingsGroup>
      <SettingsGroup title="Everything you've ever logged">
        <ExportRows lb={lb} apiBase={apiBase} save={save} onChange={onChange} />
      </SettingsGroup>
    </>
  );
}

// What admins of your clubs changed for you, newest first; nothing if they never did.
function AdminChanges({ apiBase, save }) {
  const url = `${apiBase}/api/me/changes`;
  const [d, setD] = useEditable(url);
  const [busy, setBusy] = useState(false);
  async function undo(e) {
    setBusy(true);
    const now = await save(() => send(`${url}/${e.id}/undo`), "Undone");
    setBusy(false);
    if (now) setD(now);
  }
  if (!d?.items.length) return null;
  return (
    <div id="settings-changes">
      <SettingsGroup title="Changes by club admins">
        <p className="ui-hint">What an admin of one of your clubs changed for you. Undo is here for your name and your Letterboxd; for the rest, ask them.</p>
        <SavedHere>
          <ChangeList items={d.items.map(i => ({ ...i, text: i.headline, by: i.detail?.includes(i.club) ? null : i.club }))} busy={busy} onUndo={undo} />
        </SavedHere>
      </SettingsGroup>
    </div>
  );
}

function SharingRows({ state, choose }) {
  if (!state.available) return UNAVAILABLE[state.reason] ? <p className="ui-hint">{UNAVAILABLE[state.reason]}</p> : <p className="ui-hint">Your clubs have no Discord server, so there's nothing to choose here.</p>;
  return state.choices.map(({ kind, label, hint, value, modes }) => (modes.length === 2 ? (            // (the backend's words: sharing.SHARE_WORDS)
    <SwitchRow key={kind} id={`share-${kind}`} label={label} hint={hint} checked={value === modes[1][0]} onChange={v => choose(kind, modes[v ? 1 : 0][0])} />
  ) : (
    <SettingRow key={kind} stack id={`share-${kind}`} label={label} hint={hint}>
      <Segmented label={label} options={modes.map(([status, name]) => ({ status, label: name }))} value={value} onChange={v => v && choose(kind, v)} />
    </SettingRow>
  )));
}

// What each page is set to now, for the front. (Until something's loaded, what the page is for.)
function useNow(user, apiBase) {
  const mine = !user.is_guest;
  const { data: taste } = useJson(`${apiBase}/api/me/taste`);
  const { data: lb } = useJson(mine ? `${apiBase}/api/me/letterboxd` : null);
  const { data: alerts } = useJson(`${apiBase}/api/me/notifications`);
  const { data: sharing } = useJson(`${apiBase}/api/discord/prefs`);
  return {
    profile: `${user.name}. Your picture${user.avatar_kind === "initials" ? ", color" : ""} and bio`,
    taste: tasteNow(taste), letterboxd: letterboxdNow(lb), alerts: alertsNow(alerts), privacy: privacyNow(sharing),
    account: `${user.is_guest ? "Guest profile" : user.email ? `Signed in as ${user.email}` : "Signed in with Discord"}${mine ? ". Calendar links, changes by admins" : ""}`,
  };
}
const and = list => (list.length > 1 ? `${list.slice(0, -1).join(", ")} and ${list.at(-1)}` : list[0]);

function tasteNow(t) {
  if (!t) return "What For you goes by";
  const label = key => t.options.genres.find(g => g.key === key)?.label;
  const has = [...t.genres.slice(0, 2).map(label).filter(Boolean), t.genres.length > 2 && `${t.genres.length - 2} more ${t.genres.length === 3 ? "genre" : "genres"}`,
               t.movies.length > 0 && count(t.movies.length, "favorite film"), t.people.length > 0 && `${t.people.length} favorite ${t.people.length === 1 ? "person" : "people"}`].filter(Boolean);
  return has.length ? `${capitalize(has.join(", ").toLowerCase())}. ${t.public ? "Your clubs see it" : "Only you see it"}` : "Nothing picked yet";
}

function letterboxdNow(lb) {
  if (!lb) return "Your diary, your history and your watchlist";
  const n = (lb.history?.diary || 0) + (lb.history?.films || 0), brought = n > 0 && `${count(n, "film").replace(/^\d+/, x => Number(x).toLocaleString("en-US"))} brought in`;
  if (!lb.connected) return brought ? `Not connected. ${brought}` : "Not connected";
  if (lb.set_by) return `@${lb.username}: is it yours?`;
  return [`@${lb.username}${lb.synced_at ? `, read ${ago(lb.synced_at)}` : ""}`, brought].filter(Boolean).join(". ");
}

function alertsNow(s) {
  if (!s) return "What you hear about, and where";
  const name = { discord: "Discord DM", email: "email", push: "push" };
  const ways = Object.keys(name).filter(k => k !== "push" || s.push_ready).filter(k => s.available[k] || k === "push");
  const on = ways.filter(k => s.channels[k]), off = ways.filter(k => !s.channels[k]);
  return `${on.length ? `In the bell and by ${and(on.map(k => name[k]))}` : "Only in the bell"}${off.length && on.length ? `. No ${off.map(k => name[k]).join(", no ")}` : ""}`;
}

function privacyNow(s) {
  if (!s?.available) return "What people see of you";
  return Object.values(s.prefs).every(v => v === "never") ? `The bot doesn't use your name in ${inChannel(s)}` : `The bot can use your name in ${inChannel(s)}`;
}

export function MeSettingsFront({ user, apiBase }) {
  const now = useNow(user, apiBase);
  const pages = MY_SETTINGS.pages.filter(p => !user.is_guest || p.key !== "letterboxd");
  return <SettingsFront set={MY_SETTINGS} items={pages.map(page => ({ page, now: now[page.key] }))} />;
}

const INTROS = {
  profile: "How you appear to your clubs.",
  taste: <>What For you goes by, here and in Discord. Your favorites can set off alerts, too. Only you see it, unless you show it, under <Link to={settingsPath(MY_SETTINGS, "privacy", "show-taste")}>Privacy</Link>.</>,
  letterboxd: "What you log there counts here. We only read what's public, or the file you bring in.",
  alerts: "Every alert is kept in the bell. Nothing is sent anywhere else unless you turn it on here.",
  privacy: "What people see of you, in your club's Discord and here. Only a club's admins see your email.",
};

export default function MeSettings({ user, apiBase, page }) {
  const saves = useSaveStatus();
  const pages = MY_SETTINGS.pages.filter(p => !user.is_guest || p.key !== "letterboxd");
  const mine = { user, apiBase, save: saves[1] };
  const Shown = { profile: ProfilePage, taste: TastePage, letterboxd: LetterboxdPage, alerts: AlertsPage, privacy: PrivacyPage, account: AccountPage }[page.key];
  return (
    <SettingsPage key={page.key} set={MY_SETTINGS} page={page} pages={pages} intro={INTROS[page.key]}>
      <SavedBeside saves={saves}><Shown {...mine} /></SavedBeside>
    </SettingsPage>
  );
}

const useMine = () => {                              // what a change of yours changes in the shell
  const shell = useShell() || {};
  return [u => shell.setUser?.(u), shell];
};

function ProfilePage({ user, apiBase, save }) {
  const [onUpdate] = useMine();
  return <ProfileSection user={user} apiBase={apiBase} onUpdate={onUpdate} save={save} />;
}

function TastePage({ apiBase }) {
  const [, shell] = useMine();
  return <TasteEditor apiBase={apiBase} onChange={() => shell.tasteChanged?.()} />;
}

// [your Letterboxd, change it here, what went wrong, load it again, call the server about it, whether that's on its way]
function useLetterboxd(user, apiBase, save) {
  const [onUpdate] = useMine();
  const [lb, setLb, lost, reload] = useEditable(user.is_guest ? null : `${apiBase}/api/me/letterboxd`);
  const [busy, setBusy] = useState(false);
  async function call(method, body, path = "") {
    setBusy(true);
    const d = await save(() => send(`${apiBase}/api/me/letterboxd${path}`, method, body),
                         method === "DELETE" || body?.mine === false ? "Disconnected" : path === "/sync" ? "Read" : "Saved");
    setBusy(false);
    if (!d) return;
    setLb(d);
    onUpdate({ ...user, letterboxd_username: d.username, letterboxd_connected: d.connected });
  }
  return { lb, setLb, lost, reload, call, busy };
}

function LetterboxdPage({ user, apiBase, save }) {
  const { lb, setLb, lost, reload, call, busy } = useLetterboxd(user, apiBase, save);
  if (!lb) return <CardState what="Letterboxd" error={lost} onRetry={reload} />;
  return <LetterboxdRows lb={lb} call={call} busy={busy} apiBase={apiBase} save={save} onChange={setLb} />;
}

function AlertsPage({ user, apiBase, save }) {
  return <NotifySettings apiBase={apiBase} email={user.email} save={save} key={`${user.discord_linked}-${!!user.email}`} />;
}

const inChannel = state => (state?.channel ? `#${state.channel}` : "Discord");

function PrivacyPage({ user, apiBase, save }) {
  const [onUpdate] = useMine();
  const [taste, setTaste, tasteLost, reloadTaste] = useEditable(`${apiBase}/api/me/taste`);
  const [sharing, setSharing, sharingLost, reloadSharing] = useEditable(user.is_guest ? null : `${apiBase}/api/discord/prefs`);
  const { lb, call } = useLetterboxd(user, apiBase, save);
  const setPublic = v => save(async () => setTaste(await send(`${apiBase}/api/me/taste`, "PUT", { public: v })));
  const setMine = fields => save(async () => onUpdate((await send(`${apiBase}/api/auth/profile`, "PUT", fields)).user));
  const choose = (kind, value) => save(async () => {
    const next = await setSharePrefs(apiBase, { [kind]: value });
    setSharing(next);
    onUpdate({ ...user, share_prefs: next.prefs });
  });
  const noLb = !lb?.connected, first = "Connect Letterboxd first.";
  return (
    <>
      {!user.is_guest && (
        <div id="profile-sharing">
          <SettingsGroup title={`In ${inChannel(sharing)}`}>
            {sharing ? <SharingRows state={sharing} choose={choose} /> : <CardState what="your sharing choices" error={sharingLost} onRetry={reloadSharing} />}
          </SettingsGroup>
        </div>
      )}
      <SettingsGroup title="On your page here">
        {!taste && tasteLost && <CardState what="your taste settings" error={tasteLost} onRetry={reloadTaste} />}
        {taste && <SwitchRow id="show-taste" label="Your taste" checked={taste.public} onChange={setPublic}
                             hint={`Your clubs ${taste.public ? "" : "would "}see the genres, films and people you picked${taste.public ? ", in Discord too" : ""}.`} />}
        {lb && <SwitchRow id="show-stars" label="Your stars" checked={!!lb.ratings} disabled={noLb} onChange={v => call("PUT", { ratings: v })}
                          hint={noLb ? first : "Your clubs see your Letterboxd stars beside your check-ins, with a link to the review."} />}
        <SwitchRow id="show-stats" label="Your stats" checked={user.stats_shown !== false} onChange={v => setMine({ stats_shown: v })}
                   hint={`A line or two about your films, like your weeks in a row, and your month or year on a card. Off: only you see them, and they leave ${inChannel(sharing)} too.`} />
        <SwitchRow id="show-habits" label="Your movie habits" checked={user.roastable !== false} onChange={v => setMine({ roastable: v })}
                   hint="Anyone looking for somebody to challenge sees yours beside theirs, and can ask for a roast." />
        {lb && <SwitchRow id="show-lines" label="Lines from your reviews" checked={lb.clues !== false} disabled={noLb} onChange={v => call("PUT", { clues: v })}
                          hint={noLb ? first : "One can be a clue in Guess from the reviews. Never with your name."} />}
      </SettingsGroup>
    </>
  );
}

function AccountPage({ user, apiBase, save }) {
  const [, shell] = useMine();
  return (
    <>
      <SettingRow label="Signed in" hint={accountLabel(user)}>
        {user.is_guest && <Link className="btn btn-sm btn-primary" to="/signin?next=%2Fme">Keep your profile</Link>}
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => shell.logout?.()}>Sign out</button>
      </SettingRow>
      <DiscordRow user={user} apiBase={apiBase} />
      {!user.is_guest && (
        <div id="me-calendar">
          <SettingsGroup title="Calendar links">
            <p className="ui-hint">Subscribe once and your plans stay in sync with Google, Apple or Outlook Calendar.</p>
            <CalendarLinks apiBase={apiBase} />
          </SettingsGroup>
        </div>
      )}
      {!user.is_guest && <AdminChanges apiBase={apiBase} save={save} />}
    </>
  );
}
