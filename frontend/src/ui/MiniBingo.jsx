// A bingo card at a glance (R10e; shared since 7g): nine cells, filled or
// not, brighter on a finished line. A line gives it a gold edge, the full card a double one. The feed's
// rail, the club strip on Play, and a member's past cards.
const LINES = [[0, 1, 2], [3, 4, 5], [6, 7, 8], [0, 3, 6], [1, 4, 7], [2, 5, 8], [0, 4, 8], [2, 4, 6]];

export default function MiniBingo({ cells, line, full, size = "sm", label }) {
  const done = new Set(LINES.filter(l => l.every(i => cells[i])).flat());
  return (
    <span className={`mini-bingo ${size}${full ? " full" : line ? " line" : ""}`} role={label ? "img" : undefined}
          aria-label={label} aria-hidden={label ? undefined : "true"}>
      {cells.map((on, i) => <span key={i} className={done.has(i) ? "on in-line" : on ? "on" : ""} />)}
    </span>
  );
}
