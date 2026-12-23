import { useRef, useState } from "react";
import { AI_WAIT, send, useJson } from "../api";
import ActionError from "../ui/ActionError";
import { CardState } from "../ui/Loading";
import Avatar from "../ui/Avatar";
import PersonLink from "../ui/PersonLink";
import StatTiles from "../ui/StatTiles";
import { SectionTitle } from "../ui/PageHeader";
import Facts from "../ui/Facts";
import VersusBar from "../ui/VersusBar";
import { signed } from "./Challenges";

// Challenge scouting (scout.py), at the top of Play's Challenges: your record
// and the club's best (who wins most, the hottest streak, the biggest pot, the
// fiercest rivalry…), then who you should challenge and why — kernels, win
// rates, how you've done against them, a suggested game and stake — with a
// roast of their movie habits next to yours, and the habits themselves.

const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

// The stats; `children(scout)` renders below them (the picks), so both share one request.
export function ChallengeStats({ apiBase, groupId, children }) {
  const { data, error, reload } = useJson(`${apiBase}/api/challenges/scout?group_id=${groupId}`, { refreshOn: "kernels" });
  if (!data) return <CardState what="your challenge stats" error={error} onRetry={reload} />;
  const { stats } = data;
  const you = stats.you;
  return (
    <section className="ch-arena" aria-label="Challenge stats">
      {you && you.played > 0 ? (
        <StatTiles label="Your challenges" items={[
          { label: "Your record", value: `${you.won}–${you.lost}`, sub: `${you.win_rate}% won${you.streak > 1 ? `, ${you.streak} in a row 🔥` : ""}` },
          { label: "Kernels from challenges", value: `${signed(you.kernels)} 🍿`, sub: you.biggest_win ? `biggest win +${you.biggest_win} 🍿` : "no big wins yet" },
          you.nemesis && { label: "Your nemesis", value: you.nemesis.user.name, sub: `beat you ${plural(you.nemesis.lost, "time")}` },
          you.victim && { label: "Your favorite victim", value: you.victim.user.name, sub: `you beat them ${plural(you.victim.won, "time")}` },
          you.best_game && { label: "Your best game", value: `${you.best_game.emoji} ${you.best_game.label}`, sub: `${you.best_game.win_rate}% won` },
          you.titles > 0 && { label: "Tournament titles", value: `🏆 ${you.titles}` },
        ]} />
      ) : <p className="ui-hint">You haven't played a challenge yet. Your record, your nemesis and your best game will show up here.</p>}
      {stats.club.length > 0 && (
        <ul className="ch-trophies" aria-label="The club's challenge stats">
          {stats.club.map(row => (
            <li key={row.key} className="ch-trophy">
              <span className="ch-trophy-icon" aria-hidden="true">{row.icon}</span>
              <span className="ch-trophy-label">{row.label}</span>
              {row.user && <strong>{row.user.name}{row.other && ` vs ${row.other.name}`}</strong>}
              <span className="ch-trophy-value">{row.value}</span>
            </li>
          ))}
          <li className="ch-trophy muted">
            <span className="ch-trophy-icon" aria-hidden="true">🍿</span>
            <span className="ch-trophy-label">Decided so far</span>
            <strong>{plural(stats.decided, "challenge")}</strong>
            <span className="ch-trophy-value">{stats.kernels_moved} 🍿 changed hands</span>
          </li>
        </ul>
      )}
      {children?.(data)}
    </section>
  );
}

// Their movie habits next to yours (only what they show the club).
function Habits({ rows }) {
  return (
    <table className="ch-habits">
      <thead><tr><th scope="col">Habit</th><th scope="col">You</th><th scope="col">Them</th></tr></thead>
      <tbody>
        {rows.map(r => (
          <tr key={r.label}><th scope="row"><span aria-hidden="true">{r.icon}</span> {r.label}</th><td>{r.you ?? "—"}</td><td>{r.them ?? "—"}</td></tr>
        ))}
      </tbody>
    </table>
  );
}

function PickCard({ apiBase, groupId, p, spotlight, onChallenge }) {
  const [roast, setRoast] = useState(null);
  const [roasting, setRoasting] = useState(false);
  const [habits, setHabits] = useState(false);
  const [error, setError] = useState("");
  const k = p.kernels;

  async function fire(again) {
    setRoasting(true);
    setError("");
    try {
      setRoast(await send(`${apiBase}/api/challenges/scout/${p.user.id}/roast`, "POST", { group_id: groupId, again }, AI_WAIT));
    } catch (e) { setError(e.data?.error || "The roast fizzled. Try again."); }
    finally { setRoasting(false); }
  }

  return (
    <article className={`ch-pick${spotlight ? " spotlight" : ""}`} aria-label={`Challenge ${p.user.name}?`}>
      <div className="ch-pick-head">
        <Avatar user={p.user} size={40} link />
        <div className="ch-pick-who">
          <PersonLink user={p.user} className="ch-pick-name" />
          <span className="ui-badge gold">{p.tag.emoji} {p.tag.label}</span>
        </div>
      </div>
      <VersusBar label={`${p.user.name} has ${k.them} kernels; you have ${k.you}`}
                 rows={[{ label: p.user.name, value: k.them }, { label: "You", value: k.you, tone: "you" }]} />
      {p.record.played ? (
        <Facts label={`${p.user.name}'s challenges`} items={[
          { label: "Record", value: `${p.record.won}–${p.record.lost}` },
          { label: "Won", value: `${p.record.win_rate}%` },
          p.versus.played > 0 && { label: "You vs them", value: `${p.versus.won}–${p.versus.lost}`,
                                   tone: p.versus.won > p.versus.lost ? "good" : p.versus.won < p.versus.lost ? "bad" : undefined },
          p.best_game && { label: "Best at", value: p.best_game.label },
        ]} />
      ) : <p className="ui-hint">Hasn't played a challenge yet.</p>}
      <ul className="ch-pick-why">{p.why.map(w => <li key={w}>{w}</li>)}</ul>
      {p.suggest.kind && <p className="ch-pick-try">Try: {p.suggest.emoji} {p.suggest.label}{p.suggest.stake ? ` for ${p.suggest.stake} 🍿` : ""}</p>}
      {roast && (
        <blockquote className="ch-roast" aria-live="polite">
          <p>🔥 {roast.roast}</p>
          <footer>{roast.by === "ai" ? "Written by the AI from their habits" : "From their habits"}</footer>
        </blockquote>
      )}
      <ActionError>{error}</ActionError>
      {habits && <Habits rows={p.habits} />}
      <div className="ch-pick-actions">
        <button type="button" className="btn btn-sm btn-primary" onClick={() => onChallenge(p)}>⚔️ Challenge</button>
        {p.roastable ? (
          <button type="button" className="btn btn-sm" disabled={roasting || (roast && !roast.more)} onClick={() => fire(!!roast)}>
            {roasting ? "🔥 Heating up…" : roast ? (roast.more ? "🔥 Another" : "🔥 That's all today") : "🔥 Roast"}
          </button>
        ) : <span className="ui-hint">🛡️ Roasts off</span>}
        {p.habits.length > 0 && (
          <button type="button" className="btn btn-sm btn-ghost" aria-pressed={habits} onClick={() => setHabits(h => !h)}>📊 Habits</button>
        )}
      </div>
    </article>
  );
}

// "Who should you challenge?" — the best picks first, side by side; 🎲 picks one for you.
export function ScoutPicks({ apiBase, groupId, picks, onChallenge }) {
  const [spot, setSpot] = useState(null);
  const row = useRef(null);
  if (!picks.length) return null;
  function luck() {
    const p = picks[Math.floor(Math.random() * picks.length)];
    setSpot(p.user.id);
    row.current?.querySelector(`[data-pick="${p.user.id}"]`)?.scrollIntoView?.({ block: "nearest", inline: "center" });
  }
  return (
    <div className="ch-scout">
      <SectionTitle action={<button type="button" className="btn btn-sm" onClick={luck}>🎲 Pick for me</button>}>Who should you challenge?</SectionTitle>
      <p className="ui-hint">By your record, theirs and the kernels. With a roast, if they're up for one.</p>
      <div className="ch-picks" ref={row}>
        {picks.map(p => (
          <div key={p.user.id} data-pick={p.user.id}>
            <PickCard apiBase={apiBase} groupId={groupId} p={p} spotlight={spot === p.user.id} onChallenge={onChallenge} />
          </div>
        ))}
      </div>
    </div>
  );
}
