// Which way somebody leans, over a lot of things: how many are under (blue), about the same, and over (gold), as one bar with
// the three numbers under it. How their stars sit next to the rest of the club's (components/StarGaps.jsx). `label`: all of it
// in words, for whoever can't see it.
export default function LeanBar({ lower, same, higher, label }) {
  const parts = [["lower", lower, "lower"], ["same", same, "about the same"], ["higher", higher, "higher"]];
  return (
    <div className="ui-lean" role="img" aria-label={label}>
      <div className="ui-lean-bar">{parts.map(([key, n]) => n > 0 && <span key={key} className={key} style={{ flexGrow: n }} />)}</div>
      <div className="ui-lean-key">{parts.map(([key, n, word]) => <span key={key} className={key}><strong>{n}</strong> {word}</span>)}</div>
    </div>
  );
}
