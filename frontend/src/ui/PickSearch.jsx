import { useEffect, useState } from "react";
import ActionError from "./ActionError";
import SearchField from "./SearchField";

// Type to search, tap a result to pick it (R13): favorite films and people.
// `search(text, signal)` resolves to [{key, label, sub?}]; it's asked from two
// letters on, a moment after typing stops. `deps` re-ask when they change.
// `autoFocus`: where it's the first thing to do (a sheet that opens with it).
export default function PickSearch({ label, placeholder, search, onPick, deps = [], autoFocus = false }) {
  const [q, setQ] = useState("");
  const [results, setResults] = useState([]);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    setFailed(false);
    const text = q.trim();
    if (text.length < 2) { setResults([]); return undefined; }
    const ctl = new AbortController();
    const t = setTimeout(() => search(text, ctl.signal).then(r => { if (!ctl.signal.aborted) setResults(r); }).catch(() => { if (!ctl.signal.aborted) setFailed(true); }), 250);
    return () => { clearTimeout(t); ctl.abort(); };
  }, [q, ...deps]);   // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="pick-search">
      <SearchField label={label} placeholder={placeholder} value={q} onChange={setQ} inputProps={{ autoFocus }} />
      <ActionError>{failed && "Couldn't search just now. Try again in a moment."}</ActionError>
      {results.length > 0 && (
        <ul className="pick-results" aria-label={`${label}: results`}>
          {results.map(r => (
            <li key={r.key}>
              <button type="button" className="pick-result" onClick={() => { onPick(r); setQ(""); setResults([]); }}>
                <span>{r.label}</span>{r.sub && <span className="ui-hint">{r.sub}</span>}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
