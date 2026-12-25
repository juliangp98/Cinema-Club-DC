import { createContext, useCallback, useContext, useEffect, useId, useMemo, useRef, useState } from "react";
import { SectionTitle } from "./PageHeader";

// The settings standard (7g): every setting on the site — yours (Me →
// Settings), a club's (Club → Settings), and the questions asked in place —
// is built from these, so they look and behave the same everywhere:
//   SettingsSection  a titled section, with one line on what it covers
//   SettingsGroup    a small heading over some of them ("Every day")
//   SettingRow       a label and hint on the left, its control on the right
//                    (stacked on phones; `stack`: always, for wide controls)
//   Switch           on / off (a toggle, not a checkbox)
//   SwitchRow        a SettingRow with a Switch, which stays beside its words
// Settings save as you change them. On a page of them (SavedBeside), "Saved" or
// the error is beside the one you changed; anywhere else useSaveStatus +
// SaveStatus say it in one place. The pages themselves are in ui/SettingsPages.

export function SettingsSection({ id, title, intro, children, className = "" }) {
  return (
    <section id={id} className={`ui-settings-section${className ? ` ${className}` : ""}`} aria-labelledby={id && `${id}-title`}>
      <SectionTitle><span id={id && `${id}-title`}>{title}</span></SectionTitle>
      {intro && <p className="ui-hint ui-settings-intro">{intro}</p>}
      {children}
    </section>
  );
}

export function SettingsGroup({ title, children }) {
  return (
    <div className="ui-settings-group" role="group" aria-label={title}>
      <h3 className="ui-settings-group-title">{title}</h3>
      {children}
    </div>
  );
}

const Page = createContext(null);           // a page of settings: what was saved last, and the row it was in

// Around a page of settings. `saves`: its useSaveStatus().
export function SavedBeside({ saves: [status, , touch], children }) {
  const page = useMemo(() => ({ status, touch }), [status, touch]);
  return (
    <Page.Provider value={page}>
      <SaveStatus status={status} aside={!status || !!status.at} />
      {children}
    </Page.Provider>
  );
}

// [what to say beside this row, props for whatever holds its controls]: a row knows it was the one you touched
// before its control saves anything, and the save remembers which it was.
export function useSavedHere() {
  const page = useContext(Page), here = useId();
  const touch = page?.touch;
  const marks = useMemo(() => {
    if (!touch) return {};
    const mark = () => touch(here);
    return { onClickCapture: mark, onChangeCapture: mark, onSubmitCapture: mark, onBlurCapture: mark };
  }, [touch, here]);
  const s = page?.status;
  return [s?.at === here ? <span className={`ui-saved${s.ok ? "" : " err"}`} aria-hidden="true">{s.text}</span> : null, marks];
}

// `id`: what a link to this setting lights up. `links`: a line of them under the hint.
export function SettingRow({ label, hint, children, id, labelId, disabled, stack, beside, links }) {
  const [saved, marks] = useSavedHere();
  return (
    <div id={id} className={`ui-setting${disabled ? " off" : ""}${stack ? " stack" : ""}${beside ? " sw" : ""}`} {...marks}>
      <div className="ui-setting-text">
        <span className="ui-setting-label"><span id={labelId}>{label}</span>{saved}</span>
        {hint && <span className="ui-hint">{hint}</span>}
        {!stack && links}
      </div>
      {children && <div className="ui-setting-control">{children}</div>}
      {stack && links}
    </div>
  );
}

// Controls that aren't one row (a club's theatres): the same, with what's saved under them.
export function SavedHere({ children, ...rest }) {
  const [saved, marks] = useSavedHere();
  return <div {...rest} {...marks}>{children}{saved && <p className="ui-saved-under">{saved}</p>}</div>;
}

export function Switch({ checked, onChange, label, labelledBy, disabled }) {
  return (
    <button type="button" role="switch" aria-checked={!!checked} aria-label={labelledBy ? undefined : label}
            aria-labelledby={labelledBy} disabled={disabled} className={`ui-switch${checked ? " on" : ""}`}
            onClick={() => onChange(!checked)}>
      <span className="ui-switch-knob" aria-hidden="true" />
    </button>
  );
}

export function SwitchRow({ label, hint, checked, onChange, disabled, id, links }) {
  const labelId = useId();
  return (
    <SettingRow label={label} hint={hint} id={id} labelId={labelId} disabled={disabled} beside links={links}>
      <Switch checked={checked} onChange={onChange} labelledBy={labelId} disabled={disabled} />
    </SettingRow>
  );
}

// [status, save, touch]: `save(promise-making fn)` runs it and shows "Saved" for
// a moment, or the error, beside the row that was touched last if it's on a page of them.
export function useSaveStatus() {
  const [status, setStatus] = useState(null);
  const timer = useRef(null), row = useRef(null);
  useEffect(() => () => clearTimeout(timer.current), []);
  const touch = useCallback(id => { row.current = id; }, []);
  const save = useCallback(async (fn, done = "Saved") => {
    const at = row.current;
    clearTimeout(timer.current);
    try {
      const out = await fn();
      setStatus({ ok: true, text: done, at });
      timer.current = setTimeout(() => setStatus(null), 2200);
      return out;
    } catch (e) {
      setStatus({ ok: false, text: e?.data?.error || e?.message || "Couldn't save that. Try again.", at });
      return undefined;
    }
  }, []);
  return [status, save, touch];
}

// `aside`: it's shown somewhere else, so this is only for whoever's listening to the page.
export function SaveStatus({ status, aside }) {
  return (
    <p className={`ui-save-status${status ? (status.ok ? " ok" : " err") : ""}${aside ? " sr-only" : ""}`} role="status" aria-live="polite">
      {status ? status.text : ""}
    </p>
  );
}
