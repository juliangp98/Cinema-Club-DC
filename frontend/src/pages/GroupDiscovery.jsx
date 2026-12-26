import { useState, useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { getJson, send, useEditable } from "../api";
import ActionError, { useAction } from "../ui/ActionError";
import { CardState } from "../ui/Loading";
import { ClubBadge } from "../ui/Avatar";
import TheatrePicker from "../ui/TheatrePicker";
import { Segmented } from "../ui/TicketRow";
import { useShell } from "../shell/AppShell";
import { monthDay } from "../dates";
import { DEFAULT_CITY, cityOf } from "../places";
import PageHeader, { SectionTitle } from "../ui/PageHeader";
import Panel from "../ui/Panel";
import SearchField from "../ui/SearchField";
import { SwitchRow } from "../ui/Settings";
import { ComeIn } from "../components/WayIn";

export default function GroupDiscovery({ user, setUser, apiBase, activeGroupId, setGroupId }) {
  const navigate = useNavigate();
  const shell = useShell();
  const cities = shell?.cities || [];
  const multiCity = !!shell?.multiCity;
  const [query, setQuery] = useState("");
  const [myGroups, setMyGroups] = useState([]);
  const [invites, setInvites] = useState([]);         // clubs that invited you, waiting for a yes
  const [asks, setAsks] = useState([]);               // clubs you've asked to join, and the ones that said no lately
  const [error, run] = useAction();
  const [createError, runCreate] = useAction();
  const [mineLost, setMineLost] = useState(null);     // why your clubs / the ones to find couldn't load
  const [findLost, setFindLost] = useState(null);
  const [way, , , reloadServers] = useEditable(user && !user.is_guest ? `${apiBase}/api/way-in` : null);      // clubs whose Discord server you're in

  // Public groups with pagination
  const [publicGroups, setPublicGroups] = useState([]);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [loadingPublic, setLoadingPublic] = useState(false);

  // All theatres (fetched from API)
  const [allTheatres, setAllTheatres] = useState([]);

  // Create group form
  const [showCreate, setShowCreate] = useState(false);
  const [newName, setNewName] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [newPublic, setNewPublic] = useState(true);
  const [newTheatres, setNewTheatres] = useState(new Set());
  const [newCity, setNewCity] = useState(shell?.city || DEFAULT_CITY);
  const [creating, setCreating] = useState(false);
  // A new club starts with every theatre in its city.
  const cityTheatres = city => new Set(allTheatres.filter(t => (t.city || DEFAULT_CITY) === city).map(t => t.slug));

  useEffect(() => {
    fetchMyGroups();
    fetchInvites();
    fetchPublicGroups(1, "");
    fetchTheatres();
  }, []);

  async function fetchTheatres() {
    try {
      const data = await getJson(`${apiBase}/api/theatres`);
      setAllTheatres(data);
      setNewTheatres(new Set(data.filter(t => (t.city || DEFAULT_CITY) === newCity).map(t => t.slug)));
    } catch { /* it starts with every theatre in its city */ }
  }

  async function fetchMyGroups() {
    setMineLost(null);
    try {
      setMyGroups(await getJson(`${apiBase}/api/groups`));
    } catch (e) { setMineLost(e); }
  }

  async function fetchInvites() {
    try {
      setInvites(await getJson(`${apiBase}/api/me/invites`, { cache: false }));
      setAsks(await getJson(`${apiBase}/api/me/asks`, { cache: false }));
    } catch { /* the rest of the page still works */ }
  }

  async function answerInvite(club, accept) {
    if (await run(() => send(`${apiBase}/api/groups/${club.slug}/invite`, "POST", { accept }), "Couldn't save that. Try again.")) {
      if (accept) setGroupId(club.id);
      fetchMyGroups();
      fetchPublicGroups(page, query);
    }
    fetchInvites();
  }

  async function takeBack(ask) {
    if (await run(() => send(`${apiBase}/api/me/asks/${ask.id}`, "DELETE"), "Couldn't take it back. Try again.")) fetchPublicGroups(page, query);
    fetchInvites();
  }

  async function fetchPublicGroups(pageNum = 1, searchQuery = "") {
    setLoadingPublic(true);
    setFindLost(null);
    try {
      const params = new URLSearchParams({ page: pageNum, per_page: 10 });
      if (searchQuery) params.set("q", searchQuery);
      const data = await getJson(`${apiBase}/api/groups/discover?${params}`);
      setPublicGroups(data.groups || []);
      setPage(data.page || 1);
      setTotalPages(data.pages || 1);
    } catch (e) { setFindLost(e); }
    finally { setLoadingPublic(false); }
  }

  function handleSearch(e) {
    e.preventDefault();
    setPage(1);
    fetchPublicGroups(1, query);
  }

  function handleClearSearch() {
    setQuery("");
    setPage(1);
    fetchPublicGroups(1, "");
  }

  async function handleJoin(slug) {
    if (!(await run(() => send(`${apiBase}/api/groups/${slug}/join`), "Couldn't ask to join. Try again."))) return;
    fetchPublicGroups(page, query);
    fetchMyGroups();
    fetchInvites();
  }

  async function handleCreate(e) {
    e.preventDefault();
    if (!newName.trim()) return;
    setCreating(true);
    const group = await runCreate(() => send(`${apiBase}/api/groups`, "POST",
      { name: newName.trim(), description: newDesc, is_public: newPublic, theatres: [...newTheatres], city: newCity }),
                                  "Couldn't start the club. Try again.");
    setCreating(false);
    if (!group) return;
    setGroupId(group.id);
    setNewName("");
    setNewDesc("");
    setShowCreate(false);
    fetchMyGroups();
    fetchPublicGroups(page, query);
  }

  const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
  const inCity = g => (multiCity ? ` · ${cityOf(cities, g.city)?.name || g.city}` : "");
  // With more than one city, clubs to find come a city at a time (yours first: the server orders them).
  const findSections = [];
  for (const g of publicGroups) {
    const key = multiCity ? g.city : "all";
    if (findSections.at(-1)?.key !== key) findSections.push({ key, groups: [] });
    findSections.at(-1).groups.push(g);
  }
  const toggleNew = slug => setNewTheatres(prev => {
    const next = new Set(prev);
    if (next.has(slug)) { if (next.size > 1) next.delete(slug); } else next.add(slug);
    return next;
  });

  // Clubs (R15 style, 7f): your clubs and the ones to find side by side as
  // cards, with Start a club beside them on wide screens.
  return (
    <div className="page clubs-page">
      <PageHeader title="Clubs" meta={[myGroups.length > 0 && { label: `You're in ${plural(myGroups.length, "club")}` }]} />
      <div className="ui-split" style={{ "--split-side": "340px" }}>
        <div className="clubs-main">
          <ActionError>{error}</ActionError>
          {invites.length > 0 && (
            <section className="clubs-section">
              <SectionTitle>Invitations</SectionTitle>
              <div className="clubs-grid">
                {invites.map(g => (
                  <Panel key={g.id} as="article" tone="gold" className="club-find-card"
                         title={<><ClubBadge group={g} size={36} /> {g.name}</>} hint={`${plural(g.member_count, "member")}${inCity(g)}`}
                         actions={<>
                           <button className="btn btn-sm btn-primary" onClick={() => answerInvite(g, true)}>Join</button>
                           <button className="btn btn-sm btn-ghost" onClick={() => answerInvite(g, false)}>No thanks</button>
                         </>}>
                    <p className="club-find-desc">{g.description || "Its members will see your name, plans and comments in the club."}</p>
                  </Panel>
                ))}
              </div>
            </section>
          )}
          {asks.length > 0 && (
            <section className="clubs-section">
              <SectionTitle>You've asked to join</SectionTitle>
              <ul className="club-asks">
                {asks.map(g => (
                  <li key={g.id} className="club-ask"><ClubBadge group={g} size={36} />
                    <span className="club-ask-text"><strong>{g.name}</strong>
                      <span className="ui-hint">{g.status === "no" ? `Not this time. You can ask again from ${monthDay(g.again)}.` : "Somebody will say yes or no."}</span></span>
                    {g.status === "asked" && <button className="btn btn-sm btn-ghost" onClick={() => takeBack(g)}>Take it back</button>}</li>
                ))}
              </ul>
            </section>
          )}
          {mineLost && !myGroups.length && <CardState what="your clubs" error={mineLost} onRetry={fetchMyGroups} />}
          {myGroups.length > 0 && (
            <section className="clubs-section clubs-yours">
              <SectionTitle>Your clubs</SectionTitle>
              <div className="clubs-grid">
                {myGroups.map(g => (
                  <Panel key={g.id} as="article" className={`club-find-card${g.id === activeGroupId ? " active" : ""}`}
                         title={<><ClubBadge group={g} size={36} /> {g.name}</>}
                         hint={`${plural(g.member_count, "member")}${inCity(g)}${g.role === "admin" ? " · you're an admin" : ""}`}
                         aside={g.id === activeGroupId && <span className="ui-badge gold">Viewing</span>}
                         actions={<>
                           {g.id !== activeGroupId && <button className="btn btn-sm" onClick={() => setGroupId(g.id)}>Switch to it</button>}
                           <button className="btn btn-sm" onClick={() => { setGroupId(g.id); navigate("/club"); }}>Club page</button>
                           {g.role === "admin" && (
                             <button className="btn btn-sm btn-ghost" onClick={() => { setGroupId(g.id); navigate("/club?tab=settings"); }}>Settings</button>
                           )}
                         </>} />
                ))}
              </div>
            </section>
          )}

          <ComeIn servers={way?.servers || []} apiBase={apiBase} onIn={clubs => { if (clubs[0]) setGroupId(clubs[0].id); reloadServers(); fetchMyGroups(); }} />
          <section className="clubs-section clubs-find">
            <SectionTitle>Find a club</SectionTitle>
            <SearchField className="group-search" label="Search clubs" placeholder="Search clubs by name (Enter to search)"
                         value={query} onChange={setQuery} onSubmit={handleSearch} onClear={handleClearSearch} />
            {findLost || (loadingPublic && publicGroups.length === 0) ? (
              <CardState what="the clubs" error={findLost} onRetry={() => fetchPublicGroups(page, query)} />
            ) : publicGroups.length === 0 ? (
              <p className="pv-empty">No clubs found{query ? ` for “${query}”` : ""}.</p>
            ) : findSections.map(sec => (
              <div key={sec.key} className="clubs-city">
                {multiCity && <p className="ui-group-label">{cityOf(cities, sec.key)?.name || sec.key}</p>}
                <div className="clubs-grid">
                  {sec.groups.map(g => (
                    <Panel key={g.id} as="article" className="club-find-card"
                           title={<><ClubBadge group={g} size={36} /> {g.name}</>} hint={plural(g.member_count, "member")}
                           actions={g.membership_status === "active" ? <span className="ui-badge go">Member</span>
                             : g.membership_status === "pending" ? <span className="ui-badge gold">Asked to join</span>
                             : g.membership_status === "refused" ? <span className="ui-badge">Not this time</span>
                             : g.membership_status === "invited" ? <span className="ui-badge gold">Invited you</span>
                             : <button className="btn btn-sm btn-primary" onClick={() => handleJoin(g.slug)}>Ask to join</button>}>
                      {g.description && <p className="club-find-desc">{g.description}</p>}
                    </Panel>
                  ))}
                </div>
              </div>
            ))}
            {totalPages > 1 && (
              <div className="clubs-pages">
                <button className="btn btn-sm" disabled={page <= 1}
                        onClick={() => { const p = page - 1; setPage(p); fetchPublicGroups(p, query); }}>‹ Previous</button>
                <span className="ui-hint">Page {page} of {totalPages}</span>
                <button className="btn btn-sm" disabled={page >= totalPages}
                        onClick={() => { const p = page + 1; setPage(p); fetchPublicGroups(p, query); }}>Next ›</button>
              </div>
            )}
          </section>
        </div>

        <aside className="ui-split-side sticky" aria-label="Start a club">
          {myGroups.length === 0 && (
            <Panel tone="callout" title="Welcome!">
              <p>A club follows a few theatres and plans outings together: who's going, polls, games. Find one to ask to join, or start your own.</p>
            </Panel>
          )}
          <Panel tone="gold" title="Start a club" hint="You'll be its admin">
            {!showCreate ? (
              <>
                <p className="ui-hint">Once it's made, pick its theatres in Club settings and invite people from Members.</p>
                <button className="btn btn-sm btn-primary clubs-start" onClick={() => setShowCreate(true)}>＋ Start a club</button>
              </>
            ) : (
              <form className="clubs-create" onSubmit={handleCreate}>
                <input className="share-input" placeholder="Club name" aria-label="Club name" value={newName}
                       onChange={e => setNewName(e.target.value)} required />
                <input className="share-input" placeholder="Description (optional)" aria-label="Description" value={newDesc}
                       onChange={e => setNewDesc(e.target.value)} />
                <SwitchRow label="Anyone can find it" hint="Off: only people who are invited." checked={newPublic} onChange={setNewPublic} />
                {multiCity && (
                  <fieldset className="clubs-theatres"><legend className="profile-section-label">City</legend>
                    <Segmented label="City" value={newCity} options={cities.map(c => ({ status: c.slug, label: c.short }))}
                               onChange={c => { if (c) { setNewCity(c); setNewTheatres(cityTheatres(c)); } }} />
                  </fieldset>
                )}
                {allTheatres.length > 0 && (
                  <fieldset className="clubs-theatres"><legend className="profile-section-label">Theatres</legend>
                    <TheatrePicker theatres={allTheatres} home={newCity} cities={cities} label="The club's theatres"
                                   isOn={slug => newTheatres.has(slug)} onToggle={toggleNew} />
                  </fieldset>
                )}
                <ActionError>{createError}</ActionError>
                <div className="clubs-create-actions">
                  <button className="btn btn-sm btn-ghost" type="button" onClick={() => setShowCreate(false)}>Cancel</button>
                  <button className="btn btn-sm btn-primary" type="submit" disabled={creating}>{creating ? "Starting…" : "Start it"}</button>
                </div>
              </form>
            )}
          </Panel>
        </aside>
      </div>
    </div>
  );
}
