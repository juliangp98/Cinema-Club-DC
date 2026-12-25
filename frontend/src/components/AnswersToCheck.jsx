import { useState } from "react";
import { send, useEditable } from "../api";
import ActionError from "../ui/ActionError";
import { SettingRow, SettingsGroup } from "../ui/Settings";

// Answers a puzzle wouldn't take, and whoever gave them says it should have (Club settings → Games, the home club's only: the
// puzzles are the same in every club). Which film it was says yes: it then counts for everybody who gave it. The bot has the
// same under /club, Club settings, Games.
const filmed = f => `${f.title}${f.year ? ` (${f.year})` : ""}`;

export default function AnswersToCheck({ apiBase, slug }) {
  const url = `${apiBase}/api/groups/${slug}/answers`;
  const [d, setD] = useEditable(url);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  async function say(a, film) {
    setBusy(true);
    setError(null);
    try {
      setD(await send(url, "POST", { id: a.id, ...(film ? { film: film.id } : {}) }));
    } catch (e) {
      setError(e.data?.error || "Couldn't do that. Try again.");
    } finally { setBusy(false); }
  }

  if (!d?.waiting.length && !d?.held) return null;
  return (
    <div id="answers">
      <SettingsGroup title="Answers to check">
        {d.waiting.length > 0 && <p className="ui-hint">A puzzle wouldn&apos;t take these, and whoever typed them says they&apos;re right. If one is, pick the film it was: it counts for everybody who gave it, and another
          name for a film is right from then on.</p>}
        <ActionError>{error}</ActionError>
        {d.waiting.map(a => (
          <SettingRow key={a.id} stack label={`“${a.said}”`} hint={`${a.label}: ${a.asked}. From ${a.by}.`}>
            <div className="answer-films" role="group" aria-label={`Is “${a.said}” right?`}>
              {a.films.map(f => (
                <button key={f.id} type="button" className={`btn btn-sm${f.fits ? " btn-primary" : ""}`} disabled={busy} onClick={() => say(a, f)}>Yes, {filmed(f)}</button>
              ))}
              <button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={() => say(a)}>No</button>
            </div>
          </SettingRow>
        ))}
        {d.held > 0 && <p className="ui-hint">{d.held > 1 ? `${d.held} are` : "One is"} about a puzzle you haven&apos;t finished, and would give it away. You&apos;ll see {d.held > 1 ? "them" : "it"} once you have, or tomorrow.</p>}
        {d.more > 0 && <p className="ui-hint">More after these.</p>}
      </SettingsGroup>
    </div>
  );
}
