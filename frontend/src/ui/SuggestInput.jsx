import { useEffect, useId, useRef, useState } from "react";
import { AnswerPic } from "./AnswerCard";

// A text box that offers films and people as you type (a poll's answers, a
// puzzle's film). Picking one fills in the rest (`onPick`); typing on and
// ignoring them is fine too. `search(text, signal)` resolves to [{text, sub, extra}]; it's
// asked from `from` letters on, `wait` ms after typing stops. `box`: a ref to the input; the rest goes on it.
export default function SuggestInput({ value, onChange, onPick, search, label, placeholder, maxLength, from = 3, wait = 350, box, ...rest }) {
  const [results, setResults] = useState([]);
  const [active, setActive] = useState(-1);
  const [open, setOpen] = useState(false);
  const typed = useRef(false);                        // only after typing, not for what was there
  const listId = useId();
  useEffect(() => {
    const text = value.trim();
    if (!typed.current || text.length < from) { setResults([]); return undefined; }
    const ctl = new AbortController();
    const timer = setTimeout(() => {
      search(text, ctl.signal)
        .then(r => { if (!ctl.signal.aborted && typed.current) { setResults(r); setActive(-1); setOpen(true); } })
        .catch(() => {});                             // the box works without them
    }, wait);
    return () => { clearTimeout(timer); ctl.abort(); };
  }, [value]);   // eslint-disable-line react-hooks/exhaustive-deps

  const show = open && results.length > 0;
  function pick(r) { typed.current = false; setOpen(false); setResults([]); onPick(r); }
  function onKey(e) {
    if (e.key === "ArrowDown" && results.length) { e.preventDefault(); setOpen(true); setActive(a => (a + 1) % results.length); }
    else if (e.key === "ArrowUp" && show) { e.preventDefault(); setActive(a => (a <= 0 ? results.length - 1 : a - 1)); }
    else if (e.key === "Enter" && show && active >= 0) { e.preventDefault(); pick(results[active]); }
    else if (e.key === "Enter") setOpen(false);       // sent as it is
    else if (e.key === "Escape" && show) { e.preventDefault(); e.stopPropagation(); setOpen(false); }
  }
  return (
    <div className="suggest-input">
      <input ref={box} className="share-input" value={value} maxLength={maxLength} placeholder={placeholder} aria-label={label} autoComplete="off"
             role="combobox" aria-expanded={show} aria-controls={listId} aria-autocomplete="list"
             aria-activedescendant={show && active >= 0 ? `${listId}-${active}` : undefined}
             onChange={e => { typed.current = true; onChange(e.target.value); }} onKeyDown={onKey}
             onFocus={() => results.length && setOpen(true)} onBlur={() => setTimeout(() => setOpen(false), 120)} {...rest} />
      {show && (
        <div className="searchbox-list" id={listId} role="listbox" aria-label={`${label}: suggestions`}>
          {results.map((r, i) => (
            <div key={`${r.extra?.kind}-${r.extra?.tmdb_id || r.text}`} id={`${listId}-${i}`} role="option" aria-selected={active === i}
                 className={`searchbox-option${active === i ? " active" : ""}`}
                 onMouseDown={e => e.preventDefault()} onMouseEnter={() => setActive(i)} onClick={() => pick(r)}>
              <AnswerPic option={r} className="searchbox-poster" />
              <span className="searchbox-option-text">
                <span className="searchbox-option-label">{r.text}</span>
                {r.sub && <span className="searchbox-option-hint">{r.sub}</span>}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
