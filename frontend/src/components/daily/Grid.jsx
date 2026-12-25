import { Fragment, useEffect, useRef, useState } from "react";
import { count } from "../../names";
import Poster from "../../ui/Poster";
import { filmed } from "./film";

// The grid (backend/grid.py): three people down the side, three things along the top. Tap a square, type a film.
export default function Grid({ play, busy, onMove }) {
  const { cols, rows, cells, last } = play;
  const empty = cells.filter(c => !c.film).map(c => c.n);
  const [at, setAt] = useState(empty[0] ?? null);
  const [text, setText] = useState("");
  const box = useRef(null);
  const here = !play.done && empty.includes(at) ? at : null;
  useEffect(() => { if (last?.right) { setText(""); setAt(null); } }, [last]);
  function pick(n) { setAt(n); box.current?.focus(); }
  return (
    <div className="grid-game">
      <div className="grid-board">
        <span />
        {cols.map(c => <span key={c} className="grid-top">{c}</span>)}
        {rows.map((r, y) => (
          <Fragment key={r.name}>
            <span className="grid-who"><Poster movie={{ title: r.name, poster_url: r.photo }} className="grid-face" wide={80} loading="eager" alt="" />{r.name}</span>
            {cols.map((c, x) => {
              const cell = cells[y * 3 + x];
              return (
                <button key={c} type="button" className={`grid-cell${here === cell.n ? " on" : ""}`} aria-pressed={here === cell.n} disabled={busy || play.done || !!cell.film}
                        aria-label={`${r.name}, ${c}: ${cell.film ? filmed(cell.film) : "empty"}`} onClick={() => pick(cell.n)}>
                  {cell.film ? <Poster movie={cell.film} fill wide={150} loading="eager" /> : play.done ? "" : "+"}
                </button>
              );
            })}
          </Fragment>
        ))}
      </div>
      {!play.done && (
        <form className="grid-say" onSubmit={e => { e.preventDefault(); if (here != null && text.trim()) onMove({ cell: here, say: text }); }}>
          <p role="status">
            {last && !last.right && <strong>{last.why} </strong>}
            <span className="ui-hint">{count(play.left, "mistake")} left</span>
          </p>
          <label className="ui-hint" htmlFor="grid-film">{here == null ? "Pick a square" : `${rows[Math.floor(here / 3)].name}, ${cols[here % 3]}`}</label>
          <div className="cut-say">
            <input id="grid-film" ref={box} className="share-input" value={text} onChange={e => setText(e.target.value)} maxLength={150} placeholder="A film's title" disabled={here == null}
                   autoComplete="off" autoCorrect="off" spellCheck={false} enterKeyHint="send" />
            <button type="submit" className="btn btn-primary" disabled={busy || here == null || !text.trim()}>Say it</button>
          </div>
        </form>
      )}
      {play.done && empty.length > 0 && (
        <div className="grid-could">
          <p className="ui-hint">What would have fit</p>
          {empty.map(n => (
            <p key={n}><strong>{rows[Math.floor(n / 3)].name}, {cols[n % 3]}:</strong> {cells[n].could.map(filmed).join(", ")}{cells[n].fit > cells[n].could.length ? ` and ${cells[n].fit - cells[n].could.length} more` : ""}</p>
          ))}
        </div>
      )}
    </div>
  );
}
