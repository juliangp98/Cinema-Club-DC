import { useCallback, useState } from "react";

// Something you did that didn't work, said once next to the button that did
// it. Nothing to say, nothing shown.
export default function ActionError({ children, className = "" }) {
  return children ? <p className={`ui-error${className ? ` ${className}` : ""}`} role="alert">{children}</p> : null;
}

// [error, run, setError]: run(fn, "Couldn't save that. Try again.") does it and
// gives back what it answered, or null once the server's reason (or that
// line) is in `error`.
export function useAction() {
  const [error, setError] = useState("");
  const run = useCallback(async (fn, sorry = "That didn't work. Try again.") => {
    setError("");
    try { return (await fn()) ?? true; }
    catch (e) { setError(e?.data?.error || sorry); return null; }
  }, []);
  return [error, run, setError];
}
