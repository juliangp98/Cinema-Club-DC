import { useState } from "react";
import { Link } from "react-router-dom";
import ActionError from "./ActionError";
import { runsClub } from "../roles";
import { changed, useJson, send } from "../api";
import Panel from "./Panel";
import Loading, { CardState } from "./Loading";
import { Segmented } from "./TicketRow";

// Club trivia (R10d), only once a club organizer or admin turns it on (they see
// where to do that; everyone else sees nothing): the question of the day, and — if the
// club allows it — anytime questions, one at a time. One try each; the
// answer shows once you've answered.
const LETTERS = "ABCD";
// How hard a question is (R15) — and so what it's worth.
const LEVEL_TONE = { easy: "go", medium: "gold", hard: "strong" };
// The next anytime question's level (Phase 3): any, or the one you pick when there's one.
const LEVELS = [{ status: "any", label: "Any" }, { status: "easy", label: "Easy" }, { status: "medium", label: "Medium" },
                { status: "hard", label: "Hard" }];

export default function TriviaCard({ apiBase, groupId, role, offNote = false }) {
  const { data, error: lost, reload } = useJson(`${apiBase}/api/trivia/today?group_id=${groupId}`);
  const [shown, setShown] = useState(null);          // a question answered or asked for since loading
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);            // "another" (a question coming) or "answer"
  const [level, setLevel] = useState("any");
  if (!data) return <CardState what="trivia" error={lost} onRetry={reload} />;
  if (!data.enabled) {
    return runsClub(role) ? (
      <p className="ui-note">🧠 Movie trivia is off for the club. <Link to="/club?tab=settings#settings-games">Turn it on in Club settings</Link></p>
    ) : offNote ? <p className="ui-note">🧠 Movie trivia isn't on in this club yet. A club organizer or admin can turn it on.</p> : null;
  }
  const daily = data.question;
  const q = shown || (daily && !daily.mine ? daily : data.waiting || daily);
  const canPlay = role !== "viewer";
  if (!q && !data.anytime) return null;

  async function post(path, body) {
    setBusy(path);
    setError(null);
    try {
      const next = await send(`${apiBase}/api/trivia/${path}`, "POST", { group_id: groupId, ...body });
      setShown(next);
      if (next.mine?.correct) changed("kernels");    // your total and the boards catch up
      if (next.mine) changed("games");               // and the trivia page's numbers
    } catch (e) {
      setError(e.data?.error || "Couldn't do that. Try again.");
      reload();
    }
    setBusy(false);
  }
  const another = data.anytime && canPlay && (
    <div className="trivia-another">
      <button type="button" className="btn btn-sm" disabled={!!busy}
              onClick={() => post("another", level === "any" ? {} : { difficulty: level })}>
        🎲 {q ? "Another question" : "Play a question"}
      </button>
      <Segmented label="Next question's level" options={LEVELS} value={level} onChange={v => v && setLevel(v)} />
    </div>
  );

  if (!q) {                         // anytime only, nothing asked yet
    return (
      <Panel tone="gold" className="trivia-card" aria-label="Movie trivia" title="🎲 Movie trivia"
             hint="A question whenever you like, +1 🍿 for a right one (up to 5 a day)">
        {busy === "another" ? <Loading context="games" label="Finding a question" compact /> : another}
        <ActionError>{error}</ActionError>
      </Panel>
    );
  }
  const answered = !!q.mine;
  const earned = q.earned ?? (q.anytime ? null : q.kernels);
  const y = data.yesterday;
  return (
    <Panel tone="gold" className="trivia-card" aria-labelledby="trivia-title" titleId="trivia-title"
           title={q.anytime ? "🎲 Anytime trivia" : "🧠 Question of the day"}
           aside={q.difficulty && <span className={`ui-badge ${LEVEL_TONE[q.difficulty] || ""}`}>{q.difficulty}</span>}
           hint={answered ? (q.anytime || !data.anytime ? "" : "Want more? Play an anytime question")
             : q.anytime && q.kernels_left_today === 0 ? "One try, just for fun (today's anytime kernels are used up)"
             : `One try, +${q.kernels} 🍿 if you're right`}>
      <p className="trivia-q">{q.prompt}</p>
      <div className="trivia-options" role="group" aria-label="Answers">
        {q.options.map((o, i) => {
          const state = !answered ? "" : i === q.answer ? " right" : i === q.mine.choice ? " wrong" : "";
          return (
            <button key={o} type="button" className={`trivia-option${state}`} disabled={answered || !!busy || !canPlay}
                    aria-pressed={answered && i === q.mine.choice} onClick={() => post("answer", { question_id: q.id, choice: i })}>
              <span className="trivia-letter">{LETTERS[i]}</span> {o}
            </button>
          );
        })}
      </div>
      {answered && (
        <p className="trivia-result" role="status">
          {q.mine.correct ? `✅ Right!${earned ? ` +${earned} 🍿` : ""}` : `❌ It was ${q.options[q.answer]}.`}
          {!q.anytime && ` ${q.stats.correct} of ${q.stats.answered} got it so far.`}
          {q.movie?.id && <> <Link to={`/films/${q.movie.id}`}>About the film →</Link></>}
        </p>
      )}
      {answered && (busy === "another" ? <Loading context="games" label="Finding a question" compact /> : another)}
      {!canPlay && !answered && <p className="ui-hint">Read-only members can't answer.</p>}
      <ActionError>{error}</ActionError>
      {y && !q.anytime && (
        <p className="ui-hint">
          Yesterday: {y.prompt} → <strong>{y.options[y.answer]}</strong> ({y.stats.correct} of {y.stats.answered} got it)
        </p>
      )}
    </Panel>
  );
}
