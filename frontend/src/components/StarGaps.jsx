import { useState } from "react";
import { useJson } from "../api";
import LeanBar from "../ui/LeanBar";
import { CardState } from "../ui/Loading";
import Panel from "../ui/Panel";
import FilmCell from "../ui/FilmCell";
import Sheet, { SheetTitle } from "../ui/Sheet";
import { Segmented } from "../ui/TicketRow";
import { useList } from "./listParts";

const NAMES = { club: "Others", audience: "Audiences" };
const PAGE = 25;
const signed = n => (n > 0 ? `+${n.toFixed(1)}` : n < 0 ? `−${(-n).toFixed(1)}` : "0");

// Whether somebody gives films more stars than everyone else, or fewer: next to the rest of the club, and to audiences
// (backend/star_gaps.py says it all in words). Yours over your stubs, a member's on their page, and nothing at all until there
// are enough films to say it of. `me`: who's looking. `refreshKey`: count again.
export default function StarGaps({ userId, name, apiBase, groupId, me, refreshKey = 0 }) {
  const [open, setOpen] = useState(false);
  const url = `${apiBase}/api/users/${userId}/stars?group_id=${groupId}`;
  const { data } = useList(groupId ? url : null, refreshKey);
  if (!data?.sides?.length) return null;
  const title = userId === me ? "Your stars next to everyone's" : `${name}'s stars next to everyone's`;
  return (
    <Panel title={title} className="star-gaps" actions={<button type="button" className="btn btn-sm" onClick={() => setOpen(true)}>Film by film</button>}>
      <div className="star-gaps-sides">
        {data.sides.map(s => (
          <div key={s.key} className="star-gaps-side">
            <p>{s.text}</p>
            <LeanBar lower={s.lower} same={s.same} higher={s.higher} label={s.counted} />
          </div>
        ))}
      </div>
      {open && <FilmByFilm title={title} url={url} sides={data.sides} onClose={() => setOpen(false)} />}
    </Panel>
  );
}

// Every one of them, the furthest apart first. A heading sorts by its column, and the other way round the second time.
function FilmByFilm({ title, url, sides, onClose }) {
  const { data, error, reload } = useJson(`${url}&films=1`);
  const [side, setSide] = useState(sides[0].key);
  const [sort, setSort] = useState({ by: null, up: false });
  const [shown, setShown] = useState(PAGE);
  const value = { stars: f => f.stars, theirs: f => f[side], gap: f => f.gaps[side] };
  const films = (data?.films || []).filter(f => f[side] != null)
    .sort((a, b) => (sort.by ? (value[sort.by](b) - value[sort.by](a)) * (sort.up ? -1 : 1) : 0) || Math.abs(b.gaps[side]) - Math.abs(a.gaps[side]));
  const heading = (by, label) => (
    <th scope="col" aria-sort={sort.by === by ? (sort.up ? "ascending" : "descending") : undefined}>
      <button type="button" onClick={() => { setSort({ by, up: sort.by === by && !sort.up }); setShown(PAGE); }}>{label}{sort.by === by ? (sort.up ? " ↑" : " ↓") : ""}</button>
    </th>
  );
  return (
    <Sheet label={title} onClose={onClose} className="share-sheet star-gaps-sheet">
      <div className="share-sheet-body">
      <SheetTitle>Film by film</SheetTitle>
      {sides.length > 1 && <Segmented label="Next to" options={sides.map(s => ({ status: s.key, label: s.label }))} value={side} onChange={v => { if (v) { setSide(v); setShown(PAGE); } }} />}
      <p className="ui-hint">{side === "club" ? "The average of everyone else's last stars, when there are two or more the club can see. Never whose."
        : "TMDB's users, out of five, when enough of them have voted."}</p>
      {!data ? <CardState what="these films" error={error} onRetry={reload} /> : (
        <table className="ui-table film-table" aria-label={title}>
          <thead><tr><th scope="col">Film</th>{heading("stars", data.own ? "You" : "Theirs")}{heading("theirs", NAMES[side])}{heading("gap", "Gap")}</tr></thead>
          <tbody>
            {films.slice(0, shown).map((f, i) => (
              <tr key={`${f.title}-${f.year}-${i}`}>
                <td className="film-cell"><FilmCell film={f} /></td>
                <td>{f.stars.toFixed(1)}</td>
                <td title={side === "club" ? `From ${f.of} people` : undefined}>{f[side].toFixed(1)}</td>
                <td className={f.gaps[side] > 0 ? "over" : f.gaps[side] < 0 ? "under" : ""}>{signed(f.gaps[side])}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {films.length > shown && <button type="button" className="btn stubs-more" onClick={() => setShown(n => n + PAGE)}>Show more</button>}
      </div>
    </Sheet>
  );
}
