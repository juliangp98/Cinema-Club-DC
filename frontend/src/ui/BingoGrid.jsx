import { dayDateTime, monthDay } from "../dates";
import Poster from "./Poster";

// A bingo card's nine squares (R10e; shared since 7g): what each asks for,
// and the screening — or the Letterboxd diary entry (At home) — that filled it,
// with its film's poster. A filled one has a dashed edge; on a finished line, a solid one and a soft tint. Your card on Play, and anyone's (the club strip, a member's page).
export default function BingoGrid({ squares, label = "Your card", compact = false }) {
  return (
    <ol className={`bingo-grid${compact ? " compact" : ""}`} aria-label={label}>
      {squares.map(s => (
        <li key={s.key} className={`bingo-cell${s.done ? " done" : ""}${s.line ? " line" : ""}${s.key === "free" ? " free" : ""}`}
            title={s.by ? `${s.by.title} · ${dayDateTime(s.by.start_time)} · ${s.by.theatre}`
              : s.home ? `${s.home.title} · watched at home ${monthDay(`${s.home.watched_on}T12:00:00`)}` : s.hint}>
          {(s.by || s.home) && <Poster movie={s.by || s.home} wide={72} className="bingo-poster" />}
          <span className="bingo-text">
            <span className="bingo-label">{s.label}</span>
            {s.key !== "free" && (
              <span className="bingo-sub">{s.by ? s.by.title : s.home ? `At home: ${s.home.title}` : s.hint}</span>
            )}
            <span className="sr-only">{s.line ? "— done, on a finished line" : s.done ? "— done" : "— not yet"}</span>
          </span>
        </li>
      ))}
    </ol>
  );
}
