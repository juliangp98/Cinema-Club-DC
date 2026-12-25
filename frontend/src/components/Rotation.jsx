import { useEffect, useState } from "react";
import { getJson, useJson } from "../api";
import { longWeekday } from "../dates";
import Icon from "../ui/Icon";
import { SettingRow } from "../ui/Settings";
import { Segmented } from "../ui/TicketRow";
import ToggleChip from "../ui/ToggleChip";
import { PUZZLE_ICONS } from "./puzzles/icons";
import "./Rotation.css";

// What comes up each day in a club (backend/rotation.py), under its switches in Club settings → Games: the games the day's
// puzzle goes through and their order, and the kinds of question the question of the day is asked from. The bot has the same.
const ORDERS = [{ status: "week", label: "A game for each weekday" }, { status: "shuffled", label: "Shuffled" }];

// [what there is to pick from, save(what to send, what it'll look like meanwhile)], or [undefined] until it's here.
export function useRotation(group, apiBase, { run, update }) {
  const url = `${apiBase}/api/groups/${group.slug}/rotation`;
  const { data, reload } = useJson(url);
  const [mine, setMine] = useState(null);
  const games = JSON.stringify(group.quizzes || {});
  useEffect(() => { setMine(null); reload(); }, [games]);   // eslint-disable-line react-hooks/exhaustive-deps
  const now = mine || data;
  async function save(change, shown) {
    setMine({ ...now, ...shown });
    await run(() => update({ rotation: change }));
    setMine(await getJson(url, { cache: false }).catch(() => null));          // what it is now, whether that worked or not
  }
  return [now, save];
}

// A chip for each, all of them lit but the ones left out. The last one can't be.
function Included({ rows, label, onChange }) {
  const on = rows.filter(r => r.on);
  const flip = row => onChange(rows.map(r => (r === row ? { ...r, on: !r.on } : r)));
  return (
    <div className="filter-chips" role="group" aria-label={label}>
      {rows.map(r => (
        <ToggleChip key={r.key} on={r.on} disabled={r.on && on.length === 1} title={r.on && on.length === 1 ? "At least one stays in" : undefined} onClick={() => flip(r)}>{r.label}</ToggleChip>
      ))}
    </div>
  );
}
const keys = rows => rows.filter(r => r.on).map(r => r.key);

export function PuzzleRotation({ group, rotation: [now, save] }) {
  if (!now) return null;
  return (
    <>
      <SettingRow stack label="In the day's rotation" hint={`Tap one to leave it out. It can still be played any time.${group.is_home ? " People who aren't in a club get this club's puzzle." : ""}`}>
        <Included rows={now.puzzles} label="In the day's rotation" onChange={puzzles => save({ puzzles: keys(puzzles) }, { puzzles })} />
      </SettingRow>
      <SettingRow stack label="Order" hint={`${now.shuffled ? "Every game comes up once before any comes round again." : "A left-out game's day goes to one of the others."} Today's stays as it is: changes count from tomorrow.`}>
        <Segmented label="Order" options={ORDERS} value={now.shuffled ? "shuffled" : "week"} onChange={v => v && save({ shuffled: v === "shuffled" }, { shuffled: v === "shuffled" })} />
      </SettingRow>
      {!now.shuffled && (
        <ol className="rota" aria-label="The next seven days">
          {now.coming.map(d => <li key={d.day}><Icon name={PUZZLE_ICONS[d.key] || "puzzle"} size={18} /><span className="ui-hint">{longWeekday(`${d.day}T12:00`)}</span><strong>{d.label}</strong></li>)}
        </ol>
      )}
    </>
  );
}

export function QuestionKinds({ rotation: [now, save] }) {
  if (!now) return null;
  return (
    <SettingRow stack label="Kinds of question of the day" hint="They're shuffled, and the ones that haven't come up lately go first. Tap one to leave it out; quiz games are here while they're on. If none of yours can be asked one day, another stands in.">
      <Included rows={now.kinds} label="Kinds of question of the day" onChange={kinds => save({ kinds: keys(kinds) }, { kinds })} />
    </SettingRow>
  );
}
