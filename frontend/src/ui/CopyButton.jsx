import { useEffect, useRef, useState } from "react";

// Copies something, and says so on the button for two seconds. Where the browser won't, it's shown to copy by hand.
//   label    what's on it ("Copy", "Copy link", "Copy my result")
//   what     what it is, for the one who copies by hand ("this link")
export default function CopyButton({ text, label = "Copy", what = "this", className = "btn" }) {
  const [copied, setCopied] = useState(false);
  const timer = useRef(null);
  useEffect(() => () => clearTimeout(timer.current), []);
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      clearTimeout(timer.current);
      timer.current = setTimeout(() => setCopied(false), 2000);
    } catch { window.prompt(`Copy ${what}:`, text); }
  }
  return <button type="button" className={className} onClick={copy}>{copied ? "Copied" : label}</button>;
}
