import { useState } from "react";

// A whole number from `min` to `max`. It's held to them when you leave the
// box, not on every key, so you can clear it and type another.
export default function NumberInput({ id, label, value, min, max, onChange }) {
  const [text, setText] = useState(null);            // what's being typed (null: just the value)
  function type(e) {
    const n = Number(e.target.value);
    setText(e.target.value);
    if (e.target.value && Number.isInteger(n) && n >= min && n <= max) onChange(n);
  }
  function leave() {
    if (text) onChange(Math.max(min, Math.min(max, Math.round(Number(text)) || 0)));
    setText(null);
  }
  return <input id={id} aria-label={label} type="number" inputMode="numeric" className="share-input ui-number" min={min} max={max}
                value={text ?? value} onChange={type} onBlur={leave} />;
}
