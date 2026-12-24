import { useState } from "react";
import { getJson, send, useEditable } from "../api";
import ActionError, { useAction } from "../ui/ActionError";
import { CardState } from "../ui/Loading";
import PickSearch from "../ui/PickSearch";
import { SettingRow, SettingsGroup } from "../ui/Settings";
import Sheet, { SheetTitle } from "../ui/Sheet";
import { PickedFilm } from "./AddStub";
import { Puzzle } from "./EmojiPuzzles";

// A member's own puzzle for Emoji plot: a film the club plays with, and its story in emojis. It goes to the club's
// organizers and admins (EmojiPuzzles, in Club settings), and under it are the ones you've suggested, with how
// each stands. The bot has the same under /play, Quiz games.
export default function SuggestPuzzle({ apiBase, groupId, onClose }) {
  const url = `${apiBase}/api/quizzes/suggested`;
  const [mine, setMine, lost, reload] = useEditable(`${url}?group_id=${groupId}`);
  const [film, setFilm] = useState(null);
  const [emojis, setEmojis] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, run, setError] = useAction();
  const search = async (q, signal) => (await getJson(`${url}/films?${new URLSearchParams({ group_id: groupId, q })}`, { signal })).films
    .map(f => ({ key: f.key, label: f.title, sub: f.year, film: f }));

  function pick(f) {
    setFilm(f);
    setSent(false);
    setError("");
  }
  async function save(e) {
    e.preventDefault();
    setBusy(true);
    const now = await run(() => send(url, "POST", { group_id: groupId, film: film.key, emojis }), "Couldn't send that. Try again.");
    setBusy(false);
    if (!now) return;
    setMine(now);
    setFilm(null);
    setEmojis("");
    setSent(true);
  }

  return (
    <Sheet label="Suggest a puzzle" onClose={onClose} className="share-sheet">
      <div className="share-sheet-body">
        <SheetTitle>Suggest a puzzle</SheetTitle>
        <p className="share-sheet-lead">Tell a film's story in 3 to 10 emojis. An organizer or admin says if it goes in Emoji plot here,
          and you'll never be asked your own.</p>
        {lost ? <CardState what="the puzzles you've suggested" error={lost} onRetry={reload} /> : mine && (<>
          {sent && <p className="ui-note" role="status">Sent. An organizer or admin will have a look.</p>}
          {film ? (
            <form onSubmit={save}>
              <PickedFilm film={film} onChange={() => pick(null)} />
              <SettingRow stack label="Its story in emojis" hint="Words and numbers are left out. Flags go one at a time.">
                <input className="share-input settings-name" value={emojis} aria-label="Its story in emojis" autoFocus autoComplete="off"
                       onChange={e => setEmojis(e.target.value)} />
              </SettingRow>
              <ActionError>{error}</ActionError>
              <div className="share-sheet-foot">
                <button type="submit" className="btn btn-sm btn-primary" disabled={busy || !emojis.trim()}>{busy ? "Sending…" : "Suggest it"}</button>
              </div>
            </form>
          ) : (<>
            <PickSearch label="Which film?" placeholder="Its title…" search={search} onPick={r => pick(r.film)} />
            <p className="ui-hint">{mine.left > 0 ? "Any film your club's games are about."
              : "You have as many waiting as you can. Until one's been looked at, you can only write one of those again."}</p>
          </>)}
          {mine.puzzles.length > 0 && (
            <SettingsGroup title="Yours">
              {mine.puzzles.map(p => <Puzzle key={p.id} p={p}><span className={`ui-badge${p.ok ? " go" : ""}`}>{p.says}</span></Puzzle>)}
            </SettingsGroup>
          )}
        </>)}
      </div>
    </Sheet>
  );
}
