import { useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import { useLocation } from "react-router-dom";
import { lockScroll } from "./scrollLock";

// The one overlay panel: slides in from the right on desktop, up from the
// bottom on phones (with a handle you can drag down to close). Escape, the
// close button, or a click on the backdrop close it; the page behind doesn't
// scroll while it's open. Sheets can stack (a screening opened from the
// activity panel); Escape closes only the top one. A link that leads to another
// page closes them all. `center`: a small one in the middle of the screen
// instead (a question; still from the bottom on phones).
const openSheets = [];

// Only the top sheet can be reached: the page (and any sheet under it) is
// inert, so Tab and screen readers stay in the sheet.
function onlyTopSheet() {
  const top = openSheets[openSheets.length - 1];
  document.getElementById("root")?.toggleAttribute("inert", !!top);
  for (const s of openSheets) s.el?.toggleAttribute("inert", s !== top);
}

// A sheet's own title (Filters, Poll settings…).
export function SheetTitle({ children }) {
  return <h2 className="ui-section-title ui-sheet-title"><span className="deco">{children}</span></h2>;
}

export default function Sheet({ onClose, label, children, className = "", center = false }) {
  const panelRef = useRef(null);
  const backRef = useRef(null);
  const drag = useRef(null);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  const cameFrom = useRef(document.activeElement);         // before a field inside takes the focus (autoFocus)

  const { pathname } = useLocation();
  const openedOn = useRef(pathname);
  useEffect(() => { if (pathname !== openedOn.current) closeRef.current(); }, [pathname]);

  // Registered once per open sheet (callers often pass a new onClose each render).
  useEffect(() => {
    const me = { el: backRef.current };
    openSheets.push(me);
    function onKey(e) {
      if (e.key === "Escape" && !e.defaultPrevented && openSheets[openSheets.length - 1] === me) {
        e.preventDefault();
        closeRef.current();
      }
    }
    window.addEventListener("keydown", onKey);
    const unlock = lockScroll();
    const prevFocus = cameFrom.current;
    onlyTopSheet();
    if (!panelRef.current?.contains(document.activeElement)) panelRef.current?.focus({ preventScroll: true });
    return () => {
      openSheets.splice(openSheets.indexOf(me), 1);
      window.removeEventListener("keydown", onKey);
      unlock();
      onlyTopSheet();                 // before the focus goes back: an inert button can't take it
      prevFocus?.focus?.({ preventScroll: true });
    };
  }, []);

  // Drag the handle down (phones) to dismiss.
  function onPointerDown(e) {
    drag.current = { y: e.clientY, dy: 0 };
    e.currentTarget.setPointerCapture(e.pointerId);
  }
  function onPointerMove(e) {
    if (!drag.current) return;
    drag.current.dy = Math.max(0, e.clientY - drag.current.y);
    if (panelRef.current) panelRef.current.style.transform = `translateY(${drag.current.dy}px)`;
  }
  function onPointerUp() {
    if (!drag.current) return;
    const { dy } = drag.current;
    drag.current = null;
    if (dy > 90) onClose();
    else if (panelRef.current) panelRef.current.style.transform = "";
  }

  return createPortal(
    <div ref={backRef} className={`ui-sheet-backdrop${center ? " center" : ""}`} onMouseDown={e => { if (e.target === e.currentTarget) onClose(); }}>
      <div
        ref={panelRef}
        className={`ui-sheet ${className}`}
        role="dialog"
        aria-modal="true"
        aria-label={label}
        tabIndex={-1}
      >
        <div
          className="ui-sheet-handle"
          aria-hidden="true"
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={onPointerUp}
        />
        <button type="button" className="ui-sheet-close" onClick={onClose} aria-label="Close">&times;</button>
        {children}
      </div>
    </div>,
    document.body,
  );
}
