import { Link } from "react-router-dom";
import ActionError from "../ui/ActionError";
import { CardState } from "../ui/Loading";
import Panel from "../ui/Panel";
import Avatar from "../ui/Avatar";
import PersonLink from "../ui/PersonLink";
import Place from "../ui/Place";
import { KernelBar } from "./ClubBoard";
import { SkippedPosts, useGamePosts } from "./GamePostsWaiting";
import Facts from "../ui/Facts";
import { RollUp } from "../ui/motion";
import { KERNEL_PARTS, OPTIONAL_PARTS } from "../kernels";

// Play's boards: your kernels, this month's standings (top five and you),
// this week's movers and, for organizers and admins, the games they run.
// The side column on Today on wide screens; on phones, their own page
// (/play/kernels), with a strip of your numbers on top of every Play page.

const rankOf = (rows, id) => (rows ? rows.findIndex(r => r.user.id === id) : -1);
// Trivia's kernels by difficulty (R15): "+1 easy, +2 medium, +3 hard".
const byLevel = t => ["easy", "medium", "hard"].filter(k => k in t).map(k => `+${t[k]} ${k}`).join(", ");

function earnList(r) {
  return [
    r.starter && `Everybody starts with ${r.starter}. They're in your total, not in a month's`,
    `Check in after a screening: +${r.went} (+${r.planned} more if you'd said you were going)`,
    r.home && `Watch a film at home and log it on Letterboxd: +${r.home}, up to ${r.home_per_day} a day`,
    `Be first going to a screening: +1 for each member who joins (up to ${r.trailblazer_max})`,
    `Crew night, when ${r.crew_min}+ members check in to the same screening: +${r.crew} each`,
    "Right picks in scored polls",
    r.puzzle && `Today's puzzle: up to ${r.puzzle}. The puzzles you play any time: up to ${r.puzzle} a day together`,
    r.trivia && `Question of the day: ${byLevel(r.trivia)} for a right answer`,
    r.trivia_anytime && `Anytime trivia: ${byLevel(r.trivia_anytime.each)} each, up to ${r.trivia_anytime.per_day} a day`,
    ...(r.games || []).map(g => `${g.label}: ${g.by_step ? "3, 2 or 1 by how much you needed to see" : `+${g.each} a right call`}, up to ${g.per_day} a day`),
    r.bingo && `Repertory bingo: +${r.bingo.line} for a line, +${r.bingo.full} for the full card`,
    r.challenges && `Challenges: win the pot (up to ${r.challenges.max_stake} 🍿 a player), or back the winner`,
    r.challenges && "Closest without going over: a kernel for each person who took part, up to 5",
    `Members can give you kernels for what you do (up to ${r.give} a week each), or take a few back`,
  ].filter(Boolean);
}

export function YourKernels({ k, month, viewerId }) {
  if (!k) return null;
  const i = rankOf(month, viewerId);
  const mine = month?.[i];
  return (
    <Panel as="div" tone="plain" title="Your kernels" kicker id="kernels">
      <span className="rail-big"><RollUp>{k.kernels}</RollUp> 🍿</span>
      <KernelBar breakdown={k} total={k.kernels} most={k.kernels} />
      <Facts label="Where they came from" items={KERNEL_PARTS.filter(p => !OPTIONAL_PARTS.includes(p.key) || k[p.key])
        .map(p => ({ label: p.label[0].toUpperCase() + p.label.slice(1), value: k[p.key] }))} />
      <Facts label="This month and this week" items={[
        mine && { label: "This month", value: `${mine.kernels} 🍿, #${mine.place}`, tone: "gold" },
        { label: "To give", value: k.allowance.give_left },
        { label: "To take", value: k.allowance.take_left },
      ]} />
      <span className="ui-hint">Use the Kernels buttons in the Feed.</span>
      <details className="play-earn">
        <summary>How to earn kernels</summary>
        <ul className="ui-bullets">{earnList(k.rules).map(e => <li key={e}>{e}</li>)}</ul>
      </details>
    </Panel>
  );
}

// What's still to earn today in the daily games (kernels.left_today): the
// question of the day, anytime trivia, each quiz game, the day's puzzle: gone once you've
// earned it all. Hidden in clubs with no daily games.
export function LeftToday({ k }) {
  const t = k?.today;
  const daily = k?.rules && (k.rules.puzzle || k.rules.trivia || k.rules.trivia_anytime || k.rules.games?.length);
  if (!t || !daily) return null;
  return (
    <Panel as="div" tone="plain" title="Still on the table today" kicker className="play-today">
      {t.total ? (
        <>
          <span className="rail-big"><RollUp>{t.total}</RollUp> 🍿</span>
          <ul className="play-today-parts">
            {t.parts.map(p => <li key={p.key}><Link to={p.to}>{p.label}</Link><strong>+{p.left}</strong></li>)}
          </ul>
        </>
      ) : <p className="ui-hint">You've earned every game kernel there is today. More tomorrow.</p>}
    </Panel>
  );
}

function BoardRow({ row, place, viewerId, value }) {
  return (
    <li className={row.user.id === viewerId ? "me" : ""}>
      <Place n={place} className="club-rank" />
      <Avatar user={row.user} size={26} link />
      <PersonLink user={row.user} className="play-board-name" />
      <strong>{value}</strong>
    </li>
  );
}

export function MonthBoard({ month, viewerId }) {
  if (!month?.length) return null;
  const i = rankOf(month, viewerId);
  return (
    <Panel as="div" tone="plain" title="This month" kicker>
      <ol className="play-board">
        {month.slice(0, 5).map(row => <BoardRow key={row.user.id} row={row} place={row.place} viewerId={viewerId} value={`${row.kernels} 🍿`} />)}
        {i >= 5 && <><li className="play-board-gap" aria-hidden="true">⋯</li>
          <BoardRow row={month[i]} place={month[i].place} viewerId={viewerId} value={`${month[i].kernels} 🍿`} /></>}
      </ol>
      <Link to="/club?tab=leaderboard" className="ui-section-link">Full leaderboard →</Link>
    </Panel>
  );
}

export function Movers({ week, viewerId }) {
  if (!week) return null;
  const up = week.filter(r => r.kernels > 0).slice(0, 3);
  return (
    <Panel as="div" tone="plain" title="This week's movers" kicker>
      {up.length ? (
        <ol className="play-board">
          {up.map(row => <BoardRow key={row.user.id} row={row} place={row.place} viewerId={viewerId} value={`+${row.kernels}`} />)}
        </ol>
      ) : <p className="ui-hint">No kernels yet this week. Be the first.</p>}
    </Panel>
  );
}

// Phones: your numbers in one row, on top of every Play page.
export function KernelStrip({ k, month, viewerId }) {
  if (!k) return null;
  const i = rankOf(month, viewerId);
  return (
    <nav className="games-strip play-strip" aria-label="Your kernels">
      <Link to="/play/kernels" className="chip gold"><RollUp>{k.kernels}</RollUp> 🍿</Link>
      {k.today?.total > 0 && <Link to="/play/games" className="chip gold"><RollUp>{k.today.total}</RollUp> 🍿 left today</Link>}
      {i >= 0 && <Link to="/club?tab=leaderboard" className="chip">#{month[i].place} this month</Link>}
      <span className="chip">{k.allowance.give_left} to give</span>
    </nav>
  );
}

// For organizers and admins: what's waiting for an OK, what was skipped but
// can still go up, and where the game settings are.
export function GamesRunPanel({ apiBase, slug }) {
  const { posts, lost, reload, busy, act, error } = useGamePosts(apiBase, slug);
  const waiting = posts?.waiting.length || 0, puzzles = posts?.puzzles || 0;
  return (
    <Panel as="div" tone="plain" title="Running the games" kicker className="play-run">
      {waiting > 0 ? (
        <Link to="/club?tab=settings&page=posts#game-posts" className="chip gold">{waiting} waiting for your OK →</Link>
      ) : posts && !puzzles && <span className="ui-hint">Nothing waiting for an OK.</span>}
      {puzzles > 0 && <Link to="/club?tab=settings&page=games#emoji-puzzles" className="chip gold">{puzzles} emoji {puzzles === 1 ? "puzzle" : "puzzles"} to check →</Link>}
      {lost && <CardState what="what's waiting for your OK" error={lost} onRetry={reload} />}
      <ActionError>{error}</ActionError>
      <SkippedPosts skipped={posts?.skipped} busy={busy} act={act} />
      <span className="play-run-links">
        <Link to="/club?tab=settings&page=games">Game switches</Link> ·{" "}
        <Link to="/club?tab=settings&page=posts">Discord posts</Link>
      </span>
    </Panel>
  );
}
