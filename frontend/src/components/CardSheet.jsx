import { useRef, useState } from "react";
import { useJson } from "../api";
import { monthName } from "../dates";
import { CardState } from "../ui/Loading";
import Select from "../ui/Select";
import Sheet, { SheetTitle } from "../ui/Sheet";

// A month on a card, or a year, to look at: the club's (ClubHome) and somebody's own (PersonRecap). The server draws it (`url`.png)
// and says what's on it (`url`).
//   query     goes first in both addresses ("group_id=3&")
//   now, years   this month ("2026-12") and the years there are, if they're known before the first answer (which has them too)
//   title     (whether it's a year) => the heading; `says`, `nothing`: (data) => the picture in words, and what to say without one
//   note      (data) => a line under the picture; `save`: (period) => the file's name, or none to save; `children`: (data) => the rest
export default function CardSheet({ label, title, url, query = "", now, years, says, nothing, note, save, onClose, children }) {
  const [picked, setPicked] = useState(now || "");
  const { data, error, reload } = useJson(`${url}?${query}period=${picked}`);
  const known = useRef({ now, years });                                   // (another month's still loading: the list stays)
  if (data?.years) known.current = { now: known.current.now || data.period, years: data.years };
  const { now: today, years: some } = known.current, period = picked || data?.period;
  const src = `${url}.png?${query}period=${period}`, whole = period?.length === 4;
  return (
    <Sheet label={label} onClose={onClose} className="share-sheet">
      <div className="share-sheet-body card-sheet">
        <SheetTitle>{title(whole)}</SheetTitle>
        {today && <Select label="Which month or year" value={period} onChange={setPicked} options={[...lastMonths(today, some.at(-1)), ...some.map(y => ({ value: String(y), label: `All of ${y}` }))]} />}
        {!data ? <CardState what="this card" error={error} onRetry={reload} />
          : !data.films ? <p className="ui-hint">{nothing(data)}</p> : (
            <>
              <img key={src} src={src} alt={says(data)} width="1080" height="1350" />
              {note?.(data) && <p className="ui-hint">{note(data)}</p>}
              {save && <a className="btn btn-primary" href={src} download={save(period)}>Save the picture</a>}
              {children?.(data)}
            </>
          )}
      </div>
    </Sheet>
  );
}

// The last 12, back to the first year there is.
function lastMonths(now, first) {
  const [year, month] = now.split("-").map(Number);
  return Array.from({ length: 12 }, (_, i) => new Date(year, month - 1 - i, 1)).filter(d => d.getFullYear() >= first)
    .map(d => ({ value: `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`, label: `${monthName(d)}${d.getFullYear() === year ? "" : ` ${d.getFullYear()}`}` }));
}
