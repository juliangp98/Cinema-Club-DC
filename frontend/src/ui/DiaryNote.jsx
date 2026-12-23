import { stars } from "./stars";

// What someone wrote about a film on Letterboxd: their stars, ♥ liked, ↻ seen
// before, and the start of the review, linked to the entry. Nothing if they
// only logged it.
//   log: { rating, liked, rewatch, review, link }; `who`: their name first,
//   where it isn't clear whose it is
export default function DiaryNote({ log, who, className = "" }) {
  const marks = [stars(log?.rating), log?.liked && "♥", log?.rewatch && "↻"].filter(Boolean).join(" ");
  if (!marks && !log?.review) return null;
  const said = [log.rating && `${log.rating} stars`, log.liked && "liked", log.rewatch && "seen before"].filter(Boolean).join(", ");
  const shown = marks ? <span role="img" aria-label={said}>{marks}</span> : "Review";
  return (
    <div className={`diary-note${className ? ` ${className}` : ""}`}>
      {who && <>{who} </>}
      {log.link ? <a href={log.link} target="_blank" rel="noreferrer" title="On Letterboxd">{shown}</a> : shown}
      {log.review && <span className="diary-review">{log.review}</span>}
    </div>
  );
}
