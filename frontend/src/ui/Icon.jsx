import { SHAPES } from "./iconShapes";

// One of the site's own icons (the style guide shows them all; frontend/brand/ui-icons.mjs draws them).
// Beside a word it says nothing to a screen reader; on its own it needs a `label`. It takes the text's color.
export default function Icon({ name, size = 24, label, className = "" }) {
  return (
    <svg className={`ui-icon${className ? ` ${className}` : ""}`} width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
         strokeWidth={size <= 16 ? 2 : 1.8} strokeLinecap="round" strokeLinejoin="round"
         {...(label ? { role: "img", "aria-label": label } : { "aria-hidden": true })}>
      {SHAPES[name]}
    </svg>
  );
}
