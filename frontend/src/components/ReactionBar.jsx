import { useEffect, useRef, useState } from "react";
import { send } from "../api";
import ActionError, { useAction } from "../ui/ActionError";
import CINEMA_EMOJIS from "../reactions.json";

// Club mode: who reacted. Public mode (groupId null): anonymous totals (shown
// from 3 up) plus your own; `beforeReact` makes a guest profile if needed.
// readOnly (read-only club members, R5c): see reactions, can't add any.
export default function ReactionBar({ reactions, showtimeId, groupId, apiBase, onUpdate, beforeReact, readOnly = false }) {
  const [showPicker, setShowPicker] = useState(false);
  const [error, run] = useAction();
  const addRef = useRef(null);

  // Escape closes the picker, not the sheet around it.
  useEffect(() => {
    if (!showPicker) return undefined;
    const onKey = e => {
      if (e.key !== "Escape" || e.defaultPrevented) return;
      e.preventDefault();
      setShowPicker(false);
      addRef.current?.focus();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [showPicker]);

  async function toggleReaction(emoji) {
    if (readOnly) return;
    const d = await run(async () => {
      await beforeReact?.();
      return send(`${apiBase}/api/reactions`, "POST", { showtime_id: showtimeId, group_id: groupId, emoji });
    }, "Couldn't save your reaction. Try again.");
    if (d) onUpdate(d);
    setShowPicker(false);
  }

  // Convert reactions object to sorted array
  const reactionList = Object.entries(reactions || {})
    .map(([emoji, data]) => ({ emoji, ...data }))
    .filter(r => r.count > 0 || r.user_reacted)
    .sort((a, b) => (b.count || 0) - (a.count || 0));

  return (
    <div className="reaction-bar">
      <div className="reaction-row">
        {reactionList.map(r => (
          <button
            key={r.emoji}
            type="button"
            aria-pressed={!!r.user_reacted}
            aria-label={`React ${r.emoji}${r.count ? `, ${r.count} so far` : ""}`}
            className={`reaction-pill${r.user_reacted ? " active" : ""}`}
            onClick={() => toggleReaction(r.emoji)}
            title={r.users.length ? r.users.map(u => u.name).join(", ") : r.count ? `${r.count} people` : "You"}
          >
            <span className="reaction-emoji">{r.emoji}</span>
            {r.count > 0 && <span className="reaction-count">{r.count}</span>}
          </button>
        ))}
        {!readOnly && (<button
          ref={addRef}
          type="button"
          className="reaction-add-btn"
          onClick={() => setShowPicker(!showPicker)}
          title="Add reaction"
          aria-label="Add a reaction"
          aria-expanded={showPicker}
        >
          +
        </button>)}
      </div>

      {showPicker && (
        <div className="reaction-picker">
          {CINEMA_EMOJIS.map(emoji => (
            <button
              key={emoji}
              type="button"
              aria-label={`React ${emoji}`}
              aria-pressed={!!reactions?.[emoji]?.user_reacted}
              className="reaction-picker-item"
              onClick={() => toggleReaction(emoji)}
            >
              {emoji}
            </button>
          ))}
        </div>
      )}
      <ActionError>{error}</ActionError>
    </div>
  );
}
