import NumberInput from "../ui/NumberInput";
import { SettingRow, SwitchRow } from "../ui/Settings";
import ToggleChip from "../ui/ToggleChip";
import { MAX_LOCKS, MAX_POINTS, TIERS } from "./pollRules";

const LABELS = { single: ["Right pick"], ranked: ["1st choice", "2nd", "3rd"], tiers: TIERS };

// A scoring mode's settings in the poll editor: what a right pick is worth,
// how many Locks each member gets, and whether wrong picks lose kernels.
export default function PollScoring({ mode, rules, onChange }) {
  const set = changes => onChange({ ...rules, ...changes });
  return (
    <div className="pv-rules">
      {rules.points && (
        <SettingRow label="Kernels for a right pick" hint={`0 to ${MAX_POINTS} each`}>
          <div className="pv-rules-numbers">
            {rules.points.map((n, i) => (
              <label key={LABELS[mode][i]}>
                <span>{LABELS[mode][i]}</span>
                <NumberInput value={n} min={0} max={MAX_POINTS} onChange={v => set({ points: rules.points.map((p, j) => (j === i ? v : p)) })} />
              </label>
            ))}
          </div>
        </SettingRow>
      )}
      {mode === "tiers" && (
        <SettingRow label="Locks each" hint="How many of their picks a member can call a Lock">
          <div className="pv-rules-numbers">
            {rules.locks != null && (
              <label><span className="sr-only">Locks each</span>
                <NumberInput value={rules.locks} min={0} max={MAX_LOCKS} onChange={v => set({ locks: v })} /></label>
            )}
            <ToggleChip on={rules.locks == null} onClick={() => set({ locks: rules.locks == null ? 5 : null })}>No limit</ToggleChip>
          </div>
        </SettingRow>
      )}
      <SwitchRow label="Wrong picks lose kernels" checked={rules.wrong} onChange={v => set({ wrong: v })}
                 hint={mode === "ranked" ? "Missing with all three costs what the 1st choice was worth" : "A miss costs what the pick was worth"} />
    </div>
  );
}
