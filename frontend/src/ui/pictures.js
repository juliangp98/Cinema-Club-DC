// TMDB keeps every picture at several widths, and the address we store names one of
// them (a poster at 500 pixels, a person at 185, a backdrop at 1280). This lists them
// all, so the browser takes the one that fits: a row of 40-pixel posters on a phone
// shouldn't load a page of 500-pixel ones.
const TMDB = /^(https:\/\/image\.tmdb\.org\/t\/p\/)([wh]\d+)(\/.+)$/;
const POSTER = { w92: 92, w154: 154, w185: 185, w342: 342, w500: 500, w780: 780 };
const PERSON = { w45: 45, w185: 185, h632: 421 };
const BACKDROP = { w300: 300, w780: 780, w1280: 1280 };
const KIND = { w342: POSTER, w500: POSTER, w185: PERSON, w1280: BACKDROP };

// `wide`: how wide it's shown, in CSS pixels (or any `sizes` text). Spread it on an <img>.
export function pictureAt(url, wide) {
  const [, host, size, file] = TMDB.exec(url || "") || [];
  const widths = KIND[size];
  if (!widths) return { src: url };
  return { src: url, sizes: typeof wide === "number" ? `${wide}px` : wide,
           srcSet: Object.entries(widths).map(([name, w]) => `${host}${name}${file} ${w}w`).join(", ") };
}
