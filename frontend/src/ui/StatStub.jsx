import { Link } from "react-router-dom";
import Icon from "./Icon";
import Poster from "./Poster";

// One small true thing about what someone, or the club, has been watching, on a ticket:
// the number on the stub, the film's poster (or an icon, when it isn't about one film)
// and a sentence that stands by itself. `stat` is as the server sends it (backend/tidbits.py):
// { name, text, number, unit, picture: { poster, icon }, film: { id, title } }.
// `action`: a button at the end, for sending it on its own.
export default function StatStub({ stat, action, as: Tag = "li" }) {
  const { text, number, unit, picture, film } = stat;
  const poster = film && <Poster movie={{ title: film.title, poster_url: picture.poster }} className="paper-poster" wide={44} />;
  return (
    <Tag className="paper paper-ticket stat-stub">
      <span className="paper-stub" aria-hidden="true"><strong>{number}</strong><span>{unit}</span></span>
      <div className="paper-body">
        {!film ? <span className="stat-stub-icon"><Icon name={picture.icon} size={26} /></span>
          : film.id ? <Link to={`/films/${film.id}`} aria-label={film.title}>{poster}</Link> : poster}
        <p className="stat-stub-text">{text}</p>
        {action && <div className="paper-actions">{action}</div>}
      </div>
    </Tag>
  );
}
