import { useState } from "react";
import { send } from "../api";
import ActionError, { useAction } from "../ui/ActionError";
import { SettingRow } from "../ui/Settings";
import Sheet, { SheetTitle } from "../ui/Sheet";
import useWhereWhen from "./WhereWhen";

// Where and when you saw a film on your list (the same as "Fix this film" in
// Discord). One the bot took from what you typed or photographed can also have been
// another film. `onDone(film, off)`: saved; `off` when it's one you didn't see.
export default function FixFilm({ film, apiBase, onClose, onDone }) {
  const url = `${apiBase}/api/stubs/${film.stub_id}`;
  const { d, fields, ready, answer } = useWhereWhen({ film, url: day => `${url}?day=${day}` });
  const [title, setTitle] = useState(null);                // typing another film's name
  const [busy, setBusy] = useState(false);
  const [error, run] = useAction();

  async function save(what, off = false) {
    setBusy(true);
    const ok = await run(() => send(url, "PUT", what), "Couldn't save that. Try again.");
    setBusy(false);
    if (ok) onDone(film, off);
  }

  return (
    <Sheet label={`Fix ${film.title}`} onClose={onClose} className="share-sheet">
      <div className="share-sheet-body">
        <SheetTitle>{film.title}</SheetTitle>
        {title !== null ? (
          <SettingRow stack label="Which film was it?" hint="Add the year in brackets if there's more than one: Solaris (1972).">
            <input className="share-input settings-name" value={title} maxLength={200} aria-label="Which film it was" placeholder="Its title" autoFocus
                   onChange={e => setTitle(e.target.value)} />
          </SettingRow>
        ) : fields}
        <ActionError>{error}</ActionError>
        {title !== null ? (
        <div className="share-sheet-foot">
          <button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={() => setTitle(null)}>Back</button>
          <button type="button" className="btn btn-sm btn-primary" disabled={busy || !title.trim()} onClick={() => save({ title: title.trim() })}>
            {busy ? "Saving…" : "Save"}
          </button>
        </div>
        ) : (
        <div className="share-sheet-foot">
          <button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={() => save({ where: "off" }, true)}>I didn't see this</button>
          {d?.can_rename && <button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={() => setTitle("")}>Another film</button>}
          <button type="button" className="btn btn-sm btn-primary" disabled={busy || !ready} onClick={() => save(answer)}>
            {busy ? "Saving…" : "Save"}
          </button>
        </div>
        )}
      </div>
    </Sheet>
  );
}
