import { useEffect, useState } from "react";
import Sheet from "./Sheet";

// "Are you sure?" in the site's own dialog, instead of the browser's pop-up:
//   if (await askFirst("Delete this poll?", { detail: "Its votes go too.", yes: "Delete poll", danger: true })) …
// Escape, ×, the backdrop and `no` all mean no. The shell (and the tests'
// renderPage) mounts the one AskHost it shows in.

let ask = null;

export function askFirst(question, { detail, yes = "Yes", no = "Cancel", danger = false } = {}) {
  return new Promise(resolve => (ask ? ask({ question, detail, yes, no, danger, resolve }) : resolve(false)));
}

export function AskHost() {
  const [q, setQ] = useState(null);
  useEffect(() => {
    const show = next => setQ(prev => { prev?.resolve(false); return next; });
    ask = show;
    return () => { if (ask === show) ask = null; };
  }, []);
  if (!q) return null;
  const answer = said => { setQ(null); q.resolve(said); };
  return (
    <Sheet center label={q.question} onClose={() => answer(false)}>
      <div className="ui-ask">
        <h2 className="ui-ask-question">{q.question}</h2>
        {q.detail && <p className="ui-ask-detail">{q.detail}</p>}
        <div className="ui-ask-answers">
          <button type="button" className="btn" autoFocus onClick={() => answer(false)}>{q.no}</button>
          <button type="button" className={`btn ${q.danger ? "btn-danger" : "btn-primary"}`} onClick={() => answer(true)}>{q.yes}</button>
        </div>
      </div>
    </Sheet>
  );
}
