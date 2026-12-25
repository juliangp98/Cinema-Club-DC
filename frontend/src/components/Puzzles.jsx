import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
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
import Connect from "./puzzles/Connect";
import Grid from "./puzzles/Grid";
import Marquee from "./puzzles/Marquee";
import Timeline from "./puzzles/Timeline";
import TitleBox, { saying } from "./puzzles/TitleBox";
import { filmed } from "./puzzles/film";
import { PUZZLE_ICONS } from "./puzzles/icons";
import "./puzzles/puzzles.css";

// The puzzles (backend/puzzles.py): one a day, the same for everybody, and any of the games any time; with an account or
// without. Each game has its piece, and all of them the same way in and the same end.
//   DeepCuts    five times, name a film that fits: the fewer people know it, the deeper the lift goes
//   FourReels   sixteen posters, four hidden groups of four
//   DailyRun    Higher or lower, ten calls, a miss ends it
// and in puzzles/: Grid, Connect, Marquee and Timeline.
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

function CutQuestion({ q, seconds, busy, onMove, apiBase }) {
  const box = useRef(null), held = useRef(null), again = useRef(null);
  useEffect(() => () => clearTimeout(again.current), []);
  // Out of time: what's in the box is their answer, and if that isn't one either, it's over.
  async function over(said) {
    const now = said?.text && (await onMove(saying(said)));
    if (now && !now.play.question) return;
    if (!(await onMove({ skip: true }))) again.current = setTimeout(over, 4000);      // the site couldn't be reached: it has to hear about it, or this one never ends
  }
  const left = useCountdown(q.left, () => over(held.current));
  useEffect(() => { box.current?.focus(); }, [q.ask]);
  return (
    <div className="cut-question">
      <div className="cut-ask">
        {q.photo && <Poster movie={{ title: q.name, poster_url: q.photo }} className="cut-photo" wide={92} loading="eager" />}
        <p className="trivia-q">{q.ask}</p>
      </div>
      <div className={`cut-clock${left <= 10 ? " low" : ""}`} aria-hidden="true"><i style={{ width: `${100 * left / seconds}%` }} /></div>
      <TitleBox apiBase={apiBase} label="A film" box={box} held={held} clear={q.not_one && q.left} busy={busy} onSay={said => onMove(saying(said))}>
        <button type="button" className="btn" disabled={busy} onClick={() => onMove({ skip: true })}>Skip</button>
      </TitleBox>
      <p className="ui-hint" role="status">{q.not_one ? `“${q.not_one}” doesn't fit. Try another.` : `${Math.ceil(left)} seconds. Wrong ones only cost you time.`}</p>
    </div>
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

function DeepCuts({ play, busy, onMove, apiBase }) {
  const { log, floors, n, of, question } = play;
  const last = log.at(-1), found = log.filter(x => x.film).map(x => x.film.floor);
  const at = !found.length ? null : play.done ? Math.max(...found) : found.at(-1);      // over: as deep as they got
  return (
    <div className={`deep-cuts${question ? " asking" : ""}`}>
      <Lift floors={floors} log={log} at={at} />
      <div className="cut-side">
        <p className="cut-score"><RollUp>{play.points}</RollUp> <span className="ui-hint">{play.points === 1 ? "point" : "points"}{play.done ? "" : question ? `, question ${n + 1} of ${of}` : `, ${count(of - n, "question")} to go`}</span></p>
        {question ? <CutQuestion key={n} q={question} seconds={play.seconds} busy={busy} onMove={onMove} apiBase={apiBase} />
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
function Results({ p, member, today }) {
  const { play, results } = p;
  const { everyone, club, streak } = results;
  const copy = today && `${SITE_NAME}, ${longDayDate(`${p.day}T12:00`)}\n${p.label}: ${play.said}\n${SITE_URL}/play/puzzles`;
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
      {today && <p className="daily-next"><CopyButton text={copy} label="Copy my result" /> <span className="ui-hint">The next one&apos;s up after midnight.</span></p>}
    </div>
  );
}

// Answers it wouldn't take, that somebody's sure about: they go to whoever runs the home club (backend/should_count.py).
const HEARD = { true: "It counts now.", false: "Checked: it doesn't count.", null: "Sent. If it's right, your score is put right too." };

function Refused({ rows, over, busy, onSend }) {
  const some = over ? rows : rows.slice(0, 1);               // in the middle of it, only the last thing they said
  return (
    <ul className="puzzle-refused" aria-label="Answers it wouldn't take">
      {some.map(r => (
        <li key={r.n}>
          <span>“{r.said}” <span className="ui-hint">{r.asked}</span></span>
          {r.sent ? <span className="ui-hint" role="status">{HEARD[r.ok]}</span>
            : <button type="button" className="btn btn-sm btn-ghost" disabled={busy} aria-label={`“${r.said}” should count`} onClick={() => onSend(r.n)}>That should count</button>}
        </li>
      ))}
    </ul>
  );
}

// One puzzle: the day's or, with `game`, yours of that game, with another whenever you like. `go`: begin at once (they've
// just pressed Play on the way here).
export function Puzzle({ apiBase, groupId = null, canRun = false, game = "", go = false }) {
  const base = `${apiBase}/api/puzzle`, asked = new URLSearchParams({ ...(groupId ? { group_id: groupId } : {}), ...(game ? { game } : {}) }).toString();
  const url = asked ? `${base}?${asked}` : base;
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
    setBusy(what.new || what.start ? "start" : "move");
    setTrouble(null);
    const { day, play } = at.current;
    try {
      const { puzzle } = await send(base, "POST", { ...(groupId ? { group_id: groupId } : {}), ...(game ? { game } : { day }), ...(play && !what.new ? { turn: play.turn } : {}), ...what });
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
  async function shouldCount(n) {
    setBusy("ask");
    setTrouble(null);
    try { show((await send(`${base}/ask`, "POST", { group_id: groupId, play: at.current.play.id, n })).puzzle); }
    catch (e) { setTrouble(e.data?.error || "Couldn't send that. Try again."); }
    setBusy(false);
  }
  const went = useRef(false);
  useEffect(() => { if (go && data?.puzzle && !data.puzzle.play && !went.current) { went.current = true; move({ start: true }); } }, [data]);   // eslint-disable-line react-hooks/exhaustive-deps

  if (error?.data?.code === "off") return <Off canRun={canRun} />;
  if (!data) return error ? <LoadError what={game ? "the puzzle" : "today's puzzle"} onRetry={reload} /> : <Loading context="games" compact />;
  if (!p) return <p className="ui-note">There&apos;s no puzzle today. There&apos;ll be one tomorrow.</p>;
  const Game = GAMES[p.kind];
  if (!Game) return <p className="ui-note">Reload the page to get this puzzle.</p>;      // a game newer than this copy of the site
  const today = !game, over = !!p.play?.done;
  const worth = p.most > 0 && !over && `up to ${p.most} 🍿${today ? "" : " left today"}`;
  const another = <button type="button" className={`btn${over ? " btn-primary" : " btn-sm"}`} disabled={!!busy} onClick={() => move({ new: true })}>{over ? "Another one" : "New one"}</button>;
  return (
    <Panel tone="gold" className="daily-puzzle" title={p.label} hint={[today && longDayDate(`${p.day}T12:00`), worth].filter(Boolean).join(", ")}
           aside={!today && p.play && !over && another}
           actions={p.play ? !today && over && another : <button type="button" className="btn btn-primary" disabled={!!busy} onClick={() => move({ start: true })}>Play</button>}>
      {busy === "start" ? <Loading context="games" label="Getting one ready" compact /> : <>
        {!p.play && <p className="ui-hint">{p.blurb} {today ? "Everyone gets the same one, once." : "As many as you like."}</p>}
        {p.results && <Results p={p} member={!!groupId} today={today} />}
        {p.play && <Game key={p.play.id} play={p.play} busy={!!busy} onMove={move} apiBase={apiBase} />}
        {p.refused?.length > 0 && <Refused rows={p.refused} over={over} busy={!!busy} onSend={shouldCount} />}
      </>}
      <ActionError>{trouble}</ActionError>
    </Panel>
  );
}

const Off = ({ canRun }) => (
  <p className="ui-note">The puzzles are off in this club.{canRun && <> <Link to="/club?tab=settings&page=games">Turn them on in Club settings</Link></>}</p>
);

// The addresses of the games any time: /play/puzzles/deep-cuts.
export const PUZZLE_PAGES = { "deep-cuts": "deep_cuts", "four-reels": "four_reels", "ten-in-a-row": "run", grid: "grid", connect: "connect", marquee: "marquee", timeline: "timeline" };
const pageOf = kind => `/play/puzzles/${Object.keys(PUZZLE_PAGES).find(k => PUZZLE_PAGES[k] === kind)}`;

// Any of them, any time, as tiles.
export function AnyTime({ apiBase, groupId = null }) {
  const { data, error, reload } = useJson(`${apiBase}/api/puzzles${groupId ? `?group_id=${groupId}` : ""}`, { refreshOn: "games" });
  if (error?.data?.code === "off") return null;                 // (the day's says so)
  if (!data) return error ? <LoadError what="the puzzles" onRetry={reload} /> : <Loading context="games" compact />;
  const games = data.games.filter(g => GAMES[g.kind]);
  return (
    <section className="any-time" aria-label="Any time">
      <h2 className="ui-panel-title">Any time <span className="ui-hint">{data.left > 0 ? `As many as you like. ${data.left} 🍿 left to earn today` : "As many as you like"}</span></h2>
      <ul className="play-tiles">
        {games.map(g => (
          <li key={g.kind}>
            <Link to={pageOf(g.kind)} state={{ go: true }} className={`play-tile${g.open ? " hot" : ""}`}>
              <span className="play-tile-icon"><Icon name={PUZZLE_ICONS[g.kind] || "puzzle"} size={24} /></span>
              <span className="play-tile-name">{g.label}</span>
              <span className="play-tile-line">{g.open ? "Go on with yours" : g.blurb}</span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

// Play's Puzzles page: the day's, and all of them any time; or (`game`, from the address) one of those by itself.
export default function PuzzlesPage({ apiBase, groupId = null, canRun = false, game = null }) {
  const { state } = useLocation();
  const kind = PUZZLE_PAGES[game];
  if (kind) {
    return (
      <div className="game-page">
        <p className="game-back"><Link to="/play/puzzles">‹ All the puzzles</Link></p>
        <Puzzle key={`${groupId}:${kind}`} apiBase={apiBase} groupId={groupId} canRun={canRun} game={kind} go={!!state?.go} />
      </div>
    );
  }
  return (
    <div className="game-page">
      <Puzzle key={groupId} apiBase={apiBase} groupId={groupId} canRun={canRun} />
      <AnyTime apiBase={apiBase} groupId={groupId} />
    </div>
  );
}
