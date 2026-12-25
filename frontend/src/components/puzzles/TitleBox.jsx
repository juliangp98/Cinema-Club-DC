import { useEffect, useRef, useState } from "react";
import { getJson } from "../../api";
import SuggestInput from "../../ui/SuggestInput";
import { filmed } from "./film";

// Name a film: type it, close enough to its title, or pick it from TMDB's list as you do, which fills in the rest. The list
// knows nothing of the puzzle. `onSay({text, film})`: what's in the box, and TMDB's number for it if it was picked.
//   clear    empties the box whenever it changes (a new question, a guess that wasn't it)
//   held     a ref that always has what's in the box, for a clock that runs out
//   box      a ref to the input itself
//   button   what the button says; children go beside it
export default function TitleBox({ apiBase, label, placeholder = "A film's title", button = "Say it", busy = false, off = false, onSay, clear, held, box, children }) {
  const [text, setText] = useState("");
  const [film, setFilm] = useState(null);
  const mine = useRef(null), input = box || mine;
  if (held) held.current = { text: text.trim(), film };
  useEffect(() => { setText(""); setFilm(null); }, [clear]);
  const search = (typed, signal) => getJson(`${apiBase}/api/puzzle/titles?q=${encodeURIComponent(typed)}`, { signal, retries: 0 })
    .then(d => d.titles.map(t => ({ text: t.title, sub: t.year && String(t.year), extra: { kind: "film", tmdb_id: t.id, year: t.year, poster_url: t.poster_url } })));
  return (
    <form className="title-box" onSubmit={e => { e.preventDefault(); if (text.trim() && !off) onSay({ text: text.trim(), film }); }}>
      <SuggestInput box={input} value={text} label={label} placeholder={placeholder} maxLength={150} from={2} wait={200} search={search}
                    onChange={t => { setText(t); setFilm(null); }} onPick={r => { setText(filmed({ title: r.text, year: r.extra.year })); setFilm(r.extra.tmdb_id); input.current?.focus(); }}
                    autoCorrect="off" spellCheck={false} enterKeyHint="send" />
      <button type="submit" className="btn btn-primary" disabled={busy || off || !text.trim()}>{button}</button>
      {children}
    </form>
  );
}

// What a move says of it: {say} or {solve}, and the number if it was picked.
export const saying = ({ text, film }, as = "say") => ({ [as]: text, ...(film ? { film } : {}) });
