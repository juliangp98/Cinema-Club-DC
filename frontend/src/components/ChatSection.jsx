import { useState, useEffect, useRef } from "react";
import { useShell } from "../shell/AppShell";
import ActionError, { useAction } from "../ui/ActionError";
import { CardState } from "../ui/Loading";
import { shareToDiscord } from "../ui/DiscordShare";
import { Link } from "react-router-dom";
import { AvatarFace, initialsStyle } from "../ui/Avatar";
import PersonLink, { personPath } from "../ui/PersonLink";
import { ago } from "../dates";
import { getJson, send } from "../api";
import usePolling from "../usePolling";
import { askFirst } from "../ui/ask";

const timeAgo = ago;

// A cheap fingerprint, so a poll that changes nothing doesn't re-render (or scroll).
const signature = list => list.map(m => `${m.id}:${m.body.length}:${m.body.slice(-8)}`).join("|");

// "Ask" for comments remembers the last choice of the "also post in Discord" box.
const LAST_CHOICE = "cinemaclub_comment_to_discord";
function readLast() { try { return localStorage.getItem(LAST_CHOICE) !== "0"; } catch { return true; } }
function writeLast(on) { try { localStorage.setItem(LAST_CHOICE, on ? "1" : "0"); } catch { /* private mode */ } }

// `discord` (the screening's Discord block; absent outside the Discord
// server's group) turns on the Discord choices: with a thread, an "also post
// in the Discord thread" box; without one, "Start a Discord thread".
// `onLeave`: closes the sheet it's in when you go to someone's page.
export default function ChatSection({ showtimeId, groupId, apiBase, discordThreadUrl, discord, readOnly = false, onLeave }) {
  const shell = useShell();
  const pref = shell?.user?.share_prefs?.comment || "ask";
  const [threadUrl, setThreadUrl] = useState(discordThreadUrl);
  const [threadPending, setThreadPending] = useState(!!discord?.thread_pending);
  const [toDiscord, setToDiscord] = useState(() => (pref === "always" ? true : pref === "never" ? false : readLast()));
  const [threadError, setThreadError] = useState("");
  useEffect(() => { setThreadUrl(discordThreadUrl); }, [discordThreadUrl]);
  useEffect(() => { setThreadPending(!!discord?.thread_pending); }, [discord?.thread_pending]);
  const [messages, setMessages] = useState(null);       // null until they load
  const [lost, setLost] = useState(null);
  const [error, run] = useAction();
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const messagesEndRef = useRef(null);
  const lastSignature = useRef(null);

  // The whole (≤100) list each time, so edits and deletions made in the
  // screening's Discord thread show up too, not just new messages.
  async function fetchMessages() {
    const params = new URLSearchParams({ showtime_id: showtimeId });
    if (groupId) params.set("group_id", groupId);
    setLost(null);
    try {
      const data = await getJson(`${apiBase}/api/messages?${params}`, { cache: false });
      const sig = signature(data);
      if (sig !== lastSignature.current) {
        lastSignature.current = sig;
        setMessages(data);
      }
    } catch (e) { setLost(e); }              // what's already here stays
  }
  useEffect(() => {
    lastSignature.current = null;
    setMessages(null);
    fetchMessages();
  }, [showtimeId, groupId, apiBase]);
  usePolling(fetchMessages, 10000);

  // Keep the newest message in view by scrolling ONLY the messages container.
  // scrollIntoView would bubble up and scroll the whole drawer to the bottom
  // on open, hiding the title/poster — so scroll the container's own scrollTop.
  const didInitialScroll = useRef(false);
  useEffect(() => {
    const container = messagesEndRef.current?.parentElement;
    if (!container || !messages) return;
    // Skip the first populate so an opened drawer rests at the top.
    if (!didInitialScroll.current) {
      didInitialScroll.current = true;
      return;
    }
    container.scrollTop = container.scrollHeight;
  }, [messages]);

  async function handleSend(e) {
    e.preventDefault();
    const body = input.trim();
    if (!body) return;

    setSending(true);
    const msg = await run(() => send(`${apiBase}/api/messages`, "POST", {
      showtime_id: showtimeId, group_id: groupId, body, ...(discord ? { to_discord: !!threadUrl && toDiscord } : {}),
    }), "Couldn't send that. Try again.");
    setSending(false);
    if (!msg) return;                        // what you wrote is still in the box
    setMessages(prev => {
      const next = [...(prev || []), msg];
      lastSignature.current = signature(next);
      return next;
    });
    setInput("");
  }

  async function startThread() {
    setThreadError("");
    try {
      const r = await shareToDiscord(apiBase, { kind: "thread", group_id: groupId, showtime_id: showtimeId });
      if (r.thread_url) setThreadUrl(r.thread_url);
      else setThreadPending(true);
    } catch (e) {
      setThreadError(e.message);
    }
  }

  function chooseToDiscord(on) {
    setToDiscord(on);
    if (pref === "ask") writeLast(on);
  }

  async function handleDelete(m) {
    if (!(await askFirst(m.via_discord ? "Delete this comment here and in Discord?" : "Delete this comment?", { yes: "Delete", danger: true }))) return;
    if (!(await run(() => send(`${apiBase}/api/messages/${m.id}`, "DELETE"), "Couldn't delete that. Try again."))) return;
    setMessages(prev => {
      const next = prev.filter(x => x.id !== m.id);
      lastSignature.current = signature(next);
      return next;
    });
  }

  return (
    <div className="chat-section">
      {threadUrl ? (
        <a className="chat-discord-link" href={threadUrl} target="_blank" rel="noreferrer">
          💬 Also in Discord: this discussion has a thread in the club's Discord →
        </a>
      ) : discord && (
        <div className="chat-discord-start">
          {threadPending
            ? <span>Starting a Discord thread… the last comments will be copied in.</span>
            : <>
                <span>Comments stay on the site.</span>
                <button type="button" className="share-link" onClick={startThread}>Start a Discord thread</button>
              </>}
          <ActionError>{threadError}</ActionError>
        </div>
      )}
      <div className="chat-messages">
        {!messages && <CardState what="the discussion" error={lost} onRetry={fetchMessages} />}
        {messages?.length === 0 && (
          <div className="chat-empty">No messages yet. Start the conversation!</div>
        )}
        {messages?.map(m => (
          <div key={m.id} className="chat-bubble">
            <Link className="chat-avatar clickable" style={initialsStyle(m.user.avatar_color)}
                  to={personPath(m.user.id)} onClick={onLeave} aria-label={`${m.user.name}'s profile`}>
              <AvatarFace user={m.user} />
            </Link>
            <div className="chat-bubble-content">
              <div className="chat-bubble-header">
                <PersonLink user={m.user} className="chat-name" onClick={onLeave} />
                {m.via_discord && <span className="ui-badge discord" title="Posted in the Discord thread">via Discord</span>}
                <span className="chat-time">{timeAgo(m.created_at)}</span>
                {m.can_delete && (
                  <button type="button" className="chat-delete" onClick={() => handleDelete(m)}
                          aria-label="Delete comment" title="Delete">&times;</button>
                )}
              </div>
              <div className="chat-body">{m.body}</div>
            </div>
          </div>
        ))}
        <div ref={messagesEndRef} />
      </div>
      {readOnly ? (
        <p className="chat-readonly">You're read-only in this club, so you can follow the discussion but not post.</p>
      ) : (
      <form className="chat-input-row" onSubmit={handleSend}>
        <input
          className="chat-input"
          value={input}
          onChange={e => setInput(e.target.value)}
          placeholder="Type a message..."
          aria-label="Your message"
          maxLength={2000}
        />
        <button className="btn btn-sm btn-primary" type="submit" disabled={sending || !input.trim()}>
          Send
        </button>
      </form>
      )}
      <ActionError>{error}</ActionError>
      {discord && threadUrl && (
        <label className="chat-to-discord">
          <input type="checkbox" checked={toDiscord} onChange={e => chooseToDiscord(e.target.checked)} />
          Also post in the Discord thread
        </label>
      )}
    </div>
  );
}
