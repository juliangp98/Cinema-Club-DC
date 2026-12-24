import { useEffect, useState } from "react";
import { getJson, send, useEditable } from "../api";
import Icon from "../ui/Icon";
import { CardState } from "../ui/Loading";
import { SettingRow, SettingsGroup, SwitchRow } from "../ui/Settings";
import { askFirst } from "../ui/ask";
import { Segmented } from "../ui/TicketRow";

// Club settings → Discord: the club's Discord server. Admins connect one in
// two steps — add the bot (Discord's invite), then run /setup with a one-time
// code in the channel it should use (we check back every few seconds until it
// connects) — or disconnect it, and say whether films people post there count.
// Organizers see where things stand. Both choose what the bot posts there by
// itself, and whether what people ask it for starts private or in the channel
// (the kinds come from the backend: backend/showing.py). `onSwitch(field)`:
// what saves one of the club's choices.
const WATCH_EVERY = 5000;
const STARTS = [{ status: "me", label: "Only them" }, { status: "channel", label: "The channel" }];

export default function ClubDiscord({ group, apiBase, isAdmin, run, onConnected, onSwitch }) {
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
        onConnected?.();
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
    run(async () => { setInfo(await send(base, "DELETE")); onConnected?.(); }, "Disconnected");
  };

  const channel = (
    <>
      <SwitchRow label="Count films people post" checked={!!group.count_posts} onChange={onSwitch("count_posts")} disabled={!isAdmin}
                 hint="“Saw Heat at AFI last night”, or a photo of the ticket or the marquee, goes in their stubs, and the bot answers with emojis.
                       Photos in the channel, and titles it doesn't know, are read by an AI service (Groq). The site doesn't keep the pictures. What was posted before counts too: it's read a bit each day, with no emojis." />
      {!isAdmin && <p className="ui-hint">Counting films people post is for the club's admins to turn on or off, since the photos go to that service.</p>}
      <SettingsGroup title="What the bot posts by itself">
        <SwitchRow label="What's on tonight" checked={!!group.tonight_post} onChange={onSwitch("tonight_post")}
                   hint="Once a day, between 9 AM and 2 AM, and only when someone is Going or Maybe, or a film on someone's watchlist has just a few showings left." />
        <SwitchRow label="Milestones" checked={!!group.milestones_post} onChange={onSwitch("milestones_post")}
                   hint="Someone's 10th, 25th or 50th film of the year, and anyone taking a theatre's keys. Between 9 AM and 2 AM. Members can keep their name out of these in their own settings." />
        <SwitchRow label="New stats" checked={!!group.stats_post} onChange={onSwitch("stats_post")}
                   hint="When someone's films add up to something new: eight weeks in a row, the longest sit of the year, a third time at the same film. At most three a day, and one a day about anyone. Between 9 AM and 2 AM. Now and then, a short reply when someone's stars for a film move by one or more the next time they post it. Members can keep out of these in their own settings." />
        <SwitchRow label="The month's card" checked={!!group.recap_post} onChange={onSwitch("recap_post")}
                   hint="On the 1st, last month in one picture: how many films, who saw the most, whose keys are new. In January, the year's too. Only when there's enough to show." />
        <SwitchRow label="Quotes in the talk" checked={group.quote_replies !== false} onChange={onSwitch("quote_replies")}
                   hint="Now and then, a line when someone names a film, a character, an actor or a director, or is just talking movies, in any channel or thread the bot can write in. At most one every 90 seconds in each. An AI service (Groq) may read the message, to choose one that fits or to say something about a film with no quotes." />
      </SettingsGroup>
      {info.show_kinds?.length > 0 && (
        <SettingsGroup title="Where answers start">
          <p className="ui-hint" id="club-settings-answers">What people ask the bot for is just for them until they post it, or goes in the channel where they typed the
            command. They can pick each time, and anyone's own Always or Never in their settings comes first.</p>
          {info.show_kinds.map(k => (
            <SettingRow key={k.key} label={k.label} hint={k.about}>
              <Segmented label={k.label} options={STARTS} value={group.show?.[k.key] || k.start}
                         onChange={v => v && onSwitch("show")({ [k.key]: v })} />
            </SettingRow>
          ))}
        </SettingsGroup>
      )}
    </>
  );
  if (info.server) {
    const s = info.server;
    return (
      <>
        <SettingRow label={s.name || "Your server"} id="club-settings-discord-server"
                    hint={`Posts in #${s.channel || "its channel"} · ${s.linked} member${s.linked === 1 ? "" : "s"} here ${s.linked === 1 ? "is" : "are"} in the server. Move it: run /setup in another channel, then press Move me (server admins).`}>
          {isAdmin && !info.home && <button type="button" className="btn btn-sm btn-ghost" onClick={disconnect}>Disconnect</button>}
        </SettingRow>
        {s.missing?.length > 0 && (
          <p className="ui-hint club-discord-missing" role="note">
            <Icon name="warning" size={16} /> The bot can't do everything in #{s.channel || "its channel"}. Give it: {s.missing.join(", ")} (the channel's permissions, or
            Server Settings → Integrations).
          </p>
        )}
        {info.home && <p className="ui-hint">This is the site's own server: the bot's home, set in its settings.</p>}
        {channel}
      </>
    );
  }
  if (info.connected) {                 // the home club, before the bot has registered its server
    return (
      <>
        <p className="ui-hint" id="club-settings-discord-server">Connected to the site's own server. The bot registers it when it starts.</p>
        {channel}
      </>
    );
  }
  if (!isAdmin) {
    return <p className="ui-hint" id="club-settings-discord-server">No Discord server is connected. A club admin can connect one here.</p>;
  }
  return (
    <SettingsGroup title="Connect your server">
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
    </SettingsGroup>
  );
}
