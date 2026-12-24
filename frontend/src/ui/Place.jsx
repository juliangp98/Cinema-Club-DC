// Someone's place on a board: its number, in gold for the first three (once there's something to be first at).
export default function Place({ n, top = n <= 3, className = "" }) {
  return <span className={`ui-place${top ? " top" : ""}${className ? ` ${className}` : ""}`}>{n}</span>;
}
