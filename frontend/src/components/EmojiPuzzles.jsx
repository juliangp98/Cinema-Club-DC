import { useState } from "react";
import { send, useEditable } from "../api";
import ActionError from "../ui/ActionError";
import { CardState } from "../ui/Loading";
import { SettingRow } from "../ui/Settings";

// Emoji plot's puzzles waiting for a yes (Club settings → Games): the ones members suggest, which always do, and
// the AI's in a club that approves them. A few at a time, each with its film, then the members' that are in the game,
// to take a yes back, and the ones left out, which can still be used after all. A yes or no counts for this club only.
// The bot has the same under /club, Club settings.
const film = p => `${p.film.title}${p.film.year ? ` (${p.film.year})` : ""}`;

export function Puzzle({ p, children }) {
  return <SettingRow label={<span className="puzzle-emojis">{p.emojis}</span>} hint={<>{film(p)}{p.by && <><br />Suggested by {p.by}</>}</>}>{children}</SettingRow>;
}

export default function EmojiPuzzles({ apiBase, slug }) {
  const url = `${apiBase}/api/groups/${slug}/emoji-plots`;
  const [d, setD, lost, reload] = useEditable(url);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  async function say(puzzles, ok) {
    setBusy(true);
    setError(null);
    try {
      setD(await send(url, "POST", { ids: puzzles.map(p => p.id), ok }));
    } catch (e) {
      setError(e.data?.error || "Couldn't do that. Try again.");
    } finally { setBusy(false); }
  }

  if (lost) return <CardState what="the puzzles waiting for your OK" error={lost} onRetry={reload} />;
  if (!d) return null;
  const { waiting, more, in_game: playing, left_out: out } = d;
  if (!d.on && !waiting.length && !playing.length && !out.length) return null;
  return (
    <section id="emoji-puzzles" aria-label="Emoji puzzles to check">
      <ActionError>{error}</ActionError>
      {d.on && !waiting.length && <p className="ui-hint">No puzzles to check. A few new ones are made every day.</p>}
      {waiting.map(p => (
        <Puzzle key={p.id} p={p}>
          <button type="button" className="btn btn-sm btn-primary" disabled={busy} aria-label={`Use the puzzle for ${film(p)}`} onClick={() => say([p], true)}>Use it</button>
          <button type="button" className="btn btn-sm btn-ghost" disabled={busy} aria-label={`Leave out the puzzle for ${film(p)}`} onClick={() => say([p], false)}>Leave it out</button>
        </Puzzle>
      ))}
      {waiting.length > 1 && (
        <p className="puzzle-all">
          <button type="button" className="btn btn-sm" disabled={busy} onClick={() => say(waiting, true)}>Use all {waiting.length}</button>
          {more > 0 && <span className="ui-hint">{more} more after these</span>}
        </p>
      )}
      {playing.length > 0 && (
        <details className="puzzles-out">
          <summary>In the game, from members ({playing.length})</summary>
          {playing.map(p => (
            <Puzzle key={p.id} p={p}>
              <button type="button" className="btn btn-sm" disabled={busy} aria-label={`Leave out the puzzle for ${film(p)}`} onClick={() => say([p], false)}>Leave out</button>
            </Puzzle>
          ))}
        </details>
      )}
      {out.length > 0 && (
        <details className="puzzles-out">
          <summary>Left out</summary>
          {out.map(p => (
            <Puzzle key={p.id} p={p}>
              <button type="button" className="btn btn-sm" disabled={busy} aria-label={`Use the puzzle for ${film(p)} after all`} onClick={() => say([p], true)}>Use it after all</button>
            </Puzzle>
          ))}
        </details>
      )}
    </section>
  );
}
