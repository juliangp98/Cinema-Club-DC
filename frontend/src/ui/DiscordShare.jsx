import { useState, useEffect } from "react";
import { Link } from "react-router-dom";
import ActionError from "./ActionError";
import Sheet, { SheetTitle } from "./Sheet";
import { dayDateAt } from "../dates";
import { send } from "../api";
import Prompt from "./Prompt";
import StatStub from "./StatStub";
import { popUp } from "./motion";

// Choosing what goes to the club's Discord (R3d). Nothing posts to the club's Discord
// unless you share it; shared posts stay in step with the site and never
// @-ping anyone. Only screenings and polls in the Discord server's group
// carry a `discord` block, so everything here hides itself elsewhere.

const call = (apiBase, path, method = "GET", body) => send(`${apiBase}${path}`, method, body);

export const shareToDiscord = (apiBase, body) => call(apiBase, "/api/discord/shares", "POST", body);
export const unshareFromDiscord = (apiBase, id, showtimeId) =>
  call(apiBase, `/api/discord/shares/${id}${showtimeId ? `?showtime_id=${showtimeId}` : ""}`, "DELETE");
export const postNow = (apiBase, id) => call(apiBase, `/api/discord/shares/${id}/now`, "POST");
export const setSharePrefs = (apiBase, prefs) => call(apiBase, "/api/discord/prefs", "PUT", prefs);

const at = dayDateAt;
// Scheduled for later (beyond the minute an RSVP waits to batch).
export const isScheduled = p => p?.status === "pending" && new Date(p.post_at) - Date.now() > 2 * 60 * 1000;

// <input type="datetime-local"> value for a Date, in local time.
function localInput(d) {
  const pad = n => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

// Now, or later at a time you pick. value: { when: "now" | "later" | "none", at }
export function ShareWhen({ value, onChange, allowNone = false, noneLabel = "Not yet" }) {
  const defaultAt = () => {
    const d = new Date(Date.now() + 60 * 60 * 1000);
    d.setMinutes(0, 0, 0);
    return localInput(d);
  };
  const opts = [["now", "Now"], ["later", "Later"], ...(allowNone ? [["none", noneLabel]] : [])];
  return (
    <div className="share-when">
      <div className="seg" role="group" aria-label="When to post">
        {opts.map(([k, label]) => (
          <button key={k} type="button" className={`seg-btn${value.when === k ? " on" : ""}`} aria-pressed={value.when === k}
                  onClick={() => onChange({ when: k, at: k === "later" ? (value.at || defaultAt()) : value.at })}>
            {label}
          </button>
        ))}
      </div>
      {value.when === "later" && (
        <input type="datetime-local" className="share-when-at" value={value.at || ""} min={localInput(new Date())}
               onChange={e => onChange({ ...value, at: e.target.value })} aria-label="Post at" />
      )}
    </div>
  );
}

// "Who's in?": post an invite card for a screening, now or later, with a note.
function InviteSheet({ showtime, apiBase, groupId, onClose, onDone }) {
  const [note, setNote] = useState("");
  const [when, setWhen] = useState({ when: "now" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function postInvite() {
    setBusy(true);
    setError("");
    try {
      onDone(await shareToDiscord(apiBase, {
        kind: "invite", group_id: groupId, showtime_id: showtime.id, note,
        post_at: when.when === "later" ? when.at : undefined,
      }));
      onClose();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Sheet label="Ask who's in" onClose={onClose} className="share-sheet">
      <div className="share-sheet-body">
        <SheetTitle>Who's in?</SheetTitle>
        <p className="share-sheet-lead">
          Posts a card for <strong>{showtime.movie?.title}</strong> in the club's Discord with Going and Maybe buttons. Its list
          stays current as people answer, here or there. Nobody gets pinged.
        </p>
        <label className="share-label" htmlFor="invite-note">Add a note (optional)</label>
        <input id="invite-note" className="share-input" maxLength={200} value={note} placeholder="Drinks after?"
               onChange={e => setNote(e.target.value)} />
        <span className="share-label">When</span>
        <ShareWhen value={when} onChange={setWhen} />
        <ActionError>{error}</ActionError>
        <div className="share-sheet-foot">
          <button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button>
          <button type="button" className="btn btn-primary" onClick={postInvite} disabled={busy || (when.when === "later" && !when.at)}>
            {busy ? "Posting…" : when.when === "later" ? "Schedule" : "Post in Discord"}
          </button>
        </div>
      </div>
    </Sheet>
  );
}

// One thing by itself: Share, then a look at what goes up (`children`), which can be less than your own page
// says. Once it's up, where it is. `body`: what's shared (POST /api/discord/shares); `text`: what it is, in words;
// `button`: what the button says, if it isn't one of a list's; `again`: there's more on it now than when it went up.
function ShareOne({ text, body, up, again = false, button, apiBase, groupId, me, children }) {
  const [post, setPost] = useState(up);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => setPost(up), [up]);
  const old = again && post === up, there = post && !old, by = post && (post.by.id === me ? "You" : post.by.name);
  const run = async (fn) => {
    setBusy(true);
    setError("");
    try { await fn(); setOpen(false); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  const share = () => run(async () => {
    setPost(await shareToDiscord(apiBase, { ...body, group_id: groupId }));
    popUp("On its way to Discord.");
  });
  const remove = () => run(async () => { await unshareFromDiscord(apiBase, post.id); setPost(null); });
  return (
    <>
      <button type="button" className={`btn${button ? "" : " btn-sm"}${there ? " selected" : ""}`} aria-label={button ? undefined : `${there ? "Shared" : "Share"}: ${text}`} onClick={() => setOpen(true)}>
        {there ? (button ? "In Discord" : "Shared") : button || "Share"}
      </button>
      {open && (
        <Sheet label="Share this" onClose={() => setOpen(false)} className="share-sheet">
          <div className="share-sheet-body">
            <SheetTitle>{there ? "In Discord" : "Share this"}</SheetTitle>
            {children}
            <p className="share-sheet-lead">
              {post && <PostState post={post} label={`${by} posted ${old ? "an earlier one" : "it"}`} />}
              {old && ". "}
              {!there && `${old ? "This one goes" : "Goes"} in your club's Discord channel with your name under it. Nobody gets pinged.`}
            </p>
            <ActionError>{error}</ActionError>
            <div className="share-sheet-foot">
              <button type="button" className="btn btn-ghost" onClick={() => setOpen(false)}>{there ? "Close" : "Cancel"}</button>
              {post && post.by.id === me && <button type="button" className="btn" onClick={remove} disabled={busy}>Take it down</button>}
              {!there && <button type="button" className="btn btn-primary" onClick={share} disabled={busy}>{busy ? "Posting…" : "Post in Discord"}</button>}
            </div>
          </div>
        </Sheet>
      )}
    </>
  );
}

// A stat (StatStub's `action`): stat.share is what goes up, from the server; without it there's no button.
export function StatShare({ stat, ...rest }) {
  return stat.share ? (
    <ShareOne text={stat.text} body={{ kind: "stat", stat: stat.name }} up={stat.post} {...rest}><StatStub as="div" stat={stat.share} /></ShareOne>
  ) : null;
}

// Your bingo card for the month: the same picture Discord gets, with only films the channel has heard about.
export function BingoShare({ card, me, apiBase, groupId }) {
  return card.share ? (
    <ShareOne text={`your bingo card for ${card.month_label}`} button="Post to Discord" body={{ kind: "bingo" }} up={card.share.post} me={me} apiBase={apiBase} groupId={groupId}>
      <img className="share-picture" src={`${apiBase}${card.share.picture}`} width="944" height="530"
           alt={`Your bingo card as the channel sees it: ${card.filled} of 8 squares filled`} />
    </ShareOne>
  ) : null;
}

// Your month, or year, on a card (`recap`, from the server): what goes up is what your club can see of it, so that's the picture here.
export function RecapShare({ recap: { period, share }, me, apiBase, groupId }) {
  const what = `your ${period.length === 4 ? "year" : "month"}`;
  return (
    <ShareOne text={what} button="Post to Discord" body={{ kind: "recap", period }} up={share.post} again={share.again} me={me} apiBase={apiBase} groupId={groupId}>
      <img className="share-picture" src={`${apiBase}/api/users/${me}/recap.png?group_id=${groupId}&period=${period}&goes=1`} width="1080" height="1350"
           alt={[share.says, ...share.lines.map(([label, which]) => `${label}: ${which}.`)].join(" ")} />
    </ShareOne>
  );
}

// A post's state, compactly: "Posting shortly", "Scheduled for …", "In Discord".
function PostState({ post, label }) {
  if (post.status === "posted") {
    return post.jump_url
      ? <a className="share-state" href={post.jump_url} target="_blank" rel="noreferrer">{label} in Discord</a>
      : <span className="share-state">{label} in Discord</span>;
  }
  return <span className="share-state">{isScheduled(post) ? `${label} · scheduled for ${at(post.post_at)}` : `${label} · posting shortly`}</span>;
}

// Under a ticket's RSVP: the "share in Discord?" prompt, your share's state,
// and "Who's in?". `discord` comes with the screening (null = not the Discord group).
export function TicketDiscord({ showtime: s, apiBase, groupId }) {
  const [d, setD] = useState(s.discord);
  const [inviting, setInviting] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => { setD(s.discord); setError(""); }, [s.discord]);
  if (!d || !groupId) return null;

  const rsvpd = s.user_rsvp === "going" || s.user_rsvp === "maybe";
  const run = async (fn) => {
    setError("");
    try { await fn(); } catch (e) { setError(e.message); }
  };
  const share = (remember = false) => run(async () => {
    const post = await shareToDiscord(apiBase, { kind: "rsvp", group_id: groupId, showtime_id: s.id, remember });
    setD(prev => ({ ...prev, prompt: false, my_share: post }));
  });
  const notNow = (remember = false) => run(async () => {
    if (remember) await setSharePrefs(apiBase, { rsvp: "never" });
    setD(prev => ({ ...prev, prompt: false }));
  });
  const undo = () => run(async () => {
    await unshareFromDiscord(apiBase, d.my_share.id, s.id);
    setD(prev => ({ ...prev, my_share: null }));
  });
  const invite = d.invite;

  return (
    <div className="ticket-discord">
      {d.prompt && rsvpd && !d.my_share ? (
        <Prompt question="Share your RSVP in Discord?" label="Share in Discord" onClose={() => notNow(false)}
                actions={<>
                  <button type="button" className="btn btn-sm btn-primary" onClick={() => share(false)}>Share</button>
                  <button type="button" className="btn btn-sm" onClick={() => notNow(false)}>Not now</button>
                </>}>
          <p className="ui-hint">
            <button type="button" className="linkish" onClick={() => share(true)}>Always share</button>
            {" · "}
            <button type="button" className="linkish" onClick={() => notNow(true)}>Never ask</button>
            {" · "}<Link to="/me?tab=settings&page=privacy#profile-sharing">Settings</Link>
          </p>
        </Prompt>
      ) : d.my_share ? (
        <div className="share-row">
          <PostState post={d.my_share} label="Your RSVP" />
          <button type="button" className="share-link" onClick={undo}>{d.my_share.status === "posted" ? "Remove" : "Undo"}</button>
        </div>
      ) : rsvpd ? (
        <div className="share-row">
          <button type="button" className="share-link" onClick={() => share(false)}>Share your RSVP in Discord</button>
        </div>
      ) : null}

      <div className="share-row">
        {invite ? (
          <>
            <PostState post={invite} label={`${invite.by.name}'s “Who's in?”`} />
            {invite.status === "pending" && isScheduled(invite) && (
              <button type="button" className="share-link"
                      onClick={() => run(async () => { const p = await postNow(apiBase, invite.id); setD(prev => ({ ...prev, invite: p })); })}>
                Post now
              </button>
            )}
            <button type="button" className="share-link"
                    onClick={() => run(async () => { await unshareFromDiscord(apiBase, invite.id); setD(prev => ({ ...prev, invite: null })); })}>
              {invite.status === "posted" ? "Remove" : "Cancel"}
            </button>
          </>
        ) : (
          <button type="button" className="share-link" onClick={() => setInviting(true)}>Ask who's in on Discord…</button>
        )}
      </div>
      <ActionError>{error}</ActionError>
      {inviting && (
        <InviteSheet showtime={s} apiBase={apiBase} groupId={groupId} onClose={() => setInviting(false)}
                     onDone={post => setD(prev => ({ ...prev, invite: post }))} />
      )}
    </div>
  );
}

// After adding a film to your watchlist (when your watchlist choice is "Ask"):
// may the weekly Discord digest mention you when it's playing? Only offered to
// members in the club's server.
export function WatchDiscordPrompt({ apiBase, movieId, onDone }) {
  const [error, setError] = useState("");
  const answer = async (share, remember = false) => {
    setError("");
    try {
      onDone?.(await call(apiBase, `/api/watchlist/${movieId}/discord`, "PUT", { share, remember }));
    } catch (e) {
      setError(e.message);
    }
  };
  return (
    <Prompt question="Mention you in the Discord digest when it's playing?" label="Mention you in Discord"
            onClose={() => onDone?.()}
            actions={<>
              <button type="button" className="btn btn-sm btn-primary" onClick={() => answer(true)}>Yes</button>
              <button type="button" className="btn btn-sm" onClick={() => answer(false)}>No</button>
            </>}>
      <p className="ui-hint">
        <button type="button" className="linkish" onClick={() => answer(true, true)}>Always</button>
        {" · "}
        <button type="button" className="linkish" onClick={() => answer(false, true)}>Never ask</button>
        {" · "}<Link to="/me?tab=settings&page=privacy#profile-sharing">Settings</Link>
      </p>
      <ActionError>{error}</ActionError>
    </Prompt>
  );
}

// A poll's Discord posts, for group admins: the announcement (now or later)
// and, once scored, the results. Each can be posted, rescheduled or taken down.
export function PollDiscord({ poll, apiBase, onChange }) {
  const [when, setWhen] = useState({ when: "now" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const { announce, results } = poll.discord;
  const run = async (fn) => {
    setBusy(true);
    setError("");
    try { await fn(); onChange?.(); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  const share = (kind, postAt) => run(() => shareToDiscord(apiBase, {
    kind, group_id: poll.group_id, poll_id: poll.id, post_at: postAt,
  }));

  return (
    <section className="poll-discord" aria-label="Discord">
      <div className="poll-discord-row">
        <span className="poll-discord-label">Announcement</span>
        {announce ? (
          <>
            <PostState post={announce} label="Announced" />
            {isScheduled(announce) && (
              <button type="button" className="share-link" disabled={busy} onClick={() => run(() => postNow(apiBase, announce.id))}>Post now</button>
            )}
            <button type="button" className="share-link" disabled={busy}
                    onClick={() => run(() => unshareFromDiscord(apiBase, announce.id))}>
              {announce.status === "posted" ? "Remove from Discord" : "Cancel"}
            </button>
          </>
        ) : (
          <>
            <ShareWhen value={when} onChange={setWhen} />
            <button type="button" className="btn btn-sm btn-primary" disabled={busy || (when.when === "later" && !when.at)}
                    onClick={() => share("poll", when.when === "later" ? when.at : undefined)}>
              {when.when === "later" ? "Schedule" : "Announce in Discord"}
            </button>
          </>
        )}
      </div>
      {poll.status === "scored" && (
        <div className={`poll-discord-row${results ? "" : " nudge"}`}>
          <span className="poll-discord-label">Results</span>
          {results ? (
            <>
              <PostState post={results} label="Results" />
              <button type="button" className="share-link" disabled={busy}
                      onClick={() => run(() => unshareFromDiscord(apiBase, results.id))}>
                {results.status === "posted" ? "Remove from Discord" : "Cancel"}
              </button>
            </>
          ) : (
            <>
              <span className="share-state">Results are in, not posted yet.</span>
              <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={() => share("poll_results")}>
                Post results in Discord
              </button>
            </>
          )}
        </div>
      )}
      <ActionError>{error}</ActionError>
    </section>
  );
}
