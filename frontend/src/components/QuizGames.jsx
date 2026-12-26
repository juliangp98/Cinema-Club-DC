import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import ActionError from "../ui/ActionError";
import Icon from "../ui/Icon";
import Panel from "../ui/Panel";
import Poster from "../ui/Poster";
import Select from "../ui/Select";
import ShareResult from "../ui/ShareResult";
import { Segmented } from "../ui/TicketRow";
import Loading, { LoadError } from "../ui/Loading";
import Question, { Choices as Answers } from "../ui/Question";
import { changed, getJson, send, useJson } from "../api";
import { count } from "../names";
import { keep, recall } from "../storage";
import { RollUp } from "../ui/motion";
import Connect from "./puzzles/Connect";
import SuggestPuzzle from "./SuggestPuzzle";
import "./puzzles/puzzles.css";

// The quiz games (R15, quizzes.py): each its own switch in Club settings.
// QUIZ_GAMES mirrors quizzes.GAMES for the settings switches; Play shows the
// ones that are on, each playing in place (privately — the same rounds as
// /play in Discord).
export const QUIZ_GAMES = [
  { key: "higher_lower", label: "Higher or lower",
    hint: "Did the next film come out before or after this one? Or did it make more, cost more, run longer, win more Oscars? +1 kernel for each right call, up to 5 a day. A miss ends the run." },
  { key: "who_said", label: "Who said it",
    hint: "A line from a film: which of its characters says it? Or finish the line: the end is missing. +1 kernel, up to 5 a day." },
  { key: "still", label: "Name the film",
    hint: "From a still, close up; or from its cast, a blurred poster, or a corner of five stills. The less you see, the more it pays: 3 kernels, then 2, then 1, up to 5 a day." },
  { key: "reviews", label: "Guess from the reviews",
    hint: "Name the film from a line of a review, one of your club's when there is one. Ask for another if you need it: it pays 3 kernels, then 2, then 1, up to 5 a day." },
  { key: "emoji", label: "Emoji plot",
    hint: "A film's story in emojis: which film is it? +1 kernel, up to 5 a day." },
];
const FROM = { club: "from a club member's Letterboxd diary", tmdb: "from a review on TMDB" };

// A film in a run of Higher or lower: its poster, and its year or whatever the run goes by ("$471M"). Once it's over, how
// the two measure up.
function Film({ f, by }) {
  const it = by === "year" ? f.year : f.says;
  return (
    <div className="quiz-film">
      <Poster movie={{ title: f.title, poster_url: f.poster_url }} className="quiz-film-poster" wide={84} />
      <span className="quiz-film-title">{f.title}{by !== "year" && f.year ? ` (${f.year})` : ""}</span>
      <span className="quiz-film-year">{it == null ? "?" : <RollUp>{it}</RollUp>}</span>
      {f.size !== undefined && <span className="quiz-film-bar" aria-hidden="true"><i style={{ width: `${Math.max(4, f.size * 100)}%` }} /></span>}
    </div>
  );
}

// How the last call went. In a challenge the kernels scored decide the
// winner (the pot is what changes hands), so they're the same 🍿.
function Result({ r }) {
  if (!r.last) return null;
  const [icon, says] = r.last.timeout ? ["clock", "Time ran out on that one."] : r.last.right ? ["check", `Right!${r.last.paid ? ` +${r.last.paid} 🍿` : ""}`]
    : ["cross", "Not quite."];
  return (
    <p className={`quiz-result ${icon}`} role="status">
      <Icon name={icon} size={16} /> {says}
      {r.done && !r.challenge && r.kind === "higher_lower" && ` Streak: ${r.score}.`}
    </p>
  );
}

// By anything but the year, what's asked and the two answers come with the round (backend/compare.py): the bot says the same.
function HigherLower({ r, busy, onAnswer }) {
  const it = r.current.year;                         // (a challenge's run is always by year)
  const w = r.words || { ask: `Did ${r.next.title} come out before or after ${it}?`, less: `Before ${it}`, more: `After ${it}` };
  const by = r.words ? r.by : "year";
  return (
    <>
      <div className="quiz-pair">
        <Film f={r.current} by={by} />
        <span className="quiz-vs" aria-hidden="true">vs</span>
        <Film f={r.next} by={by} />
      </div>
      <Result r={r} />
      {!r.done && r.words && <p className="quiz-ask">{w.ask}</p>}
      {!r.done && (
        <div className="quiz-answers" role="group" aria-label={w.ask}>
          <button type="button" className="btn btn-sm" disabled={busy} onClick={() => onAnswer("before")}>{w.less}</button>
          <button type="button" className="btn btn-sm" disabled={busy} onClick={() => onAnswer("after")}>{w.more}</button>
        </div>
      )}
      {!r.done && <p className="ui-hint">Streak: {r.challenge ? r.round_score : r.score}</p>}
      {w.note && <p className="ui-hint">{w.note}</p>}
    </>
  );
}

// Who says a line, or how it ends (`line`: it, without its end). Once it's over: who plays each of the characters,
// with their photos if there's one for all of them; or the whole line, and whose it is.
function WhoSaid({ r, busy, onAnswer }) {
  const film = <><strong>{r.film.title}</strong>{r.film.year ? ` (${r.film.year})` : ""}</>;
  return (
    <>
      <blockquote className="quiz-quote">“{r.quote || `${r.line} …`}”</blockquote>
      <p className="ui-hint">{!r.line ? <>Who says it in {film}?</> : r.done ? <>{r.by}, in {film}</> : <>How does it end, in {film}?</>}</p>
      <Answers q={r} picked={r.picked} off={busy} onPick={onAnswer} label={r.line ? "How it ends" : "Characters"} />
      <Result r={r} />
    </>
  );
}

// Which film it was, once it's over.
function Reveal({ r }) {
  if (!r.done || !r.film) return null;
  const { title, year, movie_id: id } = r.film;
  const named = <>{title}{year ? ` (${year})` : ""}</>;
  return (
    <div className="quiz-reveal">
      <Poster movie={r.film} className="quiz-film-poster" wide={84} />
      <p>It's <strong>{id ? <Link to={`/films/${id}`}>{named}</Link> : named}</strong>.</p>
    </div>
  );
}

function Choices({ r, busy, onAnswer }) {
  return <Answers q={r} picked={r.picked} off={busy} onPick={onAnswer} label="Which film?" />;
}

// What a right answer's worth: kernels, or points for somebody who isn't in a club.
const Worth = ({ r }) => (r.visitor ? `worth ${count(r.worth, "point")} now` : `worth ${r.worth} 🍿 now`);

// "Show more" for the games that pay by how much you needed (still, reviews): the round says what that's called.
function More({ r, busy, onAnswer }) {
  if (r.done || r.step >= r.steps) return null;
  return <button type="button" className="btn btn-sm" disabled={busy} onClick={() => onAnswer("more")}>{r.more} ({r.worth_next === r.worth ? "still" : "then"} worth {r.worth_next})</button>;
}

// Five of a film's cast, fifth billed first and the star last; a dark frame for each still to come.
function Billing({ r }) {
  return (
    <ol className="quiz-cast" aria-label="The cast, from fifth billed up">
      {Array.from({ length: r.steps }, (_, i) => {
        const who = r.faces[i];
        return (
          <li key={i} className={who ? "" : "hidden"} aria-hidden={!who}>
            {who ? <Poster movie={{ title: who.name, poster_url: who.photo }} className="quiz-face" wide={110} loading="eager" /> : <span className="quiz-face">{i === r.steps - 1 ? "The star" : ""}</span>}
            <span className="quiz-face-name">{who?.name || ""}</span>
          </li>
        );
      })}
    </ol>
  );
}

// An organizer or admin, after a still with the title in it: it won't be asked about again.
function NotThis({ r, busy, onNotThis }) {
  if (!r.not_this || !onNotThis) return null;
  const { out } = r.not_this;
  return (
    <div className="quiz-not">
      <button type="button" className="btn btn-sm" disabled={busy} onClick={() => onNotThis(!out)}>{out ? "Let it back in" : "Not this one"}</button>
      <span className="ui-hint">{out ? "This one won't come up again, for anyone." : "Is the title in the picture? This keeps it from coming up again."}</span>
    </div>
  );
}

// Name the film: from a still, close up; or its cast, a blurred poster, or a corner of five stills (quizzes.STILL_WAYS).
function Still({ r, busy, onAnswer, onNotThis, apiBase }) {
  const poster = r.mode === "poster", what = poster ? "poster" : "still";
  return (
    <>
      {r.faces ? <Billing r={r} />
        : <Poster className={poster ? "quiz-blurred" : "quiz-still"} wide={poster ? 260 : 560} loading="eager" alt={r.done ? `A ${what} from ${r.film.title}` : poster ? "A poster, blurred" : "A still, close up"}
                  movie={{ poster_url: `${apiBase}${r.image}`, title: r.done ? r.film.title : `This ${what} won't load` }} />}
      {!r.done && <p className="ui-hint">Step {r.step} of {r.steps}, <Worth r={r} /></p>}
      {!r.done && <p className="quiz-ask">{r.ask}</p>}
      <Choices r={r} busy={busy} onAnswer={onAnswer} />
      <More r={r} busy={busy} onAnswer={onAnswer} />
      <Result r={r} />
      <Reveal r={r} />
      <NotThis r={r} busy={busy} onNotThis={onNotThis} />
    </>
  );
}

function Reviews({ r, busy, onAnswer }) {
  return (
    <>
      <ol className="quiz-clues">
        {r.clues.map((c, i) => <li key={i}><q>{c.text}</q> <span className="ui-hint">— {FROM[c.from]}</span></li>)}
      </ol>
      {!r.done && <p className="ui-hint">Worth {r.worth} 🍿 now</p>}
      <Choices r={r} busy={busy} onAnswer={onAnswer} />
      <More r={r} busy={busy} onAnswer={onAnswer} />
      <Result r={r} />
      <Reveal r={r} />
    </>
  );
}

function EmojiPlot({ r, busy, onAnswer }) {
  return (
    <>
      <p className="quiz-emojis" aria-label={`Emoji plot: ${r.emojis}`}>{r.emojis}</p>
      <Choices r={r} busy={busy} onAnswer={onAnswer} />
      <Result r={r} />
      <Reveal r={r} />
    </>
  );
}

// A trivia question in a challenge (solo trivia has its own card, TriviaCard).
function Trivia({ r, busy, onAnswer }) {
  return (
    <>
      {r.difficulty && <p className="trivia-what"><span className="ui-badge">{r.what}</span><span className="ui-badge">{r.difficulty}</span></p>}
      <Question q={r} picked={r.picked} off={busy} onAnswer={onAnswer} keys />
      <Result r={r} />
    </>
  );
}

// Two films to connect, only in a challenge: the puzzle's own board (puzzles/Connect.jsx), a move at a time.
function Pair({ r, busy, onAnswer }) {
  return (
    <>
      <Result r={r} />
      <Connect play={{ ...r.play, done: r.done }} busy={busy} onMove={m => onAnswer(m.pick ? `p${m.pick}` : m.back ? "undo" : "end")} />
    </>
  );
}

// Each game's round display — the quiz games here and challenges (ChallengePage) show the same.
export const ROUNDS = { higher_lower: HigherLower, who_said: WhoSaid, still: Still, reviews: Reviews, emoji: EmojiPlot,
                        trivia: Trivia, connect: Pair };

// The ways to play a game, between rounds: a few side by side, more in a list.
function Ways({ modes, value, onChange }) {
  if (modes.length > 4) return <Select label="How to play" options={modes} value={value} onChange={onChange} />;
  return <Segmented label="How to play" options={modes.map(m => ({ status: m.value || "usual", label: m.label }))}
                    value={value || "usual"} onChange={v => v && onChange(v === "usual" ? "" : v)} />;
}

// The best run of Higher or lower on this device, for somebody who isn't in a club.
const BEST = "cinemaclub_open_best";

// One game, played in place. `modes`: the ways to play it, where the game itself doesn't say (Higher or lower's
// page); `more`: a link under it (to the game's own page). `open`: for anybody, with no club (pages/OpenPlay.jsx):
// the same games from /api/open, with nothing earned.
export function Game({ g, apiBase, groupId, modes = g.modes || [], more = null, open = false }) {
  const base = `${apiBase}/api/${open ? "open" : "quizzes"}`;
  const [best, setBest] = useState(() => (open ? parseInt(recall(BEST), 10) || 0 : g.best));
  const [r, setR] = useState(g.round);
  const [mode, setMode] = useState(g.round?.mode || "");
  const [busy, setBusy] = useState(false);           // "start" (a new round coming) or "answer"
  const [error, setError] = useState(null);
  const played = useRef(false);                      // you've done something here: the list you came with is old news
  const sending = useRef(false);                     // a second tap is the same one
  useEffect(() => { if (!played.current) setR(g.round); }, [g.round]);
  async function call(path, body) {
    if (sending.current) return;
    sending.current = played.current = true;
    setBusy(path);
    setError(null);
    try {
      const next = await send(`${base}/${path}`, "POST", open ? body : { group_id: groupId, ...body });
      setR(next);
      if (open && next.kind === "higher_lower" && next.score > best) { setBest(next.score); keep(BEST, next.score); }
      if (path === "answer" && next.last?.paid) changed("kernels");      // your total, the month's board and the movers catch up
      if (path === "answer" && next.done) changed("games");               // and the game's page
    } catch (e) {
      // The round moved on somewhere else (Discord, another tab): show where it is.
      if (path === "answer" && e.status >= 400 && e.status < 500) await catchUp();
      if (e.data?.code !== "stale") setError(e.data?.error || "Couldn't do that. Try again.");
    } finally {
      sending.current = false;
      setBusy(false);
    }
  }
  async function catchUp() {
    const now = await getJson(open ? base : `${base}?group_id=${groupId}`, { cache: false }).catch(() => null);
    if (now) setR(now.games.find(x => x.kind === g.kind)?.round || null);
  }
  const Round = ROUNDS[g.kind];
  const between = (!r || r.done) && !(g.nothing && !r);
  return (
    <Panel tone="gold" className="quiz-game" title={`${g.label}${r?.mode_label ? `, ${r.mode_label}` : ""}`}
           hint={open ? (g.by_step ? "3, 2 or 1 points" : g.kind === "higher_lower" && best > 0 ? `Your best run here: ${best}` : null)
             : `${g.by_step ? "3, 2 or 1 🍿" : `+${g.each} 🍿 a right call`}, ${r ? r.left_today : g.cap - g.earned_today} left today${g.best && !g.by_step ? `, best ${g.best}` : ""}`}
           aside={!between && r && !r.done && (
             <button type="button" className="btn btn-sm" disabled={!!busy} onClick={() => call("start", { kind: g.kind, new: true, ...(r.mode ? { mode: r.mode } : {}) })}>New one</button>
           )}
           actions={between && (
             <button type="button" className="btn btn-sm btn-primary" disabled={!!busy}
                     onClick={() => call("start", { kind: g.kind, ...(mode ? { mode } : {}) })}>
               {r ? "Play again" : "Play"}
             </button>
           )}>
      {busy === "start" ? <Loading context="games" label="Setting up a round" compact />
        : <>
          {!r && <p className="ui-hint">{g.blurb}{g.nothing && ` ${g.nothing}`}</p>}
          {r && <Round r={r} busy={!!busy} apiBase={apiBase} onAnswer={choice => call("answer", { round_id: r.id, choice, turn: r.turn })}
                       onNotThis={out => call("not-this", { round_id: r.id, out })} />}
          {r?.done && <ShareResult send={r.send} />}
          {between && modes.length > 1 && <Ways modes={modes} value={mode} onChange={setMode} />}
        </>}
      <ActionError>{error}</ActionError>
      {more && <p className="ui-hint quiz-more">{more}</p>}
    </Panel>
  );
}

export default function QuizGames({ apiBase, groupId, canRun }) {
  const { data, error, reload } = useJson(groupId ? `${apiBase}/api/quizzes?group_id=${groupId}` : null);
  const [writing, setWriting] = useState(false);     // an emoji puzzle of your own
  if (!data) return error ? <LoadError what="the games" onRetry={reload} /> : <Loading context="games" compact />;
  if (!data.games.length) {
    return canRun ? (
      <p className="ui-note">No quiz games are on yet. <Link to="/club?tab=settings&page=games">Turn them on in Club settings</Link></p>
    ) : <p className="ui-note">No quiz games are on in this club yet.</p>;
  }
  return (
    <div className="quiz-games">
      {data.games.map(g => (
        <Game key={g.kind} g={g} apiBase={apiBase} groupId={groupId}
              more={g.kind === "higher_lower" ? <Link to="/play/games/higher-lower">More ways to play, your runs and the club's best →</Link>
                : g.suggest && <button type="button" className="linkish" onClick={() => setWriting(true)}>Suggest a puzzle</button>} />
      ))}
      {writing && <SuggestPuzzle apiBase={apiBase} groupId={groupId} onClose={() => setWriting(false)} />}
    </div>
  );
}
