import { useState, useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { dayDateTime } from "../dates";
import { TasteMatch } from "../ui/TasteChips";
import { ListState, ScreeningRow, useList } from "./listParts";
import Stubs from "./Stubs";

// A member's lists (R15: shared by their page, /people/<id>, and your own Me
// page): watchlist, what they're going to and, on someone else's, Compare and
// their stubs (yours have a tab of their own on Me).
// `onOpen(showtimeId)` opens a screening in place.

const formatWhen = dayDateTime;

// A watchlisted film: opens its film page (every showing, details). "Letterboxd" = it
// came from their Letterboxd watchlist.
function FilmRow({ movie, next, source }) {
  const navigate = useNavigate();
  const text = (
    <span className="list-row-text">
      <span className="list-row-title">
        {movie.title}{movie.release_year ? ` (${movie.release_year})` : ""}
        {source === "letterboxd" && <span className="chip list-row-chip" title="From their Letterboxd watchlist">Letterboxd</span>}
      </span>
      <span className="list-row-meta">
        {next ? `Next: ${formatWhen(next.start_time)} · ${next.theatre}` : "No showings scheduled"}
      </span>
    </span>
  );
  return (
    <li>
      <button type="button" className={`list-row${next ? "" : " muted"}`} onClick={() => navigate(`/films/${movie.id}`)}>
        {text}
      </button>
    </li>
  );
}

export function WatchlistTab({ userId, apiBase, onOpen, refreshKey }) {
  const list = useList(`${apiBase}/api/users/${userId}/watchlist`, refreshKey);
  const { data } = list;
  if (!data?.items.length) {
    return <ListState list={list} empty="No films on the watchlist yet." />;
  }
  return (
    <ul className="list-rows">
      {data.items.map(i => <FilmRow key={i.movie.id} movie={i.movie} next={i.next} source={i.source} />)}
    </ul>
  );
}

export function GoingTab({ userId, apiBase, onOpen, refreshKey }) {
  const list = useList(`${apiBase}/api/users/${userId}/rsvps`, refreshKey);
  const { data } = list;
  if (!data?.items.length) {
    return <ListState list={list} empty="No upcoming RSVPs." />;
  }
  return (
    <ul className="ticket-list scrolls">
      {data.items.map(i => <ScreeningRow key={i.showtime_id} item={i} status={i.status} onOpen={onOpen} />)}
    </ul>
  );
}

// Where you and this member line up — for planning outings together.
export function CompareTab({ userId, apiBase, onOpen, refreshKey }) {
  const list = useList(`${apiBase}/api/users/${userId}/compare`, refreshKey);
  const { data } = list;
  if (!data) return <ListState list={list} />;
  const name = data.name;
  const sections = [
    ["You both want to see", data.both_want.map(i => (
      <FilmRow key={`w${i.movie.id}`} movie={i.movie} next={i.next} />))],
    ["You're both going", data.both_going.map(i => (
      <ScreeningRow key={`b${i.showtime_id}`} item={i} status={i.status} onOpen={onOpen} />))],
    [`${name}'s going to something on your watchlist`, data.they_go_you_want.map(i => (
      <ScreeningRow key={`t${i.showtime_id}`} item={i} status={i.status} onOpen={onOpen} />))],
    [`You're going to something on ${name}'s watchlist`, data.you_go_they_want.map(i => (
      <ScreeningRow key={`y${i.showtime_id}`} item={i} status={i.status} onOpen={onOpen} />))],
    ["Seen together", data.seen_together.map(i => (
      <ScreeningRow key={`s${i.showtime_id}`} item={i} onOpen={onOpen} />))],
  ].filter(([, rows]) => rows.length);
  const match = data.taste?.score != null && <TasteMatch match={data.taste} />;
  if (!sections.length) {
    return <>{match}<div className="list-empty">Nothing lines up yet. Add films to your watchlist or RSVP to a screening.</div></>;
  }
  return <>{match}{sections.map(([title, rows]) => (
    <div key={title} className="compare-section">
      <div className="compare-section-title">{title} <span className="compare-count">{rows.length}</span></div>
      <ul className={rows[0].type === ScreeningRow ? "ticket-list" : "list-rows"}>{rows}</ul>
    </div>
  ))}</>;
}

// The tab bar over a member's lists: yours on Me (Watchlist, Going),
// someone's on their page (Compare first, and their Stubs). `refreshKey` reloads the
// lists (after an RSVP or check-in elsewhere on the page).
export default function ProfileLists({ userId, apiBase, own, onOpen, onChange, refreshKey = 0 }) {
  const tabs = own ? ["Watchlist", "Going"] : ["Compare", "Stubs", "Watchlist", "Going"];
  const [tab, setTab] = useState(tabs[0]);
  useEffect(() => setTab(own ? "Watchlist" : "Compare"), [userId, own]);
  return (
    <>
      <div className="profile-tabs" role="tablist">
        {tabs.map(t => (
          <button key={t} type="button" role="tab" aria-selected={tab === t}
                  className={`profile-tab${tab === t ? " active" : ""}`} onClick={() => setTab(t)}>
            {t}
          </button>
        ))}
      </div>
      <div className="profile-tab-panel" role="tabpanel" key={`${tab}-${userId}`}>
        {tab === "Compare" && <CompareTab userId={userId} apiBase={apiBase} onOpen={onOpen} refreshKey={refreshKey} />}
        {tab === "Watchlist" && <WatchlistTab userId={userId} apiBase={apiBase} onOpen={onOpen} refreshKey={refreshKey} />}
        {tab === "Going" && <GoingTab userId={userId} apiBase={apiBase} onOpen={onOpen} refreshKey={refreshKey} />}
        {tab === "Stubs" && <Stubs userId={userId} apiBase={apiBase} onOpen={onOpen} onChange={onChange} refreshKey={refreshKey} />}
      </div>
    </>
  );
}
