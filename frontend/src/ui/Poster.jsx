import { useState, useEffect } from "react";
import { pictureAt } from "./pictures";

// Initials for a title, skipping a leading article: "The Thing" → "T",
// "In the Mouth of Madness" → "IM".
const ARTICLES = new Set(["the", "a", "an"]);
export function posterInitials(title) {
  const words = (title || "").replace(/[^\p{L}\p{N} ]/gu, " ").split(/\s+/).filter(Boolean);
  const rest = words.length > 1 && ARTICLES.has(words[0].toLowerCase()) ? words.slice(1) : words;
  const minor = new Set(["of", "and", "in", "on", "at", "to", "the", "a", "an", "for"]);
  const picked = [rest[0], ...rest.slice(1).filter(w => !minor.has(w.toLowerCase()))].filter(Boolean).slice(0, 2);
  return picked.map(w => w[0]).join("").toUpperCase();              // none ("2001", all symbols…): the mark alone
}

// A film's poster, everywhere on the site. With no poster (or one that fails
// to load) it shows the title over the site's ticket mark, or, when the poster
// is small (under ~80px wide, decided by a container query), its initials. `className`
// sizes it; `fill` makes it fill a sized parent. `wide` is how wide that is, in pixels,
// so it loads a picture that size. `onLost`: told when it won't load.
export default function Poster({ movie, wide = 150, className = "", fill = false, loading = "lazy", alt = "", onLost }) {
  const [broken, setBroken] = useState(false);
  const src = movie?.poster_url;
  useEffect(() => setBroken(false), [src]);
  const cls = `${className}${fill ? " poster-fill" : ""}`;
  if (src && !broken) {
    return <img className={`poster-img ${cls}`} {...pictureAt(src, wide)} alt={alt} loading={loading} onError={() => { setBroken(true); onLost?.(); }} />;
  }
  return (
    <span className={`poster-ph ${cls}`} role="img" aria-label={movie?.title || "No poster"}>
      <span className="poster-ph-mark" aria-hidden="true" />
      <span className="poster-ph-title">{movie?.title}</span>
      <span className="poster-ph-initials" aria-hidden="true">{posterInitials(movie?.title)}</span>
    </span>
  );
}
