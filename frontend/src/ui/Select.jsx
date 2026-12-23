import Icon from "./Icon";

// The site's one dropdown: a native <select> (so phones get their own picker)
// in the kit's field look, with its chevron drawn inside the padding rather
// than the browser's at the very edge. `options` are {value, label}; `size`
// "sm" is the chip-sized pill for rows and filter bars (a member's role, a
// poll's answer, Any theatre). Stretched by its parent, it fills the width.
export default function Select({ value, onChange, options, label, size, className = "", ...props }) {
  return (
    <span className={`ui-select${size === "sm" ? " sm" : ""}${className ? ` ${className}` : ""}`}>
      <select value={value} aria-label={label} onChange={e => onChange(e.target.value)} {...props}>
        {options.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
      <Icon name="chevron" size={14} />
    </span>
  );
}
