import { useEffect, useRef, useState } from "react";
import { send } from "../api";
import { useSaveStatus } from "../ui/Settings";

// What every page saves with: `run(fn, words)` says how it went beside the row, `update({field: value})` saves the club, one at
// a time and in the order you made them (the last one is what stays), and `set(field)` is what a switch calls.
export default function useClubSaves(group, base, onChanged) {
  const saves = useSaveStatus(), run = saves[1];
  const queue = useRef(Promise.resolve()), waiting = useRef(0);
  const update = async payload => {
    waiting.current += 1;
    const sent = queue.current.then(() => send(base, "PUT", payload)).finally(() => { waiting.current -= 1; });
    queue.current = sent.catch(() => {});
    onChanged?.(await sent);
    return true;
  };
  return { saves, run, update, waiting, set: field => v => run(() => update({ [field]: v })) };
}

// A list of theatres with one switched: shown at once, put back if it didn't save. [the set, switch one]
export function useTheatreSet(group, field, { run, update, waiting }) {
  const [on, setOn] = useState(new Set(group[field] || []));
  useEffect(() => {
    if (!waiting.current) setOn(new Set(group[field] || []));           // (else more of your changes are on their way)
  }, [group]);   // eslint-disable-line react-hooks/exhaustive-deps
  const flip = async slug => {
    const next = new Set(on);
    if (next.has(slug)) next.delete(slug); else next.add(slug);
    setOn(next);
    if (!(await run(() => update({ [field]: [...next] })))) setOn(now => (now === next ? on : now));
  };
  return [on, flip];
}
