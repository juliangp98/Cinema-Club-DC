import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getJson, send, useEditable } from "../api";
import Icon from "../ui/Icon";
import { CardState } from "../ui/Loading";
import { SettingRow, SettingsGroup, SwitchRow } from "../ui/Settings";
import { askFirst } from "../ui/ask";
import { Segmented } from "../ui/TicketRow";
import { count } from "../names";
import { CLUB_SETTINGS, settingsPath } from "../settingsPages";

// Club settings → Discord server: the club's own. Admins connect one in
// two steps — add the bot (Discord's invite), then run /setup with a one-time
// code in the channel it should use (we check back every few seconds until it
// connects) — or disconnect it, and say whether films people post there count.
// Organizers see where things stand. And → Who sees answers: whether what people
// ask the bot for starts private or in the channel, which both of them choose
// (the kinds come from the backend: backend/showing.py). `club`: what saves them (useClubSaves).
const WATCH_EVERY = 5000;
const STARTS = [{ status: "me", label: "Only them" }, { status: "channel", label: "The channel" }];

const startOf = (group, kind) => group.show?.[kind.key] || kind.start;

// For the front: "The channel sees 5 kinds, 3 are just for whoever asked".
export function answersNow(group, info) {
  if (!info?.show_kinds?.length) return "Whether the bot answers in the channel, or just whoever asked";
  if (!info.connected) return "Nothing to choose until there's a Discord server";
  const all = info.show_kinds.length, open = info.show_kinds.filter(k => startOf(group, k) === "channel").length;
  if (!open) return "Every answer is just for whoever asked";
  if (open === all) return "The channel sees every kind";
  return `The channel sees ${count(open, "kind")}, ${all - open} ${all - open === 1 ? "is" : "are"} just for whoever asked`;
}

export function ClubAnswers({ group, base, club }) {
  const [info, , lost, reload] = useEditable(`${base}/discord`);
  if (!info) return <CardState what="who sees answers" error={lost} onRetry={reload} />;
  if (!info.connected) return <p className="ui-hint">There's no Discord server yet. An admin can <Link to={settingsPath(CLUB_SETTINGS, "server")}>connect one</Link>.</p>;
  return (
    <>
      <p className="ui-hint ui-settings-intro">What people type a command for goes to only them, with a button to post it, or straight in the channel where they typed it. They can
        pick each time, and their own Always or Never comes first.</p>
      {(info.show_kinds || []).map(k => (
        <SettingRow key={k.key} stack label={k.label} hint={k.about}>
          <Segmented label={k.label} options={STARTS} value={startOf(group, k)} onChange={v => v && club.set("show")({ [k.key]: v })} />
        </SettingRow>
      ))}
    </>
  );
}

export default function ClubDiscord({ group, apiBase, isAdmin, club: { run, set }, onChanged }) {
  const base = `${apiBase}/api/groups/${group.slug}/discord`;
  const [info, setInfo, lost, reload] = useEditable(base);
  const [code, setCode] = useState(null);
  const [copied, setCopied] = useState(false);

  // A code is out: watch for /setup to connect the server.
  const waiting = !!code && !info?.server;
  useEffect(() => {
    if (!waiting) return undefined;
    const t = setInterval(async () => {
      const next = await getJson(base, { cache: false }).catch(() => null);
      if (next?.server) {
        setInfo(next);
        setCode(null);
        onChanged?.();
      }
    }, WATCH_EVERY);
    return () => clearInterval(t);
  }, [waiting, base]);   // eslint-disable-line react-hooks/exhaustive-deps

  if (!info) return <CardState what="the Discord connection" error={lost} onRetry={reload} />;
  const command = code && `/setup code:${code.code}`;
  const makeCode = () => run(async () => setCode(await send(`${base}/code`, "POST")), "Code ready");
  const copy = async () => {
    try { await navigator.clipboard.writeText(command); setCopied(true); setTimeout(() => setCopied(false), 2000); }
    catch { window.prompt("Copy this:", command); }
  };
  const disconnect = async () => {
    if (!(await askFirst(`Disconnect ${info.server.name || "the server"}?`, { yes: "Disconnect", danger: true,
      detail: "The bot stops posting there and members' commands there no longer use this club. Your Discord settings here are kept." }))) return;
    run(async () => { setInfo(await send(base, "DELETE")); onChanged?.(); }, "Disconnected");
  };

  const counts = (
    <SettingsGroup title="In the channel">
      <SwitchRow label="Count films people post" checked={!!group.count_posts} onChange={set("count_posts")} disabled={!isAdmin}
                 hint={<>“Saw Heat at AFI last night”, or a photo of the ticket or the marquee, goes in their stubs, and the bot answers with emojis.
                   Photos in the channel, and titles it doesn't know, are read by an AI service (Groq). The site doesn't keep the pictures. What was posted
                   before counts too: it's read a bit each day, with no emojis.{!isAdmin && " It's for the club's admins to turn on or off, since the photos go to that service."}</>} />
    </SettingsGroup>
  );
  const intro = <p className="ui-hint ui-settings-intro">The bot posts there, and members use its commands. Anyone who does joins the club, unless they've left it or been removed.</p>;
  if (info.server) {
    const s = info.server;
    return (
      <>
        {intro}
        <SettingRow label={s.name || "Your server"} id="club-settings-discord-server"
                    hint={`Posts in #${s.channel || "its channel"}. ${count(s.linked, "member")} here ${s.linked === 1 ? "is" : "are"} in the server. To move it, whoever runs the server types /setup in another channel and presses Move me here.`}>
          {isAdmin && !info.home && <button type="button" className="btn btn-sm btn-ghost" onClick={disconnect}>Disconnect</button>}
        </SettingRow>
        {s.missing?.length > 0 && (
          <p className="ui-hint club-discord-missing" role="note">
            <Icon name="warning" size={16} /> The bot can't do everything in #{s.channel || "its channel"}. Give it: {s.missing.join(", ")} (the channel's permissions, or
            Server Settings → Integrations).
          </p>
        )}
        {info.home && <p className="ui-hint">This is the site's own server: the bot's home, set in its settings.</p>}
        {counts}
      </>
    );
  }
  if (info.connected) {                 // the home club, before the bot has registered its server
    return (
      <>
        {intro}
        <p className="ui-hint" id="club-settings-discord-server">Connected to the site's own server. The bot registers it when it starts.</p>
        {counts}
      </>
    );
  }
  if (!isAdmin) {
    return <p className="ui-hint" id="club-settings-discord-server">No Discord server is connected. A club admin can connect one here.</p>;
  }
  return (
    <>{intro}<SettingsGroup title="Connect your server">
      <SettingRow label="1. Add the bot" id="club-settings-discord-server"
                  hint="Opens Discord: pick your club's server (you need Manage Server there).">
        {info.invite_url
          ? <a className="btn btn-sm btn-discord" href={info.invite_url} target="_blank" rel="noopener noreferrer">Add to Discord</a>
          : <span className="ui-hint">The bot isn't running yet. Try again in a bit.</span>}
      </SettingRow>
      <SettingRow stack label="2. Connect it"
                  hint={code ? `In the channel the bot should post in, run this. It works once, for ${code.minutes} minutes; this page updates when it's done.`
                    : "Make a code, then run /setup with it in the channel the bot should post in."}>
        {code ? (
          <div className="settings-inline">
            <input className="share-input club-discord-code" readOnly value={command} aria-label="Setup command"
                   onFocus={e => e.target.select()} />
            <button type="button" className="btn btn-sm" onClick={copy}>{copied ? "Copied" : "Copy"}</button>
            <button type="button" className="btn btn-sm btn-ghost" onClick={makeCode}>New code</button>
          </div>
        ) : <button type="button" className="btn btn-sm" onClick={makeCode}>Make a code</button>}
      </SettingRow>
    </SettingsGroup></>
  );
}
