import { useEffect, useState } from "react";
import { send, useEditable } from "../api";
import { time } from "../dates";
import ActionError, { useAction } from "../ui/ActionError";
import { CardState } from "../ui/Loading";
import Select from "../ui/Select";
import { SettingRow } from "../ui/Settings";
import Sheet, { SheetTitle } from "../ui/Sheet";
import { Segmented } from "../ui/TicketRow";

const PLACES = [{ status: "home", label: "At home" }, { status: "theatre", label: "At a theatre" }];
const ELSEWHERE = "";                                      // none of the club's theatres' screenings
const today = () => new Date().toLocaleDateString("en-CA");      // 2026-12-23, on their clock

// Where and when you saw a film on your list (the same as "Fix this film" in
// Discord): at home, at one of our screenings that day, or at a theatre we don't
// list. One the bot took from what you typed or photographed can also have been
// another film. `onDone(film, off)`: saved; `off` when it's one you didn't see.
export default function FixFilm({ film, apiBase, onClose, onDone }) {
  const url = `${apiBase}/api/stubs/${film.stub_id}`;
  const [day, setDay] = useState(film.seen_on);
  const [d, , lost, reload] = useEditable(day ? `${url}?day=${day}` : null);
  const [place, setPlace] = useState(film.place);
  const [show, setShow] = useState(null);                  // a screening's id, or ELSEWHERE
  const [theatre, setTheatre] = useState(film.theatre_slug ? "" : film.theatre || "");
  const [format, setFormat] = useState(film.format_label || "");
  const [title, setTitle] = useState(null);                // typing another film's name
  const [busy, setBusy] = useState(false);
  const [error, run] = useAction();
  const options = d?.options || [];
  useEffect(() => { setShow(null); }, [day]);
  const picked = show ?? (d?.showtime_id ? String(d.showtime_id) : options.length ? String(options[0].showtime_id) : ELSEWHERE);
  const other = place === "theatre" && picked === ELSEWHERE;

  async function save(what, off = false) {
    setBusy(true);
    const ok = await run(() => send(url, "PUT", what), "Couldn't save that. Try again.");
    setBusy(false);
    if (ok) onDone(film, off);
  }

  return (
    <Sheet label={`Fix ${film.title}`} onClose={onClose} className="share-sheet">
      <div className="share-sheet-body">
        <SheetTitle>{film.title}</SheetTitle>
        {title !== null ? (
          <SettingRow stack label="Which film was it?" hint="Add the year in brackets if there's more than one: Solaris (1972).">
            <input className="share-input settings-name" value={title} maxLength={200} aria-label="Which film it was" placeholder="Its title" autoFocus
                   onChange={e => setTitle(e.target.value)} />
          </SettingRow>
        ) : (<>
        <SettingRow stack label="When did you see it?">
          <input type="date" className="share-input settings-name" value={day} max={film.seen_on > today() ? film.seen_on : today()} aria-label="The day you saw it"
                 onChange={e => setDay(e.target.value)} />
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
                    options={[{ value: "", label: "Any format" }, ...d.formats.map(f => ({ value: f, label: f }))]} />
          </SettingRow>
        )}
        </>)}
        <ActionError>{error}</ActionError>
        {title !== null ? (
        <div className="share-sheet-foot">
          <button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={() => setTitle(null)}>Back</button>
          <button type="button" className="btn btn-sm btn-primary" disabled={busy || !title.trim()} onClick={() => save({ title: title.trim() })}>
            {busy ? "Saving…" : "Save"}
          </button>
        </div>
        ) : (
        <div className="share-sheet-foot">
          <button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={() => save({ where: "off" }, true)}>I didn't see this</button>
          {d?.can_rename && <button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={() => setTitle("")}>Another film</button>}
          <button type="button" className="btn btn-sm btn-primary" disabled={busy || !day || !place || (place === "theatre" && !d)}
                  onClick={() => save({ seen_on: day, where: place === "home" ? "home" : other ? "theatre" : picked, ...(other && { theatre, format }) })}>
            {busy ? "Saving…" : "Save"}
          </button>
        </div>
        )}
      </div>
    </Sheet>
  );
}
