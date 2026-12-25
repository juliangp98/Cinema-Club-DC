import { useEffect, useRef } from "react";
import { count } from "../../names";
import Poster from "../../ui/Poster";
import { filmed } from "./film";
import TitleBox, { saying } from "./TitleBox";

// Marquee (backend/marquee.py): a film's title in dark letters. Name letters, by the keys here or a real keyboard, or say
// what it is. What isn't in it puts out a bulb.
const KEYS = ["QWERTYUIOP", "ASDFGHJKL", "ZXCVBNM"];

function useTyping(on, press) {
  const latest = useRef(press);
  useEffect(() => { latest.current = press; });
  useEffect(() => {
    if (!on) return undefined;
    const onKey = e => {
      if (!/^[a-z]$/i.test(e.key) || e.repeat || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.target.closest?.("input, textarea, select, [contenteditable]") || document.querySelector("[role=dialog]")) return;
      latest.current(e.key.toUpperCase());
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [on]);
}

function said(last) {
  if (!last) return null;
  if (last.said) return last.right ? null : `It isn't “${last.said}”.`;
  return last.right ? `${last.letter}: ${last.times === 1 ? "one" : last.times} of them.` : `No ${last.letter}.`;
}

export default function Marquee({ play, busy, onMove, apiBase }) {
  const { board, used, bulbs, out, hints, last, film } = play;
  const had = Object.fromEntries(used.map(u => [u.letter, u.right ? "hit" : "miss"]));
  const press = letter => { if (!busy && !had[letter]) onMove({ letter }); };
  useTyping(!play.done, press);
  return (
    <div className="marquee-game">
      <div className="marquee-board">
        <div className="marquee-bulbs" role="img" aria-label={`${bulbs - out} of ${count(bulbs, "bulb")} lit`}>{Array.from({ length: bulbs }, (_, i) => <i key={i} className={i >= bulbs - out ? "out" : ""} />)}</div>
        <div className="marquee-title" style={{ "--longest": Math.max(...board.map(w => w.length)) }} role="img" aria-label={board.map(w => w.map(c => c || "blank").join(" ")).join(", ")}>
          {board.map((word, w) => (
            <span key={w} className="marquee-word">{word.map((c, i) => <span key={i} className={`marquee-letter${c ? (/[A-Z]/.test(c) ? " lit" : " sign") : ""}`}>{c}</span>)}</span>
          ))}
        </div>
      </div>
      {!play.done && (
        <>
          <p role="status">{said(last) || "Pick a letter."} {hints.map(h => <span key={h} className="ui-hint">{h} </span>)}</p>
          <div className="marquee-keys" role="group" aria-label="Letters">
            {KEYS.map(row => (
              <div key={row} className="marquee-row">
                {[...row].map(c => <button key={c} type="button" className={`marquee-key ${had[c] || ""}`} disabled={busy || !!had[c]} onClick={() => press(c)}>{c}</button>)}
              </div>
            ))}
          </div>
          <TitleBox apiBase={apiBase} label="The title" placeholder="Know it? Type the title" button="Solve" clear={last?.said && play.out} busy={busy} onSay={said => onMove(saying(said, "solve"))} />
        </>
      )}
      {film && (
        <div className="quiz-reveal">
          <Poster movie={film} className="quiz-film-poster" wide={84} loading="eager" />
          <p>It's <strong>{filmed(film)}</strong>.</p>
        </div>
      )}
    </div>
  );
}
