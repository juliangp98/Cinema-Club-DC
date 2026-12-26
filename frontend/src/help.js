import HELP from "./help.json";

// The Help guide's content and the site's places (7f), one copy for the Help
// page, the page tours and the AI answers (the backend reads help.json too).
// A place is somewhere a link can take you — {label, to}; `to`'s #anchor is
// the element the arrival glow lights. Text links: [words](place-id), or
// [words](help:topic-id) for another Help topic.
export const SECTIONS = HELP.sections;
export const PLACES = HELP.places;
export const TOPICS = Object.fromEntries(SECTIONS.flatMap(s => s.items.map(i => [i.id, { ...i, section: s.id }])));

export const LINK = /\[([^\]]+)\]\(([a-z0-9-]+(?::[a-z0-9-]+)?)\)/g;

// Where a link reference goes: a place's address, a Help topic, or null.
export function hrefOf(ref) {
  if (ref.startsWith("help:")) return TOPICS[ref.slice(5)] ? `/help#${ref.slice(5)}` : null;
  return PLACES[ref]?.to || null;
}

// A place outside the site (the code on GitHub): opened in a new tab.
export const isOutside = to => /^https?:\/\//.test(to || "");

// The words alone, for searching and plain-text uses.
export const plain = text => (text || "").replace(LINK, "$1");

// The topics likeliest to answer a question in your own words — the same
// ranking ✨ Ask and CinemaBot start from (help_ai.ranked): the words in the
// question count most (and what else people call it, `also`), then the
// section's title and the answer; a word that's in few topics counts for more,
// and so does a question that's all about it.
const STOP = new Set(HELP.stopwords);
const EMOJI = /^[^a-z0-9]/;
function stem(w) {
  if (w.length > 4 && w.endsWith("ies")) w = `${w.slice(0, -3)}y`;
  else {
    const end = ["ing", "ed", "es", "s"].find(e => w.length > e.length + 2 && w.endsWith(e) && !w.endsWith("ss"));
    if (end) w = w.slice(0, -end.length);
  }
  if (w.length > 3 && w.at(-1) === w.at(-2) && !"aeiouls".includes(w.at(-1))) w = w.slice(0, -1);
  return w.length > 3 && w.endsWith("e") ? w.slice(0, -1) : w;
}
export function words(text) {
  let said = (text || "").toLowerCase().replace(/n['’]t\b|['’](?:s|re|ll|ve|d|m)\b/g, "").replaceAll("-", " ");
  for (const [from, to] of Object.entries(HELP.same)) {
    if (from.includes(" ")) said = said.replace(new RegExp(`\\b${from}\\b`, "g"), to);
    else if (EMOJI.test(from)) said = said.replaceAll(from, ` ${to} `);
  }
  return (said.match(/[a-z0-9]+/g) || []).map(w => (Object.hasOwn(HELP.same, w) ? HELP.same[w] : w)).filter(w => w.length > 2 && !STOP.has(w)).map(stem);
}

// Whether there's something to go on: "rsvp" by itself is a search.
export function isQuestion(q) {
  const about = words(q).length;
  return about > 1 || (about === 1 && (q.match(/[\p{L}\p{N}_'’]+/gu) || []).length > 2);
}

let read = null;
function topics() {
  if (read) return read;
  const rows = SECTIONS.flatMap(s => s.items.map(i => ({
    t: TOPICS[i.id], title: new Set(words(i.q)), asked: new Set([...words(i.q), ...words(i.also)]), section: new Set(words(s.title)), answer: new Set(words(plain(i.a))),
  })));
  const n = new Map();
  for (const r of rows) for (const w of new Set([...r.asked, ...r.answer])) n.set(w, (n.get(w) || 0) + r.asked.has(w) + r.answer.has(w) / 4);
  read = { rows, says: new Map([...n].map(([w, of]) => [w, Math.log(1 + rows.length / of)])) };
  return read;
}

export function rank(q, n = 5) {
  const ws = [...new Set(words(q))];
  if (!ws.length) return [];
  const { rows, says } = topics();
  const all = r => ws.filter(w => r.title.has(w)).length / (r.title.size || 1);
  const score = r => ws.reduce((sum, w) => sum + (says.get(w) || 0) * (4 * r.asked.has(w) + r.section.has(w) / 2 + r.answer.has(w)), 0) * (1 + all(r));
  return rows.map(r => ({ t: r.t, score: score(r) })).filter(x => x.score).sort((a, b) => b.score - a.score).slice(0, n).map(x => x.t);
}
