import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import PageHeader from "../ui/PageHeader";
import SectionMenu from "../ui/SectionMenu";
import Panel from "../ui/Panel";
import RichText from "../ui/RichText";
import SearchField, { SearchAction } from "../ui/SearchField";
import { useShell } from "../shell/AppShell";
import { send } from "../api";
import { SECTIONS, TOPICS, plain, rank, words } from "../help";
import usePageMeta, { faqLd } from "../seo";
import { SITE_NAME } from "../site";

// The help guide (R11): one searchable page, a section per area of the site,
// each a few questions with short answers — in help.json (7f), with links
// straight to the place in the site. Deep links: /help#<section> or
// /help#<topic>, which opens it and lights it up. Typing filters as you go;
// signed-in accounts can also ✨ Ask in their own words (the AI answers from
// these topics only). Keep it in step with the site — if a feature changes,
// change its answer.

const norm = s => s.toLowerCase();
const text = (sec, item) => norm(`${sec.title} ${item.q} ${plain(item.a)}`);

function Answer({ a }) {
  if (a.loading) return <Panel tone="gold" className="help-answer" title="✨ Thinking…" />;
  return (
    <Panel tone="gold" className="help-answer" title={a.answer ? "✨ AI answer" : "✨ Best matches"}
           hint={a.answer ? "From the topics below. AI can get things wrong" : a.note}>
      {a.answer && <p><RichText text={a.answer} /></p>}
      {a.topics?.length > 0 && (
        <ul className="help-answer-topics">
          {a.topics.filter(id => TOPICS[id]).map(id => <li key={id}><Link to={`/help#${id}`}>{TOPICS[id].q}</Link></li>)}
        </ul>
      )}
    </Panel>
  );
}

// What TMDB asks of everyone who uses it (themoviedb.org/api-terms-of-use): its sentence word for word, and its logo as
// it comes, smaller than our own name. And what OMDb's license asks: its name, and the license. Not in help.json, which
// is what the AI answers from.
function Credits() {
  const to = href => ({ href, target: "_blank", rel: "noopener noreferrer" });
  const tmdb = to("https://www.themoviedb.org");
  return (
    <section id="credits" className="help-section help-foot">
      <h2 className="help-title">Credits</h2>
      <a {...tmdb} className="credit-logo"><img src="/tmdb.svg" alt="TMDB" width="92" height="12" /></a>
      <p className="ui-hint">This website uses <a {...tmdb} className="rich-link">TMDB</a> and the TMDB APIs but is not
        endorsed, certified, or otherwise approved by TMDB.</p>
      <p className="ui-hint">Awards, ratings and plots from OMDb (<a {...to("https://www.omdbapi.com")} className="rich-link">omdbapi.com</a>),
        licensed <a {...to("https://creativecommons.org/licenses/by-nc/4.0/")} className="rich-link">CC BY-NC 4.0</a>.</p>
    </section>
  );
}

export default function HelpPage({ apiBase = "" }) {
  const shell = useShell() || {};
  const [q, setQ] = useState("");
  const [asked, setAsked] = useState(null);           // {q, loading} or the answer
  const canAsk = !!shell.user && !shell.user.is_guest && !!shell.groupId;   // ✨ is for club members
  // Search engines: Help's questions as an FAQ (plain words, no link markup).
  usePageMeta(() => ({ title: "Help", path: "/help",
    description: `How ${SITE_NAME} works: finding films, making plans with a club, alerts, Discord and more.`,
    jsonLd: faqLd(Object.values(TOPICS).map(t => ({ q: t.q, a: plain(t.a) }))) }), []);
  const shown = useMemo(() => {
    const ws = norm(q).split(/\s+/).filter(Boolean);
    if (!ws.length) return SECTIONS;
    return SECTIONS.map(sec => ({ ...sec, items: sec.items.filter(item => ws.every(w => text(sec, item).includes(w))) }))
      .filter(sec => sec.items.length);
  }, [q]);
  const near = useMemo(() => (q && !shown.length ? rank(q) : []), [q, shown.length]);

  async function ask(e) {
    e?.preventDefault?.();
    const question = q.trim();
    if (!canAsk || words(question).length < 2 || asked?.q === question) return;
    setAsked({ q: question, loading: true });
    try {
      setAsked({ q: question, ...(await send(`${apiBase}/api/help/ask`, "POST", { q: question })) });
    } catch (err) {
      setAsked({ q: question, topics: rank(question).map(i => i.id), note: err.data?.error || "Couldn't ask right now. Here are the closest topics." });
    }
  }

  return (
    <div className="page help-page">
      <PageHeader title="Help" />
      <div className="help-tools">
        <SearchField className="help-search" label="Search help" value={q} onSubmit={ask}
                     placeholder={canAsk ? "Search, or ask a question and tap ✨" : "Search help (kernels, Discord, alerts…)"}
                     onChange={v => { setQ(v); if (!v) setAsked(null); }}
                     action={canAsk && (
                       <SearchAction onClick={ask} disabled={words(q).length < 2 || asked?.loading} busy={asked?.loading}
                                     aria-label="Ask in your own words" title="Ask in your own words: the AI answers from these topics">✨</SearchAction>
                     )} />
        {shell.user && !shell.user.is_guest && (
          <button type="button" className="btn btn-sm" onClick={() => shell.startTour?.()}>Take the tour</button>
        )}
      </div>
      {/* Wide screens (7f): the topics down the side, beside the questions. */}
      <div className="ui-split side-first" style={{ "--split-side": "220px" }}>
      <aside className="ui-split-side sticky">
      {!q && (
        <div className="help-toc"><SectionMenu label="Help topics" items={[...SECTIONS.map(s => ({ id: s.id, label: s.title })), { id: "credits", label: "Credits" }]} /></div>
      )}
      </aside>
      <div className="help-main">
      {asked && asked.q === q.trim() && <Answer a={asked} />}
      {shown.length === 0 && !(asked && asked.q === q.trim()) && (
        <div className="pv-empty">
          <p>Nothing has every word of “{q}”.{canAsk ? " Tap ✨ to ask it in your own words" : ""}
            {near.length ? (canAsk ? ", or try the closest topics:" : " The closest topics:") : "."}{" "}
            {!near.length && <Link to="/help" onClick={() => setQ("")}>See every topic</Link>}</p>
          {near.length > 0 && (
            <ul className="help-answer-topics">
              {near.map(i => <li key={i.id}><Link to={`/help#${i.id}`} onClick={() => setQ("")}>{i.q}</Link></li>)}
            </ul>
          )}
        </div>
      )}
      {shown.map(sec => (
        <section key={sec.id} id={sec.id} className="help-section">
          <h2 className="help-title">{sec.title}</h2>
          {sec.items.map(item => (
            <details key={item.id} id={item.id} className="help-item" open={!!q}>
              <summary>{item.q}</summary>
              <p><RichText text={item.a} /></p>
            </details>
          ))}
        </section>
      ))}
      {!q && <p className="ui-hint help-foot"><RichText text={`Start a club in your city: ${SITE_NAME} is open source: [run your own](repo).`} /></p>}
      <Credits />
      </div>
      </div>
    </div>
  );
}
