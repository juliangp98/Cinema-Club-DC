import { useState } from "react";
import { dayDate, shortTime } from "../dates";
import { send, useEditable } from "../api";
import ActionError, { useAction } from "../ui/ActionError";
import { CardState } from "../ui/Loading";
import Select from "../ui/Select";
import { SettingRow } from "../ui/Settings";

const NOT_THERE = "";

// Films in your Letterboxd diary that were playing at your theatres the day you
// logged them: which did you see there? Filled in when only one theatre had it;
// nothing counts until you save. Ones you say no to aren't asked about again.
export default function TheatreGuesses({ apiBase, onSaved }) {
  const url = `${apiBase}/api/me/letterboxd/theatre`;
  const [d, , lost, reload] = useEditable(url);
  const [picked, setPicked] = useState({});            // { [film's id]: a screening's id, or NOT_THERE }
  const [busy, setBusy] = useState(false);
  const [error, run] = useAction();
  if (!d) return <CardState what="your diary" error={lost} onRetry={reload} />;
  const chosen = g => picked[g.id] ?? (g.pick ? String(g.pick) : NOT_THERE);

  async function save() {
    setBusy(true);
    const seen = Object.fromEntries(d.items.map(g => [g.id, chosen(g)]).filter(([, sid]) => sid).map(([id, sid]) => [id, Number(sid)]));
    const now = await run(() => send(url, "POST", { seen, asked: d.items.map(g => g.id) }), "Couldn't save that. Try again.");
    setBusy(false);
    if (now) onSaved(now);
  }

  return (
    <div className="ui-nested">
      {d.items.map(g => (
        <SettingRow key={g.id} label={g.title} hint={`You logged it ${dayDate(`${g.watched_on}T12:00`)}`}>
          <Select size="sm" label={`Where you saw ${g.title}`} value={chosen(g)} onChange={v => setPicked(p => ({ ...p, [g.id]: v }))}
                  options={[{ value: NOT_THERE, label: "Not at a theatre" },
                            ...g.options.map(o => ({ value: String(o.showtime_id), label: `${o.theatre}, ${shortTime(o.start_time)}` }))]} />
        </SettingRow>
      ))}
      <ActionError>{error}</ActionError>
      <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={save}>{busy ? "Saving…" : "Save"}</button>
    </div>
  );
}
