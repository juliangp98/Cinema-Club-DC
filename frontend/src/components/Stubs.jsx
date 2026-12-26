import { useEffect, useRef, useState } from "react";
import { attend, send, useEditable } from "../api";
import { monthName } from "../dates";
import { useShell } from "../shell/AppShell";
import { keep, recall } from "../storage";
import ActionError, { useAction } from "../ui/ActionError";
import BigCount from "../ui/BigCount";
import DiaryNote from "../ui/DiaryNote";
import { popUp } from "../ui/motion";
import Panel from "../ui/Panel";
import PaperTicket, { filmTicket } from "../ui/PaperTicket";
import { Segmented } from "../ui/TicketRow";
import AddStub from "./AddStub";
import FixFilm from "./FixFilm";
import { ListState, ScreeningRow, useList } from "./listParts";
import StarGaps from "./StarGaps";
import StatStubs from "./StatStubs";

// Everything someone has seen, as ticket stubs, newest first: screenings (they
// checked in, or said they'd go and never took it back) and films they watched
// anywhere else. On your own, every one can be put right, one that got away can be
// added, and the ones nobody could place are asked about, once, at the top. They
// count either way.
const MOST = 200;                                          // films the server lists (stubs.SHOWN)
const PAGE = 30;
const MARKS = [10, 25, 50, 100];                           // films in a year (the bot says these too: club_news.MARKS), then every 50
const markPassed = (from, to) => (to >= 150 && Math.floor(to / 50) > Math.floor(from / 50) ? Math.floor(to / 50) * 50 : MARKS.filter(m => from < m && m <= to).at(-1));
const KINDS = [{ status: "all", label: "All" }, { status: "out", label: "At a theatre" }, { status: "home", label: "At home" }];

// "With you, Bo and 2 more"
function together(people, me) {
  const names = [...people.filter(p => p.id === me).map(() => "you"), ...people.filter(p => p.id !== me).map(p => p.name)];
  const some = names.length > 4 ? [...names.slice(0, 3), `${names.length - 3} more`] : names;
  return some.length > 1 ? `${some.slice(0, -1).join(", ")} and ${some.at(-1)}` : some[0];
}

// A film they watched anywhere else: at home, or at a theatre we don't list. Yours can be put right.
function FilmSeen({ film, own, off, busy, fresh, onHome, onFix, onBack }) {
  const actions = film.taken_off ? <span className="ui-hint">Taken off by a club admin</span>
    : off ? <button type="button" className="btn btn-sm" disabled={busy} onClick={onBack}>Put back</button>
    : own && (
      <>
        {!film.place && <button type="button" className="btn btn-sm" disabled={busy} onClick={onHome}>At home</button>}
        <button type="button" className="btn btn-sm" disabled={busy} onClick={onFix} aria-label={`Fix ${film.title}`}>{film.place ? "Fix" : "At a theatre"}</button>
      </>
    );
  return (
    <PaperTicket as="li" {...filmTicket(film)} missed={off || film.taken_off} fresh={fresh} actions={actions || undefined}>
      <DiaryNote log={film} className="paper-note" />
    </PaperTicket>
  );
}

// "Where did you see these?": films that were on at one of your theatres the day you saw
// them, one tap each. × puts it away until there's a newer one.
const AWAY = "stubs-where-away";
function Unplaced({ list, busy, onPlace, onFix, onRest, onAway }) {
  const more = list.ids.length - list.films.length;
  return (
    <Panel tone="go" title="Where did you see these?" className="stubs-where" id="stubs-where"
           aside={<button type="button" className="ui-prompt-close" aria-label="Not now" onClick={onAway}>×</button>}
           actions={list.ids.length > 1 && <button type="button" className="btn btn-sm" disabled={busy} onClick={onRest}>{list.films.length === list.ids.length ? "They were all at home" : `All ${list.ids.length} were at home`}</button>}>
      <p className="ui-hint">They were on at your theatres the day you saw them. They count either way.</p>
      <ul className="ticket-list">
        {list.films.map(f => (
          <PaperTicket as="li" key={f.stub_id} {...filmTicket(f)} actions={(
            <>
              {f.options.map(o => (
                <button key={o.showtime_id} type="button" className="btn btn-sm" disabled={busy} aria-label={`${f.title}: ${o.theatre}`} onClick={() => onPlace(f, String(o.showtime_id))}>{o.theatre}</button>
              ))}
              <button type="button" className="btn btn-sm" disabled={busy} aria-label={`${f.title}: at home`} onClick={() => onPlace(f, "home")}>At home</button>
              <button type="button" className="btn btn-sm" disabled={busy} aria-label={`${f.title}: somewhere else`} onClick={() => onFix(f)}>Somewhere else</button>
            </>
          )} />
        ))}
      </ul>
      {more > 0 && <p className="ui-hint">{more} more after these.</p>}
    </Panel>
  );
}

export default function Stubs({ userId, apiBase, own = false, groupId, onOpen, onChange, refreshKey }) {
  const me = useShell()?.user?.id;
  const list = useList(`${apiBase}/api/users/${userId}/history`, refreshKey);
  const [unplaced, , , reloadUnplaced] = useEditable(own ? `${apiBase}/api/stubs/unplaced` : null);
  const { data } = list;
  const [answers, setAnswers] = useState({});         // { [showtimeId]: status } just given here
  const [kind, setKind] = useState("all");
  const [shown, setShown] = useState(PAGE);
  const [off, setOff] = useState([]);                 // films just taken off here: they stay, to put back
  const [fixing, setFixing] = useState(null);
  const [adding, setAdding] = useState(false);
  const [away, setAway] = useState(() => Number(recall(AWAY)) || 0);
  const [busy, setBusy] = useState(false);
  const [fresh, setFresh] = useState(null);           // the film just added
  const [changes, setChanges] = useState(0);          // made here: what it all adds up to may be different
  const [error, run] = useAction();
  useEffect(() => { setAnswers({}); }, [data]);
  const films = own ? data?.counts?.films : null, had = useRef(films);
  useEffect(() => {
    const mark = had.current != null && films != null && markPassed(had.current, films);
    had.current = films;
    if (mark) popUp(`That's ${mark} films in ${data.counts.year}.`);
  }, [films, data]);

  function again() {
    list.reload();
    setChanges(n => n + 1);
    if (own) reloadUnplaced();
    onChange?.();
  }
  async function setStatus(item, status) {
    if (!(await run(() => attend(apiBase, item.showtime_id, status), `Couldn't save that for ${item.title}. Try again.`))) return;
    // Clearing a "didn't go" puts it back to an unconfirmed RSVP.
    setAnswers(prev => ({ ...prev, [item.showtime_id]: status || "going" }));
    again();
  }
  async function setFilm(film, where) {
    setBusy(true);
    if (await run(() => send(`${apiBase}/api/stubs/${film.stub_id}`, "PUT", { where }), `Couldn't save that for ${film.title}. Try again.`)) filmSaved(film);
    setBusy(false);
  }
  function filmSaved(film, gone = false) {
    setFixing(null);
    setOff(prev => [...prev.filter(f => f.stub_id !== film.stub_id), ...(gone ? [film] : [])]);
    again();
  }
  async function restAtHome() {
    setBusy(true);
    if (await run(() => send(`${apiBase}/api/stubs/unplaced`, "PUT", { home: unplaced.ids }), "Couldn't save that. Try again.")) again();
    setBusy(false);
  }
  function added({ stub_id, title, had: before }) {
    setAdding(false);
    setFresh(before ? null : stub_id);
    popUp(before ? `${title} was on your list for that day already. It's up to date now.` : `${title} is on your list.`);
    again();
  }

  if (!data) return <ListState list={list} />;
  const listed = data.films || [], c = data.counts;
  const newest = Math.max(0, ...(unplaced?.ids || []));
  const asking = own && newest > away;
  const asked = new Set(asking ? unplaced.films.map(f => f.stub_id) : []);      // up there, so not twice
  const seen = [...listed, ...off.filter(o => !listed.some(f => f.stub_id === o.stub_id))];
  const items = data.items.map(i => (answers[i.showtime_id] ? { ...i, status: answers[i.showtime_id] } : i));
  const out = items.some(i => i.status !== "missed") || listed.some(f => f.place === "theatre");
  const home = listed.some(f => f.place !== "theatre");
  const rows = [...(kind === "home" ? [] : items), ...seen.filter(f => kind === "all" || f.place === (kind === "out" ? "theatre" : "home"))]
    .sort((a, b) => (b.start_time || `${b.seen_on}T12`).localeCompare(a.start_time || `${a.seen_on}T12`));
  const now = new Date();
  return (
    <>
      {c && <BigCount value={c.films} label={`film${c.films === 1 ? "" : "s"} in ${c.year}`}
                      side={[c.month > 0 && `${c.month} in ${monthName(now)}`, c.top && `${c.top.visits} at ${c.top.name}`, c.home > 0 && `${c.home} at home`]}
                      action={own && <button type="button" className="btn btn-primary" onClick={() => setAdding(true)}>Add a stub</button>} />}
      {own && <StatStubs userId={userId} me={userId} apiBase={apiBase} groupId={groupId} title="What your films add up to" month="Your month" refreshKey={`${refreshKey}-${changes}`} />}
      {own && <StarGaps userId={userId} me={userId} apiBase={apiBase} groupId={groupId} refreshKey={`${refreshKey}-${changes}`} />}
      {asking && <Unplaced list={unplaced} busy={busy} onAway={() => { keep(AWAY, newest); setAway(newest); }} onPlace={setFilm} onFix={f => setFixing({ ...f, place: "theatre", elsewhere: true })} onRest={restAtHome} />}
      {out && home && <Segmented label="Show" options={KINDS} value={kind} onChange={v => { if (v) { setKind(v); setShown(PAGE); } }} />}
      <ActionError>{error}</ActionError>
      {rows.length === 0 && <div className="list-empty">{own ? "Nothing here yet. Say what you saw in your club's Discord channel, or add it here." : "Nothing here yet."}</div>}
      <ul className="ticket-list stubs-list">
        {rows.slice(0, shown).map(i => (i.stub_id ? (
          <FilmSeen key={`f${i.stub_id}`} film={i} own={data.own && !asked.has(i.stub_id)} off={!listed.includes(i)} busy={busy} fresh={i.stub_id === fresh} onFix={() => setFixing(i)}
                    onHome={() => setFilm(i, "home")} onBack={() => setFilm(i, "back")} />
        ) : (
          <ScreeningRow key={i.showtime_id} item={i} onOpen={onOpen} missed={i.status === "missed"}
                        status={data.own ? null : i.status === "went" ? "went" : "going"}
                        actions={i.taken_off ? <span className="ui-hint">Taken off by a club admin</span> : data.own && [["went", "Went"], ["missed", "Didn't go"]].map(([status, label]) => (
                          <button key={status} type="button" aria-pressed={i.status === status}
                                  className={`btn btn-sm${i.status === status ? " selected" : ""}`}
                                  onClick={() => setStatus(i, i.status === status ? null : status)}>
                            {label}
                          </button>
                        ))}>
            {i.with?.length > 0 && i.status !== "missed" && <span className="paper-with">With {together(i.with, me)}</span>}
            <DiaryNote log={i.log} className="paper-note" />
          </ScreeningRow>
        )))}
      </ul>
      {rows.length > shown && <button type="button" className="btn stubs-more" onClick={() => setShown(n => n + PAGE)}>Show more</button>}
      {listed.length >= MOST && rows.length <= shown && <p className="ui-hint">The latest {MOST} are listed. Older ones still count.</p>}
      {fixing && <FixFilm film={fixing} apiBase={apiBase} onClose={() => setFixing(null)} onDone={filmSaved} />}
      {adding && <AddStub apiBase={apiBase} groupId={groupId} onClose={() => setAdding(false)} onDone={added} />}
    </>
  );
}
