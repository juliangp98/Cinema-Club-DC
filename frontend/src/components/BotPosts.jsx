import { useState } from "react";
import { Link } from "react-router-dom";
import { useJson } from "../api";
import { lately, shortTime } from "../dates";
import { CardState } from "../ui/Loading";
import Select from "../ui/Select";
import { SettingRow, SettingsGroup, SwitchRow } from "../ui/Settings";
import { Segmented } from "../ui/TicketRow";
import ToggleChip from "../ui/ToggleChip";
import { CLUB_SETTINGS, settingsPath } from "../settingsPages";
import BotPostExample from "./BotPostExample";
import GamePostsWaiting from "./GamePostsWaiting";
import { useTheatreSet } from "./useClubSaves";

// Club settings → What the bot posts: everything that goes up in the club's channel without anyone asking, in the same
// groups, words and order as the bot's own menu (backend/bot_posts.py), a switch or a choice of three each. What's
// waiting for an OK is on top. A game's posts are only listed while the club has that game on.

// Where each one's kept on the club.
const VALUES = { digest_enabled: g => !!g.digest?.enabled, trivia_post: g => g.trivia?.post || "never", bingo_card_post: g => g.bingo?.card_post || "never",
                 bingo_wins_post: g => g.bingo?.wins_post || "never", quote_replies: g => g.quote_replies !== false };
const valueOf = (group, key) => (VALUES[key] ? VALUES[key](group) : !!group[key]);
const isSwitch = row => row.modes.length === 2;
const isOn = (group, row) => (row.theatres ? (group.announce_theatres || []).length > 0 : valueOf(group, row.key) !== row.modes[0][0] && valueOf(group, row.key) !== "ask");

// For the front: "9 things go up in #movies by themselves, 1 asks first".
export function postsNow(group, bot) {
  if (!bot) return "What goes up without anyone asking";
  if (!bot.connected) return group.digest?.enabled ? "The Monday digest, here on the site" : "Nothing: there's no Discord server";
  const rows = bot.groups.flatMap(g => g.rows), on = rows.filter(r => isOn(group, r)).length;
  const asks = rows.filter(r => r.modes && valueOf(group, r.key) === "ask").length;
  const where = bot.channel ? `#${bot.channel}` : "the channel";
  const first = asks ? `${asks} ${asks === 1 ? "asks" : "ask"} first` : "";
  if (!on) return first ? `Nothing goes up in ${where} by itself, ${first}` : `Nothing goes up in ${where} by itself`;
  return `${on} ${on === 1 ? "thing goes" : "things go"} up in ${where} by ${on === 1 ? "itself" : "themselves"}${first && `, ${first}`}`;
}

// See one: a drawing of it. Last one: the real one, if there's been one the viewer can open (the backend says: bot_posts.last_ones).
function Looks({ row }) {
  const [open, setOpen] = useState(false);
  const last = row.last;
  return (
    <>
      <span className="set-links">
        <button type="button" className="linkish see-one" aria-expanded={open} aria-label={`${open ? "Hide the example" : "See one"}: ${row.label}`} onClick={() => setOpen(!open)}>{open ? "Hide it" : "See one"}</button>
        {last && (last.url.startsWith("/") ? <Link className="linkish" to={last.url}>Last one: {lately(last.at)}</Link>
          : <a className="linkish" href={last.url} target="_blank" rel="noreferrer">Last one: {lately(last.at)}</a>)}
      </span>
      {open && <BotPostExample of={row.key} label={row.label} />}
    </>
  );
}

const SHOWN = 7;                                  // theatres to pick from before "2 more"

function NewShowtimes({ row, group, apiBase, club }) {
  const { data: all, error, reload } = useJson(`${apiBase}/api/theatres`);
  const [on, flip] = useTheatreSet(group, "announce_theatres", club);
  const [more, setMore] = useState(false);
  const followed = (all || []).filter(t => (group.theatres || []).includes(t.slug) || on.has(t.slug));
  const first = more || followed.length <= SHOWN + 1 ? followed : followed.filter((t, i) => i < SHOWN || on.has(t.slug));
  return (
    <SettingRow stack label={row.label} hint={row.hint} id="post-announce_theatres" links={<Looks row={row} />}>
      {!all && error ? <CardState what="the theatres" error={error} onRetry={reload} /> : (
        <div className="filter-chips" role="group" aria-label={row.label}>
          {first.map(t => <ToggleChip key={t.slug} on={on.has(t.slug)} color={t.color} onClick={() => flip(t.slug)}>{t.short_name || t.name}</ToggleChip>)}
          {first.length < followed.length && <button type="button" className="linkish" onClick={() => setMore(true)}>{followed.length - first.length} more</button>}
        </div>
      )}
    </SettingRow>
  );
}

// Whether its AI answers when it's talked to, or for how long it doesn't: the bot's /quiet (backend/bot_talk.py). It stops right away.
const QUIET = [["on", "On"], ["15m", "Off for 15 minutes"], ["1h", "Off for an hour"], ["morning", "Off until 9 in the morning"], ["off", "Off until it's turned back on"]];

function BotChat({ chat, club }) {
  const now = chat.on ? "on" : chat.until ? "till" : "off";
  const options = QUIET.map(([value, label]) => ({ value, label }));
  if (now === "till") options.unshift({ value: "till", label: `Off until ${shortTime(chat.until)}` });
  return (
    <SettingsGroup title="When somebody talks to it">
      <SettingRow id="bot-chat" label="CinemaBot's chat" hint={chat.on ? "It answers when somebody tags it or DMs it. An AI service (Groq) writes what it says. Anybody in the server can stop it for a while with /quiet."
        : "Tag it or DM it and it only reacts with a sleepy face, or gives you the Help guide's own words about how something works. Its menus, games and posts carry on."}>
        <Select label="CinemaBot's chat" value={now} options={options} onChange={v => v !== "till" && club.set("bot_chat")(v)} />
      </SettingRow>
    </SettingsGroup>
  );
}

export default function BotPosts({ group, apiBase, base, club }) {
  const { data: bot, error, reload } = useJson(`${base}/bot-posts`);
  if (!bot) return <CardState what="what the bot posts" error={error} onRetry={reload} />;
  const where = bot.channel ? `#${bot.channel}` : "the club's channel";
  const off = [!group.trivia?.enabled && "The question of the day", !group.bingo?.enabled && "bingo"].filter(Boolean);
  return (
    <>
      {bot.connected && group.bot_chat && <BotChat chat={group.bot_chat} club={club} />}
      <p className="ui-hint ui-settings-intro">{bot.connected ? `Everything below goes up in ${where} without anyone asking. Nobody gets pinged, except in the Monday digest, by their own choice.`
        : <>There's no Discord server, so all there is to post is the Monday digest, here on the site. An admin can <Link to={settingsPath(CLUB_SETTINGS, "server")}>connect one</Link>.</>}</p>
      <GamePostsWaiting apiBase={apiBase} slug={group.slug} />
      {bot.groups.map(g => (
        <SettingsGroup key={g.key} title={g.title}>
          {g.rows.map(row => {
            if (row.theatres) return <NewShowtimes key={row.key} row={row} group={group} apiBase={apiBase} club={club} />;
            const value = valueOf(group, row.key), id = row.key === "digest_enabled" ? "club-settings-digest" : `post-${row.key}`;
            return isSwitch(row) ? (
              <SwitchRow key={row.key} id={id} label={row.label} hint={row.hint} links={<Looks row={row} />} checked={value === row.modes[1][0]}
                         onChange={v => club.set(row.key)(row.modes[v ? 1 : 0][0])} />
            ) : (
              <SettingRow key={row.key} stack id={id} label={row.label} hint={row.hint} links={<Looks row={row} />}>
                <Segmented label={row.label} options={row.modes.map(([status, label]) => ({ status, label }))} value={value}
                           onChange={v => v && club.set(row.key)(v)} />
              </SettingRow>
            );
          })}
        </SettingsGroup>
      ))}
      {bot.connected && off.length > 0 && (
        <p className="ui-hint set-note">{off.join(" and ")} {off.length > 1 ? "have posts of their own once they're" : "has posts of its own once it's"} on, in <Link to={settingsPath(CLUB_SETTINGS, "games")}>Games</Link>.</p>
      )}
    </>
  );
}
