import { useEffect, useLayoutEffect, useRef, useState } from "react";
import MAPS from "../maps.json";
import { count } from "../names";
import { keep, recall } from "../storage";
import { initialsStyle } from "./Avatar";
import "./TheatreMap.css";

// The map of theatres: a bubble for each, the same three ways the server lays
// it out (theatre_map.py: x, y, r and which side its name goes, in the units of
// the city's outlines in maps.json):
//   who      who goes: as big as the club's visits, in the color of whoever holds its key
//   plays    what plays: as big as its films, in the color of the kind it has most of
//   tonight  lit, with how many showings are left
// Without `onPick` it's a picture (the Club page's strip), with no names on it.
// Keys that just changed hands (`map.taken`) turn over once, from the color they were.
// On phones it's wider than the screen and pans, bringing `selected` into view.
export const VIEWS = [{ status: "who", label: "Who goes" }, { status: "plays", label: "What plays" }, { status: "tonight", label: "Tonight" }];
export const KINDS = { repertory: "Repertory", independent: "New independent", big: "Big releases", documentary: "Documentary" };

const path = flat => flat.reduce((d, n, i) => d + (i ? (i % 2 ? " " : " L") : "M") + n, "") + "Z";
const faceOf = user => initialsStyle(user.avatar_color || "#dcb15c");
const ARROWS = { left: "←", right: "→", up: "↑", down: "↓" };

function Outlines({ city }) {
  const shape = MAPS[city];
  if (!shape) return null;
  return (
    <svg className="tmap-art" viewBox={`0 0 ${shape.size[0]} ${shape.size[1]}`} aria-hidden="true">
      {shape.home.map((o, i) => <path key={i} className="tmap-home" d={path(o)} />)}
      {shape.water.map((o, i) => <path key={i} className="tmap-water" d={path(o)} />)}
      {(shape.ring || []).map((o, i) => <path key={i} className="tmap-ring" d={path(o)} />)}
    </svg>
  );
}

// What a bubble looks like and says: { tone or style, text, says }.
function look(t, view, people) {
  if (view === "plays") {
    const most = t.mix[0]?.kind;
    return { tone: most || "none", text: t.films || "", says: t.films ? `${count(t.films, "film")}${most ? `, mostly ${KINDS[most].toLowerCase()}` : ""}` : "nothing listed" };
  }
  if (view === "tonight") {
    return { tone: t.tonight ? "lit" : "none", text: t.tonight || "", says: t.tonight ? `${count(t.tonight, "showing")} left tonight` : "nothing left tonight" };
  }
  const who = people?.[t.key], went = count(t.visits, "visit");
  return who ? { style: faceOf(who), text: who.name.slice(0, 2).toUpperCase(), says: `${went}, ${who.name} has the key` }
    : { tone: "none", text: t.visits || "", says: t.visits ? `${went}, nobody has the key` : "no visits yet" };
}

function Legend({ map, view }) {
  const on = map.theatres, held = new Set(on.map(t => t.key).filter(Boolean));
  const items = view === "plays" ? Object.entries(KINDS).filter(([k]) => on.some(t => t.mix[0]?.kind === k)).map(([k, label]) => ({ key: k, label, tone: k }))
    : view === "tonight" ? [{ key: "lit", label: "Showings left tonight", tone: "lit" }, { key: "none", label: "None left", tone: "none" }]
      : [...[...held].map(id => map.people?.[id]).filter(Boolean).map(u => ({ key: u.id, label: u.name, style: { background: faceOf(u).background } })),
         ...(on.some(t => t.visits && !t.key) ? [{ key: "none", label: "No key yet", tone: "none" }] : [])];
  return items.length > 0 && (
    <ul className="tmap-legend" aria-label="What the colors mean">
      {items.map(i => <li key={i.key}><span className={`tmap-dot ${i.tone || ""}`} style={i.style} aria-hidden="true" />{i.label}</li>)}
    </ul>
  );
}

// Where a strip looks: the middle of where people go (or, with nobody out yet, of the theatres).
function middle(on, [w, h]) {
  const weigh = on.some(t => t.visits) ? t => t.visits : () => 1;
  const all = on.reduce((n, t) => n + weigh(t), 0) || 1;
  return { "--cx": on.reduce((n, t) => n + t.x * weigh(t), 0) / all / w, "--cy": on.reduce((n, t) => n + t.y * weigh(t), 0) / all / h };
}

// The takeover you haven't watched yet on this device, or null.
const SEEN = "map-taken";
function useTakeover({ taken }) {
  const it = taken && `${taken.theatre}:${taken.from}:${taken.by}`;
  const [fresh] = useState(() => it && recall(SEEN) !== it);
  useEffect(() => { if (it) keep(SEEN, it); }, [it]);
  return fresh ? taken : null;
}

export default function TheatreMap({ map, view = "who", selected, onPick }) {
  const taken = useTakeover(map);
  const pan = useRef(null), sheet = useRef(null), placed = useRef(false);
  const [w, h] = map.size || [1, 1];
  const on = map.theatres.filter(t => !t.off), off = map.theatres.filter(t => t.off);
  const chosen = map.theatres.find(t => t.slug === selected);
  const cx = chosen ? chosen.x / w : 0.5, cy = chosen ? chosen.y / h : 0.4;

  // Phones: the chosen theatre in the middle of what shows (a card covers the
  // bottom, --peek). In place at once the first time, and when the screen turns;
  // otherwise it glides there. Where you've dragged it to is left alone.
  const pans = !!onPick;
  useLayoutEffect(() => {
    const box = pan.current, all = sheet.current;
    if (!box || !all || !pans) return undefined;
    const centre = glide => {
      const shows = box.clientHeight - (parseFloat(getComputedStyle(box).paddingBottom) || 0);
      box.style.scrollBehavior = glide ? "" : "auto";
      box.scrollLeft = cx * all.clientWidth - box.clientWidth / 2;
      box.scrollTop = cy * all.clientHeight - shows / 2;
    };
    centre(placed.current);
    placed.current = true;
    let wide = box.clientWidth;
    const turned = () => { if (box.clientWidth !== wide) { wide = box.clientWidth; centre(false); } };
    window.addEventListener("resize", turned);
    return () => window.removeEventListener("resize", turned);
  }, [cx, cy, pans]);

  if (!map.size) return <p className="pv-empty">We don't know where these theatres are yet, so there's no map.</p>;
  const spot = t => ({ left: `${(100 * t.x) / w}%`, top: `${(100 * t.y) / h}%`, "--r": t.r[view], "--w": w });
  const pin = t => {
    const it = look(t, view, map.people), turns = view === "who" && taken?.theatre === t.slug && taken.by === t.key;
    const cls = `tmap-pin ${it.tone || ""}${t.slug === selected ? " on" : ""}${turns ? " taken" : ""}`;
    const was = turns && map.people[taken.from] && { "--was": faceOf(map.people[taken.from]).background };
    return onPick ? (
      <button key={t.slug} type="button" className={cls} style={{ ...spot(t), ...it.style, ...was }} aria-pressed={t.slug === selected}
              aria-label={`${t.name}: ${it.says}`} onClick={() => onPick(t.slug)}>{it.text}</button>
    ) : <span key={t.slug} className={cls} style={{ ...spot(t), ...it.style, ...was }} />;
  };
  return (
    <div className={`tmap${onPick ? "" : " strip"}`} style={onPick ? undefined : { ...middle(on.length ? on : map.theatres, map.size), "--tall": h / w }}>
      <div className="tmap-pan" ref={pan}>
        <div className="tmap-sheet" ref={sheet} style={{ aspectRatio: `${w} / ${h}` }}>
          <Outlines city={map.city} />
          {on.map(pin)}
          {onPick && on.map(t => <span key={t.slug} className={`tmap-name ${t.side}${t.slug === selected ? " on" : ""}`} style={spot(t)} aria-hidden="true">{t.label}</span>)}
          {onPick && Object.keys(ARROWS).map(way => {
            const there = off.filter(t => t.off === way);
            return there.length > 0 && (
              <div key={way} className={`tmap-away ${way}`} style={way === "left" || way === "right" ? { top: `${(100 * there[0].y) / h}%` } : { left: `${(100 * there[0].x) / w}%` }}>
                {there.map(t => (
                  <button key={t.slug} type="button" className={t.slug === selected ? "on" : ""} aria-pressed={t.slug === selected} onClick={() => onPick(t.slug)}>
                    {way === "right" ? "" : `${ARROWS[way]} `}{t.label}, {view === "who" ? count(t.visits, "visit") : view === "plays" ? count(t.films, "film") : `${t.tonight} tonight`}{way === "right" ? " →" : ""}
                  </button>
                ))}
              </div>
            );
          })}
        </div>
      </div>
      {onPick && <Legend map={map} view={view} />}
    </div>
  );
}

// What plays at a theatre, as one bar with each kind's share.
export function MixBar({ mix }) {
  if (!mix.length) return null;
  return (
    <div className="mixbar">
      <div className="mixbar-bar" aria-hidden="true">{mix.map(m => <span key={m.kind} className={m.kind} style={{ flexGrow: m.share }} />)}</div>
      <ul aria-label="What plays there">{mix.map(m => <li key={m.kind}><span className={`tmap-dot ${m.kind}`} aria-hidden="true" />{KINDS[m.kind]} {m.share}%</li>)}</ul>
    </div>
  );
}
