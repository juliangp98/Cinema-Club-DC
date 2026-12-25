import { Link } from "react-router-dom";
import Panel from "./Panel";
import Icon from "./Icon";
import MiniBingo from "./MiniBingo";
import { RollUp } from "./motion";

// What there is to play today (R10 Play), from /api/play: the feed's side
// rail on wide screens, and one row of chips on phones,
// each leading to its game on the Play page. Games the club has off are left out.

// The open polls you haven't voted in. (Read-only in the club: none are waiting for you.)
export const toVoteIn = summary => (summary.takes_part === false ? [] : summary.polls.filter(p => !p.you_voted));

// Everything waiting on you, most pressing first: invites and your turn in
// challenges and tournaments, today's trivia, the day's puzzle, a film to guess about, polls to vote in. Each with
// its icon (which game it is), where to go and the one thing to do there.
// Play's Today and the feed's rail.
export function waitingItems(summary) {
  if (!summary) return [];
  const { trivia } = summary;
  const ch = summary.challenges;
  return [
    ...(ch?.invites || []).map(c => ({ key: `ci${c.id}`, icon: "challenge", text: `${c.by} challenged you: ${c.game}`,
                                       to: `/challenges/${c.id}`, action: "Answer" })),
    ...(ch?.tournaments || []).map(t => ({ key: `tt${t.id}`, icon: "tournament", text: `${t.by} invited you to a tournament`,
                                           to: `/tournaments/${t.id}`, action: "Answer" })),
    ...(ch?.your_turn || []).map(c => ({ key: `ct${c.id}`, icon: "challenge", text: `Your turn${c.against ? ` vs ${c.against}` : ""}: ${c.game}`,
                                         to: `/challenges/${c.id}`, action: "Play" })),
    trivia?.to_answer && { key: "t", icon: "trivia", text: "The question of the day", to: "/play/trivia", action: "Answer" },
    summary.puzzle && !summary.puzzle.done && summary.takes_part !== false
      && { key: "d", icon: "puzzle", text: `Today's puzzle: ${summary.puzzle.label}`, to: "/play/puzzles", action: summary.puzzle.begun ? "Go on" : "Play" },
    summary.closest && !summary.closest.guessed && summary.takes_part !== false
      && { key: "n", icon: "pin", text: `What did ${summary.closest.title} make?`, to: "/play/challenges", action: "Guess" },
    trivia?.waiting && { key: "w", icon: "trivia", text: "Your anytime question", to: "/play/trivia", action: "Answer" },
    ...toVoteIn(summary).map(p => ({ key: `p${p.id}`, icon: "poll", text: p.title, to: `/polls/${p.id}`, action: "Vote" })),
  ].filter(Boolean);
}

export function GamesRail({ summary }) {
  if (!summary) return null;
  const { trivia, bingo, kernels } = summary;
  const todo = waitingItems(summary).slice(0, 8);
  return (
    <div className="games-rail-inner">
      <Panel as="div" tone="tile" title="To do" kicker>
        {todo.length ? <ul className="rail-list">{todo.map(t => (
          <li key={t.key}><Link to={t.to}><Icon name={t.icon} size={16} /> {t.action === "Vote" ? `Vote: ${t.text}` : t.text}</Link></li>
        ))}</ul>
          : <p className="ui-hint">You're all caught up{trivia?.anytime ? " — " : "."}
              {trivia?.anytime && <Link to="/play/trivia">play an anytime question</Link>}</p>}
      </Panel>
      {bingo && (
        <Panel as={Link} to="/play/bingo" tone="tile" className="rail-bingo">
          <span className="rail-bingo-text"><span className="ui-panel-title kicker">Bingo · {bingo.month_label}</span>
            <span className="rail-big">{bingo.full ? "Full card!" : `${bingo.filled}/8${bingo.line ? ", bingo!" : ""}`}</span></span>
          <MiniBingo cells={bingo.cells} />
        </Panel>
      )}
      <Panel as={Link} to="/play/kernels" tone="tile" title="Your kernels" kicker>
        <span className="rail-big"><RollUp>{kernels.kernels}</RollUp> 🍿</span>
        {kernels.today?.total > 0 && <span className="ui-hint rail-today">{kernels.today.total} still to earn today</span>}
        <span className="ui-hint">{kernels.allowance.give_left} to give and {kernels.allowance.take_left} to take this week</span>
      </Panel>
      <Link to="/play" className="btn btn-sm rail-play">Go to Play →</Link>
    </div>
  );
}

export function GamesStrip({ summary, className = "" }) {
  if (!summary) return null;
  const { trivia, bingo, polls, kernels } = summary;
  const toVote = toVoteIn(summary).length;
  const ch = summary.challenges;
  const waiting = (ch?.invites.length || 0) + (ch?.your_turn.length || 0) + (ch?.tournaments?.length || 0);
  return (
    <nav className={`games-strip ${className}`} aria-label="Games">
      {trivia && (
        <Link to="/play/trivia" className={`chip${trivia.to_answer || trivia.waiting ? " gold" : ""}`}>
          <Icon name="trivia" size={16} label="Trivia:" />
          {trivia.to_answer ? "1 to answer" : trivia.waiting ? "your question" : trivia.answered ? (trivia.correct ? "got it" : "answered") : "anytime"}
        </Link>
      )}
      {summary.puzzle && !summary.puzzle.done && summary.takes_part !== false && <Link to="/play/puzzles" className="chip gold"><Icon name="puzzle" size={16} />Today&apos;s puzzle</Link>}
      {bingo && <Link to="/play/bingo" className="chip"><Icon name="bingo" size={16} label="Bingo:" />{bingo.line ? "a line, " : ""}{bingo.filled}/8</Link>}
      {polls.length > 0 && (
        <Link to="/play/polls" className={`chip${toVote ? " gold" : ""}`}>{toVote ? <><Icon name="poll" size={16} label="Polls:" />{toVote} to vote</> : "Polls"}</Link>
      )}
      {summary.closest && !summary.closest.guessed && summary.takes_part !== false && <Link to="/play/challenges" className="chip gold"><Icon name="pin" size={16} />Closest: 1 to guess</Link>}
      {waiting > 0 && <Link to="/play/challenges" className="chip gold"><Icon name="challenge" size={16} label="Challenges:" />{waiting} waiting</Link>}
      <Link to="/play/kernels" className="chip"><RollUp>{kernels.kernels}</RollUp> 🍿</Link>
      {kernels.today?.total > 0 && <Link to="/play/games" className="chip gold">{kernels.today.total} 🍿 left today</Link>}
      <Link to="/play" className="chip">Play →</Link>
    </nav>
  );
}
