// What this device remembers. A browser that blocks storage (some private
// windows do) just forgets; nothing breaks.
export function recall(key) {
  try { return localStorage.getItem(key); } catch { return null; }
}
export function keep(key, value) {        // null: forget it
  try {
    if (value == null) localStorage.removeItem(key);
    else localStorage.setItem(key, String(value));
  } catch { /* blocked */ }
}
// The same for this tab only, until it's closed: what nobody else on this device should find.
export function recallHere(key) {
  try { return sessionStorage.getItem(key); } catch { return null; }
}
export function keepHere(key, value) {
  try {
    if (value == null) sessionStorage.removeItem(key);
    else sessionStorage.setItem(key, String(value));
  } catch { /* blocked */ }
}
