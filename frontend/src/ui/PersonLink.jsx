import { Fragment } from "react";
import { Link } from "react-router-dom";

// A member's page (R15): /people/<id> — every picture and name of a member
// leads there (Avatar's `link`, or this for a name). Yours is the Me page. Somebody who deleted their account (`gone`) has none,
// and nor does a guest, or anybody seen from outside their club (`no_page`).
export const personPath = id => `/people/${id}`;

export default function PersonLink({ user, className = "", children, onClick }) {
  if (!user?.id || user.gone || user.no_page) return <span className={className}>{children ?? user?.name}</span>;
  return <Link className={`person-link ${className}`.trim()} to={personPath(user.id)} onClick={onClick}>{children ?? user.name}</Link>;
}

// Several of them in a line: "Ana, Bo and 2 more" (names.js `people`, with links).
export function PeopleLinks({ users, most = 3 }) {
  const shown = users.length > most ? users.slice(0, most - 1) : users, more = users.length - shown.length;
  return shown.map((u, i) => (
    <Fragment key={u.id}>
      {i > 0 && (i === shown.length - 1 && !more ? " and " : ", ")}<PersonLink user={u} />{more > 0 && i === shown.length - 1 && ` and ${more} more`}
    </Fragment>
  ));
}
