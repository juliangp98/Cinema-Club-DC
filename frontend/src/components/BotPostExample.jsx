import EXAMPLES from "../botPostExamples.json";
import "./BotPostExample.css";

// See one, on Club settings → What the bot posts: a small drawing of what goes up, with people and films nobody here put in.
// Never a real post or a real member. The words are what the bot would say (tests/bot/test_bot_post_examples.py makes them
// from its own code); the pictures it would draw are only hinted at.

const Bold = ({ text }) => text.split(/\*\*(.+?)\*\*/).map((part, i) => (i % 2 ? <b key={i}>{part}</b> : part));

const BINGO = [1, 0, 0, 0, 2, 1, 0, 0, 0];               // 1: filled, 2: the free middle

function Picture({ kind, won }) {
  if (kind === "bingo") return <span className="peek-bingo" aria-hidden="true">{(won ? [1, 0, 0, 0, 2, 0, 0, 0, 1] : BINGO.map(b => (b === 2 ? 2 : 0))).map((b, i) => <i key={i} className={b ? "on" : ""} />)}</span>;
  return <span className="peek-month" aria-hidden="true"><b>31</b>films{[62, 34, 48, 20].map(w => <i key={w} style={{ width: `${w}%` }} />)}</span>;
}

export default function BotPostExample({ of, label }) {
  const e = EXAMPLES[of];
  return (
    <figure className="peek" aria-label={`${label}, an example`}>
      {e.said && <div className="peek-said"><b>{e.said.name}</b> {e.said.text}</div>}
      <div className={`peek-post${e.said ? " peek-reply" : ""}`}>
        {(e.posters || e.picture) && (
          <div className="peek-art">
            {e.posters?.map(title => <span key={title} className="peek-poster" aria-hidden="true">{title}</span>)}
            {e.picture && <Picture kind={e.picture} won={of === "bingo_wins_post"} />}
          </div>
        )}
        <div className="peek-words">
          {e.title && <div className="peek-title">{e.title}</div>}
          {e.lines.map((line, i) => (line ? <div key={i}><Bold text={line} /></div> : <div key={i} className="peek-gap" />))}
          {e.foot && <div className="peek-foot">{e.foot}</div>}
          {e.buttons && <div className="peek-buttons">{e.buttons.map(([b, style]) => <span key={b} className={style}>{b}</span>)}</div>}
        </div>
      </div>
      <figcaption className="ui-hint">Made up, to show how it looks.</figcaption>
    </figure>
  );
}
