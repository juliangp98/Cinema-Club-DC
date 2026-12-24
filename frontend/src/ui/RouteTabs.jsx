import { useLayoutEffect, useRef } from "react";
import { Link, NavLink } from "react-router-dom";
import Icon from "./Icon";

// Tabs that are pages: each tab is a link with its own address, so the back
// button works and a tab can be shared or linked from Discord and the bell.
// The profile-tabs look; on phones the row scrolls sideways. Play's Today,
// Challenges, Trivia… use it. tabs: [{ to, label, end?, on? }] (`end`: active only
// on that exact path, for the first tab of a section; `on`: worked out by whoever
// calls, for tabs told apart by more than their path; `count`: how many wait there,
// with `counted` the words for it). `pin`: one more at the row's far end that stays
// in reach however far it's scrolled ({ to, label, icon, on }; just its icon on phones).
export default function RouteTabs({ tabs, label, pin }) {
  const row = useRef(null);
  const at = tabs.findIndex(t => t.on);
  // A row wider than the phone: the tab you're on is in view.
  useLayoutEffect(() => {
    const box = row.current, tab = box?.querySelector(".active");
    if (tab && (tab.offsetLeft < box.scrollLeft || tab.offsetLeft + tab.offsetWidth > box.scrollLeft + box.clientWidth)) box.scrollLeft = tab.offsetLeft - (box.clientWidth - tab.offsetWidth) / 2;
  }, [at]);
  const nav = (
    <nav className="profile-tabs route-tabs" aria-label={label} ref={row}>
      {tabs.map(t => (t.on !== undefined ? (
        <Link key={t.to} to={t.to} aria-current={t.on ? "page" : undefined} className={`profile-tab${t.on ? " active" : ""}`}
              aria-label={t.count > 0 ? `${t.label}, ${t.counted}` : undefined}>
          {t.label}{t.count > 0 && <span className="count">{t.count}</span>}
        </Link>
      ) : (
        <NavLink key={t.to} to={t.to} end={t.end} className={({ isActive }) => `profile-tab${isActive ? " active" : ""}`}>
          {t.label}
        </NavLink>
      )))}
    </nav>
  );
  if (!pin) return nav;
  return (
    <div className="route-tabs-row">
      {nav}
      <Link to={pin.to} className={`route-tabs-pin${pin.on ? " active" : ""}`} aria-current={pin.on ? "page" : undefined} aria-label={pin.label}>
        <Icon name={pin.icon} size={20} /><span>{pin.label}</span>
      </Link>
    </div>
  );
}
