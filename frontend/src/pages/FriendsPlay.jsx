import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { changed, clearCache, send, useJson } from "../api";
import { useShell } from "../shell/AppShell";
import { ChallengeCard, NewChallenge } from "../components/Challenges";
import { PollCard } from "../components/PollList";
import { NewTournament, TournamentCard } from "../components/Tournaments";
import ActionError, { useAction } from "../ui/ActionError";
import Avatar from "../ui/Avatar";
import Icon from "../ui/Icon";
import Loading, { LoadError } from "../ui/Loading";
import PageHeader from "../ui/PageHeader";
import Panel from "../ui/Panel";
import Place from "../ui/Place";
import Sheet, { SheetTitle } from "../ui/Sheet";
import { askFirst } from "../ui/ask";

// Play → With friends (backend/lobbies.py): polls, challenges and tournaments outside any club. Anybody starts one with just a
// name, sends its link, and whoever opens it takes part with a name of their own. What you've started comes first, then what
// friends sent you. In this browser until you add an email or Discord, which keeps it.
const START = [
  { key: "poll", icon: "poll", label: "Make a poll", line: "Best of the year, what to see next, who wins on Oscar night" },
  { key: "challenge", icon: "challenge", label: "Challenge a friend", line: "The same questions for each of you. Best score wins" },
  { key: "tournament", icon: "tournament", label: "Start a tournament", line: "A bracket for three or more" },
];

export default function FriendsPlay({ user, apiBase }) {
  const { setUser } = useShell() || {};
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const { data, error, reload } = useJson(`${apiBase}/api/friends`, { refreshOn: "kernels" });
  const [making, setMaking] = useState(null);           // {kind, lobby} once there's somewhere to put it
  const [naming, setNaming] = useState(null);           // which of START is waiting for a name
  const [problem, run] = useAction();
  const mine = data?.lobbies.find(l => l.mine);

  async function begin(kind, name) {
    let lobby = mine?.id;
    if (!lobby || name) {
      const got = await run(() => send(`${apiBase}/api/friends`, "POST", name ? { name } : {}), "Couldn't start that. Try again.");
      if (!got) return;
      lobby = got.group_id;
      clearCache();
      if (got.user.id !== user?.id || name) setUser?.(got.user);
    }
    setNaming(null);
    if (kind === "poll") navigate("/polls/new?with=friends");
    else { reload(); setMaking({ kind, lobby }); }
  }
  const start = kind => (data.name ? begin(kind) : setNaming(kind));
  const asked = params.get("start");                    // a button elsewhere that said what
  useEffect(() => {
    if (!asked || !data?.on) return;
    setParams({}, { replace: true });
    if (START.some(s => s.key === asked)) start(asked);
  }, [asked, !data]);   // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="page play-page friends-play">
      <PageHeader title="With friends" back={{ to: "/play", label: "Play" }} />
      <p className="open-lead">Start something, send the link, and anybody can join in with just a name. It's yours and your friends': no club sees it.</p>
      {!data ? (error ? <LoadError what="this" onRetry={reload} /> : <Loading context="games" compact />)
        : !data.on ? <p className="ui-note">This is closed right now. Clubs still have their own.</p>
        : (
          <>
            <ul className="play-tiles friends-start" aria-label="Start something">
              {START.map(s => (
                <li key={s.key}>
                  <button type="button" className="play-tile" onClick={() => start(s.key)}>
                    <span className="play-tile-icon"><Icon name={s.icon} size={24} /></span>
                    <span className="play-tile-name">{s.label}</span>
                    <span className="play-tile-line">{s.line}</span>
                  </button>
                </li>
              ))}
            </ul>
            <ActionError>{!naming && problem}</ActionError>
            {data.sent?.length > 0 && (
              <section className="friends-lobby" aria-label="Sent to you by a club">
                <h2 className="ui-panel-title kicker">Sent to you by a club</h2>
                <ul className="play-turn-list friends-sent">
                  {data.sent.map(s => (
                    <li key={s.path}>
                      <Icon name={s.kind} size={20} />
                      <span className="play-turn-text">{s.title}<small>{s.club}</small></span>
                      <Link className={`btn btn-sm${s.open ? " btn-primary" : ""}`} to={s.path}>{s.open ? "Open" : "See how it went"}</Link>
                    </li>
                  ))}
                </ul>
              </section>
            )}
            {data.lobbies.map(l => <Lobby key={l.id} l={l} apiBase={apiBase} onChanged={reload} onlyOne={data.lobbies.length === 1} />)}
            {data.guest && (data.lobbies.length > 0 || data.sent?.length > 0) && (
              <Panel tone="callout" className="friends-keep" title="Keep it"
                     actions={<Link className="btn btn-primary" to="/signin?next=%2Fplay%2Ffriends">Add an email or Discord</Link>}>
                <p>You're {data.name} in this browser only. It's kept for 90 days after your last visit; with an email or Discord it's yours for good, on any device.</p>
              </Panel>
            )}
          </>
        )}
      {naming && <NameSheet starter={data.starter} error={problem} onClose={() => setNaming(null)} onName={name => begin(naming, name)} />}
      {making && <Making making={making} apiBase={apiBase} user={user} people={data?.lobbies.find(l => l.id === making.lobby)?.people || []} onClose={() => setMaking(null)} />}
    </div>
  );
}

// What people will call you: all there is to fill in.
function NameSheet({ starter, error, onClose, onName }) {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const go = async e => { e.preventDefault(); setBusy(true); await onName(name); setBusy(false); };
  return (
    <Sheet label="Your name" onClose={onClose} className="share-sheet">
      <form className="share-sheet-body" onSubmit={go}>
        <SheetTitle>Your name</SheetTitle>
        <p className="share-sheet-lead">What should people call you? That's all we ask. You start with {starter} 🍿 to put on challenges.</p>
        <input className="share-input" value={name} maxLength={40} autoComplete="nickname" placeholder="A name or a nickname" aria-label="Your name" autoFocus
               onChange={e => setName(e.target.value)} />
        <ActionError>{error}</ActionError>
        <div className="share-sheet-foot">
          <button type="button" className="btn" onClick={onClose}>Cancel</button>
          <button className="btn btn-primary" disabled={busy || !name.trim()}>{busy ? "One second…" : "Go on"}</button>
        </div>
      </form>
    </Sheet>
  );
}

// The challenge or tournament form a club uses, for whoever's in here.
function Making({ making, apiBase, user, people, onClose }) {
  const navigate = useNavigate();
  const { data: settings } = useJson(`${apiBase}/api/challenges?group_id=${making.lobby}`);
  const { data: options } = useJson(making.kind === "tournament" ? `${apiBase}/api/tournaments?group_id=${making.lobby}` : null);
  if (!settings || (making.kind === "tournament" && !options)) return null;
  const same = { apiBase, groupId: making.lobby, settings, viewerId: user?.id, friends: people, onClose };
  return making.kind === "tournament" ? <NewTournament {...same} options={options} onMade={t => navigate(`/tournaments/${t.id}`)} />
    : <NewChallenge {...same} onMade={c => navigate(`/challenges/${c.id}`)} />;
}

function Lobby({ l, apiBase, onChanged, onlyOne }) {
  const navigate = useNavigate();
  const [error, run] = useAction();
  const none = !l.polls.length && !l.challenges.length && !l.tournaments.length;
  const out = async p => {
    if (!(await askFirst(`Take ${p.name} out?`, { yes: "Take them out", danger: true, detail: "What they're playing is forfeited, and your links don't let them back in." }))) return;
    if (await run(() => send(`${apiBase}/api/friends/${l.id}/people/${p.id}`, "DELETE"))) { changed("kernels"); onChanged(); }
  };
  return (
    <section className="friends-lobby" aria-label={l.mine ? "Yours" : `${l.by}'s`}>
      <h2 className="ui-panel-title kicker">{l.mine ? "Yours" : `From ${l.by || "a friend"}`}</h2>
      {none ? <p className="pv-empty">Nothing yet. Start one above.</p> : (
        <div className="pv-cards">
          {l.polls.map(p => <PollCard key={`p${p.id}`} poll={p} onOpen={state => navigate(`/polls/${p.id}`, { state })} />)}
          {l.tournaments.map(t => <TournamentCard key={`t${t.id}`} t={t} marked onOpen={() => navigate(`/tournaments/${t.id}`)} />)}
          {l.challenges.map(c => <ChallengeCard key={`c${c.id}`} c={c} onOpen={() => navigate(`/challenges/${c.id}`)} />)}
        </div>
      )}
      {(l.people.length > 1 || !onlyOne) && (
        <Panel tone="plain" className="friends-people" title="Standings" kicker hint="Everybody starts with 10 🍿">
          <ol className="ch-player-list">
            {l.people.map(p => (
              <li key={p.id}>
                <Place n={1 + l.people.filter(x => x.kernels > p.kernels).length} />
                <Avatar user={p} size={28} />
                <span className="ch-player-name">{p.name}{p.you ? " (you)" : ""}</span>
                <strong className="ch-player-score">{p.kernels} 🍿</strong>
                {l.mine && !p.you && <button type="button" className="linkish" onClick={() => out(p)}>Take out</button>}
              </li>
            ))}
          </ol>
          <ActionError>{error}</ActionError>
        </Panel>
      )}
    </section>
  );
}
