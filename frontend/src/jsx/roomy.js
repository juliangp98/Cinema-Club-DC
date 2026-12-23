// Chrome on a Mac reserves less room for an emoji than it draws (14px of
// layout for 18px of picture at text size), so "🍿 Kernels" reads "🍿Kernels".
// There, the space after an emoji becomes a wider one, wherever text is
// rendered: every element is made by jsx-runtime.js beside this file (vite's
// jsxImportSource), so nobody has to remember it. Other browsers are left alone.

const EMOJI = "\\p{Extended_Pictographic}[\\uFE0F\\u{1F3FB}-\\u{1F3FF}]?";
const SPACED = new RegExp(`(${EMOJI}) (?! )`, "gu"), LAST = new RegExp(`${EMOJI}$`, "u");
const WIDE = "\u2002";                                     // half the text size; it still wraps like a space

let on = false;
export const setRoomy = yes => { on = yes; };

// Does this browser draw emoji wider than the room it gives them? (main.jsx asks once.)
export function drawsWide() {
  try {
    const pen = document.createElement("canvas").getContext("2d");
    pen.font = "14px sans-serif";
    const span = document.createElement("span");
    span.textContent = "🍿";
    span.style.cssText = "position:absolute;visibility:hidden;font:14px sans-serif";
    document.body.append(span);
    const room = span.getBoundingClientRect().width;
    span.remove();
    return pen.measureText("🍿").width - room > 2;
  } catch { return false; }
}

// An element's children, with room after each emoji: in one string ("🍿 Kernels")
// or across two ({icon}, " ", label). The same array back when nothing changed.
export function roomy(children) {
  if (typeof children === "string") return children.replace(SPACED, `$1${WIDE}`);
  if (!Array.isArray(children)) return children;
  let after = false, changed = false;
  const out = children.map(child => {
    if (typeof child !== "string") { after = false; return child; }
    let text = child.replace(SPACED, `$1${WIDE}`);
    if (after && text[0] === " ") text = WIDE + text.slice(1);
    after = LAST.test(child);
    if (text !== child) changed = true;
    return text;
  });
  return changed ? out : children;
}

export function withRoom(props) {
  if (!on || !props || props.children == null) return props;
  const children = roomy(props.children);
  return children === props.children ? props : { ...props, children };
}
