import { useState } from "react";
import { Link } from "react-router-dom";
import ActionError from "./ActionError";
import Icon from "./Icon";
import Poster from "./Poster";
import Question from "./Question";
import ShareResult from "./ShareResult";
import { runsClub } from "../roles";
import { changed, useJson, send } from "../api";
import Panel from "./Panel";
import Loading, { CardState } from "./Loading";
import { Segmented } from "./TicketRow";

// Club trivia (R10d), only once a club organizer or admin turns it on (they see
// where to do that; everyone else sees nothing): the question of the day, and — if the
// club allows it — anytime questions, one at a time, and a new one whenever you'd
// rather. One try each; the answer shows once you've answered. The question itself is ui/Question.jsx.
// How hard a question is (R15) — and so what it's worth.
const LEVEL_TONE = { easy: "go", medium: "gold", hard: "strong" };
// The next anytime question's level (Phase 3): any, or the one you pick when there's one.
const LEVELS = [{ status: "any", label: "Any" }, { status: "easy", label: "Easy" }, { status: "medium", label: "Medium" },
                { status: "hard", label: "Hard" }];

// The person or film an answered question was about, unless it shows them already.
const about = q => q.after?.[0]?.url || (!q.above && !q.beside && q.movie?.poster_url) || null;

// Once you've answered: whether that was it, a fact, and how the club did.
function Reveal({ q }) {
  const { correct } = q.mine;
  const earned = q.earned ?? (q.anytime ? null : q.kernels);
  const picture = about(q);
  return (
    <div className="trivia-reveal">
      {picture && <Poster className="trivia-reveal-pic" wide={84} loading="eager" movie={{ poster_url: picture, title: q.after?.[0]?.alt || q.movie?.title }}
                          alt={q.after?.[0]?.alt || `The poster of ${q.movie?.title}`} />}
      <div role="status">
        <p className={`trivia-result${correct ? " right" : ""}`}>
          <Icon name={correct ? "check" : "cross"} size={16} /> {correct ? `Right!${earned ? ` +${earned} 🍿` : ""}` : q.missed}
        </p>
        {q.more && <p>{q.more}</p>}
        {!q.anytime && (
          <>
            <div className="ui-versus-bar" aria-hidden="true"><span style={{ width: `${(q.stats.correct / Math.max(1, q.stats.answered)) * 100}%` }} /></div>
            <p className="ui-hint">{q.stats.correct} of {q.stats.answered} got it so far.</p>
          </>
        )}
        {q.movie?.id && <Link to={`/films/${q.movie.id}`}>About {q.movie.title}</Link>}
        <ShareResult send={q.send} />
      </div>
    </div>
  );
}

function Yesterday({ q }) {
  const picture = about(q) || q.above?.[0]?.url || q.beside?.[q.answer];
  return (
    <div className="trivia-yesterday">
      {picture && <Poster className="trivia-yesterday-pic" wide={40} movie={{ poster_url: picture, title: q.right }} />}
      <p className="ui-hint">Yesterday: {q.prompt} <strong>{q.right}</strong> ({q.stats.correct} of {q.stats.answered} got it)</p>
    </div>
  );
}

export default function TriviaCard({ apiBase, groupId, role, offNote = false }) {
  const { data, error: lost, reload } = useJson(`${apiBase}/api/trivia/today?group_id=${groupId}`);
  const [shown, setShown] = useState(null);          // a question answered or asked for since loading
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);            // "another" (a question coming) or "answer"
  const [level, setLevel] = useState("any");
  if (!data) return <CardState what="trivia" error={lost} onRetry={reload} />;
  if (!data.enabled) {
    return runsClub(role) ? (
      <p className="ui-note">Movie trivia is off for the club. <Link to="/club?tab=settings&page=games">Turn it on in Club settings</Link></p>
    ) : offNote ? <p className="ui-note">Movie trivia isn't on in this club yet. A club organizer or admin can turn it on.</p> : null;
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
      <button type="button" className="btn btn-sm" disabled={!!busy} onClick={() => post("another", { new: true, ...(level === "any" ? {} : { difficulty: level }) })}>
        {!q ? "Play a question" : q.mine ? "Another question" : q.anytime ? "New question" : "More trivia"}
      </button>
      {q?.anytime && daily && !daily.mine && <button type="button" className="btn btn-sm" disabled={!!busy} onClick={() => setShown(daily)}>Today&apos;s question</button>}
      <Segmented label="Next question's level" options={LEVELS} value={level} onChange={v => v && setLevel(v)} />
    </div>
  );

  if (!q) {                         // anytime only, nothing asked yet
    return (
      <Panel tone="gold" className="trivia-card" aria-label="Movie trivia" title="Movie trivia"
             hint="A question whenever you like, +1 🍿 for a right one (up to 5 a day)">
        {busy === "another" ? <Loading context="games" label="Finding a question" compact /> : another}
        <ActionError>{error}</ActionError>
      </Panel>
    );
  }
  const answered = !!q.mine;
  return (
    <Panel tone="gold" className="trivia-card" aria-labelledby="trivia-title" titleId="trivia-title"
           title={q.anytime ? "Anytime trivia" : "Question of the day"}
           aside={<>
             {q.what && <span className="ui-badge">{q.what}</span>}
             {q.difficulty && <span className={`ui-badge ${LEVEL_TONE[q.difficulty] || ""}`}>{q.difficulty}</span>}
           </>}
           hint={answered ? (q.anytime || !data.anytime ? "" : "Want more? Play an anytime question")
             : q.anytime && q.kernels_left_today === 0 ? "One try, just for fun (today's anytime kernels are used up)"
             : `One try, +${q.kernels} 🍿 if you're right`}>
      <Question q={q} picked={q.mine?.choice} off={!!busy || !canPlay} keys onAnswer={choice => post("answer", { question_id: q.id, choice })} />
      {answered && <Reveal q={q} />}
      {busy === "another" ? <Loading context="games" label="Finding a question" compact /> : another}
      {!canPlay && !answered && <p className="ui-hint">Read-only members can't answer.</p>}
      <ActionError>{error}</ActionError>
      {data.yesterday && !q.anytime && <Yesterday q={data.yesterday} />}
    </Panel>
  );
}
