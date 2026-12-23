import { useState } from "react";
import { useEditable } from "../api";
import { time } from "../dates";
import { CardState } from "../ui/Loading";
import Select from "../ui/Select";
import { SettingRow } from "../ui/Settings";
import { Segmented } from "../ui/TicketRow";

const PLACES = [{ status: "home", label: "At home" }, { status: "theatre", label: "At a theatre" }];
const ELSEWHERE = "";                                            // none of the club's theatres' screenings
export const today = () => new Date().toLocaleDateString("en-CA");      // 2026-12-23, on their clock

// When and where a film was seen: at home, at one of our screenings that day, or at
// a theatre we don't list. Shared by "Fix" (FixFilm) and "Add a stub" (AddStub).
//   film        what it says now: { seen_on, place, theatre, theatre_slug, format_label }; `elsewhere`: not one of ours
//   url(day)    our screenings of it that day: { options, formats, showtime_id? }
// Returns { d, fields, ready, answer }: the form's rows, and what to save (stubs.fix).
export default function useWhereWhen({ film, url }) {
  const [day, setDay] = useState(film.seen_on);
  const [d, , lost, reload] = useEditable(day ? url(day) : null);
  const [place, setPlace] = useState(film.place);
  const [show, setShow] = useState(film.elsewhere ? ELSEWHERE : null);      // a screening's id, or ELSEWHERE
  const [theatre, setTheatre] = useState(film.theatre_slug ? "" : film.theatre || "");
  const [format, setFormat] = useState(film.format_label || "");
  const options = d?.options || [];
  const picked = show ?? (d?.showtime_id ? String(d.showtime_id) : options.length ? String(options[0].showtime_id) : ELSEWHERE);
  const other = place === "theatre" && picked === ELSEWHERE;

  const fields = (
    <>
      <SettingRow stack label="When did you see it?">
        <input type="date" className="share-input settings-name" value={day} max={film.seen_on > today() ? film.seen_on : today()} aria-label="The day you saw it"
               onChange={e => { setDay(e.target.value); setShow(null); }} />
      </SettingRow>
      <SettingRow stack label="Where?">
        <Segmented label="Where you saw it" options={PLACES} value={place} onChange={v => v && setPlace(v)} />
      </SettingRow>
      {place === "theatre" && !d && <CardState what="that day's screenings" error={lost} onRetry={reload} />}
      {place === "theatre" && options.length > 0 && (
        <SettingRow stack label="Which screening?">
          <Select label="Which screening" value={picked} onChange={setShow}
                  options={[...options.map(o => ({ value: String(o.showtime_id), label: [`${o.theatre}, ${time(o.start_time)}`, o.format_label].filter(Boolean).join(" · ") })),
                            { value: ELSEWHERE, label: "Somewhere else" }]} />
        </SettingRow>
      )}
      {d && other && (
        <SettingRow stack label="Which theatre?" hint="Any theatre counts, even one that isn't on the site.">
          <input className="share-input settings-name" value={theatre} maxLength={80} aria-label="Which theatre" placeholder="Its name (optional)"
                 onChange={e => setTheatre(e.target.value)} />
          <Select size="sm" label="Format" value={format} onChange={setFormat}
                  options={[{ value: "", label: "Format (optional)" }, ...d.formats.map(f => ({ value: f, label: f }))]} />
        </SettingRow>
      )}
    </>
  );
  return { d, fields, ready: !!day && !!place && (place !== "theatre" || !!d),
           answer: { seen_on: day, where: place === "home" ? "home" : other ? "theatre" : picked, ...(other && { theatre, format }) } };
}
