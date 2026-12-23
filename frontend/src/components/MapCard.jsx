import { Link } from "react-router-dom";
import { capitalize, count, inWords } from "../names";
import Avatar from "../ui/Avatar";
import Panel from "../ui/Panel";
import PersonLink from "../ui/PersonLink";
import { SectionTitle } from "../ui/PageHeader";
import Select from "../ui/Select";
import { MixBar } from "../ui/TheatreMap";

// Beside the map of theatres: the one you've picked, and who holds the keys.

// The theatre a map opens on: the one with most going on, in this view.
export const busiest = (map, view) => {
  const most = t => (view === "tonight" ? t.tonight : view === "who" ? t.visits : 0) * 1000 + t.films;
  return map.theatres.reduce((best, t) => (!best || most(t) > most(best) ? t : best), null);
};

// An earlier year's map (in January, last year's until someone's been out).
export const past = map => map.year !== map.years[0];

function Keys({ map, theatre: t, me }) {
  const holder = map.people[t.key], [first, second] = t.going;
  if (!holder) {
    return <p className="ui-hint">{past(map) ? "Nobody held the keys." : `Nobody holds the keys yet. ${capitalize(inWords(map.takes))} visits gets them.`}</p>;
  }
  const next = second && (second[0] === me ? "you" : map.people[second[0]]?.name);
  const lead = next && (first[1] === second[1] ? `level with ${next}` : `${inWords(first[1] - second[1])} more than ${next}`);
  return (
    <div className="map-keys">
      <Avatar user={holder} size={40} link />
      <p><strong>{holder.id === me ? "You" : holder.name} {past(map) ? "held" : holder.id === me ? "hold" : "holds"} the keys</strong>
        <span>{count(first[1], "visit")}{lead ? `, ${lead}` : ""}</span></p>
    </div>
  );
}

export function ChosenTheatre({ map, theatre: t, me }) {
  return (
    <Panel as="div" className="map-card">
      <div>
        <h2 className="map-card-name"><Link to={`/theatres/${t.slug}`}>{t.name}</Link></h2>
        {map.people && <p className="ui-hint">{t.visits ? `${count(t.visits, "club visit")} ${past(map) ? `in ${map.year}` : "this year"}`
          : `No club visits ${past(map) ? `in ${map.year}` : "yet this year"}`}</p>}
      </div>
      {map.people && <Keys map={map} theatre={t} me={me} />}
      <MixBar mix={t.mix} />
      {t.tonight > 0
        ? <Link className="btn btn-primary" to={`/browse?when=tonight&theatres=${t.slug}`}>See {count(t.tonight, "showing")} tonight</Link>
        : <Link className="btn btn-primary" to={`/theatres/${t.slug}`}>See what's coming</Link>}
    </Panel>
  );
}

// Everyone with a key, most keys first, and whose; an earlier year's too.
export function KeyHolders({ map, onYear }) {
  const held = new Map();
  for (const t of [...map.theatres].sort((a, b) => b.visits - a.visits)) {
    if (map.people[t.key]) held.set(t.key, [...(held.get(t.key) || []), t.label]);
  }
  const rows = [...held].sort((a, b) => b[1].length - a[1].length);
  return (
    <section className="map-holders">
      <SectionTitle action={map.years.length > 1 && (
        <Select size="sm" label="Year" value={String(map.year)} onChange={onYear} options={map.years.map(y => ({ value: String(y), label: String(y) }))} />
      )}>{past(map) ? "Who held the keys" : "Who holds the keys"}</SectionTitle>
      {rows.length ? (
        <ul>
          {rows.map(([id, theatres]) => (
            <li key={id}><Avatar user={map.people[id]} size={30} link /><PersonLink user={map.people[id]} /><span>{theatres.join(", ")}</span></li>
          ))}
        </ul>
      ) : <p className="ui-hint">The most visits to a theatre in a year gets its keys, from {inWords(map.takes)} up.</p>}
    </section>
  );
}
