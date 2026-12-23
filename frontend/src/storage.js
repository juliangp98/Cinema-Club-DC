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
