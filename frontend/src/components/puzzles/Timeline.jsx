import { Fragment, useEffect, useRef } from "react";
import Icon from "../../ui/Icon";
import Poster from "../../ui/Poster";

// Timeline (backend/timeline.py): a strip of film with a gap between any two. The next film goes in one of them, and stays
// where it belongs whether that was it or not.
export default function Timeline({ play, busy, onMove }) {
  const { strip, next, last } = play;
  const placed = useRef(null);
  useEffect(() => { placed.current?.scrollIntoView?.({ block: "nearest", inline: "center" }); }, [play.n]);
  const gap = n => {
    const [before, after] = [strip[n - 1]?.year, strip[n]?.year];
    const label = before == null ? `Before ${after}` : after == null ? `After ${before}` : `Between ${before} and ${after}`;
    return <li className="strip-gap"><button type="button" aria-label={label} title={label} disabled={busy} onClick={() => onMove({ gap: n })}>+</button></li>;
  };
  return (
    <div className="timeline">
      {last && (
        <p className={`quiz-result ${last.right ? "check" : "cross"}`} role="status">
          <Icon name={last.right ? "check" : "cross"} size={16} /> {last.right ? "Right." : "Not there."} {last.title} came out in {last.year}.
        </p>
      )}
      {next && (
        <div className="timeline-next">
          <Poster key={next.id} movie={next} className="timeline-poster" wide={120} loading="eager" />
          <p><span className="ui-hint">Film {play.n + 1} of {play.of}</span><br /><strong>{next.title}</strong><br /><span className="ui-hint">Where does it go? Press a gap.</span></p>
        </div>
      )}
      <ol className="strip" aria-label="The strip, first to last">
        {strip.map((f, n) => (
          <Fragment key={f.id}>
            {next && gap(n)}
            <li ref={f.new || strip.length === 1 ? placed : null} className={`strip-film${f.new ? " new" : ""}${f.missed ? " missed" : ""}`}>
              <Poster movie={f} className="strip-poster" wide={100} loading="eager" alt={f.title} />
              <span className="strip-year">{f.year}</span>
            </li>
          </Fragment>
        ))}
        {next && gap(strip.length)}
      </ol>
      <p className="ui-hint">{play.right} of {play.n} right</p>
    </div>
  );
}
