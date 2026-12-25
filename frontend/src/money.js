// Dollars as Closest without going over says and reads them (backend/closest.py does the same).
const SIZES = [[1e9, "B", 3], [1e6, "M", 1], [1e3, "K", 0]];
const SAID = /^\$? ?(\d[\d,]*(?:\.\d+)?|\.\d+) ?(k|thousand|mm?|mil|mill|millions?|bn?|bil|billions?)?( ?(?:dollars?|usd|bucks?))?\.?$/i;
const SCALE = { k: 1e3, t: 1e3, m: 1e6, b: 1e9 };

// "$187.4M"
export function dollars(n) {
  const [size, letter, places] = SIZES.find(([s]) => n >= s) || [1, "", 0];
  return `$${Number((n / size).toFixed(places))}${letter}`;
}

// What somebody typed, in whole dollars, or null. A number by itself, under ten thousand, is millions.
export function readDollars(text) {
  const m = SAID.exec(text.trim().replace(/\s+/g, " "));
  if (!m) return null;
  const n = Number(m[1].replaceAll(",", ""));
  const all = Math.round(n * (m[2] ? SCALE[m[2][0].toLowerCase()] : m[3] || n >= 1e4 ? 1 : 1e6));
  return all > 0 && all <= 1e10 ? all : null;
}
