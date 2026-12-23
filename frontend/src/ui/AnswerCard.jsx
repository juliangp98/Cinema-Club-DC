import Poster from "./Poster";

// A poll answer with its picture: a film's poster or a person's photo, in the
// shape of the site's posters, with the name and one line under it (a
// nominee's film, a film's year). An answer with no picture of its own shows
// its name in the frame, like a film with no poster.
//   AnswerGrid + AnswerCard   answers to pick from (`badge`: ✓, #1…)
//   AnswerPic                 just the picture, for rows and lists
//   AnswerStrip               a question's pictures in one short row
//   AnswerWinner              the answer, once it's in, on its film's color (`option.color`)
export const answerImage = extra => extra?.photo_url || extra?.poster_url || null;
export const answerLine = extra => extra?.detail || (extra?.year ? String(extra.year) : "");
// Worth showing as pictures: at least half of a question's answers have one.
export const pictured = options => options.length > 0 && options.filter(o => answerImage(o.extra)).length * 2 >= options.length;

// TMDB's small copy of a poster: a row of them shouldn't weigh as much as a page of them.
const small = url => url?.replace(/(image\.tmdb\.org\/t\/p\/)w(?:342|500)\//, "$1w154/");

export function AnswerPic({ option, className = "", big = false }) {
  const url = answerImage(option.extra);
  return (
    <span className={`answer-pic ${className}`} aria-hidden="true">
      <Poster movie={{ title: option.text, poster_url: big ? url : small(url) }} fill />
    </span>
  );
}

export function AnswerStrip({ options, most = 5 }) {
  const shown = options.filter(o => answerImage(o.extra)).slice(0, most);
  return shown.length > 0 && <span className="answer-strip" aria-hidden="true">{shown.map((o, i) => <AnswerPic key={i} option={o} />)}</span>;
}

export function AnswerGrid({ children, label }) {
  return <div className="answer-grid" role="group" aria-label={label}>{children}</div>;
}

export default function AnswerCard({ option, on, badge, onClick }) {
  const line = answerLine(option.extra);
  return (
    <button type="button" className={`answer-card${on ? " on" : ""}`} aria-pressed={!!on} onClick={onClick}>
      <span className="answer-card-frame">
        <AnswerPic option={option} big />
        {on && badge && <span className="answer-card-badge">{badge}</span>}
      </span>
      <span className="answer-card-name">{option.text}</span>
      {line && <span className="answer-card-line">{line}</span>}
    </button>
  );
}

export function AnswerWinner({ option, children }) {
  const line = answerLine(option.extra);
  return (
    <div className={`answer-winner${option.color ? " toned" : ""}`} style={option.color ? { "--film": option.color } : undefined}>
      {answerImage(option.extra) && <AnswerPic option={option} className="answer-winner-pic" big />}
      <div>
        <span className="answer-winner-label">Winner</span>
        <strong className="answer-winner-name">{option.text}</strong>
        {line && <span className="answer-card-line">{line}</span>}
        {children && <p className="answer-winner-note">{children}</p>}
      </div>
    </div>
  );
}
