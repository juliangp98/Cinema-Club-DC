import { useEffect, useRef, useState } from "react";
import { SITE_NAME, SITE_URL } from "../site";
import Icon from "./Icon";

// How a result reads when it's sent to somebody: `send` comes with it from the server (backend/share_lines.py), and it's only
// about them, with no answer in it.
//   Cinema Club DC: Marquee, Dec 26
//   💡💡💡💡🌑🌑
//   Solved it with 5 letters and 4 of 6 bulbs lit
//   https://…/play/puzzles
export const wordsOf = send => [`${SITE_NAME}: ${send.title}`, send.marks, send.said, `${SITE_URL}${send.path}`].filter(Boolean).join("\n");

// On a phone the button opens its own way of sending things. Anywhere else, it copies.
const byPhone = () => typeof navigator !== "undefined" && !!navigator.share && window.matchMedia("(pointer: coarse)").matches;

// The emoji for how it went, with Share beside them. Under every result there is: a puzzle, a round, a question, a challenge,
// a tournament, Closest, a bingo card, a scored poll. `picture`: the address of one that goes with it, where the phone takes pictures.
export default function ShareResult({ send, picture = null, className = "" }) {
  const [copied, setCopied] = useState(false);
  const timer = useRef(null), file = useRef(null);
  useEffect(() => () => clearTimeout(timer.current), []);
  useEffect(() => {                                            // got ready: a phone only shares what it's handed in the tap itself
    file.current = null;
    if (!picture || !byPhone()) return undefined;
    let here = true;
    fetch(picture).then(r => (r.ok ? r.blob() : null)).then(b => { if (here && b) file.current = new File([b], "result.jpg", { type: b.type }); }).catch(() => { /* the words will do */ });
    return () => { here = false; };
  }, [picture]);
  if (!send) return null;
  const text = wordsOf(send);
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      clearTimeout(timer.current);
      timer.current = setTimeout(() => setCopied(false), 2000);
    } catch { window.prompt("Copy your result:", text); }
  }
  async function share() {
    if (!byPhone()) return copy();
    const files = file.current && navigator.canShare?.({ files: [file.current] }) ? { files: [file.current] } : {};
    try { await navigator.share({ text, ...files }); } catch (e) { if (e?.name !== "AbortError") await copy(); }      // (AbortError: they changed their mind)
    return undefined;
  }
  return (
    <div className={`share-result ${className}`}>
      <span className="share-marks" aria-hidden="true">{send.marks}</span>
      <button type="button" className="btn btn-sm" onClick={share} aria-label={`Share your result: ${send.title}`}>
        <Icon name="share" size={16} /> <span aria-live="polite">{copied ? "Copied" : "Share"}</span>
      </button>
    </div>
  );
}
