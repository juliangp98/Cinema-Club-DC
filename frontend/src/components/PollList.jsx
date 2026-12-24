import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useJson } from "../api";
import { MetaRow } from "../ui/Facts";
import { CardState } from "../ui/Loading";
import { scoringLabel } from "./pollRules";
import { AnswerWinners } from "../ui/AnswerCard";
import "../pages/Polls.css";

export const TYPE_LABELS = { standard: "Opinion", prediction: "Prediction" };
export const POLL_STATUS = { open: "Open", closed: "Voting closed", scored: "Results in" };
// When members see a scored poll's answers (Poll.reveal).
export const REVEAL_LABELS = { final: "All at once", live: "Live" };
export const REVEAL_HINTS = {
  final: "Everyone sees the answers and the standings together, when you finalize.",
  live: "Each answer shows as soon as you set it, and that category stops taking votes. Kernels are added when you finalize.",
};

// "in 3 days", "in 5 hours", "in 20 minutes" — how long until a deadline.
export function untilText(iso) {
  const s = Math.max(0, (new Date(iso) - Date.now()) / 1000);
  const n = (v, unit) => `in ${v} ${unit}${v === 1 ? "" : "s"}`;
  if (s < 3600) return n(Math.max(1, Math.round(s / 60)), "minute");
  if (s < 86400) return n(Math.round(s / 3600), "hour");
  return n(Math.round(s / 86400), "day");
}
const PAST_SHOWN = 3;

// The club's polls on Play (R15 — they used to have their own page): open ones
// as cards with your progress, then the latest past ones, the rest a tap away.
export default function PollList({ apiBase, groupId, canRun }) {
  const navigate = useNavigate();
  const { data: polls, error, reload } = useJson(groupId ? `${apiBase}/api/groups/${groupId}/polls` : null);
  const [allPast, setAllPast] = useState(false);
  if (!polls) return <CardState what="polls" error={error} onRetry={reload} />;

  const open = polls.filter(p => p.status === "open");
  const past = polls.filter(p => p.status !== "open");
  const shownPast = allPast ? past : past.slice(0, PAST_SHOWN);
  const card = p => <PollCard key={p.id} poll={p} onOpen={state => navigate(`/polls/${p.id}`, { state })} />;
  return (
    <>
      {open.length === 0 ? (
        <p className="pv-empty">No open polls.{canRun && <> <Link to="/polls/new">Start one →</Link></>}</p>
      ) : <div className="pv-cards">{open.map(card)}</div>}
      {past.length > 0 && (
        <>
          <h3 className="pv-past-title">Past polls</h3>
          <div className="pv-cards">{shownPast.map(card)}</div>
          {past.length > PAST_SHOWN && (
            <button type="button" className="btn btn-sm" aria-expanded={allPast} onClick={() => setAllPast(v => !v)}>
              {allPast ? "Show fewer" : `Show all ${past.length} past polls`}
            </button>
          )}
        </>
      )}
    </>
  );
}

// The last poll to finish, for a month: who won each question, and who in the club called it best.
function Results({ results: r, title }) {
  const more = r.total - r.winners.length;
  const others = r.tied - r.best.length;
  const best = [...r.best, ...(others ? [`${others} more`] : [])].join(", ").replace(/, ([^,]*)$/, " and $1");
  return (
    <div className="pv-winners">
      <AnswerWinners winners={r.winners} label={`${title}: the winners`} />
      {(r.best.length > 0 || more > 0) && <p className="ui-hint">
        {r.best.length > 0 && `${best} did best, ${r.correct} of ${r.total} right${r.tied > 1 ? " each" : ""}. `}
        {more > 0 && `${more} more ${more === 1 ? "winner" : "winners"} in the results.`}
      </p>}
    </div>
  );
}

function PollCard({ poll: p, onOpen }) {
  const total = p.category_count || 0;
  const picked = Math.min(p.you_picked || 0, total);
  const open = p.status === "open";
  const action = !open ? (p.status === "scored" ? "See results" : "See votes") : picked === 0 ? "Vote" : picked < total ? "Continue" : "Change picks";
  return (
    <article className={`pv-card status-${p.status}`}>
      <button type="button" className="pv-card-main" onClick={() => onOpen()}>
        <span className={`ui-badge ${{ open: "go", scored: "gold" }[p.status] || ""}`}>{POLL_STATUS[p.status] || p.status}</span>
        <span className="pv-card-title">{p.title}</span>
        <MetaRow label="About it" items={[
          { icon: p.poll_type === "prediction" ? "🔮" : "🗳️", text: TYPE_LABELS[p.poll_type] || "Poll" },
          { icon: "🍿", text: scoringLabel(p) },
          p.reveal === "live" && p.scoring_mode !== "none" && { icon: "📡", text: "Live answers" },
          { icon: "📋", text: `${total} ${total === 1 ? "category" : "categories"}` },
          { icon: "👥", text: `${p.voters || 0} voted` },
          open && p.closes_at && { icon: "⏰", text: `closes ${untilText(p.closes_at)}`, strong: true },
        ]} />
        {open && total > 0 && (
          <span className="pv-progress" aria-label={`You've picked ${picked} of ${total}`}>
            <span className="pv-progress-bar"><span style={{ width: `${(picked / total) * 100}%` }} /></span>
            <span className="pv-progress-text">{picked === total ? "All picked ✓" : `${picked} of ${total} picked`}</span>
          </span>
        )}
      </button>
      {p.results && <Results results={p.results} title={p.title} />}
      <button type="button" className={`btn btn-sm${open && picked < total ? " btn-primary" : ""}`} onClick={() => onOpen({ vote: open })}>{action}</button>
    </article>
  );
}
