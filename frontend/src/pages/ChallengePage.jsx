import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { changed, getJson, send } from "../api";
import usePolling from "../usePolling";
import ActionError from "../ui/ActionError";
import PageHeader from "../ui/PageHeader";
import Panel from "../ui/Panel";
import Avatar from "../ui/Avatar";
import Icon from "../ui/Icon";
import PersonLink from "../ui/PersonLink";
import ShareResult from "../ui/ShareResult";
import Loading, { LoadError } from "../ui/Loading";
import { dayDateAt } from "../dates";
import ChallengeResults from "../components/ChallengeResults";
import { ROUNDS } from "../components/QuizGames";
import { untilText } from "../components/PollList";
import { Backing, STATUS_WORDS, challengeStatus, clockLine, lengthLine, netClass, signed, stakesLine, whoSits } from "../components/Challenges";
import WayIn from "../components/WayIn";
import SendLink from "../ui/SendLink";
import { count } from "../names";
import { askFirst } from "../ui/ask";
import "./Challenges.css";

// When a question's time is up on this device's own clock, whatever that says:
// counted from the time the server says is left.
const endOf = q => (q.left_ms != null ? Date.now() + q.left_ms : new Date(q.ends_at).getTime());
const secondsLeft = end => Math.max(0, Math.ceil((end - Date.now()) / 1000));

// The time a challenge question gets: 30 seconds, or two minutes for a pair of films to connect. When it runs out, the page asks
// again: the server counts it as a miss and moves on.
function Clock({ endsAt, of = 30, onUp }) {
  const [left, setLeft] = useState(() => secondsLeft(endsAt));
  useEffect(() => {
    setLeft(secondsLeft(endsAt));
    const t = setInterval(() => {
      const s = secondsLeft(endsAt);
      setLeft(s);
      if (s <= 0) { clearInterval(t); onUp(); }
    }, 250);
    return () => clearInterval(t);
  }, [endsAt]);
  return (
    <div className={`ch-clock${left <= 5 ? " low" : ""}`} role="timer" aria-label={`${left} seconds left`}>
      <span className="ch-clock-bar"><span style={{ width: `${Math.min(100, (left / of) * 100)}%` }} /></span>
      <strong><Icon name="clock" size={14} /> {left > 59 ? `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}` : `${left}s`}</strong>
    </div>
  );
}

// Your turn: one question at a time, shown the way the solo games show it.
function Ballot({ apiBase, q, busy, onAnswer, onTimeUp }) {
  const Round = ROUNDS[q.kind], asked = q.kind === "connect" ? "pair" : "question";
  return (
    <Panel tone="gold" className="ch-ballot" title={q.label}
           hint={`${q.rounds > 1 ? `Game ${q.round + 1} of ${q.rounds}, ${asked}` : asked[0].toUpperCase() + asked.slice(1)} ${q.q + 1}${q.kind === "higher_lower" ? "" : ` of ${q.of}`}. ${q.score} 🍿 scored`}>
      {q.ends_at && <Clock endsAt={q.end} of={q.seconds} onUp={onTimeUp} />}
      <Round r={q} busy={busy} apiBase={apiBase} onAnswer={onAnswer} />
    </Panel>
  );
}

// A challenge (/challenges/<id>): who's in and what's on the line, your turn
// (with a 30-second clock), backing a player, and — once it's decided — the
// results, game by game, with a rematch.
export default function ChallengePage({ apiBase }) {
  const { challengeId } = useParams();
  const navigate = useNavigate();
  const base = `${apiBase}/api/challenges/${challengeId}`;
  const [c, setC] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [q, setQ] = useState(null);                  // the question you're on
  const show = question => setQ(question && { ...question, end: endOf(question) });
  const sending = useRef(false);                     // an answer's on its way: a second tap is the same one
  const [last, setLast] = useState(null);            // your final answer, once you've played
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = () => getJson(base, { cache: false }).then(d => { setC(d); setLoadError(null); }).catch(setLoadError);
  useEffect(() => { setC(null); setQ(null); setLast(null); load(); }, [challengeId]);
  usePolling(load, 15000, c?.status === "open" && !q);        // others accepting, playing, backing

  async function act(action, body = {}) {
    setBusy(true);
    setError("");
    try {
      const d = await send(`${base}/${action}`, "POST", body);
      changed("kernels");
      if (action === "rematch") navigate(`/challenges/${d.id}`);
      else setC(d);
    } catch (e) { setError(e.data?.error || "That didn't work. Try again."); }
    finally { setBusy(false); }
  }

  async function play() {
    setError("");
    try {
      const d = await getJson(`${base}/play`, { cache: false });
      setC(prev => ({ ...prev, ...d.challenge }));
      show(d.question);
      if (!d.question) changed("kernels");
    } catch (e) { setError(e.data?.error || "Couldn't open your turn. Try again."); }
  }

  async function answer(choice) {
    if (sending.current) return;
    sending.current = true;
    setBusy(true);
    setError("");
    try {
      const d = await send(`${base}/play`, "POST", { choice, turn: q.turn });
      setC(prev => ({ ...prev, ...d.challenge }));
      show(d.question);
      if (!d.question) { setLast(d.answered); changed("kernels"); }
    } catch (e) {
      await play();                    // where you really are: "stale" is an answer to a question already behind you
      if (e.data?.code !== "stale") setError(e.data?.error || "Couldn't save that. Try again.");
    } finally {
      sending.current = false;
      setBusy(false);
    }
  }

  if (!c && [401, 403, 404].includes(loadError?.status)) return <WayIn kind="challenge" apiBase={apiBase} id={challengeId} onIn={() => { setLoadError(null); load(); }} />;
  if (loadError && !c) return <div className="page"><LoadError what="this challenge" onRetry={() => { setLoadError(null); load(); }} /></div>;
  if (!c) return <div className="page"><Loading context="games" /></div>;
  const y = c.you;
  const title = c.gauntlet ? "Gauntlet" : c.label;
  const backable = c.players.filter(p => ["accepted", "invited"].includes(p.status));
  const tour = c.tournament;
  const waiting = y.status === "finished" && !last && c.status === "open";
  const anything = y.can_accept || y.can_join || y.can_play || (y.can_rematch && !c.rematch) || c.rematch || y.can_end || y.can_cancel
    || last || waiting;
  return (
    <div className="page challenge-page">
      <PageHeader title={tour ? `${tour.match}: ${title}` : title}
                  back={tour ? { to: `/tournaments/${tour.id}`, label: "The bracket" } : c.lobby || y.guest ? { to: "/play/friends", label: "With friends" } : { to: "/play/challenges", label: "Challenges" }}
                  meta={[{ label: challengeStatus(c), gold: c.status === "open" }, { label: lengthLine(c) },
                         { label: tour ? tour.title : stakesLine(c) }, { label: c.reveal === "live" ? "Scores live" : "Scores sealed" },
                         !c.lobby && { label: c.visibility === "club" ? "The club sees it" : "Just the players" }]} />
      {tour && <p className="pv-desc">A match in the <Link to={`/tournaments/${tour.id}`}>{tour.title}</Link> tournament. A tie goes to the faster player, then the higher seed.</p>}
      {c.gauntlet && <p className="pv-desc">{c.rounds.map(r => r.label).join(" → ")}. Most games won takes it.</p>}
      {c.status === "open" && (
        <p className="pv-closes">Closes {dayDateAt(c.closes_at)} ({untilText(c.closes_at)}). Started by {c.created_by.name}.</p>
      )}
      <p className="ui-hint ch-kernels-note">The kernels you score decide the winner{tour ? "." : `; the pot${c.backing.allowed ? " and backing" : ""} is what changes hands.`}</p>

      {!q && c.status === "open" && c.seats_left > 0 && <SendLink it={c} kind="challenge" title={title} />}
      {q ? (
        <Ballot apiBase={apiBase} q={q} busy={busy} onAnswer={answer} onTimeUp={play} />
      ) : anything && (
        <section className="pv-manage ch-actions" aria-label="What you can do">
          <div className="pv-manage-row">
            {y.can_accept && <>
              <button className="btn btn-sm btn-primary" disabled={busy} onClick={() => act("respond", { accept: true })}>
                Accept{c.stake ? ` (${c.stake} 🍿)` : ""}
              </button>
              <button className="btn btn-sm" disabled={busy} onClick={() => act("respond", { accept: false })}>Decline</button>
            </>}
            {y.can_join && <button className="btn btn-sm btn-primary" disabled={busy} onClick={() => act("join")}>Take a seat{c.stake ? ` (${c.stake} 🍿)` : ""}</button>}
            {y.can_play && <button className="btn btn-sm btn-primary" disabled={busy} onClick={play}>Play now</button>}
            {y.can_rematch && !c.rematch && <>
              <button className="btn btn-sm" disabled={busy} onClick={() => act("rematch", { double: false })}>Rematch</button>
              <button className="btn btn-sm" disabled={busy} onClick={() => act("rematch", { double: true })}>Double or nothing</button>
            </>}
            {c.rematch && <Link className="btn btn-sm" to={`/challenges/${c.rematch}`}>See the rematch →</Link>}
            {y.can_end && <button className="btn btn-sm btn-ghost" disabled={busy} onClick={() => act("end")}>End it now</button>}
            {y.can_cancel && <button className="btn btn-sm btn-ghost pv-danger" disabled={busy}
                                     onClick={async () => { if (await askFirst("Call it off?", { yes: "Call it off", no: "Keep it", danger: true, detail: "Nobody's stake changes hands." })) act("cancel"); }}>Call it off</button>}
          </div>
          {y.can_play && <p className="ui-hint">{clockLine(c.rounds.map(r => r.kind))} Once you start, the clock runs.</p>}
          {last && <p className="quiz-result" role="status">You've played{c.status === "open" ? ". The results come once everyone has." : "!"}</p>}
          {waiting && <p className="ui-hint">You've played. Waiting on the others.</p>}
        </section>
      )}
      <ActionError>{error}</ActionError>

      <Panel as="div" tone="plain" className="ch-players" title="Players" kicker>
        <ul className="ch-player-list">
          {c.players.map(p => (
            <li key={p.user.id} className={p.winner ? "winner" : ""}>
              <Avatar user={p.user} size={28} link />
              <PersonLink user={p.user} className="ch-player-name" />
              <span className="ch-player-status">{STATUS_WORDS[p.status]}{p.seat ? ", took a seat" : ""}</span>
              {p.score != null && <strong className="ch-player-score">
                {p.winner && <Icon name="tournament" size={16} label="Won:" />} {c.gauntlet && p.rounds_won != null ? `${p.rounds_won} game${p.rounds_won === 1 ? "" : "s"}, ` : ""}{p.score} 🍿 scored
              </strong>}
              {p.net != null && c.stake > 0 && <span className={netClass(p.net)}>{signed(p.net)} 🍿</span>}
              {p.backers > 0 && <span className="ui-hint">{p.backers} backing</span>}
            </li>
          ))}
        </ul>
        {c.seats_left > 0 && c.status === "open" && <p className="ui-hint">{c.seats_left} open seat{c.seats_left === 1 ? "" : "s"}. {whoSits(c)}</p>}
        <ShareResult send={c.send} />
      </Panel>

      {c.backing.allowed && !tour && (c.backing.open || c.backing.count > 0) && (
        <Panel as="div" tone={y.can_back ? undefined : "plain"} className="ch-backing" title="Backing" kicker
               hint={`${c.backing.total} 🍿 from ${count(c.backing.count, c.lobby ? "friend" : "member")}${c.backing.open ? ", open until the first player finishes" : ", closed"}`}>
          <Backing backing={c.backing} players={backable} available={c.available} busy={busy}
                   onBack={y.can_back ? (who, amount) => act("back", { user_id: who, amount }) : null} />
        </Panel>
      )}

      {c.status === "done" && c.results && <ChallengeResults challenge={c} />}
      {c.status === "cancelled" && <p className="pv-empty">{challengeStatus(c)}. Nothing changed hands.</p>}
    </div>
  );
}
