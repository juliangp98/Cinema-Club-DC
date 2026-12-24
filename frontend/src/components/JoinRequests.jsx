import { useState } from "react";
import { changed, send, useJson } from "../api";
import { whichDay } from "../dates";
import { runsClub } from "../roles";
import ActionError, { useAction } from "../ui/ActionError";
import Avatar from "../ui/Avatar";
import Panel from "../ui/Panel";

// Who's asking to join a club (the backend's joining.py), for its organizers and admins: a gold panel at the
// top of the Club page and of Members, each with the three answers right there, and a count on the Members tab.
// Discord has the same, in /club, Members.

// { data: { waiting, ignored }, … } for somebody who runs the club; nothing for anybody else (or no `shell`).
export const useRequests = shell => useJson(shell?.group && runsClub(shell.role) ? `${shell.apiBase || ""}/api/groups/${shell.group.slug}/requests` : null,
                                            { refreshOn: "requests" });
// The ones they can answer: somebody an admin took out is an admin's.
export const answerable = data => (data?.waiting || []).filter(r => r.can_answer);

const ANSWERS = [["in", "Let them in", "btn-primary"], ["no", "Say no", ""], ["ignore", "Ignore", "btn-ghost"]];

// `rows`: some of the requests. `answers`: which of the three to offer. `onAnswered`: somebody may be in now.
export function Requests({ rows, apiBase, slug, answers = ANSWERS.map(a => a[0]), onAnswered }) {
  const [said, setSaid] = useState("");
  const [busy, setBusy] = useState(null);
  const [gone, setGone] = useState([]);                    // answered here: off the list before it has caught up
  const [error, run] = useAction();
  async function answer(r, say) {
    setBusy(r.id);
    setSaid("");
    const done = await run(() => send(`${apiBase}/api/groups/${slug}/requests/${r.id}`, "POST", { say }), "Couldn't save that. Try again.");
    setBusy(null);
    changed("requests");                                    // (answered by somebody else just before: it's on its way off too)
    if (!done) return;
    setSaid(done.said);
    setGone(ids => [...ids, r.id]);
    onAnswered?.(done);
  }
  return (
    <>
      <ul className="requests">
        {rows.filter(r => !gone.includes(r.id)).map(r => (
          <li key={r.id} id={`ask-${r.id}`} className="request">
            <Avatar user={r.user} size={38} />{/* not a member yet: no page to open */}
            <span className="club-row-name">{r.user.name}
              <small className="club-row-sub">{r.how}, {whichDay(r.at)}</small>
              {r.before && <small className="club-row-sub">{r.before}{!r.can_answer && ", so an admin answers this one"}</small>}</span>
            {r.can_answer && (
              <span className="request-say">
                {ANSWERS.filter(([say]) => answers.includes(say)).map(([say, label, look]) => (
                  <button key={say} type="button" className={`btn btn-sm ${look}`} disabled={busy === r.id} aria-label={`${label}: ${r.user.name}`}
                          onClick={() => answer(r, say)}>{label}</button>
                ))}
              </span>
            )}
          </li>
        ))}
      </ul>
      <p className="request-said" role="status">{said}</p>
      <ActionError>{error}</ActionError>
    </>
  );
}

// The panel. `rows` empty: there's nothing to say, until something's been answered here.
export default function AskingToJoin({ rows, ...rest }) {
  const [answered, setAnswered] = useState(false);
  if (!rows.length && !answered) return null;
  return (
    <Panel tone={rows.length ? "gold" : undefined} className="asking" title="Asking to join">
      <Requests rows={rows} {...rest} onAnswered={d => { setAnswered(true); rest.onAnswered?.(d); }} />
    </Panel>
  );
}
