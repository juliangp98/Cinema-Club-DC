import { Link } from "react-router-dom";
import Poster from "./Poster";

// A film in a table (.ui-table.film-table, in a td.film-cell): a small poster, its title and year. It leads to the film's page
// if it has one. film: { id (null: not in our listings), title, year, poster_url }.
export default function FilmCell({ film }) {
  const inside = <><Poster movie={film} className="film-cell-poster" wide={32} /><span>{film.title}{film.year ? <small> {film.year}</small> : null}</span></>;
  return film.id ? <Link className="film-cell-in" to={`/films/${film.id}`}>{inside}</Link> : <span className="film-cell-in">{inside}</span>;
}
