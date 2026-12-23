import { RollUp } from "./motion";

// One number that's the point of the page, with what it counts beside it and a
// few smaller ones at the far end: 41 films this year, 4 in December, 10 at Suns.
// `side`: short lines (falsy ones are skipped). `action`: a button under it all.
export default function BigCount({ value, label, side = [], action }) {
  const lines = side.filter(Boolean);
  return (
    <div className="big-count">
      <p className="big-count-main"><strong className="deco"><RollUp>{value}</RollUp></strong> <span>{label}</span></p>
      {lines.length > 0 && <ul className="big-count-side">{lines.map(l => <li key={l}>{l}</li>)}</ul>}
      {action}
    </div>
  );
}
