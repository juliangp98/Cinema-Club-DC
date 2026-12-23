import { Link } from "react-router-dom";
import Poster from "./Poster";
import { dayDate, dayDateTime, dayOfMonth, fullDate, month, time, weekday } from "../dates";

// A screening on paper, tinted with its theatre's color: the site's rule is
// that a theatre's color says where, and a poster's color says which film. A
// theatre we don't list (or one with no color) is plain cream paper.
//   PaperTicket   one showing someone has plans for, or went to, always with its film's poster
//   PaperStrip    just the where and when, inside a dark card
// `theatre`: { name, slug?, color? }, a link to its page when there's a slug.
// `at`: when, or just the day ("2026-12-23") for a film watched anywhere else
// (`filmTicket` makes the props for one of those).
const paper = (theatre, className) => ({
  className: `paper${theatre?.color ? " tinted" : ""} ${className}`,
  style: theatre?.color ? { "--tcolor": theatre.color } : undefined,
});

function Theatre({ theatre }) {
  return theatre?.slug
    ? <Link to={`/theatres/${theatre.slug}`} className="paper-theatre" onClick={e => e.stopPropagation()}>{theatre.name}</Link>
    : <span className="paper-theatre">{theatre?.name}</span>;
}

const justDay = at => /^\d{4}-\d\d-\d\d$/.test(at);
const moment = at => (justDay(at) ? `${at}T12:00` : at);
const when = at => {
  const it = moment(at), thisYear = new Date(it).getFullYear() === new Date().getFullYear();
  if (justDay(at)) return thisYear ? dayDate(it) : fullDate(it);
  return thisYear ? dayDateTime(it) : `${fullDate(it)} · ${time(it)}`;
};

const PLACES = { home: "At home", theatre: "At a theatre" };
export const filmTicket = f => ({
  title: f.year ? `${f.title} (${f.year})` : f.title, poster: f.poster_url, at: f.seen_on, format: f.format_label,
  theatre: { name: f.theatre || PLACES[f.place], slug: f.theatre_slug, color: f.theatre_color },
});

// `poster`: its address (with none, Poster draws the film's initials); `chip`: a word
// at the end ("Going"); `actions`: buttons instead; `missed`: crossed out; `fresh`: just
// added, so it drops in and its stub tears off; children: lines under the time.
export default function PaperTicket({ title, poster, at, theatre, format, chip, actions, missed = false, fresh = false, onOpen, as: Tag = "div", children }) {
  return (
    <Tag {...paper(theatre, `paper-ticket${missed ? " missed" : ""}${fresh ? " fresh" : ""}`)}>
      <span className="paper-stub" aria-hidden="true">
        <span>{weekday(moment(at))}</span><strong>{dayOfMonth(moment(at))}</strong><span>{month(moment(at))}</span>
      </span>
      <div className="paper-body">
        <Poster movie={{ title: title.replace(/ \(\d{4}\)$/, ""), poster_url: poster }} className="paper-poster" wide={44} />
        <div className="paper-text">
          {onOpen ? <button type="button" className="paper-title" onClick={onOpen}>{title}</button> : <span className="paper-title">{title}</span>}
          {theatre?.name && <Theatre theatre={theatre} />}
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
