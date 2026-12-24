import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import Icon from "./Icon";
import PageHeader from "./PageHeader";
import { settingsPath } from "../settingsPages";

// Settings, the club's and yours: a front with a row for each page, saying what it's set to now, and the pages
// (settingsPages.js has their names and addresses). On a wide screen the list stays beside the page you're on.

// `items`: [{page, now}], `now` the line under its name.
export function SettingsFront({ set, items }) {
  return (
    <ul className="set-pages">
      {items.map(({ page, now }) => (
        <li key={page.key}>
          <Link className="me-link" to={settingsPath(set, page.key)}>
            <Icon name={page.icon} /><span>{page.label}<small>{now}</small></span><Icon name="chevron" className="set-go" />
          </Link>
        </li>
      ))}
    </ul>
  );
}

const GONE_AFTER = 2500;                          // a row that hasn't turned up by now isn't on the page

// `pages`: the ones this person has. An address with a #row that isn't there (or that was once a whole section) lights the title.
export default function SettingsPage({ set, page, pages, intro, children }) {
  const { hash } = useLocation(), row = hash.slice(1);
  const [gone, setGone] = useState(null);
  useEffect(() => {
    if (!row || page.was.includes(row)) return undefined;
    const t = setTimeout(() => { if (!document.getElementById(row)) setGone(row); }, GONE_AFTER);
    return () => clearTimeout(t);
  }, [row, page]);
  return (
    <>
      <PageHeader id={row && (page.was.includes(row) || gone === row) ? row : undefined} title={page.label} back={{ to: set.path, label: set.label }} />
      <div className="ui-split" style={{ "--split-side": "220px" }}>
        <div className="set-page">
          {intro && <p className="ui-hint ui-settings-intro">{intro}</p>}
          {children}
        </div>
        <div className="ui-split-side sticky set-side">
          <nav className="section-menu" aria-label={`${set.label} pages`}>
            <ul>
              {pages.map(p => (
                <li key={p.key}><Link className={`chip${p === page ? " gold" : ""}`} aria-current={p === page ? "page" : undefined} to={settingsPath(set, p.key)}>{p.label}</Link></li>
              ))}
            </ul>
          </nav>
        </div>
      </div>
    </>
  );
}
