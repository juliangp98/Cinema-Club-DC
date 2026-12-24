import { useState } from "react";
import { getJson, send } from "../api";
import ActionError, { useAction } from "../ui/ActionError";
import PickSearch from "../ui/PickSearch";
import Poster from "../ui/Poster";
import Sheet, { SheetTitle } from "../ui/Sheet";
import useWhereWhen, { today } from "./WhereWhen";

const named = f => (f.year ? `${f.title} (${f.year})` : f.title);

// The film a sheet is about, once it's picked, and the way back to the search.
export function PickedFilm({ film, onChange }) {
  return (
    <div className="add-stub-film">
      <Poster movie={film} className="add-stub-poster" wide={44} />
      <strong>{named(film)}</strong>
      <button type="button" className="btn btn-sm btn-ghost" onClick={onChange}>Change</button>
    </div>
  );
}

// A film you saw, added by hand: which one (any film TMDB knows), then when and
// where. `onDone({ stub_id, had })`; `had`: it was on your list, so it's been updated.
export default function AddStub({ apiBase, groupId, onClose, onDone }) {
  const [film, setFilm] = useState(null);
  const search = async (q, signal) => (await getJson(`${apiBase}/api/films/tmdb-search?${new URLSearchParams({ q })}`, { signal })).results
    .map(f => ({ key: String(f.tmdb_id), label: f.title, sub: f.year, film: f }));
  return (
    <Sheet label="Add a stub" onClose={onClose} className="share-sheet">
      <div className="share-sheet-body">
        <SheetTitle>Add a stub</SheetTitle>
        {film ? <Details key={film.tmdb_id} film={film} apiBase={apiBase} groupId={groupId} onChange={() => setFilm(null)} onDone={onDone} />
          : <PickSearch autoFocus label="Which film?" placeholder="Its title…" search={search} onPick={r => setFilm(r.film)} />}
      </div>
    </Sheet>
  );
}

function Details({ film, apiBase, groupId, onChange, onDone }) {
  const { fields, ready, answer } = useWhereWhen({
    film: { seen_on: today(), place: null },
    url: day => `${apiBase}/api/stubs/playing?${new URLSearchParams({ tmdb_id: film.tmdb_id, title: film.title, ...(film.year && { year: film.year }), day })}`,
  });
  const [busy, setBusy] = useState(false);
  const [error, run] = useAction();
  async function save() {
    setBusy(true);
    let saved;
    const ok = await run(async () => { saved = await send(`${apiBase}/api/stubs`, "POST", { tmdb_id: film.tmdb_id, group_id: groupId, ...answer }); },
      "Couldn't add that. Try again.");
    setBusy(false);
    if (ok) onDone({ ...saved, title: film.title });
  }
  return (
    <>
      <PickedFilm film={film} onChange={onChange} />
      {fields}
      <ActionError>{error}</ActionError>
      <div className="share-sheet-foot">
        <button type="button" className="btn btn-sm btn-primary" disabled={busy || !ready} onClick={save}>{busy ? "Adding…" : "Add it"}</button>
      </div>
    </>
  );
}
