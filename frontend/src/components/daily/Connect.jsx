import { Fragment, useEffect, useRef } from "react";
import { count } from "../../names";
import Icon from "../../ui/Icon";
import Poster from "../../ui/Poster";
import { filmed } from "./film";

// Connect two films (backend/connect.py): from one film to somebody in it, to another film they're in, and so on to the
// other. Whoever or whatever comes next is there to pick from, with their pictures.
const pic = x => ({ title: x.title || x.name, poster_url: x.poster_url || x.photo });

function Chain({ items, label, end }) {
  const newest = useRef(null);
  useEffect(() => { newest.current?.scrollIntoView?.({ block: "nearest", inline: "end" }); }, [items.length]);
  return (
    <ol className="chain" aria-label={label}>
      {items.map((x, n) => (
        <Fragment key={n}>
          {n > 0 && <li className="link" aria-hidden="true">{x.gap ? "…" : "→"}</li>}
          {!x.gap && (
            <li ref={n === end ? newest : null} className={`${x.name ? "person" : ""}${n === 0 || n === items.length - 1 ? " end" : ""}${n === end ? " new" : ""}`}>
              <Poster movie={pic(x)} className="chain-pic" wide={100} loading="eager" alt="" />
              <span>{x.name || filmed(x)}</span>
            </li>
          )}
        </Fragment>
      ))}
    </ol>
  );
}

export default function Connect({ play, busy, onMove }) {
  const { chain, choices, tried, most } = play;
  const people = play.of === "people", at = chain.at(-1) || play.from;
  return (
    <div className="connect">
      <Chain items={[play.from, ...chain, ...(play.connected ? [] : [{ gap: true }]), play.to]} label="The chain" end={chain.length} />
      {!play.done && (
        <>
          <p role="status"><strong>{people ? `Who from ${at.title}?` : `Which of ${at.name}'s films?`}</strong> <span className="ui-hint">{count(most - tried, "more person").replace("persons", "people")} to try</span></p>
          <div className="connect-choices" role="group" aria-label={people ? "People" : "Films"}>
            {choices.map(x => (
              <button key={x.id} type="button" className="connect-choice" disabled={busy} onClick={() => onMove({ pick: x.id })}>
                <Poster movie={pic(x)} className="connect-pic" wide={110} loading="eager" />
                <span>{x.name || filmed(x)}</span>
              </button>
            ))}
          </div>
          <div className="reel-actions">
            <button type="button" className="btn" disabled={busy || !chain.length} onClick={() => onMove({ back: true })}>Go back one</button>
            <button type="button" className="btn" disabled={busy} onClick={() => onMove({ give_up: true })}>Give up</button>
          </div>
        </>
      )}
      {play.done && (!play.connected || tried > play.par) && (
        <>
          <p className="ui-hint"><Icon name="compass" size={16} /> A shortest way, through {count(play.par, "person").replace("persons", "people")}</p>
          <Chain items={play.way} label="A shortest way" />
        </>
      )}
    </div>
  );
}
