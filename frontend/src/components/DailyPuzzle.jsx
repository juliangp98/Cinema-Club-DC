import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { changed, getJson, send, useJson } from "../api";
import { longDayDate } from "../dates";
import { count } from "../names";
import { SITE_NAME, SITE_URL } from "../site";
import ActionError from "../ui/ActionError";
import Avatar from "../ui/Avatar";
import CopyButton from "../ui/CopyButton";
import Icon from "../ui/Icon";
import Loading, { LoadError } from "../ui/Loading";
import Panel from "../ui/Panel";
import PersonLink from "../ui/PersonLink";
import Poster from "../ui/Poster";
import { RollUp } from "../ui/motion";
import { ROUNDS } from "./QuizGames";
import Connect from "./daily/Connect";
import Grid from "./daily/Grid";
import Marquee from "./daily/Marquee";
import Timeline from "./daily/Timeline";
import { filmed } from "./daily/film";
import "./daily/daily.css";

// The day's puzzle (backend/daily.py): one a day, the same for everybody, with an account or without. Which game it is goes
// by the day of the week, so each has its piece here, and all of them the same way in, the same end and the same clock.
//   DeepCuts    five times, name a film that fits: the fewer people know it, the deeper the lift goes
//   FourReels   sixteen posters, four hidden groups of four
//   DailyRun    Higher or lower, ten calls, a miss ends it
// and in daily/: Grid, Connect, Marquee and Timeline.
// `groupId`: a member's club, where it pays kernels. Without one it's played for its own sake.

// ─── Deep cuts ───────────────────────────────────────────────────────────────

// The old cinema, five floors down, with the posters of what you found on each. `at`: the floor the lift's on (null: the street).
function Lift({ floors, log, at }) {
  return (
    <div className="lift" style={{ "--at": at == null ? 0 : at + 1 }}>
      <span className="lift-car" aria-hidden="true"><Icon name="stub" size={16} /></span>
      <ol className="lift-floors">
        <li className="lift-street" aria-hidden="true"><span className="lift-name">Street</span></li>
        {floors.map((f, i) => (
          <li key={f.name} className={i === at ? "here" : ""}>
            <span className="lift-name">{f.name}</span>
            <span className="lift-found">
              {log.map((x, n) => x.film?.floor === i && <Poster key={n} movie={x.film} className="lift-poster" wide={40} alt={filmed(x.film)} />)}
            </span>
            <span className="lift-points">{f.points}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}

// The seconds that are left, by this browser's clock: the server's is the one that counts.
function useCountdown(left, onEnd) {
  const [now, setNow] = useState(left);
  const end = useRef(onEnd);
  useEffect(() => { end.current = onEnd; });
  useEffect(() => {
    const ends = Date.now() + left * 1000;
    setNow(left);
    const timer = setInterval(() => {
      const s = Math.max(0, (ends - Date.now()) / 1000);
      setNow(s);
      if (s <= 0) { clearInterval(timer); end.current(); }
    }, 200);
    return () => clearInterval(timer);
  }, [left]);
  return now;
}

function CutQuestion({ q, seconds, busy, onMove }) {
  const [text, setText] = useState("");
  const box = useRef(null);
  // Out of time: what's in the box is their answer, and if that isn't one either, it's over.
  const again = useRef(null);
  useEffect(() => () => clearTimeout(again.current), []);
  async function over(said) {
    const now = said && (await onMove({ say: said }));
    if (now && !now.play.question) return;
    if (!(await onMove({ skip: true }))) again.current = setTimeout(over, 4000);      // the site couldn't be reached: it has to hear about it, or this one never ends
  }
  const left = useCountdown(q.left, () => over(text.trim()));
  useEffect(() => { box.current?.focus(); }, [q.ask]);
  useEffect(() => { if (q.not_one) setText(""); }, [q]);
  return (
    <form className="cut-question" onSubmit={e => { e.preventDefault(); if (text.trim()) onMove({ say: text }); }}>
      <div className="cut-ask">
        {q.photo && <Poster movie={{ title: q.name, poster_url: q.photo }} className="cut-photo" wide={92} loading="eager" />}
        <p className="trivia-q">{q.ask}</p>
      </div>
      <div className={`cut-clock${left <= 10 ? " low" : ""}`} aria-hidden="true"><i style={{ width: `${100 * left / seconds}%` }} /></div>
      <div className="cut-say">
        <input ref={box} className="share-input" value={text} onChange={e => setText(e.target.value)} maxLength={150} aria-label="A film" placeholder="A film's title"
               autoComplete="off" autoCorrect="off" spellCheck={false} enterKeyHint="send" />
        <button type="submit" className="btn btn-primary" disabled={busy || !text.trim()}>Say it</button>
        <button type="button" className="btn" disabled={busy} onClick={() => onMove({ skip: true })}>Skip</button>
      </div>
      <p className="ui-hint" role="status">{q.not_one ? `“${q.not_one}” doesn't fit. Try another.` : `${Math.ceil(left)} seconds. Wrong ones only cost you time.`}</p>
    </form>
  );
}

// How a question went: where that film took you, and how deep it could have gone.
function CutAnswer({ x, floors }) {
  const why = x.how === "time" ? "Out of time." : "Skipped.";
  return (
    <div className="cut-answer">
      <p className="ui-hint">{x.ask}</p>
      {x.film ? (
        <div className="quiz-reveal">
          <Poster movie={x.film} className="quiz-film-poster" wide={84} />
          <p><strong>{filmed(x.film)}</strong><br />{floors[x.film.floor].name}, {x.film.points} points</p>
        </div>
      ) : <p className="quiz-result cross"><Icon name="cross" size={16} /> {why}</p>}
      {x.deepest.length > 0 && (
        <div className="cut-deepest">
          <span className="ui-hint">Some of the deepest, of the {x.fit} that fit</span>
          <ul>{x.deepest.map(f => <li key={filmed(f)}><Poster movie={f} className="cut-poster" wide={60} alt="" /><span>{filmed(f)}</span></li>)}</ul>
        </div>
      )}
    </div>
  );
}

function DeepCuts({ play, busy, onMove }) {
  const { log, floors, n, of, question } = play;
  const last = log.at(-1), found = log.filter(x => x.film).map(x => x.film.floor);
  const at = !found.length ? null : play.done ? Math.max(...found) : found.at(-1);      // over: as deep as they got
  return (
    <div className={`deep-cuts${question ? " asking" : ""}`}>
      <Lift floors={floors} log={log} at={at} />
      <div className="cut-side">
        <p className="cut-score"><RollUp>{play.points}</RollUp> <span className="ui-hint">{play.points === 1 ? "point" : "points"}{play.done ? "" : question ? `, question ${n + 1} of ${of}` : `, ${count(of - n, "question")} to go`}</span></p>
        {question ? <CutQuestion key={n} q={question} seconds={play.seconds} busy={busy} onMove={onMove} />
          : <>
            {!play.done && last && <CutAnswer x={last} floors={floors} />}
            {!play.done && <p><button type="button" className="btn btn-primary" disabled={busy} onClick={() => onMove({ go: true })}>{n ? "Next question" : "Show the first question"}</button></p>}
            {!play.done && !n && <p className="ui-hint">You get {play.seconds} seconds for each, from the moment you see it.</p>}
            {play.done && log.map((x, i) => <CutAnswer key={i} x={x} floors={floors} />)}
          </>}
      </div>
    </div>
  );
}

// ─── Four reels ──────────────────────────────────────────────────────────────

const LAST = { found: "That's a group.", three: "Three of those go together.", no: "Not a group." };

function FourReels({ play, busy, onMove }) {
  const [picked, setPicked] = useState([]);
  const [order, setOrder] = useState(null);                 // shuffled here only
  const tiles = order ? order.map(id => play.tiles.find(t => t.id === id)).filter(Boolean) : play.tiles;
  useEffect(() => { setPicked(now => now.filter(id => play.tiles.some(t => t.id === id))); }, [play.tiles]);
  const tap = id => setPicked(now => (now.includes(id) ? now.filter(x => x !== id) : now.length < 4 ? [...now, id] : now));
  const shuffle = () => setOrder(tiles.map(t => [Math.random(), t.id]).sort((a, b) => a[0] - b[0]).map(x => x[1]));
  return (
    <div className="four-reels">
      {play.groups.map(g => (
        <section key={g.n} className={`reel reel-${g.n}${g.found ? "" : " missed"}`} aria-label={g.name}>
          <strong className="reel-name">{g.name}</strong>
          <ul>{g.films.map(f => <li key={f.id}><Poster movie={f} className="reel-poster" wide={60} alt="" /><span>{filmed(f)}</span></li>)}</ul>
        </section>
      ))}
      {tiles.length > 0 && (
        <div className="reel-tiles" role="group" aria-label="Films">
          {tiles.map(t => (
            <button key={t.id} type="button" className={`reel-tile${picked.includes(t.id) ? " on" : ""}`} aria-pressed={picked.includes(t.id)} disabled={busy} onClick={() => tap(t.id)}>
              <Poster movie={t} fill className="reel-tile-poster" wide={120} loading="eager" />
              <span className="reel-tile-title">{t.title}</span>
            </button>
          ))}
        </div>
      )}
      {!play.done && (
        <div className="reel-foot">
          <p className="reel-left" role="status">
            {play.last && <strong>{LAST[play.last]} </strong>}
            <span className="ui-hint">{count(play.left, "mistake")} left</span>
          </p>
          <div className="reel-actions">
            <button type="button" className="btn btn-primary" disabled={busy || picked.length < 4} onClick={() => onMove({ pick: picked })}>Submit</button>
            <button type="button" className="btn" disabled={busy} onClick={shuffle}>Shuffle</button>
            <button type="button" className="btn" disabled={busy || !picked.length} onClick={() => setPicked([])}>Clear</button>
          </div>
        </div>
      )}
    </div>
  );
}

// ─── The daily run ───────────────────────────────────────────────────────────

function DailyRun({ play, busy, onMove }) {
  const Round = ROUNDS.higher_lower;
  return (
    <div className="daily-run">
      <ol className="run-steps" aria-label={`${play.right} of ${play.of} right`}>
        {Array.from({ length: play.of }, (_, i) => <li key={i} className={i < play.right ? "got" : play.done && i === play.right ? "missed" : ""} />)}
      </ol>
      <Round r={{ ...play, kind: "higher_lower", score: play.right }} busy={busy} onAnswer={choice => onMove({ choice })} />
    </div>
  );
}

const GAMES = { deep_cuts: DeepCuts, four_reels: FourReels, run: DailyRun, grid: Grid, connect: Connect, marquee: Marquee, timeline: Timeline };

// ─── The end, and all of it ──────────────────────────────────────────────────

// How it went, how that compares, and something to send somebody: it gives nothing away.
function Results({ p, member }) {
  const { play, results } = p;
  const { everyone, club, streak } = results;
  const day = longDayDate(`${p.day}T12:00`);
  const copy = `${SITE_NAME}, ${day}\n${p.label}: ${play.said}\n${SITE_URL}/play/daily`;
  return (
    <div className="daily-results">
      <p className="daily-said">You {play.said}.{play.earned > 0 && ` +${play.earned} 🍿`}</p>
      {everyone && <p>Better than {everyone.beat}% of the {count(everyone.others, "other person").replace("persons", "people")} who&apos;ve played today&apos;s.</p>}
      {streak > 1 && <p className="ui-hint">{streak} days in a row.</p>}
      {member && club.length > 0 && (
        <ol className="play-board daily-board" aria-label="The club">
          {club.map(r => (
            <li key={r.user.id} className={r.you ? "me" : ""}>
              <Avatar user={r.user} size={26} link />
              <span className="daily-board-name"><PersonLink user={r.user} /> <span className="ui-hint">{r.said}</span></span>
            </li>
          ))}
        </ol>
      )}
      <p className="daily-next"><CopyButton text={copy} label="Copy my result" /> <span className="ui-hint">The next one&apos;s up after midnight.</span></p>
    </div>
  );
}

export default function DailyPuzzle({ apiBase, groupId = null, canRun = false }) {
  const base = `${apiBase}/api/daily`, url = groupId ? `${base}?group_id=${groupId}` : base;
  const { data, error, reload } = useJson(url);
  const [mine, setMine] = useState(undefined);              // where you are, once you've done something here (null: there's none anymore)
  const [busy, setBusy] = useState(false);
  const [trouble, setTrouble] = useState(null);
  const sending = useRef(false);                            // a second tap is the same one
  const p = mine === undefined ? data?.puzzle : mine;
  const at = useRef(null);                                  // the same, for a move that follows on another before it's drawn
  at.current = p;
  const show = puzzle => { at.current = puzzle; setMine(puzzle); };

  async function move(what) {
    if (sending.current) return null;
    sending.current = true;
    setBusy(true);
    setTrouble(null);
    try {
      const { puzzle } = await send(base, "POST", { ...(groupId ? { group_id: groupId } : {}), day: at.current.day, ...(at.current.play ? { turn: at.current.play.turn } : {}), ...what });
      show(puzzle);
      if (puzzle.play.done) { changed("kernels"); changed("games"); }
      return puzzle;
    } catch (e) {
      // It moved on somewhere else (Discord, another tab), or it's another day: show where it is.
      if (e.status >= 400 && e.status < 500) {
        const now = await getJson(url, { cache: false }).catch(() => null);
        if (now) show(now.puzzle);
      }
      if (e.data?.code !== "stale") setTrouble(e.data?.error || "Couldn't do that. Try again.");
      return null;
    } finally {
      sending.current = false;
      setBusy(false);
    }
  }

  if (error?.data?.code === "off") {
    return <p className="ui-note">The day&apos;s puzzle is off in this club.{canRun && <> <Link to="/club?tab=settings&page=games">Turn it on in Club settings</Link></>}</p>;
  }
  if (!data) return error ? <LoadError what="today's puzzle" onRetry={reload} /> : <Loading context="games" compact />;
  if (!p) return <p className="ui-note">There&apos;s no puzzle today. There&apos;ll be one tomorrow.</p>;
  const Game = GAMES[p.kind];
  if (!Game) return <p className="ui-note">Reload the page to get today&apos;s puzzle.</p>;      // a game newer than this copy of the site
  return (
    <Panel tone="gold" className="daily-puzzle" title={p.label} hint={`${longDayDate(`${p.day}T12:00`)}${p.most > 0 && !p.play?.done ? `, up to ${p.most} 🍿` : ""}`}
           actions={!p.play && <button type="button" className="btn btn-primary" disabled={busy} onClick={() => move({ start: true })}>Play</button>}>
      {!p.play && <p className="ui-hint">{p.blurb} Everyone gets the same one, once.</p>}
      {p.results && <Results p={p} member={!!groupId} />}
      {p.play && <Game play={p.play} busy={busy} onMove={move} />}
      <ActionError>{trouble}</ActionError>
    </Panel>
  );
}
