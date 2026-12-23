import { ago } from "../dates";

// What changed, newest first, each with Undo while it still can be: a club
// admin's changes to a member, as the admin sees them (Members → Edit) and as
// the member does (Settings → Account).
//   items: [{ id, text, detail, by, at, undone ("Undone by Ana"), can_undo }]
export default function ChangeList({ items, onUndo, busy }) {
  return (
    <ul className="ui-changes">
      {items.map(i => (
        <li key={i.id} className={`ui-change${i.undone ? " undone" : ""}`}>
          <span className="ui-change-text">
            <span className="ui-change-what">{i.text}</span>
            <span className="ui-hint">{[i.detail, i.by, ago(i.at), i.undone].filter(Boolean).join(" · ")}</span>
          </span>
          {i.can_undo && <button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={() => onUndo(i)}
                                 aria-label={`Undo: ${i.text}`}>Undo</button>}
        </li>
      ))}
    </ul>
  );
}
