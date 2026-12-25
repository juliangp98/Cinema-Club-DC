import { Fragment, useEffect, useRef, useState } from "react";
import { count } from "../../names";
import Poster from "../../ui/Poster";
import { filmed } from "./film";
import TitleBox, { saying } from "./TitleBox";

// The grid (backend/grid.py): three people down the side, three things along the top. Tap a square, type a film.
export default function Grid({ play, busy, onMove, apiBase }) {
  const { cols, rows, cells, last } = play;
  const empty = cells.filter(c => !c.film).map(c => c.n);
  const [at, setAt] = useState(empty[0] ?? null);
  const box = useRef(null);
  const here = !play.done && empty.includes(at) ? at : null;
  const where = here != null && `${rows[Math.floor(here / 3)].name}, ${cols[here % 3]}`;
  useEffect(() => { if (last?.right) setAt(null); }, [last]);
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
        <div className="grid-say">
          <p role="status">
            {last && !last.right && <strong>{last.why} </strong>}
            <span className="ui-hint">{count(play.left, "mistake")} left</span>
          </p>
          <p className="ui-hint">{here == null ? "Pick a square" : where}</p>
          <TitleBox apiBase={apiBase} label={here == null ? "Pick a square" : where} box={box} clear={last?.right && play.filled} busy={busy} off={here == null}
                    onSay={said => onMove({ cell: here, ...saying(said) })} />
        </div>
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
