import { useEffect, useRef, useState } from "react";
import AnswerCard, { AnswerGrid, AnswerPic } from "./AnswerCard";
import Icon from "./Icon";
import Poster from "./Poster";

// A trivia question (questions.view in the backend), the same on the trivia card, in a challenge and for whoever checks
// today's before it's posted: what's asked, with a clue or a picture, and its choices.
//   Question   all of it. `picked`: what you chose, once it's answered; `keys`: 1 to 4 choose too (one to a page)
//   Choices    just the choices, for the quiz games
// Four posters or photos are a row (two by two on a phone); three choices sit side by side (stacked on a phone); a
// question to put in order is tapped first to last, then submitted, and stays a row on a phone, Submit in sight of the clock.
const LETTERS = "ABCD";
const COUNT = ["None", "One", "Two", "Three", "Four"];
const PLACE = ["1st", "2nd", "3rd", "4th"];
const SAID = { right: "The answer", wrong: "Your pick" };

// Whoever has a keyboard can press 1 to 4. Not while typing, and not under a sheet.
function useNumberKeys(count, press) {
  const latest = useRef(press);
  useEffect(() => { latest.current = press; });
  useEffect(() => {
    if (!count) return undefined;
    const onKey = e => {
      const n = "1234".indexOf(e.key);
      if (e.key.length !== 1 || n < 0 || n >= count || e.repeat || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.target.closest?.("input, textarea, select, [contenteditable]") || document.querySelector("[role=dialog]")) return;
      latest.current(n);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [count]);
}

// Arrow keys go from choice to choice.
function arrows(e) {
  const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
  const all = [...e.currentTarget.querySelectorAll("button")];
  const next = step && all[all.indexOf(document.activeElement) + step];
  if (!next) return;
  e.preventDefault();
  next.focus();
}

// One choice: a poster or a photo with the name under it, or the name by itself. `player`: who plays that character, once it's answered.
function Choice({ text, picture, badge, mark, note, player, on, disabled, onClick }) {
  const told = mark && <Icon name={mark === "right" ? "check" : "cross"} size={16} label={SAID[mark]} />;
  if (picture) {
    return <AnswerCard option={{ text, extra: { poster_url: picture, detail: note } }} on={on} mark={mark} badge={badge || told} disabled={disabled} onClick={onClick} />;
  }
  return (
    <button type="button" className={`trivia-option${on ? " on" : ""}${mark ? ` ${mark}` : ""}`} aria-pressed={!!on} disabled={disabled} onClick={onClick}>
      {player?.photo && <AnswerPic option={{ text: player.name, extra: { photo_url: player.photo } }} />}
      {badge && <span className="trivia-letter">{badge}</span>}
      <span className="trivia-option-text">{text}{note && <span className="answer-card-line">{note}</span>}</span>
      {told}
    </button>
  );
}

function Group({ q, label, children }) {
  return q.beside ? <AnswerGrid label={label} four onKeyDown={arrows}>{children}</AnswerGrid>
    : <div className={`trivia-options${q.options.length === 3 ? " three" : ""}`} role="group" aria-label={label} onKeyDown={arrows}>{children}</div>;
}

export function Choices({ q, picked, off = false, onPick, keys = false, label = "Answers" }) {
  const done = q.answer != null;
  useNumberKeys(keys && !done && !off ? q.options.length : 0, onPick);
  return (
    <Group q={q} label={label}>
      {q.options.map((o, i) => (
        <Choice key={o} text={o} picture={q.beside?.[i]} badge={q.beside ? null : LETTERS[i]} note={done ? q.notes?.[i] || q.players?.[i]?.name : null}
                player={done ? q.players?.[i] : null}
                mark={!done ? null : i === q.answer ? "right" : i === picked ? "wrong" : null}
                on={done && i === picked} disabled={done || off} onClick={() => onPick(i)} />
      ))}
    </Group>
  );
}

function InOrder({ q, off, onAnswer, keys }) {
  const [placed, setPlaced] = useState([]);
  const done = q.answer != null, all = q.options.length, left = all - placed.length;
  const tap = i => setPlaced(now => (now.includes(i) ? now.filter(x => x !== i) : [...now, i]));
  useNumberKeys(keys && !done && !off ? all : 0, tap);
  if (done) {
    return (
      <Group q={q} label="The right order">
        {q.order.map((i, at) => {
          const yours = q.yours ? q.yours.indexOf(i) : at;
          return <Choice key={i} text={q.options[i]} picture={q.beside?.[i]} badge={at + 1} on disabled mark={q.yours && (yours === at ? "right" : "wrong")}
                         note={[q.notes?.[i], yours !== at && `you had it ${PLACE[yours]}`].filter(Boolean).join(", ")} />;
        })}
      </Group>
    );
  }
  return (
    <>
      <Group q={q} label="Tap them in order">
        {q.options.map((o, i) => (
          <Choice key={o} text={o} picture={q.beside?.[i]} badge={placed.includes(i) && placed.indexOf(i) + 1} on={placed.includes(i)} disabled={off} onClick={() => tap(i)} />
        ))}
      </Group>
      {!off && (
        <div className="trivia-order">
          <button type="button" className="btn btn-sm" disabled={!placed.length} onClick={() => setPlaced(now => now.slice(0, -1))}>Undo</button>
          <button type="button" className="btn btn-sm btn-primary" disabled={left > 0} onClick={() => onAnswer(placed)}>Submit</button>
          <span className="ui-hint" role="status">
            {!placed.length ? "Tap them in order, first to last." : left ? `${COUNT[placed.length]} placed, ${COUNT[left].toLowerCase()} to go.` : "All placed. Tap one to take it back."}
          </span>
        </div>
      )}
    </>
  );
}

// The picture a question comes with. One that says what's asked has to be there; a poster is only company.
function Above({ q }) {
  const [lost, setLost] = useState(false);
  if (!q.above) return q.instead ? <p className="ui-hint">{q.instead}.</p> : null;
  if (lost) return q.above[0].asked ? <p className="ui-hint">The picture won't load. Reload the page to try again.</p> : null;
  return (
    <div className={`trivia-above${q.kind === "still" ? " still" : ""}`}>
      {q.above.map(p => <Poster key={p.url} movie={{ poster_url: p.url }} alt={p.alt} wide={q.kind === "still" ? 560 : 180} loading="eager" onLost={() => setLost(true)} />)}
    </div>
  );
}

export default function Question({ q, picked, off = false, onAnswer, keys = false }) {
  const [asked, clue] = q.prompt.split("\n");
  const Answers = q.shape === "order" ? InOrder : Choices;
  const id = `${asked} ${q.options}`;
  return (
    <div className={`trivia-question${q.shape === "order" ? " in-order" : ""}`}>
      <p className="trivia-q">{asked}</p>
      {clue && (q.kind === "emoji" ? <p className="quiz-emojis">{clue}</p> : <blockquote className="quiz-quote">{clue}</blockquote>)}
      <div className="trivia-body">
        <Above key={q.above?.[0]?.url} q={q} />
        <div className="trivia-choices">
          <Answers key={id} q={q} picked={picked} off={off} onPick={onAnswer} onAnswer={onAnswer} keys={keys} />
          {keys && !off && q.answer == null && <p className="ui-hint trivia-keys">Keys 1 {q.options.length > 2 ? "to" : "and"} {q.options.length} work too.</p>}
        </div>
      </div>
    </div>
  );
}
