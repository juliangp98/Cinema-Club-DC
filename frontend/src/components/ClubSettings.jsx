import { useState, useEffect, useRef } from "react";
import { Link } from "react-router-dom";
import { ClubBadge, initialsOf } from "../ui/Avatar";
import PicturePicker, { sendPicture } from "../ui/PicturePicker";
import { getJson, send } from "../api";
import { CardState } from "../ui/Loading";
import Panel from "../ui/Panel";
import TheatrePicker from "../ui/TheatrePicker";
import { useShell } from "../shell/AppShell";
import { DEFAULT_CITY } from "../places";
import { NEVER_ALWAYS, POST_MODES, Segmented } from "../ui/TicketRow";
import { SaveStatus, SettingRow, SettingsGroup, SettingsSection, Switch, SwitchRow, useSaveStatus } from "../ui/Settings";
import ClubDiscord from "./ClubDiscord";
import EmojiPuzzles from "./EmojiPuzzles";
import GamePostsWaiting from "./GamePostsWaiting";
import { QUIZ_GAMES } from "./QuizGames";
import SectionMenu from "../ui/SectionMenu";
import { askFirst } from "../ui/ask";

// A club's settings (R6b; by category in 7g, on the settings standard —
// ui/Settings): the club itself, its theatres (and which of them
// announce new showtimes in Discord), its games (each one card: its switch,
// its options, what it posts in Discord) and the admin things. Organizers get
// Theatres and Games; the rest is admins' (the server checks the same split).
// Everything saves as you change it. (Its members are the Members tab.)
// Where trivia's films come from (R15, film_pool.SOURCES).
const TRIVIA_SOURCES = [{ status: "local", label: "Our showings" }, { status: "tmdb", label: "Well-known films" },
                        { status: "both", label: "Both" }];

const SECTIONS = [
  { id: "settings-club", label: "Club", admin: true },
  { id: "settings-theatres", label: "Theatres" },
  { id: "settings-discord", label: "Discord" },
  { id: "settings-games", label: "Games" },
  { id: "settings-admin", label: "Admin", admin: true },
];

export default function ClubSettings({ group, apiBase, isAdmin = true, onChanged, onDeleted }) {
  const base = `${apiBase}/api/groups/${group.slug}`;
  const shell = useShell();
  const [name, setName] = useState(group.name || "");
  const [description, setDescription] = useState(group.description || "");
  const [shortName, setShortName] = useState(group.short_name || "");
  const [theatres, setTheatres] = useState(new Set(group.theatres || []));
  const [announced, setAnnounced] = useState(new Set(group.announce_theatres || []));
  const [allTheatres, setAllTheatres] = useState([]);
  const [theatresLost, setTheatresLost] = useState(null);
  const [status, save] = useSaveStatus();

  useEffect(() => {
    setName(group.name || "");
    setDescription(group.description || "");
    setShortName(group.short_name || "");
    // Only for another club: saving one setting mustn't undo what you're typing in the next.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [group.id]);
  // One save at a time, in the order you made them: the last one is what stays.
  const queue = useRef(Promise.resolve());
  const waiting = useRef(0);
  useEffect(() => {
    if (waiting.current) return;                      // more of your changes are on their way
    setTheatres(new Set(group.theatres || []));
    setAnnounced(new Set(group.announce_theatres || []));
  }, [group]);
  const loadTheatres = () => {
    setTheatresLost(null);
    getJson(`${apiBase}/api/theatres`).then(setAllTheatres).catch(setTheatresLost);
  };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { loadTheatres(); }, [apiBase]);

  const run = (fn, okText = "Saved") => save(fn, okText);
  const update = async payload => {
    waiting.current += 1;
    const sent = queue.current.then(() => send(base, "PUT", payload)).finally(() => { waiting.current -= 1; });
    queue.current = sent.catch(() => {});
    onChanged?.(await sent);
    return true;
  };

  async function deleteClub() {
    if (!(await askFirst(`Delete “${group.name}”?`, { yes: "Delete the club", danger: true,
      detail: "Everything in it goes for good: comments, RSVPs, polls, games and everyone's kernels here." }))) return;
    await run(async () => {
      await send(base, "DELETE");
      onDeleted?.();
    });
  }

  const shown = SECTIONS.filter(sec => isAdmin || !sec.admin);
  const set = (field, label) => v => run(() => update({ [field]: v }), label);
  const followed = allTheatres.filter(t => theatres.has(t.slug));
  // A list of theatres with one switched: shown at once, put back if it didn't save.
  const flip = async (field, was, set, slug) => {
    const next = new Set(was);
    if (next.has(slug)) next.delete(slug); else next.add(slug);
    set(next);
    if (!(await run(() => update({ [field]: [...next] })))) set(now => (now === next ? was : now));
  };
  const toggleTheatre = slug => {
    if (theatres.size > 1 || !theatres.has(slug)) flip("theatres", theatres, setTheatres, slug);
  };
  const announce = slug => flip("announce_theatres", announced, setAnnounced, slug);
  const discord = !!group.discord;
  const cities = shell?.cities || [];
  const multiCity = !!shell?.multiCity;
  const homeCity = group.city || shell?.city || DEFAULT_CITY;
  const postRow =(label, hint, field, value, options = POST_MODES) => discord && (
    <SettingRow stack label={label} hint={hint}>
      <Segmented label={label} options={options} value={value || "never"} onChange={v => v && run(() => update({ [field]: v }))} />
    </SettingRow>
  );

  return (
    <div className="club-settings ui-split side-top" style={{ "--split-side": "200px" }}>
      <div className="club-settings-main">
        {!isAdmin && <p className="ui-hint">As an organizer you run the club's theatres and games, and answer whoever asks to join, on
          Members. Its name, picture, roles and the rest are for admins.</p>}
        <SaveStatus status={status} />

        {isAdmin && (
          <SettingsSection id="settings-club" title="Club" intro="How the club appears: its picture, name and a line about it.">
            <SettingRow stack label="Picture" hint="A photo or an emoji.">
              <PicturePicker preview={<ClubBadge group={group} size={64} />}
                             onUpload={file => run(async () => onChanged?.(await sendPicture(`${base}/picture`, file)))}
                             onEmoji={emoji => run(() => update({ emoji }))}
                             onClear={(group.photo_url || group.emoji) ? () => run(() => update({ emoji: "", photo: null })) : null}
                             clearLabel="Remove picture" />
            </SettingRow>
            <SettingRow label="Name" hint="Saved when you leave the box.">
              <input id="club-name" className="share-input settings-name" value={name} maxLength={100} aria-label="Club name"
                     onChange={e => setName(e.target.value)} onKeyDown={e => e.key === "Enter" && e.currentTarget.blur()}
                     onBlur={() => name.trim() && name.trim() !== group.name && run(() => update({ name: name.trim() }))} />
            </SettingRow>
            <SettingRow label="Short name" hint={`In the top bar when there isn't room for the full name. Blank: ${initialsOf(group.name)}.`}>
              <input id="club-short" className="share-input settings-short" value={shortName} maxLength={12} aria-label="Short name"
                     placeholder={initialsOf(group.name)} onChange={e => setShortName(e.target.value)}
                     onKeyDown={e => e.key === "Enter" && e.currentTarget.blur()}
                     onBlur={() => shortName.trim() !== (group.short_name || "") && run(() => update({ short_name: shortName.trim() }))} />
            </SettingRow>
            <SwitchRow label="Listed on the Clubs page" checked={!!group.is_public} onChange={set("is_public")}
                       hint={group.is_public ? "Anyone signed in can find the club and ask to join. An organizer or admin says yes first."
                         : "Invite-only: hidden from the Clubs page. People come in with a member's link, or an admin's invite."} />
            <SwitchRow label="Members can invite people" checked={group.member_links !== false} onChange={set("member_links")}
                       hint="Each member has a link of their own to send a friend, who can ask to join with it. Nobody's in until an organizer or admin says yes. Off: the links stop, and on again the same ones work." />
            <div className="ui-setting stack">
              <div className="ui-setting-text">
                <label className="ui-setting-label" htmlFor="club-desc">Description</label>
                <span className="ui-hint">On the Clubs page and the Club page. Saved when you leave the box.</span>
              </div>
              <textarea id="club-desc" className="share-input" rows={2} maxLength={500} value={description}
                        onChange={e => setDescription(e.target.value)}
                        onBlur={() => description.trim() !== (group.description || "") && run(() => update({ description: description.trim() }))} />
            </div>
          </SettingsSection>
        )}

        <SettingsSection id="settings-theatres" title="Theatres" intro="The theatres the club follows: its calendar, Discover, digest and games use these.">
          <div id="club-settings-digest">
            <SwitchRow label="Monday digest" checked={!!group.digest?.enabled} onChange={set("digest_enabled")}
                       hint={`Mondays at 10 AM, the week's picks from these theatres: a card in the Feed and a note in members' bells${
                         discord ? ", and a post in the club's Discord channel" : ""}. Members choose where else they hear about it.`} />
          </div>
          {multiCity && isAdmin && (
            <SettingRow stack label="Home city" id="club-settings-city"
                        hint="Its clock (the digest, trivia, the week) and the theatres it shows first. Theatres it follows elsewhere stay.">
              <Segmented label="Home city" value={homeCity} onChange={v => v && run(() => update({ city: v }))}
                         options={cities.map(c => ({ status: c.slug, label: c.short }))} />
            </SettingRow>
          )}
          {theatresLost && <CardState what="the theatres" error={theatresLost} onRetry={loadTheatres} />}
          {allTheatres.length > 0 && (
            <TheatrePicker theatres={allTheatres} home={homeCity} cities={cities} label="Followed theatres"
                           isOn={slug => theatres.has(slug)} onToggle={toggleTheatre} />
          )}
          {discord && followed.length > 0 && (
            <SettingsGroup title="New showtimes in Discord">
              <p className="ui-hint">A theatre that's on posts its new showtimes in the club's Discord channel as they're booked{group.digest?.enabled
                ? "; the rest are in the Monday digest" : ""}. The same setting as New showtimes in the bot's Club settings (/club), which your Discord server's admins have too.</p>
              {followed.map(t => <SwitchRow key={t.slug} label={t.name} checked={announced.has(t.slug)} onChange={() => announce(t.slug)} />)}
            </SettingsGroup>
          )}
        </SettingsSection>

        <SettingsSection id="settings-discord" title="Discord"
                         intro="The club's Discord server: the bot posts there (what you choose here), and members use its commands. Anyone who does joins the club, unless they've left it or been removed.">
          <ClubDiscord group={group} apiBase={apiBase} isAdmin={isAdmin} run={run} onConnected={() => onChanged?.()}
                       onSwitch={set} />
        </SettingsSection>

        <SettingsSection id="settings-games" title="Games"
                         intro="Each game is off until you turn it on, here or in Discord (/club, Club settings, Games); members choose their own reminders in their Settings → Notifications.">
          <GamePostsWaiting apiBase={apiBase} slug={group.slug} />
          {discord ? <p className="ui-hint">What a game posts in the club's Discord channel is on its card. Posts never ping anyone; Ask
            first: an organizer or admin checks it (here, or by DM) before it goes up.</p>
            : <p className="ui-hint">No Discord server is connected (Discord, above), so the games don't post there.</p>}
          <div className="game-settings">
            <Panel as="div" className="game-setting" title="Question of the day and trivia"
                   aside={<Switch label="Question of the day" checked={!!group.trivia?.enabled} onChange={set("trivia_enabled")} />}>
              <p className="ui-hint">One question a day, the same for everyone, about films and classic quotes. It can be a still, an
                emoji plot, who said it, or before or after, too, while that quiz game is on. A right answer is worth 1, 2 or 3 kernels (easy, medium or hard).</p>
              <SwitchRow label="Play anytime" checked={!!group.trivia?.anytime} onChange={set("trivia_anytime")}
                         hint="Extra questions whenever members like (on Play, or /play in Discord): +1 kernel (+2 if hard), up to 5 a day." />
              {(group.trivia?.enabled || group.trivia?.anytime) && (
                <SettingRow stack label="Trivia's films" hint="Our showings: films that have played at the club's theatres. Well-known films: TMDB's 5,000 most-voted.">
                  <Segmented label="Trivia's films" options={TRIVIA_SOURCES} value={group.trivia?.source || "both"}
                             onChange={v => v && run(() => update({ trivia_source: v }))} />
                </SettingRow>
              )}
              {group.trivia?.enabled && postRow("Post it in Discord", "Around 9 AM, with A–D buttons; answers stay private. Unchecked by 2 AM: it isn't posted.",
                                                "trivia_post", group.trivia?.post)}
            </Panel>

            <Panel as="div" className="game-setting" title="Repertory bingo"
                   aside={<Switch label="Repertory bingo" checked={!!group.bingo?.enabled} onChange={set("bingo_enabled")} />}>
              <p className="ui-hint">One 3×3 card a month for the whole club (the middle's free) that fills in by itself from check-ins.
                First line +5 kernels, the full card +15.</p>
              {group.bingo?.enabled && (<>
                <SwitchRow label="Count Letterboxd diaries" checked={!!group.bingo?.home} onChange={set("bingo_home")}
                           hint="Films members log that month fill the film squares, for those who've connected Letterboxd. A line that needs one is +3, the card +10." />
                {postRow("Post each month's card", "On the 1st, a picture of the new card; Ask first can reshuffle it before it goes up.",
                         "bingo_card_post", group.bingo?.card_post)}
                {postRow("Post wins", "“Ana got bingo”, with a picture of the card. Not for members who said Never to it in their settings.",
                         "bingo_wins_post", group.bingo?.wins_post, NEVER_ALWAYS)}
              </>)}
            </Panel>

            <Panel as="div" className="game-setting" title="Quiz games">
              <p className="ui-hint">Each its own switch; up to 5 kernels a day from each.</p>
              {QUIZ_GAMES.map(q => (
                <SwitchRow key={q.key} label={q.label} hint={q.hint} checked={!!group.quizzes?.[q.key]}
                           onChange={v => run(() => update({ quizzes: { [q.key]: v } }))} />
              ))}
              {group.quizzes?.emoji && (<>
                <SwitchRow label="Puzzles need approval" checked={!!group.emoji_approval} onChange={set("emoji_approval")}
                           hint="Emoji plot's puzzles are written by AI. On: only the ones an organizer or admin says yes to come up here. The ones members suggest always wait for a yes. Whoever checks them sees the answers." />
                <EmojiPuzzles key={group.emoji_approval ? "on" : "off"} apiBase={apiBase} slug={group.slug} />
              </>)}
            </Panel>

            <Panel as="div" className="game-setting" title="Challenges"
                   aside={<Switch label="Challenges" checked={!!group.challenges?.enabled} onChange={set("challenges_enabled")} />}>
              <p className="ui-hint">Members challenge each other in the club's games: one game or a gauntlet, the same questions for
                everyone, kernels from each player into a pot for the winner. Uses the games that are on.</p>
              {group.challenges?.enabled && (<>
                <SettingRow stack label="Most a player can stake" hint="Each challenge's stake is the same for every player, from 0 up to this.">
                  <Segmented label="Most a player can stake" options={[0, 5, 10, 25, 50].map(n => ({ status: String(n), label: n ? `${n} 🍿` : "None" }))}
                             value={String(group.challenges?.max_stake ?? 10)} onChange={v => v != null && run(() => update({ challenge_max_stake: Number(v) }))} />
                </SettingRow>
                <SwitchRow label="Members can back a player" checked={group.challenges?.backing !== false} onChange={set("challenge_backing")}
                           hint="In challenges the club can see: 1–10 kernels on who'll win, until the first player finishes." />
              </>)}
            </Panel>

            <Panel as="div" className="game-setting" title="Screening notes"
                   aside={<Switch label="Screening notes" checked={!!group.notes?.enabled} onChange={set("notes_enabled")} />}>
              <p className="ui-hint">Members who checked in can tag the night: gorgeous print, sound trouble, packed house, great Q&amp;A…
                Shown on the screening, in the feed and on theatre pages (to members only). Nobody is sent anything.</p>
            </Panel>
          </div>
        </SettingsSection>

        {isAdmin && (
          <SettingsSection id="settings-admin" title="Admin">
            <SettingRow label="The site's look" hint="Every button, chip, badge, panel and setting the site is built from, on one page.">
              <Link className="btn btn-sm" to="/styleguide">Open the style guide</Link>
            </SettingRow>
            {group.is_home ? <SettingRow label="Delete this club" hint="This is the site's home club, so it stays." /> : (
              <SettingRow label="Delete this club" hint="Its comments, RSVPs, polls, games and kernels go with it. Members keep their accounts and their own lists. This can't be undone.">
                <button className="btn btn-sm btn-danger" onClick={deleteClub}>Delete club</button>
              </SettingRow>
            )}
          </SettingsSection>
        )}
      </div>
      <div className="ui-split-side sticky">
        <SectionMenu label="Settings sections" items={shown.map(sec => ({ id: sec.id, label: sec.label }))} />
      </div>
    </div>
  );
}
