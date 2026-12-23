import { useState, useEffect, useMemo } from "react";
import { useSearchParams, useLocation, useNavigationType } from "react-router-dom";
import PageHeader, { SectionTitle } from "../ui/PageHeader";
import { DiscoverTabs } from "../components/SectionTabs";
import ActionError, { useAction } from "../ui/ActionError";
import PosterCard from "../ui/PosterCard";
import SearchBox from "../ui/SearchBox";
import FilterSheet, { FILTER_LABEL as LABEL, listOf } from "../ui/FilterSheet";
import Menu, { MenuItem } from "../ui/Menu";
import "./DiscoverPage.css";
import Loading, { LoadError } from "../ui/Loading";
import { WatchAlertPrompt } from "../ui/AlertPrompts";
import { useJson, getJson, cachedJson, send } from "../api";
import ToggleChip from "../ui/ToggleChip";
import { groupParam } from "../scope";
import TicketChips, { AnnouncedCard } from "../ui/TicketChips";

// Every filter lives in the URL, so any view is a shareable link (and the
// bot's /find answers can link straight to the same view).
const KEYS = ["when", "from", "to", "theatres", "regions", "genres", "decade", "format", "time",
              "rarity", "club", "runtime", "mood", "shelf", "q", "person", "sort", "tickets"];
const MULTI = new Set(["theatres", "regions", "genres", "format"]);

const WHEN = [["tonight", "Tonight"], ["tomorrow", "Tomorrow"], ["weekend", "This weekend"],
              ["week", "7 days"], ["2weeks", "2 weeks"], ["month", "30 days"]];
const SORTS = [["soonest", "Soonest"], ["rarest", "Rarest"], ["wanted", "Most wanted"], ["critics", "Top rated"], ["title", "A–Z"]];

// What a saved search keeps (R10a): the filters, not the time window, "the
// club" or the sort — tidied the way the server tidies them, so the button
// knows whether this exact search is already saved.
const SEARCH_KEYS = ["theatres", "regions", "genres", "decade", "format", "time", "rarity", "runtime", "mood", "shelf", "q", "person"];
function searchOf(query) {
  const out = {};
  for (const k of SEARCH_KEYS) {
    let v = String(query[k] || "").trim();
    if (MULTI.has(k)) v = [...new Set(listOf(v).map(x => x.trim().toLowerCase()).filter(Boolean))].sort().join(",");
    if (v) out[k] = v.slice(0, 80);
  }
  return out;
}
const sameSearch = (a, b) => JSON.stringify(Object.entries(a).sort()) === JSON.stringify(Object.entries(b).sort());

// "🔔 Alert me": save this search; an alert comes when a theatre books a new
// film that fits it. Pressed again: stop.
export function SaveSearch({ apiBase, groupId, query }) {
  const [saved, setSaved] = useState(null);       // your saved searches (null: loading)
  const [note, setNote] = useState(null);
  const [error, run] = useAction();
  const [ask, setAsk] = useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    getJson(`${apiBase}/api/searches`).then(setSaved).catch(() => setSaved([]));
  }, [apiBase]);
  const search = searchOf(query);
  if (!saved || !Object.keys(search).length) return null;
  const mine = saved.find(s => sameSearch(s.params, search) && (s.group_id ?? null) === (groupId ?? null));

  async function toggle() {
    setBusy(true);
    setNote(null);
    if (mine) {
      const ok = await run(() => send(`${apiBase}/api/searches/${mine.id}`, "DELETE"), "Couldn't turn that off. Try again.");
      if (ok) { setSaved(saved.filter(s => s.id !== mine.id)); setNote("Alerts off for this search."); }
    } else {
      const d = await run(() => send(`${apiBase}/api/searches`, "POST", { params: search, group_id: groupId || null }), "Couldn't save that. Try again.");
      if (d) {
        setSaved([...saved, d.search]);
        setNote(`Saved. We'll tell you when a theatre books a new film that fits${d.fitting_now
          ? ` (${d.fitting_now} already ${d.fitting_now === 1 ? "does" : "do"})` : ""}.`);
        setAsk(!!d.alert_prompt);
      }
    }
    setBusy(false);
  }
  return (
    <>
      <button type="button" className={`btn btn-sm${mine ? " btn-primary" : ""}`} aria-pressed={!!mine} disabled={busy}
              onClick={toggle} title={mine ? "Stop alerts for this search" : "Get an alert when a new film fits this search"}>
        {mine ? "🔔 Alerts on" : "🔔 Alert me"}
      </button>
      {note && <p className="browse-save-note" role="status">{note}</p>}
      <ActionError className="browse-save-note">{error}</ActionError>
      {ask && <div className="browse-save-note"><WatchAlertPrompt apiBase={apiBase} onDone={() => setAsk(false)}
                question="Want to hear when a new film fits this search?" /></div>}
    </>
  );
}

// The "Load more" pages already opened for these filters: api.js remembers
// each, so Back shows as many films as you left.
function pagesOpened(url) {
  const films = [];
  let meta = null;
  for (let page = cachedJson(url); page?.next_offset != null;) {
    page = cachedJson(`${url}&offset=${page.next_offset}`);
    if (page) { films.push(...page.films); meta = page; }
  }
  return { url, films, meta };
}

export default function BrowsePage({ apiBase, groupId, user }) {
  const [params, setParams] = useSearchParams();
  const searchNote = useLocation().state?.searchNote;     // what ✨ AI search read the request as
  const [theatreNames, setTheatreNames] = useState({});
  const [filtersOpen, setFiltersOpen] = useState(false);

  const query = useMemo(() => {
    const q = {};
    for (const k of KEYS) if (params.get(k)) q[k] = params.get(k);
    if (!q.when && !q.from) q.when = "week";
    return q;
  }, [params]);
  const qs = new URLSearchParams(query).toString();

  useEffect(() => {
    getJson(`${apiBase}/api/theatres`)
      .then(ts => setTheatreNames(Object.fromEntries(ts.map(t => [t.slug, t.short_name || t.name]))))
      .catch(() => {});
  }, [apiBase]);

  // The first page through the shared loader (remembered for going back);
  // "Load more" pages are added after it. A changed filter keeps the last
  // films on the page until its own arrive.
  const url = `${apiBase}/api/discover/browse?${groupParam(groupId)}${qs}`;
  const first = useJson(url, { keep: true });
  const back = useNavigationType() === "POP";
  const [more, setMore] = useState(() => (back ? pagesOpened(url) : { url: null, films: [], meta: null }));
  const [moreBusy, setMoreBusy] = useState(false);
  const [moreError, runMore, setMoreError] = useAction();
  useEffect(() => setMoreError(""), [url]);
  const extra = more.url === url ? more : { films: [], meta: null };
  const films = [...(first.data?.films || []), ...extra.films];
  const soon = first.data?.announced || [];          // announced films that fit (tickets not on sale yet)
  const meta = extra.meta || first.data;
  const loading = first.loading && !first.data;
  const known = cachedJson(url) !== undefined || !(first.loading || first.error);    // what's on the page fits these filters
  const failed = !!first.error && !known;

  async function loadMore() {
    setMoreBusy(true);
    const d = await runMore(() => getJson(`${url}&offset=${meta.next_offset}`), "Couldn't load more films. Try again.");
    if (d) setMore({ url, films: [...extra.films, ...d.films], meta: d });
    setMoreBusy(false);
  }

  function set(key, value) {
    const next = new URLSearchParams(params);
    if (MULTI.has(key)) {
      const cur = listOf(next.get(key));
      const updated = cur.includes(value) ? cur.filter(v => v !== value) : [...cur, value];
      updated.length ? next.set(key, updated.join(",")) : next.delete(key);
    } else if (value == null || next.get(key) === value) {
      next.delete(key);
    } else {
      next.set(key, value);
    }
    setParams(next, { replace: true });
  }
  // A picked suggestion adds to the filters; ✨ AI search replaces them.
  function applySearch(picked, { replace = false, note } = {}) {
    const next = new URLSearchParams(replace ? {} : params);
    for (const [k, v] of Object.entries(picked)) {
      if (MULTI.has(k) && !replace) {
        const cur = listOf(next.get(k));
        if (!cur.includes(v)) next.set(k, [...cur, v].join(","));
      } else next.set(k, v);
    }
    setParams(next, { replace: true, state: note ? { searchNote: note } : undefined });
  }
  const clearAll = () => setParams(new URLSearchParams(query.when ? { when: query.when } : {}), { replace: true });

  // Active filters as removable chips (not when / q / sort, which have their own controls).
  const active = [];
  for (const k of KEYS) {
    if (["when", "from", "to", "q", "sort", "tickets"].includes(k) || !query[k]) continue;
    for (const v of MULTI.has(k) ? listOf(query[k]) : [query[k]]) {
      const label = k === "theatres" ? (theatreNames[v] || v) : k === "decade" ? `${v}s`
        : k === "shelf" ? (meta?.title || v) : k === "person" ? (meta?.title || v) : LABEL[`${k}:${v}`] || v.replace(/\b\w/g, c => c.toUpperCase());
      active.push({ k, v, label });
    }
  }
  const nFilters = active.length;
  const title = meta?.title || (query.q ? `“${query.q}”` : "Browse");
  const whenLabel = WHEN.find(([k]) => k === query.when)?.[1] || "Custom dates";

  return (
    <div className="page browse">
      <DiscoverTabs />
      <PageHeader title={title} back={groupId ? undefined : { to: "/", label: "Discover" }} tour="browse" />
      <SearchBox initial={query.q || ""} apiBase={apiBase} groupId={groupId} showNote={false}
                 onSearch={q => set("q", q || null)} onApply={applySearch} />
      {searchNote && <p className="searchbox-note browse-search-note" role="status">{searchNote}</p>}

      <div className="browse-when" role="group" aria-label="When">
        {WHEN.map(([k, label]) => <ToggleChip key={k} on={query.when === k} onClick={() => set("when", k)}>{label}</ToggleChip>)}
      </div>

      <div className="browse-tickets" id="browse-tickets"><TicketChips value={query.tickets} onChange={v => set("tickets", v)} /></div>

      <div className="browse-bar" id="browse-filters">
        <button className="btn btn-sm" onClick={() => setFiltersOpen(true)}>
          Filters{nFilters ? ` (${nFilters})` : ""}
        </button>
        <Menu label="Sort" triggerClassName="btn btn-sm" align="start"
              trigger={<>Sort: {SORTS.find(([k]) => k === (query.sort || (query.shelf === "rare" ? "rarest" : "soonest")))?.[1] || "Soonest"} ▾</>}>
          {SORTS.map(([k, label]) => (
            <MenuItem key={k} active={query.sort === k} onSelect={() => set("sort", k)}>{label}</MenuItem>
          ))}
        </Menu>
        {user && !user.is_guest && <SaveSearch apiBase={apiBase} groupId={groupId} query={query} />}
        <span className="browse-count">
          {failed ? "" : !known ? "Loading…" : `${meta?.total ?? 0} film${meta?.total === 1 ? "" : "s"} · ${whenLabel}`}
        </span>
      </div>

      {active.length > 0 && (
        <div className="browse-active">
          {active.map(a => (
            <button key={`${a.k}:${a.v}`} className="chip gold" onClick={() => set(a.k, MULTI.has(a.k) ? a.v : null)}
                    aria-label={`Remove ${a.label}`}>
              {a.label} ×
            </button>
          ))}
          <button className="chip" onClick={clearAll}>Clear all</button>
        </div>
      )}

      {failed ? (
        <LoadError what="films" onRetry={first.reload} />
      ) : loading ? (
        <Loading context="browse" />
      ) : films.length === 0 && !soon.length ? (
        <div className="discover-empty">
          <p>Nothing matches. Try a wider window or fewer filters.</p>
          <div className="browse-when">
            {query.when !== "month" && <button className="btn btn-sm" onClick={() => set("when", "month")}>Next 30 days</button>}
            {nFilters > 0 && <button className="btn btn-sm" onClick={clearAll}>Clear filters</button>}
          </div>
        </div>
      ) : (
        <>
          {soon.length > 0 && (
            <>
              <SectionTitle>Announced, tickets soon</SectionTitle>
              <div className="poster-grid browse-soon">{soon.map(a => <AnnouncedCard key={`${a.theatre.slug}:${a.movie.id}`} a={a} />)}</div>
            </>
          )}
          {films.length > 0 && soon.length > 0 && <SectionTitle>Playing</SectionTitle>}
          {films.length > 0 && <div className="poster-grid">{films.map(c => <PosterCard key={c.movie.id} card={c} />)}</div>}
        </>
      )}
      {meta?.next_offset != null && known && (
        <div className="browse-more">
          <button className="btn" disabled={moreBusy} onClick={loadMore}>Load more</button>
          <ActionError>{moreError}</ActionError>
        </div>
      )}

      {filtersOpen && (
        <FilterSheet query={query} multi={MULTI} meta={meta} theatreNames={theatreNames} total={known ? meta?.total : null} club={!!groupId}
                     onToggle={set} onClear={clearAll} onClose={() => setFiltersOpen(false)} />
      )}
    </div>
  );
}
