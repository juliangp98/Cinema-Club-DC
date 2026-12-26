import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { ClubBadge, initialsOf } from "../ui/Avatar";
import PicturePicker, { sendPicture } from "../ui/PicturePicker";
import { send, useJson } from "../api";
import { CardState } from "../ui/Loading";
import PageHeader from "../ui/PageHeader";
import Panel from "../ui/Panel";
import TheatrePicker from "../ui/TheatrePicker";
import { useShell } from "../shell/AppShell";
import { DEFAULT_CITY } from "../places";
import { Segmented } from "../ui/TicketRow";
import { SavedBeside, SavedHere, SettingRow, SettingsGroup, SwitchRow } from "../ui/Settings";
import SettingsPage, { SettingsFront } from "../ui/SettingsPages";
import { CLUB_SETTINGS, settingsPage, settingsPath } from "../settingsPages";
import { count } from "../names";
import BotPosts, { postsNow } from "./BotPosts";
import ClubDiscord, { ClubAnswers, answersNow } from "./ClubDiscord";
import ClubGames, { gamesNow } from "./ClubGames";
import { postName, useGamePosts } from "./GamePostsWaiting";
import useClubSaves, { useTheatreSet } from "./useClubSaves";
import { askFirst } from "../ui/ask";

// A club's settings: a front with a row for each page, saying what it's set to now, and the pages (their names and
// addresses are in settingsPages.js). Organizers have all of them but About the club, which is admins' (the server
// checks the same split). Everything saves as you change it, and says so beside it. Members are on the Members tab.

export default function ClubSettings({ group, apiBase, isAdmin = true, onChanged, onDeleted }) {
  const base = `${apiBase}/api/groups/${group.slug}`;
  const { search, hash } = useLocation();
  const club = useClubSaves(group, base, onChanged);
  const pages = CLUB_SETTINGS.pages.filter(p => isAdmin || !p.admin);
  const page = settingsPage(CLUB_SETTINGS, search, hash);
  if (!page || !pages.includes(page)) return <Front group={group} apiBase={apiBase} base={base} pages={pages} isAdmin={isAdmin} />;
  const mine = { group, apiBase, base, isAdmin, club, onChanged, onDeleted };
  return (
    <SettingsPage key={page.key} set={CLUB_SETTINGS} page={page} pages={pages} intro={INTROS[page.key]}>
      <SavedBeside saves={club.saves}>
        {page.key === "about" ? <About {...mine} /> : page.key === "theatres" ? <Theatres {...mine} />
          : page.key === "games" ? <ClubGames {...mine} /> : page.key === "posts" ? <BotPosts {...mine} />
          : page.key === "answers" ? <ClubAnswers {...mine} /> : <ClubDiscord {...mine} />}
      </SavedBeside>
    </SettingsPage>
  );
}

const INTROS = {
  about: "How the club looks to everyone, and who can find it.",
  theatres: "The ones the club follows. Its calendar, Discover, digest and games go by these.",
};

// ─── The front ────────────────────────────────────────────────────────────────

function Front({ group, apiBase, base, pages, isAdmin }) {
  const { data: discord } = useJson(`${base}/discord`);
  const { data: bot } = useJson(`${base}/bot-posts`);
  const { posts } = useGamePosts(apiBase, group.slug);
  const shell = useShell();
  const server = discord?.server;
  const now = {
    about: `Name, picture${shell?.multiCity ? ", home city" : " and description"}. ${group.is_public ? "Anyone can find it" : "Not on the Clubs page"}${group.member_links === false ? ". Members can't invite" : ""}`,
    theatres: `${(group.theatres || []).length} followed. ${group.notes?.enabled ? "Members can leave notes on a night" : "No notes on a night"}`,
    games: gamesNow(group),
    posts: postsNow(group, bot),
    answers: answersNow(group, discord),
    server: server ? `${server.name || "Your server"}, posting in #${server.channel || "its channel"}${server.missing?.length ? ". It's missing something there" : ""}`
      : group.discord ? "The site's own server" : "Not connected",
  };
  const waiting = posts?.waiting || [], puzzles = posts?.puzzles || 0;
  return (
    <div className="club-settings">
      <PageHeader title={CLUB_SETTINGS.label} />
      {(waiting.length > 0 || puzzles > 0) && (
        <Panel tone="gold" className="set-wait" title="Waiting for you">
          <ul>
            {waiting.map(p => <li key={p.id}><Link className="btn btn-sm" to={settingsPath(CLUB_SETTINGS, "posts", "game-posts")}>{postName(p)}: OK it</Link></li>)}
            {puzzles > 0 && <li><Link className="btn btn-sm" to={settingsPath(CLUB_SETTINGS, "games", "emoji-puzzles")}>{count(puzzles, "emoji puzzle")} to check</Link></li>}
          </ul>
        </Panel>
      )}
      <SettingsFront set={CLUB_SETTINGS} items={pages.map(page => ({ page, now: now[page.key] }))} />
      <p className="ui-hint set-note">{isAdmin ? <>Roles, invites and requests are on the <Link to="/club?tab=members">Members</Link> tab.</>
        : <>Whoever's asking to join is on the <Link to="/club?tab=members">Members</Link> tab. The club's name, picture and city are for admins.</>}</p>
    </div>
  );
}

// ─── About the club (admins) ──────────────────────────────────────────────────

function About({ group, base, club, onChanged, onDeleted }) {
  const shell = useShell();
  const { run, update, set } = club;
  const [name, setName] = useState(group.name || "");
  const [description, setDescription] = useState(group.description || "");
  const [shortName, setShortName] = useState(group.short_name || "");
  useEffect(() => {
    setName(group.name || "");
    setDescription(group.description || "");
    setShortName(group.short_name || "");
    // Only for another club: saving one setting mustn't undo what you're typing in the next.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [group.id]);
  const onEnter = e => e.key === "Enter" && e.currentTarget.blur();

  async function deleteClub() {
    if (!(await askFirst(`Delete “${group.name}”?`, { yes: "Delete the club", danger: true,
      detail: "Everything in it goes for good: comments, RSVPs, polls, games and everyone's kernels here." }))) return;
    await run(async () => {
      await send(base, "DELETE");
      onDeleted?.();
    });
  }

  return (
    <>
      <SettingsGroup title="How it looks">
        <SettingRow stack label="Picture" hint="A photo or an emoji.">
          <PicturePicker preview={<ClubBadge group={group} size={64} />}
                         onUpload={file => run(async () => onChanged?.(await sendPicture(`${base}/picture`, file)))}
                         onEmoji={emoji => run(() => update({ emoji }))}
                         onClear={(group.photo_url || group.emoji) ? () => run(() => update({ emoji: "", photo: null })) : null}
                         clearLabel="Remove picture" />
        </SettingRow>
        <SettingRow label="Name" hint="Saved when you leave the box. The club's address stays the same.">
          <input id="club-name" className="share-input settings-name" value={name} maxLength={100} aria-label="Club name"
                 onChange={e => setName(e.target.value)} onKeyDown={onEnter}
                 onBlur={() => name.trim() && name.trim() !== group.name && run(() => update({ name: name.trim() }))} />
        </SettingRow>
        <SettingRow label="Short name" hint={`For the top bar on a tablet, where the full name doesn't fit. Phones show the picture. Blank: ${initialsOf(group.name)}.`}>
          <input id="club-short" className="share-input settings-short" value={shortName} maxLength={12} aria-label="Short name"
                 placeholder={initialsOf(group.name)} onChange={e => setShortName(e.target.value)} onKeyDown={onEnter}
                 onBlur={() => shortName.trim() !== (group.short_name || "") && run(() => update({ short_name: shortName.trim() }))} />
        </SettingRow>
        <SettingRow stack label={<label htmlFor="club-desc">Description</label>} hint="On the Clubs page, the Club page and /club in Discord. Saved when you leave the box.">
          <textarea id="club-desc" className="share-input" rows={2} maxLength={500} value={description}
                    onChange={e => setDescription(e.target.value)}
                    onBlur={() => description.trim() !== (group.description || "") && run(() => update({ description: description.trim() }))} />
        </SettingRow>
      </SettingsGroup>
      <SettingsGroup title="Who can join">
        <SwitchRow label="Anyone can find it" checked={!!group.is_public} onChange={set("is_public")}
                   hint={group.is_public ? "It's on the Clubs page, and anyone signed in can ask to join. Nobody's in until somebody who runs the club says yes."
                     : "It isn't on the Clubs page. People come in with a member's link, or an admin's invite."} />
        <SwitchRow label="Members can invite people" checked={group.member_links !== false} onChange={set("member_links")}
                   hint={group.member_links !== false ? "Each member has a link of their own to send a friend, who can ask to join with it. Nobody's in until an organizer or admin says yes."
                     : "Members' links don't work. Turned on again, the same ones do."} />
        <SwitchRow label="Links work for guests" id="club-guest-links" checked={group.guest_links !== false} onChange={set("guest_links")}
                   hint={group.guest_links !== false ? "Somebody sent a link to a poll or a challenge can take part with just a name. They see that one thing and nothing else of the club's."
                     : "Links to polls and challenges only open for members, and guests who came by one can't go on."} />
      </SettingsGroup>
      {shell?.multiCity && (
        <SettingsGroup title="Where it is">
          <SettingRow stack label="Home city" id="club-settings-city"
                      hint="Its clock (the digest, trivia, the week) and the theatres it shows first. Theatres it follows elsewhere stay.">
            <Segmented label="Home city" value={group.city || shell?.city || DEFAULT_CITY} onChange={v => v && run(() => update({ city: v }))}
                       options={(shell?.cities || []).map(c => ({ status: c.slug, label: c.short }))} />
          </SettingRow>
        </SettingsGroup>
      )}
      <div id="settings-admin">
        <SettingsGroup title="The rest">
          <SettingRow label="The site's look" hint="Every button, chip, badge, panel and setting the site is built from, on one page.">
            <Link className="btn btn-sm" to="/styleguide">Open the style guide</Link>
          </SettingRow>
          {group.is_home ? <SettingRow label="Delete this club" hint="This is the site's home club, so it stays." /> : (
            <SettingRow label="Delete this club" hint="Its comments, RSVPs, polls, games and kernels go with it. Members keep their accounts and their own lists. This can't be undone.">
              <button className="btn btn-sm btn-danger" onClick={deleteClub}>Delete club</button>
            </SettingRow>
          )}
        </SettingsGroup>
      </div>
    </>
  );
}

// ─── Theatres ─────────────────────────────────────────────────────────────────

function Theatres({ group, apiBase, club }) {
  const shell = useShell();
  const { data: all, error, reload } = useJson(`${apiBase}/api/theatres`);
  const [followed, flip] = useTheatreSet(group, "theatres", club);
  return (
    <>
      {!all && error && <CardState what="the theatres" error={error} onRetry={reload} />}
      {all?.length > 0 && (
        <SavedHere>
          <TheatrePicker theatres={all} home={group.city || shell?.city || DEFAULT_CITY} cities={shell?.cities || []} label="Followed theatres"
                         isOn={slug => followed.has(slug)} onToggle={slug => (followed.size > 1 || !followed.has(slug)) && flip(slug)} />
          <p className="ui-hint set-note">There's always at least one.</p>
        </SavedHere>
      )}
      <SettingsGroup title="After a screening">
        <SwitchRow label="Screening notes" checked={!!group.notes?.enabled} onChange={club.set("notes_enabled")}
                   hint="Members who checked in can say how it was: gorgeous print, sound trouble, packed house. It's on the screening, in the feed and on the theatre's page, for members only." />
      </SettingsGroup>
    </>
  );
}
