import { Link } from "react-router-dom";
import Poster from "./Poster";
import { dayDateTime, dayOfMonth, fullDate, month, time, weekday } from "../dates";

// A screening on paper, tinted with its theatre's color: the site's rule is
// that a theatre's color says where, and a poster's color says which film. A
// theatre we don't list (or one with no color) is plain cream paper.
//   PaperTicket   one showing someone has plans for, or went to
//   PaperStrip    just the where and when, inside a dark card
// `theatre`: { name, slug?, color? }, a link to its page when there's a slug.
const paper = (theatre, className) => ({
  className: `paper${theatre?.color ? " tinted" : ""} ${className}`,
  style: theatre?.color ? { "--tcolor": theatre.color } : undefined,
});

function Theatre({ theatre }) {
  return theatre?.slug
    ? <Link to={`/theatres/${theatre.slug}`} className="paper-theatre" onClick={e => e.stopPropagation()}>{theatre.name}</Link>
    : <span className="paper-theatre">{theatre?.name}</span>;
}

const when = at => (new Date(at).getFullYear() === new Date().getFullYear() ? dayDateTime(at) : `${fullDate(at)} · ${time(at)}`);

// `chip`: a word at the end ("Going"); `actions`: buttons instead; `movie`:
// shows its poster; `missed`: crossed out; children: lines under the time.
export default function PaperTicket({ title, at, theatre, format, movie, chip, actions, missed = false, onOpen, as: Tag = "div", children }) {
  return (
    <Tag {...paper(theatre, `paper-ticket${missed ? " missed" : ""}`)}>
      <span className="paper-stub" aria-hidden="true">
        <span>{weekday(at)}</span><strong>{dayOfMonth(at)}</strong><span>{month(at)}</span>
      </span>
      <div className="paper-body">
        {movie && <Poster movie={movie} className="paper-poster" />}
        <div className="paper-text">
          {onOpen ? <button type="button" className="paper-title" onClick={onOpen}>{title}</button> : <span className="paper-title">{title}</span>}
          <Theatre theatre={theatre} />
          <span className="paper-when">{when(at)}{format ? ` · ${format}` : ""}</span>
          {children}
        </div>
        {chip && <span className="paper-chip">{chip}</span>}
        {actions && <div className="paper-actions">{actions}</div>}
      </div>
    </Tag>
  );
}

export function PaperStrip({ at, theatre, format }) {
  return (
    <div {...paper(theatre, "paper-strip")}>
      <Theatre theatre={theatre} />
      <span className="paper-when">{when(at)}{format ? ` · ${format}` : ""}</span>
    </div>
  );
}
