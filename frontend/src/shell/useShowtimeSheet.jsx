import { useState, useCallback, useRef } from "react";
import ShowtimeDrawer from "../components/ShowtimeDrawer";
import { groupParam } from "../scope";
import { getJson, rsvp, attend } from "../api";
import { CardState } from "../ui/Loading";
import Sheet, { SheetTitle } from "../ui/Sheet";

// [open, trouble]: open(id) looks a screening up and gives it to onOpen;
// `trouble` (render it) is a sheet saying it couldn't be opened, or null.
export function useOpenShowtime({ apiBase, groupId, onOpen }) {
  const [failed, setFailed] = useState(null);       // { id, error }, error null while trying again
  const latest = useRef(onOpen);
  latest.current = onOpen;

  const open = useCallback(id => {
    setFailed(prev => prev && { id, error: null });
    getJson(`${apiBase}/api/showtimes/${id}?${groupParam(groupId)}`)
      .then(s => { setFailed(null); latest.current(s); })
      .catch(error => setFailed({ id, error }));
  }, [apiBase, groupId]);

  const trouble = failed && (
    <Sheet label="Screening" onClose={() => setFailed(null)} className="share-sheet">
      <div className="share-sheet-body">
        <SheetTitle>Screening</SheetTitle>
        {failed.error?.status === 404 ? <p className="ui-hint">That screening isn't listed any more. The theatre may have cancelled it.</p>
          : <CardState what="this screening" error={failed.error} onRetry={() => open(failed.id)} />}
      </div>
    </Sheet>
  );
  return [open, trouble];
}

// Open any screening's drawer from a page that doesn't otherwise manage
// showtimes: const { openShowtime, sheet } = useShowtimeSheet(...); render {sheet}.
// openShowtime takes its id, or the screening itself when you have it (what
// rsvp() answered, with anything it has to ask).
export default function useShowtimeSheet({ user, apiBase, groupId, onChange }) {
  const [selected, setSelected] = useState(null);
  const [open, trouble] = useOpenShowtime({ apiBase, groupId, onOpen: s => setSelected([s]) });
  const openShowtime = useCallback(s => (typeof s === "object" ? setSelected([s]) : open(s)), [open]);

  const patch = (id, fields) => setSelected(prev => (prev ? prev.map(s => (s.id === id ? { ...s, ...fields } : s)) : prev));

  // Both throw when the server says no: the ticket says why.
  async function onRsvp(showtimeId, status) {
    patch(showtimeId, await rsvp(apiBase, showtimeId, status, groupId));
    onChange?.();
  }

  async function onAttendance(showtimeId, status) {
    await attend(apiBase, showtimeId, status);
    patch(showtimeId, { user_attendance: status });
    onChange?.();
  }

  const sheet = selected ? (
    <ShowtimeDrawer showtimes={selected} user={user} groupId={groupId} apiBase={apiBase}
                    onClose={() => setSelected(null)} onRsvp={onRsvp} onAttendance={onAttendance} />
  ) : trouble;
  return { openShowtime, sheet };
}
