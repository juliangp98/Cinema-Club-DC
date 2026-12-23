import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { numericDay } from "../dates";
import { getJson, send } from "../api";
import ActionError, { useAction } from "../ui/ActionError";
import Panel from "../ui/Panel";
import { stars } from "../ui/stars";
import { ASK_ALWAYS_NEVER, Segmented } from "../ui/TicketRow";
import { ScreeningRow } from "./listParts";

const formatDay = numericDay;

// "Did you make it?" — screenings you RSVP'd going to that ended a couple of
// hours ago (within the past week). Answering "Went" offers a jump into that
// screening's discussion. The same question reaches Discord members by DM.
// `onAnswer` throws when it didn't save.
export default function AttendancePrompt({ apiBase, refreshKey, onAnswer, onOpenShowtime }) {
  const [items, setItems] = useState([]);
  const [logged, setLogged] = useState(null);   // the screening just marked "went"
  const [hidden, setHidden] = useState(false);
  const [diaryChoice, setDiaryChoice] = useState(null);   // just changed here
  const [error, run] = useAction();

  useEffect(() => {
    getJson(`${apiBase}/api/attendance/pending`, { cache: false })
      .then(setItems)
      .catch(() => setItems([]));
  }, [apiBase, refreshKey]);

  async function answer(item, status) {
    if (!(await run(() => onAnswer(item.showtime_id, status), "Couldn't save that. Try again."))) return;
    setItems(prev => prev.filter(i => i.showtime_id !== item.showtime_id));
    setLogged(status === "went" ? item : null);
  }

  if (hidden || (!items.length && !logged)) return null;
  return (
    <Panel tone="go" className="attendance-prompt" aria-label="Did you make it?" title="🎬 Did you make it?" kicker
           aside={<button className="attendance-prompt-close" onClick={() => setHidden(true)} aria-label="Hide for now">&times;</button>}>
      {logged && (
        <div className="attendance-prompt-done" role="status">
          <ScreeningRow key={logged.showtime_id} as="div" item={logged} fresh onOpen={onOpenShowtime} />
          <p className="ui-hint">It's in <Link to="/me?tab=stubs">your stubs</Link>.{" "}
            <button className="attendance-link" onClick={() => onOpenShowtime(logged.showtime_id)}>
              Share your take in the discussion →
            </button>
          </p>
        </div>
      )}
      {items.map(item => (
        <div key={item.showtime_id} className="attendance-item">
          <span className="attendance-item-text">
            <strong>{item.title}</strong> · {formatDay(item.start_time)} · {item.theatre}
            {item.format_label ? ` · ${item.format_label}` : ""}
            {item.letterboxd && (
              <span className="attendance-diary">
                📓 In your Letterboxd diary{item.letterboxd.rating ? ` · ${stars(item.letterboxd.rating)}` : ""}
              </span>
            )}
          </span>
          <div className="attendance-item-actions">
            <button className="btn btn-sm att-opt-went" onClick={() => answer(item, "went")}>Went</button>
            <button className="btn btn-sm att-opt-missed" onClick={() => answer(item, "missed")}>Didn't go</button>
          </div>
        </div>
      ))}
      {(items.some(i => i.letterboxd) || diaryChoice) && (
        <div className="attendance-diary-choice">
          <span>Check me in from my Letterboxd diary:</span>
          <Segmented label="Check me in from my Letterboxd diary" value={diaryChoice || "ask"}
                     options={ASK_ALWAYS_NEVER}
                     onChange={v => {
                       if (!v) return;
                       run(async () => {
                         await send(`${apiBase}/api/me/letterboxd`, "PUT", { checkin: v });
                         setDiaryChoice(v);
                       }, "Couldn't save that. Try again.");
                     }} />
        </div>
      )}
      <ActionError>{error}</ActionError>
    </Panel>
  );
}
