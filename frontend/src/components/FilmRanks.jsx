import { useState } from "react";
import { Link } from "react-router-dom";
import { useJson } from "../api";
import { MY_SETTINGS, settingsPath } from "../settingsPages";
import { StatShare } from "../ui/DiscordShare";
import FilmCell from "../ui/FilmCell";
import { CardState } from "../ui/Loading";
import Place from "../ui/Place";
import StatStub from "../ui/StatStub";

export const FILMS_RANKED = "/club?tab=leaderboard&of=films";
const PAGE = 50;

// Every film the club has rated, best first (backend/film_ranks.py): its place, the average of everyone's stars, how many that's
// from, and yours. The first five in a line to share are on top.
export default function FilmRanks({ group, apiBase, me }) {
  const { data, error, reload } = useJson(`${apiBase}/api/groups/${group.id}/ranking`);
  const [shown, setShown] = useState(PAGE);
  if (!data) return <CardState what="the club's films" error={error} onRetry={reload} />;
  if (!data.total) {
    return <p className="pv-empty">Nobody has rated a film yet. Stars come from Letterboxd: <Link to={settingsPath(MY_SETTINGS, "letterboxd")}>connect yours</Link>, or post what you watch in your club's Discord.</p>;
  }
  return (
    <div className="film-ranks">
      {data.top && <ul className="ticket-list stat-stubs"><StatStub stat={data.top} action={data.top.share && <StatShare stat={data.top} apiBase={apiBase} groupId={group.id} me={me} />} /></ul>}
      <p className="ui-hint">The average of everyone's last stars for a film, from the ones the club can see. One that more of you have rated goes further up,
        so one person's five stars don't come before what six of you gave four and a half.</p>
      <table className="ui-table film-table" aria-label="Every film the club has rated">
        <thead><tr><th scope="col"><span className="sr-only">Place</span></th><th scope="col" className="film-cell">Film</th><th scope="col">Club</th><th scope="col">From</th><th scope="col">You</th></tr></thead>
        <tbody>
          {data.films.slice(0, shown).map((f, i) => (
            <tr key={`${f.title}-${f.year}-${i}`}>
              <td><Place n={f.place} /></td>
              <td className="film-cell"><FilmCell film={f} /></td>
              <td><strong>{f.average.toFixed(1)}</strong></td>
              <td>{f.of}</td>
              <td>{f.yours == null ? <span className="ui-hint">–</span> : f.yours.toFixed(1)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {data.films.length > shown && <button type="button" className="btn stubs-more" onClick={() => setShown(n => n + PAGE)}>Show more</button>}
    </div>
  );
}
