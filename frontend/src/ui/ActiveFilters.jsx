import { FILTER_LABEL, listOf } from "./FilterSheet";

// The filters that are on, as chips that take themselves off (Browse, and the
// Calendar on phones, where its own pills live in the Filters sheet).
//   activeFilters(query, keys, {multi, names, title}) → [{k, v, label}]
//     names: {key: {value: label}} for what the page knows (theatres, members);
//     title: the server's name for a shelf or a person.

const caps = s => s.replace(/\b\w/g, c => c.toUpperCase());

export function activeFilters(query, keys, { multi, names = {}, title } = {}) {
  return keys.filter(k => query[k]).flatMap(k => (multi.has(k) ? listOf(query[k]) : [query[k]]).map(v => ({
    k, v, label: names[k]?.[v] || (k === "decade" ? `${v}s` : k === "q" ? `“${v}”` : (k === "shelf" || k === "person") && title)
      || FILTER_LABEL[`${k}:${v}`] || caps(v) })));
}

export default function ActiveFilters({ items, onRemove, onClear, className = "" }) {
  if (!items.length) return null;
  return (
    <div className={`active-filters ${className}`} role="group" aria-label="Filters on">
      {items.map(a => (
        <button key={`${a.k}:${a.v}`} type="button" className="chip gold" onClick={() => onRemove(a)} aria-label={`Remove ${a.label}`}>
          {a.label} ×
        </button>
      ))}
      <button type="button" className="chip" onClick={onClear}>Clear all</button>
    </div>
  );
}
