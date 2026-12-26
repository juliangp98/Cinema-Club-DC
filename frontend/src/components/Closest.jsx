import { useState } from "react";
import { changed, getJson, send, useJson } from "../api";
import { dollars, readDollars } from "../money";
import ActionError from "../ui/ActionError";
import Avatar from "../ui/Avatar";
import Panel from "../ui/Panel";
import PersonLink from "../ui/PersonLink";
import Poster from "../ui/Poster";
import ShareResult from "../ui/ShareResult";
import { RollUp } from "../ui/motion";
import { Segmented } from "../ui/TicketRow";
import { AnnounceChoice, useAnnounce } from "./Announce";
import { untilText } from "./PollList";
import "./Closest.css";

// Closest without going over (backend/closest.py): one film for the whole club, and whoever comes closest to what it made,
// without going over, takes it. One's on at a time; nobody sees the guesses until it closes.
const CLOSES = [{ status: "hour", label: "In an hour" }, { status: "tonight", label: "Tonight" }, { status: "days", label: "In 3 days" }];
const TICKS = [1e6, 1e7, 1e8, 1e9], LEAST = 1e6, MOST = 3e9, STEPS = 600;

// Money sits on a line by how many times over it is: $10M to $100M is as far as $100M to $1B.
const along = (n, lo, hi) => Math.min(1, Math.max(0, Math.log(n / lo) / Math.log(hi / lo)));
const round = n => { const by = 10 ** (Math.floor(Math.log10(n)) - 1); return Math.round(n / by) * by; };

// The film, and what's asked or said about it.
function About({ film, children }) {
  return (
    <div className="near-film">
      <Poster movie={film} className="near-poster" wide={110} loading="eager" />
      <div className="near-words">{children}</div>
    </div>
  );
}

const asks = film => <p className="near-ask">What did <strong>{film.title}</strong> ({film.year}) make worldwide?</p>;

// Your guess: slide it along the line, or type it.
function Guess({ mine, busy, onGuess, children }) {
  const [n, setN] = useState(mine?.amount ?? null);
  const [text, setText] = useState(mine ? dollars(mine.amount) : "");
  const at = along(n ?? 1e8, LEAST, MOST);
  const slide = e => { const to = round(LEAST * (MOST / LEAST) ** (Number(e.target.value) / STEPS)); setN(to); setText(dollars(to)); };
  const type = e => { setText(e.target.value); setN(readDollars(e.target.value)); };
  return (
    <form className="near-guess" onSubmit={e => { e.preventDefault(); onGuess(n ?? text); }}>
      <div className="near-line">
        <output className={`near-flag${n == null ? " blank" : ""}`} style={{ "--at": at }}>{n == null ? "?" : dollars(n)}</output>
        <input type="range" min="0" max={STEPS} value={Math.round(at * STEPS)} onChange={slide} aria-label="Your guess, along a line" aria-valuetext={n == null ? "Nothing yet" : dollars(n)} />
        <div className="near-ticks" aria-hidden="true">{TICKS.map(t => <span key={t} style={{ "--at": along(t, LEAST, MOST) }}>{dollars(t)}</span>)}</div>
      </div>
      <div className="near-say">
        <input className="share-input" value={text} onChange={type} placeholder="$250 million" aria-label="Your guess, typed" maxLength={40} autoComplete="off" />
        <button type="submit" className="btn btn-primary" disabled={busy || !text.trim() || (mine && n === mine.amount)}>{mine ? "Change it" : "Guess"}</button>
        {children}
      </div>
    </form>
  );
}

// How it came out: everybody's pin on the line, and where the film really came in.
const LEVELS = 4, APART = 0.1;
function Pins({ made, says, said }) {
  const all = [made, ...said.map(g => g.amount)], lo = Math.min(...all) / 1.25, hi = Math.max(...all) * 1.25;
  const taken = Array(LEVELS).fill(-1);
  const pins = [...said].sort((a, b) => a.amount - b.amount).map(g => {
    const at = along(g.amount, lo, hi);
    const up = Math.max(0, taken.findIndex(x => at - x >= APART));                 // the lowest there's room at
    taken[up] = at;
    return { ...g, at, up };
  });
  const it = along(made, lo, hi);
  return (
    <div className="near-pins" style={{ "--it": it, "--ups": Math.max(0, ...pins.map(p => p.up)) }} aria-hidden="true">
      <span className="near-over" />
      {pins.map((p, i) => (
        <span key={p.user.id} className={`near-pin${p.winner ? " won" : ""}${p.over ? " over" : ""}`} style={{ "--at": p.at, "--up": p.up, "--n": i }}><Avatar user={p.user} size={26} /></span>
      ))}
      <span className={`near-made${it > 0.7 ? " left" : it < 0.3 ? " right" : ""}`}>{says}</span>
    </div>
  );
}

function CameOut({ c }) {
  const won = c.said.filter(g => g.winner), rest = c.said.filter(g => !g.winner);
  return (
    <>
      <About film={c.film}>
        <p className="near-ask"><strong>{c.film.title}</strong> ({c.film.year}) made <strong className="near-gold"><RollUp>{c.made_says}</RollUp></strong> worldwide.</p>
        <p role="status">{won.length ? <>{won.map((g, i) => <span key={g.user.id}>{i > 0 && " and "}<PersonLink user={g.user} /></span>)} came closest, with {won[0].says}.{won[0].earned > 0 && ` +${won[0].earned} 🍿`}</>
          : c.said.length ? "Everybody went over." : "Nobody guessed."}</p>
      </About>
      {c.said.length > 0 && <Pins made={c.made} says={c.made_says} said={c.said} />}
      {rest.length > 0 && (
        <ul className="near-rest" aria-label="Everybody else">
          {rest.map(g => <li key={g.user.id}><Avatar user={g.user} size={20} /> {g.user.name} <strong>{g.says}</strong>{g.over && <span className="ui-hint">over</span>}</li>)}
        </ul>
      )}
      <ShareResult send={c.send} />
    </>
  );
}

// Starting one: the film you're dealt, or another, and when it closes.
function StartOne({ apiBase, groupId, film: first, busy, onStart, onClose }) {
  const [film, setFilm] = useState(first);
  const [closes, setCloses] = useState("tonight");
  const [dealing, setDealing] = useState(false);
  const announce = useAnnounce();
  async function another() {
    setDealing(true);
    try { const { film: next } = await deal(apiBase, groupId, film.id); if (next) setFilm(next); }
    catch { /* the one they have will do */ }
    finally { setDealing(false); }
  }
  return (
    <>
      <About film={film}>
        {asks(film)}
        <p className="ui-hint">Everybody guesses, you too. Whoever comes closest without going over wins a kernel for each person who took part, up to 5.</p>
        <button type="button" className="btn btn-sm" disabled={busy || dealing} onClick={another}>Another film</button>
      </About>
      <span className="share-label">Closes</span>
      <Segmented label="Closes" options={CLOSES} value={closes} onChange={v => v && setCloses(v)} />
      <AnnounceChoice announce={announce} note="Then it waits on everybody's Play page." />
      <div className="near-say">
        <button type="button" className="btn btn-primary" disabled={busy || dealing} onClick={() => onStart({ film: film.id, deadline: closes, ...(announce.canAnnounce ? { announce: announce.post } : {}) })}>Start it</button>
        <button type="button" className="btn btn-ghost" disabled={busy} onClick={onClose}>Never mind</button>
      </div>
    </>
  );
}

const deal = (apiBase, groupId, but) => getJson(`${apiBase}/api/closest?group_id=${groupId}&deal=1${but ? `&but=${but}` : ""}`, { cache: false });

export default function Closest({ apiBase, groupId }) {
  const loaded = useJson(groupId ? `${apiBase}/api/closest?group_id=${groupId}` : null, { refreshOn: "kernels" });
  const [now, setNow] = useState(null);                                           // what the last thing you did left it as
  const [film, setFilm] = useState(null);                                         // the one you've been dealt, starting one
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const data = now || loaded.data;
  if (!data || (!data.enabled && !data.on)) return null;                          // (Challenges says when it's off, or won't load)
  const { on, last, takes_part: joins } = data;

  async function doing(work) {
    setBusy(true);
    setError("");
    try { await work(); }
    catch (e) { setError(e.data?.error || "That didn't work. Try again."); }
    finally { setBusy(false); }
  }
  const did = d => { setNow(d); setFilm(null); changed("kernels"); };
  const post = (path, body) => doing(async () => did(await send(`${apiBase}/api/closest${path}`, "POST", body)));
  const start = () => doing(async () => {
    const { film: dealt } = await deal(apiBase, groupId);
    if (dealt) setFilm(dealt);
    else setError("There's no film to guess about yet. Try again tomorrow.");
  });
  return (
    <Panel tone={on || film ? "gold" : undefined} className="near" title="Closest without going over"
           hint={on ? `Closes ${untilText(on.closes_at)}. ${on.guesses ? `${on.guesses} guess${on.guesses === 1 ? "" : "es"}` : "No guesses yet"}` : !film && !last && "One film, everybody guesses what it made"}
           actions={!on && !film && joins && <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={start}>{last ? "Start another" : "Start one"}</button>}>
      {on ? (
        <>
          <About film={on.film}>
            {asks(on.film)}
            <p className="ui-hint">{on.mine ? <>You said <strong>{on.mine.says}</strong>. You can change it until it closes.</> : "Whoever comes closest without going over wins."} Nobody sees a guess until then.</p>
          </About>
          {joins && (
            <Guess key={on.id} mine={on.mine} busy={busy} onGuess={guess => post(`/${on.id}/guess`, { guess })}>
              {on.can_cancel && <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => post(`/${on.id}/cancel`, {})}>Call it off</button>}
            </Guess>
          )}
        </>
      ) : film ? <StartOne key={film.id} apiBase={apiBase} groupId={groupId} film={film} busy={busy} onClose={() => setFilm(null)} onStart={what => post("", { group_id: groupId, ...what })} />
        : last && <CameOut c={last} />}
      <ActionError>{error}</ActionError>
    </Panel>
  );
}
