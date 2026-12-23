import { useLayoutEffect, useRef } from "react";
import { Link, NavLink } from "react-router-dom";

// Tabs that are pages: each tab is a link with its own address, so the back
// button works and a tab can be shared or linked from Discord and the bell.
// The profile-tabs look; on phones the row scrolls sideways. Play's Today,
// Challenges, Trivia… use it. tabs: [{ to, label, end?, on? }] (`end`: active only
// on that exact path, for the first tab of a section; `on`: worked out by whoever
// calls, for tabs told apart by more than their path).
export default function RouteTabs({ tabs, label }) {
  const row = useRef(null);
  const at = tabs.findIndex(t => t.on);
  // A row wider than the phone: the tab you're on is in view.
  useLayoutEffect(() => {
    const box = row.current, tab = box?.querySelector(".active");
    if (tab && (tab.offsetLeft < box.scrollLeft || tab.offsetLeft + tab.offsetWidth > box.scrollLeft + box.clientWidth)) box.scrollLeft = tab.offsetLeft - (box.clientWidth - tab.offsetWidth) / 2;
  }, [at]);
  return (
    <nav className="profile-tabs route-tabs" aria-label={label} ref={row}>
      {tabs.map(t => (t.on !== undefined ? (
        <Link key={t.to} to={t.to} aria-current={t.on ? "page" : undefined} className={`profile-tab${t.on ? " active" : ""}`}>{t.label}</Link>
      ) : (
        <NavLink key={t.to} to={t.to} end={t.end} className={({ isActive }) => `profile-tab${isActive ? " active" : ""}`}>
          {t.label}
        </NavLink>
      )))}
    </nav>
  );
}
